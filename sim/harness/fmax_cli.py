"""Driver for the divider Fmax characterization campaign (issue #244).

    python3 sim/run_fmax.py divider-fmax --dry-run
    python3 sim/run_fmax.py divider-fmax --executor batch --subset-reason ...  # subset
    python3 sim/run_fmax.py divider-fmax --executor batch                      # full grid

The full DR-003 grid x the declared modulus set is thousands of ngspice runs
and belongs on the Spot batch fleet. This driver therefore never silently runs
a grid on the host it was started on: if `--executor local` is asked for more than
`--max-local-probes` units, it stops before simulating. `--probe-mhz F` runs
exactly one probe locally (a debug/validation aid; it writes no record).
"""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import shutil
import sys
import tempfile
from pathlib import Path

from . import corners as corners_mod
from . import evidence_store as evidence_store_mod
from . import executor as executor_mod
from . import fmax as fmax_mod
from . import fmax_klt
from . import fmax_report
from . import measure as measure_mod
from . import pdk as pdk_mod
from . import records_guard
from . import report as report_mod
from . import runner as runner_mod

REPO_ROOT = Path(__file__).resolve().parents[2]
MAX_JOBS = 2  # shared host: never more than two local workers


def _find_manifest(arg: str) -> Path:
    direct = Path(arg)
    if direct.is_file():
        return direct
    cand = REPO_ROOT / "sim" / arg / "testbench" / "fmax.json"
    if cand.is_file():
        return cand
    raise SystemExit(f"no Fmax manifest found for {arg!r} (looked at {cand})")


def _csv(value, cast=str):
    return [cast(v) for v in value.split(",") if v.strip()] if value else None


class Cell:
    """One (modulus, PVT point): the unit a boundary is reported for."""

    def __init__(self, modulus, point):
        self.modulus = modulus
        self.point = point
        self.observed: dict = {}  # grid index -> status
        self.probes: list = []  # per-probe provenance dicts

    @property
    def key(self) -> str:
        return f"n{self.modulus.n}_{self.point.corner_id}"


def probe_id(cell: Cell, freq_hz: float) -> str:
    return f"{cell.key}_f{freq_hz / 1e6:g}M"


def build_probe_unit(manifest, spec, cell, freq_hz, netlist_text, work_dir):
    """One probe as a harness unit: corner/supply/temp patched exactly as a
    normal PVT point, then the stimulus and the measure block from this probe's
    single frequency."""
    plan = fmax_mod.stimulus_for(spec, cell.modulus.n, freq_hz, cell.point.supply_v)
    pid = probe_id(cell, freq_hz)
    text = runner_mod._substitute_corner_and_supply(
        netlist_text, manifest, cell.point.corner, cell.point.supply_v
    )
    text = fmax_mod.patch_stimulus(text, plan)
    mspec = measure_mod.MeasureSpec.from_manifest(fmax_mod.measure_manifest(spec, plan))
    if not runner_mod._END_CARD_RE.search(text):
        raise runner_mod.NetlistError("netlist has no standalone .end card")
    injected = f".temp {cell.point.temp_c:g}\n" + measure_mod.build_control_block(mspec, f"{pid}-")
    text = runner_mod._END_CARD_RE.sub(lambda m: f"{injected}{m.group(1)}", text, count=1)
    unit = executor_mod.NgspiceUnit(
        corner_id=pid,
        netlist_text=text,
        work_dir=work_dir,
        completion_marker=measure_mod.COMPLETION_MARKER,
        timeout_s=spec.criterion.timeout_s,
    )
    return unit, plan, mspec


