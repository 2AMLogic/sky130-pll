#!/usr/bin/env python3
"""PDK-free checks on the schematic-driven PLL layout plan (issue #16).

These invoke neither `klt` nor the PDK: they exercise `pll_layout.py`'s pure
half against the *checked-in schematic netlist*, which is exactly the half
that decides what the layout draws. The claim they defend is the one the
layout record makes at the top of its verdict list -- the drawn device set is
the schematic's device set, derived rather than declared -- so a schematic
change that this builder would silently mis-draw (a new device flavor, a
device the grouper drops, a 3.3 V-class device sneaking in from the gf180
port) fails here, in `npm run check:ci`, without needing a PDK install.

    python3 -m unittest discover -s layout/tests -v
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

LAYOUT_BIN = Path(__file__).resolve().parents[1] / "bin"
if str(LAYOUT_BIN) not in sys.path:
    sys.path.insert(0, str(LAYOUT_BIN))

import pll_layout  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[2]
NETLIST = REPO_ROOT / "design" / "top" / "netlist" / "top.spice"


class NetlistParsingTests(unittest.TestCase):
    def test_netlist_exists(self):
        self.assertTrue(NETLIST.is_file(), f"missing {NETLIST}")

    def test_top_level_subckt_is_recovered_from_xschems_commented_header(self):
        # xschem writes the top-level subcircuit's own `.subckt`/`.ends` lines
        # commented out ("**.subckt top ...") while emitting its instance
        # cards uncommented. If the parser ever stops un-commenting those, the
        # builder silently loses the block list and draws nothing.
        cards = pll_layout.read_cards(NETLIST.read_text())
        self.assertIn("top", cards)
        self.assertEqual(
            len(cards["top"]), 5, "top instantiates five blocks (four PLL blocks + clk_buf, issue #232)"
        )

    def test_continuation_lines_are_joined(self):
        text = "\n".join(
            [
                "**.subckt demo",
                "XM1 d g s b sky130_fd_pr__nfet_01v8 L=0.15 W=1 nf=1",
                "+ ad=0.29 as=0.29",
                "**.ends",
            ]
        )
        cards = pll_layout.read_cards(text)["demo"]
        self.assertEqual(len(cards), 1)
        self.assertEqual(cards[0]["params"]["AS"], "0.29")


class PlanCoverageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = NETLIST.read_text()
        cls.cards = pll_layout.read_cards(cls.text)
        cls.plan = pll_layout.build_plan(cls.text)

    def test_every_schematic_device_is_drawn_exactly_once(self):
        for block in self.plan["blocks"]:
            drawn = sum(group["count"] for group in block["groups"])
            self.assertEqual(
                drawn,
                len(self.cards[block["name"]]),
                f"{block['name']}: plan draws {drawn} of "
                f"{len(self.cards[block['name']])} schematic devices",
            )

    def test_every_device_card_maps_to_exactly_one_group_member(self):
        for block in self.plan["blocks"]:
            members = [
                member["device"]
                for group in block["groups"]
                for member in group["members"]
            ]
            self.assertEqual(
                sorted(members),
                sorted(card["name"] for card in self.cards[block["name"]]),
                f"{block['name']}: group members do not match the netlist's "
                "own instance names",
            )

    def test_mos_arrays_draw_no_extra_devices(self):
        # rows*cols must be *exactly* the group's device count, and no dummy
        # columns: a matched array that rounds its size up would put devices
        # in the layout that the schematic never asked for, and the record's
        # extracted-vs-schematic multiset check would have to be loosened to
        # accommodate them.
        for block in self.plan["blocks"]:
            for group in block["groups"]:
                if group["kind"] != "mos_array":
                    continue
                params = group["params"]
                self.assertEqual(
                    params["rows"] * params["cols"], group["count"], group["id"]
                )
                self.assertEqual(params["dummy"], 0, group["id"])

    def test_mos_arrays_opt_into_gate_contact(self):
        # issue #18: every mos_array group must request a contacted gate
        # landing pad, or every net terminating on that group's gates is
        # unroutable by construction (klayout-tools#492's capability, only
        # useful once actually requested here).
        for block in self.plan["blocks"]:
            for group in block["groups"]:
                if group["kind"] != "mos_array":
                    continue
                self.assertTrue(
                    group["params"].get("gate_contact"), group["id"]
                )

    def test_mos_arrays_keep_common_centroid_device_matching(self):
        # issue #18 / PR #118 review: every even-count matched group must
        # keep `klt gen mos_array`'s common-centroid port-numbering topology
        # (the generator's own documented default) -- a real
        # centroid-symmetric visiting order that pairs instance 2k with its
        # point-reflection through the grid center, which is what cancels
        # process-gradient mismatch across the VCO ring stages and the
        # PFD/CP current mirrors. An odd count cannot be paired, so it
        # legitimately falls back to plain row-major `array`.
        #
        # Forcing this to a plain "array" does measurably improve this flow's
        # routing spot-check coverage, so the temptation is real and was
        # acted on once. It is not a trade this design may make: the shipped
        # stream is unrouted, so the spot-check is a diagnostic while the
        # device-to-position assignment is a property of the shipped
        # geometry. This test is the guard that makes dropping it a
        # deliberate, visible act rather than a silent side effect of an
        # unrelated floorplan change.
        for block in self.plan["blocks"]:
            for group in block["groups"]:
                if group["kind"] != "mos_array":
                    continue
                expected = "common_centroid" if group["count"] % 2 == 0 else "array"
                self.assertEqual(
                    group["params"]["topology"], expected, group["id"]
                )

    def test_mos_arrays_are_packed_in_a_near_square_grid(self):
        # issue #18: matched groups use `factor_rows_cols`'s near-square
        # grid, not a 1xN row. A single-row packing of a *whole* group was
        # measured across the full topology x packing 2x2 (see the comment
        # at the call site in layout/bin/pll_layout.py) and is
        # neutral-to-worse for routing coverage in both topology regimes,
        # while spreading a matched group's devices over the widest possible
        # span -- the very gradient distance common-centroid ordering exists
        # to cancel.
        #
        # `row_channel` groups are the one deliberate exception: each is one
        # row *of* a larger near-square group, split into its own `klt gen`
        # call so a real routing channel falls where an opaque multi-row
        # array would leave none (see `test_row_channel_groups_reconstruct_
        # their_parent_near_square_grid` below for the check that the split
        # itself is faithful to the near-square shape it came from).
        for block in self.plan["blocks"]:
            for group in block["groups"]:
                if group["kind"] != "mos_array" or group["row_channel"]:
                    continue
                params = group["params"]
                self.assertEqual(
                    (params["rows"], params["cols"]),
                    pll_layout.factor_rows_cols(group["count"]),
                    group["id"],
                )

    def test_row_channel_groups_reconstruct_their_parent_near_square_grid(self):
        # issue #18: a `row_channel` group is one row of a matched group that
        # `factor_rows_cols` would otherwise have placed in a single opaque
        # `mos_array` call. Splitting it must not change *what* is drawn --
        # only how many `klt gen` calls draw it -- so grouping the split rows
        # back together by their shared (block, flavor, w_um, l_um) must
        # exactly reconstruct one near-square grid: the same row count
        # `factor_rows_cols` would pick for the reassembled device count, the
        # same `cols` on every row, and every row an even, common-centroid
        # count (the precondition `plan_block` requires before it ever
        # splits at all -- see its comment).
        for block in self.plan["blocks"]:
            families: dict[tuple[str, float, float], list[dict]] = {}
            for group in block["groups"]:
                if group["kind"] == "mos_array" and group["row_channel"]:
                    params = group["params"]
                    key = (params["flavor"], params["w_um"], params["l_um"])
                    families.setdefault(key, []).append(group)
            for key, rows in families.items():
                total = sum(g["count"] for g in rows)
                expected_rows, expected_cols = pll_layout.factor_rows_cols(total)
                self.assertEqual(len(rows), expected_rows, key)
                for group in rows:
                    self.assertEqual(group["params"]["rows"], 1, group["id"])
                    self.assertEqual(
                        group["params"]["cols"], expected_cols, group["id"]
                    )
                    self.assertEqual(group["count"] % 2, 0, group["id"])
                    self.assertEqual(
                        group["params"]["topology"], "common_centroid", group["id"]
                    )

    def test_res_arrays_draw_no_dummy_elements(self):
        for block in self.plan["blocks"]:
            for group in block["groups"]:
                if group["kind"] == "res_array":
                    self.assertEqual(group["params"]["dummy"], 0, group["id"])
                    self.assertEqual(group["params"]["num"], group["count"], group["id"])

    def test_group_ids_are_unique(self):
        ids = [group["id"] for block in self.plan["blocks"] for group in block["groups"]]
        self.assertEqual(len(ids), len(set(ids)))

    def test_plan_is_deterministic(self):
        self.assertEqual(self.plan, pll_layout.build_plan(self.text))


class SupplyFlavorTests(unittest.TestCase):
    """DR-001: the ratified flavor is sky130's 1.8 V core devices."""

    def test_every_mos_device_in_the_schematic_is_a_1v8_core_device(self):
        cards = pll_layout.read_cards(NETLIST.read_text())
        models = {
            card["model"]
            for block_cards in cards.values()
            for card in block_cards
            if "fet" in card["model"]
        }
        self.assertTrue(models, "expected the schematic to contain MOS devices")
        for model in models:
            self.assertTrue(
                model.endswith("_01v8"),
                f"{model} is not a sky130 1.8 V core device (DR-001)",
            )

    def test_a_3v3_device_would_be_refused_rather_than_drawn_as_something_else(self):
        card = {
            "name": "XM1",
            "model": "sky130_fd_pr__nfet_g5v0d10v5",
            "nets": ["d", "g", "s", "b"],
            "params": {"W": "1", "L": "0.5"},
        }
        with self.assertRaises(pll_layout.PlanError):
            pll_layout.classify(card)


