# sim/ — evidence record format

This directory holds simulation testbenches and their results. Results are
**append-only evidence**: once a record is written, it is never edited or
deleted. A re-run — even one that corrects a mistake — mints a new record
with a new ID; a correction references the record it supersedes rather than
overwriting it in place.

This convention exists because `CLAUDE.md` commits this repo to two rules
that need a concrete schema to be enforceable:

- **Verification is the product.** No claim without a testbench.
- **`sim/` is append-only evidence.** Re-runs get new records; records are
  never edited or deleted.

## Provenance of this convention

Adapted from `2AMLogic/gf180-pll`'s `sim/README.md`
(source commit `d6115c79f9d41140341c4666256b659151a824db`), which itself
adapts the convention `2AMLogic/gf180-bandgap` ratified. Per this repo's
`CLAUDE.md` harness-bootstrap rule (copy the sister-repo pattern rather than
reinventing).

**Historical: scoped down for issue #2.** At bootstrap, gf180-pll's version
documented an entire mature PLL verification campaign table (lock-time,
jitter, divider-ratio, ...) that had no counterpart here yet. This file kept
the schema and the append-only/retention/no-fabricated-evidence rules
gf180-pll ratified, and dropped the campaign-specific sections (closed-loop
assembly paths, the PFD internal-timestep bound, etc.) that did not apply
before there was a PLL schematic. PLL campaigns have since been added; the
table below lists them, and each campaign's own `testbench/tb.json` manifest
carries its method.

## Directory / naming convention

Each testbench topic gets its own experiment directory:

```
sim/
  <experiment-slug>/                 # e.g. pdk-smoke
    testbench/                       # tb.json manifest + xschem schematic(s)
    netlist-snapshots/
      <record-id>.spice              # frozen DUT netlist used for this record
    corners/
      <record-id>/
        <corner-id>.spice            # patched per-point netlist
        <corner-id>.log              # raw ngspice output per PVT point
    records/
      <record-id>.md                 # append-only summary record
    analysis/                        # optional, mutable -- see below
```

