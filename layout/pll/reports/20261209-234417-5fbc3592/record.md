# PLL layout record: 20261209-234417-5fbc3592

Device-level layout of the closed-loop PLL schematic (`design/top/netlist/top.spice`), drawn by `layout/bin/run-pll-layout-flow.sh` (issue #16). Read this file first; everything else in this directory is the raw `klt` evidence it summarises.

- **Spec row(s)**: none -- none. This flow draws a device-level, *unrouted* floorplan of design/top/netlist/top.spice and checks it against the schematic's own device set (issue #16) -- every record it mints says so itself under 'What this layout is not': no simulation is run from the layout, so it makes no claim against any spec/target-spec.md row. Area (row 18) is deliberately NOT cited: the placed sizes this record reports are an unrouted floorplan's extent, not a block area, and reporting them against a row whose target is 'a budget, not a result' would read as evidence toward an area number this flow cannot yet support. Revisit this declaration when routing closes (issue #18) and an area result becomes meaningful.
- **Supersedes**: `20261209-190714-3dc696f5` (the newest record when this one was minted; it is kept unedited)

## Overall verdict: PASS

- [x] Every device card in the schematic netlist drew a layout primitive -- pfd_cp: 60 -> 60, loop_filter: 5 -> 5, vco_ring5: 26 -> 26, divider_intN: 42 -> 42, clk_buf: 4 -> 4
- [x] Every MOS device is a sky130 1.8 V core device (DR-001) -- no 3.3 V-class device is drawn -- sky130_fd_pr__nfet_01v8, sky130_fd_pr__pfet_01v8
- [x] `pfd_cp`: the `(class, W, L)` device multiset extracted from the drawn GDS equals the schematic's -- MOS 59, R 1, C 0
- [x] `loop_filter`: the `(class, W, L)` device multiset extracted from the drawn GDS equals the schematic's -- MOS 0, R 2, C 3
- [x] `vco_ring5`: the `(class, W, L)` device multiset extracted from the drawn GDS equals the schematic's -- MOS 26, R 0, C 0
- [x] `clk_buf`: the `(class, W, L)` device multiset extracted from the drawn GDS equals the schematic's -- MOS 4, R 0, C 0
- [x] `divider_intN`: the composed cell instantiates exactly the schematic's 42 standard-cell instances, each from the library cell the schematic names -- pll_divider_intN: 42 instances, 42 distinct library cells placed
- [x] `pll_top` instantiates all 5 block cells -- pll_clk_buf__pll_clk_buf, pll_divider_intN__pll_divider_intN, pll_loop_filter__pll_loop_filter, pll_pfd_cp__pll_pfd_cp, pll_vco_ring5__pll_vco_ring5
- [x] DRC on the shipped layout -- status=clean, violation_count=0, rule_counts={}
- [x] The `klt lvs` reference resolves its standard cells -- 0 unresolved subcircuit calls; all 12 instantiated library cells match their own PDK layout

## What this layout is

A **device-level floorplan**: every device the schematic declares is physically drawn, at the schematic's own W/L, in a matched array grouped by `(flavor, W, L)`, and the five blocks are composed into one `pll_top` cell. The device set is derived from the schematic netlist at build time -- nothing about it is typed in by hand -- which is what makes the device-set checks above reproducible rather than declarative.

![composed PLL layout](renders/overview.png)

(All layers, `klt render`. Left to right in the strip along the top: the divider's standard-cell row; below it the PFD/charge pump's device groups and its 300 um bias resistor; right: the loop filter's three MiM capacitors; far right: the VCO's ring and buffer devices.)

| Block | Cell | Schematic devices | Groups | Placed size (um) |
| --- | --- | --- | --- | --- |
| `pfd_cp` | `pll_pfd_cp` | 60 | 17 | 304.82 x 28.02 |
| `loop_filter` | `pll_loop_filter` | 5 | 5 | 322.4 x 405.4 |
| `vco_ring5` | `pll_vco_ring5` | 26 | 6 | 41.61 x 17.42 |
| `divider_intN` | `pll_divider_intN` | 42 | 42 | 203.78 x 2.72 |
| `clk_buf` | `pll_clk_buf` | 4 | 4 | 17.46 x 25.42 |
| **top** | `pll_top` | 137 | 5 | 709.055 x 451.62 |

## What this layout is not

- **Not routed.** No inter-device interconnect is drawn. The full schematic topology *is* recorded, machine-derived, in `plan.json` (every group member carries its schematic device name and its port-to-net mapping), and 65 nets are declared across the five blocks -- but the composed GDS carries no wires between them. See the routing spot-check below for why.
- **DRC-clean.** 0 violations on the shipped layout. See the [August DRC result](../20260821-080803-b0c10bd/drc.json) for the `li1.space.1` measurement before the klayout-tools#1201 fix.
- **Not LVS-clean.** The shipped stream carries no routing, so no `klt lvs` run is attempted against it (a foregone mismatch is not evidence). `klt lvs` *is* run against the routed routing-spot-check build below, and reports a large, honestly-recorded mismatch -- see the spot-check's own LVS section for the counts and why. LVS closure is issue #18.
- **Not a verified circuit.** Nothing here is a claim against `spec/target-spec.md`; no simulation was run from this layout (PEX is issue #21).

## Routing spot-check (why the shipped layout is unrouted)

The same build was re-run with `klt gen-compose`'s router enabled (`route-spot-check/`). Of 65 nets declared inside the blocks it drew 12 in full and 15 in part, leaving 38 with no geometry at all -- 214 of 493 two-pin legs drawn across the blocks and the top level. The router declined the rest, with its own reason per leg:

| Why a leg was not drawn | Legs |
| --- | --- |
| would cross an already-drawn route (the router's own route-vs-route collision check, klayout-tools#1057) | 177 |
| other | 63 |
| would come closer to an already-drawn route than the resolved deck's own same-layer minimum spacing (the router's spacing-aware collision check, new at `klayout-tools==0.6.0` -- it is why the routed spot-check's own DRC no longer reports `met1.space.1`) | 28 |
| would enter a block on the side its port does not face (the router's own-block approach rule: a leg may reach a port only from the direction the port faces, and a composed block exposes one port per net) | 11 |

(12 of these legs are the top level's inter-block legs -- see the top-level connectivity section below for the declared nets and the per-block terminals.)

**The drawn geometry still shorts 1 node.** The routed run's own extracted netlist collapses 2 distinct declared net names onto 1 electrical node:

- `GND|VDD`

That is why the shipped stream is still the unrouted one: a layout that shorts nets the schematic keeps apart is worse than one with no wires, and nothing downstream (#17's DRC closure, #18's LVS closure) can be argued from it. The residual short survives the router's own route-vs-route check (which this `klt` pin does have, and which fires on the legs counted in the table above); it is a coverage gap in that check. See the friction table in `layout/pll/README.md` for the upstream issue that tracks the current instance (the earlier #1197 / #7024 / #7325 fixes are closed and do not cover it).

Its DRC reports 0 violations ({}) against 0 for the unrouted build, and its extraction finds 511 nets against 638 for the unrouted build. Most of that difference is the routing doing its job -- each drawn leg merges two device pads that the unrouted stream counts as two separate nets -- which is why the multi-label node count above, not the net-count delta, is what identifies a short.

Per-block routing outcome from the spot-check:

| Block | Declared nets | Fully routed | Not fully routed |
| --- | --- | --- | --- |
| `pfd_cp` | 35 | 4 | 31 |
| `loop_filter` | 4 | 1 | 3 |
| `vco_ring5` | 21 | 5 | 16 |
| `divider_intN` | 0 | 0 | 0 |
| `clk_buf` | 5 | 2 | 3 |

(The spot-check's own GDS streams are deleted by the flow after its DRC/extract run -- the JSON envelopes are the evidence, and `run-pll-layout-flow.sh` regenerates the streams on demand.)

### LVS (spot-check)

`klt lvs` compared the spot-check's routed `pll_top` against the authored schematic (`reference.spice`: the same netlist `pll_layout.py` derives the plan from, with its top level's `.subckt`/`.ends` uncommented so `klt lvs`'s SPICE reader recognises it and -- issue #18 -- the standard-cell library's definitions of every cell the schematic instantiates appended, their SI-scaled sizes re-expressed in the micrometres the library means; `reference.device_map.json` names the library's device wrappers the pinned deck does not know). Both sides flattened first, since this flow's composed block names (`pll_pfd_cp`, ...) differ from the schematic's own subcircuit names (`pfd_cp`, ...) and `klt lvs` does not resolve that across un-flattened circuit boundaries; `options.combine_devices` on, so the parallel devices both sides draw are folded before the compare.

**Status: `mismatch`, 1987 mismatches** -- nets 0/310 reference nets matched (511 in the layout), devices 0/579 reference devices matched (579 in the layout).

| Mismatch category | Count |
| --- | --- |
| `device.unmatched` | 1158 |
| `net.unmatched` | 821 |
| `device.geometry_not_compared` | 2 |
| `device.placeholder_value` | 2 |
| `net.supply_fragmented` | 2 |
| `topology` | 1 |
| `topology.flattened` | 1 |

**The reference resolves its standard cells.** The flattened whole-design compare cannot match anything while the analog blocks are unrouted, so it cannot by itself tell a reference whose library definitions are wrong from one that is merely unreachable. This can: one `klt lvs` per distinct library cell the schematic instantiates, the PDK cell's own GDS against the definition `reference.spice` carries (sizes and device map included, both sides unflattened, devices combined):

| Library cell | Instances | `klt lvs` vs the PDK cell's GDS | Nets matched | Devices matched |
| --- | --- | --- | --- | --- |
| `sky130_fd_sc_hd__and2_2` | 5 | `match` | 9/9 | 6/6 |
| `sky130_fd_sc_hd__and3_2` | 1 | `match` | 11/11 | 8/8 |
| `sky130_fd_sc_hd__and4_2` | 1 | `match` | 13/13 | 10/10 |
| `sky130_fd_sc_hd__dfrtp_2` | 8 | `match` | 21/21 | 28/28 |
| `sky130_fd_sc_hd__dfxtp_2` | 1 | `match` | 18/18 | 24/24 |
| `sky130_fd_sc_hd__inv_2` | 8 | `match` | 6/6 | 2/2 |
| `sky130_fd_sc_hd__mux2_2` | 5 | `match` | 14/14 | 12/12 |
| `sky130_fd_sc_hd__nor2_2` | 2 | `match` | 8/8 | 4/4 |
| `sky130_fd_sc_hd__nor3_2` | 1 | `match` | 10/10 | 6/6 |
| `sky130_fd_sc_hd__nor4_2` | 1 | `match` | 12/12 | 8/8 |
| `sky130_fd_sc_hd__xnor2_2` | 1 | `match` | 11/11 | 10/10 |
| `sky130_fd_sc_hd__xor2_2` | 8 | `match` | 11/11 | 10/10 |

The appended definitions carry the library's device sizes as bare micrometres (`w=0.42`) rather than its own SI-scaled spelling (`w=420000u`): a `klt` that does not honour the library's `.option scale` reads the latter as 420000 um (klayout-tools#9069), and with that spelling none of these cells match. Whether the pin in use still needs the rewrite is stated in the friction table in `layout/pll/README.md`, not here.

**Device bodies: `body_verification.status` is `verified`** -- every MOS body resolves to a real net. With the tap-ring lever on, each matched array is enclosed in a guard ring whose tie pads are wired onto the devices' body net, so `klt extract` reads each body back on the net the schematic gives it (`GND` for every NMOS through the common substrate, `VDD` for the analog PMOS wells).

This is the expected shape of the result, not a surprise: only 214 of 493 two-pin legs are drawn (see the table above), so almost every reference net and device is structurally unreachable from the layout side. `klt lvs` is run and its result recorded in full precisely so that claim rests on the tool's own comparison rather than on this record's own leg-reason tally -- per this repo's CLAUDE.md, a miss is recorded as a miss, never rounded up to "clean." What still stands between this and a clean compare is named below, per block and at the top level: the per-block routing residual, the inter-block legs the router declines, and the divider block's unexposed terminals.

### Top-level connectivity (issue #18)

Each block's `gen-compose` request promotes its terminals to ports of the composed cell (`pins[]`), and the top-level composition consumes those responses as nested blocks and declares the schematic's own inter-block wiring between the promoted ports (from `plan.json`'s `top_wiring`). Terminals per block:

| Block | Terminals | Promoted to a composed port | Not exposed |
| --- | --- | --- | --- |
| `pfd_cp` | 5 | `VDD`, `GND`, `REF`, `DIV`, `CP` | -- |
| `loop_filter` | 3 | `CP`, `GND`, `VCTRL` | -- |
| `vco_ring5` | 4 | `VDD`, `GND`, `VCTRL`, `CLK` | -- |
| `divider_intN` | 11 | -- | `VDD`, `GND`, `CLK`, `RESETB`, `NSEL0`, `NSEL1`, `NSEL2`, `NSEL3`, `NSEL4`, `NSEL5`, `FBCLK` |
| `clk_buf` | 4 | `VDD`, `GND`, `CLKIN`, `CLKOUT` | -- |

`divider_intN` exposes none of its terminals: every group in that block is a library cell placed with no declared ports, so no terminal has a pin to promote. The pinned `gen-compose` can derive a library cell's ports from its own pin labels (`blocks[].cell.ports_from_labels`, klayout-tools#2927), but whether that is adopted on this design is a measured trade-off, not a fixed fact of the pin: the klayout-tools issues it was measured against (klayout-tools#9525, klayout-tools#9526, klayout-tools#9527) are tracked, and their current state and the measurement are in `layout/pll/README.md`, "The divider's pins" and "The divider's pins, re-measured". Until a block's ports are declared, the internal wiring of that block, and its share of every top-level net, remain undeclared.

The top level declared 5 net(s) between blocks -- `VDD`, `GND`, `CP`, `VCTRL`, `VCOCLK` -- and drew 1 of 12 legs; none in full. The chip's own terminals promoted to `pll_top` pins: `VDD`, `GND`, `REF`. The router's reason per declined leg:

| Why a leg was not drawn | Legs |
| --- | --- |
| would enter a block on the side its port does not face (the router's own-block approach rule: a leg may reach a port only from the direction the port faces, and a composed block exposes one port per net) | 10 |
| other | 1 |

The drawn inter-block legs are the first top-level wires this flow has produced; the declined ones are the router's own verdict above.

## Device set: schematic vs. extracted

`klt extract` reads the drawn stream back into a netlist with no knowledge of the plan that produced it, so this table compares two independently-derived multisets.

| Block | Kind | Schematic (from netlist) | Extracted (from GDS) | Match |
| --- | --- | --- | --- | --- |
| `pfd_cp` | MOS (class, W um, L um) | 59: 18x nfet/1/0.15; 6x nfet/1/0.3; 2x nfet/1/1; 1x nfet/10/0.15; 1x nfet/10/1; 2x nfet/2/1; 18x pfet/2/0.15; 6x pfet/2/0.3; 2x pfet/2/1; 1x pfet/20/0.15; 1x pfet/20/1; 1x pfet/4/1 | 59: 18x nfet/1/0.15; 6x nfet/1/0.3; 2x nfet/1/1; 1x nfet/10/0.15; 1x nfet/10/1; 2x nfet/2/1; 18x pfet/2/0.15; 6x pfet/2/0.3; 2x pfet/2/1; 1x pfet/20/0.15; 1x pfet/20/1; 1x pfet/4/1 | yes |
| `pfd_cp` | resistors (class, ohm) | 1: 1x res_xhigh_po/600000 | 1: 1x res_xhigh_po/600000 | yes |
| `loop_filter` | resistors (class, ohm) | 2: 1x res_xhigh_po/10000; 1x res_xhigh_po/5060 | 2: 1x res_xhigh_po/10000; 1x res_xhigh_po/5060 | yes |
| `loop_filter` | capacitors (class, F) | 3: 1x sky130_fd_pr__model__cap_mim/1.04227e-11; 1x sky130_fd_pr__model__cap_mim/2.07613e-10; 1x sky130_fd_pr__model__cap_mim/3.2304e-12 | 3: 1x sky130_fd_pr__model__cap_mim/1.04227e-11; 1x sky130_fd_pr__model__cap_mim/2.07613e-10; 1x sky130_fd_pr__model__cap_mim/3.2304e-12 | yes |
| `vco_ring5` | MOS (class, W um, L um) | 26: 6x nfet/2/0.15; 6x nfet/2/0.5; 1x nfet/8/0.15; 1x pfet/16/0.15; 6x pfet/4/0.15; 6x pfet/4/0.5 | 26: 6x nfet/2/0.15; 6x nfet/2/0.5; 1x nfet/8/0.15; 1x pfet/16/0.15; 6x pfet/4/0.15; 6x pfet/4/0.5 | yes |
| `clk_buf` | MOS (class, W um, L um) | 4: 1x nfet/1/0.15; 1x nfet/12/0.15; 1x pfet/2/0.15; 1x pfet/24/0.15 | 4: 1x nfet/1/0.15; 1x nfet/12/0.15; 1x pfet/2/0.15; 1x pfet/24/0.15 | yes |

The standard-cell block extracts as 654 transistors rather than its 42 schematic instances -- those are the library cells' own internal devices, which is what a standard-cell block's layout *is*; the instance-level check above is the one that compares like with like.

## Flow

1. `pll_layout.py` parses the schematic netlist and derives the plan (`plan.json`).
2. `klt gen mos_array` / `klt gen res_array` per matched device group.
3. `klt draw` per MiM capacitor (plate geometry -- no generator exists; see README).
4. Each divider standard cell is taken from the PDK's own library GDS.
5. `klt gen-compose` (explicit placement) per block, then once more for the top cell.
6. `klt drc` / `klt extract` / `klt cells` over the result -- the evidence in this directory.

## Provenance

- Record ID: `20261209-234417-5fbc3592`
- Schematic netlist: `design/top/netlist/top.spice`
- `klt` version: `klt 0.10.1.dev1521+g615fc69ac98d` (see `layout/requirements.txt`)
- KLayout engine version: `0.30.14`
- PDK: `sky130A`, `open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`
- PDK pin cross-check: compare `version` above against `sim/pdk.json`'s `open_pdks_commit` -- this flow does not itself enforce the pin (unlike `sim/harness/pdk.py`), so a mismatch here is a manual reproducibility note, not a hard failure.
- Repo state: `5fbc35920b2db31dbc73c2172d3a3d629c5110a5` on `feature/issue-18` (dirty)

## Links

The raw outputs below are in the artifact store, not in git (DR-012); they are
named by their manifest `name` (this record's directory + the path shown), see
"Stored evidence" at the end of this record.

- `plan.json` -- the schematic-derived layout plan (device set + full port/net map)
- `build.json` -- placement/composition summary
- `pll_top.gds` -- **the layout**
- `drc.json`, `extract.json`, `pll_top.spice`
- `cells.top.json` -- composed cell hierarchy
- `renders/overview.png`, `render.json`
- `report.md` -- combined `klt report --format github-summary` rendering

## Stored evidence

The raw bytes of this run are in the fleet artifact store, not in git (DR-012). Manifest: `manifests/artifacts/layout-pll-20261209-234417-5fbc3592.manifest.json` (178 objects, 6499197 B). Paths cited above are the manifest `name`s. Pinned harness boilerplate (`.spiceinit`, the exact `lvs.request.json` bytes in `PINNED_BOILERPLATE`) is omitted by rule (DR-014, DR-015). Check them against the store, or fetch one hash-verified, with:

```
klt artifact verify manifests/artifacts/layout-pll-20261209-234417-5fbc3592.manifest.json
klt artifact get manifests/artifacts/layout-pll-20261209-234417-5fbc3592.manifest.json#<name> -o <out>
```

| name | size (B) | sha256 |
|---|---:|---|
| `layout/pll/reports/20261209-234417-5fbc3592/build.json` | 3163 | `2ea2abdfd789684d5ddca3ca2b6b6edd796a2acf98584cade26898c2a6f23d55` |
| `layout/pll/reports/20261209-234417-5fbc3592/cells.divider_intN.json` | 17764 | `d37f8408b04bb0e32f899cf506e648c28b3efb9e3d1453b00cd4a79e95fb29a3` |
| `layout/pll/reports/20261209-234417-5fbc3592/cells.top.json` | 46091 | `b1a0edc25a8709d116f69c9061ce79abfbc2024a63322bbbc24dea90f7bf4e3b` |
| `layout/pll/reports/20261209-234417-5fbc3592/clk_buf_nfet_w12_l0p15.gds` | 1072 | `219c4c9e3f3e17bbd70702f63f2d0a4b3b41c67986673f1fb983a22fe94caeea` |
| `layout/pll/reports/20261209-234417-5fbc3592/clk_buf_nfet_w1_l0p15.gds` | 1072 | `a3cbb0313b377235a0d637a6493f286c1f0f462beb5d79c7893bbd2183be3675` |
| `layout/pll/reports/20261209-234417-5fbc3592/clk_buf_pfet_w24_l0p15.gds` | 1136 | `eb92416392628d78bacbd23273c1b0b918a0e057269413c046c4317b52326e92` |
| `layout/pll/reports/20261209-234417-5fbc3592/clk_buf_pfet_w2_l0p15.gds` | 1136 | `1be9fee71d4cd7da023a6d9aee617de3f00d7f3339c96a3c6463f40a31b98b48` |
| `layout/pll/reports/20261209-234417-5fbc3592/compose.clk_buf.request.json` | 14016 | `9198b1e2afd368f5d84a15acfe9f48215eb8dc08663d54fa4551d6e8409a7721` |
| `layout/pll/reports/20261209-234417-5fbc3592/compose.clk_buf.response.json` | 4064 | `9e57e24c99656b16c36a34684fcea0b86b91b02a6f2163b207bac697c3c1dded` |
| `layout/pll/reports/20261209-234417-5fbc3592/compose.divider_intN.request.json` | 22307 | `8210647372760024d43bd659506a2d81bb586b40302125e1c30522d0efe4fc0c` |
| `layout/pll/reports/20261209-234417-5fbc3592/compose.divider_intN.response.json` | 29545 | `b1a023f226c83e319affad7f3a38d368369824182b76cc0d358b8c77d00012dd` |
| `layout/pll/reports/20261209-234417-5fbc3592/compose.loop_filter.request.json` | 10767 | `d06b20636c17e52f9de44a75e364ed93294beec6c9c7639330c532d34738fd96` |
| `layout/pll/reports/20261209-234417-5fbc3592/compose.loop_filter.response.json` | 4600 | `8797e0c99d5bd6d986ff3ca4449ee508078f0e913f39f207d7dfec118cb62a2a` |
| `layout/pll/reports/20261209-234417-5fbc3592/compose.pfd_cp.request.json` | 97651 | `d509d93b9369c5fa2789726e203cb37d054f2d7c57a3e3d26144eddfb3cac62a` |
| `layout/pll/reports/20261209-234417-5fbc3592/compose.pfd_cp.response.json` | 13049 | `09877e18324551eac35ad4f8178f249b10e8e0819d3e1b43c7313c8d618030ad` |
| `layout/pll/reports/20261209-234417-5fbc3592/compose.top.request.json` | 2443 | `44557556998e4f12fcfbfb0f810d8d03f99007e3e30cff30507ffd790c098459` |
| `layout/pll/reports/20261209-234417-5fbc3592/compose.top.response.json` | 4205 | `43fa90ffa082e34b3f6a308c6e8c59a9324e6815e0e78021b8eab7995cb0dac2` |
| `layout/pll/reports/20261209-234417-5fbc3592/compose.vco_ring5.request.json` | 40094 | `c06af19c82b31d0b4251104d4f7fe6777959922174489ad056556c69d293833a` |
| `layout/pll/reports/20261209-234417-5fbc3592/compose.vco_ring5.response.json` | 5581 | `6444f931063abb40b40b0e4314bb152c01ac2ee45920f36e76f728f409e47d4d` |
| `layout/pll/reports/20261209-234417-5fbc3592/draw.loop_filter_XC1.json` | 1056 | `6b5d91607410aac0b536084c503c1955335506bcfa9f9c2173dd205e02ee51cb` |
| `layout/pll/reports/20261209-234417-5fbc3592/draw.loop_filter_XC1.params.json` | 309 | `1c4f2d3c0c92fee86eaab21bf234a5251a8102d92b88e718e24cdc7033908a90` |
| `layout/pll/reports/20261209-234417-5fbc3592/draw.loop_filter_XC2.json` | 1024 | `a0eaf377848683572f2bd9da902a1e2191fcd71f0f1e00d91f52183acff6fd2b` |
| `layout/pll/reports/20261209-234417-5fbc3592/draw.loop_filter_XC2.params.json` | 305 | `f9914a5f3e0ed6e2ea20e33d1ae7017f77f991e32013384a3d758763740f5f78` |
| `layout/pll/reports/20261209-234417-5fbc3592/draw.loop_filter_XC3.json` | 1024 | `6fc64cbe93948172ad2f1a76b80b73f75b195a8215bbc1556180bed490cafe8d` |
| `layout/pll/reports/20261209-234417-5fbc3592/draw.loop_filter_XC3.params.json` | 305 | `b5644856b66a0ffd18b82842020ebd552f5cfdbc822b4de4c5825498d31c81a7` |
| `layout/pll/reports/20261209-234417-5fbc3592/drc.json` | 23252 | `2d9e2e4c81d8a58d2e8cf6443a5dd3621a954e9bfe89ff32441131b1c9f77254` |
| `layout/pll/reports/20261209-234417-5fbc3592/extract.json` | 666732 | `64c4eefcf073da3a64a923381f3d011bbe667e428b2ce8c54edd57b92acefcdc` |
| `layout/pll/reports/20261209-234417-5fbc3592/extract.pll_clk_buf.json` | 12360 | `815074b7493787117e9112c2f6ede8056885949097419733e93f84584315c5b4` |
| `layout/pll/reports/20261209-234417-5fbc3592/extract.pll_divider_intN.json` | 436193 | `b938018cd17680fc508280983512ebdb0a55c23e241e10ce748b064fd9263e7e` |
| `layout/pll/reports/20261209-234417-5fbc3592/extract.pll_loop_filter.json` | 10773 | `365a0883f96349dbdbe3fdadd23cf45c49573859add03fa618dd0f86f736965e` |
| `layout/pll/reports/20261209-234417-5fbc3592/extract.pll_pfd_cp.json` | 100038 | `0d8b0a627b984dbbfe6b5480f40d2a0435e4e1757d990dd738982e5ef2da0585` |
| `layout/pll/reports/20261209-234417-5fbc3592/extract.pll_vco_ring5.json` | 46336 | `3600cce7da29dc71f3fbafbf50237ac032447e6a168bd4b2b84c747eac8abc67` |
| `layout/pll/reports/20261209-234417-5fbc3592/gen.clk_buf_nfet_w12_l0p15.json` | 2695 | `aeac8ee6582311a8873f450cad20fb6f1ff4a0fd355004fb4720833a88802c0f` |
| `layout/pll/reports/20261209-234417-5fbc3592/gen.clk_buf_nfet_w1_l0p15.json` | 2690 | `5ca7f813994d82be1be478f40729de782915d9cb5cb880c17a62d29a0ae6d9ca` |
| `layout/pll/reports/20261209-234417-5fbc3592/gen.clk_buf_pfet_w24_l0p15.json` | 2695 | `a526b01e4aba13b6ac1238df83fc916b032d4c53c9bdda6d4ddd1869aa327488` |
| `layout/pll/reports/20261209-234417-5fbc3592/gen.clk_buf_pfet_w2_l0p15.json` | 2674 | `815b2c2ec44a98f8505c57061dc09439b441fe9e6fde7cf52722b4c68666669c` |
| `layout/pll/reports/20261209-234417-5fbc3592/gen.loop_filter_resxhigh_w1_l2p53.json` | 2277 | `e3bb858c3d7e86525e116bf5709ebfd44dc418af097c05759c191047c34c1a41` |
| `layout/pll/reports/20261209-234417-5fbc3592/gen.loop_filter_resxhigh_w1_l5.json` | 2257 | `60a48d1ea57ed67a4b821f2c62bb22bae818d50fdf6688e0e8fef85667fba28f` |
| `layout/pll/reports/20261209-234417-5fbc3592/gen.pfd_cp_nfet_w10_l0p15.json` | 2693 | `1fe360f85d79b812d91d8711d763ffade1156694493e9f956c89f74836e0fdf2` |
| `layout/pll/reports/20261209-234417-5fbc3592/gen.pfd_cp_nfet_w10_l1.json` | 2296 | `cc898f9d9c29855211c9cb0fd2bc088397092821d85d9ba7856c2d5c7021848f` |
| `layout/pll/reports/20261209-234417-5fbc3592/gen.pfd_cp_nfet_w1_l0p15_row0.json` | 6560 | `880bbae55e3d8faf10a3d371003505756c2b80e112b5e1060dfd412291b276bf` |
| `layout/pll/reports/20261209-234417-5fbc3592/gen.pfd_cp_nfet_w1_l0p15_row1.json` | 6560 | `398b0d9863e7fd6b69a82ace3eb13c2e127734741e2d4f4643428af4e539b40a` |
| `layout/pll/reports/20261209-234417-5fbc3592/gen.pfd_cp_nfet_w1_l0p15_row2.json` | 6560 | `ed141706d7bc8cd19aa2d2e331062fee78179d6ad7de725f875ac1c4223e94d9` |
| `layout/pll/reports/20261209-234417-5fbc3592/gen.pfd_cp_nfet_w1_l0p3.json` | 6058 | `f9aec8268c6e747314e83f70736c5bc1fd534c01065b194b93c8a069d12ca239` |
| `layout/pll/reports/20261209-234417-5fbc3592/gen.pfd_cp_nfet_w1_l1.json` | 3076 | `ea9e24fa4df82ccfe5d50d6c7fb111303e760e83918ec869c70a93c67c04336e` |
| `layout/pll/reports/20261209-234417-5fbc3592/gen.pfd_cp_nfet_w2_l1.json` | 3048 | `539db39b0d7032374b1c898919b1f2da8eee97ab3f88a85df2e35d0645b8cd96` |
| `layout/pll/reports/20261209-234417-5fbc3592/gen.pfd_cp_pfet_w20_l0p15.json` | 2693 | `7c7e1a64c10dd38ea1cb081e476587e66ef47a742960af46ab98d79f88dbd99a` |
| `layout/pll/reports/20261209-234417-5fbc3592/gen.pfd_cp_pfet_w20_l1.json` | 2296 | `447f4a3ac9875e59978a6bc5072a52aedbfbf569a5eb20fe1143d16bb788cbaa` |
| `layout/pll/reports/20261209-234417-5fbc3592/gen.pfd_cp_pfet_w2_l0p15_row0.json` | 6462 | `5f510ced73554b4d6241d9d4719ea86c1e0f0a3f609ec4cf1d2f47481d391670` |
| `layout/pll/reports/20261209-234417-5fbc3592/gen.pfd_cp_pfet_w2_l0p15_row1.json` | 6462 | `1087d589851bf1504f54796c9b0e00724b38959afb905b88504d02292e565cd2` |
| `layout/pll/reports/20261209-234417-5fbc3592/gen.pfd_cp_pfet_w2_l0p15_row2.json` | 6462 | `c26b5463e89eaef7863cb324b7b04e8f8979b0a71892f528501bc026e165ddab` |
| `layout/pll/reports/20261209-234417-5fbc3592/gen.pfd_cp_pfet_w2_l0p3.json` | 6014 | `4c1a4940edfa1be139ea5a3ab7c04337dcc324a759cc6f69237473bf88d38442` |
| `layout/pll/reports/20261209-234417-5fbc3592/gen.pfd_cp_pfet_w2_l1.json` | 3046 | `7be71c5519d2e407858a5c5bda84fbb4b7f24f3f5b45e0f21a497974b1454ee5` |
| `layout/pll/reports/20261209-234417-5fbc3592/gen.pfd_cp_pfet_w4_l1.json` | 2302 | `2651d84dee69ddcdba54cc267f43e24ab06d99b700e2a6a8b0958d6f7a138f64` |
| `layout/pll/reports/20261209-234417-5fbc3592/gen.pfd_cp_resxhigh_w1_l300.json` | 2255 | `cfe3ef3965efd284d068c1bf7171010c9dac015f419d2b5712d91e1c2c6d066a` |
| `layout/pll/reports/20261209-234417-5fbc3592/gen.vco_ring5_nfet_w2_l0p15.json` | 6474 | `df3e6aec5ee97177c3dfb1a90e5e4f4a19b695270d7d2e2d05097d1fe0013e3e` |
| `layout/pll/reports/20261209-234417-5fbc3592/gen.vco_ring5_nfet_w2_l0p5.json` | 6022 | `9ed445718dfc62f02558e0adf30b2f3b26c6b2e7448a51f1ce185e58f60544f6` |
| `layout/pll/reports/20261209-234417-5fbc3592/gen.vco_ring5_nfet_w8_l0p15.json` | 2693 | `243bf3017454987449c764662d7c632a7caa9fb6bc16b9bfbb3369de6d88f4fc` |
| `layout/pll/reports/20261209-234417-5fbc3592/gen.vco_ring5_pfet_w16_l0p15.json` | 2697 | `b65a97fe94d9c8af707e2cd4cf5adaff69b7ad13dca10f4324233ee3cb08d963` |
| `layout/pll/reports/20261209-234417-5fbc3592/gen.vco_ring5_pfet_w4_l0p15.json` | 6612 | `01eb5ed6aafbc62b179c5f5aa68021e07945ee1038389283e4169539357db71f` |
| `layout/pll/reports/20261209-234417-5fbc3592/gen.vco_ring5_pfet_w4_l0p5.json` | 6160 | `8f00df0ecdd15f2debc9ed9bb9dcf7b561ad6e88a5ca0d45bbe2aff6d272819d` |
| `layout/pll/reports/20261209-234417-5fbc3592/loop_filter_XC1.gds` | 246 | `731c8bb91fde6a337fcc4be9ed3e7d67fb892b4c099f652895631924f8ac056f` |
| `layout/pll/reports/20261209-234417-5fbc3592/loop_filter_XC2.gds` | 246 | `2f1064f7dc8d091776b7ef428fd3109d3f58a691c6c44072b099fff6d37fa06e` |
| `layout/pll/reports/20261209-234417-5fbc3592/loop_filter_XC3.gds` | 246 | `d7a22ac46f7033965e16f567bd0e8f615c7c04e1d9b54ec3a2c6fca1ce43c5d1` |
| `layout/pll/reports/20261209-234417-5fbc3592/loop_filter_resxhigh_w1_l2p53.gds` | 968 | `95a4eb1cd67ffb5d54c141e39173c297b3757f23bd9184726adc94819139080d` |
| `layout/pll/reports/20261209-234417-5fbc3592/loop_filter_resxhigh_w1_l5.gds` | 956 | `931ae889a0c4264da4ec98f736da9838e9e5c90b14c2201c7ca9d6c80fa815a2` |
| `layout/pll/reports/20261209-234417-5fbc3592/pfd_cp_nfet_w10_l0p15.gds` | 1072 | `6a9f8434fcbf7fa94b5dc422ebfaa9815878d79cbcaceae5a849dbcee4223444` |
| `layout/pll/reports/20261209-234417-5fbc3592/pfd_cp_nfet_w10_l1.gds` | 1060 | `2565c88f37f226cbcba637215b31c672c5b15744da3969155933212d30a60135` |
| `layout/pll/reports/20261209-234417-5fbc3592/pfd_cp_nfet_w1_l0p15_row0.gds` | 4924 | `422b1008bb7fc82b6686f4396aebe3986b164ed7fb5fb61a1d52b8eaaba51659` |
| `layout/pll/reports/20261209-234417-5fbc3592/pfd_cp_nfet_w1_l0p15_row1.gds` | 4924 | `7bcb09f41b4bc099d03bad5e3bb5c9205963d89cbb73f5d04b7cb41362182109` |
| `layout/pll/reports/20261209-234417-5fbc3592/pfd_cp_nfet_w1_l0p15_row2.gds` | 4924 | `a0332251a913a1a770c3ec9a7722590cc4f5c85cbd923bf455a98e11f8e55c73` |
| `layout/pll/reports/20261209-234417-5fbc3592/pfd_cp_nfet_w1_l0p3.gds` | 4970 | `1d77458f72dd4460faeffd64e6b82314ab67de0635a8bff7543b71c0ef04a01e` |
| `layout/pll/reports/20261209-234417-5fbc3592/pfd_cp_nfet_w1_l1.gds` | 1828 | `eb0e51dd78d8ca0bd8bbf4daf291035544faba09221683e8fa5d23a4cb195e89` |
| `layout/pll/reports/20261209-234417-5fbc3592/pfd_cp_nfet_w2_l1.gds` | 1828 | `38f68239d1202d7ae0bb4f870b020ccecee92fc4580948360f1954d76479b6fc` |
| `layout/pll/reports/20261209-234417-5fbc3592/pfd_cp_pfet_w20_l0p15.gds` | 1136 | `fa5e192ce95607d9b5dc21806e79b822d2bbf84d6b5aa5b1da1f9f2d98926c27` |
| `layout/pll/reports/20261209-234417-5fbc3592/pfd_cp_pfet_w20_l1.gds` | 1124 | `d501ca65efa411c0d103cfa96d795af4caf94ce10395dd77439f57fc18b9588d` |
| `layout/pll/reports/20261209-234417-5fbc3592/pfd_cp_pfet_w2_l0p15_row0.gds` | 4988 | `824ce43ea42eafec68a0627cd21efe3739bf131b126faf30272c1fe24160d880` |
| `layout/pll/reports/20261209-234417-5fbc3592/pfd_cp_pfet_w2_l0p15_row1.gds` | 4988 | `901f10d40ba6454494aa597e6178aa06589c359b6e24101884b83864b4ee1b85` |
| `layout/pll/reports/20261209-234417-5fbc3592/pfd_cp_pfet_w2_l0p15_row2.gds` | 4988 | `86d3514d1ee00a4b5dc51c2f7e7cf6743f5b8059530355947681bd907857a399` |
| `layout/pll/reports/20261209-234417-5fbc3592/pfd_cp_pfet_w2_l0p3.gds` | 5034 | `393114482070d274ad12ed7165c31867f6e3678a56bc29de21427b275429fbb9` |
| `layout/pll/reports/20261209-234417-5fbc3592/pfd_cp_pfet_w2_l1.gds` | 1892 | `c93181c6608571abaac9f2a5676a457f354e9bb5d1d3597e3eae11394efc0a67` |
| `layout/pll/reports/20261209-234417-5fbc3592/pfd_cp_pfet_w4_l1.gds` | 1124 | `5cdaccd4742ba3c4bdd7430456ff098d3bec3158dd641b55627585a6c3716959` |
| `layout/pll/reports/20261209-234417-5fbc3592/pfd_cp_resxhigh_w1_l300.gds` | 950 | `b09db95e3ec15ddf5832ccff56514e70924b9526bd3bee40c7247c150f0e490b` |
| `layout/pll/reports/20261209-234417-5fbc3592/plan.json` | 64954 | `cc824189b6405f275e27332589c49a43ccb7309d528a9918669df989aa4d7fde` |
| `layout/pll/reports/20261209-234417-5fbc3592/pll_clk_buf.extract.spice` | 597 | `70c4163365277f0aed2baf66f78fa9c46a6b744ca56affe5b1f3c051070dc60a` |
| `layout/pll/reports/20261209-234417-5fbc3592/pll_clk_buf.gds` | 4634 | `6aece65b54dd2cc9ea59d5988cae69e354065b01174e1001b78edba0450d3104` |
| `layout/pll/reports/20261209-234417-5fbc3592/pll_divider_intN.extract.spice` | 90218 | `613c7e7a3be1628bc7d0577ad7fb1f499a55f4c0d2c50dfc681834d812488cfa` |
| `layout/pll/reports/20261209-234417-5fbc3592/pll_divider_intN.gds` | 358788 | `8ea52579e59987fb50a43db40949cc924de67f39c34173794324abbd705774c0` |
| `layout/pll/reports/20261209-234417-5fbc3592/pll_loop_filter.extract.spice` | 606 | `16fa5164e7e5d653f75ee2927d2efedb8a184a87f197776285bb43cbe4e4298d` |
| `layout/pll/reports/20261209-234417-5fbc3592/pll_loop_filter.gds` | 2886 | `1833a51401427391eaa0a155aa9e112fafe7d809012cc59b910849f40180868a` |
| `layout/pll/reports/20261209-234417-5fbc3592/pll_pfd_cp.extract.spice` | 7537 | `ce6dbe1cab557300ac8d85042d3971ed5b84c46fafc717458c47c4500e770c13` |
| `layout/pll/reports/20261209-234417-5fbc3592/pll_pfd_cp.gds` | 52276 | `fb7631d79808c869ae20a185c35fc42830e4a9b455003ab2a960fc2115426460` |
| `layout/pll/reports/20261209-234417-5fbc3592/pll_top.gds` | 441256 | `a8534378565da71bfde05f138e6582d1a9a2d5f27bb350e34cfae055c2d39662` |
| `layout/pll/reports/20261209-234417-5fbc3592/pll_top.spice` | 103809 | `5daa4954b9ee31982c8c15209af7663385b0d6452b92a225d7a7b7a82c5e5050` |
| `layout/pll/reports/20261209-234417-5fbc3592/pll_vco_ring5.extract.spice` | 3268 | `ed19cd467cd7e1794cf1a6c99603789e66f4616db26637844259eda04ad23feb` |
| `layout/pll/reports/20261209-234417-5fbc3592/pll_vco_ring5.gds` | 22560 | `967fbc29e519cc494e719c539eb054b090a3883aa1d34e656e129c37b6133ac8` |
| `layout/pll/reports/20261209-234417-5fbc3592/render.json` | 8108 | `08fd693837418cec25852e522b0b1bc9c2777dacf1430acfec5cf8fb24f8fdf4` |
| `layout/pll/reports/20261209-234417-5fbc3592/renders/overview.png` | 40676 | `bc183c89be7f5d5b34be70cd60a00a50fa12a83277b18f0b7286adade9d50962` |
| `layout/pll/reports/20261209-234417-5fbc3592/report.md` | 112 | `c775f93c723be846c171241e67d8dd7091e3286248cf0b77e101a9d0984fc10a` |
| `layout/pll/reports/20261209-234417-5fbc3592/route-spot-check/build.json` | 41584 | `8edb27f3cd43ec80392a191dac3e481239700f839b8613dbf88f2a65bdfb0ad6` |
| `layout/pll/reports/20261209-234417-5fbc3592/route-spot-check/compose.clk_buf.request.json` | 22931 | `56635eb5492eed411349a8422e6281843d1445122e1009cf874f45626dae3da2` |
| `layout/pll/reports/20261209-234417-5fbc3592/route-spot-check/compose.clk_buf.response.json` | 25204 | `9419872d02ddf46b4cabba37e705ff78b2d172e3e55f830a19d35ae80151f1b2` |
| `layout/pll/reports/20261209-234417-5fbc3592/route-spot-check/compose.divider_intN.request.json` | 22433 | `19a511f5917115d18cd2283bec9c23c2897ad2f93fd57c48e0e2ada00cc86ef5` |
| `layout/pll/reports/20261209-234417-5fbc3592/route-spot-check/compose.divider_intN.response.json` | 29671 | `bd0af5ee070d22e5981f33dcb283b0bc05baaf6ead6bc47a742b66d0851deea3` |
| `layout/pll/reports/20261209-234417-5fbc3592/route-spot-check/compose.loop_filter.request.json` | 12357 | `001d715bc483b4361d2179a71e11f729c320c4173fb093a94348588bae37c44c` |
| `layout/pll/reports/20261209-234417-5fbc3592/route-spot-check/compose.loop_filter.response.json` | 13555 | `f982b0d7dc1921baeddd51282306633fc41c73ebccaf3b9ed6d5ce9b153abba3` |
| `layout/pll/reports/20261209-234417-5fbc3592/route-spot-check/compose.pfd_cp.request.json` | 149297 | `34afa1e87dfa3811a666575cb2674e4ee5e879341f9f491bca15c3ea5cf0e340` |
| `layout/pll/reports/20261209-234417-5fbc3592/route-spot-check/compose.pfd_cp.response.json` | 283577 | `e9fa1cb100831ce803ba11b1a0d1d6fbc36af06fe7c6e58ea887608f2d04175c` |
| `layout/pll/reports/20261209-234417-5fbc3592/route-spot-check/compose.top.request.json` | 534072 | `d022f3e014125f65cd3d3201e8ac0f8960a6c65af1d69b4e78cf8a66b059c19f` |
| `layout/pll/reports/20261209-234417-5fbc3592/route-spot-check/compose.top.response.json` | 24128 | `5b92a687b82f8e0accb89f873daede04fa28a023e834b9cfb92573d2dbd83d37` |
| `layout/pll/reports/20261209-234417-5fbc3592/route-spot-check/compose.vco_ring5.request.json` | 60391 | `707e53ca48306d42ec2ba6d64901f6e32b58a79f2a865df0148f117599586234` |
| `layout/pll/reports/20261209-234417-5fbc3592/route-spot-check/compose.vco_ring5.response.json` | 104105 | `4173ac5309611eeac3f44ea78c05a5bf0d8a4c8123d1acc7f92d23838361e1b3` |
| `layout/pll/reports/20261209-234417-5fbc3592/route-spot-check/drc.json` | 20528 | `00afa8486d371a802fae41e495fcbb25f73335afcf26b19e50661075019ad2ed` |
| `layout/pll/reports/20261209-234417-5fbc3592/route-spot-check/extract.json` | 626840 | `590f8a3b09b61b7f88345cc53bfd6b3c58d6a239a497fb5977705b81605bea02` |
| `layout/pll/reports/20261209-234417-5fbc3592/route-spot-check/gen.clk_buf_nfet_w12_l0p15.json` | 3747 | `ca7d09e6c911bb0ca9d4365300688ea77b4c3a9013730f1970d2b570008568f6` |
| `layout/pll/reports/20261209-234417-5fbc3592/route-spot-check/gen.clk_buf_nfet_w1_l0p15.json` | 3755 | `f1d93836d28254991e5c44479f7d28724c3187e16931ac39e898c055b6e32d6d` |
| `layout/pll/reports/20261209-234417-5fbc3592/route-spot-check/gen.clk_buf_pfet_w24_l0p15.json` | 3758 | `712dfaa552d61d25fc2f232ab9ccf911643ebabaa7f8c323e118d564f216b2e4` |
| `layout/pll/reports/20261209-234417-5fbc3592/route-spot-check/gen.clk_buf_pfet_w2_l0p15.json` | 3737 | `051592d1391856d66d4fd7ff6fa600ed3a80d4e7257b0ee9f41671ee6d7ad950` |
| `layout/pll/reports/20261209-234417-5fbc3592/route-spot-check/gen.loop_filter_resxhigh_w1_l2p53.json` | 2277 | `e3bb858c3d7e86525e116bf5709ebfd44dc418af097c05759c191047c34c1a41` |
| `layout/pll/reports/20261209-234417-5fbc3592/route-spot-check/gen.loop_filter_resxhigh_w1_l5.json` | 2257 | `60a48d1ea57ed67a4b821f2c62bb22bae818d50fdf6688e0e8fef85667fba28f` |
| `layout/pll/reports/20261209-234417-5fbc3592/route-spot-check/gen.pfd_cp_nfet_w10_l0p15.json` | 3745 | `0e5dac652f4895393a3c86ff494229e55854bb90e03909b751c2c65a16975fd6` |
| `layout/pll/reports/20261209-234417-5fbc3592/route-spot-check/gen.pfd_cp_nfet_w10_l1.json` | 3348 | `e0f2fa9213d0fe1da5ff3ec35e27f4a458eee958c9c2c2074e5ad9053e31b70a` |
| `layout/pll/reports/20261209-234417-5fbc3592/route-spot-check/gen.pfd_cp_nfet_w1_l0p15_row0.json` | 8030 | `0c2314934864b38b4cb15175495d6e4d94f2e436d5c524b223bebdecc128b6bc` |
| `layout/pll/reports/20261209-234417-5fbc3592/route-spot-check/gen.pfd_cp_nfet_w1_l0p15_row1.json` | 8030 | `5f15158847d58a16b7ac26d7f90be5bc19816dd603f58d160b8aa5f3a81b4489` |
| `layout/pll/reports/20261209-234417-5fbc3592/route-spot-check/gen.pfd_cp_nfet_w1_l0p15_row2.json` | 8030 | `5abd3f86b1d73b16f11fa90ebfca01fbbecc2e6ad962bed0ecb8f6663b1503ec` |
| `layout/pll/reports/20261209-234417-5fbc3592/route-spot-check/gen.pfd_cp_nfet_w1_l0p3.json` | 7420 | `47cc51701e1e5c0bca8f9f96ebda2dceb9f14195e94b01c2b33ee9096a2e5f86` |
| `layout/pll/reports/20261209-234417-5fbc3592/route-spot-check/gen.pfd_cp_nfet_w1_l1.json` | 4209 | `fbecfcc13590148d9a5b98296762617c62f492d1bfb5f1806a52c30cfe7e5086` |
| `layout/pll/reports/20261209-234417-5fbc3592/route-spot-check/gen.pfd_cp_nfet_w2_l1.json` | 4181 | `f65e4d5497f40673bec901ddfb199364ec586494aee24477c28502fb5b205f54` |
| `layout/pll/reports/20261209-234417-5fbc3592/route-spot-check/gen.pfd_cp_pfet_w20_l0p15.json` | 3756 | `d4c7047e1fc87651ac9b92846c16b40bc2586ea015b0aa6dfcd754e62fff48e2` |
| `layout/pll/reports/20261209-234417-5fbc3592/route-spot-check/gen.pfd_cp_pfet_w20_l1.json` | 3359 | `cb803eb449f21bcb271b0eafef0a04cb636fee531d157224d4e556f7ff53e5b1` |
| `layout/pll/reports/20261209-234417-5fbc3592/route-spot-check/gen.pfd_cp_pfet_w2_l0p15_row0.json` | 7942 | `c7b28448f8b8462f62472c6e2a4a99b494c656d41236af2ba358c9be6b132520` |
| `layout/pll/reports/20261209-234417-5fbc3592/route-spot-check/gen.pfd_cp_pfet_w2_l0p15_row1.json` | 7942 | `aadf4c560b7296381d83bad9d62fec099a1f930fa10e462c4ecdb6dee4be478a` |
| `layout/pll/reports/20261209-234417-5fbc3592/route-spot-check/gen.pfd_cp_pfet_w2_l0p15_row2.json` | 7942 | `61f5439e4ae992290aa861866aac72e1b92707d34f170ef05feebf374cb52413` |
| `layout/pll/reports/20261209-234417-5fbc3592/route-spot-check/gen.pfd_cp_pfet_w2_l0p3.json` | 7334 | `ba28fab4f3d9e807106179ae0b3a0add4ca8e148c89babc0b7632db5765aebc3` |
| `layout/pll/reports/20261209-234417-5fbc3592/route-spot-check/gen.pfd_cp_pfet_w2_l1.json` | 4191 | `0ae0d404276bda28a402c84aee20b231d5a7b7e4e6a1a7a09a4e6e09bb0653be` |
| `layout/pll/reports/20261209-234417-5fbc3592/route-spot-check/gen.pfd_cp_pfet_w4_l1.json` | 3350 | `2d6d21ff34fe3c9c228f0119fcc031312d2f01da859a784e41fcc4df8e22e6b1` |
| `layout/pll/reports/20261209-234417-5fbc3592/route-spot-check/gen.pfd_cp_resxhigh_w1_l300.json` | 2255 | `cfe3ef3965efd284d068c1bf7171010c9dac015f419d2b5712d91e1c2c6d066a` |
| `layout/pll/reports/20261209-234417-5fbc3592/route-spot-check/gen.vco_ring5_nfet_w2_l0p15.json` | 7671 | `0f20716f37d549cbecedad1268eacb80ea92e3e35ff1641e5c3805970743d95a` |
| `layout/pll/reports/20261209-234417-5fbc3592/route-spot-check/gen.vco_ring5_nfet_w2_l0p5.json` | 7261 | `9054c8213c82c3aaaec789598bfbde592321c716efc3edd2111db57548bfe809` |
| `layout/pll/reports/20261209-234417-5fbc3592/route-spot-check/gen.vco_ring5_nfet_w8_l0p15.json` | 3745 | `68b1a8027276db226b3c822f41cf6fb59046384880f9ed314b4f01a8ec395e20` |
| `layout/pll/reports/20261209-234417-5fbc3592/route-spot-check/gen.vco_ring5_pfet_w16_l0p15.json` | 3758 | `3e05eaec08c7941a17758399967ab640d362c7eeae3b1e6fc663de4b0c9421ea` |
| `layout/pll/reports/20261209-234417-5fbc3592/route-spot-check/gen.vco_ring5_pfet_w4_l0p15.json` | 7687 | `ed5fdec16a3f123ca3dea99c62c6f9e37fe518b38700b0e22ec2f64333ed729a` |
| `layout/pll/reports/20261209-234417-5fbc3592/route-spot-check/gen.vco_ring5_pfet_w4_l0p5.json` | 7289 | `41c39ee7dce23a63c93d4f3071b2b3bb2426268e3ce5457dc5af6e498713ba30` |
| `layout/pll/reports/20261209-234417-5fbc3592/route-spot-check/lvs.json` | 1071904 | `bd2c2b13a912ae2ccb6e7de3d3ff207ccbf8e8fcfb09c651229bdedddd3fd2f1` |
| `layout/pll/reports/20261209-234417-5fbc3592/route-spot-check/lvs.libcell.sky130_fd_sc_hd__and2_2.json` | 10951 | `36c65f99b9a428afe772d109375b9fdf38f88392e2c1d7e0ffd2d67c04eee01d` |
| `layout/pll/reports/20261209-234417-5fbc3592/route-spot-check/lvs.libcell.sky130_fd_sc_hd__and2_2.request.json` | 591 | `60e378735eac5da2f5c99ec2f7369cb37872d2317a94e388f8fd75790dc66242` |
| `layout/pll/reports/20261209-234417-5fbc3592/route-spot-check/lvs.libcell.sky130_fd_sc_hd__and3_2.json` | 11426 | `a7043c52dc56a7f8eb6519bf50bb8d016ee12d94e30124ae4fa19589aad5fc1a` |
| `layout/pll/reports/20261209-234417-5fbc3592/route-spot-check/lvs.libcell.sky130_fd_sc_hd__and3_2.request.json` | 591 | `b0bc1ec01fdfef832fd8c6853624540cf6e43f6fb6c460f57ec4ea0b6c994e91` |
| `layout/pll/reports/20261209-234417-5fbc3592/route-spot-check/lvs.libcell.sky130_fd_sc_hd__and4_2.json` | 11917 | `2538a149ba9bcf4c63128bfb6948af18c177ab79b3516b5fb5ee1095c8379d1b` |
| `layout/pll/reports/20261209-234417-5fbc3592/route-spot-check/lvs.libcell.sky130_fd_sc_hd__and4_2.request.json` | 591 | `d70354a58178f64dab7d91b09066b7fc592344e03580df3364f013195d78a79b` |
| `layout/pll/reports/20261209-234417-5fbc3592/route-spot-check/lvs.libcell.sky130_fd_sc_hd__dfrtp_2.json` | 14401 | `e56a6335d82ed7fb7daa837a4cf066878798a491088147c7ef3dca6c627b0976` |
| `layout/pll/reports/20261209-234417-5fbc3592/route-spot-check/lvs.libcell.sky130_fd_sc_hd__dfrtp_2.request.json` | 593 | `2602b71d00373d91e1c1567f8406f37d6d9652aed960df4e4fe8f7691478caa4` |
| `layout/pll/reports/20261209-234417-5fbc3592/route-spot-check/lvs.libcell.sky130_fd_sc_hd__dfxtp_2.json` | 13600 | `f63dcb96b63c747c340eed40062a55275806c7f661f958cc34fdc995e24008ea` |
| `layout/pll/reports/20261209-234417-5fbc3592/route-spot-check/lvs.libcell.sky130_fd_sc_hd__dfxtp_2.request.json` | 593 | `96c95369fa344161a40bf919374ece5b779013b236dad6245593e546110ee42e` |
| `layout/pll/reports/20261209-234417-5fbc3592/route-spot-check/lvs.libcell.sky130_fd_sc_hd__inv_2.json` | 10206 | `62c6765659fbdfa422379d6b00a929168bfc0aca35a5e6517d8d8074257550ac` |
| `layout/pll/reports/20261209-234417-5fbc3592/route-spot-check/lvs.libcell.sky130_fd_sc_hd__inv_2.request.json` | 589 | `d7667386abef09f2c6eddf3d419c130d5e4ed97f87c58d35fba1f8a45412f4c1` |
| `layout/pll/reports/20261209-234417-5fbc3592/route-spot-check/lvs.libcell.sky130_fd_sc_hd__mux2_2.json` | 12231 | `36199daf2ca98ca6f1d860e9b94a7e0d69c2f5187517866008958b4f949ea05f` |
| `layout/pll/reports/20261209-234417-5fbc3592/route-spot-check/lvs.libcell.sky130_fd_sc_hd__mux2_2.request.json` | 591 | `abcbd4b39ef5e8883e80d35f3331a901160468cfc67b08b9312c84f389d57e55` |
| `layout/pll/reports/20261209-234417-5fbc3592/route-spot-check/lvs.libcell.sky130_fd_sc_hd__nor2_2.json` | 10676 | `fe1bf4ce2b3702874ad2fd2f8dad3b6ae89fbaa8cf9617aaab434e44f40b5b99` |
| `layout/pll/reports/20261209-234417-5fbc3592/route-spot-check/lvs.libcell.sky130_fd_sc_hd__nor2_2.request.json` | 591 | `c869d716f14f09957bf5ab862927bda6c095757b052f2bcd92c7c28d0098db84` |
| `layout/pll/reports/20261209-234417-5fbc3592/route-spot-check/lvs.libcell.sky130_fd_sc_hd__nor3_2.json` | 11152 | `17c6ba57448e057baa06a64e9ae8c062b6e30373e6c280917d200d52c71d9790` |
| `layout/pll/reports/20261209-234417-5fbc3592/route-spot-check/lvs.libcell.sky130_fd_sc_hd__nor3_2.request.json` | 591 | `2c29c38ecebb054d70ceba90a890439e9d51e942dfd1ae80e4db407185403984` |
| `layout/pll/reports/20261209-234417-5fbc3592/route-spot-check/lvs.libcell.sky130_fd_sc_hd__nor4_2.json` | 11642 | `83d1f75f129a98d9cf988f5e84516796e7696493ba1edeb61ab5c227e4fd6366` |
| `layout/pll/reports/20261209-234417-5fbc3592/route-spot-check/lvs.libcell.sky130_fd_sc_hd__nor4_2.request.json` | 591 | `b5bd252cf55caf37d8da5844b5506fadff7552854015535975ac5e92a1d5faed` |
| `layout/pll/reports/20261209-234417-5fbc3592/route-spot-check/lvs.libcell.sky130_fd_sc_hd__xnor2_2.json` | 11551 | `30194b047aad581c846c4fbc742330f941780d6b1aa27aa7adce4494bbce11b9` |
| `layout/pll/reports/20261209-234417-5fbc3592/route-spot-check/lvs.libcell.sky130_fd_sc_hd__xnor2_2.request.json` | 593 | `134f11631f3e749864540071b773342b0420203eca25d968d2d54c9d14d5aeba` |
| `layout/pll/reports/20261209-234417-5fbc3592/route-spot-check/lvs.libcell.sky130_fd_sc_hd__xor2_2.json` | 11542 | `b0d1d5e42fc32a3588e0dd1b7e51ec4743b6e27494486197860638a03ef440de` |
| `layout/pll/reports/20261209-234417-5fbc3592/route-spot-check/lvs.libcell.sky130_fd_sc_hd__xor2_2.request.json` | 591 | `7a3331176caee053917964033b249b29d755d354524d66f7abbe59a75dda69c3` |
| `layout/pll/reports/20261209-234417-5fbc3592/route-spot-check/lvs.request.json` | 506 | `7cc4b3c97a61aa86ae2f79ef0c7aebe790a130729ddd9db782b9f41914e098a9` |
| `layout/pll/reports/20261209-234417-5fbc3592/route-spot-check/pll_top.spice` | 105149 | `302295b559387f2302d9cea68f34305db06cfe5fcc1e045c05fb58fbd34fb2ac` |
| `layout/pll/reports/20261209-234417-5fbc3592/route-spot-check/reference.device_map.json` | 138 | `6fee2a4fa81b13cf35c645967a72a9912e04fd51293eae36295cb7000ec51ee3` |
| `layout/pll/reports/20261209-234417-5fbc3592/route-spot-check/reference.spice` | 31213 | `67755e725d399066c1a6f956e45d05c8f351cfeab5c082c385f6aa178a57adda` |
| `layout/pll/reports/20261209-234417-5fbc3592/vco_ring5_nfet_w2_l0p15.gds` | 4982 | `b6e3481249f6ae1106cebb44ff5fe90ca60e0c01ae0c6e2b300d35161314d01f` |
| `layout/pll/reports/20261209-234417-5fbc3592/vco_ring5_nfet_w2_l0p5.gds` | 4976 | `04107e3e2f992d22b79498c634a86d16dd118956afc127a0c836e93bdf4d7875` |
| `layout/pll/reports/20261209-234417-5fbc3592/vco_ring5_nfet_w8_l0p15.gds` | 1078 | `e398c9c32b0af6d5a3a5a7c5d8215550a24eb5befdaeb38d642949ca4e55327d` |
| `layout/pll/reports/20261209-234417-5fbc3592/vco_ring5_pfet_w16_l0p15.gds` | 1142 | `779dd355eedb7c03183423cdb55b537b95815bf57f69a25b62bb83500eb83d37` |
| `layout/pll/reports/20261209-234417-5fbc3592/vco_ring5_pfet_w4_l0p15.gds` | 5046 | `0fa058d78e0cb2e1431eb677fbf3f705b0b6f5f13eef16ad53e0a94e29d79fea` |
| `layout/pll/reports/20261209-234417-5fbc3592/vco_ring5_pfet_w4_l0p5.gds` | 5040 | `c52898509f8decaafafd1fe0769245d206626b0334c71788c3962d59919e2979` |
