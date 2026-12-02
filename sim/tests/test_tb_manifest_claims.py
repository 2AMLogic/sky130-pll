"""Issues #673 / #679: no `tb.json` manifest, schematic or analysis script may
pin a record id as "the current record". The harness splices a manifest's
`claim` and `methodology_note` into every record it mints, verbatim -- so a
sentence naming the then-latest record is stale from the very next re-run on.
One committed record went out saying "the current record (...) shows 17/27
points PASS" about its own predecessor while its own Result table read 43/45,
and attributed its failures to one resistor when its own logs split them across
two. The standing result lives in `sim/README.md`, `measurements/report.md` and
each record's own Result table and `Supersedes` chain; a manifest states what
the campaign measures.

#679 extends the same rule to the prose surfaces the manifest glob did not
reach: every schematic under `sim/` (the `v {xschem ...}` header comments cite
records and quote their figures) and every `sim/*/analysis/*.py` script (module
docstrings do the same). Neither is spliced into a minted record -- xschem
drops the header block when netlisting -- so the staleness stays in one place
and is correctable in place, which is why #673 scoped its guard to the
manifests first and why these surfaces were a follow-up rather than part of
that change.

Pins, over the committed files (no PDK, no simulation):

- no string in any `sim/*/testbench/tb.json` -- top-level or nested -- reads
  `current record` followed by a record id;
- no line of any `sim/**/*.sch` or `sim/*/analysis/*.py` does either;
- the regex catches both attested spellings ("The current record (ID)" and
  "the current record ID"), case-insensitively, at any nesting depth, and
  leaves a record id cited without that phrase alone;
- the sweeps really reach the files: every file the issues named is in the
  scanned set, so an empty or mis-rooted glob cannot pass vacuously -- the
  schematic sweep included, which has to be an `rglob` because a
  `sim/*/testbench/*.sch` glob drops the two under `sim/lockdet-timing/`;
- nothing under a `records/` directory is ever scanned: a record's own text is
  append-only evidence and legitimately says whatever it said when minted.
"""

from __future__ import annotations

import json
import re
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
SIM_DIR = REPO_ROOT / "sim"

RECORD_ID = r"\d{8}-\d{6}-[0-9a-f]{7}"
CURRENT_RECORD_PIN = re.compile(
    r"current record\s*\(?\s*`?" + RECORD_ID,
    re.IGNORECASE,
)

NAMED_MANIFESTS = (
    "sim/pll/testbench/tb.json",
    "sim/jitter-floor/testbench/tb.json",
)

# The two files #679 named, plus the two schematics that a
# `sim/*/testbench/*.sch` glob would silently drop.
NAMED_SOURCES = (
    "sim/jitter-floor/testbench/tb_jitter_floor.sch",
    "sim/pll-lock-mc/analysis/negative_control_reachability.py",
    "sim/lockdet-timing/phase/tb_phase_windows.sch",
    "sim/lockdet-timing/watchdog/tb_watchdog.sch",
)


def iter_strings(value, path=()):
    """Yield `(path, text)` for every string in a parsed JSON value, at any
    nesting depth under dicts and lists; `path` is a tuple of keys/indices."""
    if isinstance(value, str):
        yield path, value
    elif isinstance(value, dict):
        for key, item in value.items():
            yield from iter_strings(item, path + (str(key),))
    elif isinstance(value, list):
        for index, item in enumerate(value):
            yield from iter_strings(item, path + (str(index),))


def current_record_pins(manifest_path: Path) -> list[tuple[str, str]]:
    """Every `current record <id>` phrase in one manifest, as
    `(dotted field path, matched phrase)` -- in file order."""
    with manifest_path.open(encoding="utf-8") as handle:
        manifest = json.load(handle)
    hits = []
    for path, text in iter_strings(manifest):
        match = CURRENT_RECORD_PIN.search(text)
        if match is not None:
            hits.append((".".join(path), match.group(0)))
    return hits


def current_record_pins_in_text(source_path: Path) -> list[tuple[int, str]]:
    """Every `current record <id>` phrase in one plain-text file, as
    `(1-based line number the phrase starts on, matched phrase)` -- in file
    order. Searched over the whole file rather than line by line so a phrase
    wrapped across a line break (`record` closing one line, the id opening the
    next) is caught as well."""
    text = source_path.read_text(encoding="utf-8")
    return [
        (text.count("\n", 0, match.start()) + 1, match.group(0))
        for match in CURRENT_RECORD_PIN.finditer(text)
    ]


class CurrentRecordPinRegexTestCase(unittest.TestCase):
    def test_catches_the_parenthesised_spelling(self):
        """The `sim/pll` manifests' form: `The current record (ID) shows ...`."""
        self.assertRegex(
            "The current record (20260819-123508-fe0e6df) shows 17/27 points PASS",
            CURRENT_RECORD_PIN,
        )

    def test_catches_the_bare_spelling(self):
        """The `sim/jitter-floor` manifest's form: `the current record ID, ...`."""
        self.assertRegex(
            "the grid of the current record 20260925-224917-3a2dd6e, whose",
            CURRENT_RECORD_PIN,
        )

    def test_is_case_insensitive_and_tolerates_a_backticked_id(self):
        self.assertRegex(
            "the Current Record `20260925-224917-3a2dd6e` reads",
            CURRENT_RECORD_PIN,
        )

    def test_leaves_a_record_id_cited_without_the_phrase_alone(self):
        """A record id on its own is a durable reference -- it names the
        record whose settings a manifest copied, and that fact does not
        change when a later record is minted. Only the word `current` is
        the defect."""
        for text in (
            "the grid of sim/pll-lock-mc record 20260925-224917-3a2dd6e, whose",
            "the superseded record 20260924-222341-a9375a5 (issue #178)",
            "the latest record's own Result table",
            "the tip of its Supersedes chain under sim/pll/records/",
            "20260925-203420-d8b1ab7's variant G",
        ):
            self.assertNotRegex(text, CURRENT_RECORD_PIN)

    def test_requires_a_well_formed_record_id(self):
        """A short hex tail or a stray timestamp is not a record id."""
        for text in (
            "the current record 20260925-224917-3a2dd6",
            "the current record 20260925-224917",
            "the current record's settings",
        ):
            self.assertNotRegex(text, CURRENT_RECORD_PIN)


