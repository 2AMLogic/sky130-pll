"""`klt sim` `decks[]` batch route for the `cp` campaign (issue #290) and the
transient `measure` campaigns, e.g. `pll-lock` / `loop-ripple` (issue #365).

A transient `measure` manifest takes the same route: its patched deck (the
manifest-owned `tran` window plus `wrdata` dumps) ships as one `decks[]` entry
and the `<corner_id>-pointNNN.raw` dumps come back beside the unit.

The `cp` analysis owns its own `.control` block (`cpmeasure.build_cp_control_block`):
an operating point plus one transient per VCTRL x phase-offset coordinate, each
preceded by an `alter` of the PULSE stimulus. `klt sim` corner requests own the
single `.control` block themselves and cannot express that, so this route does
not use corners. It uses a deck-list request: a PVT point's already-patched
netlist ships byte-for-byte as a `decks[]` entry, the fleet runs
`ngspice -b <deck>` on it, and the per-coordinate `wrdata` dumps come back as the
entry's declared `outputs`. The unchanged `cpmeasure` reducer reads them from the
unit's own working directory exactly where a local run would have written them,
and `runner.judge` reads the returned log, so nothing about judging or reducing
differs from the local path.

Sharded `cp` points (issue #625)
--------------------------------

One whole `cp` point in one deck outruns the batch fleet's whole-job ceiling:
135 transients of about a minute each on the fleet is about 2.3 h against a
3600 s ceiling, and a job the fleet kills at the ceiling returns *every* unit
as `batch_job_timeout` and recovers nothing. The batch route therefore runs a
`cp` point as **several shard decks of one job**: the point's transients, in
execution order, are cut into contiguous shards of at most
`transients_per_shard` (the operating point rides in the first shard, the
finer-grid diagnostic re-runs in the last), and the shards execute
concurrently on the job instance so the job's wall time fits the ceiling.
Every shard is the point's own patched netlist with only its share of the
`.control` block -- same header, same `save` set, same completion marker --
and every transient keeps its dump name, so the reducer and the judge are
unchanged. Each PVT point is its own `klt sim` request and its own job; the
request states the whole-job wall bound it was sized for
(`batch.job_timeout_s`) and asks `klt` to **refuse**, not warn, a request
that does not fit the fleet's ceiling (`batch.job_ceiling_check: enforce`),
so an oversized request fails before anything is billed. The local path is
untouched: `--executor local` still runs the point as one deck.

Two deliberate differences from the local netlist, both mechanical:

  * The patched netlist carries this host's absolute PDK root in its `.lib`
    line. A deck-list request ships the deck unmodified and leaves `$VAR` and
    PDK-rooted targets to the executing host, so the local root is rewritten to
    `$PDK_ROOT` (which the fleet exports from `models.pdk`) before the deck is
    written. The rewritten deck is what is hashed and recorded.
  * The unit's `.spiceinit` is shipped as a declared input, as the local
    backend writes it beside the netlist.

Failure policy
--------------

A failed or refused batch submit is **never** answered by simulating locally.
Every failure raises :class:`CpBatchError` (or one of its subclasses) carrying
the diagnostic verbatim; the CLI reports it and exits nonzero without writing a
record. A unit that ran and failed (a nonzero ngspice exit, a timeout, a declared
output that never appeared -- in any shard of a `cp` point) is returned to the
unchanged judge as a failed unit.
"""

from __future__ import annotations

import json
import math
import os
import re
import shutil
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

from . import executor as executor_mod
from .klt_submit import is_capacity_refusal, preflight_batch, resolve_klt, submit_with_capacity_retry

#: Executor name accepted by `run_corners.py --executor`.
BATCH_EXECUTOR = "batch"
# `klt sim --wait-for-capacity` seconds passed on every batch submit.
WAIT_FOR_CAPACITY_S = 600

#: Directory (under the unit set's work dir) holding the request, decks and
#: the collected `klt sim` output tree. A sharded `cp` point keeps its own
#: request under `<BATCH_DIR>/<corner_id>/`; a `measure` set shares one.
BATCH_DIR = "batch-cp"
REQUEST_NAME = "request.json"

#: Transient analyses per shard deck of a `cp` point on the batch route
#: (#625). Five makes the 135-transient `pfd-cp` point 27 shards of about
#: five fleet minutes each; the point then finishes in about 20 min on the
#: 8 physical cores of the fleet's smallest `sim` instance, well inside its
#: 3600 s whole-job ceiling. A `run_corners.py --batch-transients-per-shard`
#: override replaces it and is recorded in the record's execution note.
DEFAULT_TRANSIENTS_PER_SHARD = 5

