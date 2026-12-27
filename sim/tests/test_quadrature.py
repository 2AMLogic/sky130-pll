#!/usr/bin/env python3
"""Unit tests for the `measure.quadrature` reducer and `sweep.per_point` tables (issue #422).

Synthetic waveforms with a known offset/duty -- no PDK, ngspice or xschem.
"""

from __future__ import annotations

from dataclasses import replace
import json
import shlex
import sys
import unittest
from pathlib import Path

SIM_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SIM_DIR))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from harness import cli, corners, measure, records_guard, report_measure  # noqa: E402
from harness.corners import PvtPoint
from harness.runner import PointResult
from test_measure import square_wave  # noqa: E402

F = 25e6
STEP = 50e-12


def _spec(**quad):
    manifest = {
        "measure": {
            "node": "clk",
            "tran_step": "50p",
            "tran_stop": "800n",
            "settle_from": "200n",
            "extra_nodes": ["clk90"],
            "require_oscillation": False,
            "quadrature": {"ref": "clk", "quad": "clk90", **quad},
            "sweep": {
                "source": "V2",
                "quantity": "VCTRL",
                "values": [0.7, 0.71],
                "per_point": {"tt_27c_1.80v": [0.7123, 0.7183]},
            },
        }
    }
    return measure.MeasureSpec.from_manifest(manifest)


def _waves(lag_deg, duty_q=0.5):
    t, ref = square_wave(freq_hz=F, duration_s=800e-9, step_s=STEP)
    # quad lags ref by lag_deg of the period
    _, q = square_wave(
        freq_hz=F, duty=duty_q, duration_s=800e-9, step_s=STEP, t0_s=lag_deg / 360.0 / F
    )
    return t, ref, q


class QuadratureTests(unittest.TestCase):
    def test_offset_and_duty_are_measured_from_edges(self):
        spec = _spec(window_deg=72, target_freq_hz=F)
        t, ref, q = _waves(95.0)
        m = measure.measure_trace(t, ref, spec, 1.8, extra={"clk90": q})
        self.assertAlmostEqual(m.quad.offset_mean_deg, 95.0, delta=0.5)
        self.assertAlmostEqual(m.quad.duty_ref, 0.5, delta=0.01)
        self.assertEqual(m.quad.grade, "PASS")
        self.assertTrue(m.quad.freq_in_band)

    def test_offset_outside_window_is_a_recorded_miss_not_a_harness_failure(self):
        spec = _spec(window_deg=10)
        t, ref, q = _waves(120.0)
        m = measure.measure_trace(t, ref, spec, 1.8, extra={"clk90": q})
        self.assertEqual(m.quad.grade, "FAIL")
        self.assertTrue(m.passed)  # grading is reported, never a harness gate
        self.assertIn("outside 90 +/- 10 deg", m.quad.reasons[0])

    def test_duty_bound_applies_to_the_quad_node_too(self):
        spec = _spec(window_deg=72)
        t, ref, q = _waves(90.0, duty_q=0.60)
        m = measure.measure_trace(t, ref, spec, 1.8, extra={"clk90": q})
        self.assertEqual(m.quad.grade, "FAIL")
        self.assertTrue(any("v(clk90) duty" in r for r in m.quad.reasons))

    def test_wrong_frequency_is_not_in_band(self):
        spec = _spec(target_freq_hz=50e6)
        t, ref, q = _waves(90.0)
        m = measure.measure_trace(t, ref, spec, 1.8, extra={"clk90": q})
        self.assertFalse(m.quad.freq_in_band)
        self.assertEqual(m.quad.grade, "FAIL")

    def test_summary_states_the_graded_frequency_limit(self):
        """The record's criteria are rendered from `summary` (issue #859)."""
        summary = _spec(target_freq_hz=F, freq_tolerance=0.1).quadrature.summary
        self.assertIn("post-lock mean v(clk) frequency 25 MHz +/- 10%", summary)
        self.assertNotIn("frequency", _spec().quadrature.summary)

    def test_dead_quad_node_fails_rather_than_dropping(self):
        spec = _spec()
        t, ref, _ = _waves(90.0)
        m = measure.measure_trace(t, ref, spec, 1.8, extra={"clk90": [0.0] * len(t)})
        self.assertEqual(m.quad.grade, "FAIL")
        self.assertIsNone(m.quad.offset_mean_deg)

    def test_quad_nodes_are_dumped(self):
        spec = _spec()
        self.assertEqual(spec.dump_nodes[:2], ("clk", "clk90"))


