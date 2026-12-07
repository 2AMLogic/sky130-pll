#!/usr/bin/env python3
"""
Unit tests for signoff/manifest_guards.py -- the three pre-render guards
run-signoff.sh invokes -- plus one end-to-end run of that shell wiring.

Guard 1's generic-envelope branch is test_generic_envelope_guard.py (the
singular `provenance.input.path` binding) and
test_path_set_envelope_guard.py (the `provenance.input.paths` set), and
guard 3's citation policy is test_yield_citation_guard.py. This file covers
the rest of guard 1 (the `file` / `samples` / unpinned-entry / unreadable
paths), guard 2 in full, the shared path helpers, the short-circuit between
guards, the manifest-error exits, and -- once, with a stub `klt` on PATH --
the real `run-signoff.sh` calling the module before `klt signoff`.

Everything else runs in-process against a scratch repository: no shell, no
subprocess, no `klt` install.
"""

import contextlib
import io
import json
import os
import pathlib
import re
import stat
import subprocess
import sys
import tempfile
import unittest

SIGNOFF_DIR = pathlib.Path(__file__).resolve().parents[1]
REPO_ROOT = SIGNOFF_DIR.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.test_support import load_module, sha256_tag  # noqa: E402

guards = load_module("manifest_guards", SIGNOFF_DIR / "manifest_guards.py")

RECORD = "20260101-000000-aaaa"
OTHER_RECORD = "20260102-000000-bbbb"
ZERO_PIN = "sha256:" + "0" * 64
BLOCK_MANIFEST = "signoff/block-manifest.json"


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data))


def run(root, manifest=BLOCK_MANIFEST):
    """`manifest_guards.main` against ``root``; return ``(exit code, stderr)``."""
    stderr = io.StringIO()
    with contextlib.redirect_stderr(stderr):
        code = guards.main(["--repo-root", str(root), manifest])
    return code, stderr.getvalue()


def scratch(test_case):
    """A scratch repository root, cleaned up with ``test_case``."""
    temp_dir = tempfile.TemporaryDirectory()
    test_case.addCleanup(temp_dir.cleanup)
    return pathlib.Path(temp_dir.name)


def write_layout_record(root, block="pll", record=RECORD, artifact="pll_top.gds", content=b"GDS\n"):
    """A layout record directory holding a `klt drc` envelope and the artifact
    it names by the absolute path of the machine that produced it, with
    `LATEST` pointing at the record. Returns ``(envelope path, pin)``."""
    reports = root / "layout" / block / "reports"
    record_dir = reports / record
    record_dir.mkdir(parents=True)
    (record_dir / artifact).write_bytes(content)
    pin = sha256_tag(content)
    write_json(
        record_dir / "drc.json",
        {
            "schema_version": 1,
            "kind": "drc",
            "status": "pass",
            "file": f"/Users/someone/work/layout/{block}/top/{artifact}",
            "provenance": {"input": {"content_hash": pin}},
        },
    )
    (reports / "LATEST").write_text(record + "\n")
    return f"layout/{block}/reports/{record}/drc.json", pin


def write_generic_envelope(root, report="measurements/report.md", content=b"REPORT\n"):
    """A `"kind": "generic"` envelope naming ``report`` by its repo-relative
    path, in `signoff/evidence/`. Returns ``(envelope path, pin)``."""
    report_path = root / report
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_bytes(content)
    pin = sha256_tag(content)
    write_json(
        root / "signoff" / "evidence" / "generic.json",
        {
            "schema_version": 1,
            "kind": "generic",
            "status": "pass",
            "summary": "test envelope",
            "provenance": {
                "input": {"content_hash": pin, "path": {"path": report, "scope": "repo"}}
            },
        },
    )
    return "signoff/evidence/generic.json", pin


