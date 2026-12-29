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
| ss / -40 / 1.62 | 3.636 | 9.499 |

All are inside 1.5-4.0 ns and 4.5-10.0 ns. The slow/fast ratios are 1.95
and 1.95, against band ratios of 2.67 and 2.22. This is three of 45 points,
one input, ideal 10 fF loads. The record grades `INCONCLUSIVE` as a subset.

## Decision

**Proposed, not ratified:** set `W_acq` and `W_rel` directly with fixed
`sky130_fd_sc_hd__buf_4` delay chains on `REF` and `FBCLK`. The absolute time
reference is the propagation delay of the cell itself. There is no
calibration source and no tap control. No band, port or cell-library change
is requested.

**Operator decision called out:** whether to drop the tracking window that
#823 selected. The case for it is that the fixed chain is measured in band at
the points that bounded earlier chains, while the tracking route still has no
source that holds. The case against is the margin: 0.36 ns (7%) at the fast
release point and 0.50 ns (5%) at the slow one, before loading, layout and
mismatch, with no way to trim after fabrication.

## Alternatives considered

- **Keep tracking and build a `buf_4`-timed source for `trkcal`.** Stays
  within DR-017. Not excluded and not characterized. Its interval has the
  same cell-delay spread as the direct chain, and tap quantization and mux
  offsets are added on top. See
  [`DESIGN.md`](../../design/lock-detector/DESIGN.md#absolute-time-reference-recommendation-issue-899)
  for the calculation. This is the next candidate if this record is rejected.
- **Non-standard-cell timing element** (on-chip RC or current-charged
  capacitor). Uncharacterized here. It would need its own decision record.
- **Require a known `REF` frequency, or add a configuration input.** Would
  change the interface or row 3. Not proposed.
- **Revise the bands.** Not proposed; the measurements above do not call
  for it.

## Consequences

- On ratification, #901 characterizes the loaded chains on the full 45-point
  grid. A miss there rejects the candidate and is recorded as a miss.
- Stage counts can move only within a factor of 0.926-1.053 of the measured
  delays before one release endpoint leaves the band.
- Two 138-cell chain pairs (one per input) replace the two 181-cell selectable
  lines and the source: about 2072 um2 of cells against 4384 um2, placement
  free. Switching current is not measured.
- Until ratification and usable hardware, #845 stays blocked and spec row 16
  stays DRAFT. DR-007 stays proposed.

## Status notes

Ratification is an operator action on this record (approval of a ratifying
change, as with DR-017). Merging the PR that adds it does not ratify it.
