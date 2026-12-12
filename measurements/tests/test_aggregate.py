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
# sim/ is on sys.path once aggregate is imported (it reads the field through
# this very module, issue #766).
from harness.records_guard import RecordsGuardError, supersedes_ids  # noqa: E402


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


def _sim_supersedes(record_id_superseded: str, record_id: str = "20260901-000000-1234567") -> str:
    # Every occurrence of the fixture's id moves to the superseding record's
    # own id (the H1 *and* the `**Record ID**` bullet), so the superseding
    # record parses under the id the file name and the set assertions use.
    return SIM_RECORD_FIXTURE.replace(
        "20260814-022011-dcd6160", record_id
    ).replace(
        "- **Supersedes**: (none -- first record for this claim)",
        f"- **Supersedes**: `{record_id_superseded}`",
    )


def _sim_supersedes_list(*record_ids_superseded: str) -> str:
    """The same record, naming several predecessors (issue #686) in the form
    `sim/harness/report.py` renders."""
    return _sim_supersedes(", ".join(record_ids_superseded))


# The one committed `**Supersedes**` line that carries its id plus prose
# (sim/vco/records/20260904-163130-f3ae976.md, issue #687), abbreviated.
_SIM_SUPERSEDES_PROSE = (
    "- **Supersedes**: `20260814-022011-dcd6160` (widens that record's "
    "single-corner subset to the full PVT grid -- see this record's own "
    "**Corner matrix run** field)"
)


def _sim_record(record_id: str, text: str = SIM_RECORD_FIXTURE) -> str:
    """The fixture restamped with `record_id` in every place it appears."""
    return text.replace("20260814-022011-dcd6160", record_id)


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


class _RepoTreeTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.repo_root = self._fresh_root()

    def _fresh_root(self) -> Path:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        return Path(tmp.name)

    def write_sim(
        self,
        text: str = SIM_RECORD_FIXTURE,
        *,
        slug: str = "pdk-smoke",
        record_id: str = "20260814-022011-dcd6160",
        declaration: str | None = None,
        repo_root: Path | None = None,
    ) -> Path:
        root = repo_root or self.repo_root
        records_dir = root / "sim" / slug / "records"
        records_dir.mkdir(parents=True, exist_ok=True)
        path = records_dir / f"{record_id}.md"
        path.write_text(text)
        if declaration is not None:
            tb_dir = root / "sim" / slug / "testbench"
            tb_dir.mkdir(parents=True, exist_ok=True)
            (tb_dir / "tb.json").write_text(declaration)
        return path

    def parse_sim(
        self,
        text: str = SIM_RECORD_FIXTURE,
        *,
        slug: str = "pdk-smoke",
        record_id: str = "20260814-022011-dcd6160",
        declaration: str | None = None,
        repo_root: Path | None = None,
    ) -> aggregate.EvidenceRecord:
        root = repo_root or self.repo_root
        path = self.write_sim(
            text, slug=slug, record_id=record_id, declaration=declaration, repo_root=root
        )
        return aggregate.parse_sim_record(path, repo_root=root)

    def write_layout(
        self,
        text: str | None = None,
        *,
        block: str = "trivial-cell",
        record_id: str = "20260814-020940-aa2de71",
        declaration: str | None = None,
        latest: str | None = None,
        repo_root: Path | None = None,
    ) -> Path:
        root = repo_root or self.repo_root
        reports_dir = root / "layout" / block / "reports"
        report_dir = reports_dir / record_id
        report_dir.mkdir(parents=True, exist_ok=True)
        path = report_dir / "record.md"
        body = (
            text
            if text is not None
            else LAYOUT_RECORD_FIXTURE.replace("20260814-020940-aa2de71", record_id)
        )
        path.write_text(body)
        if declaration is not None:
            (root / "layout" / block / "spec-rows.json").write_text(declaration)
        if latest is not None:
            (reports_dir / "LATEST").write_text(f"{latest}\n")
        return path

    def parse_layout(
        self,
        text: str | None = None,
        *,
        block: str = "trivial-cell",
        record_id: str = "20260814-020940-aa2de71",
        declaration: str | None = None,
        latest: str | None = None,
        repo_root: Path | None = None,
    ) -> aggregate.EvidenceRecord:
        root = repo_root or self.repo_root
        path = self.write_layout(
            text,
            block=block,
            record_id=record_id,
            declaration=declaration,
            latest=latest,
            repo_root=root,
        )
        return aggregate.parse_layout_record(path, repo_root=root)