class TestIterCitedEvidence(unittest.TestCase):
    def test_dict_and_string_entries_in_manifest_order(self):
        manifest = {
            "evidence": {
                "3": {"file": "a.json", "content_hash": "sha256:a"},
                "10": "b.json",
                "8.analog": {"file": "c.json"},
            }
        }
        self.assertEqual(
            list(guards.iter_cited_evidence(manifest)),
            [("3", "a.json", "sha256:a"), ("10", "b.json", None), ("8.analog", "c.json", None)],
        )

    def test_entries_that_name_no_file_are_skipped(self):
        manifest = {
            "evidence": {"4": {"file": 5}, "5": {"content_hash": "sha256:x"}, "6": None, "7": 9}
        }
        self.assertEqual(list(guards.iter_cited_evidence(manifest)), [])

    def test_absent_or_null_evidence_cites_nothing(self):
        self.assertEqual(list(guards.iter_cited_evidence({})), [])
        self.assertEqual(list(guards.iter_cited_evidence({"evidence": None})), [])


class TestIsRepoRelative(unittest.TestCase):
    def test_canonical_relative_paths_are_accepted(self):
        for path in ("measurements/report.md", "a", "sim/pll-lock-mc/analysis/x.json", ".hidden"):
            with self.subTest(path=path):
                self.assertTrue(guards.is_repo_relative(path))

    def test_non_canonical_spellings_are_refused(self):
        # `pathlib.PurePosixPath` folds every one of these into a *different*
        # path (or into nothing), which is why the check is textual.
        for path in (
            ".",
            "..",
            "./a",
            "a/.",
            "a/./b",
            "../a",
            "a/..",
            "a/../b",
            "/abs/a",
            "a//b",
            "a/",
            "",
            "a\\b",
            "a\0b",
        ):
            with self.subTest(path=path):
                self.assertFalse(guards.is_repo_relative(path))

    def test_non_strings_are_refused(self):
        for path in (None, 42, b"a", ["a"]):
            with self.subTest(path=path):
                self.assertFalse(guards.is_repo_relative(path))


class TestGenericInputPath(unittest.TestCase):
    """Both parsers `readme-manifest-consistency.py` shares with the guards."""

    @staticmethod
    def repo_envelope(path, scope="repo"):
        return {"provenance": {"input": {"path": {"path": path, "scope": scope}}}}

    def test_scope_object_and_plain_string_are_both_accepted(self):
        self.assertEqual(
            guards.generic_input_path(self.repo_envelope("measurements/report.md")),
            "measurements/report.md",
        )
        plain = {"provenance": {"input": {"path": "measurements/report.md"}}}
        self.assertEqual(guards.generic_input_path(plain), "measurements/report.md")

    def test_no_path_in_any_shape_names_nothing(self):
        for envelope in (
            {},
            {"provenance": "x"},
            {"provenance": {"input": "x"}},
            {"provenance": {"input": {}}},
            {"provenance": {"input": {"path": ""}}},
            {"provenance": {"input": {"path": None}}},
            {"provenance": {"input": {"path": 42}}},
            self.repo_envelope(None),
            self.repo_envelope("measurements/report.md", scope="external"),
            {"provenance": {"input": {"path": {"path": "measurements/report.md"}}}},
        ):
            with self.subTest(envelope=envelope):
                self.assertIsNone(guards.provenance_input_path(envelope))
                self.assertIsNone(guards.generic_input_path(envelope))

    def test_named_but_non_canonical_path_is_reported_by_name_then_refused(self):
        # The raw name is what the guard's diagnostic quotes; the validated
        # path is None so the consistency check cannot read a directory.
        for path in (
            ".",
            "./measurements/report.md",
            "../x",
            "measurements//report.md",
            "/x",
            "a\\b",
        ):
            with self.subTest(path=path):
                self.assertEqual(guards.provenance_input_path(self.repo_envelope(path)), path)
                self.assertIsNone(guards.generic_input_path(self.repo_envelope(path)))


