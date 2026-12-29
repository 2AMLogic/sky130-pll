# Work Plan

<!-- guide:plan-body:start -->
_Generated: 2026-12-28T19:48:31Z (snapshot; compare against live labels)_
## Operator Attention: Merge-Risk-Hold Pileup

Judge-approved PRs under a hold (`loom:blocked` or `loom:operator`) — a human merge decision, or the prerequisite shown, is missing.

_None._

## Very Important

`loom:very-important` (one counts per workspace); every stage takes these first.

- **#629**: sim: a whole pll-lock/loop-ripple PVT point (100 us) exceeds the batch fleet's whole-job ceiling; decide how a measure point is executed off-worker *(held)*

## Important

`loom:important`; taken before unlabelled work.

- **#21**: Run closed-loop post-layout PLL verification (T1 item 7) *(held)*
- **#98**: Closed-loop cold-start lock convergence still broadly fails across PVT after #95's loop-filter re-size *(held)*
- **#215**: sim(pll-lock-mc-negative-control): draw the six-trial control campaign and grade it with klt yield *(held)*
- **#218**: sim: re-run sim/pll-lock's full grid (and mint sim/loop-ripple's first record) at the tolerance settings #210 declared *(held)*
- **#379**: T1 item 2 (layout): cite the PLL layout stream for both partitions with an artifact-anchored envelope *(held)*
- **#459**: layout: re-point reports/LATEST at the buffered-top record once klt can verify artifact-store evidence *(held)*
- **#844**: design: generate and safely update the LOCK phase-window calibration on chip *(held)*
- **#855**: Complete the row 12 power record: bracket 100 MHz at three hot corners and add the output buffer *(held)*

## Ready

Human-approved issues (`loom:issue`) ready for implementation — excluding held (`loom:blocked`/`loom:operator`/`loom:frozen`), `loom:building`, and issues with an open linked PR (native admission `OPEN_PR`; listed under Issues with Open PRs).

_None._

## Issues with Open PRs (Not Dispatchable)

`loom:issue` issues an open linked PR already holds — native admission would refuse them (`OPEN_PR`); listed with the PR and its stage, not counted above.

_None._

## In Progress

Issues currently being built (`loom:building`).

- **#858**: DR-010 follow-up: grade CLK/CLK90 at the 100 MHz stretch point (200 MHz VCO)

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

- **#882**: sim(vco-2x-iq-100mhz): grade DR-010 CLK/CLK90 at the 100 MHz stretch point: PASS 45/45

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides), and PRs marked `*(draft: not queued)*` are drafts the Champion queue skips.

_None._

## Proposed

Issues carrying `loom:curated`.

- **#21**: Run closed-loop post-layout PLL verification (T1 item 7) *(curated)* *(held)*
- **#98**: Closed-loop cold-start lock convergence still broadly fails across PVT after #95's loop-filter re-size *(curated)* *(held)*
- **#159**: sim: no VCO supply-pushing or transient rail-ripple campaign exists, so spec row 13 cannot be derived *(curated)* *(held)*
- **#166**: sim: measure transient VDD/VCTRL ripple-in-lock of the assembled loop (DR-006 row 13 Budget 1, part 2) *(curated)* *(held)*
- **#182**: signoff: cite T1 item 6 once row 9's Monte Carlo campaign has a negative control and a sized population *(curated)* *(held)*
- **#215**: sim(pll-lock-mc-negative-control): draw the six-trial control campaign and grade it with klt yield *(curated)* *(held)*
- **#239**: Guard: recognize bounded explicit /tmp mktemp templates while preserving containment *(curated)* *(held)*
- **#250**: sim: deliver standalone PFD pump full-PVT campaign evidence *(curated)* *(held)*
- **#297**: Re-qualify cited sim reference records under open_pdks f6eeac7 (part of #295) *(curated)* *(held)*
- **#629**: sim: a whole pll-lock/loop-ripple PVT point (100 us) exceeds the batch fleet's whole-job ceiling; decide how a measure point is executed off-worker *(curated)* *(held)*
- **#844**: design: generate and safely update the LOCK phase-window calibration on chip *(curated)* *(held)*
- **#855**: Complete the row 12 power record: bracket 100 MHz at three hot corners and add the output buffer *(curated)* *(held)*
- **#858**: DR-010 follow-up: grade CLK/CLK90 at the 100 MHz stretch point (200 MHz VCO) *(curated)*

## Proposed (Architect / Hermit)

- **#231**: design: add the digital lock output spec row 16 asks for (top-level has no LOCK port) *(architect)* *(held)*
- **#247**: sim: add a standalone PFD/charge-pump characterization campaign (UP/DN asymmetry, Icp, compliance) *(architect)* *(held)*
- **#867**: Remove the private KltBatchBackend artifact resolver alias *(hermit)* *(held)*
- **#873**: Retire unused private report renderer re-exports and their blanket compatibility test *(hermit)* *(held)*

## Epics

_None._

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 0 |
| Very important | 1 |
| Important | 8 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 0 |
| In Progress (`loom:building`) | 1 |
| Held, no other bucket | 9 |
| PRs awaiting review | 1 |
| Approved PRs awaiting merge | 0 |
| Curated | 13 |
| Architect / Hermit proposals | 4 |
| Active epics | 0 |
<!-- guide:plan-body:end -->
