#!/usr/bin/env python3
"""Executor-seam tests for sim/harness (issue #146): `--executor local`
(unchanged), the ABC every backend implements, and (issue #425) the refusal of
the retired `--executor remote`.

    python3 -m unittest discover -s sim/tests -v

Hermetic by construction: no PDK, no ngspice, no AWS CLI call, no network, no
credential read.

The properties pinned here are the ones a plausible-looking but wrong
implementation would silently violate:

  - `--executor local` is not merely the default but the *same call* it
    always was -- no new keyword reaches `run_point`, and the record is
    byte-for-byte a pre-#146 record;
  - `--executor remote` (retired in #425) is refused, never silently run
    locally.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SIM_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SIM_DIR))
sys.path.insert(0, str(Path(__file__).resolve().parent))  # sibling test modules
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from harness import cli  # noqa: E402
from harness import corners  # noqa: E402
from harness import executor as executor_mod  # noqa: E402
from harness import runner  # noqa: E402
from pdk_fixture import make_resolved_pdk  # noqa: E402
from test_execution import fake_put  # noqa: E402

RECORD_ID = "20260101-000000-abc1234"
LOCAL_PDK_ROOT = "/fake/pdk-root"


# A plumbing-only manifest (no `measure` / `ac` block), so a unit's verdict
# is exactly the shared judge's -- no waveform reduction in the way.
MANIFEST = {
    "claim": "harness executor-seam test fixture -- not a design claim",
    "spec_rows": [],
    "spec_rows_note": "none -- a fixture, not a DUT: it measures no spec/target-spec.md parameter.",
    "schematic": "tb_fake.sch",
    "process_corners": ["tt"],
    "temps_c": [27],
    "supply_nominal": 1.8,
    "supply_tolerance": 0.1,
    "corner_pattern": r"(\.lib\s+\S*sky130\.lib\.spice\s+)(\w+)",
    "supply_pattern": r"(V1 VDD GND )([0-9.]+)",
    "methodology_note": "a fixture, not a DUT.",
    "analysis": "none (stubbed)",
}

NETLIST = (
    "**.subckt tb_fake\n"
    "V1 VDD GND 1.8\n"
    f".lib {LOCAL_PDK_ROOT}/sky130A/libs.tech/combined/sky130.lib.spice tt\n"
    f".include {LOCAL_PDK_ROOT}/sky130A/libs.ref/x/spice/x.spice\n"
    "**.ends\n"
    ".end\n"
)

GOOD_LOG = "ngspice-46\nTotal analysis time (seconds) = 0.5\n"


class _Harness:
    """A temp experiment directory plus the stubs that let `cli.main` run one
    campaign end to end with no PDK and no ngspice.

    Deliberately keeps the **real** `runner.run_point` in the loop (unlike
    `test_execution.py`, which stubs it): the executor seam lives underneath
    `run_point`, so stubbing it out would test nothing. What is stubbed is
    the one genuinely external thing -- `run_ngspice_locally`.
    """

    def __init__(self, tmp: Path, slug: str = "fake-exp", manifest: dict | None = None):
        self.root = tmp
        self.slug = slug
        self.exp_dir = tmp / slug
        self.testbench = self.exp_dir / "testbench"
        self.testbench.mkdir(parents=True)
        (self.testbench / "tb.json").write_text(
            json.dumps(manifest or MANIFEST, indent=2)
        )
        self.spiceinit = tmp / "spiceinit"
        self.spiceinit.write_text("set ngbehavior=hsa\n")
        self.local_calls: list = []
        self.run_point_kwargs: list = []

    @property
    def record_path(self) -> Path:
        return self.exp_dir / "records" / f"{RECORD_ID}.md"

    @property
    def work_dir(self) -> Path:
        # Work lives in the git-ignored scratch tree (DR-012), not corners/.
        return self.root / "build" / self.slug / RECORD_ID

    def _fake_store_files(self, files, **kw):
        """The real writer with `klt artifact put` replaced by a hash-only fake,
        installing the manifest under this harness's temp root."""
        self.stored = [n for _, n in files]
        return self._real_store_files(files, **dict(kw, repo_root=self.root, put=fake_put))

    def _fake_local(self, log_text=GOOD_LOG, returncode=0):
        def run_ngspice_locally(unit, *, pdk, spiceinit):
            self.local_calls.append(unit.corner_id)
            unit.work_dir.mkdir(parents=True, exist_ok=True)
            unit.spice_path.write_text(unit.netlist_text)
            unit.log_path.write_text(log_text)
            return executor_mod.NgspiceOutcome(
                corner_id=unit.corner_id,
                returncode=returncode,
                log_text=log_text,
                log_path=unit.log_path,
                spice_path=unit.spice_path,
            )

        return run_ngspice_locally

    def run(self, argv, *, local_log=GOOD_LOG, local_rc=0, env=None, local=None):
        """Invoke the real CLI. Returns (rc, combined stdout+stderr).

        `local` replaces the `run_ngspice_locally` stand-in wholesale (a
        manifest whose units need more than a log written for them)."""
        real_run_point = runner.run_point
        # The genuine writer, captured before the patch list below installs
        # this harness's fake: a snapshot taken at any other time binds
        # whatever `store_files` attribute is live then, and under an active
        # patch that is the fake itself (#485).
        self._real_store_files = cli.evidence_store_mod.store_files

        def spy_run_point(*args, **kwargs):
            self.run_point_kwargs.append(dict(kwargs))
            return real_run_point(*args, **kwargs)

        out = io.StringIO()
        patches = [
            mock.patch.object(cli.pdk_mod, "resolve", return_value=make_resolved_pdk()),
            mock.patch.object(
                cli.pdk_mod,
                "tool_versions",
                return_value={"ngspice": "stub", "xschem": "stub"},
            ),
            mock.patch.object(
                cli.runner_mod, "netlist_schematic", return_value=NETLIST
            ),
            mock.patch.object(cli.runner_mod, "run_point", spy_run_point),
            mock.patch.object(
                cli.runner_mod,
                "run_ngspice_locally",
                local or self._fake_local(local_log, local_rc),
            ),
            mock.patch.object(cli.report_mod, "make_record_id", return_value=RECORD_ID),
            mock.patch.object(cli.evidence_store_mod, "preflight", return_value=None),
            mock.patch.object(cli.evidence_store_mod, "store_files", self._fake_store_files),
            mock.patch.dict("os.environ", env or {}, clear=False),
        ]
        with contextlib.ExitStack() as stack:
            for patch in patches:
                stack.enter_context(patch)
            # A batch dispatch host exports KLT_SIM_BACKEND=batch, which routes a
            # `cp` manifest to the batch executor (#290); these tests pin the seam.
            os.environ.pop("KLT_SIM_BACKEND", None)
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
                rc = cli.main([str(self.testbench)] + argv)
        return rc, out.getvalue()



