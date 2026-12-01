#!/usr/bin/env python3
"""Unit tests for measurements/aggregate.py's evidence-record parsing and
rollup logic (issue #22). No PDK, ngspice, xschem, or klt required.

    python3 -m unittest discover -s measurements/tests -v
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

MEASUREMENTS_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(MEASUREMENTS_DIR))

import aggregate  # noqa: E402


SPEC_FIXTURE = """\
# fixture spec

## Summary table

| # | Parameter | DRAFT target (starting point) | Source | sky130 open question |
|---|---|---|---|---|
| 0 | [Supply flavor](#supply-flavor) | 1.8 V core -- **RATIFIED** | sky130 core device menu | settled |
| 1 | [Lock time](#lock-time) | < 100 us | gf180-pll row 9 | re-verify |
| 2 | [Power](#power) | a budget, TBD | gf180-pll row 10 | re-budget |
"""


SIM_RECORD_FIXTURE = """\
# Record 20260814-022011-dcd6160

- **Record ID**: 20260814-022011-dcd6160
- **Claim**: harness self-test -- proves the plumbing works end to end.
- **Netlist provenance**: schematic, SHA-256 `deadbeef`
- **Environment provenance**:
  - PDK: ciel `sky130A`
- **Corner matrix run**:
  - Total points: 27
- **Methodology / criteria / limitations**:
  - Per-point criterion: ok
- **Result**:

  | Corner | Temp (C) | Supply (V) | Verdict | Detail |
  |---|---|---|---|---|
  | tt | 27 | 1.80 | PASS | ok |

  - **Overall: PASS** (27/27 points passed)
- **Links**:
  - Testbench: `sim/pdk-smoke/testbench/`
- **Timestamp / author**: 2026-08-14T02:30:11Z, agent-builder
- **Supersedes**: (none -- first record for this claim)
"""


SIM_RECORD_WITH_SPEC_ROW_FIXTURE = SIM_RECORD_FIXTURE.replace(
    "- **Supersedes**: (none -- first record for this claim)",
    "- **Spec row(s)**: 1, 2\n- **Supersedes**: (none -- first record for this claim)",
)


SIM_RECORD_FAIL_FIXTURE = """\
# Record 20260815-000000-cafef00

- **Record ID**: 20260815-000000-cafef00
- **Claim**: a claim that failed one corner.
- **Result**:

  - **Overall: FAIL** (26/27 points passed)
- **Timestamp / author**: 2026-08-15T00:00:00Z, agent-builder
- **Supersedes**: (none -- first record for this claim)
"""


def _sim_supersedes(record_id_superseded: str) -> str:
    """The fixture as a later record (`20260901-000000-1234567`, in its H1 and
    its **Record ID** line alike) naming `record_id_superseded`."""
    return SIM_RECORD_FIXTURE.replace(
        "20260814-022011-dcd6160", "20260901-000000-1234567"
    ).replace(
        "- **Supersedes**: (none -- first record for this claim)",
        f"- **Supersedes**: `{record_id_superseded}`",
    )


def _sim_supersedes_list(*record_ids_superseded: str) -> str:
    """The same record, naming several predecessors (issue #686) in the form
    `sim/harness/report.py` renders."""
    return _sim_supersedes(", ".join(record_ids_superseded))


LAYOUT_RECORD_FIXTURE = """\
# Layout DRC/LVS record: 20260814-020940-aa2de71

Trivial-cell proof of the `klt`-driven DRC/LVS flow -- not PLL-block layout.

## Overall verdict: PASS

- [x] DRC on trivial_mos_array is clean
- [x] LVS matches the known-good reference

## Flow

1. `klt gen mos_array`

## Provenance

- Record ID: `20260814-020940-aa2de71`
"""


LAYOUT_RECORD_FAIL_FIXTURE = """\
# Layout DRC/LVS record: 20260901-000000-abcdef0

A layout record with one failing check.

## Overall verdict: FAIL

- [x] DRC on trivial_mos_array is clean
- [ ] LVS matches the known-good reference

## Provenance

- Record ID: `20260901-000000-abcdef0`
"""


class ParseSpecRowsTests(unittest.TestCase):
    def test_parses_number_parameter_anchor_and_target(self):
        with tempfile.TemporaryDirectory() as tmp:
            spec_path = Path(tmp) / "target-spec.md"
            spec_path.write_text(SPEC_FIXTURE)
            rows = aggregate.parse_spec_rows(spec_path)

        self.assertEqual([r.number for r in rows], [0, 1, 2])
        self.assertEqual(rows[1].parameter, "Lock time")
        self.assertEqual(rows[1].anchor, "lock-time")
        self.assertEqual(rows[1].draft_target, "< 100 us")

    def test_rows_sorted_by_number_even_if_file_is_not(self):
        shuffled = SPEC_FIXTURE.replace(
            "| 0 | [Supply flavor]", "| 9 | [Supply flavor]"
        )
        with tempfile.TemporaryDirectory() as tmp:
            spec_path = Path(tmp) / "target-spec.md"
            spec_path.write_text(shuffled)
            rows = aggregate.parse_spec_rows(spec_path)
        self.assertEqual([r.number for r in rows], [1, 2, 9])


class ParseSimRecordTests(unittest.TestCase):
    def _write(self, tmp: str, text: str, slug: str = "pdk-smoke") -> Path:
        repo_root = Path(tmp)
        records_dir = repo_root / "sim" / slug / "records"
        records_dir.mkdir(parents=True)
        record_id = "20260814-022011-dcd6160" if "cafef00" not in text else "20260815-000000-cafef00"
        path = records_dir / f"{record_id}.md"
        path.write_text(text)
        return repo_root, path

    def test_extracts_record_id_claim_verdict_and_detail(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo_root, path = self._write(tmp, SIM_RECORD_FIXTURE)
            rec = aggregate.parse_sim_record(path, repo_root=repo_root)

        self.assertEqual(rec.record_id, "20260814-022011-dcd6160")
        self.assertEqual(rec.kind, "sim")
        self.assertEqual(rec.block, "pdk-smoke")
        self.assertIn("harness self-test", rec.claim)
        self.assertEqual(rec.verdict, "PASS")
        self.assertEqual(rec.detail, "27/27 points passed")
        self.assertEqual(rec.spec_rows, [])
        self.assertEqual(rec.supersedes, ())
        self.assertEqual(
            rec.path.as_posix(), "sim/pdk-smoke/records/20260814-022011-dcd6160.md"
        )

    def test_fail_verdict_and_detail_extracted(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo_root, path = self._write(tmp, SIM_RECORD_FAIL_FIXTURE)
            rec = aggregate.parse_sim_record(path, repo_root=repo_root)

        self.assertEqual(rec.verdict, "FAIL")
        self.assertEqual(rec.detail, "26/27 points passed")

    def test_spec_row_citation_is_parsed_when_present(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo_root, path = self._write(tmp, SIM_RECORD_WITH_SPEC_ROW_FIXTURE)
            rec = aggregate.parse_sim_record(path, repo_root=repo_root)
        self.assertEqual(rec.spec_rows, [1, 2])
        self.assertEqual(rec.spec_rows_source, aggregate.SOURCE_RECORD)

    def test_record_declaring_none_is_distinguished_from_declaring_nothing(self):
        declared_none = SIM_RECORD_FIXTURE.replace(
            "- **Claim**:",
            "- **Spec row(s)**: none -- harness plumbing only\n- **Claim**:",
        )
        with tempfile.TemporaryDirectory() as tmp:
            repo_root, path = self._write(tmp, declared_none)
            rec = aggregate.parse_sim_record(path, repo_root=repo_root)
        self.assertEqual(rec.spec_rows, [])
        self.assertEqual(rec.spec_rows_source, aggregate.SOURCE_RECORD)

        with tempfile.TemporaryDirectory() as tmp:
            repo_root, path = self._write(tmp, SIM_RECORD_FIXTURE)
            rec = aggregate.parse_sim_record(path, repo_root=repo_root)
        self.assertEqual(rec.spec_rows_source, aggregate.SOURCE_UNDECLARED)

    def test_malformed_citation_is_surfaced_not_read_as_no_rows(self):
        malformed = SIM_RECORD_FIXTURE.replace(
            "- **Claim**:",
            "- **Spec row(s)**: TBD once #1 ratifies\n- **Claim**:",
        )
        with tempfile.TemporaryDirectory() as tmp:
            repo_root, path = self._write(tmp, malformed)
            rec = aggregate.parse_sim_record(path, repo_root=repo_root)
        self.assertEqual(rec.spec_rows, [])
        self.assertEqual(rec.spec_rows_source, aggregate.SOURCE_MALFORMED)

    def test_manifest_declaration_covers_a_record_that_predates_the_convention(self):
        # sim/README.md's append-only rule forbids editing an existing record
        # to add the citation line, so the experiment's own (mutable) manifest
        # is where the mapping lives for those.
        with tempfile.TemporaryDirectory() as tmp:
            repo_root, path = self._write(tmp, SIM_RECORD_FIXTURE)
            tb = repo_root / "sim" / "pdk-smoke" / "testbench"
            tb.mkdir(parents=True)
            (tb / "tb.json").write_text(
                json.dumps({"spec_rows": [1], "spec_rows_note": "lock time"})
            )
            rec = aggregate.parse_sim_record(path, repo_root=repo_root)
        self.assertEqual(rec.spec_rows, [1])
        self.assertEqual(rec.spec_rows_source, aggregate.SOURCE_MANIFEST)

    def test_a_records_own_citation_wins_over_the_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo_root, path = self._write(tmp, SIM_RECORD_WITH_SPEC_ROW_FIXTURE)
            tb = repo_root / "sim" / "pdk-smoke" / "testbench"
            tb.mkdir(parents=True)
            (tb / "tb.json").write_text(json.dumps({"spec_rows": [99]}))
            rec = aggregate.parse_sim_record(path, repo_root=repo_root)
        self.assertEqual(rec.spec_rows, [1, 2])
        self.assertEqual(rec.spec_rows_source, aggregate.SOURCE_RECORD)

    def test_supersedes_reference_is_parsed(self):
        text = _sim_supersedes("20260814-022011-dcd6160")
        with tempfile.TemporaryDirectory() as tmp:
            repo_root = Path(tmp)
            records_dir = repo_root / "sim" / "pdk-smoke" / "records"
            records_dir.mkdir(parents=True)
            path = records_dir / "20260901-000000-1234567.md"
            path.write_text(text)
            rec = aggregate.parse_sim_record(path, repo_root=repo_root)
        self.assertEqual(rec.supersedes, ("20260814-022011-dcd6160",))

    def test_supersedes_list_is_parsed_in_order(self):
        """Issue #686: a record may name several predecessors, comma-separated
        (backticked or bare); every one is read, in the order written."""
        with tempfile.TemporaryDirectory() as tmp:
            repo_root = Path(tmp)
            records_dir = repo_root / "sim" / "pdk-smoke" / "records"
            records_dir.mkdir(parents=True)
            path = records_dir / "20260901-000000-1234567.md"
            path.write_text(_sim_supersedes_list(
                "20260814-022011-dcd6160", "20260815-000000-cafef00"))
            listed = aggregate.parse_sim_record(path, repo_root=repo_root)
            path.write_text(_sim_supersedes_list(
                "20260814-022011-dcd6160", "20260815-000000-cafef00").replace("`", ""))
            bare = aggregate.parse_sim_record(path, repo_root=repo_root)
        expected = ("20260814-022011-dcd6160", "20260815-000000-cafef00")
        self.assertEqual(listed.supersedes, expected)
        self.assertEqual(bare.supersedes, expected)

    def test_first_record_supersedes_none(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo_root, path = self._write(tmp, SIM_RECORD_FIXTURE)
            rec = aggregate.parse_sim_record(path, repo_root=repo_root)
        self.assertEqual(rec.supersedes, ())


class ParseLayoutRecordTests(unittest.TestCase):
    def _write(self, tmp: str, text: str, record_id: str, block: str = "trivial-cell") -> tuple[Path, Path]:
        repo_root = Path(tmp)
        report_dir = repo_root / "layout" / block / "reports" / record_id
        report_dir.mkdir(parents=True)
        path = report_dir / "record.md"
        path.write_text(text)
        return repo_root, path

    def test_extracts_id_from_directory_claim_and_checklist_counts(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo_root, path = self._write(
                tmp, LAYOUT_RECORD_FIXTURE, "20260814-020940-aa2de71"
            )
            rec = aggregate.parse_layout_record(path, repo_root=repo_root)

        self.assertEqual(rec.record_id, "20260814-020940-aa2de71")
        self.assertEqual(rec.kind, "layout")
        self.assertEqual(rec.block, "trivial-cell")
        self.assertIn("Trivial-cell proof", rec.claim)
        self.assertEqual(rec.verdict, "PASS")
        self.assertEqual(rec.detail, "2/2 checks passed")
        self.assertEqual(rec.spec_rows, [])

    def test_fail_verdict_and_partial_checklist(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo_root, path = self._write(
                tmp, LAYOUT_RECORD_FAIL_FIXTURE, "20260901-000000-abcdef0"
            )
            rec = aggregate.parse_layout_record(path, repo_root=repo_root)

        self.assertEqual(rec.verdict, "FAIL")
        self.assertEqual(rec.detail, "1/2 checks passed")

    def test_block_declaration_covers_a_record_that_predates_the_convention(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo_root, path = self._write(
                tmp, LAYOUT_RECORD_FIXTURE, "20260814-020940-aa2de71"
            )
            (repo_root / "layout" / "trivial-cell" / "spec-rows.json").write_text(
                json.dumps({"spec_rows": [], "spec_rows_note": "flow proof only"})
            )
            rec = aggregate.parse_layout_record(path, repo_root=repo_root)
        self.assertEqual(rec.spec_rows, [])
        self.assertEqual(rec.spec_rows_source, aggregate.SOURCE_MANIFEST)


class MalformedDeclarationFallbackTests(unittest.TestCase):
    """A pre-convention record's citation comes from its experiment's own
    declaration, and that declaration is held to the same contract the
    renderers enforce (scripts/spec_rows.py). A malformed one is surfaced as
    `SOURCE_MALFORMED` -- never silently read as "measures no rows"
    (`SOURCE_MANIFEST`), never as "declares nothing" (`SOURCE_UNDECLARED`),
    and never with its bad entry kept (`rows=[-1]`) or dropped (`rows=[]`).
    The repo-wide guard in test_spec_row_citations.py fails on any *current*
    record resolving this way, so a typo is caught the push it lands."""

    MALFORMED_DECLARATIONS = (
        ("empty rows without a note", '{"spec_rows": []}'),
        ("string entry", '{"spec_rows": ["six"]}'),
        ("negative row", '{"spec_rows": [-1]}'),
        ("boolean entry", '{"spec_rows": [true]}'),
        ("rows not a list", '{"spec_rows": "6, 7"}'),
        ("corrupt JSON", '{"spec_rows": [6,'),
        ("non-object JSON", "[6, 7]"),
        ("null JSON", "null"),
    )

    def _sim_record(self, tmp: str, declaration: str) -> aggregate.EvidenceRecord:
        repo_root = Path(tmp)
        records = repo_root / "sim" / "pdk-smoke" / "records"
        records.mkdir(parents=True)
        path = records / "20260814-022011-dcd6160.md"
        path.write_text(SIM_RECORD_FIXTURE)
        testbench = repo_root / "sim" / "pdk-smoke" / "testbench"
        testbench.mkdir(parents=True)
        (testbench / "tb.json").write_text(declaration)
        return aggregate.parse_sim_record(path, repo_root=repo_root)

    def _layout_record(self, tmp: str, declaration: str) -> aggregate.EvidenceRecord:
        repo_root = Path(tmp)
        report_dir = repo_root / "layout" / "trivial-cell" / "reports" / "20260814-020940-aa2de71"
        report_dir.mkdir(parents=True)
        (report_dir / "record.md").write_text(LAYOUT_RECORD_FIXTURE)
        (repo_root / "layout" / "trivial-cell" / "spec-rows.json").write_text(declaration)
        return aggregate.parse_layout_record(report_dir / "record.md", repo_root=repo_root)

    def test_malformed_sim_declaration_is_surfaced_as_malformed(self):
        for name, declaration in self.MALFORMED_DECLARATIONS:
            with self.subTest(malformed=name), tempfile.TemporaryDirectory() as tmp:
                rec = self._sim_record(tmp, declaration)
                self.assertEqual(rec.spec_rows, [])
                self.assertEqual(rec.spec_rows_source, aggregate.SOURCE_MALFORMED)

    def test_malformed_layout_declaration_is_surfaced_as_malformed(self):
        for name, declaration in self.MALFORMED_DECLARATIONS:
            with self.subTest(malformed=name), tempfile.TemporaryDirectory() as tmp:
                rec = self._layout_record(tmp, declaration)
                self.assertEqual(rec.spec_rows, [])
                self.assertEqual(rec.spec_rows_source, aggregate.SOURCE_MALFORMED)

    def test_malformed_note_names_the_declaration_and_the_rule_it_broke(self):
        with tempfile.TemporaryDirectory() as tmp:
            rec = self._sim_record(tmp, '{"spec_rows": ["six"]}')
        self.assertIn("sim/pdk-smoke/testbench/tb.json", rec.spec_rows_note)
        self.assertIn("'six'", rec.spec_rows_note)

    def test_malformed_citation_is_counted_as_undeclared_not_as_manifest_resolved(self):
        # The scan summary lumps malformed in with undeclared; it must not
        # inflate the "resolved from the experiment's declaration" count.
        with tempfile.TemporaryDirectory() as tmp:
            rec = self._sim_record(tmp, '{"spec_rows": []}')
            data = aggregate.build_report([], [rec], repo_root=Path(tmp))
        self.assertEqual(
            sum(1 for r in aggregate._all_current(data) if r.spec_rows_source == aggregate.SOURCE_MANIFEST),
            0,
        )
        self.assertEqual(
            sum(
                1
                for r in aggregate._all_current(data)
                if r.spec_rows_source in (aggregate.SOURCE_UNDECLARED, aggregate.SOURCE_MALFORMED)
            ),
            1,
        )

    def test_object_without_spec_rows_is_still_undeclared(self):
        # The legacy path is unchanged for a declaration that simply
        # predates the convention: no `spec_rows` key is "nothing declared".
        for kind in ("sim", "layout"):
            with self.subTest(kind=kind), tempfile.TemporaryDirectory() as tmp:
                reader = self._sim_record if kind == "sim" else self._layout_record
                rec = reader(tmp, '{"claim": "x"}')
                self.assertEqual(rec.spec_rows_source, aggregate.SOURCE_UNDECLARED)

    def test_valid_declaration_still_resolves_from_the_manifest(self):
        for kind in ("sim", "layout"):
            with self.subTest(kind=kind), tempfile.TemporaryDirectory() as tmp:
                reader = self._sim_record if kind == "sim" else self._layout_record
                rec = reader(tmp, '{"spec_rows": [1], "spec_rows_note": "lock time"}')
                self.assertEqual(rec.spec_rows, [1])
                self.assertEqual(rec.spec_rows_source, aggregate.SOURCE_MANIFEST)
                self.assertEqual(rec.spec_rows_note, "lock time")


class SupersessionTests(unittest.TestCase):
    def test_sim_record_named_in_a_newer_records_supersedes_field_is_excluded(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo_root = Path(tmp)
            records_dir = repo_root / "sim" / "pdk-smoke" / "records"
            records_dir.mkdir(parents=True)
            (records_dir / "20260814-022011-dcd6160.md").write_text(SIM_RECORD_FIXTURE)
            (records_dir / "20260901-000000-1234567.md").write_text(
                _sim_supersedes("20260814-022011-dcd6160")
            )
            records = aggregate.discover_evidence(repo_root)
            superseded = aggregate.compute_superseded_ids(repo_root, records)

        self.assertIn("20260814-022011-dcd6160", superseded)
        self.assertNotIn("20260901-000000-1234567", superseded)

    def test_every_record_named_in_a_supersedes_list_is_excluded(self):
        """Issue #686: a re-qualification that absorbs several records of one
        campaign marks each of them superseded, and only them."""
        with tempfile.TemporaryDirectory() as tmp:
            repo_root = Path(tmp)
            records_dir = repo_root / "sim" / "pdk-smoke" / "records"
            records_dir.mkdir(parents=True)
            (records_dir / "20260814-022011-dcd6160.md").write_text(SIM_RECORD_FIXTURE)
            (records_dir / "20260815-000000-cafef00.md").write_text(SIM_RECORD_FAIL_FIXTURE)
            (records_dir / "20260901-000000-1234567.md").write_text(
                _sim_supersedes_list("20260814-022011-dcd6160", "20260815-000000-cafef00")
            )
            records = aggregate.discover_evidence(repo_root)
            superseded = aggregate.compute_superseded_ids(repo_root, records)
            data = aggregate.build_report([], records, repo_root=repo_root)
            out = aggregate.render_markdown(data)
            payload = json.loads(aggregate.render_json(data))

        self.assertEqual(
            superseded, {"20260814-022011-dcd6160", "20260815-000000-cafef00"}
        )
        self.assertEqual(data.superseded_count, 2)
        self.assertIn("Current (non-superseded): 1", out)
        self.assertEqual(
            [r["supersedes"] for r in payload["unmapped_evidence"]],
            [["20260814-022011-dcd6160", "20260815-000000-cafef00"]],
        )

    def test_a_record_naming_itself_is_not_superseded_by_itself(self):
        """A malformed self-pointer never drops the record from the rollup --
        the aggregator does not silently omit evidence."""
        with tempfile.TemporaryDirectory() as tmp:
            repo_root = Path(tmp)
            records_dir = repo_root / "sim" / "pdk-smoke" / "records"
            records_dir.mkdir(parents=True)
            (records_dir / "20260814-022011-dcd6160.md").write_text(SIM_RECORD_FIXTURE)
            (records_dir / "20260901-000000-1234567.md").write_text(
                _sim_supersedes_list("20260901-000000-1234567", "20260814-022011-dcd6160")
            )
            records = aggregate.discover_evidence(repo_root)
            superseded = aggregate.compute_superseded_ids(repo_root, records)

        self.assertEqual(superseded, {"20260814-022011-dcd6160"})

    def test_layout_record_not_named_by_latest_pointer_is_excluded(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo_root = Path(tmp)
            reports_dir = repo_root / "layout" / "trivial-cell" / "reports"
            for record_id, text in (
                ("20260814-020940-aa2de71", LAYOUT_RECORD_FIXTURE),
                (
                    "20260901-000000-abcdef0",
                    LAYOUT_RECORD_FIXTURE.replace(
                        "20260814-020940-aa2de71", "20260901-000000-abcdef0"
                    ),
                ),
            ):
                d = reports_dir / record_id
                d.mkdir(parents=True)
                (d / "record.md").write_text(text)
            (reports_dir / "LATEST").write_text("20260901-000000-abcdef0\n")

            records = aggregate.discover_evidence(repo_root)
            superseded = aggregate.compute_superseded_ids(repo_root, records)

        self.assertIn("20260814-020940-aa2de71", superseded)
        self.assertNotIn("20260901-000000-abcdef0", superseded)

    def test_missing_latest_pointer_leaves_all_layout_records_current(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo_root = Path(tmp)
            report_dir = (
                repo_root / "layout" / "trivial-cell" / "reports" / "20260814-020940-aa2de71"
            )
            report_dir.mkdir(parents=True)
            (report_dir / "record.md").write_text(LAYOUT_RECORD_FIXTURE)

            records = aggregate.discover_evidence(repo_root)
            superseded = aggregate.compute_superseded_ids(repo_root, records)

        self.assertEqual(superseded, set())


class BuildReportTests(unittest.TestCase):
    def _spec_rows(self):
        return [
            aggregate.SpecRow(0, "Supply flavor", "supply-flavor", "1.8 V core"),
            aggregate.SpecRow(1, "Lock time", "lock-time", "< 100 us"),
        ]

    def _rec(self, spec_rows=(), record_id="20260101-000000-abcdef0") -> aggregate.EvidenceRecord:
        return aggregate.EvidenceRecord(
            record_id=record_id,
            kind="sim",
            block="some-block",
            claim="a claim",
            verdict="PASS",
            detail="ok",
            spec_rows=list(spec_rows),
            path=Path(f"sim/some-block/records/{record_id}.md"),
        )

    def test_row_with_no_matching_evidence_has_empty_list(self):
        data = aggregate.build_report(self._spec_rows(), [], repo_root=Path("."))
        self.assertEqual(data.rows[0], [])
        self.assertEqual(data.rows[1], [])
        self.assertEqual(data.unmapped, [])

    def test_record_citing_a_row_is_attached_to_that_row_not_unmapped(self):
        rec = self._rec(spec_rows=[1])
        data = aggregate.build_report(self._spec_rows(), [rec], repo_root=Path("."))
        self.assertEqual(data.rows[1], [rec])
        self.assertEqual(data.rows[0], [])
        self.assertEqual(data.unmapped, [])

    def test_record_citing_no_row_is_unmapped(self):
        rec = self._rec(spec_rows=[])
        data = aggregate.build_report(self._spec_rows(), [rec], repo_root=Path("."))
        self.assertEqual(data.unmapped, [rec])
        self.assertEqual(data.rows[0], [])
        self.assertEqual(data.rows[1], [])

    def test_record_citing_an_unknown_row_number_is_unmapped_not_dropped(self):
        # Defends "no silent omission": a citation to a row this spec
        # snapshot doesn't have must still surface somewhere.
        rec = self._rec(spec_rows=[99])
        data = aggregate.build_report(self._spec_rows(), [rec], repo_root=Path("."))
        self.assertEqual(data.unmapped, [rec])


class RenderMarkdownTests(unittest.TestCase):
    def test_row_with_no_evidence_renders_the_literal_marker(self):
        spec_rows = [aggregate.SpecRow(0, "Supply flavor", "supply-flavor", "1.8 V core")]
        data = aggregate.build_report(spec_rows, [], repo_root=Path("."))
        out = aggregate.render_markdown(data)
        self.assertIn("| 0 | Supply flavor | 1.8 V core | No evidence | -- | -- |", out)

    def test_mapped_evidence_renders_verdict_and_citation(self):
        spec_rows = [aggregate.SpecRow(1, "Lock time", "lock-time", "< 100 us")]
        rec = aggregate.EvidenceRecord(
            record_id="20260101-000000-abcdef0",
            kind="sim",
            block="lock-time-campaign",
            claim="a claim",
            verdict="PASS",
            detail="ok",
            spec_rows=[1],
            path=Path("sim/lock-time-campaign/records/20260101-000000-abcdef0.md"),
        )
        data = aggregate.build_report(spec_rows, [rec], repo_root=Path("."))
        out = aggregate.render_markdown(data)
        self.assertIn("sim/lock-time-campaign (20260101-000000-abcdef0)", out)
        self.assertIn("PASS", out)
        self.assertIn(
            "`sim/lock-time-campaign/records/20260101-000000-abcdef0.md`", out
        )

    def test_json_round_trips(self):
        import json

        spec_rows = [aggregate.SpecRow(0, "Supply flavor", "supply-flavor", "1.8 V core")]
        data = aggregate.build_report(spec_rows, [], repo_root=Path("."))
        payload = json.loads(aggregate.render_json(data))
        self.assertEqual(payload["rows"][0]["number"], 0)
        self.assertEqual(payload["rows"][0]["evidence"], [])
        self.assertEqual(payload["scan_summary"]["total_scanned"], 0)


class RealRepoSmokeTest(unittest.TestCase):
    """Runs the aggregator against this repo's actual checked-in
    harness-plumbing evidence (sim/pdk-smoke, layout/trivial-cell) -- the
    automated counterpart of issue #22's manual test-plan item. Neither
    record carries a PLL spec-row claim, so this proves the rollup
    mechanism, not a PLL result."""

    def test_aggregates_real_evidence_without_error(self):
        repo_root = MEASUREMENTS_DIR.parent
        spec_rows = aggregate.parse_spec_rows(repo_root / "spec" / "target-spec.md")
        records = aggregate.discover_evidence(repo_root)
        data = aggregate.build_report(spec_rows, records, repo_root=repo_root)

        self.assertGreaterEqual(len(spec_rows), 19)
        self.assertGreaterEqual(len(records), 2)  # pdk-smoke + trivial-cell, at least

        blocks = {(r.kind, r.block) for r in records}
        self.assertIn(("sim", "pdk-smoke"), blocks)
        self.assertIn(("layout", "trivial-cell"), blocks)

        markdown = aggregate.render_markdown(data)
        self.assertIn("# PLL characterization report", markdown)
        self.assertIn("No evidence", markdown)  # no record cites a spec row yet

        # render_json must not raise and must be valid JSON.
        import json

        json.loads(aggregate.render_json(data))


class FmaxRollupTests(unittest.TestCase):
    """Issue #244: per-corner divider Fmax bounds in the rollup."""

    def _data(self, cells):
        rec = aggregate.EvidenceRecord(
            record_id="20260101-000000-abcdef0", kind="sim", block="divider-fmax",
            claim="c", verdict="PASS", detail="", spec_rows=[4],
            path=Path("sim/divider-fmax/records/20260101-000000-abcdef0.md"),
        )
        return aggregate.ReportData(
            generated_at="t", spec_rows=[], rows={}, unmapped=[], total_scanned=1,
            superseded_count=0, fmax=[(rec, cells)],
        )

    def test_empty_section_says_so_and_does_not_claim_item_8(self):
        md = aggregate.render_markdown(self._data([]).__class__(
            generated_at="t", spec_rows=[], rows={}, unmapped=[], total_scanned=0, superseded_count=0))
        self.assertIn("No Fmax record has been committed yet.", md)
        self.assertIn("does not make item 8 met", md)

    def test_worst_cell_is_a_bracket_and_censored_cells_are_counted_not_folded(self):
        C = aggregate.FmaxCell
        cells = [
            C(25, "ss", "-40", "1.62", "BRACKETED", 1150.0, 1175.0),
            C(25, "tt", "27", "1.80", "BRACKETED", 1325.0, 1350.0),
            C(25, "ff", "125", "1.98", "CENSORED_HIGH", 2600.0, None),
            C(4, "tt", "27", "1.80", "INCONCLUSIVE", None, None),
        ]
        md = aggregate.render_markdown(self._data(cells))
        self.assertIn("| 25 | 3 | BRACKETED: 2, CENSORED_HIGH: 1 | 1150 | ss / -40 / 1.62 | 1175 |", md)
        self.assertIn("| 4 | 1 | INCONCLUSIVE: 1 | -- | -- | -- |", md)
        self.assertIn("`sim/divider-fmax/records/20260101-000000-abcdef0.md`", md)

    def test_parse_ignores_records_without_the_table(self):
        self.assertEqual(aggregate.parse_fmax_cells("# Record\n- **Overall: PASS**\n"), [])


if __name__ == "__main__":
    unittest.main()
