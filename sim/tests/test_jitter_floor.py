#!/usr/bin/env python3
"""Unit tests for sim/pll-lock-mc/analysis/jitter_floor.py.

No PDK, ngspice or xschem required. Two kinds of case here:

1. **Drift detection against the real evidence.** The committed restatement
   (`sim/pll-lock-mc/analysis/jitter-floor/restatement.md`) is re-derived from
   the committed records and compared, which is the check `sim/README.md`
   requires of an `analysis/` directory -- so a record added to
   `sim/jitter-floor/records/`, or a drift in the Monte Carlo record's figures,
   fails here rather than leaving a stale derived document in the tree.
2. **Refusals, driven from synthetic records built in a temp directory.** The
   script's value is that it will not restate against inputs it cannot line up
   (a floor record that does not say which variant it is, a draw with no floor
   variant at its own period, a floor record set spanning two dump grids), so
   those refusals are asserted rather than assumed.

    python3 -m unittest discover -s sim/tests -v
"""

from __future__ import annotations

import math
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.test_support import load_module  # noqa: E402

SCRIPT_PATH = REPO_ROOT / "sim" / "pll-lock-mc" / "analysis" / "jitter_floor.py"
MC_RECORD = REPO_ROOT / "sim" / "pll-lock-mc" / "records" / "20260924-222341-a9375a5.md"
FLOOR_EXPERIMENT = REPO_ROOT / "sim" / "jitter-floor"
CALIBRATION_EXPERIMENT = REPO_ROOT / "sim" / "jitter-calibration"
RESTATEMENT = (
    REPO_ROOT / "sim" / "pll-lock-mc" / "analysis" / "jitter-floor" / "restatement.md"
)

# sim/pll-lock-mc/analysis/ is not an importable package (hyphens in the slug),
# so the module is loaded from its path -- the same pattern
# sim/tests/test_yield_evidence.py and sim/tests/test_pushing.py use.
jitter_floor = load_module("jitter_floor", SCRIPT_PATH)

import analysis_common  # noqa: E402  (on sys.path once the script above has loaded)


FLOOR_RECORD_TEMPLATE = """# Record {record_id}

- **Record ID**: {record_id}
- **Methodology / criteria / limitations**:
  - DUT / limitations: {variant_line}
- **Result**:

  | Corner | Temp (C) | Supply (V) | Verdict | f_out | Duty | Detail |
  |---|---|---|---|---|---|---|
  | tt | 27 | 1.80 | PASS | 255.3 MHz | 50.0% | f_out 255.3 MHz, duty 50.0%, \
period jitter {pct}% RMS over 12764 cycles |
"""

CORNER_NETLIST_TEMPLATE = """** synthetic per-point netlist
VCLK CLK GND pulse(0 1.8 0 {edge} {edge} 1.9385n {period})
R1 CLK GND 1k m=1
.temp 27
.control
tran {step} 50u
linearize v(CLK)
wrdata tt_27c_1.80v-point000.raw v(CLK)
.endc
.end
"""


def write_floor_record(
    experiment: Path,
    *,
    record_id: str,
    variant: str = "A3",
    pct: float = 2.371,
    period: str = "3.9170n",
    edge: str = "20p",
    step: str = "200p",
    variant_line: str | None = None,
) -> None:
    """One synthetic `sim/jitter-floor`-shaped record plus its corner netlist."""
    (experiment / "records").mkdir(parents=True, exist_ok=True)
    (experiment / "corners" / record_id).mkdir(parents=True, exist_ok=True)
    if variant_line is None:
        variant_line = f"THIS RECORD'S VARIANT: {variant} -- synthetic."
    (experiment / "records" / f"{record_id}.md").write_text(
        FLOOR_RECORD_TEMPLATE.format(
            record_id=record_id, variant_line=variant_line, pct=pct
        )
    )
    (experiment / "corners" / record_id / "tt_27c_1.80v.spice").write_text(
        CORNER_NETLIST_TEMPLATE.format(edge=edge, period=period, step=step)
    )