class FactorizationTests(unittest.TestCase):
    def test_rows_times_cols_is_always_the_exact_count(self):
        for count in range(1, 65):
            rows, cols = pll_layout.factor_rows_cols(count)
            self.assertEqual(rows * cols, count, count)
            self.assertLessEqual(rows, cols, count)

    def test_zero_devices_is_an_error(self):
        with self.assertRaises(pll_layout.PlanError):
            pll_layout.factor_rows_cols(0)


class ShelfPackTests(unittest.TestCase):
    def test_boxes_never_overlap_and_keep_the_requested_spacing(self):
        boxes = [(f"b{i}", 10.0 + i, 5.0 + (i % 3)) for i in range(9)]
        origins, (width, height) = pll_layout.shelf_pack(boxes, 40.0, 2.0)
        self.assertEqual(len(origins), len(boxes))
        placed = [
            (
                origins[box_id]["x"],
                origins[box_id]["y"],
                origins[box_id]["x"] + w,
                origins[box_id]["y"] + h,
            )
            for box_id, w, h in boxes
        ]
        for i, a in enumerate(placed):
            for b in placed[i + 1 :]:
                overlap_x = min(a[2], b[2]) - max(a[0], b[0])
                overlap_y = min(a[3], b[3]) - max(a[1], b[1])
                self.assertTrue(
                    overlap_x <= 0 or overlap_y <= 0, f"{a} overlaps {b}"
                )
        self.assertGreater(width, 0.0)
        self.assertGreater(height, 0.0)

    def test_packing_is_deterministic(self):
        boxes = [(f"b{i}", 3.0 * i + 1, 2.0) for i in range(6)]
        self.assertEqual(
            pll_layout.shelf_pack(boxes, 12.0, 1.0),
            pll_layout.shelf_pack(boxes, 12.0, 1.0),
        )


class ConnectivityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plan = pll_layout.build_plan(NETLIST.read_text())

    def test_declared_nets_reference_only_ports_their_group_actually_has(self):
        for block in self.plan["blocks"]:
            available = {
                (group["id"], port)
                for group in block["groups"]
                for member in group["members"]
                for port in member.get("ports", {})
            }
            for entry in pll_layout.block_connectivity(block):
                self.assertGreaterEqual(len(entry["pins"]), 2, entry["net"])
                for pin in entry["pins"]:
                    self.assertIn((pin["block"], pin["port"]), available, entry["net"])

    def test_every_multi_terminal_schematic_net_is_declared(self):
        # The composed stream carries no wires, so `plan.json`'s port/net map
        # *is* this layout's record of the schematic topology. A net that
        # silently stopped being declared would quietly shrink that record.
        cards = pll_layout.read_cards(NETLIST.read_text())
        for block in self.plan["blocks"]:
            if any(group["kind"] == "stdcell" for group in block["groups"]):
                continue  # library cells expose no port geometry -- see the module docstring
            counts: dict[str, int] = {}
            for card in cards[block["name"]]:
                nets = card["nets"]
                if pll_layout.classify(card) == "mos":
                    nets = nets[:3]  # d/g/s -- the bulk terminal is not a drawn port
                for net in nets:
                    counts[net] = counts.get(net, 0) + 1
            expected = {net for net, count in counts.items() if count >= 2}
            declared = {entry["net"] for entry in pll_layout.block_connectivity(block)}
            self.assertEqual(expected, declared, block["name"])


