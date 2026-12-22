"""Synthetic waveform regressions for the LOCK calibration reducer."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from harness import locktiming as L, locktiming_cal as C, locktiming_cli as cli
from test_locktiming import manifest
from test_locktiming_cli import wave_json


def calibration_manifest():
    m = manifest()
    m["windows"].update(enable_s=2e-9, window_start_s=45e-9, window_stop_s=105e-9)
    me = m["measurement"]
    for tap in ("acq", "rel"):
        me[tap].update(input="ref", tap=f"ref_{tap}", input_edge="rising", tap_edge="rising")
    me["tick"]["signal"] = me["raw"]["signal"] = "ref"
    me["startup"]["signal"] = "resetb"
    me["calibration"] = dict(launch="cal", mode="cal_mode", clocks={"acq": "cal_acq", "rel": "cal_rel"},
                             arms={"ref": "ref", "fb": "fbclk"}, taps=16,
                             sample_start_s=8e-9, code_read_s=44e-9)
    return m


def load_fixture(m, work):
    mp, deck = work / "candidate.json", work / "candidate.spice"
    mp.write_text(json.dumps(m))
    deck.write_text("VDD vdd 0 @VDD@\n")
    return cli.load_candidate(f"{mp}={deck}")


def calibration_point(m, second_widths=None):
    t = [i * 1e-9 for i in range(110)]

    def trace(predicate):
        return dict(t=t, v=[1.8 * predicate(i) for i in range(len(t))])

    waves = {node: trace(lambda i: False) for node in cli.required_traces(m)}
    for node, at in (("resetb", 3), ("cal", 11), ("cal_acq", 13), ("cal_rel", 17)):
        waves[node] = trace(lambda i: i >= at)
    waves["cal_mode"] = trace(lambda i: i < 22)
    for arm, pin in m["measurement"]["calibration"]["arms"].items():
        waves[pin] = trace(lambda i: (i - 10) % 40 < 12)
        for tap, width in (("acq", 2), ("rel", 6)):
            out = f"{arm}_{tap}"
            last = (second_widths or {}).get(out, width)
            starts = (10 + width, 50 + width, 90 + last)
            waves[out] = trace(lambda i: any(start <= i < start + 12 for start in starts))
            for node in C.bank_nodes(arm, tap, 16)[:width]:
                waves[node] = trace(lambda i: i >= 17)
    return dict(coord=dict(process="tt", temp_c=27, vdd_v=1.8),
                waveforms=waves, sim_ok=True, reason=None)


class CalibrationReducer(unittest.TestCase):
    def test_every_tap_and_invalid_sample(self):
        for reached in range(16):
            code = C.thermometer([1.8] * reached + [0.] * (15 - reached), 1.8)
            self.assertEqual(code["tap"], reached)
            self.assertEqual(code["saturated"], reached in (0, 15))
        for bad in ([1.8, 0, 1.8], [1.8, .9, 0]):
            self.assertIsNone(C.thermometer(bad, 1.8)["tap"])

    def test_requested_traces_cover_both_banks_and_outputs(self):
        names = cli.required_traces(calibration_manifest())
        self.assertEqual(len(names), 71)
        for arm in ("ref", "fb"):
            for tap in ("acq", "rel"):
                self.assertIn(f"{arm}_{tap}", names)
                self.assertIn(f"cal_{tap}", names)
                for i in range(1, 16):
                    self.assertIn(f"x{arm}.q{tap}{i}", names)

    def test_candidate_requires_both_normal_arms_on_distinct_inputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            for arms in ({"ref": "ref"}, {"fb": "fbclk"}, {"ref": "ref", "fb": "REF"}):
                m = calibration_manifest()
                m["measurement"]["calibration"]["arms"] = arms
                with self.subTest(arms=arms), self.assertRaisesRegex(cli.RunnerError, "arms"):
                    load_fixture(m, Path(tmp))

    def test_batch_readback_pairs_normal_edges_with_uppercase_manifest_nodes(self):
        m = calibration_manifest()
        point = calibration_point(m)
        spec = m["measurement"]["calibration"]
        spec.update(launch="CAL", mode="CAL_MODE", clocks=dict(acq="CAL_ACQ", rel="CAL_REL"),
                    arms=dict(ref="REF", fb="FBCLK"))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "waveform.json"
            path.write_text(json.dumps(wave_json(point["waveforms"])))
            point["waveforms"] = cli.read_waves(path, cli.required_traces(m))
        row = C.reduce_row(m, point)
        self.assertEqual(row["status"], L.OK, row["error"])
        self.assertAlmostEqual(row["calibration"]["intervals_s"]["rel"] * 1e9, 6)
        fb = row["calibration"]["outputs"]["fb_acq"]
        self.assertEqual(fb["tap"], 2)
        self.assertEqual([round(w * 1e9, 3) for w in fb["rising_widths_s"]], [2, 2])

    def test_release_widths_use_the_release_threshold_on_both_traces(self):
        m = calibration_manifest()
        m["measurement"]["rel"]["threshold_v"] = 1.5
        point = calibration_point(m)
        point["waveforms"]["fb_rel"]["v"][96:103] = [i * 0.3 for i in range(7)]
        row = C.reduce_row(m, point)
        self.assertEqual(row["status"], L.OK, row["error"])
        widths = row["calibration"]["outputs"]["fb_rel"]["rising_widths_s"]
        self.assertEqual([round(w * 1e9, 3) for w in widths], [6, 11.167])
        self.assertEqual(C.grade_candidate(m, [row])["verdicts"]["w_rel"], L.MISS)

    def test_final_output_at_window_stop_is_included(self):
        m = calibration_manifest()
        point = calibration_point(m)
        wave = point["waveforms"]["fb_rel"]
        m["windows"]["window_stop_s"] = L.crossings(wave["t"], wave["v"], 0.9, "rising")[-1]
        row = C.reduce_row(m, point)
        self.assertEqual(row["status"], L.OK, row["error"])
        widths = row["calibration"]["outputs"]["fb_rel"]["rising_widths_s"]
        self.assertEqual([round(w * 1e9, 3) for w in widths], [6, 6])

        # Move the first output onto the second input. The first input now has no output.
        wave["v"][56:68] = [0.] * 12
        wave["v"][90] = 1.8
        row = C.reduce_row(m, point)
        self.assertEqual(row["status"], L.MALFORMED)
        self.assertIn("fb_rel", row["error"])

    def test_second_edge_on_either_arm_contributes_to_the_phase_verdicts(self):
        m = calibration_manifest()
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
        m = calibration_manifest()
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
                self.assertIn(message, row["error"])
                empty = L.empty_row(point["coord"], L.MALFORMED, row["error"])
                self.assertEqual(row, dict(empty, reason=point["reason"]))

    def test_resume_grades_saved_edges_and_records_missing_evidence(self):
        m = calibration_manifest()
        m["measurement"]["rel"]["threshold_v"] = 1.5
        point = calibration_point(m)
        point["waveforms"]["fb_rel"]["v"][96:103] = [i * 0.3 for i in range(7)]
        valid = C.reduce_row(m, point)
        old = C.reduce_row(m, dict(point, coord=dict(process="fs", temp_c=27, vdd_v=1.8)))
        for out in old["calibration"]["outputs"].values():
            out.pop("threshold_v", None)
        old["calibration"]["outputs"]["fb_rel"]["rising_widths_s"] = [6e-9, 9.5e-9]
        stale = dict(valid, coord=dict(process="ff", temp_c=27, vdd_v=1.8),
                     status="MALFORMED", error="invalid thermometer code at readout")
        legacy = dict(L.reduce_point(m, point), coord=dict(point["coord"], process="ss"), reason=None)
        self.assertEqual(legacy["status"], L.OK)
        self.assertNotIn("calibration", legacy)
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            cand = load_fixture(m, work)
            rows = [valid, stale, legacy, old]
            points = [L.coord_key(r["coord"]) for r in rows]
            group, = cli.plan([cand], points)
            saved = work / "groups" / "group.json"
            saved.parent.mkdir()
            record = {"group": group["key"], "job": {"failure": None}, "rows": rows}
            saved.write_text(json.dumps(record))
            original_bytes = saved.read_bytes()
            run = cli.execute([cand], points, klt="", runner=None, work=work, groups_dir=saved.parent,
                              resume=True, store=cli.GroupStore(), log=lambda _: None)
            self.assertEqual(saved.read_bytes(), original_bytes)
        candidate, = run["candidates"]
        self.assertEqual(candidate["result"]["verdicts"]["w_rel"], "MISS")
        saved_valid, malformed, missing, incompatible = candidate["rows"]
        self.assertEqual(saved_valid, valid)
        self.assertEqual(malformed["error"], stale["error"])
        for row, original, message in ((malformed, stale, "thermometer"), (missing, legacy, "missing calibration"),
                                       (incompatible, old, "threshold")):
            self.assertEqual(row, dict(L.empty_row(original["coord"], L.MALFORMED, row["error"]), reason=None))
            self.assertIn(message, row["error"])
            self.assertIn({"coord": list(L.coord_key(original["coord"])), "status": L.MALFORMED},
                          candidate["result"]["failed"])
