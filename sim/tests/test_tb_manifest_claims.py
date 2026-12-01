"""Issue #673: no `tb.json` manifest may pin a record id as "the current
record". The harness splices a manifest's `claim` and `methodology_note` into
every record it mints, verbatim -- so a sentence naming the then-latest record
is stale from the very next re-run on. One committed record went out saying
"the current record (...) shows 17/27 points PASS" about its own predecessor
while its own Result table read 43/45, and attributed its failures to one
resistor when its own logs split them across two. The standing result lives in
`sim/README.md`, `measurements/report.md` and each record's own `Result` table
and `Supersedes` chain; a manifest states what the campaign measures.

Pins, over the committed manifests (no PDK, no simulation):

- no string in any `sim/*/testbench/tb.json` -- top-level or nested -- reads
  `current record` followed by a record id;
- the regex catches both attested spellings ("The current record (ID)" and
  "the current record ID"), case-insensitively, at any nesting depth, and
  leaves a record id cited without that phrase alone;
- the sweep really reaches the manifests: both manifests the issue named are
  in the scanned set, so an empty glob cannot pass it vacuously.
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

    def test_sweep_reaches_the_manifests_the_issue_named(self):
        """Guard against a vacuous pass: the glob must resolve the two
        manifests the issue named, so an empty or mis-rooted sweep fails
        loudly rather than reporting no offenders."""
        scanned = {p.relative_to(REPO_ROOT).as_posix() for p in self.manifests()}
        for named in NAMED_MANIFESTS:
            self.assertIn(named, scanned)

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


if __name__ == "__main__":
    unittest.main()