#: Fleet-measured cost of one 3.2 us / 5 ps `pfd-cp` transient, the per-deck
#: model load included: fifteen transients plus an operating point ran in
#: 902 s on a c7i.4xlarge spot runner (klt 0.9.0, ngspice 47; job
#: `klt-sim-b8458ac51413`, 2026-11-30). The stated job bound is estimated
#: from it; it is not a budget.
FLEET_TRANSIENT_S = 60.0
#: Concurrent shard decks the stated job bound assumes. The fleet runs one
#: ngspice per physical core of the job instance (8 on its smallest `sim`
#: instance, 16 on its largest); half the smallest is assumed, so a job on
#: a smaller-than-documented instance still runs inside its stated bound.
ASSUMED_IN_JOB_WORKERS = 4
#: Margin and boot/collection slack applied to the estimated job wall time.
JOB_BOUND_MARGIN = 1.25
JOB_BOUND_SLACK_S = 300
#: A request whose stated bound exceeds the fleet's ceiling is refused by
#: `klt` before any S3 write, instead of the default `warn`, which launches
#: it and bills the whole run until the fleet kills it.
JOB_CEILING_CHECK = "enforce"

#: `klt sim` exit codes that still carry a usable deck-list report: 0 every
#: unit passed, 3 a declared limit failed (none declared here), 4 at least one
#: unit errored or timed out. Any other exit with no report is a submit failure.
_USABLE_EXIT = (0, 3, 4)

_ENGINE_TIMEOUT_EXIT = -1

# The one `.control ... .endc` section the harness injects into a patched
# deck (`runner.patch_netlist`): the xschem netlist of a testbench carries none.
_CONTROL_BLOCK_RE = re.compile(r"^\.control\n.*?^\.endc\n", re.S | re.M)


class CpBatchError(RuntimeError):
    """The batch route could not produce evidence. The message carries the
    diagnostic verbatim for the PR/issue; nothing ran locally."""


class DecksUnsupported(CpBatchError):
    """The installed `klt` does not accept a `decks[]` request."""


def batch_requested(environ: dict | None = None) -> bool:
    """True on a host whose daemon exports `KLT_SIM_BACKEND=batch`."""
    environ = os.environ if environ is None else environ
    return (environ.get("KLT_SIM_BACKEND") or "").strip().lower() == "batch"


# --------------------------------------------------------------------------- #
# deck + request
# --------------------------------------------------------------------------- #


def reroot_pdk(netlist_text: str, local_pdk_root: str) -> str:
    """Replace this host's PDK root with `$PDK_ROOT` so the executing host
    resolves the model library itself. Pure and reversible textually."""
    root = str(local_pdk_root).rstrip("/")
    if not root:
        return netlist_text
    return netlist_text.replace(root, "$PDK_ROOT")


def unit_outputs(spec, corner_id: str) -> list:
    """The dump files a unit's control block promises, as declared outputs.

    `spec` is a `cp` block (`cpmeasure.CpSpec`) or a transient `measure` block
    (`measure.MeasureSpec`, issue #365); both name their dumps
    `<corner_id>-<name>` through their own `waveform_names`."""
    from . import cpmeasure as cp_mod
    from . import measure as measure_mod

    names = cp_mod.waveform_names if isinstance(spec, cp_mod.CpSpec) else measure_mod.waveform_names
    return names(spec, f"{corner_id}-")


def build_request(units, *, pdk_variant: str, outputs_for, timeout_s: int,
                   max_workers: int | None, deck_name_for=lambda u: f"{u.corner_id}.spice",
                   spiceinit_name: str = ".spiceinit", job_timeout_s: int | None = None,
                   job_ceiling_check: str | None = None) -> dict:
    """The `klt sim` deck-list request: one `decks[]` entry per unit.

    Deck and input paths are relative to the request file. No corner fields
    are present (a deck-list request must not carry them).

    `max_workers` is omitted when `None`, which leaves the worker pool to the
    executing host (the fleet's job command then runs one ngspice per
    physical core). `job_timeout_s` states the whole-job wall bound and
    `job_ceiling_check` what `klt` does with a request that does not fit the
    fleet's ceiling; both are `None` for a `measure` set."""
    options = {"timeout_s": timeout_s}
    if max_workers is not None:
        options["max_workers"] = max_workers
    batch = {"runner_version_check": "warn"}
    if job_timeout_s is not None:
        batch["job_timeout_s"] = job_timeout_s
    if job_ceiling_check is not None:
        batch["job_ceiling_check"] = job_ceiling_check
    return {
        "engine": "ngspice",
        "backend": "batch",
        "models": {"pdk": pdk_variant},
        "decks": [
            {
                "id": u.corner_id,
                "deck": deck_name_for(u),
                "inputs": [{"path": spiceinit_name, "name": ".spiceinit"}],
                "outputs": list(outputs_for(u)),
                "timeout_s": u.timeout_s,
            }
            for u in units
        ],
        "options": options,
        # The fleet runner image may pin an older klt than the client; the
        # request uses only the deck-list contract, so skew is warned, not enforced.
        "batch": batch,
    }