class TestCheckArtifactHashes(unittest.TestCase):
    """Guard 1 outside the generic branch: `file`, `samples`, and the entries
    that pin or parse nothing."""

    def setUp(self):
        self.root = scratch(self)

    def check(self, cited):
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            diagnostics, envelopes = guards.check_artifact_hashes(self.root, cited)
        return diagnostics, envelopes, stderr.getvalue()

    def test_file_artifact_resolved_by_basename_beside_the_envelope(self):
        envelope, pin = write_layout_record(self.root)
        diagnostics, envelopes, stderr = self.check([("3", envelope, pin)])
        self.assertEqual(diagnostics, [])
        self.assertEqual(stderr, "")
        self.assertEqual(envelopes["3"][0], envelope)
        self.assertEqual(envelopes["3"][1]["kind"], "drc")

    def test_changed_file_artifact_fails_with_both_hashes(self):
        envelope, pin = write_layout_record(self.root)
        (self.root / "layout/pll/reports" / RECORD / "pll_top.gds").write_bytes(b"GDS \n")
        diagnostics, _, _ = self.check([("3", envelope, pin)])
        self.assertEqual(len(diagnostics), 1)
        self.assertIn(f"item 3: layout/pll/reports/{RECORD}/pll_top.gds hashes to ", diagnostics[0])
        self.assertIn(f"but the manifest pins {pin}", diagnostics[0])

    def test_deleted_file_artifact_fails_as_missing(self):
        envelope, pin = write_layout_record(self.root)
        (self.root / "layout/pll/reports" / RECORD / "pll_top.gds").unlink()
        diagnostics, _, _ = self.check([("3", envelope, pin)])
        self.assertEqual(
            diagnostics,
            [
                f"item 3: layout/pll/reports/{RECORD}/pll_top.gds is missing -- {envelope}'s "
                "pinned content_hash cannot be re-verified because the cited artifact is "
                "gone, not merely changed"
            ],
        )

    def test_windows_style_file_path_still_resolves_by_basename(self):
        envelope, pin = write_layout_record(self.root)
        path = self.root / envelope
        data = json.loads(path.read_text())
        data["file"] = "C:\\work\\layout\\pll_top.gds"
        path.write_text(json.dumps(data))
        diagnostics, _, _ = self.check([("3", envelope, pin)])
        self.assertEqual(diagnostics, [])

    def test_yield_report_artifact_is_its_samples_document(self):
        write_json(
            self.root / "sim" / "yield" / "report.json",
            {
                "kind": "yield",
                "status": "reported",
                "samples": "mc-samples.json",
                "measurements": [],
            },
        )
        (self.root / "sim" / "yield" / "mc-samples.json").write_bytes(b"SAMPLES\n")
        pin = sha256_tag(b"SAMPLES\n")
        envelope = "sim/yield/report.json"
        diagnostics, _, _ = self.check([("6", envelope, pin)])
        self.assertEqual(diagnostics, [])
        (self.root / "sim" / "yield" / "mc-samples.json").unlink()
        diagnostics, _, _ = self.check([("6", envelope, pin)])
        self.assertEqual(
            diagnostics,
            [
                "item 6: sim/yield/mc-samples.json is missing -- sim/yield/report.json's "
                "pinned content_hash cannot be re-verified because the cited artifact is "
                "gone, not merely changed"
            ],
        )

    def test_empty_file_falls_through_to_samples(self):
        write_json(
            self.root / "e" / "report.json",
            {"kind": "yield", "file": "", "samples": "samples.json", "measurements": []},
        )
        (self.root / "e" / "samples.json").write_bytes(b"S\n")
        diagnostics, _, _ = self.check([("6", "e/report.json", sha256_tag(b"S\n"))])
        self.assertEqual(diagnostics, [])

    def test_no_artifact_key_warns_and_passes(self):
        write_json(self.root / "e" / "attest.json", {"kind": "attest", "status": "pass"})
        diagnostics, _, stderr = self.check([("1.analog", "e/attest.json", ZERO_PIN)])
        self.assertEqual(diagnostics, [])
        self.assertEqual(
            stderr,
            "warning: item 1.analog: e/attest.json names no input artifact -- "
            "its pinned content_hash could not be re-hashed\n",
        )

    def test_string_entry_pins_nothing_and_fails(self):
        diagnostics, _, _ = self.check([("10", "e/attest.json", None)])
        self.assertEqual(
            diagnostics,
            ["item 10: e/attest.json pins no content_hash -- freshness is unverifiable"],
        )

    def test_unreadable_and_missing_envelopes_fail_by_name(self):
        (self.root / "e").mkdir()
        (self.root / "e" / "broken.json").write_text("not json")
        diagnostics, envelopes, _ = self.check(
            [("5", "e/broken.json", ZERO_PIN), ("7", "e/gone.json", ZERO_PIN)]
        )
        self.assertEqual(len(diagnostics), 2)
        self.assertIn(
            "item 5: e/broken.json is unreadable (Expecting value: line 1 column 1 (char 0))",
            diagnostics[0],
        )
        self.assertTrue(
            diagnostics[1].startswith("item 7: e/gone.json is unreadable ([Errno 2] No such file")
        )
        self.assertEqual(envelopes, {})

    def test_diagnostics_keep_citation_order(self):
        envelope, pin = write_layout_record(self.root)
        (self.root / "layout/pll/reports" / RECORD / "pll_top.gds").unlink()
        (self.root / "e").mkdir()
        (self.root / "e" / "broken.json").write_text("not json")
        diagnostics, _, _ = self.check(
            [("10", "e/x.json", None), ("3", envelope, pin), ("5", "e/broken.json", ZERO_PIN)]
        )
        self.assertEqual([d.split(":")[0] for d in diagnostics], ["item 10", "item 3", "item 5"])


