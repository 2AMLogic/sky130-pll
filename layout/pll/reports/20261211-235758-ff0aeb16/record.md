# PLL layout record: 20261211-235758-ff0aeb16

Device-level layout of the closed-loop PLL schematic (`design/top/netlist/top.spice`), drawn by `layout/bin/run-pll-layout-flow.sh` (issue #16). Read this file first; everything else in this directory is the raw `klt` evidence it summarises.

- **Spec row(s)**: none -- none. This flow draws a device-level, *unrouted* floorplan of design/top/netlist/top.spice and checks it against the schematic's own device set (issue #16) -- every record it mints says so itself under 'What this layout is not': no simulation is run from the layout, so it makes no claim against any spec/target-spec.md row. Area (row 18) is deliberately NOT cited: the placed sizes this record reports are an unrouted floorplan's extent, not a block area, and reporting them against a row whose target is 'a budget, not a result' would read as evidence toward an area number this flow cannot yet support. Revisit this declaration when routing closes (issue #18) and an area result becomes meaningful.
- **Supersedes**: `20261211-185726-5968b20e` (the newest record when this one was minted; it is kept unedited)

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
- [x] Multi-label device-terminal connectivity audit -- 53 multi-label nodes audited, 0 unexpected device-terminal findings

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

- **Shipped stream is unrouted.** No inter-device interconnect is drawn in the root `pll_top.gds` (`--no-route`). The full schematic topology *is* recorded, machine-derived, in `plan.json` (every group member carries its schematic device name and its port-to-net mapping), and 65 nets are declared across the five blocks. See the routed build section below (`route-spot-check/`).
- **DRC-clean.** 0 violations on the shipped layout. See the [August DRC result](../20260821-080803-b0c10bd/drc.json) for the `li1.space.1` measurement before the klayout-tools#1201 fix.
- **LVS-clean on the routed build (`route-spot-check/`).** The shipped root stream carries no routing and is not compared; `klt lvs` against the routed `route-spot-check/pll_top.gds` reports `status: match`, 0 errors (310/310 reference nets, 579/579 reference devices, routed DRC 0 violations) -- see the LVS section below for warnings-only entries and body verification.
- **Not a verified circuit.** Nothing here is a claim against `spec/target-spec.md`; no simulation was run from this layout (PEX is issue #21).

## Routed build (`route-spot-check/`)

The same floorplan was re-run with `klt gen-compose`'s router enabled (`route-spot-check/`). Of 113 nets declared inside the blocks it drew 113 in full and 0 in part, leaving 0 unrouted -- 339 of 339 two-pin legs drawn across the blocks and the top level (0 declined legs).

(12 of these legs are the top level's inter-block legs -- see the top-level connectivity section below for the declared nets and the per-block terminals.)

**0 unexplained multi-label nodes.**

The extracted netlist has 53 name-level alias candidates (`A0|DDEC1|X`, `A0|DDEC2|X`, `A0|DDEC3|X`, `A0|DDEC4|X`, `A1|L0|Y`, `A1|L1|X`, `A1|L2|X`, `A1|L3|X`, `A1|L4|X`, `A|A0|B|NQ0|Y`, `A|B|BOR4|X`, `A|B|NB4|Y`, `A|B|NSEL0`, `A|B|NSEL1`, `A|C|NSEL2`, `A|D|NSEL3`, `A|NSEL4`, `A|NSEL5`, `A|ODD|Y`, `A|PA|Q`, `A|Q|Q0`, `A|Q|Q1`, `A|Q|Q2`, `A|Q|Q3`, `A|Q|Q4`, `B|BOR2|X`, `B|BOR3|X`, `B|D|S|X|ZERO`, `B|MC|Q`, `B|NB2|Y`, `B|NB3|Y`, `B|NB5|X`, `B|NNSEL4|Y`, `B|NQ1|Y`, `B|NQ4|Y`, `B|PB|Q`, `CLK|CLKIN|VCOCLK`, `CLK|CLKOUT`, `CLK|PCLK|Y`, `C|NQ2|Y`, `DIV|FBCLK|Q`, `D|D0|X`, `D|D1|X`, `D|D2|X`, `D|D3|X`, `D|D4|X`, `D|DMC|X`, `D|DPA|Y`, `D|DPB|X`, `D|NQ3|Y`, `GND|VGND`, `RESETB|RESET_B`, `VDD|VPB|VPWR`). Each candidate's label spellings fit a schematic-derived alias set.

Multi-label device-terminal connectivity audit: PASS (53/53 extracted multi-label nodes audited against schematic device-instance and terminal ownership; 0 unexpected device terminals).

Its DRC reports 0 violations ({}) against 0 for the unrouted build, and its extraction finds 310 nets against 638 for the unrouted build. Most of that difference is expected as routes join pads that extraction counts separately in the unrouted stream.

Per-block routing outcome from the spot-check:

| Block | Declared nets | Fully routed | Not fully routed |
| --- | --- | --- | --- |
| `pfd_cp` | 35 | 35 | 0 |
| `loop_filter` | 4 | 4 | 0 |
| `vco_ring5` | 21 | 21 | 0 |
| `divider_intN` | 48 | 48 | 0 |
| `clk_buf` | 5 | 5 | 0 |

Routed-only physical tap cells: `divider_intN` adds 1 physical `sky130_fd_sc_hd__tapvpwrvgnd_1` well/substrate tap cell (0 transistors).

(The routed top-level stream `route-spot-check/pll_top.gds` is retained in the artifact store alongside `route-spot-check/drc.json` and `route-spot-check/lvs.json`; intermediate sub-block GDS streams are deleted after DRC/extract/LVS.)

### LVS (spot-check)

`klt lvs` compared the spot-check's routed `pll_top` against the authored schematic (`reference.spice`: the same netlist `pll_layout.py` derives the plan from, with its top level's `.subckt`/`.ends` uncommented so `klt lvs`'s SPICE reader recognises it and -- issue #18 -- the standard-cell library's definitions of every cell the schematic instantiates appended, their SI-scaled sizes re-expressed in the micrometres the library means; `reference.device_map.json` names the library's device wrappers the pinned deck does not know). Both sides flattened first, since this flow's composed block names (`pll_pfd_cp`, ...) differ from the schematic's own subcircuit names (`pfd_cp`, ...) and `klt lvs` does not resolve that across un-flattened circuit boundaries; `options.combine_devices` on, so the parallel devices both sides draw are folded before the compare.

**Status: `match`**, 0 errors (6 warnings-only entries) -- 310/310 reference nets matched (310 in the layout), 579/579 reference devices matched (579 in the layout).

| Warning category (0 errors) | Count |
| --- | --- |
| `device.geometry_not_compared` | 2 |
| `device.placeholder_value` | 2 |
| `topology` | 1 |
| `topology.flattened` | 1 |

**Supplies: `net.supply_fragmented` reports 0.** Each supply reads back as one node across every block that uses that supply.

**Standard-cell reference checks.** For each distinct library cell the schematic instantiates, `klt lvs` compares the PDK cell's GDS with the definition `reference.spice` carries (sizes and device map included, both sides unflattened, devices combined).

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

**Device bodies: `body_verification.status` is `verified`** -- every MOS body resolves to a real net. With the tap-ring lever on, each matched array is enclosed in a guard ring whose tie pads are wired onto the devices' body net, so `klt extract` reads each body back on the net the schematic gives it (`GND` for every NMOS through the common substrate, `VDD` for the PMOS wells).

Whole-PLL `klt lvs` matched all 310/310 reference nets and 579/579 reference devices with 0 errors (`power_connectivity.status`: `unchecked` because `reference.form` is `subckt-call` where `VDD`/`GND` participate directly in the topology compare). Warnings-only entries are listed in the table above (secondary passive geometry/placeholder values from `subckt-call` conversion, 0-device `pnp` class, and flattened reference hierarchy).

### Top-level connectivity (issue #18)

Each block's `gen-compose` request promotes its terminals to ports of the composed cell (`pins[]`), and the top-level composition consumes those responses as nested blocks and declares the schematic's own inter-block wiring between the promoted ports (from `plan.json`'s `top_wiring`). Terminals per block:

| Block | Terminals | Promoted to a composed port | Not exposed |
| --- | --- | --- | --- |
| `pfd_cp` | 5 | `VDD`, `GND`, `REF`, `DIV`, `CP` | -- |
| `loop_filter` | 3 | `CP`, `GND`, `VCTRL` | -- |
| `vco_ring5` | 4 | `VDD`, `GND`, `VCTRL`, `CLK` | -- |
| `divider_intN` | 11 | `VDD`, `GND`, `CLK`, `RESETB`, `NSEL0`, `NSEL1`, `NSEL2`, `NSEL3`, `NSEL4`, `NSEL5`, `FBCLK` | -- |
| `clk_buf` | 4 | `VDD`, `GND`, `CLKIN`, `CLKOUT` | -- |

With the `block-hv-routing` lever on, every block routes internally on `metal2`/`metal3`/`metal4` (with `loop_filter` adding `metal5` MiM top-plate drops), while the top level routes `VDD`, `CP`, and `VCTRL` on `metal6` (1.6 um) and `GND`, `FBCLK`, and `VCOCLK` on `metal5` (`loop_filter`'s `GND` steps onto `metal3` outside the MiM capacitor bottom plate so no `via3` lands outside `capm`).

The top level declared 6 net(s) between blocks -- `VDD`, `GND`, `FBCLK`, `CP`, `VCTRL`, `VCOCLK` -- and drew 12 of 12 legs (`VDD`, `GND`, `FBCLK`, `CP`, `VCTRL`, `VCOCLK` in full). The chip's own terminals promoted to `pll_top` pins: `VDD`, `GND`, `REF`, `RESETB`, `NSEL0`, `NSEL1`, `NSEL2`, `NSEL3`, `NSEL4`, `NSEL5`, `CLK`. All schematic chip terminals are promoted.

All declared inter-block legs are drawn across the blocks.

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

- Record ID: `20261211-235758-ff0aeb16`
- Schematic netlist: `design/top/netlist/top.spice`
- `klt` version: `klt 0.10.1.dev1521+g615fc69ac98d` (see `layout/requirements.txt`)
- KLayout engine version: `0.30.14`
- PDK: `sky130A`, `open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`
- PDK pin cross-check: compare `version` above against `sim/pdk.json`'s `open_pdks_commit` -- this flow does not itself enforce the pin (unlike `sim/harness/pdk.py`), so a mismatch here is a manual reproducibility note, not a hard failure.
- Repo state: `ff0aeb16cc0213af59744a5d97825bea16b384a5` on `feature/issue-18`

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

The raw bytes of this run are in the fleet artifact store, not in git (DR-012). Manifest: `manifests/artifacts/layout-pll-20261211-235758-ff0aeb16.manifest.json` (179 objects, 6302910 B). Paths cited above are the manifest `name`s. Pinned harness boilerplate (`.spiceinit`, the exact `lvs.request.json` bytes in `PINNED_BOILERPLATE`) is omitted by rule (DR-014, DR-015). Check them against the store, or fetch one hash-verified, with:

```
klt artifact verify manifests/artifacts/layout-pll-20261211-235758-ff0aeb16.manifest.json
klt artifact get manifests/artifacts/layout-pll-20261211-235758-ff0aeb16.manifest.json#<name> -o <out>
```

| name | size (B) | sha256 |
|---|---:|---|
| `layout/pll/reports/20261211-235758-ff0aeb16/build.json` | 3357 | `5c8a0e994bd1b3dcaab248102487a021828e760436e50a361cfd48818f5b56b7` |
| `layout/pll/reports/20261211-235758-ff0aeb16/cells.divider_intN.json` | 17764 | `3e317fe0cf6454b7fb27c2b9d33d58754613f24d18c077eb843488ca67e18cb2` |
| `layout/pll/reports/20261211-235758-ff0aeb16/cells.top.json` | 46091 | `4c2d0ce1f09499df6d82b89052eaf082db2906adaf22dc1dbe04029f68b0b881` |
| `layout/pll/reports/20261211-235758-ff0aeb16/clk_buf_nfet_w12_l0p15.gds` | 1072 | `219c4c9e3f3e17bbd70702f63f2d0a4b3b41c67986673f1fb983a22fe94caeea` |
| `layout/pll/reports/20261211-235758-ff0aeb16/clk_buf_nfet_w1_l0p15.gds` | 1072 | `a3cbb0313b377235a0d637a6493f286c1f0f462beb5d79c7893bbd2183be3675` |
| `layout/pll/reports/20261211-235758-ff0aeb16/clk_buf_pfet_w24_l0p15.gds` | 1136 | `eb92416392628d78bacbd23273c1b0b918a0e057269413c046c4317b52326e92` |
| `layout/pll/reports/20261211-235758-ff0aeb16/clk_buf_pfet_w2_l0p15.gds` | 1136 | `1be9fee71d4cd7da023a6d9aee617de3f00d7f3339c96a3c6463f40a31b98b48` |
| `layout/pll/reports/20261211-235758-ff0aeb16/compose.clk_buf.request.json` | 14016 | `2a46b51789248077fc2865b12f316b9fef5669fa031d17f00326aa6ce4c78244` |
| `layout/pll/reports/20261211-235758-ff0aeb16/compose.clk_buf.response.json` | 4064 | `8b4f755e8d95fea44a1379df9852707b4cbe2dbb54b8f5098919f1de81d0f0f0` |
| `layout/pll/reports/20261211-235758-ff0aeb16/compose.divider_intN.request.json` | 22307 | `8210647372760024d43bd659506a2d81bb586b40302125e1c30522d0efe4fc0c` |
| `layout/pll/reports/20261211-235758-ff0aeb16/compose.divider_intN.response.json` | 29545 | `db411e9afd6b379ff879764316e4e04506ffa26dc0dc369978bca5a33cb3fcfb` |
| `layout/pll/reports/20261211-235758-ff0aeb16/compose.loop_filter.request.json` | 10767 | `59dc13fbda0b4c8a9d64807fbfe9f4d2e125465d5ad37d2eeeac79dc0b0ee42e` |
| `layout/pll/reports/20261211-235758-ff0aeb16/compose.loop_filter.response.json` | 4600 | `09e824098b4ec11a7339f72fa818676abea6da6e7f0b9941099fb590f36173c0` |
| `layout/pll/reports/20261211-235758-ff0aeb16/compose.pfd_cp.request.json` | 97651 | `630b0015dd2c94277212a87e7f00b965d9c4f01bf4786d457d2b0416a309b4eb` |
| `layout/pll/reports/20261211-235758-ff0aeb16/compose.pfd_cp.response.json` | 13049 | `0b7fdce56858120994623148e11b0a5cbdd31f663b1b229207f099144411d805` |
| `layout/pll/reports/20261211-235758-ff0aeb16/compose.top.request.json` | 2443 | `44557556998e4f12fcfbfb0f810d8d03f99007e3e30cff30507ffd790c098459` |
| `layout/pll/reports/20261211-235758-ff0aeb16/compose.top.response.json` | 4205 | `309d016683e7eb079639624fb375cd9da966bae9b822057e6fc099698720a80e` |
| `layout/pll/reports/20261211-235758-ff0aeb16/compose.vco_ring5.request.json` | 40094 | `0e93d067ef28b688fac8a6ccf8c591dea8610f86e6491e50c6ad51e0b12cf82a` |
| `layout/pll/reports/20261211-235758-ff0aeb16/compose.vco_ring5.response.json` | 5581 | `88675af785d11c4dc838affcc40fdd8f471e4853311791a38ea82f69da3e65a1` |
| `layout/pll/reports/20261211-235758-ff0aeb16/draw.loop_filter_XC1.json` | 1056 | `6b5d91607410aac0b536084c503c1955335506bcfa9f9c2173dd205e02ee51cb` |
| `layout/pll/reports/20261211-235758-ff0aeb16/draw.loop_filter_XC1.params.json` | 309 | `1c4f2d3c0c92fee86eaab21bf234a5251a8102d92b88e718e24cdc7033908a90` |
| `layout/pll/reports/20261211-235758-ff0aeb16/draw.loop_filter_XC2.json` | 1024 | `a0eaf377848683572f2bd9da902a1e2191fcd71f0f1e00d91f52183acff6fd2b` |
| `layout/pll/reports/20261211-235758-ff0aeb16/draw.loop_filter_XC2.params.json` | 305 | `f9914a5f3e0ed6e2ea20e33d1ae7017f77f991e32013384a3d758763740f5f78` |
| `layout/pll/reports/20261211-235758-ff0aeb16/draw.loop_filter_XC3.json` | 1024 | `6fc64cbe93948172ad2f1a76b80b73f75b195a8215bbc1556180bed490cafe8d` |
| `layout/pll/reports/20261211-235758-ff0aeb16/draw.loop_filter_XC3.params.json` | 305 | `b5644856b66a0ffd18b82842020ebd552f5cfdbc822b4de4c5825498d31c81a7` |
| `layout/pll/reports/20261211-235758-ff0aeb16/drc.json` | 23252 | `2d9e2e4c81d8a58d2e8cf6443a5dd3621a954e9bfe89ff32441131b1c9f77254` |
| `layout/pll/reports/20261211-235758-ff0aeb16/extract.json` | 666733 | `73e7f9dd901161413add86bcf563cab8aa4439d63f8fc4005fd56d87e0b689f7` |
| `layout/pll/reports/20261211-235758-ff0aeb16/extract.pll_clk_buf.json` | 12360 | `a51f8eb850f97764efb64bc73d1cfa0dc88501da6e84450caf724b94f3798433` |
| `layout/pll/reports/20261211-235758-ff0aeb16/extract.pll_divider_intN.json` | 436192 | `2a8821b62d179f56620449f5266e2f0b247e23c2a10c78484433d588713283ac` |
| `layout/pll/reports/20261211-235758-ff0aeb16/extract.pll_loop_filter.json` | 10773 | `b8af59faaad3fe6434bbcd80ec6676aca4ba83aad4bfd0bec628eeaaefd35474` |
| `layout/pll/reports/20261211-235758-ff0aeb16/extract.pll_pfd_cp.json` | 100038 | `42ef40008907cf5cad5ef1e48ac8864b7522c3f3c55d5eae9686558649014e4c` |
| `layout/pll/reports/20261211-235758-ff0aeb16/extract.pll_vco_ring5.json` | 46336 | `e2132b365a9fd99a7532c5f83a7f8c13915fa788a2a26b9b84682c3a0ec358d1` |
| `layout/pll/reports/20261211-235758-ff0aeb16/gen.clk_buf_nfet_w12_l0p15.json` | 2695 | `b736361c5b55d435d7cb9340836c226cd23f5e0cca44e59b8f870ca202e84011` |
| `layout/pll/reports/20261211-235758-ff0aeb16/gen.clk_buf_nfet_w1_l0p15.json` | 2690 | `3f27d7359596bd36c88895d5d400f1911dc484e9fb9f38a8d3e495e9d35c6df6` |
| `layout/pll/reports/20261211-235758-ff0aeb16/gen.clk_buf_pfet_w24_l0p15.json` | 2695 | `f7eb8cb4dd5b8bb04b3476af82381bd0b5728014cb9d5b22548483b00d9bbafe` |
| `layout/pll/reports/20261211-235758-ff0aeb16/gen.clk_buf_pfet_w2_l0p15.json` | 2674 | `8e1aeb92864b85d2d8bfdcdf90756e979621a3f79de2a03b7ffcf3c249dadb80` |
| `layout/pll/reports/20261211-235758-ff0aeb16/gen.loop_filter_resxhigh_w1_l2p53.json` | 2277 | `cf93ee3071a6c64ac3480e8199d8625caa8a08cfb642b2bda39e69e15de83aa8` |
| `layout/pll/reports/20261211-235758-ff0aeb16/gen.loop_filter_resxhigh_w1_l5.json` | 2257 | `4284ff157cf0d922c28d8d5a6b6eaf40b82d660bc0c1314a139a07d3abebe11d` |
| `layout/pll/reports/20261211-235758-ff0aeb16/gen.pfd_cp_nfet_w10_l0p15.json` | 2693 | `de667c20d8f1894d0f77ff614d6dd976f55375a247357c34bd50a88a6e73487f` |
| `layout/pll/reports/20261211-235758-ff0aeb16/gen.pfd_cp_nfet_w10_l1.json` | 2296 | `1969a10a6f92dac8543817cbb354de9558560ef24bbf1e8eaa5ac55ae206e079` |
| `layout/pll/reports/20261211-235758-ff0aeb16/gen.pfd_cp_nfet_w1_l0p15_row0.json` | 6560 | `e8a89f5d6e0c3ca0980fe5e1dd44b3e596e2b4cd1515e9ae46545b222e9c6408` |
| `layout/pll/reports/20261211-235758-ff0aeb16/gen.pfd_cp_nfet_w1_l0p15_row1.json` | 6560 | `3b5638bb7f0e9688d73e5659af21345be20b35d16b706af64edfc53aa2486e82` |
| `layout/pll/reports/20261211-235758-ff0aeb16/gen.pfd_cp_nfet_w1_l0p15_row2.json` | 6560 | `c1bfa42ab33fce78b3f516f380da98802adc7efcc4b25c936ed2be8123b0715d` |
| `layout/pll/reports/20261211-235758-ff0aeb16/gen.pfd_cp_nfet_w1_l0p3.json` | 6058 | `6842c368fe1bb150f5645f8c4caf04a281c2fd0d283d35d4997859c2a15d23c3` |
| `layout/pll/reports/20261211-235758-ff0aeb16/gen.pfd_cp_nfet_w1_l1.json` | 3076 | `aa9daacec876b0e27cd0dcbc553ff28b85db53ce924c9679f1ead8f9d0e60102` |
| `layout/pll/reports/20261211-235758-ff0aeb16/gen.pfd_cp_nfet_w2_l1.json` | 3048 | `d0d0448cae6eff8a3c132f84a7a083e788541423bd3ae1c4af5c9bf2fc369083` |
| `layout/pll/reports/20261211-235758-ff0aeb16/gen.pfd_cp_pfet_w20_l0p15.json` | 2693 | `15752095c3bbf975fe32b3add4c421455c9af7133e6c73015f685f4c6b618dcf` |
| `layout/pll/reports/20261211-235758-ff0aeb16/gen.pfd_cp_pfet_w20_l1.json` | 2296 | `07e21cd9b2a4df24190df00a46aa0b00e840283ba70e4a00204fd09979d0469b` |
| `layout/pll/reports/20261211-235758-ff0aeb16/gen.pfd_cp_pfet_w2_l0p15_row0.json` | 6462 | `7bac0615d1d6f636dbb64bcb03889b6630ed28159b41af809cbd8f7d47018625` |
| `layout/pll/reports/20261211-235758-ff0aeb16/gen.pfd_cp_pfet_w2_l0p15_row1.json` | 6462 | `c90196abec7699dd70efa3bb0de2070d1624f46adc4892dde4a8cb8b004af726` |
| `layout/pll/reports/20261211-235758-ff0aeb16/gen.pfd_cp_pfet_w2_l0p15_row2.json` | 6462 | `eef2b8b173b3ec618f09960dc5c394eec1988c0baa0b3a071ea7e603ca33c797` |
| `layout/pll/reports/20261211-235758-ff0aeb16/gen.pfd_cp_pfet_w2_l0p3.json` | 6014 | `c1f3b802e810db8f437afff61ae78a89c44224725218362194e38aaa4904d7cb` |
| `layout/pll/reports/20261211-235758-ff0aeb16/gen.pfd_cp_pfet_w2_l1.json` | 3046 | `5053813298ea9e4d9749590b20f5374e0db7de4c89edff073a435b8897d6926b` |
| `layout/pll/reports/20261211-235758-ff0aeb16/gen.pfd_cp_pfet_w4_l1.json` | 2302 | `a80b5e3d3ea409f3068b7adaee2658c8c4764734a31bd3a7f48a0750b46cbaec` |
| `layout/pll/reports/20261211-235758-ff0aeb16/gen.pfd_cp_resxhigh_w1_l300.json` | 2255 | `7eb8ca27e22412535ad42358af2a154cef160e34350c1b51ece62c2ba85714b7` |
| `layout/pll/reports/20261211-235758-ff0aeb16/gen.vco_ring5_nfet_w2_l0p15.json` | 6474 | `217f7f14096259a62e7a1535da7ea5d7b9841fbe5c8d47209f3805c546a07f4e` |
| `layout/pll/reports/20261211-235758-ff0aeb16/gen.vco_ring5_nfet_w2_l0p5.json` | 6022 | `09e2d8489447e3cfdd94e1290fe2710a8b6a657bcaa9ba3d97489443c177234f` |
| `layout/pll/reports/20261211-235758-ff0aeb16/gen.vco_ring5_nfet_w8_l0p15.json` | 2693 | `911bde7a46751d0ad7e487fa37021be9d58edc84e26caeb5965b7a08423a8928` |
| `layout/pll/reports/20261211-235758-ff0aeb16/gen.vco_ring5_pfet_w16_l0p15.json` | 2697 | `f46d8ea9f9b9047f02e218711bf3131309f9fdf1668086dfb654547e86b802e8` |
| `layout/pll/reports/20261211-235758-ff0aeb16/gen.vco_ring5_pfet_w4_l0p15.json` | 6612 | `8d8c500b5d1db17db3186dca3e25feca9fb2f628688138408de02da4e6d33348` |
| `layout/pll/reports/20261211-235758-ff0aeb16/gen.vco_ring5_pfet_w4_l0p5.json` | 6160 | `3ec84ef25f33bf0bc07c07112f93351fdbc926ace7c0886785cab79c1c70ef54` |
| `layout/pll/reports/20261211-235758-ff0aeb16/loop_filter_XC1.gds` | 246 | `731c8bb91fde6a337fcc4be9ed3e7d67fb892b4c099f652895631924f8ac056f` |
| `layout/pll/reports/20261211-235758-ff0aeb16/loop_filter_XC2.gds` | 246 | `2f1064f7dc8d091776b7ef428fd3109d3f58a691c6c44072b099fff6d37fa06e` |
| `layout/pll/reports/20261211-235758-ff0aeb16/loop_filter_XC3.gds` | 246 | `d7a22ac46f7033965e16f567bd0e8f615c7c04e1d9b54ec3a2c6fca1ce43c5d1` |
| `layout/pll/reports/20261211-235758-ff0aeb16/loop_filter_resxhigh_w1_l2p53.gds` | 968 | `95a4eb1cd67ffb5d54c141e39173c297b3757f23bd9184726adc94819139080d` |
| `layout/pll/reports/20261211-235758-ff0aeb16/loop_filter_resxhigh_w1_l5.gds` | 956 | `931ae889a0c4264da4ec98f736da9838e9e5c90b14c2201c7ca9d6c80fa815a2` |
| `layout/pll/reports/20261211-235758-ff0aeb16/pfd_cp_nfet_w10_l0p15.gds` | 1072 | `6a9f8434fcbf7fa94b5dc422ebfaa9815878d79cbcaceae5a849dbcee4223444` |
| `layout/pll/reports/20261211-235758-ff0aeb16/pfd_cp_nfet_w10_l1.gds` | 1060 | `2565c88f37f226cbcba637215b31c672c5b15744da3969155933212d30a60135` |
| `layout/pll/reports/20261211-235758-ff0aeb16/pfd_cp_nfet_w1_l0p15_row0.gds` | 4924 | `422b1008bb7fc82b6686f4396aebe3986b164ed7fb5fb61a1d52b8eaaba51659` |
| `layout/pll/reports/20261211-235758-ff0aeb16/pfd_cp_nfet_w1_l0p15_row1.gds` | 4924 | `7bcb09f41b4bc099d03bad5e3bb5c9205963d89cbb73f5d04b7cb41362182109` |
| `layout/pll/reports/20261211-235758-ff0aeb16/pfd_cp_nfet_w1_l0p15_row2.gds` | 4924 | `a0332251a913a1a770c3ec9a7722590cc4f5c85cbd923bf455a98e11f8e55c73` |
| `layout/pll/reports/20261211-235758-ff0aeb16/pfd_cp_nfet_w1_l0p3.gds` | 4970 | `1d77458f72dd4460faeffd64e6b82314ab67de0635a8bff7543b71c0ef04a01e` |
| `layout/pll/reports/20261211-235758-ff0aeb16/pfd_cp_nfet_w1_l1.gds` | 1828 | `eb0e51dd78d8ca0bd8bbf4daf291035544faba09221683e8fa5d23a4cb195e89` |
| `layout/pll/reports/20261211-235758-ff0aeb16/pfd_cp_nfet_w2_l1.gds` | 1828 | `38f68239d1202d7ae0bb4f870b020ccecee92fc4580948360f1954d76479b6fc` |
| `layout/pll/reports/20261211-235758-ff0aeb16/pfd_cp_pfet_w20_l0p15.gds` | 1136 | `fa5e192ce95607d9b5dc21806e79b822d2bbf84d6b5aa5b1da1f9f2d98926c27` |
| `layout/pll/reports/20261211-235758-ff0aeb16/pfd_cp_pfet_w20_l1.gds` | 1124 | `d501ca65efa411c0d103cfa96d795af4caf94ce10395dd77439f57fc18b9588d` |
| `layout/pll/reports/20261211-235758-ff0aeb16/pfd_cp_pfet_w2_l0p15_row0.gds` | 4988 | `824ce43ea42eafec68a0627cd21efe3739bf131b126faf30272c1fe24160d880` |
| `layout/pll/reports/20261211-235758-ff0aeb16/pfd_cp_pfet_w2_l0p15_row1.gds` | 4988 | `901f10d40ba6454494aa597e6178aa06589c359b6e24101884b83864b4ee1b85` |
| `layout/pll/reports/20261211-235758-ff0aeb16/pfd_cp_pfet_w2_l0p15_row2.gds` | 4988 | `86d3514d1ee00a4b5dc51c2f7e7cf6743f5b8059530355947681bd907857a399` |
| `layout/pll/reports/20261211-235758-ff0aeb16/pfd_cp_pfet_w2_l0p3.gds` | 5034 | `393114482070d274ad12ed7165c31867f6e3678a56bc29de21427b275429fbb9` |
| `layout/pll/reports/20261211-235758-ff0aeb16/pfd_cp_pfet_w2_l1.gds` | 1892 | `c93181c6608571abaac9f2a5676a457f354e9bb5d1d3597e3eae11394efc0a67` |
| `layout/pll/reports/20261211-235758-ff0aeb16/pfd_cp_pfet_w4_l1.gds` | 1124 | `5cdaccd4742ba3c4bdd7430456ff098d3bec3158dd641b55627585a6c3716959` |
| `layout/pll/reports/20261211-235758-ff0aeb16/pfd_cp_resxhigh_w1_l300.gds` | 950 | `b09db95e3ec15ddf5832ccff56514e70924b9526bd3bee40c7247c150f0e490b` |
| `layout/pll/reports/20261211-235758-ff0aeb16/plan.json` | 64954 | `cc824189b6405f275e27332589c49a43ccb7309d528a9918669df989aa4d7fde` |
| `layout/pll/reports/20261211-235758-ff0aeb16/pll_clk_buf.extract.spice` | 597 | `70c4163365277f0aed2baf66f78fa9c46a6b744ca56affe5b1f3c051070dc60a` |
| `layout/pll/reports/20261211-235758-ff0aeb16/pll_clk_buf.gds` | 4634 | `6aece65b54dd2cc9ea59d5988cae69e354065b01174e1001b78edba0450d3104` |
| `layout/pll/reports/20261211-235758-ff0aeb16/pll_divider_intN.extract.spice` | 90218 | `613c7e7a3be1628bc7d0577ad7fb1f499a55f4c0d2c50dfc681834d812488cfa` |
| `layout/pll/reports/20261211-235758-ff0aeb16/pll_divider_intN.gds` | 358788 | `8ea52579e59987fb50a43db40949cc924de67f39c34173794324abbd705774c0` |
| `layout/pll/reports/20261211-235758-ff0aeb16/pll_loop_filter.extract.spice` | 606 | `16fa5164e7e5d653f75ee2927d2efedb8a184a87f197776285bb43cbe4e4298d` |
| `layout/pll/reports/20261211-235758-ff0aeb16/pll_loop_filter.gds` | 2886 | `1833a51401427391eaa0a155aa9e112fafe7d809012cc59b910849f40180868a` |
| `layout/pll/reports/20261211-235758-ff0aeb16/pll_pfd_cp.extract.spice` | 7537 | `ce6dbe1cab557300ac8d85042d3971ed5b84c46fafc717458c47c4500e770c13` |
| `layout/pll/reports/20261211-235758-ff0aeb16/pll_pfd_cp.gds` | 52276 | `fb7631d79808c869ae20a185c35fc42830e4a9b455003ab2a960fc2115426460` |
| `layout/pll/reports/20261211-235758-ff0aeb16/pll_top.gds` | 441256 | `a8534378565da71bfde05f138e6582d1a9a2d5f27bb350e34cfae055c2d39662` |
| `layout/pll/reports/20261211-235758-ff0aeb16/pll_top.spice` | 103809 | `5daa4954b9ee31982c8c15209af7663385b0d6452b92a225d7a7b7a82c5e5050` |
| `layout/pll/reports/20261211-235758-ff0aeb16/pll_vco_ring5.extract.spice` | 3268 | `ed19cd467cd7e1794cf1a6c99603789e66f4616db26637844259eda04ad23feb` |
| `layout/pll/reports/20261211-235758-ff0aeb16/pll_vco_ring5.gds` | 22560 | `967fbc29e519cc494e719c539eb054b090a3883aa1d34e656e129c37b6133ac8` |
| `layout/pll/reports/20261211-235758-ff0aeb16/render.json` | 8108 | `7f3f910439fb978e35a485a77ea8aa22482dac33c624f11cda299192e73321f0` |
| `layout/pll/reports/20261211-235758-ff0aeb16/renders/overview.png` | 40676 | `bc183c89be7f5d5b34be70cd60a00a50fa12a83277b18f0b7286adade9d50962` |
| `layout/pll/reports/20261211-235758-ff0aeb16/report.md` | 112 | `c775f93c723be846c171241e67d8dd7091e3286248cf0b77e101a9d0984fc10a` |
| `layout/pll/reports/20261211-235758-ff0aeb16/route-spot-check/build.json` | 11983 | `37904015a8776291d0b5bb887bfcd65d1734c35c818679978a4874c2b2251e4f` |
| `layout/pll/reports/20261211-235758-ff0aeb16/route-spot-check/compose.clk_buf.request.json` | 28246 | `93f08f7f7eae0e12c23220e467e5a31b6931e5f6462fa9a7344efd50ce86472a` |
| `layout/pll/reports/20261211-235758-ff0aeb16/route-spot-check/compose.clk_buf.response.json` | 14464 | `0104385af57879c4a14f5340abf9efaf0d34022dcf72bc1ab2d0c5f3a8f0d227` |
| `layout/pll/reports/20261211-235758-ff0aeb16/route-spot-check/compose.divider_intN.request.json` | 145674 | `8a06a20a3bd608e7596ea6a8cb9688b3dde72b8348fe59522d6a68538dd5f932` |
| `layout/pll/reports/20261211-235758-ff0aeb16/route-spot-check/compose.divider_intN.response.json` | 94850 | `f87c903fbceb4da6a106a1c2856d440e35226fb285c7e1139905a652dcfe30ed` |
| `layout/pll/reports/20261211-235758-ff0aeb16/route-spot-check/compose.loop_filter.request.json` | 15490 | `d877d3e7eded3cf8698146ffbc7476c3d32126734fc1b0eaeb28565ba0547198` |
| `layout/pll/reports/20261211-235758-ff0aeb16/route-spot-check/compose.loop_filter.response.json` | 11980 | `5ae9855a26e723bca116b5eca719f740d1a9bd93670df73d5baf17db030479a2` |
| `layout/pll/reports/20261211-235758-ff0aeb16/route-spot-check/compose.pfd_cp.request.json` | 235757 | `279de91f0c15af39186e72f40bd5cb80b0291db7832aad761f15d8d638ec5cfb` |
| `layout/pll/reports/20261211-235758-ff0aeb16/route-spot-check/compose.pfd_cp.response.json` | 109735 | `583cd1229e44d74309c16c7114b0a0dfb652801eed82fb898ab6b436b37b5374` |
| `layout/pll/reports/20261211-235758-ff0aeb16/route-spot-check/compose.top.request.json` | 354599 | `87321d7e4443717ee2cc9b4148b765a113235a5585d643768d9b884cf3d99b43` |
| `layout/pll/reports/20261211-235758-ff0aeb16/route-spot-check/compose.top.response.json` | 16643 | `1008a427f574b815d71f92c61ad0209e1421890ad7699ad22a18f30033cb1cbb` |
| `layout/pll/reports/20261211-235758-ff0aeb16/route-spot-check/compose.vco_ring5.request.json` | 97027 | `426b0037a2cfe3aef145e822ad11c8d1d40614324f83e4d28ef200e0a3c7b2cc` |
| `layout/pll/reports/20261211-235758-ff0aeb16/route-spot-check/compose.vco_ring5.response.json` | 47110 | `e887937519dd4c2dd727fcaeb8fd1612a70e7caba7d61d78017bb1d7f00663fa` |
| `layout/pll/reports/20261211-235758-ff0aeb16/route-spot-check/drc.json` | 19742 | `2b210562958396e686b577569195c3813af7bcd1e2af8383f364b309871aeee1` |
| `layout/pll/reports/20261211-235758-ff0aeb16/route-spot-check/extract.json` | 615256 | `ba376db810de2c0d53809813e33fdd5aa45fda34ec17d02d07ceb4680083a9d5` |
| `layout/pll/reports/20261211-235758-ff0aeb16/route-spot-check/gen.clk_buf_nfet_w12_l0p15.json` | 3747 | `eb992deb82c9cdd838c497f0ad79572390f707dc7db402b3dfbdd5f095696967` |
| `layout/pll/reports/20261211-235758-ff0aeb16/route-spot-check/gen.clk_buf_nfet_w1_l0p15.json` | 3755 | `77ae91cc7ac6af089de1625090d39391633d50605880457112e740c3b6a0e338` |
| `layout/pll/reports/20261211-235758-ff0aeb16/route-spot-check/gen.clk_buf_pfet_w24_l0p15.json` | 3758 | `33aca8fffd010d383fdec3ba38a6176794edc86987e9174e6dfeb98f64415c01` |
| `layout/pll/reports/20261211-235758-ff0aeb16/route-spot-check/gen.clk_buf_pfet_w2_l0p15.json` | 3737 | `ac4fa716e2f1399c638cb6ff8d42088737e04bbeb2d96f74decdd515167eb591` |
| `layout/pll/reports/20261211-235758-ff0aeb16/route-spot-check/gen.loop_filter_resxhigh_w1_l2p53.json` | 2277 | `cf93ee3071a6c64ac3480e8199d8625caa8a08cfb642b2bda39e69e15de83aa8` |
| `layout/pll/reports/20261211-235758-ff0aeb16/route-spot-check/gen.loop_filter_resxhigh_w1_l5.json` | 2257 | `4284ff157cf0d922c28d8d5a6b6eaf40b82d660bc0c1314a139a07d3abebe11d` |
| `layout/pll/reports/20261211-235758-ff0aeb16/route-spot-check/gen.pfd_cp_nfet_w10_l0p15.json` | 3745 | `1d4c6f1ca2fe537f8251b67c92c35c8baed034f3d9b70d8a82fa7b94e92429b9` |
| `layout/pll/reports/20261211-235758-ff0aeb16/route-spot-check/gen.pfd_cp_nfet_w10_l1.json` | 3348 | `98ba83d318a70cea031be97844e5e5b4bd9d903ddfba5f45942dcbdf5c904b98` |
| `layout/pll/reports/20261211-235758-ff0aeb16/route-spot-check/gen.pfd_cp_nfet_w1_l0p15_row0.json` | 8030 | `2db58df7384ea8943289e6de7d553a6273563b967db6a13a649adf10bf9880fe` |
| `layout/pll/reports/20261211-235758-ff0aeb16/route-spot-check/gen.pfd_cp_nfet_w1_l0p15_row1.json` | 8030 | `760e292b92eae48271d9db1c786de0cc52b58f7910d1ff629abc783476070ba7` |
| `layout/pll/reports/20261211-235758-ff0aeb16/route-spot-check/gen.pfd_cp_nfet_w1_l0p15_row2.json` | 8030 | `9f7662d8c50ca726ade7087becf67473e6af201535c0f3670cf7219164e3a14b` |
| `layout/pll/reports/20261211-235758-ff0aeb16/route-spot-check/gen.pfd_cp_nfet_w1_l0p3.json` | 7420 | `36434f0c106441f7abb8504ab9d893b9c211dfdd119779c133714cd991f5c31d` |
| `layout/pll/reports/20261211-235758-ff0aeb16/route-spot-check/gen.pfd_cp_nfet_w1_l1.json` | 4209 | `005e17b139e688f0ca2f333069e76a1c04c9f6d0e4d3fde92520302d092b2081` |
| `layout/pll/reports/20261211-235758-ff0aeb16/route-spot-check/gen.pfd_cp_nfet_w2_l1.json` | 4181 | `855a835dab597772a5ce84c56a3345c011c3d175021ae659775e6760c0210835` |
| `layout/pll/reports/20261211-235758-ff0aeb16/route-spot-check/gen.pfd_cp_pfet_w20_l0p15.json` | 3756 | `d9a700cdcbf2924a347009dbdfbe2bc7a4941c3c62d18beb01b62102bbf3e99a` |
| `layout/pll/reports/20261211-235758-ff0aeb16/route-spot-check/gen.pfd_cp_pfet_w20_l1.json` | 3359 | `2299eb6326416c574489e31dbf248e3c0b970a62d95cbe67e4a96020ed9fde6e` |
| `layout/pll/reports/20261211-235758-ff0aeb16/route-spot-check/gen.pfd_cp_pfet_w2_l0p15_row0.json` | 7942 | `b595bf68573234a858d4819dca8ba6cc5127132d209cfd4336d82bf79ba0df3a` |
| `layout/pll/reports/20261211-235758-ff0aeb16/route-spot-check/gen.pfd_cp_pfet_w2_l0p15_row1.json` | 7942 | `62104520ddfc0101076ee2374d686590299f05ad3b456290d3e052a5a94dc421` |
| `layout/pll/reports/20261211-235758-ff0aeb16/route-spot-check/gen.pfd_cp_pfet_w2_l0p15_row2.json` | 7942 | `96da32b6a6e0296be34f2b7dd79322821d1b9b5d120e98c87343575701e001d3` |
| `layout/pll/reports/20261211-235758-ff0aeb16/route-spot-check/gen.pfd_cp_pfet_w2_l0p3.json` | 7334 | `84d212d701ae382ef5d387a76bf2bd9b5b7de4417913badb7f5367cd074babe2` |
| `layout/pll/reports/20261211-235758-ff0aeb16/route-spot-check/gen.pfd_cp_pfet_w2_l1.json` | 4191 | `515859639a796d5735e1b4349a5ce2d36de8081c72208a6a47a89b29b2d9ab4b` |
| `layout/pll/reports/20261211-235758-ff0aeb16/route-spot-check/gen.pfd_cp_pfet_w4_l1.json` | 3350 | `4a38f2419828579991f4b2fcda5cf9e200b0176b19079aa764fdd7d3212a2f2a` |
| `layout/pll/reports/20261211-235758-ff0aeb16/route-spot-check/gen.pfd_cp_resxhigh_w1_l300.json` | 2255 | `7eb8ca27e22412535ad42358af2a154cef160e34350c1b51ece62c2ba85714b7` |
| `layout/pll/reports/20261211-235758-ff0aeb16/route-spot-check/gen.vco_ring5_nfet_w2_l0p15.json` | 7671 | `de305b668369cf61996232db66ca54871ed87a725df19f06460e646c22e07ca3` |
| `layout/pll/reports/20261211-235758-ff0aeb16/route-spot-check/gen.vco_ring5_nfet_w2_l0p5.json` | 7261 | `94c5e99bd78da61d248b018a24e0fb4fbfb6b2a287e2cbd4fae0d757a01024a7` |
| `layout/pll/reports/20261211-235758-ff0aeb16/route-spot-check/gen.vco_ring5_nfet_w8_l0p15.json` | 3745 | `3bc99d8d4e885b612f76fba1162be1d39bcb62825bbf2506cfe5e00abf7c97f5` |
| `layout/pll/reports/20261211-235758-ff0aeb16/route-spot-check/gen.vco_ring5_pfet_w16_l0p15.json` | 3758 | `df57f7846694d475f90fb66598b2f934089813f4f12ff03b43069fe3d205b309` |
| `layout/pll/reports/20261211-235758-ff0aeb16/route-spot-check/gen.vco_ring5_pfet_w4_l0p15.json` | 7687 | `7a989aef7307540316d94c1665cfdcc939734726e4022c726132044e44c10c51` |
| `layout/pll/reports/20261211-235758-ff0aeb16/route-spot-check/gen.vco_ring5_pfet_w4_l0p5.json` | 7289 | `aa87412a8933c20c0f672f1441e2523871e2e555dc7ffd5a466585440529dc62` |
| `layout/pll/reports/20261211-235758-ff0aeb16/route-spot-check/lvs.json` | 131726 | `af481dd6f3eca86d437bd72ee65997b6bbcdf32a6b5e6ec7b9c48491f19ce96f` |
| `layout/pll/reports/20261211-235758-ff0aeb16/route-spot-check/lvs.libcell.sky130_fd_sc_hd__and2_2.json` | 10951 | `36c65f99b9a428afe772d109375b9fdf38f88392e2c1d7e0ffd2d67c04eee01d` |
| `layout/pll/reports/20261211-235758-ff0aeb16/route-spot-check/lvs.libcell.sky130_fd_sc_hd__and2_2.request.json` | 591 | `60e378735eac5da2f5c99ec2f7369cb37872d2317a94e388f8fd75790dc66242` |
| `layout/pll/reports/20261211-235758-ff0aeb16/route-spot-check/lvs.libcell.sky130_fd_sc_hd__and3_2.json` | 11426 | `a7043c52dc56a7f8eb6519bf50bb8d016ee12d94e30124ae4fa19589aad5fc1a` |
| `layout/pll/reports/20261211-235758-ff0aeb16/route-spot-check/lvs.libcell.sky130_fd_sc_hd__and3_2.request.json` | 591 | `b0bc1ec01fdfef832fd8c6853624540cf6e43f6fb6c460f57ec4ea0b6c994e91` |
| `layout/pll/reports/20261211-235758-ff0aeb16/route-spot-check/lvs.libcell.sky130_fd_sc_hd__and4_2.json` | 11917 | `2538a149ba9bcf4c63128bfb6948af18c177ab79b3516b5fb5ee1095c8379d1b` |
| `layout/pll/reports/20261211-235758-ff0aeb16/route-spot-check/lvs.libcell.sky130_fd_sc_hd__and4_2.request.json` | 591 | `d70354a58178f64dab7d91b09066b7fc592344e03580df3364f013195d78a79b` |
| `layout/pll/reports/20261211-235758-ff0aeb16/route-spot-check/lvs.libcell.sky130_fd_sc_hd__dfrtp_2.json` | 14401 | `e56a6335d82ed7fb7daa837a4cf066878798a491088147c7ef3dca6c627b0976` |
| `layout/pll/reports/20261211-235758-ff0aeb16/route-spot-check/lvs.libcell.sky130_fd_sc_hd__dfrtp_2.request.json` | 593 | `2602b71d00373d91e1c1567f8406f37d6d9652aed960df4e4fe8f7691478caa4` |
| `layout/pll/reports/20261211-235758-ff0aeb16/route-spot-check/lvs.libcell.sky130_fd_sc_hd__dfxtp_2.json` | 13600 | `f63dcb96b63c747c340eed40062a55275806c7f661f958cc34fdc995e24008ea` |
| `layout/pll/reports/20261211-235758-ff0aeb16/route-spot-check/lvs.libcell.sky130_fd_sc_hd__dfxtp_2.request.json` | 593 | `96c95369fa344161a40bf919374ece5b779013b236dad6245593e546110ee42e` |
| `layout/pll/reports/20261211-235758-ff0aeb16/route-spot-check/lvs.libcell.sky130_fd_sc_hd__inv_2.json` | 10206 | `62c6765659fbdfa422379d6b00a929168bfc0aca35a5e6517d8d8074257550ac` |
| `layout/pll/reports/20261211-235758-ff0aeb16/route-spot-check/lvs.libcell.sky130_fd_sc_hd__inv_2.request.json` | 589 | `d7667386abef09f2c6eddf3d419c130d5e4ed97f87c58d35fba1f8a45412f4c1` |
| `layout/pll/reports/20261211-235758-ff0aeb16/route-spot-check/lvs.libcell.sky130_fd_sc_hd__mux2_2.json` | 12231 | `36199daf2ca98ca6f1d860e9b94a7e0d69c2f5187517866008958b4f949ea05f` |
| `layout/pll/reports/20261211-235758-ff0aeb16/route-spot-check/lvs.libcell.sky130_fd_sc_hd__mux2_2.request.json` | 591 | `abcbd4b39ef5e8883e80d35f3331a901160468cfc67b08b9312c84f389d57e55` |
| `layout/pll/reports/20261211-235758-ff0aeb16/route-spot-check/lvs.libcell.sky130_fd_sc_hd__nor2_2.json` | 10676 | `fe1bf4ce2b3702874ad2fd2f8dad3b6ae89fbaa8cf9617aaab434e44f40b5b99` |
| `layout/pll/reports/20261211-235758-ff0aeb16/route-spot-check/lvs.libcell.sky130_fd_sc_hd__nor2_2.request.json` | 591 | `c869d716f14f09957bf5ab862927bda6c095757b052f2bcd92c7c28d0098db84` |
| `layout/pll/reports/20261211-235758-ff0aeb16/route-spot-check/lvs.libcell.sky130_fd_sc_hd__nor3_2.json` | 11152 | `17c6ba57448e057baa06a64e9ae8c062b6e30373e6c280917d200d52c71d9790` |
| `layout/pll/reports/20261211-235758-ff0aeb16/route-spot-check/lvs.libcell.sky130_fd_sc_hd__nor3_2.request.json` | 591 | `2c29c38ecebb054d70ceba90a890439e9d51e942dfd1ae80e4db407185403984` |
| `layout/pll/reports/20261211-235758-ff0aeb16/route-spot-check/lvs.libcell.sky130_fd_sc_hd__nor4_2.json` | 11642 | `83d1f75f129a98d9cf988f5e84516796e7696493ba1edeb61ab5c227e4fd6366` |
| `layout/pll/reports/20261211-235758-ff0aeb16/route-spot-check/lvs.libcell.sky130_fd_sc_hd__nor4_2.request.json` | 591 | `b5bd252cf55caf37d8da5844b5506fadff7552854015535975ac5e92a1d5faed` |
| `layout/pll/reports/20261211-235758-ff0aeb16/route-spot-check/lvs.libcell.sky130_fd_sc_hd__xnor2_2.json` | 11551 | `30194b047aad581c846c4fbc742330f941780d6b1aa27aa7adce4494bbce11b9` |
| `layout/pll/reports/20261211-235758-ff0aeb16/route-spot-check/lvs.libcell.sky130_fd_sc_hd__xnor2_2.request.json` | 593 | `134f11631f3e749864540071b773342b0420203eca25d968d2d54c9d14d5aeba` |
| `layout/pll/reports/20261211-235758-ff0aeb16/route-spot-check/lvs.libcell.sky130_fd_sc_hd__xor2_2.json` | 11542 | `b0d1d5e42fc32a3588e0dd1b7e51ec4743b6e27494486197860638a03ef440de` |
| `layout/pll/reports/20261211-235758-ff0aeb16/route-spot-check/lvs.libcell.sky130_fd_sc_hd__xor2_2.request.json` | 591 | `7a3331176caee053917964033b249b29d755d354524d66f7abbe59a75dda69c3` |
| `layout/pll/reports/20261211-235758-ff0aeb16/route-spot-check/lvs.request.json` | 506 | `7cc4b3c97a61aa86ae2f79ef0c7aebe790a130729ddd9db782b9f41914e098a9` |
| `layout/pll/reports/20261211-235758-ff0aeb16/route-spot-check/pll_top.gds` | 886308 | `c89a3ce3c4fdfa7a75642e2ea7bfa2c09fb4b3cdfad7ec7a243d667640ed6210` |
| `layout/pll/reports/20261211-235758-ff0aeb16/route-spot-check/pll_top.spice` | 114655 | `d0c5f21ca82d45e2561f9598602179aa472df260908b685a36e3beb0ca5569ea` |
| `layout/pll/reports/20261211-235758-ff0aeb16/route-spot-check/reference.device_map.json` | 138 | `6fee2a4fa81b13cf35c645967a72a9912e04fd51293eae36295cb7000ec51ee3` |
| `layout/pll/reports/20261211-235758-ff0aeb16/route-spot-check/reference.spice` | 31213 | `67755e725d399066c1a6f956e45d05c8f351cfeab5c082c385f6aa178a57adda` |
| `layout/pll/reports/20261211-235758-ff0aeb16/vco_ring5_nfet_w2_l0p15.gds` | 4982 | `b6e3481249f6ae1106cebb44ff5fe90ca60e0c01ae0c6e2b300d35161314d01f` |
| `layout/pll/reports/20261211-235758-ff0aeb16/vco_ring5_nfet_w2_l0p5.gds` | 4976 | `04107e3e2f992d22b79498c634a86d16dd118956afc127a0c836e93bdf4d7875` |
| `layout/pll/reports/20261211-235758-ff0aeb16/vco_ring5_nfet_w8_l0p15.gds` | 1078 | `e398c9c32b0af6d5a3a5a7c5d8215550a24eb5befdaeb38d642949ca4e55327d` |
| `layout/pll/reports/20261211-235758-ff0aeb16/vco_ring5_pfet_w16_l0p15.gds` | 1142 | `779dd355eedb7c03183423cdb55b537b95815bf57f69a25b62bb83500eb83d37` |
| `layout/pll/reports/20261211-235758-ff0aeb16/vco_ring5_pfet_w4_l0p15.gds` | 5046 | `0fa058d78e0cb2e1431eb677fbf3f705b0b6f5f13eef16ad53e0a94e29d79fea` |
| `layout/pll/reports/20261211-235758-ff0aeb16/vco_ring5_pfet_w4_l0p5.gds` | 5040 | `c52898509f8decaafafd1fe0769245d206626b0334c71788c3962d59919e2979` |
