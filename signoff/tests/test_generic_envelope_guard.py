#!/usr/bin/env python3
"""
Unit tests for guard 1's `"kind": "generic"` branch (T1 item 8, issue #224),
the body of which is `signoff/manifest_guards.py`.

`klt signoff` never re-hashes a generic envelope's input, so guard 1 is the
only thing that ties item 8's citation to the live bytes of the report it
names. These tests drive `manifest_guards.main` in-process against a scratch
repository, so they need no `klt` install, no shell and no subprocess, and
run in `npm run test`. The scratch manifest cites item 8 alone, so a guard
failure is the only way to get a non-zero return.

The last tests check the real repository: the committed envelope, the
manifest's pin and the live `measurements/report.md` must all agree.
"""

import contextlib
import io
import json
import pathlib
import sys
import tempfile
import unittest

SIGNOFF_DIR = pathlib.Path(__file__).resolve().parents[1]
REPO_ROOT = SIGNOFF_DIR.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.test_support import load_module, sha256_tag  # noqa: E402

if str(REPO_ROOT / "measurements") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "measurements"))

import aggregate  # noqa: E402

guards = load_module("manifest_guards", SIGNOFF_DIR / "manifest_guards.py")


class GenericEnvelopeGuardTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.temp_dir.name)
        (self.root / "signoff" / "evidence").mkdir(parents=True)
        (self.root / "measurements").mkdir()

        self.report = self.root / "measurements" / "report.md"
        self.report.write_text("# PLL characterization report\n\n| Row | ... |\n")
        self.pin = sha256_tag(self.report.read_bytes())
        self.envelope = {
            "schema_version": 1,
            "kind": "generic",
            "status": "pass",
            "source": "measurements/report.md",
            "summary": "test envelope",
            "provenance": {
                "input": {
                    "content_hash": self.pin,
                    "path": {"path": "measurements/report.md", "scope": "repo"},
                }
            },
        }
        self._write()

    def tearDown(self):
        self.temp_dir.cleanup()

    def _write(self, pin=None):
        (self.root / "signoff" / "evidence" / "characterization-report.json").write_text(
            json.dumps(self.envelope)
        )
        manifest = {
            "block": "test",
            "kind": "mixed-signal",
            "evidence": {
                "8.analog": {
                    "file": "signoff/evidence/characterization-report.json",
                    "content_hash": pin or self.pin,
                }
            },
        }
        (self.root / "signoff" / "block-manifest.json").write_text(json.dumps(manifest))

    def _check(self):
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            code = guards.main(["--repo-root", str(self.root)])
        return code, stderr.getvalue()

    def test_matching_pin_passes(self):
        code, stderr = self._check()
        self.assertEqual(code, 0, stderr)
        self.assertEqual(stderr, "")

    def test_one_byte_appended_fails(self):
        with self.report.open("ab") as handle:
            handle.write(b" ")
        code, stderr = self._check()
        self.assertEqual(code, 1, stderr)
        self.assertIn("item 8.analog: measurements/report.md hashes to", stderr)
        self.assertIn(f"but the manifest pins {self.pin}", stderr)

    def test_one_byte_overwritten_fails(self):
        data = bytearray(self.report.read_bytes())
        data[0] = ord("%")
        self.report.write_bytes(bytes(data))
        code, stderr = self._check()
        self.assertEqual(code, 1, stderr)
        self.assertIn("measurements/report.md hashes to", stderr)

    def test_missing_report_fails(self):
        self.report.unlink()
        code, stderr = self._check()
        self.assertEqual(code, 1, stderr)
        self.assertIn("measurements/report.md is missing", stderr)

    def test_envelope_without_input_path_fails(self):
        # `source` alone is informational (klt never reads it) and is not
        # accepted as the artifact to re-hash.
        del self.envelope["provenance"]["input"]["path"]
        self._write()
        code, stderr = self._check()
        self.assertEqual(code, 1, stderr)
        self.assertIn("names no repo-relative provenance.input.path artifact", stderr)

    def test_plain_string_input_path_is_accepted(self):
        self.envelope["provenance"]["input"]["path"] = "measurements/report.md"
        self._write()
        code, stderr = self._check()
        self.assertEqual(code, 0, stderr)

    def test_non_repo_scope_is_not_accepted(self):
        self.envelope["provenance"]["input"]["path"] = {"path": None, "scope": "external"}
        self._write()
        code, stderr = self._check()
        self.assertEqual(code, 1, stderr)
        self.assertIn("names no repo-relative provenance.input.path artifact", stderr)

    def test_absolute_input_path_fails(self):
        self.envelope["provenance"]["input"]["path"] = str(self.report)
        self._write()
        code, stderr = self._check()
        self.assertEqual(code, 1, stderr)
        self.assertIn("not a repo-relative path", stderr)

    def test_escaping_input_path_fails(self):
        self.envelope["provenance"]["input"]["path"] = {
            "path": "../outside/report.md",
            "scope": "repo",
        }
        self._write()
        code, stderr = self._check()
        self.assertEqual(code, 1, stderr)
        self.assertIn("not a repo-relative path", stderr)

    def test_dot_path_is_refused_as_non_canonical(self):
        # `.` names the repo root, not a file. `pathlib` folds it away, so
        # the older parser accepted it and then reported ". is missing".
        self.envelope["provenance"]["input"]["path"] = "."
        self._write()
        code, stderr = self._check()
        self.assertEqual(code, 1, stderr)
        self.assertIn("names provenance.input.path '.', which is not a repo-relative path", stderr)
        self.assertNotIn("is missing", stderr)

    def test_envelope_claim_disagreeing_with_pin_fails(self):
        self.envelope["provenance"]["input"]["content_hash"] = "sha256:" + "0" * 64
        self._write()
        code, stderr = self._check()
        self.assertEqual(code, 1, stderr)
        self.assertIn("claims provenance.input.content_hash", stderr)

    def test_repinned_manifest_and_envelope_pass_again(self):
        with self.report.open("ab") as handle:
            handle.write(b" ")
        self.pin = sha256_tag(self.report.read_bytes())
        self.envelope["provenance"]["input"]["content_hash"] = self.pin
        self._write()
        code, stderr = self._check()
        self.assertEqual(code, 0, stderr)