# --------------------------------------------------------------------------- #
# shards of a cp point
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class CpShard:
    """One shard deck of a PVT point: a contiguous run of its main-grid
    transients in execution order, plus (first shard) the operating point
    and (last shard) the finer-grid diagnostic re-runs."""

    index: int
    coordinates: tuple  # (vi, pj) pairs, execution order
    include_op: bool
    include_diagnostic: bool

    @property
    def deck_suffix(self) -> str:
        """Appended to the point's corner id: the shard's `decks[]` id."""
        return f"-s{self.index:02d}"

    def control_block(self, spec, vdd: float, prefix: str) -> str:
        from . import cpmeasure as cp_mod

        return cp_mod.build_cp_control_block(
            spec, vdd, prefix, coordinates=self.coordinates,
            include_op=self.include_op, include_diagnostic=self.include_diagnostic,
        )

    def outputs(self, spec, prefix: str) -> list:
        from . import cpmeasure as cp_mod

        return cp_mod.waveform_names(
            spec, prefix, coordinates=self.coordinates,
            include_op=self.include_op, include_diagnostic=self.include_diagnostic,
        )


@dataclass(frozen=True)
class ShardDeck:
    """A shard as `build_request` sees it: a deck-list entry with the point's
    own per-deck timeout."""

    corner_id: str  # the shard's deck id: `<corner_id>-sNN`
    timeout_s: int
    shard: CpShard


def shard_plan(spec, per_shard: int = DEFAULT_TRANSIENTS_PER_SHARD) -> list:
    """Cut one `cp` point's transients into shard decks.

    The main grid's coordinates in execution order are split into contiguous
    runs of at most `per_shard`; the shards partition the grid exactly once.
    The operating point rides in the first shard and the diagnostic re-runs
    in the last, so neither adds a deck of its own."""
    per_shard = int(per_shard)
    if per_shard < 1:
        raise CpBatchError(f"transients per shard must be at least 1, got {per_shard}")
    from . import cpmeasure as cp_mod

    coords = cp_mod.sweep_coordinates(spec)
    chunks = [coords[i:i + per_shard] for i in range(0, len(coords), per_shard)]
    last = len(chunks) - 1
    return [
        CpShard(k, tuple(chunk), include_op=(k == 0), include_diagnostic=(k == last))
        for k, chunk in enumerate(chunks)
    ]


def estimate_job_timeout_s(spec, plan, *, transient_s: float = FLEET_TRANSIENT_S,
                           workers: int = ASSUMED_IN_JOB_WORKERS,
                           margin: float = JOB_BOUND_MARGIN,
                           slack_s: int = JOB_BOUND_SLACK_S) -> int:
    """The stated whole-job wall bound (`batch.job_timeout_s`) of one point's
    shards: the serial cost of its analyses at the fleet-measured
    `transient_s` each (a diagnostic re-runs at twice that for its finer
    step; the operating point counts as one), spread over the `workers` the
    job is assumed to run at once, times `margin`, plus `slack_s` of boot and
    collection. An estimate with margin, never a measurement: a job that
    outruns it is killed whole, exactly as one that outruns the fleet's
    ceiling, and `klt` refuses the request up front when it exceeds that
    ceiling."""
    from . import cpmeasure as cp_mod

    serial = 0.0
    for shard in plan:
        serial += len(shard.coordinates) * transient_s
        if shard.include_op and spec.op_vectors:
            serial += transient_s
        if shard.include_diagnostic:
            serial += 2.0 * len(spec.diagnostic_coordinates()) * transient_s
    at_once = max(1, min(len(plan), int(workers)))
    return int(math.ceil(serial / at_once * margin + slack_s))


def replace_control_block(netlist_text: str, control_block: str) -> str:
    """Swap a patched deck's one `.control ... .endc` section for another,
    leaving every other byte -- the netlisted DUT, the `.lib` section, the
    `.temp`, the `.end` -- as the point's own patch wrote it."""
    found = list(_CONTROL_BLOCK_RE.finditer(netlist_text))
    if len(found) != 1:
        raise CpBatchError(
            f"expected exactly one .control block in the patched netlist, found {len(found)}; "
            "a cp point cannot be sharded")
    m = found[0]
    return netlist_text[:m.start()] + control_block + netlist_text[m.end():]


