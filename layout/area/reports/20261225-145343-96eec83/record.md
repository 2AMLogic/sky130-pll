# PLL layout area record: 20261225-145343-96eec83

Drawn layout area per block and for the top cell, read from existing GDS with no new placement or routing (issue #856). These are measurements of the drawn extent, **not an area budget**, and nothing here grades spec row 18, which stays DRAFT with no number. Every value is labelled with the layout it came from and whether that layout is placed only or routed.

- **Spec row(s)**: 18

## Overall verdict: PASS

PASS means the measurement's own checks held; there is no area bound to pass or fail.

- [x] Divider bounding box of the placed stream equals `layout/pll/reports/20261020-164647-ba142d6/compose.divider_intN.response.json`
- [x] Routed stream SHA-256 matches its entry in `manifests/artifacts/layout-pll-20261211-235758-ff0aeb16.manifest.json`
- [x] Top cell and all five blocks measured in every stream

## Corner coverage

Drawn area is a property of the mask geometry. It does not change with process corner, voltage or temperature, so the one number per block below covers every point of the corner set (tt/ff/ss/sf/fs, 1.62/1.80/1.98 V, -40/27/125 C). No per-corner table is given because it would repeat the same value 45 times.

## Definitions

- Bounding-box area: width x height of the smallest axis-aligned rectangle enclosing every BOUNDARY, BOX and PATH element of the cell and everything it instantiates, on all layers. TEXT labels are not geometry. Includes empty space.
- Standard-cell / device area: for a block, the sum over the block cell's direct instances of each instance's footprint -- the `areaid.standardc` (81/4) outline for a sky130 standard cell, the drawn bounding box of the generated cell (including any guard ring or well it draws) for a device. Shapes drawn directly in the block cell (routing) are not counted. For the top cell, the sum of the five blocks. It is a sum, not a geometric union.

## Source streams

| Layout | State | SHA-256 of the GDS read | Stream |
|---|---|---|---|
| placed | placed only | `5133a0ac0340a28a736414a3f6664a036b6a3361498ddfbbf2ba5ca8583abeb4` | `layout/pll/reports/20261020-164647-ba142d6/pll_top.gds` |
| routed spot-check | routed | `c89a3ce3c4fdfa7a75642e2ea7bfa2c09fb4b3cdfad7ec7a243d667640ed6210` | `layout/pll/reports/20261211-235758-ff0aeb16/route-spot-check/pll_top.gds` |

## Areas (um^2)

| Block | Cell | Layout | State | Bounding box, W x H (um) | Bounding-box area (um^2) | Standard-cell / device area (um^2) | Instances | GDS SHA-256 |
|---|---|---|---|---|---|---|---|---|
| vco_ring5 | `pll_vco_ring5__pll_vco_ring5` | placed | placed only | 40.710 x 17.120 | 696.955 | 185.234 | 6 | `5133a0ac0340a28a736414a3f6664a036b6a3361498ddfbbf2ba5ca8583abeb4` |
| vco_ring5 | `pll_vco_ring5__pll_vco_ring5` | routed spot-check | routed | 71.565 x 50.350 | 3603.298 | 543.466 | 6 | `c89a3ce3c4fdfa7a75642e2ea7bfa2c09fb4b3cdfad7ec7a243d667640ed6210` |
| pfd_cp | `pll_pfd_cp__pll_pfd_cp` | placed | placed only | 300.840 x 26.270 | 7903.067 | 625.730 | 17 | `5133a0ac0340a28a736414a3f6664a036b6a3361498ddfbbf2ba5ca8583abeb4` |
| pfd_cp | `pll_pfd_cp__pll_pfd_cp` | routed spot-check | routed | 327.160 x 90.420 | 29581.807 | 1884.627 | 17 | `c89a3ce3c4fdfa7a75642e2ea7bfa2c09fb4b3cdfad7ec7a243d667640ed6210` |
| loop_filter | `pll_loop_filter__pll_loop_filter` | placed | placed only | 322.400 x 403.800 | 130185.120 | 110824.890 | 5 | `5133a0ac0340a28a736414a3f6664a036b6a3361498ddfbbf2ba5ca8583abeb4` |
| loop_filter | `pll_loop_filter__pll_loop_filter` | routed spot-check | routed | 326.550 x 408.550 | 133412.003 | 110860.322 | 5 | `c89a3ce3c4fdfa7a75642e2ea7bfa2c09fb4b3cdfad7ec7a243d667640ed6210` |
| divider_intN | `pll_divider_intN__pll_divider_intN` | placed | placed only | 204.160 x 3.200 | 653.312 | 554.287 | 42 | `5133a0ac0340a28a736414a3f6664a036b6a3361498ddfbbf2ba5ca8583abeb4` |
| divider_intN | `pll_divider_intN__pll_divider_intN` | routed spot-check | routed | 228.375 x 78.590 | 17947.991 | 555.538 | 43 | `c89a3ce3c4fdfa7a75642e2ea7bfa2c09fb4b3cdfad7ec7a243d667640ed6210` |
| clk_buf | `pll_clk_buf__pll_clk_buf` | placed | placed only | 16.810 x 25.120 | 422.267 | 55.212 | 4 | `5133a0ac0340a28a736414a3f6664a036b6a3361498ddfbbf2ba5ca8583abeb4` |
| clk_buf | `pll_clk_buf__pll_clk_buf` | routed spot-check | routed | 29.085 x 35.350 | 1028.155 | 190.622 | 4 | `c89a3ce3c4fdfa7a75642e2ea7bfa2c09fb4b3cdfad7ec7a243d667640ed6210` |
| pll_top | `pll_top` | placed | placed only | 704.140 x 448.920 | 316102.529 | 112245.353 | 74 | `5133a0ac0340a28a736414a3f6664a036b6a3361498ddfbbf2ba5ca8583abeb4` |
| pll_top | `pll_top` | routed spot-check | routed | 768.095 x 520.950 | 400139.090 | 114034.575 | 75 | `c89a3ce3c4fdfa7a75642e2ea7bfa2c09fb4b3cdfad7ec7a243d667640ed6210` |

## What these figures are not

- A **placed only** stream draws no inter-device interconnect. Its extent is a floorplan's extent, not a finished block area: routing, taps, guard rings and supply distribution are absent.
- A **routed** stream is the routed spot-check build of its own layout record; it is not the layout `layout/pll/reports/LATEST` ships. Which layout is canonical is open (issue #459). Its device generators draw more per device than the placed build's, so the two columns are not one layout before and after routing.
- The placement is not area-optimised, and the top bounding box is mostly empty space. No lock detector is in either layout.
- No simulation, DRC or LVS was run for this record.

## Reproduce

```
klt artifact get 'manifests/artifacts/layout-pll-20261211-235758-ff0aeb16.manifest.json#layout/pll/reports/20261211-235758-ff0aeb16/route-spot-check/pll_top.gds' -o <dir>/pll_top.gds
python3 layout/bin/measure_area.py --placed layout/pll/reports/20261020-164647-ba142d6/pll_top.gds \
  --routed <dir>/pll_top.gds \
  --routed-manifest manifests/artifacts/layout-pll-20261211-235758-ff0aeb16.manifest.json \
  --compose-response layout/pll/reports/20261020-164647-ba142d6/compose.divider_intN.response.json \
  --record-id 20261225-145343-96eec83
```

The same values are in `area.json` beside this file.
