#!/usr/bin/env python3
"""Test wrdata parsing and waveform primitives through the public `harness.measure` façade.

Synthetic traces and edge times give known values for frequency, duty cycle,
transition time, lock time, jitter and ripple.

    python3 -m unittest discover -s sim/tests -p 'test_measure_waveform.py'
"""

from __future__ import annotations

import math
import sys
import unittest
from pathlib import Path

SIM_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SIM_DIR))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from harness import measure  # noqa: E402
from test_measure import dc_with_ripple, square_wave  # noqa: E402


def edges_from_periods(periods, t0_s: float = 0.0):
    """Rising-edge times for a cycle sequence with the given periods."""
    edges, t = [t0_s], t0_s
    for p in periods:
        t += p
        edges.append(t)
    return edges


class WrdataParsingTests(unittest.TestCase):
    """ngspice `wrdata` emits whitespace-separated `x y` pairs, one row per
    sample, with no header. Blank lines and a trailing newline are normal."""

    SAMPLE = (
        " 0.00000000e+00  1.80000000e+00 \n"
        " 5.00000000e-11  1.79000000e+00 \n"
        "\n"
        " 1.00000000e-10  0.00000000e+00 \n"
    )

    def test_parses_two_columns(self):
        times, values = measure.parse_wrdata(self.SAMPLE)
        self.assertEqual(times, [0.0, 5e-11, 1e-10])
        self.assertEqual(values, [1.8, 1.79, 0.0])

    def test_empty_dump_raises(self):
        with self.assertRaises(measure.MeasureError):
            measure.parse_wrdata("\n\n")


class EdgeExtractionTests(unittest.TestCase):
    def test_rising_edge_count_matches_the_synthetic_wave(self):
        times, values = square_wave(freq_hz=250e6, duration_s=100e-9, step_s=50e-12)
        rising, falling = measure.edge_times(times, values, threshold=0.9)
        # 100 ns at 250 MHz = 25 cycles. The wave starts high at t=0, so the
        # first sample is already above threshold and is not counted as a
        # rising edge -- but the sample at exactly t=100 ns opens cycle 26,
        # which is: 25 falling edges (2, 6, ... 98 ns) and 25 rising edges
        # (4, 8, ... 100 ns).
        self.assertEqual(len(rising), 25)
        self.assertEqual(len(falling), 25)
        self.assertAlmostEqual(rising[0], 4e-9, delta=100e-12)
        self.assertAlmostEqual(falling[0], 2e-9, delta=100e-12)

    def test_crossing_time_is_interpolated_inside_the_ramp(self):
        # One 100 MHz cycle with 1 ns edges starting at t=10 ns: the 50 %
        # crossing of the rising edge is at 10 ns + 0.5 ns.
        times, values = square_wave(
            freq_hz=100e6, duration_s=40e-9, step_s=20e-12, edge_s=1e-9, t0_s=10e-9
        )
        rising, _ = measure.edge_times(times, values, threshold=0.9)
        self.assertAlmostEqual(rising[0], 10.5e-9, delta=30e-12)

    def test_hysteresis_rejects_a_ripple_that_recrosses_the_threshold(self):
        # A clean rising edge followed by ringing that dips back through the
        # 50 % threshold but never reaches the lower hysteresis rail.
        times = [0.0, 1e-9, 2e-9, 3e-9, 4e-9, 5e-9, 6e-9]
        values = [0.0, 1.8, 0.85, 1.8, 1.8, 1.8, 1.8]
        naive, _ = measure.edge_times(times, values, threshold=0.9, hysteresis=0.0)
        self.assertEqual(len(naive), 2)
        damped, _ = measure.edge_times(times, values, threshold=0.9, hysteresis=0.45)
        self.assertEqual(len(damped), 1)

    def test_a_flat_trace_has_no_edges(self):
        times = [i * 1e-11 for i in range(100)]
        values = [1.8] * 100
        rising, falling = measure.edge_times(times, values, threshold=0.9)
        self.assertEqual(rising, [])
        self.assertEqual(falling, [])


