# PLL layout record: 20261211-185726-5968b20e

Device-level layout of the closed-loop PLL schematic (`design/top/netlist/top.spice`), drawn by `layout/bin/run-pll-layout-flow.sh` (issue #16). Read this file first; everything else in this directory is the raw `klt` evidence it summarises.

- **Spec row(s)**: none -- none. This flow draws a device-level, *unrouted* floorplan of design/top/netlist/top.spice and checks it against the schematic's own device set (issue #16) -- every record it mints says so itself under 'What this layout is not': no simulation is run from the layout, so it makes no claim against any spec/target-spec.md row. Area (row 18) is deliberately NOT cited: the placed sizes this record reports are an unrouted floorplan's extent, not a block area, and reporting them against a row whose target is 'a budget, not a result' would read as evidence toward an area number this flow cannot yet support. Revisit this declaration when routing closes (issue #18) and an area result becomes meaningful.
- **Supersedes**: `20261211-165931-da9142e5` (the newest record when this one was minted; it is kept unedited)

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

The same build was re-run with `klt gen-compose`'s router enabled (`route-spot-check/`). Of 65 nets declared inside the blocks it drew 13 in full and 15 in part, leaving 37 with no geometry at all -- 226 of 493 two-pin legs drawn across the blocks and the top level. The router declined the rest, with its own reason per leg:

| Why a leg was not drawn | Legs |
| --- | --- |
| would cross an already-drawn route (the router's own route-vs-route collision check, klayout-tools#1057) | 177 |
| other | 62 |
| would come closer to an already-drawn route than the resolved deck's own same-layer minimum spacing (the router's spacing-aware collision check, new at `klayout-tools==0.6.0` -- it is why the routed spot-check's own DRC no longer reports `met1.space.1`) | 27 |
| would enter a block on the side its port does not face (the router's own-block approach rule: a leg may reach a port only from the direction the port faces, and a composed block exposes one port per net) | 1 |

(12 of these legs are the top level's inter-block legs -- see the top-level connectivity section below for the declared nets and the per-block terminals.)

**No drawn short:** 0 unexplained multi-label nodes. The extracted netlist carries 11 declared multi-label alias node(s) where a schematic net meets a block terminal or standard-cell library pin label on the same electrical node (`A|NSEL0`, `A|NSEL4`, `A|NSEL5`, `B|NSEL1`, `CLK|CLKIN|VCOCLK`, `C|NSEL2`, `DIV|FBCLK|Q`, `D|NSEL3`, `GND|VGND`, `RESETB|RESET_B`, `VDD|VPWR`), each verified against the schematic's declared port mapping (no two distinct schematic nets merged). The shipped stream is still the unrouted one because most block-internal nets remain undrawn (see the table above), not because the drawn ones are wrong.

Its DRC reports 0 violations ({}) against 0 for the unrouted build, and its extraction finds 502 nets against 638 for the unrouted build. Most of that difference is the routing doing its job -- each drawn leg merges two device pads that the unrouted stream counts as two separate nets -- which is why the multi-label node count above, not the net-count delta, is what identifies a short.

Per-block routing outcome from the spot-check:

| Block | Declared nets | Fully routed | Not fully routed |
| --- | --- | --- | --- |
| `pfd_cp` | 35 | 4 | 31 |
| `loop_filter` | 4 | 1 | 3 |
| `vco_ring5` | 21 | 5 | 16 |
| `divider_intN` | 0 | 0 | 0 |
| `clk_buf` | 5 | 3 | 2 |

(The spot-check's own GDS streams are deleted by the flow after its DRC/extract run -- the JSON envelopes are the evidence, and `run-pll-layout-flow.sh` regenerates the streams on demand.)

### LVS (spot-check)

`klt lvs` compared the spot-check's routed `pll_top` against the authored schematic (`reference.spice`: the same netlist `pll_layout.py` derives the plan from, with its top level's `.subckt`/`.ends` uncommented so `klt lvs`'s SPICE reader recognises it and -- issue #18 -- the standard-cell library's definitions of every cell the schematic instantiates appended, their SI-scaled sizes re-expressed in the micrometres the library means; `reference.device_map.json` names the library's device wrappers the pinned deck does not know). Both sides flattened first, since this flow's composed block names (`pll_pfd_cp`, ...) differ from the schematic's own subcircuit names (`pfd_cp`, ...) and `klt lvs` does not resolve that across un-flattened circuit boundaries; `options.combine_devices` on, so the parallel devices both sides draw are folded before the compare.

**Status: `mismatch`, 1856 mismatches** -- nets 4/310 reference nets matched (502 in the layout), devices 21/579 reference devices matched (579 in the layout).

| Mismatch category | Count |
| --- | --- |
| `device.unmatched` | 1100 |
| `net.split` | 471 |
| `net.merged` | 279 |
| `device.geometry_not_compared` | 2 |
| `device.placeholder_value` | 2 |
| `topology` | 1 |
| `topology.flattened` | 1 |

**Supplies: `net.supply_fragmented` reports 0.** Each supply reads back as one node across every block.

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

This is the expected shape of the result, not a surprise: only 226 of 493 two-pin legs are drawn (see the table above), so almost every reference net and device is structurally unreachable from the layout side. `klt lvs` is run and its result recorded in full precisely so that claim rests on the tool's own comparison rather than on this record's own leg-reason tally -- per this repo's CLAUDE.md, a miss is recorded as a miss, never rounded up to "clean." What still stands between this and a clean compare is named below, per block and at the top level: the per-block routing residual, and the divider block's internal wiring.

### Top-level connectivity (issue #18)

Each block's `gen-compose` request promotes its terminals to ports of the composed cell (`pins[]`), and the top-level composition consumes those responses as nested blocks and declares the schematic's own inter-block wiring between the promoted ports (from `plan.json`'s `top_wiring`). Terminals per block:

| Block | Terminals | Promoted to a composed port | Not exposed |
| --- | --- | --- | --- |
| `pfd_cp` | 5 | `VDD`, `GND`, `REF`, `DIV`, `CP` | -- |
| `loop_filter` | 3 | `CP`, `GND`, `VCTRL` | -- |
| `vco_ring5` | 4 | `VDD`, `GND`, `VCTRL`, `CLK` | -- |
| `divider_intN` | 11 | `VDD`, `GND`, `CLK`, `RESETB`, `NSEL0`, `NSEL1`, `NSEL2`, `NSEL3`, `NSEL4`, `NSEL5`, `FBCLK` | -- |
| `clk_buf` | 4 | `VDD`, `GND`, `CLKIN`, `CLKOUT` | -- |

The `top-supply-plane` lever routes `VDD` on `metal5`, above every plane a block routes on, so an inter-block backbone meets block-internal metal only through its own via ladder; it pins `GND` to the base plane `metal2` instead, because a promoted pin drawn on a plate above the metal stack cannot be landed on from above. On the blocks' own supply plane the same legs composed `routed: true` straight through a block's other-supply metal (klayout-tools#9621).

The top level declared 6 net(s) between blocks -- `VDD`, `GND`, `FBCLK`, `CP`, `VCTRL`, `VCOCLK` -- and drew 12 of 12 legs (`VDD`, `GND`, `FBCLK`, `CP`, `VCTRL`, `VCOCLK` in full). The chip's own terminals promoted to `pll_top` pins: `VDD`, `GND`, `REF`, `RESETB`, `NSEL0`, `NSEL1`, `NSEL2`, `NSEL3`, `NSEL4`, `NSEL5`. 

All declared inter-block legs are drawn across the blocks; the remaining LVS mismatches are inside the blocks.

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

- Record ID: `20261211-185726-5968b20e`
- Schematic netlist: `design/top/netlist/top.spice`
- `klt` version: `klt 0.10.1.dev1521+g615fc69ac98d` (see `layout/requirements.txt`)
- KLayout engine version: `0.30.14`
- PDK: `sky130A`, `open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`
- PDK pin cross-check: compare `version` above against `sim/pdk.json`'s `open_pdks_commit` -- this flow does not itself enforce the pin (unlike `sim/harness/pdk.py`), so a mismatch here is a manual reproducibility note, not a hard failure.
- Repo state: `5968b20ede132be17bd35035c173dd632a1354ce` on `feature/issue-18`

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

The raw bytes of this run are in the fleet artifact store, not in git (DR-012). Manifest: `manifests/artifacts/layout-pll-20261211-185726-5968b20e.manifest.json` (178 objects, 11662432 B). Paths cited above are the manifest `name`s. Pinned harness boilerplate (`.spiceinit`, the exact `lvs.request.json` bytes in `PINNED_BOILERPLATE`) is omitted by rule (DR-014, DR-015). Check them against the store, or fetch one hash-verified, with:

```
klt artifact verify manifests/artifacts/layout-pll-20261211-185726-5968b20e.manifest.json
klt artifact get manifests/artifacts/layout-pll-20261211-185726-5968b20e.manifest.json#<name> -o <out>
```

| name | size (B) | sha256 |
|---|---:|---|
| `layout/pll/reports/20261211-185726-5968b20e/build.json` | 3163 | `2ea2abdfd789684d5ddca3ca2b6b6edd796a2acf98584cade26898c2a6f23d55` |
| `layout/pll/reports/20261211-185726-5968b20e/cells.divider_intN.json` | 17764 | `6052bec07a716a0320720e42fe99f885806716292d77af603e2a51fa76083ff2` |
| `layout/pll/reports/20261211-185726-5968b20e/cells.top.json` | 46091 | `5c3ea574066dcd5954c7b6f36ad84567fc4be727a21390583ef42f9725c3888c` |
| `layout/pll/reports/20261211-185726-5968b20e/clk_buf_nfet_w12_l0p15.gds` | 1072 | `219c4c9e3f3e17bbd70702f63f2d0a4b3b41c67986673f1fb983a22fe94caeea` |
| `layout/pll/reports/20261211-185726-5968b20e/clk_buf_nfet_w1_l0p15.gds` | 1072 | `a3cbb0313b377235a0d637a6493f286c1f0f462beb5d79c7893bbd2183be3675` |
| `layout/pll/reports/20261211-185726-5968b20e/clk_buf_pfet_w24_l0p15.gds` | 1136 | `eb92416392628d78bacbd23273c1b0b918a0e057269413c046c4317b52326e92` |
| `layout/pll/reports/20261211-185726-5968b20e/clk_buf_pfet_w2_l0p15.gds` | 1136 | `1be9fee71d4cd7da023a6d9aee617de3f00d7f3339c96a3c6463f40a31b98b48` |
| `layout/pll/reports/20261211-185726-5968b20e/compose.clk_buf.request.json` | 14016 | `8c0992d2f1c941f4f340e8d63677f49b3d9595de8f60e4907451cc3ccbc5d3ba` |
| `layout/pll/reports/20261211-185726-5968b20e/compose.clk_buf.response.json` | 4064 | `75ddb231a5b83c2ade9174a1c1109c900470d1bc799f8291148f205a3fe094a9` |
| `layout/pll/reports/20261211-185726-5968b20e/compose.divider_intN.request.json` | 22307 | `8210647372760024d43bd659506a2d81bb586b40302125e1c30522d0efe4fc0c` |
| `layout/pll/reports/20261211-185726-5968b20e/compose.divider_intN.response.json` | 29545 | `79f6ed826576d9beff909b162e29427dbd7b40e202abe20d20130b1064f6eadf` |
| `layout/pll/reports/20261211-185726-5968b20e/compose.loop_filter.request.json` | 10767 | `6dd313991fa78f2eb8ee9ad05c29774172971c7fa21b6aa38cef90254a147b48` |
| `layout/pll/reports/20261211-185726-5968b20e/compose.loop_filter.response.json` | 4600 | `a8a380b8caf9b421ebc8e03ee0991a2fe0190c709dbece36a41c905a00355307` |
| `layout/pll/reports/20261211-185726-5968b20e/compose.pfd_cp.request.json` | 97651 | `0c1c9c89d59e3152213ac7b10e38a2d92edb08b9e4e960841eb299946c428e9e` |
| `layout/pll/reports/20261211-185726-5968b20e/compose.pfd_cp.response.json` | 13049 | `97d92a9548611ef1ab8147fa15a238458d402e532e343b85edcd4725b4b0a18f` |
| `layout/pll/reports/20261211-185726-5968b20e/compose.top.request.json` | 2443 | `44557556998e4f12fcfbfb0f810d8d03f99007e3e30cff30507ffd790c098459` |
| `layout/pll/reports/20261211-185726-5968b20e/compose.top.response.json` | 4205 | `a25961dfa539e58c4f7c0ceb0b72f57d5ab13d3b35d7cb711f2e47559eaaacef` |
| `layout/pll/reports/20261211-185726-5968b20e/compose.vco_ring5.request.json` | 40094 | `1974a243a2da2633b11ece1beacab07fab0fa141b51cc2dc1c048427322db216` |
| `layout/pll/reports/20261211-185726-5968b20e/compose.vco_ring5.response.json` | 5581 | `8c8d9647fe8d05c1d7a8ee7753d1b8e63788fe11d197f2e16abdab6de23ae888` |
| `layout/pll/reports/20261211-185726-5968b20e/draw.loop_filter_XC1.json` | 1056 | `6b5d91607410aac0b536084c503c1955335506bcfa9f9c2173dd205e02ee51cb` |
| `layout/pll/reports/20261211-185726-5968b20e/draw.loop_filter_XC1.params.json` | 309 | `1c4f2d3c0c92fee86eaab21bf234a5251a8102d92b88e718e24cdc7033908a90` |
| `layout/pll/reports/20261211-185726-5968b20e/draw.loop_filter_XC2.json` | 1024 | `a0eaf377848683572f2bd9da902a1e2191fcd71f0f1e00d91f52183acff6fd2b` |
| `layout/pll/reports/20261211-185726-5968b20e/draw.loop_filter_XC2.params.json` | 305 | `f9914a5f3e0ed6e2ea20e33d1ae7017f77f991e32013384a3d758763740f5f78` |
| `layout/pll/reports/20261211-185726-5968b20e/draw.loop_filter_XC3.json` | 1024 | `6fc64cbe93948172ad2f1a76b80b73f75b195a8215bbc1556180bed490cafe8d` |
| `layout/pll/reports/20261211-185726-5968b20e/draw.loop_filter_XC3.params.json` | 305 | `b5644856b66a0ffd18b82842020ebd552f5cfdbc822b4de4c5825498d31c81a7` |
| `layout/pll/reports/20261211-185726-5968b20e/drc.json` | 23252 | `2d9e2e4c81d8a58d2e8cf6443a5dd3621a954e9bfe89ff32441131b1c9f77254` |
| `layout/pll/reports/20261211-185726-5968b20e/extract.json` | 666731 | `f9be28dac1467f7eeee04db21204ade746b8d54492990d1738d3a04d7e00b53f` |
| `layout/pll/reports/20261211-185726-5968b20e/extract.pll_clk_buf.json` | 12360 | `454969c913eb12ae27261f6d69d1db52f0c33d1a9b9083ecac1b266f66dcb561` |
| `layout/pll/reports/20261211-185726-5968b20e/extract.pll_divider_intN.json` | 436193 | `e7899aaea5937bb6147d792aa58c85abaf4983c40a1ef78e92d07c371e9bdbee` |
| `layout/pll/reports/20261211-185726-5968b20e/extract.pll_loop_filter.json` | 10773 | `2abec1b54f0df2a4f38f1c039117baf0ca023a6682f2f5177ac69cc808309c41` |
| `layout/pll/reports/20261211-185726-5968b20e/extract.pll_pfd_cp.json` | 100038 | `5da7b0073b8a3a1f5a84871b69576579f63a7301bd95deb8ce434135db745d4e` |
| `layout/pll/reports/20261211-185726-5968b20e/extract.pll_vco_ring5.json` | 46333 | `0011349e8c9a513940061afddaf97ddeeafda65dbb232ec42535343f8a084c0e` |
| `layout/pll/reports/20261211-185726-5968b20e/gen.clk_buf_nfet_w12_l0p15.json` | 2695 | `b7790fcdb51dee432b40d90fa827771458de2c9955ca62418cbf18c2fada96ef` |
| `layout/pll/reports/20261211-185726-5968b20e/gen.clk_buf_nfet_w1_l0p15.json` | 2690 | `17b1abab34d93ec9b33a81d27a087d682d39c7d716e11aaf30ddb31e69cf76a3` |
| `layout/pll/reports/20261211-185726-5968b20e/gen.clk_buf_pfet_w24_l0p15.json` | 2695 | `4b50c83abfe117e3302d58e2a8f136cae51d78dc2c17c6f21786d7f196a102d0` |
| `layout/pll/reports/20261211-185726-5968b20e/gen.clk_buf_pfet_w2_l0p15.json` | 2674 | `182285465a6e894b952b3ad3f1734fe2d66cb2b201c438b5e5669dc900bd0ab8` |
| `layout/pll/reports/20261211-185726-5968b20e/gen.loop_filter_resxhigh_w1_l2p53.json` | 2277 | `fea8288c9a0cbd2fd35c07f0bc4bde18aadbcd19b38b8178e7d645573646d54a` |
| `layout/pll/reports/20261211-185726-5968b20e/gen.loop_filter_resxhigh_w1_l5.json` | 2257 | `62b3ee744e5cbe7c1e4f089c3008b5a13247003b2128921d49d323f5534288d4` |
| `layout/pll/reports/20261211-185726-5968b20e/gen.pfd_cp_nfet_w10_l0p15.json` | 2693 | `e7edc440d7b18e7629a24ba9f8cd3467150ff35054df42f4cec5cd4a4b6708b9` |
| `layout/pll/reports/20261211-185726-5968b20e/gen.pfd_cp_nfet_w10_l1.json` | 2296 | `6cd6065107c980902983e44dca54a01987efa33c19c35d7cc4de9abe9fa600e0` |
| `layout/pll/reports/20261211-185726-5968b20e/gen.pfd_cp_nfet_w1_l0p15_row0.json` | 6560 | `e1bfaeb38a30d81b7c61d5118b8d7f38c2ebaee7481686543ec52d10e42a1b2e` |
| `layout/pll/reports/20261211-185726-5968b20e/gen.pfd_cp_nfet_w1_l0p15_row1.json` | 6560 | `8cdda4233859f6bb939f9fb41d315ceb8859b6de03649f1d4de881ca4da6b973` |
| `layout/pll/reports/20261211-185726-5968b20e/gen.pfd_cp_nfet_w1_l0p15_row2.json` | 6560 | `df368e5ec4b58172362cef06a88222d6be4f7c20467e5d7f642f92b21c0b860a` |
| `layout/pll/reports/20261211-185726-5968b20e/gen.pfd_cp_nfet_w1_l0p3.json` | 6058 | `06ce22bbb459b960c49a72f6ddbe85535dc0d7bf6b771d61b6ab223d3d3c2a46` |
| `layout/pll/reports/20261211-185726-5968b20e/gen.pfd_cp_nfet_w1_l1.json` | 3076 | `c092b60d061ee6f86f9883242f78d2dc5b4e23cd279fde7bb675515f0bf16a53` |
| `layout/pll/reports/20261211-185726-5968b20e/gen.pfd_cp_nfet_w2_l1.json` | 3048 | `19fa8ca8918cdff4dbab3f9b087b2fb7c7e5e4f7f22668ebcf266a8354891963` |
| `layout/pll/reports/20261211-185726-5968b20e/gen.pfd_cp_pfet_w20_l0p15.json` | 2693 | `422e691dfea62e3f272a87f8c1a448ff3c5ade5d8b66c3dddd645c0a9b5eda47` |
| `layout/pll/reports/20261211-185726-5968b20e/gen.pfd_cp_pfet_w20_l1.json` | 2296 | `80b1a66a1cd41011851a3892eb6aa04ad107ba26dbc9e73b74d3271887517082` |
| `layout/pll/reports/20261211-185726-5968b20e/gen.pfd_cp_pfet_w2_l0p15_row0.json` | 6462 | `805fbc20135799f0ea02420b7345482e0ee12d2d024ccf8fb8045f32ef641a15` |
| `layout/pll/reports/20261211-185726-5968b20e/gen.pfd_cp_pfet_w2_l0p15_row1.json` | 6462 | `2278a15f3c66d1d945967c2e168ba9d7a30ad87a4c7a4587af92109fcb587e5f` |
| `layout/pll/reports/20261211-185726-5968b20e/gen.pfd_cp_pfet_w2_l0p15_row2.json` | 6462 | `7fb7f454859c12ae72aa99799827d1288c8db3318600968aa8cbe4d14abc3bda` |
| `layout/pll/reports/20261211-185726-5968b20e/gen.pfd_cp_pfet_w2_l0p3.json` | 6014 | `69ecf66f38785562feb4d95f387da42ea1de0952b7eaff17ae41458c9e8cb719` |
| `layout/pll/reports/20261211-185726-5968b20e/gen.pfd_cp_pfet_w2_l1.json` | 3046 | `894f2318a322b68e5e26d8fa973784e158905c1c639022dbe07862a0e3aa5aee` |
| `layout/pll/reports/20261211-185726-5968b20e/gen.pfd_cp_pfet_w4_l1.json` | 2302 | `99f0cb493972dbd512bc664ecf3f7222e858b8f4774981fef8b2a7ee5cc6e57a` |
| `layout/pll/reports/20261211-185726-5968b20e/gen.pfd_cp_resxhigh_w1_l300.json` | 2255 | `83c7fbfa9b38b862683888a802d5473953fd636844b8e653f6fd749cbc10ec8c` |
| `layout/pll/reports/20261211-185726-5968b20e/gen.vco_ring5_nfet_w2_l0p15.json` | 6474 | `a2d971e423edac8e428e1ccaf01ef68dfdb0d19a616b0e577a5696610df6022c` |
| `layout/pll/reports/20261211-185726-5968b20e/gen.vco_ring5_nfet_w2_l0p5.json` | 6022 | `06aba4cb4cd9f90c6674802664b294e426c505de0dda82b64885a4455306b24d` |
| `layout/pll/reports/20261211-185726-5968b20e/gen.vco_ring5_nfet_w8_l0p15.json` | 2693 | `d8bc6b6f61cd2c67645f2a803b9cf512d2b35fcdafe393dc6d4927a77b1763fc` |
| `layout/pll/reports/20261211-185726-5968b20e/gen.vco_ring5_pfet_w16_l0p15.json` | 2697 | `38f516032ac30299972deb753b67027d47c2745f0e9833fe83f6bd3baf819ce7` |
| `layout/pll/reports/20261211-185726-5968b20e/gen.vco_ring5_pfet_w4_l0p15.json` | 6612 | `d8156fe939df4069301b99b8ccbf78b7f7e63543d007c7f729293a17fb112944` |
| `layout/pll/reports/20261211-185726-5968b20e/gen.vco_ring5_pfet_w4_l0p5.json` | 6160 | `72c48e336435941043a3ba91dcb6ffb12e86bee6da6b179ecebd076fe960f061` |
| `layout/pll/reports/20261211-185726-5968b20e/loop_filter_XC1.gds` | 246 | `731c8bb91fde6a337fcc4be9ed3e7d67fb892b4c099f652895631924f8ac056f` |
| `layout/pll/reports/20261211-185726-5968b20e/loop_filter_XC2.gds` | 246 | `2f1064f7dc8d091776b7ef428fd3109d3f58a691c6c44072b099fff6d37fa06e` |
| `layout/pll/reports/20261211-185726-5968b20e/loop_filter_XC3.gds` | 246 | `d7a22ac46f7033965e16f567bd0e8f615c7c04e1d9b54ec3a2c6fca1ce43c5d1` |
| `layout/pll/reports/20261211-185726-5968b20e/loop_filter_resxhigh_w1_l2p53.gds` | 968 | `95a4eb1cd67ffb5d54c141e39173c297b3757f23bd9184726adc94819139080d` |
| `layout/pll/reports/20261211-185726-5968b20e/loop_filter_resxhigh_w1_l5.gds` | 956 | `931ae889a0c4264da4ec98f736da9838e9e5c90b14c2201c7ca9d6c80fa815a2` |
| `layout/pll/reports/20261211-185726-5968b20e/pfd_cp_nfet_w10_l0p15.gds` | 1072 | `6a9f8434fcbf7fa94b5dc422ebfaa9815878d79cbcaceae5a849dbcee4223444` |
| `layout/pll/reports/20261211-185726-5968b20e/pfd_cp_nfet_w10_l1.gds` | 1060 | `2565c88f37f226cbcba637215b31c672c5b15744da3969155933212d30a60135` |
| `layout/pll/reports/20261211-185726-5968b20e/pfd_cp_nfet_w1_l0p15_row0.gds` | 4924 | `422b1008bb7fc82b6686f4396aebe3986b164ed7fb5fb61a1d52b8eaaba51659` |
| `layout/pll/reports/20261211-185726-5968b20e/pfd_cp_nfet_w1_l0p15_row1.gds` | 4924 | `7bcb09f41b4bc099d03bad5e3bb5c9205963d89cbb73f5d04b7cb41362182109` |
| `layout/pll/reports/20261211-185726-5968b20e/pfd_cp_nfet_w1_l0p15_row2.gds` | 4924 | `a0332251a913a1a770c3ec9a7722590cc4f5c85cbd923bf455a98e11f8e55c73` |
| `layout/pll/reports/20261211-185726-5968b20e/pfd_cp_nfet_w1_l0p3.gds` | 4970 | `1d77458f72dd4460faeffd64e6b82314ab67de0635a8bff7543b71c0ef04a01e` |
| `layout/pll/reports/20261211-185726-5968b20e/pfd_cp_nfet_w1_l1.gds` | 1828 | `eb0e51dd78d8ca0bd8bbf4daf291035544faba09221683e8fa5d23a4cb195e89` |
| `layout/pll/reports/20261211-185726-5968b20e/pfd_cp_nfet_w2_l1.gds` | 1828 | `38f68239d1202d7ae0bb4f870b020ccecee92fc4580948360f1954d76479b6fc` |
| `layout/pll/reports/20261211-185726-5968b20e/pfd_cp_pfet_w20_l0p15.gds` | 1136 | `fa5e192ce95607d9b5dc21806e79b822d2bbf84d6b5aa5b1da1f9f2d98926c27` |
| `layout/pll/reports/20261211-185726-5968b20e/pfd_cp_pfet_w20_l1.gds` | 1124 | `d501ca65efa411c0d103cfa96d795af4caf94ce10395dd77439f57fc18b9588d` |
| `layout/pll/reports/20261211-185726-5968b20e/pfd_cp_pfet_w2_l0p15_row0.gds` | 4988 | `824ce43ea42eafec68a0627cd21efe3739bf131b126faf30272c1fe24160d880` |
| `layout/pll/reports/20261211-185726-5968b20e/pfd_cp_pfet_w2_l0p15_row1.gds` | 4988 | `901f10d40ba6454494aa597e6178aa06589c359b6e24101884b83864b4ee1b85` |
| `layout/pll/reports/20261211-185726-5968b20e/pfd_cp_pfet_w2_l0p15_row2.gds` | 4988 | `86d3514d1ee00a4b5dc51c2f7e7cf6743f5b8059530355947681bd907857a399` |
| `layout/pll/reports/20261211-185726-5968b20e/pfd_cp_pfet_w2_l0p3.gds` | 5034 | `393114482070d274ad12ed7165c31867f6e3678a56bc29de21427b275429fbb9` |
| `layout/pll/reports/20261211-185726-5968b20e/pfd_cp_pfet_w2_l1.gds` | 1892 | `c93181c6608571abaac9f2a5676a457f354e9bb5d1d3597e3eae11394efc0a67` |
| `layout/pll/reports/20261211-185726-5968b20e/pfd_cp_pfet_w4_l1.gds` | 1124 | `5cdaccd4742ba3c4bdd7430456ff098d3bec3158dd641b55627585a6c3716959` |
| `layout/pll/reports/20261211-185726-5968b20e/pfd_cp_resxhigh_w1_l300.gds` | 950 | `b09db95e3ec15ddf5832ccff56514e70924b9526bd3bee40c7247c150f0e490b` |
| `layout/pll/reports/20261211-185726-5968b20e/plan.json` | 64954 | `cc824189b6405f275e27332589c49a43ccb7309d528a9918669df989aa4d7fde` |
| `layout/pll/reports/20261211-185726-5968b20e/pll_clk_buf.extract.spice` | 597 | `70c4163365277f0aed2baf66f78fa9c46a6b744ca56affe5b1f3c051070dc60a` |
| `layout/pll/reports/20261211-185726-5968b20e/pll_clk_buf.gds` | 4634 | `6aece65b54dd2cc9ea59d5988cae69e354065b01174e1001b78edba0450d3104` |
| `layout/pll/reports/20261211-185726-5968b20e/pll_divider_intN.extract.spice` | 90218 | `613c7e7a3be1628bc7d0577ad7fb1f499a55f4c0d2c50dfc681834d812488cfa` |
| `layout/pll/reports/20261211-185726-5968b20e/pll_divider_intN.gds` | 358788 | `8ea52579e59987fb50a43db40949cc924de67f39c34173794324abbd705774c0` |
| `layout/pll/reports/20261211-185726-5968b20e/pll_loop_filter.extract.spice` | 606 | `16fa5164e7e5d653f75ee2927d2efedb8a184a87f197776285bb43cbe4e4298d` |
| `layout/pll/reports/20261211-185726-5968b20e/pll_loop_filter.gds` | 2886 | `1833a51401427391eaa0a155aa9e112fafe7d809012cc59b910849f40180868a` |
| `layout/pll/reports/20261211-185726-5968b20e/pll_pfd_cp.extract.spice` | 7537 | `ce6dbe1cab557300ac8d85042d3971ed5b84c46fafc717458c47c4500e770c13` |
| `layout/pll/reports/20261211-185726-5968b20e/pll_pfd_cp.gds` | 52276 | `fb7631d79808c869ae20a185c35fc42830e4a9b455003ab2a960fc2115426460` |
| `layout/pll/reports/20261211-185726-5968b20e/pll_top.gds` | 441256 | `a8534378565da71bfde05f138e6582d1a9a2d5f27bb350e34cfae055c2d39662` |
| `layout/pll/reports/20261211-185726-5968b20e/pll_top.spice` | 103809 | `5daa4954b9ee31982c8c15209af7663385b0d6452b92a225d7a7b7a82c5e5050` |
| `layout/pll/reports/20261211-185726-5968b20e/pll_vco_ring5.extract.spice` | 3268 | `ed19cd467cd7e1794cf1a6c99603789e66f4616db26637844259eda04ad23feb` |
| `layout/pll/reports/20261211-185726-5968b20e/pll_vco_ring5.gds` | 22560 | `967fbc29e519cc494e719c539eb054b090a3883aa1d34e656e129c37b6133ac8` |
| `layout/pll/reports/20261211-185726-5968b20e/render.json` | 8108 | `4b1b04d3f164eaabf51181482a45a053c74031e360691d410db0f0b38e6d3ef1` |
| `layout/pll/reports/20261211-185726-5968b20e/renders/overview.png` | 40676 | `bc183c89be7f5d5b34be70cd60a00a50fa12a83277b18f0b7286adade9d50962` |
| `layout/pll/reports/20261211-185726-5968b20e/report.md` | 112 | `c775f93c723be846c171241e67d8dd7091e3286248cf0b77e101a9d0984fc10a` |
| `layout/pll/reports/20261211-185726-5968b20e/route-spot-check/build.json` | 42208 | `446bc6f85efc5bfcf04a6a7846f3b444ca97e53ad4484739a22e03a3368391ff` |
| `layout/pll/reports/20261211-185726-5968b20e/route-spot-check/compose.clk_buf.request.json` | 23043 | `6bb340aa3fd6d26e318df395af3abbf5fa8892d6a3e9dc39d2cc39e5a821deff` |
| `layout/pll/reports/20261211-185726-5968b20e/route-spot-check/compose.clk_buf.response.json` | 26215 | `81f9ab5f15ce32b04f8cd64eca2e201c80a5d1cbb4abc545793840d7d7464c53` |
| `layout/pll/reports/20261211-185726-5968b20e/route-spot-check/compose.divider_intN.request.json` | 36302 | `f78f9393d706a39db707263dd5078ca6e4aa2aefa119d6bdc14201b2a491c2dc` |
| `layout/pll/reports/20261211-185726-5968b20e/route-spot-check/compose.divider_intN.response.json` | 94189 | `9f788b96f1e017f4eb5ff56dfce59e70076a47e8c18c9cdd5a2dc4e91c0bb58a` |
| `layout/pll/reports/20261211-185726-5968b20e/route-spot-check/compose.loop_filter.request.json` | 12933 | `6f6613256b6a957a65bf0542e07e00b6da00afb44f268419ba967a2e27b89f6a` |
| `layout/pll/reports/20261211-185726-5968b20e/route-spot-check/compose.loop_filter.response.json` | 14880 | `440c5e43928485149641989222cd274d366cda2a15b9dc535841fbc7d16995f5` |
| `layout/pll/reports/20261211-185726-5968b20e/route-spot-check/compose.pfd_cp.request.json` | 149354 | `056abd593472c3b582e11d3388620cdcdfa030ecc713dae3d43e0b4f2fa90b67` |
| `layout/pll/reports/20261211-185726-5968b20e/route-spot-check/compose.pfd_cp.response.json` | 284239 | `b3e58bb28e7cb9dcf39746731ec3a6dfb47ebe8c8e35c39256fed4f6311669c0` |
| `layout/pll/reports/20261211-185726-5968b20e/route-spot-check/compose.top.request.json` | 624544 | `1c3d3c5c0a416213d0ec4ba0a40bacd6741218d3de6da17c6cfaaa8623f16d90` |
| `layout/pll/reports/20261211-185726-5968b20e/route-spot-check/compose.top.response.json` | 16210 | `3e525eb30c0353411c27d5498e3f9f7bf5951b7b3dfb53b1f9d763bde03f7b0c` |
| `layout/pll/reports/20261211-185726-5968b20e/route-spot-check/compose.vco_ring5.request.json` | 60391 | `343f3f72b94ed9eaf0dd68dcbb55479a521ce44b0fd3a0f3d1d9a2d68d768fee` |
| `layout/pll/reports/20261211-185726-5968b20e/route-spot-check/compose.vco_ring5.response.json` | 104105 | `91cd5df2ff9a7e5fb3a1411e6d4b03ade292e68d4feabfb62dc320452d88c2a3` |
| `layout/pll/reports/20261211-185726-5968b20e/route-spot-check/drc.json` | 19756 | `363172087d8fb85c103e07366222cb8ce27b1ab7a725eb9a3f9711402841fce2` |
| `layout/pll/reports/20261211-185726-5968b20e/route-spot-check/extract.json` | 634004 | `9d6bb6282f078c74422c8ba9af6a31da0ab42a7355192d9739e120ef4ebe4800` |
| `layout/pll/reports/20261211-185726-5968b20e/route-spot-check/gen.clk_buf_nfet_w12_l0p15.json` | 3747 | `7994424cce0f4cb06cea0b368afb13043f62b32672322f6309eb2a4dcefa8e0b` |
| `layout/pll/reports/20261211-185726-5968b20e/route-spot-check/gen.clk_buf_nfet_w1_l0p15.json` | 3755 | `313b55a21c2860ba5d8faef2888ba65ad031c6ce998c779a557b64ffc50b7894` |
| `layout/pll/reports/20261211-185726-5968b20e/route-spot-check/gen.clk_buf_pfet_w24_l0p15.json` | 3758 | `72835455811ba1e7479fc66333655282499e2c9651cb7cd93bb65689062481cf` |
| `layout/pll/reports/20261211-185726-5968b20e/route-spot-check/gen.clk_buf_pfet_w2_l0p15.json` | 3737 | `2ed2a15ff664ca2627560ec341cd34e0c021892d2f55bdd03bf9139888bee38b` |
| `layout/pll/reports/20261211-185726-5968b20e/route-spot-check/gen.loop_filter_resxhigh_w1_l2p53.json` | 2277 | `fea8288c9a0cbd2fd35c07f0bc4bde18aadbcd19b38b8178e7d645573646d54a` |
| `layout/pll/reports/20261211-185726-5968b20e/route-spot-check/gen.loop_filter_resxhigh_w1_l5.json` | 2257 | `62b3ee744e5cbe7c1e4f089c3008b5a13247003b2128921d49d323f5534288d4` |
| `layout/pll/reports/20261211-185726-5968b20e/route-spot-check/gen.pfd_cp_nfet_w10_l0p15.json` | 3745 | `d3d2daad193611dac41a3a66349923e99c0c105a5f5669e01a534e7ee7070e20` |
| `layout/pll/reports/20261211-185726-5968b20e/route-spot-check/gen.pfd_cp_nfet_w10_l1.json` | 3348 | `ba121293422b86c1b989f397048757dcf0a00485499e4563438b3d60f16d331e` |
| `layout/pll/reports/20261211-185726-5968b20e/route-spot-check/gen.pfd_cp_nfet_w1_l0p15_row0.json` | 8030 | `2cdf6d7fce2fc5bc46df01efb708f0ce5017d30223a53e976bbdc6c9a22033cd` |
| `layout/pll/reports/20261211-185726-5968b20e/route-spot-check/gen.pfd_cp_nfet_w1_l0p15_row1.json` | 8030 | `27a24c7990f8919655af5e6a72c88ceff64347772c17aef9dd3cc66dc994649f` |
| `layout/pll/reports/20261211-185726-5968b20e/route-spot-check/gen.pfd_cp_nfet_w1_l0p15_row2.json` | 8030 | `ca6d0122705353e2199e819f73d0c396ba125cc42e3d55000585f498a7e7db19` |
| `layout/pll/reports/20261211-185726-5968b20e/route-spot-check/gen.pfd_cp_nfet_w1_l0p3.json` | 7420 | `f9d2baeab4d81e0c00e9b88d1bc79febc85a18da70f4331de945cb9f3d98e994` |
| `layout/pll/reports/20261211-185726-5968b20e/route-spot-check/gen.pfd_cp_nfet_w1_l1.json` | 4209 | `da4d3e76b174598ae267301c12489eab919c17fdcab7e673a5f63370fbedd42e` |
| `layout/pll/reports/20261211-185726-5968b20e/route-spot-check/gen.pfd_cp_nfet_w2_l1.json` | 4181 | `7abf13f5bc0ff12172748ff5fc174baed355cea865886f0a6cdd6cf807e09efd` |
| `layout/pll/reports/20261211-185726-5968b20e/route-spot-check/gen.pfd_cp_pfet_w20_l0p15.json` | 3756 | `bf88cdc8e12d555b77ff67f85ff84e9661f61c1193f53e1b6adde587f77d3fe4` |
| `layout/pll/reports/20261211-185726-5968b20e/route-spot-check/gen.pfd_cp_pfet_w20_l1.json` | 3359 | `499080527eb6459356f7f4194f6db5351b6b07b5b0bfc44560a74ddc0ad99caa` |
| `layout/pll/reports/20261211-185726-5968b20e/route-spot-check/gen.pfd_cp_pfet_w2_l0p15_row0.json` | 7942 | `31ae5b55e414934b84dd2f79ad1215471687a71c197393c96b3cc710a0fcc5f6` |
| `layout/pll/reports/20261211-185726-5968b20e/route-spot-check/gen.pfd_cp_pfet_w2_l0p15_row1.json` | 7942 | `e20c196eaa22ed7ae04b705988740ca66fb604bacd1e8ad71f85268fb5b5f8bb` |
| `layout/pll/reports/20261211-185726-5968b20e/route-spot-check/gen.pfd_cp_pfet_w2_l0p15_row2.json` | 7942 | `72fe362ab27b41287c022e9c3efe3a7226658c35cd9719a9190a95074090f3fd` |
| `layout/pll/reports/20261211-185726-5968b20e/route-spot-check/gen.pfd_cp_pfet_w2_l0p3.json` | 7334 | `23f84585c01734d79d512bed2501ba3ed51c17036482fcf8180faf7580f023a7` |
| `layout/pll/reports/20261211-185726-5968b20e/route-spot-check/gen.pfd_cp_pfet_w2_l1.json` | 4191 | `1a12221e6e7548019ff76ee0bad0d27c822d2fdf01180021cdaca5046fa76aba` |
| `layout/pll/reports/20261211-185726-5968b20e/route-spot-check/gen.pfd_cp_pfet_w4_l1.json` | 3350 | `8a060fc75edb3f196e117a9a69be7cd166263db45c7f1c343c7d70fdb354ceaa` |
| `layout/pll/reports/20261211-185726-5968b20e/route-spot-check/gen.pfd_cp_resxhigh_w1_l300.json` | 2255 | `83c7fbfa9b38b862683888a802d5473953fd636844b8e653f6fd749cbc10ec8c` |
| `layout/pll/reports/20261211-185726-5968b20e/route-spot-check/gen.vco_ring5_nfet_w2_l0p15.json` | 7671 | `aea4482cfb95670cd33bee8aa69c888e0a4a4dfbc08255236d092fd8b2e44895` |
| `layout/pll/reports/20261211-185726-5968b20e/route-spot-check/gen.vco_ring5_nfet_w2_l0p5.json` | 7261 | `8d6e4a62a76ce20afaccaee9dc9f4e65199388764a02ffb8d820720b23b016e7` |
| `layout/pll/reports/20261211-185726-5968b20e/route-spot-check/gen.vco_ring5_nfet_w8_l0p15.json` | 3745 | `8ee935b436fe2203b13c06ddff01020ac26137853f71e2d4dab4d748afca7078` |
| `layout/pll/reports/20261211-185726-5968b20e/route-spot-check/gen.vco_ring5_pfet_w16_l0p15.json` | 3758 | `64aca070f842fcff9d16a0fbffee328112bfe17218a1a2eafa57e2e0d3c797ba` |
| `layout/pll/reports/20261211-185726-5968b20e/route-spot-check/gen.vco_ring5_pfet_w4_l0p15.json` | 7687 | `e534e16e3bf9f0b7e2c43bacaa88aac535941cb61738934aafb276cac9ca6ebe` |
| `layout/pll/reports/20261211-185726-5968b20e/route-spot-check/gen.vco_ring5_pfet_w4_l0p5.json` | 7289 | `85bec25081d615b4a118cc15d79f8681cb8fdf1ed5c40f06ef167eab72aa6794` |
| `layout/pll/reports/20261211-185726-5968b20e/route-spot-check/lvs.json` | 6060581 | `aeacbb0027e9240ff3899d1cf56255280a338ba33185fbee580206da8b544801` |
| `layout/pll/reports/20261211-185726-5968b20e/route-spot-check/lvs.libcell.sky130_fd_sc_hd__and2_2.json` | 10951 | `36c65f99b9a428afe772d109375b9fdf38f88392e2c1d7e0ffd2d67c04eee01d` |
| `layout/pll/reports/20261211-185726-5968b20e/route-spot-check/lvs.libcell.sky130_fd_sc_hd__and2_2.request.json` | 591 | `60e378735eac5da2f5c99ec2f7369cb37872d2317a94e388f8fd75790dc66242` |
| `layout/pll/reports/20261211-185726-5968b20e/route-spot-check/lvs.libcell.sky130_fd_sc_hd__and3_2.json` | 11426 | `a7043c52dc56a7f8eb6519bf50bb8d016ee12d94e30124ae4fa19589aad5fc1a` |
| `layout/pll/reports/20261211-185726-5968b20e/route-spot-check/lvs.libcell.sky130_fd_sc_hd__and3_2.request.json` | 591 | `b0bc1ec01fdfef832fd8c6853624540cf6e43f6fb6c460f57ec4ea0b6c994e91` |
| `layout/pll/reports/20261211-185726-5968b20e/route-spot-check/lvs.libcell.sky130_fd_sc_hd__and4_2.json` | 11917 | `2538a149ba9bcf4c63128bfb6948af18c177ab79b3516b5fb5ee1095c8379d1b` |
| `layout/pll/reports/20261211-185726-5968b20e/route-spot-check/lvs.libcell.sky130_fd_sc_hd__and4_2.request.json` | 591 | `d70354a58178f64dab7d91b09066b7fc592344e03580df3364f013195d78a79b` |
| `layout/pll/reports/20261211-185726-5968b20e/route-spot-check/lvs.libcell.sky130_fd_sc_hd__dfrtp_2.json` | 14401 | `e56a6335d82ed7fb7daa837a4cf066878798a491088147c7ef3dca6c627b0976` |
| `layout/pll/reports/20261211-185726-5968b20e/route-spot-check/lvs.libcell.sky130_fd_sc_hd__dfrtp_2.request.json` | 593 | `2602b71d00373d91e1c1567f8406f37d6d9652aed960df4e4fe8f7691478caa4` |
| `layout/pll/reports/20261211-185726-5968b20e/route-spot-check/lvs.libcell.sky130_fd_sc_hd__dfxtp_2.json` | 13600 | `f63dcb96b63c747c340eed40062a55275806c7f661f958cc34fdc995e24008ea` |
| `layout/pll/reports/20261211-185726-5968b20e/route-spot-check/lvs.libcell.sky130_fd_sc_hd__dfxtp_2.request.json` | 593 | `96c95369fa344161a40bf919374ece5b779013b236dad6245593e546110ee42e` |
| `layout/pll/reports/20261211-185726-5968b20e/route-spot-check/lvs.libcell.sky130_fd_sc_hd__inv_2.json` | 10206 | `62c6765659fbdfa422379d6b00a929168bfc0aca35a5e6517d8d8074257550ac` |
| `layout/pll/reports/20261211-185726-5968b20e/route-spot-check/lvs.libcell.sky130_fd_sc_hd__inv_2.request.json` | 589 | `d7667386abef09f2c6eddf3d419c130d5e4ed97f87c58d35fba1f8a45412f4c1` |
| `layout/pll/reports/20261211-185726-5968b20e/route-spot-check/lvs.libcell.sky130_fd_sc_hd__mux2_2.json` | 12227 | `60b3270b7966196e6fad307919b7116facb89bc503b9b11ad076005ba820afb4` |
| `layout/pll/reports/20261211-185726-5968b20e/route-spot-check/lvs.libcell.sky130_fd_sc_hd__mux2_2.request.json` | 591 | `abcbd4b39ef5e8883e80d35f3331a901160468cfc67b08b9312c84f389d57e55` |
| `layout/pll/reports/20261211-185726-5968b20e/route-spot-check/lvs.libcell.sky130_fd_sc_hd__nor2_2.json` | 10676 | `fe1bf4ce2b3702874ad2fd2f8dad3b6ae89fbaa8cf9617aaab434e44f40b5b99` |
| `layout/pll/reports/20261211-185726-5968b20e/route-spot-check/lvs.libcell.sky130_fd_sc_hd__nor2_2.request.json` | 591 | `c869d716f14f09957bf5ab862927bda6c095757b052f2bcd92c7c28d0098db84` |
| `layout/pll/reports/20261211-185726-5968b20e/route-spot-check/lvs.libcell.sky130_fd_sc_hd__nor3_2.json` | 11152 | `17c6ba57448e057baa06a64e9ae8c062b6e30373e6c280917d200d52c71d9790` |
| `layout/pll/reports/20261211-185726-5968b20e/route-spot-check/lvs.libcell.sky130_fd_sc_hd__nor3_2.request.json` | 591 | `2c29c38ecebb054d70ceba90a890439e9d51e942dfd1ae80e4db407185403984` |
| `layout/pll/reports/20261211-185726-5968b20e/route-spot-check/lvs.libcell.sky130_fd_sc_hd__nor4_2.json` | 11642 | `83d1f75f129a98d9cf988f5e84516796e7696493ba1edeb61ab5c227e4fd6366` |
| `layout/pll/reports/20261211-185726-5968b20e/route-spot-check/lvs.libcell.sky130_fd_sc_hd__nor4_2.request.json` | 591 | `b5bd252cf55caf37d8da5844b5506fadff7552854015535975ac5e92a1d5faed` |
| `layout/pll/reports/20261211-185726-5968b20e/route-spot-check/lvs.libcell.sky130_fd_sc_hd__xnor2_2.json` | 11551 | `30194b047aad581c846c4fbc742330f941780d6b1aa27aa7adce4494bbce11b9` |
| `layout/pll/reports/20261211-185726-5968b20e/route-spot-check/lvs.libcell.sky130_fd_sc_hd__xnor2_2.request.json` | 593 | `134f11631f3e749864540071b773342b0420203eca25d968d2d54c9d14d5aeba` |
| `layout/pll/reports/20261211-185726-5968b20e/route-spot-check/lvs.libcell.sky130_fd_sc_hd__xor2_2.json` | 11542 | `b0d1d5e42fc32a3588e0dd1b7e51ec4743b6e27494486197860638a03ef440de` |
| `layout/pll/reports/20261211-185726-5968b20e/route-spot-check/lvs.libcell.sky130_fd_sc_hd__xor2_2.request.json` | 591 | `7a3331176caee053917964033b249b29d755d354524d66f7abbe59a75dda69c3` |
| `layout/pll/reports/20261211-185726-5968b20e/route-spot-check/lvs.request.json` | 506 | `7cc4b3c97a61aa86ae2f79ef0c7aebe790a130729ddd9db782b9f41914e098a9` |
| `layout/pll/reports/20261211-185726-5968b20e/route-spot-check/pll_top.spice` | 108015 | `10d7ff16f74a58c9919aaceda6564a45939296bc5c4c599296a3e71dab0e8339` |
| `layout/pll/reports/20261211-185726-5968b20e/route-spot-check/reference.device_map.json` | 138 | `6fee2a4fa81b13cf35c645967a72a9912e04fd51293eae36295cb7000ec51ee3` |
| `layout/pll/reports/20261211-185726-5968b20e/route-spot-check/reference.spice` | 31213 | `67755e725d399066c1a6f956e45d05c8f351cfeab5c082c385f6aa178a57adda` |
| `layout/pll/reports/20261211-185726-5968b20e/vco_ring5_nfet_w2_l0p15.gds` | 4982 | `b6e3481249f6ae1106cebb44ff5fe90ca60e0c01ae0c6e2b300d35161314d01f` |
| `layout/pll/reports/20261211-185726-5968b20e/vco_ring5_nfet_w2_l0p5.gds` | 4976 | `04107e3e2f992d22b79498c634a86d16dd118956afc127a0c836e93bdf4d7875` |
| `layout/pll/reports/20261211-185726-5968b20e/vco_ring5_nfet_w8_l0p15.gds` | 1078 | `e398c9c32b0af6d5a3a5a7c5d8215550a24eb5befdaeb38d642949ca4e55327d` |
| `layout/pll/reports/20261211-185726-5968b20e/vco_ring5_pfet_w16_l0p15.gds` | 1142 | `779dd355eedb7c03183423cdb55b537b95815bf57f69a25b62bb83500eb83d37` |
| `layout/pll/reports/20261211-185726-5968b20e/vco_ring5_pfet_w4_l0p15.gds` | 5046 | `0fa058d78e0cb2e1431eb677fbf3f705b0b6f5f13eef16ad53e0a94e29d79fea` |
| `layout/pll/reports/20261211-185726-5968b20e/vco_ring5_pfet_w4_l0p5.gds` | 5040 | `c52898509f8decaafafd1fe0769245d206626b0334c71788c3962d59919e2979` |
