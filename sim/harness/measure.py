"""Derive design measurements from a transient run, instead of only plumbing.

Everything else in `sim/harness` judges a PVT point by whether ngspice
*finished* it (`runner._run_ngspice_and_judge`'s "exits 0, printed its
analysis-completion marker, emitted no `Error:` line"). That is a harness
plumbing check, not a design measurement -- it cannot say what frequency the
DUT ran at, whether a loop locked, or how asymmetric the output clock was.
This module is the missing measurement layer.

The stimulus and reduction can be tested independently without a simulator.
`sim/tests/test_measure_spec.py` covers the manifest schema and stimulus,
`sim/tests/test_measure_waveform.py` checks the waveform primitives, and
`sim/tests/test_measure.py` drives trace-level reduction and grading.

1. **Stimulus** -- `build_control_block` composes the ngspice `.control`
   section the runner injects into each patched netlist: initial conditions,
   one `tran` per swept point, `linearize` onto a uniform grid, and a
   `wrdata` dump of the measured node. Putting the analysis here rather than
   in the testbench schematic is what makes the transient window a manifest
   knob -- `sim/pll` can run a lock-capable window without editing
   `tb_pll.sch`, and a sweep campaign (`sim/vco`) can run every swept point
   inside one ngspice invocation, paying the sky130 model-library parse once.
2. **Reduction** -- `parse_wrdata` -> `edge_times` -> `mean_frequency` /
   `duty_cycle` / `lock_time` / `period_jitter` -> `measure_trace`, which folds
   those into one `Measurement` per (point, swept value). A manifest with a
   `measure.ripple` block also dumps the named DC-ish nodes
   (`parse_wrdata_columns`) and reduces each to a peak-to-peak figure over the
   final settled window of the transient (`ripple_pp`), reported alongside --
   never gating -- the clock measurement. A manifest with a `measure.transition`
   block additionally reduces the same `v(node)` samples `edge_times` already
   has in hand to a rise/fall transition time (`transition_times`, issue
   #186) -- the 10-90% (default; a manifest may state another pair of
   fractions) edge speed, again reported alongside and never gating the
   clock measurement. A manifest with a `measure.levels` block reduces the same
   samples to the settled output levels V_OH / V_OL (`output_levels`, issue
   #232) -- the median of the samples above / below the threshold crossing, so
   a brief edge overshoot does not read as the level -- reported alongside
   (with the true extremes) and never gating either.

Those two halves are three modules since issue #640, and this file is the
compatibility façade over them: `measure_spec.py` holds the stimulus half
together with the manifest schema, SPICE literals and value formatters;
`measure_waveform.py` holds the pure waveform primitives (`parse_wrdata` ->
`edge_times` -> ... -> `period_jitter`); and this file holds the trace-level
reduction that folds them (`measure_trace`, `measure_quadrature`,
`aggregate`) and re-exports every moved name, so every function named above
is still reached as `harness.measure.<name>`.

## What "locked" means here

Stated once, in code, so every record that cites it means the same thing:

> The output is **locked at time t** when the mean output frequency over
> *every* sliding window of `window_cycles` consecutive output cycles
> beginning at or after `t` lies within +/- `tolerance_frac` of the target
> frequency, and does so through the end of the simulated window, with at
> least `min_hold_cycles` output cycles of in-band data after `t`.
> **Time-to-lock** is the earliest such `t`. If no such `t` exists, the point
> reports **no lock** -- explicitly, never as "the frequency at the end of
> the run".

The `min_hold_cycles` term is what stops the criterion being trivially
satisfied by the final window of a run that is still slewing: without it, a
loop that first touches the target band one cycle before the transient ends
would be reported as locked. The "through the end of the simulated window"
term is what stops a loop that locks and then falls back out from being
reported as locked at its first excursion into the band. A clock that stops
leaves only completed, in-band windows behind, so the pending window counts
too: lock is lost once it is already too long at `tran_stop` to reach the
lower frequency bound. This is measured the same way whether or not
`require_lock` gates the verdict. A dump that does not reach `tran_stop` is
refused as incomplete evidence.

## What "period jitter" means here

`spec/target-spec.md` row 9 is **RATIFIED** (`DR-006`, #151) and states the
quantity in percentage form, so this module measures exactly that form and
nothing else:

> **Period jitter** is the standard deviation of the measured period `T_k`
> over a population of consecutive output cycles taken after lock, divided by
> that population's mean period. It is reported as a **fraction** internally
> (`Measurement.period_jitter_frac`) and rendered as a percentage; any
> absolute picosecond figure is a derived restatement of it, never the
> measured quantity.

Three choices that a reader of a record is owed, stated here once:

- **The population is post-lock, and "lock" means this module's one lock
  criterion.** The population starts at `lock_time`'s `t_lock` when the
  manifest declares a `lock` block, and at `settle_from` when it does not.
  There is deliberately no second "has it settled yet" test -- a jitter
  number whose window was chosen by a different rule than the record's own
  lock column would not be comparable with it.
- **The periods come from the same interpolated rising edges everything else
  here is derived from** (`edge_times`), not from a second pass over the raw
  trace. `T_k = rising[k+1] - rising[k]`.
- **The standard deviation is the population one (`N` divisor,
  `statistics.pstdev`), not the sample estimator (`N-1`).** DR-006 words the
  spec'd quantity as a deviation "over a population of consecutive output
  cycles", i.e. over the cycles actually measured, and this reducer reports
  that literally rather than estimating the deviation of a hypothetical
  parent process. The two differ by `sqrt(N/(N-1))` -- 0.1 % at the 500-cycle
  populations a lock campaign produces, but the choice is stated rather than
  left for a reader to infer from a number.

A population smaller than the manifest's `jitter.min_cycles` yields **no
jitter number at all**, reported as such -- the same discipline the lock
criterion applies to a run that never locks (never present a value computed
from too little data as if it were the measurement).

### A gated bound may not ask for more cycles than the lock criterion guarantees

`jitter.min_cycles` and `lock.min_hold_cycles` sit in sibling blocks of the
same `measure` object, and they are **coupled**: `lock_time` only reports a
lock once at least `min_hold_cycles` cycles of in-band data follow the lock
instant, and `period_jitter`'s population is exactly those cycles. So on a
manifest that declares both blocks, the population of any *locked* point is
bounded below by `min_hold_cycles`, and the relation between the two knobs
decides what a FAIL from `_fold_jitter_bound` can mean:

- `jitter.min_cycles <= lock.min_hold_cycles` -- a locked point always holds
  enough cycles to form the statistic, so every FAIL the fold produces is a
  point that **missed** the bound: a design result, and the reason gating
  exists.
- `jitter.min_cycles > lock.min_hold_cycles` -- every locked point whose
  population lands in the gap FAILs for a population shortfall it was
  *arithmetically incapable* of avoiding. Against a ratified row that is an
  artefact verdict recorded as a design miss, which is the one thing this
  repo's evidence convention is most careful not to do.

**`MeasureSpec.from_manifest` therefore refuses the second shape** rather than
letting the fold mint the artefact, in the same place it refuses an
out-of-range `max_frac` or a `min_cycles` below 2 (#190). Rejecting at parse
time rather than merely wording the record's message more carefully is the
choice this module makes deliberately: a manifest is authored once and its
records are append-only evidence, so the cheap moment to catch the trap is
before a campaign spends hours producing a verdict a reader would then have
to be told not to believe.

The refusal is scoped to exactly the shape that can mint an artefact FAIL -- a
`lock` block, a stated `max_frac`, and `gate_on_bound` -- so the legitimate
reasons to want a larger population stay legal, and each of them already has a
way to say so in the manifest's existing vocabulary:

- a **jitter-only** manifest with no `lock` block (`sim/jitter-floor`) has no
  lock criterion to outrun, and its population starts at `settle_from`;
- a **characterization** manifest that wants a better-conditioned statistic
  than its own lock criterion guarantees sets `gate_on_bound` false (or states
  no bound at all) -- the shortfall is then reported against the point that
  hit it, never folded into a FAIL.

### The dump grid puts a floor under this figure

`build_control_block` below `linearize`s the measured node onto the manifest's
own `tran_step` grid before dumping it, and `edge_times` interpolates each
crossing linearly between the two grid samples that bracket it. So the grid
step sets a resolution floor under every jitter figure this module reports,
and row 9's bound is tight against it: 1.0 % of a 4 ns period is **40 ps**,
where `sim/pll-lock-mc`'s manifest dumps at 200 ps.

**That floor is measured, not argued** -- `sim/jitter-floor/` pushes an ideal
pulse source of exactly constant period (true period jitter zero by
construction) through this identical path, and its records report what this
module attributes to it. At a 200 ps grid the floor is not one number; it is a
function of two ratios, and the two behave very differently:

- **Transition time / grid step.** At an edge spanning five grid steps the
  floor is **0.000 %** (`sim/jitter-floor` variant C): both samples bracketing
  the 50 % crossing sit on the straight ramp, so the linear interpolation is
  exact. At one grid step it is 0.610 % (variant B), and at 1/10 of a step
  0.381-2.371 % (variants A1-A3). The floor is a *resolution* effect, so it
  collapses as soon as the grid resolves the edge.
- **Period / grid step.** For a constant period the grid phase of successive
  edges walks by the fractional part of that ratio, so at a fixed (fast) edge
  the floor runs from ~0 for a period that is an exact multiple of the step up
  to 2.371 % at variant A3's 0.585 fractional part.

**What grid a defensible row-9 figure needs**, so a future campaign does not
re-derive this:

1. **Resolve the edge.** `tran_step <= (transition time of the measured
   node)/2` makes the floor vanish rather than merely shrink. This is the
   cheap condition, but it needs the measured node's transition time to be
   known -- and for this repo's `CLK` that is not yet committed anywhere
   (issue #186).
2. **Or bound it unconditionally.** A crossing interpolated from a sample pair
   that straddles the whole edge lands in the middle of whichever grid
   interval holds it, so the per-edge error is bounded by half a step and the
   per-period floor is of order `0.4-0.5 * tran_step` RMS: exactly
   `tran_step * sqrt(f * (1 - f))` for a perfectly periodic clock of
   `(k + f)` steps (its maximum, `tran_step / 2`, at `f = 0.5`), and
   `sqrt(2) * tran_step / sqrt(12)` = `0.41 * tran_step` for edges landing at
   independent, uniformly-spread grid phases. Against row 9's 40 ps budget:
   200 ps buys a worst case of 100 ps (2.5x the whole budget), 20 ps buys
   10 ps (a quarter of it -- 6.4 ps at `sim/pll-lock-mc`'s own measured
   period), 10 ps buys 5 ps. `sim/tests/test_measure_waveform.py`'s
   `DumpGridResolutionFloorTests` pins those two figures.
3. **Cost it honestly.** `tran_step` also caps ngspice's internal timestep, so
   a 10x finer grid is roughly a 10x wall-clock cost on a campaign whose
   points already run ~1 h 20 m each. Refining the grid is a real spend, which
   is why `sim/jitter-floor` exists: the floor itself is measurable for the
   price of one 60-second run of a source and a resistor, with no PLL
   transient at all.

Two limits of that control, stated here because they bound what the floor
numbers above can be used for: it is a **null** control (a signal with real
jitter presents its edges at grid phases spread by that jitter, not at a
constant period's deterministic walk), and it says nothing about which of its
own variants the real DUT sits at (issue #186).
`sim/pll-lock-mc/analysis/jitter-floor/restatement.md` restates that
campaign's measured figures against this family.

The first of those two limits has its own control: `sim/jitter-calibration`
(issue #185) is the same shape of testbench with a **known, exactly specified
nonzero** injected period jitter instead of zero, so what it reports is a
calibration curve rather than a floor. Its measured answer at a 200 ps grid, at
each of the two nominal periods it has run (3.9170 ns and 3.9952 ns): an edge
the grid resolves returns the injected figure exactly, and for one it cannot,
the floor a *jittering* signal carries moves away from the null control's
walk-phase figure and toward the `sqrt(2) * tran_step / sqrt(12)`
uniformly-spread-phase figure above as the source's own jitter grows relative to
the grid step. It is therefore **not** safe to assume a null-control floor is a
conservative correction for a signal that jitters -- and the *direction* of the
error is not fixed either: measured at those two periods (issue #197), the null
control over-states the floor at `frac(period/step)` = 0.585 and under-states it
at 0.976, so which way a null-control correction errs is a property of the
period being corrected. See `sim/jitter-calibration/analysis/calibration.md`.

### The integrator's tolerance puts a second floor under this figure

The dump grid is not the only thing between a design's true period and the
figure this module reports. A transient analysis carries no device noise, so
a noiseless ring oscillator at a constant control voltage has a period that
is exactly constant -- but its edges are placed by ngspice's timestep
controller, and at ngspice's defaults (`reltol` 1e-3, TMAX = `tran_step`)
that controller's local-truncation error lands on each edge as an
independent-looking timing error. A pulse source cannot show this (its edges
sit on the source's own breakpoints), which is why `sim/jitter-floor` did not
see it.

**Measured, not argued** (issue #202): `sim/integrator-floor` runs
`design/vco`'s ring open-loop at `sim/pll-lock-mc`'s own operating point
(tt/125 C/1.80 V, ~250 MHz, a ~74 ps 10-90 % `CLK` edge) through this exact
path:

| Settings | Reported period jitter |
|---|---|
| ngspice defaults, 200 ps grid (what `sim/pll-lock-mc`'s first record ran) | 1.543 % |
| `.options reltol=1e-4`, 200 ps grid | 0.658 % |
| `.options reltol=1e-4`, 20 ps grid, TMAX held at 200 ps | 0.005 % |

The first row is larger than row 9's whole 1.0 % budget for a DUT whose true
jitter is zero, and it also misplaces the ring's frequency (243.8 MHz against
251.1 MHz at the tighter tolerance). The second row's residual is the
dump-grid floor above; the third row removes both.

Two manifest knobs exist for this, both optional and both absent by default
(so every manifest written before them injects byte-for-byte the block it
always did):

- **`measure.options`** -- an object of ngspice option names to numeric
  values, injected as one `.options` card ahead of the analysis (e.g.
  `{"reltol": "1e-4"}`). `seed` is refused: the Monte Carlo runner owns it.
- **`measure.tran_max_step`** -- ngspice's TMAX, the `tran` card's fourth
  positional argument. Unset, ngspice caps its internal step at `tran_step`,
  so the dump grid and the step cap are one knob; set, they are decoupled,
  and a manifest can dump on a 20 ps grid while integrating under the 200 ps
  cap it always had. Measured on the open-loop ring: 109,986 internal steps
  at `tran 20p 6u 0 200p` against 109,989 at `tran 200p 6u` -- the finer
  grid costs no integration, only a larger (uncommitted) dump.

A period-jitter figure produced without them on a free-running oscillator
should be read against the first row of that table before it is read as a
property of the design.

## Loop bandwidth / phase margin are deliberately NOT measured here

Issue #52 allows scoping that decision in the implementation. Loop bandwidth
and phase margin are open-loop quantities: extracting them from a *closed*-
loop transient requires either breaking the loop (an AC analysis on a
linearized model, i.e. a different testbench topology, not a different
measurement of this one) or a step-response fit whose accuracy is dominated
by the fit's own assumptions. `2AMLogic/gf180-pll`'s harness draws the same
line -- its transient reduction covers frequency/lock/jitter-shaped
quantities, and the loop-dynamics rows are argued from a separate analysis.
Both are therefore left to a dedicated open-loop/AC testbench, not bolted
onto this transient reducer where they would produce a number nobody could
defend.

**That testbench now exists**: `sim/harness/acmeasure.py` is its reducer and
`sim/loop-ac/` is the campaign. The split above is unchanged -- this module
still measures nothing open-loop -- but the deferral is no longer open.
"""