def supply_v_of(netlist_text: str, supply_pattern: str | None, corner_id: str) -> float:
    """The point's supply voltage, read back from its patched deck through the
    manifest's `supply_pattern` -- the same substitution the local control
    block was built from, so a shard's `alter` lines are byte-identical to
    the whole point's."""
    if not supply_pattern:
        raise CpBatchError(
            f"{corner_id}: the batch route shards a cp point by rebuilding its control "
            "block at the point's supply, which needs the manifest's supply_pattern")
    m = re.search(supply_pattern, netlist_text)
    if not m:
        raise CpBatchError(f"{corner_id}: supply_pattern {supply_pattern!r} matched nothing in the deck")
    try:
        return float(m.group(2))
    except (IndexError, ValueError) as e:
        raise CpBatchError(
            f"{corner_id}: supply_pattern {supply_pattern!r} has no 2nd capture group holding the voltage"
        ) from e


# --------------------------------------------------------------------------- #
# the backend
# --------------------------------------------------------------------------- #


class CpBatchBackend(executor_mod.ExecutionBackend):
    """Runs the unit set through `klt sim` deck-list requests: a `cp` point
    as one job of shard decks each (`stage` submits one request per point),
    a transient `measure` set as one request for the whole set."""

    name = BATCH_EXECUTOR

    def __init__(self, *, pdk, spiceinit: Path, cp_spec=None, measure_spec=None, klt: str | None = None,
                 runner=None, log=print, capacity_retries: int = 30,
                 capacity_wait_s: float = 120.0, sleep=time.sleep,
                 max_workers: int | None = 2, environ: dict | None = None,
                 transients_per_shard: int = DEFAULT_TRANSIENTS_PER_SHARD,
                 supply_pattern: str | None = None):
        self._pdk = pdk
        self._spiceinit = Path(spiceinit)
        # Exactly one analysis spec names the dumps a unit promises.
        self._spec = cp_spec if cp_spec is not None else measure_spec
        if self._spec is None:
            raise CpBatchError("the batch route needs a `cp` or transient `measure` block")
        self._environ = os.environ if environ is None else environ
        self.klt = resolve_klt(klt, environ=self._environ)
        self.runner = runner or subprocess.run  # injectable for tests
        self._log = log
        self.capacity_retries, self.capacity_wait_s = capacity_retries, capacity_wait_s
        self._sleep = sleep
        # `None` leaves the worker pool to the executing host; a `cp` point's
        # shards then run one ngspice per physical core of the job instance
        # instead of an explicit pool that would over-subscribe it.
        self.max_workers = None if max_workers is None else max(1, int(max_workers))
        self.transients_per_shard = int(transients_per_shard)
        self._supply_pattern = supply_pattern
        self._collected: dict = {}
        self.jobs: list = []
        self.job: dict = {}

    @property
    def is_cp(self) -> bool:
        from . import cpmeasure as cp_mod

        return isinstance(self._spec, cp_mod.CpSpec)

    # -- preflight ------------------------------------------------------- #

    def preflight(self) -> None:
        preflight_batch(self.klt, environ=self._environ, error_cls=CpBatchError)

    def klt_version(self) -> str | None:
        try:
            proc = self.runner([self.klt, "--version"], capture_output=True, text=True, timeout=120)
        except (OSError, subprocess.TimeoutExpired):
            return None
        out = ((getattr(proc, "stdout", "") or "") + (getattr(proc, "stderr", "") or "")).strip()
        return out.splitlines()[0] if out else None

    # -- lifecycle ------------------------------------------------------- #

    def stage(self, units) -> None:
        """Submit the unit set to the fleet, or raise.

        Never falls back to a local run: provisioning and capacity problems are
        reported, not routed around. A `cp` point is one request of shard
        decks (one job) per point; a `measure` set is one request."""
        units = list(units)
        if not units:
            return
        from . import runner as runner_mod  # lazy: runner imports executor

        self.preflight()
        # Same clean-slate guard every backend applies before anything could
        # write a unit's artifacts (issue #150): "no dump" must mean no dump.
        for unit in units:
            runner_mod.purge_unit_artifacts(unit.work_dir, unit.corner_id)
        version = self.klt_version()
        if self.is_cp:
            for unit in units:
                self._stage_cp_point(unit, version)
        else:
            self._stage_measure(units, version)
        self.job = _rollup_jobs(self.jobs, unit_count=len(units))

    def _stage_measure(self, units, version) -> None:
        """One deck-list request for the whole `measure` set (issue #365)."""
        bdir = units[0].work_dir / BATCH_DIR
        shutil.rmtree(bdir, ignore_errors=True)
        bdir.mkdir(parents=True, exist_ok=True)
        (bdir / ".spiceinit").write_text(self._spiceinit.read_text())
        local_root = str(self._pdk.pdk_root)
        for unit in units:
            text = reroot_pdk(unit.netlist_text, local_root)
            (bdir / f"{unit.corner_id}.spice").write_text(text)
        timeout_s = max(u.timeout_s for u in units)
        req = build_request(
            units, pdk_variant=self._pdk.variant,
            outputs_for=lambda u: unit_outputs(self._spec, u.corner_id),
            timeout_s=timeout_s, max_workers=self.max_workers,
        )
        (bdir / REQUEST_NAME).write_text(json.dumps(req, indent=1, sort_keys=True) + "\n")
        self._log(f"run_corners.py: submitting {len(units)} cp deck(s) to the batch fleet "
                  f"(klt {version or 'version unknown'})")
        report = self._submit(bdir, timeout_s * len(units) + 3600)
        self._ingest(report, units, bdir)
        # The dumps and logs now live beside each unit (where the reducer and
        # judge read them); the collected tree would only duplicate them.
        shutil.rmtree(bdir / "out", ignore_errors=True)
        self.jobs.append(_job_record(report, version, deck_count=len(units)))

    def _stage_cp_point(self, unit, version) -> None:
        """One point as one request of shard decks: cut its control block into
        shards, ship each as its own deck, state the job's wall bound."""
        spec = self._spec
        prefix = f"{unit.corner_id}-"
        plan = shard_plan(spec, self.transients_per_shard)
        vdd = supply_v_of(unit.netlist_text, self._supply_pattern, unit.corner_id)
        text = reroot_pdk(unit.netlist_text, str(self._pdk.pdk_root))
        bdir = unit.work_dir / BATCH_DIR / unit.corner_id
        shutil.rmtree(bdir, ignore_errors=True)
        bdir.mkdir(parents=True)
        (bdir / ".spiceinit").write_text(self._spiceinit.read_text())
        decks = []
        for shard in plan:
            deck_id = f"{unit.corner_id}{shard.deck_suffix}"
            deck = replace_control_block(text, shard.control_block(spec, vdd, prefix))
            (bdir / f"{deck_id}.spice").write_text(deck)
            decks.append(ShardDeck(corner_id=deck_id, timeout_s=unit.timeout_s, shard=shard))
        job_timeout_s = estimate_job_timeout_s(spec, plan)
        req = build_request(
            decks, pdk_variant=self._pdk.variant,
            outputs_for=lambda d: d.shard.outputs(spec, prefix),
            timeout_s=unit.timeout_s, max_workers=self.max_workers,
            job_timeout_s=job_timeout_s, job_ceiling_check=JOB_CEILING_CHECK,
        )
        (bdir / REQUEST_NAME).write_text(json.dumps(req, indent=1, sort_keys=True) + "\n")
        self._log(f"run_corners.py: submitting {unit.corner_id} to the batch fleet as "
                  f"{len(plan)} shard deck(s) of at most {self.transients_per_shard} transient(s) "
                  f"(klt {version or 'version unknown'})")
        report = self._submit(bdir, job_timeout_s + WAIT_FOR_CAPACITY_S + 3600)
        self._ingest_cp_point(report, unit, bdir, plan)
        shutil.rmtree(bdir / "out", ignore_errors=True)
        self.jobs.append(_job_record(
            report, version, deck_count=len(plan), sharding={
                "shards_per_point": len(plan),
                "transients_per_shard": self.transients_per_shard,
                "transient_count": len(spec.vctrl_fractions) * len(spec.phase_offsets_s),
                "job_timeout_s": job_timeout_s,
            },
        ))

    def _submit(self, bdir: Path, wall_s: int) -> dict:
        cmd = [self.klt, "sim", str(bdir / REQUEST_NAME), "-o", str(bdir / "out"),
                "--backend", "batch", "--format", "json",
                # Fleet is vCPU-budgeted: wait inside klt for capacity instead of
                # failing the step (host rule: every batch `klt sim` passes this).
                "--wait-for-capacity", str(WAIT_FOR_CAPACITY_S)]
        try:
            proc, attempt = submit_with_capacity_retry(
                cmd, runner=self.runner, timeout=wall_s + 1800, usable_exit=_USABLE_EXIT,
                retries=self.capacity_retries, wait_s=self.capacity_wait_s,
                sleep=self._sleep, log=self._log, label="run_corners.py")
        except (OSError, subprocess.TimeoutExpired) as e:
            raise CpBatchError(f"klt sim did not complete: {e}") from e
        text = (proc.stdout or "") + (proc.stderr or "")
        (bdir / "stderr.log").write_text(proc.stderr or "")
        try:
            report = json.loads(proc.stdout)
        except (ValueError, TypeError):
            report = None
        if not isinstance(report, dict):
            if proc.returncode not in _USABLE_EXIT and is_capacity_refusal(text):
                raise CpBatchError(
                    f"fleet refused the job for capacity after {attempt} retries: "
                    f"{text.strip()[-1500:]}")
            if _looks_like_decks_unsupported(text):
                raise DecksUnsupported(
                    "the installed klt does not accept a decks[] request: "
                    f"{text.strip()[-1500:]}")
            raise CpBatchError(
                f"klt sim exit {proc.returncode} with no JSON report: {text.strip()[-1500:]}")
        (bdir / "report.json").write_text(json.dumps(report, indent=1, sort_keys=True) + "\n")
        error = report.get("error")
        if isinstance(error, dict) and not isinstance(report.get("units"), list):
            # klt's own error envelope: a request it refused before any launch
            # (an over-ceiling stated bound under `enforce`, an invalid knob),
            # named by its machine-readable code rather than misread as a
            # deck-list report.
            raise _error_for_envelope(error)
        if report.get("mode") != "decks" or not isinstance(report.get("units"), list):
            # A klt that predates deck-list requests reads this as a corner
            # request and refuses (or reports corners); either way it is not a
            # deck-list report and must not be read as evidence.
            raise DecksUnsupported(
                "klt sim returned a report that is not a deck-list report "
                f"(mode={report.get('mode')!r}): {json.dumps(report.get('error', report))[:1500]}")
        if proc.returncode not in _USABLE_EXIT:
            raise CpBatchError(
                f"klt sim exit {proc.returncode}: {json.dumps(report.get('error', report))[:1500]}")
        return report

    def _ingest(self, report: dict, units, bdir: Path) -> None:
        """Turn each reported unit into the outcome the judge reads, copying its
        returned dumps into the unit's own work dir for the reducer."""
        by_id = {u.get("id"): u for u in report["units"]}
        out_root = Path(report.get("outdir") or (bdir / "out"))
        for unit in units:
            entry = by_id.get(unit.corner_id)
            if entry is None:
                raise CpBatchError(f"{unit.corner_id}: unit missing from the deck-list report")
            _check_entry(unit.corner_id, entry)
            udir = out_root / unit.corner_id
            log_text = _read_stream(udir, entry.get("stdout")) + _read_stream(udir, entry.get("stderr"))
            unit.log_path.write_text(log_text)
            unit.spice_path.write_text((bdir / f"{unit.corner_id}.spice").read_text())
            missing = set(entry.get("missing_outputs") or [])
            for name in unit_outputs(self._spec, unit.corner_id):
                src = udir / name
                if name not in missing and src.is_file():
                    shutil.copy2(src, unit.work_dir / name)
            if missing:
                # The reducer also fails the unit on an absent dump; naming the
                # report's own missing_outputs keeps the reason attributable.
                log_text += f"\nklt deck-list report: missing_outputs: {sorted(missing)}\n"
                unit.log_path.write_text(log_text)
            self._collected[unit.corner_id] = executor_mod.NgspiceOutcome(
                corner_id=unit.corner_id, returncode=_exit_code(entry), log_text=log_text,
                log_path=unit.log_path, spice_path=unit.spice_path,
                timed_out=bool(entry.get("timed_out")),
            )

    def _ingest_cp_point(self, report: dict, unit, bdir: Path, plan) -> None:
        """Map a point's shard entries back to its one unit: every shard's
        returned dumps land beside the unit under their own names, its
        streams are concatenated (shard by shard, in order) into the unit's
        log, and any shard's nonzero exit, timeout or missing declared output
        is the unit's failure. The unit's `.spice` is the whole point's deck
        the shards were cut from."""
        by_id = {u.get("id"): u for u in report["units"]}
        out_root = Path(report.get("outdir") or (bdir / "out"))
        prefix = f"{unit.corner_id}-"
        logs, missing_all, returncodes = [], set(), []
        timed_out = False
        for shard in plan:
            deck_id = f"{unit.corner_id}{shard.deck_suffix}"
            entry = by_id.get(deck_id)
            if entry is None:
                raise CpBatchError(f"{deck_id}: shard missing from the deck-list report")
            _check_entry(deck_id, entry)
            udir = out_root / deck_id
            logs.append(f"===== {deck_id} =====\n"
                        + _read_stream(udir, entry.get("stdout"))
                        + _read_stream(udir, entry.get("stderr")))
            missing = set(entry.get("missing_outputs") or [])
            for name in shard.outputs(self._spec, prefix):
                src = udir / name
                if name not in missing and src.is_file():
                    shutil.copy2(src, unit.work_dir / name)
                else:
                    missing_all.add(name)
            timed_out = timed_out or bool(entry.get("timed_out"))
            returncodes.append(_exit_code(entry))
        log_text = "\n".join(logs)
        if missing_all:
            log_text += f"\nklt deck-list report: missing_outputs: {sorted(missing_all)}\n"
        unit.log_path.write_text(log_text)
        unit.spice_path.write_text(reroot_pdk(unit.netlist_text, str(self._pdk.pdk_root)))
        rc = next((r for r in returncodes if r != 0), 0)
        self._collected[unit.corner_id] = executor_mod.NgspiceOutcome(
            corner_id=unit.corner_id, returncode=_ENGINE_TIMEOUT_EXIT if timed_out else rc,
            log_text=log_text, log_path=unit.log_path, spice_path=unit.spice_path,
            timed_out=timed_out,
        )

    def execute(self, unit: executor_mod.NgspiceUnit) -> executor_mod.NgspiceOutcome:
        outcome = self._collected.get(unit.corner_id)
        if outcome is None:
            # Never a local run: a unit the staged job did not cover is a bug
            # or a resumed set that was not staged, not something to simulate here.
            raise CpBatchError(
                f"{unit.corner_id}: no batch result was staged for this unit; "
                "refusing to run it locally")
        return outcome

    def provenance(self) -> dict:
        return {"executor": BATCH_EXECUTOR, "job": dict(self.job)}


