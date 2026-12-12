# PLL ERC supply record: 20261212-125500-372b29aa

**Supersedes [`20261020-165500-ba142d6`](../20261020-165500-ba142d6/record.md)**
(and, through it, `20260924-041753-c53e7c4`, `20260923-085051-13ecfe9`, and
`20260923-062347-b3abad8`). Issue #156: first whole-PLL `klt erc` run on the
routed PLL stream retained by #814 (issue #18), tracing `VDD` and `GND`
across the full `li1`..`met5` stackup and evaluating `erc.missing_tie` on
`nwell` (`nwell_tie`).

## What was run

```bash
klt artifact get \
  'manifests/artifacts/layout-pll-20261211-235758-ff0aeb16.manifest.json#layout/pll/reports/20261211-235758-ff0aeb16/route-spot-check/pll_top.gds' \
  -o /tmp/pll-156-routed.gds

layout/.venv/bin/klt erc /tmp/pll-156-routed.gds \
  layout/pll/erc-supply-spec.json \
  --top pll_top --pdk sky130 --deck sky130 --format json \
  > layout/pll/erc-reports/20261212-125500-372b29aa/erc.json
```

| Input | Value |
| --- | --- |
| Layout | `layout/pll/reports/20261211-235758-ff0aeb16/route-spot-check/pll_top.gds` (via `manifests/artifacts/layout-pll-20261211-235758-ff0aeb16.manifest.json`) |
| Layout content hash | `sha256:c89a3ce3c4fdfa7a75642e2ea7bfa2c09fb4b3cdfad7ec7a243d667640ed6210` (`provenance.input.content_hash`, matches manifest digest) |
| Spec | `layout/pll/erc-supply-spec.json`, `sha256:6817798c8d090e4c0ecf63b4cfa48854139e9cd2d6a4d2fcdc714d037c92d7b3` (`provenance.spec.content_hash`) |
| `klt` / KLayout | `0.10.1.dev1521+g615fc69ac98d` (commit `615fc69ac98d2372756fe66973c07eb00508152f`) / `0.30.14`, the `layout/requirements.txt` pins; exit code 0, empty stderr |

## Verdict on item 11's own rules

| Rule | Result |
| --- | --- |
| Every declared supply (`VDD`, `GND`) resolves to exactly one island | PASS — `erc_findings` is empty (0 `erc.unconnected_net`) |
| No `erc.supply_short` on a declared supply | PASS — 0 `erc.supply_short` |
| Zero `erc.missing_tie` | PASS (nwell) — `missing_tie_checked: true`, `erc.missing_tie:["nwell_tie"]` checked with 0 findings, `skipped: []`, `inapplicable: []` |

`status: clean_partial`, `erc_status: clean`, `erc_finding_count: 0`.
`clean_partial` reflects sky130's built-in antenna table covering `poly`..`met2`
(no built-in `met3`..`met5` antenna limits); all 161 gate nets report
`antenna_verdict: pass_partial`.

## Per-block supply connectivity cross-check

To ensure a single top-level labeled island cannot hide an omitted block, every
child cell of `pll_top` was cross-checked against the flattened wire/via
connectivity graph (`li1`..`met5` + `licon1`..`via4`) and the routed layout's
supply labels:

| Block | Supply labels in cell | Connected to top `VDD` island | Connected to top `GND` island | Notes |
| --- | --- | --- | --- | --- |
| `pll_top` | `VDD` (`met5.label` 72/5), `GND` (`met4.label` 71/5) | yes | yes | Top-level inter-block supply trunks |
| `pll_pfd_cp__pll_pfd_cp` | `VDD`, `GND` (`met1.label` 68/5) | yes | yes | Analog PFD + charge pump |
| `pll_loop_filter__pll_loop_filter` | `GND` (`met2.label` 69/5) | n/a (passive, no `VDD` pin) | yes | Passive R/C filter (`CP`, `GND`, `VCTRL`) |
| `pll_vco_ring5__pll_vco_ring5` | `VDD`, `GND` (`met1.label` 68/5) | yes | yes | 5-stage ring VCO + buffer |
| `pll_divider_intN__pll_divider_intN` | `VDD`, `GND`, 44× `VPWR`, 44× `VGND` (`met1.label` 68/5) | yes (incl. all 44 `VPWR`) | yes (incl. all 44 `VGND`) | Standard-cell row + `sky130_fd_sc_hd__tapvpwrvgnd_1` tied to promoted `VDD`/`GND` ports |
| `pll_clk_buf__pll_clk_buf` | `VDD`, `GND` (`met1.label` 68/5) | yes | yes | Output clock buffer |

