# PLL layout record: 20261208-220153-48581b3f

Device-level layout of the closed-loop PLL schematic (`design/top/netlist/top.spice`), drawn by `layout/bin/run-pll-layout-flow.sh` (issue #16). Read this file first; everything else in this directory is the raw `klt` evidence it summarises.

- **Spec row(s)**: none -- none. This flow draws a device-level, *unrouted* floorplan of design/top/netlist/top.spice and checks it against the schematic's own device set (issue #16) -- every record it mints says so itself under 'What this layout is not': no simulation is run from the layout, so it makes no claim against any spec/target-spec.md row. Area (row 18) is deliberately NOT cited: the placed sizes this record reports are an unrouted floorplan's extent, not a block area, and reporting them against a row whose target is 'a budget, not a result' would read as evidence toward an area number this flow cannot yet support. Revisit this declaration when routing closes (issue #18) and an area result becomes meaningful.
- **Supersedes**: `20261121-015858-147252b9` (the newest record when this one was minted; it is kept unedited)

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
| `pfd_cp` | `pll_pfd_cp` | 60 | 17 | 301.28 x 28.02 |
| `loop_filter` | `pll_loop_filter` | 5 | 5 | 322.4 x 405.4 |
| `vco_ring5` | `pll_vco_ring5` | 26 | 6 | 41.61 x 17.42 |
| `divider_intN` | `pll_divider_intN` | 42 | 42 | 203.78 x 2.72 |
| `clk_buf` | `pll_clk_buf` | 4 | 4 | 17.46 x 25.42 |
| **top** | `pll_top` | 137 | 5 | 705.515 x 451.62 |

## What this layout is not

- **Not routed.** No inter-device interconnect is drawn. The full schematic topology *is* recorded, machine-derived, in `plan.json` (every group member carries its schematic device name and its port-to-net mapping), and 65 nets are declared across the five blocks -- but the composed GDS carries no wires between them. See the routing spot-check below for why.
- **DRC-clean.** 0 violations on the shipped layout. See the [August DRC result](../20260821-080803-b0c10bd/drc.json) for the `li1.space.1` measurement before the klayout-tools#1201 fix.
- **Not LVS-clean.** The shipped stream carries no routing, so no `klt lvs` run is attempted against it (a foregone mismatch is not evidence). `klt lvs` *is* run against the routed routing-spot-check build below, and reports a large, honestly-recorded mismatch -- see the spot-check's own LVS section for the counts and why. LVS closure is issue #18.
- **Not a verified circuit.** Nothing here is a claim against `spec/target-spec.md`; no simulation was run from this layout (PEX is issue #21).

## Routing spot-check (why the shipped layout is unrouted)

The same build was re-run with `klt gen-compose`'s router enabled (`route-spot-check/`). Of 65 nets declared inside the blocks it drew 12 in full and 10 in part, leaving 43 with no geometry at all -- 211 of 482 two-pin legs drawn across the blocks and the top level. The router declined the rest, with its own reason per leg:

| Why a leg was not drawn | Legs |
| --- | --- |
| would cross an already-drawn route (the router's own route-vs-route collision check, klayout-tools#1057) | 250 |
| would come closer to an already-drawn route than the resolved deck's own same-layer minimum spacing (the router's spacing-aware collision check, new at `klayout-tools==0.6.0` -- it is why the routed spot-check's own DRC no longer reports `met1.space.1`) | 11 |
| would enter a block on the side its port does not face (the router's own-block approach rule: a leg may reach a port only from the direction the port faces, and a composed block exposes one port per net) | 10 |

(12 of these legs are the top level's inter-block legs -- see the top-level connectivity section below for the declared nets and the per-block terminals.)

**No drawn short:** the routed run's extracted netlist carries no multi-label node, so nothing the router drew merged two declared nets. The shipped stream is still the unrouted one because most nets remain undrawn (see the table above), not because the drawn ones are wrong.

Its DRC reports 4 violations ({'met2.space.1': 4}) against 0 for the unrouted build, and its extraction finds 517 nets against 638 for the unrouted build. Most of that difference is the routing doing its job -- each drawn leg merges two device pads that the unrouted stream counts as two separate nets -- which is why the multi-label node count above, not the net-count delta, is what identifies a short.

Per-block routing outcome from the spot-check:

| Block | Declared nets | Fully routed | Not fully routed |
| --- | --- | --- | --- |
| `pfd_cp` | 35 | 4 | 31 |
| `loop_filter` | 4 | 3 | 1 |
| `vco_ring5` | 21 | 3 | 18 |
| `divider_intN` | 0 | 0 | 0 |
| `clk_buf` | 5 | 2 | 3 |

(The spot-check's own GDS streams are deleted by the flow after its DRC/extract run -- the JSON envelopes are the evidence, and `run-pll-layout-flow.sh` regenerates the streams on demand.)

### LVS (spot-check)

`klt lvs` compared the spot-check's routed `pll_top` against the authored schematic (`reference.spice`: the same netlist `pll_layout.py` derives the plan from, with its top level's `.subckt`/`.ends` uncommented so `klt lvs`'s SPICE reader recognises it and -- issue #18 -- the standard-cell library's definitions of every cell the schematic instantiates appended, their SI-scaled sizes re-expressed in the micrometres the library means; `reference.device_map.json` names the library's device wrappers the pinned deck does not know). Both sides flattened first, since this flow's composed block names (`pll_pfd_cp`, ...) differ from the schematic's own subcircuit names (`pfd_cp`, ...) and `klt lvs` does not resolve that across un-flattened circuit boundaries; `options.combine_devices` on, so the parallel devices both sides draw are folded before the compare.

**Status: `mismatch`, 1993 mismatches** -- nets 0/310 reference nets matched (517 in the layout), devices 0/579 reference devices matched (579 in the layout).

| Mismatch category | Count |
| --- | --- |
| `device.unmatched` | 1158 |
| `net.unmatched` | 827 |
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

This is the expected shape of the result, not a surprise: only 211 of 482 two-pin legs are drawn (see the table above), so almost every reference net and device is structurally unreachable from the layout side. `klt lvs` is run and its result recorded in full precisely so that claim rests on the tool's own comparison rather than on this record's own leg-reason tally -- per this repo's CLAUDE.md, a miss is recorded as a miss, never rounded up to "clean." What still stands between this and a clean compare is named below, per block and at the top level: the per-block routing residual, the inter-block legs the router declines, and the divider block's unexposed terminals.

### Top-level connectivity (issue #18)

Each block's `gen-compose` request promotes its terminals to ports of the composed cell (`pins[]`), and the top-level composition consumes those responses as nested blocks and declares the schematic's own inter-block wiring between the promoted ports (from `plan.json`'s `top_wiring`). Terminals per block:

| Block | Terminals | Promoted to a composed port | Not exposed |
| --- | --- | --- | --- |
| `pfd_cp` | 5 | `VDD`, `GND`, `REF`, `DIV`, `CP` | -- |
| `loop_filter` | 3 | `CP`, `GND`, `VCTRL` | -- |
| `vco_ring5` | 4 | `VDD`, `GND`, `VCTRL`, `CLK` | -- |
| `divider_intN` | 11 | -- | `VDD`, `GND`, `CLK`, `RESETB`, `NSEL0`, `NSEL1`, `NSEL2`, `NSEL3`, `NSEL4`, `NSEL5`, `FBCLK` |
| `clk_buf` | 4 | `VDD`, `GND`, `CLKIN`, `CLKOUT` | -- |

`divider_intN` exposes none of its terminals: every group in that block is a library cell placed with no declared ports, so no terminal has a pin to promote. The pinned `gen-compose` can derive a library cell's ports from its own pin labels (`blocks[].cell.ports_from_labels`, klayout-tools#2927); this flow does not request that yet, so the internal wiring of that block, and its share of every top-level net, remain undeclared -- the next in-repo step, not an upstream wait.

The top level declared 5 net(s) between blocks -- `VDD`, `GND`, `CP`, `VCTRL`, `VCOCLK` -- and drew 0 of 12 legs; none in full. The chip's own terminals promoted to `pll_top` pins: `VDD`, `GND`, `REF`. The router's reason per declined leg:

| Why a leg was not drawn | Legs |
| --- | --- |
| would enter a block on the side its port does not face (the router's own-block approach rule: a leg may reach a port only from the direction the port faces, and a composed block exposes one port per net) | 10 |
| would come closer to an already-drawn route than the resolved deck's own same-layer minimum spacing (the router's spacing-aware collision check, new at `klayout-tools==0.6.0` -- it is why the routed spot-check's own DRC no longer reports `met1.space.1`) | 2 |

No inter-block leg is drawn. 10 of the declined legs are refused by the router's own-block approach rule: a leg may approach a port only from the side that port faces, and a composed block exposes one port per net, so a net spanning three or more blocks in a row needs its middle blocks entered from both sides -- which this shelf-packed floorplan's terminals do not face. The other 2 clear that rule and are declined by the spacing-aware collision check at their landing pad. That is a property of the router's port model at this placement, not a missing declaration -- the wiring itself is now declared, and the tool's own verdict on each leg is on record above.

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

- Record ID: `20261208-220153-48581b3f`
- Schematic netlist: `design/top/netlist/top.spice`
- `klt` version: `klt 0.8.0` (see `layout/requirements.txt`)
- KLayout engine version: `0.30.12`
- PDK: `sky130A`, `open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`
- PDK pin cross-check: compare `version` above against `sim/pdk.json`'s `open_pdks_commit` -- this flow does not itself enforce the pin (unlike `sim/harness/pdk.py`), so a mismatch here is a manual reproducibility note, not a hard failure.
- Repo state: `48581b3f357db2944ad77efbb9c78c2b02442f14` on `feature/issue-18`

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

The raw bytes of this run are in the fleet artifact store, not in git (DR-012). Manifest: `manifests/artifacts/layout-pll-20261208-220153-48581b3f.manifest.json` (178 objects, 5756592 B). Paths cited above are the manifest `name`s. Pinned harness boilerplate (`.spiceinit`, the exact `lvs.request.json` bytes in `PINNED_BOILERPLATE`) is omitted by rule (DR-014, DR-015). Check them against the store, or fetch one hash-verified, with:

```
klt artifact verify manifests/artifacts/layout-pll-20261208-220153-48581b3f.manifest.json
klt artifact get manifests/artifacts/layout-pll-20261208-220153-48581b3f.manifest.json#<name> -o <out>
```

| name | size (B) | sha256 |
|---|---:|---|
| `layout/pll/reports/20261208-220153-48581b3f/build.json` | 3200 | `05189f34ad3c2b5587e760f78f7610e7769cbceb64e672a70fd40d59c245c0c1` |
| `layout/pll/reports/20261208-220153-48581b3f/cells.divider_intN.json` | 17764 | `385ed5d88a7c5d1db8119e22fc5c88c21b898bb90d6e08e5903fe8ccc1800087` |
| `layout/pll/reports/20261208-220153-48581b3f/cells.top.json` | 45148 | `124284219174de120b3fa872a33f0912487b1767c3c2be81f9dc446e1577cde5` |
| `layout/pll/reports/20261208-220153-48581b3f/clk_buf_nfet_w12_l0p15.gds` | 3324 | `0cd2614de47bda28cd3ff4208b9c934705ba3a38577e1dae9cceb535db226cb7` |
| `layout/pll/reports/20261208-220153-48581b3f/clk_buf_nfet_w1_l0p15.gds` | 3324 | `615c1510dfa53548667e1dcf872893555f58ff955b273b9006f4b204dfa1ef68` |
| `layout/pll/reports/20261208-220153-48581b3f/clk_buf_pfet_w24_l0p15.gds` | 3388 | `644e94d6f0143c46102066f97971b2bd0925b2ddff83fc74afad0e03e2c93f7b` |
| `layout/pll/reports/20261208-220153-48581b3f/clk_buf_pfet_w2_l0p15.gds` | 3388 | `1e6350735b365b02f8313bd75ce13791a43e67dbcde6f63b734aa6f995ceaf7e` |
| `layout/pll/reports/20261208-220153-48581b3f/compose.clk_buf.request.json` | 11544 | `c306f8ff565fb75feceb2217cbbbbc118c5c0126d9128a03be1069ef6f0f4c61` |
| `layout/pll/reports/20261208-220153-48581b3f/compose.clk_buf.response.json` | 3251 | `54194f666d29d27aebedbb235f4e8bd4aba20f4312efdff2d6639f9e7405be99` |
| `layout/pll/reports/20261208-220153-48581b3f/compose.divider_intN.request.json` | 22307 | `8210647372760024d43bd659506a2d81bb586b40302125e1c30522d0efe4fc0c` |
| `layout/pll/reports/20261208-220153-48581b3f/compose.divider_intN.response.json` | 26110 | `11acd98dc65c631ce7f40026ef7997b97601f5c238c0cc6217b8c639d9f69f0c` |
| `layout/pll/reports/20261208-220153-48581b3f/compose.loop_filter.request.json` | 9257 | `ffce91193a35abe6bd89418b163f92e8c9e04f5bf918f900cf99517b501c4443` |
| `layout/pll/reports/20261208-220153-48581b3f/compose.loop_filter.response.json` | 3725 | `e05b16ac6c3b7fdbaecee61d8b5a9403b72c51bdf07ec238e4b60506e8b26338` |
| `layout/pll/reports/20261208-220153-48581b3f/compose.pfd_cp.request.json` | 87015 | `5c69c9ad649964e4799132e0567813c7283ed32b8b5e84ae66f813e26a63d6c7` |
| `layout/pll/reports/20261208-220153-48581b3f/compose.pfd_cp.response.json` | 11352 | `29c1807c13d068ee49e9397707e2d074bbafc2b45c43fad422e44d573e2013a5` |
| `layout/pll/reports/20261208-220153-48581b3f/compose.top.request.json` | 2468 | `752ad57e7de280268f54d4aaef1d21275869a14b5993567b7d13271ba0e1b424` |
| `layout/pll/reports/20261208-220153-48581b3f/compose.top.response.json` | 3474 | `0144c80bd9f42da55315527a6347b90265f74574f32eef05f3be4d5bcf32e5a0` |
| `layout/pll/reports/20261208-220153-48581b3f/compose.vco_ring5.request.json` | 36386 | `d76ca6fd5652efa5e44a0c6b26267edbe3cf81eefee4ce8089e0d48d4fd0fdfd` |
| `layout/pll/reports/20261208-220153-48581b3f/compose.vco_ring5.response.json` | 4628 | `787c27470f2b7a8f40a27d7fbf2ee5f7a4fd66171f7c3fd5fb199759e222e701` |
| `layout/pll/reports/20261208-220153-48581b3f/draw.loop_filter_XC1.json` | 1056 | `6b5d91607410aac0b536084c503c1955335506bcfa9f9c2173dd205e02ee51cb` |
| `layout/pll/reports/20261208-220153-48581b3f/draw.loop_filter_XC1.params.json` | 309 | `1c4f2d3c0c92fee86eaab21bf234a5251a8102d92b88e718e24cdc7033908a90` |
| `layout/pll/reports/20261208-220153-48581b3f/draw.loop_filter_XC2.json` | 1024 | `a0eaf377848683572f2bd9da902a1e2191fcd71f0f1e00d91f52183acff6fd2b` |
| `layout/pll/reports/20261208-220153-48581b3f/draw.loop_filter_XC2.params.json` | 305 | `f9914a5f3e0ed6e2ea20e33d1ae7017f77f991e32013384a3d758763740f5f78` |
| `layout/pll/reports/20261208-220153-48581b3f/draw.loop_filter_XC3.json` | 1024 | `6fc64cbe93948172ad2f1a76b80b73f75b195a8215bbc1556180bed490cafe8d` |
| `layout/pll/reports/20261208-220153-48581b3f/draw.loop_filter_XC3.params.json` | 305 | `b5644856b66a0ffd18b82842020ebd552f5cfdbc822b4de4c5825498d31c81a7` |
| `layout/pll/reports/20261208-220153-48581b3f/drc.json` | 16789 | `21c07af9a0f73f413c581ac3c32ea26e4b937b1041268d0418b0e192657b55e7` |
| `layout/pll/reports/20261208-220153-48581b3f/extract.json` | 635552 | `a4db43ec185d795c610be83071291448282f76493a5dc6d170b07aabd0232d9a` |
| `layout/pll/reports/20261208-220153-48581b3f/extract.pll_clk_buf.json` | 11156 | `9f801537cac630f6fe21a40f210626d6f1c02db8112759d5eaba93c11d637c64` |
| `layout/pll/reports/20261208-220153-48581b3f/extract.pll_divider_intN.json` | 418415 | `2edb5b411ddb5551e3e5e283067063b4a34c5740c3ac856cb1d743cad0043560` |
| `layout/pll/reports/20261208-220153-48581b3f/extract.pll_loop_filter.json` | 9746 | `46f685c1461877f3d5fc708c217d1c6e869ab3e91560a0583ea9ecd31f53dd59` |
| `layout/pll/reports/20261208-220153-48581b3f/extract.pll_pfd_cp.json` | 90997 | `31c570702ad0cc6582112fd042b0c516837e7b517c9ae67ce06e7734f1cf76ca` |
| `layout/pll/reports/20261208-220153-48581b3f/extract.pll_vco_ring5.json` | 42069 | `dffe9349b8a23ebc5e1850c596fda1a780f991077702d6173cf4cc3abe439911` |
| `layout/pll/reports/20261208-220153-48581b3f/gen.clk_buf_nfet_w12_l0p15.json` | 2137 | `91b8b1a1b967d00209d9cb819689b51b478914fd16844a56134f4c7d7dcd2415` |
| `layout/pll/reports/20261208-220153-48581b3f/gen.clk_buf_nfet_w1_l0p15.json` | 2132 | `cff808d719ad6b5fbe5698ab22f55a4cd90a8c8c0f6235f45bc195b8cd311ec3` |
| `layout/pll/reports/20261208-220153-48581b3f/gen.clk_buf_pfet_w24_l0p15.json` | 2137 | `4b20c6313caca41d6b961aee2b41dba557891f910500eecf7549c4a95772d20f` |
| `layout/pll/reports/20261208-220153-48581b3f/gen.clk_buf_pfet_w2_l0p15.json` | 2116 | `61f45def8729576e84bd54e6dbbfd9ee005c3d8afdd5af78c92715f96b4a70f8` |
| `layout/pll/reports/20261208-220153-48581b3f/gen.loop_filter_resxhigh_w1_l2p53.json` | 1576 | `13a800e09436703c4708f46534f3965eb09602059ca882a9dad6b1e5dc305808` |
| `layout/pll/reports/20261208-220153-48581b3f/gen.loop_filter_resxhigh_w1_l5.json` | 1569 | `b750996ed561ff6856666bc2e085eb981981ff19721f10cb31fe8f3b74efddc4` |
| `layout/pll/reports/20261208-220153-48581b3f/gen.pfd_cp_nfet_w10_l0p15.json` | 2135 | `9b13a7045df35bfe54ff0871041e9fe6faa7a05d4c31c31b107e2042e227a508` |
| `layout/pll/reports/20261208-220153-48581b3f/gen.pfd_cp_nfet_w10_l1.json` | 1738 | `f6a3535194f596bcbeacf6e5953ac87c6ea04a0b5418ec950be93e9d30368074` |
| `layout/pll/reports/20261208-220153-48581b3f/gen.pfd_cp_nfet_w1_l0p15_row0.json` | 6002 | `1efb7cc2b650e6482fce7ce8ce123e67d84d6587d517fa610157e276af3d2a24` |
| `layout/pll/reports/20261208-220153-48581b3f/gen.pfd_cp_nfet_w1_l0p15_row1.json` | 6002 | `eb9aac44589bb4d85bae2525340884d371ef175a315aedae662944f9ef524110` |
| `layout/pll/reports/20261208-220153-48581b3f/gen.pfd_cp_nfet_w1_l0p15_row2.json` | 6002 | `a63065f003c188407dcbe4747ae6de1338c8166e3d0a6488a7e2923845540480` |
| `layout/pll/reports/20261208-220153-48581b3f/gen.pfd_cp_nfet_w1_l0p3.json` | 5500 | `6c8112c7c3a39c9219a26d34920b5accad3bedd4e098c7b7e3f15c655c002843` |
| `layout/pll/reports/20261208-220153-48581b3f/gen.pfd_cp_nfet_w1_l1.json` | 2518 | `aad02a8d95162149df4b570e59e2e40b4145704c6d84b849d086c0efbfbbacd2` |
| `layout/pll/reports/20261208-220153-48581b3f/gen.pfd_cp_nfet_w2_l1.json` | 2490 | `2106755809858fc8a1f30aa64356f3c641eae4f2940950f6b476867146d5cfa0` |
| `layout/pll/reports/20261208-220153-48581b3f/gen.pfd_cp_pfet_w20_l0p15.json` | 2135 | `d0201a8693d4d2516abd517dce0e51ffdc370f02aeacab56b78d01ad9263345a` |
| `layout/pll/reports/20261208-220153-48581b3f/gen.pfd_cp_pfet_w20_l1.json` | 1738 | `88afa0ea85ff46ade449302285f4e365aa52ce98f1118821f0f64755c12bf90d` |
| `layout/pll/reports/20261208-220153-48581b3f/gen.pfd_cp_pfet_w2_l0p15_row0.json` | 5904 | `681dcd0a28332e3c89e2577e48d15e564aaa467a7d26947bd09f4afe6cc53249` |
| `layout/pll/reports/20261208-220153-48581b3f/gen.pfd_cp_pfet_w2_l0p15_row1.json` | 5904 | `086d85524785838201154f7bb452ef5f41791119de253f9cf8c70266f47cf384` |
| `layout/pll/reports/20261208-220153-48581b3f/gen.pfd_cp_pfet_w2_l0p15_row2.json` | 5904 | `15521830e796f45e022820d839123bd341aef4adda3e4b8f953a2ac6b33f1491` |
| `layout/pll/reports/20261208-220153-48581b3f/gen.pfd_cp_pfet_w2_l0p3.json` | 5456 | `49dab2a20aad7267b395d706f2f26a3022589df67b8685b1fbb8ee10588684da` |
| `layout/pll/reports/20261208-220153-48581b3f/gen.pfd_cp_pfet_w2_l1.json` | 2488 | `186dd52e32c6ef7ef3f7023dfbe53d624ea65dee37edc959f0ce25845f0402a2` |
| `layout/pll/reports/20261208-220153-48581b3f/gen.pfd_cp_pfet_w4_l1.json` | 1744 | `7f3a6225f05bcd89408fe999a9ae688e5f51683e297840e94e2f10bbf96ac0dd` |
| `layout/pll/reports/20261208-220153-48581b3f/gen.pfd_cp_resxhigh_w1_l300.json` | 1567 | `3a6c162fb427da9543882fcd490a29bb91d90e5d94f6c02e9cdfb8395251a026` |
| `layout/pll/reports/20261208-220153-48581b3f/gen.vco_ring5_nfet_w2_l0p15.json` | 5916 | `5f0dcf82b60b960a109a4fbbd6d13dfdea2215bfaf036917c454eef59bf83ce9` |
| `layout/pll/reports/20261208-220153-48581b3f/gen.vco_ring5_nfet_w2_l0p5.json` | 5464 | `fcf53c00b2f6aa1ad2a142d064e62b2a978573e9281fdf1f846bf62f5a8f90c6` |
| `layout/pll/reports/20261208-220153-48581b3f/gen.vco_ring5_nfet_w8_l0p15.json` | 2135 | `1bc0f58340c7e337a4e94ef31522a1a1247190dc846be948ca55e270600cbcc7` |
| `layout/pll/reports/20261208-220153-48581b3f/gen.vco_ring5_pfet_w16_l0p15.json` | 2139 | `5fa3244a7491efeee1ab295e098fca83f595984e28607b54bdee7d8c8f54c27c` |
| `layout/pll/reports/20261208-220153-48581b3f/gen.vco_ring5_pfet_w4_l0p15.json` | 6054 | `a358fe2f791897a3ff62500c5e88f4dc8f86adb76c6901d136c752c8a27d8fc5` |
| `layout/pll/reports/20261208-220153-48581b3f/gen.vco_ring5_pfet_w4_l0p5.json` | 5602 | `0129eb45cb75d9039bc7a8dd7d8f1c2f4e1b5363aeb793cea3af1c60a1684cf0` |
| `layout/pll/reports/20261208-220153-48581b3f/loop_filter_XC1.gds` | 246 | `731c8bb91fde6a337fcc4be9ed3e7d67fb892b4c099f652895631924f8ac056f` |
| `layout/pll/reports/20261208-220153-48581b3f/loop_filter_XC2.gds` | 246 | `2f1064f7dc8d091776b7ef428fd3109d3f58a691c6c44072b099fff6d37fa06e` |
| `layout/pll/reports/20261208-220153-48581b3f/loop_filter_XC3.gds` | 246 | `d7a22ac46f7033965e16f567bd0e8f615c7c04e1d9b54ec3a2c6fca1ce43c5d1` |
| `layout/pll/reports/20261208-220153-48581b3f/loop_filter_resxhigh_w1_l2p53.gds` | 2630 | `0b03b74fc2ca6a7af76f25008d2b9b64ab9ba13dc885ee53e58ea1e75b19b92b` |
| `layout/pll/reports/20261208-220153-48581b3f/loop_filter_resxhigh_w1_l5.gds` | 2622 | `d9ab6738de3f216e176cc9f4ca7006e310139df454840fd1802112ae8e5f56e9` |
| `layout/pll/reports/20261208-220153-48581b3f/pfd_cp_nfet_w10_l0p15.gds` | 3324 | `741822a191567dda16b66594900ec8142d95da284a6261447866402744dc1199` |
| `layout/pll/reports/20261208-220153-48581b3f/pfd_cp_nfet_w10_l1.gds` | 3318 | `1eb8f8872913c58b14a8a9c36b170e0f71e6dd179a46a7d59c9e1c21dc54185b` |
| `layout/pll/reports/20261208-220153-48581b3f/pfd_cp_nfet_w1_l0p15_row0.gds` | 7178 | `37f978101665bf3e9bd973e00e9c38322d9f3058faa3cda324aad5338c5d75d0` |
| `layout/pll/reports/20261208-220153-48581b3f/pfd_cp_nfet_w1_l0p15_row1.gds` | 7178 | `ded7b7e9a9ce967e2823d58b025403010455e920e9b3fe779a19b331051541a9` |
| `layout/pll/reports/20261208-220153-48581b3f/pfd_cp_nfet_w1_l0p15_row2.gds` | 7178 | `7d6f1ea364c2f916688c5adf0789e608317a9fb8491756d0cc703184daa535ab` |
| `layout/pll/reports/20261208-220153-48581b3f/pfd_cp_nfet_w1_l0p3.gds` | 7236 | `0c874b3a304dbd2c7bef59a224dcc2bcfa45cd07ade12e576f3bfa304bf10a46` |
| `layout/pll/reports/20261208-220153-48581b3f/pfd_cp_nfet_w1_l1.gds` | 4096 | `ece52a8953438e87036faad2f83f185233c1d9eb668bebaa2237cfa9679f04e8` |
| `layout/pll/reports/20261208-220153-48581b3f/pfd_cp_nfet_w2_l1.gds` | 4096 | `0b83ee33b07eefece8623617a28f706ca716b01bee1d3702039a2069bd8e061e` |
| `layout/pll/reports/20261208-220153-48581b3f/pfd_cp_pfet_w20_l0p15.gds` | 3388 | `c80a5598b24ef9c6c986c9166e887f15f34a5c93c395729ac6b6302ff81a988b` |
| `layout/pll/reports/20261208-220153-48581b3f/pfd_cp_pfet_w20_l1.gds` | 3382 | `9aa65bdfd78eb9afd19bab5ab248e468176138e81290dd329fe779af6e6d8643` |
| `layout/pll/reports/20261208-220153-48581b3f/pfd_cp_pfet_w2_l0p15_row0.gds` | 7242 | `bf72f67b2dfea5e800e4fbd32870969c9013636fc007f64b8f945818d4a63e77` |
| `layout/pll/reports/20261208-220153-48581b3f/pfd_cp_pfet_w2_l0p15_row1.gds` | 7242 | `cd9b34acce96360a29720a67a8f1c309db8303ce3cb02ea87c47f2d7ce691a81` |
| `layout/pll/reports/20261208-220153-48581b3f/pfd_cp_pfet_w2_l0p15_row2.gds` | 7242 | `d9921b8cc1c0ec5de9d29e45fc44aedfc4ff24ea4b782fd33b5a754b6a15f6ea` |
| `layout/pll/reports/20261208-220153-48581b3f/pfd_cp_pfet_w2_l0p3.gds` | 7300 | `4be7f4df28b3533c10172e6e57c40ff712fde4a3b21e067e56cdb2036d5f2b32` |
| `layout/pll/reports/20261208-220153-48581b3f/pfd_cp_pfet_w2_l1.gds` | 4160 | `bf38405c14b41bcc8b032587adb293784824f663b4cefb632d7128f17eb5c58e` |
| `layout/pll/reports/20261208-220153-48581b3f/pfd_cp_pfet_w4_l1.gds` | 3382 | `047a517763ad8e8a7612ce1b0c542eb317ac11cd7572a631ec3055b1f41684f2` |
| `layout/pll/reports/20261208-220153-48581b3f/pfd_cp_resxhigh_w1_l300.gds` | 2622 | `e1e387d33e9d9c2708bdaea47d029359afe74aa3bb1766d0789d2a7c95cb8f42` |
| `layout/pll/reports/20261208-220153-48581b3f/plan.json` | 64954 | `cc824189b6405f275e27332589c49a43ccb7309d528a9918669df989aa4d7fde` |
| `layout/pll/reports/20261208-220153-48581b3f/pll_clk_buf.extract.spice` | 597 | `70c4163365277f0aed2baf66f78fa9c46a6b744ca56affe5b1f3c051070dc60a` |
| `layout/pll/reports/20261208-220153-48581b3f/pll_clk_buf.gds` | 4502 | `143b76c7c6de991073968df4042d9980ac8ca4000485ca39d962dfaa758b5a6f` |
| `layout/pll/reports/20261208-220153-48581b3f/pll_divider_intN.extract.spice` | 90218 | `613c7e7a3be1628bc7d0577ad7fb1f499a55f4c0d2c50dfc681834d812488cfa` |
| `layout/pll/reports/20261208-220153-48581b3f/pll_divider_intN.gds` | 358788 | `8ea52579e59987fb50a43db40949cc924de67f39c34173794324abbd705774c0` |
| `layout/pll/reports/20261208-220153-48581b3f/pll_loop_filter.extract.spice` | 605 | `04898874e99ff6404630f2727c8092229f59d08a350dbbca1ce69b2a90523328` |
| `layout/pll/reports/20261208-220153-48581b3f/pll_loop_filter.gds` | 2794 | `b1ba50367a37ffab4d053f4d181fbd4c8aa6e47cc56eda8377197d80264dbe83` |
| `layout/pll/reports/20261208-220153-48581b3f/pll_pfd_cp.extract.spice` | 7537 | `7aa3d5297415955bef55bb739a9d4e032b9552d5788ec93ab8fcdc10a0e85f21` |
| `layout/pll/reports/20261208-220153-48581b3f/pll_pfd_cp.gds` | 51728 | `364d5f3382ae55d5410eda7c698d8b15ee8eeb36c5c281cd6d18a9aee158b4ea` |
| `layout/pll/reports/20261208-220153-48581b3f/pll_top.gds` | 440316 | `b551636048e258c89ca72b5f29461cf40a2f840532a9c36def27bf399311c952` |
| `layout/pll/reports/20261208-220153-48581b3f/pll_top.spice` | 103807 | `6f97a2781fd57ff075c1d7c2b323a4d660674b372e959cdb70c5b5ef4d8b12ad` |
| `layout/pll/reports/20261208-220153-48581b3f/pll_vco_ring5.extract.spice` | 3268 | `ed19cd467cd7e1794cf1a6c99603789e66f4616db26637844259eda04ad23feb` |
| `layout/pll/reports/20261208-220153-48581b3f/pll_vco_ring5.gds` | 22348 | `a6e62f0b9491d6d43220b9cc52d38262ffcd42ba281cdb6731b93d4eb75b3856` |
| `layout/pll/reports/20261208-220153-48581b3f/render.json` | 7947 | `22d3b1acbf19c52ef044a35eba62aaf75f5bd3767a9eb69388162f5ca0904e96` |
| `layout/pll/reports/20261208-220153-48581b3f/renders/overview.png` | 40761 | `df03f1720da2e601f4503ce3ee2ce4bbe1b0545ccf7461cc5fd00e0d0031eac5` |
| `layout/pll/reports/20261208-220153-48581b3f/report.md` | 190 | `a62b57f73ee1285f63725ca58ae55731a0738c5a458c87f7c33a33fa2d701adc` |
| `layout/pll/reports/20261208-220153-48581b3f/route-spot-check/build.json` | 21304 | `ec73bc19099baf238cf00bb2eb9489411515003d74de5ab5284958e2334026cf` |
| `layout/pll/reports/20261208-220153-48581b3f/route-spot-check/compose.clk_buf.request.json` | 20459 | `5ba2e676aa700e44cb0fcccb5f365036a65910dd10dc4b38972df794dd40f509` |
| `layout/pll/reports/20261208-220153-48581b3f/route-spot-check/compose.clk_buf.response.json` | 21126 | `e2dca4780ec17e50b277ea61305bb183e7b1c16d35f942e8dfa08484a645fb7d` |
| `layout/pll/reports/20261208-220153-48581b3f/route-spot-check/compose.divider_intN.request.json` | 22433 | `19a511f5917115d18cd2283bec9c23c2897ad2f93fd57c48e0e2ada00cc86ef5` |
| `layout/pll/reports/20261208-220153-48581b3f/route-spot-check/compose.divider_intN.response.json` | 26236 | `6402e9bcc4888b516fafe32beda8d0701bc4b34c4599a04433e163cc8ae1f26c` |
| `layout/pll/reports/20261208-220153-48581b3f/route-spot-check/compose.loop_filter.request.json` | 10847 | `803c3733ad084720b0eb3a037471e3557c3b99d610b2a8213f5d5029d6df3e36` |
| `layout/pll/reports/20261208-220153-48581b3f/route-spot-check/compose.loop_filter.response.json` | 9853 | `1fd3a145afca7993e75840bcd02deed8924e1bd1919a81fcb802418567f801ae` |
| `layout/pll/reports/20261208-220153-48581b3f/route-spot-check/compose.pfd_cp.request.json` | 138661 | `a7714737e7921d5bc079358960a29df6828c2b5b55ccb52b935d44473268ffb9` |
| `layout/pll/reports/20261208-220153-48581b3f/route-spot-check/compose.pfd_cp.response.json` | 186762 | `7574e91a3eb8e3d936f5f201153e15b949cd1fb5931b87984783277c1c618dd3` |
| `layout/pll/reports/20261208-220153-48581b3f/route-spot-check/compose.top.request.json` | 389725 | `b3c012d4caa61743727d1eeb689eb703db705bba10068d8abcfd8fc5f3da7ae8` |
| `layout/pll/reports/20261208-220153-48581b3f/route-spot-check/compose.top.response.json` | 22268 | `013793fb926840fde5c8723bf7258bf303dd8a3b0f30407f394c1063542059f6` |
| `layout/pll/reports/20261208-220153-48581b3f/route-spot-check/compose.vco_ring5.request.json` | 56683 | `522f128258d996e111537a73992e921e83aaede1922be15d929103f25737e720` |
| `layout/pll/reports/20261208-220153-48581b3f/route-spot-check/compose.vco_ring5.response.json` | 71100 | `bbaaaa6da11d915181490bc74108c50a2994d0a1e66132a6470c2756dd6ff0d8` |
| `layout/pll/reports/20261208-220153-48581b3f/route-spot-check/drc.json` | 18100 | `54d26914b91a7f1bfe6136a28bd713276956de495f39fc6426bcfdc797671648` |
| `layout/pll/reports/20261208-220153-48581b3f/route-spot-check/extract.json` | 599872 | `17c0d410b3ddf4af8b669685d8a8300f75432bc9eae774596a88eb983f2aba10` |
| `layout/pll/reports/20261208-220153-48581b3f/route-spot-check/gen.clk_buf_nfet_w12_l0p15.json` | 3189 | `66441aa16b96eb04d2a0ea0936a095cbb762c8f069d3796a1df3cc452ce59902` |
| `layout/pll/reports/20261208-220153-48581b3f/route-spot-check/gen.clk_buf_nfet_w1_l0p15.json` | 3197 | `ba0289732a1f183f90cf30b476b7b1925147d70fa8d069e5bad3e9662427c41b` |
| `layout/pll/reports/20261208-220153-48581b3f/route-spot-check/gen.clk_buf_pfet_w24_l0p15.json` | 3200 | `3e14a48758996259158c83c07349e75fc99a8c4ce1a0b9146ad16b4ee847e35b` |
| `layout/pll/reports/20261208-220153-48581b3f/route-spot-check/gen.clk_buf_pfet_w2_l0p15.json` | 3179 | `818983872f1b09a12cc8f37946e6fad3c2431b13f8a71a37a004c703560d55f7` |
| `layout/pll/reports/20261208-220153-48581b3f/route-spot-check/gen.loop_filter_resxhigh_w1_l2p53.json` | 1576 | `13a800e09436703c4708f46534f3965eb09602059ca882a9dad6b1e5dc305808` |
| `layout/pll/reports/20261208-220153-48581b3f/route-spot-check/gen.loop_filter_resxhigh_w1_l5.json` | 1569 | `b750996ed561ff6856666bc2e085eb981981ff19721f10cb31fe8f3b74efddc4` |
| `layout/pll/reports/20261208-220153-48581b3f/route-spot-check/gen.pfd_cp_nfet_w10_l0p15.json` | 3187 | `85589ac8bcffcc1982f9dcd5648dd11507959698522116ecf2e225081033b15b` |
| `layout/pll/reports/20261208-220153-48581b3f/route-spot-check/gen.pfd_cp_nfet_w10_l1.json` | 2790 | `330a00b2267590c680187aa61bc2a96d327bea41abe1ba24afde0cfe9822bc96` |
| `layout/pll/reports/20261208-220153-48581b3f/route-spot-check/gen.pfd_cp_nfet_w1_l0p15_row0.json` | 7472 | `533c050d76059248398ee4797c35756b90d6a14911f562794aedc1bdbec66a12` |
| `layout/pll/reports/20261208-220153-48581b3f/route-spot-check/gen.pfd_cp_nfet_w1_l0p15_row1.json` | 7472 | `706d3245546a22247ff5c81abb9c45e613aaec289b4895d713585f393a1488e3` |
| `layout/pll/reports/20261208-220153-48581b3f/route-spot-check/gen.pfd_cp_nfet_w1_l0p15_row2.json` | 7472 | `14231c05042464d01b1121b42356486e674ffc7317f1405cef0079a29b91b9c0` |
| `layout/pll/reports/20261208-220153-48581b3f/route-spot-check/gen.pfd_cp_nfet_w1_l0p3.json` | 6862 | `c1d7618079cd553db7f81db375cd847607ef33b1033398c58f56d8100b80600a` |
| `layout/pll/reports/20261208-220153-48581b3f/route-spot-check/gen.pfd_cp_nfet_w1_l1.json` | 3651 | `0326c0366cea8cc009fd10a389d56c9e3a2d0a34bd4222742b378c51d3844f63` |
| `layout/pll/reports/20261208-220153-48581b3f/route-spot-check/gen.pfd_cp_nfet_w2_l1.json` | 3623 | `b69a9c64beb79211fd177844d801347e2d83142c01e84b1c14f3f5b55bcf61f6` |
| `layout/pll/reports/20261208-220153-48581b3f/route-spot-check/gen.pfd_cp_pfet_w20_l0p15.json` | 3198 | `2204900e66cbb090b8077e2d848e3101f8f6a3b7a2c54620f4af6d9acdd4f041` |
| `layout/pll/reports/20261208-220153-48581b3f/route-spot-check/gen.pfd_cp_pfet_w20_l1.json` | 2801 | `af6028ab86fbe6cecc94938448a5ed93f7c712f97a5def1d5128c65a37314371` |
| `layout/pll/reports/20261208-220153-48581b3f/route-spot-check/gen.pfd_cp_pfet_w2_l0p15_row0.json` | 7384 | `7bf14e22576bdb732c3eec02050ef6e236730855b8e63692d10edcbf8d0c62fa` |
| `layout/pll/reports/20261208-220153-48581b3f/route-spot-check/gen.pfd_cp_pfet_w2_l0p15_row1.json` | 7384 | `edbba61c69594f5331d742c426701f3e23ad8a69aa3b1bceb95497c3ac188274` |
| `layout/pll/reports/20261208-220153-48581b3f/route-spot-check/gen.pfd_cp_pfet_w2_l0p15_row2.json` | 7384 | `2862d5e22f23c59095fa829ca901906d9a550ef0c5c75817f0e9f3ccb2f95774` |
| `layout/pll/reports/20261208-220153-48581b3f/route-spot-check/gen.pfd_cp_pfet_w2_l0p3.json` | 6776 | `39eb292156c47c3e8f32e51bd5f296c918cb6845b7e08b3c094306805bd1f533` |
| `layout/pll/reports/20261208-220153-48581b3f/route-spot-check/gen.pfd_cp_pfet_w2_l1.json` | 3633 | `1ffb5772a417fcb6994d33901400fcafbaf79eab958390de49507241068f6ee7` |
| `layout/pll/reports/20261208-220153-48581b3f/route-spot-check/gen.pfd_cp_pfet_w4_l1.json` | 2792 | `e2ef3dc496f2bf1449597ff9ee0e014bfd63191b350d5003d06cb49e002a1ef7` |
| `layout/pll/reports/20261208-220153-48581b3f/route-spot-check/gen.pfd_cp_resxhigh_w1_l300.json` | 1567 | `3a6c162fb427da9543882fcd490a29bb91d90e5d94f6c02e9cdfb8395251a026` |
| `layout/pll/reports/20261208-220153-48581b3f/route-spot-check/gen.vco_ring5_nfet_w2_l0p15.json` | 7113 | `873c4d73fc67bffeb13cc0c55c9cc7c198632b989aeaf002c6e7f48a04618b28` |
| `layout/pll/reports/20261208-220153-48581b3f/route-spot-check/gen.vco_ring5_nfet_w2_l0p5.json` | 6703 | `7ff5dd52700c7fb7a9d62f45e1084c0ec7ceee2a09a7b737530864b86ff04fca` |
| `layout/pll/reports/20261208-220153-48581b3f/route-spot-check/gen.vco_ring5_nfet_w8_l0p15.json` | 3187 | `78af0f2b8061a4094357c6464190831deaee49abb818fe05daa5e01379550ad0` |
| `layout/pll/reports/20261208-220153-48581b3f/route-spot-check/gen.vco_ring5_pfet_w16_l0p15.json` | 3200 | `9d1d5a7f3597f8828a0e4698d47192b1ac71063ee2d879a214dd807be88cebfc` |
| `layout/pll/reports/20261208-220153-48581b3f/route-spot-check/gen.vco_ring5_pfet_w4_l0p15.json` | 7129 | `f88bbf71dc6b625a3432da3d91a319ac66a0d4281e495e70a442c45710f6892b` |
| `layout/pll/reports/20261208-220153-48581b3f/route-spot-check/gen.vco_ring5_pfet_w4_l0p5.json` | 6731 | `6a04f86f85bd2dd82d0e8a53bcf846ff5e3d59edfff1106b76fae33b76df1a64` |
| `layout/pll/reports/20261208-220153-48581b3f/route-spot-check/lvs.json` | 816405 | `9771cd40959da42c15e32e631c9c7e169af07e2db72ed36f0ea8522a13910d48` |
| `layout/pll/reports/20261208-220153-48581b3f/route-spot-check/lvs.libcell.sky130_fd_sc_hd__and2_2.json` | 6463 | `a2203302e409aca3ce9fe7b706e05781112ec6e0b164f80ae3157114915ae592` |
| `layout/pll/reports/20261208-220153-48581b3f/route-spot-check/lvs.libcell.sky130_fd_sc_hd__and2_2.request.json` | 591 | `60e378735eac5da2f5c99ec2f7369cb37872d2317a94e388f8fd75790dc66242` |
| `layout/pll/reports/20261208-220153-48581b3f/route-spot-check/lvs.libcell.sky130_fd_sc_hd__and3_2.json` | 6632 | `90034d9aed65eb7935d6528e676702d9e32c55c80b86a561b8fc7085d23dfcbc` |
| `layout/pll/reports/20261208-220153-48581b3f/route-spot-check/lvs.libcell.sky130_fd_sc_hd__and3_2.request.json` | 591 | `b0bc1ec01fdfef832fd8c6853624540cf6e43f6fb6c460f57ec4ea0b6c994e91` |
| `layout/pll/reports/20261208-220153-48581b3f/route-spot-check/lvs.libcell.sky130_fd_sc_hd__and4_2.json` | 6798 | `9186128335a24f170b8a2583b7a8b9245abae24328fb20156336e66fa417a6c8` |
| `layout/pll/reports/20261208-220153-48581b3f/route-spot-check/lvs.libcell.sky130_fd_sc_hd__and4_2.request.json` | 591 | `d70354a58178f64dab7d91b09066b7fc592344e03580df3364f013195d78a79b` |
| `layout/pll/reports/20261208-220153-48581b3f/route-spot-check/lvs.libcell.sky130_fd_sc_hd__dfrtp_2.json` | 7550 | `d7516a8dfbd58945aa0cbaf9cdf520a292d36a56bb4b46855951c0ff145d4b7d` |
| `layout/pll/reports/20261208-220153-48581b3f/route-spot-check/lvs.libcell.sky130_fd_sc_hd__dfrtp_2.request.json` | 593 | `2602b71d00373d91e1c1567f8406f37d6d9652aed960df4e4fe8f7691478caa4` |
| `layout/pll/reports/20261208-220153-48581b3f/route-spot-check/lvs.libcell.sky130_fd_sc_hd__dfxtp_2.json` | 7283 | `9803ebab7918486a6d91c2db9ece9e78b5bf979dc1236c9e393357c7fe1e0908` |
| `layout/pll/reports/20261208-220153-48581b3f/route-spot-check/lvs.libcell.sky130_fd_sc_hd__dfxtp_2.request.json` | 593 | `96c95369fa344161a40bf919374ece5b779013b236dad6245593e546110ee42e` |
| `layout/pll/reports/20261208-220153-48581b3f/route-spot-check/lvs.libcell.sky130_fd_sc_hd__inv_2.json` | 6210 | `20f2d7d5e9faecddd05ea86ce1ae930215f30e0d0e7d4e157e188bb8e6404c34` |
| `layout/pll/reports/20261208-220153-48581b3f/route-spot-check/lvs.libcell.sky130_fd_sc_hd__inv_2.request.json` | 589 | `d7667386abef09f2c6eddf3d419c130d5e4ed97f87c58d35fba1f8a45412f4c1` |
| `layout/pll/reports/20261208-220153-48581b3f/route-spot-check/lvs.libcell.sky130_fd_sc_hd__mux2_2.json` | 6906 | `b8d87729ce1f392fe29e78bfd9f37a93455560a768f2b7cbd09ee151240063ed` |
| `layout/pll/reports/20261208-220153-48581b3f/route-spot-check/lvs.libcell.sky130_fd_sc_hd__mux2_2.request.json` | 591 | `abcbd4b39ef5e8883e80d35f3331a901160468cfc67b08b9312c84f389d57e55` |
| `layout/pll/reports/20261208-220153-48581b3f/route-spot-check/lvs.libcell.sky130_fd_sc_hd__nor2_2.json` | 6376 | `9e3e364c09a7488e37c5eaf3fdaa0e4d9df59edb72c60a87684404549a44a521` |
| `layout/pll/reports/20261208-220153-48581b3f/route-spot-check/lvs.libcell.sky130_fd_sc_hd__nor2_2.request.json` | 591 | `c869d716f14f09957bf5ab862927bda6c095757b052f2bcd92c7c28d0098db84` |
| `layout/pll/reports/20261208-220153-48581b3f/route-spot-check/lvs.libcell.sky130_fd_sc_hd__nor3_2.json` | 6544 | `45b521a530e89f8f8f665203ddb654f6850b6231b6a42a5c4e04fb76a29eacc4` |
| `layout/pll/reports/20261208-220153-48581b3f/route-spot-check/lvs.libcell.sky130_fd_sc_hd__nor3_2.request.json` | 591 | `2c29c38ecebb054d70ceba90a890439e9d51e942dfd1ae80e4db407185403984` |
| `layout/pll/reports/20261208-220153-48581b3f/route-spot-check/lvs.libcell.sky130_fd_sc_hd__nor4_2.json` | 6710 | `b8c2baa5099bfca634e9272610f95ba56490b70530aa3204bb246efd0ccf38b9` |
| `layout/pll/reports/20261208-220153-48581b3f/route-spot-check/lvs.libcell.sky130_fd_sc_hd__nor4_2.request.json` | 591 | `b5bd252cf55caf37d8da5844b5506fadff7552854015535975ac5e92a1d5faed` |
| `layout/pll/reports/20261208-220153-48581b3f/route-spot-check/lvs.libcell.sky130_fd_sc_hd__xnor2_2.json` | 6648 | `2d29c38cc895fb66ea8b16797e7878dc8f6a6e08c7767b6e864a13468e00b6a0` |
| `layout/pll/reports/20261208-220153-48581b3f/route-spot-check/lvs.libcell.sky130_fd_sc_hd__xnor2_2.request.json` | 593 | `134f11631f3e749864540071b773342b0420203eca25d968d2d54c9d14d5aeba` |
| `layout/pll/reports/20261208-220153-48581b3f/route-spot-check/lvs.libcell.sky130_fd_sc_hd__xor2_2.json` | 6647 | `d8fbbd2cf79d18fc0ff08a0b63eca0e9174d7ed3043b69e845c3a4b38f032992` |
| `layout/pll/reports/20261208-220153-48581b3f/route-spot-check/lvs.libcell.sky130_fd_sc_hd__xor2_2.request.json` | 591 | `7a3331176caee053917964033b249b29d755d354524d66f7abbe59a75dda69c3` |
| `layout/pll/reports/20261208-220153-48581b3f/route-spot-check/lvs.request.json` | 506 | `7cc4b3c97a61aa86ae2f79ef0c7aebe790a130729ddd9db782b9f41914e098a9` |
| `layout/pll/reports/20261208-220153-48581b3f/route-spot-check/pll_top.spice` | 103899 | `82a7bbbed5d6a4d156ddbd73d59a7c00fc12ecf87eeb671783f416c728ae70bf` |
| `layout/pll/reports/20261208-220153-48581b3f/route-spot-check/reference.device_map.json` | 138 | `6fee2a4fa81b13cf35c645967a72a9912e04fd51293eae36295cb7000ec51ee3` |
| `layout/pll/reports/20261208-220153-48581b3f/route-spot-check/reference.spice` | 31213 | `67755e725d399066c1a6f956e45d05c8f351cfeab5c082c385f6aa178a57adda` |
| `layout/pll/reports/20261208-220153-48581b3f/vco_ring5_nfet_w2_l0p15.gds` | 7240 | `bb479eb63b1b66a14fbb42b7f1fb379bf3cd61569eaef8a628d3c8880f7078b2` |
| `layout/pll/reports/20261208-220153-48581b3f/vco_ring5_nfet_w2_l0p5.gds` | 7238 | `4e5448f22e10288138112b249cc1e76216d7e2ee07dc67864eb8ccbf5ac3ff1b` |
| `layout/pll/reports/20261208-220153-48581b3f/vco_ring5_nfet_w8_l0p15.gds` | 3326 | `e99c7317abae66273695079ba4e80127cacbb2f772188dd53dae17cb52a0f4a1` |
| `layout/pll/reports/20261208-220153-48581b3f/vco_ring5_pfet_w16_l0p15.gds` | 3390 | `f708344a3891a4cdb65f79048aacc61d4050c384bf7b019293eaf6546872719e` |
| `layout/pll/reports/20261208-220153-48581b3f/vco_ring5_pfet_w4_l0p15.gds` | 7304 | `ae88ea3dcf7bf15ac085972adadfd4ce3dfd87f63be0edddd1456c39d7aabc38` |
| `layout/pll/reports/20261208-220153-48581b3f/vco_ring5_pfet_w4_l0p5.gds` | 7302 | `f2577bd0be88933ec6c505f5a54aa7e3416a463adf7985a89fb816576b4acf1d` |