class LvsReferenceTextTests(unittest.TestCase):
    # issue #18: `klt lvs`'s SPICE reader needs a real `.subckt top ...` /
    # `.ends` pair to recognise the top level as a comparable circuit --
    # xschem emits that pair doubly-commented (`**.subckt` / `**.ends`).
    def test_uncomments_the_doubly_commented_subckt_and_ends_only(self):
        text = (
            "** this is a genuine comment, not a subckt marker\n"
            "**.subckt top vin vout\n"
            "xpfd pfd_cp a b\n"
            ".subckt pfd_cp a b\n"
            "m1 a b c d nfet_01v8\n"
            ".ends\n"
            "**.ends\n"
        )
        out = pll_layout.lvs_reference_text(text)
        lines = out.splitlines()
        self.assertIn(".subckt top vin vout", lines)
        # the already-plain subcircuit below `top` is left untouched
        self.assertIn(".subckt pfd_cp a b", lines)
        self.assertEqual(lines.count(".ends"), 2)  # pfd_cp's own, plus top's uncommented
        self.assertIn("** this is a genuine comment, not a subckt marker", lines)
        self.assertNotIn("**.subckt top vin vout", lines)
        self.assertNotIn("**.ends", lines)

    def test_real_netlist_top_level_becomes_a_real_subckt(self):
        out = pll_layout.lvs_reference_text(NETLIST.read_text())
        self.assertIn(".subckt top", out)
        self.assertNotIn("**.subckt top", out)


class RouteLeverTests(unittest.TestCase):
    def test_mim_top_contact_tracks_effective_block_hv_routing(self):
        hv = {"top-connectivity", "divider-terminals", "top-interblock-routing", "block-hv-routing"}
        cases = [(True, hv, True), (False, hv, False)]
        cases.extend((True, hv - {lever}, False) for lever in hv)
        cap = {"id": "C1", "params": {"w_um": 5.0, "l_um": 5.0}}
        with tempfile.TemporaryDirectory() as tmp:
            for route, levers, active in cases:
                with self.subTest(route=route, levers=levers):
                    builder = pll_layout.Builder("klt", "sky130A", Path(tmp), route, frozenset(levers))
                    with patch.object(builder, "_run", return_value="{}"):
                        report = builder.draw_mim_cap(cap)
                    shapes = json.loads((Path(tmp) / "draw.C1.params.json").read_text())["shapes"]
                    self.assertEqual([70, 44] in [s["layer"] for s in shapes], active)
                    top = next(p for p in report["ports"] if p["name"] == "TOP")
                    self.assertEqual(top["layer"]["layer"] == 71, active)

    """Issue #548's lever-selection pure half: what the routed build asks
    for is derived (supplies from the schematic's own iopin markers, the
    fanout set from the plan's pin counts), never typed in, and the
    --route-levers spelling is validated rather than silently dropped."""

    def test_supplies_come_from_the_top_levels_own_iopin_markers(self):
        self.assertEqual(
            pll_layout.supply_nets(NETLIST.read_text()), ["VDD", "GND"]
        )

    def test_child_scope_iopin_markers_do_not_extend_the_supply_set(self):
        text = (
            "**.subckt top VDD GND IN OUT\n"
            "*.iopin VDD\n"
            "*.iopin GND\n"
            "XA VDD GND IN OUT block\n"
            "**.ends\n"
            "\n"
            ".subckt block VDD GND IN OUT\n"
            "*.iopin VDD\n"
            "*.iopin GND\n"
            "XM1 IN OUT VDD GND sky130_fd_pr__nfet_01v8 W=1 L=0.15\n"
            ".ends\n"
        )
        self.assertEqual(pll_layout.supply_nets(text), ["VDD", "GND"])

    def test_lever_spec_all_none_and_subsets(self):
        self.assertEqual(
            pll_layout.parse_route_levers("all"),
            frozenset(pll_layout.ROUTE_LEVER_NAMES),
        )
        self.assertEqual(
            pll_layout.parse_route_levers(""),  # the flow's default spelling
            frozenset(pll_layout.ROUTE_LEVER_NAMES),
        )
        self.assertEqual(pll_layout.parse_route_levers("none"), frozenset())
        self.assertEqual(
            pll_layout.parse_route_levers("cross-block-plane, supply-plane"),
            frozenset({"cross-block-plane", "supply-plane"}),
        )
        self.assertIn("top-supply-plane", pll_layout.ROUTE_LEVER_NAMES)

    def test_unknown_lever_name_is_refused(self):
        with self.assertRaises(pll_layout.PlanError):
            pll_layout.parse_route_levers("cross-block-plane,warp-drive")

    def test_only_the_routed_clock_buffers_ground_pin_faces_south(self):
        pins = [
            {"net": "GND", "block": "nfet", "port": "U0_S"},
            {"net": "CLKOUT", "block": "nfet", "port": "U0_D"},
        ]
        for cell, route, levers, south in (
            ("pll_clk_buf", True, "all", True),
            ("pll_clk_buf", True, "top-connectivity", False),
            ("pll_clk_buf", False, "all", False),
            ("pll_pfd_cp", True, "all", False),
        ):
            with (
                self.subTest(cell=cell, route=route, levers=levers),
                tempfile.TemporaryDirectory() as tmp,
            ):
                out = Path(tmp)
                builder = pll_layout.Builder(
                    "klt", "sky130A", out, route, pll_layout.parse_route_levers(levers)
                )
                with patch.object(builder, "_run", return_value="{}"):
                    builder.compose("compose.request.json", [], {}, cell, [], pins)
                request = json.loads((out / "compose.request.json").read_text())
                ground = {**pins[0], "request": {"direction_deg": 270}} if south else pins[0]
                self.assertEqual(request["pins"], [ground, pins[1]])

    def test_supply_plane_puts_supplies_first_on_their_own_layer(self):
        connectivity = [
            {"net": "UP", "pins": [{"block": "a", "port": "p"}] * 9},
            {"net": "GND", "pins": [{"block": "a", "port": "p"}] * 2},
            {"net": "VCTRL", "pins": [{"block": "a", "port": "p"}] * 8},
            {"net": "VDD", "pins": [{"block": "a", "port": "p"}] * 3},
        ]
        out = pll_layout.with_supply_plane(
            connectivity, ["VDD", "GND"], "metal3"
        )
        self.assertEqual([e["net"] for e in out], ["VDD", "GND", "UP", "VCTRL"])
        self.assertEqual(out[0]["layer_role"], "metal3")
        self.assertEqual(out[1]["layer_role"], "metal3")
        self.assertNotIn("layer_role", out[2])
        self.assertNotIn("layer_role", out[3])
        # pin lists are carried, not rebuilt
        self.assertEqual(out[0]["pins"], connectivity[3]["pins"])

    def test_fanout_selection_sums_pins_across_blocks_and_skips_supplies(self):
        by_block = {
            "b1": [
                {"net": "UP", "pins": [1] * 9},
                {"net": "VDD", "pins": [1] * 20},
            ],
            "b2": [
                {"net": "VCTRL", "pins": [1] * 4},
                {"net": "DN", "pins": [1] * 8},
            ],
        }
        # VDD has the most pins overall but is a supply: excluded
        self.assertEqual(
            pll_layout.top_fanout_nets(by_block, ["VDD", "GND"], 2),
            ["UP", "DN"],
        )

    def test_fanout_plane_tags_only_the_selected_nets(self):
        connectivity = [
            {"net": "UP", "pins": []},
            {"net": "DN", "pins": []},
            {"net": "VBP", "pins": []},
        ]
        out = pll_layout.with_fanout_plane(connectivity, ["UP", "VBP"], "metal4")
        self.assertEqual(out[0]["layer_role"], "metal4")
        self.assertNotIn("layer_role", out[1])
        self.assertEqual(out[2]["layer_role"], "metal4")
        # order is untouched -- the supply lever owns ordering
        self.assertEqual([e["net"] for e in out], ["UP", "DN", "VBP"])

    def test_real_plan_fanout_top4_matches_the_recorded_ladder(self):
        plan = pll_layout.build_plan(NETLIST.read_text())
        by_block = {
            block["name"]: pll_layout.block_connectivity(block)
            for block in plan["blocks"]
        }
        self.assertEqual(
            pll_layout.top_fanout_nets(
                by_block, ["VDD", "GND"], pll_layout.FANOUT_NET_LIMIT
            ),
            ["UP", "DN", "VBP", "VCTRL"],
        )