CALIBRATION_RECORD_TEMPLATE = """# Record {record_id}

- **Record ID**: {record_id}
- **Methodology / criteria / limitations**:
  - DUT / limitations: {variant_line}
- **Result**:

  | Corner | Temp (C) | Supply (V) | Verdict | f_out | Duty | Detail |
  |---|---|---|---|---|---|---|
  | tt | 27 | 1.80 | PASS | 255.3 MHz | 50.0% | f_out 255.3 MHz, duty 50.0%, \
period jitter {pct}% RMS over {cycles} cycles |
"""


def _pwl_points(period_s: float, edge_s: float, cycles: int) -> list[tuple[float, float]]:
    """A synthetic, exactly-periodic PWL rising-edge schedule (no injected jitter).

    This test only exercises period matching, never a reported-vs-injected
    figure, so an exact period rather than a jittered one keeps the fixture
    simple; `injected_from_pwl` does not care which it is handed. Requires
    `edge_s < period_s / 2` so the rising and falling edges never overlap.
    """
    v_low, v_high = 0.0, 1.8
    points: list[tuple[float, float]] = [(0.0, v_low)]
    t = 0.0
    for _ in range(cycles + 1):
        points.append((t + edge_s, v_high))  # rising edge ends
        points.append((t + period_s - edge_s, v_high))  # falling edge starts
        t += period_s
        points.append((t, v_low))  # falling edge ends / next low hold starts
    return points


def _pwl_card(points: list[tuple[float, float]]) -> str:
    lines = ["VCLK CLK GND pwl("]
    for i in range(0, len(points), 2):
        pair = points[i : i + 2]
        fields = " ".join(f"{t * 1e9:.6f}n {v:g}" for t, v in pair)
        lines.append(f"+ {fields}")
    lines.append("+ )")
    return "\n".join(lines) + "\n"


def write_calibration_record(
    experiment: Path,
    *,
    record_id: str,
    variant: str = "J05a",
    pct: float = 2.375,
    period_s: float = 3.9170e-9,
    edge_s: float = 20e-12,
    cycles: int = 5,
    step: str = "200p",
    detail_cycles: int | None = None,
) -> None:
    """One synthetic `sim/jitter-calibration`-shaped record plus its netlist.

    `detail_cycles` lets the record's Detail cell report a population the
    committed schedule does not hold -- the mismatch fixture the shared
    cycle-count check exists to refuse.
    """
    (experiment / "records").mkdir(parents=True, exist_ok=True)
    (experiment / "corners" / record_id).mkdir(parents=True, exist_ok=True)
    variant_line = f"THIS RECORD'S VARIANT: {variant} -- synthetic."
    (experiment / "records" / f"{record_id}.md").write_text(
        CALIBRATION_RECORD_TEMPLATE.format(
            record_id=record_id,
            variant_line=variant_line,
            pct=pct,
            cycles=cycles if detail_cycles is None else detail_cycles,
        )
    )
    netlist = (
        "** synthetic per-point netlist\n"
        f"{_pwl_card(_pwl_points(period_s, edge_s, cycles))}"
        "R1 CLK GND 1k m=1\n"
        ".temp 27\n"
        ".control\n"
        f"tran {step} 1.2u\n"
        "linearize v(CLK)\n"
        "wrdata tt_27c_1.80v-point000.raw v(CLK)\n"
        ".endc\n"
        ".end\n"
    )
    (experiment / "corners" / record_id / "tt_27c_1.80v.spice").write_text(netlist)


MC_RECORD_TEMPLATE = """# Record {record_id}

- **Record ID**: {record_id}
- **Methodology / criteria / limitations**:
  - DUT / limitations: synthetic -- one locked trial per row, the post-lock
    frequency cell in whatever unit the case under test names.
- **Result**:

  | Trial | Seed | Verdict | Locked | Time-to-lock | f_out (post-lock) | Duty | Period jitter | Detail |
  |---|---|---|---|---|---|---|---|---|
{rows}
"""


