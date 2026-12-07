#!/usr/bin/env python3
"""
Unit tests for guard 1's `"kind": "generic"` *set* binding (T1 item 1, issue
#645), the body of which is `signoff/manifest_guards.py`.

Since klt 0.9.0, `klt signoff --attest 1` binds every inventoried file in
`provenance.input.paths` and records the combined digest of the set as
`provenance.input.content_hash`, which the manifest pins. Guard 1 re-hashes
each member from its live bytes and re-derives that digest, so a source or
netlist edit is caught here as well as by the grader. These tests drive
`manifest_guards.main` in-process against a scratch repository: no `klt`
install, no shell and no subprocess. The singular-path binding has its own
file (test_generic_envelope_guard.py) and must keep passing unchanged.

The last tests check the real repository: both committed item 1 envelopes
are well-formed sets whose members re-hash and combine to the manifest's pin
-- a digest the pinned `klt` computed, re-derived here in stdlib.
"""

import contextlib
import hashlib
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

guards = load_module("manifest_guards", SIGNOFF_DIR / "manifest_guards.py")

ENVELOPE = "signoff/evidence/attest-item1-analog.json"
INVENTORY = "signoff/inventory/item1-analog.json"


def pinned(members):
    """The manifest entry shape: a file pinned to a content hash."""
    return {"file": ENVELOPE, "content_hash": guards.input_set_digest(members)}


class InputSetDigestTests(unittest.TestCase):
    """The digest recipe, from an explicit body rather than from the helper."""

    MEMBERS = [
        ("netlist/ota.spice", "sha256:" + "b" * 64),
        ("schematic/ota.sch", "sha256:" + "a" * 64),
    ]

    def test_is_sha256_over_hash_sorted_path_lines(self):
        # Sorted by path: netlist/... precedes schematic/..., though the
        # members are listed the other way round.
        body = f"{'b' * 64}  netlist/ota.spice\n{'a' * 64}  schematic/ota.sch\n"
        expected = "sha256:" + hashlib.sha256(body.encode("utf-8")).hexdigest()
        self.assertEqual(guards.input_set_digest(self.MEMBERS), expected)

    def test_member_order_does_not_matter(self):
        self.assertEqual(
            guards.input_set_digest(self.MEMBERS),
            guards.input_set_digest(list(reversed(self.MEMBERS))),
        )

    def test_uses_the_path_as_written(self):
        renamed = [(f"other/{path}", recorded) for path, recorded in self.MEMBERS]
        self.assertNotEqual(guards.input_set_digest(renamed), guards.input_set_digest(self.MEMBERS))


class PathSetEnvelopeGuardTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.temp_dir.name)
        (self.root / "signoff" / "evidence").mkdir(parents=True)
        self.content = {
            "design/vco/vco_ring5.sch": b"* schematic\n",
            "design/vco/netlist/vco_ring5.spice": b"** netlist\n",
            INVENTORY: b'{"schema_version": 1}\n',
        }
        for path, data in self.content.items():
            self._write(path, data)
        self._write_envelope()
        self._write_manifest(pinned(self._members()))

    def tearDown(self):
        self.temp_dir.cleanup()

    def _write(self, path, data):
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)

    def _members(self):
        return [(path, sha256_tag(data)) for path, data in sorted(self.content.items())]

    def _write_envelope(self, paths=None, content_hash=None):
        members = [
            {"path": {"path": path, "scope": "repo"}, "content_hash": recorded}
            for path, recorded in self._members()
        ]
        if paths is not None:
            members = paths
        self.envelope = {
            "schema_version": 1,
            "kind": "generic",
            "status": "pass",
            "t1_item": 1,
            "source": INVENTORY,
            "summary": "test envelope",
            "provenance": {
                "klt_version": "0.10.0",
                "input": {
                    "paths": members,
                    "content_hash": content_hash or guards.input_set_digest(self._members()),
                },
            },
        }
        self._write(ENVELOPE, json.dumps(self.envelope).encode())

    def _patch_input(self, **fields):
        """Rewrite fields of the committed scratch envelope's input block."""
        self.envelope["provenance"]["input"].update(fields)
        self._write(ENVELOPE, json.dumps(self.envelope).encode())

    def _member_path(self, index, named):
        """Rewrite member ``index``'s path to ``named``, leaving its recorded
        hash and the combined digest as they were."""
        paths = self.envelope["provenance"]["input"]["paths"]
        paths[index]["path"] = {"path": named, "scope": "repo"}
        self._patch_input(paths=paths)

    def _write_manifest(self, entry, extra=None):
        evidence = {"1.analog": entry}
        evidence.update(extra or {})
        self._write(
            "signoff/block-manifest.json",
            json.dumps({"block": "test", "kind": "mixed-signal", "evidence": evidence}).encode(),
        )

    def _check(self):
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            code = guards.main(["--repo-root", str(self.root)])
        return code, stderr.getvalue()

    def assertRefused(self, *needles):
        code, stderr = self._check()
        self.assertEqual(code, 1, stderr)
        self.assertIn("error: a cited artifact does not match its pinned content_hash:", stderr)
        for needle in needles:
            self.assertIn(needle, stderr)
        return stderr

    # A well-formed set passes, in any member order and either path spelling.
    def test_valid_path_set_passes(self):
        code, stderr = self._check()
        self.assertEqual((code, stderr), (0, ""))

    def test_member_order_does_not_matter(self):
        paths = self.envelope["provenance"]["input"]["paths"]
        self._write_envelope(paths=list(reversed(paths)))
        code, stderr = self._check()
        self.assertEqual((code, stderr), (0, ""))

    def test_bare_string_member_paths_are_accepted(self):
        self._write_envelope(
            paths=[{"path": path, "content_hash": recorded} for path, recorded in self._members()]
        )
        code, stderr = self._check()
        self.assertEqual((code, stderr), (0, ""))

    def test_symlink_member_resolving_inside_the_checkout_passes(self):
        (self.root / "design" / "alias.sch").symlink_to(self.root / "design/vco/vco_ring5.sch")
        self.content["design/alias.sch"] = self.content["design/vco/vco_ring5.sch"]
        self._write_envelope()
        self._write_manifest(pinned(self._members()))
        code, stderr = self._check()
        self.assertEqual((code, stderr), (0, ""))

    # A changed member fails, named, with both hashes.
    def test_changed_member_fails_naming_it_and_both_hashes(self):
        before = sha256_tag(self.content["design/vco/vco_ring5.sch"])
        self._write("design/vco/vco_ring5.sch", b"* schematic \n")
        after = sha256_tag(b"* schematic \n")
        self.assertRefused(
            f"item 1.analog: design/vco/vco_ring5.sch hashes to {after}, "
            f"but {ENVELOPE}'s provenance.input.paths records {before}",
        )

    def test_every_changed_member_is_reported_in_member_order(self):
        self._write("design/vco/netlist/vco_ring5.spice", b"** netlist \n")
        self._write("design/vco/vco_ring5.sch", b"* schematic \n")
        stderr = self.assertRefused()
        reported = [line for line in stderr.splitlines() if " hashes to " in line]
        self.assertEqual(len(reported), 2)
        self.assertIn("design/vco/netlist/vco_ring5.spice hashes to", reported[0])
        self.assertIn("design/vco/vco_ring5.sch hashes to", reported[1])

    def test_missing_member_fails_as_missing(self):
        (self.root / "design/vco/vco_ring5.sch").unlink()
        self.assertRefused(
            f"item 1.analog: design/vco/vco_ring5.sch is missing -- {ENVELOPE}'s "
            "provenance.input.paths records it as a member, and its content_hash cannot be "
            "re-verified because the cited artifact is gone, not merely changed",
        )

    # An invalid or escaping member path fails, by name, before anything is
    # re-hashed.
    def test_absolute_member_path_fails_by_name(self):
        self._member_path(0, "/etc/passwd")
        stderr = self.assertRefused(
            "names provenance.input.paths members that are not repo-relative paths "
            "inside this repository: '/etc/passwd'",
        )
        self.assertNotIn("hashes to", stderr)
        self.assertNotIn("is missing", stderr)

    def test_escaping_member_path_fails_by_name(self):
        self._member_path(0, "../../outside/vco_ring5.sch")
        self.assertRefused(
            "not repo-relative paths inside this repository: '../../outside/vco_ring5.sch'",
        )

    def test_dot_member_is_refused_as_non_canonical(self):
        # `.` names the repo root; `pathlib` folds it away, so it must be
        # refused textually rather than reported as a missing file.
        self._member_path(0, ".")
        stderr = self.assertRefused("inside this repository: '.'")
        self.assertNotIn("is missing", stderr)

    def test_every_invalid_member_is_reported_together(self):
        self._member_path(0, "/abs/a")
        self._member_path(1, "b//c")
        self.assertRefused("inside this repository: '/abs/a', 'b//c'")

    def test_symlink_member_pointing_outside_the_checkout_fails(self):
        # The path is canonical repo-relative; only following the symlink
        # shows that the bytes live outside the checkout.
        with tempfile.TemporaryDirectory() as outside:
            target = pathlib.Path(outside) / "vco_ring5.sch"
            target.write_bytes(self.content["design/vco/vco_ring5.sch"])
            (self.root / "design/vco/vco_ring5.sch").unlink()
            (self.root / "design/vco/vco_ring5.sch").symlink_to(target)
            stderr = self.assertRefused(
                "not repo-relative paths inside this repository: 'design/vco/vco_ring5.sch'",
            )
            self.assertNotIn("hashes to", stderr)

    def test_invalid_member_stops_before_the_rehash(self):
        self._member_path(0, "../escape")
        self._write("design/vco/netlist/vco_ring5.spice", b"** netlist \n")
        stderr = self.assertRefused("'../escape'")
        self.assertNotIn("hashes to", stderr)

    # A malformed set fails, and a present set never falls back to `path`:
    # each of these envelopes also names a singular `provenance.input.path`
    # that is pinned correctly and would pass on its own.
    def _cite_singular_inventory(self):
        self._patch_input(path={"path": INVENTORY, "scope": "repo"})
        self._write_manifest(
            {"file": ENVELOPE, "content_hash": sha256_tag(self.content[INVENTORY])}
        )

    def test_empty_set_fails_and_does_not_fall_back_to_a_singular_path(self):
        self._patch_input(paths=[])
        self._cite_singular_inventory()
        self.assertRefused(
            f"item 1.analog: {ENVELOPE} declares provenance.input.paths that is not a "
            "non-empty list -- a present path set is the binding and never falls back "
            "to provenance.input.path",
        )

    def test_null_set_fails_and_does_not_fall_back_to_a_singular_path(self):
        self._patch_input(paths=None)
        self._cite_singular_inventory()
        self.assertRefused("declares provenance.input.paths that is not a non-empty list")

    def test_non_list_set_fails(self):
        self._patch_input(paths=INVENTORY)
        self.assertRefused("declares provenance.input.paths that is not a non-empty list")

    def test_member_that_is_not_an_object_fails(self):
        self._patch_input(paths=[INVENTORY])
        self.assertRefused("declares provenance.input.paths that member 0 is not an object")

    def test_member_naming_no_path_fails(self):
        self._patch_input(paths=[{"content_hash": "sha256:" + "0" * 64}])
        self.assertRefused("declares provenance.input.paths that member 0 names no path")

    def test_member_with_a_non_repo_scope_fails(self):
        self._patch_input(
            paths=[
                {
                    "path": {"path": INVENTORY, "scope": "external"},
                    "content_hash": "sha256:" + "0" * 64,
                }
            ]
        )
        self.assertRefused("declares provenance.input.paths that member 0 names no path")

    def test_member_without_a_sha256_digest_fails(self):
        for recorded in (None, "", "sha256:abc", "sha256:" + "A" * 64, "md5:" + "0" * 64):
            with self.subTest(recorded=recorded):
                self._patch_input(paths=[{"path": INVENTORY, "content_hash": recorded}])
                self.assertRefused(f"member '{INVENTORY}' records no sha256 content_hash")

    def test_duplicate_member_fails(self):
        one = {"path": INVENTORY, "content_hash": "sha256:" + "0" * 64}
        self._patch_input(paths=[one, dict(one)])
        self.assertRefused(
            "declares provenance.input.paths that names the same path more than once: "
            f"{INVENTORY}",
        )

    # The combined digest and the manifest pin are each checked on their own.
    def test_member_hash_rewritten_without_the_digest_fails(self):
        # The recorded member hash is brought in line with edited bytes, so
        # the re-hash alone would pass; only the digest finds it.
        self._write("design/vco/vco_ring5.sch", b"* schematic \n")
        paths = self.envelope["provenance"]["input"]["paths"]
        for member in paths:
            if member["path"]["path"] == "design/vco/vco_ring5.sch":
                member["content_hash"] = sha256_tag(b"* schematic \n")
        self._patch_input(paths=paths)
        claimed = guards.input_set_digest(self._members())
        stderr = self.assertRefused(
            f"item 1.analog: {ENVELOPE}'s provenance.input.paths member hashes combine to "
        )
        self.assertIn(
            f"but it claims provenance.input.content_hash {claimed}",
            stderr,
        )
        self.assertNotIn("hashes to", stderr)

    def test_envelope_claim_disagreeing_with_pin_fails_before_the_members(self):
        self._write_manifest({"file": ENVELOPE, "content_hash": "sha256:" + "0" * 64})
        stderr = self.assertRefused(
            f"item 1.analog: {ENVELOPE} claims provenance.input.content_hash "
            f"{guards.input_set_digest(self._members())}, but the manifest pins "
            "sha256:" + "0" * 64,
        )
        self.assertNotIn("hashes to", stderr)
        self.assertNotIn("combine to", stderr)

    # The singular-path binding is verified unchanged beside a set.
    def _cite_singular_item8(self, report=b"# report\n"):
        (self.root / "measurements").mkdir(exist_ok=True)
        (self.root / "measurements" / "report.md").write_bytes(report)
        pin = sha256_tag(report)
        self._write(
            "signoff/evidence/characterization-report.json",
            json.dumps(
                {
                    "schema_version": 1,
                    "kind": "generic",
                    "status": "pass",
                    "summary": "test envelope",
                    "provenance": {
                        "input": {
                            "content_hash": pin,
                            "path": {"path": "measurements/report.md", "scope": "repo"},
                        }
                    },
                }
            ).encode(),
        )
        self._write_manifest(
            pinned(self._members()),
            extra={
                "8.analog": {
                    "file": "signoff/evidence/characterization-report.json",
                    "content_hash": pin,
                }
            },
        )

    def test_singular_envelope_beside_a_set_is_still_verified(self):
        self._cite_singular_item8()
        code, stderr = self._check()
        self.assertEqual((code, stderr), (0, ""))

    def test_singular_tamper_beside_an_untouched_set_names_only_the_singular(self):
        self._cite_singular_item8()
        tampered = b"# report \n"
        (self.root / "measurements" / "report.md").write_bytes(tampered)
        original = sha256_tag(b"# report\n")
        stderr = self.assertRefused(
            "item 8.analog: measurements/report.md hashes to "
            f"{sha256_tag(tampered)}, but the manifest pins {original}",
        )
        self.assertNotIn("1.analog", stderr)

    def test_set_and_singular_tampered_together_report_both_in_citation_order(self):
        self._cite_singular_item8()
        (self.root / "measurements" / "report.md").write_bytes(b"# report \n")
        self._write("design/vco/vco_ring5.sch", b"* schematic \n")
        stderr = self.assertRefused()
        reported = [line.strip().split(":")[0] for line in stderr.splitlines()]
        self.assertEqual([line for line in reported if line.startswith("item ")], [
            "item 1.analog",
            "item 8.analog",
        ])


class CommittedItem1CitationTests(unittest.TestCase):
    """The real envelopes: written by the pinned `klt`, verified by the guard."""

    KEYS = ("1.analog", "1.digital")

    def test_both_item1_envelopes_are_verified_sets(self):
        manifest = json.loads((SIGNOFF_DIR / "block-manifest.json").read_text())
        for key in self.KEYS:
            with self.subTest(key=key):
                entry = manifest["evidence"][key]
                envelope = json.loads((REPO_ROOT / entry["file"]).read_text())
                self.assertEqual(envelope["kind"], "generic")
                self.assertTrue(guards.declares_input_paths(envelope))
                self.assertNotIn("path", envelope["provenance"]["input"])
                members = guards.generic_input_members(envelope)
                inventory = f"signoff/inventory/item{key.replace('.', '-')}.json"
                self.assertIn(inventory, [named for named, _ in members])
                for named, recorded in members:
                    self.assertEqual(sha256_tag((REPO_ROOT / named).read_bytes()), recorded, named)
                digest = guards.input_set_digest(members)
                self.assertEqual(envelope["provenance"]["input"]["content_hash"], digest)
                self.assertEqual(entry["content_hash"], digest)


if __name__ == "__main__":
    unittest.main()