class TopSupplyPlaneTests(unittest.TestCase):
    def test_build_summary_uses_final_top_supply_layer_roles(self):
        plan = {"blocks": [], "top_wiring": [], "top_cell_name": "pll_top"}
        supplies = ["VDD", "GND"]
        levers = pll_layout.parse_route_levers("all")
        hv_roles = {"VDD": "metal6", "GND": "metal5"}
        hv_connectivity = [
            {"net": net, "layer_role": role} for net, role in hv_roles.items()
        ] + [{"net": "CLK"}]
        for block_hv, expected in (
            (True, hv_roles),
            (False, {"VDD": "metal5", "GND": "metal2"}),
        ):
            with self.subTest(block_hv=block_hv), tempfile.TemporaryDirectory() as temp_dir:
                out_dir = Path(temp_dir)
                active_levers = levers if block_hv else levers - {"block-hv-routing"}
                builder = pll_layout.Builder("klt", "sky130A", out_dir, True, active_levers)
                connectivity = [{"net": net} for net in (*supplies, "CLK")]
                response = {"cell_name": "pll_top", "gds_path": "pll_top.gds", "bbox_um": {}}

                with (
                    patch.object(builder, "_run", return_value=json.dumps(response)),
                    patch.object(pll_layout, "top_connectivity", return_value=connectivity),
                    patch.object(pll_layout, "lifted_supply_nets", return_value=["VDD"]),
                    patch.object(
                        pll_layout, "plan_top_interblock_routes",
                        side_effect=lambda entries, *_: entries,
                    ),
                    patch.object(
                        pll_layout.hv_routing, "inspect_drawn_bboxes_via_klt", return_value={}
                    ),
                    patch.object(
                        pll_layout.hv_routing, "plan_top_full_hv_routes",
                        return_value=hv_connectivity,
                    ),
                ):
                    summary = pll_layout.build(plan, builder, supplies)["routing_levers"]
                request = json.loads((out_dir / "compose.top.request.json").read_text())
                self.assertEqual(expected, {
                    entry["net"]: entry["layer_role"]
                    for entry in request["connectivity"] if entry["net"] in supplies
                })
                self.assertEqual(summary["top_supply_layer_roles"], expected)
                if block_hv:
                    self.assertIsNone(summary["top_supply_layer_role"])
                    self.assertNotIn("top_supply_lifted_nets", summary)
                    self.assertNotIn("top_supply_base_nets", summary)
                else:
                    self.assertEqual(summary["top_supply_lifted_nets"], ["VDD"])
                    self.assertEqual(summary["top_supply_base_nets"], ["GND"])

    """Issue #18's `top-supply-plane` lever: which supplies the top level
    lifts above the blocks is derived from the layers their promoted pins are
    drawn on, and the lift plane is above every plane a block routes on."""

    @classmethod
    def setUpClass(cls):
        cls.plan = pll_layout.build_plan(NETLIST.read_text())

    def _layer(self, pair):
        return {"layer": pair[0], "datatype": pair[1]}

    def _real_design(self):
        """The plan with every generator's `ports[]` at its real layer.

        `klt gen mos_array`/`res_array` report every port on `BASE_PIN_LAYER`
        and `draw_mim_cap` synthesizes its two plate terminals on
        `CAP_LAYERS`; the shapes below are those, built without a PDK.
        """
        reports = {}
        promoted = {}
        for block in self.plan["blocks"]:
            by_net = pll_layout.block_port_map(block)
            for group in block["groups"]:
                ports = [
                    {"name": port, "layer": self._layer(
                        pll_layout.CAP_LAYERS["capm" if port == "TOP" else "met3"]
                        if group["kind"] == "mim_cap" else pll_layout.BASE_PIN_LAYER
                    )}
                    for member in group["members"]
                    for port in member.get("ports", {})
                ]
                reports[group["id"]] = {"ports": ports}
            promoted[block["name"]] = [
                {"net": port, **by_net[port][0]} for port in block["ports"] if by_net.get(port)
            ]
        return promoted, reports

    def test_top_plane_is_above_every_plane_a_block_routes_on(self):
        top = int(pll_layout.TOP_SUPPLY_LAYER_ROLE.removeprefix("metal"))
        for role in (
            pll_layout.ROUTING_LAYER_ROLE,
            pll_layout.CROSS_BLOCK_LAYER_ROLE,
            pll_layout.SUPPLY_LAYER_ROLE,
            pll_layout.FANOUT_LAYER_ROLE,
        ):
            self.assertGreater(top, int(role.removeprefix("metal")))

    def test_a_supply_is_lifted_only_when_every_promoted_pin_is_on_the_base_layer(self):
        base = self._layer(pll_layout.BASE_PIN_LAYER)
        plate = self._layer(pll_layout.CAP_LAYERS["met3"])
        reports = {
            "a": {"ports": [{"name": "p", "layer": base}, {"name": "q", "layer": plate}]},
            "b": {"ports": [{"name": "p", "layer": base}]},
        }
        promoted = {"blk": [
            {"net": "VDD", "block": "a", "port": "p"},
            {"net": "VDD", "block": "b", "port": "p"},
            {"net": "GND", "block": "a", "port": "q"},
            {"net": "GND", "block": "b", "port": "p"},
        ]}
        # GND has one base-layer pin and one plate pin: not lifted
        self.assertEqual(
            pll_layout.lifted_supply_nets(promoted, reports, ["VDD", "GND"]), ["VDD"]
        )
        # a supply no block promotes a pin for is not lifted either
        self.assertEqual(
            pll_layout.lifted_supply_nets(promoted, reports, ["GND", "VDD", "AVDD"]),
            ["VDD"],
        )

    def test_the_real_design_lifts_vdd_and_grounds_through_a_capacitor_plate(self):
        promoted, reports = self._real_design()
        self.assertEqual(
            pll_layout.lifted_supply_nets(promoted, reports, ["VDD", "GND"]), ["VDD"]
        )
        # the reason GND stays down: its only pins in the loop filter are
        # the MiM capacitors' bottom plates
        loop = next(b for b in self.plan["blocks"] if b["name"] == "loop_filter")
        gnd_ports = {
            port
            for group in loop["groups"]
            for member in group["members"]
            for port, net in member["ports"].items()
            if net == "GND"
        }
        self.assertEqual(gnd_ports, {"BOT"})

    def test_lifted_supplies_route_first_and_the_rest_take_the_base_plane(self):
        connectivity = [
            {"net": "GND", "pins": [{"block": "a", "port": "p"}] * 4},
            {"net": "CP", "pins": [{"block": "a", "port": "r"}] * 2},
            {"net": "VDD", "pins": [{"block": "a", "port": "q"}] * 3},
        ]
        out = pll_layout.with_top_supply_plane(
            connectivity, ["VDD", "GND"], ["VDD"], "metal5", "metal2"
        )
        self.assertEqual([e["net"] for e in out], ["VDD", "GND", "CP"])
        self.assertEqual(out[0]["layer_role"], "metal5")
        self.assertEqual(out[1]["layer_role"], "metal2")
        self.assertNotIn("layer_role", out[2])
        # pin lists are carried, not rebuilt
        self.assertEqual(out[0]["pins"], connectivity[2]["pins"])