# --------------------------------------------------------------------------- #


def _without_wall_clock(record_text: str) -> str:
    """Drop the one line that is a wall clock, not a property of the run.

    `report.render` stamps `**Timestamp / author**` with the second the
    record was written, so two runs that straddle a second boundary differ
    there and nowhere else. Comparing around it is the point: what must be
    identical is everything the *executor* could have influenced.
    """
    return "\n".join(
        line
        for line in record_text.splitlines()
        if not line.startswith("- **Timestamp / author**:")
    )


class LocalExecutorUnchangedTests(unittest.TestCase):
    def test_default_and_explicit_local_produce_identical_records(self):
        with tempfile.TemporaryDirectory() as tmp:
            default = _Harness(Path(tmp) / "a")
            rc_default, _ = default.run([])
            explicit = _Harness(Path(tmp) / "b")
            rc_explicit, _ = explicit.run(["--executor", "local"])

            self.assertEqual(rc_default, 0)
            self.assertEqual(rc_explicit, rc_default)
            self.assertEqual(
                _without_wall_clock(default.record_path.read_text()),
                _without_wall_clock(explicit.record_path.read_text()),
            )
            # ...and the dropped line is genuinely the *only* difference the
            # two runs are allowed to have.
            for record in (default.record_path, explicit.record_path):
                self.assertIn("- **Timestamp / author**:", record.read_text())

    def test_local_record_carries_no_execution_segment_at_all(self):
        with tempfile.TemporaryDirectory() as tmp:
            h = _Harness(Path(tmp))
            rc, _ = h.run(["--executor", "local"])
            self.assertEqual(rc, 0)
            text = h.record_path.read_text()
            # A serial local run is what every pre-#146 record was minted by;
            # its shape must not have changed by so much as a word.
            self.assertNotIn("**Execution**", text)
            # (the fixture's own claim string mentions the word "executor",
            # so pin the rendered `executor: ` field, not the bare word)
            self.assertNotIn("executor: ", text)

    def test_local_path_never_passes_an_execute_keyword_to_run_point(self):
        with tempfile.TemporaryDirectory() as tmp:
            h = _Harness(Path(tmp))
            rc, _ = h.run([])
            self.assertEqual(rc, 0)
            self.assertTrue(h.run_point_kwargs)
            for kwargs in h.run_point_kwargs:
                self.assertNotIn("execute", kwargs)

    def test_local_runs_every_unit_through_ngspice_on_this_host(self):
        with tempfile.TemporaryDirectory() as tmp:
            h = _Harness(Path(tmp))
            rc, _ = h.run([])
            self.assertEqual(rc, 0)
            expected = [
                p.corner_id
                for p in corners.build_matrix(MANIFEST, make_resolved_pdk().process_corners)
            ]
            self.assertEqual(sorted(h.local_calls), sorted(expected))

    def test_the_retired_remote_executor_is_refused_not_run_locally(self):
        with tempfile.TemporaryDirectory() as tmp:
            # the flag: argparse no longer offers `remote` as a choice
            h = _Harness(Path(tmp) / "flag")
            with self.assertRaises(SystemExit) as cm:
                h.run(["--executor", "remote"])
            self.assertNotEqual(cm.exception.code, 0)
            self.assertEqual(h.local_calls, [])
            # the manifest key: refused with a message naming the retirement
            h = _Harness(Path(tmp) / "manifest", manifest=dict(MANIFEST, executor="remote"))
            rc, out = h.run([])
            self.assertEqual(rc, 1)
            self.assertIn("retired", out)
            self.assertEqual(h.local_calls, [])
            self.assertFalse(h.record_path.exists())

    def test_an_unknown_executor_name_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            manifest = dict(MANIFEST, executor="fleet")
            h = _Harness(Path(tmp), manifest=manifest)
            rc, out = h.run([])
            self.assertEqual(rc, 1)
            self.assertIn("unknown executor 'fleet'", out)


