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
MC_RECORD = REPO_ROOT / "sim" / "pll-lock-mc" / "records" / "20260925-224917-3a2dd6e.md"
#: The record the current one supersedes: the 200 ps grid, ngspice's default
#: tolerances, three locked draws that all missed row 9. The script restates
#: it through its positional argument, and the cases below pin that this
#: still selects the 200 ps family on that record's own evidence.
SUPERSEDED_MC_RECORD = (
    REPO_ROOT / "sim" / "pll-lock-mc" / "records" / "20260924-222341-a9375a5.md"
)
FLOOR_EXPERIMENT = REPO_ROOT / "sim" / "jitter-floor"
INTEGRATOR_EXPERIMENT = REPO_ROOT / "sim" / "integrator-floor"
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


STATED_FLOOR_RECORD_TEMPLATE = """# Record {record_id}

- **Record ID**: {record_id}
- **Corner matrix run**:
  - Total points: 1
{identity}
- **Methodology / criteria / limitations**:
  - DUT / limitations: {variant_line}

{as_run}
- **Result**:

  | Corner | Temp (C) | Supply (V) | Verdict | f_out | Duty | Detail |
  |---|---|---|---|---|---|---|---|
  | tt | 27 | 1.80 | PASS | 250.3 MHz | 50.0% | f_out 250.3 MHz, duty 50.0%, \
period jitter {pct}% RMS over 12515 cycles |

  - **Overall: PASS** (1/1 points passed)
- **Supersedes**: (none -- first record for this claim)

## Stored evidence

The raw bytes of this run are in the fleet artifact store, not in git (DR-012).

| name | size (B) | sha256 |
|---|---|---|
| `sim/jitter-floor/corners/{record_id}/tt_27c_1.80v.spice` | 726 | `00` |
| `sim/jitter-floor/netlist-snapshots/{record_id}.spice` | 894 | `00` |
"""


