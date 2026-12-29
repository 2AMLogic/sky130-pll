"""Where one ngspice unit actually runs: the harness's execution backends.

This module is the seam issue #146 adds between "which units this campaign
runs" (`sim/harness/cli.py`) and "where each unit's `ngspice -b` process
executes". Everything else about a unit -- how its netlist was patched
(`runner.patch_netlist`), how its log is judged (`runner.judge`), how its
waveform dumps are reduced to measurements (`measure.py`/`acmeasure.py`) --
is deliberately **outside** this seam and identical for every backend, so a
unit run elsewhere is judged by exactly the same criterion as a local
one.

Backends
--------

- :class:`LocalBackend` (``--executor local``, the default) runs
  ``ngspice -b`` as a subprocess on this host. It is byte-for-byte the code
  path every record in `sim/` was minted by, and it is stdlib-only. A unit
  whose manifest gives it further decks (a ``cp`` point with diagnostic
  re-runs, issue #870) runs one invocation per deck, never two decks in one
  process.
- The ``batch`` backend (``--executor batch``, `sim/harness/cp_klt.py`, issue
  #290) submits the unit set to the Spot batch fleet as `klt sim`
  ``decks[]`` requests: a ``cp`` point as one request of shard decks per
  point (issue #625; one deck per point outruns the fleet's whole-job
  ceiling), and transient ``measure`` (issue #365), ``ac`` and bare-analysis
  plumbing manifests (issue #653) as one request for the whole set. Only
  `cp` and `ac` are auto-routed to it on a host that exports
  ``KLT_SIM_BACKEND=batch``: both are cheap decks, so the dispatch-host rule
  (a grid never runs locally there) applies to them without launching a job
  the whole-job ceiling will kill. A `measure` manifest uses it only when
  asked for (issue #366), and so does a plumbing manifest -- "no analysis
  block" is not a positive identification of a deck the route knows how to
  carry. The backend **never falls back to local**: a refused or failed
  submit raises. ``--jobs`` is the fleet job's worker-pool width for
  unsharded manifests, and a manifest's ``"batch_image_profile"`` key
  (``sim``/``simlong``/``simxlong``) selects the fleet profile, i.e. the
  whole-job ceiling
  the job is killed at.

There is no ``remote`` backend. Issue #425 retired ``--executor remote`` (the
SSH-fleet ``RemoteBackend`` of issue #146, its ``SKY130_PLL_REMOTE_*``
credential variables, and its silent fallback to local); ``batch`` through
`klt sim` is the fleet route.

:class:`ExecutionBackend` is intentionally a small ABC over a single verb
(``execute(unit) -> outcome``) plus an optional batch ``stage(units)``.

Dependency discipline
---------------------

The harness is stdlib-only (see `sim/harness/README.md`), so a
``--executor local`` run -- and therefore every existing invocation, CI
included -- has no third-party dependency whatsoever. `runner` is likewise
imported lazily inside the method that needs it, so `runner` can import this
module at module scope without a cycle.
"""

from __future__ import annotations

import abc
from dataclasses import dataclass
from pathlib import Path

#: The `--executor` choices, in the order argparse should offer them.
EXECUTORS = ("local", "batch")
DEFAULT_EXECUTOR = "local"

# --------------------------------------------------------------------------- #
# The unit / outcome pair every backend speaks
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class NgspiceDeck:
    """A further deck of a unit that runs in an ngspice invocation of its
    own, never together with the unit's own netlist (issue #870: a `cp`
    point's finer-grid diagnostic re-runs).

    `suffix` is appended to the unit's corner id to name the invocation and
    its files on both routes: the local path writes `<corner-id><suffix>.spice`
    and `.log`, the batch route ships it as the `decks[]` entry of that id.
    Both are matched by `runner.purge_unit_artifacts`'s `<corner-id>-*`
    pattern, so a re-run of the unit starts the pair from a clean slate."""

    suffix: str
    netlist_text: str