from __future__ import annotations

from bisect import bisect_left
from dataclasses import dataclass, replace
from statistics import fmean, median

# The spec/stimulus and waveform halves of this layer live in two sibling
# modules (issue #640). Everything they define publicly is re-exported here by
# name, so `from harness.measure import X` keeps working for every existing
# caller; `_fmt_sweep_v` is re-exported too because `report.py` renders sweep
# labels through it, and the `_fmt_*` helpers because the reduction below uses
# them.
from .measure_spec import (
    COMPLETION_MARKER,
    JitterSpec,
    LevelsSpec,
    LockSpec,
    MeasureError,
    MeasureSpec,
    QuadSpec,
    RippleSpec,
    SweepPoint,
    TransitionSpec,
    _fmt_hz,
    _fmt_s,
    _fmt_sweep_v,
    _fmt_v,
    build_control_block,
    format_hz,
    format_s,
    format_v,
    parse_spice_literal,
    parse_spice_time,
    waveform_names,
)
from .measure_waveform import (
    duty_cycle,
    edge_times,
    lock_time,
    mean_frequency,
    output_levels,
    parse_linearized_wrdata,
    parse_wrdata,
    parse_wrdata_columns,
    period_jitter,
    ripple_pp,
    transition_times,
)

@dataclass(frozen=True)
class RippleResult:
    """`ripple_pp` over one node's settled window, plus the context a reader
    needs to know whether it is *ripple-in-lock* evidence at all."""

    node: str
    t_from_s: float
    t_to_s: float
    v_min: float | None
    v_max: float | None
    pp: float | None
    # True: the loop met the lock criterion at or before `t_from_s`, so the
    # whole window is in lock. False: it did not (never locked, or locked
    # inside the window). None: the manifest has no lock criterion.
    in_lock: bool | None

    def describe(self) -> str:
        if self.pp is None:
            return f"v({self.node}) ripple -: no samples in window"
        return (
            f"v({self.node}) ripple {_fmt_v(self.pp)} pp "
            f"[{self.v_min:.5g} .. {self.v_max:.5g} V]"
        )


