#!/usr/bin/env python3
"""Unit tests for the `measure.quadrature` reducer and `sweep.per_point` tables (issue #422).

Synthetic waveforms with a known offset/duty -- no PDK, ngspice or xschem.
"""

from __future__ import annotations

from dataclasses import replace
import json
import shlex
import sys
import tempfile
import unittest
from pathlib import Path

SIM_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SIM_DIR))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from harness import cli, corners, measure, records_guard, report_measure  # noqa: E402
from harness.corners import PvtPoint
from harness import runner
from harness.runner import PointResult
from test_harness import _render_record  # noqa: E402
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

    def test_doubled_quad_node_fails_in_open_loop(self):
        # CLK90 at twice CLK's frequency puts two rising edges in every
        # complete CLK cycle. The open-loop reducer used to take the first and
        # skip the rest. Use all three DR-010 benches with a 90-degree first lag.
        for mhz in (25, 50, 100):
            with self.subTest(mhz=mhz):
                path = SIM_DIR / f"vco-2x-iq-{mhz}mhz" / "testbench" / "tb.json"
                spec = measure.MeasureSpec.from_manifest(json.loads(path.read_text()))
                self.assertFalse(spec.require_lock)
                freq_hz = mhz * 1e6
                waves = {"duration_s": spec.tran_stop_s, "step_s": STEP}
                t, ref = square_wave(freq_hz=freq_hz, **waves)
                _, q2 = square_wave(freq_hz=2 * freq_hz, t0_s=0.25 / freq_hz, **waves)
                result = measure.measure_trace(t, ref, spec, 1.8, extra={"clk90": q2}).quad
                self.assertTrue(result.freq_in_band)
                self.assertEqual(result.grade, "FAIL")
                self.assertIn("expected exactly one CLK90 rising edge", " ".join(result.reasons))

    def test_stopped_quad_node_fails_in_open_loop(self):
        # CLK90 held low from 550 ns: the settled CLK cycles after that carry
        # no CLK90 edge. The open-loop reducer used to skip them and grade the
        # paired remainder PASS (PR #882 review).
        spec = _spec(window_deg=54, target_freq_hz=F)
        t, ref, q = _waves(90.0)
        q = [0.0 if ti >= 550e-9 else v for ti, v in zip(t, q)]
        m = measure.measure_trace(t, ref, spec, 1.8, extra={"clk90": q})
        self.assertEqual(m.quad.grade, "FAIL")
        self.assertTrue(any("exactly one" in r for r in m.quad.reasons), m.quad.reasons)
        # The paired cycles are still reported as data; they cannot pass.
        self.assertIsNotNone(m.quad.offset_mean_deg)
        self.assertLess(m.quad.n_cycles, m.quad.n_complete_cycles)

    def test_every_complete_cycle_paired_still_passes_in_open_loop(self):
        spec = _spec(window_deg=54, target_freq_hz=F)
        t, ref, q = _waves(92.0)
        m = measure.measure_trace(t, ref, spec, 1.8, extra={"clk90": q})
        self.assertEqual(m.quad.grade, "PASS", m.quad.reasons)
        self.assertEqual(m.quad.n_cycles, m.quad.n_complete_cycles)

    def test_both_outputs_stopping_before_the_end_fail_but_keep_their_rate(self):
        spec = _spec(window_deg=72, target_freq_hz=F)
        t, ref, q = _waves(90.0)
        ref = [v if x < 550e-9 else 0.0 for x, v in zip(t, ref)]
        q = [v if x < 550e-9 else 0.0 for x, v in zip(t, q)]
        r = measure.measure_quadrature(t, ref, q, spec, 1.8)
        self.assertEqual((r.n_cycles, r.grade), (r.n_complete_cycles, "FAIL"))
        self.assertAlmostEqual(r.freq_hz, F, delta=F * 1e-3)
        self.assertTrue(r.freq_in_band)
        self.assertIn("v(clk) is not continuous", r.reasons[0])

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