def write_mc_record(experiment: Path, *, freq_cells: list[str]) -> Path:
    """A synthetic `--mc` record whose trials 1..n all locked at `freq_cells`."""
    experiment.mkdir(parents=True, exist_ok=True)
    rows = "\n".join(
        f"  | {trial} | {trial} | FAIL | yes | 1.00 us | {cell} | 50.0% | "
        f"1.500% (100 cycles) | synthetic |"
        for trial, cell in enumerate(freq_cells, start=1)
    )
    path = experiment / "records" / "20260101-000000-abcdef0.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        MC_RECORD_TEMPLATE.format(record_id="20260101-000000-abcdef0", rows=rows)
    )
    return path


class CommittedEvidenceTests(unittest.TestCase):
    """The committed restatement must still be what the committed records say."""

    def test_the_committed_restatement_matches_the_committed_records(self):
        self.assertTrue(RESTATEMENT.is_file(), f"{RESTATEMENT} is missing")
        self.assertEqual(jitter_floor.main(["--check"]), 0)

    def test_the_monte_carlo_record_still_parses_into_locked_draws(self):
        mc = jitter_floor.parse_mc_record(MC_RECORD)
        self.assertEqual(mc["record_id"], "20260924-222341-a9375a5")
        # Three of five draws locked and carry a jitter figure; the two that
        # never locked carry none, per row 9 being a post-lock quantity.
        self.assertEqual([d["trial"] for d in mc["draws"]], [2, 3, 5])
        for draw in mc["draws"]:
            self.assertGreater(draw["jitter_frac"], 0.01)
            self.assertGreater(draw["cycles"], 20)

    def test_every_committed_floor_record_shares_one_dump_grid(self):
        floors = jitter_floor.parse_floor_records(FLOOR_EXPERIMENT)
        self.assertEqual(len(floors), 5)
        self.assertEqual({f["step_s"] for f in floors}, {200e-12})
        self.assertEqual(
            sorted(f["variant"] for f in floors), ["A1", "A2", "A3", "B", "C"]
        )
        # The variant whose edge the grid resolves reports no floor at all.
        resolved = [f for f in floors if f["edge_s"] >= 2 * f["step_s"]]
        self.assertTrue(resolved)
        for f in resolved:
            self.assertEqual(f["floor_frac"], 0.0)

    def test_calibration_covers_trials_2_and_5s_periods_today(self):
        # Committed evidence for which of issue #193's two Decline grounds
        # applies per draw. sim/jitter-calibration runs two period families:
        # 3.9170 ns (issue #185, trial 5's period) and 3.9952 ns (issue #197,
        # trial 2's). Trial 3's own 3.9904 ns is still unvisited, so the
        # cross-period-extrapolation ground still applies to it and to nothing
        # else -- which is exactly what the rendered restatement now says per
        # draw. A future family at 3.9904 ns is expected to change this test
        # (and the rendered document with it), not to be worked around.
        mc = jitter_floor.parse_mc_record(MC_RECORD)
        cal = jitter_floor.parse_calibration_records(CALIBRATION_EXPERIMENT)
        self.assertEqual(len(cal), 18)
        periods = sorted({round(c["period_s"], 15) for c in cal})
        self.assertEqual(len(periods), 2, f"expected two calibration periods, got {periods}")
        for period_s, expected_ns in zip(periods, (3.9170, 3.9952)):
            self.assertAlmostEqual(1e9 * period_s, expected_ns, places=3)
        coverage = {
            draw["trial"]: bool(
                jitter_floor.calibration_variants_at(1.0 / draw["freq_hz"], cal)
            )
            for draw in mc["draws"]
        }
        self.assertEqual(coverage, {2: True, 3: False, 5: True})