@dataclass(frozen=True)
class Measurement:
    """One measured operating point of one PVT point."""

    label: str | None
    oscillating: bool
    freq_hz: float | None
    duty_cycle: float | None
    locked: bool | None
    lock_time_s: float | None
    final_freq_hz: float | None
    note: str
    passed: bool
    # Row 9 (period jitter), as a fraction of the output period -- `None` when
    # the manifest declares no `jitter` block, when the point never reached a
    # post-lock window, or when that window held fewer cycles than the
    # manifest requires. `jitter_cycles` is the population size the number was
    # computed over (or would have been, when it is too small), so a record
    # can say how much data is behind the figure it prints.
    period_jitter_frac: float | None = None
    jitter_cycles: int | None = None
    # One `RippleResult` per `measure.ripple` node; empty when the manifest
    # asks for no ripple reduction.
    ripple: tuple = ()
    # Issue #186's transition-time figure -- `None`/`0` when the manifest
    # declares no `transition` block, or when no edge of that direction
    # completed a monotonic crossing of both levels. The mean is over
    # `n_rise_edges`/`n_fall_edges` individual edge durations, reported
    # separately because a single-ended current-starved ring's rise and fall
    # need not be symmetric (design/vco/DESIGN.md's own 2:1 PMOS:NMOS sizing
    # note).
    rise_time_s: float | None = None
    fall_time_s: float | None = None
    n_rise_edges: int = 0
    n_fall_edges: int = 0
    # Issue #232's settled output levels -- `None` when the manifest declares
    # no `levels` block or the node never swung through the threshold.
    v_oh: float | None = None
    v_ol: float | None = None
    # Issue #422: the `measure.quadrature` result, or None when not declared.
    quad: "QuadResult | None" = None

    def summary(self) -> str:
        """One-line human-readable form, used in the record's result table."""
        return self.note