class TransitionTimeTests(unittest.TestCase):
    """`transition_times` -- issue #186's rise/fall extractor. `square_wave`'s
    `edge_s` ramps linearly from `v_low` to `v_high` over that whole width, so
    the true 10-90% duration of every edge is `0.8 * edge_s` by construction
    -- known ground truth, not a value read back out of the extractor itself.
    """

    def test_rise_and_fall_recover_the_known_ramp_width(self):
        edge_s = 200e-12
        times, values = square_wave(
            freq_hz=100e6, duration_s=200e-9, step_s=2e-12, edge_s=edge_s
        )
        rises, falls = measure.transition_times(times, values, 0.0, 1.8)
        self.assertGreater(len(rises), 5)
        self.assertGreater(len(falls), 5)
        for d in rises + falls:
            self.assertAlmostEqual(d, 0.8 * edge_s, delta=edge_s * 0.02)

    def test_a_coarse_grid_still_resolves_a_multi_step_edge(self):
        # The edge spans many dump-grid steps (step_s << edge_s), so each
        # level's crossing lands inside a different sample pair -- the
        # multi-sample-step case sim/jitter-floor's variant C exercises.
        edge_s = 1e-9
        times, values = square_wave(
            freq_hz=20e6, duration_s=200e-9, step_s=20e-12, edge_s=edge_s
        )
        rises, falls = measure.transition_times(times, values, 0.0, 1.8)
        self.assertGreater(len(rises), 2)
        for d in rises + falls:
            self.assertAlmostEqual(d, 0.8 * edge_s, delta=edge_s * 0.01)

    def test_frac_lo_must_be_less_than_frac_hi(self):
        with self.assertRaises(measure.MeasureError):
            measure.transition_times([0.0, 1e-9], [0.0, 1.8], 0.0, 1.8, frac_lo=0.9, frac_hi=0.1)

    def test_a_reversal_before_the_far_level_drops_the_edge(self):
        # Rises past the 10% level, then falls back below it and stays there
        # -- not a completed rising transition, so it must not be counted
        # (and, unlike the fixture below, there is no later excursion that
        # could complete a *different* valid rise instead).
        times = [0.0, 1e-9, 2e-9, 3e-9]
        values = [0.0, 0.3, 0.1, 0.1]
        rises, falls = measure.transition_times(times, values, 0.0, 1.8)
        self.assertEqual(rises, [])
        self.assertEqual(falls, [])

    def test_only_edges_at_or_after_t_from_are_counted(self):
        edge_s = 200e-12
        times, values = square_wave(
            freq_hz=100e6, duration_s=200e-9, step_s=2e-12, edge_s=edge_s
        )
        all_rises, _ = measure.transition_times(times, values, 0.0, 1.8)
        later_rises, _ = measure.transition_times(
            times, values, 0.0, 1.8, t_from=100e-9
        )
        self.assertLess(len(later_rises), len(all_rises))
        self.assertGreater(len(later_rises), 0)

    def test_a_flat_trace_has_no_transitions(self):
        times = [i * 1e-11 for i in range(100)]
        values = [1.8] * 100
        rises, falls = measure.transition_times(times, values, 0.0, 1.8)
        self.assertEqual(rises, [])
        self.assertEqual(falls, [])

    def test_a_custom_20_80_fraction_pair_scales_the_recovered_duration(self):
        edge_s = 200e-12
        times, values = square_wave(
            freq_hz=100e6, duration_s=200e-9, step_s=2e-12, edge_s=edge_s
        )
        rises, _ = measure.transition_times(
            times, values, 0.0, 1.8, frac_lo=0.2, frac_hi=0.8
        )
        for d in rises:
            self.assertAlmostEqual(d, 0.6 * edge_s, delta=edge_s * 0.02)