class ParseSpecRowsTests(_RepoTreeTestCase):
    def test_parses_number_parameter_anchor_and_target(self):
        spec_path = self.repo_root / "target-spec.md"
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
        spec_path = self.repo_root / "target-spec.md"
        spec_path.write_text(shuffled)
        rows = aggregate.parse_spec_rows(spec_path)
        self.assertEqual([r.number for r in rows], [1, 2, 9])


class ParseSimRecordTests(_RepoTreeTestCase):
    def test_extracts_record_id_claim_verdict_and_detail(self):
        rec = self.parse_sim(SIM_RECORD_FIXTURE)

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
        rec = self.parse_sim(
            SIM_RECORD_FAIL_FIXTURE, record_id="20260815-000000-cafef00"
        )

        self.assertEqual(rec.verdict, "FAIL")
        self.assertEqual(rec.detail, "26/27 points passed")

    def test_pex_overall_verdict_heading(self):
        for verdict in ("PASS", "FAIL"):
            with self.subTest(verdict=verdict):
                rec = self.parse_sim(f"## Overall verdict: {verdict}\n", slug="pll-pex")
                self.assertEqual(rec.verdict, verdict)
                self.assertEqual(rec.detail, "")

    def test_spec_row_citation_is_parsed_when_present(self):
        rec = self.parse_sim(SIM_RECORD_WITH_SPEC_ROW_FIXTURE)
        self.assertEqual(rec.spec_rows, [1, 2])
        self.assertEqual(rec.spec_rows_source, aggregate.SOURCE_RECORD)

    def test_record_declaring_none_is_distinguished_from_declaring_nothing(self):
        declared_none = SIM_RECORD_FIXTURE.replace(
            "- **Claim**:",
            "- **Spec row(s)**: none -- harness plumbing only\n- **Claim**:",
        )
        rec = self.parse_sim(declared_none)
        self.assertEqual(rec.spec_rows, [])
        self.assertEqual(rec.spec_rows_source, aggregate.SOURCE_RECORD)

        rec = self.parse_sim(SIM_RECORD_FIXTURE)
        self.assertEqual(rec.spec_rows_source, aggregate.SOURCE_UNDECLARED)

    def test_malformed_citation_is_surfaced_not_read_as_no_rows(self):
        malformed = SIM_RECORD_FIXTURE.replace(
            "- **Claim**:",
            "- **Spec row(s)**: TBD once #1 ratifies\n- **Claim**:",
        )
        rec = self.parse_sim(malformed)
        self.assertEqual(rec.spec_rows, [])
        self.assertEqual(rec.spec_rows_source, aggregate.SOURCE_MALFORMED)

    def test_manifest_declaration_covers_a_record_that_predates_the_convention(self):
        # sim/README.md's append-only rule forbids editing an existing record
        # to add the citation line, so the experiment's own (mutable) manifest
        # is where the mapping lives for those.
        rec = self.parse_sim(
            SIM_RECORD_FIXTURE,
            declaration=json.dumps({"spec_rows": [1], "spec_rows_note": "lock time"}),
        )
        self.assertEqual(rec.spec_rows, [1])
        self.assertEqual(rec.spec_rows_source, aggregate.SOURCE_MANIFEST)

    def test_a_records_own_citation_wins_over_the_manifest(self):
        rec = self.parse_sim(
            SIM_RECORD_WITH_SPEC_ROW_FIXTURE,
            declaration=json.dumps({"spec_rows": [99]}),
        )
        self.assertEqual(rec.spec_rows, [1, 2])
        self.assertEqual(rec.spec_rows_source, aggregate.SOURCE_RECORD)

    def test_supersedes_reference_is_parsed(self):
        rec = self.parse_sim(
            _sim_supersedes("20260814-022011-dcd6160"),
            record_id="20260901-000000-1234567",
        )
        self.assertEqual(rec.supersedes, ("20260814-022011-dcd6160",))

    def test_supersedes_list_is_parsed_in_order(self):
        """Issue #686: a record may name several predecessors, comma-separated
        (backticked or bare); every one is read, in the order written."""
        listed = self.parse_sim(
            _sim_supersedes_list("20260814-022011-dcd6160", "20260815-000000-cafef00"),
            record_id="20260901-000000-1234567",
        )
        bare = self.parse_sim(
            _sim_supersedes_list(
                "20260814-022011-dcd6160", "20260815-000000-cafef00"
            ).replace("`", ""),
            record_id="20260901-000000-1234567",
        )
        expected = ("20260814-022011-dcd6160", "20260815-000000-cafef00")
        self.assertEqual(listed.supersedes, expected)
        self.assertEqual(bare.supersedes, expected)

    def test_supersedes_with_trailing_prose_resolves_to_the_first_record_id(self):
        # The way sim/harness/records_guard.py reads the field: prose after a
        # backticked id ends the list, and the id before it is read (issue
        # #687, symptom 1).
        text = _sim_record("20260901-000000-1234567").replace(
            "- **Supersedes**: (none -- first record for this claim)",
            _SIM_SUPERSEDES_PROSE,
        )
        rec = self.parse_sim(text, record_id="20260901-000000-1234567")
        self.assertEqual(rec.supersedes, ("20260814-022011-dcd6160",))
        self.assertEqual(rec.record_id, "20260901-000000-1234567")

    def test_bare_supersedes_id_without_backticks_is_resolved(self):
        text = _sim_record("20260901-000000-1234567").replace(
            "- **Supersedes**: (none -- first record for this claim)",
            "- **Supersedes**: 20260814-022011-dcd6160",
        )
        rec = self.parse_sim(text, record_id="20260901-000000-1234567")
        self.assertEqual(rec.supersedes, ("20260814-022011-dcd6160",))

    def test_first_record_wording_without_parentheses_supersedes_none(self):
        text = _sim_record("20260901-000000-1234567").replace(
            "- **Supersedes**: (none -- first record for this claim)",
            "- **Supersedes**: none -- first record for this claim",
        )
        rec = self.parse_sim(text, record_id="20260901-000000-1234567")
        self.assertEqual(rec.supersedes, ())

    def test_supersedes_value_with_no_record_id_supersedes_none(self):
        text = _sim_record("20260901-000000-1234567").replace(
            "- **Supersedes**: (none -- first record for this claim)",
            "- **Supersedes**: the previous run",
        )
        rec = self.parse_sim(text, record_id="20260901-000000-1234567")
        self.assertEqual(rec.supersedes, ())
        rec = self.parse_sim(SIM_RECORD_FIXTURE)
        self.assertEqual(rec.supersedes, ())

    def test_supersedes_field_is_read_by_records_guard_supersedes_ids(self):
        """Issue #766: `_parse_supersedes` delegates to the one definition of
        the field's syntax, `records_guard.supersedes_ids`, over every
        attested form of a committed `**Supersedes**` line -- bare,
        backticked, backticked with prose, bare and backticked lists, and
        both "first record" wordings -- rather than re-deriving it."""
        a, b = "20260814-022011-dcd6160", "20260815-000000-cafef00"
        attested = {
            "bare": (a, (a,)),
            "backticked": (f"`{a}`", (a,)),
            "backticked with prose": (_SIM_SUPERSEDES_PROSE.split(": ", 1)[1], (a,)),
            "bare list": (f"{a}, {b}", (a, b)),
            "backticked list": (f"`{a}`, `{b}`", (a, b)),
            "first record, parenthesised": ("(none -- first record for this claim)", ()),
            "first record, bare": ("none (first record for this experiment)", ()),
        }
        self.assertIs(aggregate.supersedes_ids, supersedes_ids)
        for form, (value, expected) in attested.items():
            with self.subTest(form=form):
                self.assertEqual(supersedes_ids(value), expected)
                self.assertEqual(aggregate._parse_supersedes(value), expected)

    def test_a_supersedes_value_the_guard_refuses_supersedes_nothing(self):
        """Issue #766: a value outside the syntax is refused, not searched for
        an id. The reader this replaces recovered an id from each of the
        first four -- from the fourth a *different* id, `...-abcdef`, that
        names no record -- and would have marked that record superseded."""
        a = "20260101-000000-abcdef0"
        refused = (
            f"{a}, n/a",
            f"{a} (note), 20260101-000001-abcdef0",
            f"see {a}",
            f"{a}1",
            "the previous run",
            "",
        )
        for value in refused:
            with self.subTest(value=value):
                with self.assertRaises(RecordsGuardError):
                    supersedes_ids(value)
                self.assertEqual(aggregate._parse_supersedes(value), ())

        # ... and in a record, such a line leaves every record current.
        self.write_sim(_sim_record(a), slug="vco", record_id=a)
        for n, value in enumerate(refused[:4]):
            newer = f"20260102-00000{n}-abcdef0"
            self.write_sim(
                _sim_record(newer).replace(
                    "- **Supersedes**: (none -- first record for this claim)",
                    f"- **Supersedes**: {value}",
                ),
                slug="vco",
                record_id=newer,
            )
        records = aggregate.discover_evidence(self.repo_root)
        superseded = aggregate.compute_superseded_ids(self.repo_root, records)
        self.assertEqual(superseded, set())


