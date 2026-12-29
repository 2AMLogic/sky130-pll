"""Pins the DR-020 / DESIGN.md `buf_4`-source estimate to its committed inputs."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "timing"))
import estimate_buf4_source as E  # noqa: E402


class Buf4SourceEstimate(unittest.TestCase):
    def test_documented_stage_counts_and_widths(self):
        m = E.model()
        self.assertEqual(E.stage_counts(m, "acq")[0], list(range(25, 39)))
        self.assertEqual(E.stage_counts(m, "rel")[0], list(range(91, 96)))
        _, taps, widths = E.predict(m["ff"], "rel", 95)
        self.assertEqual(taps, [11, 12])
        self.assertAlmostEqual(widths["fb"][1], 5.147, places=3)


if __name__ == "__main__":
    unittest.main()
