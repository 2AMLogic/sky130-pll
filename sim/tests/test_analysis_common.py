#!/usr/bin/env python3
"""Unit tests for the `**Supersedes**` readers in sim/analysis_common.py.

No PDK, ngspice or xschem required. `superseded_ids` is the one collector of
the ids a directory of records sets aside, shared by every analysis script
that derives "the current record" (issue #727); its syntax is
`records_guard.supersedes_ids`'s (issues #686, #696). These tests check:

1. The helper's own contract, driven from synthetic records in a temp
   directory: every form the guard accepts is read, a token that is not a
   record id is refused as an `AnalysisError` naming the record, and the
   guard's error is kept as the cause.
2. The import-coupling the helper exists to bound: `analysis_common` is
   shared by scripts that never inspect `Supersedes`, so it must not load the
   harness at import time -- only on the first `superseded_ids` call.

    python3 -m unittest discover -s sim/tests -p 'test_analysis_common.py' -v
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
SIM_DIR = REPO_ROOT / "sim"
for _p in (REPO_ROOT, SIM_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import analysis_common  # noqa: E402
from harness.records_guard import RecordsGuardError  # noqa: E402

A, B, C = ("20260101-000000-abcdef0", "20260101-000001-abcdef0",
           "20260101-000002-abcdef0")


def _record(tmp: str, record_id: str, supersedes: str | None) -> Path:
    """A record file carrying only the field `superseded_ids` reads."""
    path = Path(tmp) / f"{record_id}.md"
    lines = [f"# Record {record_id}", ""]
    if supersedes is not None:
        lines.append(f"- **Supersedes**: {supersedes}")
    path.write_text("\n".join(lines) + "\n")
    return path


class SupersededIds(unittest.TestCase):
    def test_every_id_named_on_any_supersedes_line_is_collected(self):
        # The union over the directory: a record with no field and one with
        # first-record wording name nothing, a bare id and a backticked list
        # name exactly what they write, and an id named twice is one entry.
        with tempfile.TemporaryDirectory() as tmp:
            records = [
                _record(tmp, A, None),
                _record(tmp, B, "(none -- first record for this claim)"),
                _record(tmp, C, f"`{A}`, `{B}`, `{A}`"),
            ]
            self.assertEqual({A, B}, analysis_common.superseded_ids(records))

    def test_no_records_supersede_nothing(self):
        self.assertEqual(set(), analysis_common.superseded_ids([]))

    def test_a_malformed_supersedes_token_is_refused_naming_the_record(self):
        # A token that is not a record id is refused, never dropped: dropped,
        # it would leave a re-measured record current. The refusal names the
        # record and its field, and keeps the guard's error as the cause.
        with tempfile.TemporaryDirectory() as tmp:
            path = _record(tmp, C, f"{A}, bad-token")
            with self.assertRaises(analysis_common.AnalysisError) as ctx:
                analysis_common.superseded_ids([_record(tmp, A, None), path])
            self.assertEqual(
                f"{path}: **Supersedes**: 'bad-token' is not a record id",
                str(ctx.exception),
            )
            self.assertIsInstance(ctx.exception.__cause__, RecordsGuardError)


class HarnessImportIsDeferredToTheCall(unittest.TestCase):
    def test_importing_analysis_common_loads_no_harness_module(self):
        # `analysis_common` is shared by scripts that never inspect
        # `Supersedes`; the harness -- whose `records_guard` defines the
        # field's syntax -- is loaded by the first `superseded_ids` call, not
        # by the import. Checked in a fresh interpreter because this process
        # has long since loaded the harness.
        probe = r"""
import json, sys, tempfile
from pathlib import Path
import analysis_common
before = sorted(m for m in sys.modules if m.startswith("harness"))
with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp) / "20260101-000002-abcdef0.md"
    path.write_text(f"- **Supersedes**: `20260101-000000-abcdef0`"
                    f", `20260101-000001-abcdef0`\n")
    named = analysis_common.superseded_ids([path])
after = sorted(m for m in sys.modules if m.startswith("harness"))
print(json.dumps({"before": before, "after": after, "named": sorted(named)}))
"""
        proc = subprocess.run(
            [sys.executable, "-c", probe],
            cwd=SIM_DIR,
            capture_output=True,
            text=True,
            timeout=120,
        )
        self.assertEqual(0, proc.returncode, proc.stderr)
        seen = json.loads(proc.stdout)
        self.assertEqual([], seen["before"])
        self.assertEqual(["harness", "harness.records_guard"], seen["after"])
        self.assertEqual([A, B], seen["named"])


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
