#!/usr/bin/env python3
"""`layout/pll/reports/LATEST` is held, and the PLL layout flow respects the hold.

Issue #803. The pointer deliberately names the record `signoff/block-manifest.json`
item 3 cites, not the newest record: the signoff superseded-record guard
(`signoff/manifest_guards.py`) fails while the two disagree, and a record
minted after DR-012 has only `record.md` under `reports/<record-id>/` in
git, so there is no `drc.json` for item 3 to cite until `klt` can verify
artifact-store evidence (#459, 2AMLogic/klayout-tools#5591).
`layout/bin/run-pll-layout-flow.sh` used to re-point the pointer on every
passing run, so every run had to be hand-reverted before it could be
committed.

Two guards, neither needing the PDK, a `klt` build or an artifact broker:

* `PointerMatchesManifestTests` reads the committed tree: the pointer names
  the record item 3 cites. It fails as soon as the pointer moves without the
  manifest.
* `FlowHoldTests` runs the real flow scripts end to end in a scratch
  repository with a stub `klt` and a stub `python3` on PATH (the shape of
  `signoff/tests/test_manifest_guards.py`'s `ShellWiringTests`): every step
  that needs the PDK, the store or the tools is a no-op that succeeds, so a
  run reaches its pointer step for real. The PLL flow must leave the pointer
  byte-for-byte alone, on a failing run and on a passing one (which must
  also say why it did not move it). The trivial-cell flow's pointer is not
  held, so it must still re-point its own through the shared
  `flow_write_latest` -- the control that stops the hold from being "fixed"
  inside the shared helper.

    python3 -m unittest layout.tests.test_pll_latest_hold -v
"""

from __future__ import annotations

import json
import os
import re
import shutil
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
LAYOUT_DIR = REPO_ROOT / "layout"
FLOW_DIR = LAYOUT_DIR / "bin"
TRIVIAL_DIR = LAYOUT_DIR / "trivial-cell"
PLL_REPORTS = Path("layout") / "pll" / "reports"
TRIVIAL_REPORTS = Path("layout") / "trivial-cell" / "reports"
BLOCK_MANIFEST = "signoff/block-manifest.json"

#: A record id is `<YYYYMMDD>-<HHMMSS>-<short sha>`; git picks the sha's
#: length adaptively, so 7-or-more hex characters, never a fixed 7.
RECORD_ID_RE = re.compile(r"\d{8}-\d{6}-[0-9a-f]{7,}")

#: The path shape the superseded-record guard reads a record id from:
#: `layout/<block>/reports/<record-id>/<file>`.
CITED_RECORD_RE = re.compile(r"(layout/[^/]+/reports)/([^/]+)/.+")

#: Scratch-tree pointers. `HELD_RECORD` is what the PLL pointer names before
#: a run, as an older record does in the committed tree.
HELD_RECORD = "20260101-000000-aaaaaaa"
MOVED_RECORD = "20260102-000000-bbbbbbb"
OLD_TRIVIAL_RECORD = "20260101-000000-0000000"

# Stand-in for the pinned `klt`: every verb succeeds and prints nothing.
# `render`'s -o directory is created because the flow runs `find` on it, and
# `find` on a missing directory is fatal under `set -e`.
STUB_KLT = """\
#!/usr/bin/env bash
if [[ "${1-}" == render ]]; then
  while [[ $# -gt 0 ]]; do
    if [[ "$1" == -o ]]; then mkdir -p "$2"; fi
    shift
  done
fi
"""

# Stand-in for every `python3 <script> ...` the flows run ($1 is the script):
# each succeeds and writes nothing, except that the device map the flow reads
# back in its LVS request is produced, and that a record renderer exits
# $STUB_RENDER_RC (0 unless set) so a run whose verdicts fail can be modelled.
STUB_PYTHON = """\
#!/usr/bin/env bash
case "$1" in
  *render-pll-record.py|*render-record.py) exit "${STUB_RENDER_RC:-0}" ;;
  *pll_layout.py)
    [[ " $* " == *" --emit-lvs-reference "* ]] || exit 0
    while [[ $# -gt 0 ]]; do
      if [[ "$1" == --out-dir ]]; then printf '{}\\n' > "$2/reference.device_map.json"; fi
      shift
    done
    ;;
esac
exit 0
"""


def cited_record(manifest: Path) -> str:
    """The record id `manifest`'s item 3 cites, which must be a PLL layout
    record for this guard to mean anything."""
    cited = json.loads(manifest.read_text())["evidence"]["3"]["file"]
    match = CITED_RECORD_RE.fullmatch(cited)
    assert match is not None and match.group(1) == PLL_REPORTS.as_posix(), (
        f"item 3 cites {cited!r}, not a file under {PLL_REPORTS.as_posix()}/"
    )
    return match.group(2)


def pointer_diagnostics(repo_root: Path) -> list[str]:
    """Why `layout/pll/reports/LATEST` and the manifest disagree; empty when
    they agree."""
    cited = cited_record(repo_root / BLOCK_MANIFEST)
    latest = (repo_root / PLL_REPORTS / "LATEST").read_text().strip()
    if latest == cited:
        return []
    return [f"LATEST names {latest!r}, but item 3 cites record {cited}"]


