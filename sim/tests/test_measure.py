#!/usr/bin/env python3
"""Test trace-level reduction, grading and aggregation in `sim/harness/measure.py`.

Synthetic traces exercise the path from samples to measurement records.
`test_measure_waveform.py` covers the underlying waveform primitives and
`test_measure_spec.py` covers SPICE time literals, manifest parsing and stimulus.

    python3 -m unittest discover -s sim/tests -p 'test_measure.py'
"""

from __future__ import annotations

import dataclasses
import json
import math
import re
import sys
import unittest
from pathlib import Path

SIM_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SIM_DIR))

from harness import measure  # noqa: E402


def square_wave(
    *,
    freq_hz: float,
    duty: float = 0.5,
    duration_s: float,
    step_s: float,
    v_low: float = 0.0,
    v_high: float = 1.8,
    edge_s: float = 0.0,
    t0_s: float = 0.0,
):
    """A sampled square wave with (optionally) finite-slope edges.

    Returns (times, values). `edge_s` linearly ramps each transition so the
    trace looks like a real CMOS clock rather than an ideal step -- the
    threshold-crossing interpolation has to land in the middle of that ramp.
    """
    period = 1.0 / freq_hz
    high_s = duty * period
    times, values = [], []
    n = int(round(duration_s / step_s)) + 1
    for i in range(n):
        t = i * step_s
        if t < t0_s:
            times.append(t)
            values.append(v_low)
            continue
        phase = math.fmod(t - t0_s, period)
        if edge_s <= 0.0:
            v = v_high if phase < high_s else v_low
        elif phase < edge_s:
            v = v_low + (v_high - v_low) * (phase / edge_s)
        elif phase < high_s:
            v = v_high
        elif phase < high_s + edge_s:
            v = v_high - (v_high - v_low) * ((phase - high_s) / edge_s)
        else:
            v = v_low
        times.append(t)
        values.append(v)
    return times, values


def wave_from_periods(
    periods,
    *,
    step_s: float,
    edge_s: float,
    duty: float = 0.5,
    v_low: float = 0.0,
    v_high: float = 1.8,
    t0_s: float = 0.0,
):
    """A sampled trapezoidal clock whose k-th cycle has period `periods[k]`.

    The companion to `square_wave` for jitter work: instead of one fixed
    frequency it takes an explicit period sequence, so a trace can carry a
    *known* injected period modulation and the extractor can be checked
    against an analytically-computed answer rather than against itself.

    Each transition is a linear ramp of width `edge_s`, so the reducer's
    linear interpolation of the 50 % crossing recovers the injected edge time
    exactly (up to float rounding) instead of being quantized to `step_s`.
    The k-th rising edge's 50 % crossing sits at
    `t0_s + sum(periods[:k]) + edge_s / 2`, a constant offset that cancels out
    of every period difference.
    """
    starts, t = [], t0_s
    for p in periods:
        starts.append(t)
        t += p
    total_s = t
    times, values = [], []
    n = int(total_s / step_s) + 1
    k = 0
    for i in range(n):
        ti = i * step_s
        if ti < t0_s:
            times.append(ti)
            values.append(v_low)
            continue
        while k + 1 < len(starts) and ti >= starts[k + 1]:
            k += 1
        phase = ti - starts[k]
        period = periods[k]
        high_s = duty * period
        if phase < edge_s:
            v = v_low + (v_high - v_low) * (phase / edge_s)
        elif phase < high_s:
            v = v_high
        elif phase < high_s + edge_s:
            v = v_high - (v_high - v_low) * ((phase - high_s) / edge_s)
        else:
            v = v_low
        times.append(ti)
        values.append(v)
    return times, values


