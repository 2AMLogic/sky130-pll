"""Netlist a testbench schematic once, patch it per PVT point, and run ngspice.

Netlisting goes through xschem exactly once per run (the DUT does not change
across corner points); each point's process/supply/temperature is applied by
regex-patching the netlisted text per the manifest's own `corner_pattern` /
`supply_pattern`, plus a `.temp <T>` line inserted before `.end`. This keeps
the harness generic (it does not need to understand the DUT's topology) while
still driving real per-corner ngspice runs.
"""

from __future__ import annotations

import contextlib
import os
import re
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from . import acmeasure as ac_mod
from . import cpmeasure as cp_mod
from . import executor as executor_mod
from . import klt_submit
from . import measure as measure_mod
from .corners import PvtPoint
from .montecarlo import McTrial
from .pdk import ResolvedPdk

COMPLETION_MARKER = "Total analysis time"
ERROR_LINE_RE = re.compile(r"^\s*[Ee]rror[: ]")
# An analysis ngspice gave up on mid-run reports on lines of its own -- the
# detail line carries the instant and the node, and a trailing
# `<analysis> simulation(s) aborted` line closes it -- neither of which
# begins with `Error:`, so ERROR_LINE_RE cannot see them. A multi-analysis
# `.control` block carries on past the abort, and at exit ngspice then
# complains `Error: incomplete or empty netlist ... no simulations run!`
# regardless, the one `Error:` line such a log holds (#654). The complaint is
# only true when no analysis produced data, which `No. of Data Rows` (printed
# for an aborted analysis too, with its partial count) or the completion
# marker refutes.
ABORT_DETAIL_RE = re.compile(r"^\s*doAnalyses:\s*\w+:\s+Timestep too small\b")
ABORTED_ANALYSIS_RE = re.compile(r"^\s*(?:\w+\s+)?simulation\(s\)\s+aborted\s*$")
EMPTY_NETLIST_ERROR_RE = re.compile(r"^\s*Error: incomplete or empty netlist\s*$")
DATA_ROWS_RE = re.compile(r"^\s*No\. of Data Rows\s*:\s*(\d+)")
# Anchor on a line that is exactly `.end` (case-insensitive, optional
# trailing whitespace) -- a naive substring match on ".end" also hits
# "**.ends" (the subckt terminator xschem emits earlier in the file), which
# corrupts the netlist into an unbalanced .subckt/.ends pair. Shared by both
# the PVT and Monte Carlo patchers below.
_END_CARD_RE = re.compile(r"^(\s*\.end\s*)$", re.IGNORECASE | re.MULTILINE)


class NetlistError(RuntimeError):
    pass


@dataclass(frozen=True)
class PointResult:
    point: PvtPoint
    passed: bool
    reason: str
    # Empty for a plumbing-only manifest (no `measure` block); otherwise one
    # entry per swept operating point of this PVT point -- see
    # sim/harness/measure.py.
    measurements: tuple = ()


@dataclass(frozen=True)
class McTrialResult:
    trial: McTrial
    passed: bool
    reason: str
    # Empty for a manifest with no `measure` block (a plumbing-only Monte
    # Carlo campaign, e.g. sim/pdk-smoke); one entry otherwise -- see
    # sim/harness/measure.py. This is what lets a statistical campaign gate
    # on a manifest-stated bound (e.g. row 9's period-jitter bound) per
    # trial, the same way `PointResult.measurements` does for a PVT point.
    measurements: tuple = ()


