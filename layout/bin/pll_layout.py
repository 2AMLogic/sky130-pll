#!/usr/bin/env python3
"""Schematic-driven PLL layout builder (issue #16).

Reads the *authored schematic's own netlist* (`design/top/netlist/top.spice`,
the closed-loop hierarchy landed by #28) and derives, deterministically, the
layout's device set from it -- then drives `klt` to draw that device set and
compose it into one `pll_top` GDS. Nothing about the device set is typed in
by hand here: every drawn device exists because a device card in the
schematic netlist asked for it, which is what makes "the layout matches the
schematic's device set" a checkable claim rather than an assertion.

Two halves, deliberately separated so the first is testable with no PDK and
no `klt` installed (`layout/tests/test_pll_device_set.py` exercises it):

1. **Plan** (pure, PDK-free): parse the netlist, classify every device card,
   group the MOS devices of each block into matched arrays keyed by
   `(flavor, W, L)`, and lay the groups out on a shelf-packed floorplan.
   `build_plan()` returns plain JSON-serialisable data.
2. **Build** (impure): run `klt gen` / `klt draw` per planned group, then
   `klt gen-compose` per block and once more for the top cell.

Scope caveat, stated here because it is the honest headline of this
deliverable: this is a **device-level floorplan**, not a routed full-custom
layout. Inter-device routing is limited to what `klt gen-compose`'s
point-to-point router can do (2-pin nets); every larger net is declared in
the composition request's `connectivity[]` and reported back in
`unrouted_nets[]`. DRC-clean and LVS-clean closure are issues #17/#18, not
this one. See `layout/pll/README.md` for the full "what is and is not
verified" statement.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import subprocess
import sys
from decimal import Decimal
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
_BIN_DIR = Path(__file__).resolve().parent
for _p in (REPO_ROOT, _BIN_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import hv_routing

from sim.harness import klt_submit

# --- Device model recognition ----------------------------------------------
#
# The ratified supply flavor is sky130's 1.8 V core devices (DR-001, see
# spec/decision-records/DR-001-supply-flavor-scope.md). These tables are the
# only place a model name is turned into a drawable primitive, so a stray
# 3.3 V-class device carried over from the gf180-pll port cannot be drawn
# silently -- it raises `PlanError` instead (and
# layout/tests/test_pll_device_set.py asserts the netlist contains none).

MOS_MODELS = {
    "sky130_fd_pr__nfet_01v8": "nfet",
    "sky130_fd_pr__pfet_01v8": "pfet",
}

RESISTOR_MODELS = {
    # model -> `klt gen res_array` flavor param
    "sky130_fd_pr__res_xhigh_po": "xhigh",
    "sky130_fd_pr__res_high_po": "high",
    "sky130_fd_pr__res_generic_po": "generic",
}

# MiM capacitors have no `klt gen` generator (see layout/pll/README.md's
# friction section), so they are drawn as plate geometry with `klt draw` on
# the two layers the curated sky130 extraction deck recognises the device by.
CAP_MODELS = {
    "sky130_fd_pr__cap_mim_m3_1": ("met3", "capm"),
}

STDCELL_PREFIX = "sky130_fd_sc_hd__"

#: (layer, datatype) pairs used by the drawn MiM capacitor plates. Sourced
#: from the curated sky130 extraction deck's own capacitor definition
#: (`klayout_tools.decks.sky130.EXTRACTION_DECK.capacitors[0]`:
#: top_plate=(89, 44) capm.drawing over bottom_plate=(70, 20) met3.drawing).
CAP_LAYERS = {"met3": (70, 20), "capm": (89, 44)}

#: The (layer, datatype) every `klt gen mos_array` / `res_array` port is
#: reported on: sky130 li1.drawing, the landing layer a via ladder reaches
#: from any routing plane (one cut per metal hop, straight up the stack).
#: The two plate terminals `draw_mim_cap` synthesizes are the only ports of
#: this design not on it. `lifted_supply_nets` keys on this (issue #18).
BASE_PIN_LAYER = (67, 20)
MET1_PIN_LAYER = (68, 20)
ROUTABLE_PIN_LAYERS = frozenset({BASE_PIN_LAYER, MET1_PIN_LAYER})
TOP_HIGH_LAYER_ROLE = "metal6"
TOP_HIGH_WIDTH_UM = 1.6
DIVIDER_LABEL_LAYERS = (
    {"layer": 67, "datatype": 5},
    {"layer": 68, "datatype": 5},
)
DIVIDER_RAIL_PORTS = {"VDD": "VPWR", "GND": "VGND"}
DIVIDER_WELL_PORTS = frozenset({"VPB", "VNB"})
DIVIDER_SOUTH_MIN_Y_UM = 0.56
DIVIDER_SOUTH_STUB_Y_UM = 0.70

#: Curated-deck electrical constants, used only to predict what `klt extract`
#: should report back for a drawn passive (the record's cross-check), never to
#: size anything. Sourced from `klayout_tools.decks.sky130.EXTRACTION_DECK`:
#: `resistors[...].sheet_rho_ohm_sq` for `res_xhigh_po`, and
#: `capacitors[0].area_cap_f_um2` / `.perim_cap_f_um` for the MiM stack.
SHEET_RHO_OHM_SQ = {"xhigh": 2000.0, "high": 319.8, "generic": 48.2}
MIM_AREA_CAP_F_UM2 = 2.0e-15
#: Perimeter/fringe term of the same MiM stack, in F per um of top-plate
#: perimeter. `klt extract` reports a MiM capacitor as
#: `W*L*area_cap_f_um2 + 2*(W+L)*perim_cap_f_um`; the area term alone
#: undercounts a small unit capacitor by up to ~15%, which is why the deck
#: carries both (klayout-tools#512/#517, reaching this repo with issue #46's
#: pin bump -- the `0.2.0` release predates it and reported the area term
#: only). The record predicts the same two-term value so its
#: schematic-vs-extracted capacitor comparison stays exact.
MIM_PERIM_CAP_F_UM = 1.9e-16

#: Bottom-plate (met3) overhang beyond the capm top plate, per side (um).
#: The schematic's W/L is the *capacitor* size, i.e. the capm plate, since
#: that is the layer the extraction deck measures the area of; met3 is drawn
#: larger so the plate is fully landed.
CAP_BOTTOM_MARGIN_UM = 0.2

#: Standard-cell library the divider's cells come from, and its row height
#: (sky130 high-density library). Cells are placed in one abutted row on the
#: site grid -- see `plan_block` for why one row.
STDCELL_LIB = "sky130_fd_sc_hd"
STDCELL_ROW_UM = 2.72
#: Each library cell's drawn bbox overhangs its logical (site-grid) width by
#: this much per side -- nwell/pwell overhang shared with the abutting cell.
STDCELL_BBOX_OVERHANG_UM = 0.19

#: The library's SPICE view, appended to the `klt lvs` reference so the
#: schematic's standard-cell calls resolve (issue #18): without the
#: definitions `klt lvs` reports one `reference.unresolved_subckt_call` per
#: instance, a category that forces `mismatch` on its own. Resolved from the
#: same `libs_ref` the library GDS comes from -- see
#: `Builder.stdcell_library_asset`.
STDCELL_LIBRARY_SPICE = ("spice", f"{STDCELL_LIB}.spice")

#: The ambient geometry scale the library's own SPICE is written under:
#: every `sky130_fd_sc_hd.spice` device card spells its size in SI units
#: (`w=420000u l=150000u`), which the PDK reads under the `.option
#: scale=1.0u` its own `libs.tech/ngspice/all.spice` sets. `klt lvs` at the
#: pinned `klayout-tools==0.8.0` does not honour that directive and reads
#: `420000u` as 420000 um (klayout-tools#9069, fixed upstream 2026-12-06 in
#: a commit no PyPI release contains), so `library_definitions_text`
#: re-expresses exactly those tokens as the micrometres the library means.
#: Decimal, not float: the rewrite must be exact, and `420000 * 1e-6` is not.
STDCELL_LIBRARY_SCALE = Decimal("1e-6")

#: `reference.device_map` for the library's own device names: the curated
#: sky130 deck at the pinned build knows only `sky130_fd_pr__nfet_01v8` /
#: `sky130_fd_pr__pfet_01v8`, and a flattened reference cannot resolve a
#: card naming anything else. Each entry maps a wrapper to the class of the
#: regular device the PDK defines it as -- the library's pFETs are the HVT
#: flavour of the same 1.8 V device, and its "special" cells wrap one
#: regular device each -- and the deck's extraction classes carry no flavour
#: to preserve (`options.compare_mos_flavour` is off). Upstream curates these
#: as read-side aliases (klayout-tools#9070, fixed upstream 2026-12-06, in
#: no PyPI release); the request names them until the pin passes it.
STDCELL_LIBRARY_DEVICE_MAP = {
    "sky130_fd_pr__pfet_01v8_hvt": "pfet",
    "sky130_fd_pr__special_nfet_01v8": "nfet",
    "sky130_fd_pr__special_pfet_01v8_hvt": "pfet",
}

#: Spacing left between placed groups inside a block, and between blocks at
#: the top level (um). Well above every curated-deck same-layer spacing rule,
#: so block-to-block spacing is never the binding DRC constraint.
GROUP_SPACING_UM = 4.0
BLOCK_SPACING_UM = 20.0

#: Shelf-packer target width for a block's own group floorplan (um). Groups
#: are placed left to right and wrap to a new shelf past this, which keeps a
#: block's aspect ratio sane without pretending to be a real floorplanner.
BLOCK_TARGET_WIDTH_UM = 220.0

#: Router settings handed to `klt gen-compose` (`routing.layer_role`
#: `"metal2"` is met1 with a via1 drop back to each pad's own li1 layer).
ROUTING_LAYER_ROLE = "metal2"
ROUTING_WIDTH_UM = 0.3

#: Routing levers the *routed spot-check build* requests (issue #548). Every
#: one of these is a shipped `klt gen-compose` / `klt gen` capability this
#: generator never asked for until issue #548 measured what they buy; the
#: unrouted *shipped* build is untouched by all of them (see `Builder` for
#: where each one enters the request).
#:
#: The second plane for cross-block/self-net fallback legs: one metal role
#: above the met1 primary, so a same-block leg that would short across
#: another of its own block's pads on met1 retries on met2 instead
#: (`routing.cross_block_layer_role`, klayout-tools#1168). Per-net planes for
#: the supplies (`connectivity[].layer_role`, klayout-tools#1655) so the
#: rails stop competing with signals for the one met1 plane; the fanout
#: signals get their own plane one higher still. `interior_channel_um` on
#: `mos_array` (klayout-tools#1531, closed) reserves navigable row/column
#: gap bands the router is allowed to pass through
#: (`navigable_regions`, subtracted from a block's obstacle bbox per
#: klayout-tools#1835) -- sized for one routing width plus the same-layer
#: spacing either side of it.
CROSS_BLOCK_LAYER_ROLE = "metal3"
INTERIOR_CHANNEL_UM = 1.0
SUPPLY_LAYER_ROLE = "metal3"
FANOUT_LAYER_ROLE = "metal4"
#: How many of the highest-pin-count non-supply nets get a per-net plane.
#: #18 warns against exhaustive hand assignment of every declared net; this
#: stays a handful by construction (the set is derived from the plan at
#: build time, never typed in).
FANOUT_NET_LIMIT = 4

#: The plane the *top level* routes a lifted supply net on (issue #18's
#: `top-supply-plane` lever): one above every plane a block routes on
#: (`FANOUT_LAYER_ROLE` is the highest), so an inter-block backbone can
#: meet block-internal metal only through its own via ladder. The router's
#: checks do not look inside a placed block: on the blocks' own supply plane
#: a top-level leg composed `routed: true` straight through a block's
#: other-supply strap and `klt extract` read `GND|VDD` as one node
#: (klayout-tools#9621, whose fix warns and still draws it).
TOP_SUPPLY_LAYER_ROLE = "metal5"

#: `mos_array`'s guard-ring tie landing pads (`params.add_guard_ring`,
#: klayout-tools#1493), reported on the ring's own local metal -- one per
#: side. Wiring them onto the array's body net is what gives the extracted
#: device bodies a real, named net instead of the deck's synthesized
#: substrate (`vsubs`) or an anonymous well node (issue #18).
TAP_PORTS = ("TAP_N", "TAP_S", "TAP_E", "TAP_W")

#: The selectable lever names (`--route-levers`), in the order issue #548
#: applied and measured them, followed by the issue #18 levers. ``all`` (the
#: default) and ``none`` are convenience spellings the CLI expands.
ROUTE_LEVER_NAMES = (
    "cross-block-plane",
    "interior-channel",
    "supply-plane",
    "fanout-plane",
    "tap-ring",
    "top-connectivity",
    "top-supply-plane",
    "buffer-ground-south",
    "divider-terminals",
    "top-interblock-routing",
    "block-hv-routing",
)


def parse_route_levers(spec: str) -> frozenset[str]:
    """Expand a `--route-levers` argument into a set of lever names.

    ``all`` (an empty argument means the same) selects every lever in
    `ROUTE_LEVER_NAMES`; ``none`` selects nothing. Anything else is a
    comma-separated subset, so the measurement ladder in issue #548 could
    run one lever at a time cumulatively; an unknown name is a `PlanError`
    rather than a silently dropped no-op (the same convention `klt` itself
    applies to unrecognized request keys).
    """
    text = spec.strip()
    if text in ("all", ""):
        return frozenset(ROUTE_LEVER_NAMES)
    if text == "none":
        return frozenset()
    levers = {name.strip() for name in text.split(",") if name.strip()}
    unknown = levers - set(ROUTE_LEVER_NAMES)
    if unknown:
        raise PlanError(
            f"unknown route lever(s) {sorted(unknown)} -- allowed: "
            f"{list(ROUTE_LEVER_NAMES)}, all, none"
        )
    return frozenset(levers)


class PlanError(Exception):
    """The schematic netlist contains something this builder cannot draw."""


# --- 1. Netlist parsing (pure, PDK-free) ------------------------------------


def read_cards(netlist_text: str) -> dict[str, list[dict[str, Any]]]:
    """Parse a flat SPICE netlist into `{subckt: [instance card, ...]}`.

    Handles xschem's `+` continuation lines and its `*`-comment convention.
    An instance card is `{name, model, nets, params}` -- the trailing tokens
    of the form `k=v` are params, the last remaining positional token is the
    model/subckt name, and everything between the instance name and the model
    is the ordered net list.
    """
    joined: list[str] = []
    for raw in netlist_text.splitlines():
        line = raw.rstrip()
        if line.startswith("+") and joined:
            joined[-1] = joined[-1] + " " + line[1:].strip()
        else:
            joined.append(line)

    blocks: dict[str, list[dict[str, Any]]] = {}
    current: str | None = None
    for line in joined:
        stripped = line.strip()
        # xschem comments out the *top-level* subcircuit's own header/footer
        # ("**.subckt top ..." / "**.ends") while emitting its instance cards
        # uncommented, so the top level is a subcircuit in every way that
        # matters here. Uncomment those two forms before the comment filter.
        if stripped.startswith("**.subckt") or stripped.startswith("**.ends"):
            stripped = stripped[2:]
        if not stripped or stripped.startswith("*"):
            continue
        lowered = stripped.lower()
        if lowered.startswith(".subckt"):
            current = stripped.split()[1]
            blocks.setdefault(current, [])
            continue
        if lowered.startswith(".ends"):
            current = None
            continue
        if stripped.startswith("."):
            continue
        if current is None:
            continue

        tokens = stripped.split()
        params: dict[str, str] = {}
        positional: list[str] = []
        for token in tokens[1:]:
            if "=" in token:
                key, value = token.split("=", 1)
                params[key.upper()] = value
            else:
                positional.append(token)
        if len(positional) < 2:
            raise PlanError(f"unparsable instance card: {stripped!r}")
        blocks[current].append(
            {
                "name": tokens[0],
                "model": positional[-1],
                "nets": positional[:-1],
                "params": params,
            }
        )
    return blocks


def _um(card: dict[str, Any], key: str) -> float:
    raw = card["params"].get(key)
    if raw is None:
        raise PlanError(f"{card['name']} ({card['model']}) has no {key} param")
    try:
        return float(raw)
    except ValueError as exc:  # pragma: no cover - malformed netlist
        raise PlanError(f"{card['name']}: {key}={raw!r} is not a number") from exc


def classify(card: dict[str, Any]) -> str:
    """Return the primitive kind this instance card draws as."""
    model = card["model"]
    if model in MOS_MODELS:
        return "mos"
    if model in RESISTOR_MODELS:
        return "resistor"
    if model in CAP_MODELS:
        return "capacitor"
    if model.startswith(STDCELL_PREFIX):
        return "stdcell"
    raise PlanError(
        f"{card['name']}: no layout primitive is defined for model {model!r} "
        "(if this is a new device flavor, extend MOS_MODELS/RESISTOR_MODELS/"
        "CAP_MODELS in layout/bin/pll_layout.py rather than drawing it as "
        "something it is not)"
    )


def _slug(value: float) -> str:
    text = f"{value:g}".replace(".", "p").replace("-", "m")
    return text


def factor_rows_cols(count: int) -> tuple[int, int]:
    """Pick a `(rows, cols)` pair whose product is exactly `count`.

    Exactly -- never rounded up -- so an array never draws a device the
    schematic did not ask for. `rows` is the largest divisor of `count` at or
    below its square root, which keeps the array as close to square as its
    own factorization allows (18 -> 3x6, 6 -> 2x3, 5 -> 1x5, 1 -> 1x1).
    """
    if count < 1:
        raise PlanError(f"cannot lay out a group of {count} devices")
    rows = 1
    for candidate in range(1, int(math.isqrt(count)) + 1):
        if count % candidate == 0:
            rows = candidate
    return rows, count // rows


def _mos_array_group(
    group_id: str,
    flavor: str,
    w_um: float,
    l_um: float,
    rows: int,
    cols: int,
    members: list[dict[str, Any]],
    *,
    row_channel: bool = False,
) -> dict[str, Any]:
    """One `mos_array` group dict for `rows` x `cols` of `members` (in order).

    Shared by both the single-block and row-split paths in `plan_block` below
    so the two only differ in what `rows`/`cols`/`members` slice they pass --
    everything about how a group's own params/members are shaped is written
    once. `row_channel` is a plan-only marker (never forwarded into `params`,
    which is passed to `klt gen` verbatim) recording *why* this group is
    `rows=1`: `True` means it is one row of a larger matched group that was
    split so `GROUP_SPACING_UM` of real inter-block space falls where an
    opaque multi-row `mos_array` call would otherwise leave a zero-width
    internal row gap (issue #18) -- distinct from a group that is `rows=1`
    simply because `factor_rows_cols` found it has too few devices to need a
    second row. `layout/tests/test_pll_layout_plan.py` reads this back
    instead of parsing `id` strings.
    """
    count = len(members)
    return {
        "id": group_id,
        "kind": "mos_array",
        "generator": "mos_array",
        "row_channel": row_channel,
        "params": {
            "w_um": w_um,
            "l_um": l_um,
            "rows": rows,
            "cols": cols,
            "dummy": 0,
            "flavor": flavor,
            # A matched array is only meaningful common-centroid when its
            # device count is even; an odd count cannot be paired, so it
            # falls back to plain row-major order. See the row-splitting
            # comment at this function's call site for why callers only ever
            # pass an odd count here when the *whole* schematic-declared
            # group is odd (never as a side effect of splitting an even one).
            #
            # `common_centroid` is `klt gen mos_array`'s own documented
            # default and a real centroid-symmetric visiting order (its
            # `_centroid_order`): instance 2k is immediately followed by its
            # point-reflection through the grid center, so a matched pair
            # lands centroid-symmetrically and a linear process gradient
            # cancels across it. That is the standard analog matching
            # technique, and this loop covers every matched group in the
            # design -- the VCO ring stages, the PFD/CP current mirrors, the
            # divider transistors.
            #
            # Forcing this to a plain "array" measurably improves this
            # flow's routing spot-check coverage (see `layout/pll/README.md`
            # for the 2x2 measurement). It is deliberately NOT taken. The
            # routing spot-check is a diagnostic build -- the stream this
            # flow actually ships is unrouted -- whereas the
            # device-to-position assignment this field controls is a
            # property of the shipped geometry. Trading real device matching
            # in the shipped layout for a better number in a diagnostic is
            # exactly the kind of laundering this repo's CLAUDE.md forbids;
            # the routing gap is recorded as a miss instead.
            "topology": "common_centroid" if count % 2 == 0 else "array",
            "gate_contact": True,
        },
        "count": count,
        "members": [
            {
                "device": card["name"],
                "unit": index,
                # xschem writes a MOS card as `X<name> d g s b <model>`.
                # `mos_array` draws no per-unit body terminal, so `b` is not
                # a composable port -- but it is the schematic's own body
                # net, recorded here because the guard-ring tie (issue #18's
                # tap-ring lever) is wired onto exactly this net.
                "bulk": card["nets"][3],
                "ports": {
                    f"U{index}_D": card["nets"][0],
                    f"U{index}_G": card["nets"][1],
                    f"U{index}_S": card["nets"][2],
                },
            }
            for index, card in enumerate(members)
        ],
    }


def plan_block(block_name: str, cards: list[dict[str, Any]]) -> dict[str, Any]:
    """Group one `.subckt`'s device cards into drawable layout groups."""
    mos: dict[tuple[str, float, float], list[dict[str, Any]]] = {}
    res: dict[tuple[str, float, float], list[dict[str, Any]]] = {}
    caps: list[dict[str, Any]] = []
    stdcells: list[dict[str, Any]] = []

    for card in cards:
        kind = classify(card)
        if kind == "mos":
            key = (MOS_MODELS[card["model"]], _um(card, "W"), _um(card, "L"))
            mos.setdefault(key, []).append(card)
        elif kind == "resistor":
            key = (RESISTOR_MODELS[card["model"]], _um(card, "W"), _um(card, "L"))
            res.setdefault(key, []).append(card)
        elif kind == "capacitor":
            caps.append(card)
        else:
            stdcells.append(card)

    groups: list[dict[str, Any]] = []

    for (flavor, w_um, l_um), members in sorted(mos.items()):
        # Issue #18: `factor_rows_cols`'s near-square grid is the base shape
        # (kept for the reasons below). Historically a single opaque
        # `mos_array` call reserved *no* channel between its own rows --
        # `gen-compose` saw one solid bbox regardless of `rows`/`cols`, and
        # reading `_mos_array_layout`'s parameter surface directly confirmed
        # no channel knob existed, which is what was filed upstream as
        # klayout-tools#1531. That gap has since been closed upstream: the
        # pinned `klt` reserves navigable interior gap bands via
        # `mos_array`'s `interior_channel_um` (reported back as
        # `navigable_regions`, which `gen-compose` subtracts from the
        # block's obstacle bbox, klayout-tools#1835), and the routed
        # spot-check build now requests exactly that -- see
        # `Builder.gen_group`. The split below is therefore no longer the
        # only interior-space lever, but it is kept: it is already shipped
        # and measured, the parity guard costs no device its matched
        # partner, and it buys `GROUP_SPACING_UM` of *placement* space
        # between independently placed blocks -- a different resource than
        # the channel the generator now reserves inside one call, and one
        # the routed build gets on top of (not instead of) the channel.
        #
        # The lever this flow's own floorplan requests *do* control is how
        # many devices go into one `klt gen` call in the first place --
        # nothing requires an entire matched group to be one call. Splitting
        # the near-square grid into `rows` separate one-row `mos_array`
        # calls of `cols` devices each turns what used to be a zero-width
        # internal row gap into `GROUP_SPACING_UM` of real, router-visible
        # space between independently placed blocks -- the same kind of gap
        # `shelf_pack` already reserves between every other pair of groups.
        #
        # This is only done when `cols` is itself even, so every row keeps
        # its own valid common-centroid pairing (`_centroid_order`'s
        # point-reflection still has a mirror within that row) -- splitting
        # never costs a device its matched partner. On this design that is
        # exactly the two 18-device groups (`factor_rows_cols(18) ==
        # (3, 6)`, an even `cols`); every other matched group either already
        # fits on one row (`rows == 1` -- nothing to split) or has an odd
        # `cols` (the four 6-device groups, `factor_rows_cols(6) ==
        # (2, 3)`), where splitting would silently drop common-centroid
        # matching to plain `array` order on a smaller group than the
        # schematic's own count -- a real analog-matching regression this
        # flow does not make to chase a routing number, the same principle
        # `_mos_array_group`'s own `topology` guard already applies. See
        # `layout/pll/README.md` for the measured effect on this design's
        # routing spot-check.
        #
        # A single-row packing of the *whole* group (`rows=1, cols=count`,
        # one block, not several) was tried earlier and measured
        # neutral-to-worse (62/917 -> 55/945 with centroid ordering kept) --
        # see the git history of this comment and `layout/pll/README.md` for
        # that 2x2. This is a different change: several small one-row blocks
        # with real spacing between them, not one large one-row block.
        count = len(members)
        rows, cols = factor_rows_cols(count)
        group_id = f"{block_name}_{flavor}_w{_slug(w_um)}_l{_slug(l_um)}"
        if rows > 1 and cols % 2 == 0:
            for row in range(rows):
                chunk = members[row * cols : (row + 1) * cols]
                groups.append(
                    _mos_array_group(
                        f"{group_id}_row{row}",
                        flavor,
                        w_um,
                        l_um,
                        1,
                        cols,
                        chunk,
                        row_channel=True,
                    )
                )
        else:
            groups.append(
                _mos_array_group(group_id, flavor, w_um, l_um, rows, cols, members)
            )

    for (flavor, w_um, l_um), members in sorted(res.items()):
        count = len(members)
        group_id = f"{block_name}_res{flavor}_w{_slug(w_um)}_l{_slug(l_um)}"
        groups.append(
            {
                "id": group_id,
                "kind": "res_array",
                "generator": "res_array",
                "params": {
                    "length_um": l_um,
                    "width_um": w_um,
                    "num": count,
                    "dummy": 0,
                    "rows": 1,
                    "flavor": flavor,
                },
                "count": count,
                "members": [
                    {
                        "device": card["name"],
                        "unit": index,
                        # `X<name> plus minus bulk <model>`.
                        "ports": {
                            f"R{index}_A": card["nets"][0],
                            f"R{index}_B": card["nets"][1],
                        },
                    }
                    for index, card in enumerate(members)
                ],
            }
        )

    for card in sorted(caps, key=lambda c: c["name"]):
        w_um, l_um = _um(card, "W"), _um(card, "L")
        groups.append(
            {
                "id": f"{block_name}_{card['name']}",
                "kind": "mim_cap",
                "generator": "draw",
                "params": {"w_um": w_um, "l_um": l_um},
                "count": 1,
                "members": [
                    {
                        "device": card["name"],
                        "unit": 0,
                        # `X<name> top bottom <model>`.
                        "ports": {"TOP": card["nets"][0], "BOT": card["nets"][1]},
                    }
                ],
            }
        )

    for index, card in enumerate(stdcells):
        cell = card["model"]
        groups.append(
            {
                "id": f"{block_name}_{card['name']}",
                "kind": "stdcell",
                "generator": "library",
                "params": {"cell": cell},
                "count": 1,
                "members": [
                    {"device": card["name"], "unit": 0, "nets": card["nets"]}
                ],
            }
        )

    return {
        "name": block_name,
        "cell_name": f"pll_{block_name}",
        "device_count": len(cards),
        "groups": groups,
    }


def build_plan(netlist_text: str, top_subckt: str = "top") -> dict[str, Any]:
    """Derive the whole layout plan from a schematic netlist."""
    cards = read_cards(netlist_text)
    if top_subckt not in cards:
        raise PlanError(f"netlist has no .subckt {top_subckt}")

    # Block order = the order the top-level schematic instantiates them, so
    # the floorplan's left-to-right order follows the signal path the
    # schematic itself declares rather than an alphabetical accident.
    block_order = [card["model"] for card in cards[top_subckt]]
    missing = [name for name in block_order if name not in cards]
    if missing:
        raise PlanError(f"top instantiates undefined subckt(s): {missing}")
    ports = subckt_ports(netlist_text)

    return {
        "top_subckt": top_subckt,
        "top_cell_name": "pll_top",
        # The inter-block wiring and each block's terminal list (issue #18):
        # the top-level composition's `connectivity[]`/`pins[]` are derived
        # from these, never typed in.
        "top_wiring": top_wiring(netlist_text, top_subckt),
        "blocks": [
            {**plan_block(name, cards[name]), "ports": ports[name]}
            for name in block_order
        ],
    }


def lvs_reference_text(
    netlist_text: str, library_definitions: str = ""
) -> str:
    """`netlist_text`, with the top level's `.subckt`/`.ends` uncommented.

    xschem writes the *top-level* subcircuit's own header/footer doubly
    commented (`**.subckt top ...` / `**.ends`, see `read_cards`'s docstring
    for why) while its instance cards are emitted uncommented -- fine for
    this module's own parser, which already strips the `**` prefix, but not
    for `klt lvs`'s reference-netlist reader, which needs a real `.subckt
    <top>` / `.ends` pair to recognise "top" as a comparable circuit at all
    (issue #18). Nothing else about the netlist is touched -- every
    subcircuit below `top` is already written in plain, uncommented SPICE.

    `library_definitions` (issue #18) is appended verbatim after the
    schematic: the standard-cell library's own definitions of every cell
    the schematic instantiates, as `library_definitions_text` emits them.
    The schematic calls those cells but, being a schematic, does not define
    them; without the definitions `klt lvs` substitutes an empty placeholder
    for each call.
    """
    lines = []
    for line in netlist_text.splitlines():
        stripped = line.strip()
        if stripped.startswith("**.subckt") or stripped.startswith("**.ends"):
            line = line.replace("**.", ".", 1)
        lines.append(line)
    text = "\n".join(lines).rstrip("\n") + "\n"
    if library_definitions:
        text += "\n" + library_definitions.rstrip("\n") + "\n"
    return text


def stdcell_models(netlist_text: str, top_subckt: str = "top") -> list[str]:
    """Every standard-cell model the netlist instantiates, sorted and unique.

    The set a flattened `klt lvs` reference needs definitions for -- derived
    from the device cards, so a cell added to the schematic is picked up by
    the next run rather than by a hand-maintained list.
    """
    cards = read_cards(netlist_text)
    models = {
        card["model"]
        for name, block_cards in cards.items()
        if name != top_subckt
        for card in block_cards
        if card["model"].startswith(STDCELL_PREFIX)
    }
    return sorted(models)


_SUBCKT_BLOCK_RE = r"(?ms)^\.subckt[ \t]+{}(?:[ \t].*?)?[ \t]*$.*?^\.ends"


def library_definitions_text(
    library_spice_text: str, cells: list[str]
) -> str:
    """The library's definitions of `cells`, sizes re-expressed in micrometres.

    Copies each cell's own `.subckt ... .ends` block out of the library's
    SPICE and rewrites the one thing the pinned `klt lvs` misreads: the
    SI-scaled `w=`/`l=` tokens on its device cards (`w=420000u` means
    0.42 um under the library's ambient `.option scale=1.0u`, see
    `STDCELL_LIBRARY_SCALE`). Every such token becomes the bare micrometre
    number the sky130 deck resolves (`w=0.42`) -- the spelling the tool's own
    error text names as the alternative, and the one the emitted schematic
    cards already use. Anything else in the block is untouched: a token with
    another or no suffix is left exactly as the library wrote it, and a
    `cells` entry the library does not define is a `PlanError` rather than a
    silently missing definition.
    """
    blocks = []
    for cell in cells:
        match = re.search(
            _SUBCKT_BLOCK_RE.format(re.escape(cell)), library_spice_text
        )
        if match is None:
            raise PlanError(
                f"the standard-cell library's SPICE does not define {cell!r}"
            )
        blocks.append(_rescale_library_block(match.group(0)))
    return "\n\n".join(blocks) + "\n"


_SCALED_GEOMETRY_RE = re.compile(r"\b([wl]=)([-+]?[0-9.]+(?:[eE][-+]?[0-9]+)?)u\b")


def _rescale_library_block(block: str) -> str:
    def replace(match: re.Match[str]) -> str:
        value = Decimal(match.group(2)) * STDCELL_LIBRARY_SCALE
        return f"{match.group(1)}{format(value.normalize(), 'f')}"

    return "\n".join(
        _SCALED_GEOMETRY_RE.sub(replace, line) if line.startswith("X") else line
        for line in block.splitlines()
    )


def supply_nets(netlist_text: str, top_subckt: str = "top") -> list[str]:
    """The top level's own `*.iopin` markers, in declaration order.

    xschem writes the top-level schematic's supply pins as `*.iopin <name>`
    comment markers directly under its (doubly commented) `.subckt` header --
    `VDD`/`GND` on this design. That is an *authored* declaration, so the
    supply-plane lever keys on it rather than on a typed-in net list: a
    renamed or added supply follows the schematic, not this file. Only the
    top's own markers are read -- the scan stops at the first uncommented
    child `.subckt`, so a block that also happens to name a net `VDD` does
    not extend the set (the child scopes' own `*.iopin` markers, if any,
    belong to their cells, not to the composition's rails).
    """
    supplies: list[str] = []
    for line in netlist_text.splitlines():
        stripped = line.strip()
        if stripped.startswith(".subckt"):
            name = stripped.split()[1:2]
            if name and name[0] != top_subckt:
                # The first uncommented child `.subckt` -- everything past
                # the top's own header block belongs to a block's scope.
                break
        if stripped.startswith("*.iopin"):
            tokens = stripped.split()
            if len(tokens) >= 2:
                if tokens[1] not in supplies:
                    supplies.append(tokens[1])
    return supplies


def top_level_pins(netlist_text: str, top_subckt: str = "top") -> list[str]:
    """The top level's own pin markers of every kind, in declaration order.

    `supply_nets`'s scan over `*.iopin`, `*.ipin` and `*.opin` alike -- the
    chip's full terminal list, which is what the top-level composition
    promotes to `pll_top` pins (issue #18).
    """
    pins: list[str] = []
    for line in netlist_text.splitlines():
        stripped = line.strip()
        if stripped.startswith(".subckt"):
            name = stripped.split()[1:2]
            if name and name[0] != top_subckt:
                break
        if re.match(r"\*\.(iopin|ipin|opin)\b", stripped):
            tokens = stripped.split()
            if len(tokens) >= 2 and tokens[1] not in pins:
                pins.append(tokens[1])
    return pins


def subckt_ports(netlist_text: str) -> dict[str, list[str]]:
    """`{subckt: [port, ...]}` from every `.subckt` header, top level included.

    A subcircuit's port is also the name of the net it is inside the
    subcircuit, so this is the one place a block's terminals are declared.
    """
    ports: dict[str, list[str]] = {}
    for raw in netlist_text.splitlines():
        line = raw.strip()
        if line.startswith("**.subckt") or line.startswith(".subckt"):
            tokens = line.replace("**.", ".", 1).split()
            ports[tokens[1]] = tokens[2:]
    return ports


def top_wiring(netlist_text: str, top_subckt: str = "top") -> list[dict[str, str]]:
    """The top level's instance cards as `{block, port, net}` rows.

    Positional, as SPICE is: an instance card's nets zip against the callee's
    own port list, so each row names one block terminal and the top-level net
    it sits on. This is the schematic's inter-block wiring -- the part of its
    topology no per-block `connectivity[]` can carry.
    """
    cards = read_cards(netlist_text)
    ports = subckt_ports(netlist_text)
    rows: list[dict[str, str]] = []
    for card in cards[top_subckt]:
        block = card["model"]
        for port, net in zip(ports[block], card["nets"]):
            rows.append({"block": block, "port": port, "net": net})
    return rows


def with_supply_plane(
    connectivity: list[dict[str, Any]],
    supplies: list[str],
    layer_role: str,
) -> list[dict[str, Any]]:
    """Supplies first and on their own plane; every other net unchanged.

    `gen-compose` routes `connectivity[]` in declaration order, so moving
    the supply entries to the front means the rails claim their plane
    before any signal net competes for it. Each supply entry additionally
    carries `connectivity[].layer_role` (klayout-tools#1655), taking it off
    the primary `routing.layer_role` plane entirely. Non-supply entries
    keep their original (sorted) order and fields, byte for byte.
    """
    supply_entries = [
        {**entry, "layer_role": layer_role}
        for entry in connectivity
        if entry["net"] in supplies
    ]
    supply_entries.sort(key=lambda entry: supplies.index(entry["net"]))
    others = [entry for entry in connectivity if entry["net"] not in supplies]
    return supply_entries + others


def top_fanout_nets(
    connectivity_by_block: dict[str, list[dict[str, Any]]],
    supplies: list[str],
    limit: int,
) -> list[str]:
    """The highest-pin-count non-supply nets, design-wide, deterministically.

    Pin counts are summed across blocks (a net declared in two blocks with
    four pins each has eight), supplies are excluded (they have their own
    lever), and ties break alphabetically so the set is a pure function of
    the plan. Capped at `limit` -- issue #18's warning against exhaustive
    hand assignment of every declared net is why the cap exists; the cut is
    derived, never curated per net.
    """
    pins: dict[str, int] = {}
    for connectivity in connectivity_by_block.values():
        for entry in connectivity:
            if entry["net"] in supplies:
                continue
            pins[entry["net"]] = pins.get(entry["net"], 0) + len(entry["pins"])
    ranked = sorted(pins.items(), key=lambda item: (-item[1], item[0]))
    return [net for net, _ in ranked[:limit]]


def with_fanout_plane(
    connectivity: list[dict[str, Any]],
    fanout_nets: list[str],
    layer_role: str,
) -> list[dict[str, Any]]:
    """Give the selected high-fanout nets a per-net plane, order untouched.

    Same mechanism as `with_supply_plane` (`connectivity[].layer_role`,
    klayout-tools#1655) minus the reordering: these are signal nets, and the
    supply lever owns the "who routes first" question.
    """
    if not fanout_nets:
        return connectivity
    return [
        {**entry, "layer_role": layer_role}
        if entry["net"] in fanout_nets
        else entry
        for entry in connectivity
    ]


def lifted_supply_nets(
    promoted: dict[str, list[dict[str, str]]],
    group_reports: dict[str, dict[str, Any]],
    supplies: list[str],
    base_layer: tuple[int, int] | frozenset[tuple[int, int]] = BASE_PIN_LAYER,
) -> list[str]:
    """Supply nets the top level may lift above the blocks, in `supplies` order.

    `promoted` is `{block name: its promoted pins[]}` and `group_reports`
    maps a group id to its generator's own response (whose `ports[]` carry
    each pin's layer). A supply qualifies when every pin the blocks promote
    for it is a base-layer port (`BASE_PIN_LAYER`), which a via ladder from
    any plane lands on. One that also leaves a block through a plate does
    not: this design's `GND` leaves `loop_filter` through a MiM capacitor's
    bottom plate (`met3`, drawn under `capm`), and a leg landing there from
    above needs the met3-met4 via the plate's own rules forbid -- measured
    as two `capm.*.via3.1` violations on an otherwise clean routed build
    (`layout/pll/README.md`, "The top level above the blocks"). A supply no
    block promotes a pin for is not listed: the top level declares no net
    for it.
    """
    allowed = (
        {base_layer}
        if isinstance(base_layer, tuple) and len(base_layer) == 2 and isinstance(base_layer[0], int)
        else set(base_layer)
    )
    layers: dict[str, set[tuple[int, int]]] = {}
    for pins in promoted.values():
        for pin in pins:
            port = next(
                p for p in group_reports[pin["block"]]["ports"] if p["name"] == pin["port"]
            )
            layers.setdefault(pin["net"], set()).add(
                (port["layer"]["layer"], port["layer"]["datatype"])
            )
    return [
        net
        for net in supplies
        if layers.get(net) and layers[net].issubset(allowed)
    ]


def with_top_supply_plane(
    connectivity: list[dict[str, Any]],
    supplies: list[str],
    lifted: list[str],
    lift_role: str,
    base_role: str,
) -> list[dict[str, Any]]:
    """`with_supply_plane` for the top level: lifted supplies above the blocks.

    Same order as `with_supply_plane` (supplies first, in `supplies` order).
    A supply in `lifted` routes on `lift_role`; every other supply is pinned
    to the base routing plane `base_role` -- named explicitly, so the router
    grants it neither the `cross_block_layer_role` fallback (onto the plane
    the blocks route their own supplies on) nor the automatic plane climb.
    Non-supply entries are untouched.
    """
    return [
        {**entry, "layer_role": base_role}
        if entry["net"] in supplies and entry["net"] not in lifted
        else entry
        for entry in with_supply_plane(connectivity, supplies, lift_role)
    ]


def top_supply_layer_roles(
    connectivity: list[dict[str, Any]], supplies: list[str], default_role: str
) -> dict[str, str]:
    """Read each declared supply's backbone layer from the final top request."""
    return {
        entry["net"]: entry.get("layer_role", default_role)
        for entry in connectivity
        if entry["net"] in supplies
    }


# --- 2. Floorplanning (pure, PDK-free) --------------------------------------


def shelf_pack(
    sizes: list[tuple[str, float, float]], target_width_um: float, spacing_um: float
) -> tuple[dict[str, dict[str, float]], tuple[float, float]]:
    """Place `(id, width, height)` boxes left to right, wrapping past a width.

    Returns `({id: {"x", "y"}}, (width, height))`. Deterministic: identical
    input always yields identical origins, so a re-run of the flow produces a
    byte-comparable floorplan.
    """
    origins: dict[str, dict[str, float]] = {}
    x = y = shelf_height = 0.0
    max_x = 0.0
    for box_id, width, height in sizes:
        if x > 0.0 and x + width > target_width_um:
            y += shelf_height + spacing_um
            x = 0.0
            shelf_height = 0.0
        origins[box_id] = {"x": round(x, 3), "y": round(y, 3)}
        x += width + spacing_um
        max_x = max(max_x, x - spacing_um)
        shelf_height = max(shelf_height, height)
    return origins, (max_x, y + shelf_height)


# --- 3. Build (impure: runs `klt`) ------------------------------------------


class Builder:
    def __init__(
        self,
        klt: str,
        pdk: str,
        out_dir: Path,
        route: bool,
        route_levers: frozenset[str] = frozenset(),
    ) -> None:
        self.klt = klt
        self.pdk = pdk
        self.out_dir = out_dir
        self.route = route
        #: Which issue-#548 routing levers the *routed* build requests. The
        #: shipped (`--no-route`) build is unaffected by these no matter
        #: what they name: the interior-channel lever is gated on
        #: `self.route` inside `gen_group`, and every other lever only
        #: touches request fields the unrouted build never emits
        #: (`connectivity[]`/`routing`).
        self.route_levers = route_levers
        self.block_hv_routing = route and {
            "top-connectivity", "divider-terminals", "top-interblock-routing", "block-hv-routing"
        }.issubset(route_levers)
        self.cells_cache: dict[str, dict[str, Any]] = {}

    def _run(self, args: list[str], *, ok_returncodes: tuple[int, ...] = (0,)) -> str:
        try:
            proc = subprocess.run(
                [self.klt, *args], capture_output=True, text=True, cwd=self.out_dir
            )
        except FileNotFoundError:
            raise PlanError(
                f"`{self.klt}` is not on PATH (pass --klt or set SKY130_PLL_KLT to its path)"
            ) from None
        if proc.returncode not in ok_returncodes:
            raise PlanError(
                f"klt {' '.join(args)} failed ({proc.returncode}):\n"
                f"{proc.stdout}\n{proc.stderr}"
            )
        return proc.stdout

    def _write_json(self, name: str, payload: Any) -> Path:
        path = self.out_dir / name
        path.write_text(json.dumps(payload, indent=2) + "\n")
        return path

    # -- primitives ---------------------------------------------------------

    def gen_group(self, group: dict[str, Any]) -> dict[str, Any]:
        """Draw one `klt gen` group (mos_array / res_array).

        With the interior-channel lever on, a multi-unit `mos_array` group
        additionally reserves `interior_channel_um` (klayout-tools#1531,
        closed) of navigable gap between its own rows/columns, which the
        generator reports back as `navigable_regions` and `gen-compose`
        subtracts from the block's obstacle bbox (klayout-tools#1835) --
        the router may then cross the array through its own interior bands
        instead of treating the whole footprint as opaque. Gated on
        `self.route` so the *shipped* build's `klt gen` calls (and therefore
        its GDS bytes, bboxes and DRC-clean evidence) stay exactly what
        they were before issue #548; a `rows == cols == 1` group has no
        interior gap bands at all, so the param is not added there.

        With the tap-ring lever on, every matched array is additionally
        enclosed in a guard ring (`params.add_guard_ring`,
        klayout-tools#1493): a tap ring whose four tie pads the generator
        reports as `TAP_PORTS`, so the composition can wire it onto the
        devices' body net and the extracted bodies land on a real net
        (issue #18). Same gating as the channel: the routed build only.
        """
        cell = group["id"]
        params = group["params"]
        if (
            self.route
            and "interior-channel" in self.route_levers
            and group["kind"] == "mos_array"
            and (params["rows"] > 1 or params["cols"] > 1)
        ):
            params = {**params, "interior_channel_um": INTERIOR_CHANNEL_UM}
        if (
            self.route
            and "tap-ring" in self.route_levers
            and group["kind"] == "mos_array"
        ):
            params = {**params, "add_guard_ring": True}
        report = json.loads(
            self._run(
                [
                    "gen",
                    group["generator"],
                    "--pdk",
                    self.pdk,
                    "--params",
                    json.dumps(params),
                    "--cell-name",
                    cell,
                    "-o",
                    f"{cell}.gds",
                    "--format",
                    "json",
                ]
            )
        )
        self._write_json(f"gen.{cell}.json", report)
        return report

    def draw_mim_cap(self, group: dict[str, Any]) -> dict[str, Any]:
        """Draw one MiM capacitor as plate geometry (`klt draw`).

        `klt gen` has no MiM-capacitor generator (friction filed upstream --
        see layout/pll/README.md), so the plates are written verbatim: the
        capm top plate at exactly the schematic's W x L (capm is the layer
        the curated extraction deck measures the device's area on), landed on
        a met3 bottom plate oversized by `CAP_BOTTOM_MARGIN_UM` per side.
        """
        cell = group["id"]
        w_um = group["params"]["w_um"]
        l_um = group["params"]["l_um"]
        margin = CAP_BOTTOM_MARGIN_UM
        shapes: list[dict[str, Any]] = [
            {
                "layer": list(CAP_LAYERS["met3"]),
                "rect_um": [0.0, 0.0, w_um + 2 * margin, l_um + 2 * margin],
            },
            {
                "layer": list(CAP_LAYERS["capm"]),
                "rect_um": [margin, margin, margin + w_um, margin + l_um],
            },
        ]
        if self.block_hv_routing:
            cx = round(margin + w_um / 2.0, 3)
            cy_via = round(margin + 0.55, 3)
            shapes.extend(
                [
                    {
                        "layer": [70, 44],
                        "rect_um": [
                            round(cx - 0.10, 3),
                            round(cy_via - 0.10, 3),
                            round(cx + 0.10, 3),
                            round(cy_via + 0.10, 3),
                        ],
                    },
                    {
                        "layer": [71, 20],
                        "rect_um": [
                            round(cx - 0.35, 3),
                            round(cy_via - 0.35, 3),
                            round(cx + 0.35, 3),
                            round(cy_via + 0.35, 3),
                        ],
                    },
                ]
            )
        request = {"shapes": shapes}
        params_path = self._write_json(f"draw.{cell}.params.json", request)
        report = json.loads(
            self._run(
                [
                    "draw",
                    "--params",
                    params_path.name,
                    "--cell-name",
                    cell,
                    "-o",
                    f"{cell}.gds",
                    "--format",
                    "json",
                ]
            )
        )
        report["generator"] = "draw"
        top_port = (
            {
                "name": "TOP",
                "layer": {"layer": 71, "datatype": 20},
                "x_um": round(margin + w_um / 2.0, 3),
                "y_um": round(margin + 0.55, 3),
                "width_um": 0.70,
                "direction_deg": 270,
            }
            if self.block_hv_routing
            else {
                "name": "TOP",
                "layer": {"layer": CAP_LAYERS["capm"][0], "datatype": CAP_LAYERS["capm"][1]},
                "x_um": margin + w_um / 2.0,
                "y_um": margin + l_um / 2.0,
                "width_um": w_um,
                "direction_deg": 90,
            }
        )
        report["ports"] = [
            top_port,
            {
                "name": "BOT",
                "layer": {"layer": CAP_LAYERS["met3"][0], "datatype": CAP_LAYERS["met3"][1]},
                "x_um": margin / 2.0,
                "y_um": margin + l_um / 2.0,
                "width_um": margin,
                "direction_deg": 180,
            },
        ]
        self._write_json(f"draw.{cell}.json", report)
        return report

    def library_cell(self, group: dict[str, Any]) -> dict[str, Any]:
        """Resolve one standard cell from the PDK's library GDS.

        `klt place-and-route` is the verb that would place a gate-level
        netlist, but it shells out to an `openroad` binary that is not part
        of the `klt` install (absent on this host). For a floorplan-level
        placement the cell's own GDS view plus its bounding box is all that
        is needed, and `klt cells` reports exactly that -- so the cell is
        consumed straight from the library stream.
        """
        cell = group["params"]["cell"]
        lib_gds = self.stdcell_library_gds()
        cells = self.cells_cache.get("lib")
        if cells is None:
            report = json.loads(
                self._run(["cells", str(lib_gds), "--format", "json"])
            )
            cells = {entry["name"]: entry for entry in report["cells"]}
            self.cells_cache["lib"] = cells
        if cell not in cells:
            raise PlanError(f"{cell} not found in {lib_gds}")
        bbox = cells[cell]["bbox_um"]
        return {
            "generator": "library",
            "cell_name": cell,
            "gds_path": os.path.relpath(lib_gds, self.out_dir),
            "bbox_um": {
                "x0": bbox["left"],
                "y0": bbox["bottom"],
                "x1": bbox["right"],
                "y1": bbox["top"],
            },
            "ports": [],
        }

    def stdcell_library_gds(self) -> Path:
        return self.stdcell_library_asset("gds", f"{STDCELL_LIB}.gds")

    def stdcell_library_spice(self) -> Path:
        """The library's SPICE view, for the `klt lvs` reference (issue #18)."""
        return self.stdcell_library_asset(*STDCELL_LIBRARY_SPICE)

    def stdcell_library_asset(self, *relative: str) -> Path:
        info = json.loads(
            self._run(["pdk", "find", "--pdk", self.pdk, "--format", "json"])
        )
        libs_ref = Path(info["assets"]["libs_ref"])
        path = libs_ref.joinpath(STDCELL_LIB, *relative)
        if not path.is_file():
            raise PlanError(f"standard-cell library asset not found: {path}")
        return path

    # -- composition --------------------------------------------------------

    def compose(
        self,
        request_name: str,
        blocks: list[dict[str, Any]],
        origins: dict[str, dict[str, float]],
        cell_name: str,
        connectivity: list[dict[str, Any]],
        pins: list[dict[str, Any]] | None = None,
        *,
        minimal_ladder: bool = False,
    ) -> dict[str, Any]:
        request: dict[str, Any] = {
            "schema": "klt.gen_compose.request/1",
            "pdk": {"variant": self.pdk},
            "blocks": blocks,
            "placement": {
                "strategy": "explicit",
                "order": [block["id"] for block in blocks],
                "origins_um": origins,
            },
            "options": {"cell_name": cell_name, "output": f"{cell_name}.gds"},
        }
        # `pins[]` promotes a sub-block port to a port of the composed cell
        # (klayout-tools#1189), which is what lets the level above address
        # this cell's nets by name (issue #18's top-connectivity lever).
        if pins:
            request["pins"] = pins
            if (
                self.route
                and cell_name == "pll_clk_buf"
                and "buffer-ground-south" in self.route_levers
            ):
                # The clock buffer sits above the loop filter. A south-facing
                # ground port lets their inter-block leg reach the existing pad.
                request["pins"] = [
                    {**pin, "request": {"direction_deg": 270}}
                    if pin["net"] == "GND" and "request" not in pin else pin
                    for pin in pins
                ]
        # `connectivity[]` cannot be declared without also asking the router to
        # draw it -- `gen-compose` rejects a request whose `connectivity[]` is
        # non-empty and whose `routing` block is absent. So the unrouted build
        # omits `connectivity[]` from the *request*; the declared topology it
        # would have carried is written to `plan.json` either way (see
        # `block_connectivity`), which is where this flow's own record reads it
        # from. Friction filed upstream -- layout/pll/README.md.
        if connectivity and self.route:
            request["connectivity"] = connectivity
            routing: dict[str, Any] = {
                "layer_role": ROUTING_LAYER_ROLE,
                "width_um": ROUTING_WIDTH_UM,
            }
            if "cross-block-plane" in self.route_levers:
                # A second, higher plane a same-block leg falls back to when
                # it would short across another of its own block's pads on
                # the primary plane (klayout-tools#1168) -- one via2 hop
                # above the met1 primary on sky130.
                routing["cross_block_layer_role"] = CROSS_BLOCK_LAYER_ROLE
            if minimal_ladder:
                routing["minimal_ladder"] = True
            request["routing"] = routing
        path = self._write_json(request_name, request)
        # Exit 3 is `gen-compose`'s documented *partial success*: every block
        # placed, some declared net left unrouted. That is the expected
        # outcome here (see this module's docstring), not a failure.
        report = json.loads(
            self._run(
                ["gen-compose", path.name, "--format", "json"],
                ok_returncodes=(0, 3),
            )
        )
        self._write_json(request_name.replace("request", "response"), report)
        return report


def group_size(report: dict[str, Any]) -> tuple[float, float]:
    bbox = report["bbox_um"]
    return bbox["x1"] - bbox["x0"], bbox["y1"] - bbox["y0"]


def block_port_map(block: dict[str, Any]) -> dict[str, list[dict[str, str]]]:
    """Every net inside one block mapped to the `{block, port}` pins on it.

    Single-terminal nets included: the composition's router has nothing to
    draw for them, but they are still where a block terminal lands
    (`promoted_pins` below), so they belong in the map.
    """
    nets: dict[str, list[dict[str, str]]] = {}
    for group in block["groups"]:
        if group["kind"] == "stdcell":
            # A library cell is placed with no declared ports, so its nets
            # cannot be named as {block, port} pairs. Deriving them from the
            # cell's own pin labels (`blocks[].cell.ports_from_labels`,
            # klayout-tools#2927) is measured on this design and not
            # adopted: a derived port faces east by default and its via-drop
            # landing pad breaks li1/met1 spacing inside the cell
            # (klayout-tools#9525, #9526), and a parent composition naming
            # a promoted one crashes (klayout-tools#9527) -- see
            # `layout/pll/README.md`, "The divider's pins".
            continue
        for member in group["members"]:
            for port, net in member.get("ports", {}).items():
                nets.setdefault(net, []).append({"block": group["id"], "port": port})
    return nets


def block_connectivity(
    block: dict[str, Any], tap_ports: bool = False
) -> list[dict[str, Any]]:
    """Every net inside one block, as a `connectivity[]` entry.

    Declared in full -- including the many-pin supply and internal nets the
    phase-2 point-to-point router cannot draw -- so the composition report's
    `nets[]`/`unrouted_nets[]` split is an honest, machine-generated record of
    exactly how much of the schematic's topology is physically wired.

    `tap_ports` (issue #18's tap-ring lever) adds every matched array's
    guard-ring tie pads to that array's body net, so the ring the routed
    build draws is wired to the bulk the schematic gives those devices. A
    group whose devices disagree on their bulk cannot take one ring -- that
    is a `PlanError`, never a ring tied to whichever net came first.
    """
    nets = block_port_map(block)
    if tap_ports:
        for group in block["groups"]:
            if group["kind"] != "mos_array":
                continue
            bulks = {member["bulk"] for member in group["members"]}
            if len(bulks) != 1:
                raise PlanError(
                    f"{group['id']}: devices disagree on their bulk net {sorted(bulks)} "
                    "-- one guard ring cannot tie them all"
                )
            nets[bulks.pop()].extend(
                {"block": group["id"], "port": port} for port in TAP_PORTS
            )
    return [
        {"net": net, "pins": pins}
        for net, pins in sorted(nets.items())
        if len(pins) >= 2
    ]


def promoted_pins(
    block: dict[str, Any],
    reports: dict[str, dict[str, Any]],
    origins: dict[str, dict[str, float]],
    extent: tuple[float, float, float, float],
    *,
    prefer_routable: bool = False,
) -> list[dict[str, str]]:
    """`pins[]` promoting each of a block's terminals to a composed port.

    One `pins[]` entry per subcircuit port the block has a pin for, naming
    the net by the port (a subcircuit port *is* a net name inside it, and
    `gen-compose` rejects a second name on a net its router already
    labelled). Of a terminal's pins, the one nearest the block edge it faces
    is promoted: the router lets a leg approach a port only from the side it
    faces, so that pin is the block's shortest way out. A terminal with no
    pin in the block (every terminal of a library-cell-only block) promotes
    nothing, and the level above has to record it as unconnected.
    """
    by_net = block_port_map(block)
    pins: list[dict[str, str]] = []
    for port in block["ports"]:
        candidates = by_net.get(port)
        if not candidates:
            continue
        chosen_pool = candidates
        if prefer_routable:
            routable = [
                pin
                for pin in candidates
                if _pin_layer(pin, reports) in ROUTABLE_PIN_LAYERS
            ]
            if routable:
                chosen_pool = routable
        pins.append(
            {
                "net": port,
                **min(
                    chosen_pool,
                    key=lambda pin: _facing_margin(pin, reports, origins, extent),
                ),
            }
        )
    return pins


def _pin_layer(
    pin: dict[str, str], reports: dict[str, dict[str, Any]]
) -> tuple[int, int] | None:
    port = next(p for p in reports[pin["block"]]["ports"] if p["name"] == pin["port"])
    layer = port.get("layer")
    if not layer:
        return None
    return (layer["layer"], layer["datatype"])


def divider_cell_ports(library_spice_text: str, cell: str) -> list[str]:
    match = re.search(rf"(?m)^\.subckt\s+{re.escape(cell)}\s+(.*)$", library_spice_text)
    if match is None:
        raise PlanError(f"the standard-cell library's SPICE does not define {cell!r}")
    return match.group(1).split()


def divider_terminal_blocks_and_pins(
    block: dict[str, Any],
    reports: dict[str, dict[str, Any]],
    library_spice_text: str,
    interblock_ports: set[str],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    sig_nets: dict[str, list[dict[str, str]]] = {}
    blocks_field: list[dict[str, Any]] = []
    rail_port_set = set(DIVIDER_RAIL_PORTS.values())
    for index, group in enumerate(block["groups"]):
        cell = group["params"]["cell"]
        ports = divider_cell_ports(library_spice_text, cell)
        member = group["members"][0]
        names: list[str] = []
        for port, net in zip(ports, member["nets"], strict=True):
            if port in DIVIDER_WELL_PORTS:
                continue
            if port in rail_port_set:
                if index == 0:
                    names.append(port)
                continue
            names.append(port)
            sig_nets.setdefault(net, []).append({"block": group["id"], "port": port})
        report = reports[group["id"]]
        blocks_field.append(
            {
                "id": group["id"],
                "cell": {
                    "cell_name": cell,
                    "gds_path": report["gds_path"],
                    "bbox_um": report["bbox_um"],
                    "ports_from_labels": {
                        "layers": [dict(layer) for layer in DIVIDER_LABEL_LAYERS],
                        "names": names,
                        "direction_deg": 90,
                    },
                },
            }
        )
    first_id = block["groups"][0]["id"]
    pins: list[dict[str, Any]] = []
    for terminal in block["ports"]:
        if terminal in DIVIDER_RAIL_PORTS:
            pins.append(
                {
                    "net": terminal,
                    "block": first_id,
                    "port": DIVIDER_RAIL_PORTS[terminal],
                    "request": {"direction_deg": 90 if terminal == "VDD" else 270},
                }
            )
        elif terminal in sig_nets:
            pin: dict[str, Any] = {"net": terminal, **sig_nets[terminal][0]}
            if terminal in interblock_ports:
                pin["request"] = {"direction_deg": 270}
            pins.append(pin)
    return blocks_field, pins


def expected_label_aliases(
    wiring: list[dict[str, str]],
    promoted: dict[str, list[dict[str, Any]]],
    stdcell_blocks: set[str],
    labelled_top_nets: set[str] | None = None,
    *,
    stdcell_internal_ports: dict[str, set[str]] | None = None,
) -> list[list[str]]:
    groups: dict[str, set[str]] = {}
    stdcell_port_to_top: dict[str, str] = {}
    for row in wiring:
        block = row["block"]
        port = row["port"]
        net = row["net"]
        block_pins = promoted.get(block) or []
        match = next((pin for pin in block_pins if pin["net"] == port), None)
        if match is None:
            continue
        is_stdcell = block in stdcell_blocks
        net_labelled = labelled_top_nets is None or net in labelled_top_nets
        if not net_labelled and not is_stdcell:
            continue
        labels = groups.setdefault(net, set())
        if net_labelled:
            labels.add(net)
        labels.add(port)
        if is_stdcell:
            labels.add(match["port"])
            stdcell_port_to_top[port] = net
    if stdcell_internal_ports:
        for internal_net, ports in stdcell_internal_ports.items():
            key = stdcell_port_to_top.get(internal_net, f"__internal__{internal_net}")
            labels = groups.setdefault(key, set())
            labels.add(internal_net)
            labels.update(ports)
    return sorted(
        sorted(labels) for labels in groups.values() if len(labels) >= 2
    )


_INTERBLOCK_PIN_DIRECTIONS: dict[tuple[str, str], int] = {
    ("pfd_cp", "GND"): 270,
    ("loop_filter", "CP"): 270,
    ("loop_filter", "VCTRL"): 270,
    ("clk_buf", "GND"): 270,
    ("clk_buf", "CLKIN"): 0,
}


def with_interblock_pin_directions(
    block_name: str, pins: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for pin in pins:
        direction = _INTERBLOCK_PIN_DIRECTIONS.get((block_name, pin["net"]))
        if direction is not None and "request" not in pin:
            out.append({**pin, "request": {"direction_deg": direction}})
        else:
            out.append(pin)
    return out


def with_resistor_clearance_detour(
    block: dict[str, Any],
    connectivity: list[dict[str, Any]],
    reports: dict[str, dict[str, Any]],
    origins: dict[str, dict[str, float]],
) -> list[dict[str, Any]]:
    res_ids = {g["id"] for g in block["groups"] if g["kind"] == "res_array"}
    if len(res_ids) < 2:
        return connectivity
    res_y1 = max(
        origins[gid]["y"] + reports[gid]["bbox_um"]["y1"] for gid in res_ids
    )
    y_clear = round(res_y1 + 1.2, 3)
    out: list[dict[str, Any]] = []
    for entry in connectivity:
        res_pins = [p for p in entry["pins"] if p["block"] in res_ids]
        if len(res_pins) == 2 and res_pins[0]["block"] != res_pins[1]["block"]:
            coords = []
            for pin in res_pins:
                origin = origins[pin["block"]]
                port = next(
                    p for p in reports[pin["block"]]["ports"] if p["name"] == pin["port"]
                )
                coords.append((round(origin["x"] + port["x_um"], 3), round(origin["y"] + port["y_um"], 3)))
            if abs(coords[0][1] - coords[1][1]) < 1e-6:
                lo_x, hi_x = sorted((coords[0][0], coords[1][0]))
                has_between = any(
                    lo_x < origins[gid]["x"] + pt["x_um"] < hi_x
                    and abs((origins[gid]["y"] + pt["y_um"]) - coords[0][1]) < 1e-6
                    for gid in res_ids
                    for pt in reports[gid]["ports"]
                )
                if has_between:
                    out.append(
                        {
                            **entry,
                            "legs": [
                                {
                                    "from_pin": res_pins[0],
                                    "to_pin": res_pins[1],
                                    "waypoints_um": [
                                        [coords[0][0], y_clear],
                                        [coords[1][0], y_clear],
                                    ],
                                }
                            ],
                        }
                    )
                    continue
        out.append(entry)
    return out


def plan_top_interblock_routes(
    connectivity: list[dict[str, Any]],
    block_reports: list[dict[str, Any]],
    origins: dict[str, dict[str, float]],
) -> list[dict[str, Any]]:
    world_bb: dict[str, dict[str, float]] = {}
    world_port: dict[tuple[str, str], tuple[float, float]] = {}
    for report in block_reports:
        cid = report["cell_name"]
        ox, oy = origins[cid]["x"], origins[cid]["y"]
        bb = report["bbox_um"]
        world_bb[cid] = {
            "x0": ox + bb["x0"],
            "y0": oy + bb["y0"],
            "x1": ox + bb["x1"],
            "y1": oy + bb["y1"],
        }
        for port in report.get("ports") or []:
            world_port[(cid, port["name"])] = (
                round(ox + port["x_um"], 3),
                round(oy + port["y_um"], 3),
            )

    min_y0 = min(bb["y0"] for bb in world_bb.values())
    min_x0 = min(bb["x0"] for bb in world_bb.values())
    max_x1 = max(bb["x1"] for bb in world_bb.values())
    y_cp = float(math.floor(min_y0) - 2)
    y_vctrl = y_cp - 2.0
    y_gnd = y_vctrl - 2.0
    x_west = float(math.floor(min_x0) - 4)
    x_east = float(math.ceil(max_x1) + 5)

    pfd = world_bb.get("pll_pfd_cp")
    lf = world_bb.get("pll_loop_filter")
    vco = world_bb.get("pll_vco_ring5")
    div = world_bb.get("pll_divider_intN")
    buf = world_bb.get("pll_clk_buf")

    x_ch01 = round((pfd["x1"] + lf["x0"]) / 2.0, 2) if pfd and lf else None
    x_ch12 = round((lf["x1"] + vco["x0"]) / 2.0, 2) if lf and vco else None
    x_ch34 = round((div["x1"] + buf["x0"]) / 2.0, 2) if div and buf else None
    y_above_vco = float(math.ceil(vco["y1"]) + 5) if vco else None
    y_above_div = float(math.ceil(div["y1"]) + 4) if div else None
    row1_y0 = min(bb["y0"] for bb in (div, buf) if bb) if (div or buf) else None
    y_r1_gnd = float(math.floor(row1_y0) - 4) if row1_y0 is not None else None
    y_r1_clk = (y_r1_gnd - 4.0) if y_r1_gnd is not None else None
    y_r1_fb = (y_r1_clk - 6.0) if y_r1_clk is not None else None
    x_east_buf = float(math.ceil(buf["x1"]) + 6) if buf else None

    out: list[dict[str, Any]] = []
    for entry in connectivity:
        net = entry["net"]
        pin_set = {(p["block"], p["port"]) for p in entry["pins"]}
        updated = dict(entry)
        if net == "VDD":
            if (
                ("pll_clk_buf", "VDD") in pin_set
                and ("pll_divider_intN", "VDD") in pin_set
                and x_ch34 is not None
                and y_above_div is not None
            ):
                _, by = world_port[("pll_clk_buf", "VDD")]
                dx, _ = world_port[("pll_divider_intN", "VDD")]
                updated["legs"] = [
                    {
                        "from_pin": {"block": "pll_clk_buf", "port": "VDD"},
                        "to_pin": {"block": "pll_divider_intN", "port": "VDD"},
                        "waypoints_um": [
                            [x_ch34, by],
                            [x_ch34, y_above_div],
                            [dx, y_above_div],
                        ],
                    }
                ]
        elif net == "GND":
            legs: list[dict[str, Any]] = []
            if (
                ("pll_pfd_cp", "GND") in pin_set
                and ("pll_loop_filter", "GND") in pin_set
                and x_ch01 is not None
            ):
                px, _ = world_port[("pll_pfd_cp", "GND")]
                _, ly = world_port[("pll_loop_filter", "GND")]
                legs.append(
                    {
                        "from_pin": {"block": "pll_pfd_cp", "port": "GND"},
                        "to_pin": {"block": "pll_loop_filter", "port": "GND"},
                        "waypoints_um": [[px, y_gnd], [x_ch01, y_gnd], [x_ch01, ly]],
                    }
                )
            if (
                ("pll_pfd_cp", "GND") in pin_set
                and ("pll_divider_intN", "GND") in pin_set
                and y_r1_gnd is not None
            ):
                px, _ = world_port[("pll_pfd_cp", "GND")]
                dx, _ = world_port[("pll_divider_intN", "GND")]
                legs.append(
                    {
                        "from_pin": {"block": "pll_pfd_cp", "port": "GND"},
                        "to_pin": {"block": "pll_divider_intN", "port": "GND"},
                        "waypoints_um": [
                            [px, y_gnd],
                            [x_west, y_gnd],
                            [x_west, y_r1_gnd],
                            [dx, y_r1_gnd],
                        ],
                    }
                )
            if legs:
                updated["legs"] = legs
        elif net == "CP":
            if (
                ("pll_pfd_cp", "CP") in pin_set
                and ("pll_loop_filter", "CP") in pin_set
                and x_ch01 is not None
            ):
                _, py = world_port[("pll_pfd_cp", "CP")]
                lx, _ = world_port[("pll_loop_filter", "CP")]
                x_cp = round(x_ch01 - 3.0, 2)
                updated["layer_role"] = TOP_SUPPLY_LAYER_ROLE
                updated["waypoints_um"] = [[x_cp, py], [x_cp, y_cp], [lx, y_cp]]
        elif net == "VCTRL":
            if (
                ("pll_loop_filter", "VCTRL") in pin_set
                and ("pll_vco_ring5", "VCTRL") in pin_set
                and x_ch12 is not None
                and y_above_vco is not None
            ):
                lx, _ = world_port[("pll_loop_filter", "VCTRL")]
                vx, _ = world_port[("pll_vco_ring5", "VCTRL")]
                updated["layer_role"] = TOP_HIGH_LAYER_ROLE
                updated["width_um"] = TOP_HIGH_WIDTH_UM
                updated["waypoints_um"] = [
                    [lx, y_vctrl],
                    [x_ch12, y_vctrl],
                    [x_ch12, y_above_vco],
                    [vx, y_above_vco],
                ]
        elif net == "VCOCLK":
            if ("pll_vco_ring5", "CLK") in pin_set and ("pll_clk_buf", "CLKIN") in pin_set:
                _, vy = world_port[("pll_vco_ring5", "CLK")]
                _, by = world_port[("pll_clk_buf", "CLKIN")]
                updated["layer_role"] = ROUTING_LAYER_ROLE
                if (
                    ("pll_divider_intN", "CLK") in pin_set
                    and x_east_buf is not None
                    and y_r1_clk is not None
                ):
                    dx, _ = world_port[("pll_divider_intN", "CLK")]
                    updated["legs"] = [
                        {
                            "from_pin": {"block": "pll_vco_ring5", "port": "CLK"},
                            "to_pin": {"block": "pll_clk_buf", "port": "CLKIN"},
                            "layer_role": ROUTING_LAYER_ROLE,
                            "waypoints_um": [[x_east, vy], [x_east, by]],
                        },
                        {
                            "from_pin": {"block": "pll_clk_buf", "port": "CLKIN"},
                            "to_pin": {"block": "pll_divider_intN", "port": "CLK"},
                            "layer_role": CROSS_BLOCK_LAYER_ROLE,
                            "waypoints_um": [
                                [x_east_buf, by],
                                [x_east_buf, y_r1_clk],
                                [dx, y_r1_clk],
                            ],
                        },
                    ]
                else:
                    updated["waypoints_um"] = [[x_east, vy], [x_east, by]]
        elif (
            net == "FBCLK"
            and ("pll_pfd_cp", "DIV") in pin_set
            and ("pll_divider_intN", "FBCLK") in pin_set
            and y_r1_fb is not None
        ):
            px, _ = world_port[("pll_pfd_cp", "DIV")]
            dx, _ = world_port[("pll_divider_intN", "FBCLK")]
            updated["layer_role"] = TOP_SUPPLY_LAYER_ROLE
            updated["waypoints_um"] = [[px, y_r1_fb], [dx, y_r1_fb]]
        out.append(updated)
    return out


def _facing_margin(
    pin: dict[str, str],
    reports: dict[str, dict[str, Any]],
    origins: dict[str, dict[str, float]],
    extent: tuple[float, float, float, float],
) -> float:
    """How far a placed pin sits from the block edge its port faces (um)."""
    origin = origins[pin["block"]]
    port = next(p for p in reports[pin["block"]]["ports"] if p["name"] == pin["port"])
    x = origin["x"] + port["x_um"]
    y = origin["y"] + port["y_um"]
    x0, y0, x1, y1 = extent
    return {
        0: x1 - x,
        180: x - x0,
        90: y1 - y,
        270: y - y0,
    }[port["direction_deg"]]


def top_connectivity(
    wiring: list[dict[str, str]],
    promoted: dict[str, list[dict[str, str]]],
    cell_names: dict[str, str],
) -> list[dict[str, Any]]:
    """`connectivity[]` for the top level: every top net two or more blocks expose.

    `promoted` is `{block name: its promoted pins[]}` and `cell_names` maps a
    block name to the composed cell the top level places. A net reaching
    only one promoted terminal is not a route to draw and is left out; which
    terminals those are is `build()`'s to report, from the same rows.
    """
    nets: dict[str, list[dict[str, str]]] = {}
    for row in wiring:
        pins = promoted.get(row["block"]) or []
        if any(pin["net"] == row["port"] for pin in pins):
            nets.setdefault(row["net"], []).append(
                {"block": cell_names[row["block"]], "port": row["port"]}
            )
    return [
        {"net": net, "pins": pins}
        for net, pins in nets.items()
        if len(pins) >= 2
    ]


def top_chip_pins(
    chip_pins: list[str],
    wiring: list[dict[str, str]],
    promoted: dict[str, list[dict[str, str]]],
    cell_names: dict[str, str],
    *,
    allow_renamed: bool = False,
) -> list[dict[str, str]]:
    """`pins[]` promoting the chip's own terminals to `pll_top` pins.

    By default a chip terminal is promoted through the first block that
    exposes it under the same name. When `allow_renamed=True`, a terminal
    whose block port carries a different name (such as chip `CLK` wired to
    `clk_buf.CLKOUT`) is also promoted, and its alias pair is declared in
    `expected_label_aliases`.
    """
    pins: list[dict[str, str]] = []
    for net in chip_pins:
        for row in wiring:
            if row["net"] != net:
                continue
            if not allow_renamed and row["port"] != net:
                continue
            if not any(pin["net"] == row["port"] for pin in promoted.get(row["block"]) or []):
                continue
            pins.append({"net": net, "block": cell_names[row["block"]], "port": row["port"]})
            break
    return pins


def placed_extent(
    reports: dict[str, dict[str, Any]], origins: dict[str, dict[str, float]]
) -> tuple[float, float, float, float]:
    """`(x0, y0, x1, y1)` of a block's placed groups, before any routing."""
    x0 = y0 = math.inf
    x1 = y1 = -math.inf
    for group_id, report in reports.items():
        bbox = report["bbox_um"]
        origin = origins[group_id]
        x0 = min(x0, origin["x"] + bbox["x0"])
        y0 = min(y0, origin["y"] + bbox["y0"])
        x1 = max(x1, origin["x"] + bbox["x1"])
        y1 = max(y1, origin["y"] + bbox["y1"])
    return (x0, y0, x1, y1)


def build(
    plan: dict[str, Any],
    builder: Builder,
    supplies: list[str] | None = None,
    chip_pins: list[str] | None = None,
) -> dict[str, Any]:
    """Draw and compose the whole plan; return a build summary.

    `supplies` is the schematic's own `*.iopin` declaration (see
    `supply_nets`) and `chip_pins` its full terminal list (see
    `top_level_pins`), both passed in by `main` rather than stored on the
    plan so `plan.json` -- committed evidence -- carries only what the
    schematic itself declares, never a lever's selection.
    """
    summary: dict[str, Any] = {"blocks": [], "top": None}
    block_reports: list[dict[str, Any]] = []
    promoted: dict[str, list[dict[str, str]]] = {}
    cell_names = {block["name"]: block["cell_name"] for block in plan["blocks"]}

    # Issue #548's per-net levers, derived once for the whole design (the
    # fanout ranking sums pins across blocks, so it cannot be per-block).
    supplies = supplies or []
    taps = builder.route and "tap-ring" in builder.route_levers
    nesting = builder.route and "top-connectivity" in builder.route_levers
    div_terminals = nesting and "divider-terminals" in builder.route_levers
    interblock = nesting and "top-interblock-routing" in builder.route_levers
    block_hv = builder.block_hv_routing
    top_supply_plane = nesting and {"supply-plane", "top-supply-plane"}.issubset(
        builder.route_levers
    )
    connectivity_by_block = {
        block["name"]: block_connectivity(block, tap_ports=taps)
        for block in plan["blocks"]
    }
    fanout_nets: list[str] = []
    if builder.route and "fanout-plane" in builder.route_levers:
        fanout_nets = top_fanout_nets(
            connectivity_by_block, supplies, FANOUT_NET_LIMIT
        )
    if builder.route and builder.route_levers:
        summary["routing_levers"] = {
            "levers": sorted(builder.route_levers),
            "cross_block_layer_role": (
                CROSS_BLOCK_LAYER_ROLE
                if "cross-block-plane" in builder.route_levers
                else None
            ),
            "interior_channel_um": (
                INTERIOR_CHANNEL_UM
                if "interior-channel" in builder.route_levers
                else None
            ),
            "supply_layer_role": (
                SUPPLY_LAYER_ROLE if "supply-plane" in builder.route_levers else None
            ),
            "supply_nets": supplies if "supply-plane" in builder.route_levers else [],
            "fanout_layer_role": (
                FANOUT_LAYER_ROLE if "fanout-plane" in builder.route_levers else None
            ),
            "fanout_nets": fanout_nets,
            "tap_ports": list(TAP_PORTS) if taps else [],
            "top_connectivity": nesting,
            "top_supply_layer_role": (
                TOP_SUPPLY_LAYER_ROLE if top_supply_plane and not block_hv else None
            ),
            "divider_terminals": div_terminals,
            "top_interblock_routing": interblock,
            "block_hv_routing": block_hv,
        }

    top_net_block_count: dict[str, set[str]] = {}
    for row in plan.get("top_wiring") or []:
        top_net_block_count.setdefault(row["net"], set()).add(row["block"])
    interblock_ports_by_block: dict[str, set[str]] = {}
    for row in plan.get("top_wiring") or []:
        if len(top_net_block_count.get(row["net"], ())) >= 2:
            interblock_ports_by_block.setdefault(row["block"], set()).add(row["port"])

    stdcell_blocks: set[str] = set()
    stdcell_internal_ports: dict[str, set[str]] = {}
    library_spice_text: str | None = None
    group_reports: dict[str, dict[str, Any]] = {}
    bridge_sides = {"pfd_cp": "W", "vco_ring5": "E", "clk_buf": "E"}
    for block in plan["blocks"]:
        reports: dict[str, dict[str, Any]] = {}
        for group in block["groups"]:
            if group["kind"] in ("mos_array", "res_array"):
                reports[group["id"]] = builder.gen_group(group)
            elif group["kind"] == "mim_cap":
                reports[group["id"]] = builder.draw_mim_cap(group)
            elif group["kind"] == "stdcell":
                reports[group["id"]] = builder.library_cell(group)
            else:  # pragma: no cover - guarded by plan_block
                raise PlanError(f"unknown group kind {group['kind']!r}")
        group_reports.update(reports)

        stdcell_only = all(g["kind"] == "stdcell" for g in block["groups"])
        if stdcell_only:
            stdcell_blocks.add(block["name"])
            origins: dict[str, dict[str, float]] = {}
            x = 0.0
            for group in block["groups"]:
                report = reports[group["id"]]
                width = (
                    report["bbox_um"]["x1"]
                    - report["bbox_um"]["x0"]
                    - 2 * STDCELL_BBOX_OVERHANG_UM
                )
                origins[group["id"]] = {"x": round(x, 3), "y": 0.0}
                x += width
            size = (x, STDCELL_ROW_UM)
        else:
            sizes = [
                (group["id"], *group_size(reports[group["id"]]))
                for group in block["groups"]
            ]
            origins, size = shelf_pack(
                sizes, BLOCK_TARGET_WIDTH_UM, GROUP_SPACING_UM
            )

        connectivity = connectivity_by_block[block["name"]]
        tap_cell_used: str | None = None
        if stdcell_only and block_hv:
            if library_spice_text is None:
                library_spice_text = builder.stdcell_library_spice().read_text()
            inst_cands, cell_rails, tap_info = hv_routing.inspect_divider_stdcells_via_klt(
                builder.klt,
                builder.pdk,
                builder.stdcell_library_gds(),
                builder.stdcell_library_spice(),
                block,
                origins,
            )
            blocks_field, origins_div, connectivity, pins = hv_routing.plan_divider_hv_routes(
                block,
                reports,
                origins,
                size[0],
                library_spice_text,
                inst_cands,
                cell_rails,
                tap_info,
            )
            report = builder.compose(
                f"compose.{block['name']}.request.json",
                blocks_field,
                origins_div,
                block["cell_name"],
                connectivity,
                pins=pins,
                minimal_ladder=True,
            )
            group_reports[hv_routing.DIVIDER_TAP_ID] = {"ports": tap_info["ports"]}
            resp_by_name = {p["name"]: p for p in report.get("ports") or []}
            for pin in pins:
                rp = resp_by_name.get(pin["net"])
                if rp and rp.get("layer"):
                    existing = group_reports.get(pin["block"]) or {}
                    group_reports[pin["block"]] = {
                        **existing,
                        "ports": [
                            *existing.get("ports", []),
                            {"name": pin["port"], "layer": rp["layer"]},
                        ],
                    }
            for net_i, ports_i in hv_routing.divider_internal_port_map(
                block, library_spice_text
            ).items():
                stdcell_internal_ports.setdefault(net_i, set()).update(ports_i)
            tap_cell_used = tap_info["cell_name"]
            promoted[block["name"]] = pins
        elif stdcell_only and div_terminals:
            if library_spice_text is None:
                library_spice_text = builder.stdcell_library_spice().read_text()
            blocks_field, pins = divider_terminal_blocks_and_pins(
                block,
                reports,
                library_spice_text,
                interblock_ports_by_block.get(block["name"], set()),
            )
            report = builder.compose(
                f"compose.{block['name']}.request.json",
                blocks_field,
                origins,
                block["cell_name"],
                connectivity,
                pins=pins,
            )
            resp_by_name = {p["name"]: p for p in report.get("ports") or []}
            needs_stub = False
            adjusted_pins: list[dict[str, Any]] = []
            for pin in pins:
                rp = resp_by_name.get(pin["net"])
                layer = rp.get("layer") if rp else None
                if (
                    rp
                    and layer
                    and (layer["layer"], layer["datatype"]) == BASE_PIN_LAYER
                    and rp.get("direction_deg") == 270
                    and rp["y_um"] < DIVIDER_SOUTH_MIN_Y_UM
                ):
                    req = {**(pin.get("request") or {}), "y_um": DIVIDER_SOUTH_STUB_Y_UM}
                    adjusted_pins.append({**pin, "request": req})
                    needs_stub = True
                else:
                    adjusted_pins.append(pin)
            if needs_stub:
                pins = adjusted_pins
                report = builder.compose(
                    f"compose.{block['name']}.request.json",
                    blocks_field,
                    origins,
                    block["cell_name"],
                    connectivity,
                    pins=pins,
                )
                resp_by_name = {p["name"]: p for p in report.get("ports") or []}
            for pin in pins:
                rp = resp_by_name.get(pin["net"])
                if rp and rp.get("layer"):
                    group_reports[pin["block"]] = {
                        **group_reports[pin["block"]],
                        "ports": [
                            *group_reports[pin["block"]].get("ports", []),
                            {"name": pin["port"], "layer": rp["layer"]},
                        ],
                    }
            promoted[block["name"]] = pins
        elif block_hv:
            blocks_field = [
                {"id": group["id"], "generator_report": reports[group["id"]]}
                for group in block["groups"]
            ]
            extent = placed_extent(reports, origins)
            if any(g["kind"] == "mim_cap" for g in block["groups"]):
                connectivity, pins = hv_routing.plan_loop_filter_routes(
                    block, reports, origins, extent
                )
            else:
                connectivity, escapes = hv_routing.plan_analog_hv_routes(
                    block,
                    reports,
                    origins,
                    extent,
                    bridge_side=bridge_sides.get(block["name"], "E"),
                )
                pins = hv_routing.choose_clear_promoted_pins(
                    block, reports, origins, extent, escapes
                )
            promoted[block["name"]] = pins
            report = builder.compose(
                f"compose.{block['name']}.request.json",
                blocks_field,
                origins,
                block["cell_name"],
                connectivity,
                pins=pins,
                minimal_ladder=True,
            )
        else:
            blocks_field = [
                {"id": group["id"], "generator_report": reports[group["id"]]}
                for group in block["groups"]
            ]
            if builder.route and "supply-plane" in builder.route_levers:
                has_mim = any(g["kind"] == "mim_cap" for g in block["groups"])
                has_fanout = any(entry["net"] in fanout_nets for entry in connectivity)
                supply_role = (
                    FANOUT_LAYER_ROLE
                    if interblock and fanout_nets and not has_mim and not has_fanout
                    else SUPPLY_LAYER_ROLE
                )
                connectivity = with_supply_plane(connectivity, supplies, supply_role)
            if fanout_nets:
                connectivity = with_fanout_plane(
                    connectivity, fanout_nets, FANOUT_LAYER_ROLE
                )
            if interblock:
                connectivity = with_resistor_clearance_detour(
                    block, connectivity, reports, origins
                )
            pins = (
                promoted_pins(
                    block,
                    reports,
                    origins,
                    placed_extent(reports, origins),
                    prefer_routable=interblock,
                )
                if nesting
                else []
            )
            if interblock:
                pins = with_interblock_pin_directions(block["name"], pins)
            promoted[block["name"]] = pins
            report = builder.compose(
                f"compose.{block['name']}.request.json",
                blocks_field,
                origins,
                block["cell_name"],
                connectivity,
                pins=pins,
            )
        block_entry: dict[str, Any] = {
            "name": block["name"],
            "cell_name": block["cell_name"],
            "group_count": len(block["groups"]),
            "device_count": block["device_count"],
            "declared_nets": len(connectivity),
            "routed_nets": sum(1 for n in report.get("nets", []) if n.get("routed")),
            "unrouted_nets": (
                len(report.get("unrouted_nets", []))
                if builder.route
                else len(connectivity)
            ),
            "routing_notes": report.get("drc_hints", {}).get("notes", []),
            "bbox_um": report["bbox_um"],
            "size_um": [round(size[0], 3), round(size[1], 3)],
            "promoted_ports": [pin["net"] for pin in pins],
            "unpromoted_ports": [
                port for port in block["ports"] if port not in {pin["net"] for pin in pins}
            ],
        }
        if tap_cell_used is not None:
            block_entry["tap_cell"] = tap_cell_used
        summary["blocks"].append(block_entry)
        block_reports.append(report)

    sizes = [
        (
            report["cell_name"],
            report["bbox_um"]["x1"] - report["bbox_um"]["x0"],
            report["bbox_um"]["y1"] - report["bbox_um"]["y0"],
        )
        for report in block_reports
    ]
    origins, size = shelf_pack(sizes, sum(s[1] for s in sizes) + 1.0, BLOCK_SPACING_UM)
    connectivity = []
    pins = []
    if nesting:
        top_blocks = [
            {"id": report["cell_name"], "generator_report": report}
            for report in block_reports
        ]
        connectivity = top_connectivity(plan["top_wiring"], promoted, cell_names)
        if top_supply_plane:
            lift_layers = ROUTABLE_PIN_LAYERS if div_terminals else BASE_PIN_LAYER
            lifted = lifted_supply_nets(promoted, group_reports, supplies, lift_layers)
            connectivity = with_top_supply_plane(
                connectivity, supplies, lifted, TOP_SUPPLY_LAYER_ROLE, ROUTING_LAYER_ROLE
            )
        elif "supply-plane" in builder.route_levers:
            connectivity = with_supply_plane(connectivity, supplies, SUPPLY_LAYER_ROLE)
        if block_hv:
            drawn_bboxes = hv_routing.inspect_drawn_bboxes_via_klt(
                builder.klt, builder.out_dir, block_reports, origins
            )
            connectivity = hv_routing.plan_top_full_hv_routes(
                connectivity, block_reports, origins, drawn_bboxes
            )
        elif interblock:
            connectivity = plan_top_interblock_routes(
                connectivity, block_reports, origins
            )
        pins = top_chip_pins(
            chip_pins or [],
            plan["top_wiring"],
            promoted,
            cell_names,
            allow_renamed=block_hv,
        )
    else:
        top_blocks = [
            {
                "id": report["cell_name"],
                "generator_report": {
                    "generator": "gen-compose",
                    "cell_name": report["cell_name"],
                    "gds_path": report["gds_path"],
                    "bbox_um": report["bbox_um"],
                    "ports": [],
                },
            }
            for report in block_reports
        ]
    top = builder.compose(
        "compose.top.request.json",
        top_blocks,
        origins,
        plan["top_cell_name"],
        connectivity,
        pins=pins,
        minimal_ladder=div_terminals or block_hv,
    )
    if nesting:
        labelled_top_nets = {entry["net"] for entry in connectivity} | {
            pin["net"] for pin in pins
        }
        aliases = expected_label_aliases(
            plan["top_wiring"],
            promoted,
            stdcell_blocks,
            labelled_top_nets,
            stdcell_internal_ports=stdcell_internal_ports or None,
        )
        if aliases:
            summary["expected_label_aliases"] = aliases
        levers = summary["routing_levers"]
        supply_roles = top_supply_layer_roles(connectivity, supplies, ROUTING_LAYER_ROLE)
        levers["top_supply_layer_roles"] = supply_roles
        if levers["top_supply_layer_role"]:
            levers["top_supply_lifted_nets"] = [
                net for net, role in supply_roles.items() if role == TOP_SUPPLY_LAYER_ROLE
            ]
            levers["top_supply_base_nets"] = [
                net for net, role in supply_roles.items() if role == ROUTING_LAYER_ROLE
            ]
    summary["top"] = {
        "cell_name": top["cell_name"],
        "gds_path": top["gds_path"],
        "bbox_um": top["bbox_um"],
        "size_um": [round(size[0], 3), round(size[1], 3)],
        "declared_nets": len(connectivity),
        "routed_nets": sum(1 for n in top.get("nets", []) if n.get("routed")),
        "promoted_pins": [pin["net"] for pin in pins],
        "unpromoted_chip_pins": [
            net for net in (chip_pins or []) if net not in {pin["net"] for pin in pins}
        ],
    }
    return summary


def plan_totals(plan: dict[str, Any]) -> dict[str, int]:
    """Device totals per primitive kind, for the record's cross-check table."""
    totals: dict[str, int] = {}
    for block in plan["blocks"]:
        for group in block["groups"]:
            totals[group["kind"]] = totals.get(group["kind"], 0) + group["count"]
    return totals


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--netlist", required=True, type=Path)
    ap.add_argument("--out-dir", required=True, type=Path)
    ap.add_argument("--klt", help="klt binary (default: $SKY130_PLL_KLT, then PATH)")
    ap.add_argument("--pdk", default="sky130A")
    ap.add_argument(
        "--plan-only",
        action="store_true",
        help="write plan.json and stop (no PDK or klt needed)",
    )
    ap.add_argument(
        "--no-route",
        action="store_true",
        help="record the declared connectivity but do not run gen-compose's router",
    )
    ap.add_argument(
        "--route-levers",
        default="all",
        metavar="LEVERS",
        help=(
            "which routing levers the routed build requests from klt, as a "
            "comma-separated subset of cross-block-plane, interior-channel, "
            "supply-plane, fanout-plane (issue #548), tap-ring, "
            "top-connectivity, top-supply-plane, buffer-ground-south, "
            "divider-terminals, top-interblock-routing, block-hv-routing (issue #18), or 'all' "
            "(default) or 'none'. The "
            "unrouted (--no-route) build is unaffected by this flag "
            "whichever way it is spelled"
        ),
    )
    ap.add_argument(
        "--print-blocks",
        action="store_true",
        help=(
            "print '<block> <cell_name> <stdcell|-->' per block on stdout "
            "(for the shell driver's per-block klt calls)"
        ),
    )
    ap.add_argument(
        "--print-stdcells",
        action="store_true",
        help=(
            "print every standard-cell model the schematic instantiates, one "
            "per line (for the shell driver's per-cell `klt lvs` check)"
        ),
    )
    ap.add_argument(
        "--print-stdcell-library",
        action="store_true",
        help="print the path of the standard-cell library's GDS and stop",
    )
    ap.add_argument(
        "--emit-lvs-reference",
        action="store_true",
        help=(
            "also write reference.spice (the schematic netlist with its top "
            "level's .subckt/.ends uncommented and the standard-cell "
            "library's definitions appended -- see lvs_reference_text) plus "
            "reference.device_map.json (the library's device wrappers, for "
            "the `klt lvs` request) for use as a `klt lvs` reference"
        ),
    )
    args = ap.parse_args(argv)

    netlist_text = args.netlist.read_text()
    plan = build_plan(netlist_text)
    stdcells = stdcell_models(netlist_text, plan["top_subckt"])
    args.out_dir.mkdir(parents=True, exist_ok=True)
    (args.out_dir / "plan.json").write_text(json.dumps(plan, indent=2) + "\n")
    if args.emit_lvs_reference:
        definitions = ""
        if stdcells:
            library = Builder(
                klt_submit.klt_command(args.klt), args.pdk, args.out_dir, route=False
            ).stdcell_library_spice()
            definitions = library_definitions_text(library.read_text(), stdcells)
        (args.out_dir / "reference.spice").write_text(
            lvs_reference_text(netlist_text, definitions)
        )
        (args.out_dir / "reference.device_map.json").write_text(
            json.dumps(STDCELL_LIBRARY_DEVICE_MAP if stdcells else {}, indent=2) + "\n"
        )
    if args.print_blocks:
        for block in plan["blocks"]:
            has_stdcells = any(g["kind"] == "stdcell" for g in block["groups"])
            print(
                f"{block['name']} {block['cell_name']} "
                f"{'stdcell' if has_stdcells else '--'}"
            )
    if args.print_stdcells:
        for cell in stdcells:
            print(cell)
    if args.plan_only:
        return 0

    klt = klt_submit.klt_command(args.klt)
    if args.print_stdcell_library:
        print(Builder(klt, args.pdk, args.out_dir, route=False).stdcell_library_gds())
        return 0

    builder = Builder(
        klt,
        args.pdk,
        args.out_dir,
        route=not args.no_route,
        route_levers=parse_route_levers(args.route_levers),
    )
    summary = build(
        plan,
        builder,
        supplies=supply_nets(netlist_text, plan["top_subckt"]),
        chip_pins=top_level_pins(netlist_text, plan["top_subckt"]),
    )
    summary["totals"] = plan_totals(plan)
    (args.out_dir / "build.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary["totals"], indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
