# `sim/pll-lock-mc-negative-control/` — T1 item 6's negative control

This unit is `sim/pll-lock-mc`'s campaign run against a **deliberately degraded
variant of its own DUT**. It exists because T1 item 6 (*Statistical claims carry
Monte Carlo evidence*) requires a **deterministic negative control** per Monte
Carlo campaign, and `klt yield` grades one from per-measurement
`negative_control` metadata: a seeded known-bad variant's own samples of the
*same* measurement, which the campaign's statistics must be shown to separate
from the nominal population.

**Status: testbench committed, no record yet.** Nothing in this directory is
evidence today, and `sim/pll-lock-mc/analysis/yield-evidence/` therefore still
carries `klt yield`'s own missing-negative-control warning. See
"What is still owed" at the bottom for exactly what is outstanding and what it
costs; issue #195 tracks it.

## What is degraded, and why that

`design/top/top.sch` with **`design/loop-filter`'s `C1` at a twelfth of its drawn
area** — `W=L=322 µm` → `92.9534 µm`, i.e. 207.83 pF → 17.41 pF by the
`cap_mim_m3_1` subcircuit's own capacitance expression. `R1`, `C2`, `R3`, `C3`
and every other device, net, label and property of the four-block closed loop are
unchanged.

`C1` is the series capacitor of the `R1`/`C1` branch that forms the loop's
compensation zero, and `design/loop-filter/DESIGN.md`'s own sizing derivation
makes it the single component that fixes **both** quantities the loop's dynamics
are stated over — `R1·C1 = tan(φm)/ωc` places the zero, and
`C1 = Icp·Kv·sec(φm)/(2π·N·ωc²)` sets the crossover. Shrinking it raises the
crossover and collapses the phase margin together, leaving a badly under-damped
loop whose residual phase error rings. Period jitter at `CLK` is what ratified
row 9 bounds, so this degrades the loop's damping rather than one filtering path.

**The factor is measured, and so is the choice of knob.**
`sim/lf-c1-jitter-sensitivity` and `sim/lf-c2-jitter-sensitivity` ran seven arms of
this same DUT at this campaign's own sampling point and seed, and between them
they answer both questions a control's degradation has to answer:

| Arm | `C1` / `C2` | Period jitter (RMS) | Locked | Usable as this control? |
| --- | --- | --- | --- | --- |
| nominal | 207.83 / 10.47 pF | 0.523 % | 867 ps | — the population to separate from |
| `C2` area/4 | 2.64 pF | 0.551 % | 867 ps | no — 45 % *under* the bound |
| `C2` area/9 | 1.19 pF | 0.566 % | 867 ps | no — 43 % under |
| `C1` area/9 | 23.19 pF | 0.983 % | 347 ns | no — 1.7 % under |
| **`C1` area/12** | **17.41 pF** | **1.274 %** | **1.53 µs** | **yes** — 27 % over, locks fast |
| `C1` area/16 | 13.07 pF | 3.086 % | 13.13 µs | works (209 % over), but 13 µs to lock is a censoring risk |
| `C1` area/25 | 8.39 pF | *no lock* | — | no — a no-lock draw carries no figure |

Two things had to be true of the knob, and the first one killed the obvious
candidate:

1. **The effect has to be large.** `C2` — the capacitor whose *stated* design
   purpose is attenuating reference-frequency ripple reaching `VCTRL`, and
   therefore the intuitive choice — turns out **not** to be a lever on this
   quantity: an 8.8× reduction moves the measured figure by 8 %, where the control
   needs roughly +91 %. It is rejected by measurement, and
   `sim/lf-c2-jitter-sensitivity`'s README is where that result lives.
2. **The loop still has to lock.** Row 9 is a post-lock quantity, so a draw that
   never locks carries **no** period-jitter figure and is censored out of the
   control's own denominator — costing the control a draw exactly as a passing
   draw would. `C1` area/25 is that failure, measured.