def netlist_schematic(
    pdk: ResolvedPdk, xschemrc: Path, schematic: Path, out_dir: Path, repo_root: Path
) -> str:
    """Netlist `schematic` via `klt netlist` (headless xschem), against the resolved PDK.

    Returns the netlisted text. Raises NetlistError on any nonzero exit or
    missing output file.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = schematic.stem
    netlist_path = out_dir / f"{stem}.spice"
    # `klt netlist` owns the headless xschem invocation (forces -x/-n/-s/-q and
    # kills a hung run); a raw `xschem` can hang the host in the Tk event loop.
    # The binary is `SKY130_PLL_KLT`, else `klt` from PATH -- the selection
    # `klt sim` and `klt artifact put` use for the same run.
    cmd = [
        klt_submit.klt_command(),
        "netlist",
        "--rcfile",
        str(xschemrc),
        "-o",
        str(netlist_path),
        str(schematic),
    ]
    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        cwd=repo_root,
        env=_env_with_pdk(pdk),
        timeout=180,
    )
    if proc.returncode != 0 or not netlist_path.is_file():
        raise NetlistError(
            f"klt netlist failed (exit {proc.returncode}):\n"
            f"stdout:\n{proc.stdout}\nstderr:\n{proc.stderr}"
        )
    return netlist_path.read_text()


def _env_with_pdk(pdk: ResolvedPdk) -> dict:
    import os

    env = dict(os.environ)
    env.update(pdk.as_env())
    return env


def _substitute_corner_and_supply(netlist_text: str, manifest: dict, corner_label: str, supply_v: float) -> str:
    """Apply the manifest's `corner_pattern`/`supply_pattern` substitutions.

    Shared by `patch_netlist` (PVT) and `patch_netlist_mc` (Monte Carlo),
    which differ only in which corner label and supply value they select.

    `supply_pattern` may be `null` (or absent) for a DUT that **has no supply
    terminal** -- `sim/loop-ac`'s DUT is `design/loop-filter`'s passive R/C
    network, which connects to no rail at all, so there is nothing in its
    netlist a supply substitution could honestly patch. Declaring the pattern
    null says that explicitly, instead of adding a decorative supply source to
    the testbench so a regex has something to match. Corner substitution is
    still mandatory: process corner and temperature both genuinely move a
    passive sky130 network.
    """
    corner_re = re.compile(manifest["corner_pattern"])
    if not corner_re.search(netlist_text):
        raise NetlistError(f"corner_pattern {manifest['corner_pattern']!r} matched nothing")
    text = corner_re.sub(lambda m: f"{m.group(1)}{corner_label}", netlist_text)

    supply_pattern = manifest.get("supply_pattern")
    if supply_pattern is None:
        return text

    supply_re = re.compile(supply_pattern)
    if not supply_re.search(text):
        raise NetlistError(f"supply_pattern {supply_pattern!r} matched nothing")
    return supply_re.sub(lambda m: f"{m.group(1)}{supply_v:g}", text)


def _patch_with(netlist_text: str, manifest: dict, point: PvtPoint, injected: str) -> str:
    """Patch `netlist_text` for `point` -- corner, supply, then `injected`
    ahead of the `.end` card -- the one patcher behind a unit's own deck and
    each of its further decks, so those differ in nothing but `injected`."""
    text = _substitute_corner_and_supply(netlist_text, manifest, point.corner, point.supply_v)

    if not _END_CARD_RE.search(text):
        raise NetlistError("patched netlist has no standalone .end card to anchor .temp before")
    return _END_CARD_RE.sub(lambda m: f"{injected}{m.group(1)}", text, count=1)


def patch_netlist(
    netlist_text: str,
    manifest: dict,
    point: PvtPoint,
    spec=None,
    prefix: str = "",
    ac_spec=None,
    cp_spec=None,
) -> str:
    injected = f".temp {point.temp_c:g}\n"
    if spec is not None:
        # A measurement manifest owns the analysis: the testbench schematic
        # carries no `.tran` card, and the harness injects the transient
        # window, initial conditions and waveform dumps from the manifest's
        # `measure` block. That is what makes the window (e.g. sim/pll's
        # lock-capable one) a manifest knob rather than a schematic edit.
        injected += measure_mod.build_control_block(spec, prefix)
    elif ac_spec is not None:
        # Same ownership rule for an AC manifest: the schematic carries no
        # `.ac` card, and the harness injects the frequency sweep plus the
        # per-swept-point loop-gain `alter` from the manifest's `ac` block
        # (see sim/harness/acmeasure.py).
        injected += ac_mod.build_ac_control_block(ac_spec, prefix)
    elif cp_spec is not None:
        # And for a charge-pump manifest: the harness injects the operating
        # point and every VCTRL x phase-offset transient of the main grid
        # from the manifest's `cp` block, at this point's own supply (see
        # sim/harness/cpmeasure.py). The finer-grid diagnostic re-runs are
        # not in this deck: they run in an invocation of their own
        # (`cp_diagnostic_deck`, issue #870), never after a main-grid
        # transient in the same ngspice process.
        injected += cp_mod.build_cp_control_block(
            cp_spec, point.supply_v, prefix, include_diagnostic=False
        )
    return _patch_with(netlist_text, manifest, point, injected)


def cp_diagnostic_deck(
    netlist_text: str,
    manifest: dict,
    point: PvtPoint,
    cp_spec,
    prefix: str = "",
) -> executor_mod.NgspiceDeck:
    """The further deck of a `cp` point whose manifest declares a
    `diagnostic` block (issue #870): the point's own patched netlist with
    only the finer-grid diagnostic re-runs for its control block, run in an
    ngspice invocation of its own as `<corner-id>-diag`.

    Patched by the same patcher as the unit's own deck (`_patch_with`), so
    the two differ in nothing but the control block. The batch route ships
    the same block as the point's `-diag` shard deck (`cp_klt.shard_plan`)."""
    block = cp_mod.build_cp_diagnostic_block(cp_spec, point.supply_v, prefix)
    text = _patch_with(netlist_text, manifest, point, f".temp {point.temp_c:g}\n" + block)
    return executor_mod.NgspiceDeck(suffix=cp_mod.DIAGNOSTIC_DECK_SUFFIX, netlist_text=text)


def patch_netlist_mc(
    netlist_text: str,
    manifest: dict,
    trial: McTrial,
    spec=None,
    prefix: str = "",
) -> str:
    """Patch a netlisted DUT for one sky130 Monte Carlo trial.

    Reuses the manifest's `corner_pattern`/`supply_pattern` (same as
    `patch_netlist`) to select `trial.lib_corner` (the corner's `*_mm` `.lib`
    section when mismatch sampling is enabled -- see `montecarlo.McTrial`)
    and pin the supply, then injects the sky130 `MC_MM_SWITCH`/`MC_PR_SWITCH`
    `.param` overrides plus a per-trial `.options seed=<N>` card ahead of the
    netlist's `.end`. This is the same statistical-sampling mechanism the
    sky130 models wire up themselves (`agauss()`/`gauss()` calls gated on
    those two params, seeded via ngspice's global RNG seed option) -- see
    `sim/harness/README.md`'s Monte Carlo section and `montecarlo.py`'s
    module docstring for how this was verified against this repo's sky130
    install.

    `spec` is the manifest's parsed `measure` block (`None` for a
    plumbing-only manifest, e.g. `sim/pdk-smoke`'s). When present, the same
    `measure_mod.build_control_block` a PVT point uses (`patch_netlist`
    above) is appended after the MC sampling cards, so a Monte Carlo trial
    of a lock-capable DUT (e.g. `sim/pll-lock`, whose schematic carries no
    `.tran` card at all) runs the manifest-owned transient window and dumps
    the same waveform a PVT point would -- this is what lets a statistical
    campaign compute a manifest-stated measurement (e.g. row 9's period
    jitter) per trial, not just judge whether ngspice finished.
    """
    text = _substitute_corner_and_supply(netlist_text, manifest, trial.lib_corner, trial.supply_v)

    if not _END_CARD_RE.search(text):
        raise NetlistError("patched netlist has no standalone .end card to anchor MC cards before")
    mm_switch = 1 if trial.mismatch else 0
    pr_switch = 1 if trial.process else 0
    injected = (
        f".param MC_MM_SWITCH={mm_switch}\n"
        f".param MC_PR_SWITCH={pr_switch}\n"
        f".options seed={trial.seed}\n"
        f".temp {trial.temp_c:g}\n"
    )
    if spec is not None:
        injected += measure_mod.build_control_block(spec, prefix)
    text = _END_CARD_RE.sub(lambda m: f"{injected}{m.group(1)}", text, count=1)
    return text


def _write_atomic(path: Path, text: str) -> None:
    """Write `text` to `path` via a sibling temp file plus `os.replace`.

    Load-bearing for the `.spiceinit` below once units may run concurrently
    (`run_corners.py --jobs N`): every unit shares one work directory and
    writes the same `.spiceinit` content into it, so a plain truncate-then-
    write can be observed half-written by another unit's ngspice starting at
    that instant. An atomic rename means a reader sees either the previous
    complete file or the new complete file.
    """
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=f".{path.name}-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w") as fh:
            fh.write(text)
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