class FrequencyAndDutyTests(unittest.TestCase):
    def test_mean_frequency_of_a_known_wave(self):
        times, values = square_wave(freq_hz=250e6, duration_s=200e-9, step_s=20e-12)
        rising, _ = measure.edge_times(times, values, threshold=0.9)
        f = measure.mean_frequency(rising)
        self.assertAlmostEqual(f, 250e6, delta=250e6 * 1e-3)

    def test_mean_frequency_needs_two_edges(self):
        self.assertIsNone(measure.mean_frequency([1e-9]))
        self.assertIsNone(measure.mean_frequency([]))

    def test_duty_cycle_of_a_40_percent_wave(self):
        times, values = square_wave(
            freq_hz=100e6, duty=0.4, duration_s=200e-9, step_s=10e-12
        )
        rising, falling = measure.edge_times(times, values, threshold=0.9)
        d = measure.duty_cycle(rising, falling)
        self.assertAlmostEqual(d, 0.40, delta=0.005)

    def test_duty_cycle_is_none_without_a_complete_high_pulse(self):
        self.assertIsNone(measure.duty_cycle([1e-9], []))


class LockDetectionTests(unittest.TestCase):
    """The lock criterion is: the output is locked at time t when the mean
    frequency over *every* sliding window of `window_cycles` consecutive
    output cycles starting at or after t stays inside +/- `tolerance_frac` of
    the target, through the end of the simulated window. Time-to-lock is the
    earliest such t."""

    SPEC = measure.LockSpec(
        target_hz=250e6, tolerance_frac=0.02, window_cycles=10, min_hold_cycles=20
    )

    @staticmethod
    def _chirp_edges(*, start_hz, end_hz, settle_at_s, total_s):
        """Rising-edge times for an output that ramps linearly from
        `start_hz` to `end_hz` over [0, settle_at_s] and then holds."""
        t = 0.0
        edges = [t]
        while t < total_s:
            if t < settle_at_s:
                f = start_hz + (end_hz - start_hz) * (t / settle_at_s)
            else:
                f = end_hz
            t += 1.0 / f
            edges.append(t)
        return edges

    def test_locks_after_the_chirp_settles(self):
        edges = self._chirp_edges(
            start_hz=150e6, end_hz=250e6, settle_at_s=2e-6, total_s=6e-6
        )
        locked, t_lock = measure.lock_time(edges, self.SPEC)
        self.assertTrue(locked)
        self.assertIsNotNone(t_lock)
        # The last out-of-band sliding window ends just after the chirp does.
        self.assertGreater(t_lock, 1.5e-6)
        self.assertLess(t_lock, 2.5e-6)

    def test_a_run_that_never_reaches_the_target_does_not_lock(self):
        edges = self._chirp_edges(
            start_hz=150e6, end_hz=180e6, settle_at_s=2e-6, total_s=6e-6
        )
        locked, t_lock = measure.lock_time(edges, self.SPEC)
        self.assertFalse(locked)
        self.assertIsNone(t_lock)

    def test_settling_too_late_to_hold_does_not_count_as_locked(self):
        # Out of band for the whole run except the final 12 cycles -- fewer
        # than min_hold_cycles, so without that term the last sliding window
        # would trivially qualify and the point would be reported as locked.
        # This is exactly the "silently report the last simulated frequency as
        # if it had locked" failure the criterion has to rule out.
        edges = self._chirp_edges(
            start_hz=150e6, end_hz=150e6, settle_at_s=1e-6, total_s=6e-6
        )
        t = edges[-1]
        for _ in range(12):
            t += 1.0 / 250e6
            edges.append(t)
        locked, t_lock = measure.lock_time(edges, self.SPEC)
        self.assertFalse(locked)
        self.assertIsNone(t_lock)

    def test_the_same_run_with_enough_held_cycles_does_lock(self):
        # Companion to the test above: identical shape, but the in-band tail
        # is long enough to satisfy min_hold_cycles, so it must lock. Pins
        # that the guard rejects short tails, not in-band data generally.
        edges = self._chirp_edges(
            start_hz=150e6, end_hz=150e6, settle_at_s=1e-6, total_s=6e-6
        )
        t = edges[-1]
        for _ in range(200):
            t += 1.0 / 250e6
            edges.append(t)
        locked, t_lock = measure.lock_time(edges, self.SPEC)
        self.assertTrue(locked)
        self.assertIsNotNone(t_lock)

    def test_losing_lock_before_the_end_is_not_locked(self):
        stable = self._chirp_edges(
            start_hz=250e6, end_hz=250e6, settle_at_s=1e-6, total_s=3e-6
        )
        drift = self._chirp_edges(
            start_hz=250e6, end_hz=150e6, settle_at_s=2e-6, total_s=2e-6
        )
        edges = stable + [stable[-1] + d for d in drift[1:]]
        locked, _ = measure.lock_time(edges, self.SPEC)
        self.assertFalse(locked)

    def test_too_few_edges_is_not_locked(self):
        locked, t_lock = measure.lock_time([0.0, 4e-9, 8e-9], self.SPEC)
        self.assertFalse(locked)
        self.assertIsNone(t_lock)