def _check_entry(label: str, entry: dict) -> None:
    """Raise on a job-level `batch_*` diagnostic of one deck-list entry: the
    job produced no result for it, which is a failed submit, not a unit the
    judge could read."""
    diags = entry.get("diagnostics") or []
    job_level = [d for d in diags if str(d.get("code", "")).startswith("batch_")]
    if any("missing required field: netlist" in str(d.get("message", "")) for d in job_level):
        # The client accepted the deck-list request, but the fleet runner's
        # own (older) klt read it as a corner request and refused it.
        raise DecksUnsupported(
            f"{label}: the batch fleet runner's klt does not accept a decks[] "
            "request (it asked for a corner `netlist`): "
            + "; ".join(sorted({str(d.get("message", "")) for d in job_level})))
    if job_level:
        raise CpBatchError(
            f"{label}: batch job produced no result: "
            + "; ".join(sorted({f"{d.get('code')}: {d.get('message', '')}" for d in job_level})))


def _exit_code(entry: dict) -> int:
    if entry.get("timed_out"):
        return _ENGINE_TIMEOUT_EXIT
    exit_code = entry.get("exit_code")
    return 1 if exit_code is None else int(exit_code)


def _error_for_envelope(error: dict) -> CpBatchError:
    code = str(error.get("code") or "")
    message = str(error.get("message", "")).strip()
    if code == "batch_runner_lacks_decks":
        return DecksUnsupported(f"klt refused the request: {code}: {message}")
    return CpBatchError(f"klt refused the request: {code or 'error'}: {message}")


