"""Check the routed tally against the evidence used in the PLL record."""

import argparse
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[2]
LAYOUT_BIN = REPO_ROOT / "layout" / "bin"
for path in (REPO_ROOT, LAYOUT_BIN):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from pll_layout import build_plan
from route_lever_tally import (
    audit_multi_label_connectivity,
    declared_alias_nodes,
    merged_nodes,
    tally_row,
)

from scripts.test_support import load_module

render = load_module("render_pll_record", LAYOUT_BIN / "render-pll-record.py", register=False)


class SupplyStatusTests(unittest.TestCase):
    def setUp(self):
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        self.run_dir = Path(temp_dir.name)
        self.spot_dir = self.run_dir / "route-spot-check"
        self.spot_dir.mkdir()
        (self.spot_dir / "drc.json").write_text('{"violation_count": 0}')
        response = {
            "nets": [
                {"net": "AVDD", "status": "partial"},
                {"net": "VDD", "status": "unrouted"},
                {"net": "GND", "status": "routed"},
            ]
        }
        (self.spot_dir / "compose.vco.response.json").write_text(json.dumps(response))

    def test_uses_supply_names_from_the_routed_build(self):
        (self.run_dir / "build.json").write_text("{}")
        build = self.spot_dir / "build.json"
        build.write_text(json.dumps({"routing_levers": {"supply_nets": ["AVDD"]}}))
        row = tally_row(self.run_dir, "record", "supply plane", ["supply-plane"])
        self.assertEqual(row["supply_status"], {"vco": {"AVDD": "partial"}})
        self.assertEqual(
            row["evidence_sha256"]["route-spot-check/build.json"],
            hashlib.sha256(build.read_bytes()).hexdigest(),
        )

    def test_uses_default_rails_without_recorded_supply_names(self):
        for build in (None, {}, {"routing_levers": {"supply_nets": []}}):
            with self.subTest(build=build):
                if build is not None:
                    (self.spot_dir / "build.json").write_text(json.dumps(build))
                row = tally_row(self.run_dir, "record", "baseline", [])
                self.assertEqual(
                    row["supply_status"], {"vco": {"VDD": "unrouted", "GND": "routed"}}
                )


class MergedNodesTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.run_dir = Path(temp.name)
        self.spot_dir = self.run_dir / "route-spot-check"
        self.spot_dir.mkdir()
        for name in ("build.json", "drc.json", "extract.json"):
            (self.spot_dir / name).write_text("{}")

    def test_missing_netlist_is_optional_for_tally_but_required_for_record(self):
        row = tally_row(self.run_dir, "record", "", [])
        self.assertEqual(row["shorted_nodes"], 0)
        with self.assertRaises(FileNotFoundError):
            render._load_spot_check(self.run_dir)
        self.assertEqual(merged_nodes(self.spot_dir), [])

    def test_tally_and_spot_check_agree_on_unique_nodes(self):
        for netlist, expected in (
            ("R1 clk_out GND 1k\n", []),
            ("R1 z|n1 A_0|B|C 1k\nR2 A_0|B|C z|n1 2k\n", ["A_0|B|C", "z|n1"]),
        ):
            with self.subTest(netlist=netlist):
                (self.spot_dir / "pll_top.spice").write_text(netlist)
                self.assertEqual(merged_nodes(self.spot_dir), expected)
                spot = render._load_spot_check(self.run_dir)
                self.assertEqual(spot["merged_nodes"], expected)
                row = tally_row(self.run_dir, "record", "", [])
                self.assertEqual(row["shorted_nodes"], len(expected))
                _, ok, detail = render._check_levers_final_row(
                    self.run_dir, [row], "record"
                )
                self.assertTrue(ok, detail)
                row["shorted_nodes"] += 1
                _, ok, detail = render._check_levers_final_row(
                    self.run_dir, [row], "record"
                )
                self.assertFalse(ok)
                self.assertIn("shorted_nodes", detail)

    def test_declared_aliases_are_separated_from_drawn_shorts(self):
        build = {
            "expected_label_aliases": [
                ["A", "NSEL0"],
                ["A", "NSEL4"],
                ["CLK", "CLKIN", "VCOCLK"],
                ["DIV", "FBCLK", "Q"],
                ["GND", "VGND"],
                ["VDD", "VPWR"],
            ]
        }
        (self.spot_dir / "build.json").write_text(json.dumps(build))
        (self.spot_dir / "pll_top.spice").write_text(
            "M1 VDD|VPWR A|NSEL0 GND|VGND GND|VGND nfet\n"
            "M2 DIV|FBCLK|Q CLK|CLKIN|VCOCLK GND|VGND GND|VGND nfet\n"
        )
        self.assertEqual(merged_nodes(self.spot_dir), [])
        self.assertEqual(
            declared_alias_nodes(self.spot_dir),
            ["A|NSEL0", "CLK|CLKIN|VCOCLK", "DIV|FBCLK|Q", "GND|VGND", "VDD|VPWR"],
        )
        row = tally_row(self.run_dir, "record", "", [])
        self.assertEqual(row["shorted_nodes"], 0)
        # Real shorts mixing two distinct schematic nets are still caught.
        (self.spot_dir / "pll_top.spice").write_text(
            "M1 VDD|VPWR A|NSEL0|NSEL4 GND|VDD|VGND CLK|VCOCLK|VDD|VPWR nfet\n"
        )
        self.assertEqual(
            merged_nodes(self.spot_dir),
            ["A|NSEL0|NSEL4", "CLK|VCOCLK|VDD|VPWR", "GND|VDD|VGND"],
        )
        self.assertEqual(declared_alias_nodes(self.spot_dir), ["VDD|VPWR"])

    def test_wrong_instance_short_is_not_detectable_by_name_alone(self):
        """Negative control (#812 review): the alias check is name-level only.

        XODD.A belongs on NSEL0 and XQINV0.A on Q0 (same inverter master). If
        both gates land on one `A|NSEL0` node, no extra label spelling appears,
        so the check classifies it as a declared alias. That is why the record
        calls these nodes name-level candidates, never verified connectivity.
        """
        (self.spot_dir / "build.json").write_text(
            json.dumps(
                {
                    "blocks": [],
                    "expected_label_aliases": [["A", "NSEL0"], ["VDD", "VPWR"], ["GND", "VGND"]],
                }
            )
        )
        (self.spot_dir / "pll_top.spice").write_text(
            "XODD A|NSEL0 VDD|VPWR GND|VGND inv\n"
            "XQINV0 A|NSEL0 VDD|VPWR GND|VGND inv\n"
        )
        self.assertEqual(declared_alias_nodes(self.spot_dir)[:1], ["A|NSEL0"])
        self.assertEqual(merged_nodes(self.spot_dir), [])
        self.assertEqual(tally_row(self.run_dir, "record", "", [])["shorted_nodes"], 0)
        (self.spot_dir / "compose.top.response.json").write_text('{"nets": []}')
        spot = render._load_spot_check(self.run_dir)
        lines: list[str] = []
        render._render_routing_spotcheck(lines.append, spot, {}, {}, {}, {}, self.run_dir)
        text = "\n".join(lines)
        self.assertIn("0 unexplained multi-label nodes", text)
        self.assertIn("name-level alias candidates", text)
        self.assertIn("`A|NSEL0`", text)
        self.assertIn("no group ownership result", text)
        self.assertNotIn("No drawn short", text)

    def test_same_mux_gate_on_other_data_input_is_within_group_ownership(self):
        plan = build_plan((REPO_ROOT / "design/top/netlist/top.spice").read_text())
        # The mux data pins each permit NFET gates. Its two XOR drivers
        # contribute the X label to the distinct DDEC1 and L1 nets.
        ref = (
            ".subckt sky130_fd_sc_hd__mux2_2 A0 A1 S VGND VNB VPB VPWR X\n"
            "X0 n0 A0 VGND VNB sky130_fd_pr__nfet_01v8\n"
            "X1 n1 A1 VGND VNB sky130_fd_pr__nfet_01v8\n.ends\n"
            ".subckt sky130_fd_sc_hd__xor2_2 A B VGND VNB VPB VPWR X\n.ends\n"
        )
        gate = {
            "name": "$75",
            "class": "nfet",
            "instance_path": [{"cell": "pll_divider_intN"}, {"cell": "divider_intN_XLDMUX1__mux2_2"}],
            "nets": {"g": "A0|DDEC1|X"},
        }
        for node in ("A0|DDEC1|X", "A1|L1|X"):
            with self.subTest(node=node):
                gate["nets"]["g"] = node
                (self.spot_dir / "extract.json").write_text(json.dumps({"devices": [gate]}))
                audit = audit_multi_label_connectivity(self.spot_dir, plan, ref)
                self.assertEqual(audit, {"passed": True, "audited_nodes": 1, "findings": []})

    def test_device_terminal_audit_catches_wrong_instance_and_wrong_terminal_shorts(self):
        plan = {
            "blocks": [
                {
                    "name": "divider_intN",
                    "groups": [
                        {
                            "id": "divider_intN_XODD",
                            "kind": "stdcell",
                            "params": {"cell": "inv"},
                            "members": [{"nets": ["NSEL0", "GND", "GND", "VDD", "VDD", "ODD"]}],
                        },
                        {
                            "id": "divider_intN_XQINV0",
                            "kind": "stdcell",
                            "params": {"cell": "inv"},
                            "members": [{"nets": ["Q0", "GND", "GND", "VDD", "VDD", "NQ0"]}],
                        },
                    ],
                }
            ],
            "top_wiring": [
                {"block": "divider_intN", "port": "NSEL0", "net": "NSEL0"},
                {"block": "divider_intN", "port": "VDD", "net": "VDD"},
                {"block": "divider_intN", "port": "GND", "net": "GND"},
            ],
        }
        ref_spice = (
            ".subckt inv A VGND VNB VPB VPWR Y\n"
            "X0 Y A VGND VNB sky130_fd_pr__nfet_01v8 w=0.65 l=0.15\n"
            "X1 Y A VPWR VPB sky130_fd_pr__pfet_01v8 w=1.0 l=0.15\n"
            ".ends\n"
        )
        (self.run_dir / "plan.json").write_text(json.dumps(plan))
        (self.spot_dir / "reference.spice").write_text(ref_spice)
        (self.spot_dir / "build.json").write_text(
            json.dumps({"expected_label_aliases": [["A", "NSEL0"], ["VDD", "VPWR"], ["GND", "VGND"]]})
        )
        clean_extract = {
            "devices": [
                {
                    "name": "$1",
                    "class": "nfet",
                    "nets": {"g": "A|NSEL0", "s": "GND|VGND", "d": "ODD", "b": "GND|VGND"},
                    "instance_path": [
                        {"cell": "pll_divider_intN__pll_divider_intN"},
                        {"cell": "divider_intN_XODD__inv"},
                    ],
                },
                {
                    "name": "$2",
                    "class": "pfet",
                    "nets": {"g": "A|NSEL0", "s": "VDD|VPWR", "d": "ODD", "b": "VDD|VPWR"},
                    "instance_path": [
                        {"cell": "pll_divider_intN__pll_divider_intN"},
                        {"cell": "divider_intN_XODD__inv"},
                    ],
                },
            ]
        }
        (self.spot_dir / "extract.json").write_text(json.dumps(clean_extract))
        clean_res = audit_multi_label_connectivity(self.spot_dir, plan, ref_spice)
        self.assertTrue(clean_res["passed"], clean_res)
        self.assertEqual(clean_res["audited_nodes"], 3)
        self.assertEqual(clean_res["findings"], [])

        wrong_inst_extract = {
            "devices": [
                *clean_extract["devices"],
                {
                    "name": "$3",
                    "class": "nfet",
                    "nets": {"g": "A|NSEL0", "s": "GND|VGND", "d": "NQ0", "b": "GND|VGND"},
                    "instance_path": [
                        {"cell": "pll_divider_intN__pll_divider_intN"},
                        {"cell": "divider_intN_XQINV0__inv"},
                    ],
                },
            ]
        }
        (self.spot_dir / "extract.json").write_text(json.dumps(wrong_inst_extract))
        bad_res = audit_multi_label_connectivity(self.spot_dir, plan, ref_spice)
        self.assertFalse(bad_res["passed"])
        self.assertTrue(
            any("divider_intN_XQINV0" in f["group"] and f["node"] == "A|NSEL0" for f in bad_res["findings"]),
            bad_res["findings"],
        )

        wrong_term_extract = {
            "devices": [
                {
                    "name": "$4",
                    "class": "nfet",
                    "nets": {"g": "VDD|VPWR", "s": "GND|VGND", "d": "ODD", "b": "GND|VGND"},
                    "instance_path": [
                        {"cell": "pll_divider_intN__pll_divider_intN"},
                        {"cell": "divider_intN_XODD__inv"},
                    ],
                }
            ]
        }
        (self.spot_dir / "extract.json").write_text(json.dumps(wrong_term_extract))
        bad_term = audit_multi_label_connectivity(self.spot_dir, plan, ref_spice)
        self.assertFalse(bad_term["passed"])
        self.assertTrue(
            any(f["node"] == "VDD|VPWR" and f["terminal"] == "g" for f in bad_term["findings"]),
            bad_term["findings"],
        )