def write_stated_floor_record(
    experiment: Path,
    *,
    record_id: str,
    variant: str = "A1s20",
    pct: float = 0.216,
    pulse: str = "pulse(0 1.8 0 2p 2p 1.9956n 3.9952n)",
    tran: str = "tran 20p 50u 0 200p",
    identity: str | None = "  - **Analysis identity**: .options reltol=1e-4; tran 20p 50u 0 200p",
    as_run: str | None = None,
) -> None:
    """One `sim/jitter-floor`-shaped record minted AFTER DR-012: no committed
    netlist beside it (the bytes are in the artifact store), a "Stored
    evidence" table after the result table, and the netlisted `pulse(...)` and
    injected `tran` cards stated verbatim in an "as run" block -- the three
    things that distinguish the post-DR-012 layout the reader has to handle.
    `identity` / `as_run` are overridden per case to break one cross-check at
    a time."""
    if as_run is None:
        as_run = f"Netlisted DUT and injected analysis, as run:\nVCLK CLK GND {pulse}\n.options reltol=1e-4\n{tran}"
    (experiment / "records").mkdir(parents=True, exist_ok=True)
    (experiment / "records" / f"{record_id}.md").write_text(
        STATED_FLOOR_RECORD_TEMPLATE.format(
            record_id=record_id,
            identity="" if identity is None else identity,
            variant_line=f"THIS RECORD'S VARIANT: {variant} -- synthetic.",
            as_run=as_run,
            pct=pct,
        )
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


def write_mc_record(
    experiment: Path, *, freq_cells: list[str], trial_decks: list[str] | None = None
) -> Path:
    """A synthetic `--mc` record whose trials 1..n all locked at `freq_cells`.

    `trial_decks` adds, per trial, a committed per-trial netlist beside the
    record (`corners/<id>/mc00N_*.spice`) -- what `mc_analysis` reads the
    record's dump grid and `reltol` from when the record carries no
    harness-rendered `**Analysis identity**` line.
    """
    experiment.mkdir(parents=True, exist_ok=True)
    rows = "\n".join(
        f"  | {trial} | {trial} | FAIL | yes | 1.00 us | {cell} | 50.0% | "
        f"1.500% (100 cycles) | synthetic |"
        for trial, cell in enumerate(freq_cells, start=1)
    )
    record_id = "20260101-000000-abcdef0"
    path = experiment / "records" / f"{record_id}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(MC_RECORD_TEMPLATE.format(record_id=record_id, rows=rows))
    if trial_decks is not None:
        assert len(trial_decks) == len(freq_cells)
        corners = experiment / "corners" / record_id
        corners.mkdir(parents=True, exist_ok=True)
        for trial, deck in enumerate(trial_decks, start=1):
            (corners / f"mc{trial:03d}_seed{trial}_tt_mm_27c_1.80v.spice").write_text(deck)
    return path


class CommittedEvidenceTests(unittest.TestCase):
    """The committed restatement must still be what the committed records say."""

    def test_the_committed_restatement_matches_the_committed_records(self):
        self.assertTrue(RESTATEMENT.is_file(), f"{RESTATEMENT} is missing")
        self.assertEqual(jitter_floor.main(["--check"]), 0)

    def test_the_committed_restatement_is_of_the_current_record_at_its_own_grid(self):
        # The document the tree carries is of 20260925-224917-3a2dd6e, on the
        # 20 ps grid, with the integrator's share beside the grid's -- and it
        # reports a record that records no miss as exactly that, never with
        # the "recorded miss is the circuit's" prose that only a record with a
        # miss can carry.
        text = RESTATEMENT.read_text()
        self.assertIn("`sim/pll-lock-mc/records/20260925-224917-3a2dd6e.md`", text)
        self.assertIn("dumped on a **20 ps** grid", text)
        self.assertIn("3 at 20 ps, 5 at 200 ps", text)
        self.assertIn("variant `G`) -- the integrator's own share of the floor, **0.005%**", text)
        # ... read from variant G's current record, the f6eeac7 re-qualification
        # (#297) whose figure is identical to the c6d73a3 record it supersedes.
        self.assertIn(
            "- Integrator: `sim/integrator-floor/records/20261130-234634-f29e232.md` (variant `G`)",
            text,
        )
        self.assertNotIn("20260925-203420-d8b1ab7", text)
        self.assertIn("0.216% (8.6 ps, A1s20)", text)
        self.assertIn("All 5 locked draws are inside ratified row 9's 1.0 % bound", text)
        self.assertNotIn("the recorded miss is the circuit's", text)
        self.assertNotIn("keep a residual ambiguity", text)
        self.assertNotIn("20260924-222341-a9375a5.md` (record", text)

    def test_the_superseded_record_still_restates_against_the_200_ps_family(self):
        # Through the positional argument, on that record's own evidence: the
        # 200 ps family and the default-tolerance integrator variant D are
        # selected, never the current record's 20 ps ones -- the grid-mismatch
        # the script exists to make impossible.
        out = StringIO()
        with redirect_stdout(out):
            self.assertEqual(
                jitter_floor.main([str(SUPERSEDED_MC_RECORD)]), 0
            )
        text = out.getvalue()
        self.assertIn("dumped on a **200 ps** grid", text)
        self.assertIn("| A1 | `20260925-022153-30889a3`", text)
        self.assertNotIn("A1s20", text.split("## The regime")[0])
        # The integrator variant is selected at the record's own settings and
        # read from its *current* record: variant D was re-qualified under
        # open_pdks f6eeac7 (#297, record 20261130-223732-d48efad, 1.413%),
        # which supersedes the 1.543% record this restatement used to read.
        self.assertIn(
            "- Integrator: `sim/integrator-floor/records/20261130-223732-d48efad.md` (variant `D`)",
            text,
        )
        self.assertIn("(variant `D`) -- the integrator's own share of the floor, **1.413%**", text)
        self.assertNotIn("20260925-201301-d8b1ab7", text)
        # The bracket and settlement sections are written from this record's own
        # numbers (trial 5, J family, a bracket with no non-separable end), never
        # from another record's trial-2 shape.
        self.assertIn("Trial 5's bracket over this family runs from", text)
        self.assertIn("down to", text)
        self.assertIn("(larger) null-control floor", text)
        self.assertIn("every point of the bracket separable", text)
        self.assertNotIn("the only fully-unresolved variant this draw's own", text)
        self.assertNotIn("and its non-numeric end says only", text)
        self.assertNotIn("issue #197", text.split("## What this does and does not settle")[0].split("Applying one")[-1][:200])
        self.assertIn("combined in quadrature with each draw's own integrator share", text)
        self.assertNotIn("which exceeds what they measured", text)
        self.assertNotIn("its other end is \"not separable\"", text)
        self.assertNotIn("the period-mismatched draw(s) still have nothing", text)

    def test_the_current_record_parses_into_five_locked_draws_inside_the_bound(self):
        mc = jitter_floor.parse_mc_record(MC_RECORD)
        self.assertEqual(mc["record_id"], "20260925-224917-3a2dd6e")
        self.assertEqual([d["trial"] for d in mc["draws"]], [1, 2, 3, 4, 5])
        for draw in mc["draws"]:
            self.assertLess(draw["jitter_frac"], 0.01)
            self.assertGreater(draw["cycles"], 20)

    def test_the_superseded_record_parses_into_three_locked_draws_that_missed(self):
        mc = jitter_floor.parse_mc_record(SUPERSEDED_MC_RECORD)
        self.assertEqual(mc["record_id"], "20260924-222341-a9375a5")
        # Three of five draws locked and carry a jitter figure; the two that
        # never locked carry none, per row 9 being a post-lock quantity.
        self.assertEqual([d["trial"] for d in mc["draws"]], [2, 3, 5])
        for draw in mc["draws"]:
            self.assertGreater(draw["jitter_frac"], 0.01)
            self.assertGreater(draw["cycles"], 20)

    def test_each_records_own_analysis_is_read_from_its_trials_netlists(self):
        current = jitter_floor.mc_analysis(jitter_floor.parse_mc_record(MC_RECORD))
        self.assertAlmostEqual(current["step_s"], 20e-12, places=20)
        self.assertEqual(current["reltol"], 1e-4)
        superseded = jitter_floor.mc_analysis(
            jitter_floor.parse_mc_record(SUPERSEDED_MC_RECORD)
        )
        self.assertAlmostEqual(superseded["step_s"], 200e-12, places=20)
        self.assertIsNone(superseded["reltol"])

    def test_the_floor_experiment_holds_one_family_per_grid(self):
        every = jitter_floor.parse_floor_record_set(FLOOR_EXPERIMENT)
        self.assertEqual(len(every), 8)
        at_20 = jitter_floor.family_at_grid(every, 20e-12, FLOOR_EXPERIMENT)
        at_200 = jitter_floor.family_at_grid(every, 200e-12, FLOOR_EXPERIMENT)
        self.assertEqual(sorted(f["variant"] for f in at_20), ["A1s20", "Bs20", "Cs20"])
        self.assertEqual(
            sorted(f["variant"] for f in at_200), ["A1", "A2", "A3", "B", "C"]
        )
        self.assertEqual({f["step_s"] for f in at_20}, {20e-12})
        self.assertEqual({f["step_s"] for f in at_200}, {200e-12})
        # The 20 ps family is the same edge family at the same edge/step
        # ratios the 200 ps one runs (0.1 / 1 / 5 steps), at one period
        # within PERIOD_MATCH_TOL of every locked draw of the current record.
        self.assertEqual(
            sorted(round(f["edge_s"] / f["step_s"], 6) for f in at_20), [0.1, 1.0, 5.0]
        )
        self.assertEqual({round(f["period_s"], 13) for f in at_20}, {3.9952e-9})
        mc = jitter_floor.parse_mc_record(MC_RECORD)
        for f in at_20:
            for draw in mc["draws"]:
                self.assertLessEqual(
                    abs(f["period_s"] - 1.0 / draw["freq_hz"]) * draw["freq_hz"],
                    jitter_floor.PERIOD_MATCH_TOL,
                )
        # The variant whose edge the grid resolves reports no floor at all,
        # at either grid.
        for family in (at_20, at_200):
            resolved = [f for f in family if f["edge_s"] >= 2 * f["step_s"]]
            self.assertTrue(resolved)
            for f in resolved:
                self.assertEqual(f["floor_frac"], 0.0)

    def test_unfiltered_floor_records_at_two_grids_are_refused(self):
        # A caller that has not said which grid it means gets the refusal,
        # not whichever family happens to sort first.
        with self.assertRaises(jitter_floor.AnalysisError) as ctx:
            analysis_common.parse_floor_records(FLOOR_EXPERIMENT)
        self.assertIn("one dump grid", str(ctx.exception))
        self.assertEqual(
            [f["variant"] for f in analysis_common.parse_floor_records(FLOOR_EXPERIMENT, step_s=20e-12)],
            ["Bs20", "Cs20", "A1s20"],
        )

    def test_the_20_ps_records_state_their_cards_and_the_200_ps_ones_keep_netlists(self):
        # Post-DR-012 the netlist bytes are in the artifact store, so the 20 ps
        # records are read from their own "as run" block (cross-checked against
        # the harness-rendered identity line); the pre-DR-012 200 ps records
        # are read from their committed per-point netlists, as before.
        every = jitter_floor.parse_floor_record_set(FLOOR_EXPERIMENT)
        by_source = {}
        for f in every:
            by_source.setdefault(f["card_source"], set()).add(f["variant"])
        self.assertEqual(
            by_source,
            {
                "netlist": {"A1", "A2", "A3", "B", "C"},
                "record": {"A1s20", "Bs20", "Cs20"},
            },
        )

    def test_the_integrator_variant_is_selected_at_each_records_own_settings(self):
        self.assertEqual(
            jitter_floor.select_integrator_record(INTEGRATOR_EXPERIMENT, 20e-12, 1e-4)[
                "variant"
            ],
            "G",
        )
        self.assertEqual(
            jitter_floor.select_integrator_record(INTEGRATOR_EXPERIMENT, 200e-12, None)[
                "variant"
            ],
            "D",
        )
        self.assertEqual(
            jitter_floor.select_integrator_record(INTEGRATOR_EXPERIMENT, 200e-12, 1e-4)[
                "variant"
            ],
            "T",
        )
        # No variant ran at 20 ps with the default tolerance.
        with self.assertRaises(jitter_floor.AnalysisError) as ctx:
            jitter_floor.select_integrator_record(INTEGRATOR_EXPERIMENT, 20e-12, None)
        self.assertIn("holds 0 record(s)", str(ctx.exception))

    def test_calibration_covers_the_superseded_draws_periods_but_no_20_ps_draw(self):
        # sim/jitter-calibration runs two period families, both on the 200 ps
        # grid: 3.9170 ns (issue #185, superseded trial 5's period) and
        # 3.9952 ns (issue #197, superseded trial 2's). Trial 3's own
        # 3.9904 ns is unvisited. Matched on period alone that is the
        # coverage the superseded record's restatement reads; matched on
        # period AND grid -- what the current record's restatement requires --
        # no draw of the current record has a family, because none ran at 20 ps.
        cal = jitter_floor.parse_calibration_records(CALIBRATION_EXPERIMENT)
        self.assertEqual(len(cal), 18)
        self.assertEqual({round(c["step_s"], 15) for c in cal}, {200e-12})
        periods = sorted({round(c["period_s"], 15) for c in cal})
        self.assertEqual(len(periods), 2, f"expected two calibration periods, got {periods}")
        for period_s, expected_ns in zip(periods, (3.9170, 3.9952)):
            self.assertAlmostEqual(1e9 * period_s, expected_ns, places=3)
        superseded = jitter_floor.parse_mc_record(SUPERSEDED_MC_RECORD)
        coverage = {
            draw["trial"]: bool(
                jitter_floor.calibration_variants_at(1.0 / draw["freq_hz"], cal)
            )
            for draw in superseded["draws"]
        }
        self.assertEqual(coverage, {2: True, 3: False, 5: True})
        current = jitter_floor.parse_mc_record(MC_RECORD)
        for draw in current["draws"]:
            # Every current draw is within tolerance of the K family's period
            # -- and none of that family is at the current record's grid.
            self.assertTrue(jitter_floor.calibration_variants_at(1.0 / draw["freq_hz"], cal))
            self.assertEqual(
                jitter_floor.calibration_variants_at(1.0 / draw["freq_hz"], cal, 20e-12),
                [],
            )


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

    def test_the_table_ends_at_the_next_heading(self):
        # A record minted after DR-012 carries a second, narrower table under
        # `## Stored evidence`; it is neither a result row nor a malformed one.
        text = """| Trial | Seed |
|---|---|
| 1 | 17 |

## Stored evidence

| name | size (B) |
|---|---|
| `x` | 1 |
"""
        self.assertEqual(
            analysis_common.table_rows(text, ["Trial", "Seed"]), [["1", "17"]]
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

    def test_tran_card_tolerates_the_tstart_and_tmax_positionals(self):
        # The form a manifest with `measure.tran_max_step` injects -- the
        # current Monte Carlo record's own -- with and without a trailing uic.
        for card in ("tran 20p 50u 0 200p", "tran 20p 50u 0 200p uic"):
            with self.subTest(card=card):
                step_s, stop_s = analysis_common.tran_card(card, Path("example.spice"))
                self.assertAlmostEqual(step_s, 20e-12, places=20)
                self.assertAlmostEqual(stop_s, 50e-6, places=15)

    def test_tran_card_still_refuses_a_trailing_token_it_cannot_read(self):
        with self.assertRaises(analysis_common.AnalysisError):
            analysis_common.tran_card("tran 20p 50u 0 200p extra", Path("example.spice"))

    def test_an_identity_line_reads_back_as_one_card_per_line(self):
        # The harness renders the identity as a `; `-joined list; `stated_cards`
        # splits it so the same line-anchored card regexes read a record's
        # identity line and its netlist alike, wherever the `tran` card sits
        # in the list.
        for line, expected_step, expected_stop, expected_reltol in (
            ("  - **Analysis identity**: tran 20p 10u 0 200p", 20e-12, 10e-6, None),
            (
                "  - **Analysis identity**: .options reltol=1e-4; tran 20p 50u 0 200p",
                20e-12,
                50e-6,
                1e-4,
            ),
            (
                "  - **Analysis identity**: tran 50p 120n uic; sweep[ff/-40.0/1.62]=0.8",
                50e-12,
                120e-9,
                None,
            ),
        ):
            with self.subTest(line=line):
                cards = analysis_common.stated_cards("# Record x\n" + line + "\n", Path("nope"), "x")
                step_s, stop_s = analysis_common.tran_card(cards, Path("x"))
                self.assertAlmostEqual(step_s, expected_step, places=20)
                self.assertAlmostEqual(stop_s, expected_stop, places=15)
                self.assertEqual(jitter_floor._reltol(cards), expected_reltol)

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
                analysis_common.parse_floor_records(experiment)
            self.assertIn("VARIANT", str(ctx.exception))

    def test_floor_records_at_two_different_grids_are_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            experiment = Path(tmp) / "jitter-floor"
            write_floor_record(experiment, record_id="20260101-000000-abcdef0", step="200p")
            write_floor_record(
                experiment, record_id="20260101-000001-abcdef0", variant="D", step="20p"
            )
            with self.assertRaises(jitter_floor.AnalysisError) as ctx:
                analysis_common.parse_floor_records(experiment)
            self.assertIn("one dump grid", str(ctx.exception))

    def test_a_draw_with_no_floor_variant_at_its_period_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            experiment = Path(tmp) / "jitter-floor"
            # The only variant runs at 3.9170 ns; the draw below ran at 4.9 ns.
            write_floor_record(experiment, record_id="20260101-000000-abcdef0")
            floors = analysis_common.parse_floor_records(experiment)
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
                analysis_common.parse_floor_records(experiment)
            # Refused either way: with no committed netlist the record's own
            # text is the only place the cards could be stated, and it states none.
            self.assertIn("no `VCLK ... pulse(...)` card", str(ctx.exception))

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

    def test_a_floor_record_at_a_grid_the_experiment_lacks_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            experiment = Path(tmp) / "jitter-floor"
            write_floor_record(experiment, record_id="20260101-000000-abcdef0", step="200p")
            with self.assertRaises(jitter_floor.AnalysisError) as ctx:
                analysis_common.parse_floor_records(experiment, step_s=20e-12)
            self.assertIn("holds no record at the 20 ps dump grid", str(ctx.exception))
            self.assertIn("families are at 200 ps", str(ctx.exception))


class StatedCardTests(unittest.TestCase):
    """A floor record minted after DR-012: no netlist in git, so the record's
    own "as run" block is the committed statement of its cards -- read with the
    same two card regexes the netlist path uses, and cross-checked against the
    harness-rendered identity line."""

    def _parse(self, **overrides):
        with tempfile.TemporaryDirectory() as tmp:
            experiment = Path(tmp) / "jitter-floor"
            write_stated_floor_record(
                experiment, record_id="20260101-000000-abcdef0", **overrides
            )
            return analysis_common.parse_floor_records(experiment, step_s=20e-12)[0]

    def test_the_stated_cards_read_back_as_the_netlist_cards_would(self):
        f = self._parse()
        self.assertEqual(f["card_source"], "record")
        self.assertAlmostEqual(f["period_s"], 3.9952e-9, places=15)
        self.assertAlmostEqual(f["edge_s"], 2e-12, places=15)
        self.assertAlmostEqual(f["step_s"], 20e-12, places=15)
        self.assertAlmostEqual(f["stop_s"], 50e-6, places=12)
        self.assertEqual(f["floor_frac"], 0.00216)
        self.assertEqual(f["variant"], "A1s20")

    def test_a_stated_tran_card_that_disagrees_with_the_identity_line_is_refused(self):
        with self.assertRaises(jitter_floor.AnalysisError) as ctx:
            self._parse(tran="tran 20p 50u 0 100p")
        self.assertIn("disagrees with the harness-rendered", str(ctx.exception))
        self.assertIn("`tran 20p 50u 0 100p`", str(ctx.exception))
        self.assertIn("(`tran 20p 50u 0 200p`)", str(ctx.exception))

    def test_a_stated_tran_card_with_no_identity_line_to_check_against_is_refused(self):
        with self.assertRaises(jitter_floor.AnalysisError) as ctx:
            self._parse(identity=None)
        self.assertIn("no `**Analysis identity**` line to cross-check", str(ctx.exception))

    def test_a_pulse_card_that_is_not_at_the_start_of_a_line_is_refused(self):
        # Prose that mentions the card is not the card.
        with self.assertRaises(jitter_floor.AnalysisError) as ctx:
            self._parse(
                as_run="The DUT is `VCLK CLK GND pulse(0 1.8 0 2p 2p 1.9956n 3.9952n)` here.\ntran 20p 50u 0 200p"
            )
        self.assertIn("state its netlisted card verbatim", str(ctx.exception))

    def test_an_asymmetric_stated_edge_is_refused(self):
        with self.assertRaises(jitter_floor.AnalysisError) as ctx:
            self._parse(pulse="pulse(0 1.8 0 2p 3p 1.9956n 3.9952n)")
        self.assertIn("symmetric edge", str(ctx.exception))


class McAnalysisTests(unittest.TestCase):
    """The measured record's dump grid and reltol, read from its own trials'
    committed decks -- and refused when they cannot be read or disagree."""

    DECK = "** synthetic trial deck\n.control\n{tran}\nlinearize v(CLK)\n.endc\n.end\n"

    def _mc(self, decks: list[str], identity: str | None = None) -> dict:
        with tempfile.TemporaryDirectory() as tmp:
            experiment = Path(tmp) / "pll-lock-mc"
            path = write_mc_record(experiment, freq_cells=["250.3 MHz"] * len(decks), trial_decks=decks)
            if identity is not None:
                path.write_text(
                    path.read_text().replace(
                        "- **Methodology / criteria / limitations**:",
                        identity + "\n- **Methodology / criteria / limitations**:",
                    )
                )
            return jitter_floor.mc_analysis(jitter_floor.parse_mc_record(path))

    def test_grid_and_reltol_are_read_from_every_trial_and_must_agree(self):
        decks = [
            self.DECK.format(tran="tran 20p 50u 0 200p") + ".options reltol=1e-4\n",
            self.DECK.format(tran="tran 20p 50u 0 200p") + ".options seed=2\n.options reltol=1e-4\n",
        ]
        analysis = self._mc(decks)
        self.assertAlmostEqual(analysis["step_s"], 20e-12, places=20)
        self.assertEqual(analysis["reltol"], 1e-4)
        # ngspice's defaults: no reltol card at all, and a `seed` card is not one.
        defaults = self._mc([self.DECK.format(tran="tran 200p 50u") + ".options seed=1\n"])
        self.assertAlmostEqual(defaults["step_s"], 200e-12, places=20)
        self.assertIsNone(defaults["reltol"])

    def test_trials_that_disagree_on_their_analysis_are_refused(self):
        with self.assertRaises(jitter_floor.AnalysisError) as ctx:
            self._mc(
                [
                    self.DECK.format(tran="tran 20p 50u 0 200p"),
                    self.DECK.format(tran="tran 200p 50u"),
                ]
            )
        self.assertIn("disagree on the analysis", str(ctx.exception))

    def test_an_identity_line_is_preferred_over_the_decks(self):
        analysis = self._mc(
            [self.DECK.format(tran="tran 200p 50u")],
            identity="  - **Analysis identity**: .options reltol=1e-4; tran 20p 50u 0 200p",
        )
        self.assertAlmostEqual(analysis["step_s"], 20e-12, places=20)
        self.assertEqual(analysis["reltol"], 1e-4)

    def test_a_record_with_neither_decks_nor_an_identity_line_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write_mc_record(Path(tmp) / "pll-lock-mc", freq_cells=["250.3 MHz"])
            with self.assertRaises(jitter_floor.AnalysisError) as ctx:
                jitter_floor.mc_analysis(jitter_floor.parse_mc_record(path))
            self.assertIn("neither a `**Analysis identity**` line nor a committed", str(ctx.exception))


class IntegratorSelectionTests(unittest.TestCase):
    """`select_integrator_record` picks the variant at the measured record's own
    grid and tolerance from the experiment's records, and refuses none or
    several -- so a floor at other settings is never silently applied."""

    def _experiment(self, tmp: str, variants: list[tuple[str, str | None, str]]):
        experiment = Path(tmp) / "integrator-floor"
        for record_id, reltol, tran in variants:
            cards = ""
            if reltol is not None:
                cards += f".options reltol={reltol}\n"
            cards += tran + "\n"
            netlist = f"** synthetic ring deck\n{cards}.control\nlinearize v(CLK)\n.endc\n.end\n"
            (experiment / "corners" / record_id).mkdir(parents=True, exist_ok=True)
            (experiment / "corners" / record_id / "tt_125c_1.80v.spice").write_text(netlist)
        return experiment

    def _record(
        self, experiment: Path, record_id: str, variant: str, pct: float, *, supersedes=None
    ) -> None:
        text = FLOOR_RECORD_TEMPLATE.format(
            record_id=record_id,
            variant_line=f"THIS RECORD'S VARIANT: {variant} -- synthetic.",
            pct=pct,
        )
        if supersedes is not None:
            text = text.replace(
                f"- **Record ID**: {record_id}\n",
                f"- **Record ID**: {record_id}\n- **Supersedes**: {supersedes}\n",
                1,
            )
        (experiment / "records").mkdir(parents=True, exist_ok=True)
        (experiment / "records" / f"{record_id}.md").write_text(text)

    def test_selects_by_grid_and_reltol_together(self):
        with tempfile.TemporaryDirectory() as tmp:
            experiment = self._experiment(
                tmp,
                [
                    ("20260101-000000-abcdef0", None, "tran 200p 10u"),
                    ("20260101-000001-abcdef0", "1e-4", "tran 200p 10u"),
                    ("20260101-000002-abcdef0", "1e-4", "tran 20p 10u 0 200p"),
                ],
            )
            self._record(experiment, "20260101-000000-abcdef0", "D", 1.543)
            self._record(experiment, "20260101-000001-abcdef0", "T", 0.658)
            self._record(experiment, "20260101-000002-abcdef0", "G", 0.005)
            g = jitter_floor.select_integrator_record(experiment, 20e-12, 1e-4)
            self.assertEqual((g["variant"], g["floor_frac"]), ("G", 0.005e-2))
            d = jitter_floor.select_integrator_record(experiment, 200e-12, None)
            self.assertEqual((d["variant"], d["floor_frac"]), ("D", 1.543e-2))
            t = jitter_floor.select_integrator_record(experiment, 200e-12, 1e-4)
            self.assertEqual(t["variant"], "T")

    def test_a_superseded_record_at_the_settings_is_set_aside(self):
        # A variant re-qualified at the same settings (#297) leaves the record
        # it supersedes beside it; standing is derived from `Supersedes`, so
        # the current one is selected and the superseded one is never read --
        # in either direction of file order.
        for older, newer in (
            ("20260101-000000-abcdef0", "20260101-000009-abcdef0"),
            ("20260101-000009-abcdef0", "20260101-000000-abcdef0"),
        ):
            with self.subTest(newer=newer), tempfile.TemporaryDirectory() as tmp:
                experiment = self._experiment(
                    tmp,
                    [
                        (older, "1e-4", "tran 20p 10u 0 200p"),
                        (newer, "1e-4", "tran 20p 10u 0 200p"),
                    ],
                )
                self._record(experiment, older, "G", 0.005)
                self._record(experiment, newer, "G", 0.006, supersedes=older)
                g = jitter_floor.select_integrator_record(experiment, 20e-12, 1e-4)
                self.assertEqual(g["record_id"], newer)
                self.assertEqual(g["floor_frac"], 0.006e-2)

    def _three_at_the_settings(self, tmp: str, supersedes: str | None) -> Path:
        a, b, c = ("20260101-000000-abcdef0", "20260101-000001-abcdef0",
                   "20260101-000002-abcdef0")
        experiment = self._experiment(
            tmp, [(rid, "1e-4", "tran 20p 10u 0 200p") for rid in (a, b, c)]
        )
        self._record(experiment, a, "G", 0.005)
        self._record(experiment, b, "G2", 0.006)
        self._record(experiment, c, "G3", 0.007, supersedes=supersedes)
        return experiment

    def test_a_record_superseding_two_on_one_line_is_selected(self):
        # One re-qualification can absorb several records (issue #686): the
        # third names the first two on a single `Supersedes` line, so both are
        # set aside and it alone is current (issue #696).
        a, b, c = ("20260101-000000-abcdef0", "20260101-000001-abcdef0",
                   "20260101-000002-abcdef0")
        with tempfile.TemporaryDirectory() as tmp:
            experiment = self._three_at_the_settings(tmp, f"{a}, {b}")
            g = jitter_floor.select_integrator_record(experiment, 20e-12, 1e-4)
            self.assertEqual(g["record_id"], c)
            self.assertAlmostEqual(g["floor_frac"], 0.007 / 100.0, places=15)
            # An independently current record at the settings is still a
            # refusal: the list sets aside exactly the ids it names.
            self._experiment(tmp, [("20260101-000003-abcdef0", "1e-4", "tran 20p 10u 0 200p")])
            self._record(experiment, "20260101-000003-abcdef0", "G4", 0.008)
            with self.assertRaises(jitter_floor.AnalysisError) as ctx:
                jitter_floor.select_integrator_record(experiment, 20e-12, 1e-4)
            self.assertIn("holds 2 record(s)", str(ctx.exception))
            self.assertIn("2 superseded record(s) at these settings set aside", str(ctx.exception))
            self.assertIn("exactly one current record", str(ctx.exception))

    def test_every_supersedes_form_the_guard_accepts_is_read(self):
        # The field's syntax is `records_guard.supersedes_ids`'s (issue #686):
        # a missing field and first-record wording supersede nothing, one id
        # and a backticked list supersede exactly what they name.
        a, b, c = ("20260101-000000-abcdef0", "20260101-000001-abcdef0",
                   "20260101-000002-abcdef0")
        for supersedes, current, set_aside in (
            (None, 3, None),
            ("(none -- first record for this claim)", 3, None),
            (a, 2, 1),
            (f"`{a}`, `{b}`", 1, 2),
        ):
            with self.subTest(supersedes=supersedes), tempfile.TemporaryDirectory() as tmp:
                experiment = self._three_at_the_settings(tmp, supersedes)
                if current == 1:
                    g = jitter_floor.select_integrator_record(experiment, 20e-12, 1e-4)
                    self.assertEqual(g["record_id"], c)
                    continue
                with self.assertRaises(jitter_floor.AnalysisError) as ctx:
                    jitter_floor.select_integrator_record(experiment, 20e-12, 1e-4)
                self.assertIn(f"holds {current} record(s)", str(ctx.exception))
                if set_aside is None:
                    self.assertNotIn("superseded record(s)", str(ctx.exception))
                else:
                    self.assertIn(f"{set_aside} superseded record(s)", str(ctx.exception))

    def test_a_record_id_in_prose_is_not_a_supersedes_line(self):
        # Only the `Supersedes` field sets a record aside: the same id in the
        # record's own prose has no effect, so both records stay current.
        a, c = "20260101-000000-abcdef0", "20260101-000002-abcdef0"
        with tempfile.TemporaryDirectory() as tmp:
            experiment = self._three_at_the_settings(tmp, None)
            path = experiment / "records" / f"{c}.md"
            path.write_text(path.read_text().replace(
                "- **Result**:",
                f"- **Methodology note**: re-qualifies the variant {a} measured.\n- **Result**:",
                1,
            ))
            with self.assertRaises(jitter_floor.AnalysisError) as ctx:
                jitter_floor.select_integrator_record(experiment, 20e-12, 1e-4)
            self.assertIn("holds 3 record(s)", str(ctx.exception))

    def test_a_malformed_supersedes_token_is_refused(self):
        # A token that is not a record id is refused, never dropped: dropped,
        # it would leave a re-measured record current.
        a, _b, c = ("20260101-000000-abcdef0", "20260101-000001-abcdef0",
                    "20260101-000002-abcdef0")
        with tempfile.TemporaryDirectory() as tmp:
            experiment = self._three_at_the_settings(tmp, f"{a}, bad-token")
            with self.assertRaises(jitter_floor.AnalysisError) as ctx:
                jitter_floor.select_integrator_record(experiment, 20e-12, 1e-4)
            self.assertIn(f"{experiment / 'records' / (c + '.md')}", str(ctx.exception))
            self.assertIn("'bad-token' is not a record id", str(ctx.exception))

    def test_setting_one_aside_does_not_hide_a_second_current_one(self):
        # Three records at the settings, one of them superseded: two current
        # ones remain, and the refusal still counts those -- the set-aside
        # never turns a genuinely ambiguous pair into a selection.
        with tempfile.TemporaryDirectory() as tmp:
            experiment = self._experiment(
                tmp,
                [
                    ("20260101-000000-abcdef0", "1e-4", "tran 20p 10u 0 200p"),
                    ("20260101-000001-abcdef0", "1e-4", "tran 20p 10u 0 200p"),
                    ("20260101-000002-abcdef0", "1e-4", "tran 20p 10u 0 200p"),
                ],
            )
            self._record(experiment, "20260101-000000-abcdef0", "G", 0.005)
            self._record(experiment, "20260101-000001-abcdef0", "G2", 0.006)
            self._record(
                experiment, "20260101-000002-abcdef0", "G3", 0.007, supersedes="20260101-000000-abcdef0"
            )
            with self.assertRaises(jitter_floor.AnalysisError) as ctx:
                jitter_floor.select_integrator_record(experiment, 20e-12, 1e-4)
            self.assertIn("holds 2 record(s)", str(ctx.exception))
            self.assertIn("1 superseded record(s) at these settings set aside", str(ctx.exception))
            self.assertIn("exactly one current record", str(ctx.exception))

    def test_a_superseded_record_is_still_set_aside_when_the_count_is_wrong(self):
        # The none-at-these-settings refusal counts current records too, and
        # names how many superseded ones it set aside.
        with tempfile.TemporaryDirectory() as tmp:
            experiment = self._experiment(
                tmp,
                [
                    ("20260101-000000-abcdef0", "1e-4", "tran 20p 10u 0 200p"),
                    ("20260101-000001-abcdef0", None, "tran 200p 10u"),
                ],
            )
            self._record(experiment, "20260101-000000-abcdef0", "G", 0.005)
            self._record(
                experiment, "20260101-000001-abcdef0", "D", 1.543, supersedes="20260101-000000-abcdef0"
            )
            with self.assertRaises(jitter_floor.AnalysisError) as ctx:
                jitter_floor.select_integrator_record(experiment, 20e-12, 1e-4)
            self.assertIn("holds 0 record(s) at a 20 ps dump grid", str(ctx.exception))
            self.assertIn("1 superseded record(s) at these settings set aside", str(ctx.exception))

    def test_no_variant_at_the_settings_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            experiment = self._experiment(
                tmp, [("20260101-000000-abcdef0", None, "tran 200p 10u")]
            )
            self._record(experiment, "20260101-000000-abcdef0", "D", 1.543)
            with self.assertRaises(jitter_floor.AnalysisError) as ctx:
                jitter_floor.select_integrator_record(experiment, 20e-12, None)
            self.assertIn("holds 0 record(s) at a 20 ps dump grid", str(ctx.exception))

    def test_several_variants_at_the_settings_are_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            experiment = self._experiment(
                tmp,
                [
                    ("20260101-000000-abcdef0", "1e-4", "tran 20p 10u 0 200p"),
                    ("20260101-000001-abcdef0", "1e-4", "tran 20p 10u 0 200p"),
                ],
            )
            self._record(experiment, "20260101-000000-abcdef0", "G", 0.005)
            self._record(experiment, "20260101-000001-abcdef0", "G2", 0.006)
            with self.assertRaises(jitter_floor.AnalysisError) as ctx:
                jitter_floor.select_integrator_record(experiment, 20e-12, 1e-4)
            self.assertIn("holds 2 record(s)", str(ctx.exception))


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
            floors = analysis_common.parse_floor_records(experiment)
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

    def test_the_integrators_share_is_removed_in_the_same_quadrature(self):
        # Grid 2.0 % and integrator 1.5 % of the period: the floor removed is
        # sqrt(2.0^2 + 1.5^2) = 2.5 %, and 4.0 % measured leaves
        # sqrt(4.0^2 - 2.5^2) = 3.122 % -- never the grid's share alone, and
        # never an arithmetic sum.
        with tempfile.TemporaryDirectory() as tmp:
            experiment = Path(tmp) / "jitter-floor"
            write_floor_record(experiment, record_id="20260101-000000-abcdef0", pct=2.0)
            floors = analysis_common.parse_floor_records(experiment)
            period_s = 3.9170e-9  # the synthetic floor record's own period
            mc = {
                "record_id": "synthetic",
                "path": Path("sim/pll-lock-mc/records/synthetic.md"),
                "draws": [
                    {
                        "trial": 1,
                        "seed": 1,
                        "verdict": "FAIL",
                        "freq_hz": 1.0 / period_s,
                        "jitter_frac": 0.04,
                        "cycles": 500,
                    }
                ],
            }
            integrator = {"floor_frac": 0.015}
            row = jitter_floor.restate(mc, floors, [], integrator)["rows"][0]
            self.assertAlmostEqual(row["grid_s"], 0.02 * period_s, places=15)
            self.assertAlmostEqual(row["integrator_s"], 0.015 * period_s, places=15)
            self.assertAlmostEqual(row["floor_s"], 0.025 * period_s, places=15)
            self.assertAlmostEqual(row["residual_frac"], math.sqrt(0.04**2 - 0.025**2), places=9)
            # Without an integrator figure the removal is the grid's alone.
            bare = jitter_floor.restate(mc, floors, [])["rows"][0]
            self.assertAlmostEqual(bare["residual_frac"], math.sqrt(0.04**2 - 0.02**2), places=9)

    def test_the_integrators_share_can_make_a_figure_not_separable(self):
        # Measured 2.0 %, grid 1.0 %, integrator 1.8 %: the quadrature floor
        # sqrt(1.0^2 + 1.8^2) = 2.06 % exceeds the measurement, so no
        # residual is reported at all -- not a jitter of zero.
        with tempfile.TemporaryDirectory() as tmp:
            experiment = Path(tmp) / "jitter-floor"
            write_floor_record(experiment, record_id="20260101-000000-abcdef0", pct=1.0)
            floors = analysis_common.parse_floor_records(experiment)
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
                    }
                ],
            }
            row = jitter_floor.restate(mc, floors, [], {"floor_frac": 0.018})["rows"][0]
            self.assertIsNone(row["residual_s"])
            self.assertIsNone(row["residual_frac"])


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
            floors = analysis_common.parse_floor_records(floor_experiment)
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
            floors = analysis_common.parse_floor_records(floor_experiment)
            derived = jitter_floor.restate(mc, floors, cal)
            covered, uncovered = derived["rows"]
            self.assertTrue(covered["has_calibration"])
            self.assertFalse(uncovered["has_calibration"])
            self.assertEqual(covered["calibration_other_grid"], [])
            self.assertEqual(uncovered["calibration_other_grid"], [])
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

    def test_a_family_at_another_grid_is_not_coverage(self):
        """A calibration family at the draw's period but on another grid is
        named, not counted: its implied floors are that grid's regime."""
        with tempfile.TemporaryDirectory() as tmp:
            floor_experiment = Path(tmp) / "jitter-floor"
            cal_experiment = Path(tmp) / "jitter-calibration"
            write_floor_record(
                floor_experiment,
                record_id="20260101-000000-abcdef0",
                pct=0.2,
                period="3.9952n",
                step="20p",
            )
            # The calibration family ran the same period at the 200 ps grid.
            write_calibration_record(
                cal_experiment,
                record_id="20260101-000002-abcdef0",
                variant="K05a",
                period_s=3.9952e-9,
                edge_s=20e-12,
                pct=0.5,
                step="200p",
            )
            floors = analysis_common.parse_floor_records(floor_experiment)
            cal = jitter_floor.parse_calibration_records(cal_experiment)
            mc = {
                "record_id": "synthetic",
                "path": Path("sim/pll-lock-mc/records/synthetic.md"),
                "draws": [
                    {
                        "trial": 1,
                        "seed": 1,
                        "verdict": "FAIL",
                        "freq_hz": 1.0 / 3.9952e-9,
                        "jitter_frac": 0.02,
                        "cycles": 500,
                    }
                ],
            }
            row = jitter_floor.restate(mc, floors, cal)["rows"][0]
            self.assertFalse(row["has_calibration"])
            self.assertEqual(row["calibration_variants"], [])
            self.assertIsNone(row["calibration_bracket"])
            self.assertEqual([c["variant"] for c in row["calibration_other_grid"]], ["K05a"])
            # The same family IS coverage once the floors are at its own grid.
            write_floor_record(
                floor_experiment,
                record_id="20260101-000001-abcdef0",
                variant="Z",
                pct=0.2,
                period="3.9952n",
                step="200p",
            )
            floors_200 = analysis_common.parse_floor_records(floor_experiment, step_s=200e-12)
            row = jitter_floor.restate(mc, floors_200, cal)["rows"][0]
            self.assertTrue(row["has_calibration"])
            self.assertIsNotNone(row["calibration_bracket"])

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
            floors = analysis_common.parse_floor_records(floor_experiment)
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
