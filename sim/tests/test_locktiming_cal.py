"""PDK-free integration checks on the loaded calibration source decks."""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "sim"), str(ROOT / "design/lock-detector/timing")]
import gen_phase_cal as cal
import gen_phase_track as track
from harness import locktiming_cli as cli

CAMPAIGN = ROOT / "sim/lockdet-timing/cal"


class CalibrationProbe(unittest.TestCase):
    def test_generated_decks_use_only_detector_inputs_and_real_clock_loads(self):
        index = json.loads((CAMPAIGN / "manifest.json").read_text())
        for cid, files in index["candidates"].items():
            with self.subTest(candidate=cid):
                manifest = CAMPAIGN / files["manifest"]
                netlist = CAMPAIGN / files["netlist"]
                candidate = cli.load_candidate(f"{manifest}={netlist}")
                body = candidate["netlist"]
                for key in ("netlist_sha256", "manifest_sha256"):
                    self.assertEqual(candidate[key], files[key])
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

                names = cli.required_traces(candidate["manifest"])
                self.assertEqual(len(names), 71)
                for arm in cal.ARMS:
                    for tap in ("acq", "rel"):
                        self.assertIn(f"{arm}_{tap}", names)
                        self.assertIn(f"cal_{tap}", names)
                        for i in range(1, 16):
                            self.assertIn(f"x{arm}.q{tap}{i}", names)
