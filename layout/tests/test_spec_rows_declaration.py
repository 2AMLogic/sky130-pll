#!/usr/bin/env python3
"""Unit tests for `layout/bin/render_common.spec_rows_line`.

A layout block declares which `spec/target-spec.md` row(s) its records
measure in `layout/<block>/spec-rows.json` -- the layout-tree counterpart of
a `sim/<slug>/testbench/tb.json` manifest's `spec_rows` key. The block
directory is mutable; the records under `reports/<record-id>/` are
append-only evidence, so this is where the declaration can live and still be
stamped into every record the flow mints (issue #152).

The declaration rules themselves -- non-negative integer rows, `[]` needs a
note, the line format -- live in scripts/spec_rows.py and are tested directly
by scripts/tests/test_spec_rows.py. What is layout-specific, and what only
this test can pin, is the adapter around them: the file is found two levels
above `out_dir`, must exist, is read here, and every way it can be wrong
surfaces as `SpecRowsError` naming the file.

No `klt`, no PDK, no venv required.

    python3 -m unittest discover -s layout/tests -v
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

BIN_DIR = Path(__file__).resolve().parents[1] / "bin"
if str(BIN_DIR) not in sys.path:
    sys.path.insert(0, str(BIN_DIR))

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

LAYOUT_DIR = Path(__file__).resolve().parents[1]

import render_common  # noqa: E402
from scripts import spec_rows  # noqa: E402


class SpecRowsLineTests(unittest.TestCase):
    def _block(self, tmp: str, decl) -> Path:
        """Build a `<block>/reports/<record-id>/` tree and return the out_dir.

        `decl` is JSON-encoded when given as a dict or list, written verbatim
        when given as a str (for the not-JSON cases).
        """
        block = Path(tmp) / "some-block"
        out_dir = block / "reports" / "20260101-000000-abc1234"
        out_dir.mkdir(parents=True)
        if decl is not None:
            text = decl if isinstance(decl, str) else json.dumps(decl)
            (block / "spec-rows.json").write_text(text)
        return out_dir

    def test_missing_declaration_is_an_error_not_a_silent_default(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = self._block(tmp, None)
            with self.assertRaises(render_common.SpecRowsError) as ctx:
                render_common.spec_rows_line(out_dir)
            self.assertIn("spec-rows.json", str(ctx.exception))

    def test_the_shared_error_is_the_one_the_renderers_raise(self):
        self.assertIs(render_common.SpecRowsError, spec_rows.SpecRowsError)

    def test_rows_lead_the_line_so_the_aggregator_can_read_them(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = self._block(tmp, {"spec_rows": [18], "spec_rows_note": "area"})
            self.assertEqual(render_common.spec_rows_line(out_dir), "18 -- area")

    def test_unreadable_or_non_object_declaration_is_a_spec_rows_error(self):
        # These used to escape as a raw JSONDecodeError / AttributeError
        # traceback from the render script. The declaration is wrong, so it
        # is reported the way a wrong declaration is.
        for decl in ('{"spec_rows": [18],', "[18]", "null", "not json at all"):
            with self.subTest(declaration=decl), tempfile.TemporaryDirectory() as tmp:
                out_dir = self._block(tmp, decl)
                with self.assertRaises(render_common.SpecRowsError):
                    render_common.spec_rows_line(out_dir)

    def test_rejections_name_the_offending_file(self):
        # Both render scripts call this with the run's out_dir and let the
        # error reach the operator; the message has to say which block's
        # declaration is at fault.
        for decl in ({"claim": "x"}, {"spec_rows": "18"}, {"spec_rows": [-1]}, {"spec_rows": []}):
            with self.subTest(declaration=decl), tempfile.TemporaryDirectory() as tmp:
                out_dir = self._block(tmp, decl)
                with self.assertRaises(render_common.SpecRowsError) as ctx:
                    render_common.spec_rows_line(out_dir)
                self.assertIn("some-block/spec-rows.json", str(ctx.exception))

    def test_every_checked_in_layout_block_declares_spec_rows(self):
        blocks = sorted(p.parent for p in LAYOUT_DIR.glob("*/reports"))
        self.assertTrue(blocks, "no layout block with a reports/ tree was found")
        for block in blocks:
            with self.subTest(block=block.name):
                out_dir = block / "reports" / "20260101-000000-abc1234"
                # spec_rows_line() only reads <block>/spec-rows.json; out_dir
                # needs to name the right block, not to exist.
                render_common.spec_rows_line(out_dir)  # raises if undeclared


if __name__ == "__main__":
    unittest.main()