def purge_unit_artifacts(work_dir: Path, corner_id: str) -> None:
    """Delete any files a previous attempt at this unit left behind.

    Every artifact of a unit is named after its own `corner_id` -- the
    patched netlist (`<corner-id>.spice`), the ngspice log
    (`<corner-id>.log`), each waveform dump (`<corner-id>-<node>.dat`) and
    each further deck of a split unit (`<corner-id>-diag.spice` / `.log`,
    issue #870) -- so this only ever touches the one unit's files, never a
    sibling's. It is taken once per attempt, before the first invocation:
    `run_ngspice_locally` must not call it between a unit's own deck and its
    further decks, or the first invocation's dumps would be erased.

    Why it exists: a run that is killed mid-unit, then resumed
    (`--resume <record-id>`), re-runs that unit. If the re-run times out
    *before* ngspice writes its dumps, the reducer would otherwise read the
    **previous** attempt's stale dump and attribute its measurements to the
    new run. Starting each attempt from a clean slate makes "no dump" mean no
    dump.

    Executor-independent by construction (issue #150): called from
    `run_ngspice_locally` below for the local backend, and from
    the batch backend's `stage` -- each backend purges
    exactly once, before it does anything that could write this unit's
    artifacts, so every present and future backend inherits the same
    clean-slate guarantee.
    """
    if not work_dir.is_dir():
        return
    for pattern in (f"{corner_id}.*", f"{corner_id}-*"):
        for path in sorted(work_dir.glob(pattern)):
            if path.is_file():
                with contextlib.suppress(OSError):
                    path.unlink()