class LibraryDefinitionTests(unittest.TestCase):
    """Issue #18: the `klt lvs` reference carries the standard-cell library's
    definitions of every cell the schematic instantiates, in the size
    spelling the pinned reader resolves (klayout-tools#9069)."""

    LIBRARY = (
        "* Copyright header\n"
        ".subckt sky130_fd_sc_hd__inv_2 A VGND VNB VPB VPWR Y\n"
        "X0 Y A VGND VNB sky130_fd_pr__nfet_01v8 w=650000u l=150000u\n"
        "X1 VPWR A Y VPB sky130_fd_pr__pfet_01v8_hvt w=1e+06u l=150000u\n"
        ".ends\n"
        "\n"
        ".subckt sky130_fd_sc_hd__dlygate4sd3_1 A VGND VNB VPB VPWR X\n"
        "X0 a b c d sky130_fd_pr__special_nfet_01v8 w=0.48 l=150000u\n"
        ".ends\n"
    )

    def test_every_instantiated_library_cell_is_listed_once(self):
        self.assertEqual(
            pll_layout.stdcell_models(NETLIST.read_text()),
            [
                "sky130_fd_sc_hd__and2_2",
                "sky130_fd_sc_hd__and3_2",
                "sky130_fd_sc_hd__and4_2",
                "sky130_fd_sc_hd__dfrtp_2",
                "sky130_fd_sc_hd__dfxtp_2",
                "sky130_fd_sc_hd__inv_2",
                "sky130_fd_sc_hd__mux2_2",
                "sky130_fd_sc_hd__nor2_2",
                "sky130_fd_sc_hd__nor3_2",
                "sky130_fd_sc_hd__nor4_2",
                "sky130_fd_sc_hd__xnor2_2",
                "sky130_fd_sc_hd__xor2_2",
            ],
        )

    def test_definitions_append_after_the_schematic(self):
        out = pll_layout.lvs_reference_text(
            "**.subckt top VDD\n*.iopin VDD\n**.ends\n",
            pll_layout.library_definitions_text(self.LIBRARY, ["sky130_fd_sc_hd__inv_2"]),
        )
        lines = out.splitlines()
        self.assertEqual(lines[0], ".subckt top VDD")
        self.assertEqual(lines[-2], "X1 VPWR A Y VPB sky130_fd_pr__pfet_01v8_hvt w=1 l=0.15")
        self.assertEqual(lines[-1], ".ends")
        self.assertNotIn("dlygate4sd3", out)

    def test_si_scaled_sizes_become_bare_micrometres(self):
        out = pll_layout.library_definitions_text(self.LIBRARY, ["sky130_fd_sc_hd__inv_2"])
        self.assertIn("w=0.65 l=0.15", out)
        self.assertIn("w=1 l=0.15", out)
        self.assertNotIn("u ", out)

    def test_a_size_the_library_writes_unscaled_is_left_alone(self):
        out = pll_layout.library_definitions_text(
            self.LIBRARY, ["sky130_fd_sc_hd__dlygate4sd3_1"]
        )
        self.assertIn("w=0.48 l=0.15", out)

    def test_a_cell_the_library_does_not_define_is_refused(self):
        with self.assertRaises(pll_layout.PlanError):
            pll_layout.library_definitions_text(self.LIBRARY, ["sky130_fd_sc_hd__nand2_1"])

    def test_reference_without_definitions_ends_where_the_schematic_does(self):
        out = pll_layout.lvs_reference_text("**.subckt top VDD\n**.ends\n.end\n")
        self.assertTrue(out.endswith(".end\n"))

    def test_device_map_wraps_into_the_two_extraction_classes(self):
        self.assertEqual(
            set(pll_layout.STDCELL_LIBRARY_DEVICE_MAP.values()), {"nfet", "pfet"}
        )
        for name in pll_layout.STDCELL_LIBRARY_DEVICE_MAP:
            self.assertTrue(name.startswith("sky130_fd_pr__"))