class PeriodJitterTests(unittest.TestCase):
    """`spec/target-spec.md` row 9, RATIFIED by DR-006: the standard deviation
    of the measured period over a population of consecutive post-lock output
    cycles, divided by that population's mean period.

    Every case below injects a period modulation whose RMS-over-mean is known
    *analytically*, so the extractor is checked against ground truth rather
    than against its own output on a previous run.
    """

    T0 = 4e-9  # 250 MHz

    def test_a_perfectly_uniform_edge_train_has_zero_jitter(self):
        edges = edges_from_periods([self.T0] * 200)
        frac, n_cycles = measure.period_jitter(edges)
        self.assertEqual(n_cycles, 200)
        self.assertAlmostEqual(frac, 0.0, places=12)

    def test_alternating_period_modulation_recovers_its_own_amplitude(self):
        # T_k alternates T0*(1+a), T0*(1-a) over an even number of cycles, so
        # the population mean is exactly T0 and the population standard
        # deviation is exactly T0*a -- the jitter is therefore exactly `a`.
        a = 0.02
        periods = [self.T0 * (1 + a), self.T0 * (1 - a)] * 100
        frac, n_cycles = measure.period_jitter(edges_from_periods(periods))
        self.assertEqual(n_cycles, 200)
        self.assertAlmostEqual(frac, a, places=12)

    def test_sinusoidal_period_modulation_matches_a_over_root_two(self):
        # T_k = T0*(1 + a*sin(2*pi*k/M)) over an integer number of modulation
        # cycles: the mean of sin over whole cycles is 0 and the mean of sin^2
        # is exactly 1/2, so the population standard deviation is T0*a/sqrt(2)
        # and the mean period is exactly T0. The jitter is therefore a/sqrt(2)
        # -- a different, independent analytic answer from the square-wave
        # case above, which pins that the extractor is computing an RMS rather
        # than a peak-to-peak or a mean-absolute deviation.
        a, m_cycle, n_modulation_cycles = 0.03, 8, 25
        periods = [
            self.T0 * (1 + a * math.sin(2 * math.pi * k / m_cycle))
            for k in range(m_cycle * n_modulation_cycles)
        ]
        frac, n_cycles = measure.period_jitter(edges_from_periods(periods))
        self.assertEqual(n_cycles, 200)
        self.assertAlmostEqual(frac, a / math.sqrt(2.0), places=12)

    def test_the_population_starts_after_the_lock_instant(self):
        # 200 cycles at 150 MHz (nowhere near the 250 MHz target) followed by
        # 400 clean +/-0.5 % cycles. The whole-trace jitter is enormous; the
        # post-lock jitter is exactly the 0.5 % that was injected after lock.
        # The window start comes from `lock_time`, not from a second "has it
        # settled" rule invented here.
        a = 0.005
        periods = [1.0 / 150e6] * 200 + [
            self.T0 * (1 + a), self.T0 * (1 - a)
        ] * 200
        edges = edges_from_periods(periods)
        lock_spec = measure.LockSpec(
            target_hz=250e6, tolerance_frac=0.05, window_cycles=10, min_hold_cycles=20
        )
        locked, t_lock = measure.lock_time(edges, lock_spec)
        self.assertTrue(locked)
        self.assertAlmostEqual(t_lock, edges[200], places=15)

        whole, _ = measure.period_jitter(edges)
        self.assertGreater(whole, 0.10)

        frac, n_cycles = measure.period_jitter(edges, t_from=t_lock)
        self.assertEqual(n_cycles, 400)
        self.assertAlmostEqual(frac, a, places=12)

    def test_a_population_of_fewer_than_two_cycles_reports_no_number(self):
        # Two edges is one period, which has no deviation to speak of; one
        # edge is no period at all. Neither may be reported as "zero jitter".
        frac, n_cycles = measure.period_jitter([1e-9, 5e-9])
        self.assertIsNone(frac)
        self.assertEqual(n_cycles, 1)
        frac, n_cycles = measure.period_jitter([1e-9])
        self.assertIsNone(frac)
        self.assertEqual(n_cycles, 0)
        frac, n_cycles = measure.period_jitter([])
        self.assertIsNone(frac)
        self.assertEqual(n_cycles, 0)

    def test_t_from_past_the_end_of_the_trace_does_not_throw(self):
        edges = edges_from_periods([self.T0] * 50)
        frac, n_cycles = measure.period_jitter(edges, t_from=1.0)
        self.assertIsNone(frac)
        self.assertEqual(n_cycles, 0)


