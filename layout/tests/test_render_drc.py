"""PLL records report the current DRC result and cite the measured pre-fix run."""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.test_support import load_module  # noqa: E402

LAYOUT_DIR = REPO_ROOT / "layout"
render = load_module(
    "render_pll_record_drc", LAYOUT_DIR / "bin/render-pll-record.py", register=False
)
RECORD = LAYOUT_DIR / "pll/reports/20260924-041509-c53e7c4"
ARCHIVE = "../20260821-080803-b0c10bd/drc.json"


def drc_lines(count: int, drc: dict) -> tuple[str, str]:
    plan = json.loads((RECORD / "plan.json").read_text())
    group = next(
        group
        for block in plan["blocks"]
        for group in block["groups"]
        if group["kind"] == "mos_array" and group["params"]["l_um"] == 0.15
    )
    group["count"] = count
    build = json.loads((RECORD / "build.json").read_text())
    cells = json.loads((RECORD / "cells.top.json").read_text())
    cards = render.read_cards((RECORD / "route-spot-check/reference.spice").read_text())
    checks, _ = render._build_checks(RECORD, plan, cards, cells, drc)

    lines = []
    render._render_verdict(lines.append, checks, all(ok for _, ok, _ in checks))
    render._render_layout_is_not(lines.append, build, drc)
    checklist = next(line for line in lines if "violation_count=" in line)
    summary = next(line for line in lines if "DRC-clean.**" in line)
    return checklist, summary


class DrcRecord(unittest.TestCase):
    def test_current_result_and_archive_are_independent_of_device_count(self):
        clean = json.loads((RECORD / "drc.json").read_text())
        failing = {"status": "violations", "violation_count": 3, "rule_counts": {"poly.width.1": 3}}
        for drc, checkbox, verdict in (
            (clean, "[x]", "DRC-clean"),
            (failing, "[ ]", "Not DRC-clean"),
        ):
            with self.subTest(status=drc["status"]):
                checklist, summary = drc_lines(6, drc)
                self.assertEqual((checklist, summary), drc_lines(19, drc))
                self.assertTrue(checklist.startswith(f"- {checkbox} "))
                self.assertIn(f"status={drc['status']}", checklist)
                self.assertIn(f"violation_count={drc['violation_count']}", checklist)
                self.assertIn(f"rule_counts={drc['rule_counts']}", checklist)
                self.assertIn(f"**{verdict}.** {drc['violation_count']} violations", summary)
                self.assertIn(f"]({ARCHIVE})", checklist + summary)
                self.assertNotRegex(checklist + summary, r"\b\d+ `li1\.space\.1` violations")

        archived = json.loads((RECORD / ARCHIVE).read_text())
        self.assertEqual(archived["rule_counts"]["li1.space.1"], 52)

    def test_nonzero_count_fails_even_with_clean_status(self):
        drc = {"status": "clean", "violation_count": 1, "rule_counts": {}}
        checklist, summary = drc_lines(6, drc)
        self.assertTrue(checklist.startswith("- [ ] "))
        self.assertIn("**Not DRC-clean.** 1 violation on the shipped layout", summary)


if __name__ == "__main__":
    unittest.main()
