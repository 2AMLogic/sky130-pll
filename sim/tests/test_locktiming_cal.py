"""PDK-free checks on the loaded source decks and their measurement path."""
import hashlib
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "design/lock-detector/timing"))
import gen_phase_cal as cal
import gen_phase_track as track
from harness import locktiming_cal as C, locktiming_cli as cli

CAMPAIGN = ROOT / "sim/lockdet-timing/cal"


class CalibrationProbe(unittest.TestCase):
    def test_generated_decks_use_only_detector_inputs_and_real_clock_loads(self):
        index = json.loads((CAMPAIGN / "manifest.json").read_text())
        for cid, files in index["candidates"].items():
            with self.subTest(candidate=cid):
                body = (CAMPAIGN / files["netlist"]).read_text()
                for key in ("netlist", "manifest"):
                    data = (CAMPAIGN / files[key]).read_bytes()
                    self.assertEqual(hashlib.sha256(data).hexdigest(), files[key + "_sha256"])
                # Check sources throughout the deck, including nested subcircuits.
                sources = [line.split() for line in body.splitlines()
                           if line[:1].upper() in set("VIBEGHF")]
                self.assertCountEqual([s[1:3] for s in sources],
                                      [[n, "0"] for n in ("VDD", "RESETB", "REF", "FBCLK")])
                self.assertIn(cal.source(), body)
                self.assertIn(track.dut(), body)
                self.assertIn("XGEN REF RESETB CAL CAL_MODE CAL_ACQ CAL_REL VDD 0 phase_cal", body)
                for arm, pin in cal.ARMS.items():
                    self.assertIn(f"X{arm} {pin} CAL CAL_MODE CAL_ACQ CAL_REL RESETB "
                                  f"{arm}_acq {arm}_rel VDD 0 phase_win_trkcal", body)
                for tap in ("ACQ", "REL"):
                    clocks = [pins[0] for _, cell, pins in track.instances() if cell == "dfrtp_1"]
                    self.assertEqual(clocks.count("CAL_" + tap), 15)

    def test_every_tap_and_invalid_sample(self):
        for reached in range(16):
            code = C.thermometer([1.8] * reached + [0.] * (15 - reached), 1.8)
            self.assertEqual(code["tap"], reached)
            self.assertEqual(code["saturated"], reached in (0, 15))
        for bad in ([1.8, 0, 1.8], [1.8, .9, 0]):
            self.assertIsNone(C.thermometer(bad, 1.8)["tap"])

    def test_requested_traces_cover_both_banks_and_outputs(self):
        m = cal.manifest(30)
        names = cli.required_traces(m)
        self.assertEqual(len(names), 71)
        for arm in ("ref", "fb"):
            for tap in ("acq", "rel"):
                self.assertIn(f"{arm}_{tap}", names)
                self.assertIn(f"cal_{tap}", names)
                for i in range(1, 16):
                    self.assertIn(f"x{arm}.q{tap}{i}", names)

    def test_row_pairs_normal_edges_and_reports_a_missing_clock_or_extra_output(self):
        m = cal.manifest(30)
        t = [i * 1e-9 for i in range(110)]
        def trace(predicate):
            return dict(t=t, v=[1.8 * predicate(i) for i in range(len(t))])

        waves = {node: trace(lambda i: False) for node in cli.required_traces(m)}
        for node, at in (("resetb", 3), ("cal", 11), ("cal_acq", 13), ("cal_rel", 17)):
            waves[node] = trace(lambda i: i >= at)
        waves["cal_mode"] = trace(lambda i: i < 22)
        for arm, pin in cal.ARMS.items():
            waves[pin.lower()] = trace(lambda i: (i - 10) % 40 < 12)
            for tap, width in (("acq", 2), ("rel", 6)):
                waves[f"{arm}_{tap}"] = trace(lambda i: (i - 10 - width) % 40 < 12)
                for node in C.bank_nodes(arm, tap, 16)[:width]:
                    waves[node] = trace(lambda i: i >= 17)
        point = dict(coord=dict(process="tt", temp_c=27, vdd_v=1.8),
                     waveforms=waves, sim_ok=True, reason=None)
        row = C.reduce_row(m, point)
        self.assertEqual(row["status"], "OK")
        self.assertAlmostEqual(row["calibration"]["intervals_s"]["rel"] * 1e9, 6)
        fb = row["calibration"]["outputs"]["fb_acq"]
        self.assertEqual(fb["tap"], 2)
        self.assertEqual([round(w * 1e9, 3) for w in fb["rising_widths_s"]], [2, 2])
        waves["fb_acq"]["v"][72] = 1.8
        self.assertEqual(C.reduce_row(m, point)["status"], "MALFORMED")
        del waves["cal_acq"]
        self.assertIn("cal_acq", C.reduce_row(m, point)["error"])
