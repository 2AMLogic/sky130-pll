#!/usr/bin/env python3
"""Issue #719: every live `sim/lockdet-timing` index manifest carries the
`sim/pdk.json` open_pdks pin it was generated under.

The two lockdet-timing generators (`gen_phase_windows.py`, `gen_watchdog.py`)
copy `open_pdks_commit` out of `sim/pdk.json` when they run and write it into
their index `manifest.json` as `pdk_pin`; their output is committed. Nothing
coupled the two files, so when the pin moved to `f6eeac7` (eb4193b2, #296,
2026-10-15) both indexes kept saying `c6d73a35` for about 6.5 weeks, until
#713 / #717 regenerated them -- found incidentally, not by any check. The
byte-for-byte reproduction promise in `sim/lockdet-timing/phase/README.md`
needs the installed PDK to verify; this is the PDK-free half, and it catches
exactly that staleness in the headless lane.

Pins, over the committed files (no PDK, no generator run, stdlib only):

- every `sim/lockdet-timing/**/manifest.json` or sibling `manifest-*.json`
  that carries a `pdk_pin` equals
  `sim/pdk.json`'s `open_pdks_commit`;
- the manifests are found by glob, so a future index is covered without
  editing this file, and the sweep is checked to still reach all live
  indexes (an empty or mis-rooted glob cannot pass vacuously);
- `sim/lockdet-timing/watchdog/rejected-dlygate/manifest.json` is exempt by
  explicit path: an archived, rejected candidate frozen at the pin it was
  generated under, never to be regenerated;
- nothing under a `records/` directory is scanned: a record is append-only
  evidence and legitimately carries the pin it was minted under.

    python3 -m unittest discover -s sim/tests -p 'test_lockdet_pdk_pin.py' -v
"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
SIM_DIR = REPO_ROOT / "sim"

#: All live indexes, including both #831 candidates; the sweep must reach them.
LIVE_INDEXES = (
    "sim/lockdet-timing/phase/manifest.json",
    "sim/lockdet-timing/phase/manifest-track.json",
    "sim/lockdet-timing/phase/manifest-track-calibrated.json",
    "sim/lockdet-timing/watchdog/manifest.json",
)

#: Archived, frozen at the pin it was generated under (`c6d73a35`): the
#: rejected `wd` candidate's decks, manifests and generator output are kept
#: as evidence (`design/lock-detector/DESIGN.md`). Its generator reads
#: `sim/pdk.json` at run time, so re-running it would dirty the tree, and
#: nothing promises it reproduces -- so it is never regenerated, and its
#: `pdk_pin` is expected to stay behind the live pin.
FROZEN_INDEXES = frozenset({
    "sim/lockdet-timing/watchdog/rejected-dlygate/manifest.json",
})

#: Synthetic pins for the temp trees; deliberately not the committed values.
PIN = "0" * 40
OLD = "1" * 40


def globbed_manifests(repo_root: Path) -> list[Path]:
    """The raw index-manifest glob under `sim/lockdet-timing/` (`manifest.json`
    and a sibling index such as `manifest-track.json`, #831), sorted, before
    the `records/` and frozen-path filters."""
    root = repo_root / "sim" / "lockdet-timing"
    return sorted([*root.rglob("manifest.json"), *root.rglob("manifest-*.json")])


def index_manifests(repo_root: Path) -> list[Path]:
    """The live index manifests: the glob less anything filed under a
    `records/` directory and the frozen indexes (by exact path)."""
    return [
        p for p in globbed_manifests(repo_root)
        if "records" not in p.relative_to(repo_root).parts
        and p.relative_to(repo_root).as_posix() not in FROZEN_INDEXES
    ]


def pinned_open_pdks_commit(repo_root: Path) -> str:
    with (repo_root / "sim" / "pdk.json").open(encoding="utf-8") as handle:
        return json.load(handle)["open_pdks_commit"]


def pdk_pin_mismatches(repo_root: Path) -> list[str]:
    """Each live index whose `pdk_pin` differs from the pinned
    `open_pdks_commit`, as `<path>: pdk_pin <found> != sim/pdk.json
    open_pdks_commit <pin>`, sorted by path. A manifest with no `pdk_pin` is
    not an index header and is skipped."""
    pin = pinned_open_pdks_commit(repo_root)
    offenders = []
    for path in index_manifests(repo_root):
        with path.open(encoding="utf-8") as handle:
            manifest = json.load(handle)
        found = manifest.get("pdk_pin") if isinstance(manifest, dict) else None
        if found is not None and found != pin:
            offenders.append(f"{path.relative_to(repo_root).as_posix()}: pdk_pin "
                             f"{found} != sim/pdk.json open_pdks_commit {pin}")
    return offenders


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def manifest(root: Path, relative: str, pdk_pin: str | None = OLD) -> None:
    """Write the repo-relative manifest `relative` carrying `pdk_pin`
    (`None`: no `pdk_pin` key at all)."""
    write_json(root / relative, {} if pdk_pin is None else {"pdk_pin": pdk_pin})


class CommittedIndexes(unittest.TestCase):
    def relative(self, paths: list[Path]) -> set[str]:
        return {p.relative_to(REPO_ROOT).as_posix() for p in paths}

    def test_live_indexes_carry_the_pinned_open_pdks_commit(self):
        self.assertEqual(
            pdk_pin_mismatches(REPO_ROOT), [],
            "a committed lockdet-timing index manifest was generated under a "
            "different open_pdks pin than sim/pdk.json names, so its decks and "
            "digests are stale evidence; re-run the generator the manifest's "
            "`generator` field names under the installed pin and commit the "
            "result (never hand-edit a live index or sim/pdk.json to match)",
        )

    def test_sweep_reaches_all_live_indexes(self):
        """Guards against a vacuous pass: the glob must resolve the two live
        indexes, so an empty or mis-rooted sweep fails loudly instead of
        reporting no offenders."""
        scanned = self.relative(index_manifests(REPO_ROOT))
        self.assertTrue(scanned, "the sweep resolved no manifest at all")
        for named in LIVE_INDEXES:
            self.assertIn(named, scanned)

    def test_exempt_path_is_frozen_at_an_earlier_pin(self):
        """Guards the guard: the exemption must point at a real manifest the
        glob sees, must be what keeps the sweep green, and must be load-bearing.
        If the archived candidate is ever regenerated under the live pin the
        exemption is stale -- remove it."""
        (frozen,) = FROZEN_INDEXES
        self.assertIn(frozen, self.relative(globbed_manifests(REPO_ROOT)))
        self.assertNotIn(frozen, self.relative(index_manifests(REPO_ROOT)))
        with (REPO_ROOT / frozen).open(encoding="utf-8") as handle:
            found = json.load(handle)["pdk_pin"]
        self.assertNotEqual(
            found, pinned_open_pdks_commit(REPO_ROOT),
            f"{frozen} now carries the live pin, so the exemption exempts "
            "nothing; drop it from FROZEN_INDEXES",
        )


class MismatchPath(unittest.TestCase):
    """The negative cases, each over a throwaway tree so the committed
    indexes are never touched."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="lockdet-pdk-pin-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        write_json(self.root / "sim" / "pdk.json", {"open_pdks_commit": PIN})

    def test_mismatched_live_index_is_reported_with_its_path(self):
        """The exact failure of #713: one index left behind at the old pin
        while its sibling was regenerated. Only the stale one is named."""
        manifest(self.root, "sim/lockdet-timing/phase/manifest.json", OLD)
        manifest(self.root, "sim/lockdet-timing/watchdog/manifest.json", PIN)
        self.assertEqual(
            pdk_pin_mismatches(self.root),
            ["sim/lockdet-timing/phase/manifest.json: pdk_pin "
             f"{OLD} != sim/pdk.json open_pdks_commit {PIN}"],
        )

    def test_matching_indexes_pass(self):
        manifest(self.root, LIVE_INDEXES[0], PIN)
        manifest(self.root, LIVE_INDEXES[1], PIN)
        self.assertEqual(pdk_pin_mismatches(self.root), [])

    def test_future_index_is_found_by_the_glob(self):
        """An index that does not exist yet is covered without editing this
        file: discovery is the glob, not a list."""
        manifest(self.root, "sim/lockdet-timing/some-new-index/manifest.json", OLD)
        self.assertEqual(
            pdk_pin_mismatches(self.root),
            ["sim/lockdet-timing/some-new-index/manifest.json: pdk_pin "
             f"{OLD} != sim/pdk.json open_pdks_commit {PIN}"],
        )

    def test_exempt_path_is_skipped_by_exact_path_only(self):
        """The frozen manifest is skipped; a manifest nested beside or under
        it is not -- the exemption is one path, not a directory prefix."""
        (frozen,) = FROZEN_INDEXES
        manifest(self.root, frozen, OLD)
        nested = frozen.replace("manifest.json", "nested/manifest.json")
        manifest(self.root, nested, OLD)
        self.assertEqual(
            pdk_pin_mismatches(self.root),
            [f"{nested}: pdk_pin {OLD} != sim/pdk.json open_pdks_commit {PIN}"],
        )

    def test_records_are_never_scanned(self):
        """A record is append-only evidence: it says the pin it said when
        minted, and a copy of an index filed under `records/` must not fail."""
        manifest(self.root, "sim/lockdet-timing/phase/records/lt-x/manifest.json", OLD)
        self.assertEqual(pdk_pin_mismatches(self.root), [])

    def test_manifest_without_pdk_pin_is_skipped(self):
        manifest(self.root, "sim/lockdet-timing/phase/manifest.json", None)
        self.assertEqual(pdk_pin_mismatches(self.root), [])


if __name__ == "__main__":
    unittest.main()