def _run_deck(
    deck_id: str, netlist_text: str, work_dir: Path, *, pdk: ResolvedPdk, timeout_s: int
) -> executor_mod.NgspiceOutcome:
    """Write one deck into `work_dir` as `<deck_id>.spice`, run `ngspice -b`
    on it there, and keep its log as `<deck_id>.log`. The `.spiceinit` the
    process reads is whatever `work_dir` holds (`run_ngspice_locally` writes
    it once, before the first deck)."""
    spice_path = work_dir / f"{deck_id}.spice"
    log_path = work_dir / f"{deck_id}.log"
    spice_path.write_text(netlist_text)
    try:
        proc = subprocess.run(
            ["ngspice", "-b", spice_path.name],
            capture_output=True,
            text=True,
            cwd=work_dir,
            env=_env_with_pdk(pdk),
            timeout=timeout_s,
        )
    except subprocess.TimeoutExpired as e:
        # A lock-capable transient window can legitimately run for many
        # minutes; a point that blows the manifest's own budget is recorded
        # as a failed point, not as a crashed harness.
        #
        # e.stdout/e.stderr can each independently be `str`, `bytes`, or
        # `None` here even though `subprocess.run` was called with
        # `text=True`: on a timeout, Popen.communicate() has not finished
        # decoding when it raises, so TimeoutExpired carries whatever partial
        # output it managed to read back in its original (possibly-bytes)
        # form. Decoding each stream independently before concatenating is
        # load-bearing -- `str + bytes` raises TypeError, which previously
        # crashed the whole run (not just this one point) the first time a
        # point actually timed out.
        def _decode(chunk) -> str:
            if chunk is None:
                return ""
            if isinstance(chunk, bytes):
                return chunk.decode("utf-8", "replace")
            return chunk

        log_text = _decode(e.stdout) + _decode(e.stderr)
        log_path.write_text(log_text)
        return executor_mod.NgspiceOutcome(
            corner_id=deck_id,
            returncode=-1,
            log_text=log_text,
            log_path=log_path,
            spice_path=spice_path,
            timed_out=True,
        )

    log_text = proc.stdout + proc.stderr
    log_path.write_text(log_text)
    return executor_mod.NgspiceOutcome(
        corner_id=deck_id,
        returncode=proc.returncode,
        log_text=log_text,
        log_path=log_path,
        spice_path=spice_path,
    )


def run_ngspice_locally(
    unit: executor_mod.NgspiceUnit,
    *,
    pdk: ResolvedPdk,
    spiceinit: Path,
) -> executor_mod.NgspiceOutcome:
    """Write `unit`'s netlist(s) + a per-run `.spiceinit` and execute ngspice
    batch mode on **this** host. Verbatim the body this module has always
    had -- it is now reachable as a backend (`executor.LocalBackend`) so a
    another backend can substitute for it without any of the judging,
    patching or reducing around it changing.

    A unit with further decks (`NgspiceUnit.extra_decks`, issue #870) is one
    ngspice invocation per deck, never two decks in one process: the unit's
    clean slate is taken once, up front (a purge between invocations would
    erase the dumps of the one before), every deck gets the unit's whole
    timeout, and the outcome is the point's -- one `shards` entry per
    invocation, so the ordinary judge checks each on its own and names the
    one that failed. The unit's log is every invocation's, headed by its
    deck id exactly as the batch route heads a shard's.
    """
    work_dir = unit.work_dir
    corner_id = unit.corner_id
    work_dir.mkdir(parents=True, exist_ok=True)
    # Start this unit from a clean slate: a resumed or retried unit must never
    # be able to read a previous attempt's waveform dump back (see
    # purge_unit_artifacts).
    purge_unit_artifacts(work_dir, corner_id)

    _write_atomic(work_dir / ".spiceinit", spiceinit.read_text())

    if not unit.extra_decks:
        return _run_deck(corner_id, unit.netlist_text, work_dir, pdk=pdk, timeout_s=unit.timeout_s)

    decks = (
        (corner_id, unit.netlist_text),
        *((corner_id + d.suffix, d.netlist_text) for d in unit.extra_decks),
    )
    shards = tuple(
        _run_deck(deck_id, text, work_dir, pdk=pdk, timeout_s=unit.timeout_s)
        for deck_id, text in decks
    )
    log_text = "\n".join(f"===== {o.corner_id} =====\n" + o.log_text for o in shards)
    unit.log_path.write_text(log_text)
    timed_out = any(o.timed_out for o in shards)
    returncode = next((o.returncode for o in shards if o.returncode != 0), 0)
    return executor_mod.NgspiceOutcome(
        corner_id=corner_id,
        returncode=-1 if timed_out else returncode,
        log_text=log_text,
        log_path=unit.log_path,
        spice_path=unit.spice_path,
        timed_out=timed_out,
        shards=shards,
    )