class CurrentRecordPinSweepTestCase(unittest.TestCase):
    def manifests(self) -> list[Path]:
        return sorted(SIM_DIR.glob("*/testbench/tb.json"))

    def sources(self) -> list[Path]:
        """The plain-text surfaces that cite records in prose: every schematic
        under `sim/` -- an `rglob`, so the two under `sim/lockdet-timing/`
        are reached too -- and every `sim/*/analysis/*.py` script, with
        anything filed under a `records/` directory left out."""
        candidates = [*SIM_DIR.rglob("*.sch"), *SIM_DIR.glob("*/analysis/*.py")]
        return sorted(
            p for p in candidates if "records" not in p.relative_to(REPO_ROOT).parts
        )

    def test_sweep_reaches_the_manifests_the_issue_named(self):
        """Guard against a vacuous pass: the glob must resolve the two
        manifests the issue named, so an empty or mis-rooted sweep fails
        loudly rather than reporting no offenders."""
        scanned = {p.relative_to(REPO_ROOT).as_posix() for p in self.manifests()}
        for named in NAMED_MANIFESTS:
            self.assertIn(named, scanned)

    def test_sweep_reaches_the_sources_the_issues_named(self):
        """Same guard for the #679 surfaces: the sweep must be non-empty and
        must resolve both files that issue named, plus the two schematics a
        `sim/*/testbench/*.sch` glob would silently drop."""
        scanned = {p.relative_to(REPO_ROOT).as_posix() for p in self.sources()}
        self.assertTrue(scanned, "the source sweep resolved no files at all")
        for named in NAMED_SOURCES:
            self.assertIn(named, scanned)

    def test_sweep_never_reads_records(self):
        """A record's own text is append-only evidence: it says whatever it
        said when minted. The sweep must stay out of `records/` even if a
        schematic or script is ever filed there."""
        for source_path in self.sources():
            self.assertNotIn(
                "records", source_path.relative_to(REPO_ROOT).parts, source_path
            )

    def test_no_manifest_pins_a_current_record_id(self):
        offenders = []
        for manifest_path in self.manifests():
            for field_path, phrase in current_record_pins(manifest_path):
                offenders.append(
                    f"{manifest_path.relative_to(REPO_ROOT).as_posix()}: "
                    f"{field_path}: {phrase!r}"
                )
        self.assertEqual(
            offenders, [],
            "a tb.json string names a record as 'the current record'; it is "
            "spliced verbatim into every record minted after it and goes stale "
            "at the next re-run -- state what the campaign measures and leave "
            "the result to the record's own Result table / Supersedes chain",
        )

    def test_no_source_pins_a_current_record_id(self):
        offenders = []
        for source_path in self.sources():
            relative = source_path.relative_to(REPO_ROOT).as_posix()
            for line, phrase in current_record_pins_in_text(source_path):
                offenders.append(f"{relative}:{line}: {phrase!r}")
        self.assertEqual(
            offenders, [],
            "a schematic header or analysis script names a record as 'the "
            "current record'; it goes stale in place at the next re-run of the "
            "campaign it cites and takes the figures quoted beside it along -- "
            "cite the record by id (a durable reference) and leave 'current' "
            "to the record's own Supersedes chain",
        )

    def test_nested_strings_are_scanned(self):
        """Edge case from the issue: a string under a sub-object (the
        `monte_carlo.claim` shape) or inside a list is scanned too, and the
        reported path names where it was found."""
        manifest = {
            "schema": "sky130-pll.harness.tb/1",
            "claim": "a durable claim",
            "methodology_note": "the latest record under sim/x/records/",
            "monte_carlo": {
                "claim": "also durable",
                "methodology_note": "at the current record (20260925-224917-3a2dd6e)'s grid",
            },
            "notes": ["fine", "the current record 20260819-123508-fe0e6df shows"],
        }
        with tempfile.TemporaryDirectory(prefix="tb-manifest-claims-") as tmp:
            manifest_path = Path(tmp) / "tb.json"
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            hits = current_record_pins(manifest_path)
        self.assertEqual(
            hits,
            [
                ("monte_carlo.methodology_note",
                 "current record (20260925-224917-3a2dd6e"),
                ("notes.1", "current record 20260819-123508-fe0e6df"),
            ],
        )

    def test_source_scan_reports_the_line_and_catches_a_wrapped_phrase(self):
        """Edge case for the #679 surfaces: a phrase wrapped across a line
        break -- `record` closing one line of a docstring, the id opening the
        next -- is caught, and the reported line is the one it starts on."""
        with tempfile.TemporaryDirectory(prefix="tb-manifest-claims-") as tmp:
            source_path = Path(tmp) / "analysis.py"
            source_path.write_text(
                '"""Over the superseded record `20260924-222341-a9375a5` it was no;\n'
                "over the current record\n"
                "   `20260925-224917-3a2dd6e` it is yes.\n"
                '"""\n',
                encoding="utf-8",
            )
            hits = current_record_pins_in_text(source_path)
        self.assertEqual(hits, [(2, "current record\n   `20260925-224917-3a2dd6e")])


if __name__ == "__main__":
    unittest.main()