class DumpGridResolutionFloorTests(unittest.TestCase):
    """The resolution floor the dump grid puts under `period_jitter` (#178).

    `build_control_block` `linearize`s the measured node onto the manifest's
    `tran_step` grid before dumping it, and `edge_times` interpolates each
    crossing between the two grid samples that bracket it. Every case below
    hands the reducer a clock of **exactly constant period** -- true period
    jitter zero by construction -- sampled onto a stated grid, so whatever it
    reports is the floor and nothing else.

    **Scope, stated because it is easy to over-read.** These cases exercise
    only the Python half of the path: the interpolation in `edge_times` on an
    already-uniform grid. They do *not* exercise ngspice's own `linearize`
    resampling of its adaptive-timestep data onto that grid. The committed
    `sim/jitter-floor/` records are what close that gap -- they run this same
    waveform family through the real simulator, and
    `test_the_floor_matches_the_committed_jitter_floor_records` below asserts
    that these synthetic traces reproduce all five of them to within 0.01
    percentage points, which is the evidence that `linearize` contributes
    nothing measurable and that the floor is this interpolation.
    """

    #: `sim/pll-lock-mc`'s own dump grid, and the grid every committed
    #: `sim/jitter-floor` record ran at.
    STEP = 200e-12

    #: Ratified row 9 (`DR-006`), as a fraction of the output period.
    ROW_9 = 0.01

    #: One row per committed `sim/jitter-floor` record: the variant's pulse
    #: period and transition time (read from that record's own committed
    #: per-point netlist) and the period jitter the record reports for it.
    #:
    #:   A1 20260925-022153-30889a3   A2 20260925-022310-30889a3
    #:   A3 20260925-022043-30889a3   B  20260925-022424-30889a3
    #:   C  20260925-022516-30889a3
    COMMITTED_RECORDS = (
        ("A1", 3.9952e-9, 20e-12, 0.00381),
        ("A2", 3.9904e-9, 20e-12, 0.00720),
        ("A3", 3.9170e-9, 20e-12, 0.02371),
        ("B", 3.9170e-9, 200e-12, 0.00610),
        ("C", 3.9170e-9, 1000e-12, 0.00000),
    )

    def floor_for(self, *, period_s, edge_s, step_s=None, duration_s=5e-6):
        """The jitter the reducer reports for a jitter-free clock on a grid."""
        step_s = self.STEP if step_s is None else step_s
        times, values = square_wave(
            freq_hz=1.0 / period_s,
            duration_s=duration_s,
            step_s=step_s,
            edge_s=edge_s,
        )
        rising, _ = measure.edge_times(times, values, 0.9, 0.27)
        frac, n_cycles = measure.period_jitter(rising)
        self.assertIsNotNone(frac, "the synthetic trace produced no jitter figure")
        self.assertGreater(n_cycles, 100)
        return frac

    def test_a_period_commensurate_with_the_grid_has_no_floor(self):
        # 4.000 ns is exactly 20 grid steps, so every edge is quantized
        # identically and every measured period is identical -- the floor
        # vanishes for arithmetic reasons, not because the measurement is good.
        self.assertAlmostEqual(
            self.floor_for(period_s=4.0e-9, edge_s=20e-12), 0.0, places=12
        )

    def test_an_edge_the_grid_resolves_has_no_floor_even_off_grid(self):
        # 3.9170 ns is 19.585 steps -- deliberately NOT commensurate -- but a
        # 1 ns transition spans five grid samples, so the two samples
        # bracketing the 50 % crossing both sit on the straight ramp and the
        # linear interpolation recovers the crossing exactly.
        self.assertAlmostEqual(
            self.floor_for(period_s=3.9170e-9, edge_s=1e-9), 0.0, places=12
        )

    def test_an_edge_the_grid_cannot_resolve_manufactures_a_row_9_miss(self):
        # The case that matters for #178: a clock with NO jitter at all is
        # reported as missing ratified row 9's 1.0 % bound, by more than a
        # factor of two, purely because a 200 ps grid cannot place its edges.
        floor = self.floor_for(period_s=3.9170e-9, edge_s=20e-12)
        self.assertGreater(floor, 2 * self.ROW_9)
        self.assertLess(floor, 3 * self.ROW_9)

    def test_the_floor_matches_the_committed_jitter_floor_records(self):
        # The cross-check that lets the cheap synthetic cases above stand in
        # for a simulator run: the same five variants the committed
        # sim/jitter-floor records ran, at their own 50 us window, agree with
        # what ngspice + this reducer reported to within 0.01 pp.
        for variant, period_s, edge_s, recorded in self.COMMITTED_RECORDS:
            with self.subTest(variant=variant):
                floor = self.floor_for(
                    period_s=period_s, edge_s=edge_s, duration_s=50e-6
                )
                self.assertAlmostEqual(floor, recorded, delta=1e-4)

    def test_the_floor_falls_as_the_grid_resolves_the_edge(self):
        # Monotone in transition time at a fixed period and grid: the floor is
        # a resolution effect, not a constant offset of the reducer.
        floors = [
            self.floor_for(period_s=3.9170e-9, edge_s=edge_s)
            for edge_s in (20e-12, 100e-12, 200e-12, 400e-12)
        ]
        self.assertEqual(floors, sorted(floors, reverse=True))
        self.assertGreater(floors[0], 0.02)
        self.assertAlmostEqual(floors[-1], 0.0, places=12)

    def test_a_finer_grid_shrinks_the_floor_below_row_9s_budget(self):
        # What grid a defensible row-9 figure needs, measured rather than
        # asserted (see measure.py's "The dump grid puts a floor under this
        # figure"). The edge is held at a tenth of each grid step, so every
        # point stays in the unresolved-edge regime and the grid step is the
        # only thing that changes.
        period_s = 3.9170e-9
        budget_s = self.ROW_9 * period_s  # 39.2 ps, row 9's whole budget
        coarse = self.floor_for(period_s=period_s, edge_s=20e-12, step_s=200e-12)
        fine = self.floor_for(period_s=period_s, edge_s=2e-12, step_s=20e-12)
        self.assertGreater(coarse * period_s, 2 * budget_s)
        self.assertLess(fine * period_s, budget_s / 4)

    def test_no_measured_floor_exceeds_half_a_grid_step(self):
        # The arithmetic bound measure.py's docstring states: an unresolved
        # edge's crossing lands in the middle of the grid interval holding it,
        # so the per-edge error is bounded by half a step and a perfectly
        # periodic clock's per-period floor is `step * sqrt(f*(1-f))` <=
        # `step/2`. Asserted across the committed variants plus the
        # half-integer period that maximizes it.
        worst_case_s = self.STEP / 2
        periods = [p for _, p, _, _ in self.COMMITTED_RECORDS]
        periods.append(19.5 * self.STEP)  # f = 0.5, the maximizing phase
        for period_s in periods:
            with self.subTest(period_ns=round(1e9 * period_s, 4)):
                floor_s = self.floor_for(period_s=period_s, edge_s=20e-12) * period_s
                self.assertLessEqual(floor_s, worst_case_s)