class TopWiringTests(unittest.TestCase):
    """Issue #18: the inter-block wiring is read from the schematic's own
    instance cards, and each block's terminals from its subcircuit header."""

    @classmethod
    def setUpClass(cls):
        cls.text = NETLIST.read_text()
        cls.plan = pll_layout.build_plan(cls.text)

    def test_every_block_carries_its_subcircuit_terminals(self):
        ports = {block["name"]: block["ports"] for block in self.plan["blocks"]}
        self.assertEqual(ports["pfd_cp"], ["VDD", "GND", "REF", "DIV", "CP"])
        self.assertEqual(
            ports["divider_intN"],
            ["VDD", "GND", "CLK", "RESETB", "NSEL0", "NSEL1", "NSEL2", "NSEL3", "NSEL4", "NSEL5", "FBCLK"],
        )

    def test_top_wiring_zips_each_instance_card_against_its_callee_ports(self):
        wiring = pll_layout.top_wiring(self.text)
        self.assertIn({"block": "pfd_cp", "port": "DIV", "net": "FBCLK"}, wiring)
        self.assertIn({"block": "clk_buf", "port": "CLKIN", "net": "VCOCLK"}, wiring)
        self.assertIn({"block": "clk_buf", "port": "CLKOUT", "net": "CLK"}, wiring)
        self.assertIn({"block": "loop_filter", "port": "CP", "net": "CP"}, wiring)
        # one row per terminal of every block instance
        self.assertEqual(len(wiring), sum(len(block["ports"]) for block in self.plan["blocks"]))
        self.assertEqual(self.plan["top_wiring"], wiring)

    def test_chip_pins_list_every_pin_marker_in_declaration_order(self):
        self.assertEqual(
            pll_layout.top_level_pins(self.text),
            ["VDD", "GND", "REF", "RESETB", "NSEL0", "NSEL1", "NSEL2", "NSEL3", "NSEL4", "NSEL5", "CLK"],
        )

    def test_real_top_nets_between_blocks(self):
        cells = {block["name"]: block["cell_name"] for block in self.plan["blocks"]}
        promoted = {
            block["name"]: [{"net": port, "block": "g", "port": "p"} for port in block["ports"]]
            for block in self.plan["blocks"]
        }
        nets = {
            entry["net"]: [pin["block"] for pin in entry["pins"]]
            for entry in pll_layout.top_connectivity(self.plan["top_wiring"], promoted, cells)
        }
        self.assertEqual(nets["VDD"], ["pll_pfd_cp", "pll_vco_ring5", "pll_divider_intN", "pll_clk_buf"])
        self.assertEqual(nets["VCOCLK"], ["pll_vco_ring5", "pll_divider_intN", "pll_clk_buf"])
        self.assertEqual(nets["CP"], ["pll_pfd_cp", "pll_loop_filter"])
        # a chip terminal that reaches one block is not a route to draw
        self.assertNotIn("REF", nets)
        self.assertNotIn("RESETB", nets)

    def test_a_terminal_no_block_pin_carries_promotes_nothing(self):
        wiring = [{"block": "b", "port": "IN", "net": "IN"}]
        cells = {"b": "pll_b", "c": "pll_c"}
        promoted = {"b": [], "c": [{"net": "IN", "block": "g", "port": "p"}]}
        self.assertEqual(pll_layout.top_connectivity(wiring, promoted, cells), [])

    def test_chip_pins_promote_only_through_a_same_named_terminal(self):
        cells = {"b": "pll_b", "c": "pll_c"}
        promoted = {
            "b": [{"net": "VDD", "block": "g", "port": "p"}, {"net": "OUT", "block": "g", "port": "q"}],
            "c": [],
        }
        wiring = [
            {"block": "b", "port": "VDD", "net": "VDD"},
            {"block": "b", "port": "OUT", "net": "CLK"},
        ]
        pins = pll_layout.top_chip_pins(["VDD", "CLK", "GND"], wiring, promoted, cells)
        self.assertEqual(pins, [{"net": "VDD", "block": "pll_b", "port": "VDD"}])


class TapRingTests(unittest.TestCase):
    """Issue #18's tap-ring lever: the ring's tie pads join the bulk net the
    schematic gives the devices, and nothing else changes."""

    @classmethod
    def setUpClass(cls):
        cls.plan = pll_layout.build_plan(NETLIST.read_text())
        cls.block = next(b for b in cls.plan["blocks"] if b["name"] == "vco_ring5")

    def test_every_mos_member_records_its_schematic_bulk_net(self):
        for block in self.plan["blocks"]:
            for group in block["groups"]:
                if group["kind"] == "mos_array":
                    for member in group["members"]:
                        self.assertEqual(
                            member["bulk"], "GND" if group["params"]["flavor"] == "nfet" else "VDD"
                        )

    def test_tap_pins_join_the_bulk_net_only_when_asked(self):
        plain = {e["net"]: e["pins"] for e in pll_layout.block_connectivity(self.block)}
        tapped = {e["net"]: e["pins"] for e in pll_layout.block_connectivity(self.block, tap_ports=True)}
        self.assertEqual(set(plain), set(tapped))
        for net in plain:
            if net not in ("VDD", "GND"):
                self.assertEqual(tapped[net], plain[net])
        added = {"VDD": [], "GND": []}
        for net in added:
            self.assertEqual(tapped[net][: len(plain[net])], plain[net])
            added[net] = tapped[net][len(plain[net]) :]
        rings = [g["id"] for g in self.block["groups"] if g["kind"] == "mos_array"]
        self.assertEqual(
            sorted(pin["block"] for pin in added["VDD"]),
            sorted(g for g in rings if "_pfet_" in g for _ in pll_layout.TAP_PORTS),
        )
        self.assertEqual(
            sorted(pin["block"] for pin in added["GND"]),
            sorted(g for g in rings if "_nfet_" in g for _ in pll_layout.TAP_PORTS),
        )
        for pins in added.values():
            for pin in pins:
                self.assertIn(pin["port"], pll_layout.TAP_PORTS)

    def test_a_group_whose_devices_disagree_on_their_bulk_cannot_take_one_ring(self):
        group = {
            "id": "g",
            "kind": "mos_array",
            "members": [
                {"device": "M1", "bulk": "VDD", "ports": {"U0_S": "A"}},
                {"device": "M2", "bulk": "NB", "ports": {"U0_S": "A"}},
            ],
        }
        with self.assertRaises(pll_layout.PlanError):
            pll_layout.block_connectivity({"groups": [group], "ports": []}, tap_ports=True)

    def test_promotion_names_the_terminal_and_its_nearest_facing_pin(self):
        block = {
            "ports": ["A"],
            "groups": [
                {
                    "id": "west",
                    "kind": "mos_array",
                    "members": [{"device": "M1", "bulk": "VDD", "ports": {"U0_S": "A"}}],
                },
                {
                    "id": "east",
                    "kind": "mos_array",
                    "members": [{"device": "M2", "bulk": "VDD", "ports": {"U0_S": "A"}}],
                },
            ],
        }
        reports = {
            "west": {"ports": [{"name": "U0_S", "x_um": 0.2, "y_um": 1.0, "direction_deg": 180}]},
            "east": {"ports": [{"name": "U0_S", "x_um": 0.2, "y_um": 1.0, "direction_deg": 180}]},
        }
        origins = {"west": {"x": 10.0, "y": 0.0}, "east": {"x": 0.0, "y": 0.0}}
        # `east` sits at the block's west edge and faces it; `west` faces
        # open floor 10 um away.
        pins = pll_layout.promoted_pins(block, reports, origins, (0.0, 0.0, 12.0, 3.0))
        self.assertEqual(pins, [{"net": "A", "block": "east", "port": "U0_S"}])
        # a terminal with no pin in the block promotes nothing
        block["ports"] = ["A", "B"]
        self.assertEqual(
            [pin["net"] for pin in pll_layout.promoted_pins(block, reports, origins, (0.0, 0.0, 12.0, 3.0))],
            ["A"],
        )