class SupersedesTests(unittest.TestCase):
    oldest = "20260101-000000-abc1234"
    prior = "20260102-000000-abc1234"
    current = "20260103-000000-abc1234"

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        reports = root / "layout" / "pll" / "reports"
        reports.mkdir(parents=True)
        (reports / "LATEST").write_text(self.oldest + "\n")
        (reports.parent / "spec-rows.json").write_text('{"spec_rows": [18]}')
        self.args = argparse.Namespace(
            repo_root=root, out_dir=reports / self.current, record_id=self.current
        )

    def render_header(self):
        lines = []
        render._render_header(lines.append, self.args, "pll.spice")
        return [line for line in lines if "**Supersedes**" in line]

    def test_newest_tracked_prior_takes_precedence_over_latest(self):
        tracked = "\n".join(
            f"layout/pll/reports/{name}/record.md"
            for name in (self.prior, self.current, self.oldest)
        )
        with mock.patch.object(render, "run_git", return_value=tracked) as run_git:
            (line,) = self.render_header()
        run_git.assert_called_once_with(
            self.args.repo_root, "ls-files", "--", "layout/pll/reports"
        )
        self.assertIn(self.prior, line)

    def test_falls_back_to_latest_when_only_current_record_is_tracked(self):
        tracked = f"layout/pll/reports/{self.current}/record.md"
        with mock.patch.object(render, "run_git", return_value=tracked):
            (line,) = self.render_header()
        self.assertIn(self.oldest, line)

    def test_failed_git_lookup_propagates_even_with_latest(self):
        # A broken .git file makes Git fail regardless of any parent checkout.
        (self.args.repo_root / ".git").write_text("gitdir: missing\n")
        with self.assertRaises(subprocess.CalledProcessError):
            self.render_header()


if __name__ == "__main__":
    unittest.main()
