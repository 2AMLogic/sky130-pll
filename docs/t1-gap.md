# Gap to T1

**This file is a pointer, not a verdict.** This block's T1 verdict of record
is [`signoff/tier-report.json`](../signoff/tier-report.json), rendered by
`klt signoff --manifest` from the committed block manifest
[`signoff/block-manifest.json`](../signoff/block-manifest.json) and re-checked
in CI by `bash signoff/run-signoff.sh --check`.
[`signoff/README.md`](../signoff/README.md) explains every row: what each met
row does and does not say, why each unmet row is unmet, and what would change
it. Read those, not a hand-maintained table here.

As rendered today: the manifest declares `kind: "mixed-signal"` (the
programmable divider, built from `sky130_fd_sc_hd` standard cells, is the
digital partition; everything else is analog; see `signoff/README.md`'s "Block
kind" section for the boundary). The report reads **9 of 22 T1 rows met** —
items 1, 3, 9 and 10 once per partition (items 1, 9 and 10 from
`klt signoff --attest` envelopes), and item 8 (characterization report)
for the analog partition only — and `tier: null`. Item 8's row means only
that `measurements/report.md` is the artifact the item names. It does not
mean any spec row is met. That report itself records FAIL rows (lock time,
row 8, among them) and rows with no evidence. `python3
signoff/readme-manifest-consistency.py` (in `npm run check:ci`) fails if the
count or the kind stated in this paragraph stops matching the report and the
manifest.

The checklist is `klayout-tools`'
[`docs/design-evidence-tiers.md`](https://github.com/2AMLogic/klayout-tools/blob/main/docs/design-evidence-tiers.md),
graded at the version this repo pins for signoff (`klayout-tools==0.10.0`, eleven items).
The report records which copy of the checklist it graded against
(`source_doc`, `source_doc_content_hash`).

What remains below is the one per-item read too detailed for the report's
rows: item 11, which `signoff/README.md` §4 declines to cite and points here
for.

## Item 11 in detail

Added to the checklist 2026-09-17 (klayout-tools#2025). It is the
**structural** power-delivery question — *is the supply connected to what it
powers* — graded from a `klt erc` supply-spec run. IR drop and
electromigration (`klt power`) are the *analysis* question and stay
deliberately outside it.

**What is on record** (issue #147, updated for the routed layout in issue #156):

- [`layout/pll/erc-supply-spec.json`](../layout/pll/erc-supply-spec.json) —
  the supply spec for the routed `li1`..`met5` stackup (`VDD`, `GND`, and
  `ties[0]` = `nwell_tie`), with every layer/datatype resolved from the
  sky130A PDK's `sky130A.lyp` **and** cross-checked against klayout-tools'
  curated sky130 deck layer table.
- [`layout/pll/erc-reports/20261212-125500-372b29aa/`](../layout/pll/erc-reports/20261212-125500-372b29aa/record.md)
  (named by `layout/pll/erc-reports/LATEST`) — the committed `klt erc --deck
  sky130 --format json` report against #814's retained routed stream
  (`layout/pll/reports/20261211-235758-ff0aeb16/route-spot-check/pll_top.gds`,
  `sha256:c89a3ce3...ed6210`), content-hash-pinned to both layout and spec.

**What that run establishes**:

1. **Whole-PLL single-island supplies**: `VDD` → one electrical island, `GND`
   → one electrical island, zero `erc.unconnected_net`, zero
   `erc.supply_short`. Per-block cross-checks confirm every block that uses a
   rail (`pll_pfd_cp`, `pll_vco_ring5`, `pll_clk_buf`, `pll_divider_intN`
   including all 44 `VPWR` and 44 `VGND` labels, and `pll_loop_filter` on
   `GND`) lands on that single top-level island.
2. **N-well ties evaluated by `klt erc`**: `klayout-tools#2169` is resolved in
   the pinned build (`0.10.1.dev1521+g615fc69ac98d`), so `nwell_tie` evaluates
   `erc.missing_tie` cleanly (`missing_tie_checked: true`, 0 findings,
   `skipped: []`, `inapplicable: []`).
3. **P-substrate ties & LVS corroboration**: sky130 has a native p-substrate
   with no drawn `pwell` layer. Independent tap-geometry inspection confirms
   all 28 `tap.drawing` shapes (14 N+ on `VDD`, 14 P+ on `GND`, 211 `licon1`
   contacts) are contacted to their rails, and the routed LVS record
   (`layout/pll/reports/20261211-235758-ff0aeb16/record.md`, closed #18 via
   #814) establishes `status: match` (310/310 nets, 579/579 devices, 0
   errors), `net.supply_fragmented: 0`, and `body_verification.status:
   "verified"`.

**What remains before `signoff/tier-report.json` reflects item 11:**
`signoff/block-manifest.json` has not yet been updated to cite the routed LVS
and ERC records (the layout `LATEST` pointer is tracked in #459, and signoff
manifest updates are tracked separately).

A fourth gap — reproducibility rather than evidence — is **closed** (issue
#157, 2026-09-23). The first committed report was produced with a `klt` newer
than `layout/requirements.txt`'s pin of the day (`klayout-tools==0.4.0`),
whose `klt erc` predated both `stackup[0].active_layer` and the `provenance`
block, so it could not be regenerated from the pin. The pin is now
`klayout-tools==0.6.0`, both layout flows were re-run at it, and the
`erc-reports/LATEST` record of that day was produced by the pinned build. The
superseded record is kept unedited; the record it superseded records the
measured `0.4.0`-vs-`0.6.0` difference (216 "gates" vs 213 — the old pin
counted this block's three poly resistors as gates and understated every
antenna ratio by ~2.9×).

That fix left one reproducibility gap of its own: `layout/requirements.txt`
pinned `klayout-tools` but not the `klayout` engine it runs on, so a cold
install of that pin could resolve whatever `klayout` engine PyPI had current
that day — a bare `pip install 'klayout-tools==0.6.0'` resolves
`klayout==0.30.12`, not the `0.30.10` that build's own engine-mismatch
warning names as tested against — and made `klt` warn on every
`drc`/`extract`/`lvs`/`erc` call. Closed by **issue #167**:
`layout/requirements.txt` now also pins `klayout==0.30.10`, both layout flows
and the ERC run were re-run at it, and `erc-reports/LATEST` is the current
record. The per-gate antenna attribution moved (131 of 213 gates), but every
aggregate figure and the verdict on item 11's rules did not.

## Keeping this file honest

- The verdict lives in `signoff/`. If this file and `signoff/tier-report.json`
  disagree, the report is right and this file is stale.
- The checklist upstream is versioned and **has changed item count before**
  (it grew item 11, *Power delivery (structural)*, on 2026-09-17,
  klayout-tools#2025). A `klt` pin bump re-renders the report against the new
  checklist; re-read the section above when that happens.
- Never relax a row to make it read better. A miss is recorded as a miss
  (root `CLAUDE.md`).
