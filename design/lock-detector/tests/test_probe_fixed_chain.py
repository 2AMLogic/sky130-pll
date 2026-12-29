"""Controls for the DR-020 local probe: widths and cycle-aware capture."""
import contextlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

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
        self.assertIsNone(out["w_rel_s"])
        self.assertEqual(out["capture"]["outcome"], "missing_previous_pulse")
        self.assertFalse(out["capture"]["rel_high_at_input_rise"])

    def test_acquisition_must_arrive_before_the_next_input_rise(self):
        for rise in (190, 194):
            with self.subTest(rise=rise):
                out, ok = run([(159.5, 195.56), (199.55, 227.55)], acq=[(rise, 222)])
                self.assertFalse(ok)
                self.assertEqual(out["status"], "width_absent")
                self.assertIsNone(out["w_acq_s"])
                self.assertAlmostEqual(out["w_rel_s"], 9.5e-9, delta=1e-12)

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


class ProbeCommand(unittest.TestCase):
    def test_nonpositive_release_stages_rejected_before_simulation(self):
        for stages in ("0", "-1"):
            with self.subTest(stages=stages), mock.patch.object(P.subprocess, "run") as simulate:
                with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as error:
                    P.main(["ss", "125", "1.62", "--rel-stages", stages])
                self.assertEqual(error.exception.code, 2)
                simulate.assert_not_called()

    def replay(self, code, reason="no_requested_measurements"):
        """A local klt result with one input rise and two measurable delays."""
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "waveform.json"
            path.write_text(json.dumps({
                "variables": [{"name": name} for name in ("time", "v(in)", "v(acq)", "v(rel)")],
                "points": [[0, 0, 0, 0], [149e-9, 0, 0, 0], [151e-9, 1.8, 0, 0],
                           [153e-9, 1.8, 0, 0], [155e-9, 1.8, 1.8, 0], [159e-9, 1.8, 1.8, 0],
                           [161e-9, 1.8, 1.8, 1.8], [200e-9, 1.8, 1.8, 1.8]],
            }))
            corner = {"status": "pass", "process": "ss", "temperature_c": 125,
                      "artifacts": {"waveform": str(path)}}
            report = {"corners": [corner], "coverage": {"nothing_checked": True,
                                                       "nothing_checked_reasons": [reason]}}
            child = subprocess.CompletedProcess(["klt"], code, json.dumps(report), "")
            with mock.patch.object(P.subprocess, "run", return_value=child), \
                    contextlib.redirect_stdout(io.StringIO()) as output:
                result = P.main(["ss", "125", "1.62"])
            return result, json.loads(output.getvalue())

    def test_single_rise_measured_on_success_or_waveform_only_exit(self):
        for code in (0, 4):
            with self.subTest(code=code):
                result, fields = self.replay(code)
                self.assertEqual(result, 0)
                self.assertAlmostEqual(fields["w_acq_s"], 4e-9, delta=1e-12)
                self.assertAlmostEqual(fields["w_rel_s"], 10e-9, delta=1e-12)

    def test_failed_simulator_cannot_supply_widths(self):
        for code, reason in [(1, "no_requested_measurements"), (4, "other")]:
            with self.subTest(code=code, reason=reason):
                result, fields = self.replay(code, reason)
                self.assertEqual(result, 1)
                self.assertEqual(fields["status"], "sim_failed")
                self.assertIn(f"klt sim exited {code}", fields["reason"])
                self.assertIsNone(fields["w_acq_s"])
                self.assertIsNone(fields["w_rel_s"])


if __name__ == "__main__":
    unittest.main()
