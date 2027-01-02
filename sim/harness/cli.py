"""Command-line entry point. See sim/run_corners.py and sim/harness/README.md."""

from __future__ import annotations

import argparse
import concurrent.futures
import contextlib
import fcntl
import json
import os
import sys
import tempfile
import threading
from pathlib import Path

from . import acmeasure as ac_mod
from . import checkpoint as checkpoint_mod
from . import corners as corners_mod
from . import cpmeasure as cp_mod
from . import cp_klt as cp_klt_mod
from . import evidence_store as evidence_store_mod
from . import executor as executor_mod
from . import measure as measure_mod
from . import montecarlo as mc_mod
from . import pdk as pdk_mod
from . import records_guard
from . import report as report_mod
from . import runner as runner_mod
from . import staging as staging_mod

REPO_ROOT = Path(__file__).resolve().parents[2]


def _find_manifest(slug_or_path: str) -> Path:
    direct = Path(slug_or_path)
    if direct.is_dir() and (direct / "tb.json").is_file():
        return direct / "tb.json"
    candidate = REPO_ROOT / "sim" / slug_or_path / "testbench" / "tb.json"
    if candidate.is_file():
        return candidate
    raise SystemExit(f"no manifest found for {slug_or_path!r} (looked at {candidate})")


def _list_experiments() -> list[str]:
    sim_dir = REPO_ROOT / "sim"
    slugs = []
    for tb_json in sorted(sim_dir.glob("*/testbench/tb.json")):
        slugs.append(tb_json.parent.parent.name)
    return slugs


def cmd_check_env(args: argparse.Namespace) -> int:
    ok = True
    try:
        pdk = pdk_mod.resolve(REPO_ROOT)
        print(f"PDK: OK -- {pdk.variant} at {pdk.variant_dir}")
        if pdk.commit_mismatch:
            print(
                f"  WARNING: resolved commit {pdk.resolved_commit} != "
                f"pinned {pdk.pinned_commit}"
            )
    except pdk_mod.PdkNotFoundError as e:
        print(f"PDK: MISSING -- {e}")
        ok = False

    versions = pdk_mod.tool_versions()
    for tool, version in versions.items():
        if version:
            print(f"{tool}: {version}")
        else:
            print(f"{tool}: NOT FOUND")
            ok = False

    return 0 if ok else 1


def cmd_print_env(args: argparse.Namespace) -> int:
    try:
        pdk = pdk_mod.resolve(REPO_ROOT)
    except pdk_mod.PdkNotFoundError as e:
        print(f"echo 'run_corners.py --print-env: {e}' >&2", file=sys.stderr)
        return 1
    print(f"export PDK_ROOT={pdk.pdk_root}")
    print(f"export PDK={pdk.variant}")
    print(f"export SKY130_MODEL_LIB={pdk.ngspice_lib}")
    print(f"export XSCHEM_RCFILE={REPO_ROOT / 'sim' / 'xschemrc'}")
    return 0


def cmd_list(args: argparse.Namespace) -> int:
    for slug in _list_experiments():
        print(slug)
    return 0


@contextlib.contextmanager
def _corners_dir(write: bool, exp_dir: Path, record_id: str, staging=None):
    """Where per-corner .spice/.log artifacts go for this run.

    When writing evidence, this is the work directory `staging` names: the
    git-ignored scratch tree sim/build/<slug>/<record-id>/, or -- when
    `staging` says this checkout is one another process can delete under a
    running campaign -- a staging directory outside every checkout (issue
    #212, sim/harness/staging.py). Either way the artifacts are put in the
    artifact store when the record is written (DR-012), not copied into the
    checkout. With no `staging` at all it is the in-tree
    sim/<slug>/corners/<record-id>/ path.
    When --no-write (which sim/selftest.sh --require-pdk passes unless
    --record is given), it is a real temp directory that is cleaned up on
    exit -- otherwise every non-recording run (which still has to netlist and
    simulate for real) would leave an orphaned, record-less
    sim/<slug>/corners/<id>/ directory behind, and neither *.spice nor the
    sim/README.md-mandated un-ignored *.log pattern excludes those from
    `git add -A` by accident.
    """
    if write:
        path = staging.work_dir if staging is not None else exp_dir / "corners" / record_id
        path.mkdir(parents=True, exist_ok=True)
        # Lock the directory itself so the lock never becomes evidence. Each
        # driver opens its own descriptor, released even on interruption.
        fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            yield path
        finally:
            os.close(fd)
    else:
        with tempfile.TemporaryDirectory(prefix=f"sky130-pll-harness-{record_id}-") as tmp:
            yield Path(tmp)


def _parse_list(value: str | None, cast=str):
    if value is None:
        return None
    return [cast(v.strip()) for v in value.split(",") if v.strip()]