def _measure_jitter(rising, spec: MeasureSpec, t_from: float | None) -> tuple:
    """Row 9's quantity for one trace: `(frac, n_cycles, note_clause)`.

    `t_from` is the population's start instant -- `t_lock` for a manifest with
    a `lock` block, `settle_from` for one without. All three results are
    `None` when the manifest declares no `jitter` block, so a campaign that
    does not ask for jitter is byte-for-byte unaffected.
    """
    if spec.jitter is None:
        return None, None, None
    js = spec.jitter
    frac, n_cycles = period_jitter(rising, t_from=t_from)
    start = "the start of the trace" if t_from is None else _fmt_s(t_from)
    if frac is None and n_cycles >= 2:
        # `period_jitter` declined for its *other* reason: the population's
        # mean period is non-positive (only a non-monotonic edge list can do
        # that). There is plenty of data here, so calling this a population
        # shortfall would name the wrong cause.
        return None, n_cycles, (
            f"period jitter **not measured**: the {n_cycles}-cycle population "
            f"from {start} has a non-positive mean period -- a non-monotonic "
            f"edge list, not a population this manifest can form a fraction of"
        )
    if frac is None or n_cycles < js.min_cycles:
        return None, n_cycles, (
            f"period jitter **not measured**: the population from {start} holds "
            f"{n_cycles} cycle(s), fewer than the {js.min_cycles} this manifest "
            f"requires"
        )
    clause = f"period jitter {frac * 100:.3f}% RMS over {n_cycles} cycles"
    if js.max_frac is not None and frac > js.max_frac:
        clause += (
            f" -- **misses** this manifest's stated bound of "
            f"{js.max_frac * 100:g}% of the output period"
        )
    return frac, n_cycles, clause