class MeasureTraceTests(unittest.TestCase):
    OSC_SPEC = measure.MeasureSpec(
        node="clk",
        tran_step="20p",
        tran_stop="200n",
        threshold_frac=0.5,
        hysteresis_frac=0.15,
        settle_from_s=50e-9,
        min_edges=5,
        timeout_s=600,
    )
    LOCK_SPEC = measure.MeasureSpec(
        node="clk",
        tran_step="200p",
        tran_stop="6u",
        threshold_frac=0.5,
        hysteresis_frac=0.15,
        settle_from_s=0.0,
        min_edges=50,
        timeout_s=600,
        lock=measure.LockSpec(
            target_hz=250e6, tolerance_frac=0.02, window_cycles=10, min_hold_cycles=20
        ),
        require_lock=True,
    )

    def test_oscillation_mode_reports_frequency_and_duty(self):
        times, values = square_wave(
            freq_hz=500e6, duty=0.45, duration_s=200e-9, step_s=20e-12
        )
        m = measure.measure_trace(times, values, self.OSC_SPEC, supply_v=1.8)
        self.assertTrue(m.oscillating)
        self.assertAlmostEqual(m.freq_hz, 500e6, delta=500e6 * 2e-3)
        self.assertAlmostEqual(m.duty_cycle, 0.45, delta=0.01)
        self.assertIsNone(m.locked)
        self.assertTrue(m.passed)

    def test_oscillation_mode_reports_a_dead_ring_explicitly(self):
        times = [i * 20e-12 for i in range(10001)]
        values = [1.8] * 10001
        m = measure.measure_trace(times, values, self.OSC_SPEC, supply_v=1.8)
        self.assertFalse(m.oscillating)
        self.assertIsNone(m.freq_hz)
        self.assertFalse(m.passed)
        self.assertIn("no oscillation", m.note)

    def test_lock_mode_on_a_locked_trace(self):
        times, values = square_wave(freq_hz=250e6, duration_s=2e-6, step_s=200e-12)
        m = measure.measure_trace(times, values, self.LOCK_SPEC, supply_v=1.8)
        self.assertTrue(m.locked)
        self.assertIsNotNone(m.lock_time_s)
        self.assertAlmostEqual(m.freq_hz, 250e6, delta=250e6 * 5e-3)
        self.assertTrue(m.passed)

    def test_lock_mode_never_reports_a_post_lock_frequency_when_it_did_not_lock(self):
        # A ring stuck 40 % below target for the whole window. The final
        # window's mean frequency is still a real number -- the point of this
        # test is that it must NOT be presented as `freq_hz` (the post-lock
        # output frequency), only as `final_freq_hz`, and that the note says
        # so in words.
        times, values = square_wave(freq_hz=150e6, duration_s=2e-6, step_s=200e-12)
        m = measure.measure_trace(times, values, self.LOCK_SPEC, supply_v=1.8)
        self.assertFalse(m.locked)
        self.assertIsNone(m.freq_hz)
        self.assertIsNone(m.lock_time_s)
        self.assertIsNotNone(m.final_freq_hz)
        self.assertAlmostEqual(m.final_freq_hz, 150e6, delta=150e6 * 5e-3)
        self.assertIn("no lock", m.note)
        self.assertFalse(m.passed)

    def test_threshold_tracks_the_supply_of_the_pvt_point(self):
        # At the 1.62 V corner a 0.9 V fixed threshold would still work, but a
        # trace that only swings to 1.62 V must be measured at 0.81 V.
        times, values = square_wave(
            freq_hz=500e6, duration_s=200e-9, step_s=20e-12, v_high=1.62
        )
        m = measure.measure_trace(times, values, self.OSC_SPEC, supply_v=1.62)
        self.assertTrue(m.oscillating)
        self.assertAlmostEqual(m.freq_hz, 500e6, delta=500e6 * 2e-3)


