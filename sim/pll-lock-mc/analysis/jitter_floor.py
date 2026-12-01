#!/usr/bin/env python3
"""Restate this campaign's measured period jitter against the measured floor.

`sim/pll-lock-mc/records/20260925-224917-3a2dd6e.md` -- this campaign's
current record, the one that supersedes `20260924-222341-a9375a5` -- reports
five locked draws at 0.554-0.717 % RMS period jitter against **ratified**
spec row 9's 1.0 % bound (`DR-006`), on a 20 ps dump grid under
`.options reltol=1e-4`. Whether those figures are the circuit's or the
measurement's is a question the record itself cannot answer (issue #636).

`sim/jitter-floor/` answers it, with a family measured at that record's OWN
grid (issue #636), and this script restates the five figures against it. The
experiment holds one family per dump grid a Monte Carlo record was minted at
-- 200 ps for the superseded record (issue #178), 20 ps for the current one --
because the floor is a function of ratios to the step and a floor at one grid
says nothing about the floor at another: a 200 ps floor applied to a 20 ps
measurement over-states the measurement's own share tenfold. So the grid is
never assumed. This script reads the dump grid the measured record ran on
from that record's own committed evidence and reads ONLY the floor family at
that grid, refusing when there is none. `sim/integrator-floor`'s variant at
the same settings supplies the integrator's share, which a pulse source
cannot show; the two are independent and are removed together in quadrature.

It is an `analysis/` script in the sense `sim/README.md` defines: mutable,
stdlib-only, it reads committed records and restates what they already say, and
it **never** simulates, never reads a waveform dump, and never introduces a
measured number of its own. Its inputs are:

  * `sim/pll-lock-mc/records/<record-id>.md` -- the per-trial table: which
    draws locked, at what post-lock output frequency, with what period jitter
    (at the record's own printed precision -- three decimals of a percent, i.e.
    +/-0.0005 pp) -- and, for its dump grid, the `tran` card of each trial's
    own committed per-point netlist beside it (`corners/<record-id>/mc*.spice`;
    a record carrying the harness-rendered `**Analysis identity**` line is read
    from that line instead).
  * `sim/jitter-floor/records/*.md` -- one record per variant of the null
    control, each reporting the period jitter the identical reducer attributes
    to an ideal pulse source whose true period jitter is zero, and
    `sim/jitter-floor/corners/<record-id>/*.spice` -- the same records' own
    committed per-point netlists, read for the two numbers that define each
    variant and are otherwise only in prose: the `VCLK ... pulse(...)` card
    (the exactly-constant period and the transition time) and the injected
    `tran <step> <stop>` card (the dump grid). A record minted after DR-012
    keeps its netlist in the artifact store, so for those the record's own
    text is the committed statement of the two cards (its "as run" block; the
    `tran` card cross-checked against the harness-rendered `**Analysis
    identity**` line). Both are committed evidence of the same run as the
    record beside them, per `sim/README.md`'s retention rules, so reading them
    is not reaching outside the evidence trail.
  * `sim/integrator-floor/records/*.md` -- the integrator-error null
    controls on `design/vco`'s ring open-loop; the one at the measured
    record's own dump grid and `reltol` is selected from them (never pinned),
    and there must be exactly one *current* one -- a record another record
    supersedes is set aside first, so a re-qualified variant is read from the
    record that superseded it.

## The two derivations, and why each is defensible

1. **Quadrature removal.** The grid-quantization error is independent per edge
   and independent of the circuit's own jitter, so it adds to the true period
   spread in quadrature: `sigma_measured^2 = sigma_true^2 + sigma_grid^2 +
   sigma_integrator^2`. The restatement therefore reports
   `sqrt(measured^2 - grid^2 - integrator^2)` -- and reports *no value at
   all* when `measured <= grid + integrator` (in quadrature), which is the
   honest statement of "this measurement cannot separate the circuit from its
   own measurement", never a jitter of zero.

2. **The unresolved-edge quantization bound.** For an edge the grid cannot
   resolve at all, the interpolated crossing is quantized to the middle of
   whichever grid interval contains it, so its per-edge error is bounded by
   half a grid step and the per-period floor is of order `0.4-0.5 * step` RMS:
   exactly `step * sqrt(f*(1-f))` for a perfectly periodic clock of `(k+f)`
   steps -- maximum `step/2` at `f = 0.5` -- and `sqrt(2)*step/sqrt(12)` =
   `0.41*step` for edges arriving at independent, uniformly-spread grid phases,
   which is what a signal with real jitter comparable to the grid approaches
   and what the null control's deterministic phase walk does not reproduce.
   Both are arithmetic on the grid step the records themselves declare, not
   measurements, and both are printed with their formulas so a reader can
   check them. The restatement uses the *larger* of the two as its robustness
   test, so its conclusion does not depend on which regime applies.

## Why the calibration campaign is read but never used to pick one corrected number (issues #193, #205)

`sim/jitter-calibration` (issue #185) measures the regime above directly, with
a known nonzero injected jitter. This script reads its records -- to check,
per draw, whether a calibration variant exists at that draw's own measured
period AND at the measured record's own dump grid, and, where one does, to
bracket the residual over that family's whole measured implied-floor range --
and, per the decision argued in the rendered restatement's own "Why this
restatement declines..." section, still declines to *interpolate* a single
calibrated floor and apply it as a correction. Two grounds were originally
argued for declining outright: applying a floor measured at one period to a
draw at a different one smuggles in an assumption this repo had not tested
(`calibration.md` finds the null control's own error *changes sign* with
`frac(period/step)`), and indexing a magnitude-dependent floor by a draw's
*measured* figure is mildly circular because that figure already contains the
floor being looked up.

**The second ground (circularity) rules out picking one corrected number for
any draw, period-matched or not -- but a *bracket* over a family's whole
measured range, rather than a single value selected by the draw's own
magnitude, does not make that circular move.** Issue #197 ran the calibration
family at a second nominal period, 3.9952 ns, so for a draw at that period the
first ground (cross-period extrapolation) is retired and issue #205 applies a
bracket there. Every calibration record committed so far ran on the 200 ps
grid, so at the current record's 20 ps grid no draw has a period-and-grid-
matched family and nothing calibration-informed is applied; the superseded
record's draws (pass its record as the positional argument) are where the
bracket renders.

Usage:

    # print the restatement to stdout
    python3 sim/pll-lock-mc/analysis/jitter_floor.py

    # (re)write sim/pll-lock-mc/analysis/jitter-floor/restatement.md
    python3 sim/pll-lock-mc/analysis/jitter_floor.py --write

    # re-derive and verify the committed document (exit 1 on any drift)
    python3 sim/pll-lock-mc/analysis/jitter_floor.py --check

    # restate the superseded record against the 200 ps family instead (its
    # grid and tolerance are read from that record too, so the 200 ps family
    # and the default-tolerance integrator variant are selected on its own)
    python3 sim/pll-lock-mc/analysis/jitter_floor.py \
        sim/pll-lock-mc/records/20260924-222341-a9375a5.md

Standard library only, same convention as `sim/run_corners.py`,
`sim/pll-lock-mc/analysis/yield_evidence.py` and `measurements/aggregate.py`.
No PDK, ngspice, xschem or `klt` required.
"""