def _iter_unit_results(units, *, jobs: int, run_one, announce):
    """Yield `(unit, result)` pairs as they finish, at most `jobs` at a time.

    PVT points and Monte Carlo trials are embarrassingly parallel: each one
    patches its **own** copy of the netlist text, writes its own
    `<corner-id>.spice`, and runs its own `ngspice -b` process whose only
    shared state with its siblings is the work directory they each write
    disjoint, `corner-id`-named files into (see
    `runner.purge_unit_artifacts`). Nothing is mutated in common, so a worker
    pool changes only *when* a unit runs, never *what* it measures.

    Threads, not processes: the cost of a unit is one external simulator
    process, and `subprocess.run` releases the GIL for its whole duration, so
    a thread pool gets the same parallelism as a process pool without having
    to make the manifest/PDK/result objects picklable or fork a netlist copy
    per worker.

    `jobs == 1` runs inline with no pool at all -- the serial path stays
    exactly the code it was, so the default invocation cannot regress on a
    threading bug.

    Results are yielded in **completion** order (so the caller can checkpoint
    a unit the instant it lands); the caller re-orders by the manifest's unit
    list before rendering, which is what keeps a parallel record's row order
    identical to a serial one's.
    """
    if jobs == 1:
        for unit in units:
            announce(unit)
            yield unit, run_one(unit)
        return

    def _work(unit):
        announce(unit)
        return run_one(unit)

    pool = concurrent.futures.ThreadPoolExecutor(max_workers=jobs, thread_name_prefix="sim-unit")
    futures = {pool.submit(_work, unit): unit for unit in units}
    handed_over = set()
    try:
        for future in concurrent.futures.as_completed(futures):
            try:
                result = future.result()
            except BaseException:
                # A failure (or a caller that stops consuming) must not keep
                # dispatching the rest of the grid: cancel everything not yet
                # started. Units already *running* cannot be interrupted
                # (their ngspice processes are external) and are not waited
                # for -- but units that already finished successfully are
                # handed over before the failure propagates, so an
                # interrupted parallel run still checkpoints the work it
                # genuinely completed instead of throwing it away.
                pool.shutdown(wait=False, cancel_futures=True)
                for other in futures:
                    if other in handed_over or not other.done() or other.cancelled():
                        continue
                    if other.exception() is None:
                        handed_over.add(other)
                        yield futures[other], other.result()
                raise
            handed_over.add(future)
            yield futures[future], result
    finally:
        pool.shutdown(wait=False)


def _execution_note(
    *, segments, jobs: int, unit_noun: str, record_id: str, executor_note: str | None = None,
    one_at_a_time: bool = False,
) -> str | None:
    """The record's `**Execution**` bullet, or None for a plain serial run.

    Provenance a reader of the record cannot otherwise reconstruct: whether
    the campaign ran as one uninterrupted pass or was resumed across
    segments, whether points ran concurrently (and how many at a time),
    which repo commit each segment ran at, and (issue #146) which executor
    actually ran the units. Omitted entirely for the single-segment,
    `--jobs 1`, plain-local case so existing records' shape is unchanged.
    `one_at_a_time` is a backend that submits each point as its own job in
    turn, whatever `--jobs` says: the concurrency sentence would be false.
    """
    if len(segments) <= 1 and jobs == 1 and executor_note is None:
        return None
    parts = []
    for i, seg in enumerate(segments, 1):
        commit = (seg.get("repo_commit") or "unknown")[:7]
        parts.append(
            f"segment {i}: started {seg.get('started_utc', 'unknown')} at commit "
            f"`{commit}`, `--jobs {seg.get('jobs', 1)}`"
        )
    note = (
        f"run in {len(segments)} segment(s) ({'; '.join(parts)}). "
        if segments
        else f"run with `--jobs {jobs}`. "
    )
    if len(segments) > 1:
        note += (
            f"An interrupted run was resumed with `--resume {record_id}`: "
            f"{unit_noun} completed in an earlier segment were reloaded verbatim "
            "from this campaign's own `checkpoint.json` rather "
            "than re-simulated. The resume is refused outright unless the "
            "testbench manifest, the netlisted DUT, the resolved PDK build and "
            "the requested point/trial list all match the first segment's, so no "
            "row below comes from a different campaign than any other. "
        )
    if not one_at_a_time and max([seg.get("jobs", 1) for seg in segments] or [jobs]) > 1:
        note += (
            f"Concurrent execution runs several {unit_noun} at once, each in its "
            "own ngspice process against its own patched netlist copy (no shared "
            "mutable state), so verdicts are independent of the order they "
            "finish in. It does share the host between them: a point already "
            "close to its manifest's `timeout_s` budget can be pushed past it by "
            "contention, which is recorded as a failed point exactly as it would "
            "be in a serial run. "
        )
    if executor_note:
        note += executor_note + " "
    return note.strip()


def _executor_note(provenance: dict | None, *, checkpoint=None) -> str | None:
    """The executor sentence of the `**Execution**` bullet for a backend's
    `provenance()`: the batch route's own, the local route's (a point split
    across several ngspice invocations, issue #870), or `None` when the
    backend contributes nothing."""
    if not provenance:
        return None
    if provenance.get("executor") == cp_klt_mod.BATCH_EXECUTOR:
        note = cp_klt_mod.execution_note(provenance)
        if checkpoint is not None:
            missing = checkpoint.results.keys() - checkpoint.jobs.keys()
            if missing:
                return (f"The checkpoint has no batch job details for {len(missing)} restored "
                        f"result(s). {note}").rstrip()
        return note or None
    return executor_mod.local_execution_note(provenance)


def _checkout_gone(
    exc: OSError, staging, record_id: str, args: argparse.Namespace, doing: str
) -> str:
    """What to say when the *checkout* fails under a running campaign.

    The failure this is written for is issue #212's: something removed the
    worktree while the campaign ran, so the next file the harness reads from
    (or writes into) the checkout is not there. Observed both ways -- a unit
    that can no longer read `sim/spiceinit`, and a finished grid whose record
    directory has vanished. Neither is recoverable in-process, but a staged
    campaign's completed units are recoverable, and the message has to say so:
    an operator who sees only an errno has no reason to think anything survived.
    """
    head = f"run_corners.py: {doing} failed against this checkout ({exc})"
    if staging is None:
        return (
            f"{head} -- every completed unit is still in this record's own "
            f"corners/{record_id}/checkpoint.json if that directory survived; see "
            "sim/harness/README.md's \"Staging a campaign's work outside the "
            'checkout" for how to keep a long campaign out of a reapable '
            "worktree in the first place"
        )
    resume = f"python3 sim/run_corners.py {args.experiment} --resume {record_id}"
    return (
        f"{head} -- nothing is lost: every completed unit is in "
        f"{staging.checkpoint_path}, outside this checkout. From a checkout that "
        f"exists, finish the campaign with `{resume}` (add the same --mc/--jobs "
        "flags the run used); the staged units are reloaded, not re-simulated."
    )