`C1` area/12 is the arm inside both constraints, with margin on both sides: 27 %
over the bound (against the nominal campaign's own −13 %/+13 % draw-to-draw
spread, which puts the worst expected control draw at ≈ 1.11 %, still over) and
1.53 µs to lock from a pre-charged start, against a 50 µs cold-start window whose
nominal draws already reach lock in 24.32–29.72 µs.

**`C1` area/16 is the named fallback** if a `c1div12` draw ever comes back under
the bound: 8× the jitter margin, spent on the other constraint.

## Why this is a *third* control, not a duplicate of the two that exist

This repo already has two committed controls for the same reducer, and neither
is the one item 6 asks for. The distinction is the point, so it is stated here
rather than left to be re-derived:

| Unit | Kind | What it degrades | What it demonstrates |
| --- | --- | --- | --- |
| `sim/jitter-floor` (#178) | **null** control | nothing — an ideal source whose true period jitter is zero by construction | what the `linearize` → `wrdata` → `edge_times` → `period_jitter` pipeline *reports* for a signal that does not jitter, i.e. the dump-grid resolution floor |
| `sim/jitter-calibration` (#185, #197) | **known-bad measurement input** | the *measurement input* — an ideal source at a known nonzero injected jitter | that the reducer recovers an injected figure, and by how much it errs where the grid cannot resolve the edge |
| **this unit** (#195) | **known-bad design** | the *DUT*, by one stated loop-filter parameter (`C1` area/12) | that *this campaign's statistics*, over this population, separate the real design from a worse one |

Both of the first two are load-bearing and neither is a degraded design.
Declaring either one's samples as this campaign's `negative_control` would claim
the statistics separate the population from a degraded PLL when what they
actually separate it from is an ideal pulse source; `signoff/README.md`
§ "Why every other row is `unmet`" case 4b records that decision.

## Why six draws

Six is not a round number. It is the arithmetic in
`sim/pll-lock-mc/analysis/negative-control/reachability.md`, applied to the
nominal population as it now stands.

`klt yield` reports a control `detected` on two conjuncts and nothing else: the
control's own empirical yield strictly below the nominal's, **and** the
control's 95 % interval upper bound strictly below the nominal's interval lower
bound. Against `sim/pll-lock-mc/records/20260925-224917-3a2dd6e.md` — 5 of 5
draws meeting row 9, Clopper-Pearson lower bound **0.478176** — a control in
which *no* draw meets the bound has an interval upper bound of

| Control draws | Interval upper bound | Below 0.478176? | Verdict |
| --- | --- | --- | --- |
| 5 | 0.521824 | no | `not_detected` (committed probe `p4`) |
| **6** | **0.459258** | yes | **`detected`** (committed probe `p7`) |

Both rows are *executed* `klt yield` outputs committed under
`sim/pll-lock-mc/analysis/negative-control/`, not a formula quoted here, so the
threshold is a measured property of the tool. Six is therefore the **cheapest
sufficient** control against today's nominal population — which is also the
whole reason this unit could not be run before #202 landed: while the nominal
campaign's empirical yield was exactly 0, *no* control of any size or
degradation could satisfy either conjunct, and that is what
`reachability.md` proves.

**It is only sufficient if all six draws both lock and miss.** One draw that
meets the 1.0 % bound takes the control's estimate to 1/6 and its interval upper
bound above the nominal's lower bound; one draw that never locks is censored out
of the denominator and takes the control back to five. That is the sizing
constraint the degradation had to be chosen against — large enough to clear the
bound on every draw, small enough to keep every draw locking — and it is why the
factor was measured rather than guessed.

## What is identical to the campaign, and what differs

A negative control has to be the **same experiment** or its samples are not
comparable with the population they are meant to separate from. Everything that
decides *what is measured* is `sim/pll-lock-mc/testbench/tb.json`'s own,
unchanged: the measured node (`CLK`), the 20 ps dump grid, the 200 ps
internal-step cap, `.options reltol=1e-4`, the 50 µs window, the `DR-005`
discharged-loop-filter cold start, the lock criterion, the 20-cycle post-lock
population floor, the ratified 1.0 % bound with `gate_on_bound` left **true**,
and the `(corner, temperature, supply, mismatch, process)` sampling point.

Three things differ, and only three: the DUT, the trial count (6, above), and
this manifest's own `negative_control` block naming the degradation.

That is **checked rather than asserted**, in two places:

- `sim/pll-lock-mc/analysis/yield_evidence.py` refuses to write a
  `negative_control` block at all unless ten of those fields agree between the
  two manifests — and additionally refuses if the control's draws meet the bound
  at least as often as the nominal's, since `klt yield` could not report
  `detected` for such a control however deliberate its degradation was.
- `testbench/gen_tb.py --check` re-derives this unit's testbench schematic from
  `sim/pll-lock-mc/testbench/tb_pll_lock_mc.sch`'s own body and fails on a byte
  of drift, so "same stimulus, same strapping, same reference" is a property
  rather than a claim about a careful copy. The degraded DUT it points at is
  `sim/lf-c1-jitter-sensitivity`'s committed arm — *referenced*, not copied, so
  this unit's circuit and the sizing evidence for it cannot become two different
  circuits.

**Because `gate_on_bound` is left true, every trial of this campaign is expected
to be recorded as a `FAIL`.** That per-trial verdict is the finding, not a
defect: a control whose draws passed would be the failure. (This is the one
place this unit deliberately does *not* follow `sim/integrator-floor`'s
`gate_on_bound: false` convention for a control unit — there, reporting a floor
figure is the whole result and a bound has no meaning; here, "misses the bound"
*is* the result, and having the harness itself assert it per trial is stronger
than a reading of the table.)

## Reproducing

```sh
# 0. the testbench is generated from the design and the nominal campaign --
#    verify neither has drifted
python3 sim/lf-c1-jitter-sensitivity/testbench/gen_c1_variant.py --check
python3 sim/pll-lock-mc-negative-control/testbench/gen_tb.py --check

# 1. the campaign: 6 draws, seeds 1..6, the same 50 us cold-start window
#    sim/pll-lock-mc runs, on the Spot batch fleet (the deck-list route; the
#    manifest opts into the simlong profile and every deck runs at once -- see
#    "Running it on the fleet"). Cost is this unit's whole difficulty -- and
#    today it overruns the fleet's ceiling, so this mints no record yet.
python3 sim/run_corners.py pll-lock-mc-negative-control --mc --jobs 6 --executor batch

# 2. wire the resulting record into the nominal campaign's sample-set documents
python3 sim/pll-lock-mc/analysis/yield_evidence.py \
    sim/pll-lock-mc/records/<nominal-record>.md \
    --negative-control sim/pll-lock-mc-negative-control/records/<this-record>.md \
    --write

# 3. re-run klt yield over them and diff against the committed outputs
bash sim/pll-lock-mc/analysis/klt-yield-env.sh --write

# 4. regenerate the precondition table from whatever step 3 actually reported
python3 signoff/item6_preconditions.py --write
```

## Running it on the fleet

`--executor batch` ships each trial's patched deck (the MC seed cards plus the
manifest's own `.control` block) as one `decks[]` entry of a single `klt sim`
job, and a deck-list job cannot be sharded: its wall time is
`ceil(6 / --jobs) x (one deck)`, and that product has to fit the fleet
profile's whole-job ceiling, at which the fleet kills the job and recovers
nothing. Two things in the manifest and the harness are there for that
arithmetic, both landed with #215:

- `"batch_image_profile": "simlong"` selects the fleet's opt-in 7200 s profile
  instead of the default 3600 s one (`executor.batch_image_profile`; the record
  would carry the profile the fleet reported).
- `--jobs 6` is the fleet job's worker-pool width (`options.max_workers`), so
  all six decks run at once on the job instance as they would locally; until
  #215 the harness silently capped that pool at 2 and would have run the
  campaign as three serial waves.

**Measured, and it is not enough yet.** The campaign was submitted once this
way on 2026-11-30 (job `klt-sim-5849d2befba1`, `m7i.4xlarge` spot, 8 physical
cores, `simlong`): the job ran its full 7200 s and was killed with no deck
finished — `batch_job_timeout`, nothing recovered, no record written, and by
the route's failure policy nothing run locally in its place. So one 50 µs
cold-start draw of this DUT at `tt`/125 °C under `reltol=1e-4` costs **more
than two hours in one engine** with each deck on its own core. That is far off
the ~83 s/µs the warm 1 µs `pll-lock-smoke` measured (`sim/pll-lock-smoke/README.md`),
which would have put a 50 µs draw near 70 minutes; what the smoke could not
see is the cold start's own cost per microsecond (ring off, PFD and charge
pump switching against a ramping loop filter for ~20 µs), and this run says it
is several times the locked oscillation's — not measured separately, only
bounded: the whole deck is more than two hours. The campaign therefore waits on a fleet ceiling
longer than any profile offers today — the same decision `pll-lock`'s 100 µs
points wait on (#629), whose "about 1.9 h" estimate this measurement also
says is low.

## What is still owed

- **The campaign itself.** Six draws of a 50 µs cold-start transient at
  `reltol=1e-4` — a real spend, and the fleet route that can carry it is
  proven up to the ceiling: the job above was accepted, launched under the
  right profile with every deck at once, and ran to the ceiling. (The sizing
  spend *has* been made: seven 20 µs pre-charged draws across the two
  `lf-c*-jitter-sensitivity` units, which is what stopped the six 50 µs draws
  from being bought on `C2`, a knob that measurement then rejected.) What it
  waits on is a longer whole-job ceiling (#629); no local run stands in for it.
- **The `klt yield` verdict.** `negative_control.verdict` must come back
  `detected` — or, if it does not, an argued record for `not_detected` at a
  stated limit with `signoff/run-signoff.sh`'s guard 3 relaxed in the same
  change to accept that limit explicitly. **No verdict is claimed here**: the
  table above says which population *would* be `detected` per the committed
  probes, which is arithmetic over the tool, not a result of this unit's own
  run. Note also that `klt yield` is not reachable from this repo's pinned wheel
  at all (klayout-tools#2466) — `sim/pll-lock-mc/analysis/klt-yield-env.sh` is
  the recipe that builds it.
- **`signoff/item6-preconditions.md` row 3**, which is generated from the
  committed report and will keep reading `unmet` until that report carries a
  fired control.

Even with a `detected` control, T1 item 6 stays `unmet`: guard 3's *other*
condition is that the cited report's estimate be **sized**, and a 5-draw nominal
population is not (`sample_size.verdict` `insufficient`). This unit closes one
of two preconditions, and says so rather than implying it turns a row green.

## Sizing annotation (2026-12-07): the `C1`-over-`C2` bracket on the buffered-`CLK` DUT

*An annotation the append-only rule requires to be an append: the table and
the prose under "What is degraded, and why that" are left as found, and what
follows restates them by supersession, not by deletion — the form
`sim/lf-c2-jitter-sensitivity/README.md`'s "Correction (2026-12-01)" used.
Follow-up 2 of #663 (#667).*

### Why the bracket had to be re-read

Both inputs to the sizing bracket above were measured on a DUT that is no
longer a committed schematic. The seven records behind the table were minted
2026-09-26 under open_pdks `c6d73a3`, before `design/top/top.sch` gained the
buffered `CLK` output stage (`design/clk-buf`, DR-008, commit `1abc764e`,
2026-10-15) — so they measured the VCO tap directly where this campaign
measures `CLK` through `clk_buf`. That holds for the four
`sim/lf-c1-jitter-sensitivity` records the bracket rests on *and* for the `C2`
margin they are read against, which the `C2` family's own re-qualification
moved from ~11× to ~2.7×. Both families have since been re-measured under
open_pdks `f6eeac7` — the `C2` family by PR #664, the four `C1` arms by PR
#671 — at the same sampling point (`tt`/125 °C/1.80 V, `MC_MM_SWITCH` +
`MC_PR_SWITCH`, seed 1) in the same pre-charged 20 µs window. Every figure
below is read from the committed records on `main` at `f3992639`.

### The four `C1` arms as re-measured

| Arm | `C1` | Record | Supersedes | Locked | Time-to-lock | Period jitter (RMS) | vs. row 9's 1.0 % | Superseded figure |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `c1div9` | 23.19 pF | [`20261201-061347-fc292c5`](../lf-c1-jitter-sensitivity/records/20261201-061347-fc292c5.md) | `20260926-110626-044c894` | yes | 897 ns | **0.979 %** (4776 cycles) | 2.1 % under | 0.983 %, 347.4 ns |
| **`c1div12`** | 17.41 pF | [`20261201-064222-fc292c5`](../lf-c1-jitter-sensitivity/records/20261201-064222-fc292c5.md) | `20260926-130047-c2ecc77` | yes | 2.12 µs | **1.287 %** (4470 cycles) | **28.7 % over** | 1.274 %, 1.531 µs |
| `c1div16` | 13.07 pF | [`20261201-074042-fc292c5`](../lf-c1-jitter-sensitivity/records/20261201-074042-fc292c5.md) | `20260926-130144-c2ecc77` | yes | 9.755 µs | **2.747 %** (2560 cycles) | 175 % over | 3.086 %, 13.13 µs |
| `c1div25` | 8.39 pF | [`20261201-071122-fc292c5`](../lf-c1-jitter-sensitivity/records/20261201-071122-fc292c5.md) | `20260926-110714-044c894` | **no** | — | none — row 9's population is post-lock | undefined | no lock |

1/1 trial PASS in each; `f_out` 250 MHz and duty 52.3 % on every locked arm
(were 249.9–250 MHz / 49.2 %). `c1div25`'s final-window mean is 188.9 MHz (was
225.3 MHz): the frequency the loop happened to be running at when the
transient ended, not a locked output, and it carries no jitter figure.

### The readings, restated

- **`c1div12` still exceeds the bound.** 1.287 % is 0.287 percentage points —
  **28.7 %** — over row 9's 1.0 % (was 27 % over, at 1.274 %).
- **…and still locks inside the pre-charged window.** 2.12 µs from the
  pre-charged start (was 1.53 µs) leaves **17.88 µs** of the 20 µs window
  (was 18.47 µs).
- **`c1div9` still sits below the bound**, so is still unusable: 0.979 %, 2.1 %
  under (was 1.7 % under). It is still the arm that would have produced a
  control that cannot fire.
- **`c1div16` still clears the bound and is still slow to lock.** 2.747 %, 175 %
  over (was 209 %); 9.755 µs to lock (was 13.13 µs), leaving 10.245 µs of the
  window (was 6.87 µs).
- **`c1div25` still loses the lock** — no lock within 20 µs.
- **The `C2` rejection stands, on a narrower margin.** Read against the
  re-qualified `nominal` arm
  ([`20261201-023656-b3fac0d`](../lf-c2-jitter-sensitivity/records/20261201-023656-b3fac0d.md),
  **0.473 %**; was 0.523 %), the 8.8× `C2` arm
  ([`20261201-041731-b3fac0d`](../lf-c2-jitter-sensitivity/records/20261201-041731-b3fac0d.md))
  reaches **0.665 %**, ×1.406 (was ×1.082). The control needs ×2.11 (+111 %) to
  reach the bound from that `nominal` (was +91 %), and `C1` area/12 buys ×2.72.
  The 8.8× `C2` arm is itself still 33.5 % *under* the bound. So "an 8.8×
  reduction moves the measured figure by 8 %, where the control needs roughly
  +91 %" above is superseded by "+41 %, where the control needs +111 %": the
  margin between what the control needs and what `C2` delivers is ~2.7×, not
  ~11×.

The `C1` arms' absolute figures held where the `C2` family's reading did not:
arm by arm the re-qualified figure is within 11 % of its superseded value
(−0.4 %, +1.0 %, −11.0 %). The ratios the superseded table is read through
(×1.88 / ×2.44 / ×5.90) become ×2.07 / ×2.72 / ×5.81, and rise only because the
cited `nominal` fell while the `C1` arms held.

### Outcome: not moved

**`C1` area/12 stays this control's DUT, and #215's six cold-start trials do
not need a different arm.** The bracket has the same shape on the buffered DUT
as on the unbuffered one: area/9 is under the bound; area/12 is over it and
locks with 17.88 µs of the pre-charged window unused; area/16 is further over
but slow; area/25 is past the lock cliff. `C1` is still the larger lever where
the control needs one — ×2.72 against ×1.41 at the largest `C2` reduction
measured — and area/12 is still the only arm inside both constraints.

The decision rule is unchanged too: **if a `c1div12` draw comes back under the
bound, `C1` area/16 is still the named fallback**, now about 6× `c1div12`'s
excess over the bound (was about 8×), at 9.755 µs to lock from a pre-charged
start.

### What this annotation does not establish

Scoped to the measured draw, by the two limitations
`sim/lf-c1-jitter-sensitivity/README.md` already states:

- **One draw per arm, at seed 1, in a pre-charged 20 µs window.** Not a
  population, and not the `DR-005` cold start row 9's evidence is taken under.
  The six cold-start draws #215 owns are what decide whether the degradation
  was sized correctly — whether every draw both locks and misses.
- **A cold-start lock time for a degraded arm is still not measured anywhere.**
  `c1div12`'s 17.88 µs is a pre-charged figure; what the 50 µs cold-start
  window costs a `C1`-starved loop on top of the nominal's 24.32–29.72 µs of
  acquisition ramp is unmeasured. The `c1div16` fallback's censoring risk is
  therefore still an argued one; its pre-charged lock time is 3.4 µs shorter,
  which eases but does not measure that risk away.
- **The spread argument is borrowed from a pre-buffer campaign.** Applying
  `sim/pll-lock-mc`'s measured −13 %/+13 % draw-to-draw spread (record
  `20260925-224917-3a2dd6e`) to 1.287 % gives 1.12–1.45 %, all of it over the
  bound (was 1.11–1.44 %) — but that spread is the unbuffered `pll-lock-mc`'s
  own, and cannot be restated until that campaign is re-qualified (#297's
  `pll-lock`/`pll-lock-mc` group, gated on #629).
- **The movement between the families is not attributable to one cause.** The
  buffered `CLK` stage and the PDK revision (`c6d73a3` → `f6eeac7`, volare →
  ciel, ngspice 46 → 47, a local run → fleet jobs) both changed between record
  families, and a pure re-pin comparison would need the unbuffered DUT. What
  can be said is that both sides of the new comparison — the `C1` arms and the
  `nominal` they are read against — measure through the same buffered stage,
  so the ratios above are internally consistent.

No spec row, manifest or record is touched by this annotation, and the DUT
this unit's testbench instantiates is unchanged: `gen_tb.py --check` and
`gen_c1_variant.py --check` both pass on `main` at `f3992639`.

### Files that still quote the superseded reading

Left as found; none is a record.

- This README — the seven-arm table and the prose under "What is degraded, and
  why that": 0.523 / 0.551 / 0.566 / 0.983 / 1.274 / 3.086 %, "8 %", "+91 %",
  "27 % over", "1.53 µs", "209 % over", "8× the jitter margin".
- `testbench/tb.json` — `negative_control.sizing_evidence` still cites
  `20260926-130047-c2ecc77`, its figures, and the "8% effect over an 8.8x
  change".
- `sim/lf-c1-jitter-sensitivity/README.md` — its `## Results` table and "not a
  lever … an 8.8× reduction bought 8 %". The dated re-qualification of the four
  `C1` arms is recorded in `sim/README.md`'s `lf-c1-jitter-sensitivity` row.
- `sim/lf-c1-jitter-sensitivity/testbench/tb.json` and
  `testbench/gen_c1_variant.py` — the two entries in the sibling unit's own
  list of files still quoting the 8 % reading.