def judge(
    outcome: executor_mod.NgspiceOutcome,
    completion_marker: str,
    timeout_s: int,
) -> tuple[bool, str]:
    """The harness's plumbing pass/fail criterion, over one unit's log.

    **This is the single judge for every executor.** It reads only the
    collected log text and the unit's return code -- never how or where
    ngspice ran -- so a unit executed on a batch-fleet instance is judged by
    exactly the criterion a local unit is: ngspice exited 0, printed the
    manifest's completion marker, and emitted no `Error:` line. Only the
    text a FAIL carries is read further (`_fail_reason`).
    """
    if outcome.shards:
        failures = []
        for shard in outcome.shards:
            shard_timeout = timeout_s if shard.timeout_s is None else shard.timeout_s
            ok, why = judge(shard, completion_marker, shard_timeout)
            if not ok:
                failures.append(f"{shard.corner_id}: {why}")
        if failures:
            summary = "; ".join(failures[:3])
            if len(failures) > 3:
                summary += f" (+{len(failures) - 3} more shard(s))"
            return False, summary
        return True, "ok"

    if outcome.timed_out:
        return (
            False,
            f"ngspice exceeded this manifest's {timeout_s} s per-point timeout",
        )

    lines = outcome.log_text.splitlines()
    error_lines = [ln for ln in lines if ERROR_LINE_RE.match(ln)]
    completed = completion_marker in outcome.log_text
    passed = outcome.returncode == 0 and completed and not error_lines

    if not passed:
        reason = _fail_reason(outcome, lines, error_lines, completed, completion_marker)
    else:
        reason = "ok"

    return passed, reason


def _fail_reason(
    outcome: executor_mod.NgspiceOutcome,
    lines: list,
    error_lines: list,
    completed: bool,
    completion_marker: str,
) -> str:
    """A failed unit's verdict detail: the cause first, the rest as context.

    An aborted analysis is the cause whenever the log holds one (its detail
    lines, up to the same three-line cap the `Error:` lines get), and
    ngspice's exit-time `Error: incomplete or empty netlist` is never the
    cause once an analysis demonstrably ran; the `Error:` lines are kept as
    a trailing clause either way so the exit status is not lost. Every other
    failure reads as it always did.
    """
    aborts = list(dict.fromkeys(ln.strip() for ln in lines if ABORT_DETAIL_RE.match(ln)))
    aborted = sum(1 for ln in lines if ABORTED_ANALYSIS_RE.match(ln))
    analyses_ran = completed or any(
        int(m.group(1)) > 0 for m in (DATA_ROWS_RE.match(ln) for ln in lines) if m
    )
    false_complaint = (
        len(error_lines) == 1
        and bool(EMPTY_NETLIST_ERROR_RE.match(error_lines[0]))
        and analyses_ran
    )

    context = error_lines if (aborts or false_complaint) else []
    if aborts or (false_complaint and aborted):
        n = aborted or len(aborts)
        reason = f"ngspice aborted {n} analys{'es' if n != 1 else 'is'}"
        if aborts:
            reason += ": " + "; ".join(aborts[:3])
    elif error_lines and not false_complaint:
        reason = "ngspice reported: " + "; ".join(error_lines[:3])
    elif not completed:
        reason = f"ngspice did not print {completion_marker!r} (run did not finish)"
    else:
        reason = f"ngspice exited {outcome.returncode}"

    if context:
        reason += " (ngspice reported: " + "; ".join(context[:3]) + ")"
    return reason


