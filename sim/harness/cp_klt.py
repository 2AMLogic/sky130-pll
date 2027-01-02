"""`klt sim` `decks[]` batch route for the `cp` campaign (issue #290), the
transient `measure` campaigns, e.g. `pll-lock` / `loop-ripple` (issue #365),
the `ac` campaign `loop-ac` and the bare-`.tran` plumbing campaigns, e.g.
`pll` (issue #653).

A transient `measure` manifest takes the same route: its patched deck (the
manifest-owned `tran` window plus `wrdata` dumps) ships as one `decks[]` entry
and the `<corner_id>-pointNNN.raw` dumps come back beside the unit. So does an
`ac` manifest (the harness-composed `alter`/`ac`/`wrdata` sweep set, dumps
`<corner_id>-acNNN.raw`). A plumbing manifest ships its patched netlist as is:
its schematic carries the analysis card, the deck declares no output, and the
unit is judged on the returned simulator log alone -- ngspice's own
`Total analysis time` banner, read by the unchanged `runner.judge`.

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
135 transients of about 142 s each on the fleet is about 5.3 h against a
3600 s ceiling, and a job the fleet kills at the ceiling returns *every* unit
as `batch_job_timeout` and recovers nothing. The batch route therefore runs a
`cp` point as **several shard decks of one job**: the point's transients, in
execution order, are cut into contiguous shards of at most
`transients_per_shard` (the operating point rides in the first shard), so
that the decks *can* execute concurrently on the job instance. Every shard is
the point's own patched netlist with only its share of the `.control` block
-- same header, same `save` set, same completion marker -- and every
transient keeps its dump name, so the reducer and the judge are unchanged.
Each PVT point is its own `klt sim` request and its own job.

Whether they *do* run concurrently is the fleet runner's decision. On
2026-11-30 it was **no**: the runner's `klt` (0.9.0) ran every deck-list
request with a pool of 2 whatever `options.max_workers` said (measured: 8
and 1 both gave 2, jobs `klt-sim-b78c29874f2a`, `klt-sim-dbbb3d157038`), so
the 135-transient point is about 85 min in one job and the fleet killed it at
the ceiling three times (`klt-sim-b0c296051f8d`, `klt-sim-8d3382295f4f`,
`klt-sim-3be9f3d53e97`; 20 of 27 shards each). Since the runner image was
rebuilt at `klt` 0.10.0 it is **yes**: on 2026-12-25 the `pfd-cp` nominal point
ran as one job of 27 shards with the pool it asked for, and the job's report
says `max_workers: 8` (job `klt-sim-9062aed27879`, 1809 s of job wall, on a
`c7i.4xlarge`); so did the first grid point on 2026-12-26, on an
`m6i.4xlarge` (job `klt-sim-67e127176813`, pool 8). The route
still states its whole-job bound from the **measured** pool and per-transient
cost (`MEASURED_IN_JOB_WORKERS`, `FLEET_TRANSIENT_S`) and **refuses the point
itself** when that bound exceeds the fleet's whole-job ceiling on its
default `sim` profile (`executor.BATCH_IMAGE_PROFILE_CEILING_S["sim"]`, the
one mapping of issue #639; read by name, not from the request's profile), so
an unfinishable point fails before anything is billed instead of after an
hour. It does not lean on `klt` for that: the ceiling check is enforced on
`klt`'s corner path only, and a deck-list request is launched whatever
`batch.job_ceiling_check` says (measured). The pool the bound assumes is a
knob (`--batch-in-job-workers`), defaulting to the measured one, so a runner
that gives fewer workers than the request asks for (`options.max_workers` =
`min(shards, FLEET_PHYSICAL_CORES)`) is a smaller knob value, not a code
change; the record carries the assumption and the pool the job's report
shows. The local path is unsharded: `--executor local` still runs the point's
main grid as one deck (and the diagnostic re-runs, when the manifest has
them, as one more invocation: below).

Diagnostic re-runs get a deck of their own (issue #870)
-------------------------------------------------------

A manifest's finer-grid `diagnostic` re-runs are never composed into a deck
that also holds a main-grid transient. In every record of
`sim/pfd-cp-resolution` the re-runs at the +/-0.1 ns offsets, composed after
the operating point and the main grid in one deck, abort with "Timestep too
small" (`xx1.rstpre`, 2.05-2.10 us), while a fleet probe ran the -0.1 ns
re-run alone in an invocation to the end of its 3.2 us: what precedes a
re-run in the same ngspice process is the difference the harness controls.
The re-runs therefore travel as one more shard deck of the point's job,
`<corner_id>-diag`, holding only the re-run lines (no operating point, no
main-grid transient): `shard_plan` appends it when the manifest declares a
`diagnostic` block, `shard_cost_s` prices it, the job bound schedules it,
the per-deck timeout check names it, and `_ingest_cp_point` and the judge
treat it as any other shard -- so a failing re-run deck fails the point as
`<corner_id>-diag: ...`. A manifest without a `diagnostic` block gets no
such deck and its plan is unchanged. The local route mirrors it with one
ngspice invocation per deck (`runner.cp_diagnostic_deck`,
`runner.run_ngspice_locally`); both run the one block
`cpmeasure.build_cp_diagnostic_block` composes.

Two deliberate differences from the local netlist, both mechanical:

  * The patched netlist carries this host's absolute PDK root in its `.lib`
    line. A deck-list request ships the deck unmodified and leaves `$VAR` and
    PDK-rooted targets to the executing host, so the local root is rewritten to
    `$PDK_ROOT` (which the fleet exports from `models.pdk`) before the deck is
    written. The rewritten deck is what is hashed and recorded.
  * The unit's `.spiceinit` is shipped as a declared input: the repo's file
    byte for byte, then `set num_threads=1` (`shard_spiceinit`). The
    unit-staged file is the one init mechanism the fleet's runner uses for a
    deck unit (`options.ngspice_init` was ignored by its 0.9.0 `klt`:
    measured, a job that declared it ran with ngspice's defaults, job
    `klt-sim-b78c29874f2a`), and it also displaces the runner's own pool pin,
    so the pin has to be in the shipped bytes: unpinned, the eight ngspice
    processes of the pool a point asks for oversubscribe the fleet instance
    and a transient that takes 72 s alone had reached 268 ns of 3.2 us after
    1800 s (job `klt-sim-b4bc2a9494a4`, 2026-12-25). The pin cost 25 % per
    transient at the pool of 2 the old runner gave (90 s vs 72 s, jobs
    `klt-sim-f9dccabaf0ee` vs `klt-sim-b78c29874f2a`), which is why it was
    not shipped then.
  * An unsharded set (`measure`, `ac`, plumbing) ships the same pin only when
    more than one of its decks would run at once (`deck_spiceinit`); a lone
    deck keeps the repo's file byte for byte. The fleet's runner image
    reported klt 0.10.0 on 2026-12-26, which pins nothing on its own
    (klayout-tools#9908 first shipped in 0.10.8), so a multi-deck `measure`
    request at `--jobs 8` risks the slowdown measured above. The
    record's execution note names the pin when one was shipped.

One job per point (`simxlong`, issue #897)
-----------------------------------------

An unsharded point under the four-hour profile (:data:`PER_POINT_PROFILES`) is
hours of one unsplit transient, and the ceiling bounds a whole job, so each
point is a job of its own: one request, one deck, in
`<BATCH_DIR>/<corner_id>/`. The CLI stages, judges, reduces and checkpoints a
point before it submits the next one, as it does for `cp`. A later submission
therefore cannot touch the request or report an earlier point's job is
recorded from, and a failure costs the point in flight only.

A pending point's directory that is still there on `--resume` is an attempt
whose job may be running. It is ingested if its collection is complete, set
aside as `<corner_id>.attempt-N` if its job is known to be over (or never
launched), and otherwise refused: nothing is submitted until the job is
collected with `--attach` or reconciled by hand. A cancelled job counts as
outstanding, because the fleet has cancelled jobs whose instances then ran to
completion (`sim/pll-iq-25mhz/README.md`). An attempt staged directly in
`<BATCH_DIR>/`, as a single point was before #897, is moved to its point's
directory first.

A point is checkpointed only with the one job that produced it: its report and
its receipt may not name different jobs, one of them must name a job, and that
job may not already have supplied another point.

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
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

from . import acmeasure as ac_mod
from . import checkpoint as checkpoint_mod
from . import cpmeasure as cp_mod
from . import evidence_store as evidence_store_mod
from . import executor as executor_mod
from . import measure as measure_mod
from . import report as report_mod
from .klt_submit import (
    error_envelope, preflight_batch, resolve_klt, submit_with_capacity_retry,
    terminal_capacity_diagnostic,
)

#: Executor name accepted by `run_corners.py --executor`.
BATCH_EXECUTOR = "batch"
# `klt sim --wait-for-capacity` seconds passed on every batch submit.
WAIT_FOR_CAPACITY_S = 600

#: Directory (under the unit set's work dir) holding the request, decks and
#: the collected `klt sim` output tree. A sharded `cp` point keeps its own
#: request under `<BATCH_DIR>/<corner_id>/`; a `measure` set shares one.
BATCH_DIR = "batch-cp"
REQUEST_NAME = "request.json"
#: What klt writes in its output tree about the job, before the paid launch.
RECEIPT_NAME = "batch-receipt.json"

#: Fleet profiles whose unsharded points each run as a job of their own. The
#: ceiling bounds the whole job and a job killed there recovers nothing, so
#: hours-long decks never share one (issue #897).
PER_POINT_PROFILES = ("simxlong",)
#: Fleet job states after which no result is coming. `done` is not one: a
#: finished job whose collection failed can still be collected. Nor is
#: `cancelled`: jobs the fleet cancelled have run on and returned a result.
_ENDED_STATES = ("failed", "timeout")

#: Left in a directory that `--attach` staged itself. Nothing there shows which
#: files the job was submitted with, unlike an attempt its own submit staged.
ATTACHED_MARKER = "attached.json"
#: klt's warning that it could not compare an attach's files with the upload.
_NOT_COMPARED = "attach_files_not_compared"

#: Transient analyses per shard deck of a `cp` point on the batch route
#: (#625). Three makes the 135-transient `pfd-cp` point 45 shards whose
#: whole-job bound at the measured `FLEET_TRANSIENT_S` is 3495 s, under the
#: fleet's 3600 s ceiling, where five or four per shard are bound at 3850 s
#: and refused (issue #876). A deck is three transients (four with the
#: operating point), 426-568 s, well inside the per-deck budget whichever
#: pool the runner gives it. Five was the default until #876: 27 shards of
#: about 7.5 fleet minutes each at the 90 s a `c7i.4xlarge` cost.
#: A `run_corners.py --batch-transients-per-shard` override replaces it and
#: is recorded in the record's execution note.
DEFAULT_TRANSIENTS_PER_SHARD = 3
#: Default per-shard deck wall-clock budget (s) when a `cp` manifest does not
#: declare `cp.shard_timeout_s`, capped by `cp.timeout_s` so small test
#: budgets are preserved while multi-hour local whole-point budgets are not
#: handed verbatim to one shard deck.
DEFAULT_SHARD_TIMEOUT_S = 1800
#: Appended to the repo's `.spiceinit` for a `cp` point's shard decks and to
#: nothing else: one thread per ngspice. The pool a sharded point asks for
#: runs up to `FLEET_PHYSICAL_CORES` ngspice processes on the fleet instance,
#: and an unpinned ngspice starts an OpenMP team of its own, so eight of them
#: oversubscribe a 16-vCPU instance catastrophically. Measured 2026-12-25
#: (job `klt-sim-b4bc2a9494a4`, `m6i.4xlarge`, eight decks at once): each of
#: the eight decks ran its whole 1800 s budget and its first transient had
#: reached 268 ns of 3.2 us, about 350x slower than a deck alone. The
#: unit-staged `.spiceinit` is the init the fleet's runner uses for a deck
#: unit, so the pin has to be in the shipped bytes. Pinned, a transient cost
#: 90 s against 72 s unpinned at a pool of 2 (2026-11-30, jobs
#: `klt-sim-f9dccabaf0ee` vs `klt-sim-b78c29874f2a`), which is why the pin
#: was not shipped when the runner gave every request that pool.
SHARD_SPICEINIT_PIN = "set num_threads=1"

#: Fleet-measured cost of one 3.2 us / 5 ps `pfd-cp` transient on the batch
#: fleet, the per-deck model load included, at the pool a `cp` point asks
#: for with one thread per deck (`SHARD_SPICEINIT_PIN`): about 142 s.
#: Measured 2026-12-26 on `m6i.4xlarge` spot (runner klt 0.10.0, ngspice 47,
#: pool 8) as the 24 five-transient shard decks of the `pfd-cp` point
#: `tt_-40c_1.62v` that ran to completion in job `klt-sim-67e127176813`
#: (706-719 s each, about 142 s per transient). The fleet's `sim` profile
#: hands out `c7i.4xlarge` as well, where the same pinned transient cost
#: 90 s on 2026-12-25 (the longest five-transient shard 450 s, the first
#: with the operating point 447 s, job `klt-sim-9062aed27879`): a bound
#: stated from that faster instance is what job `klt-sim-67e127176813` was
#: killed at (2550 s, 24 of 27 shards done, nothing recovered), so the cost
#: is stated from the slower one (issue #876). Unpinned at a pool of 2 it was
#: 72 s on 2026-11-30 (klt 0.9.0, ngspice 47, `c7i.4xlarge` / `m7i.4xlarge`):
#: ~100 transients completing in each 3600 s job (jobs
#: `klt-sim-b0c296051f8d`, `klt-sim-8d3382295f4f`, `klt-sim-3be9f3d53e97`)
#: and 71-77 s per one-transient deck (jobs `klt-sim-b78c29874f2a`,
#: `klt-sim-dbbb3d157038`); a deck alone ran it in 60 s (job
#: `klt-sim-b8458ac51413`) and a pinned one at that pool in 90 s (job
#: `klt-sim-f9dccabaf0ee`). The stated job bound is estimated from it;
#: it is not a budget.
FLEET_TRANSIENT_S = 142
#: Physical cores of the fleet's smallest `sim` instance (`c7i.4xlarge:16:8`,
#: 2am `infra/aws/batch-fleet.env`), and the cap on the worker pool a `cp`
#: point's request **asks for**: `min(shards, FLEET_PHYSICAL_CORES)`. Capped
#: at the core count so the shards never over-subscribe the instance (2am#117
#: measured 32-way on 16 cores at 58 % efficiency). The runner (from `klt`
#: 0.10.0) gives the point this pool, and the 45 shards of `pfd-cp`'s
#: nominal point are scheduled onto it in six waves. (Historical: at the
#: 27 five-transient shards and the 90 s of `c7i.4xlarge` it was four waves,
#: 1809 s of job wall, job `klt-sim-9062aed27879`, 2026-12-25.)
FLEET_PHYSICAL_CORES = 8
#: Concurrent shard decks the stated job bound assumes: the pool the fleet's
#: deck-list runner gives a `cp` point's request, which asks for
#: `options.max_workers` = `min(shards, FLEET_PHYSICAL_CORES)`. Since the
#: runner image was rebuilt at `klt` 0.10.0 that is the pool asked for:
#: measured 2026-12-25 on `pfd-cp`'s nominal point, a request for 8 ran with
#: 8 (the job's report said `max_workers: 8`; job `klt-sim-9062aed27879`),
#: and again on an `m6i.4xlarge` on 2026-12-26 (job `klt-sim-67e127176813`).
#: Before that the runner's `klt` (0.9.0) ignored `options.max_workers` and
#: ran its own default, `cpu_count // 8` = 2 on a 16-vCPU instance: measured
#: 2026-11-30, requests for 8 and for 1 worker both ran with 2 (jobs
#: `klt-sim-b78c29874f2a`, `klt-sim-dbbb3d157038`), and the bound stated
#: from that pool is over the ceiling (12548 s for `pfd-cp`'s default 45
#: shards). The bound is stated from this
#: pool, so a point the fleet cannot finish inside its ceiling is refused
#: before it is billed. Re-measure when the runner changes.
MEASURED_IN_JOB_WORKERS = FLEET_PHYSICAL_CORES
#: When `MEASURED_IN_JOB_WORKERS` was measured (the refusal and the record's
#: execution note cite it).
MEASURED_DATE = "2026-12-25"
#: Margin and boot/collection slack applied to the estimated job wall time.
JOB_BOUND_MARGIN = 1.25
JOB_BOUND_SLACK_S = 300
#: Stated in the request as `batch.job_ceiling_check`. The route does not
#: rely on it: `klt` assesses and enforces the ceiling on its corner path
#: only, and a deck-list request is launched whatever this says (measured
#: 2026-11-30 on klt 0.9.3: a request stating a 6420 s bound under `enforce`
#: was submitted and ran, job `klt-sim-bed1d405999d`; the job reports carry
#: no `job_ceiling` block at all). The harness's own guard
#: (`_stage_cp_point`) is what holds; this stays so the request says what a
#: `klt` that honours it should do.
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


class NothingLaunched(CpBatchError):
    """The submit was refused before the fleet launched anything for it."""


class OutcomeUnknown(CpBatchError):
    """`klt` did not exit by itself, so its job may be running."""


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


def _unsharded_outputs(spec, corner_id: str) -> list:
    """The dump files an unsharded unit's control block promises, as declared outputs.

    `spec` is a transient `measure` block (`measure.MeasureSpec`, issue #365)
    or an `ac` block (`acmeasure.AcSpec`, issue #653); each names its dumps
    `<corner_id>-<name>` through its own `waveform_names`. `None` is a bare
    plumbing deck, which promises no dump. A `cp` point never reaches this
    helper: it is sharded (issue #625) and each of its shards declares its own
    dumps through `CpShard.outputs`."""
    if spec is None:
        return []
    if isinstance(spec, ac_mod.AcSpec):
        return ac_mod.waveform_names(spec, f"{corner_id}-")
    return measure_mod.waveform_names(spec, f"{corner_id}-")


def build_request(units, *, pdk_variant: str, outputs_for, timeout_s: int,
                  max_workers: int | None, deck_name_for=lambda u: f"{u.corner_id}.spice",
                  spiceinit_name: str = ".spiceinit", image_profile: str | None = None,
                  job_timeout_s: int | None = None,
                  job_ceiling_check: str | None = None) -> dict:
    """The `klt sim` deck-list request: one `decks[]` entry per unit.

    Deck and input paths are relative to the request file. No corner fields
    are present (a deck-list request must not carry them).

    `max_workers` is omitted when `None`, which leaves the worker pool to the
    executing host (the fleet's job command then runs one ngspice per
    physical core). `image_profile` (`sim`/`simlong`/`simxlong`) selects the fleet
    profile the job launches under; `None` leaves the fleet default (`sim`, a
    3600 s whole-job ceiling). `job_timeout_s` states the whole-job wall bound
    and `job_ceiling_check` what `klt` does with a request that does not fit
    the fleet's ceiling; both are `None` for unsharded sets."""
    options = {"timeout_s": timeout_s}
    if max_workers is not None:
        options["max_workers"] = max_workers
    batch = {"runner_version_check": "warn"}
    if image_profile is not None:
        batch["image_profile"] = image_profile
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
    transients in execution order plus (first shard) the operating point --
    or, alone, the point's finer-grid diagnostic re-runs (issue #870): no
    coordinates, no operating point, `include_diagnostic` set."""

    index: int
    coordinates: tuple  # (vi, pj) pairs, execution order
    include_op: bool
    include_diagnostic: bool

    @property
    def is_diagnostic(self) -> bool:
        """True for the deck holding the finer-grid diagnostic re-runs and
        nothing else (a shard never mixes them with a main-grid transient)."""
        return self.include_diagnostic

    @property
    def deck_suffix(self) -> str:
        """Appended to the point's corner id: the shard's `decks[]` id. The
        diagnostic deck is named for what it runs, not by its position, so a
        failure in it reads `<corner_id>-diag: ...` on this route and on the
        local one alike."""
        if self.is_diagnostic:
            return cp_mod.DIAGNOSTIC_DECK_SUFFIX
        return f"-s{self.index:02d}"

    def control_block(self, spec, vdd: float, prefix: str) -> str:
        return cp_mod.build_cp_control_block(
            spec, vdd, prefix, coordinates=self.coordinates,
            include_op=self.include_op, include_diagnostic=self.include_diagnostic,
        )

    def outputs(self, spec, prefix: str) -> list:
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
    runs of at most `per_shard`; the shards partition the grid exactly once,
    and the operating point rides in the first. When the manifest declares a
    `diagnostic` block its finer-grid re-runs are appended as one deck of
    their own (issue #870), after the last main-grid shard and never mixed
    into one; a manifest without the block gets no such deck."""
    per_shard = int(per_shard)
    if per_shard < 1:
        raise CpBatchError(f"transients per shard must be at least 1, got {per_shard}")
    coords = cp_mod.sweep_coordinates(spec)
    chunks = [coords[i:i + per_shard] for i in range(0, len(coords), per_shard)]
    plan = [
        CpShard(k, tuple(chunk), include_op=(k == 0), include_diagnostic=False)
        for k, chunk in enumerate(chunks)
    ]
    if spec.diagnostic is not None:
        plan.append(CpShard(len(chunks), (), include_op=False, include_diagnostic=True))
    return plan


def shard_timeout_s_of(spec, unit_timeout_s: int) -> int:
    """Per-shard deck timeout on the batch route: the manifest's explicit
    `cp.shard_timeout_s` when declared, else `unit_timeout_s` capped at
    `DEFAULT_SHARD_TIMEOUT_S` so a multi-hour local whole-point timeout is
    preserved locally without being handed verbatim to a single shard deck."""
    if getattr(spec, "shard_timeout_s", None) is not None:
        return int(spec.shard_timeout_s)
    return min(int(unit_timeout_s), DEFAULT_SHARD_TIMEOUT_S)


def shard_spiceinit(repo_spiceinit_text: str) -> str:
    """The `.spiceinit` shipped beside a `cp` point's shard decks: the repo's
    file byte for byte, then `SHARD_SPICEINIT_PIN` on its own commented line.
    Pure text, so the shipped file is the same for every point."""
    text = repo_spiceinit_text if repo_spiceinit_text.endswith("\n") else repo_spiceinit_text + "\n"
    return (text + "* sim/harness/cp_klt.py: one thread per shard deck; the pool a cp point asks "
            "for oversubscribes the fleet instance otherwise (issue #625)\n" + SHARD_SPICEINIT_PIN + "\n")


def decks_at_once(deck_count: int, max_workers: int | None) -> int:
    """How many of an unsharded set's decks the request runs at once: the
    stated pool width, else one per deck (the fleet's runner runs one ngspice
    per physical core when `options.max_workers` is omitted)."""
    return min(int(deck_count), int(max_workers)) if max_workers is not None else int(deck_count)


def deck_spiceinit(repo_spiceinit_text: str, *, deck_count: int, max_workers: int | None) -> str:
    """The `.spiceinit` shipped beside an unsharded set's decks (`measure`,
    `ac`, plumbing): the repo's file byte for byte, then `SHARD_SPICEINIT_PIN`
    when more than one deck would run at once. This limits ngspice to one
    thread per deck (issue #625). A lone deck keeps the ambient init. The
    fleet's runner image reported klt 0.10.0 on 2026-12-26, which pins
    nothing on its own (klayout-tools#9908 first shipped in 0.10.8).
    The shipped file is the same for every set of the same shape."""
    if decks_at_once(deck_count, max_workers) <= 1:
        return repo_spiceinit_text
    text = repo_spiceinit_text if repo_spiceinit_text.endswith("\n") else repo_spiceinit_text + "\n"
    return f"{text}* One ngspice thread per deck (issue #625)\n{SHARD_SPICEINIT_PIN}\n"


def shard_cost_s(spec, shard: CpShard, *, transient_s: float = FLEET_TRANSIENT_S) -> float:
    """Estimated wall time (s) of one indivisible shard deck on one worker:
    its main-grid transients at `transient_s` each, plus one `transient_s`
    when it carries the operating point and twice `transient_s` per finer-grid
    diagnostic re-run."""
    cost = len(shard.coordinates) * transient_s
    if shard.include_op and spec.op_vectors:
        cost += transient_s
    if shard.include_diagnostic:
        cost += 2.0 * len(spec.diagnostic_coordinates()) * transient_s
    return cost


def requested_in_job_workers(plan) -> int:
    """The worker pool a `cp` point's request asks the fleet for: one worker
    per shard deck, capped at the fleet instance's physical core count."""
    return max(1, min(len(plan), FLEET_PHYSICAL_CORES))


def estimate_job_timeout_s(spec, plan, *, transient_s: float = FLEET_TRANSIENT_S,
                           workers: int = MEASURED_IN_JOB_WORKERS,
                           max_workers: int | None = FLEET_PHYSICAL_CORES,
                           margin: float = JOB_BOUND_MARGIN,
                           slack_s: int = JOB_BOUND_SLACK_S) -> int:
    """The stated whole-job wall bound (`batch.job_timeout_s`) of one point's
    shards: each shard deck is indivisible on a worker, so the shards' actual
    estimated costs are scheduled in order onto at most `min(workers,
    requested)` workers (never exceeding the pool the request actually asks
    for), and the resulting makespan is multiplied by `margin` plus `slack_s`
    of boot and collection. An estimate with margin, never a measurement: a
    job that outruns it is killed whole, exactly as one that outruns the
    fleet's ceiling, and the harness refuses the request up front when it
    exceeds that ceiling."""
    requested = len(plan) if max_workers is None else min(len(plan), max(1, int(max_workers)))
    at_once = max(1, min(requested, int(workers)))
    loads = [0.0] * at_once
    for shard in plan:
        busiest_free = min(range(at_once), key=loads.__getitem__)
        loads[busiest_free] += shard_cost_s(spec, shard, transient_s=transient_s)
    makespan = max(loads) if loads else 0.0
    return int(math.ceil(makespan * margin + slack_s))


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
    and transient `measure`, `ac` or bare plumbing decks as one request for
    the whole set."""

    name = BATCH_EXECUTOR

    def __init__(self, *, pdk, spiceinit: Path, cp_spec=None, measure_spec=None, ac_spec=None,
                 plumbing: bool = False, klt: str | None = None,
                 runner=None, log=print, capacity_retries: int = 30,
                 capacity_wait_s: float = 120.0, sleep=time.sleep,
                 max_workers: int | None = 2, environ: dict | None = None,
                 image_profile: str | None = None,
                 transients_per_shard: int = DEFAULT_TRANSIENTS_PER_SHARD,
                 supply_pattern: str | None = None,
                 in_job_workers: int = MEASURED_IN_JOB_WORKERS, repo_root: Path | None = None,
                 attach_job_id: str | None = None):
        self._pdk = pdk
        self._repo_root = repo_root
        #: A fleet job to collect instead of submitting one (`run_corners.py
        #: --attach`): `klt sim --attach <id>` polls and collects that job and
        #: launches nothing, so a run whose earlier driver died (or that the
        #: fleet recorded as lost while its instance kept going) is graded
        #: rather than paid for twice. Unsharded sets only: one job is the
        #: whole set (issue #859).
        self.attach_job_id = (attach_job_id or "").strip() or None
        self._spiceinit = Path(spiceinit)
        # Exactly one analysis spec names the dumps a unit promises; a bare
        # plumbing deck promises none, which `plumbing=True` says explicitly
        # so that "no spec" without it stays a wiring bug.
        self.spec = cp_spec if cp_spec is not None else (
            measure_spec if measure_spec is not None else ac_spec)
        #: True for a bare deck: no control block is injected and no output
        #: is declared; the unit is judged on the returned simulator log.
        self.plumbing = self.spec is None and plumbing
        if self.spec is None and not plumbing:
            raise CpBatchError(
                "the batch route needs a `cp`, transient `measure` or `ac` block, "
                "or plumbing=True for a bare deck")
        self._environ = os.environ if environ is None else environ
        self.klt = resolve_klt(klt, environ=self._environ)
        self.runner = runner or subprocess.run  # injectable for tests
        self._log = log
        self.capacity_retries, self.capacity_wait_s = capacity_retries, capacity_wait_s
        self._sleep = sleep
        # Worker-pool width for unsharded sets (`--jobs` from `executor.build`).
        # A `cp` point ignores it and asks for `min(shards, FLEET_PHYSICAL_CORES)`
        # decks at once (`_stage_cp_point`).
        self.max_workers = None if max_workers is None else max(1, int(max_workers))
        #: Fleet profile the job asks for (`sim`/`simlong`/`simxlong`), `None` for default.
        self.image_profile = image_profile
        self.transients_per_shard = int(transients_per_shard)
        #: The pool the fleet's runner is assumed to give a `cp` point's
        #: request: what its whole-job bound is stated from. The measured
        #: default, or `--batch-in-job-workers` when the runner is known to
        #: give fewer than it is asked for (or more).
        self.in_job_workers = max(1, int(in_job_workers))
        self._supply_pattern = supply_pattern
        self._collected: dict = {}
        self._jobs_by_unit: dict = {}
        self._preflight_done: bool = False
        self._version: str | None = None

    @property
    def is_cp(self) -> bool:
        return isinstance(self.spec, cp_mod.CpSpec)

    @property
    def stages_per_unit(self) -> bool:
        """True when each PVT point is its own fleet job (a sharded `cp`
        campaign, or a profile in `PER_POINT_PROFILES`), so the CLI stages,
        judges, reduces and checkpoints each point before submitting the
        next one."""
        return self.is_cp or self.image_profile in PER_POINT_PROFILES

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

    def stage_unit(self, unit: executor_mod.NgspiceUnit) -> None:
        """Submit one point as its own fleet job so the caller can judge,
        reduce and checkpoint it before submitting the next point."""
        if not self.stages_per_unit:
            self.stage([unit])
            return
        if not self._preflight_done:
            self.preflight()
            self._preflight_done = True
            self._version = self.klt_version()
        if self.is_cp:
            self._stage_cp_point(unit, self._version)
        else:
            self._stage_measure_point(unit, self._version)

    def stage(self, units) -> None:
        """Submit the unit set to the fleet, or raise.

        Never falls back to a local run: provisioning and capacity problems are
        reported, not routed around. A `cp` point is one request of shard
        decks (one job) per point; a `measure` set is one request, or one
        per point under a `PER_POINT_PROFILES` profile."""
        units = list(units)
        if not units:
            return
        if self.stages_per_unit and not self.is_cp:
            if self.attach_job_id:
                target = self.attach_target([u.corner_id for u in units], units[0].work_dir)
                units = [u for u in units if u.corner_id == target]
            for unit in units:
                self.stage_unit(unit)
                self.finish_unit(unit.work_dir, unit.corner_id)
            return
        from . import runner as runner_mod  # lazy: runner imports executor

        self.preflight()
        self._preflight_done = True
        version = self.klt_version()
        self._version = version
        if self.is_cp:
            for unit in units:
                self._stage_cp_point(unit, version)
                self.finish_unit(unit.work_dir, unit.corner_id)
        else:
            # Same clean-slate guard every backend applies before anything could
            # write a unit's artifacts (issue #150): "no dump" must mean no dump.
            for unit in units:
                runner_mod.purge_unit_artifacts(unit.work_dir, unit.corner_id)
            self._stage_measure(units, version)

    def job_for(self, corner_id: str) -> dict | None:
        record = self._jobs_by_unit.get(corner_id)
        return dict(record) if record is not None else None

    def restore_jobs(self, jobs: dict) -> None:
        """Reload per-point job provenance from a resumed checkpoint so the
        final record's execution note includes earlier segments' jobs."""
        for corner_id, record in jobs.items():
            self._jobs_by_unit.setdefault(corner_id, dict(record))

    def _stage_measure(self, units, version) -> None:
        """One deck-list request for the whole `measure` set (issue #365)."""
        bdir = units[0].work_dir / BATCH_DIR
        shutil.rmtree(bdir, ignore_errors=True)
        bdir.mkdir(parents=True, exist_ok=True)
        repo_init = self._spiceinit.read_text()
        shipped_init = deck_spiceinit(repo_init, deck_count=len(units), max_workers=self.max_workers)
        (bdir / ".spiceinit").write_text(shipped_init)
        local_root = str(self._pdk.pdk_root)
        for unit in units:
            text = reroot_pdk(unit.netlist_text, local_root)
            (bdir / f"{unit.corner_id}.spice").write_text(text)
        timeout_s = max(u.timeout_s for u in units)
        req = build_request(
            units, pdk_variant=self._pdk.variant,
            outputs_for=lambda u: _unsharded_outputs(self.spec, u.corner_id),
            timeout_s=timeout_s, max_workers=self.max_workers,
            image_profile=self.image_profile,
        )
        (bdir / REQUEST_NAME).write_text(json.dumps(req, indent=1, sort_keys=True) + "\n")
        self._log(f"run_corners.py: submitting {len(units)} deck(s) to the batch fleet "
                  f"(klt {version or 'version unknown'})")
        report = self._submit(bdir, timeout_s * len(units) + 3600)
        self._ingest(report, units, bdir)
        # The dumps and logs now live beside each unit (where the reducer and
        # judge read them); the collected tree would only duplicate them.
        shutil.rmtree(bdir / "out", ignore_errors=True)
        record = _job_record(
            report, version, deck_count=len(units), max_workers=self.max_workers,
            spiceinit_pin=SHARD_SPICEINIT_PIN if shipped_init != repo_init else None,
        )
        if self.attach_job_id:
            # Say in the record that this segment collected a job it did not
            # submit, and which: the run's cost is an earlier attempt's.
            record["attach_job_id"] = self.attach_job_id
        if not record["job_id"]:
            # A report may omit the fleet ID. The requested deck list shrinks
            # on resume, so its digest still distinguishes the submissions.
            record["request_sha256"] = report_mod.sha256_file(bdir / REQUEST_NAME)
        for unit in units:
            self._jobs_by_unit[unit.corner_id] = record

    def attach_target(self, corner_ids, work_dir: Path) -> str:
        """The one pending point `--attach`'s job belongs to when each point is
        its own job. A job is attributed by the receipt or report its own
        staged attempt left. With a single pending point `klt`'s comparison
        with the submitted files decides. Anything else is refused, before
        `klt` is asked and with nothing launched."""
        job = self.attach_job_id
        corner_ids = list(corner_ids)
        for corner_id, record in self._jobs_by_unit.items():
            if job in (record.get("job_id"), record.get("attach_job_id")):
                raise CpBatchError(
                    f"--attach {job}: that job already supplied the checkpointed point {corner_id}")
        if not corner_ids:
            raise CpBatchError(
                f"--attach {job}: every selected point is already complete; resume without --attach")
        root = work_dir / BATCH_DIR
        self._adopt_flat_attempt(root)
        named = {
            corner_id: [_staged_job_id(d) for d in (root / corner_id, *_attempts(root, corner_id))]
            for corner_id in corner_ids
        }
        owners = [c for c, jobs in named.items() if job in jobs]
        if len(owners) > 1 or (not owners and len(corner_ids) > 1):
            raise CpBatchError(
                f"--attach {job}: {len(owners) or 'none'} of the {len(corner_ids)} pending points' "
                f"staged attempts under {root} name(s) that job, and each point is a job of its own. "
                "Use --resume with the record id of the run that submitted it, or select its one "
                "PVT point")
        target = owners[0] if owners else corner_ids[0]
        current = named[target][0]
        if current and current != job:
            raise CpBatchError(
                f"--attach {job}: the staged attempt at {target} ({root / target}) names job "
                f"{current}, not that one")
        return target

    def _stage_measure_point(self, unit, version) -> None:
        """One unsharded point as its own request and job (issue #897)."""
        from . import runner as runner_mod  # lazy: runner imports executor

        corner_id = unit.corner_id
        bdir = unit.work_dir / BATCH_DIR / corner_id
        self._adopt_flat_attempt(bdir.parent)
        if bdir.exists() and not self.attach_job_id and _attempt_over(bdir):
            self._set_aside(bdir)
        staged = bdir.exists()
        # One deck runs at a time, so the request does not depend on `--jobs`
        # and a resume with another value still matches the staged attempt. An
        # attempt from before #897 did state `--jobs`: the width means nothing
        # to a lone deck, so its own is kept rather than called a difference.
        options = _read_json(bdir / REQUEST_NAME).get("options")
        workers = options.get("max_workers", 1) if isinstance(options, dict) else 1
        req = build_request(
            [unit], pdk_variant=self._pdk.variant,
            outputs_for=lambda u: _unsharded_outputs(self.spec, u.corner_id),
            timeout_s=unit.timeout_s, max_workers=workers, image_profile=self.image_profile,
        )
        inputs = {
            ".spiceinit": self._spiceinit.read_text(),
            f"{corner_id}.spice": reroot_pdk(unit.netlist_text, str(self._pdk.pdk_root)),
            REQUEST_NAME: json.dumps(req, indent=1, sort_keys=True) + "\n",
        }
        report = None
        if not staged:
            bdir.mkdir(parents=True)
            for name, content in inputs.items():
                (bdir / name).write_text(content)
            if self.attach_job_id:
                (bdir / ATTACHED_MARKER).write_text(json.dumps({"job_id": self.attach_job_id}) + "\n")
        elif self.attach_job_id:
            # Attach with the bytes that were submitted: a checkout at another
            # path only changes xschem's path comments, which klt would refuse.
            _check_staged_inputs(bdir, inputs, self._repo_root)
        else:
            try:
                report = _recover_cp_report(bdir, inputs, req, self._repo_root)
            except CpBatchError as e:
                job = _staged_job_id(bdir)
                raise CpBatchError(
                    f"{e} Nothing was submitted for {corner_id}. " + (
                        f"Collect its job with --resume <record-id> --attach {job}. Only if the fleet "
                        "shows that job and its instance are over without a result" if job else
                        "No job id was saved there. Once the fleet shows no job for it") +
                    f", rename the directory to {bdir.name}.attempt-N and resume.") from e
            self._log(f"run_corners.py: recovering {corner_id} from {bdir / 'report.json'}")
        try:
            if report is None:
                doing = (f"collecting {corner_id} from job {self.attach_job_id}" if self.attach_job_id
                         else f"submitting {corner_id} to the batch fleet as its own job")
                self._log(f"run_corners.py: {doing} (klt {version or 'version unknown'})")
                report = self._submit(bdir, unit.timeout_s + 3600)
            job_id = self._check_point_report(report, corner_id, bdir)
            # Only purge the derived files (#150) once there is a report to ingest.
            runner_mod.purge_unit_artifacts(unit.work_dir, corner_id)
            self._ingest(report, [unit], bdir)
        except CpBatchError as e:
            if self.attach_job_id and not staged and _staged_job_id(bdir) != self.attach_job_id:
                shutil.rmtree(bdir)  # nothing ties the job to this point
            elif _attempt_over(bdir) or (not self.attach_job_id and _never_launched(bdir, e)):
                self._set_aside(bdir)
            raise
        record = _job_record(report, version, deck_count=1, max_workers=workers)
        record["job_id"] = job_id
        if self.attach_job_id:
            record["attach_job_id"] = self.attach_job_id
        self._jobs_by_unit[corner_id] = record

    def _check_point_report(self, report: dict, corner_id: str, bdir: Path) -> str:
        """The one job this point's report can be attributed to, or raise with
        the attempt's files left as they are. The report must be this point's
        alone and agree with the receipt, name a job no other point has, and on
        an attach be the named job's, run from files known to be this point's."""
        ids = [u.get("id") for u in report["units"]]
        if ids != [corner_id]:
            raise CpBatchError(f"{corner_id}: the job's report covers {ids}, not this one point")
        reported, receipt = _report_job_id(report), _receipt(bdir).get("job_id")
        kept = f"The files are kept in {bdir}; reconcile the job by hand."
        if reported and receipt and reported != receipt:
            raise CpBatchError(
                f"{corner_id}: the report names job {reported} and the submit receipt {receipt}. {kept}")
        job = reported or receipt
        if self.attach_job_id and job != self.attach_job_id:
            raise CpBatchError(
                f"{corner_id}: --attach {self.attach_job_id} returned a report of job {job}")
        if not job:
            raise CpBatchError(
                f"{corner_id}: neither the report nor a submit receipt names the job. {kept}")
        for other, record in self._jobs_by_unit.items():
            if other != corner_id and record.get("job_id") == job:
                raise CpBatchError(
                    f"{corner_id}: job {job} already supplied {other}, and each point is a job of "
                    f"its own. {kept}")
        tied = receipt == job and not (bdir / ATTACHED_MARKER).exists()
        if not tied and _NOT_COMPARED in _diagnostic_codes(report):
            raise CpBatchError(
                f"{corner_id}: klt could not compare these files with the ones job {job} was "
                f"submitted with ({_NOT_COMPARED}), and no submit receipt ties the job to this "
                "point, so its result is not used. Attach from the run that submitted it: "
                f"--resume <its record id> --attach {job}")
        return job

    def _adopt_flat_attempt(self, root: Path) -> None:
        """Move an attempt staged directly in `root` to its point's directory.

        Before #897 a `simxlong` run was one point, staged in `<BATCH_DIR>/`
        itself. Left there, a resume would not see that its job may be running.
        The move is two renames; `moving` is what an interruption between them
        leaves, and is picked up here."""
        moving = root.with_name(f"{root.name}.moving")
        if not moving.exists():
            if not (root / REQUEST_NAME).exists():
                return
            decks = _read_json(root / REQUEST_NAME).get("decks")
            ids = [d.get("id") for d in decks] if isinstance(decks, list) else []
            others = [p.name for p in root.iterdir() if p.is_dir() and p.name != "out"]
            if len(ids) != 1 or not ids[0] or others:
                raise CpBatchError(
                    f"{root} holds a staged request for {ids or 'no readable deck'} that is not one "
                    "point's alone. Nothing was submitted: reconcile its job "
                    f"({_staged_job_id(root) or 'no id saved'}) and move the files away.")
            root.rename(moving)
        corner_id = _read_json(moving / REQUEST_NAME)["decks"][0]["id"]
        root.mkdir(exist_ok=True)
        moving.rename(root / corner_id)
        self._log(f"run_corners.py: moved the attempt staged in {root} to {root / corner_id}")

    def _set_aside(self, bdir: Path) -> None:
        """Keep a finished attempt's files, and free the point for a new one."""
        n = 1
        while (kept := bdir.with_name(f"{bdir.name}.attempt-{n}")).exists():
            n += 1
        bdir.rename(kept)
        self._log(f"run_corners.py: kept the ended attempt at {bdir.name} in {kept}")

    def _stage_cp_point(self, unit, version) -> None:
        """One point as one request of shard decks: cut its control block into
        shards (the finer-grid diagnostic re-runs, if any, as a deck of their
        own), ship each as its own deck, state the job's wall bound, and
        refuse the point before staging if the job exceeds the fleet ceiling
        or a shard exceeds its per-deck timeout."""
        from . import runner as runner_mod  # lazy: runner imports executor

        spec = self.spec
        prefix = f"{unit.corner_id}-"
        plan = shard_plan(spec, self.transients_per_shard)
        diagnostic = [shard for shard in plan if shard.is_diagnostic]
        requested_workers = requested_in_job_workers(plan)
        effective_workers = min(self.in_job_workers, requested_workers)
        # Use the same inputs for scheduling and for the checkpoint. A later
        # segment may run with different estimates or a different init.
        estimate = {
            "transient_s": FLEET_TRANSIENT_S,
            "margin": JOB_BOUND_MARGIN,
            "slack_s": JOB_BOUND_SLACK_S,
        }
        job_timeout_s = estimate_job_timeout_s(
            spec, plan, workers=effective_workers, max_workers=requested_workers, **estimate,
        )
        ceiling_s = executor_mod.BATCH_IMAGE_PROFILE_CEILING_S["sim"]
        violations = []
        if job_timeout_s > ceiling_s:
            # The harness's own guard: `klt` does not enforce the ceiling for
            # a deck-list request, and a job the fleet kills there recovers
            # nothing. Never a local run; the named cause is the answer.
            violations.append(
                f"its {len(plan)} shard decks are bound at "
                f"{job_timeout_s} s in one job ({len(spec.vctrl_fractions) * len(spec.phase_offsets_s)} "
                f"transients at {FLEET_TRANSIENT_S:g} s each scheduled over {effective_workers} concurrent "
                f"deck(s), x{JOB_BOUND_MARGIN:g} plus {JOB_BOUND_SLACK_S} s), over the fleet's "
                f"{ceiling_s} s whole-job ceiling, where a job is killed with every "
                "unit `batch_job_timeout` and nothing recovered. The bound assumes the pool "
                "`--batch-in-job-workers` names (default "
                f"{MEASURED_IN_JOB_WORKERS}, the pool the fleet's runner gave a request asking "
                f"for it, measured {MEASURED_DATE}); the request itself asks for "
                f"min({len(plan)}, {FLEET_PHYSICAL_CORES}) workers and the assumption is capped "
                "there. A smaller `--batch-transients-per-shard` cuts the point into more, "
                "shorter decks and packs them more evenly onto that pool.")
        shard_timeout_s = shard_timeout_s_of(spec, unit.timeout_s)
        for shard in plan:
            cost_s = shard_cost_s(spec, shard, transient_s=estimate["transient_s"])
            if cost_s > shard_timeout_s:
                if shard.is_diagnostic:
                    remedy = ("The diagnostic re-runs are one deck of their own whatever the shard "
                              "size (issue #870); review the configured deck timeout.")
                else:
                    remedy = "Reduce --batch-transients-per-shard or review the configured deck timeout."
                violations.append(
                    f"shard {unit.corner_id}{shard.deck_suffix} is estimated at {cost_s:g} s, "
                    f"exceeding its {shard_timeout_s} s per-deck timeout. " + remedy)
                break
        if violations:
            raise CpBatchError(f"{unit.corner_id}: refusing to submit: " + " ".join(violations))
        vdd = supply_v_of(unit.netlist_text, self._supply_pattern, unit.corner_id)
        text = reroot_pdk(unit.netlist_text, str(self._pdk.pdk_root))
        # Build the exact inputs before touching a possibly interrupted attempt.
        inputs = {".spiceinit": shard_spiceinit(self._spiceinit.read_text())}
        decks = []
        for shard in plan:
            deck_id = f"{unit.corner_id}{shard.deck_suffix}"
            inputs[f"{deck_id}.spice"] = replace_control_block(
                text, shard.control_block(spec, vdd, prefix)
            )
            decks.append(ShardDeck(corner_id=deck_id, timeout_s=shard_timeout_s, shard=shard))
        req = build_request(
            decks, pdk_variant=self._pdk.variant,
            outputs_for=lambda d: d.shard.outputs(spec, prefix),
            timeout_s=shard_timeout_s,
            max_workers=requested_workers,
            image_profile=self.image_profile,
            job_timeout_s=job_timeout_s, job_ceiling_check=JOB_CEILING_CHECK,
        )
        inputs[REQUEST_NAME] = json.dumps(req, indent=1, sort_keys=True) + "\n"
        bdir = unit.work_dir / BATCH_DIR / unit.corner_id
        try:
            bdir.mkdir(parents=True)
        except FileExistsError:
            report = _recover_cp_report(bdir, inputs, req, self._repo_root)
            self._log(f"run_corners.py: recovering {unit.corner_id} from {bdir / 'report.json'}")
        else:
            for name, content in inputs.items():
                (bdir / name).write_text(content)
            self._log(f"run_corners.py: submitting {unit.corner_id} to the batch fleet as "
                      f"{len(plan) - len(diagnostic)} shard deck(s) of at most "
                      f"{self.transients_per_shard} transient(s)"
                      + (f" plus the {len(spec.diagnostic_coordinates())} diagnostic re-run(s) alone in "
                         f"{unit.corner_id}{diagnostic[0].deck_suffix}" if diagnostic else "")
                      + f" (klt {version or 'version unknown'})")
            report = self._submit(bdir, job_timeout_s + WAIT_FOR_CAPACITY_S + 3600)
        # Only purge the derived files (#150) once we have a report to ingest.
        runner_mod.purge_unit_artifacts(unit.work_dir, unit.corner_id)
        self._ingest_cp_point(report, unit, bdir, plan, shard_timeout_s=shard_timeout_s)
        record = _job_record(
            report, version, deck_count=len(plan), max_workers=requested_workers, sharding={
                "shards_per_point": len(plan),
                "transients_per_shard": self.transients_per_shard,
                "transient_count": len(spec.vctrl_fractions) * len(spec.phase_offsets_s),
                "job_timeout_s": job_timeout_s,
                "assumed_in_job_workers": effective_workers,
                "requested_max_workers": requested_workers,
                **estimate,
                "measured_in_job_workers": MEASURED_IN_JOB_WORKERS,
                "measured_date": MEASURED_DATE,
                "ceiling_s": ceiling_s,
                "shard_spiceinit_pin": SHARD_SPICEINIT_PIN,
                # Where the finer-grid diagnostic re-runs ran (issue #870):
                # their own deck of the job, or absent when the manifest has none.
                "diagnostic_deck": (
                    {"suffix": diagnostic[0].deck_suffix,
                     "rerun_count": len(spec.diagnostic_coordinates())}
                    if diagnostic else None
                ),
            },
        )
        self._jobs_by_unit[unit.corner_id] = record

    def finish_unit(self, work_dir: Path, corner_id: str) -> None:
        """Drop the duplicate collection after the caller has consumed the point."""
        root = work_dir / BATCH_DIR
        for bdir in (root / corner_id, *_attempts(root, corner_id)):
            receipt = bdir / "out" / RECEIPT_NAME
            if _receipt(bdir) and not _report_job_id(_read_json(bdir / "report.json")):
                # The receipt is all that names this attempt's job.
                for path in receipt.parent.iterdir():
                    if path.is_dir():
                        shutil.rmtree(path, ignore_errors=True)
                    elif path != receipt:
                        path.unlink()
            else:
                shutil.rmtree(bdir / "out", ignore_errors=True)

    def _profile_dry_run(self, request: Path) -> subprocess.CompletedProcess:
        cmd = [self.klt, "sim", str(request), "--backend", "batch", "--dry-run", "--format", "json"]
        try:
            return self.runner(cmd, capture_output=True, text=True, timeout=120)
        except (OSError, subprocess.TimeoutExpired) as e:
            raise CpBatchError(f"klt sim --dry-run for profile {self.image_profile!r} failed: {e}") from e

    def _confirm_image_profile(self, request: Path) -> None:
        """Confirm this client's deck-list route honors the non-default selector."""
        proc = self._profile_dry_run(request)
        if proc.returncode:
            detail = (proc.stderr or proc.stdout or "").strip()[-1500:]
            raise CpBatchError(f"klt sim --dry-run failed for profile {self.image_profile!r}: {detail}")
        try:
            plan = json.loads(proc.stdout)
        except (ValueError, TypeError):
            plan = None
        if not (isinstance(plan, dict) and plan.get("dry_run") is True and
                plan.get("status") == "valid" and plan.get("mode") == "decks" and
                plan.get("backend") == "batch"):
            raise CpBatchError(f"klt did not return a valid batch deck plan for profile {self.image_profile!r}")
        ceiling = plan.get("job_ceiling")
        resolved = ceiling.get("image_profile") if isinstance(ceiling, dict) else None
        if resolved == self.image_profile:
            return
        if self.image_profile != "simlong" or "job_ceiling" in plan:
            raise CpBatchError(f"klt dry run did not confirm requested profile {self.image_profile!r} "
                               f"(job_ceiling.image_profile={resolved!r})")

        # klt 0.10.0 honors simlong but omits job_ceiling from deck dry runs.
        # Distinguish a validating client from one that ignores the selector:
        # change only the profile, keeping the same decks and relative paths.
        control = json.loads(request.read_text())
        control["batch"]["image_profile"] = "invalid-profile-probe"
        with tempfile.NamedTemporaryFile(mode="w", suffix=".json", dir=request.parent) as probe:
            json.dump(control, probe)
            probe.flush()
            rejected = self._profile_dry_run(Path(probe.name))
        error = error_envelope(rejected.stderr) or error_envelope(rejected.stdout) or {}
        if rejected.returncode == 0 or error.get("code") != "batch_image_profile_invalid":
            raise CpBatchError(f"klt dry run did not confirm support for image profile {self.image_profile!r}")

    def _submit(self, bdir: Path, wall_s: int) -> dict:
        cmd = [self.klt, "sim", str(bdir / REQUEST_NAME), "-o", str(bdir / "out"),
                "--backend", "batch", "--format", "json"]
        attempt = 0
        if self.attach_job_id:
            # Collect the job an earlier driver submitted. `--attach` launches
            # nothing: there is no capacity to wait for (klt refuses the two
            # flags together) and nothing to retry, so one invocation, judged
            # by the same report checks as a submit.
            cmd += ["--attach", self.attach_job_id]
            try:
                proc = self.runner(cmd, capture_output=True, text=True, timeout=wall_s + 1800)
            except (OSError, subprocess.TimeoutExpired) as e:
                raise OutcomeUnknown(f"klt sim --attach {self.attach_job_id} did not complete: {e}") from e
        else:
            if self.image_profile not in (None, "sim"):
                try:
                    self._confirm_image_profile(bdir / REQUEST_NAME)
                except CpBatchError as e:
                    raise NothingLaunched(str(e)) from e
            # Fleet is vCPU-budgeted: wait inside klt for capacity instead of
            # failing the step (host rule: every batch `klt sim` passes this).
            cmd += ["--wait-for-capacity", str(WAIT_FOR_CAPACITY_S)]
            try:
                proc, attempt = submit_with_capacity_retry(
                    cmd, runner=self.runner, timeout=wall_s + 1800, usable_exit=_USABLE_EXIT,
                    retries=self.capacity_retries, wait_s=self.capacity_wait_s,
                    sleep=self._sleep, log=self._log, label="run_corners.py")
            except (OSError, subprocess.TimeoutExpired) as e:
                raise OutcomeUnknown(f"klt sim did not complete: {e}") from e
        text = (proc.stdout or "") + (proc.stderr or "")
        if proc.stderr:
            (bdir / "stderr.log").write_text(proc.stderr)
        try:
            report = json.loads(proc.stdout)
        except (ValueError, TypeError):
            report = None
        has_report = isinstance(report, dict)
        if has_report:
            (bdir / "report.json").write_text(json.dumps(report, indent=1, sort_keys=True) + "\n")
        refusal = terminal_capacity_diagnostic(
            proc, _USABLE_EXIT, has_results=has_report and bool(report.get("units")))
        if refusal:
            raise NothingLaunched(f"{refusal}; gave up after {attempt} retries")
        if not has_report:
            if _looks_like_decks_unsupported(text):
                raise DecksUnsupported(
                    "the installed klt does not accept a decks[] request: "
                    f"{text.strip()[-1500:]}")
            # A signal death says nothing about the job it may have launched.
            raise (OutcomeUnknown if proc.returncode < 0 else CpBatchError)(
                f"klt sim exit {proc.returncode} with no JSON report: {text.strip()[-1500:]}")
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
        out_root = _report_outdir(report, bdir)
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
            for name in _unsharded_outputs(self.spec, unit.corner_id):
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

    def _ingest_cp_point(self, report: dict, unit, bdir: Path, plan,
                         *, shard_timeout_s: int | None = None) -> None:
        """Map a point's shard entries back to its one unit: every shard's
        returned dumps land beside the unit under their own names, its
        streams are concatenated (shard by shard, in order) into the unit's
        log, and per-shard outcomes travel on `NgspiceOutcome.shards` so the
        ordinary judge checks every shard's completion marker, exit code,
        errors and timeout individually (identifying any failing shard in the
        point's reason). The unit's `.spice` is the whole point's deck the
        shards were cut from."""
        by_id = {u.get("id"): u for u in report["units"]}
        out_root = _report_outdir(report, bdir)
        prefix = f"{unit.corner_id}-"
        logs, missing_all, returncodes, shard_outcomes = [], set(), [], []
        timed_out = False
        for shard in plan:
            deck_id = f"{unit.corner_id}{shard.deck_suffix}"
            entry = by_id.get(deck_id)
            if entry is None:
                raise CpBatchError(f"{deck_id}: shard missing from the deck-list report")
            _check_entry(deck_id, entry)
            udir = out_root / deck_id
            shard_log = _read_stream(udir, entry.get("stdout")) + _read_stream(udir, entry.get("stderr"))
            logs.append(f"===== {deck_id} =====\n" + shard_log)
            missing = set(entry.get("missing_outputs") or [])
            for name in shard.outputs(self.spec, prefix):
                src = udir / name
                if name not in missing and src.is_file():
                    shutil.copy2(src, unit.work_dir / name)
                else:
                    missing_all.add(name)
            shard_timed_out = bool(entry.get("timed_out"))
            shard_rc = _exit_code(entry)
            timed_out = timed_out or shard_timed_out
            returncodes.append(shard_rc)
            shard_outcomes.append(executor_mod.NgspiceOutcome(
                corner_id=deck_id,
                returncode=shard_rc,
                log_text=shard_log,
                log_path=unit.log_path,
                spice_path=unit.spice_path,
                timed_out=shard_timed_out,
                timeout_s=shard_timeout_s,
            ))
        log_text = "\n".join(logs)
        if missing_all:
            log_text += f"\nklt deck-list report: missing_outputs: {sorted(missing_all)}\n"
        unit.log_path.write_text(log_text)
        unit.spice_path.write_text(reroot_pdk(unit.netlist_text, str(self._pdk.pdk_root)))
        rc = next((r for r in returncodes if r != 0), 0)
        self._collected[unit.corner_id] = executor_mod.NgspiceOutcome(
            corner_id=unit.corner_id, returncode=_ENGINE_TIMEOUT_EXIT if timed_out else rc,
            log_text=log_text, log_path=unit.log_path, spice_path=unit.spice_path,
            timed_out=timed_out, shards=tuple(shard_outcomes),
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

    @property
    def jobs(self) -> list:
        """Group the results by the request that produced them, also after resume."""
        by_id = {}
        for corner_id, record in self._jobs_by_unit.items():
            key = record.get("job_id") or record.get("request_sha256") or corner_id
            if key not in by_id:
                by_id[key] = {**record, "corner_ids": []}
            by_id[key]["corner_ids"].append(corner_id)
        return list(by_id.values())

    @property
    def job(self) -> dict:
        return _rollup_jobs(self.jobs, unit_count=len(self._jobs_by_unit))

    def provenance(self) -> dict:
        return {"executor": BATCH_EXECUTOR, "job": self.job}


def _read_json(path: Path) -> dict:
    """A JSON object file, `{}` when it is absent or not one."""
    try:
        doc = json.loads(path.read_bytes())
    except (OSError, ValueError):
        return {}
    return doc if isinstance(doc, dict) else {}


def _report_remote(report: dict) -> dict:
    env = report.get("environment")
    remote = env.get("remote") if isinstance(env, dict) else None
    return remote if isinstance(remote, dict) else {}


def _report_job_id(report: dict) -> str | None:
    return _report_remote(report).get("job_id")


def _attempts(root: Path, corner_id: str) -> list:
    """The point's attempts that were set aside (`CpBatchBackend._set_aside`)."""
    return sorted(root.glob(f"{corner_id}.attempt-*"))


def _receipt(bdir: Path) -> dict:
    """What klt recorded about the job it staged, before its paid launch."""
    return _read_json(bdir / "out" / RECEIPT_NAME)


def _staged_job_id(bdir: Path) -> str | None:
    """The job a staged attempt names: klt's receipt, else the saved report."""
    return _receipt(bdir).get("job_id") or _report_job_id(_read_json(bdir / "report.json"))


def _diagnostic_codes(report: dict) -> set:
    units = report.get("units")
    return {d.get("code") for u in (units if isinstance(units, list) else [])
            for d in u.get("diagnostics") or []}


def _attempt_over(bdir: Path) -> bool:
    """True when the attempt's own files show that no result is coming: the
    fleet ended the job without one, or refused to launch it. A job klt only
    stopped watching (`batch_poll_timeout`) is not over, and a cancelled one is
    not known to be, whatever else the files say."""
    receipt, report = _receipt(bdir), _read_json(bdir / "report.json")
    if receipt.get("launch_refusal"):
        return True
    states = {receipt.get("state"), _report_remote(report).get("state")}
    codes = _diagnostic_codes(report)
    if "cancelled" in states or "batch_job_cancelled" in codes:
        return False
    return bool(states & set(_ENDED_STATES) or codes & {"batch_job_timeout", "batch_job_failed"})


def _never_launched(bdir: Path, error: CpBatchError) -> bool:
    """True when a failed submit launched nothing. klt writes its receipt
    before a paid launch, so one that exited by itself without leaving a
    receipt or a report had not got that far."""
    return isinstance(error, NothingLaunched) or not (
        isinstance(error, OutcomeUnknown) or _staged_job_id(bdir)
        or (bdir / "out" / RECEIPT_NAME).exists() or _read_json(bdir / "report.json").get("units"))


def _check_staged_inputs(bdir: Path, inputs: dict, repo_root: Path | None) -> None:
    """Refuse unless the staged attempt's inputs are the ones this run would
    submit, checkout paths in a deck's comments aside."""
    for name, current in inputs.items():
        try:
            staged = (bdir / name).read_bytes().decode()
        except (OSError, ValueError) as e:
            raise CpBatchError(f"{bdir}: cannot read the staged {name}: {e}") from e
        same = (checkpoint_mod.same_netlist_across_checkouts(staged, current, repo_root)
                if name.endswith(".spice") else staged == current)
        if not same:
            raise CpBatchError(f"{bdir}: the staged {name} differs from this run's; nothing was attached")


def _verify_cp_shard(bdir: Path, deck: dict, entry: dict, current: str, repo_root: Path | None) -> None:
    """Bind a complete klt unit to its original inputs and every returned dump."""
    label = deck["id"]
    udir = bdir / "out" / label
    record = json.loads((udir / "unit.json").read_bytes())
    key = record["key"]
    result = record["result"]
    if record["record_version"] != 1 or result["id"] != label or result["status"] != "pass":
        raise ValueError(f"{label} has no matching completion record")

    # Hash the submitted bytes before allowing a checkout prefix to change.
    name = deck["deck"]
    staged = (bdir / name).read_bytes()
    digest = report_mod.sha256_bytes(staged)
    if any(item["deck_sha256"] != digest for item in (entry, key, result)):
        raise ValueError(f"{label} has a different deck digest")
    if not checkpoint_mod.same_netlist_across_checkouts(staged.decode(), current, repo_root):
        raise ValueError(f"{name} differs from the current inputs")
    input_hashes = {i["name"]: report_mod.sha256_file(bdir / i["path"]) for i in deck["inputs"]}
    if key["inputs"] != input_hashes or key["includes"]:
        raise ValueError(f"{label} has different input digests")

    outputs = sorted(deck["outputs"])
    hashes = record["output_sha256"]
    if (key["outputs"] != outputs or sorted(result["outputs"]) != outputs
            or sorted(hashes) != outputs):
        raise ValueError(f"{label} has incomplete output proof")
    for name in outputs:
        digest, size = evidence_store_mod.sha256_file_with_size(udir / name)
        if not size or digest != hashes[name]:
            raise ValueError(f"{label} has an empty or mismatched dump {name}")


def _recover_cp_report(bdir: Path, inputs: dict, request: dict, repo_root: Path | None) -> dict:
    """An existing point may still be running. Only a complete collection for
    the same inputs can be ingested. Leave every other attempt for reconciliation."""
    try:
        for name in (REQUEST_NAME, ".spiceinit"):
            if (bdir / name).read_bytes() != inputs[name].encode():
                raise ValueError(f"{name} differs from the current inputs")
        report = json.loads((bdir / "report.json").read_bytes())
        job_id = report["environment"]["remote"]["job_id"]
        if report["mode"] != "decks" or not isinstance(job_id, str) or not job_id.strip():
            raise ValueError("expected a deck-list report with a job ID")
        out = bdir / "out"
        receipt = out / RECEIPT_NAME
        if receipt.exists() and json.loads(receipt.read_bytes())["job_id"] != job_id:
            raise ValueError("report and submit receipt name different jobs")
        entries = {entry["id"]: entry for entry in report["units"]}
        expected = {deck["id"] for deck in request["decks"]}
        if len(entries) != len(report["units"]) or entries.keys() != expected:
            raise ValueError("report does not cover the requested shards exactly once")
        for deck in request["decks"]:
            entry = entries[deck["id"]]
            _check_entry(deck["id"], entry)
            if (entry["status"] not in ("ok", "pass") or _exit_code(entry) != 0
                    or entry["missing_outputs"] or sorted(entry["outputs"]) != sorted(deck["outputs"])):
                raise ValueError(f"{deck['id']} did not return a complete result")
            for stream in ("stdout", "stderr"):
                path = out / entry[stream]
                if path.parent != out / deck["id"] or not path.is_file():
                    raise ValueError(f"missing {entry[stream]}")
            _verify_cp_shard(bdir, deck, entry, inputs[deck["deck"]], repo_root)
    except (OSError, KeyError, TypeError, ValueError) as exc:
        raise CpBatchError(
            f"{bdir}: cannot recover the staged point ({exc}). Preserve the files and "
            "reconcile the fleet job before retrying."
        ) from exc
    # Older clients recorded the original absolute outdir. A restored copy
    # must ingest the files just checked, even if the old path still exists.
    return {**report, "outdir": str(out)}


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


def _job_record(report: dict, version, *, deck_count: int, max_workers=None,
                sharding: dict | None = None, spiceinit_pin: str | None = None) -> dict:
    """One request's execution facts, as the record's execution note and the
    provenance read them."""
    env = report.get("environment") or {}
    remote = env.get("remote") or {}
    durations = sorted(
        float(u["duration_s"]) for u in report.get("units", [])
        if isinstance(u.get("duration_s"), (int, float))
    )
    ceiling_s, ceiling_source = _reported_ceiling(remote)
    job = {
        "job_id": remote.get("job_id"),
        "instance_type": remote.get("instance_type"),
        "lifecycle": remote.get("lifecycle"),
        # What the fleet reports the job ran under (`sim` when unset).
        "image_profile": remote.get("image_profile") or "sim",
        # The whole-job ceiling the client `klt` assessed the job against
        # and where it resolved it from (`fleet_config`/`request`/`env`/
        # `default`), both `None` when the report carries no assessment.
        "ceiling_s": ceiling_s,
        "ceiling_source": ceiling_source,
        "max_workers": max_workers,
        # The pool width the fleet reports the deck list ran on
        # (`environment.max_workers`), `None` when the report does not
        # say: the request's width is not evidence of what ran (issue #674).
        "observed_max_workers": _pool_width(env.get("max_workers")),
        "pool_diagnostic": _pool_diagnostic(remote.get("pool_diagnostic")),
        "longest_deck_s": durations[-1] if durations else None,
        "spiceinit_pin": spiceinit_pin,
        "runner_klt_version": remote.get("runner_klt_version"),
        "client_klt_version": remote.get("client_klt_version") or version,
        "installed_klt_version": version,
        "engine_version": env.get("engine_version"),
        "deck_count": deck_count,
        "dir": BATCH_DIR,
    }
    if sharding is not None:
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
    longest_vals = [j["longest_deck_s"] for j in jobs if isinstance(j.get("longest_deck_s"), (int, float))]
    rollup = {
        "job_id": first.get("job_id") if one else None,
        "job_ids": ids,
        "instance_type": first["instance_type"] if one else None,
        "instance_types": types,
        "lifecycle": first["lifecycle"] if one else None,
        "lifecycles": cycles,
        "image_profile": first.get("image_profile") or "sim",
        "ceiling_s": first.get("ceiling_s") if one else None,
        "ceiling_source": first.get("ceiling_source") if one else None,
        "max_workers": first.get("max_workers") if one else None,
        "observed_max_workers": first.get("observed_max_workers") if one else None,
        "pool_diagnostic": first.get("pool_diagnostic") if one else None,
        "longest_deck_s": max(longest_vals) if longest_vals else None,
        "runner_klt_version": first["runner_klt_version"],
        "client_klt_version": first["client_klt_version"],
        "installed_klt_version": first["installed_klt_version"],
        "engine_version": first["engine_version"],
        "unit_count": unit_count,
        "deck_count": sum(j["deck_count"] for j in jobs),
        "job_count": len(jobs),
        "dir": BATCH_DIR,
    }
    if not one or "spiceinit_pin" in first:
        rollup["spiceinit_pin"] = first.get("spiceinit_pin") if one else None
    if one and first.get("attach_job_id"):
        rollup["attach_job_id"] = first["attach_job_id"]
    sharding = first.get("sharding")
    if sharding is not None:
        durations = [j["sharding"].get("shard_duration_s") for j in jobs]
        durations = [d for d in durations if d]
        workers = sorted({
            j["sharding"].get("max_workers") for j in jobs if j["sharding"].get("max_workers") is not None
        })
        # A resumed campaign can span a change in settings. Only describe
        # them once if every job agrees, including which facts were saved.
        settings = [
            {k: v for k, v in j["sharding"].items()
             if k not in ("shard_duration_s", "max_workers", "job_ceiling")}
            for j in jobs
        ]
        rollup["sharding"] = {
            "max_workers": workers,
            "shard_duration_s": (
                {"min": min(d["min"] for d in durations), "max": max(d["max"] for d in durations),
                 "sum": math.fsum(d["sum"] for d in durations)}
                if durations else None
            ),
        }
        if all(s == settings[0] for s in settings):
            rollup["sharding"].update(settings[0], job_ceiling=sharding.get("job_ceiling"))
        else:
            rollup["sharding"]["by_job"] = [
                {"job_id": j.get("job_id"), **s} for j, s in zip(jobs, settings)
            ]
    elif not one:
        rollup["by_job"] = jobs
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


def _report_outdir(report: dict, bdir: Path) -> Path:
    """The directory `klt sim` collected the job into: the ``-o`` this harness
    passed. A ``schema_version`` 3 list report echoed it back as an absolute
    string (still honoured). Since klayout-tools#9226 (``schema_version`` 4)
    ``outdir`` is a ``{path, scope}`` object that never carries the absolute
    path -- the report is committed as evidence -- and a caller that controls
    the run resolves it from the ``--outdir`` it passed, which is
    ``<bdir>/out`` whatever the scope says.
    """
    outdir = report.get("outdir")
    if isinstance(outdir, dict):
        return bdir / "out"
    return Path(outdir or (bdir / "out"))


def _looks_like_decks_unsupported(text: str) -> bool:
    low = text.lower()
    return "decks" in low and ("unknown" in low or "unsupported" in low or "unrecognized" in low
                               or "netlist" in low)


def _reported_ceiling(remote: dict) -> tuple:
    """``(max_job_seconds, max_job_seconds_source)`` from a report's
    ``environment.remote.job_ceiling`` -- the client `klt`'s own pre-submit
    assessment of the job against the fleet's whole-job ceiling -- or
    ``(None, None)`` when the report carries none."""
    assessment = remote.get("job_ceiling")
    if not isinstance(assessment, dict):
        return None, None
    return assessment.get("max_job_seconds"), assessment.get("max_job_seconds_source")


def _ceiling_number(value):
    """`value` as a printable whole-job ceiling, or `None` when it is not a
    positive finite number (a report this code does not understand is not a
    ceiling to write into a record)."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if not math.isfinite(value) or value <= 0:
        return None
    return value


def _pool_width(value):
    """The worker-pool width the fleet reports the deck list ran on
    (`environment.max_workers`), or `None` when the report does not carry a
    positive integer there. The request's own width is never substituted: a
    record states what ran, and only the fleet's report says."""
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        return None
    return value


def _pool_diagnostic(value):
    """The fleet's `environment.remote.pool_diagnostic` (`code` and `message`),
    `None` when the report carries none."""
    if not isinstance(value, dict):
        return None
    return {"code": value.get("code"), "message": value.get("message")}


def _seconds(value) -> str:
    f = float(value)
    return str(int(f)) if f.is_integer() else f"{f:g}"


def _pool_note(job: dict) -> str:
    """The concurrency clause: the pool width the fleet reports the job ran
    on, against the one requested. A report that does not say is stated as
    not reported -- never the request restated as the fact (issue #674) --
    and the fleet's own `pool_diagnostic`, when it carried one, is quoted."""
    requested = job.get("max_workers")
    observed = job.get("observed_max_workers")
    if observed is None:
        note = (f"{requested} deck(s) requested at a time; the pool width the fleet ran "
                "was not reported")
    elif observed == requested:
        note = f"{observed} deck(s) at a time"
    else:
        note = (f"{requested} deck(s) requested at a time but the fleet ran {observed} "
                "at a time")
    diag = job.get("pool_diagnostic") or {}
    code, message = diag.get("code"), diag.get("message")
    if code or message:
        label = f"fleet pool diagnostic `{code}`" if code else "fleet pool diagnostic"
        note += f"; {label}" + (f": {message}" if message else "")
    return note


def _shard_settings_note(settings: dict) -> str:
    """Describe the saved request, leaving out facts older checkpoints lack."""
    cost = settings.get("transient_s")
    estimate = f"at {cost:g} s per transient " if cost is not None else ""
    estimate += (f"over the {settings['assumed_in_job_workers']} concurrent deck(s) "
                 "the runner is assumed to give it (`--batch-in-job-workers`")
    if "measured_in_job_workers" in settings and "measured_date" in settings:
        estimate += f", default {settings['measured_in_job_workers']} measured {settings['measured_date']}"
    estimate += ")"
    if "margin" in settings and "slack_s" in settings:
        estimate += f", x{settings['margin']:g} plus {settings['slack_s']} s"
    diagnostic = settings.get("diagnostic_deck")
    if diagnostic:
        # Issue #870: the re-runs are a deck of their own, so the count of
        # decks is one more than the count of transient shards.
        note = (
            f"{settings['shards_per_point']} decks for {settings['transient_count']} transients: "
            f"{settings['shards_per_point'] - 1} shard decks of at most "
            f"{settings['transients_per_shard']} (`--batch-transients-per-shard`) and, alone in the "
            f"last, the {diagnostic['rerun_count']} finer-grid diagnostic re-run(s) in the deck "
            f"`<corner-id>{diagnostic['suffix']}` -- never in the same ngspice invocation as a "
            "main-grid transient (issue #870). "
        )
    else:
        note = (
            f"{settings['shards_per_point']} shard decks for {settings['transient_count']} transients, "
            f"at most {settings['transients_per_shard']} per deck (`--batch-transients-per-shard`). "
        )
    note += (
        f"The request states a {settings['job_timeout_s']} s whole-job bound (estimated {estimate}). "
        f"The request asks for `options.max_workers` = {settings['requested_max_workers']}."
    )
    pin = settings.get("shard_spiceinit_pin")
    if pin:
        note += f" The shipped `.spiceinit` appends `{pin}` for each shard deck."
    return note


def _deck_job_note(job: dict) -> str:
    """The execution details of one unsharded request, as saved with its results."""
    profile = job.get("image_profile") or "sim"
    concurrency = _pool_note(job)
    longest = job.get("longest_deck_s")
    reported = _ceiling_number(job.get("ceiling_s"))
    if reported is not None:
        source = job.get("ceiling_source")
        ceiling = (f"whole-job ceiling {_seconds(reported)} s, reported by klt"
                   + (f": max_job_seconds from {source}" if source else ""))
    else:
        # The report carried no ceiling: this repo's own figure for the
        # profile, which it believes about the fleet and cannot check against
        # it (the source lives in another repo). A direct lookup: a profile
        # without a ceiling is a bug to raise on, never a `?` in a record.
        configured = executor_mod.BATCH_IMAGE_PROFILE_CEILING_S[profile]
        ceiling = (f"whole-job ceiling {_seconds(configured)} s, "
                   "this repo's configured figure for the profile, not a reported one")
    pin = job.get("spiceinit_pin")
    pin_note = ""
    if pin:
        pin_note = f" The shipped `.spiceinit` appends `{pin}` for each deck."
    elif "spiceinit_pin" in job:
        pin_note = " The harness shipped the repository `.spiceinit` without an added thread pin."
    attach_note = ""
    if job.get("attach_job_id"):
        attach_note = (f" Collected with `--attach {job['attach_job_id']}`: this run submitted "
                       "nothing; klt polled and collected the job an earlier driver had submitted, "
                       "and the decks it ran are the job's own.")
    return (
        f"instance_type: `{job.get('instance_type')}`, lifecycle: `{job.get('lifecycle')}`, "
        f"fleet image profile `{profile}` ({ceiling}), {concurrency}, "
        + (f"longest deck {longest:.1f} s, " if isinstance(longest, (int, float)) else "")
        + f"ngspice {job.get('engine_version')}, "
        f"runner klt {job.get('runner_klt_version')} / client klt {job.get('client_klt_version')} "
        f"(installed `klt --version`: {job.get('installed_klt_version')})."
        + pin_note + attach_note
    )


def execution_note(prov: dict) -> str:
    job = prov.get("job") or {}
    if not job:
        return ""
    sharding = job.get("sharding")
    if not sharding:
        if "by_job" in job:
            summary = (f"{job['unit_count']} points from {job['deck_count']} deck submissions "
                       f"across {job['job_count']} jobs.")
            for request in job["by_job"]:
                corners = ", ".join(f"`{c}`" for c in sorted(request["corner_ids"]))
                job_id = request.get("job_id") or "unreported"
                summary += (f" Job `{job_id}` supplied {corners} "
                            f"({request['deck_count']} deck(s) submitted), {_deck_job_note(request)}")
        else:
            decks = job.get("deck_count", job.get("unit_count", "?"))
            summary = (f"{decks} deck(s) in one job, job_id: `{job.get('job_id') or 'unreported'}`, "
                       + _deck_job_note(job))
        return (
            "executor: `batch` (`klt sim --backend batch`, `decks[]` deck-list request, S3 job "
            f"contract), {summary} The fleet runs each caller-composed deck byte-for-byte "
            "with `ngspice -b`. The only difference from the local netlist is this host's "
            "absolute PDK root rewritten to `$PDK_ROOT`, which "
            "the fleet resolves from its own image (the model identity is the image's, not the local "
            "pinned install). The returned dump files are reduced and the returned log judged by "
            "exactly the code a local unit uses."
        )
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
    n_jobs = int(job.get("job_count", 1) or 1)
    jobs_phrase = "one job" if n_jobs == 1 else f"{n_jobs} job(s)"
    workers = sharding.get("max_workers") or []
    durations = sharding.get("shard_duration_s") or {}
    if "by_job" in sharding:
        settings_note = " ".join(
            f"Job `{s['job_id']}`: {_shard_settings_note(s)}" for s in sharding["by_job"]
        )
    else:
        settings_note = _shard_settings_note(sharding)
    ceiling_s = sharding.get("ceiling_s")
    ceiling = f"{ceiling_s} s " if ceiling_s is not None else ""
    return (
        "executor: `batch` (`klt sim --backend batch`, `decks[]` deck-list request, S3 job "
        f"contract), {job.get('deck_count', '?')} deck(s) in {jobs_phrase}, "
        + identity + versions +
        "Each PVT point runs in one job, with transients cut into contiguous shards in execution "
        "order, the operating point in the first. Each deck is the point's own patched "
        "netlist with only its share of the `.control` block -- same header, `save` set and "
        "completion marker -- and every transient keeps its dump name, so the returned files are "
        "reduced and judged by exactly the code a local unit uses. "
        + settings_note +
        f" A point bound over the fleet's {ceiling}"
        "whole-job ceiling is refused by the harness before anything is submitted (`klt` does "
        "not enforce its ceiling for a deck-list request). The job's report says the pool that ran was "
        + (", ".join(str(w) for w in workers) or "unset")
        + ". Shard duration "
        + (f"min {durations['min']:.0f} s / max {durations['max']:.0f} s, {durations['sum']:.0f} s "
           "of engine time in all." if durations else "not reported.")
        + " The local host's absolute PDK root is rewritten "
        "to `$PDK_ROOT`, which the fleet resolves from its own image (the model identity is "
        "the image's, not the local pinned install)."
    )