def judge_probe(unit, outcome, plan, mspec, spec) -> fmax_mod.ProbeVerdict:
    """Simulator trouble -> INCONCLUSIVE; a completed waveform -> the criterion."""
    ok, reason = runner_mod.judge(outcome, unit.completion_marker, unit.timeout_s)
    if not ok:
        return fmax_mod.ProbeVerdict(fmax_mod.INCONCLUSIVE, f"simulator: {reason}")
    dump = unit.work_dir / measure_mod.waveform_names(mspec, f"{unit.corner_id}-")[0]
    if not dump.is_file():
        return fmax_mod.ProbeVerdict(fmax_mod.INCONCLUSIVE, f"no waveform dump {dump.name!r}")
    try:
        times, values = measure_mod.parse_wrdata(dump.read_text())
    except (measure_mod.MeasureError, OSError) as e:
        return fmax_mod.ProbeVerdict(fmax_mod.INCONCLUSIVE, f"unreadable waveform: {e}")
    return fmax_mod.classify_waveform(
        times, values, plan,
        threshold_frac=spec.criterion.threshold_frac,
        hysteresis_frac=spec.criterion.hysteresis_frac,
    )


def _sha_file(path: Path) -> str | None:
    try:
        return report_mod.sha256_file(path)
    except OSError:
        return None


def _probe_dict(pid, stage_no, cell, freq, plan, verdict, netlist_sha, log_file, log_sha):
    return {
        "probe_id": pid,
        "stage": stage_no,
        "modulus": cell.modulus.n,
        "corner": cell.point.corner,
        "temp_c": cell.point.temp_c,
        "supply_v": cell.point.supply_v,
        "freq_hz": freq,
        "clk_period_s": plan.clk_period_s,
        "clk_pulse_width_s": plan.clk_width_s,
        "expected_out_period_s": plan.expected_out_period_s,
        "tran_stop_s": plan.tran_stop_s,
        "status": verdict.status,
        "reason": verdict.reason,
        "edges": verdict.edges,
        "periods": verdict.periods,
        "worst_dev_frac": verdict.worst_dev_frac,
        "netlist_sha256": netlist_sha,
        "log_file": log_file,
        "log_sha256": log_sha,
    }


def stage_probe_logs(probes, work_dir, corners_dir) -> None:
    """Copy each distinct collected probe log from `work_dir` into the
    record's corners directory once. A packed batch group runs one log per
    (group, corner) that several probe rows cite (issue #773), and the store
    enumerates the staged tree by path; a row without a log names none."""
    for name in dict.fromkeys(p["log_file"] for p in probes if p["log_file"]):
        src = work_dir / name
        if src.is_file():
            shutil.copy2(src, corners_dir / name)


def run_batch(requests, *, manifest, spec, netlists, work_dir, backend, jobs, stage_no, log):
    """Run [(cell, grid_index, freq_hz)] as one staged unit set and record each
    probe's verdict and provenance on its cell."""
    if isinstance(backend, fmax_klt.KltBatchBackend):
        for r in backend.run(requests, netlists=netlists, stage_no=stage_no, probe_id=probe_id):
            r.cell.observed[r.idx] = r.verdict.status
            d = _probe_dict(r.probe_id, stage_no, r.cell, r.freq, r.plan, r.verdict,
                            r.netlist_sha256, r.log_file, r.log_sha256)
            d.update(r.extra)
            r.cell.probes.append(d)
            log(f"  {r.probe_id}: {r.verdict.status}: {r.verdict.reason}")
        return
    built = []
    for cell, idx, freq in requests:
        unit, plan, mspec = build_probe_unit(
            manifest, spec, cell, freq, netlists[cell.modulus.n], work_dir
        )
        built.append((cell, idx, freq, unit, plan, mspec))
    backend.stage([b[3] for b in built])

    def work(item):
        cell, idx, freq, unit, plan, mspec = item
        outcome = backend.execute(unit)
        return item, outcome, judge_probe(unit, outcome, plan, mspec, spec)

    with concurrent.futures.ThreadPoolExecutor(max_workers=jobs) as pool:
        for item, outcome, verdict in pool.map(work, built):
            cell, idx, freq, unit, plan, _ = item
            cell.observed[idx] = verdict.status
            cell.probes.append(_probe_dict(
                unit.corner_id, stage_no, cell, freq, plan, verdict,
                report_mod.sha256_bytes(unit.netlist_text.encode()), outcome.log_path.name,
                _sha_file(outcome.log_path),
            ))
            log(f"  {unit.corner_id}: {verdict.status}: {verdict.reason}")