class CommittedItem8CitationTests(unittest.TestCase):
    def test_envelope_pin_and_live_report_agree(self):
        manifest = json.loads((SIGNOFF_DIR / "block-manifest.json").read_text())
        entry = manifest["evidence"]["8.analog"]
        envelope = json.loads((REPO_ROOT / entry["file"]).read_text())
        self.assertEqual(envelope["kind"], "generic")
        named = envelope["provenance"]["input"]["path"]
        self.assertEqual(named, {"path": "measurements/report.md", "scope": "repo"})
        live = sha256_tag((REPO_ROOT / named["path"]).read_bytes())
        self.assertEqual(
            entry["content_hash"],
            live,
            "measurements/report.md changed under item 8's pin -- re-read it, "
            "update the envelope summary, then re-pin (signoff/README.md, 'Item 8')",
        )
        self.assertEqual(envelope["provenance"]["input"]["content_hash"], live)

    def test_digital_partition_cites_the_same_pinned_report(self):
        manifest = json.loads((SIGNOFF_DIR / "block-manifest.json").read_text())
        self.assertNotIn("8", manifest["evidence"])
        self.assertEqual(manifest["evidence"]["8.digital"], manifest["evidence"]["8.analog"])

    def test_report_carries_the_three_digital_figures(self):
        """8.digital names Fmax, area and power (issue #856): the cited report
        must keep evidence for each, or the citation has to come out."""
        spec_rows = aggregate.parse_spec_rows(REPO_ROOT / "spec" / "target-spec.md")
        records = aggregate.discover_evidence(REPO_ROOT)
        data = aggregate.build_report(spec_rows, records, repo_root=REPO_ROOT)
        self.assertTrue(data.fmax, "no current divider Fmax record")
        self.assertIn("power", {r.block for r in data.rows[12]})
        self.assertIn("area", {r.block for r in data.rows[18]})


if __name__ == "__main__":
    unittest.main()