class RipplePrimitiveTests(unittest.TestCase):
    """`ripple_pp` -- min/max/peak-to-peak of a DC-ish node over a settled
    window, checked against a synthetic waveform whose ripple is known by
    construction."""

    def test_known_sinusoidal_ripple(self):
        # 10 mV pp around 1.2 V, 10 MHz, sampled at 200 ps (50 samples/period,
        # so the sampled extremes land within ~0.2 % of the true peaks).
        times, values = dc_with_ripple(
            dc_v=1.2, amp_v=0.005, freq_hz=10e6, duration_s=2e-6, step_s=200e-12
        )
        lo, hi, pp = measure.ripple_pp(times, values, t_from=1e-6)
        self.assertAlmostEqual(lo, 1.195, delta=2e-5)
        self.assertAlmostEqual(hi, 1.205, delta=2e-5)
        self.assertAlmostEqual(pp, 0.010, delta=4e-5)
        self.assertAlmostEqual(pp, hi - lo)

    def test_startup_transient_before_the_window_is_excluded(self):
        # A 0.5 V start-up excursion before 1 us must not leak into a window
        # that starts at 1.5 us.
        times, values = dc_with_ripple(
            dc_v=1.2, amp_v=0.001, freq_hz=10e6, duration_s=3e-6, step_s=200e-12,
            kick_until_s=1e-6, kick_v=0.5,
        )
        _lo, _hi, pp = measure.ripple_pp(times, values, t_from=1.5e-6)
        self.assertAlmostEqual(pp, 0.002, delta=2e-5)
        # ...and the same trace measured from t=0 does see it.
        _lo, _hi, pp_all = measure.ripple_pp(times, values, t_from=0.0)
        self.assertGreater(pp_all, 0.5)

    def test_window_upper_bound_is_honoured(self):
        times = [0.0, 1.0, 2.0, 3.0, 4.0]
        values = [0.0, 1.0, 3.0, 2.0, 10.0]
        self.assertEqual(measure.ripple_pp(times, values, 1.0, 3.0), (1.0, 3.0, 2.0))
        self.assertEqual(measure.ripple_pp(times, values, 1.0), (1.0, 10.0, 9.0))

    def test_a_flat_trace_has_zero_ripple(self):
        times = [i * 1e-9 for i in range(100)]
        values = [1.8] * 100
        self.assertEqual(measure.ripple_pp(times, values, 0.0), (1.8, 1.8, 0.0))

    def test_an_empty_window_is_none_not_zero(self):
        # Zero would read as a (spuriously perfect) measurement.
        times = [0.0, 1e-9, 2e-9]
        values = [1.0, 1.1, 1.2]
        self.assertIsNone(measure.ripple_pp(times, values, t_from=5e-9))