class LocalSplitRecordTests(unittest.TestCase):
    """Issue #870: a `cp` manifest with a `diagnostic` block run locally
    records where the re-runs ran. The execution note is the backend's own
    account of the invocations it ran, and both decks' files are evidence."""

    def test_a_local_record_says_the_point_ran_as_two_invocations(self):
        from harness import cpmeasure as cp_mod
        from test_execution import CP_MANIFEST as CP_DIAGNOSTIC_MANIFEST, cp_dump_texts, cp_spec

        def fake_local(unit, *, pdk, spiceinit):
            spec = cp_spec()
            unit.work_dir.mkdir(parents=True, exist_ok=True)
            for name, text in cp_dump_texts(spec, f"{unit.corner_id}-").items():
                (unit.work_dir / name).write_text(text)
            log = f"{cp_mod.COMPLETION_MARKER}\n"
            decks = [(unit.corner_id, unit.netlist_text),
                     *((unit.corner_id + d.suffix, d.netlist_text) for d in unit.extra_decks)]
            shards = []
            for deck_id, text in decks:
                (unit.work_dir / f"{deck_id}.spice").write_text(text)
                (unit.work_dir / f"{deck_id}.log").write_text(log)
                shards.append(executor_mod.NgspiceOutcome(
                    corner_id=deck_id, returncode=0, log_text=log,
                    log_path=unit.work_dir / f"{deck_id}.log",
                    spice_path=unit.work_dir / f"{deck_id}.spice",
                ))
            unit.log_path.write_text("\n".join(f"===== {o.corner_id} =====\n" + log for o in shards))
            return executor_mod.NgspiceOutcome(
                corner_id=unit.corner_id, returncode=0, log_text=unit.log_path.read_text(),
                log_path=unit.log_path, spice_path=unit.spice_path,
                shards=tuple(shards) if unit.extra_decks else (),
            )

        with tempfile.TemporaryDirectory() as tmp:
            h = _Harness(Path(tmp), manifest=CP_DIAGNOSTIC_MANIFEST)
            rc, out = h.run([], local=fake_local)
            self.assertEqual(rc, 0, out)
            text = h.record_path.read_text()
            stored = h.stored
        self.assertIn("- **Execution**:", text)
        for expected in ("executor: `local` (`ngspice -b` on this host, one process per deck)",
                         "Each of the 6 PVT point(s) ran as 2 ngspice invocation(s): "
                         "`<corner-id>.spice` (the operating point and every main-grid transient)",
                         "then `<corner-id>-diag.spice` (the finer-grid diagnostic re-runs alone",
                         "issue #870)"):
            self.assertIn(expected, text)
        self.assertNotIn("executor: `batch`", text)
        self.assertNotIn("shard", text)
        # both decks are evidence of the record
        self.assertIn("fake-exp/corners/" + RECORD_ID + "/tt_27c_1.80v-diag.spice",
                      [n.split("sim/")[1] for n in stored])
        self.assertIn("fake-exp/corners/" + RECORD_ID + "/tt_27c_1.80v-diag.log",
                      [n.split("sim/")[1] for n in stored])

