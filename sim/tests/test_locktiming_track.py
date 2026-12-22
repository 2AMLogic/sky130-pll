"""PDK-free connectivity checks for the reference-calibrated delay line."""
import sys
import unittest
from pathlib import Path

TIMING = Path(__file__).resolve().parents[2] / "design/lock-detector/timing"
sys.path.insert(0, str(TIMING))

import gen_phase_track as track  # noqa: E402


class TrackingTopology(unittest.TestCase):
    def test_each_thermometer_code_selects_its_tap(self):
        cells = track.instances()
        for window in track.SAMPLE_OFFSETS:
            for reached in range(track.TAPS):
                with self.subTest(window=window, reached=reached):
                    selected = {f"tap{i}": (i, 0) for i in range(track.TAPS)}
                    code = {}
                    for _, cell, pins in cells:
                        if cell == "dfrtp_1" and pins[0] == f"CAL_{window}":
                            _, data, reset, q = pins
                            self.assertEqual(reset, "RSTB")
                            code[q] = int(data.removeprefix("tap")) <= reached
                        if cell == "mux2_1" and pins[2] in code:
                            a, b, select, output = pins
                            index, depth = selected[b if code[select] else a]
                            selected[output] = (index, depth + 1)
                    self.assertEqual(selected[window], (reached, 4))

    def test_calibration_and_measurement_share_delay_line(self):
        cells = track.instances()
        self.assertEqual(cells[0], ("XINPUT", "mux2_1", ("IN", "CAL", "CAL_MODE", "tap0")))
        line = {pins[-1]: pins[0] for _, cell, pins in cells if cell == "buf_4"}
        for tap in range(1, track.TAPS):
            node = f"tap{tap}"
            for _ in range(track.STAGES_PER_TAP):
                node = line[node]
            self.assertEqual(node, f"tap{tap - 1}")


if __name__ == "__main__":
    unittest.main()