class TestCheckSupersededLayoutRecords(unittest.TestCase):
    """Guard 2: a cited layout record must be the one `LATEST` names."""

    def setUp(self):
        self.root = scratch(self)
        self.cited_path, self.pin = write_layout_record(self.root)
        self.latest = self.root / "layout" / "pll" / "reports" / "LATEST"

    def check(self, *cited):
        return guards.check_superseded_layout_records(self.root, list(cited))

    def test_record_named_by_latest_passes(self):
        self.assertEqual(self.check(("3", self.cited_path, self.pin)), [])

    def test_latest_is_read_stripped(self):
        self.latest.write_text(f"  {RECORD}\n\n")
        self.assertEqual(self.check(("3", self.cited_path, self.pin)), [])

    def test_repointed_latest_fails_naming_both_records(self):
        self.latest.write_text(OTHER_RECORD + "\n")
        self.assertEqual(
            self.check(("3", self.cited_path, self.pin)),
            [f"item 3: cites record {RECORD}, but layout/pll/reports/LATEST names {OTHER_RECORD}"],
        )

    def test_missing_latest_fails(self):
        self.latest.unlink()
        self.assertEqual(
            self.check(("3", self.cited_path, self.pin)),
            [f"item 3: {self.cited_path} -- layout/pll/reports/LATEST does not exist"],
        )

    def test_latest_is_per_block_directory(self):
        other, pin = write_layout_record(self.root, block="divider", record=OTHER_RECORD)
        self.assertEqual(self.check(("3", self.cited_path, pin), ("3.digital", other, pin)), [])
        self.latest.write_text(OTHER_RECORD + "\n")
        self.assertEqual(
            self.check(("3", self.cited_path, pin), ("3.digital", other, pin)),
            [f"item 3: cites record {RECORD}, but layout/pll/reports/LATEST names {OTHER_RECORD}"],
        )

    def test_paths_outside_the_record_layout_are_skipped(self):
        # The shape is matched literally: a sibling record tree (`erc-reports/`)
        # gets no check until the pattern is widened to cover it.
        for path in (
            "signoff/evidence/x.json",
            f"layout/pll/erc-reports/{RECORD}/erc.json",
            f"layout/pll/reports/{RECORD}.json",
            f"layout/pll/reports/{RECORD}/route-spot-check/drc.json",
        ):
            with self.subTest(path=path):
                self.assertEqual(self.check(("11", path, ZERO_PIN)), [])


class TestYieldMeasurements(unittest.TestCase):
    def test_shape_identifies_a_yield_report(self):
        for measurements in (
            [{"name": "a", "sample_size": {"verdict": "sufficient"}}],
            [{"negative_control": None}],
            [{"yield": 0.9}],
            [{"name": "a"}, {"sample_size": {}}],
        ):
            with self.subTest(measurements=measurements):
                self.assertEqual(
                    guards.yield_measurements({"measurements": measurements}), measurements
                )

    def test_anything_else_is_not_a_yield_report(self):
        for envelope in (
            {},
            {"measurements": None},
            {"measurements": {}},
            {"measurements": []},
            {"measurements": ["x"]},
            {"measurements": [{"name": "a"}]},
            {"measurements": [{"name": "a"}, 5]},
        ):
            with self.subTest(envelope=envelope):
                self.assertIsNone(guards.yield_measurements(envelope))

    def test_non_yield_envelopes_raise_no_guard_3_diagnostic(self):
        envelopes = {"3": ("drc.json", {"kind": "drc"}), "5": ("attest.json", {"measurements": []})}
        self.assertEqual(guards.check_yield_citations(envelopes), [])


