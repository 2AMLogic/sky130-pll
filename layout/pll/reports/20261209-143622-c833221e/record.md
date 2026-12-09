# PLL layout record: 20261209-143622-c833221e

Device-level layout of the closed-loop PLL schematic (`design/top/netlist/top.spice`), drawn by `layout/bin/run-pll-layout-flow.sh` (issue #16). Read this file first; everything else in this directory is the raw `klt` evidence it summarises.

- **Spec row(s)**: none -- none. This flow draws a device-level, *unrouted* floorplan of design/top/netlist/top.spice and checks it against the schematic's own device set (issue #16) -- every record it mints says so itself under 'What this layout is not': no simulation is run from the layout, so it makes no claim against any spec/target-spec.md row. Area (row 18) is deliberately NOT cited: the placed sizes this record reports are an unrouted floorplan's extent, not a block area, and reporting them against a row whose target is 'a budget, not a result' would read as evidence toward an area number this flow cannot yet support. Revisit this declaration when routing closes (issue #18) and an area result becomes meaningful.
- **Supersedes**: `20261209-115018-bd3b2985` (the newest record when this one was minted; it is kept unedited)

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

- Record ID: `20261209-143622-c833221e`
- Schematic netlist: `design/top/netlist/top.spice`
- `klt` version: `klt 0.10.1.dev1474+g773f1934d96a` (see `layout/requirements.txt`)
- KLayout engine version: `0.30.14`
- PDK: `sky130A`, `open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`
- PDK pin cross-check: compare `version` above against `sim/pdk.json`'s `open_pdks_commit` -- this flow does not itself enforce the pin (unlike `sim/harness/pdk.py`), so a mismatch here is a manual reproducibility note, not a hard failure.
- Repo state: `c833221eed7c8cbff4ec35ee7a3daeee5183e79e` on `feature/issue-18` (dirty)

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

The raw bytes of this run are in the fleet artifact store, not in git (DR-012). Manifest: `manifests/artifacts/layout-pll-20261209-143622-c833221e.manifest.json` (178 objects, 6498518 B). Paths cited above are the manifest `name`s. Pinned harness boilerplate (`.spiceinit`, the exact `lvs.request.json` bytes in `PINNED_BOILERPLATE`) is omitted by rule (DR-014, DR-015). Check them against the store, or fetch one hash-verified, with:

```
klt artifact verify manifests/artifacts/layout-pll-20261209-143622-c833221e.manifest.json
klt artifact get manifests/artifacts/layout-pll-20261209-143622-c833221e.manifest.json#<name> -o <out>
```

| name | size (B) | sha256 |
|---|---:|---|
| `layout/pll/reports/20261209-143622-c833221e/build.json` | 3163 | `2ea2abdfd789684d5ddca3ca2b6b6edd796a2acf98584cade26898c2a6f23d55` |
| `layout/pll/reports/20261209-143622-c833221e/cells.divider_intN.json` | 17764 | `2de0eeb424752155530c3ea379ad4b96546add82c82b83432fb0ac7bb261a18a` |
| `layout/pll/reports/20261209-143622-c833221e/cells.top.json` | 46091 | `401e94f49d67ee35f0a622521f7674208d05e5f75cadd89fe822d86fb8ba4688` |
| `layout/pll/reports/20261209-143622-c833221e/clk_buf_nfet_w12_l0p15.gds` | 1072 | `219c4c9e3f3e17bbd70702f63f2d0a4b3b41c67986673f1fb983a22fe94caeea` |
| `layout/pll/reports/20261209-143622-c833221e/clk_buf_nfet_w1_l0p15.gds` | 1072 | `a3cbb0313b377235a0d637a6493f286c1f0f462beb5d79c7893bbd2183be3675` |
| `layout/pll/reports/20261209-143622-c833221e/clk_buf_pfet_w24_l0p15.gds` | 1136 | `eb92416392628d78bacbd23273c1b0b918a0e057269413c046c4317b52326e92` |
| `layout/pll/reports/20261209-143622-c833221e/clk_buf_pfet_w2_l0p15.gds` | 1136 | `1be9fee71d4cd7da023a6d9aee617de3f00d7f3339c96a3c6463f40a31b98b48` |
| `layout/pll/reports/20261209-143622-c833221e/compose.clk_buf.request.json` | 14016 | `61682ee1e0f273aacaac5733eeb8486ada1cba0b036e93803709e08a80b6274f` |
| `layout/pll/reports/20261209-143622-c833221e/compose.clk_buf.response.json` | 4064 | `0553148b46273941975c21a6b25d3b439576b621bbc6c8a14febba6ac5632e0c` |
| `layout/pll/reports/20261209-143622-c833221e/compose.divider_intN.request.json` | 22307 | `8210647372760024d43bd659506a2d81bb586b40302125e1c30522d0efe4fc0c` |
| `layout/pll/reports/20261209-143622-c833221e/compose.divider_intN.response.json` | 29545 | `61462c7a3d3d0c2ce848431ef4e8b10f03010c3ba8c9ece293a2ba142b41664b` |
| `layout/pll/reports/20261209-143622-c833221e/compose.loop_filter.request.json` | 10767 | `229f5b8d60714de2c8e65bb34fac9723959cc4dedce46a9c1fcfa3635e6c48a3` |
| `layout/pll/reports/20261209-143622-c833221e/compose.loop_filter.response.json` | 4600 | `de1371a7d92889fe25a6839f55ba7de015032aa8a6f7eff74b2c709482c997dc` |
| `layout/pll/reports/20261209-143622-c833221e/compose.pfd_cp.request.json` | 97651 | `e30dfce89f16187fa45cc31bb26a8e33aba630cf967dc381a80427116233f154` |
| `layout/pll/reports/20261209-143622-c833221e/compose.pfd_cp.response.json` | 13049 | `73a2ef8564576f7d93e65e9db02d6d7d54dc05acaee5ed1fc376507a4ab28758` |
| `layout/pll/reports/20261209-143622-c833221e/compose.top.request.json` | 2443 | `44557556998e4f12fcfbfb0f810d8d03f99007e3e30cff30507ffd790c098459` |
| `layout/pll/reports/20261209-143622-c833221e/compose.top.response.json` | 4205 | `f724b3d1cbf6db23a1fc40cb523d2db8de9f0d12c9dce8745508fefad3192a2a` |
| `layout/pll/reports/20261209-143622-c833221e/compose.vco_ring5.request.json` | 40094 | `a7ae755801e076ed43f93c7de8aef71cb5cf19b8a6e7904e1841a0148437f6da` |
| `layout/pll/reports/20261209-143622-c833221e/compose.vco_ring5.response.json` | 5581 | `09a3842087e717f25237393c41c8bfff13b2da333859260f406e4b35f327b328` |
| `layout/pll/reports/20261209-143622-c833221e/draw.loop_filter_XC1.json` | 1056 | `6b5d91607410aac0b536084c503c1955335506bcfa9f9c2173dd205e02ee51cb` |
| `layout/pll/reports/20261209-143622-c833221e/draw.loop_filter_XC1.params.json` | 309 | `1c4f2d3c0c92fee86eaab21bf234a5251a8102d92b88e718e24cdc7033908a90` |
| `layout/pll/reports/20261209-143622-c833221e/draw.loop_filter_XC2.json` | 1024 | `a0eaf377848683572f2bd9da902a1e2191fcd71f0f1e00d91f52183acff6fd2b` |
| `layout/pll/reports/20261209-143622-c833221e/draw.loop_filter_XC2.params.json` | 305 | `f9914a5f3e0ed6e2ea20e33d1ae7017f77f991e32013384a3d758763740f5f78` |
| `layout/pll/reports/20261209-143622-c833221e/draw.loop_filter_XC3.json` | 1024 | `6fc64cbe93948172ad2f1a76b80b73f75b195a8215bbc1556180bed490cafe8d` |
| `layout/pll/reports/20261209-143622-c833221e/draw.loop_filter_XC3.params.json` | 305 | `b5644856b66a0ffd18b82842020ebd552f5cfdbc822b4de4c5825498d31c81a7` |
| `layout/pll/reports/20261209-143622-c833221e/drc.json` | 23252 | `b1b2e2f7e5c056ab9dbd6e7075a47fa598338bfd8124eb09fa11ba905a6ef404` |
| `layout/pll/reports/20261209-143622-c833221e/extract.json` | 666701 | `5e6895199a2602908315c1f2009c4c9f83c08efce0b94152b62a7d7e04ba2545` |
| `layout/pll/reports/20261209-143622-c833221e/extract.pll_clk_buf.json` | 12329 | `d07be9867f75e60a232af8ef674c3c65f09813bd5aea45999235a9cecfaffb96` |
| `layout/pll/reports/20261209-143622-c833221e/extract.pll_divider_intN.json` | 436164 | `315be36b3f7e0243c23c3b798deca4156caea49d94e075071eb663d7a0eba21c` |
| `layout/pll/reports/20261209-143622-c833221e/extract.pll_loop_filter.json` | 10744 | `8955662c2c220804dd228d3206cbbe90389531298ac3b0d0d29ef7f63dbae37c` |
| `layout/pll/reports/20261209-143622-c833221e/extract.pll_pfd_cp.json` | 100010 | `b6cd4759140d80e494bc0bebada3e5d53d7bc26aeed0197a455371a713b83741` |
| `layout/pll/reports/20261209-143622-c833221e/extract.pll_vco_ring5.json` | 46304 | `5077ce3c588f9d40434fb3aa09ddd4a3c627dec415c5353ba789cd407befce95` |
| `layout/pll/reports/20261209-143622-c833221e/gen.clk_buf_nfet_w12_l0p15.json` | 2695 | `7a326073c122b27e20d2a43e464f84fac1eb6de98c1cf52951e18068b0a7c36c` |
| `layout/pll/reports/20261209-143622-c833221e/gen.clk_buf_nfet_w1_l0p15.json` | 2690 | `697c83f92aa3949e70ec04ee92b4ac677fd72d72bd1a01239eef900e6599df51` |
| `layout/pll/reports/20261209-143622-c833221e/gen.clk_buf_pfet_w24_l0p15.json` | 2695 | `17061aec5fcb1a542bce1f65adb8bd8007197e2e79351d212d9e7531c477381e` |
| `layout/pll/reports/20261209-143622-c833221e/gen.clk_buf_pfet_w2_l0p15.json` | 2674 | `de2723d274f8569723fa0910dc370cb5e9a5c6ac0d74ae5a36916675d7a6a655` |
| `layout/pll/reports/20261209-143622-c833221e/gen.loop_filter_resxhigh_w1_l2p53.json` | 2277 | `fd41fd8ed9a53c7b220f56caa3d840b5d89c78bb71d5eddf8eb2dab89ab02ed6` |
| `layout/pll/reports/20261209-143622-c833221e/gen.loop_filter_resxhigh_w1_l5.json` | 2257 | `c04a59ac86b4d182742dab5644c41efff96a4cd1e85c46c00ad98816c6515b17` |
| `layout/pll/reports/20261209-143622-c833221e/gen.pfd_cp_nfet_w10_l0p15.json` | 2693 | `c81b3987ea41fd9057629b77e0e480ab6fe90106fd226a9ece5e78f78b2d0456` |
| `layout/pll/reports/20261209-143622-c833221e/gen.pfd_cp_nfet_w10_l1.json` | 2296 | `04e1519a2093853d03ffffc96d330abbd252b7c00f0f238f1ca8dabc426edcf7` |
| `layout/pll/reports/20261209-143622-c833221e/gen.pfd_cp_nfet_w1_l0p15_row0.json` | 6560 | `dd098a9c3c8a47a71fcac902e5b0ccff19e8c4f245635681af7daede0d5b3f45` |
| `layout/pll/reports/20261209-143622-c833221e/gen.pfd_cp_nfet_w1_l0p15_row1.json` | 6560 | `6087a1d09b23ae68ea764929492e5f12c6a9e9453fee7f436b2d8496492168ca` |
| `layout/pll/reports/20261209-143622-c833221e/gen.pfd_cp_nfet_w1_l0p15_row2.json` | 6560 | `ac4daf7053c9dcada7c4f5d7f98b7cdca7bc87db3ef94c277e6a619628162e70` |
| `layout/pll/reports/20261209-143622-c833221e/gen.pfd_cp_nfet_w1_l0p3.json` | 6058 | `364e64fa3ddeda5e4cc3c8da6e14878e9d2cc0030f348fe1158a072c08b99557` |
| `layout/pll/reports/20261209-143622-c833221e/gen.pfd_cp_nfet_w1_l1.json` | 3076 | `3e6736c517d6a32329628e8f68047c5365bba81c3a17aeb664e5f58283b6c36b` |
| `layout/pll/reports/20261209-143622-c833221e/gen.pfd_cp_nfet_w2_l1.json` | 3048 | `772cb8079ee5af805a95541f9d423770390daf8c80b574192fab024c02a5502e` |
| `layout/pll/reports/20261209-143622-c833221e/gen.pfd_cp_pfet_w20_l0p15.json` | 2693 | `dff3a81ecb74cbe517ec4033e493ef693758182ddcf94012849192c70de2d911` |
| `layout/pll/reports/20261209-143622-c833221e/gen.pfd_cp_pfet_w20_l1.json` | 2296 | `46c194e4389a77270158a508ca75ef84c1d61cd0aa6e4485292edef97becf912` |
| `layout/pll/reports/20261209-143622-c833221e/gen.pfd_cp_pfet_w2_l0p15_row0.json` | 6462 | `8eeb85ceb4f32c6be49191690d7e474c35b44e5a73e6ad267d4184e3e6339bc6` |
| `layout/pll/reports/20261209-143622-c833221e/gen.pfd_cp_pfet_w2_l0p15_row1.json` | 6462 | `53ec2b6797eec9186e47cfe1872f834a4cc09b00a2aa8c05c77d72906141840e` |
| `layout/pll/reports/20261209-143622-c833221e/gen.pfd_cp_pfet_w2_l0p15_row2.json` | 6462 | `29945a8df21e46383b1e12ca022cdc230dd7f84d03a813d7b6118556f22cf2e7` |
| `layout/pll/reports/20261209-143622-c833221e/gen.pfd_cp_pfet_w2_l0p3.json` | 6014 | `aea27f31e448c7ed5cce1c68a861d9f395359f296295666d0add2340c9e04fcd` |
| `layout/pll/reports/20261209-143622-c833221e/gen.pfd_cp_pfet_w2_l1.json` | 3046 | `5026b6e99f683b7e65155038a16aba95f51414ad0d91846b58af4f7a85a660bf` |
| `layout/pll/reports/20261209-143622-c833221e/gen.pfd_cp_pfet_w4_l1.json` | 2302 | `c50f9eac7fb7cc6f87307c07297da39c4b6be8876b2b3b4254b279ec1ae86c9a` |
| `layout/pll/reports/20261209-143622-c833221e/gen.pfd_cp_resxhigh_w1_l300.json` | 2255 | `25234b1fe2b9c1aa8d5bb8c823c078cfe551b826c38e1e4bd6a2a8690d33030b` |
| `layout/pll/reports/20261209-143622-c833221e/gen.vco_ring5_nfet_w2_l0p15.json` | 6474 | `1797c059bcc12f63c8f185a2bb7799baeecdf1cf4cdbab93c1f08ff8a6f57372` |
| `layout/pll/reports/20261209-143622-c833221e/gen.vco_ring5_nfet_w2_l0p5.json` | 6022 | `fb512de07f5c7786d8e3c8709996bbf898332e16ac4645d01a94de3d3b1b122c` |
| `layout/pll/reports/20261209-143622-c833221e/gen.vco_ring5_nfet_w8_l0p15.json` | 2693 | `17486f24608ef74c43beab4dca20a735eb26ce9a6423cb6985bddcea8b9b460c` |
| `layout/pll/reports/20261209-143622-c833221e/gen.vco_ring5_pfet_w16_l0p15.json` | 2697 | `61e2cf2fc3e5412675433ed782410a59fc3288cb7accdb8c91b608fb0f42cfaf` |
| `layout/pll/reports/20261209-143622-c833221e/gen.vco_ring5_pfet_w4_l0p15.json` | 6612 | `772f98e6bd6b26f6594e0b384f95965f1802618cb6c5c5866422593bcc19837d` |
| `layout/pll/reports/20261209-143622-c833221e/gen.vco_ring5_pfet_w4_l0p5.json` | 6160 | `967beb955e67735af423e1e5ca2145bee3051cd3840b555ef41ab67c4084bb19` |
| `layout/pll/reports/20261209-143622-c833221e/loop_filter_XC1.gds` | 246 | `731c8bb91fde6a337fcc4be9ed3e7d67fb892b4c099f652895631924f8ac056f` |
| `layout/pll/reports/20261209-143622-c833221e/loop_filter_XC2.gds` | 246 | `2f1064f7dc8d091776b7ef428fd3109d3f58a691c6c44072b099fff6d37fa06e` |
| `layout/pll/reports/20261209-143622-c833221e/loop_filter_XC3.gds` | 246 | `d7a22ac46f7033965e16f567bd0e8f615c7c04e1d9b54ec3a2c6fca1ce43c5d1` |
| `layout/pll/reports/20261209-143622-c833221e/loop_filter_resxhigh_w1_l2p53.gds` | 968 | `95a4eb1cd67ffb5d54c141e39173c297b3757f23bd9184726adc94819139080d` |
| `layout/pll/reports/20261209-143622-c833221e/loop_filter_resxhigh_w1_l5.gds` | 956 | `931ae889a0c4264da4ec98f736da9838e9e5c90b14c2201c7ca9d6c80fa815a2` |
| `layout/pll/reports/20261209-143622-c833221e/pfd_cp_nfet_w10_l0p15.gds` | 1072 | `6a9f8434fcbf7fa94b5dc422ebfaa9815878d79cbcaceae5a849dbcee4223444` |
| `layout/pll/reports/20261209-143622-c833221e/pfd_cp_nfet_w10_l1.gds` | 1060 | `2565c88f37f226cbcba637215b31c672c5b15744da3969155933212d30a60135` |
| `layout/pll/reports/20261209-143622-c833221e/pfd_cp_nfet_w1_l0p15_row0.gds` | 4924 | `422b1008bb7fc82b6686f4396aebe3986b164ed7fb5fb61a1d52b8eaaba51659` |
| `layout/pll/reports/20261209-143622-c833221e/pfd_cp_nfet_w1_l0p15_row1.gds` | 4924 | `7bcb09f41b4bc099d03bad5e3bb5c9205963d89cbb73f5d04b7cb41362182109` |
| `layout/pll/reports/20261209-143622-c833221e/pfd_cp_nfet_w1_l0p15_row2.gds` | 4924 | `a0332251a913a1a770c3ec9a7722590cc4f5c85cbd923bf455a98e11f8e55c73` |
| `layout/pll/reports/20261209-143622-c833221e/pfd_cp_nfet_w1_l0p3.gds` | 4970 | `1d77458f72dd4460faeffd64e6b82314ab67de0635a8bff7543b71c0ef04a01e` |
| `layout/pll/reports/20261209-143622-c833221e/pfd_cp_nfet_w1_l1.gds` | 1828 | `eb0e51dd78d8ca0bd8bbf4daf291035544faba09221683e8fa5d23a4cb195e89` |
| `layout/pll/reports/20261209-143622-c833221e/pfd_cp_nfet_w2_l1.gds` | 1828 | `38f68239d1202d7ae0bb4f870b020ccecee92fc4580948360f1954d76479b6fc` |
| `layout/pll/reports/20261209-143622-c833221e/pfd_cp_pfet_w20_l0p15.gds` | 1136 | `fa5e192ce95607d9b5dc21806e79b822d2bbf84d6b5aa5b1da1f9f2d98926c27` |
| `layout/pll/reports/20261209-143622-c833221e/pfd_cp_pfet_w20_l1.gds` | 1124 | `d501ca65efa411c0d103cfa96d795af4caf94ce10395dd77439f57fc18b9588d` |
| `layout/pll/reports/20261209-143622-c833221e/pfd_cp_pfet_w2_l0p15_row0.gds` | 4988 | `824ce43ea42eafec68a0627cd21efe3739bf131b126faf30272c1fe24160d880` |
| `layout/pll/reports/20261209-143622-c833221e/pfd_cp_pfet_w2_l0p15_row1.gds` | 4988 | `901f10d40ba6454494aa597e6178aa06589c359b6e24101884b83864b4ee1b85` |
| `layout/pll/reports/20261209-143622-c833221e/pfd_cp_pfet_w2_l0p15_row2.gds` | 4988 | `86d3514d1ee00a4b5dc51c2f7e7cf6743f5b8059530355947681bd907857a399` |
| `layout/pll/reports/20261209-143622-c833221e/pfd_cp_pfet_w2_l0p3.gds` | 5034 | `393114482070d274ad12ed7165c31867f6e3678a56bc29de21427b275429fbb9` |
| `layout/pll/reports/20261209-143622-c833221e/pfd_cp_pfet_w2_l1.gds` | 1892 | `c93181c6608571abaac9f2a5676a457f354e9bb5d1d3597e3eae11394efc0a67` |
| `layout/pll/reports/20261209-143622-c833221e/pfd_cp_pfet_w4_l1.gds` | 1124 | `5cdaccd4742ba3c4bdd7430456ff098d3bec3158dd641b55627585a6c3716959` |
| `layout/pll/reports/20261209-143622-c833221e/pfd_cp_resxhigh_w1_l300.gds` | 950 | `b09db95e3ec15ddf5832ccff56514e70924b9526bd3bee40c7247c150f0e490b` |
| `layout/pll/reports/20261209-143622-c833221e/plan.json` | 64954 | `cc824189b6405f275e27332589c49a43ccb7309d528a9918669df989aa4d7fde` |
| `layout/pll/reports/20261209-143622-c833221e/pll_clk_buf.extract.spice` | 597 | `70c4163365277f0aed2baf66f78fa9c46a6b744ca56affe5b1f3c051070dc60a` |
| `layout/pll/reports/20261209-143622-c833221e/pll_clk_buf.gds` | 4634 | `6aece65b54dd2cc9ea59d5988cae69e354065b01174e1001b78edba0450d3104` |
| `layout/pll/reports/20261209-143622-c833221e/pll_divider_intN.extract.spice` | 90218 | `613c7e7a3be1628bc7d0577ad7fb1f499a55f4c0d2c50dfc681834d812488cfa` |
| `layout/pll/reports/20261209-143622-c833221e/pll_divider_intN.gds` | 358788 | `8ea52579e59987fb50a43db40949cc924de67f39c34173794324abbd705774c0` |
| `layout/pll/reports/20261209-143622-c833221e/pll_loop_filter.extract.spice` | 606 | `16fa5164e7e5d653f75ee2927d2efedb8a184a87f197776285bb43cbe4e4298d` |
| `layout/pll/reports/20261209-143622-c833221e/pll_loop_filter.gds` | 2886 | `1833a51401427391eaa0a155aa9e112fafe7d809012cc59b910849f40180868a` |
| `layout/pll/reports/20261209-143622-c833221e/pll_pfd_cp.extract.spice` | 7537 | `ce6dbe1cab557300ac8d85042d3971ed5b84c46fafc717458c47c4500e770c13` |
| `layout/pll/reports/20261209-143622-c833221e/pll_pfd_cp.gds` | 52276 | `fb7631d79808c869ae20a185c35fc42830e4a9b455003ab2a960fc2115426460` |
| `layout/pll/reports/20261209-143622-c833221e/pll_top.gds` | 441256 | `a8534378565da71bfde05f138e6582d1a9a2d5f27bb350e34cfae055c2d39662` |
| `layout/pll/reports/20261209-143622-c833221e/pll_top.spice` | 103809 | `5daa4954b9ee31982c8c15209af7663385b0d6452b92a225d7a7b7a82c5e5050` |
| `layout/pll/reports/20261209-143622-c833221e/pll_vco_ring5.extract.spice` | 3268 | `ed19cd467cd7e1794cf1a6c99603789e66f4616db26637844259eda04ad23feb` |
| `layout/pll/reports/20261209-143622-c833221e/pll_vco_ring5.gds` | 22560 | `967fbc29e519cc494e719c539eb054b090a3883aa1d34e656e129c37b6133ac8` |
| `layout/pll/reports/20261209-143622-c833221e/render.json` | 8108 | `3c5fc17e3028a8b58238155a205a83705e65e0a8fe3f25fcdbe489b10af600cc` |
| `layout/pll/reports/20261209-143622-c833221e/renders/overview.png` | 40676 | `bc183c89be7f5d5b34be70cd60a00a50fa12a83277b18f0b7286adade9d50962` |
| `layout/pll/reports/20261209-143622-c833221e/report.md` | 112 | `c775f93c723be846c171241e67d8dd7091e3286248cf0b77e101a9d0984fc10a` |
| `layout/pll/reports/20261209-143622-c833221e/route-spot-check/build.json` | 41584 | `8edb27f3cd43ec80392a191dac3e481239700f839b8613dbf88f2a65bdfb0ad6` |
| `layout/pll/reports/20261209-143622-c833221e/route-spot-check/compose.clk_buf.request.json` | 22931 | `da01febd0265a8040152d685b14b351c3888f624e16d183ad7f872989a695aaa` |
| `layout/pll/reports/20261209-143622-c833221e/route-spot-check/compose.clk_buf.response.json` | 25204 | `6d02ca70a2e5471efa7588d45b574969ec8eba36135ae50908446fa6f3a4c3b3` |
| `layout/pll/reports/20261209-143622-c833221e/route-spot-check/compose.divider_intN.request.json` | 22433 | `19a511f5917115d18cd2283bec9c23c2897ad2f93fd57c48e0e2ada00cc86ef5` |
| `layout/pll/reports/20261209-143622-c833221e/route-spot-check/compose.divider_intN.response.json` | 29671 | `76bedb62057ff94eebfc5438a174ccb1df94d085dd9266c4846b62e11142ccd8` |
| `layout/pll/reports/20261209-143622-c833221e/route-spot-check/compose.loop_filter.request.json` | 12357 | `2a6c34095937a7a1d22a106cd77a93633f398f87923b440edc8412af40ea026d` |
| `layout/pll/reports/20261209-143622-c833221e/route-spot-check/compose.loop_filter.response.json` | 13555 | `d7ee151cd4c0204fe3df11e203aa34ae006f71ccfd16eb3ed013b0df0da949d5` |
| `layout/pll/reports/20261209-143622-c833221e/route-spot-check/compose.pfd_cp.request.json` | 149297 | `a79adeae4899fe47b18f0324a8c41da43ecef026a030d95df3a6f83d5c4734c3` |
| `layout/pll/reports/20261209-143622-c833221e/route-spot-check/compose.pfd_cp.response.json` | 283577 | `a1106b33a9925e7452633b34d06be301a760ab6e59963922156a521ec82df7e4` |
| `layout/pll/reports/20261209-143622-c833221e/route-spot-check/compose.top.request.json` | 534072 | `44548747692136fd39d881bb42387eb96ebd6180910d17d6dc3beb8c5006d267` |
| `layout/pll/reports/20261209-143622-c833221e/route-spot-check/compose.top.response.json` | 23659 | `89c159d739ba03307f7ca5094dd4c3168ef988ba99c3b306a3cf8d7613992351` |
| `layout/pll/reports/20261209-143622-c833221e/route-spot-check/compose.vco_ring5.request.json` | 60391 | `56b59137aee0fc975a3e8a589594c8c372f8a2401ae134cf53745a7d15a03248` |
| `layout/pll/reports/20261209-143622-c833221e/route-spot-check/compose.vco_ring5.response.json` | 104105 | `991da022339d7cf3a502a4b10d5509c535e83d619d662bfdd7d58b9861611bfa` |
| `layout/pll/reports/20261209-143622-c833221e/route-spot-check/drc.json` | 20528 | `6af73bfa3ea2ba91a1bb2a3b31cad67852876150f874d13fd7dfc7ca0c5e718e` |
| `layout/pll/reports/20261209-143622-c833221e/route-spot-check/extract.json` | 626810 | `f6ddedf8c809511250e8bb49eb9a8240cb29813cc325c6b11200a27172c0fd77` |
| `layout/pll/reports/20261209-143622-c833221e/route-spot-check/gen.clk_buf_nfet_w12_l0p15.json` | 3747 | `c7329e74bb646bc711587da87f057feeb3b58a5940e6c09a4a3da31dc34ffcca` |
| `layout/pll/reports/20261209-143622-c833221e/route-spot-check/gen.clk_buf_nfet_w1_l0p15.json` | 3755 | `fdb0a0a14ed3f4fb3bc2e57931b61c21714a4141b42ba69968b194e603425700` |
| `layout/pll/reports/20261209-143622-c833221e/route-spot-check/gen.clk_buf_pfet_w24_l0p15.json` | 3758 | `49ac15c3a83599f881c17b27ab1c3e28ecd50ee13d52d4d09d682e62e16063d9` |
| `layout/pll/reports/20261209-143622-c833221e/route-spot-check/gen.clk_buf_pfet_w2_l0p15.json` | 3737 | `5631b5d6712a63af6107fe144e8f842e612d00f89aee1e6ea383b9e92db7450b` |
| `layout/pll/reports/20261209-143622-c833221e/route-spot-check/gen.loop_filter_resxhigh_w1_l2p53.json` | 2277 | `fd41fd8ed9a53c7b220f56caa3d840b5d89c78bb71d5eddf8eb2dab89ab02ed6` |
| `layout/pll/reports/20261209-143622-c833221e/route-spot-check/gen.loop_filter_resxhigh_w1_l5.json` | 2257 | `c04a59ac86b4d182742dab5644c41efff96a4cd1e85c46c00ad98816c6515b17` |
| `layout/pll/reports/20261209-143622-c833221e/route-spot-check/gen.pfd_cp_nfet_w10_l0p15.json` | 3745 | `7df30088eb42febdb33914bc6f478d518d5a6d45960ab58ccd28568ed0e174b9` |
| `layout/pll/reports/20261209-143622-c833221e/route-spot-check/gen.pfd_cp_nfet_w10_l1.json` | 3348 | `a4530ed636f0e3f1775828e6c08bf761b4146ef250c3e4e377a1d750ee3b5c10` |
| `layout/pll/reports/20261209-143622-c833221e/route-spot-check/gen.pfd_cp_nfet_w1_l0p15_row0.json` | 8030 | `8a7318da7a53b1d19bc96fcc7497229a9c6bb1789fcd5f3729864d50e97f5203` |
| `layout/pll/reports/20261209-143622-c833221e/route-spot-check/gen.pfd_cp_nfet_w1_l0p15_row1.json` | 8030 | `d3e1d2f5a6fddf73ba1a6e45adbbfdb58e190b054eae9d473bb0584c80aa8c85` |
| `layout/pll/reports/20261209-143622-c833221e/route-spot-check/gen.pfd_cp_nfet_w1_l0p15_row2.json` | 8030 | `455615e27c8f99a3da8bf633892bad0c82a4e4aec2e7e671136fd6a18daaa917` |
| `layout/pll/reports/20261209-143622-c833221e/route-spot-check/gen.pfd_cp_nfet_w1_l0p3.json` | 7420 | `1fb77d4792f8aaf1c4fd0f016faad91cd688530398f3ef8c2061c0a73e0c256c` |
| `layout/pll/reports/20261209-143622-c833221e/route-spot-check/gen.pfd_cp_nfet_w1_l1.json` | 4209 | `96e5241f37f4f6bc5e6b363af28639be7cca2433693395c6418ac778b1a324de` |
| `layout/pll/reports/20261209-143622-c833221e/route-spot-check/gen.pfd_cp_nfet_w2_l1.json` | 4181 | `ead57a72b0c7d6c8be5bb6df3ed660161b262fc36a2f262680ac2cd6954ed75f` |
| `layout/pll/reports/20261209-143622-c833221e/route-spot-check/gen.pfd_cp_pfet_w20_l0p15.json` | 3756 | `8e4531025a97b184800d3bc29a8a74ac1d1dfddc5d4f1a9d2dd60960dad63b9e` |
| `layout/pll/reports/20261209-143622-c833221e/route-spot-check/gen.pfd_cp_pfet_w20_l1.json` | 3359 | `5f76bd8841cfc9e131f2f7fc7bc67081920fd24de1f0126f73cbd066c4f3800a` |
| `layout/pll/reports/20261209-143622-c833221e/route-spot-check/gen.pfd_cp_pfet_w2_l0p15_row0.json` | 7942 | `d285f7f34d7116e5e2b1a0bbaf9f7a8f6b3955067147191a8a6d1c63e3c433fa` |
| `layout/pll/reports/20261209-143622-c833221e/route-spot-check/gen.pfd_cp_pfet_w2_l0p15_row1.json` | 7942 | `2e1e2e7c275da84c809ee11566e6c1261805f5bced80f1552573ce65f747ff04` |
| `layout/pll/reports/20261209-143622-c833221e/route-spot-check/gen.pfd_cp_pfet_w2_l0p15_row2.json` | 7942 | `dbcf7df8fb520b7a077ecb3cae6390697dee107381434e3e16808d9af51df495` |
| `layout/pll/reports/20261209-143622-c833221e/route-spot-check/gen.pfd_cp_pfet_w2_l0p3.json` | 7334 | `04726a378f7ec14bf20d62625b0032e1c267420ff1720a0137e1e0fe54a8e2a6` |
| `layout/pll/reports/20261209-143622-c833221e/route-spot-check/gen.pfd_cp_pfet_w2_l1.json` | 4191 | `883df07894706fc9a568b03d13c42b66fc778a9721fce86804dcb9b9ee0bbf2f` |
| `layout/pll/reports/20261209-143622-c833221e/route-spot-check/gen.pfd_cp_pfet_w4_l1.json` | 3350 | `14d6dcf2b98dd0bc37746a9493fe130fb6fd2742cfd62c4c362ba0a67e4de03c` |
| `layout/pll/reports/20261209-143622-c833221e/route-spot-check/gen.pfd_cp_resxhigh_w1_l300.json` | 2255 | `25234b1fe2b9c1aa8d5bb8c823c078cfe551b826c38e1e4bd6a2a8690d33030b` |
| `layout/pll/reports/20261209-143622-c833221e/route-spot-check/gen.vco_ring5_nfet_w2_l0p15.json` | 7671 | `f39bb762b7255bbac0ca014fa512298a8eb70ca967ce1852e9cd7454869b680c` |
| `layout/pll/reports/20261209-143622-c833221e/route-spot-check/gen.vco_ring5_nfet_w2_l0p5.json` | 7261 | `61d3acc75d8b0660f5ad1f0dd4c66ea636e57cda614534ba4715476374f37177` |
| `layout/pll/reports/20261209-143622-c833221e/route-spot-check/gen.vco_ring5_nfet_w8_l0p15.json` | 3745 | `2b47d053f696b44900f58fff2b01ad2893d8109b21bf1f2aaddb44a27a8b960c` |
| `layout/pll/reports/20261209-143622-c833221e/route-spot-check/gen.vco_ring5_pfet_w16_l0p15.json` | 3758 | `c153912a06a208b3129431f6d85d479a8fcebdb58f34013d0837f471f8883512` |
| `layout/pll/reports/20261209-143622-c833221e/route-spot-check/gen.vco_ring5_pfet_w4_l0p15.json` | 7687 | `605af2116b30ad1b7eb025f6d2dad018d6ae80a3a83f257e74820b3dddc86cd8` |
| `layout/pll/reports/20261209-143622-c833221e/route-spot-check/gen.vco_ring5_pfet_w4_l0p5.json` | 7289 | `a8bf71217a459ff8f468a75d2bf3f00deabda054dd8a88d3ddfda014e1036c6b` |
| `layout/pll/reports/20261209-143622-c833221e/route-spot-check/lvs.json` | 1071904 | `3579780468f059da344e658465fdd997d1c3547a989b9cb21597968d7fc06a16` |
| `layout/pll/reports/20261209-143622-c833221e/route-spot-check/lvs.libcell.sky130_fd_sc_hd__and2_2.json` | 10951 | `14b36666508ddd4cdfe5b95c985bec2fe15bb0056e46dd35dbba8805f3e028c6` |
| `layout/pll/reports/20261209-143622-c833221e/route-spot-check/lvs.libcell.sky130_fd_sc_hd__and2_2.request.json` | 591 | `60e378735eac5da2f5c99ec2f7369cb37872d2317a94e388f8fd75790dc66242` |
| `layout/pll/reports/20261209-143622-c833221e/route-spot-check/lvs.libcell.sky130_fd_sc_hd__and3_2.json` | 11426 | `863d84fa19990eb65a42cb38dac92235cd7a405112b7183d408a0b0df0201540` |
| `layout/pll/reports/20261209-143622-c833221e/route-spot-check/lvs.libcell.sky130_fd_sc_hd__and3_2.request.json` | 591 | `b0bc1ec01fdfef832fd8c6853624540cf6e43f6fb6c460f57ec4ea0b6c994e91` |
| `layout/pll/reports/20261209-143622-c833221e/route-spot-check/lvs.libcell.sky130_fd_sc_hd__and4_2.json` | 11917 | `dfe7abb8b0be33ae9a66bd071f84b1b7a7d8c2ce836f6ca956d68ce6cd8ad2ab` |
| `layout/pll/reports/20261209-143622-c833221e/route-spot-check/lvs.libcell.sky130_fd_sc_hd__and4_2.request.json` | 591 | `d70354a58178f64dab7d91b09066b7fc592344e03580df3364f013195d78a79b` |
| `layout/pll/reports/20261209-143622-c833221e/route-spot-check/lvs.libcell.sky130_fd_sc_hd__dfrtp_2.json` | 14401 | `211fdc35bc98faa7cf2ec5b7f3a46f6dd7201dae9750e1d800090cec9fe4a666` |
| `layout/pll/reports/20261209-143622-c833221e/route-spot-check/lvs.libcell.sky130_fd_sc_hd__dfrtp_2.request.json` | 593 | `2602b71d00373d91e1c1567f8406f37d6d9652aed960df4e4fe8f7691478caa4` |
| `layout/pll/reports/20261209-143622-c833221e/route-spot-check/lvs.libcell.sky130_fd_sc_hd__dfxtp_2.json` | 13600 | `7e7959c36f408c392437e417382e59638f64527ac8a00335443c1de465dcd32f` |
| `layout/pll/reports/20261209-143622-c833221e/route-spot-check/lvs.libcell.sky130_fd_sc_hd__dfxtp_2.request.json` | 593 | `96c95369fa344161a40bf919374ece5b779013b236dad6245593e546110ee42e` |
| `layout/pll/reports/20261209-143622-c833221e/route-spot-check/lvs.libcell.sky130_fd_sc_hd__inv_2.json` | 10206 | `50316ad7320a6dab414e21679407abdb0b91108542e39611d3ec7e85e3bc80b3` |
| `layout/pll/reports/20261209-143622-c833221e/route-spot-check/lvs.libcell.sky130_fd_sc_hd__inv_2.request.json` | 589 | `d7667386abef09f2c6eddf3d419c130d5e4ed97f87c58d35fba1f8a45412f4c1` |
| `layout/pll/reports/20261209-143622-c833221e/route-spot-check/lvs.libcell.sky130_fd_sc_hd__mux2_2.json` | 12231 | `3f01853c0736caed638d77bf77fd3dd30bc80aa9d962779e4c95a0afcf3fc64c` |
| `layout/pll/reports/20261209-143622-c833221e/route-spot-check/lvs.libcell.sky130_fd_sc_hd__mux2_2.request.json` | 591 | `abcbd4b39ef5e8883e80d35f3331a901160468cfc67b08b9312c84f389d57e55` |
| `layout/pll/reports/20261209-143622-c833221e/route-spot-check/lvs.libcell.sky130_fd_sc_hd__nor2_2.json` | 10676 | `ae4299b21030a5edc5a8e95e6d5534a477863fbb73f5c0f5574e0c3467d52c52` |
| `layout/pll/reports/20261209-143622-c833221e/route-spot-check/lvs.libcell.sky130_fd_sc_hd__nor2_2.request.json` | 591 | `c869d716f14f09957bf5ab862927bda6c095757b052f2bcd92c7c28d0098db84` |
| `layout/pll/reports/20261209-143622-c833221e/route-spot-check/lvs.libcell.sky130_fd_sc_hd__nor3_2.json` | 11152 | `f4cb6142e8f69484881d68ce0e02d282e71822c7fa4dfc7063c661addb15ef13` |
| `layout/pll/reports/20261209-143622-c833221e/route-spot-check/lvs.libcell.sky130_fd_sc_hd__nor3_2.request.json` | 591 | `2c29c38ecebb054d70ceba90a890439e9d51e942dfd1ae80e4db407185403984` |
| `layout/pll/reports/20261209-143622-c833221e/route-spot-check/lvs.libcell.sky130_fd_sc_hd__nor4_2.json` | 11642 | `725e1a2b5b13660e32f47e5c65dba6c3bd8ac96555f7abf6b634581495125df6` |
| `layout/pll/reports/20261209-143622-c833221e/route-spot-check/lvs.libcell.sky130_fd_sc_hd__nor4_2.request.json` | 591 | `b5bd252cf55caf37d8da5844b5506fadff7552854015535975ac5e92a1d5faed` |
| `layout/pll/reports/20261209-143622-c833221e/route-spot-check/lvs.libcell.sky130_fd_sc_hd__xnor2_2.json` | 11551 | `1556ffdb810811eabe27c8f8714dcff8f44b1ba317c89697737478d8b2e17abb` |
| `layout/pll/reports/20261209-143622-c833221e/route-spot-check/lvs.libcell.sky130_fd_sc_hd__xnor2_2.request.json` | 593 | `134f11631f3e749864540071b773342b0420203eca25d968d2d54c9d14d5aeba` |
| `layout/pll/reports/20261209-143622-c833221e/route-spot-check/lvs.libcell.sky130_fd_sc_hd__xor2_2.json` | 11542 | `3e307a529c6e77153acfacdda555e01d5cdc230b2fbaadeaab2932c69aa902b0` |
| `layout/pll/reports/20261209-143622-c833221e/route-spot-check/lvs.libcell.sky130_fd_sc_hd__xor2_2.request.json` | 591 | `7a3331176caee053917964033b249b29d755d354524d66f7abbe59a75dda69c3` |
| `layout/pll/reports/20261209-143622-c833221e/route-spot-check/lvs.request.json` | 506 | `7cc4b3c97a61aa86ae2f79ef0c7aebe790a130729ddd9db782b9f41914e098a9` |
| `layout/pll/reports/20261209-143622-c833221e/route-spot-check/pll_top.spice` | 105149 | `302295b559387f2302d9cea68f34305db06cfe5fcc1e045c05fb58fbd34fb2ac` |
| `layout/pll/reports/20261209-143622-c833221e/route-spot-check/reference.device_map.json` | 138 | `6fee2a4fa81b13cf35c645967a72a9912e04fd51293eae36295cb7000ec51ee3` |
| `layout/pll/reports/20261209-143622-c833221e/route-spot-check/reference.spice` | 31213 | `67755e725d399066c1a6f956e45d05c8f351cfeab5c082c385f6aa178a57adda` |
| `layout/pll/reports/20261209-143622-c833221e/vco_ring5_nfet_w2_l0p15.gds` | 4982 | `b6e3481249f6ae1106cebb44ff5fe90ca60e0c01ae0c6e2b300d35161314d01f` |
| `layout/pll/reports/20261209-143622-c833221e/vco_ring5_nfet_w2_l0p5.gds` | 4976 | `04107e3e2f992d22b79498c634a86d16dd118956afc127a0c836e93bdf4d7875` |
| `layout/pll/reports/20261209-143622-c833221e/vco_ring5_nfet_w8_l0p15.gds` | 1078 | `e398c9c32b0af6d5a3a5a7c5d8215550a24eb5befdaeb38d642949ca4e55327d` |
| `layout/pll/reports/20261209-143622-c833221e/vco_ring5_pfet_w16_l0p15.gds` | 1142 | `779dd355eedb7c03183423cdb55b537b95815bf57f69a25b62bb83500eb83d37` |
| `layout/pll/reports/20261209-143622-c833221e/vco_ring5_pfet_w4_l0p15.gds` | 5046 | `0fa058d78e0cb2e1431eb677fbf3f705b0b6f5f13eef16ad53e0a94e29d79fea` |
| `layout/pll/reports/20261209-143622-c833221e/vco_ring5_pfet_w4_l0p5.gds` | 5040 | `c52898509f8decaafafd1fe0769245d206626b0334c71788c3962d59919e2979` |