def _run_experiment(
    args: argparse.Namespace,
    *,
    unit_noun: str,
    mode: str,
    detect_subset,
    override_error: str,
    build_units,
    run_unit,
    prepare_unit,
    render_record,
) -> int:
    """Shared shape behind `cmd_run` and `cmd_run_mc`: manifest load, PDK
    resolve + commit-mismatch guard, subset-reason gate, netlist-once setup,
    per-unit loop with try/except, and the evidence-record write. Mode
    (PVT points vs. Monte Carlo trials) is supplied entirely via the hook
    parameters below:

    - `unit_noun`: what to call one item of the matrix/trial list in the
      progress and summary lines (e.g. "points" / "trials").
    - `mode`: `"pvt"` or `"mc"` -- part of the checkpoint fingerprint, so a
      `--resume` can never splice Monte Carlo trials into a PVT record.
    - `detect_subset() -> bool`: whether the run's flags narrow the
      manifest's default matrix, derived from `args` alone. Deliberately
      separate from (and evaluated before) `build_units`, so the
      subset-reason gate runs *before* the matrix is built: a run that
      combines an invalid override with a missing `--subset-reason` must
      report the missing reason, not the invalid value. It is a callable
      rather than a precomputed bool so that any flag parsing it does still
      happens after the PDK-resolve guard above, which reports first.
    - `override_error`: the message printed when a subset override is used
      without `--subset-reason` (the two modes word this differently).
    - `build_units(manifest, pdk) -> units`: builds the point/trial list.
      May raise `corners_mod.CornerError` / `mc_mod.McConfigError`, which are
      reported and turned into exit 1.
    - `run_unit(pdk, spiceinit, manifest, netlist_text, unit, corners_dir)`:
      runs one point/trial (`runner_mod.run_point` / `run_mc_trial`). A
      non-`local` executor adds an `execute=` keyword; the `local` path is
      called with exactly the six positional arguments it always was.
    - `prepare_unit(manifest, netlist_text, unit, corners_dir)`: builds one
      `executor.NgspiceUnit` without running it (`runner_mod.prepare_point` /
      `prepare_mc_trial`), so a batch executor can stage the whole set.
    - `render_record(manifest, slug, record_id, pdk, netlist_snapshot, units,
      results, subset_reason, execution_note) -> str`: renders the
      evidence-record markdown (`report_mod.render` / `render_mc`), with
      claim/tool-versions/repo-root/supersedes already bound by the caller.

    Execution model (issue #133): units run `--jobs N` at a time and each
    completed unit is persisted to a checkpoint beside the record, so an
    interrupted campaign resumes with `--resume <record-id>` instead of
    restarting. Both are execution-only: the record is still written in one
    shot, from the full ordered result list, exactly once -- one complete
    record, or (if the run stops early) none at all.
    """
    manifest_path = _find_manifest(args.experiment)
    manifest = json.loads(manifest_path.read_text())
    slug = manifest_path.parent.parent.name
    testbench_dir = manifest_path.parent

    # Fail fast on a missing/malformed `spec_rows` declaration, before the PDK
    # is resolved or a single point runs: every record this harness mints
    # carries the `**Spec row(s)**:` citation measurements/aggregate.py matches
    # on, by construction rather than by an author remembering it (issue #152).
    mc_section = manifest.get("monte_carlo", {}) if mode == "mc" else None
    try:
        report_mod.spec_rows_from_manifest(manifest, section=mc_section)
    except report_mod.SpecRowsError as e:
        print(f"run_corners.py: {manifest_path}: {e}", file=sys.stderr)
        return 1

    try:
        pdk = pdk_mod.resolve(REPO_ROOT)
    except pdk_mod.PdkNotFoundError as e:
        print(f"run_corners.py: {e}", file=sys.stderr)
        return 1
    if pdk.commit_mismatch and not args.allow_pdk_mismatch:
        print(
            f"run_corners.py: resolved PDK commit {pdk.resolved_commit} != "
            f"pinned {pdk.pinned_commit} -- pass --allow-pdk-mismatch to run "
            "anyway (the record will carry the mismatch)",
            file=sys.stderr,
        )
        return 1

    jobs = getattr(args, "jobs", 1)
    jobs = 1 if jobs is None else int(jobs)
    if jobs < 1:
        print("run_corners.py: --jobs must be at least 1", file=sys.stderr)
        return 1
    if getattr(args, "batch_transients_per_shard", None) is not None and args.batch_transients_per_shard < 1:
        print("run_corners.py: --batch-transients-per-shard must be at least 1", file=sys.stderr)
        return 1
    if getattr(args, "batch_in_job_workers", None) is not None and args.batch_in_job_workers < 1:
        print("run_corners.py: --batch-in-job-workers must be at least 1", file=sys.stderr)
        return 1
    try:
        executor_name = executor_mod.resolve_name(
            getattr(args, "executor", None), manifest
        )
    except executor_mod.ExecutorRefused as e:
        print(f"run_corners.py: {e}", file=sys.stderr)
        return 1
    if executor_name not in executor_mod.EXECUTORS:
        print(
            f"run_corners.py: unknown executor {executor_name!r} -- choose one "
            f"of {', '.join(executor_mod.EXECUTORS)} (via --executor or the "
            "manifest's `executor` key)",
            file=sys.stderr,
        )
        return 1
    attach_job_id = getattr(args, "attach", None)
    if attach_job_id is not None:
        attach_job_id = attach_job_id.strip()
        if not attach_job_id:
            # An empty shell variable, say. Read as "no --attach" it would
            # launch the selection it was meant to collect.
            print("run_corners.py: --attach needs a job id, got a blank one; nothing was "
                  "submitted", file=sys.stderr)
            return 1
    if attach_job_id and executor_name != "batch":
        print(
            "run_corners.py: --attach needs --executor batch: it collects a fleet job "
            "an earlier driver submitted, and there is nothing for the local route to "
            "attach to",
            file=sys.stderr,
        )
        return 1
    resume_id = getattr(args, "resume", None)
    if resume_id and not args.write:
        print(
            "run_corners.py: --resume needs this record's real working directory "
            "(sim/<slug>/corners/<record-id>/, or the staging directory it was "
            "run from), which --no-write does not create -- a run that writes no "
            "evidence has nothing to resume",
            file=sys.stderr,
        )
        return 1

    is_subset = detect_subset()
    if is_subset and not args.subset_reason and args.write:
        print(override_error, file=sys.stderr)
        return 1

    try:
        units = build_units(manifest, pdk)
    except (corners_mod.CornerError, mc_mod.McConfigError, measure_mod.MeasureError) as e:
        print(f"run_corners.py: {e}", file=sys.stderr)
        return 1

    schematic = testbench_dir / manifest["schematic"]
    xschemrc = REPO_ROOT / "sim" / "xschemrc"
    spiceinit = REPO_ROOT / "sim" / "spiceinit"

    record_id = resume_id or report_mod.make_record_id(REPO_ROOT)
    exp_dir = manifest_path.parent.parent
    records_dir = exp_dir / "records"
    record_path = records_dir / f"{record_id}.md"
    # Where this campaign's work lives while it runs (issue #212). `None` is
    # the status quo: straight into sim/<slug>/corners/<record-id>/. A
    # checkout something else can delete -- a Loom-managed worktree -- stages
    # outside it instead, so a reap costs the units still running, never the
    # checkpoint that makes the finished ones resumable.
    staging = None
    if args.write:
        # DR-012: evidence bytes go to the artifact store, never to git. Refuse
        # before spending simulation time on a run that could not be stored.
        try:
            evidence_store_mod.preflight(REPO_ROOT)
        except evidence_store_mod.StoreError as e:
            print(f"run_corners.py: cannot store evidence: {e}; no fallback to "
                  "committing the bytes (DR-012)", file=sys.stderr)
            return 1
        try:
            staging = staging_mod.resolve(
                exp_dir=exp_dir,
                slug=slug,
                record_id=record_id,
                explicit=getattr(args, "stage_dir", None),
                disabled=not getattr(args, "stage", True),
                resuming=bool(resume_id),
                scratch_root=exp_dir.parent / "build",
            )
        except staging_mod.StagingError as e:
            print(f"run_corners.py: {e}", file=sys.stderr)
            return 1
        if staging is not None:
            print(
                f"run_corners.py: staging this campaign's work in {staging.work_dir} "
                f"({staging.reason}); its evidence artifacts are stored in the artifact "
                "store when the record is written"
            )

    with contextlib.ExitStack() as stack:
        try:
            corners_dir = stack.enter_context(_corners_dir(args.write, exp_dir, record_id, staging))
        except BlockingIOError:
            print(f"run_corners.py: another driver owns campaign {record_id}", file=sys.stderr)
            return 1
        except OSError as e:
            print(f"run_corners.py: cannot open campaign {record_id}: {e}", file=sys.stderr)
            return 1
        # Check under the lock in case another driver just published the record.
        if args.write and record_path.exists():
            print(
                f"run_corners.py: {record_path} already exists -- sim/README.md's "
                "append-only rule forbids overwriting a record; a re-run mints a new "
                "record id and names this one with --supersedes",
                file=sys.stderr,
            )
            return 1
        print(f"run_corners.py: netlisting {schematic} ...")
        try:
            netlist_text = runner_mod.netlist_schematic(
                pdk, xschemrc, schematic, corners_dir, REPO_ROOT
            )
        except runner_mod.NetlistError as e:
            print(f"run_corners.py: {e}", file=sys.stderr)
            return 1

        # Issue #503: a re-run of an already-recorded claim must not mint a
        # "first record for this claim" without --supersedes. The lock-timing
        # lane has refused that mechanically since its first release; this
        # guard brings the PVT / --mc lane to parity, before any unit runs --
        # the cost of a missed flag is a whole campaign's wall time.
        if args.write:
            subset_reason = args.subset_reason if is_subset else None
            # One value for guard and record (the `subset_reason` discipline):
            # the identity the guard keys on is the identity the renderer
            # stamps into the matrix block, so the two cannot drift.
            analysis = records_guard.measure_analysis_identity(
                measure_mod.MeasureSpec.from_manifest(manifest), units
            )
            if mode == "mc":
                mc_cfg = manifest.get("monte_carlo", {})
                claim = mc_cfg.get(
                    "claim", manifest.get("claim", "(no claim stated in manifest)")
                )
                matrix_key = records_guard.mc_matrix_key(
                    trials=units, subset_reason=subset_reason
                )
            else:
                claim = manifest.get("claim", "(no claim stated in manifest)")
                matrix_key = records_guard.pvt_matrix_key(
                    points=units,
                    manifest_has_supply=manifest.get("supply_pattern") is not None,
                    corner_note=manifest.get("corner_note"),
                    subset_reason=subset_reason,
                )
            try:
                records_guard.check(
                    records_dir=records_dir,
                    claim=claim,
                    matrix_key=matrix_key,
                    netlist_sha=report_mod.sha256_bytes(netlist_text.encode()),
                    supersedes=args.supersedes,
                    analysis=analysis,
                )
            except records_guard.RecordsGuardError as e:
                print(f"run_corners.py: {e}", file=sys.stderr)
                return 1

        # Checkpointing is tied to evidence: a --no-write run produces no
        # record, so there is nothing for a resume to finish.
        ckpt = None
        if args.write:
            fingerprint = checkpoint_mod.fingerprint(
                mode=mode,
                manifest=manifest,
                netlist_text=netlist_text,
                pdk=pdk,
                units=units,
                # So the same DUT netlisted from a *different* checkout of
                # this commit fingerprints identically -- what lets a staged
                # campaign be resumed after its worktree is gone (#212).
                repo_root=REPO_ROOT,
            )
            ckpt_path = corners_dir / checkpoint_mod.CHECKPOINT_NAME
            try:
                if resume_id:
                    ckpt = checkpoint_mod.resume(
                        ckpt_path,
                        record_id=record_id,
                        slug=slug,
                        fp=fingerprint,
                    )
                    ckpt.require_executor(
                        executor_name, batch_staged=(corners_dir / cp_klt_mod.BATCH_DIR).exists()
                    )
                else:
                    ckpt = checkpoint_mod.start(
                        ckpt_path, record_id=record_id, slug=slug, fp=fingerprint
                    )
            except checkpoint_mod.CheckpointError as e:
                print(f"run_corners.py: {e}", file=sys.stderr)
                return 1
            ckpt.begin_segment(
                jobs=jobs,
                repo_commit=report_mod.git_info(REPO_ROOT)["sha"],
                executor=executor_name,
            )
            print(
                f"run_corners.py: record id {record_id} -- an interrupted run can be "
                f"resumed with --resume {record_id}"
            )

        collected = dict(ckpt.results) if ckpt is not None else {}
        pending = [u for u in units if u.corner_id not in collected]
        if collected:
            print(
                f"run_corners.py: resuming {record_id}: {len(collected)}/{len(units)} "
                f"{unit_noun} already complete, running the remaining {len(pending)}"
            )

        position = {u.corner_id: i for i, u in enumerate(units, 1)}
        console = threading.Lock()

        def announce(unit):
            with console:
                print(f"run_corners.py: [{position[unit.corner_id]}/{len(units)}] {unit.corner_id} ...", flush=True)

        # The executor seam (issue #146). `local` is deliberately not just
        # the default but a *different call shape*: it invokes `run_unit`
        # with exactly the arguments it always took, so today's path cannot
        # regress on anything this seam added. Every other backend stages
        # the whole pending set first (provisioning is per-campaign, not
        # per-unit) and then hands each unit's collected outcome back
        # through `execute=`.
        backend = executor_mod.build(
            executor_name,
            pdk=pdk,
            repo_root=REPO_ROOT,
            spiceinit=spiceinit,
            jobs=jobs,
            manifest=manifest,
            log=print,
            transients_per_shard=getattr(args, "batch_transients_per_shard", None),
            in_job_workers=getattr(args, "batch_in_job_workers", None),
            attach_job_id=attach_job_id,
        )
        execute_kwargs: dict = {}
        if executor_name != executor_mod.DEFAULT_EXECUTOR:
            if ckpt is not None:
                backend.restore_jobs(ckpt.jobs)
            if not backend.stages_per_unit:
                try:
                    backend.stage(
                        [
                            prepare_unit(manifest, netlist_text, unit, corners_dir)
                            for unit in pending
                        ]
                    )
                except cp_klt_mod.CpBatchError as e:
                    # A refused or failed batch submit is a failed run, never a
                    # local one (host rule); no record is written.
                    print(f"run_corners.py: batch submit failed: {e}", file=sys.stderr)
                    return 1
            execute_kwargs = {"execute": backend.execute}

        if attach_job_id and backend.stages_per_unit:
            # Each point is a job of its own: collect the one point that job
            # belongs to, and submit none of the others.
            try:
                target = backend.attach_target([u.corner_id for u in pending], corners_dir)
            except cp_klt_mod.CpBatchError as e:
                print(f"run_corners.py: batch attach refused: {e}", file=sys.stderr)
                return 1
            pending = [u for u in pending if u.corner_id == target]

        def run_one(unit):
            if backend.stages_per_unit:
                backend.stage_unit(prepare_unit(manifest, netlist_text, unit, corners_dir))
            try:
                return run_unit(
                    pdk,
                    spiceinit,
                    manifest,
                    netlist_text,
                    unit,
                    corners_dir,
                    **execute_kwargs,
                )
            except runner_mod.NetlistError as e:
                # Keep today's "<corner-id>: <error>" wording even when the
                # failure surfaces from a worker thread.
                raise runner_mod.NetlistError(f"{unit.corner_id}: {e}") from e

        loop_jobs = 1 if backend.stages_per_unit else jobs
        try:
            for unit, result in _iter_unit_results(
                pending, jobs=loop_jobs, run_one=run_one, announce=announce
            ):
                collected[unit.corner_id] = result
                if ckpt is not None:
                    ckpt.record(unit.corner_id, result, job=backend.job_for(unit.corner_id))
                if backend.stages_per_unit:
                    backend.finish_unit(corners_dir, unit.corner_id)
                with console:
                    print(
                        f"  {unit.corner_id}: {'PASS' if result.passed else 'FAIL'}: {result.reason}",
                        flush=True,
                    )
        except cp_klt_mod.CpBatchError as e:
            # A refused or failed batch submit is a failed run, never a
            # local one (host rule); completed earlier points stay in the
            # checkpoint, and no record is written.
            print(f"run_corners.py: batch submit failed: {e}", file=sys.stderr)
            return 1
        except runner_mod.NetlistError as e:
            print(f"run_corners.py: {e}", file=sys.stderr)
            return 1
        except OSError as e:
            # The shape issue #212's incident actually takes while units are
            # still running: the checkout is removed, and the next thing the
            # harness reads out of it (`sim/spiceinit`, the schematic, a
            # waveform dump) is simply gone. Nothing about that is recoverable
            # in-process -- but a staged campaign's completed units are, and a
            # traceback is a bad way to find that out.
            print(_checkout_gone(e, staging, record_id, args, "running a unit"), file=sys.stderr)
            return 1

        missing = [u.corner_id for u in units if u.corner_id not in collected]
        if missing and attach_job_id and backend.stages_per_unit:
            print(
                f"run_corners.py: collected job {attach_job_id}; {len(missing)}/{len(units)} "
                f"{unit_noun} remain and --attach submits nothing. No record written yet: continue "
                f"with --resume {record_id} without --attach",
                file=sys.stderr,
            )
            return 1
        if missing:
            print(
                "run_corners.py: internal error -- no result for "
                f"{', '.join(missing)}; refusing to write a record",
                file=sys.stderr,
            )
            return 1
        # Record row order is the manifest's unit order, never completion
        # order, so a `--jobs N` run's record reads exactly like a serial
        # run's.
        results = [collected[u.corner_id] for u in units]

        failed = [r for r in results if not r.passed]

        if args.write:
            # The snapshot lives beside (not inside) the work directory, in the
            # git-ignored scratch tree; the record only hashes it.
            snapshot_path = corners_dir.parent / f"{record_id}.spice"
            try:
                snapshot_path.write_text(netlist_text)
            except OSError as e:
                print(
                    _checkout_gone(e, staging, record_id, args, "writing this record's artifacts"),
                    file=sys.stderr,
                )
                return 1

            try:
                provenance = backend.provenance()
                if provenance is None and executor_name == executor_mod.DEFAULT_EXECUTOR:
                    # The local route runs each unit through a backend of its
                    # own, so what it ran is read off the units: a point that
                    # is more than one deck (issue #870) says so in the record.
                    provenance = executor_mod.local_provenance(
                        prepare_unit(manifest, netlist_text, unit, corners_dir) for unit in units
                    )
                record_md = render_record(
                    manifest=manifest,
                    slug=slug,
                    record_id=record_id,
                    pdk=pdk,
                    netlist_snapshot=snapshot_path,
                    units=units,
                    results=results,
                    subset_reason=subset_reason,
                    analysis_identity=analysis,
                    execution_note=_execution_note(
                        segments=ckpt.segments if ckpt is not None else [],
                        jobs=jobs,
                        unit_noun=unit_noun,
                        record_id=record_id,
                        one_at_a_time=backend.stages_per_unit,
                        executor_note=_executor_note(provenance, checkpoint=ckpt),
                    ),
                )
                evidence = evidence_store_mod.stage_files(
                    corners_dir,
                    f"sim/{slug}/corners/{record_id}",
                    skip=staging_mod.is_scratch_file,
                ) + [(snapshot_path, f"sim/{slug}/netlist-snapshots/{record_id}.spice")]
                evidence_store_mod.store_files(
                    evidence,
                    repo_root=REPO_ROOT,
                    bench=slug,
                    rid=record_id,
                    summary_text=record_md,
                    summary_path=record_path,
                )
            except evidence_store_mod.StoreError as e:
                print(
                    f"run_corners.py: evidence NOT stored, no record written: {e}. The "
                    f"run's bytes are kept in {corners_dir}; nothing was committed "
                    "(DR-012, no fallback to committing bytes)",
                    file=sys.stderr,
                )
                return 1
            except OSError as e:
                print(
                    _checkout_gone(e, staging, record_id, args, "writing this record"),
                    file=sys.stderr,
                )
                return 1
            print(f"run_corners.py: wrote {record_path}")
            # Only now, with the record on disk, is the campaign finished --
            # so a surviving checkpoint always means "interrupted, no record".
            if ckpt is not None:
                ckpt.discard()
        else:
            print("run_corners.py: --no-write -- no evidence record written")

    print(f"run_corners.py: {len(results) - len(failed)}/{len(results)} {unit_noun} passed")
    return 0 if not failed else 1


