# DR-010: proposal for a quarter-cycle phase output (2x VCO + I/Q ÷2) versus a multiplied-clock output

- **Status**: ratified (interface only). The operator chose `adopt` on
  2026-12-06 (#332); the approval and merge of the ratification PR that records
  it here is the ratifying action. This record does **not** ratify or edit any
  spec row; rows 2, 14 and 15 stay **DRAFT**. See "Status notes".
- **Date**: 2026-10-19
- **Author**: Builder agent (issue #339)
- **Ratifies against / input to**: #339 and the operator's ruling on #332;
  input to the eventual ratification of row 2 (output band)
- **Supersedes**: none (`DR-009` is preserved as history; see "Context")
- **Amended**: 2026-10-20, issue #344 (corrections marked *[corrected by #344]*;
  status unchanged by that amendment). 2026-12-25, issue #332: the 2026-12-06
  `adopt` ruling and the later evidence are recorded

One decision per record. The decision here is **which interface, if any, v1
should add for a clock at a quarter-cycle offset from `CLK`**: a direct
quarter-cycle phase output, or a multiplied-clock output. The full analysis is
in `docs/phase-output-proposal.md`.

## Context

`DR-009` proposed keeping a single `CLK` and left that scope decision
proposed until the operator answered #332. On 2026-10-19 the operator
selected the option that requests a proposal for an additional phase or
multiplied-clock output instead of accepting `DR-009`'s single-output
default. `DR-009` is not edited to say otherwise: its default is the option
the operator declined to accept, and it remains the record of the original
reasoning. This record is the follow-on `DR-009` called for.

As filed, this record did not select a topology on the operator's behalf; the
operator has since adopted the one below (see "Decision"). It does not ratify a
numeric target, approve implementation, authorize simulation spend, or fold in
#333 (the 500 MHz consumer request, which is a separate decision). The buffered
output and its validation remain owned by `DR-008`, #232, #303 and #304.

## Decision

**Adopted (operator ruling, 2026-12-06, #332):** add a quarter-cycle phase interface, `CLK` plus
`CLK90`, produced by running the existing 5-stage ring at 2x the output
frequency and deriving both outputs from a reset-defined I/Q ÷2, with the
feedback counter taking its input from `CLK`. No multiplied clock is exported
in v1. *[corrected by #344: the quarter-cycle relationship is conditional, not
exact by construction. CLK90 lags CLK by 180·D degrees of the output period
(D = 2x-clock high fraction) plus 180·δ/T2 for a flop clock-to-output
difference δ: 90° only at 50 % input duty with matched paths. The interface
therefore depends on a consumer phase window that is not recorded in `DR-009`
(see the study's budget section). The study does not select this option.]*
*[2026-12-25: a consumer window has since been recorded on #332. It is a DRAFT,
unratified requirement; see "Evidence after this record was written".]*

Adoption selects the interface. It takes effect through the approval and merge
of the ratification PR, and by itself starts no implementation or simulation
spend: each further step needs its own scoped issue
(`docs/phase-output-proposal.md` §6).

## Alternatives considered

- **Direct taps from the 5-stage ring.** Rejected: the ring offers 36° phase
  steps, so no tap is at 90° (nearest error 18°).
- **Even-stage or differential ring with native quadrature.** Rejected for v1:
  it replaces the VCO and orphans the committed VCO, jitter and lock
  evidence. Would need to be true to revisit: a row-9 or row-13 campaign that
  already motivates a differential ring (`design/vco/DESIGN.md`).
- **Export a 2x or 4x clock.** Rejected as the recommendation: 2x leaves the
  quarter-cycle derivation (and reset/alignment responsibility) with the
  consumer *[corrected by #344: counting both edges of the 2x clock, quarter-cycle
  edges are available to the consumer at 50 % duty, with the same 180·D
  dependence, so the P2 vs. M2 comparison must count edges the same way on both
  sides]*; 4x moves the fast clock and its
  distribution to the consumer and raises the exported frequency to 800 MHz at
  the band edge. Revisit on a ratified consumer requirement for a fast clock.
- **Keep the `DR-009` single-output default.** Not rejected on its merits here;
  it is the operator's call, and it is the cheapest option. It leaves the
  consumer's delay-element derivation and its PVT drift in place.

## Consequences

- On adoption: the VCO must cover 2x the output band, so the row-2 tuning-range
  campaign scope doubles at the top; a `CLK90` output, a matched buffer and an
  I/Q ÷2 cell are added; every `design/top`-dependent record from before the
  change describes a different circuit and any new record must say so.
- Costs not yet known: the `CLK`-to-`CLK90` skew from mismatch, the effect of
  the ÷2 stage on the recorded row-9 miss, power at 2x, and startup alignment
  *[corrected by #344: ordering is fixed by the topology; alignment to the
  2x grid is not]*.
- Doubling the operating frequency does not by itself show that Kvco doubles or
  that loop dynamics are unchanged: Kvco at the 2x operating point is unmeasured
  and the loop gain is unchanged only if it doubles *[corrected by #344]*.
- The consumer inherits the duty/path tolerance it can accept and the
  reset/alignment responsibility for `CLK` relative to the reference; neither
  is recorded.
- Nothing in this record changes a ratified row, the rows 14/15 bounds, or the
  evidence `DR-008` owes.

## Behavioral study (issue #344)

`sim/phase-quadrature-model/` (record `20261020-001830-e786d18`) tested the topology with a
PDK-free event model: closed-form agreement on all declared cases, a
defeating control against an assumed perfect-quarter-cycle generator, and
ordering preserved across startup states, reset release and clock stop/restore.
It does not model metastability, transistor behavior, PVT, loading or jitter.
Its recommendation for #332 and the bounded next validation request are in
`docs/phase-output-proposal.md` §10.3. No result selects a topology or changes
a spec row.

## Evidence after this record was written

All of it is **simulated**, not measured silicon. The sections above are the
reasoning as of the proposal and the #344 study.

- #387 (PR #398): 2x-VCO duty at one corner (tt / 27 °C / 1.80 V), 50.3 - 50.6 %,
  oscillating up to 400 MHz. No ÷2 stage was simulated.
- #422 (PR #423): transistor-level I/Q ÷2 (`design/divider-iq/`) driven by the
  2x VCO over the DR-003 PVT set. Records
  `sim/vco-2x-iq-25mhz/records/20261110-182507-04538e4.md` and
  `sim/vco-2x-iq-50mhz/records/20261110-183741-04538e4.md`: 45/45 pass each
  under the original frequency, mean phase lag and duty checks. Both
  open-loop grades predate mandatory pairing of one CLK90 rising edge per
  complete settled CLK cycle.
  CLK-to-CLK90 offset 89.1 - 94.4 deg (25 MHz) and 89.5 - 96.0 deg (50 MHz).
  Limits: open-loop VCO, 10 fF stand-in load on each output, and DRAFT
  thresholds (consumer window 90 ± 81 deg and ± 72 deg before pad, skew and
  jitter terms; spec row 14 duty 45 - 55 %).
- #858: the 100 MHz output stretch point (200 MHz VCO), graded by the same
  open-loop bench and grading method over the DR-003 PVT set. Record
  `sim/vco-2x-iq-100mhz/records/20261226-163327-4cb608d.md`: 45/45 pass
  under the original reducer's frequency, phase and duty checks.
  CLK-to-CLK90 offset 90.1 - 97.8 deg, CLK duty 50.0 - 50.6 %, CLK90 duty
  48.9 - 49.6 %, CLK 99.62 - 100.1 MHz. Limits: open-loop VCO, 10 fF
  stand-in load on each output, and DRAFT thresholds (consumer window
  90 ± 54 deg before pad, skew and jitter terms; spec row 14 duty 45 - 55 %).
  The original grade predates the full-cycle pairing rule. The builder
  reported that replaying the job's waveform dumps with that rule paired
  every cycle at all 135 swept values, including 39 of 39 at
  each graded row, with the same figures. The waveform dumps were retained
  as scratch files. [Builder's replay report](https://github.com/2AMLogic/sky130-pll/pull/882#issuecomment-8100450149)

**Still unproven:**

- Full-cycle pairing at 25 and 50 MHz (#422) and independent verification of
  the reported 100 MHz pairing replay (#858) require the original waveforms or
  equivalent edge evidence. All three original runs also predate the checks
  that CLK runs throughout the measurement window and that a bracket with any
  unusable swept measurement fails, including an absent or unreadable dump,
  nonfinite samples or an incomplete sampling grid. The committed tables show
  three reported values per bracket at every corner. Replay with these checks
  remains outstanding at all three frequencies.
- Closed-loop behaviour with real output loads at 100 MHz remains unproven.
  The 25 and 50 MHz loaded closed-loop campaign (#859) recorded 73 passes
  and 17 per-deck timeout failures across 90 points with 1 pF on each output
  ([point ledger](../../sim/pll-iq-25mhz/README.md#point-ledger)). The timed-out
  points remain misses.

## Status notes

History: the record was filed `proposed`. On 2026-11-10 the operator asked for
PVT-corner and simulated ÷2 evidence before adoption (#422). After that
evidence passed, the operator chose `adopt` on 2026-12-06 (attended
`/fleet:decide` round `20261206-r27`, on #332), with rows 2, 14 and 15 staying
DRAFT and the 100 MHz stretch point (#858) and closed-loop behaviour with a
real output load (#859) as follow-ups.

Ratification applies at a PR head carrying a current EE-key approval, and a
market-key approval where the procedure requires it. The approval and merge of
that PR is the ratifying action. No `sim/` record, schematic, netlist or layout
is added or changed by it.