class ParseMcRecordTests(unittest.TestCase):
    """A locked trial's post-lock frequency is read through the shared
    `analysis_common.parse_hz`, so it is accepted in every unit
    `sim/harness/measure.format_hz` renders -- not only the `MHz` the one
    committed record happens to carry -- and anything unreadable stays the
    same trial-specific refusal it always was."""

    def _parse(self, freq_cells: list[str]) -> dict:
        with tempfile.TemporaryDirectory() as tmp:
            path = write_mc_record(Path(tmp) / "pll-lock-mc", freq_cells=freq_cells)
            return jitter_floor.parse_mc_record(path)

    def test_every_unit_the_harness_renders_is_accepted(self):
        mc = self._parse(["250.3 MHz", "1.023 GHz", "999.4 kHz", "500.0 Hz"])
        self.assertEqual([d["trial"] for d in mc["draws"]], [1, 2, 3, 4])
        for draw, expected_hz in zip(mc["draws"], (250.3e6, 1.023e9, 999.4e3, 500.0)):
            self.assertAlmostEqual(draw["freq_hz"], expected_hz, places=3)

    def test_an_unreadable_locked_frequency_is_refused_by_trial(self):
        # A dash, a non-numeric token, a unit the harness never renders and a
        # zero are all "no readable frequency for this locked trial": the same
        # trial-specific refusal -- never a raw ValueError, never a zero
        # frequency reaching `1/f`.
        for cell in ("-", "abc MHz", "0 MHz", "12 Foo"):
            with self.subTest(cell=cell):
                with self.assertRaises(jitter_floor.AnalysisError) as ctx:
                    self._parse([cell])
                message = str(ctx.exception)
                self.assertIn("locked trial 1 has an unreadable f_out", message)
                self.assertIn(repr(cell), message)


class TableRowsTests(unittest.TestCase):
    def test_reads_rows_after_matching_header(self):
        text = """| Unrelated |
| Trial | Seed |
| :--- | ---: |
|  1  |  17  |

| 2 | 18 |
"""
        self.assertEqual(
            analysis_common.table_rows(text, ["Trial", "Seed"]),
            [["1", "17"], ["2", "18"]],
        )

    def test_missing_header_reports_optional_path(self):
        message = "record has no result table with the expected header"
        for path, expected in [
            (None, message),
            (Path("record.md"), f"record.md: {message}"),
        ]:
            with self.subTest(path=path):
                with self.assertRaises(analysis_common.AnalysisError) as error:
                    analysis_common.table_rows(
                        "| Seed | Trial |", ["Trial", "Seed"], path
                    )
                self.assertEqual(str(error.exception), expected)

    def test_wrong_column_count_reports_record_and_row(self):
        with self.assertRaises(analysis_common.AnalysisError) as error:
            analysis_common.table_rows(
                "| Trial | Seed |\n| 1 |", ["Trial", "Seed"], Path("bad.md")
            )
        self.assertEqual(
            str(error.exception), "bad.md: result row has 1 cells: '| 1 |'"
        )


class EmitDocumentTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.output = Path(tmp.name) / "nested" / "report.md"
        self.display_path = analysis_common.repo_rel(self.output)
        self.text = "derived report"

    def emit(self, *, write=False, check=False):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            status = analysis_common.emit_document(
                self.output, self.text, write=write, check=check, prog="analysis.py"
            )
        return status, out.getvalue(), err.getvalue()

    def test_write_then_check(self):
        self.assertEqual(self.emit(write=True), (0, f"wrote {self.display_path}\n", ""))
        self.assertEqual(self.output.read_text(), self.text)
        self.assertEqual(
            self.emit(check=True),
            (0, f"OK: {self.display_path} matches the records\n", ""),
        )

    def test_check_missing_document(self):
        self.assertEqual(
            self.emit(check=True),
            (1, "", f"analysis.py: {self.output} is missing -- run --write\n"),
        )
        self.assertFalse(self.output.exists())

    def test_check_drifted_document(self):
        self.output.parent.mkdir()
        self.output.write_text("old report")
        message = (
            f"analysis.py: {self.display_path} does not match what the committed "
            "records re-derive -- re-run --write and read the diff\n"
        )
        self.assertEqual(self.emit(check=True), (1, "", message))
        self.assertEqual(self.output.read_text(), "old report")

    def test_stdout_preserves_text(self):
        self.assertEqual(self.emit(), (0, self.text, ""))
        self.assertFalse(self.output.exists())