class StoreFilesDelegationTests(unittest.TestCase):
    """#485: the store fake must reach the genuine writer, never itself.

    This module used to error 4 of its 10 tests when run on its own: the
    real writer was snapshotted at import time, the snapshot was taken
    while this suite's own `store_files` patch was live, and the fake then
    delegated to itself until the stack died. `run()` now captures the
    real writer *before* installing the patch; this test fails if that
    capture, or the delegation through it, ever regresses.
    """

    def test_the_fake_delegates_to_the_real_writer(self):
        with tempfile.TemporaryDirectory() as tmp:
            h = _Harness(Path(tmp))
            rc, _ = h.run([])
            self.assertEqual(rc, 0)
            self.assertTrue(h.stored)
            # the genuine writer really ran behind the fake: the manifest it
            # installs and the "Stored evidence" section it appends to the
            # record exist only if `store_files` itself executed
            manifest_path = cli.evidence_store_mod.manifest_path(
                h.root, h.slug, RECORD_ID
            )
            self.assertTrue(manifest_path.is_file())
            self.assertIn("## Stored evidence", h.record_path.read_text())
            # and what the fixture captured is the genuine writer, not what
            # a capture made under a live patch would bind: the fake itself
            self.assertIs(h._real_store_files, cli.evidence_store_mod.store_files)


# --------------------------------------------------------------------------- #
# batch route selection (issue #653): `ac` and bare plumbing manifests
# --------------------------------------------------------------------------- #


def campaign_manifest(slug: str) -> dict:
    return json.loads((SIM_DIR / slug / "testbench" / "tb.json").read_text())