class GradedRowSelectionTests(unittest.TestCase):
    """The graded row is chosen by CLK frequency before its quadrature is read."""

    def _bench(self, mhz=100):
        path = SIM_DIR / f"vco-2x-iq-{mhz}mhz" / "testbench" / "tb.json"
        spec = measure.MeasureSpec.from_manifest(json.loads(path.read_text()))
        return spec, {"duration_s": spec.tran_stop_s, "step_s": STEP}

    def _render(self, frequencies, *, alternate_lag=False):
        spec, waves = self._bench()
        measurements = []
        for clk_hz, clk90_hz in frequencies:
            times, clk = square_wave(freq_hz=clk_hz or 100e6, **waves)
            if not clk_hz:
                clk = [0.0] * len(times)
            if alternate_lag and clk_hz == 100e6:
                # Use integer sample indices on the 50 ps grid for exact
                # 10 ns CLK periods and alternating 0.5 ns / 4.5 ns lags.
                clk = [1.8 if i % 200 < 100 else 0.0 for i in range(len(times))]
                # Half of each 14 ns / 6 ns CLK90 period is high.
                clk90 = [1.8 if 10 <= i % 400 < 150 or 290 <= i % 400 < 350 else 0.0
                         for i in range(len(times))]
            elif clk90_hz:
                _, clk90 = square_wave(freq_hz=clk90_hz, t0_s=2.5e-9, **waves)
            else:
                clk90 = [0.0] * len(times)
            measurements.append(measure.measure_trace(times, clk, spec, 1.8, extra={"clk90": clk90}))
        result = PointResult(PvtPoint("tt", 27, 1.8), True, "synthetic traces", tuple(measurements))
        lines = []
        report_measure._render_quadrature_tables(lines.append, [result], spec)
        return "\n".join(lines)

    def test_each_paired_offset_must_fit_the_window_even_when_the_mean_passes(self):
        bracket = [(95e6, 95e6), (100e6, 100e6), (106e6, 106e6)]
        for alternate, tally in ((False, 1), (True, 0)):
            with self.subTest(alternate=alternate):
                text = self._render(bracket, alternate_lag=alternate)
                swept, graded = text.split("**Graded point per PVT point**")
                self.assertIn("| 0.8346 | 100 MHz |", graded)
                self.assertIn(f"Quadrature tally: {tally}/1 PVT points pass", graded)
                if alternate:
                    self.assertIn("91.8 [18.0..162.0]", swept)
                    self.assertIn("| 91.8 | 50.0% | 50.0% | **FAIL** |", graded)
                    self.assertIn("outside 90 +/- 54 deg", graded)
                else:
                    self.assertIn("| 50.0% | 50.0% | PASS |", graded)

    def test_one_reference_edge_cannot_establish_a_period(self):
        spec, waves = self._bench()
        times, clk = square_wave(freq_hz=100e6, t0_s=795e-9, **waves)
        _, clk90 = square_wave(freq_hz=100e6, t0_s=797.5e-9, **waves)
        m = measure.measure_trace(times, clk, replace(spec, min_edges=1), 1.8,
                                  extra={"clk90": clk90})
        self.assertIsNone(m.quad.freq_hz)
        self.assertEqual(m.quad.grade, "FAIL")
        self.assertEqual(m.quad.n_complete_cycles, 0)

    def test_unmeasured_phase_at_the_nearest_clk_is_a_quadrature_failure(self):
        for clk90_hz, duty, reason in (
            (0, "-", "v(clk90) has 0"),
            (200e6, "50.0%", "exactly one CLK90 rising edge"),
        ):
            with self.subTest(clk90_hz=clk90_hz):
                text = self._render([(95e6, 95e6), (100e6, clk90_hz), (106e6, 106e6)])
                swept, graded = text.split("**Graded point per PVT point**")
                self.assertNotIn("no oscillation", swept)
                self.assertEqual(swept.count("| yes | PASS |"), 2)
                cells = f"| 0.8346 | 100 MHz | - | 50.0% | {duty} |"
                self.assertIn(f"{cells} yes | FAIL |", swept)
                self.assertIn(f"{cells} **FAIL** |", graded)
                self.assertIn(reason, graded)
                self.assertIn("Quadrature tally: 0/1 PVT points pass", graded)

    def test_too_few_clk_edges_give_no_frequency_to_select_by(self):
        spec, waves = self._bench()
        late = []
        for t0 in (0.0, 2.5e-9):
            times, v = square_wave(freq_hz=100e6, t0_s=t0, **waves)
            late.append([y if x >= 778e-9 else 0.0 for x, y in zip(times, v)])
        m = measure.measure_trace(times, late[0], spec, 1.8, extra={"clk90": late[1]})
        self.assertFalse(m.oscillating)
        self.assertIsNone(m.quad.freq_hz)
        self.assertEqual(m.quad.grade, "FAIL")

    def test_incomplete_dumps_cannot_promote_a_passing_neighbour(self):
        for failure in ("missing", "invalid encoding", "read error"):
            with self.subTest(failure=failure):
                self._check_incomplete_dump(failure)

    def test_corrupt_dumps_cannot_promote_a_passing_neighbour(self):
        # Both corruptions used to look like a measured dead CLK. Repeat the
        # nonfinite case on all three graded manifest configurations.
        for mhz, failure in ((25, "nan"), (50, "nan"), (100, "nan"), (100, "sparse")):
            with self.subTest(mhz=mhz, failure=failure):
                self._check_incomplete_dump(failure, mhz=mhz, reason_contains="incomplete evidence")

    def test_truncating_one_row_cannot_hide_an_extra_clk90_edge(self):
        for middle, detail, tally in (
            ("valid", "| 0.8346 | 100 MHz |", 1),
            ("extra edge", "38 of 39 complete CLK cycles pair", 0),
            ("truncated pair", "incomplete bracket", 0),
        ):
            with self.subTest(middle=middle):
                _, _, _, graded = self._reduce_dump_bracket(middle, paired=True)
                self.assertIn(detail, graded)
                self.assertIn(f"Quadrature tally: {tally}/1 PVT points pass", graded)

    def _check_incomplete_dump(self, failure, *, mhz=100, reason_contains=None):
        spec, result, swept, graded = self._reduce_dump_bracket(failure, mhz)
        self.assertFalse(result.passed)
        self.assertEqual(len(result.measurements), 1)
        self.assertEqual(swept.count("| yes | PASS |"), 1)
        self.assertEqual(swept.count("| not measured |"), 2)
        self.assertNotIn("no oscillation", swept)
        prefix = f"{result.point.corner_id}-"
        resolved = spec.resolved(prefix)
        names = measure.waveform_names(resolved, prefix)
        self.assertIn(names[1], graded)
        missing = ", ".join(measure._fmt_sweep_v(sp.value) for sp in resolved.sweep[1:])
        self.assertIn(f"VCTRL {missing} V not measured", graded)
        self.assertIn("Quadrature tally: 0/1 PVT points pass", graded)
        if reason_contains is not None:
            self.assertIn(reason_contains, result.reason)

    def _reduce_dump_bracket(self, middle, mhz=100, *, paired=False):
        spec, waves = self._bench(mhz)
        point = PvtPoint("tt", 27, 1.8)
        prefix = f"{point.corner_id}-"
        names = measure.waveform_names(spec.resolved(prefix), prefix)
        with tempfile.TemporaryDirectory() as tmp:
            for i, (name, scale) in enumerate(zip(names, (0.95, 1.0, 1.06))):
                path = Path(tmp) / name
                hz = mhz * 1e6 * scale
                times, clk = square_wave(freq_hz=hz, **waves)
                _, clk90 = square_wave(freq_hz=hz, t0_s=0.25 / hz, **waves)
                if i == 1:
                    if middle == "missing":
                        continue
                    if middle == "invalid encoding":
                        path.write_bytes(b"\xff")
                        continue
                    if middle == "read error":
                        path.mkdir()
                        continue
                    if middle == "nan":
                        clk = [float("nan")] * len(times)
                    if middle == "flat":
                        clk = [0.0] * len(times)
                if paired:
                    rows = [f"{x:.8e} {a:.8e} {x:.8e} {b:.8e} {x:.8e} 0"
                            for x, a, b in zip(times, clk, clk90)]
                    if i == 1 and middle in ("extra edge", "truncated pair"):
                        # One extra CLK90 pulse during its low half-cycle.
                        # Removing the CLK2X pair leaves the pulse in column 4.
                        glitch = round(608.5e-9 / STEP)
                        fields = rows[glitch].split()
                        fields[3] = "1.8"
                        if middle == "truncated pair":
                            fields = fields[:-2]
                        rows[glitch] = " ".join(fields)
                else:
                    rows = [f"{x:.8e} {a:.8e} {b:.8e} 0" for x, a, b in zip(times, clk, clk90)]
                if i == 1 and middle == "sparse":
                    rows = [rows[0], rows[-1]]
                path.write_text("\n".join(rows) + "\n")
            ms, passed, reason = runner._reduce_measurements(spec, 1.8, Path(tmp), prefix)
        result = PointResult(point, passed, reason, ms)
        text = _render_record(
            slug=f"vco-2x-iq-{mhz}mhz", claim="synthetic bracket",
            spec_rows_line="DR-010", points=[point], results=[result],
            methodology_note="synthetic traces", analysis="transient", spec=spec,
        )
        quadrature = text.split("**CLK/CLK90 quadrature**", 1)[1]
        swept, graded = quadrature.split("**Graded point per PVT point**", 1)
        return spec, result, swept, graded

    def test_sampled_clocks_preserve_the_frequency_selection(self):
        for middle, selected, dead in (("valid", "0.8346", 0), ("flat", "0.8286", 1)):
            with self.subTest(middle=middle):
                _, result, swept, graded = self._reduce_dump_bracket(middle)
                self.assertTrue(result.passed, result.reason)
                self.assertEqual(len(result.measurements), 3)
                self.assertEqual(swept.count("no oscillation"), dead)
                self.assertIn(f"| {selected} |", graded)
                self.assertIn("Quadrature tally: 1/1 PVT points pass", graded)

    def test_a_dead_clk_row_is_still_no_oscillation_and_cannot_be_graded(self):
        text = self._render([(0, 0), (100e6, 100e6), (106e6, 106e6)])
        self.assertEqual(text.count("no oscillation"), 1)
        self.assertIn("Quadrature tally: 1/1 PVT points pass", text)


if __name__ == "__main__":
    unittest.main()