class InterblockRoutingAndDividerTerminalTests(unittest.TestCase):
    def _layer(self, pair):
        return {"layer": pair[0], "datatype": pair[1]}

    def test_new_route_levers_are_registered(self):
        self.assertIn("divider-terminals", pll_layout.ROUTE_LEVER_NAMES)
        self.assertIn("top-interblock-routing", pll_layout.ROUTE_LEVER_NAMES)

    def test_promoted_pins_prefers_routable_layer_over_capm_plate(self):
        block = {
            "ports": ["CP", "GND"],
            "groups": [
                {
                    "id": "res",
                    "kind": "res_array",
                    "members": [{"device": "XR1", "ports": {"R0_B": "CP"}}],
                },
                {
                    "id": "cap",
                    "kind": "mim_cap",
                    "members": [{"device": "XC2", "ports": {"TOP": "CP", "BOT": "GND"}}],
                },
            ],
        }
        reports = {
            "res": {
                "ports": [
                    {
                        "name": "R0_B",
                        "layer": self._layer(pll_layout.BASE_PIN_LAYER),
                        "x_um": 5.0,
                        "y_um": 0.5,
                        "direction_deg": 0,
                    }
                ]
            },
            "cap": {
                "ports": [
                    {
                        "name": "TOP",
                        "layer": self._layer(pll_layout.CAP_LAYERS["capm"]),
                        "x_um": 10.0,
                        "y_um": 99.0,
                        "direction_deg": 90,
                    },
                    {
                        "name": "BOT",
                        "layer": self._layer(pll_layout.CAP_LAYERS["met3"]),
                        "x_um": 0.1,
                        "y_um": 50.0,
                        "direction_deg": 180,
                    },
                ]
            },
        }
        origins = {"res": {"x": 0.0, "y": 0.0}, "cap": {"x": 0.0, "y": 10.0}}
        extent = (0.0, 0.0, 100.0, 110.0)
        pins = pll_layout.promoted_pins(
            block, reports, origins, extent, prefer_routable=True
        )
        self.assertEqual(
            pins,
            [
                {"net": "CP", "block": "res", "port": "R0_B"},
                {"net": "GND", "block": "cap", "port": "BOT"},
            ],
        )

    def test_lifted_supply_nets_allows_met1_stdcell_rail_ports(self):
        base = self._layer(pll_layout.BASE_PIN_LAYER)
        met1 = self._layer(pll_layout.MET1_PIN_LAYER)
        plate = self._layer(pll_layout.CAP_LAYERS["met3"])
        reports = {
            "analog": {"ports": [{"name": "U0_S", "layer": base}]},
            "div": {"ports": [{"name": "VPWR", "layer": met1}, {"name": "VGND", "layer": met1}]},
            "cap": {"ports": [{"name": "BOT", "layer": plate}]},
        }
        promoted = {
            "pfd_cp": [{"net": "VDD", "block": "analog", "port": "U0_S"}],
            "divider_intN": [
                {"net": "VDD", "block": "div", "port": "VPWR"},
                {"net": "GND", "block": "div", "port": "VGND"},
            ],
            "loop_filter": [{"net": "GND", "block": "cap", "port": "BOT"}],
        }
        self.assertEqual(
            pll_layout.lifted_supply_nets(
                promoted, reports, ["VDD", "GND"], pll_layout.ROUTABLE_PIN_LAYERS
            ),
            ["VDD"],
        )

    def test_divider_cell_ports_parses_subckt_header(self):
        lib = ".subckt sky130_fd_sc_hd__dfrtp_2 CLK D RESET_B VGND VNB VPB VPWR Q\n.ends\n"
        self.assertEqual(
            pll_layout.divider_cell_ports(lib, "sky130_fd_sc_hd__dfrtp_2"),
            ["CLK", "D", "RESET_B", "VGND", "VNB", "VPB", "VPWR", "Q"],
        )

    def test_expected_label_aliases_derives_top_wiring_and_stdcell_aliases(self):
        wiring = [
            {"block": "pfd_cp", "port": "VDD", "net": "VDD"},
            {"block": "pfd_cp", "port": "DIV", "net": "FBCLK"},
            {"block": "vco_ring5", "port": "CLK", "net": "VCOCLK"},
            {"block": "clk_buf", "port": "CLKIN", "net": "VCOCLK"},
            {"block": "clk_buf", "port": "CLKOUT", "net": "CLK"},
            {"block": "divider_intN", "port": "VDD", "net": "VDD"},
            {"block": "divider_intN", "port": "GND", "net": "GND"},
            {"block": "divider_intN", "port": "CLK", "net": "VCOCLK"},
            {"block": "divider_intN", "port": "FBCLK", "net": "FBCLK"},
            {"block": "divider_intN", "port": "NSEL0", "net": "NSEL0"},
        ]
        promoted = {
            "pfd_cp": [{"net": "VDD", "block": "g", "port": "U0_S"}, {"net": "DIV", "block": "g", "port": "U0_G"}],
            "vco_ring5": [{"net": "CLK", "block": "g", "port": "U0_D"}],
            "clk_buf": [{"net": "CLKIN", "block": "g", "port": "U0_G"}, {"net": "CLKOUT", "block": "g", "port": "U0_D"}],
            "divider_intN": [
                {"net": "VDD", "block": "d0", "port": "VPWR"},
                {"net": "GND", "block": "d0", "port": "VGND"},
                {"net": "CLK", "block": "d1", "port": "CLK"},
                {"net": "FBCLK", "block": "d2", "port": "Q"},
                {"net": "NSEL0", "block": "d3", "port": "A"},
            ],
        }
        labelled = {"VDD", "GND", "FBCLK", "VCOCLK", "NSEL0"}
        aliases = pll_layout.expected_label_aliases(wiring, promoted, {"divider_intN"}, labelled)
        self.assertIn(["A", "NSEL0"], aliases)
        self.assertIn(["CLK", "CLKIN", "VCOCLK"], aliases)
        self.assertIn(["DIV", "FBCLK", "Q"], aliases)
        self.assertIn(["GND", "VGND"], aliases)
        self.assertIn(["VDD", "VPWR"], aliases)
        self.assertNotIn(["CLK", "CLKOUT"], aliases)

    def test_with_interblock_pin_directions_sets_channel_facing_ports(self):
        pins = [{"net": "GND", "block": "a", "port": "p"}, {"net": "CP", "block": "b", "port": "q"}]
        out = pll_layout.with_interblock_pin_directions("pfd_cp", pins)
        self.assertEqual(out[0]["request"], {"direction_deg": 270})
        self.assertNotIn("request", out[1])
        lf = pll_layout.with_interblock_pin_directions(
            "loop_filter",
            [
                {"net": "CP", "block": "r", "port": "R0_B"},
                {"net": "GND", "block": "c", "port": "BOT"},
                {"net": "VCTRL", "block": "r2", "port": "R0_A"},
            ],
        )
        self.assertEqual(lf[0]["request"], {"direction_deg": 270})
        self.assertNotIn("request", lf[1])
        self.assertEqual(lf[2]["request"], {"direction_deg": 270})

    def test_loop_filter_cp_detour_avoids_intervening_resistor_pin(self):
        block = {
            "name": "loop_filter",
            "groups": [
                {"id": "r1", "kind": "res_array", "members": [{"ports": {"R0_A": "Z1", "R0_B": "CP"}}]},
                {"id": "r3", "kind": "res_array", "members": [{"ports": {"R0_A": "VCTRL", "R0_B": "CP"}}]},
                {"id": "c2", "kind": "mim_cap", "members": [{"ports": {"TOP": "CP", "BOT": "GND"}}]},
            ],
        }
        reports = {
            "r1": {"bbox_um": {"x0": 0.0, "y0": -0.8, "x1": 7.1, "y1": 1.8}, "ports": [{"name": "R0_B", "x_um": 5.77, "y_um": 0.5}]},
            "r3": {"bbox_um": {"x0": 0.0, "y0": -0.8, "x1": 9.57, "y1": 1.8}, "ports": [{"name": "R0_A", "x_um": 1.08, "y_um": 0.5}, {"name": "R0_B", "x_um": 8.24, "y_um": 0.5}]},
        }
        origins = {"r1": {"x": 0.0, "y": 0.0}, "r3": {"x": 11.35, "y": 0.0}}
        conn = [{"net": "CP", "pins": [{"block": "r1", "port": "R0_B"}, {"block": "r3", "port": "R0_B"}, {"block": "c2", "port": "TOP"}]}]
        out = pll_layout.with_resistor_clearance_detour(block, conn, reports, origins)
        self.assertEqual(len(out[0]["legs"]), 1)
        self.assertEqual(out[0]["legs"][0]["waypoints_um"], [[5.77, 3.0], [19.59, 3.0]])

    def test_block_hv_routing_lever_and_renamed_clk_chip_pin_promotion(self):
        self.assertIn("block-hv-routing", pll_layout.ROUTE_LEVER_NAMES)
        text = NETLIST.read_text()
        plan = pll_layout.build_plan(text)
        chip_pins = pll_layout.top_level_pins(text, plan["top_subckt"])
        promoted = {
            blk["name"]: [{"net": port, "block": "g", "port": port} for port in blk["ports"]]
            for blk in plan["blocks"]
        }
        cell_names = {blk["name"]: blk["cell_name"] for blk in plan["blocks"]}
        without_rename = pll_layout.top_chip_pins(chip_pins, plan["top_wiring"], promoted, cell_names)
        self.assertNotIn("CLK", [p["net"] for p in without_rename])
        with_rename = pll_layout.top_chip_pins(
            chip_pins, plan["top_wiring"], promoted, cell_names, allow_renamed=True
        )
        self.assertEqual([p["net"] for p in with_rename], chip_pins)
        self.assertEqual(len(with_rename), 11)
        clk_pin = next(p for p in with_rename if p["net"] == "CLK")
        self.assertEqual(clk_pin, {"net": "CLK", "block": "pll_clk_buf", "port": "CLKOUT"})

    def test_expected_label_aliases_covers_divider_internal_vpb_and_clk_output(self):
        wiring = [
            {"block": "clk_buf", "port": "CLKOUT", "net": "CLK"},
            {"block": "divider_intN", "port": "VDD", "net": "VDD"},
            {"block": "divider_intN", "port": "GND", "net": "GND"},
        ]
        promoted = {
            "clk_buf": [{"net": "CLKOUT", "block": "g", "port": "U0_D"}],
            "divider_intN": [
                {"net": "VDD", "block": "tap", "port": "VPWR"},
                {"net": "GND", "block": "tap", "port": "VGND"},
            ],
        }
        stdcell_nets = {
            "DDEC1": {"A0", "X"},
            "VDD": {"VPWR", "VPB"},
            "GND": {"VGND"},
        }
        aliases = pll_layout.expected_label_aliases(
            wiring,
            promoted,
            {"divider_intN"},
            {"CLK", "VDD", "GND"},
            stdcell_internal_ports=stdcell_nets,
        )
        self.assertIn(["CLK", "CLKOUT"], aliases)
        self.assertIn(["A0", "DDEC1", "X"], aliases)
        self.assertIn(["VDD", "VPB", "VPWR"], aliases)
        self.assertIn(["GND", "VGND"], aliases)


if __name__ == "__main__":
    unittest.main()
