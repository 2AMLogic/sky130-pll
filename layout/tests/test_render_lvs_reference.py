"""Issue #18's LVS additions to the PLL record: the reference-resolution
check, the top-level routing tally, and the per-block net tally that leaves
the top level out.

    python3 -m unittest layout.tests.test_render_lvs_reference -v
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
LAYOUT_BIN = REPO_ROOT / "layout" / "bin"
for path in (REPO_ROOT, LAYOUT_BIN):
    if str(path) in sys.path:
        continue
    sys.path.insert(0, str(path))

from route_lever_tally import ROUTE_REASON_BUCKETS, route_stats, tally_row  # noqa: E402

from scripts.test_support import load_module  # noqa: E402

render = load_module("render_pll_record", LAYOUT_BIN / "render-pll-record.py", register=False)


def _cell_report(status: str) -> dict:
    return {
        "status": status,
        "counts": {
            "nets": {"layout": 6, "reference": 6, "matched": 6 if status == "match" else 0},
            "devices": {"layout": 2, "reference": 2, "matched": 2 if status == "match" else 0},
        },
    }


class ReferenceCheckTests(unittest.TestCase):
    def _spot(self, cells: dict, unresolved: int = 0) -> dict:
        return {
            "lvs": {"category_counts": {"reference.unresolved_subckt_call": unresolved}},
            "lvs_cells": cells,
        }

    def test_no_per_cell_evidence_asserts_nothing(self):
        self.assertIsNone(render._check_lvs_reference(self._spot({})))

    def test_every_cell_matching_and_no_unresolved_call_passes(self):
        cells = {"sky130_fd_sc_hd__inv_2": _cell_report("match")}
        desc, ok, detail = render._check_lvs_reference(self._spot(cells))
        self.assertEqual(desc, "The `klt lvs` reference resolves its standard cells")
        self.assertTrue(ok)
        self.assertIn("0 unresolved subcircuit calls", detail)
        self.assertIn("all 1 instantiated library cells", detail)

    def test_a_cell_that_does_not_match_fails_the_check_by_name(self):
        cells = {
            "sky130_fd_sc_hd__inv_2": _cell_report("match"),
            "sky130_fd_sc_hd__xor2_2": _cell_report("mismatch"),
        }
        _, ok, detail = render._check_lvs_reference(self._spot(cells))
        self.assertFalse(ok)
        self.assertIn("sky130_fd_sc_hd__xor2_2", detail)
        self.assertNotIn("inv_2", detail)

    def test_an_unresolved_call_fails_even_when_every_cell_matches(self):
        cells = {"sky130_fd_sc_hd__inv_2": _cell_report("match")}
        _, ok, detail = render._check_lvs_reference(self._spot(cells, unresolved=42))
        self.assertFalse(ok)
        self.assertIn("42 unresolved subcircuit call(s)", detail)


class TopLevelTallyTests(unittest.TestCase):
    def setUp(self):
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        self.run_dir = Path(temp_dir.name)
        self.spot_dir = self.run_dir / "route-spot-check"
        self.spot_dir.mkdir()
        (self.spot_dir / "drc.json").write_text('{"violation_count": 0}')
        (self.spot_dir / "compose.vco.response.json").write_text(
            json.dumps(
                {
                    "nets": [
                        {
                            "net": "GND",
                            "status": "routed",
                            "legs": [{"routed": True, "reason": None}],
                        }
                    ]
                }
            )
        )
        (self.spot_dir / "compose.top.response.json").write_text(
            json.dumps(
                {
                    "ports": [{"name": "VDD"}],
                    "unrouted_nets": ["VDD", "CP"],
                    "nets": [
                        {
                            "net": "VDD",
                            "status": "unrouted",
                            "legs": [
                                {
                                    "routed": False,
                                    "reason": "crosses 3um of block 'b''s interior on the side *away* from its own pin 'VDD'",
                                }
                            ],
                        },
                        {
                            "net": "CP",
                            "status": "partial",
                            "legs": [
                                {"routed": True, "reason": None},
                                {"routed": False, "reason": "crosses already-routed net 'VDD'"},
                            ],
                        },
                    ],
                }
            )
        )

    def test_per_block_tally_leaves_the_top_level_out(self):
        with_top = route_stats(self.spot_dir)
        without_top = route_stats(self.spot_dir, include_top=False)
        self.assertEqual((with_top["legs"], with_top["drawn_legs"]), (4, 2))
        self.assertEqual((without_top["legs"], without_top["drawn_legs"]), (1, 1))
        self.assertEqual(without_top["status"], {"routed": 1})
        self.assertEqual(with_top["status"], {"routed": 1, "unrouted": 1, "partial": 1})

    def test_top_level_tally_reports_declared_nets_and_reasons(self):
        top = render._top_level_routing(self.run_dir)
        self.assertEqual(top["nets"], ["VDD", "CP"])
        self.assertEqual(top["unrouted"], ["VDD", "CP"])
        self.assertEqual((top["legs"], top["drawn_legs"]), (3, 1))
        self.assertEqual(
            top["reasons"],
            {ROUTE_REASON_BUCKETS[3][1]: 1, ROUTE_REASON_BUCKETS[1][1]: 1},
        )
        self.assertEqual(top["ports"], ["VDD"])


class UnexposedTerminalsTests(unittest.TestCase):
    """The paragraph a record prints for a block that exposes no terminal.

    Issue #18 measured `ports_from_labels` on this design and did not adopt
    it, so the record must state the upstream gaps it found and must not
    call the divider's wiring "the next in-repo step".
    """

    def _render(self, names: list[str]) -> str:
        run_dir = tempfile.TemporaryDirectory()
        self.addCleanup(run_dir.cleanup)
        spot_dir = Path(run_dir.name) / "route-spot-check"
        spot_dir.mkdir()
        (spot_dir / "compose.top.response.json").write_text(json.dumps({"nets": []}))
        spot = {
            "build": {
                "top": {"promoted_pins": []},
                "routing_levers": {"top_connectivity": True},
                "blocks": [
                    {
                        "name": name,
                        "promoted_ports": [],
                        "unpromoted_ports": ["VDD", "GND", "CLK"],
                    }
                    for name in names
                ],
            }
        }
        lines: list[str] = []
        render._render_top_level(lines.append, spot, Path(run_dir.name))
        return "\n".join(lines)

    def test_an_unexposed_block_names_the_measured_gaps_without_asserting_pin_state(self):
        text = self._render(["divider_intN"])
        self.assertIn("`divider_intN` exposes none of its terminals", text)
        for number in ("9525", "9526", "9527"):
            self.assertIn(f"klayout-tools#{number}", text)
        self.assertNotIn("an upstream wait", text)
        self.assertNotIn("next in-repo step", text)
        self.assertIn("measured trade-off", text)

    def test_several_unexposed_blocks_are_named_together(self):
        text = self._render(["divider_intN", "other"])
        self.assertIn("`divider_intN`, `other` expose none of their terminals", text)


class TopSupplyPlaneProseTests(unittest.TestCase):
    """The `top-supply-plane` lever's own statement in the record (issue #18).

    The record states which supplies the top level lifted and which it kept
    on the base plane, from `build.json`'s own `routing_levers` -- and claims
    "one node" for the supplies only when the compare found none fragmented.
    """

    LEVERS = {
        "top_connectivity": True,
        "top_supply_layer_role": "metal5",
        "top_supply_lifted_nets": ["VDD"],
        "top_supply_base_nets": ["GND"],
    }

    def _render(self, levers: dict, request: dict | None = None) -> str:
        run_dir = tempfile.TemporaryDirectory()
        self.addCleanup(run_dir.cleanup)
        spot_dir = Path(run_dir.name) / "route-spot-check"
        spot_dir.mkdir()
        if request is not None:
            (spot_dir / "compose.top.request.json").write_text(json.dumps(request))
        (spot_dir / "compose.top.response.json").write_text(
            json.dumps({"nets": [{"net": "VDD", "status": "routed", "legs": [
                {"routed": True, "reason": None}]}]})
        )
        spot = {
            "build": {
                "top": {"promoted_pins": []},
                "routing_levers": levers,
                "blocks": [{"name": "b", "promoted_ports": ["VDD"], "unpromoted_ports": []}],
            }
        }
        lines: list[str] = []
        render._render_top_level(lines.append, spot, Path(run_dir.name))
        return "\n".join(lines)

    def test_on_it_names_the_lifted_and_base_planes_and_the_short_it_avoids(self):
        text = self._render(self.LEVERS)
        self.assertIn("routes `VDD` on `metal5`", text)
        self.assertIn("above every plane a block routes on", text)
        self.assertIn("it pins `GND` to the base plane `metal2`", text)
        self.assertIn("cannot be landed on from above", text)
        self.assertIn("klayout-tools#9621", text)

    def test_off_it_says_nothing(self):
        self.assertNotIn("top-supply-plane", self._render({"top_connectivity": True}))

    def test_block_hv_supply_layers_fall_back_to_the_top_compose_request(self):
        levers = {"top_connectivity": True, "block_hv_routing": True}
        request = {
            "routing": {"layer_role": "metal5"},
            "connectivity": [
                {"net": "VDD", "layer_role": "metal6"},
                {"net": "GND"},
                {"net": "CLK", "layer_role": "metal4"},
            ],
        }
        text = self._render(levers, request)
        self.assertIn("supply backbones use `VDD` on `metal6`, `GND` on `metal5`.", text)
        self.assertNotIn("supply backbones use", self._render(levers))

    def test_one_supply_node_is_claimed_only_when_the_lever_is_on_and_none_fragmented(self):
        on = {"top_supply_layer_role": "metal5"}
        joined = render._supply_fragmentation_sentence({"category_counts": {}}, on)
        self.assertIn("reports 0", joined)
        self.assertIn("Each supply reads back as one node", joined)
        split = render._supply_fragmentation_sentence(
            {"category_counts": {"net.supply_fragmented": 2}}, on
        )
        self.assertIn("reports 2", split)
        self.assertNotIn("one node", split)
        # an absent category on its own is not evidence of anything
        unlifted = render._supply_fragmentation_sentence({"category_counts": {}}, {})
        self.assertNotIn("one node", unlifted)

    def test_supply_fragmentation_omits_divider_caveat_when_all_blocks_expose_terminals(self):
        on = {"top_supply_layer_role": "metal5"}
        all_exposed = [
            {"name": "pfd_cp", "unpromoted_ports": []},
            {"name": "divider_intN", "unpromoted_ports": []},
        ]
        sentence = render._supply_fragmentation_sentence({"category_counts": {}}, on, all_exposed)
        self.assertIn(
            "Each supply reads back as one node across every block that uses that supply.",
            sentence,
        )
        self.assertNotIn("exposes none", sentence)

    def test_top_level_emits_no_trailing_space_when_all_legs_route(self):
        text = self._render(self.LEVERS)
        self.assertIn("All declared inter-block legs are drawn", text)
        for line in text.splitlines():
            self.assertEqual(line, line.rstrip(), f"trailing whitespace in {line!r}")


class RoutingLeverReportTests(unittest.TestCase):
    def test_report_uses_measured_supply_routes_and_lvs(self):
        for full, has_layer_summary in ((True, True), (True, False), (False, False)):
            with (
                self.subTest(full=full, has_layer_summary=has_layer_summary),
                tempfile.TemporaryDirectory() as temp_dir,
            ):
                run_dir = Path(temp_dir)
                spot_dir = run_dir / "route-spot-check"
                spot_dir.mkdir()
                roles = (
                    {"VDD": "metal6", "GND": "metal5"}
                    if full else {"VDD": "metal5", "GND": "metal2"}
                )
                build = {"routing_levers": TopSupplyPlaneProseTests.LEVERS.copy()}
                if has_layer_summary:
                    build["routing_levers"]["top_supply_layer_roles"] = roles
                lvs = (
                    {"status": "match", "mismatch_count": 6, "error_count": 0}
                    if full else {"status": "mismatch", "mismatch_count": 1850}
                )
                drawn_ground = 4 if full else 1
                nets = [
                    {"net": "VDD", "status": "routed", "legs": [{"routed": True}] * 3},
                    {
                        "net": "GND",
                        "status": "routed" if full else "partial",
                        "legs": [
                            {"routed": index < drawn_ground, "reason": "crosses already-routed net"}
                            for index in range(4)
                        ],
                    },
                ]
                evidence = {
                    "build.json": build,
                    "compose.top.request.json": {
                        "connectivity": [
                            {"net": net, "layer_role": role} for net, role in roles.items()
                        ],
                    },
                    "compose.top.response.json": {"nets": nets},
                    "drc.json": {"violation_count": 0},
                    "lvs.json": lvs,
                }
                for name, value in evidence.items():
                    (spot_dir / name).write_text(json.dumps(value))
                row = tally_row(run_dir, "current", "final", ["top-supply-plane"])
                lines: list[str] = []
                render._render_routing_levers(
                    lines.append, [row], {"build": build, "lvs": lvs}, run_dir
                )
                report = "\n".join(lines)
                for net, role in roles.items():
                    self.assertIn(f"`{net}` on `{role}`", report)
                self.assertIn("Top-level `VDD` drew 3 of 3 inter-block legs.", report)
                self.assertIn(f"Top-level `GND` drew {drawn_ground} of 4 inter-block legs.", report)
                self.assertNotIn("declines every one", report)
                if full:
                    self.assertIn("All 7 requested routing legs were drawn.", report)
                    self.assertIn("Whole-PLL `klt lvs` matched with zero errors.", report)
                    self.assertNotIn("still declined", report)
                else:
                    self.assertIn("3 of 7 requested routing legs were declined", report)
                    self.assertIn("Whole-PLL `klt lvs` reported `mismatch`.", report)


class ChipPinProseTests(unittest.TestCase):
    def test_full_inter_block_routing_reports_each_chip_pin_state(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            run_dir = Path(temp_dir)
            spot_dir = run_dir / "route-spot-check"
            spot_dir.mkdir()
            (spot_dir / "compose.top.response.json").write_text(
                json.dumps({"nets": [
                    {"net": "VDD", "status": "routed", "legs": [{"routed": True}]}
                ]})
            )
            for pin_fields, expected in (
                ({"unpromoted_chip_pins": ["CLK"]}, "unpromoted chip terminals (`CLK`)"),
                ({"unpromoted_chip_pins": []}, "All schematic chip terminals are promoted."),
                ({}, "This build summary does not report unpromoted chip terminals."),
            ):
                with self.subTest(pin_fields=pin_fields):
                    spot = {
                        "build": {
                            "top": {"promoted_pins": ["VDD"], **pin_fields},
                            "routing_levers": {"top_connectivity": True},
                            "blocks": [],
                        },
                        "drc": {},
                        "extract": {},
                        "lvs": {"status": "mismatch", "mismatch_count": 1856},
                        "merged_nodes": [],
                        "routing": route_stats(spot_dir),
                    }
                    lines: list[str] = []
                    build = {"top": {"cell_name": "pll_top"}}
                    render._render_routing_spotcheck(lines.append, spot, build, {}, {}, {}, run_dir)
                    text = "\n".join(lines)
                    self.assertIn("All declared inter-block legs are drawn", text)
                    self.assertIn("does not localize the remaining LVS mismatches", text)
                    self.assertNotIn("terminals listed above", text)
                    self.assertIn(expected, text)
                    if pin_fields.get("unpromoted_chip_pins"):
                        self.assertIn("to `pll_top` pins: `CLK`.", text)
                    else:
                        self.assertNotIn("`CLK`", text)

    def _clean_match_report(self, **lvs_evidence) -> str:
        with tempfile.TemporaryDirectory() as temp_dir:
            run_dir = Path(temp_dir)
            spot_dir = run_dir / "route-spot-check"
            spot_dir.mkdir()
            (spot_dir / "pll_top.gds").write_bytes(b"gds")
            (spot_dir / "compose.top.response.json").write_text(
                json.dumps(
                    {
                        "nets": [
                            {"net": "VDD", "status": "routed", "legs": [{"routed": True}]},
                            {"net": "GND", "status": "routed", "legs": [{"routed": True}]},
                        ]
                    }
                )
            )
            spot = {
                "build": {
                    "top": {
                        "promoted_pins": ["VDD", "GND", "CLK"],
                        "unpromoted_chip_pins": [],
                    },
                    "routing_levers": {
                        "top_connectivity": True,
                        "top_supply_layer_roles": {"VDD": "metal6", "GND": "metal5"},
                        "block_hv_routing": True,
                    },
                    "blocks": [
                        {
                            "name": "clk_buf",
                            "declared_nets": 5,
                            "routed_nets": 5,
                            "unrouted_nets": 0,
                            "promoted_ports": ["VDD", "GND", "CLKIN", "CLKOUT"],
                            "unpromoted_ports": [],
                        }
                    ],
                },
                "drc": {"status": "clean", "violation_count": 0, "rule_counts": {}},
                "extract": {"net_count": 310},
                "lvs": {
                    "status": "match",
                    "mismatch_count": 6,
                    "error_count": 0,
                    "counts": {
                        "nets": {"layout": 310, "reference": 310, "matched": 310},
                        "devices": {"layout": 579, "reference": 579, "matched": 579},
                    },
                    "category_counts": {
                        "device.geometry_not_compared": 2,
                        "device.placeholder_value": 2,
                        "topology": 1,
                        "topology.flattened": 1,
                    },
                    "category_error_counts": {},
                    "body_verification": {"status": "verified", "inspected_count": 573},
                    "power_connectivity": {"status": "unchecked"},
                    **lvs_evidence,
                },
                "merged_nodes": [],
                "declared_alias_nodes": ["CLK|CLKOUT", "GND|VGND", "VDD|VPB|VPWR"],
                "connectivity_audit": {"passed": True, "audited_nodes": 3, "findings": []},
                "routing": route_stats(spot_dir),
            }
            lines: list[str] = []
            build = {"top": {"cell_name": "pll_top"}, "blocks": [{"declared_nets": 5}]}
            drc = {"status": "clean", "violation_count": 0, "rule_counts": {}}
            render._render_layout_is_not(lines.append, build, drc, spot=spot)
            render._render_routing_spotcheck(
                lines.append, spot, build, drc, {"net_count": 638}, {"blocks": []}, run_dir
            )
            return "\n".join(lines)

    def test_clean_whole_pll_lvs_match_renders_match_prose_and_warnings(self):
        text = self._clean_match_report()
        self.assertIn("**Status: `match`**, 0 errors", text)
        self.assertIn("310/310 reference nets matched", text)
        self.assertIn("579/579 reference devices matched", text)
        self.assertIn("group ownership check passed for 3 nodes", text)
        self.assertIn("between inputs of the same standard cell", text)
        self.assertIn("members of a MOS array can pass this check", text)
        self.assertIn("`route-spot-check/pll_top.gds`", text)
        self.assertIn("`block-hv-routing` lever on", text)
        self.assertIn("`VDD` on `metal6`, `GND` on `metal5`", text)
        self.assertIn("Each supply reads back as one node across every block", text)
        self.assertNotIn("The router declined the rest", text)
        self.assertNotIn("does not localize the remaining LVS mismatches", text)
        self.assertNotIn("reports a large, honestly-recorded mismatch", text)
        self.assertNotIn("LVS comparison detail", text)

    def test_clean_match_discloses_recorded_pin_counts_and_compare_options(self):
        for layout, reference, strict, flavour in ((104, 10, False, False), (0, 0, True, False)):
            with self.subTest(layout=layout, reference=reference, strict=strict, flavour=flavour):
                text = self._clean_match_report(
                    pin_set_difference={
                        "layout_only_pins_count": layout,
                        "reference_only_pins_count": reference,
                    },
                    options={"strict_top_level_pin_count": strict, "compare_mos_flavour": flavour},
                )
                self.assertIn(f"| Layout-only pin names | {layout} |", text)
                self.assertIn(f"| Reference-only pin names | {reference} |", text)
                self.assertIn(f"| `strict_top_level_pin_count` | {json.dumps(strict)} |", text)
                self.assertIn(f"| `compare_mos_flavour` | {json.dumps(flavour)} |", text)
                self.assertIn("| Warning category (0 errors) | Count |", text)

    def test_clean_match_omits_only_the_missing_comparison_details(self):
        text = self._clean_match_report(
            pin_set_difference={"reference_only_pins_count": 0},
            options={"compare_mos_flavour": True},
        )
        self.assertIn("| Reference-only pin names | 0 |", text)
        self.assertIn("| `compare_mos_flavour` | true |", text)
        self.assertNotIn("Layout-only pin names", text)
        self.assertNotIn("strict_top_level_pin_count", text)


if __name__ == "__main__":
    unittest.main()
