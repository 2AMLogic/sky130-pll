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

from route_lever_tally import ROUTE_REASON_BUCKETS, route_stats  # noqa: E402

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


if __name__ == "__main__":
    unittest.main()