def _measure_transition(
    times, values, spec: MeasureSpec, supply_v: float, t_from: float | None
) -> tuple:
    """Issue #186's transition-time figure for one trace:
    `(rise_mean, fall_mean, n_rise, n_fall, note_clause)`.

    `t_from` is the same population start instant `_measure_jitter` uses --
    `t_lock` for a manifest with a `lock` block, `settle_from` for one
    without -- so a transition figure is never drawn from the pre-lock
    acquisition transient either. All five results are `None`/`0`/`None`
    when the manifest declares no `transition` block, so a campaign that
    does not ask for it is byte-for-byte unaffected.
    """
    if spec.transition is None:
        return None, None, 0, 0, None
    ts = spec.transition
    rises, falls = transition_times(
        times, values, 0.0, supply_v,
        frac_lo=ts.frac_lo, frac_hi=ts.frac_hi, t_from=t_from,
    )
    rise_mean = fmean(rises) if rises else None
    fall_mean = fmean(falls) if falls else None
    tag = f"{ts.frac_lo * 100:g}-{ts.frac_hi * 100:g}%"
    if rise_mean is None and fall_mean is None:
        start = "the start of the trace" if t_from is None else _fmt_s(t_from)
        return None, None, 0, 0, (
            f"{tag} transition time **not measured**: no rising or falling "
            f"edge from {start} completed a monotonic crossing of both levels"
        )
    parts = []
    if rise_mean is not None:
        parts.append(f"rise {_fmt_s(rise_mean)} (n={len(rises)})")
    if fall_mean is not None:
        parts.append(f"fall {_fmt_s(fall_mean)} (n={len(falls)})")
    clause = f"{tag} transition time: " + ", ".join(parts)
    return rise_mean, fall_mean, len(rises), len(falls), clause


def _measure_levels(
    times, values, spec: MeasureSpec, supply_v: float, t_from: float | None
) -> tuple:
    """Issue #232's output-level figure for one trace:
    `(v_oh, v_ol, note_clause)`. `(None, None, None)` when the manifest
    declares no `levels` block, so a campaign that does not ask for it is
    byte-for-byte unaffected. The "meets"/"misses" wording compares against
    the point's own supply and is a report, not a verdict."""
    if spec.levels is None:
        return None, None, None
    ls = spec.levels
    v_oh, v_ol, v_max, v_min = output_levels(
        times, values, spec.threshold_frac * supply_v, t_from
    )
    if v_oh is None or v_ol is None:
        return v_oh, v_ol, (
            "output levels **not measured**: the node never crossed the "
            "threshold in both directions after the population start"
        )
    oh_ok = v_oh >= ls.voh_min_frac * supply_v
    ol_ok = v_ol <= ls.vol_max_frac * supply_v
    clause = (
        f"V_OH {_fmt_v(v_oh)} ({'meets' if oh_ok else 'MISSES'} "
        f">={ls.voh_min_frac:g}*VDD = {_fmt_v(ls.voh_min_frac * supply_v)}), "
        f"V_OL {_fmt_v(v_ol)} ({'meets' if ol_ok else 'MISSES'} "
        f"<={ls.vol_max_frac:g}*VDD = {_fmt_v(ls.vol_max_frac * supply_v)}); "
        f"extremes {_fmt_v(v_min)} .. {_fmt_v(v_max)}"
    )
    return v_oh, v_ol, clause


def _require_coverage(times, spec: MeasureSpec) -> None:
    """Refuse a dump that does not cover the requested measurement span.

    Every edge count and end-of-run condition below assumes the samples reach
    `tran_stop`, so a dump cut short could hide a clock that stopped. One
    `tran_step` of slack covers the dump grid, and one part per million of
    `tran_stop` covers the printed timestamp precision. Harness-generated
    files also pass `parse_linearized_wrdata` before this trace reducer.
    """
    if not times:
        raise MeasureError("incomplete evidence: the waveform dump has no samples")
    stop = spec.tran_stop_s
    slack = parse_spice_time(spec.tran_step) + 1e-6 * stop
    if times[0] > spec.settle_from_s + slack or times[-1] < stop - slack:
        raise MeasureError(
            f"incomplete evidence: the waveform dump spans {_fmt_s(times[0])} to "
            f"{_fmt_s(times[-1])}, but this manifest measures from "
            f"{_fmt_s(spec.settle_from_s)} to tran_stop {_fmt_s(stop)}"
        )


def measure_trace(
    times,
    values,
    spec: MeasureSpec,
    supply_v: float,
    label: str | None = None,
    extra: dict | None = None,
) -> Measurement:
    """Reduce one transient trace to a `Measurement`.

    `supply_v` is this PVT point's own supply, so the comparison threshold
    tracks the swept supply instead of being pinned to the nominal rail --
    at the 1.62 V corner a rail-to-rail clock is measured at 0.81 V, not at
    0.90 V.

    `extra` maps each additional dumped node name to its values (sampled on
    the same `times`) for quadrature and ripple measurements. Ripple is
    reported alongside the clock measurement, labelled with whether its
    window was in lock, and gating on it is a decision for whichever
    decision record eventually cites it.

    Raises `MeasureError` for a dump that does not span `settle_from` through
    `tran_stop`: a short trace is incomplete evidence and is never graded.
    """
    _require_coverage(times, spec)
    m = _measure_clock(times, values, spec, supply_v, label)
    if spec.quadrature is not None:
        extra = extra or {}
        qv = extra.get(spec.quadrature.quad)
        if qv is None:
            raise MeasureError(f"quadrature node v({spec.quadrature.quad}) was not in the dump")
        rv = values if spec.quadrature.ref == spec.node else extra.get(spec.quadrature.ref)
        if rv is None:
            raise MeasureError(f"quadrature node v({spec.quadrature.ref}) was not in the dump")
        qr = measure_quadrature(times, rv, qv, spec, supply_v, t_from=m.lock_time_s)
        if qr.offset_mean_deg is not None:
            duty_i = f"{qr.duty_ref:.1%}" if qr.duty_ref is not None else "-"
            duty_q = f"{qr.duty_quad:.1%}" if qr.duty_quad is not None else "-"
            qnote = (
                f"CLK90 offset {qr.offset_mean_deg:.1f} deg "
                f"[{qr.offset_min_deg:.1f}..{qr.offset_max_deg:.1f}], duty "
                f"{duty_i}/{duty_q}, grade {qr.grade}"
            )
        else:
            qnote = f"quadrature {qr.grade}: {'; '.join(qr.reasons)}"
        if spec.require_lock and qr.reasons and qr.offset_mean_deg is not None:
            qnote += ": " + "; ".join(qr.reasons)
        if spec.require_lock and not m.locked:
            qnote = f"unlocked diagnostic: {qnote}"
        m = replace(m, quad=qr, note=f"{m.note}. {qnote}",
                    passed=m.passed and (not spec.require_lock or qr.grade == "PASS"))
    if spec.ripple is None:
        return m

    extra = extra or {}
    t_to = spec.tran_stop_s
    t_from = t_to - spec.ripple.window_s
    if spec.lock is None:
        in_lock = None
    else:
        in_lock = bool(m.locked and m.lock_time_s is not None and m.lock_time_s <= t_from)
    results = []
    for node in spec.ripple.nodes:
        series = values if node == spec.node else extra.get(node)
        if series is None:
            raise MeasureError(f"ripple node v({node}) was not in the waveform dump")
        stat = ripple_pp(times, series, t_from, t_to)
        lo, hi, pp = stat if stat is not None else (None, None, None)
        results.append(
            RippleResult(
                node=node, t_from_s=t_from, t_to_s=t_to,
                v_min=lo, v_max=hi, pp=pp, in_lock=in_lock,
            )
        )
    if in_lock is None:
        context = ""
    elif in_lock:
        context = " (in lock)"
    else:
        context = " (**NOT in lock** -- not ripple-in-lock evidence)"
    ripple_note = (
        f"ripple over [{_fmt_s(t_from)}, {_fmt_s(t_to)}]{context}: "
        + "; ".join(r.describe() for r in results)
    )
    return replace(m, ripple=tuple(results), note=f"{m.note}. {ripple_note}")