class SpiceLiteralTests(unittest.TestCase):
    def test_tran_card_preserves_nanoseconds_and_milli(self):
        self.assertEqual(
            analysis_common.tran_card("tran 2ns 2m", Path("example.spice")),
            (2e-9, 2e-3),
        )

    def test_tran_card_rejects_the_meg_prefix(self):
        for literal in ("2meg", "2MEG", "2MegHz"):
            with (
                self.subTest(literal=literal),
                self.assertRaisesRegex(
                    analysis_common.AnalysisError, "unknown SPICE suffix"
                ),
            ):
                analysis_common.tran_card(f"tran 1n {literal}", Path("example.spice"))

    def test_parses_the_literals_the_committed_netlists_use(self):
        self.assertAlmostEqual(analysis_common.spice_literal("200p"), 200e-12)
        self.assertAlmostEqual(analysis_common.spice_literal("3.9170n"), 3.9170e-9)
        self.assertAlmostEqual(analysis_common.spice_literal("50u"), 50e-6)
        self.assertAlmostEqual(analysis_common.spice_literal("1n"), 1e-9)
        self.assertAlmostEqual(analysis_common.spice_literal("4e-9"), 4e-9)

    def test_rejects_a_literal_it_cannot_read(self):
        for text in ("", "later", "3.9n7", "p200"):
            with self.subTest(text=text):
                with self.assertRaises(jitter_floor.AnalysisError):
                    analysis_common.spice_literal(text)


class RefusalTests(unittest.TestCase):
    def test_a_floor_record_without_a_variant_line_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            experiment = Path(tmp) / "jitter-floor"
            write_floor_record(
                experiment,
                record_id="20260101-000000-abcdef0",
                variant_line="DUT: an ideal pulse source. (no variant declared)",
            )
            with self.assertRaises(jitter_floor.AnalysisError) as ctx:
                jitter_floor.parse_floor_records(experiment)
            self.assertIn("VARIANT", str(ctx.exception))

    def test_floor_records_at_two_different_grids_are_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            experiment = Path(tmp) / "jitter-floor"
            write_floor_record(experiment, record_id="20260101-000000-abcdef0", step="200p")
            write_floor_record(
                experiment, record_id="20260101-000001-abcdef0", variant="D", step="20p"
            )
            with self.assertRaises(jitter_floor.AnalysisError) as ctx:
                jitter_floor.parse_floor_records(experiment)
            self.assertIn("one dump grid", str(ctx.exception))

    def test_a_draw_with_no_floor_variant_at_its_period_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            experiment = Path(tmp) / "jitter-floor"
            # The only variant runs at 3.9170 ns; the draw below ran at 4.9 ns.
            write_floor_record(experiment, record_id="20260101-000000-abcdef0")
            floors = jitter_floor.parse_floor_records(experiment)
            draw = {"trial": 1, "freq_hz": 204.08e6, "jitter_frac": 0.02}
            with self.assertRaises(jitter_floor.AnalysisError) as ctx:
                jitter_floor.match_floor(draw, floors)
            self.assertIn("too far", str(ctx.exception))

    def test_a_floor_record_with_no_committed_netlist_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            experiment = Path(tmp) / "jitter-floor"
            write_floor_record(experiment, record_id="20260101-000000-abcdef0")
            (experiment / "corners" / "20260101-000000-abcdef0" / "tt_27c_1.80v.spice").unlink()
            with self.assertRaises(jitter_floor.AnalysisError) as ctx:
                jitter_floor.parse_floor_records(experiment)
            self.assertIn("per-point netlist", str(ctx.exception))

    def test_a_calibration_population_mismatch_is_refused(self):
        """The calibration record's population check, shared with the curve.

        The Detail cell reports 299 cycles while the committed schedule holds
        300 -- the same one-cycle mismatch `test_jitter_calibration`'s
        RefusalTests exercises through the calibration curve's own reader, and
        which this reader used to accept (it paired the reported RMS with the
        scheduled count and never compared them). Both readers share the check
        in `analysis_common.parse_calibration_point` now, so both must refuse
        the mismatched population before deriving a floor from it.
        """
        with tempfile.TemporaryDirectory() as tmp:
            experiment = Path(tmp) / "jitter-calibration"
            write_calibration_record(
                experiment,
                record_id="20260101-000000-abcdef0",
                cycles=300,
                detail_cycles=299,
            )
            with self.assertRaises(jitter_floor.AnalysisError) as ctx:
                jitter_floor.parse_calibration_records(experiment)
            self.assertIn("same population", str(ctx.exception))


