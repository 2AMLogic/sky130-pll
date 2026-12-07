# `sim/pll-lock-mc/analysis/` — the Monte Carlo record, graded and floor-corrected

Three derived readings live here: the **current** record's **grading** by
`klt yield` (yield, confidence interval, Cpk, sample-size verdict — the
sections from "Reproducing" down; re-derived against
`20260925-224917-3a2dd6e.md` by #215 after every document here had described
its superseded predecessor), that record's **restatement against the
measurement-resolution floor** `sim/jitter-floor` measures at the record's own
dump grid (issues #178, #636 — see "The measurement floor, quantified"), and
the **reachability of item 6's negative control** over the current population
(issue #182 — see "Can a negative control fire here at all?"). None of them
simulates; all three only restate committed artifacts.


`sim/pll-lock-mc/records/20260925-224917-3a2dd6e.md` is this repo's current
Monte Carlo record for **ratified** spec row 9 (period jitter ≤ 1.0 % of the
output period, RMS, at `CLK` in lock — `DR-006`): the same five seeds as the
superseded `20260924-222341-a9375a5.md`, re-run under `.options reltol=1e-4`
and a 20 ps dump grid (issue #202), 5/5 draws locking and meeting row 9 at
0.554–0.717 % RMS. The record states its per-trial result; it does not state a
*yield*, a confidence interval, a Cpk, or whether five draws are enough draws
to say anything at all.

This directory answers those four questions with `klt yield`, the verb
`klayout-tools`' own T1 checklist names as the machine-checkable evidence for
item 6 ("Statistical claims carry Monte Carlo evidence"). It is an `analysis/`
directory in the sense `sim/README.md` defines — mutable, stdlib-only, reads a
committed record and restates what the record already says. **Nothing here
simulates, and nothing here introduces a number the record or its testbench
manifest does not already carry.**

| File | What it is |
| --- | --- |
| `yield_evidence.py` | Reads the record's per-trial table + `../testbench/tb.json` and writes the two input documents below. `--check` re-derives them and fails on any drift, per `sim/README.md`'s rule for this directory. |
| `yield-evidence/mc-samples.json` | The `klt yield` sample-set document (generated). `yield_evidence.py --negative-control <record>` adds the per-measurement `negative_control` block from `sim/pll-lock-mc-negative-control`'s record; no control record exists yet (#215), so the block is absent. |
| `yield-evidence/mc-samples-censored-as-failures.json` | The same draw under the alternative mapping of the two no-lock trials (generated) — see "The two no-lock draws" below. |
| `yield-evidence/spec-limits.json` | Row 9's ratified bound as a spec-limits file (generated). |
| `yield-evidence/klt-yield-report.json` / `.txt` | `klt yield`'s report over `mc-samples.json` — **the artifact this directory exists to produce**. |
| `yield-evidence/klt-yield-report-censored-as-failures.json` / `.txt` | The same, over the alternative mapping. Committed so "the mapping does not change the verdict" is checkable rather than asserted. |
| `jitter_floor.py` | Reads the record's per-trial table **and** `sim/jitter-floor`'s records at the record's own dump grid (read from the record's own committed trial netlists, never assumed) **and** the `sim/integrator-floor` variant at the record's own grid and `reltol`, and restates each measured period-jitter figure against those two floors removed together in quadrature (issues #178, #636, #202). Same `--check` contract. The positional argument restates another record — the superseded one against the 200 ps family — on that record's own evidence. |
| `jitter-floor/restatement.md` | That restatement (generated) — **the artifact that says how much of this campaign's measured period jitter is measurement and how much is the circuit.** See "The measurement floor, quantified" below. |
| `negative_control_reachability.py` | Reads the two committed reports above plus the committed probe reports, and derives whether `klt yield` can report a negative control `detected` over this campaign **at all** — and, for the populations nobody has run, which ones would. Same `--check` contract; the derived half additionally re-derives every committed probe's interval bounds, verdict and sample-size state and refuses to render if any disagrees with the tool. |
| `negative-control/probes/*.json` | Eleven synthetic `klt yield` sample-set documents (generated) that probe the tool's negative-control detection rule — evidence about `klt yield`, not about the PLL. |
| `negative-control/reports/*.json` | `klt yield`'s own outputs over those probes. Committed so the rule is checkable rather than quoted. |
| `negative-control/reachability.md` | The reachability verdict (generated) — **the artifact that says whether item 6's negative control is reachable over the current population, and prices what closing it costs.** Over the superseded record it was gated on the design; over the current one it is reachable at a six-draw control. See "Can a negative control fire here at all?" below. |
| `klt-yield-env.sh` | Builds `klt_yield_native` in a throwaway virtualenv from the upstream tag that published the pinned wheel, then regenerates and diffs **every** `klt yield` output in this directory. The reproduction recipe for artifacts this repo's own pin cannot produce. |

## Reproducing

```sh
# 1. the two input documents, from the current record (add
#    --negative-control sim/pll-lock-mc-negative-control/records/<id>.md once
#    the control's campaign has a record, #215)
python3 sim/pll-lock-mc/analysis/yield_evidence.py \
    sim/pll-lock-mc/records/20260925-224917-3a2dd6e.md --check   # verify
python3 sim/pll-lock-mc/analysis/yield_evidence.py \
    sim/pll-lock-mc/records/20260925-224917-3a2dd6e.md --write   # re-derive

# 2. every klt yield output in this directory, from a build of the pinned
#    extension -- verifies the committed ones reproduce byte for byte
bash sim/pll-lock-mc/analysis/klt-yield-env.sh            # verify
bash sim/pll-lock-mc/analysis/klt-yield-env.sh --write    # re-derive

# 3. the measurement-floor restatement (no klt, no PDK -- reads records only);
#    the default is the current record, on its own 20 ps grid
python3 sim/pll-lock-mc/analysis/jitter_floor.py --check   # verify
python3 sim/pll-lock-mc/analysis/jitter_floor.py --write   # re-derive
#    the superseded record restates against the 200 ps family on its own evidence:
python3 sim/pll-lock-mc/analysis/jitter_floor.py \
    sim/pll-lock-mc/records/20260924-222341-a9375a5.md      # print only

# 4. the negative-control probes and the reachability verdict
#    (--write-probes needs no klt; re-run step 2 after changing a probe)
python3 sim/pll-lock-mc/analysis/negative_control_reachability.py --check
python3 sim/pll-lock-mc/analysis/negative_control_reachability.py --write-probes
python3 sim/pll-lock-mc/analysis/negative_control_reachability.py --write
```

Step 2 needs more than this repo's pinned `klt` — see the next section; it is
the only step here that needs a network and a Rust toolchain. Steps 3 and 4
need nothing but Python, and `sim/tests/test_jitter_floor.py` and
`sim/tests/test_negative_control_reachability.py` run their `--check` modes in
`npm run check:ci`, so neither committed document can go stale against the
artifacts it is derived from.

## `klt yield` is not reachable from this repo's pin (verified, not assumed)

`layout/requirements.txt` pins `klayout-tools==0.6.0` (the signoff *grader* in
`.github/workflows/ci.yml` and `signoff/README.md`'s "Reproducing" section moved
on to 0.7.0 in issue #200; the two pins are independent, and every `klt yield`
artifact in this directory was produced at 0.6.0, as stated below). `klt yield --help` works at that
pin and documents the verb fully. **Running it does not**: the statistics live
in a Rust extension (`klt_yield_native`) that upstream does not publish as a
wheel. Confirmed in a clean virtualenv at the exact pin before any of the work
here was built on it:

```
$ python3 -m venv .venv && .venv/bin/pip install 'klayout-tools==0.6.0'
$ .venv/bin/klt yield <samples> --limits <limits>
{"schema_version": 1, "error": {"command": "yield", "message":
  "the klt_yield_native extension is not installed -- from a repo checkout, run
   `maturin develop --release` inside native/yield/ ..."}}
```

The `klt-yield-env.sh` pin was bumped to 0.8.0 in #382; the transcript above is
from 0.6.0 and has not been re-measured.

`klt yield --help`'s own text says so ("NOT published as a prebuilt wheel and is
therefore unreachable from a single-package `pip install`/`uv tool install`
(including its git-pinned `@git+...` form) — it needs a full repo checkout plus
a Rust toolchain"), so this is the documented behaviour of the pin, not a
broken install.

**What the verb accepts** (the premise this work had to check before building on
it, `klt yield --help` at `0.6.0`): a `klt sim --format json` Monte Carlo
report, **or** a plain sample-set document
(`{"measurements": [{"name", "unit", "samples", "errored",
"failed_unmeasurable", "limits", "source_corners", "negative_control",
"analytic_cross_check", "sampling"}, …]}`), with spec limits either inline or in
a `--limits` file (`min`/`max`/`target_yield`, plus run-level `confidence` /
`target_ci_halfwidth` / `min_samples`). This repo's campaigns are run by
`sim/run_corners.py`, not `klt sim`, so the second shape is the one that
applies — and **it fits this record with nothing invented**: a numeric sample
per locked draw, the ratified bound as `limits.max`, the single sampling point
as `source_corners`, and a declared count for the draws that produced no value.
There is no schema gap to report; the gap is reaching the verb at all.

**How the reports here were produced**, stated so a reader knows exactly what
they are trusting: the pinned wheel (`pip install 'klayout-tools==0.6.0'`,
`klt --version` → `klt 0.6.0`) plus `klt_yield_native` built once by the
documented remediation — `maturin develop --release` inside `native/yield/` of
an upstream checkout at **tag `v0.6.0`** (commit `c622e8ad`), the tag that
published this wheel, so the Rust core and the Python side are the same
revision. The report carries no `provenance` block of
its own (`klt yield`'s JSON has none at this version), which is why that build
identity is recorded here instead.

**That build is now a script, and the reports are now shown to reproduce from
it** (issue #182). `klt-yield-env.sh` performs exactly the sequence above —
`git clone --branch v0.8.0` (the tag that published the current pin, commit
`c572046b`), the pinned wheel into a throwaway virtualenv, `maturin develop
--release` into that same virtualenv — and then regenerates every `klt yield`
output in this directory and diffs it against the committed one. The pin bump
to 0.8.0 in #382 moved the script without re-running it, so the committed
outputs had stayed at the 0.6.0 shape (they lacked the `censored` /
`inconclusive` counts 0.8.0 adds) and the verify mode reported drift; #215
regenerated them from the tag, and every committed output — the four
`yield-evidence/` reports and the eleven `negative-control/reports/` probes —
now reproduces **byte for byte** from it. Nothing the script creates is
committed and it never touches the host's tools.

That does not close klayout-tools#2466, and this section still stands as
written: the extension remains unreachable from a plain `pip install` of the
pin, so CI cannot regenerate these artifacts and a citation resting on them is
still resting on something CI cannot check. What changed is that "built by
hand" is no longer the recipe — any reviewer with a Rust toolchain and a
network can now re-derive every number in this directory from upstream source
and be told, by exit status, whether it matched.

Filed upstream per `CLAUDE.md`'s friction protocol, described generically:

- [klayout-tools#2466](https://github.com/2AMLogic/klayout-tools/issues/2466) —
  the extension is unreachable from every published release, while `klt
  signoff` kind-restricts T1 item 6 to this verb's envelope, so that item is
  ungradeable for a consumer that pins a release (and a report built from a
  hand-built extension is not reproducible under that pin). Successor to
  upstream #1061, which closed the *discoverability* half of the same gap.
- [klayout-tools#2467](https://github.com/2AMLogic/klayout-tools/issues/2467) —
  `klt signoff` graded a yield citation on `status` alone, consulting neither
  the report's own `sample_size.verdict` nor its missing-negative-control
  warning. **Fixed in `klt` 0.7.0** (issue #200 moved the signoff grader pin
  there): an insufficient sample now renders `unmet` / `undersized_sample` and
  a declared control that did not fire `unmet` / `negative_control_not_detected`.
  A campaign that declares no control still renders `met`. This was the gap
  behind the citation decision below.
- [klayout-tools#2468](https://github.com/2AMLogic/klayout-tools/issues/2468) —
  no category for a draw censored by a conditioning event, which is what forced
  the two mappings below.

## The two no-lock draws

**The current record has none**: all five draws lock and carry a figure, so
the two committed documents differ today only in the `censored_draw_mapping`
label of their provenance and grade identically — the sensitivity mapping
below has nothing to remap. The question is kept because the superseded record
put it on the table and a future draw can put it there again.

In `20260924-222341-a9375a5.md`, three of the five draws locked and carry a
period-jitter figure; two never
locked inside the 50 µs window and therefore carry none, because row 9 is a
*post-lock* quantity. The record is explicit that such a trial "contributes no
period-jitter figure … it is not charged as a jitter failure, because a design
that has not converged has no post-lock population to measure jitter over."

`klt yield` offers two ways to declare a draw with no value, and neither
describes a censored one: `errored` (a tooling failure — excluded from every
statistic *including* the denominator, with a warning that the estimate is
conditional) and `failed_unmeasurable` (a design failure whose failure mode
*is* the absence of a value — counted as a failing draw). A draw that never
locked is neither: the simulator exited 0 and the harness reduced it exactly as
it reduced the others, and row 9 is *undefined* for it rather than violated by
it (the row that bounds reaching lock at all is row 8, DRAFT).

So both readings are published:

| Mapping | Empirical yield | `yield.empirical.n` | 95 % CI | `sample_size.verdict` |
| --- | --- | --- | --- | --- |
| current record — `errored: 0` (**primary**) and `failed_unmeasurable: 0` (sensitivity check), identical | 1.000000 | 5 | [0.478176, 1] | `insufficient` (`required_n` 183) |
| superseded record — `errored: 2` (**primary** — matches the record's own treatment) | 0.000000 | 3 | [0, 0.7076] | `insufficient` (`required_n` 183) |
| superseded record — `failed_unmeasurable: 2` (sensitivity check) | 0.000000 | 5 | [0, 0.5218] | `insufficient` (`required_n` 183) |

Over the superseded record the mapping moved the sample size and the interval
width; it did not move the verdict — **no draw in that campaign met row 9
under either reading** — and the distribution fit (`mean` 2.169 %, `stddev`
0.794 %, `cpk` −0.491, `sigma_to_spec` −1.473, limiting side `upper`) was
identical, since both mappings exclude valueless draws from the fit. Over the
current record the fit is `mean` 0.6346 %, `stddev` 0.0626 %, `cpk` 1.946
[0.566, 3.326], `sigma_to_spec` 5.838, limiting side `upper`.

## The sample-size question, answered

`klt yield`'s own verdict is **`insufficient`**, and this directory records that
rather than presenting a five-draw campaign as a sized yield estimate:

- `n` = 5 numeric samples (5 draws, 0 censored), every one inside the bound.
- `yield.empirical` = **1.000000**, interval **[0.478176, 1]** — and the tool's
  own warning goes with it: no sample fell outside the limits, so the estimate
  is bounded only from below ("at least 47.8 % at 95 % confidence, N = 5" is
  the honest statement, not "100 % yield").
- `observed_ci_halfwidth` = **±0.261** in absolute yield, against the requested
  `target_ci_halfwidth` of ±0.01.
- `required_n` = **183** samples for that precision at the observed pass rate.
  Read that figure with its branch attached: `method` is the exact interval
  `klt yield` uses at an observed pass rate of exactly 0 or exactly 1 — here
  every draw passes — so 183 is the size of a campaign at *either* end. It
  stops being the right number the moment one draw misses: see "How well the
  design has to do, and what that costs" below, where the same 183-draw
  campaign at 9 passing draws reports `required_n` = 1797.
- `required_n_for_target` = `null` — no `target_yield` is declared, and none can
  be: row 9 states a jitter bound, `DR-006` states no yield target, and
  inventing one here would be a spec change without a decision record
  (`CLAUDE.md`). `klt yield` therefore reports `status: "reported"`, a
  measurement that "can never fail".

**The campaign was not widened, and that is a cost decision stated rather than
hidden.** 183 *measurable* samples at this campaign's observed 5-of-5 lock rate
is 183 draws. What a draw costs is a measured number on the fleet now, and it
is larger than the warm-start smoke's 83 s/µs suggested: six 50 µs cold-start
decks of this DUT at this sampling point, each on its own physical core of an
`m7i.4xlarge`, did not finish inside the fleet's longest whole-job ceiling
(7200 s, job `klt-sim-5849d2befba1`, #215), so a draw is more than two hours of
one engine and 183 of them are more than two weeks — real money on whatever
runs it. Three reasons it is not the next thing to spend it on:

1. **It would sharpen an interval, not change a verdict.** The point estimate
   is 100 % with a *positive* Cpk of 1.946: the fitted mean (0.635 %) sits
   inside the 1.0 % bound by 5.8 sample standard deviations. The question 183
   samples answers is "how far above the bound is the yield", not "is the row
   met" — and the tool's own lower bound already says at least 47.8 %.
2. **The binding uncertainty is not sampling noise.** The superseded record's
   three misses were the measurement's, not the design's — the 200 ps dump-grid
   floor and the integrator's own error at ngspice's default tolerances
   (`sim/integrator-floor`, #202) — which is why the campaign was re-run at
   `reltol=1e-4` and a 20 ps grid and every draw came in under the bound. At
   the current settings the floor is small and quantified (see "The measurement
   floor, quantified" below: the 20 ps null-control floor and the integrator's
   0.005 % share), but it is not zero, and which draw sits at which end of the
   floor family (#186) is still not sampled. Buying 178 more draws sharpens
   none of that.
3. **A sized campaign also needs a negative control, and sizing does not supply
   one** — measured, see "Can a negative control fire here at all?" below.
   Probe `p2` is the superseded campaign widened to 183 measurable draws with
   row 9 still missed on every one, against the strongest control `klt yield`'s
   schema can express, and it is still `not_detected`. Over the current
   population the control *is* reachable, at six draws (`p7`) — so the order is
   the other way round now: the control is the cheap half to buy first, and
   widening the nominal is what sizes the estimate afterwards.

**A campaign that long also has to survive the session that starts it**, which
is a harness property rather than a statistical one. `sim/run_corners.py`
stages a campaign's working files — the checkpoint included — outside the
checkout whenever that checkout is a removable worktree, so a reap costs the
trials still in flight instead of the whole run, and `--resume <record-id>`
finishes it from any checkout (#212, `sim/harness/README.md` → "Staging a
campaign's work outside the checkout"). On the executor side the route is the
`klt sim` deck-list fleet job (`--executor batch`, one deck per trial), and
its whole-job ceiling is what a 50 µs draw currently overruns (#629).

The condition under which widening *is* the right call is the one the superseded
record could not meet and the current one does: the design meeting row 9 on
every draw, which is both when a 183-draw campaign is sized again and when a
negative control can fire. Anywhere in between costs more, not less — the
derivation is in "How well the design has to do, and what that costs" below.
The honest statement is the one the committed report makes — every one of 5
measurable draws inside the bound, yield at least 47.8 % at 95 % confidence,
sample size insufficient.

## The measurement floor, quantified

`jitter-floor/restatement.md` is the second artifact this directory exists to
produce. For the **current record**, `20260925-224917-3a2dd6e`, it answers the
question the record itself had to leave open: **is each of its 0.554–0.717 %
RMS figures the circuit's, or the 20 ps dump grid's?** (Until issue #636 the
committed restatement was of the superseded record, against a 200 ps floor —
the right floor for *that* record, and the wrong one for this one by a factor
of ten.)

`sim/jitter-floor` (#178, #636) measures the floor directly, with no PLL
transient at all — an ideal source of exactly constant period (true jitter
zero) through the identical reducer, at **the record's own grid and settings**
(`tran 20p 50u 0 200p`, `.options reltol=1e-4`). It holds one family per dump
grid a Monte Carlo record was minted at; `jitter_floor.py` reads the record's
grid from the trials' own committed netlists and takes only that family,
refusing when there is none, so a 200 ps floor can never be restated against a
20 ps measurement. The 20 ps family — one period within 0.04 % of every locked
draw, the same edge/step ratios as the 200 ps family:

| Variant | Record | Edge (TR = TF) | Edge / step | Floor |
| --- | --- | --- | --- | --- |
| A1s20 | `20261130-104046-08e2019` | 2 ps | 0.1 | **0.216 %** |
| Bs20 | `20261130-104026-08e2019` | 20 ps | 1 | 0.043 % |
| Cs20 | `20261130-104037-08e2019` | 100 ps | 5 | 0.000 % |

Beside the grid's share there is the **integrator's** (#202):
`sim/integrator-floor`'s variant G runs `design/vco`'s ring open-loop at these
same settings and reports **0.005 %** — a pulse source cannot show it, because
its edges sit on the source's own breakpoints rather than on ngspice's timestep
controller. The two are independent and are removed together, in quadrature
(`sqrt(measured² − grid² − integrator²)`); the script selects the integrator
record at the measured record's own grid and `reltol`, never by name. The
current record's five draws, restated:

| Trial | Measured | Grid floor (A1s20) | Integrator | Floor-removed | Inside row 9? |
| --- | --- | --- | --- | --- | --- |
| 1 | 0.554 % (22.1 ps) | 0.216 % (8.6 ps) | 0.005 % (0.2 ps) | 0.510 % (20.4 ps) | yes, with and without the floor |
| 2 | 0.669 % (26.7 ps) | 0.216 % | 0.005 % | 0.633 % (25.3 ps) | yes |
| 3 | 0.717 % (28.6 ps) | 0.216 % | 0.005 % | 0.684 % (27.3 ps) | yes |
| 4 | 0.633 % (25.3 ps) | 0.216 % | 0.005 % | 0.595 % (23.8 ps) | yes |
| 5 | 0.600 % (24.0 ps) | 0.216 % | 0.005 % | 0.560 % (22.4 ps) | yes |

The restatement subtracts the **largest** floor the family measured (the
unresolved-edge variant), so the residual is a lower bound on the circuit's
share. That floor is 0.216 % of the period — 30–39 % of each figure's RMS —
and the rest is the circuit's. Every draw is inside row 9 under every floor
model considered: the family's fastest edge, its resolved edge (0.000 %, the
figures unchanged), and the most pessimistic arithmetic the grid allows
(`step/2` = 10 ps, which would still leave 0.49–0.67 %). **The record's 5/5
pass is not an artefact of the dump grid** — and this is the restatement of a
pass, not the rescue of a miss: the record records no miss to attribute.

What it does not settle: which variant the real DUT sits at.
`sim/vco-clk-transition` (#186) measures `CLK`'s transition time and its
`analysis/bracket.md` reads it against the **200 ps** family (0.27–0.31× that
grid's step, strictly between A3 and B); the same reading at 20 ps is not
taken here. And the regime the null control cannot reproduce — the floor a
*jittering* signal carries — is `sim/jitter-calibration`'s (#185), every one of
whose 18 records ran at 200 ps, so nothing calibration-informed is applied to a
20 ps draw; the generated document says so rather than extrapolating across
grids.

**The superseded record, through the same script.** `jitter_floor.py
sim/pll-lock-mc/records/20260924-222341-a9375a5.md` restates that record
against the 200 ps family and the default-tolerance integrator variant D, both
selected on its own evidence — and now that the integrator's share is removed
beside the grid's (1.543 %, larger than row 9's whole budget for a DUT with no
jitter at all), its three recorded misses read differently from the grid-only
restatement this section used to quote: trial 2 is **not separable** from its
floor, trial 3's residual is **inside** the bound (0.726 %), and only trial 5
still misses (1.200 %) — and not under the most pessimistic floor arithmetic.
That is the reading `sim/README.md` already argued in prose ("the first
record's three misses cannot be read as design misses"). It is not committed
as this directory's document, because the record it reads is superseded; the
committed restatement is of the current record, which is the one row 9's
evidence rests on.

None of this moves either record: they stand exactly as written, per
`sim/README.md`'s append-only rule. The restatement is a derived reading, and
`jitter-floor/restatement.md` is deliberately **not** re-derived against the
calibration curve — restating a Monte Carlo draw against a floor measured at a
*different* source's jitter magnitude is a further step, and it is not taken
silently inside this README.

## The negative control: coordinated with #178, not built twice

T1 item 6 requires a **deterministic negative control** per campaign, and `klt
yield` supports one directly (`negative_control`: a seeded known-bad variant's
own samples, checked for a statistically distinguishable degradation). This
campaign declares none, so both committed reports carry the tool's own run-level
warning:

> no measurement declared a `negative_control` — this campaign has no seeded,
> known-bad variant demonstrating that the statistics above can actually detect
> a degraded design

**#178 built that control, and it is `sim/jitter-floor`** — five committed
records of an ideal source of exactly known period through the same `linearize` →
`wrdata` → `edge_times` → `period_jitter` pipeline (see the section above).
Nothing here built a second one, and `yield_evidence.py` still needs no change to
carry one: `negative_control` is per-measurement metadata in the same sample-set
document.

**It is not, however, item 6's control, and this directory does not pretend
otherwise.** The two are different *kinds*: `sim/jitter-floor` is a **null**
control (a signal whose true jitter is zero, which measures the pipeline's
floor), while item 6 / `klt yield` want a **known-bad** variant whose degradation
the statistics must detect. The null control proves the reducer does not invent
jitter out of nothing at a grid that resolves the edge, and puts a number on what
it does invent at one that does not — genuinely load-bearing, but it demonstrates
nothing about detecting a *degraded design*.

**The known-bad control now exists** — `sim/jitter-calibration` (#185, extended
by #197), eighteen committed records of a source at a known **nonzero** injected
jitter (0.5 %, 1.0 % and 2.0 % RMS at three transition times, at each of two
nominal periods) through the same pipeline. It is
the *kind* of control item 6 and `klt yield`'s `negative_control` ask for: a
seeded, known-bad input whose degradation the statistics must detect, and which
they do detect — the reducer returns the injected figure exactly where the grid
resolves the edge, and its departure elsewhere is quantified rather than
asserted.

**Three things that still does not do, stated so nobody reads more into it.**
(a) It degrades the *measurement input*, not the *design*: its DUT is a voltage
source and a resistor, so it demonstrates that the reducer detects a degraded
signal, not that this campaign's statistics detect a degraded PLL. (b) Nothing
here wires it into either committed `klt yield` report — `negative_control` is
per-measurement metadata in the sample-set document `yield_evidence.py` renders,
and populating it is a separate, deliberate act. (c) Whether item 6's citation
may lean on it at all is **#182's** decision, not this directory's. Both
committed reports therefore still carry the missing-negative-control warning
above, and the citation decision below is unchanged.

**That decision has since been made** (`signoff/README.md` § "Why every other
row is `unmet`", case 4b): neither `sim/jitter-floor` nor
`sim/jitter-calibration` is item 6's control, because neither degrades the
*design*. The control item 6 still lacks is a seeded, deliberately degraded
variant of the DUT re-drawn through this campaign, filed as **#195** and
committed as `sim/pll-lock-mc-negative-control/` (#216): `design/loop-filter`'s
`C1` at a twelfth of its drawn area, sized by measurement to miss row 9 on
every draw while still locking. Over the superseded record it could not fire
and the next section was the reason not to run it; over the current record it
can, and what it waits on now is not arithmetic but simulator time — a 50 µs
cold-start draw of this DUT overruns the batch fleet's longest whole-job
ceiling (#215, #629), so the campaign has no record yet and the reports here
still carry the warning above.

## Can a negative control fire here at all?

`negative-control/reachability.md` is the third artifact this directory exists
to produce, and it answers a question that was assumed rather than checked for
as long as item 6's negative control has been outstanding: **could `klt yield`
report a control `detected` over this population, if one existed?**

The answer is a property of the nominal population, and it has flipped with
the record. `klt yield` decides that verdict with two comparisons and nothing
else — the control's own empirical yield strictly below the nominal's, *and* the
control's interval upper bound strictly below the nominal's interval lower bound
(`native/yield/src/estimate.rs:1403-1404` at tag `v0.8.0`, the revision that
built every report here). A control's own estimate and interval upper bound are
proportions of a draw count, so neither can be negative. Over the superseded
record the committed report put the nominal estimate at **0.0** and its
interval's lower bound at **0.0**, and both conjuncts were unsatisfiable: no
control, at any size or degradation, could be `detected` over a campaign whose
empirical yield is zero — a floor-bounded yield has nothing below it to degrade
toward. Over the current record the nominal estimate is **1.0** and its
interval's lower bound **0.478176** (5 of 5 draws inside the bound), so an
all-failing control is `detected` once its own interval's upper bound falls
below that — which a control's size alone decides: **6 draws** (`reachability.md`
derives it, and its verdict line now reads **REACHABLE** over this campaign).

Eleven executed `klt yield` probes are committed under `negative-control/` so
that is checkable rather than quoted, with the strongest control the schema can
express (every draw `failed_unmeasurable`) on the other side. The three that
matter for what to spend next:

- **The superseded population as committed (0 of 3 passing), against a
  1000-draw control**: `not_detected` — what a design missing row 9 on every
  draw could not fix with a control.
- **That population widened to `required_n` = 183, still missing row 9 on
  every draw**: `not_detected`. Sizing did not unlock the negative-control
  precondition as a side effect.
- **The current population's pairing — a 5-of-5 nominal against a 6-draw
  control** (`p7`): **`detected`**. It is the control `sim/pll-lock-mc-negative-control/`
  is sized to draw; the same nominal against a 5-draw control (`p4`) is
  `not_detected`, so one censored or passing control draw is all it takes to
  lose the verdict.
- **183 measurable draws in which *every* one meets row 9, against a 2-draw
  control**: `detected` — and `sample_size.verdict` `sufficient`. It is the only
  committed population that is both sized and `detected`, i.e. the cheapest
  campaign that would render item 6 `met` with its control fired.

The other eight straddle three thresholds one draw apart each (8 vs 9 passing at
a 183-draw control; 20 vs 21 at a 50-draw one; a 5-of-5 nominal against a 5- vs
a 6-draw control), which is what makes the `not_detected` rows a property of the
populations under test rather than of a broken probe.

### How well the design has to do, and what that costs

The rule is a comparison of two Clopper-Pearson intervals, so the *forward*
question — which populations would work — is arithmetic rather than opinion, and
`reachability.md` now derives it. It checks that arithmetic against all eleven
committed `klt yield` outputs first (each probe's interval bounds,
`negative_control.verdict`, `required_n` and `sample_size.verdict` must come
back out of the formulas) and refuses to render on a single disagreement. Three
readings come out of it that the probes alone did not give:

1. **"Five draws a side is too few" was about the diagonal, not the size.** The
   same 5-of-5 nominal that is `not_detected` against a 5-draw control is
   `detected` against a **6**-draw one. The control is the cheap half of this
   precondition; against a nominal that is also *sized*, `klt yield`'s own
   2-draw minimum is enough. **#195** is therefore smaller than its own estimate
   assumed, and over the current record it is buyable first — it is the cheap
   half of the precondition, waiting only on simulator time.
2. **Guard 3's two conditions pull against each other.** `required_n` uses an
   exact zero-failures interval at a pass rate of exactly 0 or exactly 1 and a
   normal approximation in between, so it *peaks in the middle*. The superseded
   campaign's `required_n` was 183 only because **no** draw passed, and the
   current one's is 183 only because **every** draw passes; the first draw that
   misses moves it (`required_n` 209 at 182 of 183, 1797 at 9 of 183).
3. **So the target is a pass rate, and it is essentially 100 %.** The cheapest
   citable campaign is 183 measurable draws with every one meeting row 9, plus a
   2-draw control: at the superseded record's 3-of-5 lock rate that was ≈ 307
   drawn trials (≈ 409 h at its per-trial figure); at the current 5-of-5 rate it
   is 185 — but the per-draw cost is now measured, not extrapolated, and a 50 µs
   draw is more than two engine-hours (#215). A design meeting row 9 half the
   time costs ≈ 50× as many draws. **Part-way is the expensive place to stop.**

**What this changes:** over the superseded record, item 6's negative control was
not gated on simulator time but on **the design meeting ratified row 9 on
essentially every draw** — a design precondition, filed as **#202** against the
table above because until it was derived there was no target to file it
against. #202 closed that gap: the current record meets row 9 on every draw, so
over it the control *is* gated on simulator time, and only on that. #195's
control was sized against `negative-control/reachability.md` before any of its
time was bought (six draws, `C1` at area/12, measured to miss the bound while
still locking), and what it waits on now is a fleet ceiling a 50 µs cold-start
draw fits inside (#215, #629). `signoff/item6-preconditions.md` row 3 reads the
same two fields from the report and says so from them rather than in prose
here.

## Why `signoff/block-manifest.json` does not cite this report

Under the pre-0.7.0 grader (`klt` 0.6.0) it would have turned T1 item 6 green:
`klt signoff` graded a yield citation as passing when `status` was `"pass"` or
`"reported"` — and `"reported"` is exactly what a measurement with no
`target_yield` produces — while consulting neither `sample_size.verdict` nor
the missing-negative-control warning (klayout-tools#2467). That citation would
have rendered `met` on a campaign whose own artifact says its yield estimate is
unsized (0 % over the superseded record; bounded only from below over the
current one) and which has no self-check demonstrating the statistics can
detect a bad design.

**That is no longer the whole story (issue #200).** The grader is now `klt`
0.7.0, which carries the #2467 fix. Measured on the release over this report,
the row would render `unmet` / `undersized_sample` — "evidence exists and is
undersized", said by the tool — rather than `met`. The citation is still not
made, for a reason that did not depend on the grader: the report declares
**no** `negative_control` (`measurements[0].negative_control` is `null`), and
the 0.7.0 grader still renders a campaign with no declared control `met`
(`negative_control: "not_declared"`), so `run-signoff.sh`'s guard 3 — narrowed,
not retired — still refuses the citation. It becomes makeable as an honest
`unmet` once a report that declares a control exists (#215). Citing it is #182's
change, not this one.

That is the trade `signoff/README.md` declines twice already — for the four
items with no `klt` verb behind them, and for item 11's real, clean `klt erc`
envelope that answers two of three rules. The same answer is given here, with
the same reasoning, and it is recorded in `signoff/README.md` § "Why every other
row is `unmet`" rather than only here. The report is committed regardless: the
gap it documents is worth more as a measured artifact than as a sentence.

**The decline is enforced, not merely argued (issue #182), and the enforcement
was narrowed when the grader caught up (issue #200).**
`signoff/run-signoff.sh`'s guard 3 originally refused to render a manifest that
cited a `klt yield` report whose measurements were not sized (`sample_size.verdict`
≠ `sufficient`) or declared no negative control that fired. With `klt` 0.7.0
the grader makes those two judgements itself (`undersized_sample`,
`negative_control_not_detected`), so guard 3 no longer refuses an undersized
sample or a declared control that did not fire; it keeps refusing what the
grader still passes as `met` — a measurement with **no** declared
`negative_control`, and a malformed `sample_size`. Citing *this* report
therefore still fails the signoff run, now naming the missing control only.
Measured on the 0.7.0 release rather than assumed:
`signoff/tests/test_yield_citation_guard.py` renders disposable copies of this
report through the real grader and asserts each status and reason.

What that leaves as the remaining work on item 6 has **changed twice**. It
names two things: a known-bad control and a sized population. The first thing
item 6 needed was design work on ratified row 9 (**#202**) — the bar was not
"enough draws" but **essentially every draw**, because the control's `detected`
verdict is unreachable over a campaign whose empirical yield is zero — and that
is done: the current record meets row 9 on all five draws, the control is
reachable at six, and `sim/pll-lock-mc-negative-control/` is committed and
sized to that arithmetic. What the control waits on is the second thing's
shadow, simulator time: a 50 µs cold-start draw of this DUT overruns the batch
fleet's longest whole-job ceiling (#215, #629), so the control's campaign has
no record and the report above still declares no control. After that the sized
campaign is 183 measurable draws with none of them missing the 1.0 % bound, at
more than two engine-hours a draw as measured — cheaper than previously
estimated in draws, dearer in hours. `klt yield`'s own unreachability from this
repo's pin (klayout-tools#2466) no longer gates the re-run: the reports here
reproduce from `klt-yield-env.sh`.

## Provenance

The bundle layout (a deterministic, re-runnable script that reformats a
committed campaign's own numbers into `klt yield`'s input shape, beside the
committed `mc-samples.json` / `spec-limits.json` / report outputs) follows the
precedent `klayout-tools`' own `docs/cli/yield.md` § "Real canary evidence"
records for the sibling canary `2AMLogic/gf180-sar-adc`
(`sim/mc-cdac-mismatch/yield-evidence/`, that repo's PR #149), per `CLAUDE.md`'s
rule to copy the proven pattern and record provenance where we do. Two
deliberate differences: the script lives under this repo's own `analysis/`
convention (`sim/README.md`) with the `--check` mode that convention requires,
and the inputs are derived from a committed **record**'s table rather than from
raw CSVs, because this campaign's per-trial reduction is not committed (the
record's table is the repo's source of truth for these figures, at the three
decimals it prints — ±0.0005 pp, immaterial against a 0.58–2.07 pp miss).