#: Longest silence, in median `ref` periods, a running `ref` clock may show
#: inside the quadrature window. A normal partial cycle at either end is under
#: one period; the margin covers cycle-to-cycle spread.
_MAX_REF_GAP_PERIODS = 1.5


@dataclass(frozen=True)
class QuadResult:
    """One point's `measure.quadrature` reduction (see `QuadSpec`)."""

    offset_mean_deg: float | None
    offset_min_deg: float | None
    offset_max_deg: float | None
    n_cycles: int
    duty_ref: float | None
    duty_quad: float | None
    freq_hz: float | None
    freq_in_band: bool | None
    grade: str  # "PASS" | "FAIL" | "UNGRADED"
    reasons: tuple
    #: Complete settled `ref` periods the grade had to pair (PR #882 review):
    #: `n_cycles` must equal this for a PASS, so a `quad` output that stops,
    #: or runs at twice the rate, cannot pass on the cycles that did pair.
    n_complete_cycles: int = 0


def measure_quadrature(times, ref_values, quad_values, spec: MeasureSpec, supply_v: float,
                       *, t_from: float | None = None) -> QuadResult:
    """Reduce two nodes to the quad-vs-ref rising-edge offset and duties.

    Measure from lock, or from `settle_from` without lock. Express the lag to
    the `quad` rising edge inside that individual `ref` period, in degrees of
    that period. Each paired lag must fit the declared window.
    Every complete settled `ref` period must hold exactly one
    `quad` rising edge -- in lock or not -- or the grade is FAIL: a `quad`
    output that stops, or one that runs at twice the rate, is not a
    quadrature output however well the cycles that happen to pair agree.

    `ref` itself must run through the whole window: it defines which cycles
    get counted, so a clock that stops takes its missing cycles with it. No
    gap -- window start to first edge, edge to edge, last edge to the end of
    the dump -- may exceed `_MAX_REF_GAP_PERIODS` median periods, or the grade
    is FAIL and `freq_hz` is the running (median-period) rate. With fewer than
    `max(2, min_edges)` `ref` edges there is no frequency at all (`freq_hz` is None),
    matching the clock measurement.
    """
    q = spec.quadrature
    threshold = spec.threshold_frac * supply_v
    hyst = spec.hysteresis_frac * supply_v
    r_rise, r_fall = edge_times(times, ref_values, threshold, hyst)
    q_rise, q_fall = edge_times(times, quad_values, threshold, hyst)
    settle = spec.settle_from_s if t_from is None else t_from
    usable_r = [t for t in r_rise if t >= settle]
    usable_q = [t for t in q_rise if t >= settle]
    f = None
    reasons = []
    if len(usable_r) >= max(2, spec.min_edges):
        f = mean_frequency(usable_r)
        period = median(b - a for a, b in zip(usable_r, usable_r[1:]))
        marks = [settle, *usable_r, times[-1]]
        gap, at = max((b - a, a) for a, b in zip(marks, marks[1:]))
        if gap > _MAX_REF_GAP_PERIODS * period:
            # A stall would drag the mean down and could move the point's
            # graded row to a neighbour; report the rate it ran at.
            f = 1.0 / period
            reasons.append(
                f"v({q.ref}) is not continuous over the measurement window: no rising "
                f"edge for {_fmt_s(gap)} after {_fmt_s(at)} (period {_fmt_s(period)})"
            )
    in_band = None
    if q.target_freq_hz is not None and f is not None:
        in_band = abs(f - q.target_freq_hz) <= q.freq_tolerance * q.target_freq_hz
    d_ref = duty_cycle(r_rise, r_fall, t_from=settle)
    d_q = duty_cycle(q_rise, q_fall, t_from=settle)
    complete = max(0, len(usable_r) - 1)
    if len(usable_r) < spec.min_edges or len(usable_q) < spec.min_edges:
        return QuadResult(
            None, None, None, 0, d_ref, d_q, f, in_band, "FAIL",
            (*reasons, f"need {spec.min_edges} rising edges on each output after {_fmt_s(settle)}: "
             f"v({q.ref}) has {len(usable_r)}, v({q.quad}) has {len(usable_q)}",),
            complete,
        )
    offsets = []
    for r, nxt in zip(usable_r, usable_r[1:]):
        i = bisect_left(usable_q, r)
        j = bisect_left(usable_q, nxt, lo=i)
        if j - i == 1:
            offsets.append((usable_q[i] - r) / (nxt - r) * 360.0)
    if len(offsets) != complete:
        reasons.append(
            "expected exactly one CLK90 rising edge per complete CLK cycle "
            f"({len(offsets)} of {complete} complete CLK cycles pair)"
        )
    if not offsets:
        return QuadResult(None, None, None, 0, d_ref, d_q, f, in_band, "FAIL",
                          tuple(reasons) or ("no CLK90 edge could be paired with a CLK cycle",),
                          complete)
    mean = fmean(offsets)
    low, high = min(offsets), max(offsets)
    if in_band is False:
        reasons.append(
            f"f_out {_fmt_hz(f)} outside +/-{q.freq_tolerance * 100:g}% of "
            f"{_fmt_hz(q.target_freq_hz)}: point not at its operating frequency"
        )
    if low < q.target_deg - q.window_deg or high > q.target_deg + q.window_deg:
        reasons.append(
            f"offset range [{low:.1f}..{high:.1f}] deg outside {q.target_deg:g} +/- {q.window_deg:g} deg"
        )
    for name, d in ((q.ref, d_ref), (q.quad, d_q)):
        if d is None or not (q.duty_min <= d <= q.duty_max):
            txt = "-" if d is None else f"{d * 100:.1f}%"
            reasons.append(
                f"v({name}) duty {txt} outside {q.duty_min * 100:g}-{q.duty_max * 100:g}%"
            )
    grade = "PASS" if not reasons else "FAIL"
    return QuadResult(
        mean, low, high, len(offsets), d_ref, d_q, f, in_band, grade,
        tuple(reasons), complete,
    )