class ParseLayoutRecordTests(_RepoTreeTestCase):
    def test_extracts_id_from_directory_claim_and_checklist_counts(self):
        rec = self.parse_layout(LAYOUT_RECORD_FIXTURE)

        self.assertEqual(rec.record_id, "20260814-020940-aa2de71")
        self.assertEqual(rec.kind, "layout")
        self.assertEqual(rec.block, "trivial-cell")
        self.assertIn("Trivial-cell proof", rec.claim)
        self.assertEqual(rec.verdict, "PASS")
        self.assertEqual(rec.detail, "2/2 checks passed")
        self.assertEqual(rec.spec_rows, [])

    def test_fail_verdict_and_partial_checklist(self):
        rec = self.parse_layout(
            LAYOUT_RECORD_FAIL_FIXTURE, record_id="20260901-000000-abcdef0"
        )

        self.assertEqual(rec.verdict, "FAIL")
        self.assertEqual(rec.detail, "1/2 checks passed")

    def test_block_declaration_covers_a_record_that_predates_the_convention(self):
        rec = self.parse_layout(
            LAYOUT_RECORD_FIXTURE,
            declaration=json.dumps({"spec_rows": [], "spec_rows_note": "flow proof only"}),
        )
        self.assertEqual(rec.spec_rows, [])
        self.assertEqual(rec.spec_rows_source, aggregate.SOURCE_MANIFEST)


