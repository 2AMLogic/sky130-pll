#!/usr/bin/env python3
"""Tests for scripts/spec_rows.py, the shared `spec_rows` declaration
contract.

Three otherwise-independent trees ask the same question of a `spec_rows`
declaration -- sim/harness/report.py of a `tb.json` manifest,
layout/bin/render_common.py of a `spec-rows.json`, and measurements/
aggregate.py of either, when resolving a pre-convention record's citation
from its experiment's declaration: "which spec/target-spec.md row(s) does
this measure, and is the declaration well-formed?" Every rule below was
once asserted separately through each copy (and the aggregate copy had
drifted to accept what the renderers reject), so the rules are pinned once
here and each adapter's own suite pins only its plumbing.

    python3 -m unittest discover -s scripts/tests -v
"""

from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location(
    "spec_rows", ROOT / "scripts" / "spec_rows.py"
)
spec_rows = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(spec_rows)

parse = spec_rows.parse_spec_rows_declaration


class ParseSpecRowsDeclarationTests(unittest.TestCase):
    def test_rows_and_optional_note_round_trip(self):
        self.assertEqual(parse({"spec_rows": [6, 7]}), ([6, 7], ""))
        self.assertEqual(
            parse({"spec_rows": [6, 7], "spec_rows_note": "loop bandwidth"}),
            ([6, 7], "loop bandwidth"),
        )

    def test_row_zero_is_a_row_number_not_a_falsy_edge_case(self):
        # spec/target-spec.md's first summary row is numbered 0, and a
        # naive "if rows" / truthiness check would mishandle it.
        self.assertEqual(parse({"spec_rows": [0]}), ([0], ""))

    def test_note_is_stripped_and_a_blank_note_is_no_note(self):
        self.assertEqual(
            parse({"spec_rows": [6], "spec_rows_note": "  why \n"}), ([6], "why")
        )
        self.assertEqual(parse({"spec_rows": [6], "spec_rows_note": "   "}), ([6], ""))
        self.assertEqual(parse({"spec_rows": [6], "spec_rows_note": None}), ([6], ""))

    def test_empty_declaration_with_a_note_is_an_explicit_measures_none(self):
        self.assertEqual(parse({"spec_rows": [], "spec_rows_note": "plumbing"}), ([], "plumbing"))

    def test_missing_declaration_is_an_error_not_a_silent_default(self):
        with self.assertRaises(spec_rows.SpecRowsError) as ctx:
            parse({"claim": "x"})
        self.assertIn("spec_rows", str(ctx.exception))

    def test_non_object_declaration_is_rejected(self):
        # JSON that parses but is not an object (`[]`, `null`, `"6, 7"`) must
        # surface as the declaration error, not as an AttributeError.
        for declaration in ([6, 7], None, "6, 7", 6):
            with self.subTest(declaration=declaration):
                with self.assertRaises(spec_rows.SpecRowsError):
                    parse(declaration)

    def test_non_list_declaration_is_rejected(self):
        for raw in ("6, 7", {"rows": [6]}, 6):
            with self.subTest(spec_rows=raw):
                with self.assertRaises(spec_rows.SpecRowsError):
                    parse({"spec_rows": raw})

    def test_non_row_number_entry_is_rejected(self):
        # bool is an int subclass, so `True` would pass a bare isinstance
        # check and cite "row 1"; 6.0 likewise is not a row number.
        for entry in ("six", -1, True, False, 6.0, None, [6]):
            with self.subTest(entry=entry):
                with self.assertRaises(spec_rows.SpecRowsError) as ctx:
                    parse({"spec_rows": [entry]})
                self.assertIn(repr(entry), str(ctx.exception))

    def test_one_bad_entry_rejects_the_whole_declaration(self):
        # Nothing is salvaged: a declaration that is half well-formed is
        # malformed, not "[6] minus the junk".
        with self.assertRaises(spec_rows.SpecRowsError):
            parse({"spec_rows": [6, "seven", 8]})

    def test_empty_declaration_without_a_note_is_rejected(self):
        # "this measures no spec row" is a claim, so it has to be argued --
        # and a whitespace-only note is no argument.
        for note in (None, "", "   "):
            with self.subTest(note=note):
                with self.assertRaises(spec_rows.SpecRowsError) as ctx:
                    parse({"spec_rows": [], "spec_rows_note": note})
                self.assertIn("spec_rows_note", str(ctx.exception))

    def test_section_override_only_applies_when_it_declares_its_own_rows(self):
        manifest = {"spec_rows": [6], "spec_rows_note": "base"}
        self.assertEqual(parse(manifest, section={"claim": "mc"}), ([6], "base"))
        self.assertEqual(
            parse(manifest, section={"spec_rows": [9, 10]}), ([9, 10], "")
        )
        self.assertEqual(parse(manifest, section=None), ([6], "base"))

    def test_section_override_is_held_to_the_same_rules_as_the_manifest(self):
        manifest = {"spec_rows": [6], "spec_rows_note": "base"}
        for section in ({"spec_rows": []}, {"spec_rows": ["nine"]}, {"spec_rows": "9"}):
            with self.subTest(section=section):
                with self.assertRaises(spec_rows.SpecRowsError):
                    parse(manifest, section=section)

    def test_error_names_where_the_declaration_came_from(self):
        # sim passes no `where` (a manifest, already named by its caller);
        # layout passes the spec-rows.json path; aggregate the repo-relative
        # path. Every rejection carries it so the message is self-locating.
        for bad in ({"claim": "x"}, {"spec_rows": "6"}, {"spec_rows": [-1]}, {"spec_rows": []}):
            with self.subTest(declaration=bad):
                with self.assertRaises(spec_rows.SpecRowsError) as ctx:
                    parse(bad, where="layout/vco/spec-rows.json")
                self.assertIn("layout/vco/spec-rows.json", str(ctx.exception))
        with self.assertRaises(spec_rows.SpecRowsError) as ctx:
            parse({"claim": "x"})
        self.assertIn("manifest", str(ctx.exception))

    def test_declaration_is_not_mutated(self):
        declaration = {"spec_rows": [6], "spec_rows_note": " why ", "claim": "x"}
        parse(declaration)
        self.assertEqual(
            declaration, {"spec_rows": [6], "spec_rows_note": " why ", "claim": "x"}
        )


class FormatSpecRowsTests(unittest.TestCase):
    def test_rows_lead_the_line_so_the_aggregator_can_read_them(self):
        # measurements/aggregate.py reads the digits immediately after the
        # colon, so any prose has to follow them, never precede them.
        self.assertEqual(spec_rows.format_spec_rows([6, 7], ""), "6, 7")
        self.assertEqual(spec_rows.format_spec_rows([6, 7], "why"), "6, 7 -- why")
        self.assertEqual(spec_rows.format_spec_rows([0], ""), "0")

    def test_no_rows_renders_as_an_explicit_none_with_its_reason(self):
        self.assertEqual(spec_rows.format_spec_rows([], "why"), "none -- why")

    def test_error_is_a_value_error(self):
        # Both adapters' callers treat it as the declaration being wrong, and
        # a JSON decode failure (itself a ValueError) is wrapped in it.
        self.assertTrue(issubclass(spec_rows.SpecRowsError, ValueError))


if __name__ == "__main__":
    unittest.main()
