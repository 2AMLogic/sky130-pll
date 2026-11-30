"""`pll_layout.py` hands its `Builder` the `klt` the shared selection picks
(issue #619), and a `klt` that cannot be run fails closed (issue #619)."""

from __future__ import annotations

import contextlib
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

LAYOUT_BIN = Path(__file__).resolve().parents[1] / "bin"
if str(LAYOUT_BIN) not in sys.path:
    sys.path.insert(0, str(LAYOUT_BIN))

import pll_layout  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[2]
NETLIST = REPO_ROOT / "design" / "top" / "netlist" / "top.spice"
NO_BIN = "/nonexistent-bin"  # a PATH entry holding no `klt`


def run_main(out_dir: Path, extra=(), **env):
    """`pll_layout.main` on the checked-in netlist, with PATH holding no `klt`
    and no `SKY130_PLL_KLT` unless given -> (rc, stdout)."""
    environ = {"PATH": NO_BIN, **env}
    out = io.StringIO()
    with mock.patch.dict(os.environ, environ, clear=True), contextlib.redirect_stdout(out):
        rc = pll_layout.main(["--netlist", str(NETLIST), "--out-dir", str(out_dir), *extra])
    return rc, out.getvalue()


class KltSelectionTests(unittest.TestCase):
    """What `main` hands `Builder`, observed at the construction boundary with
    `Builder` and the build mocked (no PDK, no `klt` run): `--klt` first, then
    `SKY130_PLL_KLT`, else the bare `klt` for PATH to resolve."""

    def selected(self, extra=(), **env):
        with tempfile.TemporaryDirectory() as td, \
                mock.patch.object(pll_layout, "Builder") as builder, \
                mock.patch.object(pll_layout, "build", return_value={}) as build:
            rc, _ = run_main(Path(td), extra, **env)
        self.assertEqual(rc, 0)
        self.assertIs(build.call_args.args[1], builder.return_value)
        return builder.call_args.args[0]

    def test_explicit_klt_wins(self):
        self.assertEqual(
            self.selected(["--klt", "/explicit/klt"], SKY130_PLL_KLT="/selected/klt"),
            "/explicit/klt",
        )

    def test_env_klt_before_path(self):
        self.assertEqual(self.selected(SKY130_PLL_KLT="/selected/klt"), "/selected/klt")

    def test_nothing_selected_leaves_the_bare_command_for_path(self):
        self.assertEqual(self.selected(), "klt")


class MissingKltFailsClosedTests(unittest.TestCase):
    """A `klt` that cannot be run is a `PlanError` naming it, never a bare
    `FileNotFoundError`, and nothing is built. Real `Builder`, no mocks."""

    def assert_fails_closed(self, extra=(), **env):
        message = None
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(pll_layout.PlanError) as cm:
                run_main(Path(td), extra, **env)
            message = str(cm.exception)
            self.assertFalse((Path(td) / "build.json").exists())
        return message

    def test_bare_klt_not_on_path(self):
        self.assertEqual(
            self.assert_fails_closed(),
            "`klt` is not on PATH (pass --klt or set SKY130_PLL_KLT to its path)",
        )

    def test_env_klt_naming_a_missing_binary(self):
        self.assertEqual(
            self.assert_fails_closed(SKY130_PLL_KLT="/missing/klt"),
            "`/missing/klt` is not on PATH (pass --klt or set SKY130_PLL_KLT to its path)",
        )

    def test_explicit_klt_naming_a_missing_binary(self):
        self.assertEqual(
            self.assert_fails_closed(["--klt", "/missing/klt"], SKY130_PLL_KLT="/selected/klt"),
            "`/missing/klt` is not on PATH (pass --klt or set SKY130_PLL_KLT to its path)",
        )


if __name__ == "__main__":
    unittest.main()