class QuadratureTests(unittest.TestCase):
    """The restatement arithmetic itself, on synthetic inputs."""

    def _restate(
        self, *, measured_frac: float, floor_pct: float, freq_hz: float, cal_records=None
    ):
        with tempfile.TemporaryDirectory() as tmp:
            experiment = Path(tmp) / "jitter-floor"
            write_floor_record(
                experiment,
                record_id="20260101-000000-abcdef0",
                pct=floor_pct,
                period=f"{1e9 / (freq_hz / 1e9) / 1e9:.4f}n",
            )
            floors = jitter_floor.parse_floor_records(experiment)
            mc = {
                "record_id": "synthetic",
                "path": Path("sim/pll-lock-mc/records/synthetic.md"),
                "draws": [
                    {
                        "trial": 1,
                        "seed": 1,
                        "verdict": "FAIL",
                        "freq_hz": freq_hz,
                        "jitter_frac": measured_frac,
                        "cycles": 500,
                    }
                ],
            }
            return jitter_floor.restate(mc, floors, cal_records or [])["rows"][0]

    def test_a_floor_well_below_the_measurement_barely_moves_it(self):
        # 2.0 % measured against a 0.2 % floor: sqrt(2.0^2 - 0.2^2) = 1.99 %.
        row = self._restate(measured_frac=0.02, floor_pct=0.2, freq_hz=250e6)
        self.assertAlmostEqual(row["residual_frac"], 0.0199, places=4)

    def test_a_floor_at_the_measurement_reports_no_separable_figure(self):
        # Never "zero jitter": a measurement at or below its own floor has
        # nothing separable in it, and that is what must be reported.
        row = self._restate(measured_frac=0.02, floor_pct=2.0, freq_hz=250e6)
        self.assertIsNone(row["residual_s"])
        self.assertIsNone(row["residual_frac"])

    def test_the_budget_column_is_row_9s_bound_in_absolute_time(self):
        row = self._restate(measured_frac=0.02, floor_pct=0.2, freq_hz=250e6)
        self.assertAlmostEqual(row["budget_s"], 40e-12, places=15)