@dataclass(frozen=True)
class NgspiceUnit:
    """One patched netlist to run, plus the judge's own two inputs.

    `completion_marker` and `timeout_s` travel with the unit rather than
    being re-derived per backend, so a unit run elsewhere is judged against exactly
    the marker and budget its manifest declares.

    `extra_decks` are the unit's other invocations (empty for every manifest
    but a `cp` one with a `diagnostic` block). An executor runs each of them
    as its own ngspice process, after and apart from `netlist_text`, and hands
    back one outcome whose `shards` are the invocations, so the judge checks
    each one individually.
    """

    corner_id: str
    netlist_text: str
    work_dir: Path
    completion_marker: str
    timeout_s: int
    extra_decks: tuple[NgspiceDeck, ...] = ()

    @property
    def spice_path(self) -> Path:
        return self.work_dir / f"{self.corner_id}.spice"

    @property
    def log_path(self) -> Path:
        return self.work_dir / f"{self.corner_id}.log"


@dataclass(frozen=True)
class NgspiceOutcome:
    """What a backend hands back: the raw material the judge reads.

    Deliberately *not* a verdict -- `runner.judge` turns this into
    (passed, reason), identically for every backend. When a point was split
    across several ngspice invocations (`cp` on the batch route, one per
    shard deck; a `cp` point with diagnostic re-runs on the local route, one
    per deck), `shards` holds one `NgspiceOutcome` per invocation so the
    judge applies the ordinary completion check to every one individually
    rather than letting one invocation's marker mask another's failure;
    `timeout_s` carries an invocation's own budget when it differs from the
    whole-point budget.
    """

    corner_id: str
    returncode: int
    log_text: str
    log_path: Path
    spice_path: Path
    timed_out: bool = False
    shards: tuple[NgspiceOutcome, ...] = ()
    timeout_s: int | None = None


# --------------------------------------------------------------------------- #
# The backend ABC
# --------------------------------------------------------------------------- #


class ExecutionBackend(abc.ABC):
    """Run ngspice units somewhere. One verb, one optional batch hook."""

    #: What actually ran the units (`"local"`/`"batch"`).
    name: str = "local"

    #: True when each unit is submitted as its own fleet job (`cp` sharding):
    #: the CLI stages, judges, reduces and checkpoints each unit before
    #: submitting the next one instead of staging the whole grid up front.
    stages_per_unit: bool = False

    def stage(self, units: list[NgspiceUnit]) -> None:
        """Prepare the whole unit set before any of it is judged.

        The local backend has nothing to do here (every unit is independent
        and runs on demand); the batch backend runs the entire set on the
        fleet in one shot, because provisioning is per-campaign, not
        per-unit.
        """

    def stage_unit(self, unit: NgspiceUnit) -> None:
        """Stage one unit on demand (used when `stages_per_unit` is True)."""
        self.stage([unit])

    def finish_unit(self, work_dir: Path, corner_id: str) -> None:
        """Release a staged unit's temporary files after its result is saved."""

    def job_for(self, corner_id: str) -> dict | None:
        """Per-unit job provenance recorded alongside a checkpointed unit, or
        `None` when the backend has none to persist per unit."""
        return None

    def restore_jobs(self, jobs: dict) -> None:
        """Reload per-unit job provenance persisted in a resumed checkpoint."""

    @abc.abstractmethod
    def execute(self, unit: NgspiceUnit) -> NgspiceOutcome:
        """Run (or serve an already-collected result for) one unit."""

    def provenance(self) -> dict | None:
        """The execution-model facts this backend contributes to the
        evidence record, or `None` to contribute nothing.

        `None` is what a plain `--executor local` run returns, which is why
        such a record is byte-for-byte what the same run produced before
        this seam existed.
        """
        return None


# --------------------------------------------------------------------------- #
# local
# --------------------------------------------------------------------------- #


