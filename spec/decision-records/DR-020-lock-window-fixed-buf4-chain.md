# DR-020: LOCK phase windows from a fixed `buf_4` delay chain

- **Status**: proposed. An operator ratifies it; agents do not self-ratify.
  DR-017 governs until then.
- **Date**: 2026-12-29
- **Author**: Builder agent (issue #899)
- **Ratifies against / input to**: issue #899; input to #901, #845 and #260
- **Supersedes**: on ratification only, DR-017's selection of a PVT-tracking
  window (its "Decision" section). DR-017's bands, invariants and 45-point
  evidence gate are kept.

## Context

DR-017 selected a PVT-tracking window (#823, option `a`) over a fixed-cell
swap (option `b`). The tracking prototype `trkcal` passes with calibration
intervals of 1.8 and 5.5 ns supplied by the testbench. It copies those
intervals; it does not create them. The first internal source
(`cal-s25`, a standard-cell delay chain) misses the release floor (#844).

At the time of the ruling the fixed `buf_4` chain `trk` (38 and 100 stages)
had only a nominal measurement. Record
[`lt-20261229-102207-069213`](../../sim/lockdet-timing/phase/records/lt-20261229-102207-069213.json)
now measures its rising delays at three points:

| Point (process / C / V) | `W_acq` (ns) | `W_rel` (ns) |
|---|---:|---:|
| ff / -40 / 1.98 | 1.864 | 4.861 |
| tt / 27 / 1.80 | 2.540 | 6.633 |
| ss / -40 / 1.62 | 3.636 | 9.500 |

The record is three of 45 points, one input, ideal 10 fF loads, and grades
`INCONCLUSIVE` as a subset.

A fourth point was then measured in review of PR #902. It is a **reviewer's
local single-corner probe, not an evidence record** (the same deck and
reducer, only the temperature changed, klt 0.10.0, ngspice 47; to repeat it:
[`probe_fixed_chain.py`](../../design/lock-detector/timing/probe_fixed_chain.py)):

| Point (process / C / V) | `W_acq` (ns) | `W_rel` (ns) |
|---|---:|---:|
| ss / 125 / 1.62, 38 / 100 stages | 3.809 | 9.979 |
| ss / 125 / 1.62, 101 release stages | 3.809 | 10.078 (MISS) |

The measured 38 / 100 chains are inside both bands at all four points, but the
hot release headroom is **20.7 ps (0.2%)**. The 0.500 ns slow release margin
holds only for the three points of the batch record.

## Decision

**Proposed, not ratified:** set `W_acq` and `W_rel` directly with fixed
`sky130_fd_sc_hd__buf_4` delay chains on `REF` and `FBCLK`. The absolute time
reference is the propagation delay of the cell itself. There is no
calibration source and no tap control. No band, port or cell-library change
is requested.

**Operator decision called out:** whether to drop the tracking window that
#823 selected. The case for it is that the fixed chain has no source, codes or
recalibration and is measured in band at the four points above. The case
against is the margin, before loading, layout and mismatch, with no way to
trim after fabrication: at 100 release stages 0.361 ns at the fast point and
0.021 ns at the hot slow point; for acquisition (38 stages) 0.364 ns and
0.191 ns.

## Alternatives considered

- **Keep tracking and build a `buf_4`-timed source for `trkcal`.** Stays
  within DR-017. Not built or simulated. An estimate from the committed
  records puts both bands within reach at ff, tt and ss / -40 C: 25-38 source
  stages for acquisition and 91-95 for release, for every tap code the model
  allows. It predicts more slow release margin than the fixed chain (0.645 ns)
  and less fast margin (0.236 ns), with no hot data. It costs the source, tap
  control and recalibration that the fixed chain does not have. See
  [`DESIGN.md`](../../design/lock-detector/DESIGN.md#absolute-time-reference-recommendation-issue-899).
  This is the next candidate if this record is rejected.
- **Non-standard-cell timing element** (on-chip RC or current-charged
  capacitor). Uncharacterized here. It would need its own decision record.
- **Require a known `REF` frequency, or add a configuration input.** Would
  change the interface or row 3. Not proposed.
- **Revise the bands.** Not proposed; the measurements above do not call
  for it.

## Consequences

- On ratification, #901 characterizes the loaded chains on the full 45-point
  grid. A miss there rejects the candidate and is recorded as a miss.
- The 100-stage release count is a measured starting point, not a ratified
  value. Assuming delay proportional to stage count (not measured), and from
  the extremes of the four points, the release chain may have 93-100 stages
  and the separately sized acquisition chain 31-39. About 96 release stages
  would split the release margin (predicted 4.667 and 9.580 ns, not
  simulated). #901 picks the counts from loaded full-grid data.
- A rising width in band does not ensure a correct capture: at 25 MHz and 70%
  duty the release tap can still carry the previous cycle's high when the next
  edge arrives. The evaluator in #901 / #845 must tie each capture to its own
  cycle, and DR-017's falling-edge records are carried along with the rising
  widths.
- Two 138-cell chain pairs (one per input) replace the two 181-cell selectable
  lines and the source: about 2072 um2 of cells against 4384 um2, placement
  free. Switching current is not measured.
- Until ratification and usable hardware, #845 stays blocked and spec row 16
  stays DRAFT. DR-007 stays proposed.

## Status notes

Ratification is an operator action on this record (approval of a ratifying
change, as with DR-017). Merging the PR that adds it does not ratify it.