from __future__ import annotations

import argparse
import math
import re
import sys
from pathlib import Path

# `sim/analysis_common.py` holds the helpers every analysis script shares. These
# scripts are run directly and also loaded by path via importlib (sim/tests),
# so `sim/` goes on sys.path explicitly rather than relying on script-directory
# insertion.
_SIM_DIR = Path(__file__).resolve().parents[2]
if str(_SIM_DIR) not in sys.path:
    sys.path.insert(0, str(_SIM_DIR))

from analysis_common import (  # noqa: E402
    ANALYSIS_IDENTITY_RE,
    AnalysisError,
    MC_HEADER,
    MC_JITTER_CELL_RE,
    JITTER_IN_DETAIL_RE,
    PVT_HEADER,
    REPO_ROOT,
    VARIANT_RE,
    committed_netlists,
    emit_document,
    family_at_grid,
    parse_calibration_point,
    parse_floor_record_set,
    parse_hz,
    pct as _pct,
    ps as _ps,
    record_id as _record_id,
    repo_rel as _repo_rel,
    single_point_detail,
    stated_cards,
    supersedes_value,
    table_rows,
    tran_card,
)
# The one harness import an analysis script makes: `records_guard` is
# stdlib-only, and `supersedes_ids` is what defines the `**Supersedes**`
# field's syntax, so reading it from anything else drifts (issue #696).
from harness.records_guard import RecordsGuardError, supersedes_ids  # noqa: E402

#: The campaign's current record: the one `sim/pll-lock-mc/records/` holds
#: that supersedes the other. The positional argument restates another.
MC_RECORD = REPO_ROOT / "sim" / "pll-lock-mc" / "records" / "20260925-224917-3a2dd6e.md"
FLOOR_EXPERIMENT = REPO_ROOT / "sim" / "jitter-floor"
CALIBRATION_EXPERIMENT = REPO_ROOT / "sim" / "jitter-calibration"
#: The integrator-error null controls; the one at the measured record's own
#: dump grid and `reltol` is selected from it (`select_integrator_record`).
INTEGRATOR_EXPERIMENT = REPO_ROOT / "sim" / "integrator-floor"
OUTPUT = Path(__file__).resolve().parent / "jitter-floor" / "restatement.md"

#: Ratified spec row 9 (`DR-006`), as a fraction of the output period. Asserted
#: against the Monte Carlo manifest's own gated bound rather than trusted --
#: see `_assert_bound`.
ROW_9_MAX_FRAC = 0.01

#: Two periods this far apart (relative) are "the same operating point" for
#: pairing a null-control floor variant, or a `sim/jitter-calibration`
#: variant, to a Monte Carlo draw's own measured period. 0.1% is far tighter
#: than the spacing between any two variants either family runs.
PERIOD_MATCH_TOL = 1e-3


def parse_mc_record(path: Path) -> dict:
    """The locked draws of a `--mc` record: frequency, jitter, population."""
    text = path.read_text()
    draws = []
    for cells in table_rows(text, MC_HEADER):
        locked = cells[3].replace("*", "").strip()
        if locked != "yes":
            continue
        try:
            freq_hz = parse_hz(cells[5])
        except AnalysisError:
            freq_hz = None
        jitter = MC_JITTER_CELL_RE.match(cells[7])
        if freq_hz is None or jitter is None:
            raise AnalysisError(
                f"{path}: locked trial {cells[0]} has an unreadable f_out/jitter "
                f"cell ({cells[5]!r} / {cells[7]!r})"
            )
        draws.append(
            {
                "trial": int(cells[0]),
                "seed": int(cells[1]),
                "verdict": cells[2],
                "freq_hz": freq_hz,
                "jitter_frac": float(jitter.group("pct")) / 100.0,
                "cycles": int(jitter.group("cycles")),
            }
        )
    if not draws:
        raise AnalysisError(f"{path}: no locked draw carries a period-jitter figure")
    return {"record_id": _record_id(text, path), "path": path, "draws": draws}


def mc_analysis(mc: dict) -> dict:
    """The analysis the Monte Carlo record's own trials ran under: its dump
    grid (`step_s`) and its `reltol` (`None` at ngspice's default).

    Read, never assumed -- the whole point of issue #636 is that the floor
    must be the one measured at THIS grid. The source per trial is the
    harness-rendered `**Analysis identity**` line when the record carries one
    (every record minted after issue #503), else that trial's own committed
    per-point netlist beside the record; the trials must agree. A record with
    neither is refused: a restatement against a grid it cannot name is the
    error this function exists to prevent.
    """
    path = mc["path"]
    experiment = path.parents[1]
    text = path.read_text()
    netlists = committed_netlists(experiment, mc["record_id"])
    if ANALYSIS_IDENTITY_RE.search(text) is not None:
        cards = [stated_cards(text, experiment, mc["record_id"])]
    elif netlists:
        cards = [p.read_text() for p in netlists]
    else:
        raise AnalysisError(
            f"{experiment / 'corners' / mc['record_id']}: neither a "
            "`**Analysis identity**` line nor a committed per-trial netlist -- "
            "cannot read the analysis this record ran under"
        )
    seen = {
        (tran_card(deck, path)[0], _reltol(deck)) for deck in cards
    }
    if len(seen) != 1:
        raise AnalysisError(
            f"{path}: the trials' own cards disagree on the analysis they ran "
            f"under ({sorted(seen)})"
        )
    step_s, reltol = seen.pop()
    return {"step_s": step_s, "reltol": reltol}


#: The `reltol` a `.options` card states. Anchored on the card's own keyword,
#: so a Monte Carlo trial's `.options seed=<N>` card is not mistaken for one.
_RELTOL_RE = re.compile(r"\.options\b[^\n]*?\breltol=(\S+)")


def _reltol(cards: str) -> float | None:
    """The `reltol` a deck's `.options` card states, or `None` at ngspice's
    default tolerance."""
    m = _RELTOL_RE.search(cards)
    if m is None:
        return None
    try:
        return float(m.group(1))
    except ValueError as exc:
        raise AnalysisError(f"unreadable reltol in a `.options` card: {m.group(1)!r}") from exc


def _superseded_ids(records: list) -> set:
    """Every record id some record in `records` names on its `Supersedes` line
    -- every id of a list (issue #686), read by the parser that defines the
    field's syntax (`records_guard.supersedes_ids`, issue #696).

    Standing is derived, never stored (sim/README.md, "Status / supersession
    language"): a re-qualified variant leaves the record it superseded beside
    it, at the same settings, so those ids are what tells the two apart. A
    token that is not a record id is refused, never dropped: dropped, the
    record it would have named stays current."""
    superseded = set()
    for path in records:
        try:
            superseded.update(
                supersedes_ids(
                    supersedes_value(path.read_text()), where=f"{path}: **Supersedes**"
                )
            )
        except RecordsGuardError as exc:
            raise AnalysisError(str(exc)) from exc
    return superseded