def cmd_run(args: argparse.Namespace) -> int:
    def detect_subset():
        return bool(
            _parse_list(args.corners)
            or _parse_list(args.temps, cast=float)
            or args.supply_tol is not None
        )

    def build_units(manifest, pdk):
        # Fail fast on a malformed `measure` / `ac` block rather than at the
        # first point, so a typo in the manifest costs a second, not a corner
        # run.
        runner_mod._analysis_specs(manifest)
        return corners_mod.build_matrix(
            manifest,
            pdk.process_corners,
            corners_override=_parse_list(args.corners),
            temps_override=_parse_list(args.temps, cast=float),
            supply_tol_override=args.supply_tol,
        )

    def render_record(
        *, manifest, slug, record_id, pdk, netlist_snapshot, units, results, subset_reason, execution_note,
        analysis_identity="",
    ):
        return report_mod.render(
            spec=measure_mod.MeasureSpec.from_manifest(manifest),
            ac_spec=ac_mod.AcSpec.from_manifest(manifest),
            cp_spec=cp_mod.CpSpec.from_manifest(manifest),
            manifest_has_supply=manifest.get("supply_pattern") is not None,
            corner_note=manifest.get("corner_note"),
            record_id=record_id,
            slug=slug,
            claim=manifest.get("claim", "(no claim stated in manifest)"),
            spec_rows_line=report_mod.format_spec_rows(
                *report_mod.spec_rows_from_manifest(manifest)
            ),
            pdk=pdk,
            tool_versions=pdk_mod.tool_versions(),
            repo_root=REPO_ROOT,
            netlist_snapshot=netlist_snapshot,
            points=units,
            results=results,
            subset_reason=subset_reason,
            execution_note=execution_note,
            supersedes=args.supersedes,
            methodology_note=manifest.get(
                "methodology_note", "(no methodology_note stated in manifest)"
            ),
            analysis=manifest.get("analysis", "(no analysis stated in manifest)"),
            analysis_identity=analysis_identity,
        )

    return _run_experiment(
        args,
        unit_noun="points",
        mode="pvt",
        detect_subset=detect_subset,
        override_error=(
            "run_corners.py: a corner/temp/supply override needs --subset-reason "
            "to be recorded as evidence (sim/README.md's subset-justification rule)"
        ),
        build_units=build_units,
        run_unit=runner_mod.run_point,
        prepare_unit=runner_mod.prepare_point,
        render_record=render_record,
    )


