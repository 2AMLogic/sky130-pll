"""PDK-free unit tests for HV block-internal and top-level routing planners."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parents[2]
LAYOUT_BIN = REPO_ROOT / "layout" / "bin"
for path in (REPO_ROOT, LAYOUT_BIN):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import hv_routing
import pll_layout

NETLIST = REPO_ROOT / "design" / "top" / "netlist" / "top.spice"


def _mos_report(cell: str, rows: int, cols: int, w_um: float = 1.0, l_um: float = 0.15) -> dict:
    dx = round(0.52 + l_um, 3)
    col_pitch = round(dx + 1.82, 3)
    row_pitch = round(w_um + 3.52, 3)
    ports = []
    idx = 0
    for r in range(rows):
        for c in range(cols):
            x0 = round(0.21 + c * col_pitch, 3)
            y0 = round(w_um / 2.0 + r * row_pitch, 3)
            ports.extend(
                [
                    {"name": f"U{idx}_S", "x_um": x0, "y_um": y0, "direction_deg": 180, "layer": {"layer": 67, "datatype": 20}},
                    {"name": f"U{idx}_D", "x_um": round(x0 + dx, 3), "y_um": y0, "direction_deg": 0, "layer": {"layer": 67, "datatype": 20}},
                    {"name": f"U{idx}_G", "x_um": round(x0 + dx / 2.0, 3), "y_um": round(y0 + w_um / 2.0 + 0.76, 3), "direction_deg": 90, "layer": {"layer": 67, "datatype": 20}},
                ]
            )
            idx += 1
    max_x = round(0.21 + (cols - 1) * col_pitch + dx + 1.40, 3)
    max_y = round(w_um + (rows - 1) * row_pitch + 2.31, 3)
    cx = round(max_x / 2.0, 3)
    cy = round(max_y / 2.0, 3)
    ports.extend(
        [
            {"name": "TAP_N", "x_um": cx, "y_um": round(max_y - 0.33, 3), "direction_deg": 90, "layer": {"layer": 67, "datatype": 20}},
            {"name": "TAP_S", "x_um": cx, "y_um": -0.86, "direction_deg": 270, "layer": {"layer": 67, "datatype": 20}},
            {"name": "TAP_E", "x_um": round(max_x - 0.33, 3), "y_um": cy, "direction_deg": 0, "layer": {"layer": 67, "datatype": 20}},
            {"name": "TAP_W", "x_um": -0.86, "y_um": cy, "direction_deg": 180, "layer": {"layer": 67, "datatype": 20}},
        ]
    )
    return {
        "cell_name": cell,
        "bbox_um": {"x0": -1.195, "y0": -1.195, "x1": max_x, "y1": max_y},
        "ports": ports,
    }


class AnalogHvRoutingTests(unittest.TestCase):
    def test_ringless_array_routes_only_the_generated_ports(self):
        report = _mos_report("pair", rows=1, cols=2)
        report["ports"] = [p for p in report["ports"] if not p["name"].startswith("TAP_")]
        group = {
            "id": "pair",
            "kind": "mos_array",
            "members": [
                {"bulk": "GND", "ports": {"U0_S": "GND", "U0_D": "P", "U0_G": "IN"}},
                {"bulk": "GND", "ports": {"U1_S": "GND", "U1_D": "N", "U1_G": "IN"}},
            ],
        }
        reports = {"pair": report}
        origins = {"pair": {"x": 0, "y": 0}}
        conn, escapes = hv_routing.plan_analog_hv_routes(
            {"groups": [group]}, reports, origins, pll_layout.placed_extent(reports, origins)
        )
        self.assertEqual(set(escapes), {("pair", p["name"]) for p in report["ports"]})
        self.assertEqual({row["net"] for row in conn}, {"GND", "IN"})

    def test_single_and_two_row_mos_arrays_generate_spanning_hv_legs(self):
        block = {
            "name": "vco_ring5",
            "ports": ["VDD", "GND", "VCTRL", "CLK"],
            "groups": [
                {
                    "id": "g_n2",
                    "kind": "mos_array",
                    "members": [
                        {"bulk": "GND", "ports": {"U0_S": "GND", "U0_D": "N0", "U0_G": "VCTRL"}},
                        {"bulk": "GND", "ports": {"U1_S": "GND", "U1_D": "CLK", "U1_G": "N0"}},
                    ],
                },
                {
                    "id": "g_p1",
                    "kind": "mos_array",
                    "members": [
                        {"bulk": "VDD", "ports": {"U0_S": "VDD", "U0_D": "CLK", "U0_G": "N0"}},
                    ],
                },
            ],
        }
        reports = {
            "g_n2": _mos_report("g_n2", rows=2, cols=1, w_um=2.0, l_um=0.15),
            "g_p1": _mos_report("g_p1", rows=1, cols=1, w_um=4.0, l_um=0.15),
        }
        origins = {"g_n2": {"x": 0.0, "y": 0.0}, "g_p1": {"x": 10.0, "y": 0.0}}
        extent = pll_layout.placed_extent(reports, origins)

        conn, escapes = hv_routing.plan_analog_hv_routes(
            block, reports, origins, extent, bridge_side="E"
        )
        by_net = {entry["net"]: entry for entry in conn}
        self.assertEqual(set(by_net), {"GND", "VDD", "N0", "CLK"})
        self.assertEqual(
            [p["port"] for p in by_net["GND"]["pins"] if p["port"].startswith("TAP_")],
            ["TAP_S"],
        )
        self.assertEqual(
            [p["port"] for p in by_net["VDD"]["pins"] if p["port"].startswith("TAP_")],
            ["TAP_S"],
        )
        for net, entry in by_net.items():
            self.assertEqual(len(entry["legs"]), len(entry["pins"]) - 1, net)
            for leg in entry["legs"]:
                self.assertIn("waypoints_um", leg)
                self.assertTrue(
                    any(len(wp) == 3 and wp[2] == "metal4" for wp in leg["waypoints_um"]),
                    (net, leg),
                )
        self.assertEqual(escapes[("g_p1", "U0_S")][1], "S")
        self.assertEqual(escapes[("g_p1", "U0_D")][1], "S")
        self.assertEqual(escapes[("g_p1", "U0_G")][1], "N")
        self.assertEqual(escapes[("g_n2", "U0_S")][1], "S")
        self.assertEqual(escapes[("g_n2", "U1_S")][1], "N")

        promoted = hv_routing.choose_clear_promoted_pins(
            block, reports, origins, extent, escapes
        )
        self.assertEqual([p["net"] for p in promoted], ["VDD", "GND", "VCTRL", "CLK"])


class KltInterpreterTests(unittest.TestCase):
    def test_bare_klt_and_symlink_use_the_installed_interpreter(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bin_dir = root / "venv" / "bin"
            bin_dir.mkdir(parents=True)
            tool = bin_dir / "klt"
            tool.touch(mode=0o755)
            python = bin_dir / "python"
            python.symlink_to(sys.executable)
            (root / "klt").symlink_to(tool)
            for directory in (bin_dir, root):
                with self.subTest(directory=directory), patch.dict(os.environ, PATH=str(directory)):
                    self.assertEqual(hv_routing._klt_python("klt"), str(python))


class LoopFilterHvRoutingTests(unittest.TestCase):
    def test_loop_filter_routes_all_four_nets_with_disjoint_west_tracks_and_west_cp_pin(self):
        plan = pll_layout.build_plan(NETLIST.read_text())
        blk = next(b for b in plan["blocks"] if b["name"] == "loop_filter")
        reports = {
            "loop_filter_resxhigh_w1_l2p53": {
                "bbox_um": {"x0": -0.25, "y0": -0.8, "x1": 7.1, "y1": 1.8},
                "ports": [
                    {"name": "R0_A", "x_um": 1.08, "y_um": 0.5, "direction_deg": 180, "layer": {"layer": 67, "datatype": 20}},
                    {"name": "R0_B", "x_um": 5.77, "y_um": 0.5, "direction_deg": 0, "layer": {"layer": 67, "datatype": 20}},
                ],
            },
            "loop_filter_resxhigh_w1_l5": {
                "bbox_um": {"x0": -0.25, "y0": -0.8, "x1": 9.57, "y1": 1.8},
                "ports": [
                    {"name": "R0_A", "x_um": 1.08, "y_um": 0.5, "direction_deg": 180, "layer": {"layer": 67, "datatype": 20}},
                    {"name": "R0_B", "x_um": 8.24, "y_um": 0.5, "direction_deg": 0, "layer": {"layer": 67, "datatype": 20}},
                ],
            },
            "loop_filter_XC1": {
                "bbox_um": {"x0": 0.0, "y0": 0.0, "x1": 322.4, "y1": 322.4},
                "ports": [
                    {"name": "TOP", "x_um": 161.2, "y_um": 0.75, "direction_deg": 270, "layer": {"layer": 71, "datatype": 20}},
                    {"name": "BOT", "x_um": 0.1, "y_um": 161.2, "direction_deg": 180, "layer": {"layer": 70, "datatype": 20}},
                ],
            },
            "loop_filter_XC2": {
                "bbox_um": {"x0": 0.0, "y0": 0.0, "x1": 72.4, "y1": 72.4},
                "ports": [
                    {"name": "TOP", "x_um": 36.2, "y_um": 0.75, "direction_deg": 270, "layer": {"layer": 71, "datatype": 20}},
                    {"name": "BOT", "x_um": 0.1, "y_um": 36.2, "direction_deg": 180, "layer": {"layer": 70, "datatype": 20}},
                ],
            },
            "loop_filter_XC3": {
                "bbox_um": {"x0": 0.0, "y0": 0.0, "x1": 40.4, "y1": 40.4},
                "ports": [
                    {"name": "TOP", "x_um": 20.2, "y_um": 0.75, "direction_deg": 270, "layer": {"layer": 71, "datatype": 20}},
                    {"name": "BOT", "x_um": 0.1, "y_um": 20.2, "direction_deg": 180, "layer": {"layer": 70, "datatype": 20}},
                ],
            },
        }
        sizes = [(g["id"], *pll_layout.group_size(reports[g["id"]])) for g in blk["groups"]]
        origins, _ = pll_layout.shelf_pack(sizes, pll_layout.BLOCK_TARGET_WIDTH_UM, pll_layout.GROUP_SPACING_UM)
        extent = pll_layout.placed_extent(reports, origins)

        conn, pins = hv_routing.plan_loop_filter_routes(blk, reports, origins, extent)
        by_net = {e["net"]: e for e in conn}
        self.assertEqual(set(by_net), {"GND", "Z1", "CP", "VCTRL"})
        self.assertEqual(by_net["Z1"]["layer_role"], "metal5")
        self.assertEqual(len(by_net["CP"]["legs"]), 2)
        cp_cap_leg = by_net["CP"]["legs"][1]
        vc_cap_leg = by_net["VCTRL"]["legs"][0]
        self.assertLess(cp_cap_leg["waypoints_um"][1][0], vc_cap_leg["waypoints_um"][1][0])
        self.assertGreater(cp_cap_leg["waypoints_um"][2][1], vc_cap_leg["waypoints_um"][2][1])
        cp_pin = next(p for p in pins if p["net"] == "CP")
        self.assertEqual(cp_pin["block"], "loop_filter_resxhigh_w1_l2p53")
        self.assertEqual(cp_pin["port"], "R0_B")


class DividerAndTopHvRoutingTests(unittest.TestCase):
    def test_divider_hv_routes_adds_tap_cell_clusters_close_same_net_pins_and_promotes_all_ports(self):
        blk = {
            "name": "divider_intN",
            "ports": ["VDD", "GND", "CLK", "FBCLK"],
            "groups": [
                {"id": "d0", "kind": "stdcell", "params": {"cell": "inv"}, "members": [{"nets": ["CLK", "GND", "GND", "VDD", "VDD", "N1"]}]},
                {"id": "d1", "kind": "stdcell", "params": {"cell": "inv"}, "members": [{"nets": ["N1", "GND", "GND", "VDD", "VDD", "FBCLK"]}]},
                {"id": "d2", "kind": "stdcell", "params": {"cell": "inv"}, "members": [{"nets": ["N1", "GND", "GND", "VDD", "VDD", "FBCLK"]}]},
            ],
        }
        lib_spice = ".subckt inv A VGND VNB VPB VPWR Y\n.ends\n"
        origins = {"d0": {"x": 0.0, "y": 0.0}, "d1": {"x": 1.38, "y": 0.0}, "d2": {"x": 2.76, "y": 0.0}}
        reports = {
            gid: {"gds_path": "lib.gds", "bbox_um": {"x0": -0.19, "y0": -0.24, "x1": 1.57, "y1": 2.96}}
            for gid in origins
        }
        inst_cands = {
            ("d0", "A"): [(0.23, 1.19, 0.23, 1.19, (67, 20), 0.0)],
            ("d0", "Y"): [(0.92, 1.87, 0.92, 1.87, (67, 20), 0.0)],
            ("d1", "A"): [(1.61, 1.87, 0.23, 1.87, (67, 20), 0.0)],
            ("d1", "Y"): [(2.30, 0.85, 0.92, 0.85, (67, 20), 0.0)],
            ("d2", "A"): [(2.99, 1.87, 0.23, 1.87, (67, 20), 0.0)],
            ("d2", "Y"): [(3.68, 0.85, 0.92, 0.85, (67, 20), 0.0)],
        }
        cell_rails = {"inv": {"VPWR": (0.23, 2.72), "VGND": (0.23, 0.0)}}
        tap_info = {
            "cell_name": "sky130_fd_sc_hd__tapvpwrvgnd_1",
            "bbox_um": {"x0": -0.19, "y0": -0.24, "x1": 0.65, "y1": 2.96},
            "ports": [
                {"name": "VPWR", "layer": {"layer": 68, "datatype": 20}, "x_um": 0.35, "y_um": 2.72, "width_um": 0.48, "direction_deg": 90},
                {"name": "VGND", "layer": {"layer": 68, "datatype": 20}, "x_um": 0.23, "y_um": 0.0, "width_um": 0.48, "direction_deg": 270},
            ],
        }
        blocks_field, origins_out, conn, pins = hv_routing.plan_divider_hv_routes(
            blk, reports, origins, 4.14, lib_spice, inst_cands, cell_rails, tap_info
        )
        self.assertEqual(blocks_field[-1]["id"], "divider_intN_XTAP")
        self.assertIn("divider_intN_XTAP", origins_out)
        self.assertEqual({e["net"] for e in conn}, {"N1", "FBCLK"})
        n1_legs = next(e["legs"] for e in conn if e["net"] == "N1")
        self.assertTrue(
            any(
                all(len(wp) == 2 for wp in leg["waypoints_um"])
                for leg in n1_legs
            ),
            "same-net pins within 0.90 um should cluster on metal3 without double metal4 vias",
        )
        self.assertEqual([p["net"] for p in pins], ["VDD", "GND", "CLK", "FBCLK"])
        self.assertEqual(next(p for p in pins if p["net"] == "VDD")["block"], "divider_intN_XTAP")
        self.assertEqual(next(p for p in pins if p["net"] == "GND")["block"], "divider_intN_XTAP")

    def test_top_full_hv_routes_wires_all_six_interblock_nets_on_metal5_and_metal6(self):
        block_reports = [
            {"cell_name": "pll_pfd_cp", "bbox_um": {"x0": -1.2, "y0": -1.3, "x1": 304.6, "y1": 29.5}, "ports": [
                {"name": "VDD", "x_um": 303.2, "y_um": 28.2}, {"name": "GND", "x_um": 0.2, "y_um": 0.5},
                {"name": "DIV", "x_um": 176.9, "y_um": 7.3}, {"name": "CP", "x_um": 204.9, "y_um": 10.0},
            ]},
            {"cell_name": "pll_loop_filter", "bbox_um": {"x0": -0.3, "y0": -0.8, "x1": 322.4, "y1": 405.4}, "ports": [
                {"name": "CP", "x_um": 5.8, "y_um": 0.5}, {"name": "VCTRL", "x_um": 12.4, "y_um": 0.5},
                {"name": "GND", "x_um": 0.1, "y_um": 167.8},
            ]},
            {"cell_name": "pll_vco_ring5", "bbox_um": {"x0": -1.2, "y0": -1.3, "x1": 61.5, "y1": 18.4}, "ports": [
                {"name": "VDD", "x_um": 47.2, "y_um": 8.5}, {"name": "GND", "x_um": 1.4, "y_um": 5.5},
                {"name": "VCTRL", "x_um": 17.1, "y_um": 7.3}, {"name": "CLK", "x_um": 61.2, "y_um": 8.0},
            ]},
            {"cell_name": "pll_divider_intN", "bbox_um": {"x0": -0.2, "y0": -0.2, "x1": 204.4, "y1": 3.0}, "ports": [
                {"name": "VDD", "x_um": 204.1, "y_um": 2.7}, {"name": "GND", "x_um": 204.0, "y_um": 0.0},
                {"name": "CLK", "x_um": 112.0, "y_um": 1.4}, {"name": "FBCLK", "x_um": 157.0, "y_um": 0.8},
            ]},
            {"cell_name": "pll_clk_buf", "bbox_um": {"x0": -1.2, "y0": -1.3, "x1": 25.0, "y1": 26.4}, "ports": [
                {"name": "VDD", "x_um": 16.4, "y_um": 2.3}, {"name": "GND", "x_um": 1.4, "y_um": 1.8},
                {"name": "CLKIN", "x_um": 16.7, "y_um": 4.0},
            ]},
        ]
        origins = {
            "pll_pfd_cp": {"x": 0.0, "y": 0.0},
            "pll_loop_filter": {"x": 325.8, "y": 0.0},
            "pll_vco_ring5": {"x": 668.4, "y": 0.0},
            "pll_divider_intN": {"x": 0.0, "y": 426.2},
            "pll_clk_buf": {"x": 224.6, "y": 426.2},
        }
        drawn_bboxes = {
            "pll_pfd_cp": {"x0": -22.6, "y0": -35.1, "x1": 304.6, "y1": 55.3},
            "pll_loop_filter": {"x0": 321.6, "y0": -3.2, "x1": 648.2, "y1": 405.4},
            "pll_vco_ring5": {"x0": 666.1, "y0": -18.1, "x1": 737.7, "y1": 32.2},
            "pll_divider_intN": {"x0": -24.0, "y0": 377.8, "x1": 204.4, "y1": 456.3},
            "pll_clk_buf": {"x0": 222.3, "y0": 420.1, "x1": 251.4, "y1": 455.4},
        }
        connectivity = [
            {"net": "VDD", "pins": [
                {"block": "pll_pfd_cp", "port": "VDD"}, {"block": "pll_vco_ring5", "port": "VDD"},
                {"block": "pll_divider_intN", "port": "VDD"}, {"block": "pll_clk_buf", "port": "VDD"},
            ]},
            {"net": "GND", "pins": [
                {"block": "pll_pfd_cp", "port": "GND"}, {"block": "pll_loop_filter", "port": "GND"},
                {"block": "pll_vco_ring5", "port": "GND"}, {"block": "pll_divider_intN", "port": "GND"},
                {"block": "pll_clk_buf", "port": "GND"},
            ]},
            {"net": "FBCLK", "pins": [{"block": "pll_pfd_cp", "port": "DIV"}, {"block": "pll_divider_intN", "port": "FBCLK"}]},
            {"net": "CP", "pins": [{"block": "pll_pfd_cp", "port": "CP"}, {"block": "pll_loop_filter", "port": "CP"}]},
            {"net": "VCTRL", "pins": [{"block": "pll_loop_filter", "port": "VCTRL"}, {"block": "pll_vco_ring5", "port": "VCTRL"}]},
            {"net": "VCOCLK", "pins": [
                {"block": "pll_vco_ring5", "port": "CLK"}, {"block": "pll_divider_intN", "port": "CLK"},
                {"block": "pll_clk_buf", "port": "CLKIN"},
            ]},
        ]
        out = hv_routing.plan_top_full_hv_routes(connectivity, block_reports, origins, drawn_bboxes)
        by_net = {e["net"]: e for e in out}
        self.assertEqual(by_net["VDD"]["layer_role"], "metal6")
        self.assertEqual(by_net["VDD"]["width_um"], 1.6)
        self.assertEqual(by_net["CP"]["layer_role"], "metal6")
        self.assertEqual(by_net["VCTRL"]["layer_role"], "metal6")
        self.assertEqual(by_net["FBCLK"]["layer_role"], "metal5")
        self.assertEqual(by_net["VCOCLK"]["layer_role"], "metal5")
        self.assertEqual(by_net["GND"]["layer_role"], "metal5")
        lf_gnd_leg = next(
            l for l in by_net["GND"]["legs"]
            if l["to_pin"] == {"block": "pll_loop_filter", "port": "GND"}
        )
        self.assertEqual(lf_gnd_leg["waypoints_um"][-1][2], "metal3")


if __name__ == "__main__":
    unittest.main()