def _job_record(report: dict, version, *, deck_count: int, sharding: dict | None = None) -> dict:
    """One request's execution facts, as the record's execution note and the
    provenance read them."""
    env = report.get("environment") or {}
    remote = env.get("remote") or {}
    job = {
        "job_id": remote.get("job_id"),
        "instance_type": remote.get("instance_type"),
        "lifecycle": remote.get("lifecycle"),
        "runner_klt_version": remote.get("runner_klt_version"),
        "client_klt_version": remote.get("client_klt_version") or version,
        "installed_klt_version": version,
        "engine_version": env.get("engine_version"),
        "deck_count": deck_count,
        "dir": BATCH_DIR,
    }
    if sharding is not None:
        durations = sorted(
            float(u["duration_s"]) for u in report.get("units", []) if u.get("duration_s") is not None
        )
        job["sharding"] = {
            **sharding,
            "max_workers": env.get("max_workers"),
            "job_ceiling": remote.get("job_ceiling"),
            "shard_duration_s": (
                {"min": durations[0], "max": durations[-1], "sum": math.fsum(durations)}
                if durations else None
            ),
        }
    return job


def _rollup_jobs(jobs: list, *, unit_count: int) -> dict:
    """The set's execution facts from its per-request records: the single
    job's fields verbatim when there was one request, the roll-ups otherwise."""
    if not jobs:
        return {}
    one = len(jobs) == 1
    first = jobs[0]
    ids = [j["job_id"] for j in jobs if j.get("job_id")]
    types = sorted({j["instance_type"] for j in jobs if j.get("instance_type")})
    cycles = sorted({j["lifecycle"] for j in jobs if j.get("lifecycle")})
    rollup = {
        "job_id": ids[0] if one else None,
        "job_ids": ids,
        "instance_type": first["instance_type"] if one else None,
        "instance_types": types,
        "lifecycle": first["lifecycle"] if one else None,
        "lifecycles": cycles,
        "runner_klt_version": first["runner_klt_version"],
        "client_klt_version": first["client_klt_version"],
        "installed_klt_version": first["installed_klt_version"],
        "engine_version": first["engine_version"],
        "unit_count": unit_count,
        "deck_count": sum(j["deck_count"] for j in jobs),
        "job_count": len(jobs),
        "dir": BATCH_DIR,
    }
    sharding = first.get("sharding")
    if sharding is not None:
        durations = [j["sharding"].get("shard_duration_s") for j in jobs]
        durations = [d for d in durations if d]
        workers = sorted({
            j["sharding"].get("max_workers") for j in jobs if j["sharding"].get("max_workers") is not None
        })
        rollup["sharding"] = {
            **{k: v for k, v in sharding.items() if k not in ("shard_duration_s", "max_workers")},
            "max_workers": workers,
            "shard_duration_s": (
                {"min": min(d["min"] for d in durations), "max": max(d["max"] for d in durations),
                 "sum": math.fsum(d["sum"] for d in durations)}
                if durations else None
            ),
        }
    return rollup


