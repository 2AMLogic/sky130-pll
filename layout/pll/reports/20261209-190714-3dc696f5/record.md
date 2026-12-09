# PLL layout record: 20261209-190714-3dc696f5

Device-level layout of the closed-loop PLL schematic (`design/top/netlist/top.spice`), drawn by `layout/bin/run-pll-layout-flow.sh` (issue #16). Read this file first; everything else in this directory is the raw `klt` evidence it summarises.

- **Spec row(s)**: none -- none. This flow draws a device-level, *unrouted* floorplan of design/top/netlist/top.spice and checks it against the schematic's own device set (issue #16) -- every record it mints says so itself under 'What this layout is not': no simulation is run from the layout, so it makes no claim against any spec/target-spec.md row. Area (row 18) is deliberately NOT cited: the placed sizes this record reports are an unrouted floorplan's extent, not a block area, and reporting them against a row whose target is 'a budget, not a result' would read as evidence toward an area number this flow cannot yet support. Revisit this declaration when routing closes (issue #18) and an area result becomes meaningful.
- **Supersedes**: `20261209-143622-c833221e` (the newest record when this one was minted; it is kept unedited)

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

- Record ID: `20261209-190714-3dc696f5`
- Schematic netlist: `design/top/netlist/top.spice`
- `klt` version: `klt 0.10.1.dev1495+g804ada3e7237` (see `layout/requirements.txt`)
- KLayout engine version: `0.30.14`
- PDK: `sky130A`, `open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`
- PDK pin cross-check: compare `version` above against `sim/pdk.json`'s `open_pdks_commit` -- this flow does not itself enforce the pin (unlike `sim/harness/pdk.py`), so a mismatch here is a manual reproducibility note, not a hard failure.
- Repo state: `3dc696f565febaf33c78a34543d3edc1223140ec` on `feature/issue-18` (dirty)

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

The raw bytes of this run are in the fleet artifact store, not in git (DR-012). Manifest: `manifests/artifacts/layout-pll-20261209-190714-3dc696f5.manifest.json` (178 objects, 6498517 B). Paths cited above are the manifest `name`s. Pinned harness boilerplate (`.spiceinit`, the exact `lvs.request.json` bytes in `PINNED_BOILERPLATE`) is omitted by rule (DR-014, DR-015). Check them against the store, or fetch one hash-verified, with:

```
klt artifact verify manifests/artifacts/layout-pll-20261209-190714-3dc696f5.manifest.json
klt artifact get manifests/artifacts/layout-pll-20261209-190714-3dc696f5.manifest.json#<name> -o <out>
```

| name | size (B) | sha256 |
|---|---:|---|
| `layout/pll/reports/20261209-190714-3dc696f5/build.json` | 3163 | `2ea2abdfd789684d5ddca3ca2b6b6edd796a2acf98584cade26898c2a6f23d55` |
| `layout/pll/reports/20261209-190714-3dc696f5/cells.divider_intN.json` | 17764 | `622977c82c11aa4fecd336ccc8bad5474157f4bb423edd14a23409c036a2cea9` |
| `layout/pll/reports/20261209-190714-3dc696f5/cells.top.json` | 46091 | `9c6e3bee84152ee266b5cd4fff651c25cb112e2e460996565c11048b219c6aca` |
| `layout/pll/reports/20261209-190714-3dc696f5/clk_buf_nfet_w12_l0p15.gds` | 1072 | `219c4c9e3f3e17bbd70702f63f2d0a4b3b41c67986673f1fb983a22fe94caeea` |
| `layout/pll/reports/20261209-190714-3dc696f5/clk_buf_nfet_w1_l0p15.gds` | 1072 | `a3cbb0313b377235a0d637a6493f286c1f0f462beb5d79c7893bbd2183be3675` |
| `layout/pll/reports/20261209-190714-3dc696f5/clk_buf_pfet_w24_l0p15.gds` | 1136 | `eb92416392628d78bacbd23273c1b0b918a0e057269413c046c4317b52326e92` |
| `layout/pll/reports/20261209-190714-3dc696f5/clk_buf_pfet_w2_l0p15.gds` | 1136 | `1be9fee71d4cd7da023a6d9aee617de3f00d7f3339c96a3c6463f40a31b98b48` |
| `layout/pll/reports/20261209-190714-3dc696f5/compose.clk_buf.request.json` | 14016 | `dbe7c4b8ef31c476b3596a3a844ce07aca962a794825aae89ef490efb8b5750b` |
| `layout/pll/reports/20261209-190714-3dc696f5/compose.clk_buf.response.json` | 4064 | `dbf7b8c5a4de298be24fb50fe1ef11f8591d33079b4f6be8d366708138ef8980` |
| `layout/pll/reports/20261209-190714-3dc696f5/compose.divider_intN.request.json` | 22307 | `8210647372760024d43bd659506a2d81bb586b40302125e1c30522d0efe4fc0c` |
| `layout/pll/reports/20261209-190714-3dc696f5/compose.divider_intN.response.json` | 29545 | `f7c78d70701bf440b4bda0a24e6d46b4d53355795126575aae95408bf7598039` |
| `layout/pll/reports/20261209-190714-3dc696f5/compose.loop_filter.request.json` | 10767 | `020b404348347b10e22eefcf2877f2208b07f1f73b2f1274004319008d86a8e0` |
| `layout/pll/reports/20261209-190714-3dc696f5/compose.loop_filter.response.json` | 4600 | `7bc8481a88965ccd4f50164f125c168a598983cb888712067623e640989378f3` |
| `layout/pll/reports/20261209-190714-3dc696f5/compose.pfd_cp.request.json` | 97651 | `206f0af7b5693929d86b376d1ec7f5d1b8c2633f59da2839134702a7729590d4` |
| `layout/pll/reports/20261209-190714-3dc696f5/compose.pfd_cp.response.json` | 13049 | `f7eb9856499680525500c3130830d7a02260f6673a80286004781e665b7045c8` |
| `layout/pll/reports/20261209-190714-3dc696f5/compose.top.request.json` | 2443 | `44557556998e4f12fcfbfb0f810d8d03f99007e3e30cff30507ffd790c098459` |
| `layout/pll/reports/20261209-190714-3dc696f5/compose.top.response.json` | 4205 | `634b30af58d9b2ed6c163312546e881fda781ca0b589382535188ccceae6740c` |
| `layout/pll/reports/20261209-190714-3dc696f5/compose.vco_ring5.request.json` | 40094 | `ac01941ba6515be7ccdbe2b97d2d30720bbc8cb7e3c48a9f1da8ec40b8a6d64f` |
| `layout/pll/reports/20261209-190714-3dc696f5/compose.vco_ring5.response.json` | 5581 | `87e76b96d2d0eb9a5f9bd7c2141fbe2df0f9850a2ecce16dccdcb4b464edcbfd` |
| `layout/pll/reports/20261209-190714-3dc696f5/draw.loop_filter_XC1.json` | 1056 | `6b5d91607410aac0b536084c503c1955335506bcfa9f9c2173dd205e02ee51cb` |
| `layout/pll/reports/20261209-190714-3dc696f5/draw.loop_filter_XC1.params.json` | 309 | `1c4f2d3c0c92fee86eaab21bf234a5251a8102d92b88e718e24cdc7033908a90` |
| `layout/pll/reports/20261209-190714-3dc696f5/draw.loop_filter_XC2.json` | 1024 | `a0eaf377848683572f2bd9da902a1e2191fcd71f0f1e00d91f52183acff6fd2b` |
| `layout/pll/reports/20261209-190714-3dc696f5/draw.loop_filter_XC2.params.json` | 305 | `f9914a5f3e0ed6e2ea20e33d1ae7017f77f991e32013384a3d758763740f5f78` |
| `layout/pll/reports/20261209-190714-3dc696f5/draw.loop_filter_XC3.json` | 1024 | `6fc64cbe93948172ad2f1a76b80b73f75b195a8215bbc1556180bed490cafe8d` |
| `layout/pll/reports/20261209-190714-3dc696f5/draw.loop_filter_XC3.params.json` | 305 | `b5644856b66a0ffd18b82842020ebd552f5cfdbc822b4de4c5825498d31c81a7` |
| `layout/pll/reports/20261209-190714-3dc696f5/drc.json` | 23252 | `0d37cac31cf662e6eac24e01e6bd938d82164b3e779d664d0b4c59db7235c9fe` |
| `layout/pll/reports/20261209-190714-3dc696f5/extract.json` | 666702 | `89e0675535fe1d9abfd8fbcc8e49030c367ce8114d6f79d873c7ad28f82106b0` |
| `layout/pll/reports/20261209-190714-3dc696f5/extract.pll_clk_buf.json` | 12331 | `69cd479311cc1b057e16e5ac0ba6551859046af8bcc83a8087f2ac43b91eb5f0` |
| `layout/pll/reports/20261209-190714-3dc696f5/extract.pll_divider_intN.json` | 436164 | `33336e9f811bdd1851321c982487b83cf7fc5b0fba8edf98c893632bee8e0f6a` |
| `layout/pll/reports/20261209-190714-3dc696f5/extract.pll_loop_filter.json` | 10744 | `a925d9898a8c1119e58b921d821095ea5a23e2466a64fb22c2454ed2a72a0219` |
| `layout/pll/reports/20261209-190714-3dc696f5/extract.pll_pfd_cp.json` | 100009 | `adf11d6f9d19d0b91050f10a419396cb5b8ea78fd2d4427acca71e06441cdcf8` |
| `layout/pll/reports/20261209-190714-3dc696f5/extract.pll_vco_ring5.json` | 46305 | `4cd47ba2272f2ea119517234cded726e242350d80cf0f21d5a2969cbe223301d` |
| `layout/pll/reports/20261209-190714-3dc696f5/gen.clk_buf_nfet_w12_l0p15.json` | 2695 | `184d459a7c6f05948396ec3e18aa11ba0e726a0218d51406146da54f17c222e3` |
| `layout/pll/reports/20261209-190714-3dc696f5/gen.clk_buf_nfet_w1_l0p15.json` | 2690 | `11fa682a9a97dcac905490f89693f78d3acf3233a779b78951742ba9a8f85712` |
| `layout/pll/reports/20261209-190714-3dc696f5/gen.clk_buf_pfet_w24_l0p15.json` | 2695 | `c955c73dea2d5c4bfc1236d9501c39fc081dc75ee728de004aec0f43ca0545fd` |
| `layout/pll/reports/20261209-190714-3dc696f5/gen.clk_buf_pfet_w2_l0p15.json` | 2674 | `2986656712f54cb561a651d6950f594c82af75167ab58edd9c59e9f0fa9cf9ec` |
| `layout/pll/reports/20261209-190714-3dc696f5/gen.loop_filter_resxhigh_w1_l2p53.json` | 2277 | `d8ed653d656d4c0257cb78f3f4f880b0e588017396a095d2b2f2ba74f62fe4f2` |
| `layout/pll/reports/20261209-190714-3dc696f5/gen.loop_filter_resxhigh_w1_l5.json` | 2257 | `4bd6ecc2a9f70f8d3c99d76300a6ec7d9a2f00790fbd87a965a6e37bc5ebc501` |
| `layout/pll/reports/20261209-190714-3dc696f5/gen.pfd_cp_nfet_w10_l0p15.json` | 2693 | `72f2a944f243528fad73e462e9720db5f1d4b61d1b425e232e23b75967e4b331` |
| `layout/pll/reports/20261209-190714-3dc696f5/gen.pfd_cp_nfet_w10_l1.json` | 2296 | `1c905f9644445b6a36cdfa8377b6f779ba81a234d4ac16aaca7d734c623ccce7` |
| `layout/pll/reports/20261209-190714-3dc696f5/gen.pfd_cp_nfet_w1_l0p15_row0.json` | 6560 | `509b2ca643f9333d5f25fc4f086cba275ac29b7049daad9629fc9e030e230257` |
| `layout/pll/reports/20261209-190714-3dc696f5/gen.pfd_cp_nfet_w1_l0p15_row1.json` | 6560 | `a41f494ef8fda4c8a62c810639148039312a608682c33b22471ebe4549c49728` |
| `layout/pll/reports/20261209-190714-3dc696f5/gen.pfd_cp_nfet_w1_l0p15_row2.json` | 6560 | `a53577394d504790872578953a3e7de2fab974d6a2ab0f0c6026e91d2ed60578` |
| `layout/pll/reports/20261209-190714-3dc696f5/gen.pfd_cp_nfet_w1_l0p3.json` | 6058 | `98dc47c3e335f16bf8ae472b2b94c6b131174fc40ef61f8f2868fc15989a8d61` |
| `layout/pll/reports/20261209-190714-3dc696f5/gen.pfd_cp_nfet_w1_l1.json` | 3076 | `8e8b1820568df859aacb855c6ac9573a8cd3dff582b33841ce8a9bad5c1f3e6f` |
| `layout/pll/reports/20261209-190714-3dc696f5/gen.pfd_cp_nfet_w2_l1.json` | 3048 | `6eb5df430d960146b97268cd9e2e3b9b1797a6ebe5baaf5a32baae84cbe42897` |
| `layout/pll/reports/20261209-190714-3dc696f5/gen.pfd_cp_pfet_w20_l0p15.json` | 2693 | `fafa187cb83391a37fdc7804808464a62d39d7df680a9b64969fa3d384fd2616` |
| `layout/pll/reports/20261209-190714-3dc696f5/gen.pfd_cp_pfet_w20_l1.json` | 2296 | `8147ecd580dc9c38dc95045a89e52dc13e23be2a30a6463168cdbfa0f82c42e0` |
| `layout/pll/reports/20261209-190714-3dc696f5/gen.pfd_cp_pfet_w2_l0p15_row0.json` | 6462 | `bf0687f2026184263682be2b3d65ebe192270b050d03f8863900bd4156a50398` |
| `layout/pll/reports/20261209-190714-3dc696f5/gen.pfd_cp_pfet_w2_l0p15_row1.json` | 6462 | `12ef1067a6a720f4c675d80eceaadc1b2f3568adb741546272402b6c97bc3a72` |
| `layout/pll/reports/20261209-190714-3dc696f5/gen.pfd_cp_pfet_w2_l0p15_row2.json` | 6462 | `64bf425d439e1708b8515ab1ec9d8ac498a0c41797272e66b3df47abcc0eeb5a` |
| `layout/pll/reports/20261209-190714-3dc696f5/gen.pfd_cp_pfet_w2_l0p3.json` | 6014 | `7fb6e87eb004d3b4dece19d06644366a21e80e07c36a8c401af5ebb59a23b944` |
| `layout/pll/reports/20261209-190714-3dc696f5/gen.pfd_cp_pfet_w2_l1.json` | 3046 | `3d8269c22e08b4c149fa806f9159c93e6673ad164ccd4c778d1640533f8c045a` |
| `layout/pll/reports/20261209-190714-3dc696f5/gen.pfd_cp_pfet_w4_l1.json` | 2302 | `f5b4bc1b0be19ff45439c8b4bbf26de8dc7b610e92a575b096fa85845768a8c2` |
| `layout/pll/reports/20261209-190714-3dc696f5/gen.pfd_cp_resxhigh_w1_l300.json` | 2255 | `af3ef7a6e5b5b2734827e2d3bb71732e3c39cff9f4b02dc718c434e182b623f5` |
| `layout/pll/reports/20261209-190714-3dc696f5/gen.vco_ring5_nfet_w2_l0p15.json` | 6474 | `f8f38636c716ab687bac4caba75704410bdf700da32167d0763298943f55b06a` |
| `layout/pll/reports/20261209-190714-3dc696f5/gen.vco_ring5_nfet_w2_l0p5.json` | 6022 | `1f5f3d286d97a8d0dbd08cfd37cf69ba0fc7608942d3792844b8fdf913e94b1f` |
| `layout/pll/reports/20261209-190714-3dc696f5/gen.vco_ring5_nfet_w8_l0p15.json` | 2693 | `db2a246590ae47da201ee7c582f3b35a3a3d43c7602d33c58e66ce0d502165c2` |
| `layout/pll/reports/20261209-190714-3dc696f5/gen.vco_ring5_pfet_w16_l0p15.json` | 2697 | `f18f966dada07dfd6009788bfb4d060f760907427d274de5e1d394d5c342c6fd` |
| `layout/pll/reports/20261209-190714-3dc696f5/gen.vco_ring5_pfet_w4_l0p15.json` | 6612 | `9d24be293931e82f73c725cb7691a81cb3df399c1ff63df0671685861f757b69` |
| `layout/pll/reports/20261209-190714-3dc696f5/gen.vco_ring5_pfet_w4_l0p5.json` | 6160 | `9c09149ccc23667483626c6a032eed3c797efd450bab8d0fe27d3eeb61416f2c` |
| `layout/pll/reports/20261209-190714-3dc696f5/loop_filter_XC1.gds` | 246 | `731c8bb91fde6a337fcc4be9ed3e7d67fb892b4c099f652895631924f8ac056f` |
| `layout/pll/reports/20261209-190714-3dc696f5/loop_filter_XC2.gds` | 246 | `2f1064f7dc8d091776b7ef428fd3109d3f58a691c6c44072b099fff6d37fa06e` |
| `layout/pll/reports/20261209-190714-3dc696f5/loop_filter_XC3.gds` | 246 | `d7a22ac46f7033965e16f567bd0e8f615c7c04e1d9b54ec3a2c6fca1ce43c5d1` |
| `layout/pll/reports/20261209-190714-3dc696f5/loop_filter_resxhigh_w1_l2p53.gds` | 968 | `95a4eb1cd67ffb5d54c141e39173c297b3757f23bd9184726adc94819139080d` |
| `layout/pll/reports/20261209-190714-3dc696f5/loop_filter_resxhigh_w1_l5.gds` | 956 | `931ae889a0c4264da4ec98f736da9838e9e5c90b14c2201c7ca9d6c80fa815a2` |
| `layout/pll/reports/20261209-190714-3dc696f5/pfd_cp_nfet_w10_l0p15.gds` | 1072 | `6a9f8434fcbf7fa94b5dc422ebfaa9815878d79cbcaceae5a849dbcee4223444` |
| `layout/pll/reports/20261209-190714-3dc696f5/pfd_cp_nfet_w10_l1.gds` | 1060 | `2565c88f37f226cbcba637215b31c672c5b15744da3969155933212d30a60135` |
| `layout/pll/reports/20261209-190714-3dc696f5/pfd_cp_nfet_w1_l0p15_row0.gds` | 4924 | `422b1008bb7fc82b6686f4396aebe3986b164ed7fb5fb61a1d52b8eaaba51659` |
| `layout/pll/reports/20261209-190714-3dc696f5/pfd_cp_nfet_w1_l0p15_row1.gds` | 4924 | `7bcb09f41b4bc099d03bad5e3bb5c9205963d89cbb73f5d04b7cb41362182109` |
| `layout/pll/reports/20261209-190714-3dc696f5/pfd_cp_nfet_w1_l0p15_row2.gds` | 4924 | `a0332251a913a1a770c3ec9a7722590cc4f5c85cbd923bf455a98e11f8e55c73` |
| `layout/pll/reports/20261209-190714-3dc696f5/pfd_cp_nfet_w1_l0p3.gds` | 4970 | `1d77458f72dd4460faeffd64e6b82314ab67de0635a8bff7543b71c0ef04a01e` |
| `layout/pll/reports/20261209-190714-3dc696f5/pfd_cp_nfet_w1_l1.gds` | 1828 | `eb0e51dd78d8ca0bd8bbf4daf291035544faba09221683e8fa5d23a4cb195e89` |
| `layout/pll/reports/20261209-190714-3dc696f5/pfd_cp_nfet_w2_l1.gds` | 1828 | `38f68239d1202d7ae0bb4f870b020ccecee92fc4580948360f1954d76479b6fc` |
| `layout/pll/reports/20261209-190714-3dc696f5/pfd_cp_pfet_w20_l0p15.gds` | 1136 | `fa5e192ce95607d9b5dc21806e79b822d2bbf84d6b5aa5b1da1f9f2d98926c27` |
| `layout/pll/reports/20261209-190714-3dc696f5/pfd_cp_pfet_w20_l1.gds` | 1124 | `d501ca65efa411c0d103cfa96d795af4caf94ce10395dd77439f57fc18b9588d` |
| `layout/pll/reports/20261209-190714-3dc696f5/pfd_cp_pfet_w2_l0p15_row0.gds` | 4988 | `824ce43ea42eafec68a0627cd21efe3739bf131b126faf30272c1fe24160d880` |
| `layout/pll/reports/20261209-190714-3dc696f5/pfd_cp_pfet_w2_l0p15_row1.gds` | 4988 | `901f10d40ba6454494aa597e6178aa06589c359b6e24101884b83864b4ee1b85` |
| `layout/pll/reports/20261209-190714-3dc696f5/pfd_cp_pfet_w2_l0p15_row2.gds` | 4988 | `86d3514d1ee00a4b5dc51c2f7e7cf6743f5b8059530355947681bd907857a399` |
| `layout/pll/reports/20261209-190714-3dc696f5/pfd_cp_pfet_w2_l0p3.gds` | 5034 | `393114482070d274ad12ed7165c31867f6e3678a56bc29de21427b275429fbb9` |
| `layout/pll/reports/20261209-190714-3dc696f5/pfd_cp_pfet_w2_l1.gds` | 1892 | `c93181c6608571abaac9f2a5676a457f354e9bb5d1d3597e3eae11394efc0a67` |
| `layout/pll/reports/20261209-190714-3dc696f5/pfd_cp_pfet_w4_l1.gds` | 1124 | `5cdaccd4742ba3c4bdd7430456ff098d3bec3158dd641b55627585a6c3716959` |
| `layout/pll/reports/20261209-190714-3dc696f5/pfd_cp_resxhigh_w1_l300.gds` | 950 | `b09db95e3ec15ddf5832ccff56514e70924b9526bd3bee40c7247c150f0e490b` |
| `layout/pll/reports/20261209-190714-3dc696f5/plan.json` | 64954 | `cc824189b6405f275e27332589c49a43ccb7309d528a9918669df989aa4d7fde` |
| `layout/pll/reports/20261209-190714-3dc696f5/pll_clk_buf.extract.spice` | 597 | `70c4163365277f0aed2baf66f78fa9c46a6b744ca56affe5b1f3c051070dc60a` |
| `layout/pll/reports/20261209-190714-3dc696f5/pll_clk_buf.gds` | 4634 | `6aece65b54dd2cc9ea59d5988cae69e354065b01174e1001b78edba0450d3104` |
| `layout/pll/reports/20261209-190714-3dc696f5/pll_divider_intN.extract.spice` | 90218 | `613c7e7a3be1628bc7d0577ad7fb1f499a55f4c0d2c50dfc681834d812488cfa` |
| `layout/pll/reports/20261209-190714-3dc696f5/pll_divider_intN.gds` | 358788 | `8ea52579e59987fb50a43db40949cc924de67f39c34173794324abbd705774c0` |
| `layout/pll/reports/20261209-190714-3dc696f5/pll_loop_filter.extract.spice` | 606 | `16fa5164e7e5d653f75ee2927d2efedb8a184a87f197776285bb43cbe4e4298d` |
| `layout/pll/reports/20261209-190714-3dc696f5/pll_loop_filter.gds` | 2886 | `1833a51401427391eaa0a155aa9e112fafe7d809012cc59b910849f40180868a` |
| `layout/pll/reports/20261209-190714-3dc696f5/pll_pfd_cp.extract.spice` | 7537 | `ce6dbe1cab557300ac8d85042d3971ed5b84c46fafc717458c47c4500e770c13` |
| `layout/pll/reports/20261209-190714-3dc696f5/pll_pfd_cp.gds` | 52276 | `fb7631d79808c869ae20a185c35fc42830e4a9b455003ab2a960fc2115426460` |
| `layout/pll/reports/20261209-190714-3dc696f5/pll_top.gds` | 441256 | `a8534378565da71bfde05f138e6582d1a9a2d5f27bb350e34cfae055c2d39662` |
| `layout/pll/reports/20261209-190714-3dc696f5/pll_top.spice` | 103809 | `5daa4954b9ee31982c8c15209af7663385b0d6452b92a225d7a7b7a82c5e5050` |
| `layout/pll/reports/20261209-190714-3dc696f5/pll_vco_ring5.extract.spice` | 3268 | `ed19cd467cd7e1794cf1a6c99603789e66f4616db26637844259eda04ad23feb` |
| `layout/pll/reports/20261209-190714-3dc696f5/pll_vco_ring5.gds` | 22560 | `967fbc29e519cc494e719c539eb054b090a3883aa1d34e656e129c37b6133ac8` |
| `layout/pll/reports/20261209-190714-3dc696f5/render.json` | 8108 | `73166aca9c11c4d88fde9da8aee967f842a7597ee516a7a246be0d4a03dbc837` |
| `layout/pll/reports/20261209-190714-3dc696f5/renders/overview.png` | 40676 | `bc183c89be7f5d5b34be70cd60a00a50fa12a83277b18f0b7286adade9d50962` |
| `layout/pll/reports/20261209-190714-3dc696f5/report.md` | 112 | `c775f93c723be846c171241e67d8dd7091e3286248cf0b77e101a9d0984fc10a` |
| `layout/pll/reports/20261209-190714-3dc696f5/route-spot-check/build.json` | 41584 | `8edb27f3cd43ec80392a191dac3e481239700f839b8613dbf88f2a65bdfb0ad6` |
| `layout/pll/reports/20261209-190714-3dc696f5/route-spot-check/compose.clk_buf.request.json` | 22931 | `2d12836c85f78e22a03505463894d28cf64992dd3ead0b7da614a24260f923d2` |
| `layout/pll/reports/20261209-190714-3dc696f5/route-spot-check/compose.clk_buf.response.json` | 25204 | `2b3e423726ca57def12db2ea4ca5bc89f3552d5d750a27e83a0aa47485283ab0` |
| `layout/pll/reports/20261209-190714-3dc696f5/route-spot-check/compose.divider_intN.request.json` | 22433 | `19a511f5917115d18cd2283bec9c23c2897ad2f93fd57c48e0e2ada00cc86ef5` |
| `layout/pll/reports/20261209-190714-3dc696f5/route-spot-check/compose.divider_intN.response.json` | 29671 | `3546c26aac4566100f9e1a158984c00e94b16f1eb1005091bd064bc7192dc04e` |
| `layout/pll/reports/20261209-190714-3dc696f5/route-spot-check/compose.loop_filter.request.json` | 12357 | `99cc77ccdde8e9cdb94bc52725426c0cc59ef5cc9b9a60780298528fbb779415` |
| `layout/pll/reports/20261209-190714-3dc696f5/route-spot-check/compose.loop_filter.response.json` | 13555 | `1b3b7d6ee740cdce0213a249efc5491b0cdbd8d8d82ec12ea77cf65b78b95462` |
| `layout/pll/reports/20261209-190714-3dc696f5/route-spot-check/compose.pfd_cp.request.json` | 149297 | `6a0c52411f9ddc43e797488332a3cd39a0076ffa13d252d9a0d7076e28f470da` |
| `layout/pll/reports/20261209-190714-3dc696f5/route-spot-check/compose.pfd_cp.response.json` | 283577 | `8318f6842421662b6a7ad3391c789f02c8bb1ac8f21d2c37f97f7f1277bd36bf` |
| `layout/pll/reports/20261209-190714-3dc696f5/route-spot-check/compose.top.request.json` | 534072 | `dc4c56069982f7815b94399a8a5e924eef27e7eb029c302d2fe1612e64d22027` |
| `layout/pll/reports/20261209-190714-3dc696f5/route-spot-check/compose.top.response.json` | 23659 | `b3261efbfe8f16edd40dfcd159562430acc8da85aaf3b47bf60ead15b9ed279a` |
| `layout/pll/reports/20261209-190714-3dc696f5/route-spot-check/compose.vco_ring5.request.json` | 60391 | `e36f24db53b2d784780654ab9cb6d717bbd60d07c4b48ce77b6a29da00272259` |
| `layout/pll/reports/20261209-190714-3dc696f5/route-spot-check/compose.vco_ring5.response.json` | 104105 | `08eea92ac1eb54e02596dd84f3c36a5012e00c7ba480e224ec3233da08850f44` |
| `layout/pll/reports/20261209-190714-3dc696f5/route-spot-check/drc.json` | 20528 | `6920ce3b66999f7a3031c7cc3cbf0f0b8532fa0e1801e5c11565fe674bcfc5b8` |
| `layout/pll/reports/20261209-190714-3dc696f5/route-spot-check/extract.json` | 626810 | `8bd9dbeedd163a72149d80f80a6c4c1713319e467cc62640ce44aff0bdc45864` |
| `layout/pll/reports/20261209-190714-3dc696f5/route-spot-check/gen.clk_buf_nfet_w12_l0p15.json` | 3747 | `87f1a4019630d4e4fcde716de7aa964f6068961446f12f3281443e5b852184f7` |
| `layout/pll/reports/20261209-190714-3dc696f5/route-spot-check/gen.clk_buf_nfet_w1_l0p15.json` | 3755 | `e8c9e935821d208574d035051f0e9aafd92ea697fd0d61c5949f02776a04321d` |
| `layout/pll/reports/20261209-190714-3dc696f5/route-spot-check/gen.clk_buf_pfet_w24_l0p15.json` | 3758 | `b4a1d6fa19c76df3dfb9607200031569e86c465ac9889b7041cf81cb81745fc0` |
| `layout/pll/reports/20261209-190714-3dc696f5/route-spot-check/gen.clk_buf_pfet_w2_l0p15.json` | 3737 | `b6c1186f126ae6716514c36edd843714778bea98cd66058f71b5926ae0279d32` |
| `layout/pll/reports/20261209-190714-3dc696f5/route-spot-check/gen.loop_filter_resxhigh_w1_l2p53.json` | 2277 | `d8ed653d656d4c0257cb78f3f4f880b0e588017396a095d2b2f2ba74f62fe4f2` |
| `layout/pll/reports/20261209-190714-3dc696f5/route-spot-check/gen.loop_filter_resxhigh_w1_l5.json` | 2257 | `4bd6ecc2a9f70f8d3c99d76300a6ec7d9a2f00790fbd87a965a6e37bc5ebc501` |
| `layout/pll/reports/20261209-190714-3dc696f5/route-spot-check/gen.pfd_cp_nfet_w10_l0p15.json` | 3745 | `e7b8e88009a218d9bcc08fdfe33884600180b091f1c4edf2ff052610072ddb5a` |
| `layout/pll/reports/20261209-190714-3dc696f5/route-spot-check/gen.pfd_cp_nfet_w10_l1.json` | 3348 | `941a6310a2b4051083f4db7d7e6a6b9be5f75eebe645ea01899fac4944197016` |
| `layout/pll/reports/20261209-190714-3dc696f5/route-spot-check/gen.pfd_cp_nfet_w1_l0p15_row0.json` | 8030 | `b64fcd06e60f4dfeff746fde893a1a30658d8f45346316bdb94b49cbd0d34b4c` |
| `layout/pll/reports/20261209-190714-3dc696f5/route-spot-check/gen.pfd_cp_nfet_w1_l0p15_row1.json` | 8030 | `085df1dbcdc626053cca70246d0beb3d347ecf234105e9fe20cd01e87646eb06` |
| `layout/pll/reports/20261209-190714-3dc696f5/route-spot-check/gen.pfd_cp_nfet_w1_l0p15_row2.json` | 8030 | `aa95c915c2e05f57cc64903a4f641e3886383922daf6a93c0aae66f450023e21` |
| `layout/pll/reports/20261209-190714-3dc696f5/route-spot-check/gen.pfd_cp_nfet_w1_l0p3.json` | 7420 | `48a0ce163177ec968e91603ae553b2f661d88a00ae9e8705bb95bfeefc0b3101` |
| `layout/pll/reports/20261209-190714-3dc696f5/route-spot-check/gen.pfd_cp_nfet_w1_l1.json` | 4209 | `799b059417d786cf927defcc427fd89ab24503d489cc3a6e5e35717b55facc47` |
| `layout/pll/reports/20261209-190714-3dc696f5/route-spot-check/gen.pfd_cp_nfet_w2_l1.json` | 4181 | `3de4dc68fa0b1c16e93e5736402fa7c98b4ff186ad17ad703d573290ca1a993e` |
| `layout/pll/reports/20261209-190714-3dc696f5/route-spot-check/gen.pfd_cp_pfet_w20_l0p15.json` | 3756 | `0399c419e11e9c88aae7d75e396a82e97c6ab3f4f29e3e7b6350d7cb4b304c1d` |
| `layout/pll/reports/20261209-190714-3dc696f5/route-spot-check/gen.pfd_cp_pfet_w20_l1.json` | 3359 | `b97f6ec0cf4f06297fcd769e4bde01e64cbb06004b3b1a0c1a46fe4f82fbdd4a` |
| `layout/pll/reports/20261209-190714-3dc696f5/route-spot-check/gen.pfd_cp_pfet_w2_l0p15_row0.json` | 7942 | `0b7dfc5630534a75500480370a8c0ec36afa5a75271794766c59d7a0178b1fec` |
| `layout/pll/reports/20261209-190714-3dc696f5/route-spot-check/gen.pfd_cp_pfet_w2_l0p15_row1.json` | 7942 | `eddd28410eb590822422c76e341f702bb35d16181ace8d0d56f58a421dfb31e8` |
| `layout/pll/reports/20261209-190714-3dc696f5/route-spot-check/gen.pfd_cp_pfet_w2_l0p15_row2.json` | 7942 | `6b56960178e6191ec1e63ac68352f20f4bc5a16de29d4fbffe82faf51001ff3c` |
| `layout/pll/reports/20261209-190714-3dc696f5/route-spot-check/gen.pfd_cp_pfet_w2_l0p3.json` | 7334 | `ae36e96507391f72b05c71a272ea4e7355f6b78a6d6b1d6834a63f5f91d78c13` |
| `layout/pll/reports/20261209-190714-3dc696f5/route-spot-check/gen.pfd_cp_pfet_w2_l1.json` | 4191 | `3f853d414d19f2a9779b45d57b4e9ffdec8b46d3bd37016dcac3d4c22ba0f78c` |
| `layout/pll/reports/20261209-190714-3dc696f5/route-spot-check/gen.pfd_cp_pfet_w4_l1.json` | 3350 | `8c1283bc922d871da9597557c48995b81f72389969980e2d595ff7d4e9faf4ff` |
| `layout/pll/reports/20261209-190714-3dc696f5/route-spot-check/gen.pfd_cp_resxhigh_w1_l300.json` | 2255 | `af3ef7a6e5b5b2734827e2d3bb71732e3c39cff9f4b02dc718c434e182b623f5` |
| `layout/pll/reports/20261209-190714-3dc696f5/route-spot-check/gen.vco_ring5_nfet_w2_l0p15.json` | 7671 | `40c9de4a7b7fb86e06f7ac02decae1e7a67eba8421093a879a2853846b8e4f90` |
| `layout/pll/reports/20261209-190714-3dc696f5/route-spot-check/gen.vco_ring5_nfet_w2_l0p5.json` | 7261 | `11370c61e65efd3ea21cc42ab82b65c390e63c13ee15a5755500ca0ed8fae255` |
| `layout/pll/reports/20261209-190714-3dc696f5/route-spot-check/gen.vco_ring5_nfet_w8_l0p15.json` | 3745 | `6e1dbd353e0a05a837641aeefe25400ea062fcefa61e7532b1eabe8dd751194a` |
| `layout/pll/reports/20261209-190714-3dc696f5/route-spot-check/gen.vco_ring5_pfet_w16_l0p15.json` | 3758 | `51a53eb4083dfd5a52534c009e19e43b1edf49b93dfa49091ee15acff22ef112` |
| `layout/pll/reports/20261209-190714-3dc696f5/route-spot-check/gen.vco_ring5_pfet_w4_l0p15.json` | 7687 | `43251ac69c2b93fcf2b25c082bdbe1f5dcc6e844730568768ad64c189f864fb2` |
| `layout/pll/reports/20261209-190714-3dc696f5/route-spot-check/gen.vco_ring5_pfet_w4_l0p5.json` | 7289 | `bb506384c6c15f7ec55e1a014a90db0226ee7cda3c2801aa8d8a27a8ba2b593c` |
| `layout/pll/reports/20261209-190714-3dc696f5/route-spot-check/lvs.json` | 1071904 | `eca094740a1196426e0df7f2a42d78e8358a19898f603afc9fabcebb3c4e4e08` |
| `layout/pll/reports/20261209-190714-3dc696f5/route-spot-check/lvs.libcell.sky130_fd_sc_hd__and2_2.json` | 10951 | `3cc612f16ca54841bdae753306f0a53d78de97b42e5ecb5b652cf7e6b42f3b26` |
| `layout/pll/reports/20261209-190714-3dc696f5/route-spot-check/lvs.libcell.sky130_fd_sc_hd__and2_2.request.json` | 591 | `60e378735eac5da2f5c99ec2f7369cb37872d2317a94e388f8fd75790dc66242` |
| `layout/pll/reports/20261209-190714-3dc696f5/route-spot-check/lvs.libcell.sky130_fd_sc_hd__and3_2.json` | 11426 | `985874a6501872d047af60440db331613bf8cbba9856d0099fc97842b9720733` |
| `layout/pll/reports/20261209-190714-3dc696f5/route-spot-check/lvs.libcell.sky130_fd_sc_hd__and3_2.request.json` | 591 | `b0bc1ec01fdfef832fd8c6853624540cf6e43f6fb6c460f57ec4ea0b6c994e91` |
| `layout/pll/reports/20261209-190714-3dc696f5/route-spot-check/lvs.libcell.sky130_fd_sc_hd__and4_2.json` | 11917 | `3d26b5499e697c4b3516329507b02424e0a233ecbe4d9fd365bb81a49f91c462` |
| `layout/pll/reports/20261209-190714-3dc696f5/route-spot-check/lvs.libcell.sky130_fd_sc_hd__and4_2.request.json` | 591 | `d70354a58178f64dab7d91b09066b7fc592344e03580df3364f013195d78a79b` |
| `layout/pll/reports/20261209-190714-3dc696f5/route-spot-check/lvs.libcell.sky130_fd_sc_hd__dfrtp_2.json` | 14401 | `cc74ea317ff98fa740d24a37a8f96ac9e6f66a04be3d3d9c08c66fbccb7dde5e` |
| `layout/pll/reports/20261209-190714-3dc696f5/route-spot-check/lvs.libcell.sky130_fd_sc_hd__dfrtp_2.request.json` | 593 | `2602b71d00373d91e1c1567f8406f37d6d9652aed960df4e4fe8f7691478caa4` |
| `layout/pll/reports/20261209-190714-3dc696f5/route-spot-check/lvs.libcell.sky130_fd_sc_hd__dfxtp_2.json` | 13600 | `4a7c807d922017ff72d60a330f0b76cbed23a56d3f1aa16307162f012c457cdd` |
| `layout/pll/reports/20261209-190714-3dc696f5/route-spot-check/lvs.libcell.sky130_fd_sc_hd__dfxtp_2.request.json` | 593 | `96c95369fa344161a40bf919374ece5b779013b236dad6245593e546110ee42e` |
| `layout/pll/reports/20261209-190714-3dc696f5/route-spot-check/lvs.libcell.sky130_fd_sc_hd__inv_2.json` | 10206 | `1df785b4bb28e5e6d6166999ca4978aabe903d8d70beec57239959ff6bd06246` |
| `layout/pll/reports/20261209-190714-3dc696f5/route-spot-check/lvs.libcell.sky130_fd_sc_hd__inv_2.request.json` | 589 | `d7667386abef09f2c6eddf3d419c130d5e4ed97f87c58d35fba1f8a45412f4c1` |
| `layout/pll/reports/20261209-190714-3dc696f5/route-spot-check/lvs.libcell.sky130_fd_sc_hd__mux2_2.json` | 12227 | `dfe6f06dfddf714684488f610a8d94b79a4311b1d8a20ad502b378a48e4fad51` |
| `layout/pll/reports/20261209-190714-3dc696f5/route-spot-check/lvs.libcell.sky130_fd_sc_hd__mux2_2.request.json` | 591 | `abcbd4b39ef5e8883e80d35f3331a901160468cfc67b08b9312c84f389d57e55` |
| `layout/pll/reports/20261209-190714-3dc696f5/route-spot-check/lvs.libcell.sky130_fd_sc_hd__nor2_2.json` | 10676 | `3990287d76c24f66422c079b9839c97ced1f6e7c9aece348f23cdd0f635405c0` |
| `layout/pll/reports/20261209-190714-3dc696f5/route-spot-check/lvs.libcell.sky130_fd_sc_hd__nor2_2.request.json` | 591 | `c869d716f14f09957bf5ab862927bda6c095757b052f2bcd92c7c28d0098db84` |
| `layout/pll/reports/20261209-190714-3dc696f5/route-spot-check/lvs.libcell.sky130_fd_sc_hd__nor3_2.json` | 11152 | `d7a7e50538e0deac14553dec36c97065cd8af0e104a6bd620d5671bcb850b8bf` |
| `layout/pll/reports/20261209-190714-3dc696f5/route-spot-check/lvs.libcell.sky130_fd_sc_hd__nor3_2.request.json` | 591 | `2c29c38ecebb054d70ceba90a890439e9d51e942dfd1ae80e4db407185403984` |
| `layout/pll/reports/20261209-190714-3dc696f5/route-spot-check/lvs.libcell.sky130_fd_sc_hd__nor4_2.json` | 11642 | `353c84fdd7ad600ddc91550042670d0177023d7dbd074f81fdf11fe6e29fcb98` |
| `layout/pll/reports/20261209-190714-3dc696f5/route-spot-check/lvs.libcell.sky130_fd_sc_hd__nor4_2.request.json` | 591 | `b5bd252cf55caf37d8da5844b5506fadff7552854015535975ac5e92a1d5faed` |
| `layout/pll/reports/20261209-190714-3dc696f5/route-spot-check/lvs.libcell.sky130_fd_sc_hd__xnor2_2.json` | 11551 | `2d8b6c750ddafcc5f76ee343f8f29fb8a981118652353a28403c284ba6a3b2a7` |
| `layout/pll/reports/20261209-190714-3dc696f5/route-spot-check/lvs.libcell.sky130_fd_sc_hd__xnor2_2.request.json` | 593 | `134f11631f3e749864540071b773342b0420203eca25d968d2d54c9d14d5aeba` |
| `layout/pll/reports/20261209-190714-3dc696f5/route-spot-check/lvs.libcell.sky130_fd_sc_hd__xor2_2.json` | 11542 | `3ca0b926685d5421bf1cc41f302d2e162c87b7de2f9c11f86f00301df34acc70` |
| `layout/pll/reports/20261209-190714-3dc696f5/route-spot-check/lvs.libcell.sky130_fd_sc_hd__xor2_2.request.json` | 591 | `7a3331176caee053917964033b249b29d755d354524d66f7abbe59a75dda69c3` |
| `layout/pll/reports/20261209-190714-3dc696f5/route-spot-check/lvs.request.json` | 506 | `7cc4b3c97a61aa86ae2f79ef0c7aebe790a130729ddd9db782b9f41914e098a9` |
| `layout/pll/reports/20261209-190714-3dc696f5/route-spot-check/pll_top.spice` | 105149 | `302295b559387f2302d9cea68f34305db06cfe5fcc1e045c05fb58fbd34fb2ac` |
| `layout/pll/reports/20261209-190714-3dc696f5/route-spot-check/reference.device_map.json` | 138 | `6fee2a4fa81b13cf35c645967a72a9912e04fd51293eae36295cb7000ec51ee3` |
| `layout/pll/reports/20261209-190714-3dc696f5/route-spot-check/reference.spice` | 31213 | `67755e725d399066c1a6f956e45d05c8f351cfeab5c082c385f6aa178a57adda` |
| `layout/pll/reports/20261209-190714-3dc696f5/vco_ring5_nfet_w2_l0p15.gds` | 4982 | `b6e3481249f6ae1106cebb44ff5fe90ca60e0c01ae0c6e2b300d35161314d01f` |
| `layout/pll/reports/20261209-190714-3dc696f5/vco_ring5_nfet_w2_l0p5.gds` | 4976 | `04107e3e2f992d22b79498c634a86d16dd118956afc127a0c836e93bdf4d7875` |
| `layout/pll/reports/20261209-190714-3dc696f5/vco_ring5_nfet_w8_l0p15.gds` | 1078 | `e398c9c32b0af6d5a3a5a7c5d8215550a24eb5befdaeb38d642949ca4e55327d` |
| `layout/pll/reports/20261209-190714-3dc696f5/vco_ring5_pfet_w16_l0p15.gds` | 1142 | `779dd355eedb7c03183423cdb55b537b95815bf57f69a25b62bb83500eb83d37` |
| `layout/pll/reports/20261209-190714-3dc696f5/vco_ring5_pfet_w4_l0p15.gds` | 5046 | `0fa058d78e0cb2e1431eb677fbf3f705b0b6f5f13eef16ad53e0a94e29d79fea` |
| `layout/pll/reports/20261209-190714-3dc696f5/vco_ring5_pfet_w4_l0p5.gds` | 5040 | `c52898509f8decaafafd1fe0769245d206626b0334c71788c3962d59919e2979` |