class LocalBackend(ExecutionBackend):
    """`ngspice -b` as a subprocess on this host -- today's behaviour,
    unchanged for a unit that is one deck. A unit with `extra_decks` (issue
    #870) is one invocation per deck, run by `runner.run_ngspice_locally`;
    what ran is read off the units themselves (`local_provenance`), so this
    backend stays stateless."""

    name = "local"

    def __init__(self, *, pdk, spiceinit: Path):
        self._pdk = pdk
        self._spiceinit = spiceinit

    def execute(self, unit: NgspiceUnit) -> NgspiceOutcome:
        from . import runner as runner_mod  # lazy: runner imports this module

        return runner_mod.run_ngspice_locally(
            unit, pdk=self._pdk, spiceinit=self._spiceinit
        )


def local_provenance(units) -> dict | None:
    """The local route's provenance: the ngspice invocations each of `units`
    ran as, when a unit is more than one deck (`NgspiceUnit.extra_decks`,
    issue #870); `None` when every unit is one deck, which is what leaves a
    plain local record's shape unchanged.

    Read off the units rather than off a backend: the local route runs every
    unit through a `LocalBackend` of its own, and `runner.prepare_point` is
    pure, so a unit's decks *are* the invocations it ran -- for the units of
    an earlier resumed segment too, whose manifest and netlist the checkpoint
    fingerprint holds identical.
    """
    split = {
        u.corner_id: [u.corner_id, *(u.corner_id + d.suffix for d in u.extra_decks)]
        for u in sorted(units, key=lambda u: u.corner_id)
        if u.extra_decks
    }
    if not split:
        return None
    return {"executor": LocalBackend.name, "invocations": split}


def local_execution_note(provenance: dict | None) -> str | None:
    """The record's executor note for the local route's provenance
    (:func:`local_provenance`): the ngspice invocations each PVT point ran
    as, when a point is more than one deck (a `cp` point with diagnostic
    re-runs, issue #870). `None` when no such unit exists, which is what
    leaves a plain local record's shape unchanged."""
    invocations = (provenance or {}).get("invocations") or {}
    if not invocations:
        return None
    from . import cpmeasure as cp_mod  # lazy: names the one deck suffix in use

    why = {
        cp_mod.DIAGNOSTIC_DECK_SUFFIX:
            "the finer-grid diagnostic re-runs alone, never in the same invocation "
            "as a main-grid transient",
    }

    def decks_of(cid: str, suffixes) -> str:
        """The files one point ran, from its corner id and its decks' suffixes."""
        text = f"`{cid}.spice` (the operating point and every main-grid transient)"
        for suffix in suffixes[1:]:
            text += f", then `{cid}{suffix}.spice` ({why.get(suffix, 'run alone')})"
        return text

    shapes = {cid: tuple(deck[len(cid):] for deck in ran) for cid, ran in invocations.items()}
    if len(set(shapes.values())) == 1:
        example, suffixes = next(iter(shapes.items()))
        # One point: name its files. Several: they differ only in corner id.
        shown = example if len(shapes) == 1 else "<corner-id>"
        ran = (f"Each of the {len(shapes)} PVT point(s) ran as {len(suffixes)} ngspice "
               "invocation(s): " + decks_of(shown, suffixes))
    else:
        ran = "The PVT points ran as different sets of ngspice invocations: " + "; ".join(
            f"`{cid}` as {len(suffixes)}: {decks_of(cid, suffixes)}" for cid, suffixes in sorted(shapes.items())
        )
    return (
        "executor: `local` (`ngspice -b` on this host, one process per deck). " + ran +
        " (issue #870). Each invocation is judged on its own -- exit code, completion "
        "marker, no `Error:` line -- so a failure in any of them fails the point naming "
        "that invocation; every dump lands beside the unit under its own name, and the "
        "set is reduced by the unchanged reducer."
    )


# --------------------------------------------------------------------------- #
# selection
# --------------------------------------------------------------------------- #


class ExecutorRefused(ValueError):
    """The requested executor cannot be used for this manifest on this host."""