class MalformedDeclarationFallbackTests(_RepoTreeTestCase):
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

    def test_malformed_sim_declaration_is_surfaced_as_malformed(self):
        for name, declaration in self.MALFORMED_DECLARATIONS:
            with self.subTest(malformed=name):
                rec = self.parse_sim(
                    declaration=declaration, repo_root=self._fresh_root()
                )
                self.assertEqual(rec.spec_rows, [])
                self.assertEqual(rec.spec_rows_source, aggregate.SOURCE_MALFORMED)

    def test_malformed_layout_declaration_is_surfaced_as_malformed(self):
        for name, declaration in self.MALFORMED_DECLARATIONS:
            with self.subTest(malformed=name):
                rec = self.parse_layout(
                    declaration=declaration, repo_root=self._fresh_root()
                )
                self.assertEqual(rec.spec_rows, [])
                self.assertEqual(rec.spec_rows_source, aggregate.SOURCE_MALFORMED)

    def test_malformed_note_names_the_declaration_and_the_rule_it_broke(self):
        rec = self.parse_sim(declaration='{"spec_rows": ["six"]}')
        self.assertIn("sim/pdk-smoke/testbench/tb.json", rec.spec_rows_note)
        self.assertIn("'six'", rec.spec_rows_note)

    def test_malformed_citation_is_counted_as_undeclared_not_as_manifest_resolved(self):
        # The scan summary lumps malformed in with undeclared; it must not
        # inflate the "resolved from the experiment's declaration" count.
        rec = self.parse_sim(declaration='{"spec_rows": []}')
        data = aggregate.build_report([], [rec], repo_root=self.repo_root)
        summary = aggregate.scan_summary(data)
        self.assertEqual(summary["cited_by_manifest"], 0)
        self.assertEqual(summary["undeclared"], 1)

    def test_object_without_spec_rows_is_still_undeclared(self):
        # The legacy path is unchanged for a declaration that simply
        # predates the convention: no `spec_rows` key is "nothing declared".
        for kind in ("sim", "layout"):
            with self.subTest(kind=kind):
                reader = self.parse_sim if kind == "sim" else self.parse_layout
                rec = reader(declaration='{"claim": "x"}', repo_root=self._fresh_root())
                self.assertEqual(rec.spec_rows_source, aggregate.SOURCE_UNDECLARED)

    def test_valid_declaration_still_resolves_from_the_manifest(self):
        for kind in ("sim", "layout"):
            with self.subTest(kind=kind):
                reader = self.parse_sim if kind == "sim" else self.parse_layout
                rec = reader(
                    declaration='{"spec_rows": [1], "spec_rows_note": "lock time"}',
                    repo_root=self._fresh_root(),
                )
                self.assertEqual(rec.spec_rows, [1])
                self.assertEqual(rec.spec_rows_source, aggregate.SOURCE_MANIFEST)
                self.assertEqual(rec.spec_rows_note, "lock time")


