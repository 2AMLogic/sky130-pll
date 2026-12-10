# PLL layout record: 20261210-042048-42896358

Device-level layout of the closed-loop PLL schematic (`design/top/netlist/top.spice`), drawn by `layout/bin/run-pll-layout-flow.sh` (issue #16). Read this file first; everything else in this directory is the raw `klt` evidence it summarises.

- **Spec row(s)**: none -- none. This flow draws a device-level, *unrouted* floorplan of design/top/netlist/top.spice and checks it against the schematic's own device set (issue #16) -- every record it mints says so itself under 'What this layout is not': no simulation is run from the layout, so it makes no claim against any spec/target-spec.md row. Area (row 18) is deliberately NOT cited: the placed sizes this record reports are an unrouted floorplan's extent, not a block area, and reporting them against a row whose target is 'a budget, not a result' would read as evidence toward an area number this flow cannot yet support. Revisit this declaration when routing closes (issue #18) and an area result becomes meaningful.
- **Supersedes**: `20261209-234417-5fbc3592` (the newest record when this one was minted; it is kept unedited)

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

The same build was re-run with `klt gen-compose`'s router enabled (`route-spot-check/`). Of 65 nets declared inside the blocks it drew 12 in full and 15 in part, leaving 38 with no geometry at all -- 216 of 492 two-pin legs drawn across the blocks and the top level. The router declined the rest, with its own reason per leg:

| Why a leg was not drawn | Legs |
| --- | --- |
| would cross an already-drawn route (the router's own route-vs-route collision check, klayout-tools#1057) | 177 |
| other | 63 |
| would come closer to an already-drawn route than the resolved deck's own same-layer minimum spacing (the router's spacing-aware collision check, new at `klayout-tools==0.6.0` -- it is why the routed spot-check's own DRC no longer reports `met1.space.1`) | 28 |
| would enter a block on the side its port does not face (the router's own-block approach rule: a leg may reach a port only from the direction the port faces, and a composed block exposes one port per net) | 8 |

(11 of these legs are the top level's inter-block legs -- see the top-level connectivity section below for the declared nets and the per-block terminals.)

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

This is the expected shape of the result, not a surprise: only 216 of 492 two-pin legs are drawn (see the table above), so almost every reference net and device is structurally unreachable from the layout side. `klt lvs` is run and its result recorded in full precisely so that claim rests on the tool's own comparison rather than on this record's own leg-reason tally -- per this repo's CLAUDE.md, a miss is recorded as a miss, never rounded up to "clean." What still stands between this and a clean compare is named below, per block and at the top level: the per-block routing residual, the inter-block legs the router declines, and the divider block's unexposed terminals.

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

The top level declared 5 net(s) between blocks -- `VDD`, `GND`, `CP`, `VCTRL`, `VCOCLK` -- and drew 3 of 11 legs (`VDD` in full). The chip's own terminals promoted to `pll_top` pins: `VDD`, `GND`, `REF`. The router's reason per declined leg:

| Why a leg was not drawn | Legs |
| --- | --- |
| would enter a block on the side its port does not face (the router's own-block approach rule: a leg may reach a port only from the direction the port faces, and a composed block exposes one port per net) | 7 |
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

- Record ID: `20261210-042048-42896358`
- Schematic netlist: `design/top/netlist/top.spice`
- `klt` version: `klt 0.10.1.dev1521+g615fc69ac98d` (see `layout/requirements.txt`)
- KLayout engine version: `0.30.14`
- PDK: `sky130A`, `open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`
- PDK pin cross-check: compare `version` above against `sim/pdk.json`'s `open_pdks_commit` -- this flow does not itself enforce the pin (unlike `sim/harness/pdk.py`), so a mismatch here is a manual reproducibility note, not a hard failure.
- Repo state: `42896358a0f05fabc15fc7b4d19c8240b37b3b63` on `feature/issue-18`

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

The raw bytes of this run are in the fleet artifact store, not in git (DR-012). Manifest: `manifests/artifacts/layout-pll-20261210-042048-42896358.manifest.json` (178 objects, 6498943 B). Paths cited above are the manifest `name`s. Pinned harness boilerplate (`.spiceinit`, the exact `lvs.request.json` bytes in `PINNED_BOILERPLATE`) is omitted by rule (DR-014, DR-015). Check them against the store, or fetch one hash-verified, with:

```
klt artifact verify manifests/artifacts/layout-pll-20261210-042048-42896358.manifest.json
klt artifact get manifests/artifacts/layout-pll-20261210-042048-42896358.manifest.json#<name> -o <out>
```

| name | size (B) | sha256 |
|---|---:|---|
| `layout/pll/reports/20261210-042048-42896358/build.json` | 3163 | `2ea2abdfd789684d5ddca3ca2b6b6edd796a2acf98584cade26898c2a6f23d55` |
| `layout/pll/reports/20261210-042048-42896358/cells.divider_intN.json` | 17764 | `075ca2c67f39fbc1f58dc79e6617a37523d34a8b4b0ac2a6ed7195937835e757` |
| `layout/pll/reports/20261210-042048-42896358/cells.top.json` | 46091 | `1344c343db4164716a7c8418668ef8e17cba7e59386f793fdc66099ea59ac9e0` |
| `layout/pll/reports/20261210-042048-42896358/clk_buf_nfet_w12_l0p15.gds` | 1072 | `219c4c9e3f3e17bbd70702f63f2d0a4b3b41c67986673f1fb983a22fe94caeea` |
| `layout/pll/reports/20261210-042048-42896358/clk_buf_nfet_w1_l0p15.gds` | 1072 | `a3cbb0313b377235a0d637a6493f286c1f0f462beb5d79c7893bbd2183be3675` |
| `layout/pll/reports/20261210-042048-42896358/clk_buf_pfet_w24_l0p15.gds` | 1136 | `eb92416392628d78bacbd23273c1b0b918a0e057269413c046c4317b52326e92` |
| `layout/pll/reports/20261210-042048-42896358/clk_buf_pfet_w2_l0p15.gds` | 1136 | `1be9fee71d4cd7da023a6d9aee617de3f00d7f3339c96a3c6463f40a31b98b48` |
| `layout/pll/reports/20261210-042048-42896358/compose.clk_buf.request.json` | 14372 | `0ef5e869075529119640e83ad920bb00d8dc7a5f0e43b3511d96e6caaf060bf5` |
| `layout/pll/reports/20261210-042048-42896358/compose.clk_buf.response.json` | 4135 | `210e7d046a3af6660b1f03894bd404b19d6bca460a2552e43e1077eaf6c5211c` |
| `layout/pll/reports/20261210-042048-42896358/compose.divider_intN.request.json` | 22307 | `8210647372760024d43bd659506a2d81bb586b40302125e1c30522d0efe4fc0c` |
| `layout/pll/reports/20261210-042048-42896358/compose.divider_intN.response.json` | 29616 | `bcab10a101ff31ba90c612160218440a7eaa837b75560c15943157dba51d19a6` |
| `layout/pll/reports/20261210-042048-42896358/compose.loop_filter.request.json` | 10945 | `1cc88a45f8c707a190abc17654373c745ee19a5fb10a88b85025aed6c5916601` |
| `layout/pll/reports/20261210-042048-42896358/compose.loop_filter.response.json` | 4671 | `93efc0a9796ba15ca665e3d4d312d06283252bbeb7b50b7f8c7ec7b6f5995988` |
| `layout/pll/reports/20261210-042048-42896358/compose.pfd_cp.request.json` | 99164 | `bb6e4da43a19063d2c81bce33329fedb6f3b05e5a5b9be89cd0f144952b127c1` |
| `layout/pll/reports/20261210-042048-42896358/compose.pfd_cp.response.json` | 13120 | `d7e502a49c413486e5410cbf46b97da75a0d50373b99cfa9def123deb3e05a10` |
| `layout/pll/reports/20261210-042048-42896358/compose.top.request.json` | 2443 | `44557556998e4f12fcfbfb0f810d8d03f99007e3e30cff30507ffd790c098459` |
| `layout/pll/reports/20261210-042048-42896358/compose.top.response.json` | 4276 | `782a126c17b6011888b2ccc5464eb774c8ea5b3355730d042fe1d2155471b137` |
| `layout/pll/reports/20261210-042048-42896358/compose.vco_ring5.request.json` | 40628 | `31472f92fb53c26f130cf5e0f109b0586695f1ca5abfc0bc3d18e76b0e0051e6` |
| `layout/pll/reports/20261210-042048-42896358/compose.vco_ring5.response.json` | 5652 | `a59c9c0d825ac4925ef8bc01066122217581efd5c5b1bebc0a3a38c08248c717` |
| `layout/pll/reports/20261210-042048-42896358/draw.loop_filter_XC1.json` | 1056 | `6b5d91607410aac0b536084c503c1955335506bcfa9f9c2173dd205e02ee51cb` |
| `layout/pll/reports/20261210-042048-42896358/draw.loop_filter_XC1.params.json` | 309 | `1c4f2d3c0c92fee86eaab21bf234a5251a8102d92b88e718e24cdc7033908a90` |
| `layout/pll/reports/20261210-042048-42896358/draw.loop_filter_XC2.json` | 1024 | `a0eaf377848683572f2bd9da902a1e2191fcd71f0f1e00d91f52183acff6fd2b` |
| `layout/pll/reports/20261210-042048-42896358/draw.loop_filter_XC2.params.json` | 305 | `f9914a5f3e0ed6e2ea20e33d1ae7017f77f991e32013384a3d758763740f5f78` |
| `layout/pll/reports/20261210-042048-42896358/draw.loop_filter_XC3.json` | 1024 | `6fc64cbe93948172ad2f1a76b80b73f75b195a8215bbc1556180bed490cafe8d` |
| `layout/pll/reports/20261210-042048-42896358/draw.loop_filter_XC3.params.json` | 305 | `b5644856b66a0ffd18b82842020ebd552f5cfdbc822b4de4c5825498d31c81a7` |
| `layout/pll/reports/20261210-042048-42896358/drc.json` | 23252 | `2d9e2e4c81d8a58d2e8cf6443a5dd3621a954e9bfe89ff32441131b1c9f77254` |
| `layout/pll/reports/20261210-042048-42896358/extract.json` | 666731 | `507d1d8438fddb84374b09d4c46f26c752637077b9b051b419ec33b65693ac72` |
| `layout/pll/reports/20261210-042048-42896358/extract.pll_clk_buf.json` | 12360 | `bab7ba2c844487dac8554613069d5992588a175d4e56509df56a259e0b50d828` |
| `layout/pll/reports/20261210-042048-42896358/extract.pll_divider_intN.json` | 436191 | `9b561dc1dc0cdb20df6281427425fd08c8bc09df09bd231cd8c4f7df6e489e41` |
| `layout/pll/reports/20261210-042048-42896358/extract.pll_loop_filter.json` | 10773 | `b27b2eff210e91db0155a12513d7dc1dbc3f93b3a2ea4707c513fe804e4735da` |
| `layout/pll/reports/20261210-042048-42896358/extract.pll_pfd_cp.json` | 100038 | `867b83bfb349758ff4ac99620c9f5be50af14cd38e8e01e1cc0aea44af1a3128` |
| `layout/pll/reports/20261210-042048-42896358/extract.pll_vco_ring5.json` | 46334 | `9cd8aa920c39fdbf06523d7041dec4ee33d4871b4543a70e07c8a7a44cb7a5a0` |
| `layout/pll/reports/20261210-042048-42896358/gen.clk_buf_nfet_w12_l0p15.json` | 2766 | `02ac30006cc2d592f029ca5706d03129e2951f69d608dafc0daf0a69f1f5f51a` |
| `layout/pll/reports/20261210-042048-42896358/gen.clk_buf_nfet_w1_l0p15.json` | 2761 | `30888fea40458749d698e160120f1a74a17b13afd4cf36135d3e238f82379127` |
| `layout/pll/reports/20261210-042048-42896358/gen.clk_buf_pfet_w24_l0p15.json` | 2766 | `e368670b349fd4a265afdcfcca259d778a954e0e6f33c8b433f5f160fc9c5426` |
| `layout/pll/reports/20261210-042048-42896358/gen.clk_buf_pfet_w2_l0p15.json` | 2745 | `e25b3da4948a777ab1062f76e9fa4b31043c15b784fb16cfdfa809aa081e9200` |
| `layout/pll/reports/20261210-042048-42896358/gen.loop_filter_resxhigh_w1_l2p53.json` | 2348 | `3621193daf25c7e5a8c9eabb06101c12023dfc6189f4b9410426073622421ac2` |
| `layout/pll/reports/20261210-042048-42896358/gen.loop_filter_resxhigh_w1_l5.json` | 2328 | `30987675a75b0d0dc57770af5eee6561f2bfdf5cf38c08c67bc1ea06edb66252` |
| `layout/pll/reports/20261210-042048-42896358/gen.pfd_cp_nfet_w10_l0p15.json` | 2764 | `8a5856bb9be15a9067c380e5687707207bdbd40a9f7e5555af2d6a848a2dfeb7` |
| `layout/pll/reports/20261210-042048-42896358/gen.pfd_cp_nfet_w10_l1.json` | 2367 | `0ce708e53d10fb42a68b0a909ea8d0b6030c4ad41ab48f5b15d418118e855929` |
| `layout/pll/reports/20261210-042048-42896358/gen.pfd_cp_nfet_w1_l0p15_row0.json` | 6631 | `a01fba78c4445217a3f78fecee2c9b1454f758eff98db7b6cf63fbf515e22a5f` |
| `layout/pll/reports/20261210-042048-42896358/gen.pfd_cp_nfet_w1_l0p15_row1.json` | 6631 | `03b9db034c53b9e959d47f26e9d5e929ba4a9376b971cf5bbf80204222b54adf` |
| `layout/pll/reports/20261210-042048-42896358/gen.pfd_cp_nfet_w1_l0p15_row2.json` | 6631 | `7a56b7940ba85fbedf98b143c720a602d0112dab26aef934ad1b19287ba6b6e0` |
| `layout/pll/reports/20261210-042048-42896358/gen.pfd_cp_nfet_w1_l0p3.json` | 6129 | `2064696fb8a64a3f504a5d8b066729aed4aaedfaf6965ea0908ab616fbb17019` |
| `layout/pll/reports/20261210-042048-42896358/gen.pfd_cp_nfet_w1_l1.json` | 3147 | `13ed0819119f086dc576335091ba7b263b1e5eba51c951b06afd24b405762421` |
| `layout/pll/reports/20261210-042048-42896358/gen.pfd_cp_nfet_w2_l1.json` | 3119 | `e95f76bf57b612204104471c862fa5df7d2a47be19556a1d1459a466c3cafcbe` |
| `layout/pll/reports/20261210-042048-42896358/gen.pfd_cp_pfet_w20_l0p15.json` | 2764 | `1104cdc52b8866c5f963d11aebd25f8153535d0e361d78875c4023e49e37b294` |
| `layout/pll/reports/20261210-042048-42896358/gen.pfd_cp_pfet_w20_l1.json` | 2367 | `72d3188832f5b01e19709a641af9b304238ad3db5eb611b47b278342de70ed04` |
| `layout/pll/reports/20261210-042048-42896358/gen.pfd_cp_pfet_w2_l0p15_row0.json` | 6533 | `efc6b11fc25586eafd087dc60c745e4a35543abdbe469045cafa7f9a05f17992` |
| `layout/pll/reports/20261210-042048-42896358/gen.pfd_cp_pfet_w2_l0p15_row1.json` | 6533 | `7ae78a68c078d9a4cad3055ad0ed18b680b04648e3acaa1ae4ce82af01d3acd9` |
| `layout/pll/reports/20261210-042048-42896358/gen.pfd_cp_pfet_w2_l0p15_row2.json` | 6533 | `7beb1921d7425222b4f88065aead638be469bd2c9660e9e5084d7bd6c6326914` |
| `layout/pll/reports/20261210-042048-42896358/gen.pfd_cp_pfet_w2_l0p3.json` | 6085 | `09d1b6dc9e2a5155d1fa13e5c45d2e54f081cb5f1c0be380e82b0f8d11b2be28` |
| `layout/pll/reports/20261210-042048-42896358/gen.pfd_cp_pfet_w2_l1.json` | 3117 | `21138d284bb01e74cd807ae4b519dec7916685635bc9d3d3e3ad7b79f3691174` |
| `layout/pll/reports/20261210-042048-42896358/gen.pfd_cp_pfet_w4_l1.json` | 2373 | `412a042112fe85031c23d141e6f7adffedac31f67d53bcd4a1b03967af32c222` |
| `layout/pll/reports/20261210-042048-42896358/gen.pfd_cp_resxhigh_w1_l300.json` | 2326 | `43b179180f5d02cdce2f712accd475ccd688ca9c76e109d0d2da59ce83599fbb` |
| `layout/pll/reports/20261210-042048-42896358/gen.vco_ring5_nfet_w2_l0p15.json` | 6545 | `9693856541a4f3b7337f13a97fc354b48c2189e26526393af63bd3cbda057453` |
| `layout/pll/reports/20261210-042048-42896358/gen.vco_ring5_nfet_w2_l0p5.json` | 6093 | `7f117783c666f91e9938f9332321167eb665da9103d145e6400a3fad6e350f1e` |
| `layout/pll/reports/20261210-042048-42896358/gen.vco_ring5_nfet_w8_l0p15.json` | 2764 | `7a9c0cedccf8e5943112cb8452a6b525fdcee519f9d14174000f315307c53ccd` |
| `layout/pll/reports/20261210-042048-42896358/gen.vco_ring5_pfet_w16_l0p15.json` | 2768 | `be82e11e65ba3b4f34b22a6f81b1bb7b4263a28064a0f77584b611811b13f7eb` |
| `layout/pll/reports/20261210-042048-42896358/gen.vco_ring5_pfet_w4_l0p15.json` | 6683 | `132f3c88d0404ab17cd886d2ddc9e14a7657b798feaeab300528e8f0e31efa91` |
| `layout/pll/reports/20261210-042048-42896358/gen.vco_ring5_pfet_w4_l0p5.json` | 6231 | `2d3bdbef8e7d58880a08bd1831a1a129ab48d14b0f988d7c6e3b35ae8211a967` |
| `layout/pll/reports/20261210-042048-42896358/loop_filter_XC1.gds` | 246 | `731c8bb91fde6a337fcc4be9ed3e7d67fb892b4c099f652895631924f8ac056f` |
| `layout/pll/reports/20261210-042048-42896358/loop_filter_XC2.gds` | 246 | `2f1064f7dc8d091776b7ef428fd3109d3f58a691c6c44072b099fff6d37fa06e` |
| `layout/pll/reports/20261210-042048-42896358/loop_filter_XC3.gds` | 246 | `d7a22ac46f7033965e16f567bd0e8f615c7c04e1d9b54ec3a2c6fca1ce43c5d1` |
| `layout/pll/reports/20261210-042048-42896358/loop_filter_resxhigh_w1_l2p53.gds` | 968 | `95a4eb1cd67ffb5d54c141e39173c297b3757f23bd9184726adc94819139080d` |
| `layout/pll/reports/20261210-042048-42896358/loop_filter_resxhigh_w1_l5.gds` | 956 | `931ae889a0c4264da4ec98f736da9838e9e5c90b14c2201c7ca9d6c80fa815a2` |
| `layout/pll/reports/20261210-042048-42896358/pfd_cp_nfet_w10_l0p15.gds` | 1072 | `6a9f8434fcbf7fa94b5dc422ebfaa9815878d79cbcaceae5a849dbcee4223444` |
| `layout/pll/reports/20261210-042048-42896358/pfd_cp_nfet_w10_l1.gds` | 1060 | `2565c88f37f226cbcba637215b31c672c5b15744da3969155933212d30a60135` |
| `layout/pll/reports/20261210-042048-42896358/pfd_cp_nfet_w1_l0p15_row0.gds` | 4924 | `422b1008bb7fc82b6686f4396aebe3986b164ed7fb5fb61a1d52b8eaaba51659` |
| `layout/pll/reports/20261210-042048-42896358/pfd_cp_nfet_w1_l0p15_row1.gds` | 4924 | `7bcb09f41b4bc099d03bad5e3bb5c9205963d89cbb73f5d04b7cb41362182109` |
| `layout/pll/reports/20261210-042048-42896358/pfd_cp_nfet_w1_l0p15_row2.gds` | 4924 | `a0332251a913a1a770c3ec9a7722590cc4f5c85cbd923bf455a98e11f8e55c73` |
| `layout/pll/reports/20261210-042048-42896358/pfd_cp_nfet_w1_l0p3.gds` | 4970 | `1d77458f72dd4460faeffd64e6b82314ab67de0635a8bff7543b71c0ef04a01e` |
| `layout/pll/reports/20261210-042048-42896358/pfd_cp_nfet_w1_l1.gds` | 1828 | `eb0e51dd78d8ca0bd8bbf4daf291035544faba09221683e8fa5d23a4cb195e89` |
| `layout/pll/reports/20261210-042048-42896358/pfd_cp_nfet_w2_l1.gds` | 1828 | `38f68239d1202d7ae0bb4f870b020ccecee92fc4580948360f1954d76479b6fc` |
| `layout/pll/reports/20261210-042048-42896358/pfd_cp_pfet_w20_l0p15.gds` | 1136 | `fa5e192ce95607d9b5dc21806e79b822d2bbf84d6b5aa5b1da1f9f2d98926c27` |
| `layout/pll/reports/20261210-042048-42896358/pfd_cp_pfet_w20_l1.gds` | 1124 | `d501ca65efa411c0d103cfa96d795af4caf94ce10395dd77439f57fc18b9588d` |
| `layout/pll/reports/20261210-042048-42896358/pfd_cp_pfet_w2_l0p15_row0.gds` | 4988 | `824ce43ea42eafec68a0627cd21efe3739bf131b126faf30272c1fe24160d880` |
| `layout/pll/reports/20261210-042048-42896358/pfd_cp_pfet_w2_l0p15_row1.gds` | 4988 | `901f10d40ba6454494aa597e6178aa06589c359b6e24101884b83864b4ee1b85` |
| `layout/pll/reports/20261210-042048-42896358/pfd_cp_pfet_w2_l0p15_row2.gds` | 4988 | `86d3514d1ee00a4b5dc51c2f7e7cf6743f5b8059530355947681bd907857a399` |
| `layout/pll/reports/20261210-042048-42896358/pfd_cp_pfet_w2_l0p3.gds` | 5034 | `393114482070d274ad12ed7165c31867f6e3678a56bc29de21427b275429fbb9` |
| `layout/pll/reports/20261210-042048-42896358/pfd_cp_pfet_w2_l1.gds` | 1892 | `c93181c6608571abaac9f2a5676a457f354e9bb5d1d3597e3eae11394efc0a67` |
| `layout/pll/reports/20261210-042048-42896358/pfd_cp_pfet_w4_l1.gds` | 1124 | `5cdaccd4742ba3c4bdd7430456ff098d3bec3158dd641b55627585a6c3716959` |
| `layout/pll/reports/20261210-042048-42896358/pfd_cp_resxhigh_w1_l300.gds` | 950 | `b09db95e3ec15ddf5832ccff56514e70924b9526bd3bee40c7247c150f0e490b` |
| `layout/pll/reports/20261210-042048-42896358/plan.json` | 64954 | `cc824189b6405f275e27332589c49a43ccb7309d528a9918669df989aa4d7fde` |
| `layout/pll/reports/20261210-042048-42896358/pll_clk_buf.extract.spice` | 597 | `70c4163365277f0aed2baf66f78fa9c46a6b744ca56affe5b1f3c051070dc60a` |
| `layout/pll/reports/20261210-042048-42896358/pll_clk_buf.gds` | 4634 | `6aece65b54dd2cc9ea59d5988cae69e354065b01174e1001b78edba0450d3104` |
| `layout/pll/reports/20261210-042048-42896358/pll_divider_intN.extract.spice` | 90218 | `613c7e7a3be1628bc7d0577ad7fb1f499a55f4c0d2c50dfc681834d812488cfa` |
| `layout/pll/reports/20261210-042048-42896358/pll_divider_intN.gds` | 358788 | `8ea52579e59987fb50a43db40949cc924de67f39c34173794324abbd705774c0` |
| `layout/pll/reports/20261210-042048-42896358/pll_loop_filter.extract.spice` | 606 | `16fa5164e7e5d653f75ee2927d2efedb8a184a87f197776285bb43cbe4e4298d` |
| `layout/pll/reports/20261210-042048-42896358/pll_loop_filter.gds` | 2886 | `1833a51401427391eaa0a155aa9e112fafe7d809012cc59b910849f40180868a` |
| `layout/pll/reports/20261210-042048-42896358/pll_pfd_cp.extract.spice` | 7537 | `ce6dbe1cab557300ac8d85042d3971ed5b84c46fafc717458c47c4500e770c13` |
| `layout/pll/reports/20261210-042048-42896358/pll_pfd_cp.gds` | 52276 | `fb7631d79808c869ae20a185c35fc42830e4a9b455003ab2a960fc2115426460` |
| `layout/pll/reports/20261210-042048-42896358/pll_top.gds` | 441256 | `a8534378565da71bfde05f138e6582d1a9a2d5f27bb350e34cfae055c2d39662` |
| `layout/pll/reports/20261210-042048-42896358/pll_top.spice` | 103809 | `5daa4954b9ee31982c8c15209af7663385b0d6452b92a225d7a7b7a82c5e5050` |
| `layout/pll/reports/20261210-042048-42896358/pll_vco_ring5.extract.spice` | 3268 | `ed19cd467cd7e1794cf1a6c99603789e66f4616db26637844259eda04ad23feb` |
| `layout/pll/reports/20261210-042048-42896358/pll_vco_ring5.gds` | 22560 | `967fbc29e519cc494e719c539eb054b090a3883aa1d34e656e129c37b6133ac8` |
| `layout/pll/reports/20261210-042048-42896358/render.json` | 8108 | `d8412d5a9e6c41f4b9025a47cebe96cb8c3e403fe47bfcff00b2b023041e7b7b` |
| `layout/pll/reports/20261210-042048-42896358/renders/overview.png` | 40676 | `bc183c89be7f5d5b34be70cd60a00a50fa12a83277b18f0b7286adade9d50962` |
| `layout/pll/reports/20261210-042048-42896358/report.md` | 112 | `c775f93c723be846c171241e67d8dd7091e3286248cf0b77e101a9d0984fc10a` |
| `layout/pll/reports/20261210-042048-42896358/route-spot-check/build.json` | 41749 | `9d5bb88abbe28bb15cf1d0f0083ed8a0bff44fc1bb14b7571e0dc1060172a0e2` |
| `layout/pll/reports/20261210-042048-42896358/route-spot-check/compose.clk_buf.request.json` | 23287 | `6de60f4af98c12dd181781341a3697bae74c3dae35f58880c473b57341921beb` |
| `layout/pll/reports/20261210-042048-42896358/route-spot-check/compose.clk_buf.response.json` | 25275 | `b75607859aacd604480329b75a23a6790e5dbbee08f61c831b0d49bf83c26b3d` |
| `layout/pll/reports/20261210-042048-42896358/route-spot-check/compose.divider_intN.request.json` | 22433 | `19a511f5917115d18cd2283bec9c23c2897ad2f93fd57c48e0e2ada00cc86ef5` |
| `layout/pll/reports/20261210-042048-42896358/route-spot-check/compose.divider_intN.response.json` | 29742 | `930935c6b0c56384c8dac9c6cc37ba9f03af94abc329ba0d8aaac1959550c840` |
| `layout/pll/reports/20261210-042048-42896358/route-spot-check/compose.loop_filter.request.json` | 12535 | `dae152519edb2b75ccbcd540223b11ef6e5b215665d47a3db182f6ad65da7440` |
| `layout/pll/reports/20261210-042048-42896358/route-spot-check/compose.loop_filter.response.json` | 13626 | `417e09a38353dfcd2ac92c9c73ade720e5adeeda8ae59efc1bc5a10d9ca6140c` |
| `layout/pll/reports/20261210-042048-42896358/route-spot-check/compose.pfd_cp.request.json` | 150810 | `b4b4af2578ac5841aa8eb06e760bd539ddbecd32a944339dbc93a84c4730c9da` |
| `layout/pll/reports/20261210-042048-42896358/route-spot-check/compose.pfd_cp.response.json` | 283648 | `ebe56d387915e342663be53966bd222805035791dc1bd0c9010b7ece8e3bf849` |
| `layout/pll/reports/20261210-042048-42896358/route-spot-check/compose.top.request.json` | 534517 | `39f842ba493aae9d3db2b197b50095ec116a65368143b7fb5895c55b3f17c30e` |
| `layout/pll/reports/20261210-042048-42896358/route-spot-check/compose.top.response.json` | 20711 | `62a49416d7f44b2949acce496c501819c4d54b8acf34828e6932fd899b035d84` |
| `layout/pll/reports/20261210-042048-42896358/route-spot-check/compose.vco_ring5.request.json` | 60925 | `f79edcbd126df5f3673a047a8e1ba08d9ed35a2464934b8403c20cc75d1e3828` |
| `layout/pll/reports/20261210-042048-42896358/route-spot-check/compose.vco_ring5.response.json` | 104176 | `6c372b852fa27a9d86364bffe0a41d7b656a1845155b922640bd78645cd77d22` |
| `layout/pll/reports/20261210-042048-42896358/route-spot-check/drc.json` | 20528 | `65771a40cee327cefad5a4a837685f5db4ad183600553468ff71297e7905e31e` |
| `layout/pll/reports/20261210-042048-42896358/route-spot-check/extract.json` | 623607 | `f0063d43da95284e3c601857be2381286c6fe4b8f7da6ca7d2cecdad92b8fbee` |
| `layout/pll/reports/20261210-042048-42896358/route-spot-check/gen.clk_buf_nfet_w12_l0p15.json` | 3818 | `f0b8c9e8588931ecea77940b03d828ac5dc9213914d2bf5f15be744b74877882` |
| `layout/pll/reports/20261210-042048-42896358/route-spot-check/gen.clk_buf_nfet_w1_l0p15.json` | 3826 | `49fcb94f968ae327c51783f56d7114adfe61edcc609e0e814f421f2309cabfc8` |
| `layout/pll/reports/20261210-042048-42896358/route-spot-check/gen.clk_buf_pfet_w24_l0p15.json` | 3829 | `428531a338bd7268bbd29e0823c2338ce2c846153c6677785dbc0772c53b7020` |
| `layout/pll/reports/20261210-042048-42896358/route-spot-check/gen.clk_buf_pfet_w2_l0p15.json` | 3808 | `9a6e80ac1ff2add9cc86ca9f54a84b1f6234939fe95b2653fd02c05fc381e3eb` |
| `layout/pll/reports/20261210-042048-42896358/route-spot-check/gen.loop_filter_resxhigh_w1_l2p53.json` | 2348 | `3621193daf25c7e5a8c9eabb06101c12023dfc6189f4b9410426073622421ac2` |
| `layout/pll/reports/20261210-042048-42896358/route-spot-check/gen.loop_filter_resxhigh_w1_l5.json` | 2328 | `30987675a75b0d0dc57770af5eee6561f2bfdf5cf38c08c67bc1ea06edb66252` |
| `layout/pll/reports/20261210-042048-42896358/route-spot-check/gen.pfd_cp_nfet_w10_l0p15.json` | 3816 | `0130f073420d4215737de1022532ed424a1b806bafd1b306aa42b5e39ccf05ec` |
| `layout/pll/reports/20261210-042048-42896358/route-spot-check/gen.pfd_cp_nfet_w10_l1.json` | 3419 | `929b8c5df1069f76b8938796ef25e4b7b9b6ec5e2d3abbb69f37d87215dd7fb6` |
| `layout/pll/reports/20261210-042048-42896358/route-spot-check/gen.pfd_cp_nfet_w1_l0p15_row0.json` | 8101 | `c54bea59f55f1f77c59b11de1218f9a92c9417343376fe47ac08ba419b1609e8` |
| `layout/pll/reports/20261210-042048-42896358/route-spot-check/gen.pfd_cp_nfet_w1_l0p15_row1.json` | 8101 | `52e7dc7190efe90a9dd0c89b57d1c7b24964d2c48afdc6ca380aeff2ea259d10` |
| `layout/pll/reports/20261210-042048-42896358/route-spot-check/gen.pfd_cp_nfet_w1_l0p15_row2.json` | 8101 | `d3a19c2fee84b7a7ea85fe33d52877ce0957f83adc8521d72aac9e20555f73ea` |
| `layout/pll/reports/20261210-042048-42896358/route-spot-check/gen.pfd_cp_nfet_w1_l0p3.json` | 7491 | `4e2c2b41dc392cf6c3a8068d5fcbd3bd403d5ba7a1eaef61d1bdc17e24c0cd9d` |
| `layout/pll/reports/20261210-042048-42896358/route-spot-check/gen.pfd_cp_nfet_w1_l1.json` | 4280 | `90a354cc5c08939c0acfb033d1c0dd62439f582fafaff173c4704827df215889` |
| `layout/pll/reports/20261210-042048-42896358/route-spot-check/gen.pfd_cp_nfet_w2_l1.json` | 4252 | `a8306922bbed60bd37f0313b2896f7dbd4dea63c65dfa8139744f3825d4cef48` |
| `layout/pll/reports/20261210-042048-42896358/route-spot-check/gen.pfd_cp_pfet_w20_l0p15.json` | 3827 | `6f5e8ae3f344595aa4d96e7ce4fd57da90d52a76480d54b2359f4c58041dec51` |
| `layout/pll/reports/20261210-042048-42896358/route-spot-check/gen.pfd_cp_pfet_w20_l1.json` | 3430 | `e63b78e7971a2ed4ca9f54f8287b4961ee5fa909108026b196599f5a689ce315` |
| `layout/pll/reports/20261210-042048-42896358/route-spot-check/gen.pfd_cp_pfet_w2_l0p15_row0.json` | 8013 | `10baaf8b77cd82bd1e7f94e57357a79e139d9a48bebdab26575dc6334e97da6f` |
| `layout/pll/reports/20261210-042048-42896358/route-spot-check/gen.pfd_cp_pfet_w2_l0p15_row1.json` | 8013 | `f8730c25313196dcdf6d16bce0b4ca06845749066905b73ce367e28e2854abb0` |
| `layout/pll/reports/20261210-042048-42896358/route-spot-check/gen.pfd_cp_pfet_w2_l0p15_row2.json` | 8013 | `7b9382b9b4f63467f8b747c9649e6910d2bfb0bef9c0b0a679cc89b78bf5132e` |
| `layout/pll/reports/20261210-042048-42896358/route-spot-check/gen.pfd_cp_pfet_w2_l0p3.json` | 7405 | `a1ece08bafb191272eb3751f423c1ee749681763b53fa25d94694b7c3e9ef07f` |
| `layout/pll/reports/20261210-042048-42896358/route-spot-check/gen.pfd_cp_pfet_w2_l1.json` | 4262 | `b9cbf6eece942e4e2aa66545ecc05a65ed0e0e93563a64225c05e59e6e92d608` |
| `layout/pll/reports/20261210-042048-42896358/route-spot-check/gen.pfd_cp_pfet_w4_l1.json` | 3421 | `c60e6e431076492f57f498da3edb198afe619e26e18f2d44741b3fc43e8805ff` |
| `layout/pll/reports/20261210-042048-42896358/route-spot-check/gen.pfd_cp_resxhigh_w1_l300.json` | 2326 | `43b179180f5d02cdce2f712accd475ccd688ca9c76e109d0d2da59ce83599fbb` |
| `layout/pll/reports/20261210-042048-42896358/route-spot-check/gen.vco_ring5_nfet_w2_l0p15.json` | 7742 | `627e52fd3025eb85864962e6bf813c271c434ef4c33ea0ee74933459ab245db2` |
| `layout/pll/reports/20261210-042048-42896358/route-spot-check/gen.vco_ring5_nfet_w2_l0p5.json` | 7332 | `3878f231dd7a51df08831dfbb6c39f7f90375ce119704d57f3e540fabc542d25` |
| `layout/pll/reports/20261210-042048-42896358/route-spot-check/gen.vco_ring5_nfet_w8_l0p15.json` | 3816 | `a105d4ebd8ddf1327421061c113722f853aa69880f7f20f84c57081432473c0d` |
| `layout/pll/reports/20261210-042048-42896358/route-spot-check/gen.vco_ring5_pfet_w16_l0p15.json` | 3829 | `321618686c0dfb3b66b02b221ae4af980957f98e87e202636284cce3070cc052` |
| `layout/pll/reports/20261210-042048-42896358/route-spot-check/gen.vco_ring5_pfet_w4_l0p15.json` | 7758 | `1df9cc55ab951ecdbebfd54a3fa17b6c2f3afd693567dd8e8bbab0b74fa31a42` |
| `layout/pll/reports/20261210-042048-42896358/route-spot-check/gen.vco_ring5_pfet_w4_l0p5.json` | 7360 | `a5e8a20376da2de95a18b6fb90ab7f54de0245e9338552624011537d96fa0d0a` |
| `layout/pll/reports/20261210-042048-42896358/route-spot-check/lvs.json` | 1069735 | `348296428b663cf498e19e03e3e81b33d2da8f91fb931ae315b2024d3d5199bc` |
| `layout/pll/reports/20261210-042048-42896358/route-spot-check/lvs.libcell.sky130_fd_sc_hd__and2_2.json` | 10951 | `36c65f99b9a428afe772d109375b9fdf38f88392e2c1d7e0ffd2d67c04eee01d` |
| `layout/pll/reports/20261210-042048-42896358/route-spot-check/lvs.libcell.sky130_fd_sc_hd__and2_2.request.json` | 591 | `60e378735eac5da2f5c99ec2f7369cb37872d2317a94e388f8fd75790dc66242` |
| `layout/pll/reports/20261210-042048-42896358/route-spot-check/lvs.libcell.sky130_fd_sc_hd__and3_2.json` | 11426 | `a7043c52dc56a7f8eb6519bf50bb8d016ee12d94e30124ae4fa19589aad5fc1a` |
| `layout/pll/reports/20261210-042048-42896358/route-spot-check/lvs.libcell.sky130_fd_sc_hd__and3_2.request.json` | 591 | `b0bc1ec01fdfef832fd8c6853624540cf6e43f6fb6c460f57ec4ea0b6c994e91` |
| `layout/pll/reports/20261210-042048-42896358/route-spot-check/lvs.libcell.sky130_fd_sc_hd__and4_2.json` | 11917 | `2538a149ba9bcf4c63128bfb6948af18c177ab79b3516b5fb5ee1095c8379d1b` |
| `layout/pll/reports/20261210-042048-42896358/route-spot-check/lvs.libcell.sky130_fd_sc_hd__and4_2.request.json` | 591 | `d70354a58178f64dab7d91b09066b7fc592344e03580df3364f013195d78a79b` |
| `layout/pll/reports/20261210-042048-42896358/route-spot-check/lvs.libcell.sky130_fd_sc_hd__dfrtp_2.json` | 14401 | `e56a6335d82ed7fb7daa837a4cf066878798a491088147c7ef3dca6c627b0976` |
| `layout/pll/reports/20261210-042048-42896358/route-spot-check/lvs.libcell.sky130_fd_sc_hd__dfrtp_2.request.json` | 593 | `2602b71d00373d91e1c1567f8406f37d6d9652aed960df4e4fe8f7691478caa4` |
| `layout/pll/reports/20261210-042048-42896358/route-spot-check/lvs.libcell.sky130_fd_sc_hd__dfxtp_2.json` | 13600 | `f63dcb96b63c747c340eed40062a55275806c7f661f958cc34fdc995e24008ea` |
| `layout/pll/reports/20261210-042048-42896358/route-spot-check/lvs.libcell.sky130_fd_sc_hd__dfxtp_2.request.json` | 593 | `96c95369fa344161a40bf919374ece5b779013b236dad6245593e546110ee42e` |
| `layout/pll/reports/20261210-042048-42896358/route-spot-check/lvs.libcell.sky130_fd_sc_hd__inv_2.json` | 10206 | `62c6765659fbdfa422379d6b00a929168bfc0aca35a5e6517d8d8074257550ac` |
| `layout/pll/reports/20261210-042048-42896358/route-spot-check/lvs.libcell.sky130_fd_sc_hd__inv_2.request.json` | 589 | `d7667386abef09f2c6eddf3d419c130d5e4ed97f87c58d35fba1f8a45412f4c1` |
| `layout/pll/reports/20261210-042048-42896358/route-spot-check/lvs.libcell.sky130_fd_sc_hd__mux2_2.json` | 12231 | `36199daf2ca98ca6f1d860e9b94a7e0d69c2f5187517866008958b4f949ea05f` |
| `layout/pll/reports/20261210-042048-42896358/route-spot-check/lvs.libcell.sky130_fd_sc_hd__mux2_2.request.json` | 591 | `abcbd4b39ef5e8883e80d35f3331a901160468cfc67b08b9312c84f389d57e55` |
| `layout/pll/reports/20261210-042048-42896358/route-spot-check/lvs.libcell.sky130_fd_sc_hd__nor2_2.json` | 10676 | `fe1bf4ce2b3702874ad2fd2f8dad3b6ae89fbaa8cf9617aaab434e44f40b5b99` |
| `layout/pll/reports/20261210-042048-42896358/route-spot-check/lvs.libcell.sky130_fd_sc_hd__nor2_2.request.json` | 591 | `c869d716f14f09957bf5ab862927bda6c095757b052f2bcd92c7c28d0098db84` |
| `layout/pll/reports/20261210-042048-42896358/route-spot-check/lvs.libcell.sky130_fd_sc_hd__nor3_2.json` | 11152 | `17c6ba57448e057baa06a64e9ae8c062b6e30373e6c280917d200d52c71d9790` |
| `layout/pll/reports/20261210-042048-42896358/route-spot-check/lvs.libcell.sky130_fd_sc_hd__nor3_2.request.json` | 591 | `2c29c38ecebb054d70ceba90a890439e9d51e942dfd1ae80e4db407185403984` |
| `layout/pll/reports/20261210-042048-42896358/route-spot-check/lvs.libcell.sky130_fd_sc_hd__nor4_2.json` | 11642 | `83d1f75f129a98d9cf988f5e84516796e7696493ba1edeb61ab5c227e4fd6366` |
| `layout/pll/reports/20261210-042048-42896358/route-spot-check/lvs.libcell.sky130_fd_sc_hd__nor4_2.request.json` | 591 | `b5bd252cf55caf37d8da5844b5506fadff7552854015535975ac5e92a1d5faed` |
| `layout/pll/reports/20261210-042048-42896358/route-spot-check/lvs.libcell.sky130_fd_sc_hd__xnor2_2.json` | 11551 | `30194b047aad581c846c4fbc742330f941780d6b1aa27aa7adce4494bbce11b9` |
| `layout/pll/reports/20261210-042048-42896358/route-spot-check/lvs.libcell.sky130_fd_sc_hd__xnor2_2.request.json` | 593 | `134f11631f3e749864540071b773342b0420203eca25d968d2d54c9d14d5aeba` |
| `layout/pll/reports/20261210-042048-42896358/route-spot-check/lvs.libcell.sky130_fd_sc_hd__xor2_2.json` | 11542 | `b0d1d5e42fc32a3588e0dd1b7e51ec4743b6e27494486197860638a03ef440de` |
| `layout/pll/reports/20261210-042048-42896358/route-spot-check/lvs.libcell.sky130_fd_sc_hd__xor2_2.request.json` | 591 | `7a3331176caee053917964033b249b29d755d354524d66f7abbe59a75dda69c3` |
| `layout/pll/reports/20261210-042048-42896358/route-spot-check/lvs.request.json` | 506 | `7cc4b3c97a61aa86ae2f79ef0c7aebe790a130729ddd9db782b9f41914e098a9` |
| `layout/pll/reports/20261210-042048-42896358/route-spot-check/pll_top.spice` | 103048 | `6d41c7a3356a21fac4a38a2fa2cf5b29343746449ca86c10764825e09abe02dc` |
| `layout/pll/reports/20261210-042048-42896358/route-spot-check/reference.device_map.json` | 138 | `6fee2a4fa81b13cf35c645967a72a9912e04fd51293eae36295cb7000ec51ee3` |
| `layout/pll/reports/20261210-042048-42896358/route-spot-check/reference.spice` | 31213 | `67755e725d399066c1a6f956e45d05c8f351cfeab5c082c385f6aa178a57adda` |
| `layout/pll/reports/20261210-042048-42896358/vco_ring5_nfet_w2_l0p15.gds` | 4982 | `b6e3481249f6ae1106cebb44ff5fe90ca60e0c01ae0c6e2b300d35161314d01f` |
| `layout/pll/reports/20261210-042048-42896358/vco_ring5_nfet_w2_l0p5.gds` | 4976 | `04107e3e2f992d22b79498c634a86d16dd118956afc127a0c836e93bdf4d7875` |
| `layout/pll/reports/20261210-042048-42896358/vco_ring5_nfet_w8_l0p15.gds` | 1078 | `e398c9c32b0af6d5a3a5a7c5d8215550a24eb5befdaeb38d642949ca4e55327d` |
| `layout/pll/reports/20261210-042048-42896358/vco_ring5_pfet_w16_l0p15.gds` | 1142 | `779dd355eedb7c03183423cdb55b537b95815bf57f69a25b62bb83500eb83d37` |
| `layout/pll/reports/20261210-042048-42896358/vco_ring5_pfet_w4_l0p15.gds` | 5046 | `0fa058d78e0cb2e1431eb677fbf3f705b0b6f5f13eef16ad53e0a94e29d79fea` |
| `layout/pll/reports/20261210-042048-42896358/vco_ring5_pfet_w4_l0p5.gds` | 5040 | `c52898509f8decaafafd1fe0769245d206626b0334c71788c3962d59919e2979` |
