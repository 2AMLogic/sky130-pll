#!/usr/bin/env python3
"""PDK-free tests for the `klt sim` decks[] batch route of the transient `measure`
campaigns (`sim/pll-lock`, `sim/loop-ripple`; issue #365).

The route is `harness/cp_klt.py`'s; these tests pin that a `measure` manifest is
accepted, submits its patched deck with the `<corner_id>-pointNNN.raw` dumps as
declared outputs, brings the dumps back beside the unit, and keeps the
no-local-fallback failure policy. `klt` is mocked.

    python3 -m unittest discover -s sim/tests -p 'test_measure_batch.py' -v
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

SIM_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SIM_DIR))
sys.path.insert(0, str(SIM_DIR / "tests"))

from harness import cp_klt as K  # noqa: E402
from harness import executor as executor_mod  # noqa: E402
from harness import measure as measure_mod  # noqa: E402
from test_cp_klt import ENV, PDK, FakeKlt, netlist  # noqa: E402

# The smoke manifest (sim/pll-lock-smoke, the one-deck fleet smoke of the
# route, issue #365) takes the same route as the campaigns it smoke-tests.
CAMPAIGNS = ("pll-lock", "loop-ripple", "pll-lock-smoke")


def manifest(name: str) -> dict:
    return json.loads((SIM_DIR / name / "testbench" / "tb.json").read_text())


class MeasureFakeKlt(FakeKlt):
    """FakeKlt for `measure` decks; like the real client, the report's
    `environment.remote` echoes the profile the request asked for."""

    def _dump(self, name):
        return "0 0\n1e-9 1\n"

    def __call__(self, cmd, capture_output=True, text=True, timeout=None):
        proc = super().__call__(cmd, capture_output, text, timeout)
        if cmd[1] != "--version":
            req_path = Path(cmd[2])
            profile = (json.loads(req_path.read_text()).get("batch") or {}).get("image_profile")
            if profile is not None:
                report = json.loads(proc.stdout)
                report["environment"]["remote"]["image_profile"] = profile
                proc.stdout = json.dumps(report)
        return proc


def units(root: Path, ids=("tt_27C_1.80V",)):
    return [executor_mod.NgspiceUnit(corner_id=c, netlist_text=netlist(), work_dir=root,
                                     completion_marker=measure_mod.COMPLETION_MARKER,
                                     timeout_s=4242) for c in ids]


def backend(root: Path, man: dict, klt):
    spiceinit = root / "spiceinit"
    spiceinit.write_text("set ngbehavior=hsa\n")
    environ = {"KLT_BATCH_PROVISION_SCRIPT": str(spiceinit), **ENV}
    return K.CpBatchBackend(pdk=PDK, spiceinit=spiceinit,
                            measure_spec=measure_mod.MeasureSpec.from_manifest(man), klt="klt",
                            runner=klt, log=lambda *_: None, sleep=lambda _s: None,
                            environ=environ)


class MeasureBatchTests(unittest.TestCase):
    def test_request_shape_and_dumps_returned_for_each_campaign(self):
        for name in CAMPAIGNS:
            man = manifest(name)
            spec = measure_mod.MeasureSpec.from_manifest(man)
            with self.subTest(campaign=name), tempfile.TemporaryDirectory() as d:
                root = Path(d)
                klt = MeasureFakeKlt(spec)
                ids = ("tt_27C_1.80V", "ss_125C_1.62V")
                be = backend(root, man, klt)
                be.stage(units(root, ids))
                (req, decks), = klt.requests
                self.assertEqual([x["id"] for x in req["decks"]], list(ids))
                for entry in req["decks"]:
                    want = measure_mod.waveform_names(spec, f"{entry['id']}-")
                    self.assertEqual(entry["outputs"], want)
                    self.assertEqual(entry["timeout_s"], 4242)
                    self.assertNotIn(LOCAL_PDK, decks[entry["id"]])
                    self.assertIn("$PDK_ROOT", decks[entry["id"]])
                    for out in want:  # returned beside the unit, where the reducer reads
                        self.assertTrue((root / out).is_file(), out)
                for field in ("netlist", "corners", "analysis", "measurements", "monte_carlo"):
                    self.assertNotIn(field, req)
                self.assertEqual(be.provenance()["job"]["job_id"], "job-1")

    def test_failed_submit_raises_and_never_runs_locally(self):
        man = manifest("pll-lock")
        spec = measure_mod.MeasureSpec.from_manifest(man)
        for mode in ("submit_failure", "capacity", "unsupported", "job_error"):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as d:
                root = Path(d)
                klt = MeasureFakeKlt(spec, mode=mode)
                be = backend(root, man, klt)
                be.capacity_retries = 1
                with self.assertRaises(K.CpBatchError):
                    be.stage(units(root))
                self.assertFalse(any("ngspice" in str(c[0]) for c in klt.calls))
                with self.assertRaises(K.CpBatchError):
                    be.execute(units(root)[0])

    def test_backend_without_any_spec_is_refused(self):
        with self.assertRaises(K.CpBatchError):
            K.CpBatchBackend(pdk=PDK, spiceinit=Path("x"))


class SelectionTests(unittest.TestCase):
    def test_batch_accepted_for_measure_manifests(self):
        for name in CAMPAIGNS:
            self.assertEqual(executor_mod.resolve_name("batch", manifest(name), ENV), "batch")

    def test_measure_manifest_does_not_auto_route(self):
        self.assertEqual(executor_mod.resolve_name(None, manifest("pll-lock"), ENV), "local")

    def test_non_cp_non_transient_manifest_still_refused(self):
        with self.assertRaisesRegex(executor_mod.ExecutorRefused, "transient `measure`"):
            executor_mod.resolve_name("batch", {"ac": {"x": 1}}, ENV)

    def test_build_batch_returns_the_backend_for_a_measure_manifest(self):
        be = executor_mod.build("batch", pdk=PDK, spiceinit=Path("x"), jobs=8,
                                manifest=manifest("loop-ripple"))
        self.assertIsInstance(be, K.CpBatchBackend)


class CeilingTests(unittest.TestCase):
    """The fleet kills a whole job at its profile's ceiling (`sim` 3600 s,
    `simlong` 7200 s) and recovers nothing, so the request states its pool
    width and profile explicitly rather than leaving them to a clamp."""

    LONG = "pll-lock-mc-negative-control"

    def stage(self, man, jobs):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            spec = measure_mod.MeasureSpec.from_manifest(man)
            klt = MeasureFakeKlt(spec)
            be = executor_mod.build("batch", pdk=PDK, spiceinit=root / "si", jobs=jobs,
                                    manifest=man, log=lambda *_: None)
            be.klt, be.runner, be._environ = "klt", klt, {
                "KLT_BATCH_PROVISION_SCRIPT": str(root / "si"), **ENV}
            (root / "si").write_text("set ngbehavior=hsa\n")
            be.stage(units(root, ("tt_27C_1.80V", "ss_125C_1.62V", "ff_27C_1.98V")))
            (req, _), = klt.requests
        return req, be

    def test_jobs_is_the_fleet_worker_pool_width(self):
        req, be = self.stage(manifest("pll-lock"), jobs=6)
        self.assertEqual(req["options"]["max_workers"], 6)
        self.assertEqual(be.max_workers, 6)
        self.assertEqual(be.provenance()["job"]["max_workers"], 6)
        self.assertEqual(be.provenance()["job"]["longest_deck_s"], 12.5)
        self.assertIn("6 deck(s) at a time", K.execution_note(be.provenance()))

    def test_default_profile_is_the_fleet_sim_ceiling(self):
        req, be = self.stage(manifest("pll-lock"), jobs=2)
        self.assertNotIn("image_profile", req["batch"])
        self.assertEqual(be.provenance()["job"]["image_profile"], "sim")
        self.assertIn("fleet image profile `sim` (whole-job ceiling 3600 s)",
                      K.execution_note(be.provenance()))

    def test_manifest_profile_is_sent_and_echoed_in_the_record_note(self):
        req, be = self.stage(manifest(self.LONG), jobs=6)
        self.assertEqual(req["batch"]["image_profile"], "simlong")
        self.assertEqual(req["batch"]["runner_version_check"], "warn")
        self.assertEqual(be.provenance()["job"]["image_profile"], "simlong")
        self.assertIn("fleet image profile `simlong` (whole-job ceiling 7200 s)",
                      K.execution_note(be.provenance()))

    def test_long_deck_campaign_opts_into_simlong(self):
        self.assertEqual(manifest(self.LONG)["batch_image_profile"], "simlong")

    def test_unknown_profile_is_refused_before_any_submit(self):
        with self.assertRaisesRegex(executor_mod.ExecutorRefused, "batch_image_profile"):
            executor_mod.build("batch", pdk=PDK, spiceinit=Path("x"), jobs=1,
                               manifest={**manifest("pll-lock"), "batch_image_profile": "simlonger"})


LOCAL_PDK = str(PDK.pdk_root)

if __name__ == "__main__":
    unittest.main()
