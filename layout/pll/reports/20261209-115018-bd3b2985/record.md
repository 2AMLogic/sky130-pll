# PLL layout record: 20261209-115018-bd3b2985

Device-level layout of the closed-loop PLL schematic (`design/top/netlist/top.spice`), drawn by `layout/bin/run-pll-layout-flow.sh` (issue #16). Read this file first; everything else in this directory is the raw `klt` evidence it summarises.

- **Spec row(s)**: none -- none. This flow draws a device-level, *unrouted* floorplan of design/top/netlist/top.spice and checks it against the schematic's own device set (issue #16) -- every record it mints says so itself under 'What this layout is not': no simulation is run from the layout, so it makes no claim against any spec/target-spec.md row. Area (row 18) is deliberately NOT cited: the placed sizes this record reports are an unrouted floorplan's extent, not a block area, and reporting them against a row whose target is 'a budget, not a result' would read as evidence toward an area number this flow cannot yet support. Revisit this declaration when routing closes (issue #18) and an area result becomes meaningful.
- **Supersedes**: `20261208-220153-48581b3f` (the newest record when this one was minted; it is kept unedited)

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

That is why the shipped stream is still the unrouted one: a layout that shorts nets the schematic keeps apart is worse than one with no wires, and nothing downstream (#17's DRC closure, #18's LVS closure) can be argued from it. The residual short survives the router's own route-vs-route check (which this `klt` pin does have, and which fires on the legs counted in the table above); it is a coverage gap in that check, reproduced on `klt`'s own default generator output and filed upstream as [klayout-tools#1197](https://github.com/2AMLogic/klayout-tools/issues/1197).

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

The appended definitions carry the library's device sizes as bare micrometres (`w=0.42`) rather than its own SI-scaled spelling (`w=420000u`): the pinned `klt` reads the latter as 420000 um (klayout-tools#9069, fixed upstream 2026-12-06 in a commit no PyPI release contains), and with that spelling none of these cells match.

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

`divider_intN` exposes none of its terminals: every group in that block is a library cell placed with no declared ports, so no terminal has a pin to promote. The pinned `gen-compose` can derive a library cell's ports from its own pin labels (`blocks[].cell.ports_from_labels`, klayout-tools#2927), but on this design that was measured and not adopted: a derived port has no facing side (klayout-tools#9525), its via-drop landing pad breaks li1/met1 spacing inside the cell (klayout-tools#9526), and a parent composition that names a promoted one in `connectivity[]` crashes (klayout-tools#9527). So the internal wiring of that block, and its share of every top-level net, remain undeclared -- an upstream wait at this pin, not an in-repo step; see `layout/pll/README.md`, "The divider's pins".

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

- Record ID: `20261209-115018-bd3b2985`
- Schematic netlist: `design/top/netlist/top.spice`
- `klt` version: `klt 0.10.1.dev1423+g1064e2c5e17c` (see `layout/requirements.txt`)
- KLayout engine version: `0.30.14`
- PDK: `sky130A`, `open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`
- PDK pin cross-check: compare `version` above against `sim/pdk.json`'s `open_pdks_commit` -- this flow does not itself enforce the pin (unlike `sim/harness/pdk.py`), so a mismatch here is a manual reproducibility note, not a hard failure.
- Repo state: `bd3b2985e91fd84b72f3c8c414a907339e76735b` on `feature/issue-18` (dirty)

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

The raw bytes of this run are in the fleet artifact store, not in git (DR-012). Manifest: `manifests/artifacts/layout-pll-20261209-115018-bd3b2985.manifest.json` (178 objects, 6508933 B). Paths cited above are the manifest `name`s. Pinned harness boilerplate (`.spiceinit`, the exact `lvs.request.json` bytes in `PINNED_BOILERPLATE`) is omitted by rule (DR-014, DR-015). Check them against the store, or fetch one hash-verified, with:

```
klt artifact verify manifests/artifacts/layout-pll-20261209-115018-bd3b2985.manifest.json
klt artifact get manifests/artifacts/layout-pll-20261209-115018-bd3b2985.manifest.json#<name> -o <out>
```

| name | size (B) | sha256 |
|---|---:|---|
| `layout/pll/reports/20261209-115018-bd3b2985/build.json` | 3163 | `2ea2abdfd789684d5ddca3ca2b6b6edd796a2acf98584cade26898c2a6f23d55` |
| `layout/pll/reports/20261209-115018-bd3b2985/cells.divider_intN.json` | 17764 | `adb914df10379eb30d0e6fc6dc5d884c66057e8a2a4fa6e6b2e8cf93bebe47ee` |
| `layout/pll/reports/20261209-115018-bd3b2985/cells.top.json` | 46091 | `bae856775247fa2094aa075927e887ed7e781840b2f00e4450c113bc088f143a` |
| `layout/pll/reports/20261209-115018-bd3b2985/clk_buf_nfet_w12_l0p15.gds` | 1072 | `219c4c9e3f3e17bbd70702f63f2d0a4b3b41c67986673f1fb983a22fe94caeea` |
| `layout/pll/reports/20261209-115018-bd3b2985/clk_buf_nfet_w1_l0p15.gds` | 1072 | `a3cbb0313b377235a0d637a6493f286c1f0f462beb5d79c7893bbd2183be3675` |
| `layout/pll/reports/20261209-115018-bd3b2985/clk_buf_pfet_w24_l0p15.gds` | 1136 | `eb92416392628d78bacbd23273c1b0b918a0e057269413c046c4317b52326e92` |
| `layout/pll/reports/20261209-115018-bd3b2985/clk_buf_pfet_w2_l0p15.gds` | 1136 | `1be9fee71d4cd7da023a6d9aee617de3f00d7f3339c96a3c6463f40a31b98b48` |
| `layout/pll/reports/20261209-115018-bd3b2985/compose.clk_buf.request.json` | 14372 | `80700bb6a97091d7a7822cb37096b223ddcc803306a43be012e98ca95261aa28` |
| `layout/pll/reports/20261209-115018-bd3b2985/compose.clk_buf.response.json` | 4135 | `514565cdb9774c6ba9a95c837c2dd2ee4ee08e8510e414f978313ca2eddb748e` |
| `layout/pll/reports/20261209-115018-bd3b2985/compose.divider_intN.request.json` | 22307 | `8210647372760024d43bd659506a2d81bb586b40302125e1c30522d0efe4fc0c` |
| `layout/pll/reports/20261209-115018-bd3b2985/compose.divider_intN.response.json` | 29616 | `0e9ba46f958edfa257d844141f99a420fd1725fcc42f6de41515534b3eb1e8df` |
| `layout/pll/reports/20261209-115018-bd3b2985/compose.loop_filter.request.json` | 10945 | `609513175f0b14c29f2ab8fd450f20b63ad27f00b7cd63a6d0db408aef87a8ce` |
| `layout/pll/reports/20261209-115018-bd3b2985/compose.loop_filter.response.json` | 4671 | `a27f3015c2adb05aee16c24882fc5ce06b0b18c9759fa765d9c93fd0ef3304b2` |
| `layout/pll/reports/20261209-115018-bd3b2985/compose.pfd_cp.request.json` | 99164 | `4b5c96fa4719289ca4649abdcce0f7ec6bfba695bb6a37a4ca099507080ddd87` |
| `layout/pll/reports/20261209-115018-bd3b2985/compose.pfd_cp.response.json` | 13120 | `e1c173b13c950b01bdf8c08674daa2d75eb03a2e761511febab91b839db3558e` |
| `layout/pll/reports/20261209-115018-bd3b2985/compose.top.request.json` | 2443 | `44557556998e4f12fcfbfb0f810d8d03f99007e3e30cff30507ffd790c098459` |
| `layout/pll/reports/20261209-115018-bd3b2985/compose.top.response.json` | 4276 | `d4f6fcd59e541eb72ecd2ddffeda1e7918ecb528d0bff153f90d6182aae1409c` |
| `layout/pll/reports/20261209-115018-bd3b2985/compose.vco_ring5.request.json` | 40628 | `1b67e2107ce491ba7d94e969423b798f1f566a62bd9bdc3ecb05c2e84f185818` |
| `layout/pll/reports/20261209-115018-bd3b2985/compose.vco_ring5.response.json` | 5652 | `9e565b11c11b7f397a89ef347d79e2d6e1ca6fff7defeed91a5786b721998514` |
| `layout/pll/reports/20261209-115018-bd3b2985/draw.loop_filter_XC1.json` | 1056 | `6b5d91607410aac0b536084c503c1955335506bcfa9f9c2173dd205e02ee51cb` |
| `layout/pll/reports/20261209-115018-bd3b2985/draw.loop_filter_XC1.params.json` | 309 | `1c4f2d3c0c92fee86eaab21bf234a5251a8102d92b88e718e24cdc7033908a90` |
| `layout/pll/reports/20261209-115018-bd3b2985/draw.loop_filter_XC2.json` | 1024 | `a0eaf377848683572f2bd9da902a1e2191fcd71f0f1e00d91f52183acff6fd2b` |
| `layout/pll/reports/20261209-115018-bd3b2985/draw.loop_filter_XC2.params.json` | 305 | `f9914a5f3e0ed6e2ea20e33d1ae7017f77f991e32013384a3d758763740f5f78` |
| `layout/pll/reports/20261209-115018-bd3b2985/draw.loop_filter_XC3.json` | 1024 | `6fc64cbe93948172ad2f1a76b80b73f75b195a8215bbc1556180bed490cafe8d` |
| `layout/pll/reports/20261209-115018-bd3b2985/draw.loop_filter_XC3.params.json` | 305 | `b5644856b66a0ffd18b82842020ebd552f5cfdbc822b4de4c5825498d31c81a7` |
| `layout/pll/reports/20261209-115018-bd3b2985/drc.json` | 23252 | `81a27f767e129279493c6d31147962df6e7c55de73aa48138649398b926dd302` |
| `layout/pll/reports/20261209-115018-bd3b2985/extract.json` | 666679 | `d35ad018c815db6b9070cc1f6b931237dba8c877e64e07552c6b91c649def65d` |
| `layout/pll/reports/20261209-115018-bd3b2985/extract.pll_clk_buf.json` | 12306 | `9853ccd34b1541464903fcc0491dfaf83cf6087cb35ef7005274031e6ad935b7` |
| `layout/pll/reports/20261209-115018-bd3b2985/extract.pll_divider_intN.json` | 436141 | `c78c2c6b9a64e8a94f637c7919265e575f3ea8ffbedd9c05420a3bcb33c7ea60` |
| `layout/pll/reports/20261209-115018-bd3b2985/extract.pll_loop_filter.json` | 10721 | `5b58fcf1c65f8ab723f32a0a28efe2082210d26a9e92d80dc8b91443585a4549` |
| `layout/pll/reports/20261209-115018-bd3b2985/extract.pll_pfd_cp.json` | 99987 | `8115aec1634288c482fd57331e1535f0485aff5e58079c4fee90177196981870` |
| `layout/pll/reports/20261209-115018-bd3b2985/extract.pll_vco_ring5.json` | 46282 | `4a735e6a62a528a9bb9a3b87ea8f023fc55347fd20bb15924a729611deb5ebc4` |
| `layout/pll/reports/20261209-115018-bd3b2985/gen.clk_buf_nfet_w12_l0p15.json` | 2766 | `3a2671c3ea2ae1904932890c34061d28c1736f1ebc044183a357ee1ab1771f6a` |
| `layout/pll/reports/20261209-115018-bd3b2985/gen.clk_buf_nfet_w1_l0p15.json` | 2761 | `d37bf13838f2e9d0e37c1af4b2493be546bf329713def107c64fcea00d1824b6` |
| `layout/pll/reports/20261209-115018-bd3b2985/gen.clk_buf_pfet_w24_l0p15.json` | 2766 | `f53fc431d5f03a4fe25ba12fc4341a4537783768a5bda53239163b7ea027d166` |
| `layout/pll/reports/20261209-115018-bd3b2985/gen.clk_buf_pfet_w2_l0p15.json` | 2745 | `4ff298566c834f8a747b1e4f011edf6711a878625d2fb6e94eeeb671fa345ce0` |
| `layout/pll/reports/20261209-115018-bd3b2985/gen.loop_filter_resxhigh_w1_l2p53.json` | 2348 | `2d2ee8e901675ee6c65d7ea39d81ed5947d5c3047c3cb722aac67829535e0f0e` |
| `layout/pll/reports/20261209-115018-bd3b2985/gen.loop_filter_resxhigh_w1_l5.json` | 2328 | `2ae1af113c0072d387b554e08a52563fec7543f2cd4e73eff9ecfc290bbf8950` |
| `layout/pll/reports/20261209-115018-bd3b2985/gen.pfd_cp_nfet_w10_l0p15.json` | 2764 | `e55cf87524b4e18ad9f367419e895d978ea562c11b1829ea6853a57190f628b0` |
| `layout/pll/reports/20261209-115018-bd3b2985/gen.pfd_cp_nfet_w10_l1.json` | 2367 | `3972349b7f33a404db63d5a769748cd35c9db6fb7d2124d82f9325f165506473` |
| `layout/pll/reports/20261209-115018-bd3b2985/gen.pfd_cp_nfet_w1_l0p15_row0.json` | 6631 | `b584dbc939bfad4042e210d2eacd85015ad1a4766976c6c9a37f63fcec56f686` |
| `layout/pll/reports/20261209-115018-bd3b2985/gen.pfd_cp_nfet_w1_l0p15_row1.json` | 6631 | `e0c43a92da1df7399fd9f20f4bd3e04116f9254f5277a912a4664ef7389f9fca` |
| `layout/pll/reports/20261209-115018-bd3b2985/gen.pfd_cp_nfet_w1_l0p15_row2.json` | 6631 | `375213eb0c3fdf4f5a3c3b81e333b0798c247e198b77c438523cdfd5ddfb97b3` |
| `layout/pll/reports/20261209-115018-bd3b2985/gen.pfd_cp_nfet_w1_l0p3.json` | 6129 | `bf0858dc4a3a1e2f715fdf38c2cd553a620abfed25fd4511e4b9eb9052ae8357` |
| `layout/pll/reports/20261209-115018-bd3b2985/gen.pfd_cp_nfet_w1_l1.json` | 3147 | `8132e5a514516ce0e82d2b9fb259aa2b688185ce35d037869f8b3ff7f986895f` |
| `layout/pll/reports/20261209-115018-bd3b2985/gen.pfd_cp_nfet_w2_l1.json` | 3119 | `934e0f3428e314befed1062f9df938441a78a74f48ad9ed79f7b338ba2845a59` |
| `layout/pll/reports/20261209-115018-bd3b2985/gen.pfd_cp_pfet_w20_l0p15.json` | 2764 | `00521fd4bb355bd2fc65d0f1247cec2faad0f79c2121988162b7dda2a814cf6e` |
| `layout/pll/reports/20261209-115018-bd3b2985/gen.pfd_cp_pfet_w20_l1.json` | 2367 | `23090568b93e89203fb713ac5c1fd671bb2349a86510b0fd4624f0f4fc6562fa` |
| `layout/pll/reports/20261209-115018-bd3b2985/gen.pfd_cp_pfet_w2_l0p15_row0.json` | 6533 | `8255aa30ec00f648178f0b1758dc8caf93b2903f0d30db8bae8555c5f8f92c68` |
| `layout/pll/reports/20261209-115018-bd3b2985/gen.pfd_cp_pfet_w2_l0p15_row1.json` | 6533 | `07adc48ff04860f15743dce14223ca07ecef2f590a0e32f947cd647a6617c7dd` |
| `layout/pll/reports/20261209-115018-bd3b2985/gen.pfd_cp_pfet_w2_l0p15_row2.json` | 6533 | `948b83a556c0a20d6a4cbe8a4c4d745409aeb692162de99451cc7b35358aa83d` |
| `layout/pll/reports/20261209-115018-bd3b2985/gen.pfd_cp_pfet_w2_l0p3.json` | 6085 | `ce3ab96705d4535ff1f1df40ff2648656c71ba8f92ca2d40ef74928e7f923054` |
| `layout/pll/reports/20261209-115018-bd3b2985/gen.pfd_cp_pfet_w2_l1.json` | 3117 | `7212c8b768b55e69b726cb7cc2df993298f9bc71d0a0a3d51211385ca0455f7a` |
| `layout/pll/reports/20261209-115018-bd3b2985/gen.pfd_cp_pfet_w4_l1.json` | 2373 | `64056def63e50112f821403cfc07e03fdf6816da44527aeecca7c66871b59ee2` |
| `layout/pll/reports/20261209-115018-bd3b2985/gen.pfd_cp_resxhigh_w1_l300.json` | 2326 | `5db1664a9be855d598429a209737bb20ce4c0c9317c16e5420b329f1ced9913a` |
| `layout/pll/reports/20261209-115018-bd3b2985/gen.vco_ring5_nfet_w2_l0p15.json` | 6545 | `decf831247a8f91e39dda648293d30e8c4539f695e22a36e05bd31a22c6f65bd` |
| `layout/pll/reports/20261209-115018-bd3b2985/gen.vco_ring5_nfet_w2_l0p5.json` | 6093 | `5f0d2290ecc741cd6a70b1444fc58cd8b4b58ee08543861dacf3fde26d7e6607` |
| `layout/pll/reports/20261209-115018-bd3b2985/gen.vco_ring5_nfet_w8_l0p15.json` | 2764 | `555ca3d119fc3ba83397013995ec48d6d57f3f0791c78b3ccdd87aeaa1fa7e75` |
| `layout/pll/reports/20261209-115018-bd3b2985/gen.vco_ring5_pfet_w16_l0p15.json` | 2768 | `3776a3505e852b4f0aa5266f8349ebe56a455a1df3343c9383d6c07ef907c6c4` |
| `layout/pll/reports/20261209-115018-bd3b2985/gen.vco_ring5_pfet_w4_l0p15.json` | 6683 | `5332b7c26061865857f35a2b90f9fd37cfd995370cc7d52d7dccb2196073b100` |
| `layout/pll/reports/20261209-115018-bd3b2985/gen.vco_ring5_pfet_w4_l0p5.json` | 6231 | `8bb41e5251ae1f9893908eac3a1e4a343b33673e65f34793d5bd8210634f974d` |
| `layout/pll/reports/20261209-115018-bd3b2985/loop_filter_XC1.gds` | 246 | `731c8bb91fde6a337fcc4be9ed3e7d67fb892b4c099f652895631924f8ac056f` |
| `layout/pll/reports/20261209-115018-bd3b2985/loop_filter_XC2.gds` | 246 | `2f1064f7dc8d091776b7ef428fd3109d3f58a691c6c44072b099fff6d37fa06e` |
| `layout/pll/reports/20261209-115018-bd3b2985/loop_filter_XC3.gds` | 246 | `d7a22ac46f7033965e16f567bd0e8f615c7c04e1d9b54ec3a2c6fca1ce43c5d1` |
| `layout/pll/reports/20261209-115018-bd3b2985/loop_filter_resxhigh_w1_l2p53.gds` | 968 | `95a4eb1cd67ffb5d54c141e39173c297b3757f23bd9184726adc94819139080d` |
| `layout/pll/reports/20261209-115018-bd3b2985/loop_filter_resxhigh_w1_l5.gds` | 956 | `931ae889a0c4264da4ec98f736da9838e9e5c90b14c2201c7ca9d6c80fa815a2` |
| `layout/pll/reports/20261209-115018-bd3b2985/pfd_cp_nfet_w10_l0p15.gds` | 1072 | `6a9f8434fcbf7fa94b5dc422ebfaa9815878d79cbcaceae5a849dbcee4223444` |
| `layout/pll/reports/20261209-115018-bd3b2985/pfd_cp_nfet_w10_l1.gds` | 1060 | `2565c88f37f226cbcba637215b31c672c5b15744da3969155933212d30a60135` |
| `layout/pll/reports/20261209-115018-bd3b2985/pfd_cp_nfet_w1_l0p15_row0.gds` | 4924 | `422b1008bb7fc82b6686f4396aebe3986b164ed7fb5fb61a1d52b8eaaba51659` |
| `layout/pll/reports/20261209-115018-bd3b2985/pfd_cp_nfet_w1_l0p15_row1.gds` | 4924 | `7bcb09f41b4bc099d03bad5e3bb5c9205963d89cbb73f5d04b7cb41362182109` |
| `layout/pll/reports/20261209-115018-bd3b2985/pfd_cp_nfet_w1_l0p15_row2.gds` | 4924 | `a0332251a913a1a770c3ec9a7722590cc4f5c85cbd923bf455a98e11f8e55c73` |
| `layout/pll/reports/20261209-115018-bd3b2985/pfd_cp_nfet_w1_l0p3.gds` | 4970 | `1d77458f72dd4460faeffd64e6b82314ab67de0635a8bff7543b71c0ef04a01e` |
| `layout/pll/reports/20261209-115018-bd3b2985/pfd_cp_nfet_w1_l1.gds` | 1828 | `eb0e51dd78d8ca0bd8bbf4daf291035544faba09221683e8fa5d23a4cb195e89` |
| `layout/pll/reports/20261209-115018-bd3b2985/pfd_cp_nfet_w2_l1.gds` | 1828 | `38f68239d1202d7ae0bb4f870b020ccecee92fc4580948360f1954d76479b6fc` |
| `layout/pll/reports/20261209-115018-bd3b2985/pfd_cp_pfet_w20_l0p15.gds` | 1136 | `fa5e192ce95607d9b5dc21806e79b822d2bbf84d6b5aa5b1da1f9f2d98926c27` |
| `layout/pll/reports/20261209-115018-bd3b2985/pfd_cp_pfet_w20_l1.gds` | 1124 | `d501ca65efa411c0d103cfa96d795af4caf94ce10395dd77439f57fc18b9588d` |
| `layout/pll/reports/20261209-115018-bd3b2985/pfd_cp_pfet_w2_l0p15_row0.gds` | 4988 | `824ce43ea42eafec68a0627cd21efe3739bf131b126faf30272c1fe24160d880` |
| `layout/pll/reports/20261209-115018-bd3b2985/pfd_cp_pfet_w2_l0p15_row1.gds` | 4988 | `901f10d40ba6454494aa597e6178aa06589c359b6e24101884b83864b4ee1b85` |
| `layout/pll/reports/20261209-115018-bd3b2985/pfd_cp_pfet_w2_l0p15_row2.gds` | 4988 | `86d3514d1ee00a4b5dc51c2f7e7cf6743f5b8059530355947681bd907857a399` |
| `layout/pll/reports/20261209-115018-bd3b2985/pfd_cp_pfet_w2_l0p3.gds` | 5034 | `393114482070d274ad12ed7165c31867f6e3678a56bc29de21427b275429fbb9` |
| `layout/pll/reports/20261209-115018-bd3b2985/pfd_cp_pfet_w2_l1.gds` | 1892 | `c93181c6608571abaac9f2a5676a457f354e9bb5d1d3597e3eae11394efc0a67` |
| `layout/pll/reports/20261209-115018-bd3b2985/pfd_cp_pfet_w4_l1.gds` | 1124 | `5cdaccd4742ba3c4bdd7430456ff098d3bec3158dd641b55627585a6c3716959` |
| `layout/pll/reports/20261209-115018-bd3b2985/pfd_cp_resxhigh_w1_l300.gds` | 950 | `b09db95e3ec15ddf5832ccff56514e70924b9526bd3bee40c7247c150f0e490b` |
| `layout/pll/reports/20261209-115018-bd3b2985/plan.json` | 64954 | `cc824189b6405f275e27332589c49a43ccb7309d528a9918669df989aa4d7fde` |
| `layout/pll/reports/20261209-115018-bd3b2985/pll_clk_buf.extract.spice` | 597 | `70c4163365277f0aed2baf66f78fa9c46a6b744ca56affe5b1f3c051070dc60a` |
| `layout/pll/reports/20261209-115018-bd3b2985/pll_clk_buf.gds` | 4634 | `6aece65b54dd2cc9ea59d5988cae69e354065b01174e1001b78edba0450d3104` |
| `layout/pll/reports/20261209-115018-bd3b2985/pll_divider_intN.extract.spice` | 90218 | `613c7e7a3be1628bc7d0577ad7fb1f499a55f4c0d2c50dfc681834d812488cfa` |
| `layout/pll/reports/20261209-115018-bd3b2985/pll_divider_intN.gds` | 358788 | `8ea52579e59987fb50a43db40949cc924de67f39c34173794324abbd705774c0` |
| `layout/pll/reports/20261209-115018-bd3b2985/pll_loop_filter.extract.spice` | 606 | `16fa5164e7e5d653f75ee2927d2efedb8a184a87f197776285bb43cbe4e4298d` |
| `layout/pll/reports/20261209-115018-bd3b2985/pll_loop_filter.gds` | 2886 | `1833a51401427391eaa0a155aa9e112fafe7d809012cc59b910849f40180868a` |
| `layout/pll/reports/20261209-115018-bd3b2985/pll_pfd_cp.extract.spice` | 7537 | `ce6dbe1cab557300ac8d85042d3971ed5b84c46fafc717458c47c4500e770c13` |
| `layout/pll/reports/20261209-115018-bd3b2985/pll_pfd_cp.gds` | 52276 | `fb7631d79808c869ae20a185c35fc42830e4a9b455003ab2a960fc2115426460` |
| `layout/pll/reports/20261209-115018-bd3b2985/pll_top.gds` | 441256 | `a8534378565da71bfde05f138e6582d1a9a2d5f27bb350e34cfae055c2d39662` |
| `layout/pll/reports/20261209-115018-bd3b2985/pll_top.spice` | 103809 | `5daa4954b9ee31982c8c15209af7663385b0d6452b92a225d7a7b7a82c5e5050` |
| `layout/pll/reports/20261209-115018-bd3b2985/pll_vco_ring5.extract.spice` | 3268 | `ed19cd467cd7e1794cf1a6c99603789e66f4616db26637844259eda04ad23feb` |
| `layout/pll/reports/20261209-115018-bd3b2985/pll_vco_ring5.gds` | 22560 | `967fbc29e519cc494e719c539eb054b090a3883aa1d34e656e129c37b6133ac8` |
| `layout/pll/reports/20261209-115018-bd3b2985/render.json` | 8108 | `fe9516d14a8b2488b6b7aca15f4c7eae5be1ca738a4bb12f7b968378e2a7511e` |
| `layout/pll/reports/20261209-115018-bd3b2985/renders/overview.png` | 40676 | `bc183c89be7f5d5b34be70cd60a00a50fa12a83277b18f0b7286adade9d50962` |
| `layout/pll/reports/20261209-115018-bd3b2985/report.md` | 112 | `c775f93c723be846c171241e67d8dd7091e3286248cf0b77e101a9d0984fc10a` |
| `layout/pll/reports/20261209-115018-bd3b2985/route-spot-check/build.json` | 41584 | `8edb27f3cd43ec80392a191dac3e481239700f839b8613dbf88f2a65bdfb0ad6` |
| `layout/pll/reports/20261209-115018-bd3b2985/route-spot-check/compose.clk_buf.request.json` | 23287 | `7e2e13ba3d411e8290eb1f7d8b4c9caed33036e650d0bd275294ef76809652b1` |
| `layout/pll/reports/20261209-115018-bd3b2985/route-spot-check/compose.clk_buf.response.json` | 25275 | `36fc705bbe538c7d9cf2488301051aaec533f4baccd1f7aa87fb3470d7f3e5a1` |
| `layout/pll/reports/20261209-115018-bd3b2985/route-spot-check/compose.divider_intN.request.json` | 22433 | `19a511f5917115d18cd2283bec9c23c2897ad2f93fd57c48e0e2ada00cc86ef5` |
| `layout/pll/reports/20261209-115018-bd3b2985/route-spot-check/compose.divider_intN.response.json` | 29742 | `23584e6bc0f5e11b2c12210a072c45e85ab464a48dad7c904bd96f0c04ebf694` |
| `layout/pll/reports/20261209-115018-bd3b2985/route-spot-check/compose.loop_filter.request.json` | 12535 | `a74d1dac98630cab82e47291c39e47897baf66cab5770146a12b1196eca71e2e` |
| `layout/pll/reports/20261209-115018-bd3b2985/route-spot-check/compose.loop_filter.response.json` | 13626 | `e7766a153d16b3608330389406d5d0dae5e1731d0e72dc091b7e9c13a2fcb3bd` |
| `layout/pll/reports/20261209-115018-bd3b2985/route-spot-check/compose.pfd_cp.request.json` | 150810 | `cc3b40a37dc01f6bfbe997610355a750c559b46b8a48846c15a2ab23f86656ca` |
| `layout/pll/reports/20261209-115018-bd3b2985/route-spot-check/compose.pfd_cp.response.json` | 283648 | `b1e1a2a26b34b3895102d0568b07cc93f81ad9b68ea4ff3c92e88996a3a1f5ca` |
| `layout/pll/reports/20261209-115018-bd3b2985/route-spot-check/compose.top.request.json` | 534517 | `db03cb5b2209c8cfcfe6a825402c3a19448c3b1304ad64f6299a24adc0dfd8f7` |
| `layout/pll/reports/20261209-115018-bd3b2985/route-spot-check/compose.top.response.json` | 23730 | `374ceecbe5af976baba5cf8b8d9af25572e6040fdb2426bd96d99555f793f410` |
| `layout/pll/reports/20261209-115018-bd3b2985/route-spot-check/compose.vco_ring5.request.json` | 60925 | `abca685735d19859735c260d684ce4cf4a6f1c784525746d063221156abcb338` |
| `layout/pll/reports/20261209-115018-bd3b2985/route-spot-check/compose.vco_ring5.response.json` | 104176 | `92040d31dd70ae060dd4026a5150fa2e9f46c69369f2c61dc971c4d085c8e236` |
| `layout/pll/reports/20261209-115018-bd3b2985/route-spot-check/drc.json` | 20528 | `0b0dbfe9eb0648c03e50efb56917e0fc329c01b5f8e9f76ac408c06f7a8e00a4` |
| `layout/pll/reports/20261209-115018-bd3b2985/route-spot-check/extract.json` | 626788 | `8bb6423bd01e83b6a07c30624988076a02d5f64dfd195ae1813f7f399a1adb7f` |
| `layout/pll/reports/20261209-115018-bd3b2985/route-spot-check/gen.clk_buf_nfet_w12_l0p15.json` | 3818 | `8ca115a4966df6224dc27f2d707d2d3665c73b2293b6b9d3364eeabaf4421b38` |
| `layout/pll/reports/20261209-115018-bd3b2985/route-spot-check/gen.clk_buf_nfet_w1_l0p15.json` | 3826 | `95f34a0490057adf892c645d5e1f843b2f743b210a84c55e584ffd70763a6dac` |
| `layout/pll/reports/20261209-115018-bd3b2985/route-spot-check/gen.clk_buf_pfet_w24_l0p15.json` | 3829 | `bf509dd10ed87022a0ee2ba105e50d5f319020b75c53cd9a04277689d994763a` |
| `layout/pll/reports/20261209-115018-bd3b2985/route-spot-check/gen.clk_buf_pfet_w2_l0p15.json` | 3808 | `92591582a30eae36c4e69f5753068afffb14f71cf9ffbd5a0efd644529f31971` |
| `layout/pll/reports/20261209-115018-bd3b2985/route-spot-check/gen.loop_filter_resxhigh_w1_l2p53.json` | 2348 | `2d2ee8e901675ee6c65d7ea39d81ed5947d5c3047c3cb722aac67829535e0f0e` |
| `layout/pll/reports/20261209-115018-bd3b2985/route-spot-check/gen.loop_filter_resxhigh_w1_l5.json` | 2328 | `2ae1af113c0072d387b554e08a52563fec7543f2cd4e73eff9ecfc290bbf8950` |
| `layout/pll/reports/20261209-115018-bd3b2985/route-spot-check/gen.pfd_cp_nfet_w10_l0p15.json` | 3816 | `551af5112d5a1b8690ebee49f8e75d5e68d6638acf02743d1c8bba7344116477` |
| `layout/pll/reports/20261209-115018-bd3b2985/route-spot-check/gen.pfd_cp_nfet_w10_l1.json` | 3419 | `b453b0527a3c40356532d54e9ce287d71326cedbc0ac76fe504af06763176936` |
| `layout/pll/reports/20261209-115018-bd3b2985/route-spot-check/gen.pfd_cp_nfet_w1_l0p15_row0.json` | 8101 | `860f7fd3a9a3aee4678657439722a097aca0fb395b6150495d62dc2023ec0bcb` |
| `layout/pll/reports/20261209-115018-bd3b2985/route-spot-check/gen.pfd_cp_nfet_w1_l0p15_row1.json` | 8101 | `259e19ade232e1b99112d53771e0706e6add39d2e74b11e18314d52559774d04` |
| `layout/pll/reports/20261209-115018-bd3b2985/route-spot-check/gen.pfd_cp_nfet_w1_l0p15_row2.json` | 8101 | `b2b97a708dde0b9f58ae0369e3d0869ae05f8eecb343dccb4dc013602690a39c` |
| `layout/pll/reports/20261209-115018-bd3b2985/route-spot-check/gen.pfd_cp_nfet_w1_l0p3.json` | 7491 | `7c64f19024c8bed600855d729ec69a3406066a44a529402ca9a8cd7feda25827` |
| `layout/pll/reports/20261209-115018-bd3b2985/route-spot-check/gen.pfd_cp_nfet_w1_l1.json` | 4280 | `9fe085ea0c708612a8ddc63401212cd0e401e1e54aa4d273f0e73e86c54fba92` |
| `layout/pll/reports/20261209-115018-bd3b2985/route-spot-check/gen.pfd_cp_nfet_w2_l1.json` | 4252 | `b4450b2003a5833e50a937e7fb937406d0d51f07037d6f84a5104858c4e4bf1e` |
| `layout/pll/reports/20261209-115018-bd3b2985/route-spot-check/gen.pfd_cp_pfet_w20_l0p15.json` | 3827 | `8407c5ba03d6fb3ea49ee8be099b02777473808702133d22508d7e0d204264de` |
| `layout/pll/reports/20261209-115018-bd3b2985/route-spot-check/gen.pfd_cp_pfet_w20_l1.json` | 3430 | `e7716f5ad49e61b5750f17b84bdd54e26b8ab9794c0768ecc9139d90d08491a5` |
| `layout/pll/reports/20261209-115018-bd3b2985/route-spot-check/gen.pfd_cp_pfet_w2_l0p15_row0.json` | 8013 | `ff741da687008b10402d1514fb96d7112adfbebb91ba39048bb0696c2e830f13` |
| `layout/pll/reports/20261209-115018-bd3b2985/route-spot-check/gen.pfd_cp_pfet_w2_l0p15_row1.json` | 8013 | `46dd9839d9ea940571590835ebc5c549ce5fdebef7d6598505e921ebaf390c9b` |
| `layout/pll/reports/20261209-115018-bd3b2985/route-spot-check/gen.pfd_cp_pfet_w2_l0p15_row2.json` | 8013 | `fbcbc40e22a17a734a9ddc9398237603feebc228b8d3918d713045422033e4f7` |
| `layout/pll/reports/20261209-115018-bd3b2985/route-spot-check/gen.pfd_cp_pfet_w2_l0p3.json` | 7405 | `66b6ae7c487c8e3aceef72e0a6e37f41103c0fbdb83713e2f96b22434e24891c` |
| `layout/pll/reports/20261209-115018-bd3b2985/route-spot-check/gen.pfd_cp_pfet_w2_l1.json` | 4262 | `569438e677bab8a627de8246246342feb4fdc607d10aa619acf11fec8d2aea6d` |
| `layout/pll/reports/20261209-115018-bd3b2985/route-spot-check/gen.pfd_cp_pfet_w4_l1.json` | 3421 | `587c859979e8e4eb89b9632538f6b420bf97a5548c42956afb1c74ec7c603604` |
| `layout/pll/reports/20261209-115018-bd3b2985/route-spot-check/gen.pfd_cp_resxhigh_w1_l300.json` | 2326 | `5db1664a9be855d598429a209737bb20ce4c0c9317c16e5420b329f1ced9913a` |
| `layout/pll/reports/20261209-115018-bd3b2985/route-spot-check/gen.vco_ring5_nfet_w2_l0p15.json` | 7742 | `079b15de5cb67bd2cf6da42cbdc6c68f03d1679e690748f85a6868f4e6f911ae` |
| `layout/pll/reports/20261209-115018-bd3b2985/route-spot-check/gen.vco_ring5_nfet_w2_l0p5.json` | 7332 | `d598f6a7d7bfdcc2883075d16a627932423f4375f1c50e154c0386aa78c360e0` |
| `layout/pll/reports/20261209-115018-bd3b2985/route-spot-check/gen.vco_ring5_nfet_w8_l0p15.json` | 3816 | `33d5abb678ba2f1baaa506a8219caa72a5561a902ec2ca3a176f7c81f3abc5e5` |
| `layout/pll/reports/20261209-115018-bd3b2985/route-spot-check/gen.vco_ring5_pfet_w16_l0p15.json` | 3829 | `6bb24bcc72c194e6bbe2b41b2c749544a706edc01ee75dedb1527ef7cb7af1fd` |
| `layout/pll/reports/20261209-115018-bd3b2985/route-spot-check/gen.vco_ring5_pfet_w4_l0p15.json` | 7758 | `ef63e4f57ddb3d7e6e0c147b51b21f478d9a56ebf614a8fa5b37ef6caca2a29b` |
| `layout/pll/reports/20261209-115018-bd3b2985/route-spot-check/gen.vco_ring5_pfet_w4_l0p5.json` | 7360 | `65a592d86382e3af641177b2db07dfeaaf7d8da6dac3db4d2d5c3f7c2f11952a` |
| `layout/pll/reports/20261209-115018-bd3b2985/route-spot-check/lvs.json` | 1071904 | `61511e901ebfb94874fb90432833c46e91ff7d09fa1c097658a519133ef06bab` |
| `layout/pll/reports/20261209-115018-bd3b2985/route-spot-check/lvs.libcell.sky130_fd_sc_hd__and2_2.json` | 10951 | `66a6bcfb5c305c7ac8b975da1f6e018498cf6eca3c4a3a9c0f409d6ef655f869` |
| `layout/pll/reports/20261209-115018-bd3b2985/route-spot-check/lvs.libcell.sky130_fd_sc_hd__and2_2.request.json` | 591 | `60e378735eac5da2f5c99ec2f7369cb37872d2317a94e388f8fd75790dc66242` |
| `layout/pll/reports/20261209-115018-bd3b2985/route-spot-check/lvs.libcell.sky130_fd_sc_hd__and3_2.json` | 11426 | `0f2182ac00c673e161c39fb2a925b66d81f451e5484d5b6be84aca010908c03b` |
| `layout/pll/reports/20261209-115018-bd3b2985/route-spot-check/lvs.libcell.sky130_fd_sc_hd__and3_2.request.json` | 591 | `b0bc1ec01fdfef832fd8c6853624540cf6e43f6fb6c460f57ec4ea0b6c994e91` |
| `layout/pll/reports/20261209-115018-bd3b2985/route-spot-check/lvs.libcell.sky130_fd_sc_hd__and4_2.json` | 11917 | `09667ab318e7d21c7bd2c865e05b9cde038464a902a55335b7762a0d0b88c6bc` |
| `layout/pll/reports/20261209-115018-bd3b2985/route-spot-check/lvs.libcell.sky130_fd_sc_hd__and4_2.request.json` | 591 | `d70354a58178f64dab7d91b09066b7fc592344e03580df3364f013195d78a79b` |
| `layout/pll/reports/20261209-115018-bd3b2985/route-spot-check/lvs.libcell.sky130_fd_sc_hd__dfrtp_2.json` | 14401 | `e2a9354a8916e05188daa61ad2a9cccdd471f221b738169a64ad662a32bb2e3c` |
| `layout/pll/reports/20261209-115018-bd3b2985/route-spot-check/lvs.libcell.sky130_fd_sc_hd__dfrtp_2.request.json` | 593 | `2602b71d00373d91e1c1567f8406f37d6d9652aed960df4e4fe8f7691478caa4` |
| `layout/pll/reports/20261209-115018-bd3b2985/route-spot-check/lvs.libcell.sky130_fd_sc_hd__dfxtp_2.json` | 13600 | `dbf84cb2d235bcf55347e4be23ecf3ddffecce523bceffa5c3739fb1547c4550` |
| `layout/pll/reports/20261209-115018-bd3b2985/route-spot-check/lvs.libcell.sky130_fd_sc_hd__dfxtp_2.request.json` | 593 | `96c95369fa344161a40bf919374ece5b779013b236dad6245593e546110ee42e` |
| `layout/pll/reports/20261209-115018-bd3b2985/route-spot-check/lvs.libcell.sky130_fd_sc_hd__inv_2.json` | 10206 | `bdb865c86710b14297c20f3e15183feb977a6c03a872112fb742d8c8356d5419` |
| `layout/pll/reports/20261209-115018-bd3b2985/route-spot-check/lvs.libcell.sky130_fd_sc_hd__inv_2.request.json` | 589 | `d7667386abef09f2c6eddf3d419c130d5e4ed97f87c58d35fba1f8a45412f4c1` |
| `layout/pll/reports/20261209-115018-bd3b2985/route-spot-check/lvs.libcell.sky130_fd_sc_hd__mux2_2.json` | 12227 | `357f95dc2f7b866a8397f6a429d130386421b7df08c17e4bc0bca2e53b295fd3` |
| `layout/pll/reports/20261209-115018-bd3b2985/route-spot-check/lvs.libcell.sky130_fd_sc_hd__mux2_2.request.json` | 591 | `abcbd4b39ef5e8883e80d35f3331a901160468cfc67b08b9312c84f389d57e55` |
| `layout/pll/reports/20261209-115018-bd3b2985/route-spot-check/lvs.libcell.sky130_fd_sc_hd__nor2_2.json` | 10676 | `e85f43d4c839fa8ebe61cf1b9021e6e7b8768c342ad0bce1c1f3fb5b681b5c3a` |
| `layout/pll/reports/20261209-115018-bd3b2985/route-spot-check/lvs.libcell.sky130_fd_sc_hd__nor2_2.request.json` | 591 | `c869d716f14f09957bf5ab862927bda6c095757b052f2bcd92c7c28d0098db84` |
| `layout/pll/reports/20261209-115018-bd3b2985/route-spot-check/lvs.libcell.sky130_fd_sc_hd__nor3_2.json` | 11152 | `504b05d165cc51d7e768632c2282e4de5d72b0786f8c893ee42a56df16cdce51` |
| `layout/pll/reports/20261209-115018-bd3b2985/route-spot-check/lvs.libcell.sky130_fd_sc_hd__nor3_2.request.json` | 591 | `2c29c38ecebb054d70ceba90a890439e9d51e942dfd1ae80e4db407185403984` |
| `layout/pll/reports/20261209-115018-bd3b2985/route-spot-check/lvs.libcell.sky130_fd_sc_hd__nor4_2.json` | 11642 | `3e7358c784cde7728e2020a22cb370320287aa5d3e8f036123f4c2dea3160af0` |
| `layout/pll/reports/20261209-115018-bd3b2985/route-spot-check/lvs.libcell.sky130_fd_sc_hd__nor4_2.request.json` | 591 | `b5bd252cf55caf37d8da5844b5506fadff7552854015535975ac5e92a1d5faed` |
| `layout/pll/reports/20261209-115018-bd3b2985/route-spot-check/lvs.libcell.sky130_fd_sc_hd__xnor2_2.json` | 11551 | `43be1361aadeb9132dabade57e5d2dc317ded5c5b4687c413600f953baf95496` |
| `layout/pll/reports/20261209-115018-bd3b2985/route-spot-check/lvs.libcell.sky130_fd_sc_hd__xnor2_2.request.json` | 593 | `134f11631f3e749864540071b773342b0420203eca25d968d2d54c9d14d5aeba` |
| `layout/pll/reports/20261209-115018-bd3b2985/route-spot-check/lvs.libcell.sky130_fd_sc_hd__xor2_2.json` | 11542 | `726803c4f7f0c806498c228aa1511c696f5da425132d3209d695d05f628658c5` |
| `layout/pll/reports/20261209-115018-bd3b2985/route-spot-check/lvs.libcell.sky130_fd_sc_hd__xor2_2.request.json` | 591 | `7a3331176caee053917964033b249b29d755d354524d66f7abbe59a75dda69c3` |
| `layout/pll/reports/20261209-115018-bd3b2985/route-spot-check/lvs.request.json` | 506 | `7cc4b3c97a61aa86ae2f79ef0c7aebe790a130729ddd9db782b9f41914e098a9` |
| `layout/pll/reports/20261209-115018-bd3b2985/route-spot-check/pll_top.spice` | 105149 | `302295b559387f2302d9cea68f34305db06cfe5fcc1e045c05fb58fbd34fb2ac` |
| `layout/pll/reports/20261209-115018-bd3b2985/route-spot-check/reference.device_map.json` | 138 | `6fee2a4fa81b13cf35c645967a72a9912e04fd51293eae36295cb7000ec51ee3` |
| `layout/pll/reports/20261209-115018-bd3b2985/route-spot-check/reference.spice` | 31213 | `67755e725d399066c1a6f956e45d05c8f351cfeab5c082c385f6aa178a57adda` |
| `layout/pll/reports/20261209-115018-bd3b2985/vco_ring5_nfet_w2_l0p15.gds` | 4982 | `b6e3481249f6ae1106cebb44ff5fe90ca60e0c01ae0c6e2b300d35161314d01f` |
| `layout/pll/reports/20261209-115018-bd3b2985/vco_ring5_nfet_w2_l0p5.gds` | 4976 | `04107e3e2f992d22b79498c634a86d16dd118956afc127a0c836e93bdf4d7875` |
| `layout/pll/reports/20261209-115018-bd3b2985/vco_ring5_nfet_w8_l0p15.gds` | 1078 | `e398c9c32b0af6d5a3a5a7c5d8215550a24eb5befdaeb38d642949ca4e55327d` |
| `layout/pll/reports/20261209-115018-bd3b2985/vco_ring5_pfet_w16_l0p15.gds` | 1142 | `779dd355eedb7c03183423cdb55b537b95815bf57f69a25b62bb83500eb83d37` |
| `layout/pll/reports/20261209-115018-bd3b2985/vco_ring5_pfet_w4_l0p15.gds` | 5046 | `0fa058d78e0cb2e1431eb677fbf3f705b0b6f5f13eef16ad53e0a94e29d79fea` |
| `layout/pll/reports/20261209-115018-bd3b2985/vco_ring5_pfet_w4_l0p5.gds` | 5040 | `c52898509f8decaafafd1fe0769245d206626b0334c71788c3962d59919e2979` |