def run_campaign(cells, grid_hz, *, manifest, spec, netlists, work_dir, backend, jobs, log):
    """Two-stage search over all cells."""
    stage1 = fmax_mod.stage1_indices(grid_hz, spec)
    reqs = [(c, i, grid_hz[i]) for c in cells for i in stage1]
    log(f"fmax: stage 1: {len(reqs)} probes ({len(fmax_mod.mandatory_indices(grid_hz, spec))} "
        f"mandatory) over {len(cells)} cell(s)")
    run_batch(reqs, manifest=manifest, spec=spec, netlists=netlists,
              work_dir=work_dir, backend=backend, jobs=jobs, stage_no=1, log=log)
    reqs = [(c, i, grid_hz[i]) for c in cells for i in fmax_mod.refine_indices(c.observed)]
    if reqs:
        log(f"fmax: stage 2: {len(reqs)} refinement probes")
        run_batch(reqs, manifest=manifest, spec=spec, netlists=netlists,
                  work_dir=work_dir, backend=backend, jobs=jobs, stage_no=2, log=log)


def planned_stage1(cells, spec) -> int:
    return len(cells) * len(fmax_mod.stage1_indices(fmax_mod.grid(spec.search), spec))


def write_klt_handoff(cache: str, dest: str) -> int:
    """`--klt-handoff`: pack the cache's receipt-bearing groups for another
    host (issue #765) and list them with their job ids, so the same list can
    be named in an issue note."""
    try:
        groups = fmax_klt.write_handoff(Path(cache), Path(dest))
    except OSError as e:
        print(f"run_fmax.py: cannot write the handoff {dest}: {e}", file=sys.stderr)
        return 1
    print(f"fmax: handoff: {len(groups)} group(s) with a submit receipt -> {dest}")
    for name, job_id in groups:
        print(f"fmax: handoff: {name} {job_id}")
    if not groups:
        print("fmax: handoff: nothing to carry; no group under the cache has a submit receipt")
    return 0


def build_cells(spec, manifest, pdk, args):
    moduli = _csv(args.moduli, int)
    chosen = [m for m in spec.moduli if moduli is None or m.n in moduli]
    if moduli is not None and {m.n for m in chosen} != set(moduli):
        raise fmax_mod.FmaxError(f"--moduli {moduli} not all in the manifest's {[m.n for m in spec.moduli]}")
    points = corners_mod.build_matrix(
        manifest, pdk.process_corners if pdk else tuple(manifest["process_corners"]),
        corners_override=_csv(args.corners), temps_override=_csv(args.temps, float),
        supply_tol_override=args.supply_tol,
    )
    return [Cell(m, p) for m in chosen for p in points]