def _read_stream(udir: Path, rel) -> str:
    if not rel:
        return ""
    p = Path(rel)
    cand = p if p.is_absolute() else udir.parent / p
    try:
        return cand.read_bytes().decode("utf-8", errors="replace")
    except OSError:
        return ""


def _looks_like_decks_unsupported(text: str) -> bool:
    low = text.lower()
    return "decks" in low and ("unknown" in low or "unsupported" in low or "unrecognized" in low
                               or "netlist" in low)


def execution_note(prov: dict) -> str:
    job = prov.get("job") or {}
    ids = job.get("job_ids") or ([job["job_id"]] if job.get("job_id") else [])
    identity = (
        f"job_id: `{ids[0]}`, instance_type: `{job.get('instance_type')}`, "
        f"lifecycle: `{job.get('lifecycle')}`, "
        if job.get("job_id")
        else (f"{len(ids)} job(s), job_ids: " + ", ".join(f"`{i}`" for i in ids) + ", "
              + f"instance types: {', '.join(job.get('instance_types') or [])}, "
              + f"lifecycles: {', '.join(job.get('lifecycles') or [])}, ")
    )
    versions = (
        f"ngspice {job.get('engine_version')}, "
        f"runner klt {job.get('runner_klt_version')} / client klt {job.get('client_klt_version')} "
        f"(installed `klt --version`: {job.get('installed_klt_version')}). "
    )
    sharding = job.get("sharding")
    n_jobs = int(job.get("job_count", 1) or 1)
    jobs_phrase = "one job" if n_jobs == 1 else f"{n_jobs} job(s)"
    if not sharding:
        return (
            "executor: `batch` (`klt sim --backend batch`, `decks[]` deck-list request, S3 job "
            f"contract), {job.get('deck_count', job.get('unit_count', '?'))} deck(s) in "
            f"{jobs_phrase}, " + identity + versions +
            "Each PVT point is one caller-composed deck run byte-for-byte as `ngspice -b` on the "
            "fleet; the only difference from the local netlist is this host's absolute PDK root "
            "rewritten to `$PDK_ROOT`, which the fleet resolves from its own image (the model "
            "identity is the image's, not the local pinned install). The returned dump files are "
            "reduced and the returned log judged by exactly the code a local unit uses."
        )
    n = sharding.get("transients_per_shard")
    workers = sharding.get("max_workers") or []
    durations = sharding.get("shard_duration_s") or {}
    return (
        "executor: `batch` (`klt sim --backend batch`, `decks[]` deck-list request, S3 job "
        f"contract), {job.get('deck_count', '?')} deck(s) in {jobs_phrase}, "
        + identity + versions +
        f"Each PVT point runs as {sharding.get('shards_per_point')} shard decks in one job: its "
        f"{sharding.get('transient_count')} transients, in execution order, cut into contiguous "
        f"shards of at most {n} (`--batch-transients-per-shard`), the operating point in the first "
        "and the finer-grid diagnostic re-runs in the last. Each shard is the point's own patched "
        "netlist with only its share of the `.control` block -- same header, `save` set and "
        "completion marker -- and every transient keeps its dump name, so the returned files are "
        "reduced and judged by exactly the code a local unit uses. The request states a "
        f"{sharding.get('job_timeout_s')} s whole-job bound (an estimate: "
        f"{FLEET_TRANSIENT_S:g} s per transient, the fleet-measured cost, over "
        f"{ASSUMED_IN_JOB_WORKERS} concurrent decks, x{JOB_BOUND_MARGIN:g} plus "
        f"{JOB_BOUND_SLACK_S} s) and sets `batch.job_ceiling_check` to `{JOB_CEILING_CHECK}`, so "
        "a request that does not fit the fleet's whole-job ceiling is refused before it is "
        "billed. `options.max_workers` is left to the fleet, which runs one ngspice per physical "
        f"core of the job instance (the report shows {', '.join(str(w) for w in workers) or 'no'} "
        "worker(s)); shard duration "
        + (f"min {durations['min']:.0f} s / max {durations['max']:.0f} s, {durations['sum']:.0f} s "
           "of engine time in all." if durations else "not reported.")
        + " The only difference from the local netlist is this host's absolute PDK root rewritten "
        "to `$PDK_ROOT`, which the fleet resolves from its own image (the model identity is the "
        "image's, not the local pinned install)."
    )
