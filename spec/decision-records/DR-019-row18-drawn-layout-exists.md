# DR-019: Row 18 wording: drawn layout exists; still DRAFT, no budget

- **Status**: proposed (an operator ratifies it; agents do not self-ratify)
- **Date**: 2026-12-25
- **Author**: Loom Builder agent
- **Ratifies against / input to**: issue #856 (spec row 18)
- **Supersedes**: N/A, no earlier record covers row 18.

## Context

Row 18 (area) and the "Area" section of `spec/target-spec.md` said "no layout
exists". That has been false since drawn layout of every block was committed
under `layout/pll/reports/`. Issue #856 records the drawn areas under
`layout/area/reports/`, so the spec text would have contradicted the evidence
listed against its own row.

## Decision

Correct the statement of fact: drawn layout exists and its extent is recorded.
Row 18 stays DRAFT, no area budget is set or proposed, and no other row changes.

## Alternatives considered

- **Leave the text.** Rejected: it is false, and the generated report copies it.
- **Set a sky130 budget from the measured values.** Rejected: out of scope for
  #856. A budget read off the layout it would grade constrains nothing, the
  placed build is an unrouted floorplan, and which layout is canonical is open
  (#459).
- **Port gf180-pll's 0.15 mm².** Rejected for the reason the section already
  gives: it is a 180 nm figure.

## Consequences

- The report can list area evidence against row 18. A `PASS` there means only
  that the measurement's own checks held; there is no bound to meet.
- A budget still has to be argued in its own decision record, including whether
  it bounds bounding-box or cell/device area, and on which layout.

## Status notes

Stays `proposed` until an operator ratifies it. Ratifying it sets no budget.
