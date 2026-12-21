# DR-018: scope disposition of a 12 MHz-reference, 144 MHz-output clock requirement and a co-generated 30 MHz output

- **Status**: proposed. This record does **not** ratify or edit any spec row:
  rows 2, 3 and 4 stay **DRAFT** and row 9 stays as ratified. It authorizes no
  design change, testbench, simulation or spend. See "Status notes".
- **Date**: 2026-12-21
- **Author**: Builder agent (issue #830)
- **Ratifies against / input to**: #830; input to the eventual ratification of
  row 2 (output band), row 3 (reference input) and row 4 (multiplication ratio)
- **Supersedes**: none

One decision per record. The decision here is **whether the clock interface a
consumer asked of this PLL — a 12 MHz reference, a 144 MHz output, and a 30 MHz
output co-generated from the same VCO — is in scope for v1, and which jitter
observable the 144 MHz output is characterized against**. The 144 MHz output
and the 30 MHz output are answered separately because they do not have the
same answer. The jitter question is answered for the 144 MHz output only: the
consumer levies no jitter bound on the 30 MHz clock.

## Context

A downstream consumer (`2AMLogic/sky130-usb2-phy`) takes this PLL by pinned
reference and designs no PLL of its own. Its requirement, as filed in #830, is
described here only as far as this decision needs:

| Item | Requirement | Status on the consumer's side |
|---|---|---|
| Reference | 12 MHz ± 0.25 % (11.97 – 12.03 MHz), unsynchronized to the consumer's other clocks | ratified |
| Output | 144 MHz = 12 × 12 MHz (143.64 – 144.36 MHz over the reference tolerance) | ratified |
| Jitter | cycle-to-cycle < 5 % of one bit period, i.e. < 4.17 ns at 144 MHz | ratified |
| Jitter | 12-UI accumulated peak-to-peak < 4.17 ns at 144 MHz (its `DR-0001`, Decision 1) | **proposed** |
| Second output | 30 MHz from the same VCO (29.925 – 30.075 MHz) (`DR-0001`, Decision 2) | **proposed** |
| Envelope | −40 to 100 °C (`DR-0001`, Decision 5) | **proposed** |

The three proposed rows come from the consumer's own `DR-0001`, whose header
reads `Status: Proposed`. A later consumer record calls that record
"ratified"; that discrepancy is open on the consumer's side and nothing here
resolves it. **No proposed row is read as ratified by this record.**

Against this repository at `aa0aedbd`:

| Item | This spec | Reading |
|---|---|---|
| Reference | row 3: 1 – 25 MHz, DRAFT | 12 MHz is inside. The committed lock benches drive `REF` at 1, 10 and 25 MHz; none at 12 MHz. |
| Output | row 2: 10 – 200 MHz, DRAFT; row 4: N = 4 – 64, DRAFT | 144 MHz and N = 12 are inside both. No closed-loop record targets 144 MHz (the lock benches target 64 MHz and 250 MHz), and no divider bench declares N = 12. |
| Jitter | row 9: ≤ 1.0 % of the output period, RMS, at `CLK` in lock — **RATIFIED** | A different observable from both consumer forms. Every closed-loop bench that declares row 9 does so at a 250 MHz target. |
| Jitter | row 11: integrated RMS jitter and phase noise "not spec'd", DRAFT | No row carries an accumulated or edge-position figure. |
| Second output | a single `CLK`; `DR-010` adds a quarter-cycle phase output at the output frequency | No second frequency output is specified or proposed. |
| Lock, duty, levels, load | rows 16, 14, 15, all DRAFT | The consumer asks nothing of these: it takes no `lock` signal and states no duty, level or load. |
| Envelope | row 20: −40 to 125 °C, **RATIFIED**, sampled at −40 / 27 / 125 °C | −40 to 100 °C is inside. 100 °C is not a sampled point. |

The consumer's timing constraints put the two clocks in asynchronous groups,
which reads as: what it asks of this PLL is a common frequency source, not a
phase relationship between the two outputs.

**The divider benches.** `sim/divider` declares N = 25; `sim/divider-fmax`
declares N = 4, 5, 25, 63 and 64, 45 cells each, with a lowest verified
boundary of 1175 MHz (`ss` / −40 °C / 1.62 V) on an ideal input; and
`sim/divider-n4`, `-n5`, `-n20`, `-n63` and `-n64` exist. No bench declares
N = 12.

**Closed loop today.** Lock across the PVT grid is not demonstrated at any
reference yet. The most recent records are `sim/pll-lock/records/20260905-193322-0f1934d.md` (10 MHz
reference: 13 PASS, 32 FAIL of 45 points),
`sim/pll-lock-25mhz/records/20261207-113954-d042fa7.md` (25 MHz: 0 of 45) and
`sim/pll-lock-1mhz/records/20261207-161331-a7dd093.md` (1 MHz, nominal point
only: 0 of 1). `docs/ROADMAP.md` records rows 3, 8 and 14 as FAIL in every
closed-loop record and tracks the cold-start fix at #98. A 12 MHz bench would
meet that problem before it said anything about 12 MHz.

**Scale, open loop only.** From this repository's own sweep
`sim/vco/records/20261130-070036-4154748.md` (45 PVT points, `VCTRL` 0.8 – 1.6 V
in ten values), counting where a frequency falls among a point's swept values:

| Frequency | What it is | Between swept values | Outside the swept values |
|---|---|---|---|
| 144 MHz | `CLK`; the VCO rate on the present single-`CLK` loop | 24 of 45 | below the lowest swept value at 21 (`VCTRL` = 0.8 V reads 145.1 – 243.6 MHz there) |
| 288 MHz | the VCO rate under `DR-010` at a 144 MHz `CLK` | 45 of 45 | none |
| 720 MHz | the VCO rate a co-generated 30 MHz output forces | 42 of 45 | above the highest swept value at the three `ss` / 1.62 V points (tops 692.0, 713.5 and 713.2 MHz) |
| 1440 MHz | the next multiple of 720 MHz | 1 of 45 | above the highest swept value at 44 |

"Below the lowest swept value" is not "out of reach": the sweep stops at
`VCTRL` = 0.8 V and characterizes nothing below it. These are open-loop
frequencies of the bare ring, not closed-loop results. The record asks that
top-of-band figures be re-measured at `reltol=1e-4` before they are quoted as
numbers, its own audit having moved the `VCTRL` = 1.6 V point by +1.35 %
(tt / 27 °C / 1.80 V, 1.034 to 1.048 GHz). They are cited here for scale
only.

**`DR-010` has an operator ruling.** On 2026-12-06 the operator chose `adopt`
on #332: a 2x VCO with an I/Q ÷2 for `CLK` and `CLK90`, rows 2, 14 and 15
staying DRAFT. That ruling authorizes no implementation, campaign or
ratification, and the index still lists `DR-010` as `proposed` at `aa0aedbd`.
At a 144 MHz `CLK` that interface runs the VCO at 288 MHz. It is not the
arrangement a 30 MHz output forces, so this record has to say whether the two
coexist. `DR-009` (single `CLK`, 25 / 50 / 100 MHz as row-2 campaign inputs)
and `DR-011` (500 MHz feasibility plan, #333) are both `proposed` and address
different requirements.

This record follows `DR-009`'s form: a disposition of a consumer's clock
requirement, with no design change.

## Decision

"In scope" here means this PLL is the block that carries the operating point,
is designed to it and will be evidenced against it, and no draft envelope
excludes it. It does not mean the operating point is demonstrated, and it
ratifies nothing.

**144 MHz from a 12 MHz reference — in scope for v1 (recommended; proposed).**
The reference, the output and the ratio each sit inside a DRAFT row, 12 MHz
between two references the lock benches already exercise, and the operating
point needs no topology this PLL does not already have: `CLK` at 144 MHz on
the present single-`CLK` loop, or 288 MHz in the VCO under `DR-010`. It is a
recorded operating point that evidence is owed to, not a capability claimed
today. The rows stay DRAFT.

**30 MHz co-generated from the same VCO — not in v1 scope (recommended;
proposed).** 144 MHz and 30 MHz are in the ratio 24 : 5, so one integer-N VCO
divided to both must run at a multiple of their least common multiple,
720 MHz: ÷5 gives 144 MHz and ÷24 gives 30 MHz. 1440 MHz, the next multiple,
is above the highest swept value at 44 of the 45 open-loop points, so 720 MHz
is the only practical rate. Four things argue against taking it into v1 now:

- **The VCO does not reach it everywhere.** 720 MHz lies above the highest
  swept value at the three `ss` / 1.62 V points, whose tops are 692.0, 713.5
  and 713.2 MHz at `VCTRL` = 1.6 V, 20 mV below the 1.62 V supply. Over the
  reference tolerance the band is 718.2 – 721.8 MHz. That is a coverage miss at
  the slow corner and the low supply before any loop is closed, subject to the
  re-measure caveat above. The charge pump's usable `VCTRL` headroom on this
  rail is already a recorded design cost (`DR-001`).
- **It is a new interface, not an operating point.** The spec has a single
  `CLK`. This adds two fixed output dividers (÷5 and ÷24) and a second output.
  `design/` holds the programmable divider and the `DR-010` I/Q ÷2 block; no
  fixed ÷5 or ÷24 divider exists.
- **It does not coexist with `DR-010` at one VCO rate** (see below).
- **Its status is proposed.** The 30 MHz interface clock is the consumer's own;
  that this PLL is its source is `DR-0001` Decision 2, which is `proposed`.

The consumer should route the 30 MHz source elsewhere. Revisit only when all
of these hold: the consumer ratifies Decision 2 as written; an open-loop record
at `reltol=1e-4` shows the ring reaching 721.8 MHz with stated margin at every
row 19 × 20 × 1 PVT point, `ss` / 1.62 V included; and the operator approves a
schedule. A revisit is a staged plan of the kind `DR-011` sets out for 500 MHz,
under its own record.

**How this coexists with `DR-010`.** At a 144 MHz `CLK`, `DR-010` runs the VCO
at 288 MHz and derives `CLK` and `CLK90`; the dual-frequency interface would
run it at 720 MHz and derive 144 MHz and 30 MHz. One VCO in one operating
point cannot be both. Neither arrangement produces the other's outputs: an I/Q
÷2 of 720 MHz gives 360 MHz with a quarter-cycle pair, and a ÷5 of 720 MHz
gives 144 MHz in 72° steps, not 90°. They coexist only as two configurations
of one ring, whose swept range brackets both rates at most PVT points, with two
output-divider sets; a top level carrying both would be a superset of either.
This record chooses nothing between them and does not reopen `DR-010`: the
2026-12-06 ruling stands. The 144 MHz recommendation is delivered at 288 MHz
under `DR-010` or at 144 MHz on the present single-`CLK` loop, never at
720 MHz.

**Which divider is in the loop** (only if a 720 MHz arrangement is ever
pursued). The total division from VCO to phase detector is 60 in either
placement, 720 MHz = 60 × 12 MHz, so loop gain does not choose between them.
What differs is the strapped value, and `CLK`'s phase relative to `REF`:

| Feedback taken from | Programmable N | Fixed ÷5 | `CLK` phase relative to `REF` |
|---|---|---|---|
| the 144 MHz output (assumed) | 12 | inside the loop | fixed by the loop |
| the VCO | 60 | outside the loop | one of five VCO cycles, 1.389 ns apart, set by the ÷5's start state |

This record assumes feedback from the 144 MHz output, N = 12. It is the
convention this repository's lock benches and `DR-010` use (the feedback
counter takes `CLK`; `N` is `CLK` / `Fref`), it is how the consumer states the
ratio, and an edge-position observable referenced to `REF` needs a `CLK` whose
phase is fixed to `REF`. Both 12 and 60 are inside draft row 4.

**Row 2 is an output band.** Row 2 is headed "Output band" and bounds `CLK`.
This record reads it as not bounding an internal VCO rate: `DR-010`, which the
operator adopted, puts the VCO at 2 × `CLK`, up to 400 MHz at the band's top,
while leaving row 2 DRAFT and unchanged. Under that reading a 720 MHz VCO
behind a 144 MHz `CLK` is inside row 2. The reading is not written into row 2
today and this record does not put it there; confirming it belongs to row 2's
own ratification record. Either way row 2 says nothing about whether the VCO
reaches 720 MHz. That is evidence, and at three PVT points the open-loop record
does not reach it.

**If consumer `DR-0001` Decision 2 is not ratified as written.** The two
recommendations come apart.

- The 144 MHz recommendation stands unchanged. It never needed the 720 MHz VCO,
  and its inputs, the 12 MHz reference and the 144 MHz output, are ratified on
  the consumer's side without Decision 2.
- The 30 MHz recommendation becomes moot: there is nothing to decline. Any
  replacement (another co-generated frequency, or another way of sourcing the
  30 MHz clock) is a new requirement to file against this record, not a
  reading of it.
- The consumer should not wait on Decision 2 to treat 144 MHz as in scope, and
  should not read this record as committing this PLL to a 30 MHz output under
  any wording of Decision 2.

**Jitter observables for the 144 MHz output.** Three quantities are in play.
They are different observables, and this record claims no conversion between
any two of them.

1. **Row 9 (ratified; the characterization target).** Period jitter ≤ 1.0 % of
   the output period, RMS, at `CLK` in lock: the population standard deviation
   of consecutive post-lock periods over their mean
   (`sim/harness/measure_waveform.py`, `period_jitter`). At 144 MHz one period
   is 6.944 ns, so the bound restates as 69.4 ps RMS, a derived restatement
   and not the spec'd quantity. It is stated over the row 19 × 20 × 1 PVT grid
   plus a local-mismatch Monte Carlo population under a DC-quiet supply. The
   144 MHz output is characterized against this row, and row 9 is not changed.
2. **Cycle-to-cycle jitter < 4.17 ns at 144 MHz (ratified on the consumer's
   side).** 4.17 ns is 5 % of the 83.33 ns bit period and 60 % of one 144 MHz
   unit interval. It bounds adjacent-period differences, which `period_jitter`
   does not compute. `sim/harness` has no cycle-to-cycle reducer, so this is a
   harness addition and then a measurement. It is reported beside row 9, never
   derived from it.
3. **12-UI accumulated peak-to-peak < 4.17 ns at 144 MHz (proposed on the
   consumer's side).** The consumer defines it as "the maximum deviation of
   the position of the 12th rising edge of the 144 MHz oversampling clock from
   its ideal position (12 x 6.944 ns = 83.33 ns after a reference edge),
   minimized over the choice of reference edge, over the PLL's full jitter
   characterization interval". It is an edge-position observable referenced to
   `REF`, and no reducer exists for it; `DR-011` already records that no
   absolute time-interval-error reducer is evidenced. It is not adopted as a
   target while it is `proposed`. If the consumer ratifies it, it needs a
   reducer, a stated `CLK`-to-`REF` alignment responsibility and a defined
   characterization interval (see Consequences).

**Evidence still missing before 144 MHz is a claim.** None of this is
authorized by the record.

- A 12 MHz lock bench. It would be a sibling of `sim/pll-lock-25mhz`, N = 12,
  144 MHz target, and it depends on the cold-start lock fix (#98).
- A divider bench at N = 12, and at N = 60 only if a 720 MHz arrangement is
  ever pursued.
- VCO coverage at 144 MHz: the sweep extended below `VCTRL` = 0.8 V at the 21
  points where 144 MHz lies below the lowest swept value, open loop. At those
  points the operating point would sit where the sweep reports no slope.
- Jitter at 144 MHz against row 9: every closed-loop row-9 record is taken at
  a 250 MHz target. The cycle-to-cycle reducer is additional.
- If `DR-010` delivers the output: the `DR-010` interface itself, which its
  ruling authorizes no one to build yet.

## Alternatives considered

- **Take both outputs into v1 through a 720 MHz VCO.** Rejected: it accepts a
  coverage miss at three PVT points and a new interface for a requirement that
  is `proposed` on the consumer's side, at a VCO rate `DR-010` cannot share.
  Would need to be true to revisit: the three conditions listed under the
  30 MHz decision.
- **Decline both.** Rejected for the 144 MHz output: the reference, the output
  and the ratio sit inside DRAFT rows 2, 3 and 4, and the operating point
  needs no topology this PLL lacks. Declining it would send a consumer
  elsewhere for a point this block is designed to cover. The cold-start lock
  miss is a reason the evidence is owed, not a reason the point is out of
  scope.
- **Edit rows 2, 3 or 4 to name these frequencies.** Rejected: that would
  write an operating point into the spec without evidence. Rows change only
  through their own records after a campaign, and #830 asks for no spec
  change.
- **Adopt the consumer's jitter metric as this PLL's target.** Rejected: row 9
  is ratified and is not changed here; the consumer's forms are different
  observables with no reducer; and one of them is `proposed`. They are
  reported beside row 9 instead.
- **Defer the whole answer until the consumer's `DR-0001` is settled.**
  Rejected: the 12 MHz reference and the 144 MHz output are ratified on the
  consumer's side and do not depend on `DR-0001`, so an answer is owed now.
  The 30 MHz answer, not in v1, is itself the routing signal the consumer
  asked for.
- **Fold this into `DR-010` or `DR-011`.** Rejected: `DR-010` is a phase output
  at the output frequency and `DR-011` a feasibility plan for a 500 MHz
  output. This record coordinates with both and reopens neither.
- **A 1440 MHz VCO.** Rejected: above the highest swept value at 44 of 45
  open-loop points.
- **Treat the consumer's `DR-0001` as ratified.** Rejected: its header reads
  `Status: Proposed`, and its status is the consumer's to settle.

## Consequences

- **For the consumer.** 144 MHz from a 12 MHz reference is a supported
  operating point to design to, unratified here and undemonstrated today. The
  co-generated 30 MHz output is not in v1: route its source elsewhere. No
  `lock` signal, duty, level or load is owed to this consumer beyond rows 14,
  15 and 16 as they stand.
- **Evidence owed, none of it spent.** The five items under "Evidence still
  missing". A 12 MHz lock bench is another 45-point closed-loop campaign with
  the wall-clock cost the `sim/pll-lock` benches carry; that cost is not
  estimated here. A cycle-to-cycle reducer is a new harness capability.
- **An alignment question for any edge-position metric.** Under `DR-010` the
  consumer inherits the reset and alignment responsibility for `CLK` relative
  to the reference (`DR-010`, Consequences), and the ÷2 stage does not fix
  `CLK`'s alignment to the 2x grid by construction (`DR-010`, as corrected by
  #344). A metric that measures `CLK` edges from a `REF` edge therefore does
  not mean the same thing on the single-`CLK` loop and under `DR-010`. Which
  interface delivers 144 MHz, and who owns that alignment, must be settled
  before such a metric is measured.
- **Row 2's campaign gains an operating point.** The tuning-range campaign
  that ratifies row 2 should carry 144 MHz as an explicit operating point
  across the PVT set, reported as a pass or a recorded miss, as `DR-009` did
  for 25, 50 and 100 MHz. Row 2 stays DRAFT and no number in it changes.
- **The 30 MHz output is a declared gap**, with the revisit conditions recorded
  above rather than a plan.
- No spec row changes. Nothing under `design/` or `sim/` changes.

## Status notes

Stays `proposed` until the operator rules on #830. The PR that carries this
record says `Part of #830`, not a closing reference, so the issue stays open
for that ruling. Accepting this record does not ratify row 2, 3 or 4, does not
change row 9, and does not adopt or reopen `DR-009` or `DR-010`.

It settles nothing on the consumer's side: the ratified / proposed split in
Context is the consumer's to resolve.

Facts here were checked against `origin/main` at `aa0aedbd` on 2026-12-21.
Re-check before relying on them: the `DR-010` index status, whose ratification
PR is outstanding; the consumer's `DR-0001` status; the closed-loop records
under #98; and the open-loop sweep, once its top-of-band re-measure exists.