class MultiColumnWrdataTests(unittest.TestCase):
    def test_single_scale_layout(self):
        text = " 0 1.8 0.0 1.80\n 1e-10 0.0 0.1 1.79\n"
        times, cols = measure.parse_wrdata_columns(text, 3)
        self.assertEqual(times, [0.0, 1e-10])
        self.assertEqual(cols, [[1.8, 0.0], [0.0, 0.1], [1.80, 1.79]])

    def test_paired_layout(self):
        text = " 0 1.8 0 0.0\n 1e-10 0.0 1e-10 0.1\n"
        times, cols = measure.parse_wrdata_columns(text, 2)
        self.assertEqual(times, [0.0, 1e-10])
        self.assertEqual(cols, [[1.8, 0.0], [0.0, 0.1]])

    def test_a_row_of_the_wrong_width_is_rejected(self):
        with self.assertRaises(measure.MeasureError):
            measure.parse_wrdata_columns(" 0 1 2\n", 3)

    def test_a_dump_cannot_switch_between_valid_layouts(self):
        single, paired = "0 1 2 3", "0 1 0 2 0 3"
        for first, second in ((single, paired), (paired, single)):
            with self.subTest(first=first):
                with self.assertRaisesRegex(measure.MeasureError, "row 2"):
                    measure.parse_wrdata_columns(f"{first}\n{second}\n", 3)

    def test_first_column_pair_still_reads_with_the_two_column_parser(self):
        # The clock node is dumped first, so the unchanged two-column parser
        # reads it correctly out of a single-scale multi-node dump too.
        text = " 0 1.8 0.5 1.79\n 1e-10 0.0 0.6 1.78\n"
        times, values = measure.parse_wrdata(text)
        self.assertEqual(values, [1.8, 0.0])

    def test_empty_dump_raises(self):
        with self.assertRaises(measure.MeasureError):
            measure.parse_wrdata_columns("\n", 2)