def _run_ngspice_and_judge(
    pdk: ResolvedPdk,
    spiceinit: Path,
    unit: executor_mod.NgspiceUnit,
    execute=None,
) -> tuple[bool, str]:
    """Execute one already-prepared unit (`prepare_point` /
    `prepare_mc_trial`) through `execute` (the local backend by default)
    and apply the shared plumbing pass/fail criterion. Returns the judge's
    `(passed, reason)` pair; shared by `run_point` and `run_mc_trial` since
    the run-and-judge step is identical for a PVT point and an MC trial --
    only how the netlist got patched (`patch_netlist` vs.
    `patch_netlist_mc`) differs. The unit is handed to the executor as-is,
    so what runs is exactly the object the caller prepared.

    `execute` is the executor seam (issue #146): a callable taking an
    `executor.NgspiceUnit` and returning an `executor.NgspiceOutcome`.
    `None` means "run it here", which is byte-for-byte what this function
    always did. Whatever ran it, `judge` below is the same code.
    """
    unit.work_dir.mkdir(parents=True, exist_ok=True)
    if execute is None:
        execute = executor_mod.LocalBackend(pdk=pdk, spiceinit=spiceinit).execute
    outcome = execute(unit)
    return judge(outcome, unit.completion_marker, unit.timeout_s)


def _analysis_specs(manifest: dict) -> tuple:
    """Parse the manifest's analysis block: `(spec, ac_spec, cp_spec)`.

    A manifest declares at most one analysis mode. The charge-pump parser is
    consulted first because it rejects a `cp` block combined with `measure` or
    `ac` (raising `cpmeasure.CpError`, a `MeasureError`); an `ac` block next to
    a `measure` block is rejected here for the same reason. At most one of the
    three returned specs is not `None`.
    """
    cp_spec = cp_mod.CpSpec.from_manifest(manifest)
    if cp_spec is not None:
        return None, None, cp_spec
    spec = measure_mod.MeasureSpec.from_manifest(manifest)
    ac_spec = ac_mod.AcSpec.from_manifest(manifest)
    if spec is not None and ac_spec is not None:
        raise measure_mod.MeasureError(
            "manifest declares both a `measure` block and an `ac` block -- a "
            "testbench runs one analysis mode per manifest"
        )
    return spec, ac_spec, None


def _reject_cp_in_monte_carlo(manifest: dict) -> None:
    """A `cp` manifest has no Monte Carlo mode; never run it as plumbing."""
    if manifest.get("cp"):
        raise cp_mod.CpError(
            "manifest declares a `cp` block, which has no Monte Carlo mode; a "
            "Monte Carlo run would silently treat it as a plumbing-only check"
        )


def prepare_point(
    manifest: dict, netlist_text: str, point: PvtPoint, work_dir: Path
) -> executor_mod.NgspiceUnit:
    """The patch-and-budget half of `run_point`, as data.

    Pure: given the same netlist text, manifest and point it always produces
    the same unit. That is what lets an executor stage the whole unit set up
    front (`CpBatchBackend.stage`) while `run_point` still derives
    the identical unit per point when it judges the result.

    A `cp` manifest with a `diagnostic` block gives the unit one further
    deck, the diagnostic re-runs alone (`cp_diagnostic_deck`, issue #870);
    its own netlist is then the operating point and the main grid.
    """
    spec, ac_spec, cp_spec = _analysis_specs(manifest)
    prefix = f"{point.corner_id}-"
    patched = patch_netlist(
        netlist_text, manifest, point, spec=spec, prefix=prefix, ac_spec=ac_spec, cp_spec=cp_spec
    )
    if spec is not None:
        marker, timeout_s = measure_mod.COMPLETION_MARKER, spec.timeout_s
    elif ac_spec is not None:
        marker, timeout_s = ac_mod.COMPLETION_MARKER, ac_spec.timeout_s
    elif cp_spec is not None:
        marker, timeout_s = cp_mod.COMPLETION_MARKER, cp_spec.timeout_s
    else:
        marker, timeout_s = COMPLETION_MARKER, 300
    extra_decks = ()
    if cp_spec is not None and cp_spec.diagnostic is not None:
        extra_decks = (cp_diagnostic_deck(netlist_text, manifest, point, cp_spec, prefix),)
    return executor_mod.NgspiceUnit(
        corner_id=point.corner_id,
        netlist_text=patched,
        work_dir=work_dir,
        completion_marker=marker,
        timeout_s=timeout_s,
        extra_decks=extra_decks,
    )


