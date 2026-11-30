# `sim/pll-lock-mc`'s measured period jitter, restated against the measured floor

**Generated** by `sim/pll-lock-mc/analysis/jitter_floor.py` -- do not edit by hand. Re-derive with `--write`, verify with `--check`. Every figure below is read from a committed record (or from that record's own committed per-point netlist); nothing here simulates or measures.

## Inputs

- Measured: `sim/pll-lock-mc/records/20260925-224917-3a2dd6e.md` (record `20260925-224917-3a2dd6e`) -- 5 locked draw(s) carrying a period-jitter figure, dumped on a **20 ps** grid: read from the `tran` card of the trials' own committed per-point netlists beside the record (or from its harness-rendered `Analysis identity` line), never assumed.
- Floor: `sim/jitter-floor/records/` -- the 3 variant record(s) of the null control (an ideal pulse source of exactly constant period, true period jitter zero by construction) at that same 20 ps dump grid. The experiment holds 8 record(s) at 2 grid(s) in all -- 3 at 20 ps, 5 at 200 ps -- and only the family at the measured record's own grid is read here: the floor is a function of ratios to the step, so a floor at one grid says nothing about the floor at another.
- Integrator: `sim/integrator-floor/records/20260925-203420-d8b1ab7.md` (variant `G`) -- the integrator's own share of the floor, **0.005%**, measured on `design/vco`'s ring open-loop (true period jitter zero by construction) at this record's own settings and on the same 20 ps grid. Independent of the grid's share; the two are removed together, in quadrature.
- Calibration, read for period-and-grid coverage and, where both match, a residual bracket (see "Why this restatement declines..." below -- no single calibrated floor is ever picked as a correction): `sim/jitter-calibration/records/` -- 18 variant record(s) of a source with known, nonzero injected jitter (issue #185), spanning 2 distinct nominal period(s); 0 of them at this record's 20 ps grid.

## The floor family, as measured

| Variant | Record | Pulse period | Edge (TR=TF) | Edge / grid step | frac(period / step) | Floor reported | Population |
|---|---|---|---|---|---|---|---|
| A1s20 | `20261130-104046-08e2019` | 3.9952 ns | 2.0 ps | 0.10 | 0.760 | 0.216% | 12515 cycles |
| Bs20 | `20261130-104026-08e2019` | 3.9952 ns | 20.0 ps | 1.00 | 0.760 | 0.043% | 12515 cycles |
| Cs20 | `20261130-104037-08e2019` | 3.9952 ns | 100.0 ps | 5.00 | 0.760 | 0.000% | 12515 cycles |

Read this as the two dependences `sim/jitter-floor/testbench/tb.json` states: the floor collapses once the clock's transition spans two or more grid samples (the interpolation then happens across a bracketing pair that both sit on the ramp), and, for an edge the grid cannot resolve, it is set by how far the grid phase of successive edges walks -- the fractional part of period/step.

## The restatement

Quadrature removal, `sqrt(measured^2 - grid^2 - integrator^2)`, at each draw's own measured post-lock period, against the worst-case (fastest-edge) grid-floor variant measured at that period, with the integrator's share (above) removed in the same quadrature. Row 9's bound is 1.0 % of the output period; the `Budget` column is that bound in absolute time, for scale against the 20 ps grid.

| Trial | Verdict in record | f_out | Budget (1.0 %) | Measured | Grid floor (variant) | Integrator floor | Floor-removed | Floor-removed % | Still misses row 9 at this floor? |
|---|---|---|---|---|---|---|---|---|---|
| 1 | PASS | 250.3 MHz | 40.0 ps | 0.554% (22.1 ps) | 0.216% (8.6 ps, A1s20) | 0.005% (0.2 ps) | 20.4 ps | 0.510% | **no** -- inside the bound with and without the floor removed |
| 2 | PASS | 250.4 MHz | 39.9 ps | 0.669% (26.7 ps) | 0.216% (8.6 ps, A1s20) | 0.005% (0.2 ps) | 25.3 ps | 0.633% | **no** -- inside the bound with and without the floor removed |
| 3 | PASS | 250.4 MHz | 39.9 ps | 0.717% (28.6 ps) | 0.216% (8.6 ps, A1s20) | 0.005% (0.2 ps) | 27.3 ps | 0.684% | **no** -- inside the bound with and without the floor removed |
| 4 | PASS | 250.3 MHz | 40.0 ps | 0.633% (25.3 ps) | 0.216% (8.6 ps, A1s20) | 0.005% (0.2 ps) | 23.8 ps | 0.595% | **no** -- inside the bound with and without the floor removed |
| 5 | PASS | 250.3 MHz | 40.0 ps | 0.600% (24.0 ps) | 0.216% (8.6 ps, A1s20) | 0.005% (0.2 ps) | 22.4 ps | 0.560% | **no** -- inside the bound with and without the floor removed |

## The regime the null control does not reproduce

The null control's period is exactly constant, so its edges walk through grid phase deterministically. A signal with real jitter comparable to the grid step does not: its edges land at grid phases spread by that jitter, which is a wider distribution and therefore a different floor. Neither figure below is measured here (`sim/jitter-calibration`, issue #185, is the control that measures the second -- see its `analysis/calibration.md`, which finds that *which way* the null control's floor differs from the floor a jittering signal carries is itself a property of the period being corrected); both are arithmetic on this 20 ps grid, printed with their formulas:

- `step * sqrt(f*(1-f))`, maximized at `f = 0.5`, i.e. `step/2` = **10.0 ps** -- the worst case over grid phases for a perfectly periodic clock, which is the largest floor any unresolved edge with adjacent-interval quantization can carry.
- `sqrt(2)*step/sqrt(12)` = `0.41*step` = **8.2 ps** -- edges at independent, uniformly-spread grid phases, the case a really-jittering signal approaches.

Applying the larger of the two (10.0 ps, with the integrator's share in quadrature) to each draw, as a test of whether the conclusion above survives the most pessimistic floor arithmetic allows:

- Trial 1: measured 22.1 ps RMS. Even if the whole 10.0 ps applied, 19.7 ps (0.494% of its period) would remain -- inside row 9's bound.
- Trial 2: measured 26.7 ps RMS. Even if the whole 10.0 ps applied, 24.8 ps (0.620% of its period) would remain -- inside row 9's bound.
- Trial 3: measured 28.6 ps RMS. Even if the whole 10.0 ps applied, 26.8 ps (0.672% of its period) would remain -- inside row 9's bound.
- Trial 4: measured 25.3 ps RMS. Even if the whole 10.0 ps applied, 23.2 ps (0.581% of its period) would remain -- inside row 9's bound.
- Trial 5: measured 24.0 ps RMS. Even if the whole 10.0 ps applied, 21.8 ps (0.545% of its period) would remain -- inside row 9's bound.

## Why this restatement declines to apply the calibration-informed floor

`sim/jitter-calibration` (issue #185) measures the regime above directly, with a known, nonzero injected jitter, instead of arguing it from grid arithmetic. Its `analysis/calibration.md` finds that the two floors are different quantities -- not one a conservative bound on the other -- and that the null-control floor's error **changes sign** with `frac(period/step)`: where the walk-phase figure `step*sqrt(f*(1-f))` is the larger of the two grid bounds above, the null control *over*-states the floor a strongly jittering signal carries and a correction using it over-corrects; where it is the smaller one, the error runs the other way.

That campaign's 18 committed variant record(s) span 2 distinct nominal period(s) at 200 ps -- so the sign's period dependence is measured there rather than argued from the formula (issue #197). 0 of them ran at this record's own 20 ps grid. Checked against each locked draw's own measured period and grid:

| Trial | f_out | Period | frac(period / step) | Calibration variant at this period and grid? |
|---|---|---|---|---|
| 1 | 250.3 MHz | 3.9952 ns | 0.760 | **no** -- K05a, K05b, K05c, K10a, K10b, K10c, K20a, K20b, K20c ran at this period, but on the 200 ps grid |
| 2 | 250.4 MHz | 3.9936 ns | 0.681 | **no** -- K05a, K05b, K05c, K10a, K10b, K10c, K20a, K20b, K20c ran at this period, but on the 200 ps grid |
| 3 | 250.4 MHz | 3.9936 ns | 0.681 | **no** -- K05a, K05b, K05c, K10a, K10b, K10c, K20a, K20b, K20c ran at this period, but on the 200 ps grid |
| 4 | 250.3 MHz | 3.9952 ns | 0.760 | **no** -- K05a, K05b, K05c, K10a, K10b, K10c, K20a, K20b, K20c ran at this period, but on the 200 ps grid |
| 5 | 250.3 MHz | 3.9952 ns | 0.760 | **no** -- K05a, K05b, K05c, K10a, K10b, K10c, K20a, K20b, K20c ran at this period, but on the 200 ps grid |

No calibration variant has run at this record's grid. Every one of that campaign's records ran on the 200 ps grid -- a 10x coarser one -- and the floor a jittering signal carries does not transfer across grids by assumption any more than it transfers across periods, so nothing calibration-informed is applied to any draw below, in either direction.

**Decision (issue #205): still decline to pick a single calibrated floor for any draw, but apply a bracket over a period-and-grid-matched family's whole measured range where the cross-period ground has been retired.** Picking one calibrated floor by interpolating the family at a draw's own measured magnitude stays circular whether or not the period matches: a draw's measured figure already contains the floor being looked up, so using it to select which family row applies assumes what the correction is trying to bound. That ground rules out a single corrected number for every draw here and is not weakened by any calibration run -- no trial below gets one. A **bracket** does not make that move: it reads the residual at *every* fully-unresolved variant the family ran at a draw's own period and grid, rather than selecting one row by the draw's own magnitude.

## What this does and does not settle

- **All 5 locked draws are inside ratified row 9's 1.0 % bound with the measured floor removed in quadrature, as they were without it** -- the floor this null control measures at each draw's own period, with the fastest edge (largest floor) the family ran, and the integrator's share beside it. The record states no miss to attribute: the question the restatement answers for it is how much of each figure is measurement, and the floor accounts for 0.216% of each draw's period -- the rest is the circuit's. At the *other* end of the family, Cs20's 100.0 ps edge, the measured floor is 0.000% and the figures stand unchanged.
- **0 of 5 miss it even under the most pessimistic floor arithmetic allows at this grid** (10.0 ps per period of grid error, combined in quadrature with each draw's own integrator share).
- **It does not ratify, relax or restate row 9**, and it does not turn the recorded result into a pass or a failure verdict of its own. `sim/pll-lock-mc/records/20260925-224917-3a2dd6e.md` stands exactly as written, per `sim/README.md`'s append-only rule; this document is a derived reading of it, not a correction to it.
- **It does not establish which floor variant the real DUT sits at.** `sim/vco-clk-transition` (issue #186) measures `design/vco`'s `CLK` transition time, and its `analysis/bracket.md` reads it against the 200 ps family; the same reading against this grid's family is not taken here, so the applicable floor is bounded by this family rather than read off it. The first bullet is stated over both ends of the family so it does not depend on that answer; for a draw that missed, that measurement read together with a period-and-grid-matched `sim/jitter-calibration` variant (issue #197) is what would close it.

