# Work Plan

<!-- guide:plan-body:start -->
_Generated: 2026-12-01T13:24:00Z (snapshot; compare against live labels)_
## Operator Attention: Merge-Risk-Hold Pileup

Judge-approved PRs under a hold (`loom:blocked` or `loom:operator`) — a human merge decision, or the prerequisite shown, is missing.

_None._

## Very Important

`loom:very-important` (one counts per workspace); every stage takes these first.

- **#215**: sim(pll-lock-mc-negative-control): draw the six-trial control campaign and grade it with klt yield *(held)*
- **#629**: sim: a whole pll-lock/loop-ripple PVT point (100 us) exceeds the batch fleet's whole-job ceiling; decide how a measure point is executed off-worker *(held)*

## Important

`loom:important`; taken before unlabelled work.

- **#218**: sim: re-run sim/pll-lock's full grid (and mint sim/loop-ripple's first record) at the tolerance settings #210 declared *(held)*
- **#244**: sim: record divider Fmax boundaries across PVT for digital T1 characterization *(held)*
- **#584**: Run the 500 MHz Stage A screening campaign on Spot and record measured job-hours *(held)*
- **#595**: Recover the Stage A Spot ledger after the November 27 worker handoff *(held)*
- **#625**: sim: run one cp PVT point as several decks of one batch job so a whole pfd-cp point fits the fleet's whole-job ceiling *(held)*

## Ready

Human-approved issues (`loom:issue`) ready for implementation — excluding held (`loom:blocked`/`loom:operator`/`loom:frozen`), `loom:building`, and issues with an open linked PR (native admission `OPEN_PR`; listed under Issues with Open PRs).

_None._

## Issues with Open PRs (Not Dispatchable)

`loom:issue` issues an open linked PR already holds — native admission would refuse them (`OPEN_PR`); listed with the PR and its stage, not counted above.

_None._

## In Progress

Issues currently being built (`loom:building`).

- **#297**: Re-qualify cited sim reference records under open_pdks f6eeac7 (part of #295)

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

- **#678**: docs(design): move the loop-ac, pll and pfd-cp-resolution citations to their f6eeac7 records

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides).

_None._

## Proposed

Issues carrying `loom:curated`.

- **#18**: Get the PLL netlist-vs-layout LVS-clean via klt (T1 item 4) *(curated)* *(held)*
- **#21**: Run post-layout (PEX) verification for the PLL netlist (T1 item 7) — blocked on klayout-tools klt pex *(curated)* *(held)*
- **#98**: Closed-loop cold-start lock convergence still broadly fails across PVT after #95's loop-filter re-size *(curated)* *(held)*
- **#159**: sim: no VCO supply-pushing or transient rail-ripple campaign exists, so spec row 13 cannot be derived *(curated)* *(held)*
- **#166**: sim: measure transient VDD/VCTRL ripple-in-lock of the assembled loop (DR-006 row 13 Budget 1, part 2) *(curated)* *(held)*
- **#182**: signoff: cite T1 item 6 once row 9's Monte Carlo campaign has a negative control and a sized population *(curated)* *(held)*
- **#215**: sim(pll-lock-mc-negative-control): draw the six-trial control campaign and grade it with klt yield *(curated)* *(held)*
- **#232**: design: CLK is the raw VCO node — add an output stage so rows 14/15 have a pin to measure *(curated)* *(held)*
- **#233**: sim: no sky130 power measurement exists, so spec row 12 cannot be re-budgeted *(curated)* *(held)*
- **#239**: Guard: recognize bounded explicit /tmp mktemp templates while preserving containment *(curated)* *(held)*
- **#244**: sim: record divider Fmax boundaries across PVT for digital T1 characterization *(curated)* *(held)*
- **#259**: design: characterize LOCK timing primitives and watchdog over PVT *(curated)* *(held)*
- **#297**: Re-qualify cited sim reference records under open_pdks f6eeac7 (part of #295) *(curated)*
- **#298**: Re-qualify cited layout reference records under open_pdks f6eeac7 (part of #295) *(curated)* *(held)*
- **#584**: Run the 500 MHz Stage A screening campaign on Spot and record measured job-hours *(curated)* *(held)*
- **#595**: Recover the Stage A Spot ledger after the November 27 worker handoff *(curated)* *(held)*
- **#625**: sim: run one cp PVT point as several decks of one batch job so a whole pfd-cp point fits the fleet's whole-job ceiling *(curated)* *(held)*
- **#636**: sim(jitter-floor): measure the null-control floor at the 20 ps grid so the current pll-lock-mc record can be restated *(curated)* *(held)*

## Proposed (Architect / Hermit)

- **#231**: design: add the digital lock output spec row 16 asks for (top-level has no LOCK port) *(architect)* *(held)*
- **#247**: sim: add a standalone PFD/charge-pump characterization campaign (UP/DN asymmetry, Icp, compliance) *(architect)* *(held)*
- **#434**: Collapse the layout klt pin narrative: 156 comment lines for 2 pins, with stale copies in layout/README.md and setup-venv.sh *(hermit)* *(held)*
- **#554**: Remove the unused mim_cap_ff helper with the incorrect C1 example *(hermit)* *(held)*
- **#610**: Stop recomputing historical DRC violations from the current PLL layout *(hermit)* *(held)*

## Epics

_None._

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 0 |
| Very important | 2 |
| Important | 5 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 0 |
| In Progress (`loom:building`) | 1 |
| Held, no other bucket | 14 |
| PRs awaiting review | 1 |
| Approved PRs awaiting merge | 0 |
| Curated | 18 |
| Architect / Hermit proposals | 5 |
| Active epics | 0 |
<!-- guide:plan-body:end -->
