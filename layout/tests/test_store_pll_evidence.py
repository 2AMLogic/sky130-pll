"""store_pll_evidence.py fails closed without an artifact store (issue #371)
and stores through the `klt` it was told to use (issue #617)."""

from __future__ import annotations

import contextlib
import http.server
import importlib.util
import io
import json
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

BIN = Path(__file__).resolve().parents[1] / "bin"
spec = importlib.util.spec_from_file_location("store_pll_evidence", BIN / "store_pll_evidence.py")
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

# A stand-in for the `klt` binary, run as a real subprocess: the two invocations
# `evidence_store` makes (`artifact put --help`, then one `artifact put` per
# file), writing a manifest the CI schema accepts. Nothing is stored.
FAKE_KLT = """\
import hashlib, json, sys
from pathlib import Path
a = sys.argv[1:]
if a == ["artifact", "put", "--help"]:
    sys.exit(0)
assert a[:2] == ["artifact", "put"], a
path, name, manifest = a[2], a[a.index("--name") + 1], a[a.index("--manifest") + 1]
data = Path(path).read_bytes()
sha = hashlib.sha256(data).hexdigest()
p = Path(manifest)
m = json.loads(p.read_text()) if p.exists() else {"schema_version": 1, "entries": []}
m["entries"].append({"sha256": sha, "size": len(data), "kind": "evidence", "name": name,
                     "producer": {"tool": "klt", "version": "t", "loom.repo": "owner/repo",
                                  "commit": None},
                     "uri": "artifact:evidence/owner__repo/%s/%s" % (sha[:2], sha)})
p.write_text(json.dumps(m))
print(json.dumps({"status": "stored"}))
"""


class FailClosedTests(unittest.TestCase):
    def run_main(self, argv):
        err = io.StringIO()
        env = {k: v for k, v in os.environ.items() if k != "KLT_ARTIFACT_BROKER"}
        with mock.patch.dict(os.environ, env, clear=True), contextlib.redirect_stderr(err):
            return mod.main(argv), err.getvalue()

    def test_preflight_without_broker_fails(self):
        rc, err = self.run_main(["preflight"])
        self.assertEqual(rc, 1)
        self.assertIn("KLT_ARTIFACT_BROKER", err)

    def test_store_without_broker_writes_nothing(self):
        with tempfile.TemporaryDirectory() as td:
            stage = Path(td)
            (stage / "record.md").write_text("# record\n")
            (stage / "pll_top.gds").write_bytes(b"gds")
            before = sorted(p.name for p in stage.iterdir())
            rc, err = self.run_main(["store", "--stage-dir", td, "--record-id", "r-1"])
            self.assertEqual(rc, 1)
            self.assertIn("nothing committed", err)
            self.assertEqual(sorted(p.name for p in stage.iterdir()), before)
        repo = mod.REPO_ROOT
        self.assertFalse((repo / "manifests/artifacts/layout-pll-r-1.manifest.json").exists())
        self.assertFalse((repo / "layout/pll/reports/r-1").exists())


class KltSelectionTests(unittest.TestCase):
    """`store` runs `klt artifact put` as the binary `--klt` (or
    `SKY130_PLL_KLT`) names -- the one the preflight checked -- with PATH
    holding no `klt`. Real subprocesses, a throwaway local broker and a scratch
    `REPO_ROOT`: nothing lands in the checkout or the fleet store."""

    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.tmp = Path(td.name).resolve()
        self.repo = self.tmp / "repo"  # stands in for the checkout
        self.repo.mkdir()  # `klt artifact put` runs with it as cwd
        self.stage = self.tmp / "stage"
        self.stage.mkdir()
        (self.stage / "record.md").write_text("# record\n")
        (self.stage / "pll_top.gds").write_bytes(b"gds")
        script = self.tmp / "fake_klt.py"
        script.write_text(FAKE_KLT)
        self.klt = self.tmp / "venv" / "bin" / "klt"
        self.klt.parent.mkdir(parents=True)
        self.klt.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{script}" "$@"\n')
        self.klt.chmod(0o755)
        patcher = mock.patch.object(mod, "REPO_ROOT", self.repo)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.broker = self.serve()

    def serve(self) -> str:
        class H(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                self.rfile.read(int(self.headers.get("Content-Length", 0)))
                self.send_response(200)
                self.end_headers()

            def log_message(self, *a):
                pass

        srv = http.server.HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        return f"http://127.0.0.1:{srv.server_port}"

    def store(self, extra=(), **env):
        """`store` with PATH holding no `klt`, and no `SKY130_PLL_KLT` unless given."""
        environ = {"PATH": str(self.tmp / "no-bin"), "KLT_ARTIFACT_BROKER": self.broker,
                   "KLT_ARTIFACT_REPO": "owner/repo", **env}
        err = io.StringIO()
        with mock.patch.dict(os.environ, environ, clear=True), \
                contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
            rc = mod.main(["store", "--stage-dir", str(self.stage), "--record-id", "r-1", *extra])
        return rc, err.getvalue()

    def assert_stored(self):
        mpath = self.repo / "manifests/artifacts/layout-pll-r-1.manifest.json"
        entries = json.loads(mpath.read_text())["entries"]
        self.assertEqual([e["name"] for e in entries], ["layout/pll/reports/r-1/pll_top.gds"])
        self.assertIn("## Stored evidence", (self.repo / "layout/pll/reports/r-1/record.md").read_text())

    def test_store_runs_the_klt_argument(self):
        rc, err = self.store(["--klt", str(self.klt)])
        self.assertEqual((rc, err), (0, ""))
        self.assert_stored()

    def test_store_runs_the_env_klt(self):
        rc, err = self.store(SKY130_PLL_KLT=str(self.klt))
        self.assertEqual((rc, err), (0, ""))
        self.assert_stored()

    def test_no_klt_anywhere_fails_closed(self):
        rc, err = self.store()
        self.assertEqual(rc, 1)
        self.assertIn("`klt` is not on PATH", err)
        self.assertEqual(sorted(p.name for p in self.repo.iterdir()), [])


class PinnedBoilerplateTests(unittest.TestCase):
    """The layout store path never stages the pinned lvs.request.json bytes."""

    def test_layout_stage_drops_pinned_request_keeps_variant(self):
        src = mod.REPO_ROOT / ("layout/pll/reports/20260923-084911-13ecfe9/"
                               "route-spot-check/lvs.request.json")
        if not src.is_file():
            self.skipTest("legacy record not present")
        with tempfile.TemporaryDirectory() as td:
            sub = Path(td) / "route-spot-check"
            sub.mkdir()
            (sub / "lvs.request.json").write_bytes(src.read_bytes())
            (Path(td) / "pll_top.gds").write_bytes(b"gds")
            names = [n for _, n in mod.evidence_store.stage_files(Path(td), "r")]
            self.assertEqual(names, ["r/pll_top.gds"])
            (sub / "lvs.request.json").write_bytes(src.read_bytes() + b" ")
            names = [n for _, n in mod.evidence_store.stage_files(Path(td), "r")]
            self.assertIn("r/route-spot-check/lvs.request.json", names)


if __name__ == "__main__":
    unittest.main()