class LockPopulationStartTests(unittest.TestCase):
    """The lock detector's population starts at `settle_from`, so a rising
    edge *before* that instant can never be reported as the lock instant
    (issue #649).

    Every standalone-divider testbench holds RESETB low through a
    `pwl(0 0 5n 0 6n 1.8)` release, and FBCLK can show a start-up edge at
    the initial operating point, before that release. With the population
    admitted from time zero such an edge is a candidate lock edge: an archived
    sim/divider-n64 row (records/20260911-171337-fbf217b.md) read `locked at
    570.7 ps` -- before the testbench's own reset -- because a glitch edge
    followed by real 256 ns edges spans five cycles within the +/-2 % band.
    The six manifests therefore start the population at the release, and the
    synthetic trace here (that glitch edge, then clean N:1 output) pins the
    behaviour at three cutoffs.
    """

    DIVIDERS = (
        "divider", "divider-n4", "divider-n5", "divider-n20", "divider-n63", "divider-n64",
    )
    GLITCH_S = 570.7e-12
    FIRST_REAL_S = 268.5e-9
    PERIOD_S = 256e-9

    @classmethod
    def setUpClass(cls):
        cls.spec = measure.MeasureSpec.from_manifest(cls._manifest("divider-n64"))
        step_s = measure.parse_spice_time(cls.spec.tran_step)
        # Five dump steps per ramp: both samples bracketing a 50 % crossing
        # then sit on the ramp, so the interpolated edge is the injected one.
        edge_s = 5 * step_s
        n_real = int((cls.spec.tran_stop_s - cls.FIRST_REAL_S) // cls.PERIOD_S) + 1
        periods = [cls.FIRST_REAL_S - cls.GLITCH_S] + [cls.PERIOD_S] * n_real
        times, values = wave_from_periods(
            periods, step_s=step_s, edge_s=edge_s, t0_s=cls.GLITCH_S - edge_s / 2
        )
        n = int(round(cls.spec.tran_stop_s / step_s)) + 1
        cls.times, cls.values = times[:n], values[:n]

    @staticmethod
    def _manifest(slug: str) -> dict:
        return json.loads((SIM_DIR / slug / "testbench" / "tb.json").read_text())

    @staticmethod
    def _reset_release_s(slug: str, manifest: dict) -> float:
        """The instant the schematic's own RESETB pwl first reaches its final
        level -- the end of the release ramp."""
        text = (SIM_DIR / slug / "testbench" / manifest["schematic"]).read_text()
        pairs = re.search(r"pwl\(([^)]*)\)", text).group(1).split()
        points = [
            (measure.parse_spice_time(pairs[i]), float(pairs[i + 1]))
            for i in range(0, len(pairs), 2)
        ]
        return next(t for t, v in points if v == points[-1][1])

    def _lock_time(self, cutoff_s: float):
        m = measure.measure_trace(
            self.times, self.values, dataclasses.replace(self.spec, settle_from_s=cutoff_s),
            supply_v=1.8,
        )
        self.assertTrue(m.locked)
        return m.lock_time_s

    def test_every_divider_manifest_starts_its_population_at_the_reset_release(self):
        for slug in self.DIVIDERS:
            with self.subTest(slug=slug):
                tb = self._manifest(slug)
                self.assertEqual(tb["measure"]["settle_from"], "6n")
                spec = measure.MeasureSpec.from_manifest(tb)
                self.assertGreaterEqual(spec.settle_from_s, self._reset_release_s(slug, tb))
                self.assertIn("`settle_from`", tb["methodology_note"])
                self.assertIn("#649", tb["methodology_note"])

    def test_a_population_from_time_zero_reports_the_glitch_as_the_lock(self):
        # The archived row's failure, as the negative control: the glitch edge
        # opens a five-cycle window of 1291.93 ns against 1280 ns expected
        # (-0.92 %, in band) and every window after it is exact, so a
        # population admitted from time zero locks on the glitch.
        self.assertAlmostEqual(self._lock_time(0.0), 570.7e-12, delta=1e-15)

    def test_a_cutoff_at_the_reset_release_skips_the_glitch(self):
        self.assertAlmostEqual(self._lock_time(6e-9), 268.5e-9, delta=1e-15)

    def test_a_cutoff_past_the_first_real_edge_reports_the_next_one(self):
        self.assertAlmostEqual(self._lock_time(300e-9), 524.5e-9, delta=1e-15)

    def test_the_committed_manifest_locks_on_the_first_real_edge(self):
        m = measure.measure_trace(self.times, self.values, self.spec, supply_v=1.8)
        self.assertTrue(m.locked)
        self.assertAlmostEqual(m.lock_time_s, 268.5e-9, delta=1e-15)


class TransitionMeasureTraceTests(unittest.TestCase):
    """End-to-end through `measure_trace`: issue #186's transition figure,
    on both the free-running (no `lock` block) and post-lock branches."""

    EDGE_S = 300e-12
    OSC_SPEC = measure.MeasureSpec(
        node="clk",
        tran_step="20p",
        tran_stop="200n",
        threshold_frac=0.5,
        hysteresis_frac=0.15,
        settle_from_s=50e-9,
        min_edges=5,
        timeout_s=600,
        transition=measure.TransitionSpec(),
    )
    LOCK_SPEC = measure.MeasureSpec(
        node="clk",
        tran_step="200p",
        tran_stop="6u",
        threshold_frac=0.5,
        hysteresis_frac=0.15,
        settle_from_s=0.0,
        min_edges=50,
        timeout_s=600,
        lock=measure.LockSpec(
            target_hz=250e6, tolerance_frac=0.02, window_cycles=10, min_hold_cycles=20
        ),
        transition=measure.TransitionSpec(),
    )

    def test_free_running_mode_reports_rise_and_fall(self):
        times, values = square_wave(
            freq_hz=500e6, duration_s=200e-9, step_s=2e-12, edge_s=self.EDGE_S
        )
        m = measure.measure_trace(times, values, self.OSC_SPEC, supply_v=1.8)
        self.assertAlmostEqual(m.rise_time_s, 0.8 * self.EDGE_S, delta=self.EDGE_S * 0.05)
        self.assertAlmostEqual(m.fall_time_s, 0.8 * self.EDGE_S, delta=self.EDGE_S * 0.05)
        self.assertGreater(m.n_rise_edges, 0)
        self.assertGreater(m.n_fall_edges, 0)
        self.assertIn("transition time: rise", m.note)

    def test_locked_trace_reports_transition_from_the_post_lock_population(self):
        times, values = square_wave(
            freq_hz=250e6, duration_s=2e-6, step_s=100e-12, edge_s=self.EDGE_S
        )
        m = measure.measure_trace(times, values, self.LOCK_SPEC, supply_v=1.8)
        self.assertTrue(m.locked)
        self.assertAlmostEqual(m.rise_time_s, 0.8 * self.EDGE_S, delta=self.EDGE_S * 0.05)
        self.assertAlmostEqual(m.fall_time_s, 0.8 * self.EDGE_S, delta=self.EDGE_S * 0.05)
        self.assertIn("transition time: rise", m.note)

    def test_no_transition_block_leaves_the_measurement_unchanged(self):
        spec = measure.MeasureSpec(
            node="clk", tran_step="20p", tran_stop="200n", threshold_frac=0.5,
            hysteresis_frac=0.15, settle_from_s=50e-9, min_edges=5, timeout_s=600,
        )
        times, values = square_wave(
            freq_hz=500e6, duration_s=200e-9, step_s=2e-12, edge_s=self.EDGE_S
        )
        m = measure.measure_trace(times, values, spec, supply_v=1.8)
        self.assertIsNone(m.rise_time_s)
        self.assertIsNone(m.fall_time_s)
        self.assertEqual(m.n_rise_edges, 0)
        self.assertEqual(m.n_fall_edges, 0)
        self.assertNotIn("transition", m.note)

    def test_a_point_that_never_locked_reports_no_transition_time(self):
        # Consistent with jitter: a point with no post-lock population has
        # nothing for this figure to be measured over either.
        times, values = square_wave(
            freq_hz=150e6, duration_s=2e-6, step_s=200e-12, edge_s=self.EDGE_S
        )
        m = measure.measure_trace(times, values, self.LOCK_SPEC, supply_v=1.8)
        self.assertFalse(m.locked)
        self.assertIsNone(m.rise_time_s)
        self.assertIsNone(m.fall_time_s)


class JitterMeasureTraceTests(unittest.TestCase):
    """Check row-9 jitter end to end with a sampled trapezoidal trace.

    `test_measure_waveform.PeriodJitterTests` starts with edge times. Here
    `measure_trace` extracts the threshold crossings and uses the same
    interpolated edge list for jitter, frequency and duty.
    """

    T0 = 4e-9  # 250 MHz
    LOCK = measure.LockSpec(
        target_hz=250e6, tolerance_frac=0.05, window_cycles=10, min_hold_cycles=20
    )

    @classmethod
    def _spec(cls, jitter, *, lock=True, settle_s=0.0):
        return measure.MeasureSpec(
            node="clk",
            tran_step="100p",
            tran_stop="2u",
            threshold_frac=0.5,
            hysteresis_frac=0.15,
            settle_from_s=settle_s,
            min_edges=50,
            timeout_s=600,
            lock=cls.LOCK if lock else None,
            jitter=jitter,
        )

    @classmethod
    def _jittered_trace(cls, amplitude, n_cycles=400):
        periods = [
            cls.T0 * (1 + amplitude if k % 2 == 0 else 1 - amplitude)
            for k in range(n_cycles)
        ]
        return wave_from_periods(periods, step_s=100e-12, edge_s=800e-12)

    # A trace whose jitter *differs by two orders of magnitude* either side of
    # the lock instant: 200 acquisition cycles far off target (150 MHz, then a
    # step to 250 MHz -- an enormous cycle-to-cycle spread when the whole trace
    # is taken as one population) followed by 400 clean +/-0.5 % cycles. Every
    # other fixture here (`_jittered_trace`) carries the *same* modulation
    # before and after lock, which makes the pre-lock and post-lock windows
    # indistinguishable and so cannot pin which one `measure_trace` actually
    # used. This one can.
    CHIRP_AMPLITUDE = 0.005
    CHIRP_CYCLES = 200
    CHIRP_PERIOD_S = 1.0 / 150e6

    @classmethod
    def _chirp_then_clean_trace(cls, clean_cycles=400):
        a = cls.CHIRP_AMPLITUDE
        periods = [cls.CHIRP_PERIOD_S] * cls.CHIRP_CYCLES + [
            cls.T0 * (1 + a if k % 2 == 0 else 1 - a) for k in range(clean_cycles)
        ]
        # The 200th rising edge is the first one at the target frequency, and
        # is where `lock_time`'s sliding window first comes in band.
        t_lock_expected = cls.CHIRP_PERIOD_S * cls.CHIRP_CYCLES
        times, values = wave_from_periods(periods, step_s=100e-12, edge_s=800e-12)
        return times, values, t_lock_expected

    def test_a_locked_trace_reports_the_injected_period_modulation(self):
        times, values = self._jittered_trace(0.005)
        spec = self._spec(measure.JitterSpec(max_frac=0.01, min_cycles=20))
        m = measure.measure_trace(times, values, spec, supply_v=1.8)
        self.assertTrue(m.locked)
        # +/-0.5 % alternating periods: RMS/mean is 0.005 by construction.
        self.assertAlmostEqual(m.period_jitter_frac, 0.005, delta=1e-4)
        self.assertGreater(m.jitter_cycles, 300)
        self.assertIn("period jitter 0.500% RMS", m.note)
        self.assertNotIn("misses", m.note)
        passed, reason = measure.aggregate([m], spec)
        self.assertTrue(passed)

    def test_a_trace_over_the_stated_bound_is_flagged_and_fails_the_fold(self):
        times, values = self._jittered_trace(0.02)
        spec = self._spec(measure.JitterSpec(max_frac=0.01, min_cycles=20))
        m = measure.measure_trace(times, values, spec, supply_v=1.8)
        self.assertTrue(m.locked)
        self.assertAlmostEqual(m.period_jitter_frac, 0.02, delta=1e-4)
        self.assertIn("misses", m.note)
        passed, reason = measure.aggregate([m], spec)
        self.assertFalse(passed)
        self.assertIn("period-jitter bound of 1%", reason)

    def test_a_manifest_without_a_jitter_block_measures_no_jitter(self):
        # The whole feature is opt-in: an existing campaign's manifest is
        # unaffected, and nothing appears in its note.
        times, values = self._jittered_trace(0.02)
        spec = self._spec(None)
        m = measure.measure_trace(times, values, spec, supply_v=1.8)
        self.assertTrue(m.locked)
        self.assertIsNone(m.period_jitter_frac)
        self.assertIsNone(m.jitter_cycles)
        self.assertNotIn("jitter", m.note)

    def test_a_point_that_never_locked_is_attributed_no_jitter(self):
        # Row 9 is stated "in lock". A loop stuck 40 % low has a perfectly
        # computable cycle-to-cycle spread, and reporting it as this row's
        # quantity would be exactly the "present the last simulated value as
        # the measurement" failure the lock criterion already rules out.
        times, values = square_wave(freq_hz=150e6, duration_s=2e-6, step_s=200e-12)
        spec = self._spec(measure.JitterSpec(max_frac=0.01, min_cycles=20))
        m = measure.measure_trace(times, values, spec, supply_v=1.8)
        self.assertFalse(m.locked)
        self.assertIsNone(m.period_jitter_frac)
        self.assertIn("No period jitter is attributed", m.note)

    def test_too_small_a_post_lock_population_reports_no_number(self):
        times, values = self._jittered_trace(0.005)
        spec = self._spec(measure.JitterSpec(max_frac=0.01, min_cycles=5000))
        m = measure.measure_trace(times, values, spec, supply_v=1.8)
        self.assertTrue(m.locked)
        self.assertIsNone(m.period_jitter_frac)
        self.assertGreater(m.jitter_cycles, 300)
        self.assertIn("**not measured**", m.note)
        # Gating on a bound the campaign could not measure is not a PASS.
        passed, reason = measure.aggregate([m], spec)
        self.assertFalse(passed)
        self.assertIn("produced no jitter number", reason)

    def test_a_free_running_manifest_measures_from_settle_instead(self):
        # No `lock` block: the population starts at `settle_from`, the same
        # instant frequency and duty are already taken over.
        times, values = self._jittered_trace(0.01)
        spec = self._spec(measure.JitterSpec(min_cycles=20), lock=False)
        m = measure.measure_trace(times, values, spec, supply_v=1.8)
        self.assertIsNone(m.locked)
        self.assertAlmostEqual(m.period_jitter_frac, 0.01, delta=1e-4)
        self.assertIn("period jitter 1.000% RMS", m.note)

    def test_a_non_monotonic_population_is_declined_for_its_own_reason(self):
        # `period_jitter` declines for two distinct reasons -- too small a
        # population, and a population whose mean period is non-positive --
        # and the note must name the one that actually applied. Only a
        # non-monotonic edge list reaches the second (`edge_times` never
        # emits one), but when it is reached the population here is ample, so
        # blaming the population size would name the wrong cause.
        spec = self._spec(measure.JitterSpec(max_frac=0.01, min_cycles=2))
        frac, n_cycles, clause = measure._measure_jitter(
            [0.0, 4e-9, -8e-9, -4e-9], spec, t_from=None
        )
        self.assertIsNone(frac)
        self.assertEqual(n_cycles, 3)
        self.assertIn("non-positive mean period", clause)
        self.assertNotIn("fewer than", clause)

    def test_measure_trace_starts_the_locked_population_at_the_lock_instant(self):
        # The acceptance criterion for row 9 is that the population starts
        # *after the loop is in lock*, reusing `lock_time`'s instant. The
        # `test_measure_waveform.PeriodJitterTests` class checks the effect
        # of `t_from` on `period_jitter`. This test checks which instant
        # `measure_trace` passes for the record's row-9 figure.
        # It is written so that substituting any other plausible window
        # start -- `settle_from` (0 here), `None`, the start of the trace --
        # fails it: the acquisition transient's spread is >20x the post-lock
        # one, not a delta a tolerance could absorb.
        times, values, t_lock_expected = self._chirp_then_clean_trace()
        spec = self._spec(measure.JitterSpec(max_frac=0.01, min_cycles=20))
        m = measure.measure_trace(times, values, spec, supply_v=1.8)

        self.assertTrue(m.locked)
        self.assertAlmostEqual(m.lock_time_s, t_lock_expected, delta=self.T0)

        # What the whole trace would have reported, had the population started
        # at `settle_from`/the start of the trace instead of at `t_lock`.
        rising, _ = measure.edge_times(times, values, 0.9, 0.15 * 1.8)
        whole_trace, _ = measure.period_jitter(rising, t_from=spec.settle_from_s)
        self.assertGreater(whole_trace, 0.10)

        # What `measure_trace` actually reported: the post-lock amplitude.
        self.assertAlmostEqual(
            m.period_jitter_frac, self.CHIRP_AMPLITUDE, delta=1e-4
        )
        self.assertLess(m.period_jitter_frac, whole_trace / 20)
        self.assertEqual(m.jitter_cycles, len(rising) - 1 - self.CHIRP_CYCLES)
        self.assertIn("period jitter 0.500% RMS", m.note)
        self.assertNotIn("misses", m.note)
        passed, _ = measure.aggregate([m], spec)
        self.assertTrue(passed)

    def test_measure_trace_starts_the_free_running_population_at_settle(self):
        # The sibling of the test above for the no-`lock` branch: with a
        # non-zero `settle_from`, passing `None` (the whole trace) instead of
        # `settle` would drag the same acquisition transient into the
        # population. Both branches' window starts are therefore pinned, not
        # just the row-9 one.
        times, values, t_lock_expected = self._chirp_then_clean_trace()
        settle_s = t_lock_expected + 5e-9  # just inside the clean section
        spec = self._spec(
            measure.JitterSpec(max_frac=0.01, min_cycles=20),
            lock=False,
            settle_s=settle_s,
        )
        m = measure.measure_trace(times, values, spec, supply_v=1.8)

        self.assertIsNone(m.locked)
        rising, _ = measure.edge_times(times, values, 0.9, 0.15 * 1.8)
        whole_trace, _ = measure.period_jitter(rising)
        self.assertGreater(whole_trace, 0.10)

        self.assertAlmostEqual(
            m.period_jitter_frac, self.CHIRP_AMPLITUDE, delta=1e-4
        )
        self.assertLess(m.period_jitter_frac, whole_trace / 20)
        self.assertIn("period jitter 0.500% RMS", m.note)


class JitterAggregationTests(unittest.TestCase):
    """The row-9 pass/fail *fold* -- what a record's verdict column means when
    the manifest states a jitter bound."""

    @staticmethod
    def _m(label, *, frac, cycles=200, locked=True, oscillating=True):
        return measure.Measurement(
            label=label,
            oscillating=oscillating,
            freq_hz=250e6 if oscillating else None,
            duty_cycle=0.5 if oscillating else None,
            locked=locked,
            lock_time_s=1e-6 if locked else None,
            final_freq_hz=250e6 if oscillating else None,
            note="ok",
            passed=True,
            period_jitter_frac=frac,
            jitter_cycles=cycles,
        )

    @staticmethod
    def _spec(jitter):
        return measure.MeasureSpec(
            node="clk",
            tran_step="100p",
            tran_stop="2u",
            lock=measure.LockSpec(
                target_hz=250e6, tolerance_frac=0.05, window_cycles=10, min_hold_cycles=20
            ),
            jitter=jitter,
        )

    def test_every_point_inside_the_bound_passes(self):
        spec = self._spec(measure.JitterSpec(max_frac=0.01))
        passed, _ = measure.aggregate(
            [self._m(None, frac=0.004)], spec
        )
        self.assertTrue(passed)

    def test_a_point_outside_the_bound_fails_with_the_number_in_the_reason(self):
        spec = self._spec(measure.JitterSpec(max_frac=0.01))
        ms = [self._m("tt", frac=0.004), self._m("ss", frac=0.0173)]
        passed, reason = measure.aggregate(ms, spec)
        self.assertFalse(passed)
        self.assertIn("1/2 measurement(s) miss", reason)
        self.assertIn("ss: period jitter 1.730% RMS", reason)

    def test_a_report_only_manifest_records_the_miss_without_failing(self):
        # A characterization campaign may want row 9's number recorded
        # without the verdict column gating on it.
        spec = self._spec(measure.JitterSpec(max_frac=0.01, gate_on_bound=False))
        passed, _ = measure.aggregate([self._m(None, frac=0.05)], spec)
        self.assertTrue(passed)

    def test_a_manifest_that_states_no_bound_never_fails_on_jitter(self):
        spec = self._spec(measure.JitterSpec())
        passed, _ = measure.aggregate([self._m(None, frac=0.5)], spec)
        self.assertTrue(passed)

    def test_a_gated_bound_with_no_number_behind_it_fails(self):
        spec = self._spec(measure.JitterSpec(max_frac=0.01))
        passed, reason = measure.aggregate(
            [self._m("tt", frac=None, cycles=3)], spec
        )
        self.assertFalse(passed)
        self.assertIn("produced no jitter number", reason)
        self.assertIn("tt: 3 cycle(s)", reason)

    def test_a_point_that_never_locked_is_not_charged_for_missing_jitter(self):
        # Its own "no lock" record is the finding; failing it a second time
        # for the jitter number it could not have would double-count it. The
        # manifest's `require_lock` knob decides whether no-lock fails.
        spec = self._spec(measure.JitterSpec(max_frac=0.01))
        passed, _ = measure.aggregate(
            [self._m("ss", frac=None, cycles=0, locked=False)], spec
        )
        self.assertTrue(passed)

    def test_a_dead_point_is_not_charged_for_missing_jitter_either(self):
        spec = self._spec(measure.JitterSpec(max_frac=0.01))
        passed, _ = measure.aggregate(
            [self._m("ss", frac=None, cycles=0, locked=False, oscillating=False)], spec
        )
        self.assertTrue(passed)


def dc_with_ripple(
    *,
    dc_v: float,
    amp_v: float,
    freq_hz: float,
    duration_s: float,
    step_s: float,
    kick_until_s: float = 0.0,
    kick_v: float = 0.0,
):
    """A DC level plus a sinusoidal ripple of known amplitude, optionally
    preceded by a large start-up excursion (`kick_v` added before
    `kick_until_s`) -- the shape of a control node that slews to its lock
    value and then sits there, rippling at the reference rate."""
    times, values = [], []
    n = int(round(duration_s / step_s)) + 1
    for i in range(n):
        t = i * step_s
        v = dc_v + amp_v * math.sin(2 * math.pi * freq_hz * t)
        if t < kick_until_s:
            v += kick_v
        times.append(t)
        values.append(v)
    return times, values


class RippleMeasureTraceTests(unittest.TestCase):
    SPEC = measure.MeasureSpec(
        node="clk",
        tran_step="200p",
        tran_stop="3u",
        min_edges=50,
        timeout_s=600,
        lock=measure.LockSpec(
            target_hz=250e6, tolerance_frac=0.05, window_cycles=10, min_hold_cycles=20
        ),
        require_lock=False,
        ripple=measure.RippleSpec(nodes=("vdd", "vctrl"), window_s=1e-6),
    )

    def _extra(self, times):
        _t, vdd = dc_with_ripple(
            dc_v=1.8, amp_v=0.002, freq_hz=10e6, duration_s=3e-6, step_s=200e-12
        )
        _t, vctrl = dc_with_ripple(
            dc_v=1.1, amp_v=0.0005, freq_hz=10e6, duration_s=3e-6, step_s=200e-12,
            kick_until_s=0.5e-6, kick_v=-1.0,
        )
        self.assertEqual(len(vdd), len(times))
        return {"vdd": vdd, "vctrl": vctrl}

    def test_locked_trace_reports_in_lock_ripple_per_node(self):
        times, values = square_wave(freq_hz=250e6, duration_s=3e-6, step_s=200e-12)
        m = measure.measure_trace(
            times, values, self.SPEC, supply_v=1.8, extra=self._extra(times)
        )
        self.assertTrue(m.locked)
        self.assertEqual([r.node for r in m.ripple], ["vdd", "vctrl"])
        vdd, vctrl = m.ripple
        self.assertTrue(vdd.in_lock)
        self.assertAlmostEqual(vdd.t_from_s, 2e-6)
        self.assertAlmostEqual(vdd.t_to_s, 3e-6)
        self.assertAlmostEqual(vdd.pp, 0.004, delta=2e-5)
        # The -1 V start-up kick on vctrl is long gone by the window.
        self.assertAlmostEqual(vctrl.pp, 0.001, delta=1e-5)
        self.assertIn("(in lock)", m.note)
        self.assertIn("v(vdd) ripple 4", m.note)
        self.assertTrue(m.passed)

    def test_unlocked_trace_still_reports_ripple_but_says_it_is_not_in_lock(self):
        # Stuck 40 % low: never locks. The ripple is still what the node did,
        # but must be flagged as not ripple-in-lock evidence, and (with
        # require_lock false) the point still passes -- no lock is evidence.
        times, values = square_wave(freq_hz=150e6, duration_s=3e-6, step_s=200e-12)
        m = measure.measure_trace(
            times, values, self.SPEC, supply_v=1.8, extra=self._extra(times)
        )
        self.assertFalse(m.locked)
        self.assertTrue(all(r.in_lock is False for r in m.ripple))
        self.assertIn("NOT in lock", m.note)
        self.assertTrue(m.passed)

    def test_a_missing_ripple_node_is_an_error_not_a_zero(self):
        times, values = square_wave(freq_hz=250e6, duration_s=3e-6, step_s=200e-12)
        with self.assertRaises(measure.MeasureError):
            measure.measure_trace(
                times, values, self.SPEC, supply_v=1.8, extra={"vdd": values}
            )

    def test_no_ripple_block_leaves_the_measurement_unchanged(self):
        spec = measure.MeasureSpec(
            node="clk", tran_step="200p", tran_stop="3u", min_edges=50, timeout_s=600,
            lock=self.SPEC.lock,
        )
        times, values = square_wave(freq_hz=250e6, duration_s=3e-6, step_s=200e-12)
        m = measure.measure_trace(times, values, spec, supply_v=1.8)
        self.assertEqual(m.ripple, ())
        self.assertNotIn("ripple", m.note)


class AggregationPolicyTests(unittest.TestCase):
    """`aggregate` is the pass/fail *policy* -- what a record's verdict column
    actually means. It lives beside the arithmetic so it can be pinned without
    a simulator."""

    @staticmethod
    def _m(label, *, oscillating=True, passed=True, freq=500e6):
        return measure.Measurement(
            label=label,
            oscillating=oscillating,
            freq_hz=freq if oscillating else None,
            duty_cycle=0.5 if oscillating else None,
            locked=None,
            lock_time_s=None,
            final_freq_hz=freq if oscillating else None,
            note="ok" if oscillating else "no oscillation: 0 rising edge(s)",
            passed=passed,
        )

    SWEEP_SPEC = measure.MeasureSpec(
        node="clk",
        tran_step="50p",
        tran_stop="200n",
        require_oscillation=False,
        min_oscillating_points=3,
    )

    def test_no_measurements_at_all_fails(self):
        passed, reason = measure.aggregate([], self.SWEEP_SPEC)
        self.assertFalse(passed)
        self.assertIn("no measurements", reason)

    def test_dead_low_end_of_a_characterization_sweep_still_passes(self):
        ms = [
            self._m("VCTRL=0.600V", oscillating=False),
            self._m("VCTRL=0.800V"),
            self._m("VCTRL=1.000V"),
            self._m("VCTRL=1.200V"),
        ]
        passed, reason = measure.aggregate(ms, self.SWEEP_SPEC)
        self.assertTrue(passed)
        self.assertIn("3/4 swept points oscillated", reason)

    def test_a_corner_where_almost_nothing_oscillates_fails(self):
        ms = [
            self._m("VCTRL=0.600V", oscillating=False),
            self._m("VCTRL=0.800V", oscillating=False),
            self._m("VCTRL=1.000V", oscillating=False),
            self._m("VCTRL=1.200V"),
        ]
        passed, reason = measure.aggregate(ms, self.SWEEP_SPEC)
        self.assertFalse(passed)
        self.assertIn("requires at least 3", reason)

    def test_a_failing_measurement_dominates(self):
        ms = [self._m("VCTRL=0.800V", passed=False), self._m("VCTRL=1.000V")]
        passed, reason = measure.aggregate(ms, self.SWEEP_SPEC)
        self.assertFalse(passed)
        self.assertIn("VCTRL=0.800V", reason)


class OutputLevelsTests(unittest.TestCase):
    """`output_levels` / `measure.levels` -- issue #232's V_OH / V_OL figure,
    on a synthetic clock whose levels and overshoot are known exactly."""

    SPEC = measure.MeasureSpec(
        node="clk",
        tran_step="20p",
        tran_stop="200n",
        threshold_frac=0.5,
        hysteresis_frac=0.15,
        settle_from_s=50e-9,
        min_edges=5,
        timeout_s=600,
        levels=measure.LevelsSpec(),
    )

    def test_levels_recover_the_known_rails(self):
        times, values = square_wave(
            freq_hz=500e6, duration_s=200e-9, step_s=2e-12, edge_s=100e-12,
            v_low=0.02, v_high=1.75,
        )
        v_oh, v_ol, v_max, v_min = measure.output_levels(times, values, 0.9, 50e-9)
        self.assertAlmostEqual(v_oh, 1.75, places=6)
        self.assertAlmostEqual(v_ol, 0.02, places=6)
        self.assertAlmostEqual(v_max, 1.75, places=6)
        self.assertAlmostEqual(v_min, 0.02, places=6)

    def test_a_brief_overshoot_does_not_read_as_the_level(self):
        times, values = square_wave(
            freq_hz=500e6, duration_s=200e-9, step_s=2e-12, edge_s=100e-12
        )
        i = next(k for k, t in enumerate(times) if t > 100e-9 and values[k] > 1.79)
        values[i] = 1.9  # one-sample ring above the rail
        v_oh, _, v_max, _ = measure.output_levels(times, values, 0.9, 50e-9)
        self.assertAlmostEqual(v_oh, 1.8, places=6)
        self.assertAlmostEqual(v_max, 1.9, places=6)

    def test_window_start_excludes_earlier_samples(self):
        times = [0.0, 1.0, 2.0, 3.0]
        values = [1.8, 1.8, 0.0, 0.0]
        self.assertEqual(measure.output_levels(times, values, 0.9, 2.0), (None, 0.0, 0.0, 0.0))

    def test_empty_window_has_no_levels(self):
        self.assertEqual(
            measure.output_levels([0.0, 1.0], [0.0, 1.8], 0.9, 5.0), (None, None, None, None)
        )

    def test_trace_reports_meets_when_rail_to_rail(self):
        times, values = square_wave(
            freq_hz=500e6, duration_s=200e-9, step_s=2e-12, edge_s=100e-12
        )
        m = measure.measure_trace(times, values, self.SPEC, supply_v=1.8)
        self.assertAlmostEqual(m.v_oh, 1.8, places=6)
        self.assertAlmostEqual(m.v_ol, 0.0, places=6)
        self.assertIn("V_OH", m.note)
        self.assertNotIn("MISSES", m.note)

    def test_trace_records_a_miss_without_failing_the_point(self):
        times, values = square_wave(
            freq_hz=500e6, duration_s=200e-9, step_s=2e-12, edge_s=100e-12,
            v_low=0.3, v_high=1.5,
        )
        m = measure.measure_trace(times, values, self.SPEC, supply_v=1.8)
        self.assertEqual(m.note.count("MISSES"), 2)
        self.assertTrue(m.passed, "levels are reported, never gated")

    def test_no_levels_block_leaves_the_measurement_unchanged(self):
        spec = dataclasses.replace(self.SPEC, levels=None)
        times, values = square_wave(
            freq_hz=500e6, duration_s=200e-9, step_s=2e-12, edge_s=100e-12
        )
        m = measure.measure_trace(times, values, spec, supply_v=1.8)
        self.assertIsNone(m.v_oh)
        self.assertIsNone(m.v_ol)
        self.assertNotIn("V_OH", m.note)

    def test_manifest_block_parses_and_validates(self):
        base = {"node": "clk", "tran_step": "20p", "tran_stop": "200n"}
        def parse(**extra):
            return measure.MeasureSpec.from_manifest({"measure": {**base, **extra}})

        self.assertEqual(parse(levels=True).levels, measure.LevelsSpec())
        self.assertIsNone(parse().levels)
        with self.assertRaises(measure.MeasureError):
            parse(levels={"voh_min_frac": 0.1, "vol_max_frac": 0.9})
        with self.assertRaises(measure.MeasureError):
            parse(levels=3)


if __name__ == "__main__":
    unittest.main()
