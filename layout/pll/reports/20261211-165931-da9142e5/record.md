# PLL layout record: 20261211-165931-da9142e5

Device-level layout of the closed-loop PLL schematic (`design/top/netlist/top.spice`), drawn by `layout/bin/run-pll-layout-flow.sh` (issue #16). Read this file first; everything else in this directory is the raw `klt` evidence it summarises.

- **Spec row(s)**: none -- none. This flow draws a device-level, *unrouted* floorplan of design/top/netlist/top.spice and checks it against the schematic's own device set (issue #16) -- every record it mints says so itself under 'What this layout is not': no simulation is run from the layout, so it makes no claim against any spec/target-spec.md row. Area (row 18) is deliberately NOT cited: the placed sizes this record reports are an unrouted floorplan's extent, not a block area, and reporting them against a row whose target is 'a budget, not a result' would read as evidence toward an area number this flow cannot yet support. Revisit this declaration when routing closes (issue #18) and an area result becomes meaningful.
- **Supersedes**: `20261210-042048-42896358` (the newest record when this one was minted; it is kept unedited)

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

The same build was re-run with `klt gen-compose`'s router enabled (`route-spot-check/`). Of 65 nets declared inside the blocks it drew 12 in full and 15 in part, leaving 38 with no geometry at all -- 217 of 491 two-pin legs drawn across the blocks and the top level. The router declined the rest, with its own reason per leg:

| Why a leg was not drawn | Legs |
| --- | --- |
| would cross an already-drawn route (the router's own route-vs-route collision check, klayout-tools#1057) | 177 |
| other | 63 |
| would come closer to an already-drawn route than the resolved deck's own same-layer minimum spacing (the router's spacing-aware collision check, new at `klayout-tools==0.6.0` -- it is why the routed spot-check's own DRC no longer reports `met1.space.1`) | 28 |
| would enter a block on the side its port does not face (the router's own-block approach rule: a leg may reach a port only from the direction the port faces, and a composed block exposes one port per net) | 6 |

(10 of these legs are the top level's inter-block legs -- see the top-level connectivity section below for the declared nets and the per-block terminals.)

**No drawn short:** the routed run's extracted netlist carries no multi-label node, so nothing the router drew merged two declared nets. The shipped stream is still the unrouted one because most nets remain undrawn (see the table above), not because the drawn ones are wrong.

Its DRC reports 0 violations ({}) against 0 for the unrouted build, and its extraction finds 510 nets against 638 for the unrouted build. Most of that difference is the routing doing its job -- each drawn leg merges two device pads that the unrouted stream counts as two separate nets -- which is why the multi-label node count above, not the net-count delta, is what identifies a short.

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

**Status: `mismatch`, 1984 mismatches** -- nets 0/310 reference nets matched (510 in the layout), devices 0/579 reference devices matched (579 in the layout).

| Mismatch category | Count |
| --- | --- |
| `device.unmatched` | 1158 |
| `net.unmatched` | 820 |
| `device.geometry_not_compared` | 2 |
| `device.placeholder_value` | 2 |
| `topology` | 1 |
| `topology.flattened` | 1 |

**Supplies: `net.supply_fragmented` reports 0.** Each supply reads back as one node across every block that exposes it (the divider exposes none of its terminals).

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

This is the expected shape of the result, not a surprise: only 217 of 491 two-pin legs are drawn (see the table above), so almost every reference net and device is structurally unreachable from the layout side. `klt lvs` is run and its result recorded in full precisely so that claim rests on the tool's own comparison rather than on this record's own leg-reason tally -- per this repo's CLAUDE.md, a miss is recorded as a miss, never rounded up to "clean." What still stands between this and a clean compare is named below, per block and at the top level: the per-block routing residual, the inter-block legs the router declines, and the divider block's unexposed terminals.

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

The `top-supply-plane` lever routes `VDD` on `metal5`, above every plane a block routes on, so an inter-block backbone meets block-internal metal only through its own via ladder; it pins `GND` to the base plane `metal2` instead, because a promoted pin drawn on a plate above the metal stack cannot be landed on from above. On the blocks' own supply plane the same legs composed `routed: true` straight through a block's other-supply metal (klayout-tools#9621).

The top level declared 5 net(s) between blocks -- `VDD`, `GND`, `CP`, `VCTRL`, `VCOCLK` -- and drew 4 of 10 legs (`VDD` in full). The chip's own terminals promoted to `pll_top` pins: `VDD`, `GND`, `REF`. The router's reason per declined leg:

| Why a leg was not drawn | Legs |
| --- | --- |
| would enter a block on the side its port does not face (the router's own-block approach rule: a leg may reach a port only from the direction the port faces, and a composed block exposes one port per net) | 5 |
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

- Record ID: `20261211-165931-da9142e5`
- Schematic netlist: `design/top/netlist/top.spice`
- `klt` version: `klt 0.10.1.dev1521+g615fc69ac98d` (see `layout/requirements.txt`)
- KLayout engine version: `0.30.14`
- PDK: `sky130A`, `open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`
- PDK pin cross-check: compare `version` above against `sim/pdk.json`'s `open_pdks_commit` -- this flow does not itself enforce the pin (unlike `sim/harness/pdk.py`), so a mismatch here is a manual reproducibility note, not a hard failure.
- Repo state: `da9142e564d0bdfedacd81af6a25aac7e5b5804d` on `feature/issue-18`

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

The raw bytes of this run are in the fleet artifact store, not in git (DR-012). Manifest: `manifests/artifacts/layout-pll-20261211-165931-da9142e5.manifest.json` (178 objects, 6499000 B). Paths cited above are the manifest `name`s. Pinned harness boilerplate (`.spiceinit`, the exact `lvs.request.json` bytes in `PINNED_BOILERPLATE`) is omitted by rule (DR-014, DR-015). Check them against the store, or fetch one hash-verified, with:

```
klt artifact verify manifests/artifacts/layout-pll-20261211-165931-da9142e5.manifest.json
klt artifact get manifests/artifacts/layout-pll-20261211-165931-da9142e5.manifest.json#<name> -o <out>
```

| name | size (B) | sha256 |
|---|---:|---|
| `layout/pll/reports/20261211-165931-da9142e5/build.json` | 3163 | `2ea2abdfd789684d5ddca3ca2b6b6edd796a2acf98584cade26898c2a6f23d55` |
| `layout/pll/reports/20261211-165931-da9142e5/cells.divider_intN.json` | 17764 | `70c089a8792547591356d57d6bb9bdbe70f23dc14ed27a08d1d63d6d04145c7e` |
| `layout/pll/reports/20261211-165931-da9142e5/cells.top.json` | 46091 | `aca1ba039cdefe277331a058b86de44bc137ead590a941777cae1d35122aa24b` |
| `layout/pll/reports/20261211-165931-da9142e5/clk_buf_nfet_w12_l0p15.gds` | 1072 | `219c4c9e3f3e17bbd70702f63f2d0a4b3b41c67986673f1fb983a22fe94caeea` |
| `layout/pll/reports/20261211-165931-da9142e5/clk_buf_nfet_w1_l0p15.gds` | 1072 | `a3cbb0313b377235a0d637a6493f286c1f0f462beb5d79c7893bbd2183be3675` |
| `layout/pll/reports/20261211-165931-da9142e5/clk_buf_pfet_w24_l0p15.gds` | 1136 | `eb92416392628d78bacbd23273c1b0b918a0e057269413c046c4317b52326e92` |
| `layout/pll/reports/20261211-165931-da9142e5/clk_buf_pfet_w2_l0p15.gds` | 1136 | `1be9fee71d4cd7da023a6d9aee617de3f00d7f3339c96a3c6463f40a31b98b48` |
| `layout/pll/reports/20261211-165931-da9142e5/compose.clk_buf.request.json` | 14372 | `4f25296a7439885cecaf2cc422f908241197f2dcb508af2b3eca7660a61712a4` |
| `layout/pll/reports/20261211-165931-da9142e5/compose.clk_buf.response.json` | 4135 | `15a12377609185bfb22df8b7b97eecc0252c330af5157452ff3cb7a1930c3597` |
| `layout/pll/reports/20261211-165931-da9142e5/compose.divider_intN.request.json` | 22307 | `8210647372760024d43bd659506a2d81bb586b40302125e1c30522d0efe4fc0c` |
| `layout/pll/reports/20261211-165931-da9142e5/compose.divider_intN.response.json` | 29616 | `c6ee0aaeb838f021e00a01d29eea7633ba60b7013288efa60958b2e69f477cff` |
| `layout/pll/reports/20261211-165931-da9142e5/compose.loop_filter.request.json` | 10945 | `23777ae6413c3a632821a48ed860632350370b372e5ec10d44a8e503e6665269` |
| `layout/pll/reports/20261211-165931-da9142e5/compose.loop_filter.response.json` | 4671 | `57adb00d22fe02ff09f1971332364b373a44ed43f23d50b154e04fd010b1e269` |
| `layout/pll/reports/20261211-165931-da9142e5/compose.pfd_cp.request.json` | 99164 | `fca83003b04eb0592ad8965c2c3bce6a64721441ac8ae683c4981b63407ab8a9` |
| `layout/pll/reports/20261211-165931-da9142e5/compose.pfd_cp.response.json` | 13120 | `3009958eaf1e4450cb94fc6dd883e1870843668f4178b476b5cb2fc024d66880` |
| `layout/pll/reports/20261211-165931-da9142e5/compose.top.request.json` | 2443 | `44557556998e4f12fcfbfb0f810d8d03f99007e3e30cff30507ffd790c098459` |
| `layout/pll/reports/20261211-165931-da9142e5/compose.top.response.json` | 4276 | `704e33012fc0593d73a9b2f53ea9009c8d36d51984559c0a210bc46c5bafea11` |
| `layout/pll/reports/20261211-165931-da9142e5/compose.vco_ring5.request.json` | 40628 | `888520402542e2fd417de86635c3f88010d95ebe1c6ed11c344982e8aaa3438b` |
| `layout/pll/reports/20261211-165931-da9142e5/compose.vco_ring5.response.json` | 5652 | `1b02e2f34521309e8180cf6aad68356e781b8bc6fe82ef91b3b884ddee82f263` |
| `layout/pll/reports/20261211-165931-da9142e5/draw.loop_filter_XC1.json` | 1056 | `6b5d91607410aac0b536084c503c1955335506bcfa9f9c2173dd205e02ee51cb` |
| `layout/pll/reports/20261211-165931-da9142e5/draw.loop_filter_XC1.params.json` | 309 | `1c4f2d3c0c92fee86eaab21bf234a5251a8102d92b88e718e24cdc7033908a90` |
| `layout/pll/reports/20261211-165931-da9142e5/draw.loop_filter_XC2.json` | 1024 | `a0eaf377848683572f2bd9da902a1e2191fcd71f0f1e00d91f52183acff6fd2b` |
| `layout/pll/reports/20261211-165931-da9142e5/draw.loop_filter_XC2.params.json` | 305 | `f9914a5f3e0ed6e2ea20e33d1ae7017f77f991e32013384a3d758763740f5f78` |
| `layout/pll/reports/20261211-165931-da9142e5/draw.loop_filter_XC3.json` | 1024 | `6fc64cbe93948172ad2f1a76b80b73f75b195a8215bbc1556180bed490cafe8d` |
| `layout/pll/reports/20261211-165931-da9142e5/draw.loop_filter_XC3.params.json` | 305 | `b5644856b66a0ffd18b82842020ebd552f5cfdbc822b4de4c5825498d31c81a7` |
| `layout/pll/reports/20261211-165931-da9142e5/drc.json` | 23252 | `2d9e2e4c81d8a58d2e8cf6443a5dd3621a954e9bfe89ff32441131b1c9f77254` |
| `layout/pll/reports/20261211-165931-da9142e5/extract.json` | 666731 | `64654ed31261d538a42943ed21d511c75f60bebcc8552391968c40bf1742c6cf` |
| `layout/pll/reports/20261211-165931-da9142e5/extract.pll_clk_buf.json` | 12360 | `fd28534b402a8709a80eef351c6c6e198fd2e0924b1f6bf62cbbfa84ac88ebd2` |
| `layout/pll/reports/20261211-165931-da9142e5/extract.pll_divider_intN.json` | 436193 | `1d5a1bf9a97a20227bd787710de4eacc0863a163bbc7f2d1c44e3af13a52cf37` |
| `layout/pll/reports/20261211-165931-da9142e5/extract.pll_loop_filter.json` | 10773 | `a81b52b8257a5305d0619b0ffe03c35fda731cc589e7696af038abe0a8dd8299` |
| `layout/pll/reports/20261211-165931-da9142e5/extract.pll_pfd_cp.json` | 100038 | `e2fe22879d0230938e585a21160e81251c4d0ebf28b405fdb4069ba537d0ad0c` |
| `layout/pll/reports/20261211-165931-da9142e5/extract.pll_vco_ring5.json` | 46334 | `a7eea2125c2e4bdc2da3fc944a54d95049049838e843524c2a64b78fa8feb973` |
| `layout/pll/reports/20261211-165931-da9142e5/gen.clk_buf_nfet_w12_l0p15.json` | 2766 | `62e56dd47e21f08d19b542e0a1106275b74e603e67b574c89ad3cee377e82512` |
| `layout/pll/reports/20261211-165931-da9142e5/gen.clk_buf_nfet_w1_l0p15.json` | 2761 | `890772785542d894c2aca02860ec159111920f9b83d0ee1dba26841836546290` |
| `layout/pll/reports/20261211-165931-da9142e5/gen.clk_buf_pfet_w24_l0p15.json` | 2766 | `013c9a6cade699f7ac1084fe228ae41c0d3d523c44f443c57ddef5e419df2664` |
| `layout/pll/reports/20261211-165931-da9142e5/gen.clk_buf_pfet_w2_l0p15.json` | 2745 | `bc52ea40e4f5272b242e58bdfed3b59df554c70cfb377d5641a0b7b2b5bbdb90` |
| `layout/pll/reports/20261211-165931-da9142e5/gen.loop_filter_resxhigh_w1_l2p53.json` | 2348 | `b3ddee17b94564c7c95463e4cac853f3a10536d2f81c5faa448c7fefc0d0a3d6` |
| `layout/pll/reports/20261211-165931-da9142e5/gen.loop_filter_resxhigh_w1_l5.json` | 2328 | `f80101bb078e41b423b89694d08bf3b3caf0fc4dec83dd1bfce0afcea265f422` |
| `layout/pll/reports/20261211-165931-da9142e5/gen.pfd_cp_nfet_w10_l0p15.json` | 2764 | `7daf5139113e3b9ad9abb3d53952a5d7ee1890898e875dc50e1410ab387a53ec` |
| `layout/pll/reports/20261211-165931-da9142e5/gen.pfd_cp_nfet_w10_l1.json` | 2367 | `407f044be48c4fe0720030fa1a9ea2cdd9b9233fe365a64a3e7d46a934738740` |
| `layout/pll/reports/20261211-165931-da9142e5/gen.pfd_cp_nfet_w1_l0p15_row0.json` | 6631 | `118e1cf75578cee44c927bb0e7b563568e59e523032fda5cef0d273714b3812f` |
| `layout/pll/reports/20261211-165931-da9142e5/gen.pfd_cp_nfet_w1_l0p15_row1.json` | 6631 | `c5fb287882dd1a8592f630f46c65912ea5d89e997e5d9102fe901d4bfe12bbd8` |
| `layout/pll/reports/20261211-165931-da9142e5/gen.pfd_cp_nfet_w1_l0p15_row2.json` | 6631 | `01eb931183796b2c476ffaa815b22554afe2cc0859fdd7570728a2b348f6c4bd` |
| `layout/pll/reports/20261211-165931-da9142e5/gen.pfd_cp_nfet_w1_l0p3.json` | 6129 | `1e28096489c3131d7e0cc658c7992f83795a7e710e3d468ad7de43f64776cb06` |
| `layout/pll/reports/20261211-165931-da9142e5/gen.pfd_cp_nfet_w1_l1.json` | 3147 | `1e982b42be89f077e1301ff1d7f042f0143ce23ba7b31410353773a5927feee0` |
| `layout/pll/reports/20261211-165931-da9142e5/gen.pfd_cp_nfet_w2_l1.json` | 3119 | `2e297713687a457c5dba3453f10cdd69a17f78efbfb6264eb037ec83cf09a0cb` |
| `layout/pll/reports/20261211-165931-da9142e5/gen.pfd_cp_pfet_w20_l0p15.json` | 2764 | `244e3949e7cdeb184c20ad76938ff6f910b7a87d1c847b92fe53be585c7bfb0a` |
| `layout/pll/reports/20261211-165931-da9142e5/gen.pfd_cp_pfet_w20_l1.json` | 2367 | `48a5056e32746219b37fbb60c8cc19e5cecea6e6f5e84c188da393cde1dfbe90` |
| `layout/pll/reports/20261211-165931-da9142e5/gen.pfd_cp_pfet_w2_l0p15_row0.json` | 6533 | `fdeefc0c8937b6bf29982f7a28706d321694da11c0415aabd56941812548b821` |
| `layout/pll/reports/20261211-165931-da9142e5/gen.pfd_cp_pfet_w2_l0p15_row1.json` | 6533 | `87334a6c56653cc70613149486d6d9cc929935a2b56b8db0574658a6e3e41a42` |
| `layout/pll/reports/20261211-165931-da9142e5/gen.pfd_cp_pfet_w2_l0p15_row2.json` | 6533 | `7264b7bf021e98fc1f873986928b6b91773734e5c140a70a106b88238ad91925` |
| `layout/pll/reports/20261211-165931-da9142e5/gen.pfd_cp_pfet_w2_l0p3.json` | 6085 | `3e0f6f36287b31b015ed5db7498e8531f2cac442941fc5beb6b1782fc19fde90` |
| `layout/pll/reports/20261211-165931-da9142e5/gen.pfd_cp_pfet_w2_l1.json` | 3117 | `ae21ec6cbedb5145dcf21caedb46ad5f98e7be550dfc4d3e235017a2dae17892` |
| `layout/pll/reports/20261211-165931-da9142e5/gen.pfd_cp_pfet_w4_l1.json` | 2373 | `d9b73b67902f0d64d0ad55e9a530873275a039a8b7f654e7d5edeaf07e4fdad5` |
| `layout/pll/reports/20261211-165931-da9142e5/gen.pfd_cp_resxhigh_w1_l300.json` | 2326 | `e32c94121051c54ca409ed898e214e8cbeef8c73bbf6604a2018a5bb8e2d384b` |
| `layout/pll/reports/20261211-165931-da9142e5/gen.vco_ring5_nfet_w2_l0p15.json` | 6545 | `4f618b8d68bf0a16035b96b2cf7e861135d78461e50342b4e94c9110bac14e65` |
| `layout/pll/reports/20261211-165931-da9142e5/gen.vco_ring5_nfet_w2_l0p5.json` | 6093 | `5b1ced14d1204dc5b51a28af8339843050a84baeb3beff856914a592fbc05184` |
| `layout/pll/reports/20261211-165931-da9142e5/gen.vco_ring5_nfet_w8_l0p15.json` | 2764 | `6782f573a70dec60278cd4c9cf644ca71a81f84187cc8ff2970ccd9fe5991535` |
| `layout/pll/reports/20261211-165931-da9142e5/gen.vco_ring5_pfet_w16_l0p15.json` | 2768 | `de01100a5307e7760bb6f0565cd6e12f2c42e2bd9e1564bc7f0750b789b8c9f7` |
| `layout/pll/reports/20261211-165931-da9142e5/gen.vco_ring5_pfet_w4_l0p15.json` | 6683 | `f3a081eee5b6ada2ff72579283e2979a6b1418264b62e4c18eb554d45dab74c2` |
| `layout/pll/reports/20261211-165931-da9142e5/gen.vco_ring5_pfet_w4_l0p5.json` | 6231 | `71ae99284f8e9587bf7965380fcd93c590822c8e3dd66cd3e1c3e90238b6ace2` |
| `layout/pll/reports/20261211-165931-da9142e5/loop_filter_XC1.gds` | 246 | `731c8bb91fde6a337fcc4be9ed3e7d67fb892b4c099f652895631924f8ac056f` |
| `layout/pll/reports/20261211-165931-da9142e5/loop_filter_XC2.gds` | 246 | `2f1064f7dc8d091776b7ef428fd3109d3f58a691c6c44072b099fff6d37fa06e` |
| `layout/pll/reports/20261211-165931-da9142e5/loop_filter_XC3.gds` | 246 | `d7a22ac46f7033965e16f567bd0e8f615c7c04e1d9b54ec3a2c6fca1ce43c5d1` |
| `layout/pll/reports/20261211-165931-da9142e5/loop_filter_resxhigh_w1_l2p53.gds` | 968 | `95a4eb1cd67ffb5d54c141e39173c297b3757f23bd9184726adc94819139080d` |
| `layout/pll/reports/20261211-165931-da9142e5/loop_filter_resxhigh_w1_l5.gds` | 956 | `931ae889a0c4264da4ec98f736da9838e9e5c90b14c2201c7ca9d6c80fa815a2` |
| `layout/pll/reports/20261211-165931-da9142e5/pfd_cp_nfet_w10_l0p15.gds` | 1072 | `6a9f8434fcbf7fa94b5dc422ebfaa9815878d79cbcaceae5a849dbcee4223444` |
| `layout/pll/reports/20261211-165931-da9142e5/pfd_cp_nfet_w10_l1.gds` | 1060 | `2565c88f37f226cbcba637215b31c672c5b15744da3969155933212d30a60135` |
| `layout/pll/reports/20261211-165931-da9142e5/pfd_cp_nfet_w1_l0p15_row0.gds` | 4924 | `422b1008bb7fc82b6686f4396aebe3986b164ed7fb5fb61a1d52b8eaaba51659` |
| `layout/pll/reports/20261211-165931-da9142e5/pfd_cp_nfet_w1_l0p15_row1.gds` | 4924 | `7bcb09f41b4bc099d03bad5e3bb5c9205963d89cbb73f5d04b7cb41362182109` |
| `layout/pll/reports/20261211-165931-da9142e5/pfd_cp_nfet_w1_l0p15_row2.gds` | 4924 | `a0332251a913a1a770c3ec9a7722590cc4f5c85cbd923bf455a98e11f8e55c73` |
| `layout/pll/reports/20261211-165931-da9142e5/pfd_cp_nfet_w1_l0p3.gds` | 4970 | `1d77458f72dd4460faeffd64e6b82314ab67de0635a8bff7543b71c0ef04a01e` |
| `layout/pll/reports/20261211-165931-da9142e5/pfd_cp_nfet_w1_l1.gds` | 1828 | `eb0e51dd78d8ca0bd8bbf4daf291035544faba09221683e8fa5d23a4cb195e89` |
| `layout/pll/reports/20261211-165931-da9142e5/pfd_cp_nfet_w2_l1.gds` | 1828 | `38f68239d1202d7ae0bb4f870b020ccecee92fc4580948360f1954d76479b6fc` |
| `layout/pll/reports/20261211-165931-da9142e5/pfd_cp_pfet_w20_l0p15.gds` | 1136 | `fa5e192ce95607d9b5dc21806e79b822d2bbf84d6b5aa5b1da1f9f2d98926c27` |
| `layout/pll/reports/20261211-165931-da9142e5/pfd_cp_pfet_w20_l1.gds` | 1124 | `d501ca65efa411c0d103cfa96d795af4caf94ce10395dd77439f57fc18b9588d` |
| `layout/pll/reports/20261211-165931-da9142e5/pfd_cp_pfet_w2_l0p15_row0.gds` | 4988 | `824ce43ea42eafec68a0627cd21efe3739bf131b126faf30272c1fe24160d880` |
| `layout/pll/reports/20261211-165931-da9142e5/pfd_cp_pfet_w2_l0p15_row1.gds` | 4988 | `901f10d40ba6454494aa597e6178aa06589c359b6e24101884b83864b4ee1b85` |
| `layout/pll/reports/20261211-165931-da9142e5/pfd_cp_pfet_w2_l0p15_row2.gds` | 4988 | `86d3514d1ee00a4b5dc51c2f7e7cf6743f5b8059530355947681bd907857a399` |
| `layout/pll/reports/20261211-165931-da9142e5/pfd_cp_pfet_w2_l0p3.gds` | 5034 | `393114482070d274ad12ed7165c31867f6e3678a56bc29de21427b275429fbb9` |
| `layout/pll/reports/20261211-165931-da9142e5/pfd_cp_pfet_w2_l1.gds` | 1892 | `c93181c6608571abaac9f2a5676a457f354e9bb5d1d3597e3eae11394efc0a67` |
| `layout/pll/reports/20261211-165931-da9142e5/pfd_cp_pfet_w4_l1.gds` | 1124 | `5cdaccd4742ba3c4bdd7430456ff098d3bec3158dd641b55627585a6c3716959` |
| `layout/pll/reports/20261211-165931-da9142e5/pfd_cp_resxhigh_w1_l300.gds` | 950 | `b09db95e3ec15ddf5832ccff56514e70924b9526bd3bee40c7247c150f0e490b` |
| `layout/pll/reports/20261211-165931-da9142e5/plan.json` | 64954 | `cc824189b6405f275e27332589c49a43ccb7309d528a9918669df989aa4d7fde` |
| `layout/pll/reports/20261211-165931-da9142e5/pll_clk_buf.extract.spice` | 597 | `70c4163365277f0aed2baf66f78fa9c46a6b744ca56affe5b1f3c051070dc60a` |
| `layout/pll/reports/20261211-165931-da9142e5/pll_clk_buf.gds` | 4634 | `6aece65b54dd2cc9ea59d5988cae69e354065b01174e1001b78edba0450d3104` |
| `layout/pll/reports/20261211-165931-da9142e5/pll_divider_intN.extract.spice` | 90218 | `613c7e7a3be1628bc7d0577ad7fb1f499a55f4c0d2c50dfc681834d812488cfa` |
| `layout/pll/reports/20261211-165931-da9142e5/pll_divider_intN.gds` | 358788 | `8ea52579e59987fb50a43db40949cc924de67f39c34173794324abbd705774c0` |
| `layout/pll/reports/20261211-165931-da9142e5/pll_loop_filter.extract.spice` | 606 | `16fa5164e7e5d653f75ee2927d2efedb8a184a87f197776285bb43cbe4e4298d` |
| `layout/pll/reports/20261211-165931-da9142e5/pll_loop_filter.gds` | 2886 | `1833a51401427391eaa0a155aa9e112fafe7d809012cc59b910849f40180868a` |
| `layout/pll/reports/20261211-165931-da9142e5/pll_pfd_cp.extract.spice` | 7537 | `ce6dbe1cab557300ac8d85042d3971ed5b84c46fafc717458c47c4500e770c13` |
| `layout/pll/reports/20261211-165931-da9142e5/pll_pfd_cp.gds` | 52276 | `fb7631d79808c869ae20a185c35fc42830e4a9b455003ab2a960fc2115426460` |
| `layout/pll/reports/20261211-165931-da9142e5/pll_top.gds` | 441256 | `a8534378565da71bfde05f138e6582d1a9a2d5f27bb350e34cfae055c2d39662` |
| `layout/pll/reports/20261211-165931-da9142e5/pll_top.spice` | 103809 | `5daa4954b9ee31982c8c15209af7663385b0d6452b92a225d7a7b7a82c5e5050` |
| `layout/pll/reports/20261211-165931-da9142e5/pll_vco_ring5.extract.spice` | 3268 | `ed19cd467cd7e1794cf1a6c99603789e66f4616db26637844259eda04ad23feb` |
| `layout/pll/reports/20261211-165931-da9142e5/pll_vco_ring5.gds` | 22560 | `967fbc29e519cc494e719c539eb054b090a3883aa1d34e656e129c37b6133ac8` |
| `layout/pll/reports/20261211-165931-da9142e5/render.json` | 8108 | `fa9ab14dc085db96430570be3dfdf408c241ae226c7760e60865535fa31c1583` |
| `layout/pll/reports/20261211-165931-da9142e5/renders/overview.png` | 40676 | `bc183c89be7f5d5b34be70cd60a00a50fa12a83277b18f0b7286adade9d50962` |
| `layout/pll/reports/20261211-165931-da9142e5/report.md` | 112 | `c775f93c723be846c171241e67d8dd7091e3286248cf0b77e101a9d0984fc10a` |
| `layout/pll/reports/20261211-165931-da9142e5/route-spot-check/build.json` | 41778 | `ec5130f3628d50110f7d313232e6af639d2f4e70b0dc5335b8718801bba8b1fb` |
| `layout/pll/reports/20261211-165931-da9142e5/route-spot-check/compose.clk_buf.request.json` | 23344 | `19f1b25025a4449cecd219a82cc6b23b21fc2a74aabd5a3fc2779810c6d16847` |
| `layout/pll/reports/20261211-165931-da9142e5/route-spot-check/compose.clk_buf.response.json` | 25937 | `906468f77b7141c9e0af97d2a85145fdfef1e44f0c8c2428df35abc7a3cbbaf4` |
| `layout/pll/reports/20261211-165931-da9142e5/route-spot-check/compose.divider_intN.request.json` | 22433 | `19a511f5917115d18cd2283bec9c23c2897ad2f93fd57c48e0e2ada00cc86ef5` |
| `layout/pll/reports/20261211-165931-da9142e5/route-spot-check/compose.divider_intN.response.json` | 29742 | `18f886c8d576ea5ed73c5fcffbffa3e3941dea6280dc741d267e0021292af473` |
| `layout/pll/reports/20261211-165931-da9142e5/route-spot-check/compose.loop_filter.request.json` | 12535 | `f118c4b9942465e289b6f33f11d01df85d3307ee3f1ca7378429a58dec3f059e` |
| `layout/pll/reports/20261211-165931-da9142e5/route-spot-check/compose.loop_filter.response.json` | 13626 | `c723609a03e0d59d91d2ea37a0696f6952e7ec37f8928821692a82d9492dea42` |
| `layout/pll/reports/20261211-165931-da9142e5/route-spot-check/compose.pfd_cp.request.json` | 150810 | `45e1dd9400f8a0d9e06982553db55cd09fe024a025fed20da9d81194da65029e` |
| `layout/pll/reports/20261211-165931-da9142e5/route-spot-check/compose.pfd_cp.response.json` | 283648 | `93706e8ab9d63ebd9b7aa6395b8f5c6cbeda8bf307d133722ede67c7e4eac337` |
| `layout/pll/reports/20261211-165931-da9142e5/route-spot-check/compose.top.request.json` | 535371 | `1e095106fb9cbcc5f56361e5ecadc87b7122d1be055cd780ff60732804c45cc5` |
| `layout/pll/reports/20261211-165931-da9142e5/route-spot-check/compose.top.response.json` | 19158 | `b040e2ed8d6079f393a77f5b4cbd05c2bdc391ffeb163c25be758dbba6d09dfa` |
| `layout/pll/reports/20261211-165931-da9142e5/route-spot-check/compose.vco_ring5.request.json` | 60925 | `1b92396de3abd5d78ede810639c753bec0a3fe0f85e54d673f2b6530ebf9269c` |
| `layout/pll/reports/20261211-165931-da9142e5/route-spot-check/compose.vco_ring5.response.json` | 104176 | `4281f48a4226b4d756443258295688ba9a45ae66e146f886f1af8b7be2f1e6ee` |
| `layout/pll/reports/20261211-165931-da9142e5/route-spot-check/drc.json` | 20528 | `fd721d625f418fce0c49029700115cbd103c2566a211db07cb80eea929cdfeb2` |
| `layout/pll/reports/20261211-165931-da9142e5/route-spot-check/extract.json` | 623614 | `8eeab604af99d380371964bad4a4851bf159929e16e46d57d6b6c60eb4d02855` |
| `layout/pll/reports/20261211-165931-da9142e5/route-spot-check/gen.clk_buf_nfet_w12_l0p15.json` | 3818 | `06ea9085eef73943d66b785dc5f6b77615cd199abce9203f82d27e11dd57beee` |
| `layout/pll/reports/20261211-165931-da9142e5/route-spot-check/gen.clk_buf_nfet_w1_l0p15.json` | 3826 | `27b833bcdda7b6f736adea7bcea34582008bb3844392801238f43d6b4fd40b9c` |
| `layout/pll/reports/20261211-165931-da9142e5/route-spot-check/gen.clk_buf_pfet_w24_l0p15.json` | 3829 | `a033b7331f0e04435af1a32952284986fb64f35d7a130d54da0ba028113032e3` |
| `layout/pll/reports/20261211-165931-da9142e5/route-spot-check/gen.clk_buf_pfet_w2_l0p15.json` | 3808 | `ba7e620f97e8e8040a46de129a12f1bdd7fcce9723c0e1103b0908204787938a` |
| `layout/pll/reports/20261211-165931-da9142e5/route-spot-check/gen.loop_filter_resxhigh_w1_l2p53.json` | 2348 | `b3ddee17b94564c7c95463e4cac853f3a10536d2f81c5faa448c7fefc0d0a3d6` |
| `layout/pll/reports/20261211-165931-da9142e5/route-spot-check/gen.loop_filter_resxhigh_w1_l5.json` | 2328 | `f80101bb078e41b423b89694d08bf3b3caf0fc4dec83dd1bfce0afcea265f422` |
| `layout/pll/reports/20261211-165931-da9142e5/route-spot-check/gen.pfd_cp_nfet_w10_l0p15.json` | 3816 | `feb96a8bfe2421a84333c17f894616c956b6e2efac82a17974ea3f17a4f2430b` |
| `layout/pll/reports/20261211-165931-da9142e5/route-spot-check/gen.pfd_cp_nfet_w10_l1.json` | 3419 | `0117ecab41d190c39032bcce53e5526305f862a282b0e844311d1c9ee7d0106f` |
| `layout/pll/reports/20261211-165931-da9142e5/route-spot-check/gen.pfd_cp_nfet_w1_l0p15_row0.json` | 8101 | `155a68534e3540512bc8b8a334a27f69e847193b1928becf11fe057ea4ff9b0a` |
| `layout/pll/reports/20261211-165931-da9142e5/route-spot-check/gen.pfd_cp_nfet_w1_l0p15_row1.json` | 8101 | `96c7dbbc5e7589253268f513d2c67c0ebcb83abc2d17d30df5b54ee8d7421609` |
| `layout/pll/reports/20261211-165931-da9142e5/route-spot-check/gen.pfd_cp_nfet_w1_l0p15_row2.json` | 8101 | `8842b6f1817667fedbe040932763749260eb512b8c27b612a8f40311ba57df04` |
| `layout/pll/reports/20261211-165931-da9142e5/route-spot-check/gen.pfd_cp_nfet_w1_l0p3.json` | 7491 | `1cb3f13195e741d34417566e93b36a6d117c748df43fc1aee9d9acaa4b915472` |
| `layout/pll/reports/20261211-165931-da9142e5/route-spot-check/gen.pfd_cp_nfet_w1_l1.json` | 4280 | `65b3872e9cfc2fd803fb33b3cf23785c5bf5f3869e2e93e09cee54431cde9f59` |
| `layout/pll/reports/20261211-165931-da9142e5/route-spot-check/gen.pfd_cp_nfet_w2_l1.json` | 4252 | `84dafb8cbbc4edb03956267cd66759b5b24b4d0065f9cbd27edfb9de3c6afc3a` |
| `layout/pll/reports/20261211-165931-da9142e5/route-spot-check/gen.pfd_cp_pfet_w20_l0p15.json` | 3827 | `297097cf4f174560f11a593fb0ed85dce14e114954e851428cc864db46033b4d` |
| `layout/pll/reports/20261211-165931-da9142e5/route-spot-check/gen.pfd_cp_pfet_w20_l1.json` | 3430 | `8a8274356be2f7f88a58a48a7653dd09b5834a154497e7827a44da34e1f4ba2e` |
| `layout/pll/reports/20261211-165931-da9142e5/route-spot-check/gen.pfd_cp_pfet_w2_l0p15_row0.json` | 8013 | `dc0ff1e908a842f9e39bdbb4538d6c31727deabc1b72708c0ba233abd02e7f71` |
| `layout/pll/reports/20261211-165931-da9142e5/route-spot-check/gen.pfd_cp_pfet_w2_l0p15_row1.json` | 8013 | `083d482fdd7f7bc63567d09fc68a659f6fc1499869b8e945a620060dcd66e29d` |
| `layout/pll/reports/20261211-165931-da9142e5/route-spot-check/gen.pfd_cp_pfet_w2_l0p15_row2.json` | 8013 | `7d811146058c366b8ca49567c340ab04ef0062d5f4c59ba96dfcc5327afacf38` |
| `layout/pll/reports/20261211-165931-da9142e5/route-spot-check/gen.pfd_cp_pfet_w2_l0p3.json` | 7405 | `b95628f27eb91887ed81b10ddd130fc099d4dab3ca448b03b02797fa7fd455b7` |
| `layout/pll/reports/20261211-165931-da9142e5/route-spot-check/gen.pfd_cp_pfet_w2_l1.json` | 4262 | `86f5641861cfe3e5ee5f967cfa51f63af7996ae55728f938c6083aaa7fe4b49d` |
| `layout/pll/reports/20261211-165931-da9142e5/route-spot-check/gen.pfd_cp_pfet_w4_l1.json` | 3421 | `c43bc98c34a5773a562e3a462efdb265e9c7dc5840bd46f5fc89554de473b2ca` |
| `layout/pll/reports/20261211-165931-da9142e5/route-spot-check/gen.pfd_cp_resxhigh_w1_l300.json` | 2326 | `e32c94121051c54ca409ed898e214e8cbeef8c73bbf6604a2018a5bb8e2d384b` |
| `layout/pll/reports/20261211-165931-da9142e5/route-spot-check/gen.vco_ring5_nfet_w2_l0p15.json` | 7742 | `6ab00a6dd3eb8c61fc643b888f981df6901f6d7e536404392d47f7f8032e2b05` |
| `layout/pll/reports/20261211-165931-da9142e5/route-spot-check/gen.vco_ring5_nfet_w2_l0p5.json` | 7332 | `d019456a2638aa6a36830cf6a232ca69f450ec833b6ec84392752e44f0c8de51` |
| `layout/pll/reports/20261211-165931-da9142e5/route-spot-check/gen.vco_ring5_nfet_w8_l0p15.json` | 3816 | `1ee00e29ee0f4c871f0b75fab5ad8ede1abd0563bc77f4f9f66bc7ec7661c8f3` |
| `layout/pll/reports/20261211-165931-da9142e5/route-spot-check/gen.vco_ring5_pfet_w16_l0p15.json` | 3829 | `dbbe7ee348f24905ca3ea69f5433ca7653a3569697bd78f1f6e4424c08668c96` |
| `layout/pll/reports/20261211-165931-da9142e5/route-spot-check/gen.vco_ring5_pfet_w4_l0p15.json` | 7758 | `be4abf85ee61b729b8c44bbdb0ceb5115ab7fd22f9b09730ac4f05de40999cbd` |
| `layout/pll/reports/20261211-165931-da9142e5/route-spot-check/gen.vco_ring5_pfet_w4_l0p5.json` | 7360 | `8a4eeedec2e178f15b1a3ed33f81cd7df8c6a3e0d3207360d9a989524fb0db6e` |
| `layout/pll/reports/20261211-165931-da9142e5/route-spot-check/lvs.json` | 1069737 | `e9acaa5e44d8790c8891887032853db29bdf364441a3b1a23af4ab4927469840` |
| `layout/pll/reports/20261211-165931-da9142e5/route-spot-check/lvs.libcell.sky130_fd_sc_hd__and2_2.json` | 10951 | `36c65f99b9a428afe772d109375b9fdf38f88392e2c1d7e0ffd2d67c04eee01d` |
| `layout/pll/reports/20261211-165931-da9142e5/route-spot-check/lvs.libcell.sky130_fd_sc_hd__and2_2.request.json` | 591 | `60e378735eac5da2f5c99ec2f7369cb37872d2317a94e388f8fd75790dc66242` |
| `layout/pll/reports/20261211-165931-da9142e5/route-spot-check/lvs.libcell.sky130_fd_sc_hd__and3_2.json` | 11426 | `a7043c52dc56a7f8eb6519bf50bb8d016ee12d94e30124ae4fa19589aad5fc1a` |
| `layout/pll/reports/20261211-165931-da9142e5/route-spot-check/lvs.libcell.sky130_fd_sc_hd__and3_2.request.json` | 591 | `b0bc1ec01fdfef832fd8c6853624540cf6e43f6fb6c460f57ec4ea0b6c994e91` |
| `layout/pll/reports/20261211-165931-da9142e5/route-spot-check/lvs.libcell.sky130_fd_sc_hd__and4_2.json` | 11917 | `2538a149ba9bcf4c63128bfb6948af18c177ab79b3516b5fb5ee1095c8379d1b` |
| `layout/pll/reports/20261211-165931-da9142e5/route-spot-check/lvs.libcell.sky130_fd_sc_hd__and4_2.request.json` | 591 | `d70354a58178f64dab7d91b09066b7fc592344e03580df3364f013195d78a79b` |
| `layout/pll/reports/20261211-165931-da9142e5/route-spot-check/lvs.libcell.sky130_fd_sc_hd__dfrtp_2.json` | 14401 | `e56a6335d82ed7fb7daa837a4cf066878798a491088147c7ef3dca6c627b0976` |
| `layout/pll/reports/20261211-165931-da9142e5/route-spot-check/lvs.libcell.sky130_fd_sc_hd__dfrtp_2.request.json` | 593 | `2602b71d00373d91e1c1567f8406f37d6d9652aed960df4e4fe8f7691478caa4` |
| `layout/pll/reports/20261211-165931-da9142e5/route-spot-check/lvs.libcell.sky130_fd_sc_hd__dfxtp_2.json` | 13600 | `f63dcb96b63c747c340eed40062a55275806c7f661f958cc34fdc995e24008ea` |
| `layout/pll/reports/20261211-165931-da9142e5/route-spot-check/lvs.libcell.sky130_fd_sc_hd__dfxtp_2.request.json` | 593 | `96c95369fa344161a40bf919374ece5b779013b236dad6245593e546110ee42e` |
| `layout/pll/reports/20261211-165931-da9142e5/route-spot-check/lvs.libcell.sky130_fd_sc_hd__inv_2.json` | 10206 | `62c6765659fbdfa422379d6b00a929168bfc0aca35a5e6517d8d8074257550ac` |
| `layout/pll/reports/20261211-165931-da9142e5/route-spot-check/lvs.libcell.sky130_fd_sc_hd__inv_2.request.json` | 589 | `d7667386abef09f2c6eddf3d419c130d5e4ed97f87c58d35fba1f8a45412f4c1` |
| `layout/pll/reports/20261211-165931-da9142e5/route-spot-check/lvs.libcell.sky130_fd_sc_hd__mux2_2.json` | 12227 | `60b3270b7966196e6fad307919b7116facb89bc503b9b11ad076005ba820afb4` |
| `layout/pll/reports/20261211-165931-da9142e5/route-spot-check/lvs.libcell.sky130_fd_sc_hd__mux2_2.request.json` | 591 | `abcbd4b39ef5e8883e80d35f3331a901160468cfc67b08b9312c84f389d57e55` |
| `layout/pll/reports/20261211-165931-da9142e5/route-spot-check/lvs.libcell.sky130_fd_sc_hd__nor2_2.json` | 10676 | `fe1bf4ce2b3702874ad2fd2f8dad3b6ae89fbaa8cf9617aaab434e44f40b5b99` |
| `layout/pll/reports/20261211-165931-da9142e5/route-spot-check/lvs.libcell.sky130_fd_sc_hd__nor2_2.request.json` | 591 | `c869d716f14f09957bf5ab862927bda6c095757b052f2bcd92c7c28d0098db84` |
| `layout/pll/reports/20261211-165931-da9142e5/route-spot-check/lvs.libcell.sky130_fd_sc_hd__nor3_2.json` | 11152 | `17c6ba57448e057baa06a64e9ae8c062b6e30373e6c280917d200d52c71d9790` |
| `layout/pll/reports/20261211-165931-da9142e5/route-spot-check/lvs.libcell.sky130_fd_sc_hd__nor3_2.request.json` | 591 | `2c29c38ecebb054d70ceba90a890439e9d51e942dfd1ae80e4db407185403984` |
| `layout/pll/reports/20261211-165931-da9142e5/route-spot-check/lvs.libcell.sky130_fd_sc_hd__nor4_2.json` | 11642 | `83d1f75f129a98d9cf988f5e84516796e7696493ba1edeb61ab5c227e4fd6366` |
| `layout/pll/reports/20261211-165931-da9142e5/route-spot-check/lvs.libcell.sky130_fd_sc_hd__nor4_2.request.json` | 591 | `b5bd252cf55caf37d8da5844b5506fadff7552854015535975ac5e92a1d5faed` |
| `layout/pll/reports/20261211-165931-da9142e5/route-spot-check/lvs.libcell.sky130_fd_sc_hd__xnor2_2.json` | 11551 | `30194b047aad581c846c4fbc742330f941780d6b1aa27aa7adce4494bbce11b9` |
| `layout/pll/reports/20261211-165931-da9142e5/route-spot-check/lvs.libcell.sky130_fd_sc_hd__xnor2_2.request.json` | 593 | `134f11631f3e749864540071b773342b0420203eca25d968d2d54c9d14d5aeba` |
| `layout/pll/reports/20261211-165931-da9142e5/route-spot-check/lvs.libcell.sky130_fd_sc_hd__xor2_2.json` | 11542 | `b0d1d5e42fc32a3588e0dd1b7e51ec4743b6e27494486197860638a03ef440de` |
| `layout/pll/reports/20261211-165931-da9142e5/route-spot-check/lvs.libcell.sky130_fd_sc_hd__xor2_2.request.json` | 591 | `7a3331176caee053917964033b249b29d755d354524d66f7abbe59a75dda69c3` |
| `layout/pll/reports/20261211-165931-da9142e5/route-spot-check/lvs.request.json` | 506 | `7cc4b3c97a61aa86ae2f79ef0c7aebe790a130729ddd9db782b9f41914e098a9` |
| `layout/pll/reports/20261211-165931-da9142e5/route-spot-check/pll_top.spice` | 103049 | `4407011d8d6834397c882320067c17892fc3de6e15655bb3a2a26b302b80f756` |
| `layout/pll/reports/20261211-165931-da9142e5/route-spot-check/reference.device_map.json` | 138 | `6fee2a4fa81b13cf35c645967a72a9912e04fd51293eae36295cb7000ec51ee3` |
| `layout/pll/reports/20261211-165931-da9142e5/route-spot-check/reference.spice` | 31213 | `67755e725d399066c1a6f956e45d05c8f351cfeab5c082c385f6aa178a57adda` |
| `layout/pll/reports/20261211-165931-da9142e5/vco_ring5_nfet_w2_l0p15.gds` | 4982 | `b6e3481249f6ae1106cebb44ff5fe90ca60e0c01ae0c6e2b300d35161314d01f` |
| `layout/pll/reports/20261211-165931-da9142e5/vco_ring5_nfet_w2_l0p5.gds` | 4976 | `04107e3e2f992d22b79498c634a86d16dd118956afc127a0c836e93bdf4d7875` |
| `layout/pll/reports/20261211-165931-da9142e5/vco_ring5_nfet_w8_l0p15.gds` | 1078 | `e398c9c32b0af6d5a3a5a7c5d8215550a24eb5befdaeb38d642949ca4e55327d` |
| `layout/pll/reports/20261211-165931-da9142e5/vco_ring5_pfet_w16_l0p15.gds` | 1142 | `779dd355eedb7c03183423cdb55b537b95815bf57f69a25b62bb83500eb83d37` |
| `layout/pll/reports/20261211-165931-da9142e5/vco_ring5_pfet_w4_l0p15.gds` | 5046 | `0fa058d78e0cb2e1431eb677fbf3f705b0b6f5f13eef16ad53e0a94e29d79fea` |
| `layout/pll/reports/20261211-165931-da9142e5/vco_ring5_pfet_w4_l0p5.gds` | 5040 | `c52898509f8decaafafd1fe0769245d206626b0334c71788c3962d59919e2979` |
