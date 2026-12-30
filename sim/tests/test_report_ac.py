#!/usr/bin/env python3
"""Text coverage for sim/harness/report_ac.py -- the AC loop-response renderer.

The AC record (sim/loop-ac/records/) is evidence a reader is expected to
trust, so its criteria bullets, loop-gain design-point table, per-PVT
measurement table and worst-case-across-PVT table get committed assertions
on their *text*: the units (`uA`, `MHz/V`, `kHz`, `deg`), the DRAFT-bounds
wording in each of its four manifest variants, the row-6/row-7 annotation
columns, and the no-crossover dashes. Before this module the only coverage
was `test_report_split.py`'s partition check, which names the three
renderers but never calls them (issue #662).

Fixtures follow `test_acmeasure.py`: an `AcSpec` built by
`acmeasure.AcSpec.from_manifest` from an in-memory `ac` block, plus
`AcMeasurement` / `PointResult` values built in memory -- no ngspice, no
PDK, no xschem. Tests call the criteria and table renderers through
`harness.report` and the extremes helper through `harness.report_ac`,
capturing their output with `lines.append`.

    python3 -m unittest discover -s sim/tests -p 'test_report_ac.py' -v
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

SIM_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SIM_DIR))

from harness import acmeasure, report, report_ac, runner  # noqa: E402
from harness.corners import PvtPoint  # noqa: E402

NOTE = "the DUT is the loop filter alone"

LOOP_GAIN = (
    {"label": "g0", "icp_a": 10e-6, "kvco_hz_per_v": 1101e6, "n_divide": 20,
     "basis": "design/loop-filter/DESIGN.md"},
    {"label": "g1", "icp_a": 5e-6, "kvco_hz_per_v": 460e6, "n_divide": 20,
     "basis": "hand assumption"},
)

DESIGN_HEADER = "  | Label | Icp | Kvco | N | A | Basis |"
MEAS_HEADER = (
    "  | Corner | Temp (C) | Loop-gain point | f_c | Phase margin | Gain margin "
    "| Row 6 | Row 7 |"
)
EXTREMES_HEADER = (
    "  | Loop-gain point | Min phase margin (corner) | Max f_c (corner) "
    "| Points with no crossover |"
)


def ac_block(**overrides) -> dict:
    """The `ac` block of a manifest with both DRAFT bounds stated."""
    block = {
        "node": "phi",
        "source": "I1",
        "f_start": "100",
        "f_stop": "100meg",
        "points_per_decade": 40,
        "f_ref_hz": 8e6,
        "phase_margin_floor_deg": 45,
        "f_c_ceiling_frac_of_f_ref": 0.1,
        "loop_gain": [dict(g) for g in LOOP_GAIN],
    }
    block.update(overrides)
    return block


def spec(block: dict | None = None) -> acmeasure.AcSpec:
    return acmeasure.AcSpec.from_manifest({"ac": block if block is not None else ac_block()})


def measurement(
    label,
    *,
    crossed=True,
    crossover_hz=452.3e3,
    phase_margin_deg=56.0,
    gain_margin_db=25.4,
    meets_pm_floor=True,
    meets_fc_ceiling=True,
) -> acmeasure.AcMeasurement:
    """One in-memory `AcMeasurement`, shaped as `measure_ac_response` builds it:
    a no-crossover point carries no numbers and no row-6/row-7 annotation."""
    if not crossed:
        crossover_hz = phase_margin_deg = gain_margin_db = None
        meets_pm_floor = meets_fc_ceiling = None
    return acmeasure.AcMeasurement(
        label=label,
        gain_point=None,
        crossed=crossed,
        crossing_count=1 if crossed else 0,
        crossover_hz=crossover_hz,
        phase_at_crossover_deg=(
            None if phase_margin_deg is None else phase_margin_deg - 180.0
        ),
        phase_margin_deg=phase_margin_deg,
        gain_margin_db=gain_margin_db,
        gain_margin_hz=None,
        meets_pm_floor=meets_pm_floor,
        meets_fc_ceiling=meets_fc_ceiling,
        note="n",
        passed=True,
    )


def point(corner: str, temp_c: float) -> PvtPoint:
    return PvtPoint(corner=corner, temp_c=temp_c, supply_v=1.8)


def result(p: PvtPoint, *measurements) -> runner.PointResult:
    return runner.PointResult(point=p, passed=True, reason="ok", measurements=tuple(measurements))


def render(renderer, *args) -> list:
    """Call a renderer the way `report.render` does: with `lines.append`."""
    lines = []
    renderer(lines.append, *args)
    return lines


def criteria(block: dict | None = None) -> list:
    return render(report._render_ac_criteria, spec(block), NOTE)


def criteria_text(block: dict | None = None) -> str:
    return "\n".join(criteria(block))


class RenderAcCriteriaTests(unittest.TestCase):
    """`_render_ac_criteria`: the "Methodology / criteria / limitations" bullets."""

    def test_plumbing_criterion_names_the_completion_marker(self):
        self.assertIn(
            "  - Per-point criterion, part 1 (plumbing): ngspice exits 0, prints "
            "the harness's analysis-completion marker (`sim/harness: analysis "
            "complete`, echoed by the injected `.control` block -- ngspice does "
            'not print its own "Total analysis time" banner for a control-driven '
            "analysis), and emits no `Error:` line.",
            criteria(),
        )

    def test_measurement_criterion_names_the_node_and_the_swept_band_with_units(self):
        self.assertIn(
            "  - Per-point criterion, part 2 (measurement): the open-loop gain "
            "`v(phi)` falls through unity somewhere inside the swept band "
            "(100 Hz to 100 MHz), for every swept loop-gain point, so a crossover "
            "frequency and a phase margin exist to report. A swept point with no "
            "crossing is reported as **no crossover**, with no loop bandwidth or "
            "phase margin attributed to it.",
            criteria(),
        )

    def test_linearized_model_bullet_says_z_is_simulated_for_real_and_a_is_swept(self):
        text = criteria_text()
        self.assertIn(
            "`Z(s)` -- the loop filter's transimpedance -- is **simulated for "
            "real** from `design/loop-filter`'s own sky130 R/C network",
            text,
        )
        self.assertIn(
            "Everything else collapses into the single scalar `A = Icp*Kvco/N`, "
            "applied as the AC magnitude of the injected current source and "
            "**swept parametrically** over the design points listed below",
            text,
        )
        self.assertIn(
            "The `1/s` VCO phase integrator is an ideal VCCS into a 1 F "
            "capacitor in the testbench, not a device model.",
            text,
        )

    def test_evidence_meaning_bullet_says_the_charge_pump_and_vco_are_not_simulated(self):
        text = criteria_text()
        self.assertIn(
            "It does **not** simulate the charge pump's or VCO's own "
            "small-signal behaviour",
            text,
        )
        self.assertIn(
            "their per-corner gain variation (that is `sim/vco`'s record, "
            "cited in the loop-gain table's basis column), charge-pump "
            "non-idealities (finite output impedance, `UP`/`DN` mismatch, "
            "dead-zone), or any sampled-loop correction beyond the "
            "continuous-time approximation.",
            text,
        )

    def test_measurement_method_bullet_names_the_injected_analysis(self):
        text = criteria_text()
        self.assertIn(
            "`alter @i1[acmag]` + one `ac dec 40 100 100meg` + one `wrdata` per "
            "swept loop-gain point",
            text,
        )
        self.assertIn("reports phase margin as `180 deg + arg T` there", text)

    def test_both_draft_bounds_are_stated_with_units_and_reported_not_enforced(self):
        self.assertEqual(
            [
                "  - DRAFT bounds shown alongside each measurement: phase margin "
                ">= 45 deg (`spec/target-spec.md` row 7, DRAFT); f_c < 800 kHz "
                "(row 6's `f_c < f_ref/10` at f_ref = 8 MHz, DRAFT). These are "
                "**reported, not enforced** -- this manifest does not gate its "
                "verdict on them, because rows 6 and 7 are DRAFT, not ratified, "
                "and a harness PASS must never read as a ratification (nor a FAIL "
                "as a demand to relax a target). A measurement that misses a DRAFT "
                "bound is recorded as a miss.",
                f"  - DUT / limitations: {NOTE}",
            ],
            criteria()[-2:],
        )

    def test_gate_on_bounds_opts_into_the_gating_language(self):
        self.assertEqual(
            [
                "  - DRAFT bounds shown alongside each measurement: phase margin "
                ">= 45 deg (`spec/target-spec.md` row 7, DRAFT); f_c < 800 kHz "
                "(row 6's `f_c < f_ref/10` at f_ref = 8 MHz, DRAFT). These are "
                "**reported, not enforced** by the reducer, but this manifest opts "
                "in to gating on them.",
                f"  - DUT / limitations: {NOTE}",
            ],
            criteria(ac_block(gate_on_bounds=True))[-2:],
        )

    def test_no_bounds_drops_the_draft_bounds_bullet_but_keeps_the_dut_note(self):
        omitted = ac_block()
        for key in ("phase_margin_floor_deg", "f_c_ceiling_frac_of_f_ref"):
            del omitted[key]
        variants = {
            "explicit null": ac_block(phase_margin_floor_deg=None, f_c_ceiling_frac_of_f_ref=None),
            "keys omitted": omitted,
            "no f_ref either": ac_block(
                phase_margin_floor_deg=None, f_c_ceiling_frac_of_f_ref=None, f_ref_hz=None
            ),
        }
        for name, block in variants.items():
            with self.subTest(variant=name):
                lines = criteria(block)
                self.assertEqual([], [ln for ln in lines if "DRAFT bounds shown" in ln])
                self.assertEqual([f"  - DUT / limitations: {NOTE}"], lines[-1:])
                # Five fixed bullets, then the DUT note: no sixth, bounds, bullet.
                self.assertEqual(6, len(lines))

    def test_one_bound_stated_makes_a_single_clause_bullet(self):
        for name, block, clause, absent in (
            (
                "floor only",
                ac_block(f_c_ceiling_frac_of_f_ref=None),
                "  - DRAFT bounds shown alongside each measurement: phase margin "
                ">= 45 deg (`spec/target-spec.md` row 7, DRAFT). These are "
                "**reported, not enforced** -- ",
                "f_c <",
            ),
            (
                "ceiling only",
                ac_block(phase_margin_floor_deg=None),
                "  - DRAFT bounds shown alongside each measurement: f_c < 800 kHz "
                "(row 6's `f_c < f_ref/10` at f_ref = 8 MHz, DRAFT). These are "
                "**reported, not enforced** -- ",
                "phase margin >=",
            ),
        ):
            with self.subTest(variant=name):
                bounds = [ln for ln in criteria(block) if ln.startswith("  - DRAFT bounds")]
                self.assertEqual(1, len(bounds))
                self.assertTrue(bounds[0].startswith(clause), bounds[0])
                self.assertNotIn(absent, bounds[0])
                self.assertNotIn("; ", bounds[0])

    def test_require_crossover_false_says_the_criterion_is_reported_not_gated(self):
        self.assertIn(
            "**no crossover**, with no loop bandwidth or phase margin attributed "
            "to it. (Reported, but not gated on, for this manifest.)",
            criteria_text(ac_block(require_crossover=False)),
        )

    def test_default_criterion_carries_no_not_gated_qualifier(self):
        for name, block in (("omitted", ac_block()), ("explicit true", ac_block(require_crossover=True))):
            with self.subTest(variant=name):
                text = criteria_text(block)
                self.assertIn("phase margin attributed to it.\n", text)
                self.assertNotIn("Reported, but not gated on", text)

    def test_the_dut_note_is_the_last_bullet_verbatim(self):
        self.assertEqual(f"  - DUT / limitations: {NOTE}", criteria()[-1])


class RenderAcTablesTests(unittest.TestCase):
    """`_render_ac_tables`: the loop-gain design-point table and the per-point table."""

    def test_design_point_rows_carry_label_units_and_basis(self):
        lines = render(report._render_ac_tables, [], spec())
        self.assertIn(DESIGN_HEADER, lines)
        self.assertIn("  |---|---|---|---|---|---|", lines)
        self.assertIn(
            "  | `g0` | 10 uA | 1101 MHz/V | 20 | 550.5 | design/loop-filter/DESIGN.md |",
            lines,
        )
        self.assertIn("  | `g1` | 5 uA | 460 MHz/V | 20 | 115 | hand assumption |", lines)

    def test_measurement_row_cells_in_order_with_units(self):
        results = [result(point("tt", 27.0), measurement("g0"), measurement("g1"))]
        lines = render(report._render_ac_tables, results, spec())
        self.assertIn(MEAS_HEADER, lines)
        self.assertIn("  |---|---|---|---|---|---|---|---|", lines)
        self.assertEqual(
            ["  | tt | 27 | `g0` | 452.3 kHz | 56.0 deg | 25.4 dB | meets | meets |",
             "  | tt | 27 | `g1` | 452.3 kHz | 56.0 deg | 25.4 dB | meets | meets |"],
            [ln for ln in lines if ln.startswith("  | tt | 27 |")],
        )

    def test_row6_and_row7_are_distinct_columns(self):
        # Row 6 is the f_c ceiling, row 7 the phase-margin floor. One measurement
        # misses each bound on its own, so a renderer that swaps the two columns
        # writes `meets | **miss**` where this expects `**miss** | meets`.
        over_ceiling = measurement("g0", crossover_hz=900e3, meets_fc_ceiling=False)
        under_floor = measurement("g1", phase_margin_deg=40.0, meets_pm_floor=False)
        results = [result(point("tt", 27.0), over_ceiling, under_floor)]
        lines = render(report._render_ac_tables, results, spec())
        self.assertIn(
            "  | tt | 27 | `g0` | 900 kHz | 56.0 deg | 25.4 dB | **miss** | meets |",
            lines,
        )
        self.assertIn(
            "  | tt | 27 | `g1` | 452.3 kHz | 40.0 deg | 25.4 dB | meets | **miss** |",
            lines,
        )
        self.assertEqual(
            ["  | tt | 27 | `g0` | 900 kHz | 56.0 deg | 25.4 dB | **miss** | meets |",
             "  | tt | 27 | `g1` | 452.3 kHz | 40.0 deg | 25.4 dB | meets | **miss** |"],
            [ln for ln in lines if ln.startswith("  | tt | 27 | `")],
        )

    def test_no_crossover_row_has_dashes_for_every_unavailable_measurement(self):
        results = [result(point("ss", 125.0), measurement("g0", crossed=False))]
        lines = render(report._render_ac_tables, results, spec())
        self.assertIn("  | ss | 125 | `g0` | - | - | - | - | - |", lines)
        self.assertNotIn("**miss**", "\n".join(lines))

    def test_missing_gain_margin_and_unstated_bounds_render_as_dashes(self):
        no_gm = measurement("g0", gain_margin_db=None, meets_pm_floor=None, meets_fc_ceiling=None)
        lines = render(report._render_ac_tables, [result(point("tt", 27.0), no_gm)], spec())
        self.assertIn("  | tt | 27 | `g0` | 452.3 kHz | 56.0 deg | - | - | - |", lines)

    def test_fewer_measurements_than_loop_gain_points_gets_a_remaining_row(self):
        results = [result(point("tt", 27.0), measurement("g0"))]
        lines = render(report._render_ac_tables, results, spec())
        rows = [ln for ln in lines if ln.startswith("  | tt | 27 |")]
        self.assertEqual(
            [
                "  | tt | 27 | `g0` | 452.3 kHz | 56.0 deg | 25.4 dB | meets | meets |",
                "  | tt | 27 | (remaining) | - | - | - | - | - |",
            ],
            [ln.rstrip() for ln in rows],
        )

    def test_row6_row7_footnote_says_annotations_not_verdict(self):
        lines = render(report._render_ac_tables, [], spec())
        self.assertIn(
            "  The `Row 6` / `Row 7` columns compare each measurement against "
            "`spec/target-spec.md`'s **DRAFT** bounds for loop bandwidth and phase "
            "margin. They are annotations on the data, not a verdict: no row here "
            "is ratified, and per `CLAUDE.md` ratification is a separate "
            "decision-record act argued on its own merits.",
            lines,
        )

    def test_tables_come_in_record_order(self):
        lines = render(report._render_ac_tables, [], spec())
        headings = [ln for ln in lines if ln.startswith("- **")]
        self.assertEqual(
            [
                "- **Swept loop-gain design points** (`A = Icp * Kvco / N`, applied as the "
                "injected AC magnitude):",
                "- **Loop-dynamics measurements** (one row per PVT point x loop-gain point):",
                "- **Worst case across the PVT matrix, per loop-gain point**:",
            ],
            headings,
        )
        self.assertEqual(
            [DESIGN_HEADER, MEAS_HEADER, EXTREMES_HEADER],
            [ln for ln in lines if ln in (DESIGN_HEADER, MEAS_HEADER, EXTREMES_HEADER)],
        )


class RenderAcExtremesTests(unittest.TestCase):
    """The worst-case-across-PVT table. `_render_ac_tables` ends by calling
    `_render_ac_extremes`, so the three-corner row is asserted through the
    former, exactly as a record carries it."""

    @staticmethod
    def three_corners():
        worst_pm = result(
            point("ss", 125.0),
            measurement("g0", phase_margin_deg=40.0, crossover_hz=500e3, meets_pm_floor=False),
            measurement("g1", phase_margin_deg=50.0, crossover_hz=300e3),
        )
        best_fc = result(
            point("ff", -40.0),
            measurement("g0", phase_margin_deg=55.0, crossover_hz=900e3),
            measurement("g1", phase_margin_deg=60.0, crossover_hz=2e6),
        )
        no_cross = result(
            point("tt", 27.0), measurement("g0", crossed=False), measurement("g1", crossed=False)
        )
        return [worst_pm, best_fc, no_cross]

    def test_min_pm_and_max_fc_are_picked_independently_and_count_no_crossovers(self):
        lines = render(report._render_ac_tables, self.three_corners(), spec())
        table = lines[lines.index(EXTREMES_HEADER):]
        self.assertEqual("  |---|---|---|---|", table[1])
        # The minimum phase margin sits at ss/125C and the maximum crossover at
        # ff/-40C: each extreme is reduced on its own, not read off one point.
        self.assertEqual(
            ["  | `g0` | 40.0 deg (ss/125C) | 900 kHz (ff/-40C) | 1 |",
             "  | `g1` | 50.0 deg (ss/125C) | 2 MHz (ff/-40C) | 1 |"],
            table[2:4],
        )

    def test_extremes_table_is_emitted_once_and_closes_the_tables(self):
        heading = "- **Worst case across the PVT matrix, per loop-gain point**:"
        lines = render(report._render_ac_tables, self.three_corners(), spec())
        self.assertEqual(1, lines.count(heading))
        self.assertLess(
            lines.index("- **Loop-dynamics measurements** (one row per PVT point x loop-gain point):"),
            lines.index(heading),
        )
        self.assertEqual(["  |---|---|---|---|",
                          "  | `g0` | 40.0 deg (ss/125C) | 900 kHz (ff/-40C) | 1 |",
                          "  | `g1` | 50.0 deg (ss/125C) | 2 MHz (ff/-40C) | 1 |", ""],
                         lines[-4:])

    def test_direct_call_matches_what_the_tables_emit(self):
        heading = "- **Worst case across the PVT matrix, per loop-gain point**:"
        through_tables = render(report._render_ac_tables, self.three_corners(), spec())
        direct = render(report_ac._render_ac_extremes, self.three_corners(), spec())
        self.assertEqual(
            through_tables[through_tables.index(heading):],
            direct[direct.index(heading):],
        )

    def test_no_crossover_anywhere_gives_dashes_and_counts_only_reported_points(self):
        results = [
            result(point("ss", 125.0), measurement("g0", crossed=False)),
            result(point("ff", -40.0), measurement("g0", crossed=False)),
            result(point("tt", 27.0), measurement("g0", crossed=False)),
        ]
        self.assertEqual(
            [
                "",
                "- **Worst case across the PVT matrix, per loop-gain point**:",
                "",
                EXTREMES_HEADER,
                "  |---|---|---|---|",
                # g1 was never measured at these points, so it is not a "no crossover".
                "  | `g0` | - | - | 3 |",
                "  | `g1` | - | - | 0 |",
                "",
            ],
            render(report_ac._render_ac_extremes, results, spec()),
        )

    def test_a_point_with_no_measurements_is_skipped(self):
        results = [
            result(point("ss", 125.0), measurement("g0", phase_margin_deg=40.0, crossover_hz=500e3)),
            runner.PointResult(point=point("ff", -40.0), passed=False, reason="timed out"),
        ]
        self.assertEqual(
            ["  | `g0` | 40.0 deg (ss/125C) | 500 kHz (ss/125C) | 0 |", "  | `g1` | - | - | 0 |"],
            [ln for ln in render(report_ac._render_ac_extremes, results, spec())
             if ln.startswith("  | `g")],
        )


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