def cmd_run_mc(args: argparse.Namespace) -> int:
    """Monte Carlo run mode -- see sim/harness/README.md's Monte Carlo
    section and sim/harness/montecarlo.py's module docstring for the
    sampling mechanism. Shares `_run_experiment`'s shape (env resolution,
    netlist once, per-unit run, evidence record) with `cmd_run`, supplying a
    trial matrix instead of a PVT point matrix.
    """

    def detect_subset():
        return any(
            v is not None
            for v in (
                args.mc_corner,
                args.mc_trials,
                args.mc_seed_base,
                args.mc_temp,
                args.mc_supply,
                args.mc_mismatch,
                args.mc_process,
            )
        )

    def build_units(manifest, pdk):
        # A `cp` manifest has no Monte Carlo mode; refuse rather than run it
        # as a plumbing-only check.
        runner_mod._reject_cp_in_monte_carlo(manifest)
        return mc_mod.build_trials(
            manifest,
            pdk.process_corners,
            corner_override=args.mc_corner,
            trials_override=args.mc_trials,
            seed_base_override=args.mc_seed_base,
            temp_override=args.mc_temp,
            supply_override=args.mc_supply,
            mismatch_override=args.mc_mismatch,
            process_override=args.mc_process,
        )

    def render_record(
        *, manifest, slug, record_id, pdk, netlist_snapshot, units, results, subset_reason, execution_note,
        analysis_identity="",
    ):
        mc_cfg = manifest.get("monte_carlo", {})
        claim = mc_cfg.get("claim", manifest.get("claim", "(no claim stated in manifest)"))
        methodology_note = mc_cfg.get(
            "methodology_note",
            manifest.get("methodology_note", "(no methodology_note stated in manifest)"),
        )
        analysis = mc_cfg.get(
            "analysis", manifest.get("analysis", "(no analysis stated in manifest)")
        )
        return report_mod.render_mc(
            record_id=record_id,
            slug=slug,
            claim=claim,
            spec_rows_line=report_mod.format_spec_rows(
                *report_mod.spec_rows_from_manifest(manifest, section=mc_cfg)
            ),
            pdk=pdk,
            tool_versions=pdk_mod.tool_versions(),
            repo_root=REPO_ROOT,
            netlist_snapshot=netlist_snapshot,
            trials=units,
            results=results,
            subset_reason=subset_reason,
            execution_note=execution_note,
            supersedes=args.supersedes,
            methodology_note=methodology_note,
            analysis=analysis,
            spec=measure_mod.MeasureSpec.from_manifest(manifest),
            analysis_identity=analysis_identity,
        )

    return _run_experiment(
        args,
        unit_noun="trials",
        mode="mc",
        detect_subset=detect_subset,
        override_error=(
            "run_corners.py: an --mc-* override needs --subset-reason to be "
            "recorded as evidence (sim/README.md's subset-justification rule)"
        ),
        build_units=build_units,
        run_unit=runner_mod.run_mc_trial,
        prepare_unit=runner_mod.prepare_mc_trial,
        render_record=render_record,
    )


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--check-env", action="store_true", help="check PDK/ngspice/xschem availability and exit")
    p.add_argument("--print-env", action="store_true", help="print `export ...` lines for the resolved PDK")
    p.add_argument("--list", action="store_true", help="list known experiment slugs")
    p.add_argument("experiment", nargs="?", help="experiment slug (e.g. pdk-smoke) or manifest directory")
    p.add_argument("--no-write", dest="write", action="store_false", default=True, help="do not write an evidence record")
    p.add_argument("--corners", help="comma-separated process corner override, e.g. tt,ss")
    p.add_argument("--temps", help="comma-separated temperature override (deg C), e.g. 27")
    p.add_argument("--supply-tol", type=float, help="supply tolerance override (0 = nominal-only point)")
    p.add_argument("--subset-reason", help="required with any override, recorded in the evidence record")
    p.add_argument("--allow-pdk-mismatch", action="store_true", help="run even if the resolved PDK commit != sim/pdk.json's pin")
    p.add_argument(
        "--supersedes",
        help=(
            "record-id this run's record supersedes, or a comma-separated list "
            "when it re-measures several records of the campaign (each must "
            "exist in the experiment's records/)"
        ),
    )
    p.add_argument(
        "-j",
        "--jobs",
        type=int,
        default=1,
        metavar="N",
        help=(
            "run N PVT points (or Monte Carlo trials) concurrently, each in its own "
            "ngspice process; default 1 (serial, today's behaviour). Points are "
            "independent, so this only changes wall-clock time -- but it does share "
            "the host, so keep N at or below the free core count: contention can "
            "push a point past its manifest's own timeout_s budget"
        ),
    )
    p.add_argument(
        "--executor",
        choices=executor_mod.EXECUTORS,
        default=None,
        help=(
            "where each unit's ngspice process runs: `local` (default -- this "
            "host, today's behaviour, stdlib-only) or `batch` (`cp`, transient "
            "`measure`, `ac` and bare-analysis plumbing manifests: `klt sim` "
            "decks[] request(s) on the Spot batch fleet -- a `cp` point as one "
            "job of shard decks per point, a `simxlong` manifest as one job per "
            "point, other manifests as one request per run -- never a local fallback; chosen automatically for a `cp` or "
            "`ac` manifest when KLT_SIM_BACKEND=batch). A manifest may opt in "
            "permanently with an `\"executor\"` key, which this flag overrides. "
            "`remote` was retired (issue #425); see sim/harness/README.md"
        ),
    )
    p.add_argument(
        "--batch-transients-per-shard",
        type=int,
        default=None,
        metavar="N",
        help=(
            "with --executor batch on a `cp` manifest: at most N transients per "
            "shard deck of a PVT point (issue #625). The point's transients are "
            "cut into contiguous shards of one job, so that the decks can run "
            "concurrently inside the fleet's whole-job ceiling; default "
            f"{cp_klt_mod.DEFAULT_TRANSIENTS_PER_SHARD} (the 135-transient pfd-cp point "
            f"is {(135 + cp_klt_mod.DEFAULT_TRANSIENTS_PER_SHARD - 1) // cp_klt_mod.DEFAULT_TRANSIENTS_PER_SHARD} "
            "shards of about "
            f"{cp_klt_mod.DEFAULT_TRANSIENTS_PER_SHARD * cp_klt_mod.FLEET_TRANSIENT_S / 60:.0f} "
            "fleet minutes each at the measured cost). Each shard's "
            "estimated runtime must fit its per-deck timeout, and a size "
            "whose whole-job bound exceeds the fleet's ceiling is refused "
            "before anything is submitted. The execution note "
            "records the shard size. Ignored by the local executor"
        ),
    )
    p.add_argument(
        "--batch-in-job-workers",
        type=int,
        default=None,
        metavar="N",
        help=(
            "with --executor batch on a `cp` manifest: the N shard decks the "
            "fleet's runner is assumed to run at once inside a point's job, "
            "which the job's whole-job bound is stated from (issue #625). "
            f"Default {cp_klt_mod.MEASURED_IN_JOB_WORKERS}, the pool the fleet's "
            f"runner gives a deck-list request that asks for it (measured "
            f"{cp_klt_mod.MEASURED_DATE}); at that pool the 135-transient "
            "pfd-cp point fits the fleet's whole-job ceiling. A smaller pool "
            "states a longer bound, and one over the ceiling is refused "
            "before anything is submitted. "
            "The value is recorded in the record's execution note. Ignored by "
            "the local executor and by non-`cp` manifests"
        ),
    )
    p.add_argument(
        "--resume",
        metavar="RECORD_ID",
        help=(
            "resume the interrupted evidence run with this record id instead of "
            "starting a new one: points already recorded in "
            "sim/<slug>/corners/<RECORD_ID>/checkpoint.json are reloaded, the rest "
            "are run, and the record is written once the grid is complete. Refused "
            "if the manifest, DUT netlist, PDK build, executor or requested point list "
            "have changed since the checkpoint was written. For batch runs that submit one "
            "job per point (cp, simxlong), preserve and reconcile any staged, "
            "uncheckpointed job before resuming (for simxlong: --attach)"
        ),
    )
    p.add_argument(
        "--attach",
        metavar="JOB_ID",
        help=(
            "with --executor batch on a `measure`, `ac` or bare-analysis manifest, "
            "collect JOB_ID without launching a new job. The harness processes the "
            "dumps as usual and records the attach. Use the same corner selection, "
            "inputs and commit at the same absolute path (xschem embeds it in the "
            "deck). klt returns `attach_request_mismatch` if it detects a change "
            "in deck IDs or staged files. The comparison excludes PDK files "
            "resolved on the worker. Even on success, check `batch-cp/report.json` "
            "for `attach_files_not_compared`. If present, verify the files against "
            "the original submission before using the result (a simxlong point attached "
            "without its submit receipt is refused on it). A simxlong run submits "
            "one job per point and keeps each under `batch-cp/<corner-id>/`: with "
            "--resume, the point whose staged receipt names JOB_ID is collected and "
            "checkpointed, and no other point is submitted. The harness refuses "
            "--attach for `cp` manifests. Use `klt sim` directly for each point's job"
        ),
    )
    p.add_argument(
        "--stage-dir",
        metavar="DIR",
        help=(
            "stage this campaign's working files (per-unit netlists, logs, "
            "waveform dumps and the --resume checkpoint) under DIR/<slug>/"
            "<record-id>/ instead of the git-ignored scratch tree "
            "sim/build/<slug>/<record-id>/ a run otherwise works in. Either way "
            "the evidence artifacts are put in the artifact store when the record "
            "is written (DR-012) and nothing is copied into the checkout. Also "
            "settable as $SKY130_PLL_SIM_SCRATCH. Staging outside the checkout is "
            "automatic when the checkout is a linked git worktree -- which "
            "another process can remove mid-campaign, taking the checkpoint with "
            "it (issue #212) -- and the default root is "
            "$XDG_CACHE_HOME/sky130-pll/sim-stage"
        ),
    )
    p.add_argument(
        "--no-stage",
        dest="stage",
        action="store_false",
        default=True,
        help=(
            "keep this campaign's working files in the git-ignored scratch tree "
            "sim/build/<slug>/<record-id>/ even in a worktree, instead of staging "
            "them outside the checkout, i.e. the behaviour before issue #212. A "
            "campaign run this way is lost if its checkout is removed while it "
            "runs"
        ),
    )
    p.add_argument(
        "--mc",
        action="store_true",
        help="run this experiment's `monte_carlo` trial matrix instead of its PVT matrix (see sim/harness/README.md)",
    )
    p.add_argument("--mc-corner", help="Monte Carlo base process corner override, e.g. tt")
    p.add_argument("--mc-trials", type=int, help="Monte Carlo trial-count override")
    p.add_argument("--mc-seed-base", type=int, help="Monte Carlo first-trial RNG seed override (seed = base + trial - 1)")
    p.add_argument("--mc-temp", type=float, help="Monte Carlo temperature override (deg C)")
    p.add_argument("--mc-supply", type=float, help="Monte Carlo supply override (V)")
    p.add_argument(
        "--mc-mismatch",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Monte Carlo within-die mismatch sampling override (MC_MM_SWITCH); default from the manifest",
    )
    p.add_argument(
        "--mc-process",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Monte Carlo die-to-die process sampling override (MC_PR_SWITCH); default from the manifest",
    )
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.check_env:
        return cmd_check_env(args)
    if args.print_env:
        return cmd_print_env(args)
    if args.list:
        return cmd_list(args)
    if not args.experiment:
        build_parser().print_help()
        return 1
    if args.mc:
        return cmd_run_mc(args)
    return cmd_run(args)