def prepare_mc_trial(
    manifest: dict, netlist_text: str, trial: McTrial, work_dir: Path
) -> executor_mod.NgspiceUnit:
    """`prepare_point`'s Monte Carlo twin -- same contract, `patch_netlist_mc`.

    Parses the manifest's `measure` block exactly as `prepare_point` does, so
    a `monte_carlo` block layered onto a measurement manifest (e.g.
    `sim/pll-lock`'s `measure.lock`/`measure.jitter`) drives the same
    completion marker and per-trial timeout budget a PVT point of that
    manifest would, instead of the plumbing-only default.
    """
    _reject_cp_in_monte_carlo(manifest)
    spec = measure_mod.MeasureSpec.from_manifest(manifest)
    prefix = f"{trial.corner_id}-" if spec is not None else ""
    patched = patch_netlist_mc(netlist_text, manifest, trial, spec=spec, prefix=prefix)
    if spec is not None:
        marker, timeout_s = measure_mod.COMPLETION_MARKER, spec.timeout_s
    else:
        marker, timeout_s = COMPLETION_MARKER, 300
    return executor_mod.NgspiceUnit(
        corner_id=trial.corner_id,
        netlist_text=patched,
        work_dir=work_dir,
        completion_marker=marker,
        timeout_s=timeout_s,
    )


def run_point(
    pdk: ResolvedPdk,
    spiceinit: Path,
    manifest: dict,
    netlist_text: str,
    point: PvtPoint,
    work_dir: Path,
    execute=None,
) -> PointResult:
    spec, ac_spec, cp_spec = _analysis_specs(manifest)
    prefix = f"{point.corner_id}-"
    unit = prepare_point(manifest, netlist_text, point, work_dir)
    passed, reason = _run_ngspice_and_judge(pdk, spiceinit, unit, execute=execute)
    measurements: tuple = ()
    if passed and spec is not None:
        measurements, passed, reason = _reduce_measurements(spec, point.supply_v, work_dir, prefix)
    elif passed and ac_spec is not None:
        measurements, passed, reason = _reduce_ac_measurements(ac_spec, work_dir, prefix)
    elif passed and cp_spec is not None:
        measurements, passed, reason = _reduce_cp_measurements(
            cp_spec, point.supply_v, work_dir, prefix
        )
    return PointResult(
        point=point,
        passed=passed,
        reason=reason,
        measurements=measurements,
    )


def _reduce_measurements(spec, supply_v: float, work_dir: Path, prefix: str):
    """Read one unit's waveform dumps back and reduce them to measurements.

    Returns (measurements, passed, reason). A unit that ngspice completed
    cleanly can still FAIL here -- that is the whole point of the measurement
    layer: "the simulator finished" and "the circuit did what the manifest
    says it must" are different claims, and only the second one is evidence
    for a spec row.

    Takes the unit's own supply voltage directly (not a `PvtPoint`) so this
    is shared verbatim by `run_point` (a PVT point) and `run_mc_trial` (a
    Monte Carlo trial, whose `McTrial` carries its own `supply_v` at the same
    fixed point every trial runs at).
    """
    spec = spec.resolved(prefix)
    names = measure_mod.waveform_names(spec, prefix)
    labels = [p.label for p in spec.sweep] or [None]
    measurements = []
    for name, label in zip(names, labels):
        dump = work_dir / name
        try:
            data = dump.read_text(encoding="utf-8")
        except FileNotFoundError:
            return (
                tuple(measurements),
                False,
                f"ngspice completed but wrote no waveform dump {name!r}",
            )
        except (OSError, UnicodeDecodeError) as e:
            return tuple(measurements), False, f"cannot read waveform dump {name!r}: {e}"
        try:
            extra = None
            if spec.ripple is not None or spec.quadrature is not None:
                # Multi-node dump: column order is `spec.dump_nodes`, whose
                # first entry is always the measured clock node.
                nodes = spec.dump_nodes
                times, columns = measure_mod.parse_wrdata_columns(data, len(nodes))
                values = columns[0]
                extra = dict(zip(nodes[1:], columns[1:]))
            else:
                times, values = measure_mod.parse_wrdata(data)
            measurements.append(
                measure_mod.measure_trace(
                    times, values, spec, supply_v, label=label, extra=extra
                )
            )
        except measure_mod.MeasureError as e:
            return tuple(measurements), False, f"{name}: {e}"

    passed, reason = measure_mod.aggregate(measurements, spec)
    return tuple(measurements), passed, reason


def _reduce_ac_measurements(spec, work_dir: Path, prefix: str):
    """Read this point's AC dumps back and reduce them to loop-dynamics numbers.

    Same shape (and the same "ngspice finished" vs. "the circuit did what the
    manifest says" split) as `_reduce_measurements`, over
    `sim/harness/acmeasure.py`'s frequency-response reducer instead of the
    transient one.
    """
    names = ac_mod.waveform_names(spec, prefix)
    measurements = []
    for name, gain_point in zip(names, spec.loop_gain):
        dump = work_dir / name
        if not dump.is_file():
            return (
                tuple(measurements),
                False,
                f"ngspice completed but wrote no AC waveform dump {name!r}",
            )
        try:
            freqs, reals, imags = ac_mod.parse_ac_wrdata(dump.read_text())
        except measure_mod.MeasureError as e:
            return tuple(measurements), False, f"{name}: {e}"
        measurements.append(
            ac_mod.measure_ac_response(freqs, reals, imags, spec, gain_point=gain_point)
        )

    passed, reason = ac_mod.aggregate(measurements, spec)
    return tuple(measurements), passed, reason