class CalibrationCoverageTests(unittest.TestCase):
    """The Decline resolution (issue #193): period coverage is checked, never
    used to correct a residual -- so `restate` must carry the coverage flag
    per draw, and the quadrature residual must not change with it."""

    def test_calibration_schedule_reads_back_the_synthetic_period_and_edge(self):
        with tempfile.TemporaryDirectory() as tmp:
            experiment = Path(tmp) / "jitter-calibration"
            write_calibration_record(
                experiment,
                record_id="20260101-000000-abcdef0",
                period_s=3.9170e-9,
                edge_s=20e-12,
                cycles=5,
            )
            cal = jitter_floor.parse_calibration_records(experiment)
            self.assertEqual(len(cal), 1)
            self.assertAlmostEqual(cal[0]["period_s"], 3.9170e-9, places=12)
            self.assertAlmostEqual(cal[0]["edge_s"], 20e-12, places=15)
            self.assertEqual(cal[0]["cycles"], 5)
            self.assertEqual(cal[0]["variant"], "J05a")

    def test_calibration_variants_at_matches_only_the_shared_period(self):
        with tempfile.TemporaryDirectory() as tmp:
            experiment = Path(tmp) / "jitter-calibration"
            write_calibration_record(
                experiment, record_id="20260101-000000-abcdef0", period_s=3.9170e-9
            )
            cal = jitter_floor.parse_calibration_records(experiment)
            # Trial 5's own period (3.9170 ns): a match.
            self.assertEqual(len(jitter_floor.calibration_variants_at(3.9170e-9, cal)), 1)
            # Trial 2's own period (3.9952 ns): no calibration variant there --
            # an empty list, not a refusal, per this script's Decline decision.
            self.assertEqual(jitter_floor.calibration_variants_at(3.9952e-9, cal), [])

    def test_restate_flags_calibration_coverage_without_changing_the_residual(self):
        with tempfile.TemporaryDirectory() as tmp:
            floor_experiment = Path(tmp) / "jitter-floor"
            cal_experiment = Path(tmp) / "jitter-calibration"
            write_floor_record(
                floor_experiment,
                record_id="20260101-000000-abcdef0",
                pct=0.5,
                period="3.9170n",
            )
            write_calibration_record(
                cal_experiment, record_id="20260101-000001-abcdef0", period_s=3.9170e-9
            )
            floors = jitter_floor.parse_floor_records(floor_experiment)
            cal = jitter_floor.parse_calibration_records(cal_experiment)
            mc = {
                "record_id": "synthetic",
                "path": Path("sim/pll-lock-mc/records/synthetic.md"),
                "draws": [
                    {
                        "trial": 1,
                        "seed": 1,
                        "verdict": "FAIL",
                        "freq_hz": 1.0 / 3.9170e-9,
                        "jitter_frac": 0.02,
                        "cycles": 500,
                    },
                    {
                        "trial": 2,
                        "seed": 2,
                        "verdict": "FAIL",
                        # A period the synthetic calibration family never ran.
                        "freq_hz": 1.0 / 5.0e-9,
                        "jitter_frac": 0.02,
                        "cycles": 500,
                    },
                ],
            }
            # Both draws need a floor variant of their own too -- give trial 2
            # one at its period so only the calibration coverage differs.
            write_floor_record(
                floor_experiment,
                record_id="20260101-000002-abcdef0",
                variant="D",
                pct=0.5,
                period="5.0000n",
            )
            floors = jitter_floor.parse_floor_records(floor_experiment)
            derived = jitter_floor.restate(mc, floors, cal)
            covered, uncovered = derived["rows"]
            self.assertTrue(covered["has_calibration_at_period"])
            self.assertFalse(uncovered["has_calibration_at_period"])
            # The quadrature residual is identical arithmetic either way --
            # this script declines to let calibration coverage touch it.
            self.assertAlmostEqual(
                covered["residual_frac"], uncovered["residual_frac"], places=9
            )


