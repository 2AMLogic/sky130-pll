#!/usr/bin/env python3
"""
Guard: the record counts quoted in `characterization-report.json`'s `summary`
prose must equal the Scan summary of the committed `measurements/report.md`.

The hash pins (`content_hash`) move mechanically on every re-pin, but the
`summary` sentence is hand-written, so nothing tied it to the report it
attests (issue #791). This test fails, rather than skips, when either side's
pattern is absent or when the three counts disagree.
"""

import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ATTESTATION = ROOT / "signoff" / "evidence" / "characterization-report.json"
REPORT = ROOT / "measurements" / "report.md"

SUMMARY_RE = re.compile(
    r"scanned (\d+) records, of which (\d+) are current and (\d+) superseded"
)
REPORT_RES = (
    re.compile(r"^- Evidence records scanned: (\d+)\s*$", re.M),
    re.compile(r"^- Current \(non-superseded\): (\d+)\s*$", re.M),
    re.compile(r"^- Superseded \(.*\): (\d+)\s*$", re.M),
)


class CharacterizationSummaryCountsTests(unittest.TestCase):
    def test_summary_counts_match_report_scan_summary(self):
        summary = json.loads(ATTESTATION.read_text(encoding="utf-8")).get("summary", "")
        m = SUMMARY_RE.search(summary)
        self.assertIsNotNone(
            m, f"count sentence not found in {ATTESTATION.name} summary"
        )
        prose = tuple(int(g) for g in m.groups())

        text = REPORT.read_text(encoding="utf-8")
        report = []
        for rx in REPORT_RES:
            hit = rx.search(text)
            self.assertIsNotNone(hit, f"pattern {rx.pattern!r} not found in {REPORT.name}")
            report.append(int(hit.group(1)))

        self.assertEqual(
            prose,
            tuple(report),
            "summary prose (scanned, current, superseded) differs from "
            "measurements/report.md Scan summary; re-pin the prose",
        )


if __name__ == "__main__":
    unittest.main()
