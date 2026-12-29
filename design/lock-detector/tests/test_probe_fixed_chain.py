"""Controls for the DR-020 local probe: widths and cycle-aware capture."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "timing"))
import probe_fixed_chain as P  # noqa: E402

PROBE = {"input": "in", "input_edge": "rising", "tap_edge": "rising", "threshold_v": 0.9}
MANIFEST = {"measurement": {"acq": {**PROBE, "tap": "acq"}, "rel": {**PROBE, "tap": "rel"}},
            "windows": {"enable_s": 20e-9, "settle_s": 60e-9, "window_start_s": 100e-9,
                        "window_stop_s": 230e-9}}
INPUT = [(150, 177.9), (190, 217.9)]  # 40 ns period, 27.9 ns high


def pulses(spans, stop_ns=230):
    """Ideal 0/1.8 V pulses (times in ns) with 0.1 ns edges centred on the span ends."""
    t, v = [0.0], [0.0]
    for up, down in spans:
        t += [up - 0.05, up + 0.05, down - 0.05, down + 0.05]
        v += [0.0, 1.8, 1.8, 0.0]
    pts = [(x, y) for x, y in zip(t, v) if x < stop_ns] + [(stop_ns, 0.0)]
    return {"t": [x * 1e-9 for x, _ in pts], "v": [y for _, y in pts]}


def run(rel, acq=((154, 182),)):
    point = {"sim_ok": True, "waveforms": {"in": pulses(INPUT), "acq": pulses(acq),
                                           "rel": pulses(rel)}}
    return P.measure(MANIFEST, point, 40e-9)


class Probe(unittest.TestCase):
    def test_previous_cycle_high_is_reported_with_widths(self):
        out, ok = run([(159.5, 195.56), (199.55, 227.55)])
        self.assertTrue(ok)
        self.assertAlmostEqual(out["w_rel_s"], 9.5e-9, delta=1e-12)
        self.assertEqual(out["capture"]["outcome"], "previous_cycle_high")
        self.assertTrue(out["capture"]["rel_high_at_input_rise"])

    def test_low_at_capture(self):
        out, ok = run([(159.5, 187), (199.5, 227)])
        self.assertTrue(ok)
        self.assertEqual(out["capture"]["outcome"], "low_at_capture")

    def test_missing_first_pulse_is_not_reported_as_high(self):
        out, ok = run([(199.55, 227.55)])
        self.assertFalse(ok)
        self.assertEqual(out["capture"]["outcome"], "missing_previous_pulse")
        self.assertFalse(out["capture"]["rel_high_at_input_rise"])

    def test_merged_pulses_are_a_failure(self):
        out, ok = run([(159.5, 227)])
        self.assertFalse(ok)
        self.assertEqual(out["capture"]["outcome"], "missing_current_pulse")

    def test_absent_width_fails(self):
        out, ok = run([(159.5, 195.56), (199.55, 227.55)], acq=())
        self.assertFalse(ok)
        self.assertEqual(out["status"], "width_absent")
        self.assertIsNone(out["w_acq_s"])
        self.assertIsNotNone(out["w_rel_s"])


if __name__ == "__main__":
    unittest.main()