def resolve_name(cli_value: str | None, manifest: dict, environ: dict | None = None) -> str:
    """`--executor` wins; otherwise the manifest's own `executor` key; else a
    `cp` or `ac` manifest on a host that exports `KLT_SIM_BACKEND=batch`
    routes to `batch` (the dispatch-host rule: a grid never runs locally
    there); else `local`. An unknown name is rejected by the caller.

    Raises :class:`ExecutorRefused` for `remote` (retired, issue #425) and for
    `batch` on a manifest the deck-list route does not admit
    (:func:`batch_admits`). Only `cp` and `ac` auto-route to `batch`; a
    `measure` or a bare plumbing manifest uses it when asked for.
    """
    from . import cp_klt  # lazy: cp_klt imports this module

    explicit = cli_value or manifest.get("executor")
    on_batch_host = cp_klt.batch_requested(environ)
    if explicit:
        name = explicit.strip()
        if name == "remote":
            raise ExecutorRefused(
                "--executor remote was retired (issue #425); use --executor batch "
                "(klt sim --backend batch) or --executor local"
            )
        if name == "batch" and not batch_admits(manifest):
            raise ExecutorRefused(
                "--executor batch is implemented for `cp`, transient `measure`, "
                "`ac` and bare-analysis plumbing manifests only (it submits each "
                "patched deck as a klt sim decks[] request)"
            )
        return name
    if (manifest.get("cp") or manifest.get("ac")) and on_batch_host:
        return "batch"
    return DEFAULT_EXECUTOR


#: The manifest blocks that name their own waveform dumps and so travel the
#: deck-list route with those dumps declared as the unit's outputs.
ANALYSIS_BLOCKS = ("cp", "measure", "ac")


def is_plumbing(manifest: dict) -> bool:
    """True for a manifest with none of :data:`ANALYSIS_BLOCKS`: its schematic
    carries its own analysis card (e.g. `sim/pll`'s `.tran`) and the harness
    injects nothing, so its unit promises no dump."""
    return not any(manifest.get(block) for block in ANALYSIS_BLOCKS)


def batch_admits(manifest: dict) -> bool:
    """Whether the deck-list route (`cp_klt.CpBatchBackend`) carries this manifest.

    It carries a manifest with an analysis block, or a bare **plumbing**
    manifest -- but only one the PVT runner can run, i.e. with a
    `schematic`. A manifest with no analysis block and no `schematic` (`{}`,
    or the Fmax driver's: `search`/`moduli`, each modulus naming its own
    schematic) is not admitted: the Fmax driver owns its own batch route and
    resolves `batch` itself (issue #417).
    """
    return not is_plumbing(manifest) or "schematic" in manifest