def cmd(args) -> int:
    manifest_path = _find_manifest(args.experiment)
    manifest = json.loads(manifest_path.read_text())
    slug = manifest_path.parent.parent.name
    if args.klt_handoff:
        if not args.klt_cache:
            print("run_fmax.py: --klt-handoff needs --klt-cache", file=sys.stderr)
            return 1
        return write_klt_handoff(args.klt_cache, args.klt_handoff)
    try:
        spec = fmax_mod.FmaxSpec.from_manifest(manifest)
        report_mod.spec_rows_from_manifest(manifest)
    except (fmax_mod.FmaxError, report_mod.SpecRowsError) as e:
        print(f"run_fmax.py: {manifest_path}: {e}", file=sys.stderr)
        return 1
    jobs = max(1, min(int(args.jobs), MAX_JOBS))
    subset = bool(args.moduli or args.corners or args.temps or args.supply_tol is not None)
    if subset and args.write and not args.subset_reason and not args.dry_run:
        print("run_fmax.py: a modulus/corner/temp/supply override needs --subset-reason "
              "to be recorded as evidence", file=sys.stderr)
        return 1

    pdk = None
    if not args.dry_run:
        try:
            pdk = pdk_mod.resolve(REPO_ROOT)
        except pdk_mod.PdkNotFoundError as e:
            print(f"run_fmax.py: {e}", file=sys.stderr)
            return 1
        if pdk.commit_mismatch and not args.allow_pdk_mismatch:
            print("run_fmax.py: resolved PDK commit differs from the pin; "
                  "pass --allow-pdk-mismatch to run anyway", file=sys.stderr)
            return 1
    try:
        cells = build_cells(spec, manifest, pdk, args)
    except (fmax_mod.FmaxError, corners_mod.CornerError) as e:
        print(f"run_fmax.py: {e}", file=sys.stderr)
        return 1

    grid_hz = fmax_mod.grid(spec.search)
    if args.probe_mhz is not None:
        if len(cells) != 1:
            print("run_fmax.py: --probe-mhz needs exactly one cell (one --moduli, "
                  "--corners, --temps and --supply-tol 0)", file=sys.stderr)
            return 1
        if args.write:
            print("run_fmax.py: --probe-mhz writes no record; pass --no-write", file=sys.stderr)
            return 1
    n_stage1 = planned_stage1(cells, spec)
    print(f"fmax: {len(cells)} cell(s), grid {len(grid_hz)} points "
          f"({grid_hz[0] / 1e6:g}-{grid_hz[-1] / 1e6:g} MHz @ {spec.search.resolution_hz / 1e6:g}), "
          f"stage-1 probes {n_stage1}, stage-2 up to {len(cells) * (spec.search.coarse_stride - 1)}")
    if spec.mandatory_probes_hz:
        print("fmax: mandatory probes (every cell): "
              + ", ".join(f"{f / 1e6:g} MHz" for f in spec.mandatory_probes_hz))
    if args.dry_run:
        return 0

    n_requested = 1 if args.probe_mhz is not None else n_stage1
    requested = (args.executor or manifest.get("executor") or "").strip()
    if requested == fmax_klt.BATCH_EXECUTOR:
        # The Fmax driver owns its own batch route (fmax_klt); resolve_name only
        # admits the PVT runner's manifests and would refuse this one.
        name = requested
    else:
        try:
            name = executor_mod.resolve_name(args.executor, manifest)
        except executor_mod.ExecutorRefused as e:
            print(f"run_fmax.py: {e}", file=sys.stderr)
            return 1
    # resolve_name returns an explicit name unvalidated ("An unknown name is
    # rejected by the caller"); this guard is the rejection point for the
    # manifest's `executor` key, which argparse choices never sees.
    if name not in executor_mod.EXECUTORS:
        print(f"run_fmax.py: unknown executor {name!r}", file=sys.stderr)
        return 1
    if name == "local" and n_requested > args.max_local_probes:
        print(f"run_fmax.py: refusing to run {n_requested} probes on this host "
              f"(--max-local-probes {args.max_local_probes}); use --executor batch "
              "(Spot batch fleet) or narrow to one cell with --probe-mhz", file=sys.stderr)
        return 1

    spiceinit = REPO_ROOT / "sim" / "spiceinit"
    record_id = report_mod.make_record_id(REPO_ROOT)
    exp_dir = manifest_path.parent.parent
    record_path = exp_dir / "records" / f"{record_id}.md"
    if args.write and record_path.exists():
        print(f"run_fmax.py: {record_path} exists; records are append-only", file=sys.stderr)
        return 1
    if args.write:
        # DR-012: evidence bytes go to the artifact store, never to git. Refuse
        # before spending probe time on a run that could not be stored.
        try:
            evidence_store_mod.preflight(REPO_ROOT)
        except evidence_store_mod.StoreError as e:
            print(f"run_fmax.py: cannot store evidence: {e}; no fallback to "
                  "committing the bytes (DR-012)", file=sys.stderr)
            return 1

    with tempfile.TemporaryDirectory(prefix=f"sky130-pll-fmax-{record_id}-") as tmp:
        work_dir = Path(tmp)
        netlists = {}
        for m in spec.moduli:
            if m.n not in {c.modulus.n for c in cells}:
                continue
            sch = (manifest_path.parent / m.schematic).resolve()
            try:
                netlists[m.n] = runner_mod.netlist_schematic(
                    pdk, REPO_ROOT / "sim" / "xschemrc", sch, work_dir / f"net{m.n}", REPO_ROOT
                )
            except runner_mod.NetlistError as e:
                print(f"run_fmax.py: {e}", file=sys.stderr)
                return 1

        # Issue #503: same guard the PVT lane runs -- before any probe
        # starts, since a missed --supersedes costs a whole campaign.
        snapshot_text = "".join(
            f"* ---- unpatched netlist for N={n} ----\n{netlists[n]}\n" for n in sorted(netlists)
        )
        analysis_identity = records_guard.fmax_search_identity(spec)
        if args.write:
            try:
                records_guard.check(
                    records_dir=exp_dir / "records",
                    claim=manifest["claim"],
                    matrix_key=records_guard.fmax_matrix_key(
                        cells=cells, subset_reason=args.subset_reason
                    ),
                    netlist_sha=report_mod.sha256_bytes(snapshot_text.encode()),
                    supersedes=args.supersedes,
                    analysis=analysis_identity,
                )
            except records_guard.RecordsGuardError as e:
                print(f"run_fmax.py: {e}", file=sys.stderr)
                return 1

        if name == fmax_klt.BATCH_EXECUTOR:
            if args.chunk_size < 1:
                print("run_fmax.py: --chunk-size must be >= 1", file=sys.stderr)
                return 1
            backend = fmax_klt.KltBatchBackend(
                spec=spec, manifest=manifest, work_dir=work_dir,
                cache_dir=Path(args.klt_cache) if args.klt_cache else None, log=print,
                max_jobs=args.klt_jobs, chunk_size=args.chunk_size,
                repo_root=REPO_ROOT,
            )
            try:
                backend.preflight()
            except fmax_klt.KltBatchError as e:
                print(f"run_fmax.py: {e}", file=sys.stderr)
                return 1
        else:
            backend = executor_mod.build(name, pdk=pdk, spiceinit=spiceinit, jobs=jobs,
                                         manifest=manifest, log=print)

        try:
            if args.probe_mhz is not None:
                freq = args.probe_mhz * 1e6
                cell = cells[0]
                run_batch([(cell, 0, freq)], manifest=manifest, spec=spec,
                          netlists=netlists, work_dir=work_dir, backend=backend,
                          jobs=1, stage_no=0, log=print)
                return 0
            run_campaign(cells, grid_hz, manifest=manifest, spec=spec,
                         netlists=netlists, work_dir=work_dir, backend=backend,
                         jobs=jobs, log=print)
        except fmax_klt.KltBatchError as e:
            print(f"run_fmax.py: {e}", file=sys.stderr)
            return 1

        results = []
        for c in cells:
            b = fmax_mod.fmax_bracket(c.observed, grid_hz)
            results.append({"n": c.modulus.n, "corner": c.point.corner,
                            "temp_c": c.point.temp_c, "supply_v": c.point.supply_v,
                            "boundary": b,
                            "mandatory": fmax_mod.mandatory_results(c.observed, grid_hz, spec)})
            print(f"fmax: {c.key}: {b.status}: {b.detail}")
            for f, st in results[-1]["mandatory"].items():
                print(f"fmax: {c.key}: mandatory {f / 1e6:g} MHz: {st or 'NOT RUN'}")
        probes = [p for c in cells for p in c.probes]
        if not args.write:
            return 0

        # Evidence is staged in the git-ignored scratch tree (sim/build/), stored
        # through the artifact store, and only its manifest and the record land
        # in git (DR-012). The record cites the logical sim/<slug>/... names.
        scratch = exp_dir.parent / "build" / slug / record_id
        scratch.mkdir(parents=True, exist_ok=True)
        snapshot = scratch.parent / f"{record_id}.spice"
        snapshot.write_text(snapshot_text)
        corners_dir = scratch
        stage_probe_logs(probes, work_dir, corners_dir)
        (corners_dir / "probes.json").write_text(json.dumps(probes, indent=1, sort_keys=True) + "\n")
        note = None
        if name == fmax_klt.BATCH_EXECUTOR:
            backend.export_jobs(corners_dir / "jobs")
            note = fmax_klt.execution_note(backend.provenance())
        text = fmax_report.render(
            record_id=record_id, slug=slug, manifest=manifest, spec=spec, pdk=pdk,
            tool_versions=pdk_mod.tool_versions(), repo_root=REPO_ROOT,
            netlist_snapshot=snapshot, cells=results, probe_count=len(probes),
            subset_reason=args.subset_reason, supersedes=args.supersedes,
            execution_note=note, analysis_identity=analysis_identity,
        )
        try:
            evidence_store_mod.store_files(
                evidence_store_mod.stage_files(corners_dir, f"sim/{slug}/corners/{record_id}")
                + [(snapshot, f"sim/{slug}/netlist-snapshots/{record_id}.spice")],
                repo_root=REPO_ROOT, bench=slug, rid=record_id,
                summary_text=text, summary_path=record_path,
            )
        except evidence_store_mod.StoreError as e:
            print(f"run_fmax.py: evidence NOT stored, no record written: {e}. The run's "
                  f"bytes are kept in {scratch}; nothing was committed (DR-012, no "
                  "fallback to committing bytes)", file=sys.stderr)
            return 1
        print(f"run_fmax.py: wrote {record_path}")
        verdict, detail = fmax_report.overall(results)
        print(f"run_fmax.py: overall {verdict} ({detail})")
        return 0 if verdict == "PASS" else 2


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("experiment", help="experiment slug (e.g. divider-fmax) or manifest path")
    p.add_argument("--dry-run", action="store_true", help="print the plan; no PDK, no simulation")
    p.add_argument("--no-write", dest="write", action="store_false", default=True)
    p.add_argument("--moduli", help="comma-separated N subset")
    p.add_argument("--corners")
    p.add_argument("--temps")
    p.add_argument("--supply-tol", type=float)
    p.add_argument("--subset-reason")
    p.add_argument("--supersedes", help="record-id this run's record supersedes, or a "
                    "comma-separated list when it re-measures several records of the "
                    "campaign (each must exist in the experiment's records/)")
    p.add_argument("--executor", choices=executor_mod.EXECUTORS,
                   help="default: the manifest's, else local. `batch` submits through "
                        "`klt sim --backend batch` (S3 job contract)")
    p.add_argument("--klt-jobs", type=int, default=2,
                   help="concurrent `klt sim` submissions for the batch executor (default 2)")
    p.add_argument("--klt-cache", help="directory for per-job requests/reports of the batch "
                   "executor; re-running with the same directory reuses collected reports")
    p.add_argument("--klt-handoff", metavar="TAR.GZ",
                   help="with --klt-cache: archive the cache's receipt-bearing groups (each "
                        "group's request, netlist and klt submit receipt; no reports) for "
                        "another host's --klt-cache, and exit -- no PDK, netlist or fleet")
    p.add_argument("--chunk-size", type=int, default=4,
                   help="DUT copies per batch job group (default 4). Lower it for moduli whose "
                        "slowest probes exceed the fleet's whole-job ceiling: a group's job dies "
                        "at the ceiling and every probe in it is lost (#244 measured N=25 chunk 0 "
                        "dying at 3600 s; --chunk-size 2 fits)")
    p.add_argument("-j", "--jobs", type=int, default=1, help=f"local workers (capped at {MAX_JOBS})")
    p.add_argument("--max-local-probes", type=int, default=1,
                   help="most probes this host may simulate itself (default 1)")
    p.add_argument("--probe-mhz", type=float, help="run ONE probe at this CLK frequency locally; no record")
    p.add_argument("--allow-pdk-mismatch", action="store_true")
    return p


def main(argv=None) -> int:
    return cmd(build_parser().parse_args(argv))