All 44 `VPWR` labels in `pll_divider_intN` land on the single `VDD` island, and
all 44 `VGND` labels land on the single `GND` island. Declaring one name per
physical supply (`VDD` and `GND`) avoids a false `erc.supply_short` between
two names for the same physical net.

## Well and substrate tie verification

Rechecking [klayout-tools#2169](https://github.com/2AMLogic/klayout-tools/issues/2169)
against the pinned `klt 0.10.1.dev1521+g615fc69ac98d` confirmed the defect is
resolved: `klt erc` traces `ties[]` in a separate connectivity graph, so
declaring `nwell_tie` evaluates `erc.missing_tie` cleanly with zero false
`erc.supply_short`.

- **N-well ties (evaluated by `klt erc`)**: `ties[0]` (`nwell_tie`) checks
  every drawn `nwell.drawing` (64/20) shape against `tap.drawing` (65/44,
  dedicated tap layer) narrowed by `nsdm.drawing` (93/44) through `licon1`
  (66/44) to `li1` on `VDD`. Result: 0 `erc.missing_tie`, `checked_by_assertion: []`,
  `checked_by_well_assertion: []`.
- **P-substrate ties (independent geometry + LVS evidence)**: sky130 uses a
  native p-substrate with no drawn `pwell` layer, so no drawn `well_layer`
  exists for a purely marker-driven `ties[]` entry. Independent verification on
  the same routed stream (`sha256:c89a3ce3...ed6210`):
  - **Tap geometry**: all 28 `tap.drawing` (65/44) shapes in `pll_top` are
    contacted via 211 `licon1` (66/44) shapes — 14 N+ nwell taps on `VDD` and
    14 P+ p-substrate taps on `GND` (`pll_pfd_cp`: 8 VDD / 8 GND, 128 `licon1`;
    `pll_vco_ring5`: 3 VDD / 3 GND, 48 `licon1`; `pll_clk_buf`: 2 VDD / 2 GND,
    32 `licon1`; `pll_divider_intN`: 1 VDD / 1 GND from
    `sky130_fd_sc_hd__tapvpwrvgnd_1`, 3 `licon1`; `pll_loop_filter`: 0 taps,
    passive R/C only).
  - **Routed LVS (`layout/pll/reports/20261211-235758-ff0aeb16/record.md`)**:
    `status: match` (310/310 nets, 579/579 devices, 0 errors),
    `net.supply_fragmented: 0`, and `body_verification.status: "verified"`
    (every NMOS body resolves to `GND` through the common substrate, every PMOS
    body resolves to `VDD` through its nwell).

## Old-vs-new

| | `20261020-165500-ba142d6` (unrouted) | this (routed) | Cause |
| --- | --- | --- | --- |
| Layout stream | unrouted `pll_top.gds` (`sha256:5133a0ac…beb4`) | routed `route-spot-check/pll_top.gds` (`sha256:c89a3ce3…ed6210`) | #814 (#18) routed layout |
| Declared supplies | `VPWR`, `VGND` (divider row only) | `VDD`, `GND` (whole PLL) | #156 |
| `erc.missing_tie` | NOT COMPUTED (`no_ties_declared`) | PASS (`nwell_tie` checked, 0 findings) | `ties[]` enabled (#2169 fixed) |
| `erc_finding_count` / `erc_status` / `status` | 0 / clean / clean_partial | 0 / clean / clean_partial | unchanged |
| `gate_count` | 264 | 161 | routed nets merge connected gate fingers |
| Sum of `gate_area_um2` | 158.774 | 158.774 | unchanged (same devices) |
| Largest single `gate_area_um2` | 20.0 | 24.0 | routed gate nets merge parallel gates |
| Worst antenna ratio `li1` (limit 75) | 11.640 | 18.224 | routed interconnect |
| Worst antenna ratio `met1` (limit 400) | 11.717 | 19.849 | routed interconnect |
| Worst antenna ratio `met2` (limit 400) | 11.717 | 335.521 | routed interconnect |
| Every gate's `antenna_verdict` | `pass_partial` | `pass_partial` | unchanged |
