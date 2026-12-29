#!/usr/bin/env python3
"""Unit tests for sim/vco-supply-pushing/analysis/pushing.py.

No PDK, ngspice or xschem required: every test below drives the parsing/
derivation functions from a synthetic **Swept-axis measurements** markdown
table it builds itself, so the arithmetic is checked against numbers whose
true `%/V` slope is known by construction, not read back out of a real
record. `RenderRoundTripTests` covers the `--append`/`--check` CLI paths
end-to-end against a scratch file, mirroring how `sim/run_corners.py` mints
and later verifies the derived section.

`MakeVctrlTablesTests` covers `sim/vco-2x-iq-scan/analysis/make_vctrl_tables.py`,
which reads the same **Swept-axis measurements** table through the shared
`sim/analysis_common.parse_swept_table`: the committed stage-1 scan must
re-derive the per-corner VCTRL brackets every graded manifest carries (25,
50 and 100 MHz output), and a corner or record the table cannot support
must be reported, never dropped.

    python3 -m unittest discover -s sim/tests -v
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
for path in (REPO_ROOT, REPO_ROOT / "sim"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import analysis_common  # noqa: E402

from scripts.test_support import load_module  # noqa: E402

PUSHING_PATH = REPO_ROOT / "sim" / "vco-supply-pushing" / "analysis" / "pushing.py"
VCTRL_TABLES_PATH = (
    REPO_ROOT / "sim" / "vco-2x-iq-scan" / "analysis" / "make_vctrl_tables.py"
)
SCAN_RECORD = (
    REPO_ROOT / "sim" / "vco-2x-iq-scan" / "records" / "20261110-175901-04538e4.md"
)
#: The graded manifests whose `measure.sweep.per_point` the stage-1 scan
#: record was turned into, keyed by the target output frequency each took.
GRADED_MANIFESTS = {
    25e6: REPO_ROOT / "sim" / "vco-2x-iq-25mhz" / "testbench" / "tb.json",
    50e6: REPO_ROOT / "sim" / "vco-2x-iq-50mhz" / "testbench" / "tb.json",
    100e6: REPO_ROOT / "sim" / "vco-2x-iq-100mhz" / "testbench" / "tb.json",
}

# sim/vco-supply-pushing/analysis/ is not an importable package (the slug
# directory name has hyphens, which are not valid in a Python package path),
# so the module is loaded directly from its file path -- the same pattern
# sim/run_corners.py itself uses to reach sim/harness without an installed
# package.
pushing = load_module("pushing", PUSHING_PATH)
make_vctrl_tables = load_module("make_vctrl_tables", VCTRL_TABLES_PATH)


def swept_table(rows: list[tuple]) -> str:
    """Build a minimal record body carrying just the `Swept-axis
    measurements` section `parse_swept_table` reads.

    Each row is `(corner, temp_c, supply_v, vctrl_v, freq_text, note)`.
    """
    lines = [
        "- **Swept-axis measurements** (VCTRL vs. output frequency, per PVT point):",
        "",
        "  | Corner | Temp (C) | Supply (V) | VCTRL (V) | f_out | Duty | Note |",
        "  |---|---|---|---|---|---|---|",
    ]
    for corner, temp_c, supply_v, vctrl_v, freq_text, note in rows:
        lines.append(
            f"  | {corner} | {temp_c:g} | {supply_v:.2f} | {vctrl_v:.3f} | "
            f"{freq_text} | 50.0% | {note} |"
        )
    lines.append("")
    lines.append("- **Per-point tuning summary** (endpoint-to-endpoint slope over the swept VCTRL range):")
    lines.append("")
    return "\n".join(lines) + "\n"


class ParseHzTests(unittest.TestCase):
    def test_parses_units(self):
        self.assertAlmostEqual(analysis_common.parse_hz("318.1 MHz"), 318.1e6)
        self.assertAlmostEqual(analysis_common.parse_hz("1.8 GHz"), 1.8e9)
        self.assertAlmostEqual(analysis_common.parse_hz("500 kHz"), 500e3)
        self.assertAlmostEqual(analysis_common.parse_hz("12 Hz"), 12.0)

    def test_dash_is_no_measurement(self):
        self.assertIsNone(analysis_common.parse_hz("-"))
        self.assertIsNone(analysis_common.parse_hz(""))

    def test_rejects_garbage(self):
        with self.assertRaises(analysis_common.AnalysisError):
            analysis_common.parse_hz("not a frequency")
        with self.assertRaises(analysis_common.AnalysisError):
            analysis_common.parse_hz("12 Foo")

    def test_non_numeric_token_is_an_analysis_error(self):
        # `float()` raises a bare ValueError on these; a malformed cell is an
        # analysis refusal like any other unreadable cell, so callers that
        # catch AnalysisError (and nothing else) must see one.
        for text in ("abc MHz", "1.2.3 MHz", "3,1 MHz", ".. MHz"):
            with self.subTest(text=text):
                with self.assertRaises(analysis_common.AnalysisError):
                    analysis_common.parse_hz(text)

    def test_non_positive_or_non_finite_value_is_an_analysis_error(self):
        # `float()` accepts every one of these; none is a frequency a record
        # can carry, and a zero would reach `1/f` downstream unchecked.
        for text in ("0 Hz", "-5 MHz", "nan MHz", "inf MHz", "-inf GHz"):
            with self.subTest(text=text):
                with self.assertRaises(analysis_common.AnalysisError):
                    analysis_common.parse_hz(text)


class FloorTests(unittest.TestCase):
    def test_floor_is_1_over_vdd(self):
        # DR-006: 1/VDD, i.e. 55.6 %/V at 1.80 V.
        self.assertAlmostEqual(pushing.floor_pct_per_v(1.8), 100.0 / 1.8)
        self.assertAlmostEqual(pushing.floor_pct_per_v(1.8), 55.555555, places=4)
        # Scales with the rail: a lower rail has a higher floor.
        self.assertGreater(pushing.floor_pct_per_v(1.62), pushing.floor_pct_per_v(1.98))


class FractionalSlopeTests(unittest.TestCase):
    def test_known_doubling_slope(self):
        # f doubles (100 MHz -> 200 MHz) as V goes 1.0 -> 2.0: mean f is
        # 150 MHz, delta f is 100 MHz over delta V 1.0 -> 100/150/1.0 = 66.7%/V.
        slope, rail = pushing._fractional_slope(100e6, 200e6, 1.0, 2.0)
        self.assertAlmostEqual(slope, 100.0 * 100e6 / 150e6 / 1.0)
        self.assertAlmostEqual(rail, 1.5)

    def test_flat_frequency_is_zero_slope(self):
        slope, rail = pushing._fractional_slope(500e6, 500e6, 1.62, 1.98)
        self.assertAlmostEqual(slope, 0.0)
        self.assertAlmostEqual(rail, 1.80)

    def test_falling_frequency_is_negative(self):
        slope, _ = pushing._fractional_slope(200e6, 100e6, 1.62, 1.98)
        self.assertLess(slope, 0.0)


class ParseSweptTableTests(unittest.TestCase):
    def test_extracts_rows_in_order(self):
        text = swept_table(
            [
                ("tt", 27, 1.62, 0.900, "300 MHz", "-"),
                ("tt", 27, 1.80, 0.900, "320 MHz", "-"),
                ("tt", 27, 1.98, 0.900, "340 MHz", "-"),
            ]
        )
        rows = pushing.parse_swept_table(text)
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[0]["corner"], "tt")
        self.assertEqual(rows[0]["temp_c"], 27.0)
        self.assertEqual(rows[0]["supply_v"], 1.62)
        self.assertEqual(rows[0]["vctrl_v"], 0.900)
        self.assertAlmostEqual(rows[0]["freq_hz"], 300e6)
        self.assertTrue(rows[0]["oscillating"])
        self.assertAlmostEqual(rows[2]["freq_hz"], 340e6)

    def test_no_oscillation_row_is_flagged(self):
        text = swept_table([("ss", -40, 1.62, 0.800, "-", "no oscillation")])
        rows = pushing.parse_swept_table(text)
        self.assertFalse(rows[0]["oscillating"])
        self.assertIsNone(rows[0]["freq_hz"])

    def test_missing_section_raises(self):
        with self.assertRaises(pushing.AnalysisError):
            pushing.parse_swept_table("no such section here\n")

    def test_empty_table_raises(self):
        text = "- **Swept-axis measurements** (nothing follows):\n\n- **Other section**:\n"
        with self.assertRaises(pushing.AnalysisError):
            pushing.parse_swept_table(text)

    def test_empty_table_does_not_borrow_a_later_sections_rows(self):
        # A later section's table can hold rows the swept-row regex also
        # matches; the section boundary must end the table whether or not a
        # row has been read yet, so this stays the empty-table refusal.
        text = (
            "- **Swept-axis measurements** (nothing follows):\n"
            "\n"
            "- **Other section**:\n"
            "\n"
            "  | Corner | Temp (C) | Supply (V) | VCTRL (V) | f_out | Duty | Note |\n"
            "  |---|---|---|---|---|---|---|\n"
            "  | tt | 27 | 1.80 | 0.900 | 300 MHz | 50.0% | - |\n"
        )
        with self.assertRaisesRegex(
            pushing.AnalysisError, "parsed to zero rows"
        ):
            pushing.parse_swept_table(text)


class DeriveTests(unittest.TestCase):
    def test_three_supply_points_yield_one_span(self):
        rows = pushing.parse_swept_table(
            swept_table(
                [
                    ("tt", 27, 1.62, 0.900, "300 MHz", "-"),
                    ("tt", 27, 1.80, 0.900, "300 MHz", "-"),
                    ("tt", 27, 1.98, 0.900, "300 MHz", "-"),
                ]
            )
        )
        derived = pushing.derive(rows)
        self.assertEqual(len(derived), 1)
        entry = derived[0]
        self.assertEqual(entry["corner"], "tt")
        self.assertEqual(entry["vctrl_v"], 0.900)
        self.assertEqual(len(entry["segments"]), 2)  # 1.62->1.80, 1.80->1.98
        self.assertIsNotNone(entry["span"])
        # Flat frequency across the whole supply axis -> zero pushing.
        self.assertAlmostEqual(entry["span"]["slope"], 0.0)
        self.assertAlmostEqual(entry["span"]["rail"], 1.80)

    def test_single_supply_point_has_no_span(self):
        rows = pushing.parse_swept_table(
            swept_table([("tt", 27, 1.80, 0.900, "300 MHz", "-")])
        )
        derived = pushing.derive(rows)
        self.assertEqual(len(derived), 1)
        self.assertIsNone(derived[0]["span"])
        self.assertEqual(derived[0]["segments"], [])

    def test_non_oscillating_point_excluded_from_usable(self):
        rows = pushing.parse_swept_table(
            swept_table(
                [
                    ("tt", 27, 1.62, 0.800, "-", "no oscillation"),
                    ("tt", 27, 1.80, 0.800, "150 MHz", "-"),
                    ("tt", 27, 1.98, 0.800, "160 MHz", "-"),
                ]
            )
        )
        derived = pushing.derive(rows)
        entry = derived[0]
        self.assertEqual(entry["usable"], [1.80, 1.98])
        self.assertIsNotNone(entry["span"])
        self.assertEqual((entry["span"]["v_a"], entry["span"]["v_b"]), (1.80, 1.98))

    def test_distinct_vctrl_and_corner_triples_are_separate_entries(self):
        rows = pushing.parse_swept_table(
            swept_table(
                [
                    ("tt", 27, 1.62, 0.900, "300 MHz", "-"),
                    ("tt", 27, 1.98, 0.900, "340 MHz", "-"),
                    ("tt", 27, 1.62, 1.200, "600 MHz", "-"),
                    ("tt", 27, 1.98, 1.200, "700 MHz", "-"),
                    ("ss", 27, 1.62, 0.900, "250 MHz", "-"),
                    ("ss", 27, 1.98, 0.900, "260 MHz", "-"),
                ]
            )
        )
        derived = pushing.derive(rows)
        keys = {(e["corner"], e["temp_c"], e["vctrl_v"]) for e in derived}
        self.assertEqual(
            keys,
            {("tt", 27.0, 0.900), ("tt", 27.0, 1.200), ("ss", 27.0, 0.900)},
        )


class RenderSectionTests(unittest.TestCase):
    def test_render_reports_above_and_below_floor(self):
        # 1.62->1.98 V, 300->300 MHz: zero pushing, well BELOW the ~55.6 %/V
        # floor.
        rows = pushing.parse_swept_table(
            swept_table(
                [
                    ("tt", 27, 1.62, 0.900, "300 MHz", "-"),
                    ("tt", 27, 1.80, 0.900, "300 MHz", "-"),
                    ("tt", 27, 1.98, 0.900, "300 MHz", "-"),
                    # 1.62->1.98 V, 300->600 MHz: a doubling well ABOVE floor.
                    ("tt", 27, 1.62, 1.200, "300 MHz", "-"),
                    ("tt", 27, 1.80, 1.200, "450 MHz", "-"),
                    ("tt", 27, 1.98, 1.200, "600 MHz", "-"),
                ]
            )
        )
        derived = pushing.derive(rows)
        section = pushing.render_section(derived, "20260101-000000-abcdef0")
        self.assertIn(pushing.SECTION_MARKER, section)
        self.assertIn("BELOW floor", section)
        self.assertIn("ABOVE floor", section)
        self.assertIn("2 (corner, temperature, VCTRL) triples", section)

    def test_render_raises_on_empty_input(self):
        with self.assertRaises(pushing.AnalysisError):
            pushing.render_section([], "20260101-000000-abcdef0")


class RenderRoundTripTests(unittest.TestCase):
    """`--append` then `--check` against a real scratch file, mirroring how
    sim/run_corners.py mints a record and a later reader re-verifies it."""

    def _write_record(self, tmp_path: Path) -> Path:
        record_path = tmp_path / "20260101-000000-abcdef0.md"
        record_path.write_text(
            "# Record 20260101-000000-abcdef0\n\n"
            + swept_table(
                [
                    ("tt", 27, 1.62, 0.900, "300 MHz", "-"),
                    ("tt", 27, 1.80, 0.900, "320 MHz", "-"),
                    ("tt", 27, 1.98, 0.900, "340 MHz", "-"),
                ]
            )
        )
        return record_path

    def test_append_then_check_round_trips(self):
        with tempfile.TemporaryDirectory() as tmp:
            record_path = self._write_record(Path(tmp))
            rc = pushing.main(["--append", str(record_path)])
            self.assertEqual(rc, 0)
            self.assertIn(pushing.SECTION_MARKER, record_path.read_text())

            rc = pushing.main(["--check", str(record_path)])
            self.assertEqual(rc, 0)

    def test_append_twice_refuses(self):
        with tempfile.TemporaryDirectory() as tmp:
            record_path = self._write_record(Path(tmp))
            self.assertEqual(pushing.main(["--append", str(record_path)]), 0)
            self.assertEqual(pushing.main(["--append", str(record_path)]), 1)

    def test_check_detects_drift(self):
        with tempfile.TemporaryDirectory() as tmp:
            record_path = self._write_record(Path(tmp))
            self.assertEqual(pushing.main(["--append", str(record_path)]), 0)
            # Corrupt one digit inside the appended derived section (not the
            # source table above it, which --check re-derives from) so a
            # fresh re-derivation disagrees with what is on disk.
            text = record_path.read_text()
            marker_idx = text.index(pushing.SECTION_MARKER)
            before, after = text[:marker_idx], text[marker_idx:]
            tampered_after = after.replace("BELOW floor", "ABOVE floor", 1)
            self.assertNotEqual(tampered_after, after, "fixture must contain a floor verdict to tamper with")
            record_path.write_text(before + tampered_after)
            self.assertEqual(pushing.main(["--check", str(record_path)]), 1)

    def test_check_without_existing_section_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            record_path = self._write_record(Path(tmp))
            self.assertEqual(pushing.main(["--check", str(record_path)]), 1)


def scan_record_text() -> str:
    """A scan-shaped swept table: one `tt` point that oscillates across
    25 MHz, and one `ss` point whose every sample failed to oscillate."""
    rows = [("ss", -40, 1.62, vctrl_v, "-", "no oscillation") for vctrl_v in (0.560, 0.600, 0.640)]
    rows += [
        ("tt", 27, 1.80, vctrl_v, freq, "-")
        for vctrl_v, freq in (
            (0.600, "16.22 MHz"),
            (0.700, "23.50 MHz"),
            (0.800, "31.00 MHz"),
            (0.900, "38.50 MHz"),
            (1.000, "46.00 MHz"),
        )
    ]
    return swept_table(rows)


class MakeVctrlTablesTests(unittest.TestCase):
    """`make_vctrl_tables.py` reads its scan through the shared swept-table
    parser (`sim/analysis_common.parse_swept_table`, the one `pushing.py`
    uses), so it inherits that parser's refusals instead of scanning every
    line of the record for a frequency-shaped row."""

    OFFSETS = "-0.006,0,0.006"
    TT = "tt_27c_1.80v"
    SS = "ss_-40c_1.62v"

    def _argv(self, record: str, target_hz: float = 25e6, *extra: str) -> list[str]:
        # `--offsets=` is spelled with `=` because its value starts with `-`,
        # which argparse would otherwise take for the next option.
        return [record, "--target-hz", str(target_hz), f"--offsets={self.OFFSETS}", *extra]

    def _run(self, argv: list[str]) -> tuple[int, str, str]:
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            rc = make_vctrl_tables.main(argv)
        return rc, out.getvalue(), err.getvalue()

    def _scratch_record(self, tmp: str, text: str) -> str:
        path = Path(tmp) / "20260101-000000-abcdef0.md"
        path.write_text(text)
        return str(path)

    def test_the_committed_scan_reproduces_every_graded_manifest(self):
        # The stage-1 scan record is what the graded campaigns' per-corner
        # VCTRL brackets were derived from (sim/README.md, `vco-2x-iq-scan`);
        # the shared parser must re-derive exactly the brackets the private
        # one committed, at every target frequency.
        for target_hz, manifest in GRADED_MANIFESTS.items():
            with self.subTest(target_hz=target_hz):
                committed = json.loads(manifest.read_text())["measure"]["sweep"]
                rc, out, err = self._run(self._argv(str(SCAN_RECORD), target_hz))
                self.assertEqual((rc, err), (0, ""))
                table = json.loads(out)
                self.assertEqual(len(table), 45)
                self.assertEqual(table, committed["per_point"])

    def test_apply_writes_the_brackets_into_a_scratch_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            tb_json = Path(tmp) / "tb.json"
            tb_json.write_text(GRADED_MANIFESTS[25e6].read_text())
            rc, out, err = self._run(self._argv(str(SCAN_RECORD), 25e6, "--apply", str(tb_json)))
            self.assertEqual((rc, out, err), (0, "", ""))
            text = tb_json.read_text()
            self.assertTrue(text.endswith("\n"))
            sweep = json.loads(text)["measure"]["sweep"]
            committed = json.loads(GRADED_MANIFESTS[25e6].read_text())["measure"]["sweep"]
            self.assertEqual(sweep["values"], [0.794, 0.8, 0.806])
            self.assertEqual(sweep["per_point"], committed["per_point"])

    def test_parse_scan_keeps_every_corner_and_only_oscillating_samples(self):
        scan = make_vctrl_tables.parse_scan(scan_record_text())
        self.assertEqual(sorted(scan), sorted([self.TT, self.SS]))
        # A point that never oscillated is present with no samples, not absent.
        self.assertEqual(scan[self.SS], [])
        self.assertEqual([v for v, _ in scan[self.TT]], [0.6, 0.7, 0.8, 0.9, 1.0])
        # `<number> * <unit scale>` is the parser's arithmetic; compare to
        # almost-equality rather than to a float literal typed the other way.
        for (_, f_hz), expected_hz in zip(scan[self.TT], (16.22e6, 23.5e6, 31e6, 38.5e6, 46e6)):
            self.assertAlmostEqual(f_hz, expected_hz, places=3)

    def test_a_corner_with_no_oscillating_sample_is_reported_not_dropped(self):
        # Fewer than three oscillating samples already made the exit status
        # nonzero; zero samples used to fall through the row regex entirely,
        # so the corner vanished from the table and the run exited 0.
        with tempfile.TemporaryDirectory() as tmp:
            rc, out, err = self._run(self._argv(self._scratch_record(tmp, scan_record_text())))
        self.assertEqual(rc, 1)
        self.assertEqual(
            err, f"no estimate (fewer than 3 oscillating samples): ['{self.SS}']\n"
        )
        table = json.loads(out)
        self.assertEqual(sorted(table), [self.TT])
        self.assertEqual(len(table[self.TT]), 3)

    def test_a_record_without_a_swept_table_fails_closed(self):
        # An ordinary per-point result table: no swept-axis section at all.
        # This used to print `{}` and exit 0, as if every corner were fine.
        text = (
            "# Record 20260101-000000-abcdef0\n\n"
            "- **Result**:\n\n"
            "  | Corner | Temp (C) | Supply (V) | Verdict | f_out | Duty | Detail |\n"
            "  |---|---|---|---|---|---|---|\n"
            "  | tt | 27 | 1.80 | PASS | 250.3 MHz | 50.0% | f_out 250.3 MHz |\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            rc, out, err = self._run(self._argv(self._scratch_record(tmp, text)))
        self.assertEqual(rc, 2)
        self.assertEqual(out, "")
        self.assertIn("no `Swept-axis measurements` table", err)

    def test_an_empty_swept_table_fails_closed(self):
        text = (
            "- **Swept-axis measurements** (nothing follows):\n\n"
            "- **Per-point tuning summary** (endpoint-to-endpoint slope):\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            rc, out, err = self._run(self._argv(self._scratch_record(tmp, text)))
        self.assertEqual(rc, 2)
        self.assertEqual(out, "")
        self.assertIn("parsed to zero rows", err)

    def test_a_record_that_cannot_be_read_fails_closed(self):
        rc, out, err = self._run(self._argv(str(REPO_ROOT / "sim" / "no-such-record.md")))
        self.assertEqual(rc, 2)
        self.assertEqual(out, "")
        self.assertTrue(err.startswith("error: "), err)

    def _apply_to(self, tmp: str, manifest: bytes) -> tuple[int, str, str, bytes]:
        # `--apply` the committed scan (every corner estimated, so stderr is
        # otherwise empty) to a scratch manifest holding `manifest`; return the
        # run's result together with what the file holds after it.
        tb_json = Path(tmp) / "tb.json"
        tb_json.write_bytes(manifest)
        rc, out, err = self._run(self._argv(str(SCAN_RECORD), 25e6, "--apply", str(tb_json)))
        return rc, out, err, tb_json.read_bytes()

    def test_an_apply_manifest_that_is_not_json_fails_closed(self):
        # json.load raises JSONDecodeError, a ValueError the handler did not
        # catch: the run ended in a traceback with exit status 1, the code
        # that means a scan-coverage shortfall.
        for label, manifest in (
            ("not json", b"not json"),
            ("empty file", b""),
            ("not text", b"\xff\xfe"),
        ):
            with self.subTest(manifest=label), tempfile.TemporaryDirectory() as tmp:
                rc, out, err, after = self._apply_to(tmp, manifest)
                self.assertEqual((rc, out), (2, ""))
                self.assertTrue(err.startswith("error: "), err)
                self.assertEqual(after, manifest)

    def test_an_apply_manifest_without_measure_sweep_fails_closed(self):
        # Valid JSON, but no `measure.sweep` object to write the tables into:
        # a missing key raised KeyError and a non-object there raised
        # TypeError, both uncaught.
        for label, manifest in (
            ("no measure", b"{}"),
            ("no sweep", b'{"measure": {}}'),
            ("sweep is a list", b'{"measure": {"sweep": []}}'),
            ("measure is a list", b'{"measure": []}'),
        ):
            with self.subTest(manifest=label), tempfile.TemporaryDirectory() as tmp:
                rc, out, err, after = self._apply_to(tmp, manifest)
                self.assertEqual((rc, out), (2, ""))
                self.assertTrue(err.startswith("error: "), err)
                self.assertIn("measure.sweep", err)
                self.assertEqual(after, manifest)

    def test_an_apply_manifest_whose_top_level_is_not_an_object_fails_closed(self):
        for label, manifest in (
            ("list", b"[]"),
            ("null", b"null"),
            ("string", b'"tb"'),
            ("number", b"3"),
        ):
            with self.subTest(manifest=label), tempfile.TemporaryDirectory() as tmp:
                rc, out, err, after = self._apply_to(tmp, manifest)
                self.assertEqual((rc, out), (2, ""))
                self.assertTrue(err.startswith("error: "), err)
                self.assertIn("measure.sweep", err)
                self.assertEqual(after, manifest)

    def test_an_apply_manifest_that_cannot_be_read_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            rc, out, err = self._run(
                self._argv(str(SCAN_RECORD), 25e6, "--apply", str(Path(tmp) / "no-such.json"))
            )
        self.assertEqual((rc, out), (2, ""))
        self.assertTrue(err.startswith("error: "), err)


if __name__ == "__main__":
    unittest.main()