class TestMain(unittest.TestCase):
    """The three guards through `main`: short-circuit, headers, manifest errors."""

    def setUp(self):
        self.root = scratch(self)
        self.drc, self.drc_pin = write_layout_record(self.root)
        self.generic, self.generic_pin = write_generic_envelope(self.root)
        write_json(
            self.root / BLOCK_MANIFEST,
            {
                "block": "test",
                "kind": "mixed-signal",
                "evidence": {
                    "3": {"file": self.drc, "content_hash": self.drc_pin},
                    "8.analog": {"file": self.generic, "content_hash": self.generic_pin},
                },
            },
        )
        self.latest = self.root / "layout" / "pll" / "reports" / "LATEST"
        self.report = self.root / "measurements" / "report.md"

    def test_clean_manifest_passes_silently(self):
        self.assertEqual(run(self.root), (0, ""))

    def test_default_manifest_is_the_block_manifest(self):
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            code = guards.main(["--repo-root", str(self.root)])
        self.assertEqual((code, stderr.getvalue()), (0, ""))

    def test_absolute_manifest_path_is_accepted(self):
        self.assertEqual(run(self.root, str(self.root / BLOCK_MANIFEST)), (0, ""))

    def test_guard_1_failure_reports_and_stops_before_guard_2(self):
        self.latest.write_text(OTHER_RECORD + "\n")
        tampered = b"REPORT \n"
        self.report.write_bytes(tampered)
        code, stderr = run(self.root)
        self.assertEqual(code, 1)
        self.assertEqual(
            stderr.splitlines(),
            [
                "error: a cited artifact does not match its pinned content_hash:",
                f"  item 8.analog: measurements/report.md hashes to {sha256_tag(tampered)}, "
                f"but the manifest pins {self.generic_pin}",
                "       The evidence moved under the claim. Re-run the flow that produces it, "
                "cite the new record, and re-render with `bash signoff/run-signoff.sh`. For a "
                "generic envelope (item 8), re-read the artifact first: re-pin it in both the "
                "envelope and the manifest only after its summary still describes the new bytes "
                "(signoff/README.md). For a tool-attested envelope (items 1, 9 and 10), "
                "re-attest it from its inventory rather than editing it, then re-pin with "
                "`klt signoff --manifest signoff/block-manifest.json --repin`.",
            ],
        )

    def test_guard_2_failure_reports_and_stops_before_guard_3(self):
        self.latest.write_text(OTHER_RECORD + "\n")
        code, stderr = run(self.root)
        self.assertEqual(code, 1)
        self.assertEqual(
            stderr.splitlines(),
            [
                "error: the manifest cites a superseded evidence record:",
                f"  item 3: cites record {RECORD}, but layout/pll/reports/LATEST names "
                f"{OTHER_RECORD}",
                "       T1 item 3 asks for the LATEST report. Re-point signoff/block-manifest.json "
                "at the current record (and re-pin its content_hash), then re-render with "
                "`bash signoff/run-signoff.sh`.",
            ],
        )

    def test_remediation_names_the_manifest_as_given(self):
        moved = self.root / "elsewhere" / "manifest.json"
        moved.parent.mkdir()
        moved.write_text((self.root / BLOCK_MANIFEST).read_text())
        self.latest.write_text(OTHER_RECORD + "\n")
        code, stderr = run(self.root, "elsewhere/manifest.json")
        self.assertEqual(code, 1)
        self.assertIn("Re-point elsewhere/manifest.json at the current record", stderr)

    def test_missing_manifest_fails_cleanly(self):
        (self.root / BLOCK_MANIFEST).unlink()
        code, stderr = run(self.root)
        self.assertEqual(code, 1)
        self.assertTrue(
            stderr.startswith("error: cannot read manifest signoff/block-manifest.json: "), stderr
        )
        self.assertNotIn("Traceback", stderr)

    def test_unparseable_manifest_fails_cleanly(self):
        (self.root / BLOCK_MANIFEST).write_text("{")
        code, stderr = run(self.root)
        self.assertEqual(code, 1)
        self.assertIn(
            "error: cannot read manifest signoff/block-manifest.json: Expecting property name",
            stderr,
        )
        self.assertNotIn("Traceback", stderr)

    def test_manifest_without_evidence_cites_nothing(self):
        write_json(
            self.root / BLOCK_MANIFEST, {"block": "test", "kind": "mixed-signal", "evidence": None}
        )
        self.assertEqual(run(self.root), (0, ""))