class CalibrationBracketTests(unittest.TestCase):
    """The residual bracket over a period-matched family's whole measured
    range (issue #205) -- distinct from the single-value correction this
    script still declines to make (see the module docstring)."""

    def test_bracket_is_none_without_a_period_matched_variant(self):
        with tempfile.TemporaryDirectory() as tmp:
            experiment = Path(tmp) / "jitter-calibration"
            write_calibration_record(
                experiment, record_id="20260101-000000-abcdef0", period_s=3.9170e-9
            )
            cal = jitter_floor.parse_calibration_records(experiment)
            # 5.0 ns is a period this synthetic family never ran.
            self.assertIsNone(jitter_floor.calibration_bracket(5.0e-9, 0.05e-9, cal))

    def test_bracket_excludes_a_partially_resolved_edge(self):
        with tempfile.TemporaryDirectory() as tmp:
            experiment = Path(tmp) / "jitter-calibration"
            # step defaults to 200p; a 150p edge is above the 0.5*step cut
            # `calibration.py` scores against, so this period-matched variant
            # still yields no bracket.
            write_calibration_record(
                experiment,
                record_id="20260101-000000-abcdef0",
                period_s=3.9170e-9,
                edge_s=150e-12,
                pct=1.0,
            )
            cal = jitter_floor.parse_calibration_records(experiment)
            period_s = cal[0]["period_s"]
            self.assertIsNone(jitter_floor.calibration_bracket(period_s, 0.05e-9, cal))

    def test_bracket_spans_a_separable_and_a_not_separable_point(self):
        with tempfile.TemporaryDirectory() as tmp:
            experiment = Path(tmp) / "jitter-calibration"
            # Two fully-unresolved (edge <= 0.5*step) variants at one shared
            # period, at different reported magnitudes. This fixture's PWL
            # schedule is exactly periodic (`_pwl_points` injects no jitter),
            # so the re-derived injected figure is ~0 and the implied floor
            # is (to float precision) the reported figure itself.
            write_calibration_record(
                experiment,
                record_id="20260101-000000-abcdef0",
                variant="K05a",
                period_s=3.9170e-9,
                edge_s=20e-12,
                pct=0.5,
            )
            write_calibration_record(
                experiment,
                record_id="20260101-000001-abcdef0",
                variant="K20a",
                period_s=3.9170e-9,
                edge_s=20e-12,
                pct=2.0,
            )
            cal = jitter_floor.parse_calibration_records(experiment)
            period_s = cal[0]["period_s"]
            # 1.0 % of the period: between the two implied floors (0.5 % and
            # 2.0 %), so separable against the smaller and not against the
            # larger -- exactly the shape trial 2's own bracket has.
            measured_s = 0.01 * period_s
            bracket = jitter_floor.calibration_bracket(period_s, measured_s, cal)
            self.assertIsNotNone(bracket)
            points = {p["variant"]: p for p in bracket["points"]}
            self.assertEqual(set(points), {"K05a", "K20a"})
            self.assertIsNotNone(points["K05a"]["residual_s"])
            self.assertIsNone(points["K20a"]["residual_s"])
            expected_residual_frac = math.sqrt(0.01**2 - 0.005**2)
            self.assertAlmostEqual(
                points["K05a"]["residual_frac"], expected_residual_frac, places=6
            )

    def test_restate_attaches_a_bracket_only_where_the_period_matches(self):
        with tempfile.TemporaryDirectory() as tmp:
            floor_experiment = Path(tmp) / "jitter-floor"
            cal_experiment = Path(tmp) / "jitter-calibration"
            write_floor_record(
                floor_experiment,
                record_id="20260101-000000-abcdef0",
                pct=0.1,
                period="3.9170n",
            )
            write_floor_record(
                floor_experiment,
                record_id="20260101-000001-abcdef0",
                variant="D",
                pct=0.1,
                period="5.0000n",
            )
            write_calibration_record(
                cal_experiment,
                record_id="20260101-000002-abcdef0",
                period_s=3.9170e-9,
                edge_s=20e-12,
                pct=0.5,
            )
            floors = jitter_floor.parse_floor_records(floor_experiment)
            cal = jitter_floor.parse_calibration_records(cal_experiment)
            mc = {
                "record_id": "synthetic",
                "path": Path("sim/pll-lock-mc/records/synthetic.md"),
                "draws": [
                    {
                        "trial": 1,
                        "seed": 1,
                        "verdict": "FAIL",
                        "freq_hz": 1.0 / 3.9170e-9,
                        "jitter_frac": 0.02,
                        "cycles": 500,
                    },
                    {
                        "trial": 2,
                        "seed": 2,
                        "verdict": "FAIL",
                        # A period the synthetic calibration family never ran.
                        "freq_hz": 1.0 / 5.0e-9,
                        "jitter_frac": 0.02,
                        "cycles": 500,
                    },
                ],
            }
            derived = jitter_floor.restate(mc, floors, cal)
            covered, uncovered = derived["rows"]
            self.assertIsNotNone(covered["calibration_bracket"])
            self.assertIsNone(uncovered["calibration_bracket"])


if __name__ == "__main__":
    unittest.main()
