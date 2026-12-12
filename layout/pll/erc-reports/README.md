# `layout/pll/erc-reports/` — `klt erc` supply-spec evidence (T1 item 11)

Append-only records of `klt erc` runs against this repo's PLL layout, driven
by [`../erc-supply-spec.json`](../erc-supply-spec.json). They are the
**structural power-delivery** evidence T1 **item 11** is graded from — added
to `klayout-tools`' `docs/design-evidence-tiers.md` on 2026-09-17
(klayout-tools#2025). Stood up by issue #147.

`LATEST` names the current record. Read that record's `record.md` **first**;
its `erc.json` is the raw evidence the record summarises.

Same rules as `../reports/`: a record, once written, is never edited or
deleted. A re-run mints a new record that names the one it supersedes.

## Reproducing a record

```bash
klt artifact get \
  'manifests/artifacts/layout-pll-20261211-235758-ff0aeb16.manifest.json#layout/pll/reports/20261211-235758-ff0aeb16/route-spot-check/pll_top.gds' \
  -o /tmp/pll-156-routed.gds

layout/.venv/bin/klt erc /tmp/pll-156-routed.gds \
  layout/pll/erc-supply-spec.json \
  --top pll_top --pdk sky130 --deck sky130 --format json \
  > layout/pll/erc-reports/<record-id>/erc.json
```

Each record's `record.md` states the exact layout record it was run against,
both content hashes (`provenance.input` / `provenance.spec`), and the `klt`
build used. **Check the hashes before trusting a record**: `klt erc`'s verdict
depends on two inputs, not one, and a report pinned to only the layout cannot
be re-verified against the declarations it was actually run with.

The current record (`20261212-125500-372b29aa`, issue #156) is produced with
this repo's pinned `klt` (`layout/requirements.txt` →
`klayout-tools @ 615fc69ac98d2372756fe66973c07eb00508152f`) **and** its pinned
`klayout` engine (`klayout==0.30.14`) against the routed PLL stream retained by
#814 (issue #18). Earlier records (kept unedited below) measured the unrouted
floorplan stream (`VPWR`/`VGND` on the divider row only) under older pins.

## What the current record does and does not establish

**Does**:

1. **Whole-PLL supply connectivity**: both declared supplies (`VDD` and `GND`)
   resolve to exactly one electrical island across the full `li1`..`met5`
   stackup — zero `erc.unconnected_net`, zero `erc.supply_short`. Per-block
   cross-checks confirm every block that uses a rail (`pll_pfd_cp`,
   `pll_vco_ring5`, `pll_clk_buf`, `pll_divider_intN` including all 44 `VPWR`
   and 44 `VGND` labels, and `pll_loop_filter` on `GND`) lands on that single
   top-level island.
2. **N-well tie connectivity (`erc.missing_tie`)**: `klayout-tools#2169` is
   resolved in the pinned build (`ties[]` runs in a separate connectivity
   graph). `ties[0]` (`nwell_tie`) evaluates `erc.missing_tie` on every drawn
   `nwell.drawing` (64/20) shape through `tap.drawing` (65/44) + `nsdm.drawing`
   (93/44) + `licon1` (66/44) to `li1` on `VDD`: 0 findings, `skipped: []`,
   `inapplicable: []`, `missing_tie_checked: true`.
3. **P-substrate ties & LVS corroboration**: sky130 has a native p-substrate
   with no drawn `pwell` layer. Independent tap-geometry inspection on the same
   routed stream confirms all 28 `tap.drawing` shapes (14 N+ on `VDD`, 14 P+ on
   `GND`, 211 `licon1` contacts) are contacted to their rails, and the routed
   LVS record (`layout/pll/reports/20261211-235758-ff0aeb16/record.md`)
   establishes `status: match` (310/310 nets, 579/579 devices, 0 errors),
   `net.supply_fragmented: 0`, and `body_verification.status: "verified"`.

**Does not**:

1. **Nothing about IR drop or electromigration.** Those are `klt power`'s
   *analysis* question and are deliberately outside item 11, which asks only
   the *structural* one: is the supply connected to what it powers.
2. **No built-in `met3`..`met5` antenna limits.** Sky130's built-in antenna
   table covers `poly`..`met2`, so `klt erc` reports `status: clean_partial`
   and `antenna_verdict: pass_partial` on all 161 gate nets.
3. **Does not advance `layout/pll/reports/LATEST` or `signoff/block-manifest.json`.**
   The layout pointer (#459) and signoff manifest updates are tracked
   separately.

## Records

Newest first. `LATEST` names the current one.

| Record | Layout record | `klt` | KLayout engine | Verdict on item 11's rules |
| --- | --- | --- | --- | --- |
| [`20261212-125500-372b29aa`](20261212-125500-372b29aa/record.md) | `20261211-235758-ff0aeb16` (routed `route-spot-check/pll_top.gds`) | `0.10.1.dev1521+g615fc69ac98d` (**the pin**) | `0.30.14` (**the pin**) | whole-PLL `VDD`/`GND` one island each (PASS); 0 `erc.supply_short` (PASS); `erc.missing_tie` `nwell_tie` (PASS) + independent P-sub tap & LVS `body_verification: verified` |
| [`20261020-165500-ba142d6`](20261020-165500-ba142d6/record.md) — superseded | `20261020-164647-ba142d6` (unrouted) | `0.6.0` | `0.30.10` | divider-only `VPWR`/`VGND` PASS; `erc.missing_tie` NOT COMPUTED |
| [`20260924-041753-c53e7c4`](20260924-041753-c53e7c4/record.md) — superseded | `20260924-041509-c53e7c4` (unrouted) | `0.6.0` | `0.30.10` | divider-only `VPWR`/`VGND` PASS; `erc.missing_tie` NOT COMPUTED |
| [`20260923-085051-13ecfe9`](20260923-085051-13ecfe9/record.md) — superseded | `20260923-084911-13ecfe9` (unrouted) | `0.6.0` | `0.30.12` | same verdict; kept unedited |
| [`20260923-062347-b3abad8`](20260923-062347-b3abad8/record.md) — superseded | `20260906-195205-4a08c71` (unrouted) | `0.5.0+g2f64ab88bfcc` | `0.30.10` | same verdict; kept unedited |