- **`analysis/`** is optional and, like `testbench/`, **mutable**: stdlib-only
  scripts that *read a committed record and restate what it already says*, for
  a derived quantity the record's own generated tables cannot express. It is
  not an evidence directory — nothing under it simulates, measures, or
  introduces a number that is not already in the record it was handed, and a
  record stays readable without it. The case that introduced it
  (`sim/vco-supply-pushing`, issue #165) is a quantity that is **cross-point**:
  supply pushing lives across the three PVT rows sharing a (corner,
  temperature, `VCTRL`) triple, and `sim/harness/report.py` renders one row per
  point. A script there must offer a `--check` mode that re-derives its output
  and fails on any drift, so a reader can re-verify the derivation against the
  record long after the run. The second user (`sim/pll-lock-mc/analysis/`,
  issue #179) is a different shape of the same rule: it restates a Monte Carlo
  record's per-trial table as the sample-set document `klt yield` consumes, so
  that campaign's yield estimate, confidence interval, Cpk and sample-size
  verdict become machine-readable — quantities a per-trial table cannot
  express, derived entirely from figures that table already carries. The third
  (`sim/pll-lock-mc/analysis/jitter_floor.py`, issue #178) is the first to read
  **two** campaigns' records: it restates this campaign's measured period jitter
  against the measurement floor `sim/jitter-floor`'s records report, which is a
  quantity neither campaign's own table can express because it is a relation
  between them. The fourth (`sim/jitter-calibration/analysis/calibration.py`,
  issue #185) pushes the "read from the record's own netlist" allowance to its
  limit, and states why that is still inside the rule: the quantity it needs is
  the jitter its campaign *injected*, and that quantity is not a number written
  in prose anywhere — it is the committed per-point netlist's own PWL edge
  schedule, from which the script re-derives it with the same estimator
  `measure.period_jitter` applies to the reduced edges. Reading it there is what
  makes the injected figure checkable evidence rather than a claim about a
  generator script. The fifth (`sim/vco-clk-transition/analysis/bracket_floor.py`,
  issue #186) reads **two** campaigns' records again, the same shape as the
  third: it locates this design's own measured transition-time figure among
  `sim/jitter-floor`'s own edge/grid-step ratios and states the bracket that
  follows from the fact that the family's A3/B/C variants are a *measured*,
  monotonically decreasing function of that ratio at one shared period —
  turning a family spanning the whole floor range (0.000–2.371 %) into the
  specific two-variant bracket this design's real `CLK` actually falls in. The
  rule is otherwise unchanged — it simulates nothing, and every figure it
  prints is read from a committed record (or from that record's own committed
  per-point netlist, for the numbers that define a floor variant, an injected
  schedule, or a measured transition time), with the same mandatory `--check`
  mode. The sixth
  (`sim/pll-lock-mc/analysis/negative_control_reachability.py`, issue #182) is
  the first whose subject is a **tool** rather than a record: it derives, from
  two fields of the committed `klt yield` report, whether that tool could ever
  report this campaign's negative control `detected`, and commits eleven
  executed `klt yield` probes over deliberately **synthetic** populations so the
  detection rule is checkable rather than quoted. Those probes are labelled in
  their own provenance blocks as evidence about `klt yield` and not about the
  PLL, they introduce no figure about the DUT, and the document's verdict is
  derived from the committed report alone — so the rule holds: nothing under
  `analysis/` simulates, and nothing there states a measured number the
  evidence trail does not already carry. It also derives the *forward*
  question — what population would make the control reportable, and what it
  costs — which is arithmetic over populations nobody has run, and is therefore
  the one place an `analysis/` script states a figure no record carries. The
  rule it keeps instead is that the arithmetic must reproduce the tool's own
  answers on every population that **was** run: interval bounds,
  `negative_control.verdict`, `required_n` and `sample_size.verdict` are
  re-derived for all eleven committed probes before a word of the document
  renders, and a single disagreement is a hard failure.

- **`<experiment-slug>`** — short, descriptive, kebab-case name for what is
  being verified. One directory per distinct claim, not per run.

  | Slug | Claim under test | Issue |
  |---|---|---|
  | `pdk-smoke` | does xschem+ngspice+sky130 run this DUT to completion across a real process/temperature/supply sweep — the harness's own plumbing self-test, not a PLL design claim | #2 |
  | `pdk-smoke` (`--mc`) | does the sky130 `MC_MM_SWITCH`/`MC_PR_SWITCH` statistical-sampling mechanism run this DUT to completion, seed by seed — the Monte Carlo harness's own plumbing self-test, not a PLL statistical-spec claim | #20 |
  | `pll` | does the four-block closed-loop PLL netlist (`design/top/top.sch` — VCO + PFD/charge pump + loop filter + divider) netlist and simulate to completion across a real process/temperature/supply sweep — the first PLL-specific campaign, still a plumbing claim (its manifest cites no `spec/target-spec.md` row, and the transient window is far short of the loop's cold-start lock time), not a lock-time, frequency, or jitter claim. **Run and recorded**: `sim/pll/records/20260819-123508-fe0e6df.md` — **FAIL**, 17/27 points under `c6d73a3` (6 per-point 300 s timeouts and 4 ngspice `^` overflows in a loop-filter resistor's body-diode model: `xr1` in two of the per-point logs, `xr3` in the other two). **Re-qualified under open_pdks `f6eeac7` (#297)**: `sim/pll/records/20261201-113841-7477182.md` — **FAIL**, 43/45 points on the batch fleet (job `klt-sim-a95853b46a15`, 45 decks in one job; supersedes `20260819-123508-fe0e6df`, minted under `c6d73a3`), recorded as the miss it is: `tt`/−40 °C/1.80 V and `fs`/27 °C/1.98 V print `Error: <value>, 2 out of range for ^` in `b.xxxtop.xxlf.xr3.brbody` (the loop filter's R3 body diode) and fail the plumbing criterion on the `Error:` line — the same failure class as the predecessor's four overflow FAILs — while no point timed out (longest deck 38.6 s against the 300 s budget). **The pass count is not a like-for-like movement**: the record runs the manifest's declared 45-point grid (five corners, #86) where the predecessor ran 27 (three corners, pre-`sf`/`fs`), on a DUT that has since gained the re-sized loop filter (#95), the reworked `divider_intN` and the buffered `CLK` stage (DR-008, `1abc764e`), with ngspice 47 on the Linux x86_64 fleet against ngspice 46 run locally — so the predecessor's 10 FAILs all PASS, one predecessor PASS (`tt`/−40 °C/1.80 V) now FAILs, and one of the 18 new `sf`/`fs` points FAILs (`ff`, `ss` and `sf` are 9/9). The manifest cites no spec row and states no tolerance, so there is no ratified bound to miss: the campaign stays the plumbing FAIL it was, and the two overflow points are the predecessor's own failure class at different points — all four of the predecessor's overflow points PASS in this record, and two others appear. The predecessor attributed that class to the `Icp`/loop-filter/`Kvco` coordination gap `design/top/DESIGN.md` describes; this record neither re-derives nor needs that attribution, since nothing in it is new to the re-pin, and the netlist-patch-run-record loop is exercised at all 45 points either way. The manifest's `claim`/`methodology_note` text, spliced verbatim into the record, still names the predecessor as "the current record" with its 17/27 figures: it was run as committed (the declared coverage is the manifest's), and the record's own Result table and `Supersedes` line are authoritative. **Resolved by #782**: a paired single-corner A/B on those two exact stored decks (sha256-verified against the record's artifact manifest, run locally under `f6eeac7` with ngspice-47) reproduced both `Error:` lines and values byte-identically (`-5.97159e+155` and `1.22243e+162`) without initial-condition cards, and with line-buffered stdout the line precedes all transient output: it is the t=0 operating-point solve diverging through loop-filter R3's behavioural body, not the transient — the same artefact #633 measured for `pll-lock-25mhz` — so a `VCTRL` of ~1e155 V is not a bias extreme the circuit reaches, and the `Icp`/loop-filter/`Kvco` attribution is refuted for those two points (the predecessor's four `c6d73a3` overflow points were not re-probed). The testbench schematic now carries `DR-005`'s four `.ic` discharged-cold-start cards beside its own `.tran` card (in `tb_pll.sch`, not a `measure.ic` block: this is a plumbing manifest with no `measure` block, so its schematic owns the analysis and the harness injects nothing), and the grid is **re-minted** as `sim/pll/records/20261207-185536-2577c2e.md` (batch job `klt-sim-72c647392d7d`; supersedes `20261201-113841-7477182`): **PASS, 45/45 points**, zero `Error:` lines, no point timed out — the campaign's first grid with no solver-abort row, and the plumbing FAIL becomes a plumbing PASS. The circuit reading is unchanged and is not this campaign's claim: `CLK` is flat for the whole 200 ns window at every point (no 0.9 V crossing anywhere), now from the physical discharged start (near 0 V) instead of a solver-chosen operating point (the VDD rail at the two probed corners); the window stays far short of a lock transient (#98). Two measured costs, recorded and not explained: dynamic gmin stepping still occurs at 28 of the 45 points (a `Note:`, not an `Error:`, and not judged), and each deck now takes 76–160 s on the fleet (median 153 s, about 6560 s of engine time for the grid) against ≤ 38.6 s before — inside the 300 s per-point budget. The same 45 decks (byte-identical digests) ran 45/45 on three separate fleet jobs while the record was being minted: two earlier submits completed on the fleet but were lost to the client side (a tool timeout, then the schema-4 `outdir` ingest fix in `sim/harness/cp_klt.py` that this change also lands) | #23, #297, #782 |
  | `pll-lock` | does the closed-loop PLL, driven cold-start from `design/top/top.sch`'s own power-on reset, lock its output to `N * Fref` within a real (multi-microsecond, not 200 ns) transient window — a measurement claim (output frequency, duty cycle, time-to-lock, or explicit no-lock), extracted via `sim/harness/measure.py`. Drives a 10 MHz reference, `NSEL[5:0]`=`N`=25 (target 250 MHz). **Re-tuned by issue #210's ngspice-tolerance audit, not yet re-run**: the manifest now declares `.options reltol=1e-4` with a 20 ps dump grid and TMAX pinned at 200 ps — the triple its own Monte Carlo sibling `pll-lock-mc` and the `lf-c1`/`lf-c2` sizing campaigns already run this identical four-block DUT under — because this campaign *gates* on **ratified** row 9 (`jitter.gate_on_bound` is true) and `integrator-floor` measured **1.543 % RMS of pure simulator error** on this design's own ring, at this campaign's own former 200 ps grid, through this campaign's own reducer, for a DUT whose true period jitter is zero. That is more than row 9's whole 1.0 % budget, so a gated verdict read off the old settings was not a verdict about the circuit. The standing `20260905-193322-0f1934d.md` record is **not** edited and **not** superseded — only a fresh record can supersede it, and the full-grid re-run at these settings is still owed. See `sim/tolerance-audit/README.md` | #52, #210 |
  | `pll-lock-1mhz` | sibling of `pll-lock`, same DUT and measurement layer, driven at spec row 3's DRAFT low reference-frequency band edge (1 MHz) instead of 10 MHz — `NSEL[5:0]`=`N`=64 (the divider's maximum representable ratio, target 64 MHz), the closest achievable target to `sim/vco/records/`'s characterized VCO tuning floor (~145.1 MHz) given the divider's `N<=64` ceiling; exercises spec row 3's frequency-range claim at more than the single 10 MHz point `pll-lock` drives. **Run and recorded**: `sim/pll-lock-1mhz/records/20260904-152129-f00ce3e.md` (tt/27 °C/1.80 V, 1/1 **FAIL** — no oscillation at `v(CLK)` within the 3 µs window; minted under `c6d73a3`). **On the buffered top (issue #303)**: `20261104-193837-d1e79d4` (same point, same outcome, batch fleet; supersedes `…152129`). **Re-measured with the 1 pF `DR-008` load on the batch route (issue #232)**: `sim/pll-lock-1mhz/records/20261207-161331-a7dd093.md` (job `klt-sim-3203c0e9109b`, `c7i.4xlarge` spot, `sim` profile, deck 22.4 s; supersedes `…193837`, whose DUT netlist is unchanged but for xschem's path comments) — **FAIL, no oscillation, 0 rising edges**: the third record of this point to read identically across the pre-buffer baseline and both buffered runs. **Start condition**: at its recorded revision (`a7dd093`) this manifest declares no `measure.ic` cards (`jq .measure.ic` on `sim/pll-lock-1mhz/testbench/tb.json` returns `null`), so the point started from ngspice's unconstrained DC operating point, not `DR-005`'s discharged cold start. The record establishes only that `CLK` shows zero rising edges in the 3 µs window under that start; it does not establish why, and it does not show the discharged-start behaviour. The point therefore carries no lock-time, frequency or duty figure; the miss stands and no target is relaxed. A nominal-point subset only — this campaign has no full 45-point grid | #55, #303, #232 |
  | `pll-lock-25mhz` | sibling of `pll-lock`, same DUT and measurement layer, driven at spec row 3's DRAFT high reference-frequency band edge (25 MHz) instead of 10 MHz — `NSEL[5:0]`=`N`=10 (target 250 MHz, deliberately the same target `pll-lock` uses, isolating the effect of reference frequency alone). **Run and recorded**: `sim/pll-lock-25mhz/records/20260904-152213-f00ce3e.md` (tt/27 °C/1.80 V, 1/1 **FAIL** — no oscillation at `v(CLK)` within its 3 µs window; cited by `DR-011` as the 25 MHz band-edge point). **Re-qualified under open_pdks `f6eeac7` (#297) as the campaign's first full 45-point grid**: `sim/pll-lock-25mhz/records/20261130-072528-4154748.md` (batch job `klt-sim-2032afc0fa41`; supersedes `20261104-194108-d1e79d4`, the campaign's standing 1-point record, itself already minted under `f6eeac7` and superseding `20260904-152213-f00ce3e` (minted under `c6d73a3`), so the chain is `…152213` → `…194108` → this one). The one point all three records share (tt/27 °C/1.80 V) is **identical**: FAIL, no oscillation, 0 rising edges — no movement under the re-pin (`…194108` had already recorded that outcome under `f6eeac7`; this record adds no new `c6d73a3`-vs-`f6eeac7` evidence at that point). The grid as a whole is 13/45 PASS and **Overall: FAIL**: 12 of the 13 PASS rows are an explicit **no lock within 3 µs** (plumbing pass, `require_lock` false), one row locks (tt/-40 °C/1.62 V, 2.909 µs, 238.9 MHz, duty 10.5 %), 27 FAIL rows are no-oscillation — the 3 µs window is too short for `DR-005`'s discharged cold start, which holds `CLK` flat for ~20 µs — and **5 FAIL rows are an ngspice numeric abort** (`out of range for ^` at ff/125 °C/1.62 V, ss/27 °C/1.62 V, sf/125 °C/1.98 V, fs/27 °C/1.98 V, fs/125 °C/1.98 V), corners no prior record covered. **Resolved by #633**: a single-corner A/B on the stored ff/125 °C/1.62 V deck reproduced the identical error under `c6d73a3` and `f6eeac7`, so the abort predates the re-pin; it is the t=0 operating-point solve diverging through loop-filter R3's behavioural body, not the transient. The manifest now carries `DR-005`'s four `measure.ic` discharged-cold-start cards (`sim/pll-lock`'s own, which this manifest had omitted), and the grid is **re-minted** as `sim/pll-lock-25mhz/records/20261207-113954-d042fa7.md` (batch job `klt-sim-d81bc0b38959`; supersedes `20261130-072528-4154748`, so the chain is `…152213` → `…194108` → `…072528` → this one): all 45 points complete with a circuit verdict and zero `Error:` lines — the five former aborts are now ordinary no-oscillation rows — and **0/45 pass**, every point **no oscillation within 3 µs** from the physical discharged start. The superseded record's one lock and 12 oscillating no-lock rows were outcomes of its unconstrained, solver-chosen starting `VCTRL` and do not carry over; the `DR-005` window limitation (#98) now applies to all 45 points **Nominal point re-measured with the 1 pF `DR-008` load on the batch route (issue #232)**: `sim/pll-lock-25mhz/records/20261207-161157-a7dd093.md` — a declared subset of tt/27 °C/1.80 V (job `klt-sim-fd3373b593ae`, `c7i.4xlarge` spot, `sim` profile, deck 27.2 s; supersedes nothing, so the 45-point grid `20261207-113954-d042fa7` above stays current). **FAIL, no oscillation, 0 rising edges**, the identical verdict and detail to that grid's own tt/27 °C/1.80 V row. **Start condition**: this record was minted from the pre-#633 manifest, which carried no `measure.ic` cards, so its point started from ngspice's unconstrained DC operating point rather than `DR-005`'s discharged cold start that the manifest now declares; the two read identically at this one point, so the record stands as valid evidence, but it is the campaign's newest record and is not from the current start condition. The buffer and its load change nothing at this point that a 3 µs window can see, and no lock-time, frequency or duty figure can be read from it. Recorded as a miss; no target relaxed | #55, #297, #633, #232 |
  | `pll-lock-mc` | Monte Carlo statistical companion to `pll-lock`: same DUT, same `DR-005` cold start and same lock criterion, but run as a `--mc` campaign — many trials at ONE fixed PVT point (`tt`/125 °C/1.80 V), each trial resampling sky130's `MC_MM_SWITCH` (within-die mismatch) + `MC_PR_SWITCH` (die-to-die process) draws from its own RNG seed — reduced by `sim/harness/measure.py`'s `period_jitter` once a trial locks. This is the statistical half of the verification `DR-006` names for **ratified** spec row 9 (period jitter ≤ 1.0 % of the output period, RMS, at `CLK` in lock); `pll-lock`'s own grid is the deterministic half. The window is 50 µs, not `pll-lock`'s 100 µs, because this campaign buys post-lock population for a post-lock quantity rather than the full row-8 cold-start budget — see the manifest's `monte_carlo.methodology_note` for that trade, for why the base point is `tt`/125 °C (the one point with a documented cold-start lock under this nudge convention) and for the 200 ps dump-grid resolution floor a reader of a jitter number is owed. **Run and recorded**: `sim/pll-lock-mc/records/20260924-222341-a9375a5.md` (2/5 trials PASS — 3 of 5 draws lock, and **all three measure period jitter above row 9's ratified 1.0 % bound**: 1.584 %, 1.851 %, 3.073 %. A recorded miss against a ratified row, per `CLAUDE.md`, read together with the resolution-floor caveat the record states). **Graded**: `sim/pll-lock-mc/analysis/` restates that record as a `klt yield` sample set and commits the resulting report — 0 % empirical yield, 95 % CI [0, 0.7076], `cpk` −0.491, and the tool's own `sample_size.verdict: insufficient` (`n` = 3, `required_n` = 183). That report is deliberately **not** cited for T1 item 6; `signoff/README.md` § "Why every other row is `unmet`" records why. **And cannot be made citable by more simulation alone**: `sim/pll-lock-mc/analysis/negative-control/reachability.md` measures that `klt yield` can never report this campaign's negative control `detected` while its empirical yield is zero, at any population size and any degradation, so item 6's control is gated on the design meeting row 9 rather than on fleet time — and derives *how well*: the cheapest campaign `signoff/run-signoff.sh`'s guard 3 would accept needs row 9 met on **every** one of 183 measurable draws (~409 h), and the cost is not monotone, peaking around a 50 % pass rate at ~50x that. The design gap that gates it is #202 — **and #202 found that gap was not the design's**: the three misses are of the same order as the integrator-error floor `sim/integrator-floor` measured at the settings that record ran under: 1.543 % for a DUT with zero true jitter, which is more than row 9's whole budget. **Superseded by** `sim/pll-lock-mc/records/20260925-224917-3a2dd6e.md`: the same five seeds, base point, 50 µs window, lock criterion and ratified 1.0 % bound, re-run under `.options reltol=1e-4` and a 20 ps dump grid (TMAX held at 200 ps). **5/5 trials PASS: all five draws lock (24.32–29.72 µs), and all five meet row 9** — 0.554 %, 0.669 %, 0.717 %, 0.633 %, 0.600 % RMS. The two draws the first record reported as 'no lock within 50 µs' lock too, so those were integrator artefacts as well. **Re-derived against this record (#215)**: `analysis/yield-evidence/` now restates it — 100 % empirical yield, 95 % CI [0.478, 1] (the tool's own caveat: bounded only from below, "at least 47.8 % at 95 % confidence"), `cpk` 1.946, `sample_size.verdict: insufficient` (`n` = 5, `required_n` = 183) — and `analysis/negative-control/reachability.md` reads `detected` **REACHABLE** over it at a six-draw control; the report still declares no `negative_control`, because the control's campaign has no record yet (see `pll-lock-mc-negative-control` below). Every `klt yield` output under `analysis/` now reproduces from the `v0.8.0` tag `analysis/klt-yield-env.sh` pins | #20, #179, #182, #202, #215 |
  | `jitter-floor` | the **measurement-resolution floor** `sim/harness/measure.py`'s own period-jitter reducer carries at a stated dump grid — a harness negative control (a *null* control), not a PLL design claim. The DUT is an ideal pulse voltage source and a load resistor, no sky130 device at all, so `v(CLK)` is a trapezoid of exactly constant period whose true period jitter is **zero by construction**; it is pushed through the identical `linearize` → `wrdata` → `edge_times` → `period_jitter` path a `pll-lock-mc` trial is reduced by, at the dump grid and 50 µs window of the record it is read against, so whatever jitter the reducer reports for it is the floor at that grid. Run as a family of variants (each record names its own, and its committed `corners/<record-id>/*.spice` pins it): the floor is **0.000 %** for an edge spanning five grid steps, 0.610 % at one step, and 0.381–2.371 % for an edge a tenth of a step, at the three periods `pll-lock-mc`'s locked draws measured. **Run and recorded**: `sim/jitter-floor/records/20260925-022153-30889a3.md` (A1), `20260925-022310-30889a3.md` (A2), `20260925-022043-30889a3.md` (A3), `20260925-022424-30889a3.md` (B), `20260925-022516-30889a3.md` (C) — 1/1 PASS each. **At the current record's own grid too (issue #636)**: the floor is a function of ratios to the step, so a 200 ps floor says nothing about a 20 ps measurement (it would over-state the measurement's share tenfold); the same edge family at the same edge/step ratios was therefore run on a 20 ps grid under the current record's own analysis cards (`tran 20p 50u 0 200p`, `.options reltol=1e-4`), at one period within 0.04 % of every locked draw: **A1s20** = 2 ps (0.1 step) → **0.216 %**, **Bs20** = 20 ps (1 step) → **0.043 %**, **Cs20** = 100 ps (5 steps) → **0.000 %** — `sim/jitter-floor/records/20261130-104046-08e2019.md`, `20261130-104026-08e2019.md`, `20261130-104037-08e2019.md` (1/1 PASS each; per DR-012 their netlists are in the artifact store and each record states its own netlisted cards verbatim). The experiment holds one family per grid; the restatement reads the measured record's grid from its own trial netlists and takes only that family. Read with `sim/pll-lock-mc/analysis/jitter-floor/restatement.md`, which by default restates the current record's five figures against the 20 ps family with `integrator-floor`'s share beside it, and the superseded record's three against the 200 ps family when handed that record. **Not re-run under the open_pdks re-pin (#297), by construction**: this DUT is an ideal pulse source and a resistor — every committed per-point deck states that no device uses the sky130 `.lib` section the harness patches — so the `c6d73a3` → `f6eeac7` re-pin cannot move a figure here; the 200 ps family's five records stand as the measured floor of that grid | #178, #636, #297 |
  | `jitter-calibration` | the **transfer** of a known period-jitter figure through the same reducer — the sibling of `jitter-floor` one step on, and a *known-bad* control rather than a null one. Same shape of DUT (an ideal source and a load resistor, no sky130 device), same `linearize` → `wrdata` → `edge_times` → `period_jitter` path, same 200 ps grid; the difference is that this source's rising-edge schedule is drawn from a seeded RNG at an **exactly specified nonzero** RMS period jitter and written edge by edge into the netlist, so the injected figure is a re-derivable property of the committed evidence rather than a claim about a generator. Reported-against-injected over the family is a **calibration curve**: a measured figure can be read back toward a true one, where a floor only bounds it from below. Run as 2 nominal periods × 3 injected values (0.5 %, 1.0 %, 2.0 % RMS) × 3 transition times (20 ps / 200 ps / 1 ns, the same edge family `jitter-floor` uses), 300 cycles each. The two period families are named by their first letter and are both periods `jitter-floor` itself ran at: **J** = 3.9170 ns (`frac(period/step)` 0.585, trial 5's period, #185) and **K** = 3.9952 ns (`frac` 0.976, trial 2's period, #197), deliberately at opposite ends of the grid-phase range because the floor this control measures is period-specific. **Run and recorded**, 1/1 PASS each: `20260925-103212-518b31f` (J05a), `20260925-103238-518b31f` (J05b), `20260925-103303-518b31f` (J05c), `20260925-103326-518b31f` (J10a), `20260925-103348-518b31f` (J10b), `20260925-103409-518b31f` (J10c), `20260925-103435-518b31f` (J20a), `20260925-103459-518b31f` (J20b), `20260925-103526-518b31f` (J20c), `20260925-160214-ed585e4` (K05a), `20260925-160252-ed585e4` (K05b), `20260925-160316-ed585e4` (K05c), `20260925-160342-ed585e4` (K10a), `20260925-160403-ed585e4` (K10b), `20260925-160426-ed585e4` (K10c), `20260925-160453-ed585e4` (K20a), `20260925-160517-ed585e4` (K20b), `20260925-160541-ed585e4` (K20c). The headline: at an edge the grid resolves the reducer returns the injected figure **exactly** (0.500 / 1.000 / 2.000 %), and at one it cannot the reported figure is inflated 1.4×–4.8×. Read with `sim/jitter-calibration/analysis/calibration.md`, which tabulates the curve and shows the floor a *jittering* signal carries moving away from the constant-period walk-phase figure `jitter-floor` measures and toward the uniformly-spread-phase one as the source's jitter grows — i.e. the null control's floor is a different quantity from this one, not a conservative version of it — and, across the two period families, that the *sign* of the difference flips: the null control over-states that floor at `frac(period/step)` 0.585 (over-correcting) and under-states it at 0.976 (under-correcting), which #185 could only argue from the walk-phase formula and #197 measured. **Not re-run under the open_pdks re-pin (#297), by construction**: like its sibling, this DUT is a generated `pwl` source and a resistor with no sky130 device in any committed deck, so the `c6d73a3` → `f6eeac7` re-pin cannot move the calibration curve; the eighteen records stand | #185, #197, #297 |
  | `vco-clk-transition` | the **measured 10–90 % rise/fall transition time** of `design/vco/vco_ring5.sch`'s own `CLK`, open loop, at the fixed VCTRL (0.865 V) that puts the ring near the row-9 operating point — the missing input that makes `jitter-floor`'s edge/grid-step family readable against this design's real clock rather than only against an assumed one. A single fixed-VCTRL point (`tt`/125 °C/1.80 V, `sim/pll-lock-mc`'s own base corner), dumped at a fine 5 ps grid (well under the ~50–60 ps edge it resolves) over a 200 ns window, reduced by `sim/harness/measure.py`'s new `measure.transition` block (`transition_times`, issue #186) rather than a one-off script. **Run and recorded**: `sim/vco-clk-transition/records/20260925-110645-810cd82.md` (1/1 PASS — 259.6 MHz, rise 62.14 ps (37 edges), fall 53.37 ps (36 edges)). Read with `sim/vco-clk-transition/analysis/bracket.md`, which reads that figure against `jitter-floor`'s own measured, monotonic A3/B/C triple (one shared period, three edge/grid-step ratios) and states the bracket it implies: this design's own edge/step ratio (0.267–0.311×) sits strictly between A3's (0.1×, 2.371 %) and B's (1.0×, 0.610 %) — the family's **unresolved-edge** regime, not variant C's fully-resolved 0.000 % — so a reader of `sim/pll-lock-mc`'s measured period-jitter figures has a real bound (0.610 %–2.371 %) rather than the whole family's span. **Re-qualified under open_pdks `f6eeac7` (#297)**: `sim/vco-clk-transition/records/20261130-080548-4154748.md` (1/1 PASS on the batch fleet, job `klt-sim-9eeb2e570619`; supersedes `20260925-110645-810cd82`, minted under `c6d73a3`). f_out, duty and both transition times are identical to the superseded record's (259.6 MHz, 50.4 %, 62.14 ps / 53.37 ps), so the bracket above is unchanged | #186, #297 |
  | `integrator-floor` | the **integrator-error floor** under a free-running oscillator's period-jitter figure — a harness *null* control like `jitter-floor`, but with `design/vco/vco_ring5.sch`'s real ring as the DUT instead of an ideal source, because a ring's edges are placed by ngspice's timestep controller rather than by source breakpoints, and that controller's truncation error is exactly what an ideal source cannot show. Open loop at an ideal 0.86 V control voltage and ideal supply, `tt`/125 °C/1.80 V (`pll-lock-mc`'s base point, ~250 MHz), so the ring's true period jitter is zero by construction; reduced by the identical `linearize` → `wrdata` → `edge_times` → `period_jitter` path. Run as a family of variants, each record naming its own: **D** = ngspice defaults, 200 ps grid (the settings `pll-lock-mc`'s first record ran under) → **1.543 %** (and 243.8 MHz against the tighter runs' 251.1 MHz); **T** = `.options reltol=1e-4`, 200 ps grid → **0.658 %** (the residual is `jitter-floor`'s grid floor for this ~74 ps edge); **G** = `reltol=1e-4`, 20 ps grid, TMAX held at 200 ps → **0.005 %**. **Run and recorded**, 1/1 PASS each (`gate_on_bound` false — a null control cannot fail for reporting its finding), all three minted under `c6d73a3`: `20260925-201301-d8b1ab7` (D), `20260925-201647-d8b1ab7` (T), `20260925-203420-d8b1ab7` (G). **Re-qualified under open_pdks `f6eeac7` (#297)**, 1/1 PASS each on the batch fleet, each variant's manifest rebuilt from its superseded record's own rendered claim, methodology and `tran` card and committed beside its record: `sim/integrator-floor/records/20261130-223732-d48efad.md` (D, job `klt-sim-c1066cc246d`; supersedes `20260925-201301-d8b1ab7`), `sim/integrator-floor/records/20261130-233210-1a20ddb.md` (T; supersedes `20260925-201647-d8b1ab7`), `sim/integrator-floor/records/20261130-234634-f29e232.md` (G; supersedes `20260925-203420-d8b1ab7`). T and G are **identical in every figure** to the records they supersede (251.1 MHz, 50.4 %, 0.658 % RMS over 2259 cycles; and 251.1 MHz, 50.4 %, 0.005 % RMS over 2259 cycles). D **moved**: 1.543 % → 1.413 % RMS, 243.8 → 245.4 MHz, duty 50.7 → 50.2 %, 2193 → 2207 cycles — expected of that variant and of no other, since at ngspice's default tolerances the figure *is* the integrator's error, and T and G show that error absent at `reltol=1e-4`, where the ring's frequency is the same under both pins. D's reading does not change (still above row 9's 1.0 %; `gate_on_bound` stays false); the control states no tolerance of its own, so the movement is recorded here rather than judged against a band it never had | #202, #297 |
  | `lf-c2-jitter-sensitivity` | how much of the closed-loop PLL's post-lock period jitter is set by **one loop-filter component** — `design/loop-filter`'s `C2`, the shunt capacitor at the charge-pump node whose stated design purpose is to attenuate reference-frequency ripple reaching `VCTRL`. Same DUT, sampling point, seed, reducer, dump grid and `reltol` as `pll-lock-mc`; a family of arms differing **only** in `C2`'s drawn area, every arm's schematic generated from the committed design files with a `--check` that fails on drift. Deliberately **not** `pll-lock-mc`'s window: the loop filter is pre-charged to 0.865 V and the window is 20 µs, so a sensitivity family is affordable — which is why it runs its own `nominal` arm and is read as a *ratio*, not as absolute figures borrowed across two conditions. No `spec_rows`: it is a sizing measurement for #195's negative control, not row 9's evidence. **Run and recorded**, 1/1 PASS each: `20260926-084846-e572408` (`nominal`, `C2` = 10.47 pF, **0.523 %** RMS), `20260926-084414-e572408` (`c2div4`, 2.64 pF, **0.551 %**), `20260926-084935-e572408` (`c2div9`, 1.19 pF, **0.566 %**). **The finding is negative and that is its value**: an 8.8× reduction in the ripple-rejection capacitor moves the measured figure by 8 % of itself, with `f_out`, duty and time-to-lock unchanged — so `C2` is not a lever on row 9's quantity at this operating point, and it is rejected as the negative control's knob by measurement rather than by opinion. The `nominal` arm also validates the method: 0.523 % against `pll-lock-mc`'s own 0.554 % at the same seed, 5.6 % apart. **Re-qualified under open_pdks `f6eeac7` (#297)** — all three arms, 1/1 PASS each on the batch fleet under the `sim` profile (1525–1549 s per deck): `sim/lf-c2-jitter-sensitivity/records/20261201-023656-b3fac0d.md` (`nominal`, job `klt-sim-623e20f6a933`; supersedes `20260926-084846-e572408`), `sim/lf-c2-jitter-sensitivity/records/20261201-034926-b3fac0d.md` (`c2div4`, job `klt-sim-d41a4962138b`; supersedes `20260926-084414-e572408`) and `sim/lf-c2-jitter-sensitivity/records/20261201-041731-b3fac0d.md` (`c2div9`, job `klt-sim-9e64663e8f2a`; supersedes `20260926-084935-e572408`), all three predecessors minted under `c6d73a3`. **The family's sensitivity is larger than the superseded records state, and that is recorded as a miss, not smoothed (#663)**: `nominal` **0.473 %**, `c2div4` **0.600 %** (×1.27), `c2div9` **0.665 %** (×1.41) — an 8.8× reduction in `C2` now moves the figure by **+41 %** of the `nominal` arm, against **+8 %** in the superseded family; f_out 250.0 MHz and duty 52.3 % on every arm (were 250.2 MHz / 49.2 %). Every arm is still under row 9's 1.0 % bound, and the rejection of `C2` as the control's knob still holds directionally (the control needs ×2.11 on this `nominal`; the 8.8× arm buys ×1.41), but the "8 %" reading above and the campaign README's "not a lever" headline no longer describe the committed DUT. **Stated confound**: the superseded records pre-date `design/top/top.sch`'s buffered CLK stage (`design/clk-buf`, DR-008, `1abc764e`, 2026-10-15), which the arm schematics inherit, so the new family measures `CLK` through `clk_buf` where the old one measured the VCO tap — the movement is the re-pin, the DUT change and the simulator/host change together, not `open_pdks` alone. **Time-to-lock moves too, and is read inside that same confound**: 867 ps on every superseded arm becomes 248.5 ns (`nominal`), 187.1 ns (`c2div4`) and 175.6 ns (`c2div9`) in the re-qualified family — so the "time-to-lock unchanged" reading above no longer holds across arms — although the lock criterion is identical in both families' records (sliding 20-cycle mean within ±5 % of 250 MHz) and both pre-charge the filter to 0.865 V, so neither measures cold acquisition; the movement is attributed to the buffered-`CLK` sampling change by inference from the records' own methodology text, not re-derived, and every arm still locks (1/1 PASS). The `nominal`-vs-`pll-lock-mc` cross-check cannot be restated until `pll-lock-mc` is re-qualified (#629). The `nominal` arm's first fleet job (`klt-sim-216530852fa4`) was Spot-reclaimed ~12 min in; the record was finished with `--resume` under the same record id (2 segments, the fingerprint guard refusing any mismatch). The dated correction — the readings withdrawn by supersession, the confound and the list of files that still quote the superseded figure — is **`sim/lf-c2-jitter-sensitivity/README.md`'s "Correction (2026-12-01)" section** (#663). | #195, #297 |
  | `lf-c1-jitter-sensitivity` | sibling of `lf-c2-jitter-sensitivity` — byte-identical `measure` block, same draw, same window and initial conditions, **different degraded component**: `design/loop-filter`'s `C1`, the compensation-zero capacitor that per `design/loop-filter/DESIGN.md`'s own derivation sets *both* the loop crossover (row 6) and the phase margin (row 7), so shrinking it leaves a badly under-damped loop. It exists because its sibling's `C2` result came back negative. Has **no nominal arm of its own** — it cites the sibling's, and `sim/tests/test_negative_control_variant.py` asserts the two manifests still agree so that citation cannot go stale. **Run and recorded**, 1/1 PASS each: `20260926-110626-044c894` (`c1div9`, `C1` = 23.19 pF, **0.983 %** RMS, locked 347.4 ns), `20260926-130047-c2ecc77` (`c1div12`, 17.41 pF, **1.274 %**, locked 1.531 µs), `20260926-130144-c2ecc77` (`c1div16`, 13.07 pF, **3.086 %**, locked 13.13 µs), `20260926-110714-044c894` (`c1div25`, 8.39 pF, **no lock within 20 µs** — and therefore no jitter figure at all, row 9's population being post-lock). `C1` moves this figure by **490 % over a 16× change** where `C2` moved it by 8 % over 8.8×, and past area/16 the loop stops locking — so at this operating point the measured period jitter tracks the loop's **damping**, not the filter's ripple rejection. That bracket is the sizing answer #195 needed: `c1div12` is the arm that both misses the ratified bound (by 27 %) and locks with margin, and it is `pll-lock-mc-negative-control`'s DUT. **Re-qualified under open_pdks `f6eeac7` (#297)** — all four arms, 1/1 PASS each on the batch fleet under the `sim` profile (1526–1561 s per deck): `sim/lf-c1-jitter-sensitivity/records/20261201-061347-fc292c5.md` (`c1div9`, job `klt-sim-76137160ecf8`; supersedes `20260926-110626-044c894`), `sim/lf-c1-jitter-sensitivity/records/20261201-064222-fc292c5.md` (`c1div12`, job `klt-sim-5025bea06d26`; supersedes `20260926-130047-c2ecc77`), `sim/lf-c1-jitter-sensitivity/records/20261201-071122-fc292c5.md` (`c1div25`, job `klt-sim-81e5a8c3c8c2`; supersedes `20260926-110714-044c894`) and `sim/lf-c1-jitter-sensitivity/records/20261201-074042-fc292c5.md` (`c1div16`, job `klt-sim-cca73b47de86`; supersedes `20260926-130144-c2ecc77`), all four predecessors minted under `c6d73a3`. **The `C1` arms' absolute figures held where the `C2` family's reading did not (#663)**: `c1div9` **0.979 %** (was 0.983 %), `c1div12` **1.287 %** (was 1.274 %), `c1div16` **2.747 %** (was 3.086 %) — each within 11 % of itself — and `c1div25` is still **no lock within 20 µs** (its final-window mean, which is not a locked frequency and carries no tolerance, is 188.9 MHz against 225.3 MHz). So the bracket holds as found: `c1div9` under row 9's bound (2.1 % under, was 1.7 %), `c1div12` and `c1div16` over it (28.7 % and 175 % over, were 27 % and 209 %), `c1div25` past the lock cliff — `c1div12` is still the arm that both misses the bound and locks with margin, and the negative control's DUT choice is unchanged. Read against the re-qualified `nominal` arm (`20261201-023656-b3fac0d`, **0.473 %**; was 0.523 %) the ratios are `c1div9` ×2.07 (was ×1.88), `c1div12` ×2.72 (was ×2.44) and `c1div16` ×5.81 (was ×5.90), so `C1` moves this figure by **481 %** over a 16× change (was 490 %); the two smaller ratios rose only because the cited `nominal` fell while the `C1` arms held, and both sides of the new comparison now measure through the same buffered `CLK` stage, so the ratio is internally consistent where the superseded reading also was. **Stated confound, as in #663**: the superseded records pre-date `design/top/top.sch`'s buffered CLK stage (`design/clk-buf`, DR-008, `1abc764e`, 2026-10-15), which the regenerated arm schematics inherit (`gen_c1_variant.py --check` passes), so the new family measures `CLK` through `clk_buf` where the old one measured the VCO tap — the movement is the re-pin, the DUT change and the simulator/host change (ngspice 46 → 47, Darwin arm64 local → Linux x86_64 fleet) together, not `open_pdks` alone. `f_out` 250 MHz and duty 52.3 % on every arm (were 250 MHz / 49.2 %). Time-to-lock moves inside that same confound — 347.4 ns / 1.531 µs / 13.13 µs becomes 897 ns / 2.12 µs / 9.755 µs on `c1div9` / `c1div12` / `c1div16` — under an identical lock criterion and the same 0.865 V pre-charge, so none of it is cold acquisition; the `c1div16` fallback's pre-charged lock time is 3.4 µs shorter, which eases but does not measure away the cold-start risk stated above. The `c1div12` margin argument above (1.11–1.44 % under `pll-lock-mc`'s measured spread) becomes 1.12–1.45 % on the new figure, but that spread is the pre-buffer `pll-lock-mc`'s own and cannot be restated until that campaign is re-qualified (#629) | #195, #297 |
  | `pll-lock-mc-negative-control` | **T1 item 6's deterministic negative control** for `pll-lock-mc`'s campaign: the same testbench, sampling point, reducer, window, lock criterion and ratified 1.0 % bound, drawn against a **deliberately degraded variant of the DUT** (`design/loop-filter`'s `C1` at a twelfth of its drawn area, sized by `lf-c1-jitter-sensitivity`). Unlike `jitter-floor` (a *null* control, #178) and `jitter-calibration` (a known-bad *measurement input*, #185), this one degrades the **design** — which is the kind `klt yield`'s `negative_control` and item 6's checklist ask for, and the reason neither of the other two can be declared as this campaign's control (`signoff/README.md` § "Why every other row is `unmet`" case 4b). Six draws, because per `analysis/negative-control/reachability.md` an all-failing control separates from the now 5-of-5 nominal population at six (Clopper-Pearson upper bound 0.459258 vs the nominal's lower bound 0.478176) and not at five — and only if every draw both locks *and* misses, since a no-lock draw is censored out of the control's own denominator. **Testbench only, no record yet**: the campaign is six 50 µs cold-start transients at `reltol=1e-4`. Drawn once on the batch fleet (#215: `--executor batch --jobs 6`, job `klt-sim-5849d2befba1`, `m7i.4xlarge` spot, `simlong` profile, six decks at once) and **killed at the fleet's whole-job ceiling** — 7200 s, no deck returned (`batch_job_timeout`, nothing recovered, no record written, nothing run locally) — so one 50 µs cold-start draw of this DUT costs more than two engine-hours, far off the ~83 s/µs the warm 1 µs smoke implied, and the campaign waits on a longer ceiling than any fleet profile offers today (#629) | #195, #215 |
  | `loop-ripple` | how large is the closed-loop PLL's own self-generated disturbance, in lock, on its shared `VDD` rail and on `VCTRL` — `DR-006`'s row 13 Budget 1 transient ripple measurement. Same DUT (`design/top/top.sch`), `DR-005` cold start, 100 µs window and lock criterion as `pll-lock`, but the ideal supply feeds the block's `VDD` through a 1 Ω resistive power-delivery stand-in (`RPDN`, a testbench assumption — without it `v(VDD)` ripple is zero by construction); reports `v(VDD)` and `v(VCTRL)` peak-to-peak over the final 5 µs via `sim/harness/measure.py`'s `ripple_pp`, labelled with whether that window was in lock. **Testbench only, no record yet** — see the manifest's `methodology_note` for the supply model, bandwidth and cost caveats (inherits `pll-lock`'s per-point cost, issue #103). **Re-tuned by issue #210's ngspice-tolerance audit before its first record is minted**: `.options reltol=1e-4`, a 20 ps dump grid, TMAX pinned at 200 ps, matching `pll-lock` (an invariant `sim/tests/test_harness.py` pins, so the two campaigns' lock columns stay comparable). Having *no* record is what made this the cheapest of the four campaigns to fix — there was no default-tolerance figure on file to audit, and nothing to supersede. A campaign whose entire output is the SIZE of a small self-generated disturbance must not run at a tolerance that manufactures disturbance of its own; the finer grid also widens the reported `v(VDD)` peak-to-peak, which stays an upper bound on `DR-006`'s 100 kHz–100 MHz band but a looser one — see the manifest's **Bandwidth** paragraph and `sim/tolerance-audit/README.md` | #166, #210 |
  | `vco` | frequency-vs-`VCTRL` characterization of `design/vco/vco_ring5.sch` alone (open loop, no PFD/charge pump/loop filter/divider), replacing the informal single-corner sanity check `design/vco/DESIGN.md` disclaims with real committed `sim/` evidence across the full PVT matrix. **Audited by issue #210 and cleared — no re-run, no accuracy change**: a paired comparison at tt/27 °C/1.80 V on one host, `20260927-081603-25bc597.md` (ngspice defaults) against `20260927-093607-25bc597.md` (`reltol=1e-4`, 5 ps grid, TMAX at this campaign's own 50 ps), moved f_out by **+0.03 %** at VCTRL = 0.900 V and **+1.35 %** at 1.600 V, and the endpoint-to-endpoint mean slope by **+1.96 %** (1022 → 1042 MHz/V). Rows 2 and 5 are both DRAFT and this ring clears the only numbers ever floated for them by ~5× and ~7×, so nothing in the reading changes. Leg A also reproduced the standing record on a second platform (Linux x86-64 against its Darwin arm64). The shift is **not uniform across the sweep** — it tracks dump-grid steps per output period, and the VCTRL ≥ 1.4 V rows sit at ~14–27 — so see the manifest's own caveat and `sim/tolerance-audit/README.md` before quoting a top-of-band figure as a number. **Re-qualified under open_pdks `f6eeac7` (#297)**: `sim/vco/records/20261130-070036-4154748.md` (45/45 PASS on the batch fleet, job `klt-sim-599aaa168a30`; supersedes `20260904-163130-f3ae976`, which was minted under `c6d73a3` and swept six VCTRL values where this record sweeps ten). At the six VCTRL values the two records share, f_out moved by a mean of 0.025 % and at most 0.256 % (ff/27 °C/1.80 V, VCTRL = 1.6 V, 1170 → 1173 MHz) across all 270 shared (point, VCTRL) metrics — inside the 1.35 % band the tolerance audit measured for simulator settings alone, so no row's reading changes. The #210 audit legs (`20260927-081603-25bc597.md`, `20260927-093607-25bc597.md`) are **not re-run under #297**: they are the audit's own paired evidence rather than this campaign's standing record, and the re-qualified record reproduces the default-settings leg at the audit's point (tt/27 °C/1.80 V: 318.1 MHz at VCTRL = 0.900 V, 1.034 GHz at 1.600 V), so the audit's reading does not move with the pin | #52, #210, #297 |
  | `vco-supply-pushing` | sibling of `vco`, same DUT and open-loop harness, opposite independent variable: `VCTRL` is held FIXED at four operating points (0.8, 0.9, 1.2, 1.5 V) while `VDD` is the swept quantity, supplied by the corner runner's own 1.62/1.80/1.98 V axis — frequency-vs-`VDD` supply-pushing characterization (fractional `%/V`), the first of the two prerequisites `DR-006` names for a future ratification of spec row 13 Budget 1 (the AC supply-ripple limit), replacing the 1.67x realized-over-floor ratio borrowed from gf180-pll. The cross-point `%/V` derivation (`sim/vco-supply-pushing/analysis/pushing.py`) is appended to the record, not rendered by `sim/harness/report.py` itself. **Run and recorded**: `sim/vco-supply-pushing/records/20260923-141525-e514bb0.md` (45/45 PASS). **Audited by issue #210 and cleared — no re-run, no accuracy change.** What this campaign claims per triple is an ABOVE/BELOW-floor classification, so the audit ran the triple whose classification the smallest shift can flip: **ff/125 °C/VCTRL=0.900 V**, `|S_span|` = 56.1 %/V against the 55.6 %/V floor — 0.5 %/V, 0.9 % of its own magnitude, the tightest of all 60 triples. Paired legs `20260927-093811-25bc597.md` (defaults) / `20260927-093854-25bc597.md` (`reltol=1e-4`, 5 ps grid, TMAX 50 ps) moved `S_span` from **−56.1 to −56.3 %/V**: no flip, and the margin *widens*. A second pair at sf/125 °C/VCTRL=1.200 V (`20260927-072223-25bc597.md` / `20260927-080253-25bc597.md`) moved it +49.9 → +51.9 %/V (+4.0 % of itself, 35 % of that triple's margin) and also did not flip. Both leg-A runs reproduced the standing record's rows exactly on a second platform. The first pair's own claim text wrongly calls sf/125/1.200 the tightest triple — it is sixth; `sim/tolerance-audit/README.md` carries that correction, since the append-only rule forbids editing the record. **Re-qualified under open_pdks `f6eeac7` (#297)**: `sim/vco-supply-pushing/records/20261130-070617-4154748.md` (45/45 PASS on the batch fleet, job `klt-sim-ea49f18ec209`; supersedes `20260923-141525-e514bb0`, minted under `c6d73a3`). All 180 shared (point, VCTRL) frequency figures are identical to the superseded record's, so every ABOVE/BELOW-floor classification stands unchanged. The four #210 audit legs (`20260927-093811-25bc597.md`, `20260927-093854-25bc597.md`, `20260927-072223-25bc597.md`, `20260927-080253-25bc597.md`) are **not re-run under #297**: they are the audit's own paired evidence rather than this campaign's standing record, and the re-qualified record reproduces both default-settings legs' figures exactly (ff/125 °C at VCTRL = 0.900 V: 383.7 / 352 / 313.3 MHz; sf/125 °C at 1.200 V: 677.3 / 766.2 / 810.9 MHz), so the audit's reading does not move with the pin | #165, #210, #297 |
  | `clk-output` | **V_OH, V_OL, duty and 10–90 % edge time at the buffered `CLK` pin** (`design/clk-buf`, issue #232) into the provisional 1 pF `CLK`-to-`GND` characterization load of `DR-008`, over the full 45-point PVT grid. Open loop, `VCTRL` fixed at 0.865 V (the near-250 MHz point `vco-clk-transition` uses), measured at the pin rather than the ring-side net, reduced by `sim/harness/measure.py`'s new `measure.levels` block (settled V_OH/V_OL as medians, true extremes printed beside them) next to the existing `duty_cycle`/`transition` reductions. Reported against the DRAFT rows 14/15 bounds and never gated on them; the load is lumped, so no figure is pad/package/ESD capability. **Run and recorded — the full 45-point grid (issue #232)**: `sim/clk-output/records/20261207-155848-e6f8af5.md` — 45/45 **PASS** on the batch fleet (job `klt-sim-0c4efb56e690`, `m6i.4xlarge` spot, `simlong` profile, longest deck 5.0 s, pool 2; supersedes the one-point proof `20261206-232850-cf885c8`, whose nominal point it reproduces to the printed digit). Against the DRAFT bounds, reported and never gated on: duty **49.1–51.4 %** (row 14 band 45–55 %), settled V_OH **0.938–1.000·VDD** with the least margin at sf/125 °C/1.62 V (1.519 V against 0.9·VDD = 1.458 V, 61 mV), V_OL at most **31.25 mV** at that same point (0.1·VDD = 162 mV) — **no point misses either draft bound**. f_out at the loaded pin 143.2–345.2 MHz; 10–90 % rise 440.3–787.2 ps, fall 254.7–485.7 ps. The tightest V_OH is the grid's fastest pin (sf/125 °C/1.62 V, 345.2 MHz, 650 ps rise): its peak reaches the rail (1.623 V), but the high half-period is spent still charging the 1 pF load, so the median of the high samples sits 100 mV below it. The ring is held at one `VCTRL` (0.865 V), so the grid exercises the pin at 143–345 MHz only; the pin's levels at the top of the VCO's tuning range are **not measured here**. The batch route was first proven on one point (issue #761): `sim/clk-output/records/20261206-232850-cf885c8.md` — tt/27 °C/1.80 V, 1/1 PASS on the batch fleet (job `klt-sim-3d1ee90db175`, `m7i.4xlarge` spot, `simlong` profile, one deck of 4.5 s; supersedes `20261206-231056-4012529`, the same deck — SHA-256 `f5edb009…` — under the default `sim` profile, job `klt-sim-a2a330e1bc55`, deck 4.4 s, where klt's stated bound of 3720 s sat 120 s over that profile's 3600 s ceiling). Reduced by the unchanged `measure` reducer from the returned `CLK` dump: f_out 253.7 MHz, duty 50.4 %, 10–90 % rise 541.3 ps (n=35) / fall 355.3 ps (n=36), settled V_OH 1.786 V, V_OL 348.5 µV, extremes −6.006 mV .. 1.81 V — inside the DRAFT row 14 band (45–55 %) and the DRAFT row 15 bounds (V_OH ≥ 0.9·VDD = 1.62 V, V_OL ≤ 0.1·VDD = 180 mV), so **no miss at this point**; both proof records read identically to the printed digit. The measured edges are longer than the "~100–200 ps loaded edges" the manifest's own methodology note anticipated, which only widens the margin its 10 ps grid resolves them with. The campaign commands are under "Buffered-CLK campaigns on the batch route" | #232, #761 |
  | `vco-2x-duty` | **Operator-ruled single-corner (tt / 27 °C / 1.80 V) measurement of open-loop VCO oscillation and output duty at the VCTRL values reaching 50 / 100 / 200 / 400 MHz** (`docs/phase-output-proposal.md` §10.3, DR-010 interface question). Run on the batch fleet (`--executor batch`), two records, one job each: `20261102-172016-7b7f96b` (11-value grid, 0.3–1.0 V; no oscillation at VCTRL ≤ 0.60 V, none of its points within ±10 % of 50/100/200 MHz) and the one allowed refinement `20261102-172209-7b7f96b` (10 values; it refines the first record, it does not supersede it). Result: 51.97 MHz @ 0.720 V (D 50.6 %), 103.9 MHz @ 0.770 V (50.6 %), 200.6 MHz @ 0.835 V (50.6 %), 395.3 MHz @ 0.940 V (50.3 %) — all within ±10 % of target and oscillating, every duty inside the consumer window (5–95 / 10–90 / 20–80 %), so **no ruled stop condition fired**. Derived (closed form, not measured; no ÷2 stage simulated) CLK–CLK90 offset `180·D` ≈ 91.1° at each of 50 / 100 / 200 MHz (≈ 9.7 / 4.9 / 2.5 ns) and ≈ 90.5° at the 400 MHz check. Cost: two ~26 s Spot jobs on `c7i.8xlarge`, far under the $20 cap (the fleet reports no billed dollars; at the on-demand rate ≲ $0.02 total — an upper bound, not an invoice). Open loop, one corner; DR-010 stays Proposed and nothing is ratified | #387 |
  | `vco-2x-iq-scan` | **Stage 1 of issue #422 (parent #332): VCTRL-vs-frequency scan of the open-loop 2x VCO driving the transistor-level I/Q ÷2 (`design/divider-iq`) over the 45-point DR-003 PVT set**; locates each corner's VCTRL for 25 / 50 MHz output. `analysis/make_vctrl_tables.py` turns its record into the per-corner VCTRL brackets in the graded manifests (25 / 50 / 100 MHz). Frequency characterization only; ratifies nothing. |
  | [`pll-iq-25mhz`, `pll-iq-50mhz`](pll-iq-25mhz/README.md) | Warm-start DR-010 closed loop, with 1 pF at each buffered CLK and CLK90 pin. The two manifests grade the phase lag and both duties after frequency lock on each DR-003 point. | #859 |
  | `vco-2x-iq-25mhz`, `vco-2x-iq-50mhz` | **Stage 2 of issue #422: graded CLK-to-CLK90 offset and CLK/CLK90 duty, measured from simulated waveforms of the DR-010 (Proposed) I/Q ÷2 over the 45-point DR-003 PVT set at 25 / 50 MHz output (50 / 100 MHz VCO)**, graded against #332's DRAFT consumer window (90° ± 81° / ± 72°) and the DRAFT 45–55 % duty bound. Simulated, not measured silicon; ratifies nothing, DR-010 stays Proposed. |
  | `vco-2x-iq-100mhz` | **DR-010 follow-up (issue #858): the 100 MHz output stretch point (200 MHz VCO) graded — CLK-to-CLK90 offset and CLK/CLK90 duty, measured from simulated waveforms of the I/Q ÷2 over the 45-point DR-003 PVT set**, against the DRAFT consumer window 90° ± 54° (36–144°, before pad, skew and jitter terms; 1 ns of those removes 36° per side), the DRAFT 45–55 % duty bound, the ±10 % frequency band at 100 MHz and the 10 fF stand-in load on each output. Same bench and reducer as the 25 / 50 MHz records; per-corner VCTRL brackets from the stage-1 scan at `--target-hz 100e6`. **Run and recorded** (operator-authorized single run, $20 cap; thresholds committed at `4cb608d2` before the run): `sim/vco-2x-iq-100mhz/records/20261226-163327-4cb608d.md` — **PASS, 45/45 points** under the original reducer on the batch fleet (job `klt-sim-46efe50acad3`, `m6i.4xlarge` spot, `sim` profile, ngspice 47, two decks at a time; the submit was refused four times for fleet capacity and relaunched by `--wait-for-capacity 600` before the one job launched). CLK-to-CLK90 offset 90.1–97.8°, CLK duty 50.0–50.6 %, CLK90 duty 48.9–49.6 %, CLK 99.62–100.1 MHz at VCTRL 0.7706–0.896 V; all 135 swept VCTRL values oscillated and no point was dropped. **Pairing rule**: the builder reported that replaying the original job's dumps with the current rule paired every complete settled CLK cycle at all 135 swept values (39 of 39 at each graded row), with identical figures. Independent verification of that check needs the original dumps or equivalent edge evidence. The reducer's later rules (CLK must run through the whole window; a bracket with an unmeasured value is a miss, including dumps with nonfinite samples or an incomplete sampling grid) were added after that replay and have not been run on those dumps. [Builder's replay report](https://github.com/2AMLogic/sky130-pll/pull/882#issuecomment-8100450149). Cost: one ~451 s Spot job, far under the cap (the fleet reports no billed dollars; at the on-demand rate ≲ $0.10 — an upper bound, not an invoice). Simulated, not measured silicon; ratifies nothing; rows 2, 14 and 15 stay DRAFT, and loaded closed-loop operation at 100 MHz remains unproven. |
  | `vco-buffered` | Buffered half of the paired VCO tuning sweep. It keeps `sim/vco`'s original six `VCTRL` values (0.8, 0.9, 1.0, 1.2, 1.4, 1.6 V), 45-point PVT grid, transient and simulator defaults for point-for-point comparison with the [unbuffered baseline](vco/records/20260904-163130-f3ae976.md). The ring drives `design/clk-buf`, which drives the 1 pF `DR-008` load. The frequency difference at the ring-side divider tap measures the tuning shift caused by the buffer's input capacitance. **Run and recorded — the full 45-point grid (issue #232)**: `sim/vco-buffered/records/20261207-160457-098408e.md` — 45/45 **PASS**, 270/270 swept points oscillating, on the batch fleet (job `klt-sim-264885e46a48`, `m7i.4xlarge` spot, `simlong` profile, longest deck 9.0 s, pool 2). **The tuning shift stays below one and a half percent everywhere**: against the baseline's 270 shared (PVT, VCTRL) cells, f_out differs by a mean of +0.014 % (mean |Δ| 0.087 %; 80 cells identical to the printed digit), at most +1.42 % (ff/−40 °C/1.62 V, VCTRL 1.6 V: 926.8 → 940.0 MHz) and −0.69 % (ff/125 °C/1.98 V, VCTRL 1.6 V: 1.160 → 1.152 GHz); 4 cells of 270 move by more than 0.5 %, none by more than 2 %, and no cell's oscillation state changes. The same comparison against the same-pin unbuffered re-qualification `sim/vco/records/20261130-070036-4154748.md` reads the same (mean +0.013 %, the same two extremes, 87 cells identical), and that record itself sits within a mean |Δ| of 0.025 % (at most 0.26 %) of the declared baseline — so the shift is the buffer's input capacitance, not the re-pin. The 0.8 → 1.6 V endpoint slope moves by a mean of +0.03 %, at most +1.71 % (ff/−40 °C/1.62 V: 965.0 → 981.5 MHz/V). Rows 2 and 5 read as they did before the buffer. The paired read, with its per-VCTRL table and caveats, is [`sim/vco-buffered/README.md`](vco-buffered/README.md). It travels the same batch route as `clk-output` (`--executor batch`: one deck per PVT point, declaring six dumps, pinned by `sim/tests/test_measure_batch.py`) and opts into the `simlong` profile for the same reason — its 3600 s per-point budget plus klt's 120 s job overhead is over the default `sim` ceiling. The campaign commands are under "Buffered-CLK campaigns on the batch route" | #232, #761 |

  | `loop-ac` | linearized open-loop AC characterization of the loop dynamics — unity-gain crossover frequency (row 6, loop bandwidth) and phase margin (row 7), from a real ngspice `ac` sweep of `design/loop-filter/loop_filter.sch`'s own sky130 R/C network, with the charge pump / VCO / divider applied as a swept scalar loop gain `A = Icp*Kvco/N`. Replaces `design/loop-filter/DESIGN.md`'s explicitly hand-calculated, single-design-point, no-stated-corner `f_c` and phase-margin figures with committed `sim/` evidence. It is the AC/linearized-model testbench `sim/harness/measure.py`'s own docstring defers these two rows to. **Run and recorded**: `sim/loop-ac/records/20260904-204534-3fcd920.md` (21/21 PASS under `c6d73a3`, 7 corners × 3 temperatures; supersedes `20260904-184005-51dae17`, the pre-#95 filter's record) — at the `lf-sizing-point-v2` loop gain the worst case is 53.9° phase margin (`ll`/125 °C) and 495.2 kHz `f_c` (`hh`/27 °C); every `lf-sizing-point-v2`, `measured-kvco-min` and `measured-kvco-max` row meets both DRAFT bounds (PM ≥ 45°, `f_c` < 800 kHz), and the three `cp-landed-icp` × `ll` rows miss row 7's DRAFT 45° at 42.2–42.4°, which the record calls a continuity artefact of a loop gain below the measured Kvco floor, not a design verdict. **Re-qualified under open_pdks `f6eeac7` (#297)**: `sim/loop-ac/records/20261201-113507-7477182.md` (21/21 PASS on the batch fleet, job `klt-sim-64d01d690218`, 21 decks in one job; supersedes `20260904-204534-3fcd920`, minted under `c6d73a3`). **Identical in every figure to the printed digit**: all 84 loop-dynamics rows (21 points × 4 loop-gain points: `f_c`, phase margin, gain margin), the 21 result rows, the worst-case table and the same three row-7 DRAFT misses. This is the clean re-pin of the family: the DUT and testbench are unchanged since the superseded record — the two frozen netlists differ only in the PDK install path (volare → ciel) and the checkout-path comments — so with ngspice 46 → 47 and local → fleet also inside the comparison, the sky130 passive R/C models at `f6eeac7` move this filter's poles by nothing visible at 0.1 kHz / 0.1°, at the five transistor corners and at the load-bearing `ll`/`hh` passive-skew corners alike; no row's reading changes | #52, #297 |
  | `divider` | does the standalone programmable integer-N feedback divider (`design/divider/divider_intN.sch`, retimed to a dual-modulus /2-/3 prescaler front-end by issue #114) divide a fixed ~1.10 GHz ideal CLK — at or above the VCO's own characterized top free-running frequency — by N=25 (`NSEL[5:0]`=`011000`, the same modulus `sim/pll-lock` straps) cleanly across the full PVT corner matrix, turning `design/divider/DESIGN.md`'s informal, uncommitted "Issue #114" diagnostic table into a committed `sim/` evidence record. **Run and recorded**: `sim/divider/records/20260910-234943-ec91425.md` (45/45 PASS). **Re-qualified under open_pdks `f6eeac7` (#297)**: `sim/divider/records/20261130-070617-4154748.md` (45/45 PASS on the batch fleet, job `klt-sim-64e1c28c1118`; supersedes `20260910-234943-ec91425`, minted under `c6d73a3`). Every one of the 225 verdict and metric cells (locked, time-to-lock, f_out, duty) is identical to the superseded record's | #129, #297 |
  | `divider-n4` | sibling of `divider`, same DUT and open-loop method, straps N=4 (`NSEL[5:0]`=`000011`) at 250 MHz — the DRAFT modulus range's floor (spec/target-spec.md row 4) and the smallest modulus on the divider's even decode path. **Run and recorded**: `sim/divider-n4/records/20260911-091838-7d2f839.md` (full DR-003 45-point grid, 45/45 PASS). **Re-qualified under open_pdks `f6eeac7` (#297)**: `sim/divider-n4/records/20261130-072528-4154748.md` (45/45 PASS on the batch fleet, job `klt-sim-8e756a2f5c49`; supersedes `20260911-091838-7d2f839`, minted under `c6d73a3`). 222 of 225 verdict and metric cells are identical; the three that differ are `Time-to-lock` at ff/-40 °C/1.98 V (28.37 → 12.37 ns), ff/27 °C/1.80 V (28.42 → 12.42 ns) and sf/125 °C/1.80 V (28.52 → 12.52 ns) — each a move of exactly one 62.5 MHz output period (16.00 ns) in the lock detector's trigger instant, with f_out and duty unchanged at those points | #129, #131, #297 |
  | `divider-n64` | sibling of `divider`, same DUT and open-loop method, straps N=64 (`NSEL[5:0]`=`111111`) at 250 MHz — the DRAFT modulus range's ceiling and the largest modulus on the even decode path; N=64's long output period makes a full 45-point grid impractical in one pass (see the manifest's own `methodology_note`), so this campaign accumulated its coverage one process-corner row at a time. **Run and recorded — the full DR-003 45-point grid is now complete, 45/45 PASS, across seven append-only records**: `sim/divider-n64/records/20260911-074438-073b241.md` (issue #130 — the full `tt` process-corner row, 3 temps x 3 supplies, 9/9 PASS), `sim/divider-n64/records/20260911-101305-7d2f839.md` (issue #131 — tt/27 °C/1.80 V, 1/1 PASS; **adds no distinct point** — it independently reproduces a point the `tt` row already covers, and is retained under the append-only rule rather than counted as coverage), `sim/divider-n64/records/20260911-104400-7d2f839.md` (issue #131 — ss/125 °C, full local supply axis, 3/3 PASS; the first `ss` evidence here), `sim/divider-n64/records/20260911-125347-aa4478c.md` (issue #130 — the full `ff` process-corner row, 3 temps x 3 supplies, 9/9 PASS), `sim/divider-n64/records/20260911-160518-3b65794.md` (issue #130 — the `ss` row's remaining -40 °C/27 °C temperatures, 3 supplies each, 6/6 PASS, completing the `ss` row), `sim/divider-n64/records/20260911-171337-fbf217b.md` (issue #130 — the full `sf` process-corner row, 3 temps x 3 supplies, 9/9 PASS) and `sim/divider-n64/records/20260911-180406-071a336.md` (issue #130 — the full `fs` process-corner row, 3 temps x 3 supplies, 9/9 PASS, completing the grid). Their union is exactly the 45 distinct (corner, temperature, supply) points of the DR-003 grid, with no point missing and no FAIL row. No consolidating record superseded them before #297's re-qualification below: each is a real run of a real subset, and the append-only rule keeps all seven as written. See `design/divider/DESIGN.md`'s "The `sim/divider-n64` overlap" subsection for how the two campaigns' coverage is reconciled. **Re-qualified under open_pdks `f6eeac7` (#297)**, in the same per-row structure — five append-only records whose union is exactly the 45-point grid, 9/9 PASS each on the batch fleet: `sim/divider-n64/records/20261130-223503-420f4c3.md` (tt row, job `klt-sim-63f8317373d0`; supersedes `20260911-074438-073b241` and covers `20260911-101305-7d2f839`'s redundant tt/27 °C/1.80 V point), `sim/divider-n64/records/20261130-223507-420f4c3.md` (ff row, job `klt-sim-9c89668780f7`; supersedes `20260911-125347-aa4478c`), `sim/divider-n64/records/20261130-223511-420f4c3.md` (ss row, job `klt-sim-9bf15bd6f1c7`; supersedes `20260911-104400-7d2f839` and `20260911-160518-3b65794`), `sim/divider-n64/records/20261130-223515-420f4c3.md` (sf row, job `klt-sim-f70240ab31f0`; supersedes `20260911-171337-fbf217b`) and `sim/divider-n64/records/20261130-223519-420f4c3.md` (fs row, job `klt-sim-e0aba714729f`; supersedes `20260911-180406-071a336`); each record's own `Supersedes` line names the first record of its row, and a second is covered point-for-point by the same row. 40 of the 45 points are identical in every cell to the superseded records'; the five that moved are the lock detector's trigger instant — four by exactly one 256 ns output period (ff/-40 °C/1.98 V 268.4 → 12.38 ns, sf/125 °C/1.80 V 268.5 → 12.54 ns, sf/125 °C/1.98 V 12.46 → 268.5 ns, tt/27 °C/1.80 V 12.53 → 268.5 ns), and one at sf/27 °C/1.98 V where the superseded record's lock instant was 570.7 ps — before `RESETB` releases at 6 ns, a pre-reset glitch edge the lock detector accepted, which also tilted that record's reading to 3.891 MHz / 3.5 % — and this record locks at 268.5 ns and reads the 3.906 MHz / 3.1 % every other point reads. No verdict changes; the glitch edge is a lock-detector artifact, not a divider one (#649). Minted per row because the 45-point grid does not fit the fleet's 3600 s whole-job ceiling as one deck-list job (`klt-sim-835ed19034a3`, 45 decks at `--jobs 8`, `batch_job_timeout`, nothing recovered) and a `decks[]` request cannot be sharded; nine decks at once run in one wave of 172–205 s | #129, #130, #131, #297 |
  | `divider-n5` | sibling of `divider`, same DUT and open-loop method, straps N=5 (`NSEL[5:0]`=`000100`) at 250 MHz — the smallest *odd* modulus in the DRAFT range, exercising the divider's odd (one-/3-period) decode path the N=4/N=64 records do not. **Run and recorded**: `sim/divider-n5/records/20260911-095824-7d2f839.md` (tt/27 °C/1.80 V, 1/1 PASS) and `sim/divider-n5/records/20260911-100824-7d2f839.md` (ss/125 °C, default supply tolerance, 3/3 PASS) — together covering issue #129's two named corners. **Re-qualified under open_pdks `f6eeac7` (#297) as the campaign's first full 45-point grid**: `sim/divider-n5/records/20261130-081339-4154748.md` (45/45 PASS on the batch fleet, job `klt-sim-3585b5d80ebd`; supersedes `20260911-095824-7d2f839` and `20260911-100824-7d2f839`, both minted under `c6d73a3` — the record's own `Supersedes` line names the first; the second is covered by the same grid). At the four points the subset records cover, all 20 verdict and metric cells are identical | #129, #131, #297 |
  | `divider-n20` | sibling of `divider`, same DUT and open-loop method, straps N=20 (`NSEL[5:0]`=`010011`, N−1 = 19 per `design/divider/DESIGN.md`) at 250 MHz — the ratio of the proposed 25 MHz × 20 = 500 MHz interface (`docs/500mhz-stage-a-campaign-request.md`). **Prepared, unexecuted (issue #352): no record exists; its schematic has not been netlisted and nothing has been simulated.** The frequency-sweep half lives in `sim/divider-fmax/testbench/fmax-stage-a-500mhz.json`, a separate Stage A configuration with a mandatory 500 MHz probe that leaves `fmax.json` untouched. | #352, #333 |
  | `divider-n63` | sibling of `divider`, same DUT and open-loop method, straps N=63 (`NSEL[5:0]`=`111110`) at 250 MHz — the largest odd modulus in the DRAFT range; like `divider-n64`, its long output period makes a full grid impractical in one pass. **Run and recorded**: `sim/divider-n63/records/20260911-101042-7d2f839.md` (tt/27 °C/1.80 V, 1/1 PASS) and `sim/divider-n63/records/20260911-104153-7d2f839.md` (ss/125 °C, default supply tolerance, 3/3 PASS) — together covering issue #129's two named corners as a documented subset. Widening this campaign to the full 45-point grid was the *optional* half of issue #130 ("if convenient while touched") and had not been attempted before #297 — `divider-n64`, the other long-output-period sibling, absorbed that issue's whole compute budget and is now complete at 45/45. **Re-qualified under open_pdks `f6eeac7` (#297) as the campaign's first full 45-point grid**, minted per process-corner row like its sibling — five append-only records, 9/9 PASS each on the batch fleet: `sim/divider-n63/records/20261130-223523-420f4c3.md` (tt row, job `klt-sim-be52503f04c2`; supersedes `20260911-101042-7d2f839`), `sim/divider-n63/records/20261130-223527-420f4c3.md` (ss row, job `klt-sim-b35d8e9f6f30`; supersedes `20260911-104153-7d2f839`), `sim/divider-n63/records/20261130-223531-420f4c3.md` (ff row, job `klt-sim-d222cd8e916c`), `sim/divider-n63/records/20261130-223535-420f4c3.md` (sf row, job `klt-sim-e1bd13bfb7aa`) and `sim/divider-n63/records/20261130-223539-420f4c3.md` (fs row, job `klt-sim-6aeb6374f657`) — the last three the first records for their rows. At the four points the two `c6d73a3` subset records cover, all 20 verdict and metric cells are identical | #129, #130, #131, #297 |

  New campaigns add rows here as they are created; the list is descriptive,
  not a closed set.

- **`<record-id>`** — `<YYYYMMDD>-<HHMMSS>-<short-git-sha>` (UTC), this
  repo's `HEAD` when the run started. Re-runs mint a new `<record-id>`;
  nothing under `records/` is ever edited in place. If the tree was dirty at
  run time, the record's **Environment provenance** field says so.

- **`<corner-id>`** — the naming convention depends on what mode produced the
  record, but both share the same `corners/<record-id>/` directory:
  - **PVT points**: `<corner>_<temp>c_<supply>v`, e.g. `ss_-40c_1.62v.log`,
    `tt_27c_1.80v.log`. Supply is written to two decimals.
  - **Monte Carlo trials** (`--mc`, see `sim/harness/README.md`'s Monte Carlo
    section): `mc<trial>_seed<seed>_<lib-corner>_<temp>c_<supply>v`, e.g.
    `mc001_seed1_tt_mm_27c_1.80v.log`. `<lib-corner>` is the `.lib` section
    actually netlisted against (the corner, with `_mm` appended when
    mismatch sampling is enabled).

- **`testbench/`** is not versioned per record — it holds the current
  testbench manifest/schematic used to generate records. A testbench change
  that could affect comparability across records is noted in the next
  record's summary.

## Default corner matrix

Unless a record states otherwise, a result is swept over the grid its own
`tb.json` manifest declares — see `sim/harness/README.md`. `sim/pdk.json`
pins the process-corner names the installed sky130 PDK actually defines
`.lib` sections for (`tt`, `ss`, `ff`, `sf`, `fs`, plus the passive-only `ll`/
`hh` axis); a manifest's `process_corners` must be a subset of that list.

The supply flavor and supply range are settled by ratified rows 0 and 1 of
[`spec/target-spec.md`](../spec/target-spec.md) (`DR-001`, `DR-002`), and rows
19 and 20 (`DR-003`) settle the process-corner and temperature grid; the spec
is the authority for current row status. Historically this README was written
while those rows were still proposed, and the bootstrap-era campaigns
(`pdk-smoke`) keep the plumbing claim they were minted with. The harness never
reads `spec/target-spec.md` itself: the corner matrix comes from each
manifest, and the default per-point criterion is "did the simulator complete
this point". A manifest may additionally declare a measurement bound for a
**ratified** row and gate its verdict on it (`measure.jitter.gate_on_bound`,
see `sim/harness/README.md`); a manifest's `supply_nominal`/`supply_tolerance`
are otherwise that testbench's own bias, and a record cites the ratifying
`DR-NNN` for any bound it applies.

Any subset of a manifest's default grid (fewer temperatures, one supply, a
single process corner) is allowed **only** with an in-record justification —
`sim/run_corners.py`'s `--subset-reason` flag is mandatory whenever a
`--corners`/`--temps`/`--supply-tol` override is combined with `--write`, and
its text becomes part of the record. "The sim was slow" is not a
justification; "fast selftest pass proving the harness runs, not a design
claim — see sim/pdk-smoke/records/<id>.md for the full grid" is.

## Interrupted and parallel runs

A campaign's cost is set by its manifest, and some are large: a single
`sim/pll-lock` point runs a 100 us transient with a 3 h `timeout_s`, so its
45-point grid is days of wall clock (issue #133). Two execution-model flags
make such a campaign tractable. Neither changes what a point measures — the
same manifest, the same netlist, the same per-point criterion, the same
record schema — they change only *when* points run and *what survives* an
interruption.

```sh
# Run 8 points at a time instead of one (one ngspice process each).
python3 sim/run_corners.py pll-lock --jobs 8

# ...that run was killed at point 31/45. Finish it, don't restart it:
python3 sim/run_corners.py pll-lock --jobs 8 --resume 20260911-071500-730c24b
```

- **`--jobs N` / `-j N`** (default `1`, i.e. today's serial behaviour) runs
  `N` points (or Monte Carlo trials) concurrently. Points are independent:
  each patches its own copy of the netlisted DUT and runs its own `ngspice
  -b` process, writing only files named after its own `<corner-id>`. The
  record's rows stay in the manifest's point order regardless of which point
  finishes first.

  `N` shares one host. Keep it at or below the free core count: a point
  already close to its manifest's `timeout_s` budget can be pushed past it by
  contention, and that is recorded as a failed point exactly as in a serial
  run. The default stays `1` so no existing invocation changes behaviour.

- **`--resume <record-id>`** finishes an interrupted run instead of
  restarting it. Every completed point is persisted, the instant it
  completes, to `checkpoint.json` in the run's working directory (see
  `--stage-dir` below for where that is); a resume reloads those and runs only
  the points that are missing. The run prints its record id at the start
  (`record id ... -- an interrupted run can be resumed with --resume ...`) so
  it is available before the run finishes.

  A resume is **refused** — loudly, with no record written — if the testbench
  manifest, the netlisted DUT, the resolved PDK build, the run mode, the
  executor or the requested point list (exact values, not the rounded ids)
  differ from what the checkpoint was written against.
  Splicing two different campaigns into one record is exactly what the
  append-only rule below exists to prevent, so the harness will not do it
  even when asked.

- **`--executor {local,batch}`** (default `local`, i.e. today's behaviour)
  selects *where* each point's `ngspice -b` process runs: on this host, or
  on the Spot batch fleet through `klt sim` (`cp`, transient `measure`, `ac`
  and bare-analysis plumbing manifests). `remote` (the SSH-fleet executor of #146) was retired in #425.
  Like
  the two flags above it is execution-model only — the netlist, the
  per-point criterion, the measurement reducer and the record schema are the
  same code either way, and a `local` record is byte-for-byte the record it
  would have been before the seam existed.

  A `batch` request never falls back to local: a refused or failed submit
  fails the run and writes no record. Full contract:
  `sim/harness/README.md` → "Where a unit runs"; the retired local/remote
  comparison fixture is noted in `sim/executor-equivalence/`.

- **`--stage-dir DIR`** (or `$SKY130_PLL_SIM_SCRATCH`; `--no-stage` to opt
  out) puts a campaign's *working* files — per-point netlists, logs, waveform
  dumps and the checkpoint — under a root outside every checkout while it
  runs, instead of the git-ignored scratch tree
  `sim/build/<slug>/<record-id>/` a run otherwise works in.
  **This is automatic when the checkout is a linked git worktree**,
  because a worktree is a directory another process can remove mid-campaign:
  issue #212 records a 4 h 26 min Monte Carlo campaign destroyed exactly that
  way, checkpoint included. A staged campaign survives its checkout — from any
  other checkout, `--resume <record-id>` finds it (the staging path depends on
  the slug and record id only), reloads every completed point and simulates
  only the rest.

  Like the three flags above, this is execution-model only: the record, its
  text, and the set and contents of the artifacts stored for it are identical
  either way — the evidence bytes go to the artifact store when the record is
  written (DR-012) in both cases, and neither copies anything into the
  checkout. Details: `sim/harness/README.md` → "Staging a campaign's work
  outside the checkout".

The checkpoint is **run state, not evidence**: it is deleted the moment the
record is written, and — when it is written in the tree at all — it is
gitignored (`sim/*/corners/**/checkpoint.json`) so it can never land in the
committed record trail. A checkpoint that still exists therefore means exactly
one thing: *that record id's run was interrupted and has no record*. Either
resume it, or delete it to run that record id from scratch.

This preserves the append-only contract in both directions: a run produces
**one complete record with every requested point, or no record at all** —
never a record silently missing points, and never one counting a point twice.

### Buffered-CLK campaigns on the batch route (DR-008)

DR-008's five campaigns are transient `measure` manifests, and `--executor
batch` carries each of them: a PVT point ships as one `decks[]` entry (its
patched deck — the manifest-owned `tran` window plus its `wrdata` dumps), the
declared outputs are `<corner_id>-pointNNN.raw` (one for `clk-output`, six for
`vco-buffered`'s VCTRL sweep, one each for `pll-lock`, `pll-lock-1mhz` and
`pll-lock-25mhz`), and the returned dumps are reduced by the unchanged
`sim/harness/measure.py`. The pin campaign measures duty, edge times and
output levels. All three closed-loop campaigns measure lock. Only `pll-lock`
declares `measure.jitter` and can report row-9 RMS period jitter from enough
post-lock cycles. Even a locked `pll-lock-1mhz` or `pll-lock-25mhz` point
leaves that comparison open for #232 because both manifests omit the measurement.
`sim/tests/test_measure_batch.py` pins the batch request shape for all five
without a PDK. Four of the five campaigns have run (2026-12-07, issue #232),
each as one request and one job: the 45-point `clk-output` grid
(`sim/clk-output/records/20261207-155848-e6f8af5.md`), the 45-point
`vco-buffered` grid (`sim/vco-buffered/records/20261207-160457-098408e.md`)
and the nominal-point 3 µs runs of `pll-lock-25mhz`
(`records/20261207-161157-a7dd093.md`) and `pll-lock-1mhz`
(`sim/pll-lock-1mhz/records/20261207-161331-a7dd093.md`). The one-point
proof that first ran a loaded-pin deck end to end for #761 is
`sim/clk-output/records/20261206-232850-cf885c8.md` (duty 50.4 %, V_OH
1.786 V, V_OL 348.5 µV, 10–90 % edges of 541.3 / 355.3 ps, inside the DRAFT
rows 14 and 15 bounds), since superseded by the grid.

```sh
# Loaded CLK pin and the buffered half of the paired VCO sweep: each grid is
# one request, one job. --jobs 2 is the pool the records were minted at (see
# the pool-width bullet below).
python3 sim/run_corners.py clk-output --executor batch --jobs 2
python3 sim/run_corners.py vco-buffered --executor batch --jobs 2

# The 3 us closed-loop runs at the nominal point, the 1 pF load on CLK
python3 sim/run_corners.py pll-lock-25mhz --executor batch \
  --corners tt --temps 27 --supply-tol 0 --subset-reason "<why this subset>"
python3 sim/run_corners.py pll-lock-1mhz --executor batch \
  --corners tt --temps 27 --supply-tol 0 --subset-reason "<why this subset>"

# The full-window pll-lock campaign selects simxlong: one fleet job per point,
# one after another, into one record. Drop the overrides for the 45-point grid.
# The dispatching klt must accept that name -- it does from 0.10.19.dev385 on,
# and the harness refuses an older client before submitting.
python3 sim/run_corners.py pll-lock --executor batch \
  --corners tt --temps 27 --supply-tol 0 --subset-reason "<why this subset>"
```

- **Pass `--executor batch` explicitly.** A `measure` manifest is not
  auto-routed on a `KLT_SIM_BACKEND=batch` host (issue #366): without the
  flag these grids run `ngspice` on the submitting host. With it, a refused or
  failed submit fails the run and writes no record — there is no local
  fallback — and the harness passes `--wait-for-capacity 600` on every submit.
  The schematic is netlisted once on the submitting host through `klt netlist`
  (xschem 3.4.7 for the proof record); the decks run on the fleet against the
  fleet image's models, and the record says so and carries the job id.
- **What must fit the ceiling.** With a pool of `w` effective workers,
  `ceil(n_decks / w) × longest_deck_time` bounds the time spent executing
  decks. Budget job overhead as well when comparing with the whole-job ceiling.
  `--jobs 8` requests eight workers. With the two workers reported by the
  fleet (`environment.max_workers`), budget up to 23 longest-deck times for
  45 decks. Separately, klt warns when its serial timeout bound
  (`n_decks × timeout_s + 120 s`) exceeds the ceiling. The warning allows
  submission, and the fleet enforces the ceiling on actual job wall time.

  | Manifest | Full grid | Deck on the fleet | Profile | Single-deck bound |
  |---|---|---|---|---|
  | `clk-output` | 45 decks, 1 dump each | 4.4–5.0 s: 4.4–4.5 s at tt/27 °C/1.80 V (both proof jobs), 5.0 s longest across the grid (job `klt-sim-0c4efb56e690`) | `simlong`, 7200 s | 3720 s |
  | `vco-buffered` | 45 decks, 6 dumps each | 9.0 s longest across the grid (job `klt-sim-264885e46a48`) | `simlong`, 7200 s | 3720 s |
  | `pll-lock-1mhz`, `pll-lock-25mhz` | 45 decks, 1 dump each | 31 s / 40 s at the nominal point (issue #303), 22.4 s / 27.2 s re-measured (jobs `klt-sim-3203c0e9109b`, `klt-sim-fd3373b593ae`); 28–582 s across the 25 MHz grid under the unconstrained start, 23.7–29.3 s (26.5 s nominal) across it under `DR-005`'s cold start | `sim`, 3600 s | 1920 s |
  | `pll-lock` | 45 decks, 1 dump each | 6578.4 s for the 100 us window at tt/27 °C/1.80 V from the DR-005 cold start (job `klt-sim-4dff3f358a46`, 65.8 s/us); the slow corners are unmeasured | `simxlong`, 14400 s; one point per job, 46 % used at the nominal point | 172,920 s |

  At the measured deck, 45 `clk-output` decks are about 200 s of engine time;
  the job ran 120 s on the fleet at pool 2 (189 s from submit to record), and
  `vco-buffered`'s 45 six-transient decks 146 s (215 s end to end), 9.0 s the
  longest of them.
  The 25 MHz 3 us grid took 2678 s of wall time for 45 decks on two workers,
  leaving 922 s of headroom on `sim`; from `DR-005`'s cold start (the grid's
   manifest since #633, where no ring wakes inside 3 us) the same 45 decks
   took 1192 s on the one worker the job was given, 1176 s of it engine time.
- **Profile.** `clk-output` and `vco-buffered` opt into `simlong` through
  their manifests' `batch_image_profile`: each carries a 3600 s per-point
  budget, and that budget plus klt's 120 s job overhead is over the default
  `sim` ceiling. The superseded proof record `20261206-231056-4012529` was
  submitted that way and carries klt's warning in its stored `stderr.log`.
  `pll-lock-1mhz` and `pll-lock-25mhz` stay on the default `sim` profile;
  `pll-lock` selects `simxlong` (below).
- **The full-window `pll-lock` point selects `simxlong` (#629).** A 100 us
  point is one unsplit transient; the warm 1 us smoke's 83 s/us put it near
  1.9 h, and the cold start was expected to cost more: the six 50 us
  cold-start decks of job `klt-sim-5849d2befba1` did not finish inside
  7200 s. Measured 2027-01-02 at the nominal point (#897): the `tt`/27 °C/
  1.80 V deck from DR-005's cold start ran in **6578.4 s** on an
  `m6i.4xlarge` spot under the 14400 s profile (job `klt-sim-4dff3f358a46`,
  after one launch the fleet refused for capacity) and fits with 7822 s to
  spare -- `sim/pll-lock/records/20270102-134925-0619027.md`: locked at
  29.33 us, 250.1 MHz, 50.5 % duty, 0.402 % RMS period jitter, PASS. A
  declared one-point subset that supersedes nothing; the other 44 points,
  the slow corners especially, are unmeasured under this profile. The route
  also needs a `klt` that accepts the name: that landed in klayout-tools
  PR 12630 (closing klayout-tools#10889) and is in `klt
  0.10.19.dev385+gcd702798191d`; the harness refuses an older client before
  submitting. The harness submits **each point as its own job**, in turn,
  and checkpoints it before the next, so the 14400 s ceiling bounds one point
  and not the grid. After an interruption or a fleet timeout, `--resume
  <record-id>` reruns only the points without a result. If a job was still
  outstanding, collect it first with `--resume <record-id> --attach <job-id>`,
  which launches nothing. The record names the job behind each point
  (`sim/harness/README.md` → "The four-hour route"). The ceiling test in
  `sim/tests/test_measure_batch.py` checks that `pll-lock` selects
  `simxlong` and that its declared single-deck bound of 172,920 s still
  exceeds that ceiling. The two 3 us runs use the default `sim`
  profile.
- **Records.** Each command above mints an append-only record. A nominal-only
  run is a declared subset (its `--subset-reason` is part of the record) and
  is its own matrix: never give it `--supersedes` naming a full-grid record,
  because `--supersedes` marks the named record superseded in the rollup.
  The re-run guard refuses a repeat of an already-recorded claim, matrix,
  netlist and analysis until `--supersedes` names that record. How the four
  records of 2026-12-07 were minted, and why:
  - the `clk-output` grid supersedes the one-point proof
    `20261206-232850-cf885c8` (itself superseding `20261206-231056-4012529`),
    since it re-measures that point on the same deck, profile and reducer;
  - `vco-buffered` is that campaign's first record;
  - `pll-lock-1mhz` at the nominal point supersedes the campaign's one
    earlier buffered record there, `20261104-193837-d1e79d4` (itself
    superseding the pre-buffer `20260904-152129-f00ce3e`), because the two
    share claim, point, analysis and DUT netlist (xschem's path comments
    aside) — a re-measurement, so the older one leaves the rollup;
  - `pll-lock-25mhz` at the nominal point supersedes nothing: its point is
    covered by the full grid `20261130-072528-4154748` (which supersedes the
    earlier nominal record `20261104-194108-d1e79d4`), and a subset must not
    retire a grid.

  All three buffered closed-loop records of the nominal point (the two above
  and the grid's row) read **no oscillation** within the 3 µs window. The
  25 MHz grid row started from `DR-005`'s discharged cold start, which
  outlasts that window; the 1 MHz and 25 MHz subset records were minted
  without `measure.ic` cards, from ngspice's unconstrained DC operating
  point, so for them the record shows the observed no-oscillation result
  under that start and no more. For the paired reads against the pre-buffer
  design, the baselines are `20260904-152129-f00ce3e` at 1 MHz and
  `20260904-152213-f00ce3e` at 25 MHz; each pair spans different PDK pins
  (the baselines are `c6d73a3`) and reads the same either way. For the VCO
  comparison, read the `vco-buffered` grid alongside the separate unbuffered
  campaign's baseline, `sim/vco/records/20260904-163130-f3ae976.md` (named
  as the comparison record in the buffered manifest's claim), with the
  same-pin unbuffered record `20261130-070036-4154748` as the control for
  the re-pin; the paired read is `sim/vco-buffered/README.md`.
  Regenerate `measurements/report.md` when a record lands
  (`measurements/README.md`).
- **Pool width, and a request that never returned (2026-12-07).** The four
  records above were minted at `--jobs 2`, the pool every request has run on
  when measured. The `--jobs 8` form was tried first on the 45-deck
  `clk-output` grid and never returned: job `klt-sim-2a7b783e3da5`
  (`m7i.4xlarge` spot) went stale 14 s into `executing` and stayed so for
  26 min, while its decks take 4–5 s each. It was cancelled with
  `klt sim --cancel`, which also warned it could not terminate the instance.
  The identical request at `--jobs 2` then ran all 45 decks. One instance
  against the requested pool width — not attributed, so `--jobs 8` is
  neither cleared nor blamed.
- **Returned trees are read from the `-o` this harness passes.** Since
  `schema_version` 4 (klayout-tools#9226) a deck-list report's `outdir` is a
  `{path, scope}` object that names no path for a directory outside the
  request's checkout, so `sim/harness/cp_klt.py` no longer reads it: the
  first full `clk-output` job (`klt-sim-fdf9c7121149`, 45/45 units pass)
  came back and the harness crashed on it, minting no record.
  `sim/tests/test_measure_batch.py` and `sim/tests/test_cp_klt.py` pin the
  ingest for every shape a client has emitted.

## Monte Carlo evidence

`sim/run_corners.py <slug> --mc` (issue #20) runs a statistical-variation
campaign instead of a PVT sweep: many trials at one fixed PVT point, each
sampling sky130's own `MC_MM_SWITCH`/`MC_PR_SWITCH`-gated device variation
with a distinct ngspice RNG seed — see `sim/harness/README.md`'s Monte Carlo
section for the manifest schema and sampling mechanism. Records land in the
same `records/<record-id>.md` / `netlist-snapshots/<record-id>.spice` /
`corners/<record-id>/` tree a PVT record uses (same append-only/retention
rules apply); `sim/harness/report.render_mc` renders a trial table and the
campaign's sampling configuration (base corner, temperature, supply, which
switches were on, trial count and seed range) in place of the PVT per-point
matrix.

**What an `--mc` record supports depends on its manifest, not on the run
mode.** There are exactly two kinds:

- A manifest that **measures nothing** (e.g. `pdk-smoke`'s) yields a harness
  plumbing check — "does the sky130 statistical-sampling mechanism run this
  DUT to completion, seed by seed, with each seed producing a distinct draw?"
  — and nothing more. Its table is `Trial | Seed | Verdict | Detail`.
- A manifest that also declares a `measure` block (e.g. `pll-lock-mc`'s) is
  reduced per trial by exactly the extractor a PVT point of that manifest
  would use, so each trial reports the measured quantities (frequency, duty
  cycle, time-to-lock, period jitter) and a manifest-stated bound a draw
  misses fails that trial. See `sim/harness/README.md`'s Monte Carlo section
  → "Per-trial criterion".

Of `spec/target-spec.md`'s statistical-shaped rows, **row 9 (period jitter) was
ratified by `DR-006`** (#151) — ≤ 1.0 % of the output period, RMS, at `CLK`
in lock — while `DR-006` explicitly left reference spur (row 10) and supply
sensitivity (row 13) DRAFT; the spec carries each row's current status. Row 9's extractor landed with #158 (`measure.period_jitter`, wired in
through the manifest's `measure.jitter` block) and the first campaign to use it
is **`pll-lock-mc`** (#20) — the statistical half of the verification `DR-006`
names for that row, a local-mismatch + process draw population at one fixed PVT
point.

`sim/pll-lock-mc/records/20260924-222341-a9375a5.md` is that first record
(historical: later superseded, as described below), and **it recorded a miss**: of 5 draws at `tt`/125 °C/1.80 V, 3 lock (at 26.32,
38.68 and 48.88 µs) and all 3 measure period jitter *above* the ratified
1.0 % bound — 1.584 %, 1.851 % and 3.073 % RMS. Per `CLAUDE.md` a result that
misses the spec is recorded as a miss; the bound is not relaxed to make it
pass, and `DR-006` stands as written.

Two limits of that record a reader is owed, both argued in the manifest's own
`monte_carlo.methodology_note` rather than left implicit:

- Its **50 µs window** is shorter than row 8's 100 µs cold-start budget, so a
  draw that would lock later is recorded as "no lock within 50 µs" — a limit of
  the window, not a row-8 verdict. Two of the five draws land there.
- The **200 ps dump grid** puts a quantization floor under any jitter figure.
  `measure.py` `linearize`s `v(CLK)` onto the transient's own `tran_step` grid
  before dumping, so each interpolated edge carries a grid error and each
  period inherits it from both ends, against a bound that is 1.0 % of a 4 ns
  period (40 ps). That error is independent per edge and adds in quadrature, so
  it can only *inflate* the measured number: a measured pass is conservative,
  and a measured miss has to be read against the floor's size.

  **That floor is now measured** (`sim/jitter-floor`, issue #178) rather than
  left unquantified, and it did not need a finer-grid re-run of the campaign to
  get at: a null control — an ideal source of exactly constant period, pushed
  through the identical reducer at the identical grid — puts a number on it for
  the price of a 60-second run. It is not one number but a family, and its two
  ends bracket the question:
  **0.000 %** for an edge the grid resolves (five grid steps), and
  **0.381 % / 0.720 % / 2.371 %** for an edge it cannot (a tenth of a step) at
  the three periods this record's locked draws measured.
  Restated against that family with the grid's share alone removed in
  quadrature, all three figures still miss the 1.0 % bound, and trial 5 still
  misses it under the most pessimistic floor arithmetic allows at this grid
  (`tran_step/2`, 100 ps) — **so the recorded miss is not an artefact of the
  dump grid alone**. (The committed `restatement.md` is of the *current*
  record since issue #636 — see below; hand
  `sim/pll-lock-mc/analysis/jitter_floor.py` the superseded record to restate
  it, which also removes the integrator's share, the floor the next bullet
  is about.) What the null control cannot settle is stated there too, and
  tracked: the floor a signal
  with *real* jitter carries is a different-phase quantity (#185), and
  which end of the family the DUT's own `CLK` sits at needs its transition time
  measured (#186).

  **The first of those two is now measured as well** (`sim/jitter-calibration`,
  issue #185): the same shape of control with a *known, exactly specified,
  nonzero* injected jitter instead of zero, so what comes back out is a
  calibration curve rather than a floor. Its finding is that the difference is
  real and its sign is not what a reader would assume — at this period the null
  control's walk-phase floor (2.371 %, 92.9 ps) is the **larger** of the two
  bounds, and the floor a signal carries moves *down* toward the
  uniformly-spread-phase figure (81.6 ps) as its own jitter grows relative to
  the grid step, so correcting a jittering signal with a null-control floor
  over-corrects it. **The restatement above reads that campaign's records, but
  only for period coverage, and declines to apply its curve** (issue #193): the
  calibration family ran at one nominal period, trial 5's, and the two draws
  (trials 2, 3) that still carry a residual ambiguity after the null-control
  floor ran at different periods it has never visited, so applying it there
  would extrapolate across periods on a quantity the calibration document
  itself says does not transfer by assumption. Issue #197 tracks the run that
  would close that gap. `sim/harness/measure.py`'s jitter docstring records
  what grid a defensible row-9 figure requires, so a future campaign does not
  re-derive it: resolve the edge (`tran_step` ≤ half the measured node's
  transition time), or bound the floor unconditionally at `0.5 * tran_step` —
  20 ps for a floor inside a quarter of row 9's 40 ps budget, against the
  100 ps a 200 ps grid allows.

- **The dump grid was not the only floor: ngspice's integrator is a second,
  and at this campaign's first settings it alone exceeds the bound**
  (`sim/integrator-floor`, issue #202). Every null control above has an ideal
  *source* as its DUT, whose edges sit on the source's own breakpoints; a
  free-running ring's edges are placed by the timestep controller instead, so
  its truncation error is a floor those controls cannot show. Run on
  `design/vco`'s own ring, open loop at this campaign's operating point (true
  period jitter zero by construction), the reducer reports **1.543 %** at the
  settings `20260924-222341-a9375a5` ran under (ngspice defaults, 200 ps grid),
  **0.658 %** with `.options reltol=1e-4` alone, and **0.005 %** with that plus
  a 20 ps dump grid (TMAX held at 200 ps, so the integration is unchanged). The
  first figure is larger than row 9's whole budget for a DUT that has no
  jitter at all, so the first record's three misses cannot be read as design
  misses, and the jitter-floor restatement above — which removes only the
  grid's share — does not settle them either. The manifest now declares
  `measure.options` and `measure.tran_max_step` (the two knobs
  `sim/harness/measure.py` gained for this; see its "The integrator's tolerance
  puts a second floor under this figure"), and the campaign's re-run under them
  — same five seeds, same window, same lock criterion, same ratified 1.0 %
  bound — is the record that supersedes the first:
  `sim/pll-lock-mc/records/20260925-224917-3a2dd6e.md`, **5/5 draws lock and
  5/5 meet row 9** (0.554–0.717 % RMS).

  **The floor at those settings is measured too** (issue #636): `sim/jitter-floor`'s
  20 ps family puts the dump grid's share at **0.216 %** of the period at its
  largest (an edge the grid cannot resolve) and `sim/integrator-floor`'s variant G
  the integrator's at **0.005 %**, both at this record's own cards. Removed
  together in quadrature, the five figures become 0.510–0.684 % — every draw
  inside row 9 with and without the floor, under every floor model considered —
  so **the 5/5 pass is not an artefact of the measurement either**. The committed
  `sim/pll-lock-mc/analysis/jitter-floor/restatement.md` is this record's
  restatement; `sim/pll-lock-mc/analysis/README.md` § "The measurement floor,
  quantified" carries the table.

Row 9's **deterministic** axis — a jitter column across the ratified
rows 19 × 20 × 1 PVT grid — is declared by `pll-lock`'s manifest
([`pll-lock/testbench/tb.json`](pll-lock/testbench/tb.json), `measure.jitter`,
gated on the ratified bound). Manifest support is not evidence: the committed
[`pll-lock/records/`](pll-lock/records/) predate the manifest's current
settings, and `pll-lock`'s row above says that the full-grid re-run at those
settings is still owed. Do not infer that full-grid jitter evidence exists, or
that it meets row 9, from the manifest; read the records themselves, and
[`measurements/report.md`](../measurements/report.md) for how they roll up.

## Summary record format

Each run produces one `records/<record-id>.md` file (see `sim/harness/
report.py`) with these mandatory fields:

- **Record ID** — matches the filename and the corresponding
  `netlist-snapshots/`/`corners/` subdirectory.
- **Claim** — what this record substantiates, taken from the manifest's own
  `claim` field. A record's claim is limited to what its method supports: a
  plumbing or design-input claim for most campaigns, and a verdict against a
  `spec/target-spec.md` bound only where the manifest states a bound for a
  **ratified** row. Evidence toward a DRAFT row is never a verdict on it.
- **Spec row(s)** — which `spec/target-spec.md` row(s) this record supplies
  evidence *toward*, taken from the manifest's own **required** `spec_rows`
  field, or the literal `none -- <why>` when the experiment measures no spec
  row (its `spec_rows_note`). This is the citation `measurements/aggregate.py`
  rolls the characterization report up on; making it a manifest field rather
  than something an author remembers per record is why it is now present on
  every record by construction (issue #152 — see `measurements/README.md`).
  `sim/run_corners.py` refuses to run an experiment whose manifest omits it,
  before resolving the PDK or simulating a point. **Citing a row is not
  claiming it**: rows stay DRAFT until a decision record ratifies them, and a
  record states a verdict on a row only against a bound that row's ratified
  decision record supplies. Ratified criteria, DRAFT evidence and signoff
  completion are three different things: a record meeting a ratified bound
  does not clear a signoff item, which is graded only by
  [`signoff/tier-report.json`](../signoff/tier-report.json); the spec is
  [`spec/target-spec.md`](../spec/target-spec.md), and the row-by-row rollup of
  records is [`measurements/report.md`](../measurements/report.md).
- **Netlist provenance** — schematic path plus the SHA-256 of the frozen
  `netlist-snapshots/<record-id>.spice`.
- **Environment provenance** — PDK variant + pinned open_pdks hash, model
  library file, ngspice/xschem versions, this repo's git commit and whether
  the tree was dirty, host OS/arch. "Dirty" means *the code that produced
  this evidence differed from the named commit*: the record's own outputs
  (its corner logs, its netlist snapshot, the record file itself) are
  excluded from that check, since a run always creates them and counting
  them would mark every record dirty. An uncommitted edit to the harness or
  to the testbench does still mark it dirty.

  The recorded commit is the branch commit the run happened at, and a rebase
  or a squash-merge rewrites that hash — so a record written before its PR
  merged names a commit that no longer exists on `main`. Regenerate the
  record when that is cheap; otherwise read the recorded hash as "the tree
  this ran against", and rely on the fields that survive history rewriting
  for exact reproduction: the pinned PDK build, the tool versions, and the
  netlist snapshot's SHA-256.
- **Corner matrix run** — the explicit (process corner, temperature, supply)
  points actually executed, and whether it is a declared subset of the
  manifest's default grid. A measurement record also carries an
  **Analysis identity** line in this block: the canonical form of the
  injected analysis (the `.options` card, the `tran` card, each swept
  point's values; the search grid for an Fmax record). It is what the
  re-run guard (`sim/harness/records_guard.py`, issue #503) keys on, so a
  committed record states exactly the analysis its key names -- records
  minted before the line existed are recovered from their own rendered
  text.
- **Methodology / criteria / limitations** — the pass/fail criterion applied
  per point, and any known gap in what the record can support.
- **Result** — per-point pass/fail table plus an overall verdict.
- **Links** — testbench, netlist snapshot, raw per-point logs.
- **Timestamp / author** — UTC creation time and who (human or agent) ran it.
- **Supersedes** (optional) — the prior `<record-id>` this record supersedes,
  or a comma-separated list of them when it supersedes several (see "Status /
  supersession language" below).

### Status / supersession language

A record's standing is **`current`** or **`superseded by <record-id>`**,
derived rather than stored: `Status` is not itself a record field. The
superseding record carries **Supersedes**; the superseded record is never
edited to add a back-reference — read forward to find what superseded it.

**One record may supersede several** (issue #686). A campaign that
accumulated its coverage across several records — `divider-n64`'s
per-process-corner rows, for instance — and was then re-measured by one
record has every one of them absorbed, so `**Supersedes**` holds a
comma-separated list of record ids: `--supersedes A, B` on
`run_corners.py` / `run_fmax.py`, rendered by `report.py` as
`- **Supersedes**: A, B` (a single id stays bare, as every earlier record
has it). The single-id rules apply per id:

- `records_guard` refuses the write if **any** named id is not a record in
  that `records/` dir, and a token that is not a record id is refused
  outright — a silently dropped id would leave a re-measured record current
  in the rollup, which is the gap this closes. Whitespace around an id and a
  trailing comma are tolerated; a repeated id counts once.
- `measurements/aggregate.py` reads every id and marks each named record
  superseded. A one-id record behaves exactly as before the list existed.
- A committed record whose `**Supersedes**` names itself is refused as the
  malformed chain it is (the smallest cycle); the aggregator, for its part,
  never lets a record supersede itself.
- The list is the one line. A backticked id may carry prose after its
  closing backtick (`vco`'s widening note); that prose ends the list, so a
  comma inside it is not a separator.

**Documented residual (issue #686).** Three divider-family records minted
under `c6d73a3` were re-measured point-for-point by the `f6eeac7`
re-qualification (#297) yet stay **current**: the superseding records were
minted while a `**Supersedes**` line could hold one id, and a record is never
edited to add one.

| Record | Points | Re-measured by |
|---|---|---|
| `sim/divider-n5/records/20260911-100824-7d2f839.md` | 3 (ss/125 °C × 3 supplies) | `20261130-081339-4154748` (names `…095824-7d2f839`) |
| `sim/divider-n64/records/20260911-101305-7d2f839.md` | 1 (tt/27 °C/1.80 V) | `20261130-223503-420f4c3` (names `…074438-073b241`) |
| `sim/divider-n64/records/20260911-160518-3b65794.md` | 6 (ss row, −40/27 °C) | `20261130-223511-420f4c3` (names `…104400-7d2f839`) |

The `f6eeac7` records are the authoritative re-measurement — the campaign
rows above say so, and the cell-by-cell comparison is issue #686's table.
The rollup counts the three as current until records naming them are minted,
which is a re-run, never a retroactive edit.

## Append-only rule

`records/*.md`, `netlist-snapshots/*.spice`, `corners/<record-id>/*` and
`manifests/artifacts/*.manifest.json` are written once and never edited or
deleted after creation, even to fix a typo. (For a run minted after DR-012
the last of these replaces the two middle ones; see "Retention policy".)
A correction is a new record naming the record or records it supersedes.
Only `testbench/` and this README are mutable.

This is why a record minted before the **Spec row(s)** field existed was not
retro-fitted with one when issue #152 introduced it: back-filling the
citation into 20-odd committed records would have been exactly the in-place
edit this rule forbids. Those records' spec-row mapping lives in their
experiment's `testbench/tb.json` instead — mutable by the sentence above —
and `measurements/aggregate.py` resolves it from there, saying so in the
report. Every record minted from here on carries the field itself.

When committing a new summary record, regenerate the
[measurement report](../measurements/README.md) with
`python3 measurements/aggregate.py --out measurements/report.md` and run
`python3 -m unittest discover -s measurements/tests`. Follow the
[item 8 signoff instructions](../signoff/README.md#item-8-met-analog-partition-only-and-what-it-does-and-does-not-say)
to re-pin the report and re-render the signoff verdict.

One deliberate non-exception: `corners/<record-id>/checkpoint.json` (see
"Interrupted and parallel runs" above) is transient run state that is
rewritten as a run progresses and deleted when the record is written. It is
gitignored and is never part of the committed evidence trail, so the rule
above — which governs committed evidence — is unaffected.

## Retention policy

Changed by [DR-012](../spec/decision-records/DR-012-evidence-bytes-in-artifact-store.md).
Records minted **before** DR-012 committed their raw bytes, and those files
stay in git exactly as they are: history is not rewritten and no existing
record is edited. For a run minted **after** DR-012:

| Artifact | Where | Why |
|---|---|---|
| Summary record (`records/<id>.md`) | **Committed** | the citable evidence object; ends with a "Stored evidence" table naming every stored object by sha256 |
| Manifest (`manifests/artifacts/<bench>-<id>.manifest.json`) | **Committed** | names each stored object by sha256 and size; no storage location (see `manifests/README.md`) |
| Frozen netlist snapshot (`netlist-snapshots/<id>.spice`) | **Artifact store** | the record's claim is meaningless without the exact DUT, so the manifest pins it |
| Raw per-point ngspice logs (`corners/<id>/*.log`) | **Artifact store** | the primary evidence the pass/fail table was read from |
| Per-point patched netlists (`corners/<id>/*.spice`) | **Artifact store** | reproduces exactly what ngspice ran at that point |
| Full waveform rawfiles (`.raw`) | **No, not stored** | regenerable from the frozen netlist + logged environment |

The record keeps citing the logical paths `sim/<slug>/corners/<id>/...` and
`sim/<slug>/netlist-snapshots/<id>.spice`; they are the manifest `name`s of the
stored objects, not files in the checkout. Check them with
`klt artifact verify manifests/artifacts/<bench>-<id>.manifest.json` and fetch
one with `klt artifact get <manifest>#<name> -o <out>` (needs
`KLT_ARTIFACT_BROKER`).

**How a run stores its bytes.** `run_corners.py` and `run_fmax.py` work in the
git-ignored scratch tree `sim/build/<slug>/<record-id>/` (a linked worktree
still stages under `$XDG_CACHE_HOME`, issue #212). Before simulating they check
the store is usable (broker configured, `klt` with `artifact put`, broker
reachable); when the run finishes they put every file with `klt artifact put`
and only then install the manifest and the record. Any failure exits nonzero
and commits nothing; the staged bytes stay in scratch and nothing falls back to
committing them. `scripts/check_artifact_manifests.py` (in `npm run check:ci`)
fails if a manifest is malformed, names a storage location, or if a tracked
file has the same sha256 as a stored object.

Root `.gitignore` ignores `*.raw` and `*.log` tree-wide, with no negation for
`corners/`; the resume checkpoint stays ignored:

```gitignore
*.raw
*.log
sim/*/corners/**/checkpoint.json
```

`run_locktiming.py` follows the same rule (DR-013): its JSON records stay in
git, and each group's request, body netlist, report and stderr go to the store
under a per-group manifest named in the record's `jobs[].evidence_manifest`.

**Nothing is pruned.** Old records stay after they are superseded.

## No fabricated evidence

Files under `sim/<experiment-slug>/` may only be created by an actual run of
an actual testbench. Do not commit an example, a template, or a
plausible-looking record into evidence position.

The first real testbench is `pdk-smoke` (#2) — see
`sim/pdk-smoke/records/` for the current evidence. Every campaign added
after it follows this same convention.