def select_integrator_record(experiment: Path, step_s: float, reltol: float | None) -> dict:
    """The `sim/integrator-floor` record at the measured record's own dump grid
    and `reltol`: the integrator's share of the floor.

    The period jitter the reducer reports for `design/vco`'s ring open-loop
    (true jitter zero by construction), whose edges ngspice's timestep
    controller places rather than a source's breakpoints. Selected, never
    pinned: every record of the experiment is read, and exactly one *current*
    one must have run at these settings -- the experiment's variants differ in
    grid and in tolerance (D: 200 ps, defaults; T: 200 ps, `reltol=1e-4`; G:
    20 ps, `reltol=1e-4`), and a variant at other settings is the integrator's
    share of a different measurement. A record another record supersedes is
    set aside first, so a re-qualified variant is read from its current
    record. None, or several, is refused.
    """
    records = sorted((experiment / "records").glob("*.md"))
    if not records:
        raise AnalysisError(f"{experiment}/records/ holds no record")
    matches = []
    for path in records:
        text = path.read_text()
        cards = stated_cards(text, experiment, _record_id(text, path))
        own_step_s, _ = tran_card(cards, path)
        if math.isclose(own_step_s, step_s, rel_tol=1e-9) and _reltol(cards) == reltol:
            matches.append((path, text))
    superseded = _superseded_ids(records)
    current = [(path, text) for path, text in matches if path.stem not in superseded]
    if len(current) != 1:
        set_aside = len(matches) - len(current)
        raise AnalysisError(
            f"{experiment}/records/ holds {len(current)} record(s) at a "
            f"{1e12 * step_s:g} ps dump grid with "
            + ("ngspice's default reltol;" if reltol is None else f"reltol={reltol:g};")
            + (f" {set_aside} superseded record(s) at these settings set aside;" if set_aside else "")
            + " this restatement needs exactly one current record -- the integrator's "
            "share at the measured record's own settings"
        )
    path, text = current[0]
    variant = VARIANT_RE.search(text)
    if variant is None:
        raise AnalysisError(
            f"{path}: no `THIS RECORD'S VARIANT: <id> --` line -- is this a "
            "sim/integrator-floor record?"
        )
    detail = single_point_detail(text, path, PVT_HEADER)
    jitter = JITTER_IN_DETAIL_RE.search(detail)
    if jitter is None:
        raise AnalysisError(f"{path}: point reports no period jitter: {detail!r}")
    return {
        "record_id": _record_id(text, path),
        "path": path,
        "variant": variant.group("variant"),
        "floor_frac": float(jitter.group("pct")) / 100.0,
        "cycles": int(jitter.group("cycles")),
        "step_s": step_s,
        "reltol": reltol,
    }


def parse_calibration_record(record_path: Path, experiment: Path) -> dict:
    """One `sim/jitter-calibration` variant: what it injected, at what period.

    Read for period coverage only -- see this module's docstring for why its
    calibrated floor is not applied as a correction here. The record-table,
    netlist and population parsing are `analysis_common.parse_calibration_point`'s,
    shared with `sim/jitter-calibration/analysis/calibration.py`; this reader's
    own part is the variant label (the record's manifest note) and the implied
    floor below.
    """
    point = parse_calibration_point(record_path, experiment)
    variant = VARIANT_RE.search(record_path.read_text())
    if variant is None:
        raise AnalysisError(
            f"{record_path}: no `THIS RECORD'S VARIANT: <id> --` line -- is this a "
            "sim/jitter-calibration record?"
        )

    reported_frac = point["reported_frac"]
    period_s = point["period_s"]
    reported_s = reported_frac * period_s
    injected_s = point["injected_frac"] * period_s
    implied_floor_s = (
        math.sqrt(reported_s**2 - injected_s**2) if reported_s > injected_s else None
    )

    return {
        "record_id": point["record_id"],
        "path": point["path"],
        "variant": variant.group("variant"),
        "reported_frac": reported_frac,
        "injected_frac": point["injected_frac"],
        "period_s": period_s,
        "edge_s": point["edge_s"],
        "cycles": point["cycles"],
        "step_s": point["step_s"],
        "implied_floor_s": implied_floor_s,
        "netlist": point["netlist"],
    }


def parse_calibration_records(experiment: Path) -> list[dict]:
    records = sorted((experiment / "records").glob("*.md"))
    if not records:
        raise AnalysisError(f"{experiment}/records/ holds no record")
    return [parse_calibration_record(p, experiment) for p in records]


def calibration_variants_at(
    period_s: float, cal_records: list[dict], step_s: float | None = None
) -> list[dict]:
    """The calibration variants sharing one draw's own measured period -- and,
    when `step_s` is given, its own dump grid.

    Same `PERIOD_MATCH_TOL` `match_floor` uses to pair a null-control variant
    to a draw. The grid matters as much as the period: the floor a jittering
    signal carries is set by ratios to the step, so a family measured at
    another grid is not this draw's regime however well its period matches.
    `step_s` unset matches on period alone. Unlike `match_floor`, an empty
    result here is not a refusal: a draw at a period or grid the calibration
    campaign has not visited simply has no calibration coverage yet. Naming
    that gap in the rendered restatement, not raising past it, is the point
    of this script's Decline resolution (issue #193).
    """
    return sorted(
        (
            c
            for c in cal_records
            if abs(c["period_s"] - period_s) / period_s <= PERIOD_MATCH_TOL
            and (step_s is None or math.isclose(c["step_s"], step_s, rel_tol=1e-9))
        ),
        key=lambda c: c["variant"],
    )


def calibration_bracket(
    period_s: float,
    measured_s: float,
    cal_records: list[dict],
    step_s: float | None = None,
    integrator_s: float = 0.0,
) -> dict | None:
    """A draw's residual against every fully-unresolved calibration variant at
    its own period and grid -- a bracket over the family's measured range,
    never a single value picked by the draw's own magnitude (issue #205).

    `integrator_s` is the draw's own integrator-error share. A calibration
    variant is an ideal PWL source with zero integrator error, so its implied
    floor is grid-only; the main table's floor is grid and integrator in
    quadrature. To keep the two on one baseline, the integrator's share is
    combined in quadrature with each variant's implied floor before the
    residual is taken (`implied_floor_s` itself stays the calibration's own
    grid-only figure).

    "Fully unresolved" mirrors `sim/jitter-calibration/analysis/calibration.py`'s
    own cut (`edge_s <= 0.5 * step_s`): the regime where the bracketing sample
    pair straddles the whole transition and `implied_floor_s` is a meaningful
    per-variant floor rather than an artifact of a partially-resolved edge.
    Returns `None` when the period and grid have no such variant -- no bracket
    to draw, which the rendered restatement states as the coverage gap it is,
    never as a silently-empty range.
    """
    unresolved = [
        c
        for c in calibration_variants_at(period_s, cal_records, step_s)
        if c["implied_floor_s"] is not None and c["edge_s"] <= 0.5 * c["step_s"]
    ]
    if not unresolved:
        return None
    points = []
    for c in sorted(unresolved, key=lambda c: c["implied_floor_s"]):
        floor_s = c["implied_floor_s"]
        total_floor_s = math.sqrt(floor_s**2 + integrator_s**2)
        residual_s = (
            math.sqrt(measured_s**2 - total_floor_s**2) if measured_s > total_floor_s else None
        )
        points.append(
            {
                "variant": c["variant"],
                "injected_frac": c["injected_frac"],
                "implied_floor_s": floor_s,
                "total_floor_s": total_floor_s,
                "residual_s": residual_s,
                "residual_frac": None if residual_s is None else residual_s / period_s,
            }
        )
    return {"points": points}