def _reduce_cp_measurements(spec, supply_v: float, work_dir: Path, prefix: str):
    """Read one unit's charge-pump dumps back and reduce them.

    Returns `(measurements, passed, reason)` where `measurements` is a
    one-element tuple holding the point's `CpSweepResult`. Two claims are kept
    apart: *execution completeness* (every dump the control block promises --
    operating point, main grid and diagnostic -- exists and parses) decides
    `passed`; *measurement availability* (a plateau, slope or compliance
    window that the data cannot support) is reported inside the result with its
    reason and never turns into a pass or a fail here. Provisional compliance
    thresholds are descriptive and play no part in the verdict.

    A missing or unreadable dump keeps its sweep coordinates in the result as
    an unavailable entry (`reduce_cp_sweep`) and fails the unit, so an
    incomplete unit can never be read back as a valid measurement -- the same
    holds after a resume, because the stale files of an earlier attempt are
    purged before each attempt (`purge_unit_artifacts`).
    """
    names = cp_mod.waveform_names(spec, prefix)
    dumps: dict = {}
    unreadable: dict = {}
    for name in names:
        path = work_dir / name
        if not path.is_file():
            continue
        try:
            dumps[name] = path.read_text()
        except (OSError, UnicodeDecodeError) as exc:
            unreadable[name] = str(exc)
    result = cp_mod.reduce_cp_sweep(spec, supply_v, dumps, prefix)

    problems = [
        f"no CP waveform dump {n!r}" for n in names if n not in dumps and n not in unreadable
    ]
    problems += [f"unreadable CP dump {n!r}: {why}" for n, why in unreadable.items()]
    problems += [
        f"{p.coord.vctrl_fraction:g}VDD/{p.coord.offset_s:g}s: {p.reason}"
        for p in (*result.points, *result.diagnostic_points)
        if not p.available and p.reason and not p.reason.startswith("dump missing")
    ]
    if spec.op_vectors and not result.op.available and not result.op.reason.startswith("dump missing"):
        problems.append(f"operating point: {result.op.reason}")
    if problems:
        head = "; ".join(problems[:3])
        more = f" (+{len(problems) - 3} more)" if len(problems) > 3 else ""
        return (result,), False, f"ngspice completed but charge-pump analysis is incomplete: {head}{more}"
    return (result,), True, "ok"


def run_mc_trial(
    pdk: ResolvedPdk,
    spiceinit: Path,
    manifest: dict,
    netlist_text: str,
    trial: McTrial,
    work_dir: Path,
    execute=None,
) -> McTrialResult:
    """Same run-and-judge shape as `run_point`, for one Monte Carlo trial.

    For a manifest with no `measure` block (e.g. `sim/pdk-smoke`'s), the
    pass/fail criterion is the harness-plumbing check every other unit in
    this package uses (ngspice exits 0, prints its analysis-completion
    marker, emits no `Error:` line) -- it proves the sampling mechanism runs
    to completion, not that any particular circuit quantity landed inside a
    spec limit. See `sim/harness/README.md`.

    For a manifest that also declares `measure` (e.g. `sim/pll-lock`'s), a
    trial that ngspice completes is additionally reduced exactly as a PVT
    point is (`_reduce_measurements`, shared verbatim) -- so a manifest-stated
    bound this trial's draw misses (e.g. row 9's period-jitter bound) still
    fails the trial, and the trial's `measurements` carry the same
    `Measurement` a PVT point's would (frequency, lock, period jitter, ...).
    """
    _reject_cp_in_monte_carlo(manifest)
    spec = measure_mod.MeasureSpec.from_manifest(manifest)
    prefix = f"{trial.corner_id}-" if spec is not None else ""
    unit = prepare_mc_trial(manifest, netlist_text, trial, work_dir)
    passed, reason = _run_ngspice_and_judge(pdk, spiceinit, unit, execute=execute)
    measurements: tuple = ()
    if passed and spec is not None:
        measurements, passed, reason = _reduce_measurements(spec, trial.supply_v, work_dir, prefix)
    return McTrialResult(trial=trial, passed=passed, reason=reason, measurements=measurements)
