# layout/pll/ — the PLL layout

Issue #16's deliverable: a **device-level layout of the closed-loop PLL
schematic**, drawn headlessly from `design/top/netlist/top.spice` by
`layout/bin/run-pll-layout-flow.sh`. Each run is an append-only evidence
record: `reports/<record-id>/record.md` and
`manifests/artifacts/layout-pll-<record-id>.manifest.json` are committed; the
raw outputs (GDS, extracts, JSON envelopes, renders) are in the fleet artifact
store (DR-012). Records minted before #371 still carry their bytes in git.

**Read the newest record below** for the layout evidence. Signoff reads the
record named by `reports/LATEST`.
The layout stream itself is `reports/<record-id>/pll_top.gds` in a pre-#371
record; in a newer one it is the manifest entry of that name
(`klt artifact get manifests/artifacts/layout-pll-<record-id>.manifest.json#layout/pll/reports/<record-id>/pll_top.gds -o pll_top.gds`).

**Newest record** [`20261211-235758-ff0aeb16`](reports/20261211-235758-ff0aeb16/record.md)
uses the default flow at `klayout-tools` pin `615fc69a` and supersedes
`20261211-185726-5968b20e`. With `block-hv-routing` (on top of
`divider-terminals` and `top-interblock-routing`), all 5 blocks route 100%
internally on the existing floorplan (113/113 block nets: `pfd_cp` 35/35,
`loop_filter` 4/4, `vco_ring5` 21/21, `divider_intN` 48/48 with 1 physical
`sky130_fd_sc_hd__tapvpwrvgnd_1` tap cell, `clk_buf` 5/5), all 6 inter-block
nets route in full (12/12 legs, 0 warnings), and all 11/11 chip pins are
promoted (including output `CLK` via `clk_buf.CLKOUT`). Extraction reads each
supply as one node across every block that uses that supply, reports 0
unexplained multi-label nodes, and passes the group ownership check on all
53 multi-label nodes. The [record erratum](reports/20261211-235758-ff0aeb16/errata.md)
describes the check's resolution within each cell or array. Both
the shipped unrouted stream (all 38 GDS files, `plan.json`, and `drc.json`
byte-identical to `20261211-185726-5968b20e`) and the routed build
(`route-spot-check/pll_top.gds`, retained in the artifact store) report 0 DRC
violations. Whole-PLL `klt lvs` on the routed build reports **`status: match`**,
0 errors (6 warnings-only entries: 2 `device.geometry_not_compared`, 2
`device.placeholder_value`, 1 `topology` for 0-device `pnp`, 1
`topology.flattened`), 310/310 reference nets matched, 579/579 reference
devices matched, and `body_verification: verified` (573/573 MOS devices).
Signoff uses the record pinned by `reports/LATEST` while issue #459 tracks
moving the pointer to a record whose raw evidence lives in the fleet artifact
store (DR-012,
[klayout-tools#5591](https://github.com/2AMLogic/klayout-tools/issues/5591)).

The flow fails closed: without `$KLT_ARTIFACT_BROKER`, a `klt` with
`artifact put`, and a reachable broker it exits nonzero before drawing and
commits nothing. It never falls back to committing the bytes. It stages in the
git-ignored `layout/pll/build/<record-id>/`.

```bash
layout/bin/setup-venv.sh            # once, or after bumping requirements.txt
layout/bin/run-pll-layout-flow.sh   # ~30 s; writes a fresh record
```

A second, separately-recorded read of the same layout lives alongside it:
[`erc-supply-spec.json`](erc-supply-spec.json) and
[`erc-reports/`](erc-reports/) hold the `klt erc` **supply-spec** evidence
T1 item 11 (structural power delivery) is graded from — start at
`erc-reports/README.md`, which states in full what a clean record there does
and does not establish. Issue #147.

## What it is

Every device the schematic declares is physically drawn, at the schematic's
own W/L, and the five blocks (four PLL blocks plus the `clk_buf` output buffer, issue #232) are composed into one `pll_top` cell:

| Block | What is drawn |
| --- | --- |
| `pfd_cp` | 59 core-flavor MOS devices in matched arrays grouped by `(flavor, W, L)`, plus the bias resistor |
| `loop_filter` | 2 poly resistors, 3 MiM capacitors |
| `vco_ring5` | 26 core-flavor MOS devices in matched arrays |
| `divider_intN` | the schematic's 29 `sky130_fd_sc_hd` cells, taken from the PDK's own library GDS, abutted in one standard-cell row |

The device set is **derived, not declared**: `layout/bin/pll_layout.py` parses
the schematic netlist at build time and every drawn primitive exists because a
device card asked for it. `klt extract` then reads the drawn stream back into
a netlist with no knowledge of the plan that produced it, and the record
asserts the two multisets are equal — per block, on `(class, W, L)` for MOS
devices and on extracted value for each passive. `layout/tests/
test_pll_layout_plan.py` covers the derivation half with no PDK and no `klt`,
so it runs in `npm run check:ci`.

Devices are sky130 1.8 V core devices throughout (`sky130_fd_pr__nfet_01v8` /
`pfet_01v8`), per DR-001 — asserted by both the record and the unit tests, so
a 3.3 V-class device carried over from the gf180-pll port cannot appear
silently.

## What it is not

Stated plainly, because these are the gaps a reader of "a PLL layout exists"
would otherwise have to discover for themselves:

- **Not routed.** No inter-device interconnect is drawn. The full schematic
  topology *is* recorded — machine-derived — in each record's `plan.json`
  (every group member carries its schematic device name, its port-to-net
  mapping and its bulk net; the plan also carries each block's terminal
  list and the top level's own wiring), and the record reports how many
  nets that is per block. But the GDS carries no wires. The one router
  available (`klt gen-compose`'s) now gets every shipped routing lever this
  generator can request (second
  plane, interior channels, per-net supply/fanout planes — issue #548, see
  the routing-lever measurement below — plus, since issue #18, a guard ring
  around every matched array, the top level's inter-block wiring, and —
  since the `top-supply-plane` lever — that wiring's lifted supply on a
  plane above the blocks) and still leaves most nets undrawn:
  the residual is not an unrequested capability. The router's
  plane/track assignment problem (klayout-tools#1962) has since closed
  upstream and was measured on this design (see the layer-suggestion
  trial below): it does not close the residual, which is placement-
  structural. Each record's routing spot-check carries the per-leg
  evidence.
- **DRC-clean (issue #17, 2026-09-05).** Through issue #46's `klt` pin, every
  violation was one instance of a single documented `klt gen` limitation (see
  "Friction") — one `li1.space.1` per minimum-gate-length device, 52 of them.
  Issue #17 bumped the `klt` pin past the upstream fix
  ([klayout-tools#1201](https://github.com/2AMLogic/klayout-tools/pull/1201))
  and the violation is gone: the current record's `drc.json` reports
  `status: "clean"`, zero violations. The record's own DRC check now asserts
  that bar directly, so a *new* violation appearing is a FAIL.
- **Not LVS-clean.** The shipped stream carries no routing, so no `klt lvs`
  run is attempted against it (a foregone mismatch is not evidence). Since
  issue #18, `klt lvs` *is* run against the routed routing-spot-check build
  and its result — a large, honest mismatch, not a "clean" claim — is
  recorded in full; see each record's own LVS (spot-check) section. What
  that comparison now has, and what it still lacks, is under "The comparison
  itself" below: the reference resolves its standard cells and every device
  body reads back on its schematic net, and the remaining miss is routing —
  inside the analog blocks, between the blocks, and across the divider.
- **Not a floorplan anyone optimized.** Groups are shelf-packed and blocks
  are placed in a row; area utilization is poor and no matching, symmetry, or
  noise-isolation intent beyond `klt gen`'s own matched-array topology is
  expressed. A hand-considered floorplan is future work.
- **Not a verified circuit.** Nothing here is a claim against
  `spec/target-spec.md`, and no simulation was run from this layout (PEX is
  issue #21).

## Friction: `klt` gaps found drawing this

Per the root `CLAUDE.md` friction protocol, every gap was checked against
[`2AMLogic/klayout-tools`](https://github.com/2AMLogic/klayout-tools) first
and either filed there (generic tool-gap description only — tool behaviour,
none of this repo's design or spec content) or cross-confirmed where it was
already tracked.

Filed here:

| Gap | Filed | How this flow copes |
| --- | --- | --- |
| ~~MOS generators cannot draw a DRC-clean device at a PDK's minimum gate length: the unit device's source/drain local-metal pads abut the gate, so their spacing equals the gate length, below the metal min-spacing rule~~ **Fixed upstream** ([klayout-tools#1201](https://github.com/2AMLogic/klayout-tools/pull/1201), merged as `bd5c7f4`) | [klayout-tools#1187](https://github.com/2AMLogic/klayout-tools/issues/1187) (closed) | Issue #17 bumped `layout/requirements.txt`'s `klt` pin past the fix (`klayout-tools==0.4.0`) and re-ran this flow: the pads no longer abut the gate, and the layout's DRC comes back clean of this rule (0 violations, first confirmed at that pin and still 0 in the current record, which #157 re-ran at `klayout-tools==0.6.0`) — no workaround needed any more |
| `connectivity[]` cannot be declared without also requesting metal — there is no "record the intended topology, draw nothing" mode | [klayout-tools#1188](https://github.com/2AMLogic/klayout-tools/issues/1188) | The unrouted request omits `connectivity[]`; the declared topology is written to the flow's own `plan.json` instead |
| `gen-compose` cannot consume a cell it did not generate — its own response is not a valid block input (no `generator`, no `ports[]`), so hierarchical composition and PDK library cells need a hand-forged `generator_report` | [klayout-tools#1189](https://github.com/2AMLogic/klayout-tools/issues/1189) | Synthesizes the inline block report for the top level and for library cells |

Filed after the `klt` pin bump (#46), by the router the bump made usable:

| Gap | Filed | How this flow copes |
| --- | --- | --- |
| ~~`gen-compose`'s route-vs-route collision check misses two same-block self-nets: both compose `routed: true` with no warning, and extraction reads them back as one node~~ **Fixed upstream** (klayout-tools PR #1216, merged as `dd41d23f`) | [klayout-tools#1197](https://github.com/2AMLogic/klayout-tools/issues/1197) (closed) | Issue #17's DRC-motivated pin bump (`klayout-tools==0.4.0`) turned out to be a strict descendant of this fix too — a re-run of this design's routing spot-check confirmed 0 shorted nodes, down from 3, and so did every record through `20261208-220153-48581b3f` (`klayout-tools==0.8.0`). The records at the git-commit pins `1064e2c5` to `615fc69a` read 1 shorted node (`GND|VDD`) again — see the #7024 row below; that was a new regression, not this issue's gap — and 0 shorted nodes were restored in `20261210-042048-42896358` and confirmed in `20261211-165931-da9142e5`. Still ships the unrouted stream regardless (most legs remain undrawn — see the routing-channel gap below), and the routed build stays as a spot-check under `route-spot-check/` |
| ~~`mos_array` emits one opaque hierarchical cell with no internal routing channel reserved between rows/columns, and `gen-compose` treats every placed block as a solid obstacle with no notion of navigable space inside it — so a pin on any unit device not on the array's outermost reachable row/column is structurally unroutable, for any net, regardless of placement spacing~~ **Fixed upstream** (`mos_array` `interior_channel_um` + `navigable_regions`, and `gen-compose` subtracting those regions from the block's obstacle bbox) | [klayout-tools#1531](https://github.com/2AMLogic/klayout-tools/issues/1531) (closed) | The routed spot-check build now requests `interior_channel_um = 1.0` on every multi-unit matched array (routed build only — the shipped stream's geometry is unchanged); issue #548 measured the full lever ladder, see the routing-lever measurement section below and the newest record's own table. The row-channel split below stays (it is free, already shipped, and buys *placement* space the channel does not) |
| ~~No per-net track/layer allocation between nets: one routing plane per request, so crossing nets on that plane are an unresolvable short~~ **Fixed upstream** (per-net track allocation inside a plane, and per-net `connectivity[].layer_role` / `legs[].layer_role` planes) | [klayout-tools#1467](https://github.com/2AMLogic/klayout-tools/issues/1467) (closed), [klayout-tools#1655](https://github.com/2AMLogic/klayout-tools/issues/1655) (closed) | The routed spot-check build puts the supplies on their own plane (ordered ahead of every signal net) and the highest-fanout signal nets on the next one up, both derived from the plan (issue #548) |
| A leg retried on `routing.cross_block_layer_role` can silently short two declared nets — both compose `routed: true` with no warning, extraction reads one node; same family, drawn same-layer spacing violations on the fallback/per-net planes | [klayout-tools#7024](https://github.com/2AMLogic/klayout-tools/issues/7024) (closed upstream 2026-11-22 by klayout-tools PR #7138, "Reject shared-edge shorts at fallback via landings" — in the pin since issue #18's git-commit bump to `1064e2c5` (`gh api .../compare/ca09759e...1064e2c5` → `status: ahead`, `behind_by: 0`); the family's descendant [klayout-tools#7325](https://github.com/2AMLogic/klayout-tools/issues/7325) is closed too (2026-11-23). **Yet the records at the git-commit pins, through `20261209-234417-5fbc3592`, short `GND\|VDD` again** — a regression from `0.8.0`, filed as [klayout-tools#9605](https://github.com/2AMLogic/klayout-tools/issues/9605), closed 2026-12-09 by PR #9607, which adds a `warnings[]` backstop only. **Re-measured at `773f1934` (issue #18): the short is still drawn and no warning fires; localised to the top-level `VDD` leg crossing the VCO block's own `GND` met2, filed as [klayout-tools#9620](https://github.com/2AMLogic/klayout-tools/issues/9620) (closed 2026-12-09 by PR #9622, a warning backstop; **re-measured at `804ada3e`: that warning did not fire either**). This shape's upstream tracker was [klayout-tools#9621](https://github.com/2AMLogic/klayout-tools/issues/9621) (the `804ada3e` measurement is posted there), closed 2026-12-09 by [klayout-tools#9624](https://github.com/2AMLogic/klayout-tools/pull/9624) — a second warning backstop, which fires at the pin `615fc69a` while the router still draws the short** — see the subsections below) | Worked around on this side since record `20261210-042048-42896358`: the `top-supply-plane` lever lifts the top level's supply off the blocks' own supply plane, where the short was drawn ("The top level above the blocks" below); the second-plane lever stays on (it measurably helps). History: the final `0.8.0` configuration measured 0 shorted nodes (the supply plane removed the specific collision); the git-commit pins `1064e2c5` to `615fc69a` measured **1** (`GND\|VDD`, first record `20261209-115018-bd3b2985`) because the top level pinned its supplies to that same plane. The shipped stream stays the unrouted one, which has no short; any routed stream cited downstream must show 0 shorted nodes |
| The `klt lvs` reference reader does not honour a library's ambient `.option scale=1.0u` (its `w=420000u` reads as 420000 um), and the curated sky130 device map lacks the standard-cell library's `pfet_01v8_hvt` and two `special_*` device wrappers — so a library's own SPICE cannot serve as a reference source as shipped **Fixed upstream** (klayout-tools PR #9084 / `aecd3bd0` and PR #9074 / `17271296`, merged 2026-12-06) — in the git-commit pin `1064e2c5` (both `behind_by: 0`), in no PyPI release yet | [klayout-tools#9069](https://github.com/2AMLogic/klayout-tools/issues/9069), [klayout-tools#9070](https://github.com/2AMLogic/klayout-tools/issues/9070) (closed) | `pll_layout.py` appends the library's definition of every instantiated cell to `reference.spice` with its sizes re-expressed as the bare micrometres the library means, and the request's `reference.device_map` names the three wrappers ("The comparison itself", below). Both are pinned-reader workarounds. The pin now passes both fixes, so they are droppable, but they are **kept for now**: dropping them changes the reference the LVS record compares against and must be its own measured re-run, not folded into this pin bump (follow-up on issue #18); the record asserts the result per cell against the PDK's own GDS |
| A parent-level leg can reach a promoted port only from the side it faces | [klayout-tools#9522](https://github.com/2AMLogic/klayout-tools/issues/9522), [klayout-tools#9629](https://github.com/2AMLogic/klayout-tools/issues/9629) (both closed) | At pin `615fc69a`, the routed spot-check requests a south-facing clock-buffer ground pin. The parent can then draw the ground leg from the loop filter. See [Clock-buffer ground direction](#clock-buffer-ground-direction). |
| `ports_from_labels` derives a port with no facing side, and the router reads the missing direction as east — so a label-derived pin is reachable only from the east, whatever side of the cell it sits on | [klayout-tools#9525](https://github.com/2AMLogic/klayout-tools/issues/9525) (closed upstream 2026-12-09) | Not requested: 1,757 of the 1,898 legs the divider's own wiring declares are refused as reaching the pin from behind — see "The divider's pins" below **Re-measured at the git-commit pin (issue #18, 2026-12-09): see "The divider's pins, re-measured" below.** |
| A via-drop's landing pad on the port's own layer is a fixed 0.42 um square whatever that layer's rules need, and no pre-check measures it against the block's own geometry: a leg into a minimum-pitch li1 pin composes `routed: true` with an `li1.space.1` violation, and the `access` landing search, sized from the same pad, refuses the pin outright | [klayout-tools#9526](https://github.com/2AMLogic/klayout-tools/issues/9526) (closed upstream 2026-12-09) | Not requested: the label-position request draws 115 spacing violations on a cell row that is clean unrouted, and `access` finds no legal landing on 33 of the library's 43 signal pins **Re-measured at the git-commit pin (issue #18, 2026-12-09): see "The divider's pins, re-measured" below.** |
| A parent composition used to crash when wiring a promoted label-derived port | [klayout-tools#9527](https://github.com/2AMLogic/klayout-tools/issues/9527) (closed) | At pin `615fc69a` the parent consumes the divider's ports successfully. Whole-PLL DRC and extraction results for the wiring trials are under [Clock-buffer ground direction](#clock-buffer-ground-direction). |
| A via-drop landing on a `met3` port under a `capm` top plate (a MiM capacitor's bottom-plate terminal) draws the met3-met4 cut the deck's `capm` rules forbid, and the leg reports `routed: true` with an empty `warnings[]`: the compose-time landing checks compare metal with metal, not a cut with a plate | [klayout-tools#9658](https://github.com/2AMLogic/klayout-tools/issues/9658) (open; no minimal reproduction yet) | Not lifted: the `top-supply-plane` lever keeps `GND`'s top-level legs on the base plane, whose ladder stops below the plate pair ("The top level above the blocks" below) |

Five further gaps this layout originally hit were **already fixed on the tool's
`main`** and reached this repo only through the PyPI pin
(`klayout-tools==0.2.0`). Issue #46 moved `layout/requirements.txt` to a
git-commit pin that carries all five, each verified working on this design
before the entry was dropped from this table — see
[`../klt-pin-decision.md`](../klt-pin-decision.md) for the decision and the
measurements, and `../requirements.txt`'s header for what the current pin
picks up ([#1057](https://github.com/2AMLogic/klayout-tools/issues/1057)
route-vs-route checking,
[#1073](https://github.com/2AMLogic/klayout-tools/issues/1073) bundle-net
routing, [#1059](https://github.com/2AMLogic/klayout-tools/issues/1059) `klt
draw` composition, [#1117](https://github.com/2AMLogic/klayout-tools/issues/1117)
the `cap_array` MiM generator,
[#1166](https://github.com/2AMLogic/klayout-tools/issues/1166) block
orientation).
[klayout-tools#953](https://github.com/2AMLogic/klayout-tools/issues/953), the
PyPI release-cadence gap those five arrived through, stays cross-confirmed
there rather than re-filed.

**The pin was the binding constraint, and it moved — but the layout is still
unrouted.** Two of the five (#1057, #1073) are what made routing impossible at
all; with them the router now draws 51 legs on this design instead of 7
certified shorts. Issue #18 wired `mos_array`'s `params.gate_contact`
([#492](https://github.com/2AMLogic/klayout-tools/issues/492)) for every
matched device group, closing one of the two "this design's own" gaps named
here previously (bare-poly gate pins are now contacted landing pads,
reachable by the router) — 51 legs became 74. A later `klt` pin bump (issue
#17's DRC-motivated bump past `bd5c7f4`, which turned out to be a strict
descendant of klayout-tools#1197's fix too) eliminated the residual
route-vs-route short described below as a side effect: the same design,
re-measured, drew 62 of 917 legs with **zero** shorted nodes (down from three)
— confirming #1197 no longer needs a dedicated bump, only the structural gap
below remains open for this issue.

What still blocks a routed stream was, through the #17-era pin, the
point-to-point router's inability to route a pin buried inside a matched
device array's own interior (263 of 917 legs at the post-pin-bump
measurement above) — routing that would need an actual channel *inside* the
array, which is a floorplan redesign, not a spacing tweak (a throwaway
experiment raising `GROUP_SPACING_UM`/`BLOCK_SPACING_UM` 2.5x barely moved
the numbers, since that spacing is between *groups*, not between an array's
own internal rows/columns). That gap was filed upstream, generically, as
[klayout-tools#1531](https://github.com/2AMLogic/klayout-tools/issues/1531)
and is **closed**: `mos_array` now reserves `interior_channel_um` gap bands
(reported as `navigable_regions`, which `gen-compose` subtracts from the
block's obstacle bbox), and issue #548's measurement (below) exercises it on
this design. With every shipped lever enabled, what blocked a routed
stream was the router's order-dependent plane/track *assignment* problem —
[klayout-tools#1962](https://github.com/2AMLogic/klayout-tools/issues/1962):
legs are still declined one at a time as "crosses already-routed net" with no
way to ask up front which set of assignments is mutually consistent — plus
the cross-plane drawn-short defect
([klayout-tools#7024](https://github.com/2AMLogic/klayout-tools/issues/7024))
the second-plane lever exposes, and — until the `top-connectivity` lever
below declared it — the absence of any top-level connectivity in this
flow's composition. Distinct from the long-closed
#1057/#1197 (route-vs-route shorting) and #1467 (inter-net track/layer
allocation, also closed) — those were contention *between* nets; the
residual is that no combination-level assignment exists over them.

#1962 has since closed upstream (2026-12-05, PR #7943, merge commit
`7550d127`) and was measured on this design the same day — see the
layer-suggestion trial below. It is not what closes the residual: the search
returns no assignment for any block, and the two blocks it can search
exhaustively come back a tool-verified `conflict`.

Issue #18 also tried a genuine floorplan change here, and it **did not
work** — recorded because the reasoning behind it is plausible enough to be
re-proposed otherwise. `klt gen mos_array` draws every unit's gate contact
facing the array's own +y edge regardless of which internal row it is placed
on, so in the near-square grouping (`factor_rows_cols`) only the array's
*top* row has gates within the router's small edge-margin allowance — every
gate below it is interior by construction. Forcing every matched group into
a single row (`rows=1`, so every unit sits on that one reachable row) should
therefore have helped. The gate-orientation premise is real; the conclusion
was not. Measuring the full 2×2 — all four cells on the same `klt` 0.4.0 /
KLayout 0.30.12 / `open_pdks c6d73a35` pin, so they are directly comparable
— gives legs drawn out of legs attempted:

| `topology` \ packing | near-square grid | `rows=1` |
| --- | --- | --- |
| `common_centroid` (even counts) — **shipped** | **62 / 917** | 55 / 945 |
| `array` (forced, *not* adopted) | 76 / 862 | 74 / 827 |

Read by column, the single-row packing is neutral-to-worse in *both*
topology regimes (62 → 55, and 76 → 74), so its own effect is approximately
zero and slightly negative. An earlier revision of this work reported
"62/917 → 74/827, single-row packing improves routing coverage" — that is
the confounded diagonal of this table: the same change also flipped
`topology` from `common_centroid` to an unconditional `array`, and the
topology knob is where the entire gain came from. Both changes were
withdrawn; the plan keeps the near-square grid, which is independently the
better analog choice (a 1×N row spreads a matched group across the widest
possible span — exactly the linear-gradient distance common-centroid
ordering exists to cancel).

The `topology` gain is real and is deliberately **not** taken. The stream
this flow ships is unrouted, so the routing spot-check is a *diagnostic*,
whereas the device-to-position assignment `topology` controls is a property
of the *shipped* geometry: `common_centroid` is `klt gen mos_array`'s own
documented default and a real centroid-symmetric visiting order that pairs
each instance with its point-reflection through the grid centre, which is
what cancels process-gradient mismatch across the VCO ring stages and the
PFD/CP current mirrors. Spending that to improve a diagnostic number would
be laundering a failing result, which this repo's `CLAUDE.md` forbids — the
routing shortfall stays recorded as a miss instead. Two regression tests in
`layout/tests/test_pll_layout_plan.py` now assert both fields, so neither
can move again as an unremarked side effect.

(The remaining orientation — one column, every gate buried but every
source/drain pad reachable — was measured too and is worse still on this
design: 40 of 978 legs; its declared nets lean on gate connectivity more
than on source/drain, empirically.) None of these floorplan choices closes
the gap — a genuine per-unit interior routing channel was needed and was not
something this flow's floorplan choices alone could supply; that channel now
exists (`interior_channel_um`, klayout-tools#1531 closed) and issue #548's
measurement below exercises it. The current record's routing spot-check
tabulates the router's own reason for every leg it declined, and its LVS
(spot-check) section runs `klt lvs` against that build and records the
resulting mismatch in full.

### Issue #18's row-channel split

The three floorplan experiments above all vary *how* a single `klt gen
mos_array` call arranges its own `rows`/`cols`/`topology` — none of them
could touch #1531 directly while a single call's own interior had no channel
at all, regardless of shape (the historical situation; the channel exists
now, see above). The one lever this flow's own floorplan requests *do*
control is how many devices go into one `klt gen` call in the first place:
nothing requires an entire matched group to be one call. `pll_layout.py`
splits a near-square group into `rows` separate
one-row `mos_array` calls of `cols` devices each, composed as independent
blocks — which turns what used to be a zero-width internal row gap into
`GROUP_SPACING_UM` of real, router-visible space between them, the same kind
of gap `shelf_pack` already reserves between every other pair of groups.

This is only done when it cannot cost a device its common-centroid partner:
splitting only pays off when the per-row device count (`cols`) is itself
even, so every row keeps a valid `common_centroid` pairing on its own
(`_centroid_order`'s point-reflection still has a mirror within an
even-length row). On this design that condition holds for exactly the two
18-device groups (`factor_rows_cols(18) == (3, 6)`, an even `cols`); every
other matched group either already fits on one row (nothing to split) or has
an odd `cols` (the four 6-device groups, `factor_rows_cols(6) == (2, 3)`),
where splitting would silently drop common-centroid matching to plain
`array` order on a smaller group than the schematic's own count — the same
regression the `topology` guard above already refuses to make. When this
split was designed, reading `_mos_array_layout` directly confirmed there was
no equivalent lever *inside* one `klt gen mos_array` call — its complete
parameter surface was `w_um` / `l_um` / `rows` / `cols` / `dummy` /
`flavor` / `topology` / `gate_contact` / `finger_topology` /
`gate_pad_clearance_um` / `draw_well_tap` / `add_guard_ring` /
`ring_gap_side` / `ring_gap_um` / `ring_gap_offset_um` / `ring_padding_um`,
none of it a row/col pitch or channel-width knob — which was the concrete
basis for #1531's claim that no single call could reserve internal channel
space at all. That premise is history: the pinned `klt` now ships
`interior_channel_um` (with `pitch_x_um`/`pitch_y_um` beside it), and the
routed spot-check requests it (#548). The split stays anyway — it is free,
already measured, partner-safe, and it buys *placement* space between
independently placed blocks, which the in-call channel does not.

Measured effect (`20260906-195205-4a08c71`, same `klt` 0.4.0 / KLayout
0.30.12 / `open_pdks c6d73a35` pin as every measurement on this page): 66 of
926 legs drawn, against 62 of 917 on the unsplit near-square grid — a
four-leg gain that is noise-level, not a fix.

| | unsplit near-square grid (`20260906-175702-eceaadb`) | row-channel split (`20260906-195205-4a08c71`) |
| --- | --- | --- |
| Legs drawn | 62 / 917 | 66 / 926 |
| own-block-interior (the bucket this change targets) | 263 | 371 |
| route-vs-route collision (unrelated) | 460 | 354 |
| unrelated-block bbox (unrelated) | 119 | 127 |
| `klt lvs` mismatches | 1166 | 1164 |
| Shorted nodes | 0 | 0 |

The bucket this change specifically targets moved the *wrong* direction (263
→ 371): splitting two groups changes their own footprints, which reshuffles
`shelf_pack`'s whole-design placement and therefore which legs the router
attempts in what order — a change local to two groups redistributes bucket
membership design-wide rather than only shrinking the bucket it targets.
Read together with the `rows=1`-for-the-whole-group experiment above (which
eliminates row-interior burial by construction and *also* measured
neutral-to-worse), the router's leg-failure reasons do not appear to be
independently addressable one at a time by floorplan reshaping alone.

This result is shipped anyway — unlike the withdrawn topology/packing
experiments above — because, unlike those, it costs nothing: no device loses
its matched partner (the parity guard makes that structurally impossible),
DRC stays clean, and the device-set cross-check is unaffected. It is a real,
verified negative result on the one lever this flow's own floorplan requests
can pull directly against #1531, worth having on record precisely so the
same idea is not re-spent. Closing this issue's LVS acceptance criterion
needed, at that point, the router's assignment gap (#1962) to close upstream
rather than another floorplan-request change on this side; #1962 has since
closed and the layer-suggestion trial below measures its fix here — it does
not close the criterion either.
`layout/tests/test_pll_layout_plan.py`'s
`test_row_channel_groups_reconstruct_their_parent_near_square_grid` asserts
the parity guard and the split shape, so a future change cannot silently
widen the split to an odd-`cols` group.

### The routing-lever measurement (issue #548)

With #1531, #1467 and #1655 all closed upstream, the routed spot-check was
re-measured once per shipped lever the generator had never requested,
applied cumulatively — `routing.cross_block_layer_role` (a second plane),
`interior_channel_um` (navigable array interiors), the supplies on their own
`connectivity[].layer_role` plane ordered first, and a per-net plane for the
four highest-pin-count signal nets (derived from the plan). One full flow
run per step; the newest record's "Routing-lever measurement" section
carries the full before/after table with per-envelope sha256s. Headlines,
against the committed 60-of-993-legs / 5-of-65-nets baseline (reproduced
exactly on this host before any lever):

- every lever is accepted by the pinned tool — no rejection text to quote;
- the supplies **route in full inside every block that declares them**
  (the per-block rail result issue #156 consumes) — no design-wide rail
  existed, because the top-level composition declared no connectivity at
  all (it declares it since the `top-connectivity` lever below; the
  inter-block legs still do not draw);
- the second-plane lever introduces a drawn short plus `met2.space.1`
  violations (klayout-tools#7024, filed with a two-net minimal repro);
  the supply plane removes that short here and the final configuration
  measures **0 shorted nodes**;
- the final configuration draws 111 legs / 14 nets in full against 60 / 5,
  at the cost of 4 routed-build `met3.space.1` violations from the
  per-net planes' via ladders — the ladder-footprint gap the #1962
  discussion records as rejections, surfacing here as drawn violations;
- `klt lvs` still reports `mismatch` (1489), so issue #18 was parked on
  klayout-tools#1962 with this narrower, measured residual: with every
  shipped lever enabled, what remained was the combination-level
  plane/track assignment problem itself. That gap has since closed upstream;
  the layer-suggestion trial below measures its fix on this design.

#### Exclusive supply plane trial (issue #575) — rejected, not adopted

One more run of the final configuration with a single variable changed:
`SUPPLY_LAYER_ROLE = "metal5"` (`met4`) instead of `"metal3"` (`met2`), so
the rails no longer share a plane with the `cross_block_layer_role` fallback.
`ROUTING_LAYER_ROLE` (`metal2`), `CROSS_BLOCK_LAYER_ROLE` (`metal3`),
`FANOUT_LAYER_ROLE` (`metal4`), net order and tool/PDK pins were unchanged;
each block's compose request carried `layer_role = "metal5"` on `VDD`/`GND`.
Row derived by `route_lever_tally.py` from the run's own envelopes
(run record id `20261124-032415-6a7a0251`, not committed), against the
control `20261121-015858-147252b9`:

| | Control (supplies `metal3`) | Trial (supplies `metal5`) |
| --- | --- | --- |
| Legs drawn / total | 111 / 365 | 114 / 377 |
| Nets full / partial / none | 14 / 12 / 39 | 15 / 13 / 37 |
| Declined: route-vs-route / same-layer spacing | 226 / 28 | 204 / 59 |
| Shorted nodes | 0 | 0 |
| Routed DRC | 4 (`met3.space.1`) | 10 (`met3.space.1` 4, `capm.enclosing.via3.1` 3, `capm.separation.via3.1` 3) |
| LVS | `mismatch` (1489) | `mismatch` (1483) |

The shipped unrouted stream stayed at 0 DRC violations. The leg-total basis
differs between rows, so the comparison is nets routed in full and decline
reasons, as the record's "Reading the ladder" warns.

**Disposition: rejected; supplies stay on `metal3`.** The trial routes one
more net in full and draws no short, but routed-build DRC rises from 4 to 10
(the `met4` supply via ladders land on MiM-cap layers and trip the
`capm.*.via3.1` rules), same-layer-spacing declines more than double (28 to
59), and the combined decline count rises (254 to 263) on a larger leg
total. LVS stays `mismatch` with no closure. Read strictly, "more nets in
full" alone could be taken as an improvement; this trial is recorded as a mixed
result whose DRC regression outweighs a single net, not as a clean win. No
record was minted, so the control remains the newest record. Envelope sha256s (fetch with `klt artifact get <sha256> --repo
2AMLogic/sky130-pll`). The row is derived from every envelope in
`route_lever_tally.py`'s evidence set, including the per-block compose
responses that carry all 65 nets (the top-level `compose.top.response.json`
declares no nets and backs no routing cell). Original run
`20261124-032415-6a7a0251`: `drc.json`
`23c8fba66c2ec5739d41fafeb2ad511b30aee8246720b96382ba544cd3bcf2c3`,
`lvs.json` `4857fb97730047c620b433e7b757cb4cf17156860430eb9b7fecddff72aa030c`,
`extract.json` `0fb37dd55a35624161ea76967dd90bc76cea2d2154e3aa728f07fb81b25ce1c0`,
`build.json` `8f599546fc7b3ab5c689a97694d0519ebfb8c26d4c0013b9ceb8f0d8649660c3`.
That run's per-block compose envelopes were not retained, so the routing
cells (legs, nets full/partial/none, declines) were re-measured by repeating
the identical trial (same single variable and pins; the flow's outputs were
not committed and no record was minted). The re-run reproduced every cell of
the table exactly (114 / 377 legs, 15 / 13 / 37 nets, 204 / 59 declines,
routed DRC 10 with the same rule split, LVS `mismatch` 1483, 0 shorted
nodes) and an identical `build.json` hash. Its full evidence set, under
`layout/pll/build/20261124-034618-4529de39/route-spot-check/`:
`build.json` `8f599546fc7b3ab5c689a97694d0519ebfb8c26d4c0013b9ceb8f0d8649660c3`,
`compose.clk_buf.response.json`
`a75556a02c954d3b56413806b74f6c278a81d79c7833b5633e032d1a3d401852`,
`compose.divider_intN.response.json`
`84b39232dcdf79c65a2358dbe62c0e4764e812b4550fd82d9913156f1beb180d`,
`compose.loop_filter.response.json`
`1cd7590313cd85b1c12a049af5eb6e926e35afb8818165770b4ecbec118681c1`,
`compose.pfd_cp.response.json`
`71b75e60ca1a6493d5378181419d1d2426002ab96d0e7dbd869a6e7d8251d03b`,
`compose.top.response.json`
`dec9ba12e829bb09a9390eb38c156b9d26855abae70231eefeb335d05faa4126`,
`compose.vco_ring5.response.json`
`d9aee20ef45eeca40292f80c4d083e62d5f27e177df1cd81026001f09f718d84`,
`drc.json` `97f248136f4470a3ec2f18ea9fe8f29dedf7be87189e4615d557e8cf0d27a011`,
`extract.json` `07a04370b0379055050824a940bff84e68ff430b4224f53abce5ebc24120c68e`,
`lvs.json` `318319c5ab07dfed6c724be6e0c413afe75db2077d19e2f3b559800a18558b65`.
`metal5` is not the top role (`metal6` = `met5` exists), so further
exclusive-plane variants remain possible but are not pursued here.

The unrouted *shipped* stream is unchanged by all of it — the interior
channel is applied to the routed spot-check build only, and the shipped
build's DRC stays clean (asserted by the record).

Two capabilities the `#46` pin bump makes available are deliberately **not yet adopted**,
because adopting either changes drawn geometry and needs its own evidence:
`klt gen cap_array` (#1117) in place of this flow's `klt draw` MiM plates, and
block `orientation` (#1166), which the divider's single row does not need
today.

### Layer-suggestion search trial (klayout-tools#1962's fix) — measured, adopts nothing

[klayout-tools#1962](https://github.com/2AMLogic/klayout-tools/issues/1962)
closed upstream on 2026-12-05 (PR #7943, merge commit `7550d12766b9`):
`klt gen-compose` gained an opt-in `routing.suggest_layers` mode, a bounded
deterministic search over `connectivity[].layer_role` for the nets a caller
leaves unpinned, each candidate checked by an ordinary compose pass. No PyPI
release contains it as of that date — the newest, `v0.10.0` (published
2026-12-05T04:30Z), sits 391 commits behind the fix (`gh api
.../compare/v0.10.0...7550d127` → `status: ahead`) — so the pinned `0.8.0`
cannot request it, and a commit pin would be the only way to. It was
therefore measured in a throwaway venv at the fix commit (`klt
0.10.1.dev391+g7550d12766b9`, KLayout `0.30.13` — the engine that build names
as tested-against, where the pin carries `0.30.12`), on this design's own
per-block compose requests, touching neither the pin nor `pll_layout.py`.
Nothing here is a record: the flow was not re-run at a pin it does not have.

The same request as the newest record (every lever on, no suggestion) at the
two pins:

| | `klayout-tools==0.8.0` (`20261121-015858-147252b9`) | fix commit `7550d127` |
| --- | --- | --- |
| Legs drawn | 111 / 365 | 116 / 374 |
| Nets full / partial / none | 14 / 12 / 39 | 17 / 15 / 33 |
| Shorted nodes | 0 | 0 |
| Routed-build DRC | 4 (`met3.space.1`) | 0 |
| `klt lvs` | `mismatch`, 1489 | `mismatch`, 1444 |

The search on top of that — one `klt gen-compose` per block with
`routing.suggest_layers` set. "Pins kept" is this flow's own request, the
supplies and four fanout nets pinned by their levers; "no pins" strips every
`layer_role`, so the search covers those nets too:

| Block | Declared nets | Searchable nets (pins kept / no pins) | Candidate space (pins kept / no pins) | Budgets tried | Result (pins kept / no pins) | Nets the closest trial closed |
| --- | --- | --- | --- | --- | --- | --- |
| `clk_buf` | 5 | 3 / 5 | 216 / 7,776 | 32, 300 / 8,000 | `budget_exhausted`, `conflict` / `conflict` | none |
| `loop_filter` | 4 | 2 / 4 | 36 / 1,296 | 32, 40 / 1,300 | `budget_exhausted`, `conflict` / `conflict` | none |
| `vco_ring5` | 21 | 17 / 21 | 1.7e13 / 2.2e16 | 32, 400 / 400 | `budget_exhausted` / `budget_exhausted` | none / `SN4` |
| `pfd_cp` | 35 | 31 | 1.3e24 | 32 | `budget_exhausted` | `NB`, `REF` |

`conflict` is the tool's own verified verdict that every candidate was
evaluated and none routed every net: the 300- and 8,000-budget `clk_buf`
runs evaluated all 216 and all 7,776 candidates, the `loop_filter` runs all
36 and all 1,296. So no plane assignment at all closes those two blocks —
with this flow's pins kept, and again with nothing pinned. The larger two
blocks are unchanged at the default budget, where `assignments` comes back
empty and the saved layout is the original request's; a budget of 32 costs
about 250 s on `pfd_cp` (roughly 8 s per compose evaluation). In every
incomplete case the drawn geometry is the no-suggestion run's.

An independent sweep through ordinary compose, pinning one net at a time to
`metal3`, `metal4` and `metal5`, agrees. No single re-plane gains a fully
routed net in `clk_buf` (9 moves), `loop_filter` (6) or `vco_ring5` (51). In
`pfd_cp` (31 searchable nets x 3 planes = 93 moves) the notes kept from the
throwaway sweep classify 91: 83 flat, 4 that lose a net and 4 that gain one
or two. The other 2 moves were not classified in those notes, and the sweep
output was not committed, so this write-up does not assign them. Re-pinning
`DNN` and `UPN` together on `metal3` is the best composition found: it routes
8 of the block's 35 nets in full, against 5, a gain of three. That is a
different set from the search's own closest trial above, which closed two
more nets (`NB`, `REF`) in one candidate. The larger single-composition
gain, three more nets design-wide out of 48 not fully routed, is the ceiling
this avenue measures on this design, with no change to the LVS verdict.

**Why the residual is not an assignment problem.** The declined legs are
dominated by the supplies: `pfd_cp` names `VDD` (95) or `GND` (73) as the
blocking net on 168 of 197 declined legs, `vco_ring5` on 37 of 52. The
smallest exhaustive case shows the shape. In `clk_buf`, `N1` has six legs;
the five it loses all end at one of two drain pads, each 0.67 um from a
source pad whose supply route sets out across it (`via-drop landing pad
(0.42um square at (11.56, 1) on layer (69, 20)) overlaps already-routed net
'VDD' on that plane`), so the pin's landing pad sits under a supply on the
fallback plane — and with every net free the search still returns
`conflict`, so no plane choice separates them. In `loop_filter` the lost
legs name causes of the same kind: a drawn MiM top plate (`capm`) the met1
backbone cannot reach, and a path through another capacitor's interior.
Both are properties of this flow's placement and cap drawing — devices
shelf-packed in `(flavor, W, L)` order with no regard to connectivity,
plates drawn with no via stack — not of which plane a net is given.

**What the comparison itself lacked at that point.** The same run showed the
LVS request could not come back clean against any layout: its reference
carried the 42 standard-cell instance calls but none of the library's
definitions, the library's sizes were misread once appended, device
combination was off, no tap geometry carried a named net, and the top level
declared no connectivity. Each of those is closed or measured below.

**Disposition: nothing adopted from the search.** No pin bump for it: at the
time the fix was unreleased and the request unchanged gained three nets and
a clean routed-build DRC but no LVS movement. No `suggest-layers` lever in
`pll_layout.py`: on this design it returns no assignment to replay (the
search gives a caller nothing for a partial result —
[klayout-tools#9071](https://github.com/2AMLogic/klayout-tools/issues/9071)).
No typed-in planes for `DNN` and `UPN`: they are specific to this exact
placement and do not change the verdict.

### The comparison itself (issue #18)

The next increment took the four items that trial isolated which are not
placement, at the same `klayout-tools==0.8.0` pin (no release past `0.10.0`
existed, and `0.10.0` itself predates every fix cited below). Measured on
this design's own routed spot-check; the newest record's "LVS (spot-check)"
section is the evidence.

| | Before (`20261121-015858-147252b9`) | After |
| --- | --- | --- |
| `reference.unresolved_subckt_call` | 42 | 0 |
| Reference devices / layout devices | 95 / 749 | 749 / 749 (579 / 579 once combined) |
| `body_verification.status` | `unverified` (372 NMOS, 44 PMOS) | `verified` |
| Top-level nets declared / legs drawn | 0 / 0 | 5 / 0 of 12 |
| Legs drawn (blocks + top) | 111 / 365 | 211 / 482 |
| Nets fully routed inside the blocks | 14 | 12 |
| Shorted nodes / routed-build DRC | 0 / 4 | 0 / 4 (`met2.space.1`) |
| `klt lvs` | `mismatch`, 1489 | `mismatch`, 1993 |

- **The reference resolves its standard cells.** `reference.spice` now
  carries the library's own definition of every cell the schematic
  instantiates (`stdcell_models`, derived from the device cards), and
  `reference.device_map.json` names the three device names the pinned deck
  does not know (`pfet_01v8_hvt` and the two `special_*` wrappers), each
  mapped to the class of the regular device the PDK defines it as. Two
  upstream fixes are closed but in no release — the wrapper names
  ([klayout-tools#9070](https://github.com/2AMLogic/klayout-tools/issues/9070))
  and the SI-scaled sizes, `w=420000u` read as 420000 um
  ([klayout-tools#9069](https://github.com/2AMLogic/klayout-tools/issues/9069))
  — so this flow states both itself: the device map in the request, and the
  sizes re-expressed as the bare micrometres the library means
  (`library_definitions_text`, exact decimal rescale under the library's
  ambient `.option scale=1.0u`). Both are pinned-reader workarounds to drop
  when the pin passes those fixes. The record asserts the result with a
  routing-independent check: one `klt lvs` per instantiated library cell,
  the PDK cell's own GDS against the emitted definition — all 12 `match`
  (nets and devices), where none matches with the library's own spelling.
- **`options.combine_devices` is on.** Accepted at the pin; both sides go
  749 → 579 devices, the same parallel devices folded on each (the
  `device.unmerged_fingers` diagnostic that motivates it exists only at
  later builds, so the count change is the evidence at this one).
- **Every device body is on its schematic net.** The `tap-ring` lever
  encloses each matched array in a guard ring (`mos_array`
  `add_guard_ring`) and wires the ring's four tie pads onto the devices'
  bulk net, which `plan.json` now records per member. All 127 tie legs
  route, and `klt extract` reads every body back on a real net: the NMOS
  through the common substrate onto `GND`, the analog PMOS wells onto `VDD`.
  The cost is real and recorded: the rings reshape the shelf packing, and
  two nets that routed in full before (`clk_buf`'s and `vco_ring5`'s) no
  longer do — 14 → 12 — while drawn legs rise 111 → 211, 127 of them ties.
  A layout with tied bodies is worth more than two diagnostic nets.
- **The top level declares its wiring.** The `top-connectivity` lever
  promotes each block's terminals to ports of its composed cell (`pins[]`,
  klayout-tools#1189 nesting, which the pinned `gen-compose` supports) and
  the top composition declares the schematic's own inter-block nets
  between them (`plan.json`'s `top_wiring`, read from the instance cards).
  Every analog block exposes all of its terminals; the divider exposes
  none, because its library cells are placed with no declared ports — the
  pinned `gen-compose` can derive them from the cells' pin labels
  (`ports_from_labels`, klayout-tools#2927), which was measured next and
  is not adopted ("The divider's pins" below).
  The router draws none of the 12 inter-block legs: ten are refused by its
  approach rule (a leg may enter a block only on the side its port faces,
  and a composed block exposes one port per net, so a net across three
  blocks in a row cannot be entered from both sides in the middle one —
  [klayout-tools#9522](https://github.com/2AMLogic/klayout-tools/issues/9522)),
  two clear that and are declined at their landing pad. The declaration
  issue #156 needed from this record exists; a design-wide rail also needs
  those legs to draw.

#### The divider's pins — `ports_from_labels`, measured, not adopted

The in-repo step this page named next — deriving the divider's library-cell
ports from their pin labels (`blocks[].cell.ports_from_labels`,
klayout-tools#2927) so the divider's internal wiring can be declared — was
run on this design at the same `klayout-tools==0.8.0` pin (2026-12-09),
touching neither the pin nor `pll_layout.py`. Each of the 42 cell instances
was placed as a `cell` block with its metal pins declared from the library's
own `.subckt` port order (its two well pins, `VPB`/`VNB`, are labelled on
the well layers rather than on metal and are not ports), the divider's nets
declared in `connectivity[]` from the instance cards, and the block's 11
terminals promoted with `pins[]`. Two requests, each one `klt gen-compose`
on the placement the shipped build uses:

| Divider block | Unrouted (control) | Ports at their label positions | Landing search (`access`) on the pins that have one |
| --- | --- | --- | --- |
| Nets declared | 0 | 50 | 10 |
| Nets routed in full / in part | 0 / 0 | 13 / 5 | 6 / 1 |
| Legs drawn | 0 | 22 / 1,898 | 8 / 1,750 |
| Declined: reaches the pin from behind | -- | 1,757 | 1,722 |
| Terminals promoted to a composed port | 0 of 11 | 11 of 11 | 4 of 11 |
| Nets merged that the schematic keeps apart | 0 | 0 | 0 |
| `klt drc` on the block | clean (0) | 115 (`li1.space.1` 90, `met1.space.1` 24, `met2.space.1` 1) | 22 (`li1.space.1`) |
| `klt lvs` against `.subckt divider_intN`, both sides flattened | `mismatch`, 1090 | `mismatch`, 1068 | `mismatch`, 1082 |

- **It works as a declaration.** The compose accepts both requests and
  reports the derived ports, and a net it reports `routed` is connected
  among the pins the request declared: extraction puts those pins of each
  on one net (in the landing-search column one of the six, `NB4`, has a
  third pin the request could not declare). Nothing is merged that the
  schematic keeps apart, across cells (no extracted net carries pins of two
  schematic nets) or inside one (every library cell's own net partition
  survives, compared against that cell extracted on its own). *Not recorded
  as a retrievable object:* the extraction outputs behind the "merged"
  row and the per-cell comparison were not committed to a manifest, so this
  bullet and that table row are a reading of the trial run, not re-checkable
  evidence.
- **It fails as routing.** A derived port carries no facing side, so the
  router treats all 221 of them as facing east and refuses 1,757 of the 1,898
  declared legs (93%) as reaching the pin from behind
  ([klayout-tools#9525](https://github.com/2AMLogic/klayout-tools/issues/9525)).
  The legs it does draw land their via-drop pad — a fixed 0.42 um square on
  the port's own layer, where a minimum-pitch li1 pin leaves 0.045 um to the
  neighbouring net (read off the library cell geometry; no recorded object
  carries the gap) — inside the cell: 115 spacing violations, every one
  touching router-drawn metal, on a cell row that is clean unrouted
  ([klayout-tools#9526](https://github.com/2AMLogic/klayout-tools/issues/9526)).
- **The landing search does not rescue it.** `access` is all-or-nothing per
  compose — one pin without a legal landing fails the whole request — and a
  single-block probe per distinct cell finds no legal landing on 33 of the
  library's 43 signal pins (all 24 rail pins have one; the 33 refusals and
  12 probes are *not recorded* as retrievable objects). Restricting the
  request to the pins that do leaves 10 declarable nets, 6 of them routed,
  and those still draw 22 `li1.space.1` violations.
- **A promoted one cannot be consumed.** A parent composition that names a
  promoted label-derived port in `connectivity[]` crashes with a
  `TypeError` instead of a JSON error
  ([klayout-tools#9527](https://github.com/2AMLogic/klayout-tools/issues/9527);
  the reproduction at the pin with that issue's own three-call synthetic is
  *not recorded* as a retrievable object), so
  exposing the divider's terminals would not let the top level wire them.

**Disposition: nothing adopted.** No request shape is added to
`pll_layout.py`: at this pin it cannot draw the divider's wiring without
spacing violations, cannot reach most pins at all, and cannot hand its
terminals to the level above. The divider's wiring is an upstream wait on
those three issues, not the in-repo step this page called it before the
measurement, and the default flow, its record and its numbers are
unchanged. Evidence (fetch with `klt artifact get <sha256> --repo
2AMLogic/sky130-pll`): label positions — `compose.divider_intN.request.json`
`9823eaa1332fa7008cd9b98a50005b32302a04ac4d7edee3e35b51fd684d6452`,
`compose.divider_intN.response.json`
`c5c7e24b4acbd57c6ea6c6924e21cc5323e90cd15851972ea876a81935dc8a2a`,
`drc.json`
`1800403a9e12c91911ca93f91b4291d82bd93ad82d63f600853fc094e2b37b9b`,
`lvs.divider.json`
`8128fd27f744fb96001f7d98f70e7306e8a9298d7466c61fda3ceaf9a2eea18c`;
landing search — `compose.divider_intN.request.json`
`4d76234bcce8a19d76926e349214f6586f943fcc6a39bfbc7892c4a66811b6f0`,
`compose.divider_intN.response.json`
`20d085cc7e0f67a77382a66445bb585ba3dc5e35dff3ff4587e87f03ab45decc`,
`drc.json`
`c39efc7c8a11cbc6578218a6cbe59a799159b64b4798d166ab95651576d9ad7a`,
`lvs.divider.json`
`9f8f015b93a57362bdebfd311bf65b72b1d09a99f628d4100773323d0811b1ea`;
control — `drc.json`
`9df7a1b00b98cde555096ef300d1d9c632515677c652b75efb005b37e81abe47`,
`lvs.divider.json`
`d1ffe7270a730fdef8a0849028f15b56ed716c2219bacd621f13bc83ce6d47af`.
The 33 landing refusals, the 12 successful probes, the extraction outputs,
the three-call reproduction and the scripts that ran the trial are **not**
cited here: no manifest of them was committed, so only the ten objects
above are retrievable by digest, and the claims that rest on the others are
marked *not recorded* where they are made. Re-running the trial would mint
a manifest under `manifests/artifacts/`.

#### The divider's pins, re-measured at the git-commit pin (issue #18, 2026-12-09)

`layout/requirements.txt` pinned `klayout-tools` at commit `1064e2c5`
at the time of this run (klayout 0.30.14; it has since moved to `773f1934`,
see below), which carries the fixes for klayout-tools#9525, #9526
and #9527 (see that file's header). The trial above was re-run at it with
the committed `layout/bin/divider_ports_trial.py` — the same 42 library
cells at the shipped placement, ports derived from pin labels, the divider's
**signal** nets declared (48 nets, 176 legs; the supply nets are not
declared, so this is *not* the 1,898-leg request above and the leg counts
are not comparable to it), then `klt drc`, `klt extract` and `klt lvs`
against `.subckt divider_intN` with both sides flattened.

| Divider block, signal nets | no `direction_deg` | `direction_deg: 90` | `direction_deg: 90` + `routing.minimal_ladder` |
| --- | --- | --- | --- |
| Nets routed / partial / unrouted | 13 / 4 / 31 | 14 / 2 / 32 | 21 / 7 / 20 |
| Legs drawn | 21 / 176 | 23 / 161 | 43 / 151 |
| Declined: reaches the pin from behind | 35 | **0** | **0** |
| Declined: crosses an already-routed net | 31 | 138 | 107 |
| Terminals promoted (signal terminals) | 9 of 9 | 9 of 9 | 9 of 9 |
| `klt drc` | 110 (`li1.space.1` 88, `met1.space.1` 22) | 101 (74, 27) | **20 (`met1.space.1` 20)** |
| `klt lvs`, nets / devices matched | 0 / 0 | 0 / 0 | 0 / 0 |
| `klt lvs` status | `mismatch`, 1071 | `mismatch`, 1069 | `mismatch`, 1049 |

- **#9525 and #9526 do what they say.** Naming a side removes every
  "reaches the pin from behind" refusal, and `routing.minimal_ladder` sizes
  the port-layer pad at the deck floor and removes every `li1.space.1`
  violation (88 → 0). Both are opt-in per request.
- **It is still not LVS-clean, and still a miss.** Nothing matches: 303
  layout nets against 257 reference nets, 0 devices matched of 484 on each
  side. The wiring that remains refused is one routing plane's worth of
  crossings (107 legs refused as crossing an already-routed net) plus 20
  `met1.space.1` violations on the drawn legs.
- **Not measured here:** nets merged that the schematic keeps apart (the
  extraction envelopes are stored but were not graded against the schematic
  partition in this pass); the supply nets; the parent-level consumption of
  a promoted label-derived port (#9527's crash) — no parent composition
  naming one was run; and the top-level inter-block legs with
  `pins[].request.direction_deg` (#9522): the default flow's record
  (`20261209-115018-bd3b2985`) ran at this pin without requesting it, so its
  inter-block numbers are the unchanged request's, not a #9522 measurement.
- **Nothing is adopted into `pll_layout.py`.** The result is not an
  improvement the shipped build could carry: it would add a 20-violation DRC
  regression to a clean layout for a compare that still matches nothing.
  Raw outputs: manifest `manifests/artifacts/layout-pll-divider-ports-20261209.manifest.json`
  (24 objects; `klt artifact get <sha256> --repo 2AMLogic/sky130-pll`). LVS
  results — `lvs.nodir.json`
  `a0762f02de703a79956203707d86b36143e32fbd20b71be64e7a42fd733bd37a`,
  `lvs.dir90.json`
  `626f019401f191aafa836d1f55c0d6ae49b5624230d2e820a98b2e4993a707d2`,
  `lvs.dir90_ml.json`
  `7acc588915cba5246290434aff0c184ebde05bcb4d3c9b54df21bccfdb23459d`.
  This section supersedes the 0.8.0 trial above for the three klayout-tools
  issues it names; that text is kept as the record of what the earlier pin did.
  The newest record's own `record.md` (`20261209-115018-bd3b2985`, lines
  111 and 129) carries the pre-bump generator prose — that the pinned `klt`
  still misreads the library's SI-scaled sizes (#9069), and that the divider's
  wiring is "an upstream wait at this pin" on #9525/#9526/#9527. Both are
  superseded by this subsection and the friction table above: all of those
  issues are closed and in this pin, and the actual reason the label-derived
  ports are not adopted is the in-repo trade-off in the last bullet. The record
  is append-only and left as emitted; the generator no longer writes either
  claim.

**What remains is routing, and it is a miss, recorded as one.** The
compare is still `mismatch` with nothing matched. Its raw count rose
(1489 → 1993) for the same reason the reference grew: the library's 654
devices are now in the reference and each is unmatched while the divider is
unwired, where before they were absent from the compare altogether. The
layout is still unwired inside the
analog blocks (placement-structural, above), between the blocks, and across
the divider -- and a flattened whole-design compare can only match once it
is. The three are in different states at this pin:

- **Inside the analog blocks** -- the placement rework the issue's scope
  call keeps out of this increment; unchanged.
- **Between the blocks** -- klayout-tools#9522's fix is in the pin, but the
  inter-block legs were **not re-measured** in this pass (the default flow
  ran without requesting `pins[].request.direction_deg`). That measurement
  was made afterwards, at the same pin, in the next subsection: every
  direction request was refused (klayout-tools#9629) and the build stays at
  1 of 12 legs drawn. This closing summary describes the `1064e2c5` run and
  is kept as the record of it; the next subsection supersedes its
  between-the-blocks bullet. The `top-supply-plane` lever ("The top level
  above the blocks", below) since lifts that to 3 of 11 legs, `VDD` in
  full.
- **Across the divider** -- klayout-tools#9525 and #9526 are fixed and
  measured working at this pin (all nine signal terminals promoted, no leg
  refused as reached from behind). #9527's fix is in the pin, but its own
  path -- a parent composition consuming a promoted label-derived port -- was
  **not run** in this pass. Of the scope that was measured, what remains is
  the in-repo request-shape trade-off above: one routing plane's worth of
  crossing refusals plus the 20 `met1.space.1` violations. The supply nets
  and the grading of the extraction envelopes against the schematic
  partition are also unmeasured (see "Not measured here" above).

#### The inter-block legs with a stated port direction (klayout-tools#9522), measured, not adopted

The row above left one thing unmeasured: the top-level inter-block legs with
`pins[].request.direction_deg` (klayout-tools#9523, the fix for #9522, is an
ancestor of the pin: `gh api .../compare/773f1934...05258cd6` ->
`behind_by: 125`). Run on 2026-12-09 at `773f1934` with a throwaway driver
(not committed; it wraps `promoted_pins` and `Builder.compose` and touches no
file in the repo): each promoted terminal was asked to face the side of its
block toward the centroid of the other blocks on its net, wherever that side
is the nearer half of the block.

- **Nothing could be requested.** Of 12 terminals, 9 were asked for a
  direction and all 9 were refused by `gen-compose` with
  `port_request_on_connectivity_port` ("wired by connectivity[]; a coordinate
  request cannot move a routed port"); 3 had no legal side. Every analog
  block's terminals are wired inside that block, so the refusal covers all of
  them. A direction moves nothing, so the refusal is broader than its stated
  reason; filed generically as
  [klayout-tools#9629](https://github.com/2AMLogic/klayout-tools/issues/9629).
- **Result with every request dropped = the unchanged build:** 1 of 12
  inter-block legs drawn (the `VDD` leg of "The routed spot-check at the
  klayout-tools#9607 pin" below), the rest
  declined at the block-interior crossing or the pin-layer check. No
  `klt drc` / `extract` / `lvs` was run on it; no record was minted.
- **Not adopted, still a miss.** The clean `klt lvs` this issue asks for is
  not met. Not tried: promoting the terminals through a pin that is not
  router-wired (a placement change, which this issue's standing guidance
  rules out without an operator call).
- **Not recorded.** The throwaway driver was not committed and no manifest of
  the trial was minted, so the 9-refused / 3-no-legal-side split is not
  re-derivable from the tree; the refusal message is corroborated by
  klayout-tools#9629, which quotes it verbatim ("Observed on commit
  773f1934"). Re-running the trial would mint a manifest under
  `manifests/artifacts/`.
- **Partly superseded (2026-12-10):** with the `top-supply-plane` lever
  the December 10 control, `20261210-042048-42896358`, draws 3 of 11 inter-block
  legs — `VDD` in full — without any direction request. The refusals on
  `GND`'s other legs and on `CP`, `VCTRL` and `VCOCLK` stand. See "The
  top level above the blocks" below.

#### Clock-buffer ground direction

At the pinned `klt` commit `615fc69a`, the clock buffer's ground pad accepts
`pins[].request.direction_deg = 270`. This lets the loop filter reach that
pad from the south at the existing placement. The `buffer-ground-south`
lever applies the direction to the routed spot-check.

| Whole PLL at the same pin and placement | December 10 control | South-facing buffer ground |
| --- | ---: | ---: |
| Inter-block legs drawn / attempted | 3 / 11 | 4 / 10 |
| Inter-block ground legs drawn | 1 | 2 |
| DRC violations | 0 | 0 |
| Extracted nodes with multiple labels | 0 | 0 |
| LVS mismatches | 1,984 | 1,984 |

The router attempts one fewer ground leg once it connects the buffer.
`VDD` still reaches all three blocks that expose it. Extraction reported
one node per supply in both runs. The routed whole-PLL comparison matches
0 of 310 reference nets and 0 of 579 devices.

The local direction trial requested nine legal directions across the four
analog blocks. In degrees, these were `pfd_cp` (VDD 90, CP 0),
`loop_filter` (GND 270, CP 180), `vco_ring5` (GND 180, VCTRL 180) and
`clk_buf` (VDD 270, GND 270, CLKIN 0). All nine composed. Changing only the buffer ground
reproduced the routing gain. A separate divider trial used
`divider_ports_trial.py --direction 90 --minimal-ladder`, with the
divider's promoted CLK and FBCLK facing south for the parent. The parent
consumed its nine promoted signal ports and attempted the `FBCLK` and
`VCOCLK` connections. Both nets remained unrouted. The divider's internal
wiring introduced 20 `met1.space.1` violations, also present in whole-PLL
DRC. The default flow therefore keeps the divider placement-only.

A terminals-only trial removed the divider's internal `connectivity` and
`routing` from that request and promoted the nine signals plus the first
cell's `VPWR`/`VGND` rail pins as VDD/GND. Using the inherited
directions produced six whole-PLL DRC violations and a signal-to-supply
short (`CLK|VCOCLK|VDD|VPWR`). With the directions above, adjusted to
180° for the loop filter ground and 270° for the divider ground, DRC was
clean and that short disappeared. Extraction
still returned ten multi-label nodes, including `FBCLK|Q` and `VDD|VPWR`.
LVS matched four nets and 21 devices. Adopting this variant needs a check
of those nodes against the schematic connectivity of the labelled cell
instances.

The artifact store carries the [December 10 control](reports/20261210-042048-42896358/record.md)
and the [December 11 default flow with south-facing buffer ground](reports/20261211-165931-da9142e5/record.md).
The divider label-port variants above were measured locally.
On a worker with the artifact broker, these commands reproduce the control
and then the south-facing variant.

```sh
PLL_ROUTE_LEVERS=cross-block-plane,interior-channel,supply-plane,fanout-plane,tap-ring,top-connectivity,top-supply-plane \
  layout/bin/run-pll-layout-flow.sh
layout/bin/run-pll-layout-flow.sh
```

#### Whole-PLL HV channel routing and LVS match (issue #18, 2026-12-11)

The `block-hv-routing` lever (`layout/bin/hv_routing.py`, enabled in the
default routed build) completes block-internal routing across all five blocks,
all six inter-block routes, and all 11/11 chip pins on the existing floorplan,
achieving a clean whole-PLL `klt lvs` `match` with 0 DRC violations and 0
group ownership findings. See the
[record](reports/20261211-235758-ff0aeb16/record.md) (manifest
`manifests/artifacts/layout-pll-20261211-235758-ff0aeb16.manifest.json`, 179
objects including `route-spot-check/pll_top.gds`). The shipped unrouted stream
(`--no-route`) is untouched: all 38 shipped GDS files, `plan.json`, and
`drc.json` have identical SHA-256 digests to `20261211-185726-5968b20e`.

| Whole PLL at pin `615fc69a`, same floorplan | Prior (`20261211-185726-5968b20e`) | Adopted (`20261211-235758-ff0aeb16`) |
| --- | ---: | ---: |
| Block nets routed in full (all 5 blocks) | 13 / 65 (divider undeclared) | **113 / 113** (`pfd_cp` 35/35, `loop_filter` 4/4, `vco_ring5` 21/21, `divider_intN` 48/48, `clk_buf` 5/5) |
| Inter-block nets / legs drawn | 6 / 6 (12 / 12 legs) | **6 / 6** (**12 / 12 legs**, 0 warnings) |
| Total legs drawn (blocks + top) | 226 / 493 | **339 / 339** (0 declined) |
| Chip pins promoted to `pll_top` | 10 / 11 (missing `CLK`) | **11 / 11** (`VDD`, `GND`, `REF`, `RESETB`, `NSEL0..5`, `CLK`) |
| Routed-build DRC violations | 0 | **0** (`status: clean`) |
| Unexplained multi-label nodes | 0 (11 name-level candidates) | **0** (**53 / 53** pass the group ownership check) |
| `net.supply_fragmented` | 0 | **0** (every block that uses each supply) |
| `body_verification.status` | `verified` (573 MOS) | **`verified`** (573 / 573 MOS) |
| Whole-PLL `klt lvs` matched nets / devices | 4 / 310, 21 / 579 | **310 / 310**, **579 / 579** |
| Whole-PLL `klt lvs` status / errors | `mismatch`, 1,850 errors | **`match`, 0 errors** (6 warnings-only entries) |

What `block-hv-routing` does on the existing floorplan:

- **Analog blocks (`pfd_cp`, `vco_ring5`, `clk_buf`):** uses `gen-compose`'s
  plane-bearing waypoints (`#2930`) with `routing.minimal_ladder: true`.
  When `tap-ring` is enabled, each MOS array also routes its `TAP_S` tie.
  Single-row devices climb straight on
  `metal3` (`met2`) (S/D south, G north); two-row arrays split Row 0 south and
  Row 1 north with `G` escaping east on `metal2` into the inter-column channel.
  Horizontal trunks run on `metal4` (`met3`) in north/south block channels, and
  S-to-N bridges stay on `pfd_cp`'s west edge and `vco_ring5`/`clk_buf`'s east
  edges so adjacent blocks never overlap.
- **Loop filter (`loop_filter`):** when block HV routing is active, `draw_mim_cap`
  adds a DRC-clean `via3` `(70/44)` + `met4` `(71/20)` top-plate contact inside
  `capm` (preserving the exact capacitor bbox), allowing all 4 nets (`GND`,
  `Z1`, `CP`, `VCTRL`) to route cleanly with disjoint west-channel tracks and
  `CP` promoted on the west-most resistor pin (`XR1.R0_B`).
- **Divider (`divider_intN`):** computes neighbor-cleared legal landing points
  up to `metal3` for all 137 signal pins across the 42 abutted standard cells
  (reusing pre-existing `mcon`+`met1` pin contacts on `dfrtp_2.RESET_B` and
  `xor2_2.B`, filed generically upstream as
  [klayout-tools#9854](https://github.com/2AMLogic/klayout-tools/issues/9854)),
  assigns global conflict-free north/south vertical `metal3` rays and `metal4`
  horizontal tracks with west-side bridges, clusters same-net pins within
  `0.90 um` on `metal3`, and abuts 1 physical `sky130_fd_sc_hd__tapvpwrvgnd_1`
  well/substrate tap cell (0 transistors) at the east end of the row to tie
  `VPB` -> `VDD` and `vsubs` -> `GND`.
- **Top level (`pll_top`):** routes `VDD`, `CP`, and `VCTRL` on `metal6`
  (`1.6 um`) and `GND`, `FBCLK`, and `VCOCLK` on `metal5` (with
  `loop_filter.GND` stepping onto `metal3` outside `capm`), and promotes all
  11/11 chip pins including `CLK` -> `clk_buf.CLKOUT`.
- **Multi-label group ownership.** For each multi-label node, the check finds
  the schematic net that owns its labels. It checks each attached terminal's
  layout group, device class, and terminal type against that net. All 53 nodes
  passed. A gate moved to a different input of the same mux can still pass
  when both inputs allow NFET gates. MOS array members also share allowances.
  The whole-PLL LVS result supplies the independent topology comparison.
- **Warnings-only LVS disclosure:** `klt lvs` reports `status: match` and
  `error_count: 0`, with 6 warnings-only entries: `device.geometry_not_compared`
  (2: `res_xhigh_po`, `sky130_fd_pr__model__cap_mim`), `device.placeholder_value`
  (2: `R` and `C` excluded under `reference.form: subckt-call`), `topology`
  (1: 0-device `pnp` class), and `topology.flattened` (1: 18 circuits flattened).
  `power_connectivity.status` is `unchecked` because `reference.form` is
  `subckt-call` (where `VDD` and `GND` are verified directly in the topology
  compare).

#### Divider terminal promotion and full inter-block routing (issue #18, 2026-12-11)

The routed spot-check promotes the divider's terminals and completes all
declared inter-block routes on the existing floorplan using the
`divider-terminals` and `top-interblock-routing` levers. The alias check
compares label spellings with schematic-derived sets. See the
[record](reports/20261211-185726-5968b20e/record.md) and its
[erratum](reports/20261211-185726-5968b20e/errata.md).
The shipped unrouted stream is untouched (all 38 shipped GDS files,
`plan.json`, `build.json`, and `drc.json` are byte-identical to
`20261211-165931-da9142e5`).

| Whole PLL at pin `615fc69a`, same floorplan | Prior default (`20261211-165931-da9142e5`) | Adopted (`20261211-185726-5968b20e`) |
| --- | ---: | ---: |
| Terminals promoted across all 5 blocks | 16 / 27 (divider 0 / 11) | **27 / 27** (divider 11 / 11) |
| Chip pins promoted to `pll_top` | 3 / 11 | **10 / 11** (`VDD`, `GND`, `REF`, `RESETB`, `NSEL0..5`) |
| Inter-block nets routed in full | 1 / 5 (`VDD`) | **6 / 6** (`VDD`, `GND`, `FBCLK`, `CP`, `VCTRL`, `VCOCLK`) |
| Inter-block legs drawn | 4 / 10 | **12 / 12** (`compose.top` exit 0, 0 warnings) |
| `clk_buf` internal nets routed in full | 2 / 5 | **3 / 5** (`CLKIN` now routed) |
| Total legs drawn (blocks + top) | 217 / 491 | **226 / 493** |
| Routed-build DRC violations | 0 | **0** |
| Unexplained multi-label nodes / name-level alias candidates | 0 / 0 | **0 / 11** |
| `net.supply_fragmented` | 0 (analog only) | **0** (all 5 blocks unified) |
| Whole-PLL `klt lvs` matched nets / devices | 0 / 310, 0 / 579 | **4 / 310**, **21 / 579** |
| Whole-PLL `klt lvs` mismatches | `mismatch`, 1,984 | **`mismatch`, 1,856** (-128) |

What changed in the routed request (existing floorplan untouched):

- **Divider terminals (`divider-terminals`):** promotes all 11 divider
  terminals from `ports_from_labels` with no internal divider routing (so
  the divider stays DRC-clean), facing `CLK`/`FBCLK`/`GND` south and
  `VDD`/`RESETB`/`NSEL0..5` north. Any south-facing `li1` pin within 0.56 um
  of the cell's bottom `VGND` `met1` rail (`XFBFF.Q` for `FBCLK`, at
  `y = 0.51 um`) is stubbed to `y = 0.70 um` via `pins[].request.y_um`,
  which clears `met1.space.1` under `routing.minimal_ladder` at the top level.
- **Inter-block routing (`top-interblock-routing`):**
  1. `promoted_pins(..., prefer_routable=True)` selects a routable `li1`/`met1`
     pin over a `capm` plate when both exist, so `loop_filter.CP` promotes
     `loop_filter_resxhigh_w1_l2p53.R0_B` (`li1`) instead of `XC2.TOP` (`capm`).
  2. Inside `loop_filter`, the `CP` resistor-to-resistor leg detours north
     (`y = 3.0 um`) clear of `XR3.R0_A` (`VCTRL`), preventing a `met1` overlap
     when top-level `VCTRL` drops down to `XR3.R0_A`.
  3. Inside `clk_buf` (no MiM caps and no nets in `fanout_nets`), supplies
     lift to `metal4` (`met3`), routing `CLKIN` in full (`2/5 -> 3/5`) and
     leaving `metal3` (`met2`) clear for `VCOCLK`.
  4. Legal channel-facing `direction_deg` requests (`pfd_cp.GND` 270°,
     `loop_filter.CP`/`VCTRL` 270°, `clk_buf.GND` 270° and `CLKIN` 0°) plus
     bbox-derived perimeter/inter-block channel waypoints route all six
     inter-block nets cleanly (`VDD`/`CP`/`FBCLK` on `metal5`, `GND` on
     `metal2`, `VCTRL` on `metal6` at 1.6 um, `VCOCLK` leg 1 on `metal2` and
     leg 2 on `metal3`).
- **Multi-label alias candidates.** All 11 extracted multi-label nodes have
  spellings that fit a schematic-derived alias set. The spot-check counted
  devices on each candidate node, including `VDD|VPWR` (312 = 79
  analog + 233 divider; 0 gates, 0 nFETs), `GND|VGND` (649 = 414 analog +
  235 divider; 0 gates, 0 pFETs), `CLK|CLKIN|VCOCLK` (5 = 1 VCO drain + 2
  `clk_buf` gates + 2 divider `XPA` gates), `DIV|FBCLK|Q` (8 = 4 PFD gates +
  4 `XFBFF.Q` devices), `RESETB|RESET_B` (4), `A|NSEL0` (4), `B|NSEL1` (4),
  `C|NSEL2` (4), `D|NSEL3` (4), `A|NSEL4` (4), and `A|NSEL5` (8).
  `route_lever_tally.py` and `render-pll-record.py` check each node's label
  spellings against `build.json`'s schematic-derived `expected_label_aliases`.
  A short onto a same-named pin of another instance could pass this check.
  The count of unexplained multi-label nodes is 0. Device-terminal
  connectivity still needs an audit.
- **Whole-PLL LVS remains open for #18.** `klt lvs` reported 1,856
  mismatches. Every declared inter-block net is wired. The output chip
  terminal `CLK` (wired to `clk_buf.CLKOUT`) still needs promotion to a
  `pll_top` pin (10 of 11). Block interiors are also incomplete (the analog
  per-block routing residual and the divider's internal single-row wiring with 20
  `met1.space.1` violations and 34 unrouted nets in `gen-compose`). No
  extraction-level evidence yet localizes the remaining mismatches.

#### The routed spot-check at the klayout-tools#9607 pin (issue #18, 2026-12-09)

`layout/requirements.txt` moved from `1064e2c5` to `773f1934` (51 commits on;
the reason is klayout-tools#9607, which adds a `warnings[]` entry when two
distinct nets' drawn route metal touches). Both flows were re-run at it (PLL
`20261209-143622-c833221e`, trivial cell `20261209-144246-c833221e`).

- `klt lvs` on the routed spot-check: `mismatch`, 1,987 mismatches, 0 of 310
  reference nets and 0 of 579 devices matched. Routing coverage 214 of 493
  legs drawn (the `1064e2c5` record's counts are in its own `record.md`).
  DRC 0 on both the shipped and the routed build.
- `GND|VDD` is **still one node** in the routed build's extraction.
- **The new backstop did not fire:** every `compose.*.response.json` of the
  run has an empty `warnings[]`, so the short is not caught at compose time
  by it.
- **Localised (follow-up pass, same pin, scratch re-run of the routed build;
  no new record minted):** each of the five blocks extracts with no merged
  labels on its own; the merge appears only in `pll_top`. The top composition
  draws exactly one route, the `VDD` leg `pll_pfd_cp` -> `pll_vco_ring5`
  (418 um, `metal2`, `routed: true`). Its last segment runs west to east at
  the target pin's y *through* `pll_vco_ring5`, crossing that block's own
  met2 polygon (the one carrying `GND`) before landing on the met2 polygon of
  its `VDD` pin (an interior pin, about half the block's width from the
  edge, facing the side the route comes from). So the short is route metal
  against **block-owned** metal of another net, which #9607's backstop
  documents as out of its scope. Filed generically as
  [klayout-tools#9620](https://github.com/2AMLogic/klayout-tools/issues/9620);
  no minimal reproduction exists yet (two synthetic attempts stopped at other
  guards first), which the issue says plainly.
- No clean `klt lvs` is claimed: this issue's acceptance criterion is not met.

#### The routed spot-check at the klayout-tools#9622 pin (issue #18, 2026-12-09)

`layout/requirements.txt` moved from `773f1934` to `804ada3e` (21 commits on;
the reason is klayout-tools#9622, the response to
[klayout-tools#9620](https://github.com/2AMLogic/klayout-tools/issues/9620),
the issue filed from the previous section's localisation: it adds a `warnings[]` entry when a route
runs through another net's metal inside a block). Both flows were re-run at it
(PLL `20261209-190714-3dc696f5`, trivial cell `20261209-191135-3dc696f5`).

- `klt lvs` on the routed spot-check: `mismatch`, 1,987 mismatches, 0 of 310
  reference nets and 0 of 579 devices matched; 214 of 493 legs drawn; DRC 0 on
  both builds. Every figure equals the `773f1934` record's: the pin change
  moved no routing.
- `GND|VDD` is **still one node** in the routed build's extraction.
- **The new backstop did not fire either:** all twelve `compose.*.response.json`
  of the run (six per build) have an empty `warnings[]`, including the routed
  build's `compose.top`, whose one drawn leg is the `VDD` route the previous
  section localised. So neither #9607's touch warning nor #9622's
  through-block-metal warning catches this short at compose time at this pin.
  The routed `compose.top` still draws one leg (`routed: true`) and the
  extraction still merges `GND|VDD`, so the same short stands; whether
  #9622's check is expected to cover this nested-block interior-pin shape is
  not settled by this pass. #9620 was already closed when this record was
  minted, so the measurement was posted on the open tracker for this shape,
  [klayout-tools#9621](https://github.com/2AMLogic/klayout-tools/issues/9621)
  ([comment](https://github.com/2AMLogic/klayout-tools/issues/9621#issuecomment-7563730907)),
  whose fix is in review as
  [klayout-tools#9624](https://github.com/2AMLogic/klayout-tools/pull/9624).
  The next increment's step: bump the pin past the #9624 merge and re-measure.
  Evidence: the record's `compose.top.response.json` and
  `route-spot-check/extract.json`.
- No clean `klt lvs` is claimed: this issue's acceptance criterion is not met.

#### The routed spot-check at the klayout-tools#9624 pin (issue #18, 2026-12-09)

`layout/requirements.txt` moved from `804ada3e` to `615fc69a`, the merge of
[klayout-tools#9624](https://github.com/2AMLogic/klayout-tools/pull/9624) (the
fix in review for [klayout-tools#9621](https://github.com/2AMLogic/klayout-tools/issues/9621)).
Both flows' pin discipline is unchanged; the PLL flow was re-run at it (PLL
`20261209-234417-5fbc3592`).

- `klt lvs` on the routed spot-check: `mismatch`, 1,987 mismatches, 0 of 310
  reference nets and 0 of 579 devices matched (same figures as the `804ada3e`
  record: the pin change moved no routing).
- `GND|VDD` is **still one node** in the routed build's extraction.
- **The #9624 backstop now fires**: the routed build's `compose.top` carries one
  `warnings[]` entry (VDD route metal touches `GND`-carrying metal inside block
  `pll_vco_ring5` on layer 69/20 near (671.450, 8.520) um); the other eleven
  compose responses are empty. This is the first pin at which compose reports
  this short, but like #9607 and #9622 it only warns; the router still draws it.
- No clean `klt lvs` is claimed: this issue's acceptance criterion is **not
  met** and is recorded as a miss. The remaining gap is the router drawing the
  `VDD` leg through the VCO block's `GND` metal (warned, not avoided), plus the
  routing coverage gap (214 of 493 legs drawn). Evidence: the record's
  `route-spot-check/lvs.json`, `extract.json` and `compose.top.response.json`.
  The next section removes that short on this side.

#### The top level above the blocks (issue #18, 2026-12-10)

The short the three sections above chased was a request error on this side
as much as a tool gap. The top level pinned both supplies to
`SUPPLY_LAYER_ROLE` (`metal3`, met2) -- the plane the blocks route their own
supplies on -- and `gen-compose`'s checks do not look inside a placed
block, so the `VDD` leg into the VCO composed `routed: true` straight
through that block's `GND` metal. The `top-supply-plane` lever takes the
top level off that plane:

- A supply every promoted pin of which is a base-layer port
  (`BASE_PIN_LAYER`, li1 -- every `mos_array`/`res_array` port) routes on
  `TOP_SUPPLY_LAYER_ROLE` (`metal5`, met4), one above every plane a block
  routes on, so an inter-block backbone can meet block-internal metal only
  through its own via ladder.
- A supply that also leaves a block through a plate does not lift. This
  design's `GND` leaves `loop_filter` through a MiM capacitor's bottom
  plate (`met3`, drawn under `capm`), and a leg landing there from above
  needs the met3-met4 via the plate's own rules forbid. It is pinned to the
  base plane instead (`ROUTING_LAYER_ROLE`, `metal2`), named explicitly, so
  the router grants it neither the `cross_block_layer_role` fallback nor
  its automatic plane climb.

Which supplies lift is derived at build time from the generators' own
`ports[]` (`lifted_supply_nets`), never typed in, and the record states it.

Measured with the committed `layout/bin/top_plane_trial.py` at the pinned
`615fc69a` (commit `e9b269bf`): one routed build, six top-level requests
that differ only in `connectivity[].layer_role` for the two supplies. Each
variant carries its own `gen-compose`, `klt drc`, `klt extract` and `klt
lvs` envelopes.

| Top-level `VDD` / `GND` | Legs drawn | Nets full / partial / none | Shorted nodes | Routed DRC | `net.supply_fragmented` | `klt lvs` |
| --- | --- | --- | --- | --- | --- | --- |
| `metal3` / `metal3` -- the request of every record through `20261209-234417-5fbc3592` | 214 / 493 | 12 / 16 / 42 | 1 (`GND\|VDD`) | 0 | 2 | `mismatch`, 1987 |
| unpinned -- the router's default plane, fallback and automatic climb | 214 / 493 | 12 / 16 / 42 | 1 (`GND\|RING0\|VDD`) | 0 | 2 | `mismatch`, 1986 |
| `metal4` / `metal4` | 215 / 492 | 13 / 15 / 42 | 0 | 0 | 1 | `mismatch`, 1986 |
| `metal5` / `metal5` | 216 / 492 | 13 / 16 / 41 | 0 | 0 | 1 | `mismatch`, 1986 |
| `metal4` / `metal5` | 218 / 489 | 14 / 15 / 41 | 0 | 2 (`capm.enclosing.via3.1`, `capm.separation.via3.1`) | 0 | `mismatch`, 1983 |
| **`metal5` / `metal2` -- adopted** | 216 / 492 | 13 / 16 / 41 | **0** | **0** | **0** | `mismatch`, 1984 |

- **Lifting removes the short; unpinning does not.** One plane above the
  blocks no `VDD` backbone can cross a block's met2 `GND` rail. Left to its
  own choice the router accepts the leg on the base plane instead, through
  a `RING0` leg of the same block (`GND|RING0|VDD`): nothing rejects a
  route that touches metal inside a block, and klayout-tools#9621's fix
  (#9624) only warns.
- **Why `GND` stays down.** On `metal5` its leg into the loop filter lands
  a via on the capacitor's bottom plate and trips the two `capm` rules --
  the effect the #575 trial measured for block-level supplies on `met4`, and
  the gap filed as [klayout-tools#9658](https://github.com/2AMLogic/klayout-tools/issues/9658).
  On the base plane the same leg is accepted, DRC stays 0, and the loop
  filter's three capacitor plates join the rest of `GND` through it (the
  other blocks already share `GND` through the common substrate). Lifting
  both supplies, one row apart, joins `GND` as well, at the cost of those
  two violations; that row is not taken.
- **What the adopted request changes.** `VDD` is routed in full across the
  three blocks that expose it, two legs. Each supply reads back as one
  node: `VDD` with 79 devices, `GND` with 414, and `net.supply_fragmented`
  goes 2 to 0. Read off each variant's stored `extract.json` (*not* a
  field of the stored `tally.json` rows): no gate, no nFET terminal and
  nothing of the divider sits on `VDD`, and no gate or pFET terminal on
  `GND`, in the four lifted rows. The shipped unrouted stream is
  byte-identical to the previous record's: all 38 GDS files, `plan.json`,
  `build.json` and `drc.json` have the same sha256 in both manifests.
- **Still a miss.** `klt lvs` remains `mismatch` with nothing matched. 216
  of 492 legs are drawn; `CP`, `VCTRL` and `VCOCLK` draw no top-level leg
  (`CP`'s loop-filter terminal is a `capm` top plate, outside the router's
  via stack; the other two are refused by the approach rule), five of
  `GND`'s six legs are declined, and the divider exposes no terminal at
  all. The first two rows count 493 legs and the `metal4`/`metal5` row 489
  where the others count 492, so compare nets in full and the supply
  columns across rows, not leg percentages. Not measured: `metal6`, a
  per-leg plane (`connectivity[].legs[].layer_role`) or waypoints.

Evidence: `manifests/artifacts/layout-pll-top-plane-trial-20261210.manifest.json`
(102 objects; `klt artifact get <manifest>#<name> -o <out>`), under
`layout/pll/top-plane-trial/20261210/<variant>/`. The six `tally.json` rows,
each carrying the sha256 of every envelope it was derived from:
`block-plane`
`2e864f826fc9a5be63ce3a905acf0d24b3417bc31a916e9c1a4f2828cd9cc8dc`,
`unpinned`
`a59252a6eddc32a4aea9999f138d02998aca949fc251d26a9be8dd6b03d2a763`,
`one-above`
`1fa7870ec7f30b667e362f0dc3cf0a9b11f1eb55137374b54dcb6c3759565bd3`,
`two-above`
`bef7b68dfa0ac506ee9c7aa1f26db6f6b755954601a98407b10c0f48a7728105`,
`split-planes`
`61e81bcd73311f54de64adb831caa7b6d51f996560ed8d412cf88f0c53832450`,
`adopted`
`1b90718fcf0212b940c578303ae941dadd40f68fc6f37b96a235541ab968309d`.
The full run of the adopted supply-plane request, with every block
re-composed, is the [December 10 control](reports/20261210-042048-42896358/record.md).

## Directory layout

The tree below is the layout of a run's output. For a record minted after
#371 only `record.md` sits in `reports/<record-id>/`; every other file is a
manifest entry named `layout/pll/reports/<record-id>/<path>`.

```
layout/pll/
  README.md                  # this file
  reports/
    LATEST                   # record ID used by signoff (issue #459)
    <record-id>/             # <YYYYMMDD-HHMMSS>-<short-git-sha>, one per run
      record.md              # verdicts + the schematic-vs-extracted tables (read first)
      plan.json              # the schematic-derived plan: device set + full port/net map
      build.json             # placement/composition summary
      pll_top.gds            # the layout
      pll_<block>.gds        # per-block composed cells
      <group>.gds            # per-group `klt gen`/`klt draw` primitives
      gen.<group>.json       # each generator's own response envelope
      compose.<block>.request.json / .response.json
      drc.json, extract.json, extract.<cell>.json, *.extract.spice
      cells.top.json, cells.<block>.json
      renders/overview.png   # `klt render` all-layer overview
      report.md              # `klt report --format github-summary` rendering
      route-spot-check/      # the same build with the router enabled (GDS deleted)
        reference.spice      # schematic netlist, top level's .subckt/.ends uncommented for `klt lvs`,
                            # with the standard-cell library's definitions appended (issue #18)
        reference.device_map.json    # the library's device wrappers, for the request's reference.device_map
        lvs.request.json, lvs.json   # `klt lvs` request/result against the routed build (issue #18)
        lvs.libcell.<cell>.json      # one `klt lvs` per library cell: its emitted definition vs the PDK GDS
```

`<record-id>` and the `dirty` flag follow the same convention as
`layout/trivial-cell/reports/` and `sim/` — see `layout/README.md`.

## Re-qualified under open_pdks f6eeac7 (issue #298)

The "measured at `open_pdks c6d73a35`" statements above are historical and
left as written. The current record, `reports/20261020-164647-ba142d6`
(`reports/LATEST`), was produced under `open_pdks f6eeac7…` at the current
schematic; its `REQUALIFICATION.md` states what it supersedes and separates
the PDK effect (none: DRC clean, spot-check LVS unchanged) from the design
effect (`clk_buf` added, larger divider). The ERC record is
`erc-reports/20261020-165500-ba142d6`.