class SupersessionTests(_RepoTreeTestCase):
    """Supersession is keyed on `(kind, block, record_id)` -- the experiment
    scopes the id (issue #687). Record ids are `<YYYYMMDD>-<HHMMSS>-<commit7>`
    minted per campaign at one-second resolution, so two experiments can carry
    the same id; a `**Supersedes**` line is read the way
    `sim/harness/records_guard.py` reads it."""

    @staticmethod
    def _current_keys(data: aggregate.ReportData) -> set:
        """Every record the report treats as current, once, as a key."""
        return {r.key for recs in data.rows.values() for r in recs} | {
            r.key for r in data.unmapped
        }

    def test_sim_record_named_in_a_newer_records_supersedes_field_is_excluded(self):
        self.write_sim(SIM_RECORD_FIXTURE)
        self.write_sim(
            _sim_supersedes("20260814-022011-dcd6160"),
            record_id="20260901-000000-1234567",
        )
        records = aggregate.discover_evidence(self.repo_root)
        superseded = aggregate.compute_superseded_ids(self.repo_root, records)

        self.assertIn(("sim", "pdk-smoke", "20260814-022011-dcd6160"), superseded)
        self.assertNotIn(("sim", "pdk-smoke", "20260901-000000-1234567"), superseded)
        self.assertEqual(len(superseded), 1)

    def test_supersedes_line_with_trailing_prose_marks_its_target_superseded(self):
        # Issue #687, symptom 1: the id followed by prose used to resolve to
        # nothing, so the target stayed current in the rollup.
        newer = _sim_record("20260901-000000-1234567").replace(
            "- **Supersedes**: (none -- first record for this claim)",
            _SIM_SUPERSEDES_PROSE,
        )
        self.write_sim(SIM_RECORD_FIXTURE)
        self.write_sim(newer, record_id="20260901-000000-1234567")
        records = aggregate.discover_evidence(self.repo_root)
        superseded = aggregate.compute_superseded_ids(self.repo_root, records)
        data = aggregate.build_report([], records, repo_root=self.repo_root)

        self.assertEqual(superseded, {("sim", "pdk-smoke", "20260814-022011-dcd6160")})
        self.assertEqual(
            self._current_keys(data), {("sim", "pdk-smoke", "20260901-000000-1234567")}
        )
        self.assertEqual(data.superseded_count, 1)

    def test_shared_record_id_is_superseded_only_within_its_own_experiment(self):
        # Issue #687, symptom 2: the committed `divider` and
        # `vco-supply-pushing` records share 20261130-070617-4154748. A later
        # `divider` record superseding that id must leave the other
        # experiment's record of the same id current.
        shared = "20261130-070617-4154748"
        newer = "20261201-000000-abcdef0"
        for slug in ("divider", "vco-supply-pushing"):
            self.write_sim(_sim_record(shared), slug=slug, record_id=shared)
        self.write_sim(_sim_supersedes(shared, newer), slug="divider", record_id=newer)
        records = aggregate.discover_evidence(self.repo_root)
        superseded = aggregate.compute_superseded_ids(self.repo_root, records)
        data = aggregate.build_report([], records, repo_root=self.repo_root)

        self.assertEqual(superseded, {("sim", "divider", shared)})
        self.assertEqual(
            self._current_keys(data),
            {("sim", "vco-supply-pushing", shared), ("sim", "divider", newer)},
        )
        self.assertEqual(data.superseded_count, 1)

    def test_supersedes_naming_an_id_absent_from_its_own_experiment_is_a_no_op(self):
        # records_guard refuses such a pointer at write time, within the
        # lane's own records/. Were one committed anyway, it names nothing
        # here -- and must not reach into another experiment that holds the id.
        elsewhere = "20260814-022011-dcd6160"
        newer = "20260901-000000-1234567"
        self.write_sim(_sim_record(elsewhere), slug="vco", record_id=elsewhere)
        self.write_sim(_sim_supersedes(elsewhere, newer), slug="pdk-smoke", record_id=newer)
        records = aggregate.discover_evidence(self.repo_root)
        superseded = aggregate.compute_superseded_ids(self.repo_root, records)
        data = aggregate.build_report([], records, repo_root=self.repo_root)

        self.assertEqual(superseded, set())
        self.assertEqual(
            self._current_keys(data),
            {("sim", "vco", elsewhere), ("sim", "pdk-smoke", newer)},
        )
        self.assertEqual(data.superseded_count, 0)

    def test_every_record_named_in_a_supersedes_list_is_excluded(self):
        """Issue #686: a re-qualification that absorbs several records of one
        campaign marks each of them superseded, and only them."""
        self.write_sim(SIM_RECORD_FIXTURE)
        self.write_sim(SIM_RECORD_FAIL_FIXTURE, record_id="20260815-000000-cafef00")
        self.write_sim(
            _sim_supersedes_list("20260814-022011-dcd6160", "20260815-000000-cafef00"),
            record_id="20260901-000000-1234567",
        )
        records = aggregate.discover_evidence(self.repo_root)
        superseded = aggregate.compute_superseded_ids(self.repo_root, records)
        data = aggregate.build_report([], records, repo_root=self.repo_root)
        out = aggregate.render_markdown(data)
        payload = json.loads(aggregate.render_json(data))

        self.assertEqual(
            superseded,
            {
                ("sim", "pdk-smoke", "20260814-022011-dcd6160"),
                ("sim", "pdk-smoke", "20260815-000000-cafef00"),
            },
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
        self.write_sim(SIM_RECORD_FIXTURE)
        self.write_sim(
            _sim_supersedes_list("20260901-000000-1234567", "20260814-022011-dcd6160"),
            record_id="20260901-000000-1234567",
        )
        records = aggregate.discover_evidence(self.repo_root)
        superseded = aggregate.compute_superseded_ids(self.repo_root, records)

        self.assertEqual(superseded, {("sim", "pdk-smoke", "20260814-022011-dcd6160")})

    def test_layout_record_not_named_by_latest_pointer_is_excluded(self):
        self.write_layout(record_id="20260814-020940-aa2de71")
        self.write_layout(
            record_id="20260901-000000-abcdef0", latest="20260901-000000-abcdef0"
        )
        records = aggregate.discover_evidence(self.repo_root)
        superseded = aggregate.compute_superseded_ids(self.repo_root, records)

        self.assertIn(("layout", "trivial-cell", "20260814-020940-aa2de71"), superseded)
        self.assertNotIn(("layout", "trivial-cell", "20260901-000000-abcdef0"), superseded)
        self.assertEqual(len(superseded), 1)

    def test_missing_latest_pointer_leaves_all_layout_records_current(self):
        self.write_layout(record_id="20260814-020940-aa2de71")
        records = aggregate.discover_evidence(self.repo_root)
        superseded = aggregate.compute_superseded_ids(self.repo_root, records)

        self.assertEqual(superseded, set())

    def test_latest_pointer_supersedes_only_within_its_own_block(self):
        # A LATEST pointer in one block must not reach a record of the same id
        # in another block, whether or not that block has a pointer of its own.
        shared = "20260814-020940-aa2de71"
        current = "20260901-000000-abcdef0"
        for other_latest in (None, shared):
            with self.subTest(other_block_latest=other_latest):
                root = self._fresh_root()
                self.write_layout(block="trivial-cell", record_id=shared, repo_root=root)
                self.write_layout(
                    block="trivial-cell", record_id=current, latest=current, repo_root=root
                )
                self.write_layout(
                    block="other-cell", record_id=shared, latest=other_latest, repo_root=root
                )
                records = aggregate.discover_evidence(root)
                superseded = aggregate.compute_superseded_ids(root, records)
                data = aggregate.build_report([], records, repo_root=root)

                self.assertEqual(superseded, {("layout", "trivial-cell", shared)})
                self.assertEqual(
                    self._current_keys(data),
                    {("layout", "trivial-cell", current), ("layout", "other-cell", shared)},
                )
                self.assertEqual(data.superseded_count, 1)

    def test_sim_slug_and_layout_block_sharing_a_name_do_not_share_supersession(self):
        # The block alone is not the experiment: the kind is part of the key.
        shared = "20260814-022011-dcd6160"
        self.write_sim(_sim_record(shared), slug="trivial-cell", record_id=shared)
        self.write_sim(
            _sim_supersedes(shared),
            slug="trivial-cell",
            record_id="20260901-000000-1234567",
        )
        self.write_layout(block="trivial-cell", record_id=shared, latest=shared)
        records = aggregate.discover_evidence(self.repo_root)
        superseded = aggregate.compute_superseded_ids(self.repo_root, records)
        data = aggregate.build_report([], records, repo_root=self.repo_root)

        self.assertEqual(superseded, {("sim", "trivial-cell", shared)})
        self.assertEqual(
            self._current_keys(data),
            {
                ("sim", "trivial-cell", "20260901-000000-1234567"),
                ("layout", "trivial-cell", shared),
            },
        )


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

    @classmethod
    def setUpClass(cls) -> None:
        cls.repo_root = MEASUREMENTS_DIR.parent
        cls.spec_rows = aggregate.parse_spec_rows(cls.repo_root / "spec" / "target-spec.md")
        cls.records = aggregate.discover_evidence(cls.repo_root)

    def test_aggregates_real_evidence_without_error(self):
        data = aggregate.build_report(
            self.spec_rows, self.records, repo_root=self.repo_root
        )

        self.assertGreaterEqual(len(self.spec_rows), 19)
        self.assertGreaterEqual(len(self.records), 2)  # pdk-smoke + trivial-cell, at least

        blocks = {(r.kind, r.block) for r in self.records}
        self.assertIn(("sim", "pdk-smoke"), blocks)
        self.assertIn(("layout", "trivial-cell"), blocks)

        markdown = aggregate.render_markdown(data)
        self.assertIn("# PLL characterization report", markdown)
        self.assertIn("No evidence", markdown)  # no record cites a spec row yet

        # render_json must not raise and must be valid JSON.
        json.loads(aggregate.render_json(data))

    def test_vco_record_superseded_through_a_prose_supersedes_line_is_not_current(self):
        """Issue #687, symptom 1, over the real tree: the `sim/vco` chain is
        `20260819-131741-fe0e6df` <- `20260904-163130-f3ae976` (whose
        `**Supersedes**` line carries prose after the id) <-
        `20261130-070036-4154748`. `records_guard` resolves that middle line;
        the rollup used to resolve it to nothing and list its target as
        current. Records are append-only, so the chain only ever grows."""
        superseded = aggregate.compute_superseded_ids(self.repo_root, self.records)
        by_key = {r.key: r for r in self.records}

        target = ("sim", "vco", "20260819-131741-fe0e6df")
        via = ("sim", "vco", "20260904-163130-f3ae976")
        head = ("sim", "vco", "20261130-070036-4154748")
        self.assertEqual(by_key[via].supersedes, ("20260819-131741-fe0e6df",))
        self.assertIn(target, superseded)
        self.assertIn(via, superseded)  # named by the head, a line later
        self.assertNotIn(head, superseded)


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
        md = aggregate.render_markdown(
            aggregate.ReportData(
                generated_at="t",
                spec_rows=[],
                rows={},
                unmapped=[],
                total_scanned=0,
                superseded_count=0,
            )
        )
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