def pinned_klt_version():
    """The `KLT_PIN` run-signoff.sh grades against, read from the script
    rather than restated here, so a grader pin bump touches one place."""
    script = (SIGNOFF_DIR / "run-signoff.sh").read_text()
    match = re.search(r'^KLT_PIN="([^"]+)"$', script, re.MULTILINE)
    assert match, "KLT_PIN not found in signoff/run-signoff.sh"
    return match.group(1)


class ShellWiringTests(unittest.TestCase):
    def test_check_runs_the_module_before_klt_signoff_from_any_cwd(self):
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        root = pathlib.Path(temp_dir.name)
        (root / "signoff").mkdir()
        (root / "bin").mkdir()
        for name in ("run-signoff.sh", "manifest_guards.py"):
            (root / "signoff" / name).write_bytes((SIGNOFF_DIR / name).read_bytes())
        (root / "signoff" / "tier-report.json").write_text('{"stub": true}\n')
        _, pin = write_generic_envelope(root)
        write_json(
            root / BLOCK_MANIFEST,
            {
                "block": "test",
                "kind": "mixed-signal",
                "evidence": {
                    "8.analog": {"file": "signoff/evidence/generic.json", "content_hash": pin}
                },
            },
        )
        # The stub records every invocation, so the test can tell "the guard
        # stopped the script" from "the guard passed and klt rendered".
        log = root / "klt.log"
        stub = root / "bin" / "klt"
        stub.write_text(
            "#!/usr/bin/env bash\n"
            'echo "$*" >> "$STUB_LOG"\n'
            'case "${1-}" in\n'
            f'  --version) echo "klt {pinned_klt_version()}" ;;\n'
            '  signoff) cat signoff/tier-report.json; exit 3 ;;\n'
            '  *) echo "stub klt: unexpected arguments: $*" >&2; exit 64 ;;\n'
            "esac\n"
        )
        stub.chmod(stub.stat().st_mode | stat.S_IXUSR)
        env = dict(os.environ, STUB_LOG=str(log))
        env["PATH"] = f"{root / 'bin'}{os.pathsep}{env.get('PATH', '')}"

        def check():
            return subprocess.run(
                ["bash", str(root / "signoff" / "run-signoff.sh"), "--check"],
                capture_output=True,
                text=True,
                env=env,
                cwd=tempfile.gettempdir(),
            )

        result = check()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("is current", result.stderr)
        self.assertEqual(
            log.read_text().splitlines(),
            ["--version", "signoff --manifest signoff/block-manifest.json --format json"],
        )

        log.write_text("")
        (root / "measurements" / "report.md").write_bytes(b"REPORT \n")
        result = check()
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn(
            "error: a cited artifact does not match its pinned content_hash:", result.stderr
        )
        self.assertIn("item 8.analog: measurements/report.md hashes to", result.stderr)
        self.assertNotIn("is current", result.stderr)
        self.assertEqual(log.read_text().splitlines(), ["--version"])


class TestCommittedRepo(unittest.TestCase):
    def test_committed_manifest_passes_every_guard(self):
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            code = guards.main(["--repo-root", str(REPO_ROOT)])
        self.assertEqual(code, 0, stderr.getvalue())


if __name__ == "__main__":
    unittest.main()