def _assert_bound(manifest_text: str) -> None:
    """The Monte Carlo manifest must still gate at ratified row 9's bound."""
    if f'"max_frac": {ROW_9_MAX_FRAC}' not in manifest_text:
        raise AnalysisError(
            "sim/pll-lock-mc/testbench/tb.json no longer gates period jitter at "
            f"{ROW_9_MAX_FRAC} of the output period (ratified row 9, DR-006). The "
            "manifest and the ratified row disagree -- fix one of them; do not "
            "restate against a drifted bound"
        )


def match_floor(draw: dict, floors: list[dict]) -> dict:
    """The worst-case floor variant for one draw's own measured period.

    Worst case over the two ratios `sim/jitter-floor`'s manifest names: the
    variant whose pulse period is closest to this draw's measured post-lock
    period (grid phase walks by the fractional part of period/step, so the
    floor is period-specific), and among those the one with the *fastest* edge
    (the floor falls monotonically as the grid resolves the edge, so the
    fastest edge is the largest floor the family measured at that period).
    """
    target = 1.0 / draw["freq_hz"]
    best_period = min(floors, key=lambda f: abs(f["period_s"] - target))["period_s"]
    at_period = [f for f in floors if f["period_s"] == best_period]
    chosen = min(at_period, key=lambda f: f["edge_s"])
    # A 0.1 % period mismatch would mean this draw has no variant of its own.
    if abs(best_period - target) / target > PERIOD_MATCH_TOL:
        raise AnalysisError(
            f"trial {draw['trial']} measured a {1e9 * target:.4f} ns period, but the "
            f"closest floor variant ran at {1e9 * best_period:.4f} ns -- too far "
            "apart to restate against; run a variant at this draw's period"
        )
    return chosen


def restate(
    mc: dict,
    floors: list[dict],
    cal_records: list[dict],
    integrator: dict | None = None,
) -> dict:
    step_s = floors[0]["step_s"]
    # Two unresolved-edge quantization figures, both arithmetic on the grid
    # step (see this module's docstring): the worst case over grid phases for a
    # perfectly periodic clock, `step * sqrt(f*(1-f))` maximized at f = 0.5,
    # and the uniformly-spread-phase case a really-jittering signal approaches.
    unresolved_worst_s = 0.5 * step_s
    unresolved_uniform_s = math.sqrt(2.0) * step_s / math.sqrt(12.0)
    integrator_frac = 0.0 if integrator is None else integrator["floor_frac"]

    rows = []
    for draw in mc["draws"]:
        floor = match_floor(draw, floors)
        period_s = 1.0 / draw["freq_hz"]
        measured_s = draw["jitter_frac"] * period_s
        # The dump grid's share, at this draw's own period, and the
        # integrator's -- the latter a fraction of the ring's period, applied
        # to this draw's own (the two rings' periods differ by well under the
        # figure's own printed precision). Independent errors: one quadrature.
        grid_s = floor["floor_frac"] * floor["period_s"]
        integrator_s = integrator_frac * period_s
        floor_s = math.sqrt(grid_s**2 + integrator_s**2)
        if measured_s > floor_s:
            residual_s: float | None = math.sqrt(measured_s**2 - floor_s**2)
        else:
            residual_s = None
        # Read for period-and-grid coverage only -- this script declines to
        # apply the calibrated floor as a correction (see this module's
        # docstring); an empty list here just means "no calibration variant at
        # this draw's own period and grid", which is the gap the rendered
        # restatement names.
        cal_at_period = calibration_variants_at(period_s, cal_records, step_s)
        cal_other_grid = [
            c
            for c in calibration_variants_at(period_s, cal_records)
            if not math.isclose(c["step_s"], step_s, rel_tol=1e-9)
        ]
        # A bracket over the period-and-grid-matched family's own measured
        # range (issue #205) -- distinct from the single-value correction this
        # module's docstring explains this script still declines to make.
        bracket = calibration_bracket(
            period_s, measured_s, cal_records, step_s, integrator_s=integrator_s
        )
        # The pessimistic floor this draw is tested against: the grid's own
        # worst case with the integrator's share in the same quadrature.
        worst_s = math.sqrt(unresolved_worst_s**2 + integrator_s**2)
        rows.append(
            {
                "draw": draw,
                "floor": floor,
                "period_s": period_s,
                "budget_s": ROW_9_MAX_FRAC * period_s,
                "measured_s": measured_s,
                "grid_s": grid_s,
                "integrator_s": integrator_s,
                "floor_s": floor_s,
                "residual_s": residual_s,
                "residual_frac": None if residual_s is None else residual_s / period_s,
                "worst_s": worst_s,
                "below_unresolved_worst": measured_s < worst_s,
                # Does this draw still miss row 9 even if the most pessimistic
                # floor arithmetic allows at this grid applied to it?
                "misses_under_worst": (
                    measured_s > worst_s
                    and math.sqrt(measured_s**2 - worst_s**2) / period_s
                    > ROW_9_MAX_FRAC
                ),
                "calibration_variants": cal_at_period,
                "has_calibration": bool(cal_at_period),
                "calibration_other_grid": cal_other_grid,
                "calibration_bracket": bracket,
            }
        )
    # Rounded to 1 fs: `fmean` over each record's own ~300-edge PWL schedule
    # accumulates float error of that order between otherwise-identical
    # periods (calibration.py's `restate` rounds the same way for the same
    # reason), which would otherwise read as spurious distinct periods.
    calibration_periods_s = sorted(
        {round(c["period_s"], 15) for c in cal_records if math.isclose(c["step_s"], step_s, rel_tol=1e-9)}
    )
    return {
        "step_s": step_s,
        "unresolved_worst_s": unresolved_worst_s,
        "unresolved_uniform_s": unresolved_uniform_s,
        "integrator_frac": integrator_frac,
        "rows": rows,
        "calibration_periods_s": calibration_periods_s,
    }


def _trials(rows: list[dict]) -> str:
    """`trial 5` / `trials 2 and 3` / `trials 2, 3 and 5`."""
    names = [str(r["draw"]["trial"]) for r in rows]
    if len(names) == 1:
        return f"trial {names[0]}"
    return f"trials {', '.join(names[:-1])} and {names[-1]}"


def _verb(n: int, plural: str, singular: str) -> str:
    """`miss` / `misses` -- the verb form a count of `n` takes."""
    return plural if n != 1 else singular


