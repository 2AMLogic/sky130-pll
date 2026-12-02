#!/usr/bin/env python3
"""Test SPICE time literals, the manifest schema and the ngspice cards it emits.

The tests exercise `sim/harness/measure_spec.py` through the public
`harness.measure` façade. They parse literals and manifests and check the
generated `.control` stimulus and `.options` card without running ngspice.

    python3 -m unittest discover -s sim/tests -p 'test_measure_spec.py'
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

SIM_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SIM_DIR))

from harness import measure  # noqa: E402


class TimeSuffixTests(unittest.TestCase):
    def test_spice_suffixes(self):
        self.assertAlmostEqual(measure.parse_spice_time("50p"), 50e-12)
        self.assertAlmostEqual(measure.parse_spice_time("200n"), 200e-9)
        self.assertAlmostEqual(measure.parse_spice_time("40u"), 40e-6)
        self.assertAlmostEqual(measure.parse_spice_time("1.5m"), 1.5e-3)
        self.assertAlmostEqual(measure.parse_spice_time("2ns"), 2e-9)
        self.assertAlmostEqual(measure.parse_spice_time("3"), 3.0)

    def test_meg_is_not_milli(self):
        # SPICE's classic footgun: "m" is milli, "meg" is 1e6.
        self.assertAlmostEqual(measure.parse_spice_time("1meg"), 1e6)
        self.assertAlmostEqual(measure.parse_spice_time("1m"), 1e-3)

    def test_rejects_garbage(self):
        with self.assertRaises(measure.MeasureError):
            measure.parse_spice_time("later")


class ManifestParsingTests(unittest.TestCase):
    def parse(self, **extra):
        return measure.MeasureSpec.from_manifest(
            {"measure": {"node": "clk", "tran_step": "1p", "tran_stop": "1n", **extra}}
        )

    def test_absent_measure_block_yields_none(self):
        self.assertIsNone(measure.MeasureSpec.from_manifest({}))

    def test_parses_a_lock_campaign_manifest(self):
        spec = measure.MeasureSpec.from_manifest(
            {
                "measure": {
                    "node": "clk",
                    "tran_step": "200p",
                    "tran_stop": "40u",
                    "settle_from": "1u",
                    "lock": {
                        "target_hz": 250e6,
                        "tolerance_frac": 0.01,
                        "window_cycles": 25,
                        "min_hold_cycles": 100,
                    },
                    "require_lock": True,
                }
            }
        )
        self.assertEqual(spec.node, "clk")
        self.assertAlmostEqual(spec.tran_stop_s, 40e-6)
        self.assertAlmostEqual(spec.settle_from_s, 1e-6)
        self.assertTrue(spec.require_lock)
        self.assertEqual(spec.lock.window_cycles, 25)
        self.assertEqual(spec.sweep, ())

    def test_parses_a_sweep_campaign_manifest(self):
        spec = measure.MeasureSpec.from_manifest(
            {
                "measure": {
                    "node": "clk",
                    "tran_step": "20p",
                    "tran_stop": "200n",
                    "sweep": {"source": "V2", "quantity": "VCTRL", "values": [0.8, 0.9]},
                }
            }
        )
        self.assertEqual(len(spec.sweep), 2)
        self.assertEqual(spec.sweep[0].source, "V2")
        self.assertEqual(spec.sweep[0].label, "VCTRL=0.800V")
        self.assertIsNone(spec.lock)

    def test_a_manifest_with_no_jitter_block_parses_to_no_jitter_spec(self):
        self.assertIsNone(self.parse().jitter)

    def test_parses_a_row_9_jitter_block(self):
        spec = measure.MeasureSpec.from_manifest(
            {
                "measure": {
                    "node": "CLK",
                    "tran_step": "200p",
                    "tran_stop": "100u",
                    "lock": {
                        "target_hz": 250e6,
                        "tolerance_frac": 0.05,
                        "window_cycles": 20,
                        # A gated bound may not ask for a larger population
                        # than the lock criterion guarantees a locked point
                        # (#190), so a 200-cycle population needs the lock
                        # criterion to hold for 200 cycles too.
                        "min_hold_cycles": 200,
                    },
                    "jitter": {"max_frac": 0.01, "min_cycles": 200},
                }
            }
        )
        self.assertAlmostEqual(spec.jitter.max_frac, 0.01)
        self.assertEqual(spec.jitter.min_cycles, 200)
        # Row 9 is RATIFIED, so a stated bound gates by default -- unlike the
        # DRAFT rows 6/7 bounds in `acmeasure.AcSpec`, which do not.
        self.assertTrue(spec.jitter.gate_on_bound)

    def test_an_empty_jitter_block_reports_without_a_bound(self):
        spec = self.parse(jitter={})
        self.assertIsNotNone(spec.jitter)
        self.assertIsNone(spec.jitter.max_frac)
        self.assertEqual(spec.jitter.min_cycles, 20)

    def test_a_bound_written_as_a_percentage_instead_of_a_fraction_is_rejected(self):
        # Row 9's bound is 1.0 %, i.e. `0.01`. A manifest that writes `1.0`
        # means 100 % of the output period -- a bound nothing could fail,
        # which would silently turn a gated campaign into a no-op.
        with self.assertRaises(measure.MeasureError):
            self.parse(jitter={"max_frac": 1.0})

    def test_a_jitter_population_smaller_than_two_cycles_is_rejected(self):
        with self.assertRaises(measure.MeasureError):
            self.parse(jitter={"min_cycles": 1})

    def test_a_gated_bound_whose_population_outruns_the_lock_criterion_is_rejected(self):
        # `lock_time` only reports a lock when at least `min_hold_cycles`
        # cycles of in-band data follow the lock instant, and the jitter
        # population is exactly those cycles. So a gated bound asking for MORE
        # cycles than the lock criterion guarantees FAILs every locked point
        # whose population lands in the gap -- for a shortfall it was
        # arithmetically incapable of avoiding. That is an artefact verdict
        # recorded as a design miss, so the manifest is refused instead.
        with self.assertRaises(measure.MeasureError) as caught:
            self.parse(
                lock={
                    "target_hz": 250e6,
                    "tolerance_frac": 0.02,
                    "window_cycles": 20,
                    "min_hold_cycles": 20,
                },
                jitter={"max_frac": 0.01, "min_cycles": 50},
            )
        # The message must name both knobs -- the trap is the relationship
        # between them, not either value on its own.
        message = str(caught.exception)
        self.assertIn("measure.jitter.min_cycles", message)
        self.assertIn("measure.lock.min_hold_cycles", message)
        self.assertIn("50", message)
        self.assertIn("20", message)

    def test_a_population_equal_to_what_the_lock_criterion_guarantees_is_accepted(self):
        # The boundary is the committed manifests' own setting
        # (`min_cycles == min_hold_cycles == 20`): every locked point holds
        # exactly enough cycles, so mode 2 is unreachable and every FAIL the
        # fold produces is a real miss. Must stay legal.
        spec = self.parse(
            lock={
                "target_hz": 250e6,
                "tolerance_frac": 0.02,
                "window_cycles": 20,
                "min_hold_cycles": 20,
            },
            jitter={"max_frac": 0.01, "min_cycles": 20},
        )
        self.assertEqual(spec.jitter.min_cycles, 20)
        self.assertEqual(spec.lock.min_hold_cycles, 20)

    def test_a_larger_population_stays_legal_where_no_artefact_fail_can_follow(self):
        # The check is scoped to exactly the shape that can mint an artefact
        # FAIL: a lock criterion, a stated bound, and gating on it. Everything
        # else may ask for a better-conditioned statistic than its own lock
        # criterion guarantees -- the shortfall is then reported as "not
        # measured" against that point, never folded into a FAIL.
        lock = {
            "target_hz": 250e6,
            "tolerance_frac": 0.02,
            "window_cycles": 20,
            "min_hold_cycles": 20,
        }
        legal = (
            # Gating explicitly disabled: the number is reported, not gated.
            {"max_frac": 0.01, "min_cycles": 50, "gate_on_bound": False},
            # No bound stated at all: `_fold_jitter_bound` is a no-op.
            {"min_cycles": 50},
        )
        for block in legal:
            with self.subTest(jitter=block):
                spec = self.parse(lock=lock, jitter=block)
                self.assertEqual(spec.jitter.min_cycles, 50)

    def test_a_jitter_block_without_a_lock_block_is_unaffected_by_the_coupling(self):
        # `sim/jitter-floor`'s shape: a jitter block and no lock criterion at
        # all, so the population starts at `settle_from` and nothing bounds it
        # below. The new check must not start rejecting it.
        spec = self.parse(jitter={"max_frac": 0.01, "min_cycles": 500})
        self.assertIsNone(spec.lock)
        self.assertEqual(spec.jitter.min_cycles, 500)

    def test_parses_a_ripple_block_and_orders_the_dump_nodes(self):
        spec = measure.MeasureSpec.from_manifest(
            {
                "measure": {
                    "node": "CLK",
                    "tran_step": "200p",
                    "tran_stop": "100u",
                    "extra_nodes": ["VDD"],
                    "ripple": {"nodes": ["VDD", "xxxtop.vctrl"], "window": "5u"},
                }
            }
        )
        self.assertEqual(spec.ripple.nodes, ("VDD", "xxxtop.vctrl"))
        self.assertAlmostEqual(spec.ripple.window_s, 5e-6)
        # Clock first, then extra_nodes, then any ripple node not yet listed.
        self.assertEqual(spec.dump_nodes, ("CLK", "VDD", "xxxtop.vctrl"))

    def test_malformed_ripple_blocks_are_rejected(self):
        base = {"node": "clk", "tran_step": "1p", "tran_stop": "1u"}
        bad = (
            {"nodes": ["vdd"]},  # no window
            {"window": "100n"},  # no nodes
            {"nodes": [], "window": "100n"},
            {"nodes": ["vdd"], "window": "2u"},  # longer than tran_stop
        )
        for block in bad:
            with self.subTest(block=block):
                with self.assertRaises(measure.MeasureError):
                    measure.MeasureSpec.from_manifest({"measure": dict(base, ripple=block)})
        with self.assertRaises(measure.MeasureError):
            measure.MeasureSpec.from_manifest(
                {
                    "measure": dict(
                        base,
                        ripple={"nodes": ["vdd"], "window": "100n"},
                        sweep={"source": "V2", "values": [0.8]},
                    )
                }
            )

    def test_a_lock_block_without_a_target_is_rejected(self):
        with self.assertRaises(measure.MeasureError):
            self.parse(lock={})

    def test_a_manifest_with_no_transition_block_parses_to_no_transition_spec(self):
        self.assertIsNone(self.parse().transition)

    def test_a_bare_true_transition_block_uses_the_10_90_default(self):
        spec = self.parse(transition=True)
        self.assertAlmostEqual(spec.transition.frac_lo, 0.1)
        self.assertAlmostEqual(spec.transition.frac_hi, 0.9)

    def test_a_transition_block_may_state_its_own_fractions(self):
        spec = self.parse(transition={"frac_lo": 0.2, "frac_hi": 0.8})
        self.assertAlmostEqual(spec.transition.frac_lo, 0.2)
        self.assertAlmostEqual(spec.transition.frac_hi, 0.8)

    def test_malformed_transition_fractions_are_rejected(self):
        bad = (
            {"frac_lo": 0.9, "frac_hi": 0.1},  # inverted
            {"frac_lo": 0.5, "frac_hi": 0.5},  # equal
            {"frac_lo": -0.1, "frac_hi": 0.9},  # out of [0, 1]
            {"frac_lo": 0.1, "frac_hi": 1.1},
        )
        for block in bad:
            with self.subTest(block=block):
                with self.assertRaises(measure.MeasureError):
                    self.parse(transition=block)

    def test_a_non_object_non_bool_transition_block_is_rejected(self):
        with self.assertRaises(measure.MeasureError):
            self.parse(transition="10-90")


class ControlBlockTests(unittest.TestCase):
    """The harness injects the analysis itself rather than baking a `.tran`
    card into the schematic, so the transient window is a manifest knob (this
    is what lets sim/pll run a lock-capable window without editing the
    testbench schematic) and every swept point of a sweep campaign runs inside
    one ngspice invocation."""

    def test_unswept_block_runs_one_transient_and_dumps_one_waveform(self):
        spec = measure.MeasureSpec(
            node="clk", tran_step="200p", tran_stop="40u", timeout_s=60
        )
        text = measure.build_control_block(spec)
        self.assertIn("tran 200p 40u", text)
        self.assertIn("wrdata point000.raw v(clk)", text)
        self.assertIn(measure.COMPLETION_MARKER, text)
        self.assertEqual(text.count("tran "), 1)
        self.assertEqual(measure.waveform_names(spec), ["point000.raw"])

    def test_swept_block_alters_the_source_once_per_value(self):
        spec = measure.MeasureSpec(
            node="clk",
            tran_step="20p",
            tran_stop="200n",
            timeout_s=60,
            sweep=(
                measure.SweepPoint(source="V2", value=0.8, label="VCTRL=0.800V"),
                measure.SweepPoint(source="V2", value=1.6, label="VCTRL=1.600V"),
            ),
        )
        text = measure.build_control_block(spec)
        self.assertIn("alter V2 0.8", text)
        self.assertIn("alter V2 1.6", text)
        self.assertEqual(text.count("tran "), 2)
        self.assertEqual(
            measure.waveform_names(spec), ["point000.raw", "point001.raw"]
        )

    def test_initial_conditions_and_uic_are_emitted_when_requested(self):
        spec = measure.MeasureSpec(
            node="clk",
            tran_step="20p",
            tran_stop="200n",
            timeout_s=60,
            ic=("v(xxxvco.ring0)=0",),
            uic=True,
        )
        text = measure.build_control_block(spec)
        self.assertIn(".ic v(xxxvco.ring0)=0", text)
        self.assertIn("tran 20p 200n uic", text)

    def test_single_node_block_is_unchanged_by_the_multi_node_support(self):
        spec = measure.MeasureSpec(
            node="clk", tran_step="200p", tran_stop="40u", timeout_s=60
        )
        text = measure.build_control_block(spec)
        self.assertNotIn("wr_singlescale", text)
        self.assertIn("save v(clk)\n", text)
        self.assertIn("linearize v(clk)\n", text)

    def test_ripple_block_dumps_every_node_on_one_time_column(self):
        spec = measure.MeasureSpec(
            node="CLK",
            tran_step="200p",
            tran_stop="100u",
            timeout_s=60,
            ripple=measure.RippleSpec(nodes=("VDD", "xxxtop.vctrl"), window_s=5e-6),
        )
        text = measure.build_control_block(spec)
        vectors = "v(CLK) v(VDD) v(xxxtop.vctrl)"
        self.assertIn("set wr_singlescale", text)
        self.assertIn(f"save {vectors}\n", text)
        # linearize must name every dumped vector: with arguments it builds a
        # new plot holding only those, and wrdata reads from that plot.
        self.assertIn(f"linearize {vectors}\n", text)
        self.assertIn(f"wrdata point000.raw {vectors}\n", text)

    def test_waveform_dumps_use_the_raw_extension_so_they_stay_uncommitted(self):
        # sim/README.md's retention policy keeps waveform dumps out of the
        # committed evidence trail, and the repo's root .gitignore implements
        # that with a tree-wide `*.raw` rule. The dump filenames must land
        # inside that rule or every corner run would try to commit megabytes
        # of regenerable samples.
        spec = measure.MeasureSpec(
            node="clk", tran_step="20p", tran_stop="200n", timeout_s=60
        )
        for name in measure.waveform_names(spec):
            self.assertTrue(name.endswith(".raw"), name)


class SimulatorOptionsTests(unittest.TestCase):
    """`measure.options` (issue #202): the ngspice integrator tolerances a
    transient runs under are a manifest knob, because at ngspice's defaults
    the timestep controller's own error shows up in a free-running ring's
    edge times as period "jitter" of the same order as row 9's bound."""

    def _manifest(self, options):
        block = {"node": "CLK", "tran_step": "200p", "tran_stop": "50u"}
        if options is not None:
            block["options"] = options
        return {"measure": block}

    def test_absent_block_leaves_the_control_block_byte_for_byte_unchanged(self):
        spec = measure.MeasureSpec.from_manifest(self._manifest(None))
        self.assertEqual(spec.sim_options, ())
        self.assertIsNone(spec.options_card)
        text = measure.build_control_block(spec)
        self.assertNotIn(".options", text)
        self.assertTrue(text.startswith(".control\n"))

    def test_options_are_emitted_as_one_card_ahead_of_the_analysis(self):
        spec = measure.MeasureSpec.from_manifest(
            self._manifest({"reltol": "1e-4", "method": 2})
        )
        self.assertEqual(spec.sim_options, (("reltol", "1e-4"), ("method", "2")))
        text = measure.build_control_block(spec)
        self.assertTrue(text.startswith(".options reltol=1e-4 method=2\n"), text)
        self.assertLess(text.index(".options"), text.index(".control"))

    def test_options_precede_initial_conditions(self):
        m = self._manifest({"reltol": "1e-4"})
        m["measure"]["ic"] = ["v(x)=0"]
        text = measure.build_control_block(measure.MeasureSpec.from_manifest(m))
        self.assertLess(text.index(".options"), text.index(".ic v(x)=0"))

    def test_non_object_block_is_refused(self):
        with self.assertRaises(measure.MeasureError):
            measure.MeasureSpec.from_manifest(self._manifest(["reltol=1e-4"]))

    def test_value_that_could_smuggle_a_second_card_is_refused(self):
        for bad in ("1e-4\n.tran 1n 1n", "1e-4 abstol=1", "", True, None, [1]):
            with self.subTest(value=bad):
                with self.assertRaises(measure.MeasureError):
                    measure.MeasureSpec.from_manifest(self._manifest({"reltol": bad}))

    def test_non_identifier_name_is_refused(self):
        for bad in ("rel tol", "reltol=1", "1reltol", ""):
            with self.subTest(name=bad):
                with self.assertRaises(measure.MeasureError):
                    measure.MeasureSpec.from_manifest(self._manifest({bad: "1e-4"}))

    def test_tran_max_step_is_the_fourth_positional_tran_argument(self):
        m = self._manifest(None)
        m["measure"]["tran_step"] = "20p"
        m["measure"]["tran_max_step"] = "200p"
        spec = measure.MeasureSpec.from_manifest(m)
        self.assertEqual(spec.tran_max_step, "200p")
        text = measure.build_control_block(spec)
        self.assertIn("tran 20p 50u 0 200p\n", text)
        # The dump grid is still tran_step, not the step cap.
        self.assertIn("linearize v(CLK)\n", text)

    def test_tran_max_step_composes_with_uic(self):
        m = self._manifest(None)
        m["measure"]["tran_max_step"] = "200p"
        m["measure"]["uic"] = True
        text = measure.build_control_block(measure.MeasureSpec.from_manifest(m))
        self.assertIn("tran 200p 50u 0 200p uic\n", text)

    def test_absent_tran_max_step_leaves_the_tran_card_unchanged(self):
        spec = measure.MeasureSpec.from_manifest(self._manifest(None))
        self.assertIsNone(spec.tran_max_step)
        self.assertIn("tran 200p 50u\n", measure.build_control_block(spec))

    def test_bad_tran_max_step_is_refused(self):
        for bad in ("fast", "0", "-1p"):
            with self.subTest(value=bad):
                m = self._manifest(None)
                m["measure"]["tran_max_step"] = bad
                with self.assertRaises(measure.MeasureError):
                    measure.MeasureSpec.from_manifest(m)

    def test_record_states_the_accuracy_knobs_only_when_declared(self):
        from harness import report

        plain = measure.MeasureSpec.from_manifest(self._manifest(None))
        self.assertIsNone(report._accuracy_line(plain))
        m = self._manifest({"reltol": "1e-4"})
        m["measure"]["tran_step"] = "20p"
        m["measure"]["tran_max_step"] = "200p"
        line = report._accuracy_line(measure.MeasureSpec.from_manifest(m))
        self.assertIn("`.options reltol=1e-4`", line)
        self.assertIn("capped at 200p", line)
        self.assertIn("20p dump grid", line)

    def test_seed_is_reserved_for_the_monte_carlo_runner(self):
        for name in ("seed", "SEED"):
            with self.subTest(name=name):
                with self.assertRaises(measure.MeasureError):
                    measure.MeasureSpec.from_manifest(self._manifest({name: 7}))


if __name__ == "__main__":
    unittest.main()