class PointerMatchesManifestTests(unittest.TestCase):
    def test_committed_pointer_names_the_record_item3_cites(self):
        self.assertEqual(pointer_diagnostics(REPO_ROOT), [])

    def test_a_moved_pointer_is_reported_naming_both_records(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        manifest = root / BLOCK_MANIFEST
        manifest.parent.mkdir()
        shutil.copyfile(REPO_ROOT / BLOCK_MANIFEST, manifest)
        cited = cited_record(manifest)
        latest = root / PLL_REPORTS / "LATEST"
        latest.parent.mkdir(parents=True)
        latest.write_text(cited + "\n")
        self.assertEqual(pointer_diagnostics(root), [])
        latest.write_text(MOVED_RECORD + "\n")
        self.assertEqual(
            pointer_diagnostics(root),
            [f"LATEST names {MOVED_RECORD!r}, but item 3 cites record {cited}"],
        )


class FlowScratch:
    """A scratch repository from which the real flow scripts run to their
    last line: byte-copies of the scripts, the files they read before their
    pointer step, the two stubs, and a git history of one empty commit
    (`flow_new_record_id` reads the repo's short HEAD sha)."""

    def __init__(self, test: unittest.TestCase):
        temp = tempfile.TemporaryDirectory()
        test.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        bin_dir = self.root / "layout" / "bin"
        bin_dir.mkdir(parents=True)
        for name in ("flow_common.sh", "run-pll-layout-flow.sh", "run-trivial-cell-flow.sh"):
            shutil.copyfile(FLOW_DIR / name, bin_dir / name)
        self.executable(self.root / "layout" / ".venv" / "bin" / "klt", STUB_KLT)
        self.executable(self.root / "bin" / "python3", STUB_PYTHON)
        self.write(Path("design/top/netlist/top.spice"), "")
        self.write(PLL_REPORTS / "LATEST", HELD_RECORD + "\n")
        self.write(TRIVIAL_REPORTS / "LATEST", OLD_TRIVIAL_RECORD + "\n")
        for name in (
            "drc-negative-control.json",
            "reference.spice",
            "reference.broken-device.spice",
            "reference.broken-topology.spice",
        ):
            shutil.copyfile(TRIVIAL_DIR / name, self.root / TRIVIAL_REPORTS.parent / name)
        self.git("-c", "init.defaultBranch=main", "init", "-q")
        self.git(
            "-c", "user.name=scratch", "-c", "user.email=scratch@example.invalid",
            "-c", "commit.gpgsign=false",
            "commit", "-q", "--allow-empty", "-m", "scratch",
        )

    def git(self, *args: str) -> None:
        subprocess.run(["git", "-C", str(self.root), *args], check=True, capture_output=True)

    def executable(self, path: Path, text: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        path.chmod(path.stat().st_mode | stat.S_IXUSR)

    def write(self, rel: Path, text: str) -> None:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def run(self, script: str, render_rc: int = 0) -> subprocess.CompletedProcess:
        """Run `script` by `bash` from an unrelated cwd, with the stubs first
        on PATH and nothing else about the environment changed."""
        env = dict(
            os.environ,
            STUB_RENDER_RC=str(render_rc),
            PATH=f"{self.root / 'bin'}{os.pathsep}{os.environ.get('PATH', '')}",
        )
        return subprocess.run(
            ["bash", str(self.root / "layout" / "bin" / script)],
            capture_output=True,
            check=False,
            text=True,
            env=env,
            cwd=tempfile.gettempdir(),
        )


class FlowHoldTests(unittest.TestCase):
    def setUp(self):
        self.scratch = FlowScratch(self)
        self.latest = self.scratch.root / PLL_REPORTS / "LATEST"

    def test_passing_run_leaves_the_pointer_alone_and_says_why(self):
        result = self.scratch.run("run-pll-layout-flow.sh")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.latest.read_text(), HELD_RECORD + "\n")
        notices = [line for line in result.stdout.splitlines() if "reports/LATEST" in line]
        self.assertEqual(len(notices), 1, result.stdout)
        for fact in (HELD_RECORD, BLOCK_MANIFEST, "#459", "DR-012", "klayout-tools#5591"):
            self.assertIn(fact, notices[0])

    def test_failing_run_leaves_the_pointer_alone(self):
        result = self.scratch.run("run-pll-layout-flow.sh", render_rc=3)
        self.assertEqual(result.returncode, 3, result.stderr)
        self.assertEqual(self.latest.read_text(), HELD_RECORD + "\n")

    def test_trivial_cell_flow_still_re_points_its_own_pointer(self):
        latest = self.scratch.root / TRIVIAL_REPORTS / "LATEST"
        result = self.scratch.run("run-trivial-cell-flow.sh")
        self.assertEqual(result.returncode, 0, result.stderr)
        record = latest.read_text().strip()
        self.assertNotEqual(record, OLD_TRIVIAL_RECORD)
        self.assertIsNotNone(RECORD_ID_RE.fullmatch(record), record)
        self.assertTrue((latest.parent / record).is_dir())


if __name__ == "__main__":
    unittest.main()