def render(
    mc: dict,
    floors: list[dict],
    cal_records: list[dict],
    derived: dict,
    integrator: dict | None = None,
    all_floors: list[dict] | None = None,
) -> str:
    step_s = derived["step_s"]
    if all_floors is None:
        all_floors = floors
    grids = sorted({f["step_s"] for f in all_floors})
    out: list[str] = []
    a = out.append

    a("# `sim/pll-lock-mc`'s measured period jitter, restated against the measured floor")
    a("")
    a(
        "**Generated** by `sim/pll-lock-mc/analysis/jitter_floor.py` -- do not edit by "
        "hand. Re-derive with `--write`, verify with `--check`. Every figure below is "
        "read from a committed record (or from that record's own committed per-point "
        "netlist); nothing here simulates or measures."
    )
    a("")
    a("## Inputs")
    a("")
    a(
        f"- Measured: `{_repo_rel(mc['path'])}` "
        f"(record `{mc['record_id']}`) -- {len(mc['draws'])} locked draw(s) carrying a "
        "period-jitter figure, dumped on a "
        f"**{1e12 * step_s:.0f} ps** grid: read from the `tran` card of the trials' "
        "own committed per-point netlists beside the record (or from its "
        "harness-rendered `Analysis identity` line), never assumed."
    )
    families = ", ".join(
        f"{sum(1 for f in all_floors if math.isclose(f['step_s'], g, rel_tol=1e-9))} at {1e12 * g:.0f} ps"
        for g in grids
    )
    a(
        f"- Floor: `sim/jitter-floor/records/` -- the {len(floors)} variant record(s) "
        "of the null control (an ideal pulse source of exactly constant period, true "
        "period jitter zero by construction) at that same "
        f"{1e12 * step_s:.0f} ps dump grid. The experiment holds {len(all_floors)} "
        f"record(s) at {len(grids)} grid(s) in all -- {families} -- and only the family "
        "at the measured record's own grid is read here: the floor is a function of "
        "ratios to the step, so a floor at one grid says nothing about the floor at "
        "another."
    )
    if integrator is not None:
        a(
            f"- Integrator: `{_repo_rel(integrator['path'])}` (variant "
            f"`{integrator['variant']}`) -- the integrator's own share of the floor, "
            f"**{_pct(integrator['floor_frac'])}**, measured on `design/vco`'s ring "
            "open-loop (true period jitter zero by construction) at this record's own "
            f"settings and on the same {1e12 * step_s:.0f} ps grid. Independent of the "
            "grid's share; the two are removed together, in quadrature."
        )
    cal_at_grid = [
        c for c in cal_records if math.isclose(c["step_s"], step_s, rel_tol=1e-9)
    ]
    a(
        f"- Calibration, read for period-and-grid coverage and, where both match, a "
        "residual bracket (see \"Why this restatement declines...\" below -- no single "
        f"calibrated floor is ever picked as a correction): `sim/jitter-calibration/"
        f"records/` -- {len(cal_records)} variant record(s) of a source with known, "
        f"nonzero injected jitter (issue #185), spanning "
        f"{len({round(c['period_s'], 15) for c in cal_records})} distinct nominal "
        f"period(s); {len(cal_at_grid)} of them at this record's {1e12 * step_s:.0f} ps "
        "grid."
    )
    a("")
    a("## The floor family, as measured")
    a("")
    a(
        "| Variant | Record | Pulse period | Edge (TR=TF) | Edge / grid step | "
        "frac(period / step) | Floor reported | Population |"
    )
    a("|---|---|---|---|---|---|---|---|")
    for f in sorted(floors, key=lambda r: r["variant"]):
        ratio = f["period_s"] / f["step_s"]
        a(
            f"| {f['variant']} | `{f['record_id']}` | {1e9 * f['period_s']:.4f} ns | "
            f"{_ps(f['edge_s'])} | {f['edge_s'] / f['step_s']:.2f} | "
            f"{ratio - math.floor(ratio):.3f} | {_pct(f['floor_frac'])} | "
            f"{f['cycles']} cycles |"
        )
    a("")
    a(
        "Read this as the two dependences `sim/jitter-floor/testbench/tb.json` states: "
        "the floor collapses once the clock's transition spans two or more grid samples "
        "(the interpolation then happens across a bracketing pair that both sit on the "
        "ramp), and, for an edge the grid cannot resolve, it is set by how far the grid "
        "phase of successive edges walks -- the fractional part of period/step."
    )
    a("")
    a("## The restatement")
    a("")
    a(
        "Quadrature removal, `sqrt(measured^2 - grid^2 - integrator^2)`, at each draw's "
        "own measured post-lock period, against the worst-case (fastest-edge) "
        "grid-floor variant measured at that period, with the integrator's share "
        "(above) removed in the same quadrature. Row 9's bound is 1.0 % of the output "
        "period; the `Budget` column is that bound in absolute time, for scale against "
        f"the {1e12 * step_s:.0f} ps grid."
    )
    a("")
    a(
        "| Trial | Verdict in record | f_out | Budget (1.0 %) | Measured | Grid floor "
        "(variant) | Integrator floor | Floor-removed | Floor-removed % | Still misses "
        "row 9 at this floor? |"
    )
    a("|---|---|---|---|---|---|---|---|---|---|")
    for r in derived["rows"]:
        draw = r["draw"]
        floor = r["floor"]
        if r["residual_s"] is None:
            verdict = "**not separable** -- measured figure is at or below the floor"
        elif r["residual_frac"] > ROW_9_MAX_FRAC:
            verdict = "**yes**"
        elif draw["jitter_frac"] > ROW_9_MAX_FRAC:
            verdict = "**no** -- inside the bound once the floor is removed"
        else:
            verdict = "**no** -- inside the bound with and without the floor removed"
        a(
            f"| {draw['trial']} | {draw['verdict']} | "
            f"{draw['freq_hz'] / 1e6:.1f} MHz | {_ps(r['budget_s'])} | "
            f"{_pct(draw['jitter_frac'])} ({_ps(r['measured_s'])}) | "
            f"{_pct(floor['floor_frac'])} ({_ps(r['grid_s'])}, {floor['variant']}) | "
            f"{_pct(derived['integrator_frac'])} ({_ps(r['integrator_s'])}) | "
            f"{_ps(r['residual_s'])} | {_pct(r['residual_frac'])} | {verdict} |"
        )
    a("")
    a("## The regime the null control does not reproduce")
    a("")
    a(
        "The null control's period is exactly constant, so its edges walk through grid "
        "phase deterministically. A signal with real jitter comparable to the grid step "
        "does not: its edges land at grid phases spread by that jitter, which is a wider "
        "distribution and therefore a different floor. Neither figure below is measured "
        "here (`sim/jitter-calibration`, issue #185, is the control that measures the "
        "second -- see its `analysis/calibration.md`, which finds that *which way* the "
        "null control's floor differs from the floor a jittering signal carries is "
        "itself a property of the period being corrected); both are arithmetic "
        f"on this {1e12 * step_s:.0f} ps grid, printed with their formulas:"
    )
    a("")
    a(
        f"- `step * sqrt(f*(1-f))`, maximized at `f = 0.5`, i.e. `step/2` = "
        f"**{_ps(derived['unresolved_worst_s'])}** -- the worst case over grid phases "
        "for a perfectly periodic clock, which is the largest floor any unresolved edge "
        "with adjacent-interval quantization can carry."
    )
    a(
        f"- `sqrt(2)*step/sqrt(12)` = `0.41*step` = "
        f"**{_ps(derived['unresolved_uniform_s'])}** -- edges at independent, "
        "uniformly-spread grid phases, the case a really-jittering signal approaches."
    )
    a("")
    a(
        f"Applying the larger of the two ({_ps(derived['unresolved_worst_s'])}, with the "
        "integrator's share in quadrature) to each draw, as a test of whether the "
        "conclusion above survives the most pessimistic floor arithmetic allows:"
    )
    a("")
    for r in derived["rows"]:
        draw = r["draw"]
        worst = r["worst_s"]
        if r["below_unresolved_worst"]:
            a(
                f"- Trial {draw['trial']}: measured {_ps(r['measured_s'])} RMS, which is "
                f"**below** {_ps(worst)}. A quadrature-additive error cannot exceed the "
                "total it contributes to, so this draw's own magnitude rules that "
                "pessimistic floor out for it -- whatever floor applies to this draw is "
                "smaller than its measured figure, which is what the restatement above "
                "already assumes."
            )
        else:
            residual = math.sqrt(max(r["measured_s"] ** 2 - worst**2, 0.0))
            a(
                f"- Trial {draw['trial']}: measured {_ps(r['measured_s'])} RMS. Even if "
                f"the whole {_ps(worst)} applied, {_ps(residual)} "
                f"({_pct(residual / r['period_s'])} of its period) would remain -- "
                + (
                    "still outside row 9's bound."
                    if residual / r["period_s"] > ROW_9_MAX_FRAC
                    else "inside row 9's bound."
                )
            )
    a("")
    still = [
        r for r in derived["rows"] if r["residual_frac"] and r["residual_frac"] > ROW_9_MAX_FRAC
    ]
    robust = [r for r in derived["rows"] if r["misses_under_worst"]]
    # A draw that is inside the bound once the floor is removed has no
    # ambiguity left to resolve, whatever floor model applies; the ones that
    # keep one are those still outside it whose own magnitude is below the
    # pessimistic floor.
    ambiguous = [r for r in still if not r["misses_under_worst"]]
    a("## Why this restatement declines to apply the calibration-informed floor")
    a("")
    cal_periods = derived["calibration_periods_s"]
    a(
        "`sim/jitter-calibration` (issue #185) measures the regime above directly, with "
        "a known, nonzero injected jitter, instead of arguing it from grid arithmetic. "
        "Its `analysis/calibration.md` finds that the two floors are different "
        "quantities -- not one a conservative bound on the other -- and that the "
        "null-control floor's error **changes sign** with `frac(period/step)`: where the "
        "walk-phase figure `step*sqrt(f*(1-f))` is the larger of the two grid bounds "
        "above, the null control *over*-states the floor a strongly jittering signal "
        "carries and a correction using it over-corrects; where it is the smaller one, "
        "the error runs the other way."
    )
    a("")
    a(
        f"That campaign's {len(cal_records)} committed variant record(s) span "
        f"{len({round(c['period_s'], 15) for c in cal_records})} distinct nominal "
        "period(s) at "
        + ", ".join(
            f"{1e12 * g:g} ps" for g in sorted({c["step_s"] for c in cal_records})
        )
        + " -- "
        + (
            f"so the sign's period dependence is measured there rather than argued "
            "from the formula (issue #197)."
            if len({round(c['period_s'], 15) for c in cal_records}) > 1
            else "so the sign's period dependence is argued there from the formula "
            "rather than measured."
        )
        + f" {len(cal_at_grid)} of them ran at this record's own "
        f"{1e12 * step_s:.0f} ps grid. Checked against each locked draw's own measured "
        "period and grid:"
    )
    a("")
    a(
        "| Trial | f_out | Period | frac(period / step) | Calibration variant at this "
        "period and grid? |"
    )
    a("|---|---|---|---|---|")
    for r in derived["rows"]:
        draw = r["draw"]
        ratio = r["period_s"] / step_s
        frac = ratio - math.floor(ratio)
        if r["has_calibration"]:
            variants = ", ".join(c["variant"] for c in r["calibration_variants"])
            coverage = f"**yes** -- {variants}"
        elif r["calibration_other_grid"]:
            others = ", ".join(c["variant"] for c in r["calibration_other_grid"])
            grids_other = ", ".join(
                f"{1e12 * g:g} ps"
                for g in sorted({c["step_s"] for c in r["calibration_other_grid"]})
            )
            coverage = (
                f"**no** -- {others} ran at this period, but on the {grids_other} grid"
            )
            coverage = coverage + ("s" if len({c["step_s"] for c in r["calibration_other_grid"]}) > 1 else "")
        else:
            coverage = "**no**"
        a(
            f"| {draw['trial']} | {draw['freq_hz'] / 1e6:.1f} MHz | "
            f"{1e9 * r['period_s']:.4f} ns | {frac:.3f} | {coverage} |"
        )
    a("")
    if not cal_at_grid:
        other_grids = sorted({c["step_s"] for c in cal_records})
        coarser = ", ".join(
            f"{g / step_s:g}x coarser" if g > step_s else f"{step_s / g:g}x finer"
            for g in other_grids
        )
        a(
            "No calibration variant has run at this record's grid. Every one of that "
            "campaign's records ran on the "
            + ", ".join(f"{1e12 * g:g} ps" for g in other_grids)
            + f" grid -- a {coarser} one -- and the floor a jittering signal carries "
            "does not transfer across grids by assumption any more than it transfers "
            "across periods, so nothing calibration-informed is applied to any draw "
            "below, in either direction."
        )
        a("")
    robust_covered = [r for r in robust if r["has_calibration"]]
    ambiguous_covered = [r for r in ambiguous if r["has_calibration"]]
    ambiguous_uncovered = [r for r in ambiguous if not r["has_calibration"]]
    if robust_covered:
        a(
            f"{_trials(robust_covered).capitalize()} already has a calibration family at "
            "its own period and grid, but is resolved without it -- it is one of the "
            f"{len(robust)} draw(s) that miss row 9 even under the null control's own "
            "most pessimistic floor arithmetic (the bullet above), so nothing about its "
            "verdict depends on the calibration curve."
        )
        a("")
    if ambiguous:
        a(
            f"Of the draws with a residual ambiguity left to resolve "
            f"({_trials(ambiguous)}), "
            + (
                f"{_trials(ambiguous_covered)} now has a calibration family at its own "
                "period and grid ("
                + "; ".join(
                    f"{1e9 * r['period_s']:.4f} ns -- "
                    + ", ".join(c["variant"] for c in r["calibration_variants"])
                    for r in ambiguous_covered
                )
                + ")"
                if ambiguous_covered
                else "none has a calibration family at its own period and grid"
            )
            + (
                f", and {_trials(ambiguous_uncovered)} still has none ("
                + ", ".join(
                    f"{1e9 * r['period_s']:.4f} ns" for r in ambiguous_uncovered
                )
                + ", a period or grid the calibration family has never visited)."
                if ambiguous_uncovered
                else ", and none is left without one."
            )
        )
        a("")
    a(
        "**Decision (issue #205): still decline to pick a single calibrated floor for "
        "any draw, but apply a bracket over a period-and-grid-matched family's whole "
        "measured range where the cross-period ground has been retired.** Picking one "
        "calibrated floor by interpolating the family at a draw's own measured "
        "magnitude stays circular whether or not the period matches: a draw's measured "
        "figure already contains the floor being looked up, so using it to select "
        "which family row applies assumes what the correction is trying to bound. That "
        "ground rules out a single corrected number for every draw here and is not "
        "weakened by any calibration run -- no trial below gets one. A **bracket** does "
        "not make that move: it reads the residual at *every* fully-unresolved variant "
        "the family ran at a draw's own period and grid, rather than selecting one row "
        "by the draw's own magnitude."
        + (
            f" Applying one is now possible for {_trials(ambiguous_covered)} -- its "
            "period-and-grid-matched `sim/jitter-calibration` family has been run."
            if ambiguous_covered
            else ""
        )
        + (
            f" It still is not for {_trials(ambiguous_uncovered)}: with no calibration "
            "variant at "
            + ", ".join(f"{1e9 * r['period_s']:.4f} ns" for r in ambiguous_uncovered)
            + " on this grid, a bracket there would still be the unmeasured "
            "cross-period or cross-grid extrapolation `calibration.md` warns against, "
            "on a quantity that does not transfer by assumption."
            if ambiguous_uncovered
            else ""
        )
    )
    a("")
    if ambiguous_covered:
        a(
            f"**{_trials(ambiguous_covered).capitalize()}'s bracket, at its own "
            "period and grid.** The period-and-grid-matched family's fully-unresolved "
            "variants (fastest edge -- the same regime the null-control floor above is "
            "drawn from), read against this draw's own measured figure rather than at a "
            "single selected magnitude. Each floor is the calibration variant's own "
            "grid-only implied floor (the ideal PWL source carries no integrator "
            "error), combined in quadrature with this draw's integrator share "
            "before the residual is taken, so the bracket and the main table share one "
            "baseline:"
        )
        a("")
        a(
            "| Trial | Family variant | Injected | Implied floor (fastest edge) | "
            "Residual vs. this floor (+ integrator) |"
        )
        a("|---|---|---|---|---|")
        for r in ambiguous_covered:
            for p in r["calibration_bracket"]["points"]:
                residual_cell = (
                    f"{_ps(p['residual_s'])} ({_pct(p['residual_frac'])})"
                    if p["residual_s"] is not None
                    else "**not separable** -- measured figure is at or below this implied floor"
                )
                a(
                    f"| {r['draw']['trial']} | {p['variant']} | "
                    f"{_pct(p['injected_frac'])} | {_ps(p['implied_floor_s'])} | "
                    f"{residual_cell} |"
                )
        a("")
        for r in ambiguous_covered:
            draw = r["draw"]
            points = r["calibration_bracket"]["points"]
            separable = [p for p in points if p["residual_s"] is not None]
            not_separable = [p for p in points if p["residual_s"] is None]
            if not separable:
                a(
                    f"Trial {draw['trial']}'s measured figure is at or below every "
                    "fully-unresolved variant's implied floor this family ran at its "
                    "period -- the bracket is **not separable** at every point measured."
                )
                a("")
                continue
            widest = max(separable, key=lambda p: p["residual_s"])
            narrowest = min(separable, key=lambda p: p["residual_s"])
            lo_frac, hi_frac = narrowest["residual_frac"], widest["residual_frac"]
            cal_totals = [p["total_floor_s"] for p in points]
            if r["floor_s"] < min(cal_totals):
                floor_cmp = "(smaller) "
            elif r["floor_s"] > max(cal_totals):
                floor_cmp = "(larger) "
            else:
                floor_cmp = ""
            if len(separable) > 1:
                numeric_range = (
                    f"{_ps(widest['residual_s'])} ({_pct(hi_frac)}), at "
                    f"{widest['variant']}'s {_pct(widest['injected_frac'])}-injected "
                    f"implied floor, down to {_ps(narrowest['residual_s'])} "
                    f"({_pct(lo_frac)}), at {narrowest['variant']}'s "
                    f"{_pct(narrowest['injected_frac'])}-injected implied floor"
                )
            else:
                numeric_range = (
                    f"{_ps(widest['residual_s'])} ({_pct(hi_frac)}), at "
                    f"{widest['variant']}'s {_pct(widest['injected_frac'])}-injected "
                    "implied floor -- the only fully-unresolved variant this draw's own "
                    "measured figure clears"
                )
            if lo_frac > ROW_9_MAX_FRAC:
                where = "still above"
            elif hi_frac <= ROW_9_MAX_FRAC:
                where = "inside"
            else:
                where = "straddling"
            a(
                f"Trial {draw['trial']}'s bracket over this family runs from "
                + numeric_range
                + (
                    ", through **not separable** at "
                    + " and ".join(p["variant"] for p in not_separable)
                    + " -- where the family's own implied floor at this period already "
                    "meets or exceeds this draw's measured figure"
                    if not_separable
                    else ""
                )
                + f". Against the {_ps(r['residual_s'])} ({_pct(r['residual_frac'])}) "
                f"already reported above under the {floor_cmp}null-control floor, the "
                "bracket does not move the verdict: its numeric "
                + ("end, " if len(separable) == 1 else "range, ")
                + (
                    f"{_pct(hi_frac)}"
                    if len(separable) == 1
                    else f"{_pct(lo_frac)} to {_pct(hi_frac)}"
                )
                + f", is {where} row 9's 1.0 % bound"
                + (
                    ", and its non-numeric end says only that the "
                    "measurement cannot rule out that a larger share of this draw's own "
                    "measured spread is floor -- not that the draw is inside the bound."
                    if not_separable
                    else ", with every point of the bracket separable at this period "
                    "and grid, so no end of it is left non-numeric."
                )
            )
            a("")
    if ambiguous_uncovered:
        a(
            "**The run that would close the remaining gap**: a `sim/jitter-calibration` "
            "variant family (the same 3 injected magnitudes x 3 edges that campaign runs) "
            "at "
            + " and ".join(
                f"{1e9 * r['period_s']:.4f} ns" for r in ambiguous_uncovered
            )
            + f" on this {1e12 * step_s:.0f} ps grid -- {_trials(ambiguous_uncovered)}'s "
            "own measured period and grid, which the calibration family has not visited. "
            "Until then this restatement has nothing period-and-grid-matched to read "
            "there, in either direction, and no bracket applies."
        )
        a("")
    a("## What this does and does not settle")
    a("")
    resolved_end = max(floors, key=lambda f: f["edge_s"])
    floor_fracs = [r["floor_s"] / r["period_s"] for r in derived["rows"]]
    floor_range = (
        f"{_pct(min(floor_fracs))}"
        if _pct(min(floor_fracs)) == _pct(max(floor_fracs))
        else f"{_pct(min(floor_fracs))}-to-{_pct(max(floor_fracs))}"
    )
    if still:
        a(
            f"- **{len(still)} of {len(derived['rows'])} locked draws still "
            f"{_verb(len(still), 'miss', 'misses')} ratified "
            "row 9's 1.0 % bound once the measured floor is removed in quadrature** -- the "
            "floor this null control measures at each draw's own period, with the fastest "
            "edge (largest floor) the family ran, and the integrator's share beside it. "
            f"At the *other* end of the family, {resolved_end['variant']}'s "
            f"{_ps(resolved_end['edge_s'])} edge, the measured floor is "
            f"{_pct(resolved_end['floor_frac'])} and the draws' figures stand "
            "unchanged. So under both regimes the control itself covers, the recorded "
            "miss is the circuit's, not the grid's."
        )
    else:
        a(
            f"- **All {len(derived['rows'])} locked draws are inside ratified row 9's "
            "1.0 % bound with the measured floor removed in quadrature, as they were "
            "without it** -- the floor this null control measures at each draw's own "
            "period, with the fastest edge (largest floor) the family ran, and the "
            "integrator's share beside it. The record states no miss to attribute: the "
            "question the restatement answers for it is how much of each figure is "
            f"measurement, and the floor accounts for {floor_range} of each draw's "
            "period -- the rest is the circuit's. At the "
            f"*other* end of the family, {resolved_end['variant']}'s "
            f"{_ps(resolved_end['edge_s'])} edge, the measured floor is "
            f"{_pct(resolved_end['floor_frac'])} and the figures stand unchanged."
        )
    a(
        f"- **{len(robust)} of {len(derived['rows'])} "
        f"{_verb(len(robust), 'miss', 'misses')} it even under the most "
        "pessimistic floor arithmetic allows at this grid** "
        f"({_ps(derived['unresolved_worst_s'])} per period of grid error, combined in "
        "quadrature with each draw's own integrator share)"
        + (
            f": {_trials(robust)}. That miss is not readable as a measurement artefact "
            "under any floor model considered here."
            if robust
            else "."
        )
    )
    if ambiguous:
        a(
            f"- **The remaining {_trials(ambiguous)} "
            f"{_verb(len(ambiguous), 'keep', 'keeps')} a residual ambiguity, and this "
            "restatement declines to resolve it rather than argue it away.** "
            + (
                "Their own magnitude rules out the fully-unresolved, uniformly-spread-phase "
                f"floor ({_ps(derived['unresolved_uniform_s'])}, which exceeds what they "
                "measured), but an"
                if all(r["measured_s"] < derived["unresolved_uniform_s"] for r in ambiguous)
                else "Their own magnitude does not by itself rule out the "
                "fully-unresolved, uniformly-spread-phase floor "
                f"({_ps(derived['unresolved_uniform_s'])}), and an"
            )
            + " *intermediate* floor -- edges the grid only partly "
            "resolves, at grid phases spread by the draw's own jitter rather than by a "
            "constant period's walk -- is not bounded by the null control's figure, "
            "and a large enough one would put them inside the bound. "
            "`sim/jitter-calibration` (issue #185) measures exactly that regime, at "
            f"{len(derived['calibration_periods_s'])} nominal period(s) so far; "
            + (
                f"{_trials([r for r in ambiguous if r['has_calibration']])} "
                "now has a family at its own period and "
                if any(r["has_calibration"] for r in ambiguous)
                else ""
            )
            + (
                f"{_trials([r for r in ambiguous if not r['has_calibration']])} "
                "does not"
                if any(not r["has_calibration"] for r in ambiguous)
                else "every ambiguous draw now has one"
            )
            + " -- see \"Why this restatement declines...\" above for the argued "
            "decision (issue #205)"
            + (
                ": a bracket now applies to the period-and-grid-matched draw(s) there "
                "without resolving their ambiguity to a pass -- "
                + (
                    "its numeric range still misses row 9"
                    if all(
                        p["residual_frac"] > ROW_9_MAX_FRAC
                        for r in ambiguous_covered
                        for p in r["calibration_bracket"]["points"]
                        if p["residual_s"] is not None
                    )
                    else "its numeric range is not wholly inside row 9's bound"
                )
                + (
                    " and its other end is \"not separable\", never a clean bound"
                    if any(
                        p["residual_s"] is None
                        for r in ambiguous_covered
                        for p in r["calibration_bracket"]["points"]
                    )
                    else ""
                )
                if ambiguous_covered
                else ""
            )
            + (
                (" -- and " if ambiguous_covered else ": ")
                + "the period-mismatched draw(s) still have nothing "
                "period-matched to read, which remains their own open gap, named rather "
                "than folded into the period-matched draw's treatment."
                if ambiguous_uncovered
                else "."
            )
        )
    a(
        "- **It does not ratify, relax or restate row 9**, and it does not turn the "
        "recorded result into a pass or a failure verdict of its own. "
        f"`{_repo_rel(mc['path'])}` stands exactly as written, per `sim/README.md`'s "
        "append-only rule; this document is a derived reading of it, not a correction "
        "to it."
    )
    a(
        "- **It does not establish which floor variant the real DUT sits at.** "
        "`sim/vco-clk-transition` (issue #186) measures `design/vco`'s `CLK` "
        "transition time, and its `analysis/bracket.md` reads it against the 200 ps "
        "family; the same reading against this grid's family is not taken here, so the "
        "applicable floor is bounded by this family rather than read off it. The first "
        "bullet is stated over both ends of the family so it does not depend on that "
        "answer; for a draw that missed, that measurement read together with a "
        "period-and-grid-matched `sim/jitter-calibration` variant (issue #197) is what "
        "would close it."
    )
    a("")
    return "\n".join(out) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument(
        "record",
        nargs="?",
        default=str(MC_RECORD),
        help=(
            "the sim/pll-lock-mc record to restate (default: the campaign's current "
            "record, 20260925-224917-3a2dd6e)"
        ),
    )
    ap.add_argument(
        "--floor-experiment",
        default=str(FLOOR_EXPERIMENT),
        help="the sim/jitter-floor experiment directory holding the floor records",
    )
    ap.add_argument(
        "--calibration-experiment",
        default=str(CALIBRATION_EXPERIMENT),
        help=(
            "the sim/jitter-calibration experiment directory holding the calibration "
            "records (read for period-and-grid coverage and, where matched, a residual "
            "bracket -- see this module's docstring)"
        ),
    )
    ap.add_argument(
        "--integrator-experiment",
        default=str(INTEGRATOR_EXPERIMENT),
        help=(
            "the sim/integrator-floor experiment directory; the record at the "
            "measured record's own dump grid and reltol is selected from it"
        ),
    )
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--write", action="store_true", help=f"write {OUTPUT.name}")
    mode.add_argument(
        "--check", action="store_true", help="verify the committed document, exit 1 on drift"
    )
    args = ap.parse_args(argv)

    try:
        mc = parse_mc_record(Path(args.record))
        _assert_bound(
            (REPO_ROOT / "sim" / "pll-lock-mc" / "testbench" / "tb.json").read_text()
        )
        # Both floors must be the ones measured at THIS record's settings:
        # read the analysis the record ran under from its own evidence, then
        # take only the floor family at its grid and the integrator variant at
        # its grid and tolerance.
        analysis = mc_analysis(mc)
        step_s = analysis["step_s"]
        all_floors = parse_floor_record_set(Path(args.floor_experiment))
        floors = family_at_grid(all_floors, step_s, Path(args.floor_experiment))
        integrator = select_integrator_record(
            Path(args.integrator_experiment), step_s, analysis["reltol"]
        )
        cal_records = parse_calibration_records(Path(args.calibration_experiment))
        derived = restate(mc, floors, cal_records, integrator)
        text = render(mc, floors, cal_records, derived, integrator, all_floors)
    except (AnalysisError, OSError) as exc:
        print(f"jitter_floor.py: {exc}", file=sys.stderr)
        return 2

    return emit_document(
        OUTPUT, text, write=args.write, check=args.check, prog="jitter_floor.py"
    )


if __name__ == "__main__":
    raise SystemExit(main())