class ClosedLoopQuadratureTests(unittest.TestCase):
    """A locked CLK alone cannot pass the loaded two-output interface."""

    def setUp(self):
        self.spec = replace(_spec(window_deg=81, target_freq_hz=F), sweep=(),
                            lock=measure.LockSpec(F, 0.05, 4, 4), require_lock=True)

    def test_locked_clk_with_bad_clk90_duty_fails_the_point(self):
        t, clk, q = _waves(90, duty_q=0.60)
        m = measure.measure_trace(t, clk, self.spec, 1.8, extra={"clk90": q})
        self.assertTrue(m.locked)
        passed, reason = measure.aggregate([m], self.spec)
        self.assertFalse(passed)
        self.assertIn("v(clk90) duty", reason)

    def test_missing_quad_cycle_cannot_pass_on_average(self):
        t, clk, q = _waves(90)
        for i, ti in enumerate(t):
            if 450e-9 <= ti < 490e-9:
                q[i] = 0
        m = measure.measure_trace(t, clk, self.spec, 1.8, extra={"clk90": q})
        self.assertTrue(m.locked)
        self.assertFalse(m.passed)
        self.assertIn("exactly one", m.note)

    def test_only_post_lock_cycles_contribute(self):
        t, clk, q = _waves(90)
        # Slow acquisition with a dead Q output before 480 ns.
        for i, ti in enumerate(t):
            if ti < 480e-9:
                clk[i] = 1.8 if (ti % 80e-9) < 40e-9 else 0
                q[i] = 0
        m = measure.measure_trace(t, clk, self.spec, 1.8, extra={"clk90": q})
        self.assertTrue(m.passed, m.note)
        self.assertGreater(m.lock_time_s, 440e-9)
        self.assertAlmostEqual(m.quad.freq_hz / F, 1.0, delta=0.01)
        self.assertAlmostEqual(m.quad.offset_mean_deg, 90, delta=1)

    def test_both_outputs_stopping_early_is_loss_of_lock(self):
        t, clk, q = _waves(90)
        for i, ti in enumerate(t):
            if ti > 640e-9:
                clk[i] = q[i] = 0
        m = measure.measure_trace(t, clk, self.spec, 1.8, extra={"clk90": q})
        self.assertFalse(m.locked)
        self.assertFalse(m.passed)
        self.assertIn("final", m.note)

    def test_truncated_dump_is_incomplete_evidence_not_a_pass(self):
        t, clk, q = _waves(90)
        for i, ti in enumerate(t):
            if ti >= 724e-9:
                q[i] = 0
        self.assertFalse(measure.measure_trace(
            t, clk, self.spec, 1.8, extra={"clk90": q}).passed)
        n = sum(ti < 724e-9 for ti in t)
        with self.assertRaisesRegex(measure.MeasureError, "incomplete evidence"):
            measure.measure_trace(t[:n], clk[:n], self.spec, 1.8, extra={"clk90": q[:n]})

    def test_dump_missing_the_start_of_the_measurement_is_refused(self):
        t, clk, q = _waves(90)
        n = sum(ti < 300e-9 for ti in t)
        with self.assertRaisesRegex(measure.MeasureError, "incomplete evidence"):
            measure.measure_trace(t[n:], clk[n:], self.spec, 1.8, extra={"clk90": q[n:]})

    def test_dump_one_grid_step_short_is_still_complete(self):
        t, clk, q = _waves(90)
        m = measure.measure_trace(t[:-1], clk[:-1], self.spec, 1.8, extra={"clk90": q[:-1]})
        self.assertTrue(m.passed, m.note)

    def test_require_lock_does_not_change_the_measured_lock_status(self):
        t, clk, q = _waves(90)
        for i, ti in enumerate(t):
            if ti > 640e-9:
                clk[i] = q[i] = 0
        reporting = replace(self.spec, require_lock=False)
        for spec in (self.spec, reporting, replace(reporting, quadrature=None)):
            m = measure.measure_trace(t, clk, spec, 1.8, extra={"clk90": q})
            self.assertIs(m.locked, False, m.note)
            self.assertEqual(m.passed, not spec.require_lock)

    def test_require_lock_without_a_lock_block_is_refused(self):
        path = SIM_DIR / "pll-iq-25mhz" / "testbench" / "tb.json"
        manifest = json.loads(path.read_text())
        del manifest["measure"]["lock"]
        with self.assertRaisesRegex(measure.MeasureError, "require_lock"):
            measure.MeasureSpec.from_manifest(manifest)

    def test_documented_retries_cover_the_entire_superseded_row(self):
        # The rollup drops the whole named record, even for a one-temperature retry.
        guide = (SIM_DIR / "pll-iq-25mhz" / "README.md").read_text()
        commands = [
            line for line in guide.replace("\\\n", "").splitlines()
            if line.startswith("python3 sim/run_corners.py ") and "--supersedes" in line
        ]
        parser = cli.build_parser()
        valid = tuple(json.loads((SIM_DIR / "pdk.json").read_text())["process_corners"])
        retries = []
        for command in commands:
            args = parser.parse_args(shlex.split(command)[2:])
            retries.append((args.experiment, args.corners))
            with self.subTest(experiment=args.experiment, corner=args.corners):
                self.assertTrue(args.write)
                bench = SIM_DIR / args.experiment
                original = records_guard.parse_record(bench / "records" / f"{args.supersedes}.md")
                manifest = json.loads((bench / "testbench" / "tb.json").read_text())
                points = corners.build_matrix(
                    manifest,
                    valid,
                    corners_override=cli._parse_list(args.corners),
                    temps_override=cli._parse_list(args.temps, cast=float),
                    supply_tol_override=args.supply_tol,
                )
                self.assertEqual(len(points), 9)
                matrix = records_guard.pvt_matrix_key(
                    points=points,
                    manifest_has_supply=manifest.get("supply_pattern") is not None,
                    corner_note=manifest.get("corner_note"),
                    subset_reason=args.subset_reason,
                )
                self.assertEqual(matrix, original.matrix_key)
        self.assertCountEqual(retries, [
            ("pll-iq-25mhz", "ff"),
            ("pll-iq-50mhz", "fs"),
            ("pll-iq-50mhz", "tt"),
        ])

    def test_wrong_frequency_even_with_perfect_quadrature_fails(self):
        t, clk, q = _waves(90)
        spec = replace(self.spec, lock=measure.LockSpec(2 * F, 0.05, 4, 4))
        m = measure.measure_trace(t, clk, spec, 1.8, extra={"clk90": q})
        self.assertFalse(m.locked)
        self.assertFalse(m.passed)
        self.assertAlmostEqual(m.final_freq_hz / F, 1.0, delta=0.01)

    def test_record_preserves_an_unlocked_frequency_and_a_timeout_row(self):
        t, clk, q = _waves(90)
        spec = replace(self.spec, lock=measure.LockSpec(2 * F, 0.05, 4, 4))
        m = measure.measure_trace(t, clk, spec, 1.8, extra={"clk90": q})
        rows = [PointResult(PvtPoint("tt", 27, 1.8), False, m.note, (m,)),
                PointResult(PvtPoint("ss", 125, 1.62), False, "timed out")]
        lines = []
        report_measure._render_measured_points_table(lines.append, rows, spec)
        self.assertIn("CLK90 duty", lines[0])
        self.assertIn("FAIL | no | - | 25 MHz |", lines[2])
        self.assertIn("FAIL | - | - | - | - | - | - | timed out", lines[3])


class PerPointSweepTests(unittest.TestCase):
    def test_per_point_values_replace_the_default_sweep_for_that_corner_only(self):
        spec = _spec()
        hit = spec.resolved("tt_27c_1.80v-")
        miss = spec.resolved("ss_27c_1.80v-")
        self.assertEqual([p.value for p in hit.sweep], [0.7123, 0.7183])
        self.assertEqual([p.value for p in miss.sweep], [0.7, 0.71])
        self.assertEqual(hit.sweep[0].label, "VCTRL=0.7123V")

    def test_control_block_alters_the_per_point_values(self):
        spec = _spec()
        block = measure.build_control_block(spec, "tt_27c_1.80v-")
        self.assertIn("alter V2 0.7123", block)
        self.assertNotIn("alter V2 0.7 ", block)

    def test_length_mismatch_is_refused(self):
        with self.assertRaises(measure.MeasureError):
            measure.MeasureSpec.from_manifest({"measure": {
                "node": "clk", "tran_step": "50p", "tran_stop": "1n",
                "sweep": {"source": "V2", "values": [1, 2], "per_point": {"x": [1]}},
            }})


if __name__ == "__main__":
    unittest.main()
