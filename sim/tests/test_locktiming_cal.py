"""PDK-free checks on the loaded source decks and their measurement path."""
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "design/lock-detector/timing"))
import gen_phase_cal as cal
import gen_phase_track as track
from harness import locktiming as L, locktiming_cal as C, locktiming_cli as cli

CAMPAIGN = ROOT / "sim/lockdet-timing/cal"


def calibration_point(m, second_widths=None):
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
            out = f"{arm}_{tap}"
            last = (second_widths or {}).get(out, width)
            starts = (10 + width, 50 + width, 90 + last)
            waves[out] = trace(lambda i: any(start <= i < start + 12 for start in starts))
            for node in C.bank_nodes(arm, tap, 16)[:width]:
                waves[node] = trace(lambda i: i >= 17)
    return dict(coord=dict(process="tt", temp_c=27, vdd_v=1.8),
                waveforms=waves, sim_ok=True, reason=None)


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

    def test_row_pairs_normal_edges(self):
        m = cal.manifest(30)
        point = calibration_point(m)
        row = C.reduce_row(m, point)
        self.assertEqual(row["status"], "OK")
        self.assertAlmostEqual(row["calibration"]["intervals_s"]["rel"] * 1e9, 6)
        fb = row["calibration"]["outputs"]["fb_acq"]
        self.assertEqual(fb["tap"], 2)
        self.assertEqual([round(w * 1e9, 3) for w in fb["rising_widths_s"]], [2, 2])

    def test_second_edge_on_either_arm_contributes_to_the_phase_verdicts(self):
        m = cal.manifest(30)
        for output, width, misses in (
                ("fb_rel", 3, {"w_rel"}),
                ("ref_rel", 13, {"w_rel", "rel_ceiling_lt_12ns"}),
                ("fb_acq", 7, {"w_acq", "hysteresis_max_acq_lt_min_rel"}),
                ("ref_acq", 1, {"w_acq"})):
            with self.subTest(output=output, width_ns=width):
                row = C.reduce_row(m, calibration_point(m, {output: width}))
                self.assertEqual(row["status"], "OK", row["error"])
                verdicts = C.grade_candidate(m, [row])["verdicts"]
                for check in ("w_acq", "w_rel", "rel_ceiling_lt_12ns",
                              "hysteresis_max_acq_lt_min_rel"):
                    self.assertEqual(verdicts[check], "MISS" if check in misses else "INCONCLUSIVE")

    def test_rejected_calibration_keeps_the_diagnostic_and_clears_measurements(self):
        m = cal.manifest(30)
        for fault, message in (("clock", "cal_acq"), ("extra edge", "fb_acq"),
                               ("bubble", "invalid thermometer code")):
            with self.subTest(fault=fault):
                point = calibration_point(m)
                waves = point["waveforms"]
                if fault == "clock":
                    del waves["cal_acq"]
                elif fault == "extra edge":
                    waves["fb_acq"]["v"][72] = 1.8
                else:
                    waves["xfb.qacq4"] = waves["xfb.qacq1"]
                row = C.reduce_row(m, point)
                self.assertEqual(row["status"], "MALFORMED")
                self.assertIn(message, row["error"])
                self.assertNotIn("calibration", row)
                for field in ("w_acq_s", "w_rel_s", "tick_s", "raw_period_s", "startup_latency_s"):
                    self.assertIsNone(row[field], field)

    def test_resume_grades_saved_edges_and_clears_old_malformed_rows(self):
        base = CAMPAIGN / "candidates/cal-s25-d30"
        cand = cli.load_candidate(f"{base}.json={base}.spice")
        m = cand["manifest"]
        points = [("tt", 27, 1.8), ("ff", 27, 1.8)]
        valid = C.reduce_row(m, calibration_point(m, {"fb_rel": 3}))
        stale = dict(valid, coord=dict(process="ff", temp_c=27, vdd_v=1.8),
                     status="MALFORMED", error="invalid thermometer code at readout")
        group, = cli.plan([cand], points)
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            record = {"group": group["key"], "job": {"failure": None}, "rows": [valid, stale]}
            saved = work / "group.json"
            saved.write_text(json.dumps(record))
            run = cli.execute([cand], points, klt="", runner=None, work=work, groups_dir=work,
                              resume=True, store=cli.GroupStore(), log=lambda _: None)
            self.assertEqual(json.loads(saved.read_text()), record)
        candidate, = run["candidates"]
        self.assertEqual(candidate["result"]["verdicts"]["w_rel"], "MISS")
        self.assertEqual(candidate["rows"][0], valid)
        empty = L.empty_row(stale["coord"], L.MALFORMED, stale["error"])
        self.assertEqual(candidate["rows"][1], dict(empty, reason=None))