class LinearizedWrdataTests(unittest.TestCase):
    """The production transient reader validates the complete sampled grid."""

    def _parse(self, rows, *, n_vectors=2, stop_s=3e-9):
        return measure.parse_linearized_wrdata(
            "\n".join(rows), n_vectors, step_s=1e-9, stop_s=stop_s
        )

    def test_complete_single_and_paired_scale_grids_with_printed_precision(self):
        for paired in (False, True):
            # Include timestamp rounding smaller than the grid's print tolerance.
            times = ["0", "1.00000000e-9", "2.00000000e-9", "3.00000001e-9"]
            rows = [f"{t} 0 {t} 1.8" if paired else f"{t} 0 1.8" for t in times]
            with self.subTest(paired=paired):
                self.assertEqual(
                    self._parse(rows), ([float(t) for t in times], [[0.0] * 4, [1.8] * 4])
                )

    def test_non_integral_stop_uses_ngspice_linearize_sample_count(self):
        rows = ["0 0", "1e-9 0", "2e-9 0", "3e-9 0"]
        self.assertEqual(self._parse(rows, n_vectors=1, stop_s=2.8e-9)[0],
                         [0.0, 1e-9, 2e-9, 3e-9])

    def test_ngspice_half_step_endpoints(self):
        # Captured with ngspice 47, V1 out 0 DC 1, R1 out 0 1k:
        # tran <step> <stop>, linearize v(out), wrdata <file> v(out).
        fixtures = Path(__file__).parent / "fixtures" / "ngspice-47"
        for step, stop, last in (("50p", "0.275n", 250e-12), ("1n", "15.5n", 16e-9)):
            with self.subTest(step=step, stop=stop):
                data = (fixtures / f"linearize-{step}-{stop}.dat").read_text()
                grid = dict(step_s=measure.parse_spice_time(step),
                            stop_s=measure.parse_spice_time(stop))
                times, _ = measure.parse_linearized_wrdata(data, 1, **grid)
                self.assertEqual(times[-1], last)
                truncated = "\n".join(data.splitlines()[:-1])
                with self.assertRaisesRegex(measure.MeasureError, "samples; expected"):
                    measure.parse_linearized_wrdata(truncated, 1, **grid)

    def test_missing_duplicate_reordered_or_off_grid_timestamp_is_incomplete(self):
        for times in (
            ("0", "3e-9"),
            ("0", "1e-9", "2e-9"),
            ("0", "2e-9", "3e-9"),
            ("0", "1e-9", "1e-9", "3e-9"),
            ("0", "2e-9", "1e-9", "3e-9"),
            ("0", "1e-9", "2.1e-9", "3e-9"),
        ):
            with self.subTest(times=times):
                with self.assertRaisesRegex(measure.MeasureError, "incomplete evidence.*sampling grid"):
                    self._parse([f"{t} 0 0" for t in times])

    def test_nonfinite_or_malformed_rows_are_not_clock_measurements(self):
        for row in ("nan 0 0", "1e-9 nan 0", "1e-9 0 inf", "1e-9 invalid 0",
                    "1e-9 0", "1e-9 0 nan 0"):
            with self.subTest(row=row):
                with self.assertRaisesRegex(measure.MeasureError, "incomplete evidence"):
                    self._parse(["0 0 0", row, "2e-9 0 0", "3e-9 0 0"])

    def test_paired_scales_must_agree_within_each_row(self):
        with self.assertRaisesRegex(measure.MeasureError, "row 2 has mismatched timestamps"):
            self._parse(["0 0 0 0", "1e-9 0 1.1e-9 0"], stop_s=1e-9)


if __name__ == "__main__":
    unittest.main()