def build(
    name: str, *, pdk, spiceinit: Path, jobs: int, manifest: dict, log=print,
    transients_per_shard: int | None = None, in_job_workers: int | None = None,
    repo_root: Path | None = None, attach_job_id: str | None = None,
) -> ExecutionBackend:
    """Construct the backend `name` names. Never touches the network.

    A `cp` manifest hands the backend the manifest's `supply_pattern`, which
    the shards' control blocks are rebuilt through, sizes the worker pool it
    asks for itself (`cp_klt.FLEET_PHYSICAL_CORES`), and takes the pool the
    job's bound is stated from (`in_job_workers`, the measured
    `cp_klt.MEASURED_IN_JOB_WORKERS` unless given). `--jobs` is the
    worker-pool width (`max(1, int(jobs))`) for unsharded manifests, and
    `batch_image_profile` selects the fleet profile. `attach_job_id` makes a
    `batch` backend collect that one fleet job instead of submitting
    (`run_corners.py --attach`, issue #859); a `cp` manifest is refused it,
    since each of its points is a job of its own."""
    if name == "local":
        return LocalBackend(pdk=pdk, spiceinit=spiceinit)
    if name == "batch":
        from . import cp_klt  # lazy: cp_klt imports this module
        from . import acmeasure as ac_mod
        from . import cpmeasure as cp_mod
        from . import measure as measure_mod

        cp_spec = cp_mod.CpSpec.from_manifest(manifest)
        if attach_job_id and cp_spec is not None:
            raise ExecutorRefused(
                "--attach collects one fleet job for the whole set, and a `cp` manifest "
                "submits one job per PVT point; attach to a point's job with "
                "`klt sim <request.json> --backend batch --attach <job-id>` instead"
            )
        extra: dict = {}
        if cp_spec is not None:
            # A `cp` point sizes its own request pool (one worker per shard,
            # capped at the fleet instance's physical cores) in `_stage_cp_point`.
            extra = dict(
                supply_pattern=manifest.get("supply_pattern"),
                transients_per_shard=(
                    cp_klt.DEFAULT_TRANSIENTS_PER_SHARD if transients_per_shard is None
                    else int(transients_per_shard)
                ),
                in_job_workers=(
                    cp_klt.MEASURED_IN_JOB_WORKERS if in_job_workers is None
                    else int(in_job_workers)
                ),
            )
        return cp_klt.CpBatchBackend(
            pdk=pdk,
            repo_root=repo_root,
            spiceinit=spiceinit,
            cp_spec=cp_spec,
            measure_spec=measure_mod.MeasureSpec.from_manifest(manifest),
            ac_spec=ac_mod.AcSpec.from_manifest(manifest),
            # A bare deck promises no dump; the backend says so explicitly
            # rather than reading "no spec" as a wiring bug.
            plumbing=is_plumbing(manifest),
            log=log,
            # `--jobs` is the worker-pool width on every backend: the fleet
            # job runs this many decks at once (bounded by the instance's
            # physical cores), so a campaign sized to the whole-job ceiling
            # is not stretched over `ceil(n / 2)` serial waves.
            max_workers=max(1, int(jobs)),
            image_profile=batch_image_profile(manifest),
            attach_job_id=attach_job_id,
            **extra,
        )
    raise ValueError(f"unknown executor {name!r} (known: {', '.join(EXECUTORS)})")


#: The fleet profiles a deck-list job may ask for by name, each mapped to the
#: whole-job ceiling in seconds the fleet kills it at (2am
#: `infra/aws/batch-fleet.env`, which this repo cannot read): `sim` is the
#: default 3600 s ceiling, `simlong` the opt-in 7200 s one and `simxlong` the
#: opt-in 14400 s one (issue #629), both on the same image. The installed `klt`
#: has its own list of names it accepts and refuses any other before a submit
#: (`simxlong`: 2AMLogic/klayout-tools#10889).
#: One mapping, so a profile cannot exist without a ceiling (issue #639): the
#: names a manifest may ask for are its keys (:data:`BATCH_IMAGE_PROFILES`),
#: and a record's Execution bullet prints a profile's value only when the job
#: report carries no ceiling of its own, labelled as this repo's configured
#: figure rather than a reported fact.
BATCH_IMAGE_PROFILE_CEILING_S = {"sim": 3600, "simlong": 7200, "simxlong": 14400}

#: The profile names a manifest's `"batch_image_profile"` may ask for: the
#: key view of :data:`BATCH_IMAGE_PROFILE_CEILING_S`.
BATCH_IMAGE_PROFILES = tuple(BATCH_IMAGE_PROFILE_CEILING_S)


def batch_image_profile(manifest: dict) -> str | None:
    """The manifest's `"batch_image_profile"` key, or `None` for the fleet default.

    Raises :class:`ExecutorRefused` for any value but :data:`BATCH_IMAGE_PROFILES`
    -- a misspelt profile would otherwise be launched under the default ceiling
    and killed there, since only the fleet raises on an unknown tag.
    """
    profile = manifest.get("batch_image_profile")
    if profile is None:
        return None
    if profile not in BATCH_IMAGE_PROFILES:
        raise ExecutorRefused(
            f"manifest batch_image_profile {profile!r} is not one of "
            f"{', '.join(BATCH_IMAGE_PROFILES)}"
        )
    return profile
