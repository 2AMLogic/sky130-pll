# Roadmap

An integer-N ring-oscillator PLL for the sky130 open PDK, designed forward from
a row-by-row ratified spec, with every claim backed by a recorded testbench. It
is a port of the sibling canary gf180-pll, so that one PLL on two open PDKs is
the portability proof ([`README.md`](../README.md)). The checkable target is
the T1 evidence checklist: #380 closes when
[`signoff/tier-report.json`](../signoff/tier-report.json) reports `tier: T1`.

Snapshot from 2026-12-21, `main` @ `7924256`, with later evidence updates
including the 2027-01-02 nominal `pll-lock` run.

This file says what comes next and why. It is not a verdict: the T1 verdict is
[`signoff/tier-report.json`](../signoff/tier-report.json), the per-row rollup
is [`measurements/report.md`](../measurements/report.md), and #380 tracks the
gap to T1. Where this file and those disagree, they are right.

## Where it stands

**Spec.** Rows 0, 1, 9, 19 and 20 of
[`spec/target-spec.md`](../spec/target-spec.md) are ratified (DR-001, DR-002,
DR-003, DR-006). Rows 10 and 13 are DRAFT by explicit decision (DR-006). Every
other numeric row is DRAFT. DR-007 (lock detector), DR-008 (CLK buffer),
DR-009 (consumer clock gaps) and DR-011 (500 MHz plan) are `proposed`. DR-010
is ratified: the operator adopted the `CLK` / `CLK90` interface on 2026-12-06
(#332), which replaces DR-009's gap 1 default; rows 2, 14 and 15 stay DRAFT, and
adoption starts no implementation or campaign. DR-017 is ratified: the LOCK
phase windows missed the DR-007 bands, the bands stay, and a PVT-tracking
window is the selected response (#823).

**Design and layout.** Schematics and netlist snapshots exist for the
PFD/charge pump, loop filter, 5-stage ring VCO, programmable divider, CLK
buffer and the closed-loop top (`design/`). The whole PLL is routed and its LVS
record is a match, 310/310 nets and 579/579 devices
(`layout/pll/reports/20261211-235758-ff0aeb16`, #18 via PR #814). `klt erc`
finds one `VDD` island and one `GND` island on that stream (#156, PR #819). No
integrated LOCK detector exists (#260).

**Evidence, by spec row** (from [the characterization report](../measurements/report.md))

- PASS records exist for rows 2 and 5 (`sim/vco`, `sim/vco-buffered`), 4
  (`sim/divider*`, with Fmax boundaries at N = 4, 5, 25, 63 and 64 over 45
  cells each), 6 and 7 (`sim/loop-ac`), 13's supply-pushing part
  (`sim/vco-supply-pushing`), and 14 and 15 on the buffered CLK pin
  (`sim/clk-output`). All of those rows are DRAFT.
- The [2027-01-02 nominal 10 MHz reference run](../sim/pll-lock/records/20270102-134925-0619027.md)
  adds a PASS on rows 8, 9 and 14. At `tt`, 27 °C and 1.80 V the PLL locked
  in 29.33 µs with 0.402% RMS period jitter and 50.5% duty. The report still
  lists two earlier `sim/pll-lock` records as FAIL on those rows. The
  `sim/pll-lock-mc` record passes on ratified row 9. The full grid at the
  current settings remains outstanding (#218).
- The 1 MHz and 25 MHz records report FAIL on rows 3, 8 and 14. On 2026-12-07 the
  [1 MHz cold-start run](../sim/pll-lock-1mhz/records/20261207-161331-a7dd093.md)
  tested only the nominal point (tt, 27 °C, 1.80 V), with 0/1 passing.
  At 25 MHz, 0/45 points passed on the
  [full PVT grid](../sim/pll-lock-25mhz/records/20261207-113954-d042fa7.md)
  and 0/1 passed in a [separate nominal run](../sim/pll-lock-25mhz/records/20261207-161157-a7dd093.md).
- Row 12: the post-layout startup record passes (`sim/pll-pex`, 45 corners,
  PR #818); the per-block power record of 2026-12-31 has full coverage (225
  block-corners, 135 of them carried from 2026-12-21; all 90 roll-ups at
  100 MHz) but is FAIL on its repeatability control: one VCO stage at
  fs, −40 °C, 1.98 V moved 6.671% in supply current against a 1% limit (#855).
  Row 12 has no numeric budget.
- Rows 10 and 16 have no evidence. Row 18 has drawn-area evidence
  (`layout/area`) and no budget. `sim/pfd-cp`, `sim/loop-ripple` and
  `sim/pll-lock-mc-negative-control` hold zero records.

**T1 checklist** (`klayout-tools==0.10.0`, eleven items, two partitions): 10 of
22 rows met, `tier: null`.

| Item | State | Owner |
|---|---|---|
| 1 Design sources, 9 Testbenches, 10 Hygiene | met, both partitions | none |
| 3 DRC clean | met, both partitions, on the pre-routing record | #459 |
| 8 Characterization report | met, both partitions; no area budget | none |
| 2 Layout stream | unmet; the routed stream is not yet cited | #379 |
| 4 LVS clean | unmet in the report; the match record exists, uncited | #380 (tracker) |
| 5 Corner verification vs ratified spec | unmet; most rows are DRAFT | none |
| 6 Monte Carlo | unmet; negative control not drawn | #215, #182 |
| 7 Post-layout verification | unmet; startup compared, lock not | #21 |
| 11 Power delivery (structural) | unmet; ERC record exists, uncited, see [`t1-gap.md`](t1-gap.md) | #380 (tracker) |

## Now

Of the 26 open issues, 25 carry `loom:blocked`. The remaining issue is the
unlabeled T1 tracker (#380). The Builder queue is empty. The work that can
start is filing what the record already asks for.

1. **File the tracking-window characterization campaign.** DR-017 makes the
   standalone LOCK circuit (#260) conditional on a complete 45/45 physical PVT
   record for the selected PVT-tracking window. No issue tracks that campaign
   (#260, 2026-12-15 recheck). Done when the issue exists and #260 names it as
   its blocker.
2. **Support full grids on the four-hour route (#897).** The nominal
   `pll-lock` point ran as one unsplit 100 µs deck in 6578.4 s under the
   14400 s ceiling (#629). The harness now runs a `simxlong` selection as
   one job per point into one resumable record, tested offline only. The
   grids themselves are #218. The slow corners remain unmeasured under this
   profile.
3. **Re-check the holds on #295 and #98.** #295 (open_pdks re-pin) cites
   #298, now closed. Its remaining dependency is #297's `pll-lock` and
   `pll-lock-mc` re-qualification, itself behind #897. Update #98's cold-start
   evidence with the December 7 band-edge results. The full 10 MHz
   `sim/pll-lock` baseline that #98 needs is still outstanding under #218.

## Next

- **Full-grid closed-loop re-run and first `loop-ripple` record (#218).**
  Depends on #897. Its record is the baseline #98 needs, and it releases
  #127, #166, #159 and the negative-control campaign #215 (then #182, item 6).
- **Closed-loop post-layout comparison (#21, item 7).** Lock time, in-lock
  jitter and duty cycle on the schematic and extracted netlists over the same
  45 points. The routed stream and `klt pex` are in place.
- **PFD/charge-pump campaign (#625, then #250, parent #247).** The one-point
  smoke passed (#290); a whole point needs the deck-list runner to honour the
  worker pool it is asked for (operator ruling on #625, 2026-12-01).
- **Standalone LOCK circuit (#260), then loop integration (#261, #231).**
  Unblocked by Now item 1's record passing.
- **Settle the power record's control (#855).** Every stage is measured, so
  row 12 has a full input for a budget. The 1% control against the 2026-12-21
  record still fails at one corner; how the two runs are compared is a
  maintainer decision.

## Later

- **Fix cold-start lock across PVT (#98).** First: does the fresh full-grid
  record (#218) show a loop-filter problem or a VCO start-up problem?
- **Cite the routed evidence for items 2, 4 and 11 (#379, #380).** The records
  exist; citing them waits on the hold below.
- **Ratify the remaining spec rows (item 5).** First: which DRAFT rows have a
  full-grid record a decision record can stand on? Rows 2, 4, 5, 6 and 7 have
  PASS records today; rows 8 and 14 need the design fix; row 10 needs rows 2
  and 5 ratified plus a charge-pump asymmetry measurement (#250, DR-006).

## Blocked and waiting

- **Artifact-store evidence hold (#459).** The routed record keeps its GDS and
  `drc.json` in the artifact store, not in git (DR-012), and the signoff guard
  cannot read them in a clean checkout. `layout/pll/reports/LATEST` therefore
  still names `20261020-164647-ba142d6`. This waits on a credential-free
  verification path supported by both the repository's guard and the pinned
  `klt signoff`; #379 waits on the same thing.
- **DR-010 follow-ups.** The interface is adopted. The 100 MHz stretch point
  (#858) and the closed-loop / real-output-load check (#859) are unproven; filing
  them authorized no simulation spend.
- **500 MHz Stage A screening (#584, #595, parent #333).** Authorized on
  2026-11-26 up to 300 Spot job-hours. Parked since 2026-11-27 on recovering
  the job ledger, which needs a worker that can read the fleet's job receipts.
- **Upstream** work includes the deck-list runner fix for #625 and a Repo
  Skills release carrying the guard fix for #239.

## Not planned

- A power-down mode (row 17, no power-down in v1) or an integrated-jitter /
  phase-noise spec (row 11, derived-only by design).
- Silicon measurement, or porting gf180-pll numbers in place of a sky130 campaign.
- Relaxing a ratified row to make a result pass ([`CLAUDE.md`](../CLAUDE.md)).

## Open direction questions

1. #584 / #595: is the 300 Spot job-hour authorization still in force while the
   ledger from the 2026-11-27 session is unreconciled, or should Stage A wait
   for a fresh authorization?
2. DR-010: should CLK / CLK90 implementation start now, or only after
   cold-start lock (#98) is fixed on the single-CLK loop?
3. Item 5: which DRAFT rows should be argued for ratification first, given
   rows 2, 4, 5, 6 and 7 have PASS records and no decision record is drafted?