def _measure_clock(
    times,
    values,
    spec: MeasureSpec,
    supply_v: float,
    label: str | None = None,
) -> Measurement:
    """The clock half of `measure_trace`: oscillation, frequency, duty and
    lock, from the measured node's threshold crossings."""
    threshold = spec.threshold_frac * supply_v
    hysteresis = spec.hysteresis_frac * supply_v
    rising, falling = edge_times(times, values, threshold, hysteresis)
    settle = spec.settle_from_s
    usable = [t for t in rising if t >= settle]

    if len(usable) < spec.min_edges:
        note = (
            f"no oscillation: {len(usable)} rising edge(s) at v({spec.node}) crossed "
            f"{threshold:.3g} V after {_fmt_s(settle)} (fewer than the "
            f"{spec.min_edges} this manifest requires)"
        )
        return Measurement(
            label=label,
            oscillating=False,
            freq_hz=None,
            duty_cycle=None,
            locked=False if spec.lock else None,
            lock_time_s=None,
            final_freq_hz=None,
            note=note,
            passed=not (spec.require_oscillation or spec.require_lock),
        )

    if spec.lock is None:
        # No `lock` block means no lock instant to start the population at, so
        # `settle_from` is the window start -- the same instant the frequency
        # and duty below are taken over. A manifest measuring row 9 itself
        # declares `lock` (the row is stated "in lock"); this branch is for a
        # free-running campaign that wants the cycle-to-cycle spread of an
        # oscillator recorded alongside its frequency.
        t_from = settle
    else:
        locked, t_lock = lock_time(usable, spec.lock)
        tail = usable[-(spec.lock.window_cycles + 1):]
        final_f = mean_frequency(tail)
        # A stopped CLK can leave only in-band completed windows in the trace.
        # Bound the pending window even if its closing edge never arrives.
        final_window_late = False
        # This is part of the measured lock status, so `require_lock` (pass
        # policy) has no say in it.
        if locked:
            w = spec.lock.window_cycles
            slowest_hz = spec.lock.target_hz * (1 - spec.lock.tolerance_frac)
            final_window_late = (spec.tran_stop_s - usable[-w]) * slowest_hz > w
        if not locked or final_window_late:
            note = (
                f"**no lock** within {_fmt_s(spec.tran_stop_s)}: the sliding-window "
                f"criterion was never satisfied. Final-window mean is "
                f"{_fmt_hz(final_f)} -- that is the frequency the loop happened to be "
                f"running at when the transient ended, NOT a locked output frequency"
            )
            if final_window_late:
                note = (f"**no lock** at {_fmt_s(spec.tran_stop_s)}: the final incomplete "
                        f"output window exceeded the allowed duration. Last complete "
                        f"window mean: {_fmt_hz(final_f)}")
            if spec.jitter is not None:
                # Row 9 is stated "in lock". A point that never locked has no
                # post-lock population, so it gets no jitter number at all --
                # the final-window cycles are not silently substituted for one.
                note += (
                    ". No period jitter is attributed to it either: row 9's "
                    "population is a post-lock one, and this point has none"
                )
            return Measurement(
                label=label,
                oscillating=True,
                freq_hz=None,
                duty_cycle=None,
                locked=False,
                lock_time_s=None,
                final_freq_hz=final_f,
                note=note,
                passed=not spec.require_lock,
            )

        # Row 9's population: the consecutive output cycles after `t_lock`, the
        # same instant the post-lock frequency and duty below are taken from.
        # `lock_time` ran on `usable` while the jitter filter below filters
        # `rising`, and the two agree: `t_lock` is an element of `usable`,
        # `usable` is `rising` with everything before `settle` dropped, and so
        # `t_lock >= settle` -- the extra pre-settle edges in `rising` are all
        # below `t_from` and drop out.
        t_from = t_lock

    f = mean_frequency(usable, t_from=t_from)
    d = duty_cycle(rising, falling, t_from=t_from)
    duty_txt = f"{d * 100:.1f}%" if d is not None else "-"
    note = f"f_out {_fmt_hz(f)}, duty {duty_txt}"
    if spec.lock is not None:
        note = f"locked at {_fmt_s(t_lock)}; post-lock {note}"
    jitter_frac, jitter_cycles, jitter_clause = _measure_jitter(
        rising, spec, t_from=t_from
    )
    if jitter_clause:
        note += f", {jitter_clause}"
    rise_t, fall_t, n_rise, n_fall, transition_clause = _measure_transition(
        times, values, spec, supply_v, t_from=t_from
    )
    if transition_clause:
        note += f", {transition_clause}"
    v_oh, v_ol, levels_clause = _measure_levels(
        times, values, spec, supply_v, t_from=t_from
    )
    if levels_clause:
        note += f", {levels_clause}"
    return Measurement(
        label=label,
        oscillating=True,
        freq_hz=f,
        duty_cycle=d,
        locked=None if spec.lock is None else True,
        lock_time_s=None if spec.lock is None else t_lock,
        final_freq_hz=f if spec.lock is None else final_f,
        note=note,
        passed=True,
        period_jitter_frac=jitter_frac,
        jitter_cycles=jitter_cycles,
        rise_time_s=rise_t,
        fall_time_s=fall_t,
        n_rise_edges=n_rise,
        n_fall_edges=n_fall,
        v_oh=v_oh,
        v_ol=v_ol,
    )


