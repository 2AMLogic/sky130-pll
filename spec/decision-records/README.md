# Decision records

One file per decision, DR-NNN-<slug>.md. See CLAUDE.md.

## Index

| Record | Subject | Status |
|---|---|---|
| [DR-001](DR-001-supply-flavor-scope.md) | Supply flavor scope (row 0) | see record |
| [DR-002](DR-002-row1-supply-range-ratification.md) | Row 1 supply range ratification | see record |
| [DR-003](DR-003-corner-and-temperature-scope.md) | Corner and temperature scope (rows 19/20) | see record |
| [DR-004](DR-004-pll-lock-cold-start-nudge-and-window.md) | `sim/pll-lock` cold-start nudge and widened window | see record |
| [DR-005](DR-005-pll-lock-cold-start-initial-conditions.md) | `sim/pll-lock` cold-start initial conditions | see record |
| [DR-006](DR-006-statistical-rows-ratification.md) | Statistical rows ratification | see record |
| [DR-007](DR-007-lock-detector-provisional-contract.md) | Provisional `LOCK` detector contract (row 16 stays DRAFT) | proposed |
| [DR-008](DR-008-clk-output-load-and-buffer-scope.md) | Provisional 1 pF `CLK` characterization load and buffered-output regression scope (rows 14/15 stay DRAFT) | proposed |
| [DR-009](DR-009-phase-output-scope-and-consumer-clock-gaps.md) | Scope disposition of a phase-shifted / multiplied clock output and related consumer clock gaps (gap 1 default replaced by DR-010; gaps 2 and 3 remain; row 2 stays DRAFT) | proposed |
| [DR-010](DR-010-phase-or-multiplied-output-proposal.md) | Adopted: quarter-cycle phase output (2x VCO + I/Q ÷2) vs. multiplied-clock output; follow-on to DR-009 on the operator's #332 response (rows 2/14/15 stay DRAFT) | ratified |
| [DR-011](DR-011-500mhz-feasibility-plan.md) | Bounded feasibility plan for a proposed 500 MHz clock output (rows 2/14 stay DRAFT, row 9 unchanged; no stage authorized) | proposed |
| [DR-012](DR-012-evidence-bytes-in-artifact-store.md) | Raw run evidence goes to the artifact store; git keeps the manifest and the Markdown record (no spec row touched) | ratified |
| [DR-013](DR-013-locktiming-evidence-in-artifact-store.md) | The LOCK timing runner stores its group bytes in the artifact store; git keeps manifests and the JSON records (supersedes one sentence of DR-012; no spec row touched) | ratified |
| [DR-014](DR-014-spiceinit-not-stored-evidence.md) | The boilerplate `.spiceinit` is not staged as run evidence (narrows what DR-012 stores; no spec row touched) | ratified |
| [DR-015](DR-015-pinned-boilerplate-not-stored-evidence.md) | Boilerplate files pinned by (name, sha256) are not staged as run evidence (extends DR-014; no spec row touched) | proposed |
| [DR-016](DR-016-resumed-run-dedupes-with-pointer.md) | A resumed run does not re-store bytes already committed under the record it resumed from; the manifest entry carries `supplied_by` (narrows DR-014's rejected dedupe; no spec row touched) | proposed |
| [DR-017](DR-017-phase-window-miss-response.md) | Measured phase-window band miss and selection of a PVT-tracking window (operator ruling on #823). Proportional scaling predicts a release miss at other tap counts. | ratified |
| [DR-018](DR-018-usb2-phy-consumer-clock-scope.md) | Scope disposition of a consumer's 12 MHz-reference, 144 MHz-output clock requirement and a co-generated 30 MHz output (rows 2/3/4 stay DRAFT, row 9 unchanged) | proposed |
| [DR-019](DR-019-row18-drawn-layout-exists.md) | Row 18 wording: drawn layout exists and its extent is recorded (row 18 stays DRAFT, no budget) | proposed |
| [DR-020](DR-020-lock-window-fixed-buf4-chain.md) | Set the `LOCK` phase windows with a fixed `buf_4` delay chain in place of DR-017's tracking window (bands unchanged; row 16 stays DRAFT) | proposed |

The "Status" column is authoritative only for records added with this index;
for earlier records, the record's own header is the source of truth.

Adding or removing a record edits this index, which the item 10 signoff
inventory pins: the same PR must run the re-attestation chain documented in
`signoff/README.md` ("Adding or removing a decision record").