class BatchRouteSelectionTests(unittest.TestCase):
    """Beside `cp` and transient `measure`, the deck-list route carries an
    `ac` manifest (auto-routed on a batch host like `cp` -- its decks are
    cheap, the property `measure` lacks) and a bare-analysis plumbing
    manifest (explicit only: "no analysis block" is not a positive
    identification of a deck the route knows how to carry)."""

    BATCH_HOST = {"KLT_SIM_BACKEND": "batch"}

    def test_ac_manifest_is_admitted_and_auto_routes_on_a_batch_host(self):
        ac = campaign_manifest("loop-ac")
        self.assertEqual(executor_mod.resolve_name("batch", ac, self.BATCH_HOST), "batch")
        self.assertEqual(executor_mod.resolve_name(None, ac, self.BATCH_HOST), "batch")
        self.assertEqual(executor_mod.resolve_name(None, ac, {}), "local")
        self.assertEqual(executor_mod.resolve_name("local", ac, self.BATCH_HOST), "local")

    def test_bare_plumbing_manifest_is_admitted_only_when_asked_for(self):
        bare = campaign_manifest("pll")
        self.assertEqual(executor_mod.resolve_name("batch", bare, self.BATCH_HOST), "batch")
        self.assertEqual(executor_mod.resolve_name(None, bare, self.BATCH_HOST), "local")

    def test_no_analysis_block_without_a_schematic_is_still_refused(self):
        for manifest in ({}, {"executor": "batch"}):
            with self.subTest(manifest=manifest):
                with self.assertRaises(executor_mod.ExecutorRefused):
                    executor_mod.resolve_name("batch", manifest, self.BATCH_HOST)

    def test_build_carries_the_ac_spec_and_flags_a_bare_deck(self):
        from harness import acmeasure as ac_mod
        from harness import cp_klt

        be = executor_mod.build("batch", pdk=make_resolved_pdk(), spiceinit=Path("x"),
                                jobs=2, manifest=campaign_manifest("loop-ac"))
        self.assertIsInstance(be, cp_klt.CpBatchBackend)
        self.assertEqual(be.spec, ac_mod.AcSpec.from_manifest(campaign_manifest("loop-ac")))
        self.assertFalse(be.plumbing)

        be = executor_mod.build("batch", pdk=make_resolved_pdk(), spiceinit=Path("x"),
                                jobs=2, manifest=campaign_manifest("pll"))
        self.assertIsInstance(be, cp_klt.CpBatchBackend)
        self.assertIsNone(be.spec)
        self.assertTrue(be.plumbing)


# --------------------------------------------------------------------------- #
# remote: success
# --------------------------------------------------------------------------- #



class BackendInterfaceTests(unittest.TestCase):
    """The seam is an ABC on purpose: a backend is one more subclass
    without any call site changing."""

    def test_the_shipped_backend_implements_the_abc_and_remote_is_gone(self):
        self.assertTrue(issubclass(executor_mod.LocalBackend, executor_mod.ExecutionBackend))
        self.assertFalse(hasattr(executor_mod, "RemoteBackend"))
        self.assertEqual(executor_mod.EXECUTORS, ("local", "batch"))

    def test_the_abc_cannot_be_instantiated_without_execute(self):
        with self.assertRaises(TypeError):
            executor_mod.ExecutionBackend()

    def test_a_third_backend_needs_only_execute(self):
        class BatchBackend(executor_mod.ExecutionBackend):
            name = "batch"

            def execute(self, unit):
                return executor_mod.NgspiceOutcome(
                    corner_id=unit.corner_id,
                    returncode=0,
                    log_text="",
                    log_path=unit.log_path,
                    spice_path=unit.spice_path,
                )

        backend = BatchBackend()
        self.assertIsNone(backend.stage([]))
        self.assertIsNone(backend.provenance())

    def test_build_rejects_an_unknown_backend_name(self):
        with self.assertRaises(ValueError):
            executor_mod.build("fleet", pdk=make_resolved_pdk(), spiceinit=Path("/x"), jobs=1, manifest={})


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