def _jitter_population_owed(m: Measurement) -> bool:
    """Should this measurement have produced a period-jitter number?

    Yes for a point that oscillated and (where a lock criterion applies) locked
    -- those are exactly the points row 9 is stated over. A dead point, or one
    that never locked, is already recorded as such by its own note and is not
    additionally failed for having no jitter figure.
    """
    return m.oscillating and m.locked is not False


def _fold_jitter_bound(measurements, spec: MeasureSpec):
    """The row-9 half of `aggregate`. Returns `(passed, reason)`, or `None`
    when this manifest states no gated jitter bound and the fold is a no-op.

    Two distinct failures, reported distinctly, because they mean different
    things to a reader of the record: a point that *missed* a stated bound is
    a design result, while a point that produced *no* jitter number at all is
    a campaign that cannot speak to the row -- and neither may be folded into
    a PASS against a bound the manifest asked to be gated on.
    """
    js = spec.jitter
    if js is None or js.max_frac is None or not js.gate_on_bound:
        return None

    misses, unmeasured = [], []
    for m in measurements:
        if not _jitter_population_owed(m):
            continue
        if m.period_jitter_frac is None:
            unmeasured.append(m)
        elif m.period_jitter_frac > js.max_frac:
            misses.append(m)

    def _tag(m: Measurement) -> str:
        return f"{m.label}: " if m.label else ""

    if misses:
        detail = "; ".join(
            f"{_tag(m)}period jitter {m.period_jitter_frac * 100:.3f}% RMS over "
            f"{m.jitter_cycles} cycles"
            for m in misses[:3]
        )
        return False, (
            f"{len(misses)}/{len(measurements)} measurement(s) miss this "
            f"manifest's period-jitter bound of {js.max_frac * 100:g}% of the "
            f"output period ({detail})"
        )
    if unmeasured:
        detail = "; ".join(
            f"{_tag(m)}{m.jitter_cycles} cycle(s) in the population" for m in unmeasured[:3]
        )
        return False, (
            f"this manifest gates on a period-jitter bound of "
            f"{js.max_frac * 100:g}% of the output period, but "
            f"{len(unmeasured)}/{len(measurements)} measurement(s) produced no "
            f"jitter number -- either fewer than the {js.min_cycles} cycles it "
            f"requires, or a population with no usable mean period; each "
            f"point's own note says which ({detail})"
        )
    return None


def aggregate(measurements, spec: MeasureSpec) -> tuple:
    """Fold one PVT point's measurements into (passed, reason).

    Kept here rather than in `runner` so the pass/fail *policy* -- which is
    what a record's verdict column means -- is unit-testable without a
    simulator, alongside the arithmetic it judges.

    Three folds, in order: any individually-failed measurement dominates; then
    a manifest-stated period-jitter bound (`_fold_jitter_bound`, row 9); then
    the swept-campaign "how many points must oscillate" count.
    """
    if not measurements:
        return False, "no measurements were produced"

    failed = [m for m in measurements if not m.passed]
    if failed:
        detail = "; ".join(
            (f"{m.label}: {m.note}" if m.label else m.note) for m in failed[:3]
        )
        return False, detail

    jitter_verdict = _fold_jitter_bound(measurements, spec)
    if jitter_verdict is not None:
        return jitter_verdict

    oscillating = sum(1 for m in measurements if m.oscillating)
    if oscillating < spec.min_oscillating_points:
        return False, (
            f"only {oscillating}/{len(measurements)} swept points oscillated "
            f"(this manifest requires at least {spec.min_oscillating_points})"
        )

    if len(measurements) == 1 and measurements[0].label is None:
        return True, measurements[0].note
    return True, (
        f"{oscillating}/{len(measurements)} swept points oscillated; "
        + ", ".join(f"{m.label} {_fmt_hz(m.freq_hz)}" for m in measurements)
    )
