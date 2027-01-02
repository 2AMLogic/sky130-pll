#!/usr/bin/env python3
"""PDK-free tests for the `klt sim` decks[] batch route of the transient `measure`
campaigns (`sim/pll-lock`, `sim/loop-ripple`; issue #365), including their
45-point `simxlong` grids of one job per point (issue #897), and of DR-008's
buffered-CLK campaigns (`sim/clk-output`, `sim/vco-buffered`, the loaded
`pll-lock` runs; issue #761).

The route is `harness/cp_klt.py`'s; these tests pin that a `measure` manifest is
accepted, submits its patched deck with the `<corner_id>-pointNNN.raw` dumps as
declared outputs, brings the dumps back beside the unit, and keeps the
no-local-fallback failure policy. `klt` is mocked.

    python3 -m unittest discover -s sim/tests -p 'test_measure_batch.py' -v
"""

from __future__ import annotations

import functools
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SIM_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SIM_DIR))
sys.path.insert(0, str(SIM_DIR / "tests"))

import test_execution  # noqa: E402
from harness import checkpoint as checkpoint_mod  # noqa: E402
from harness import cli  # noqa: E402
from harness import cp_klt as K  # noqa: E402
from harness import corners as corners_mod  # noqa: E402
from harness import evidence_store  # noqa: E402
from harness import executor as executor_mod  # noqa: E402
from harness import measure as measure_mod  # noqa: E402
from harness import runner as runner_mod  # noqa: E402
from test_cp_klt import ENV, PDK, TB, FakeKlt, netlist  # noqa: E402
from test_execution import RECORD_ID, _Harness, _ok_run_point, record_table_rows  # noqa: E402
from test_measure import square_wave  # noqa: E402

# The smoke manifest (sim/pll-lock-smoke, the one-deck fleet smoke of the
# route, issue #365) takes the same route as the campaigns it smoke-tests.
CAMPAIGNS = ("pll-lock", "loop-ripple", "pll-lock-smoke")


def manifest(name: str) -> dict:
    return json.loads((SIM_DIR / name / "testbench" / "tb.json").read_text())


def gridable(name: str) -> dict:
    """The manifest without its fleet profile, for tests of multi-point job
    mechanics: under `simxlong` each point is a job of its own."""
    man = manifest(name)
    man.pop("batch_image_profile", None)
    return man


class MeasureFakeKlt(FakeKlt):
    """FakeKlt for `measure` decks; like the real client, the report's
    `environment.remote` echoes the profile the request asked for. `ceiling`
    (a `(max_job_seconds, max_job_seconds_source)` pair) makes the report
    carry a `job_ceiling` assessment the way the real client's does; without
    it the report carries none. `pool` is the worker-pool width the fleet
    worker reports it ran the deck list on (`environment.max_workers`); `None`
    leaves the field out, the shape of a report that does not say.
    `diagnostic` is the fleet's `environment.remote.pool_diagnostic`."""

    def __init__(self, spec, mode=None, ceiling=None, pool=None, diagnostic=None,
                 profiles=("sim", "simlong", "simxlong"), reports_profile=True):
        super().__init__(spec, mode)
        self.ceiling = ceiling
        self.pool = pool
        self.diagnostic = diagnostic
        self.profiles = profiles  # None models an old client that ignores the selector.
        self.reports_profile = reports_profile

    def _dump(self, name):
        return "0 0\n1e-9 1\n"

    def __call__(self, cmd, capture_output=True, text=True, timeout=None):
        if "--dry-run" in cmd:
            self.calls.append(cmd)
            profile = json.loads(Path(cmd[2]).read_text())["batch"]["image_profile"]
            if self.profiles is not None and profile not in self.profiles:
                error = {"error": {"code": "batch_image_profile_invalid", "command": "sim"}}
                return subprocess.CompletedProcess(cmd, 1, stdout="", stderr=json.dumps(error))
            plan = {"mode": "decks", "backend": "batch", "dry_run": True, "status": "valid"}
            if self.reports_profile:
                plan["job_ceiling"] = {"image_profile": profile if self.profiles else "sim"}
            return subprocess.CompletedProcess(cmd, 0, stdout=json.dumps(plan), stderr="")
        proc = super().__call__(cmd, capture_output, text, timeout)
        if cmd[1] != "--version" and proc.returncode == 0:
            req_path = Path(cmd[2])
            profile = (json.loads(req_path.read_text()).get("batch") or {}).get("image_profile")
            report = json.loads(proc.stdout)
            env = report.get("environment") or {}
            remote = env.get("remote")
            if self.pool is not None:
                env["max_workers"] = self.pool
            if remote is not None:
                if "--attach" in cmd:  # the report is the named job's
                    remote["job_id"] = cmd[cmd.index("--attach") + 1]
                if profile is not None:
                    remote["image_profile"] = profile if self.profiles is not None else "sim"
                if self.ceiling is not None:
                    seconds, source = self.ceiling
                    remote["job_ceiling"] = {
                        "max_job_seconds": seconds, "max_job_seconds_source": source}
                if self.diagnostic is not None:
                    remote["pool_diagnostic"] = self.diagnostic
            if remote is not None or self.pool is not None:
                proc.stdout = json.dumps(report)
        return proc


def units(root: Path, ids=("tt_27C_1.80V",), timeout_s=4242):
    return [executor_mod.NgspiceUnit(corner_id=c, netlist_text=netlist(), work_dir=root,
                                     completion_marker=measure_mod.COMPLETION_MARKER,
                                     timeout_s=timeout_s) for c in ids]


def backend(root: Path, man: dict, klt, attach: str | None = None):
    spiceinit = root / "spiceinit"
    spiceinit.write_text("set ngbehavior=hsa\n")
    environ = {"KLT_BATCH_PROVISION_SCRIPT": str(spiceinit), **ENV}
    return K.CpBatchBackend(pdk=PDK, spiceinit=spiceinit,
                            measure_spec=measure_mod.MeasureSpec.from_manifest(man), klt="klt",
                            runner=klt, log=lambda *_: None, sleep=lambda _s: None,
                            environ=environ, attach_job_id=attach,
                            image_profile=executor_mod.batch_image_profile(man))


class MeasureBatchTests(unittest.TestCase):
    def test_request_shape_and_dumps_returned_for_each_campaign(self):
        for name in CAMPAIGNS:
            man = gridable(name)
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

    def test_distinct_requests_survive_restore_when_the_fleet_omits_job_ids(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            man = gridable("pll-lock")
            fleet = MeasureFakeKlt(measure_mod.MeasureSpec.from_manifest(man))
            be = backend(root, man, fleet)
            submit = be._submit

            def report_without_id(*args):
                report = submit(*args)
                del report["environment"]["remote"]["job_id"]
                return report

            ids = ("tt_27C_1.80V", "ss_125C_1.62V", "ff_27C_1.98V")
            with mock.patch.object(be, "_submit", report_without_id):
                be.stage(units(root, ids))
                be.stage(units(root, ids[-1:]))
            resumed = backend(root, man, fleet)
            resumed.restore_jobs({corner: be.job_for(corner) for corner in ids})
            job = resumed.provenance()["job"]
            self.assertEqual((job["job_count"], job["deck_count"]), (2, 4))
            self.assertEqual(job["job_ids"], [])
            self.assertEqual([j["spiceinit_pin"] for j in job["by_job"]], ["set num_threads=1", None])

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


class AttachTests(unittest.TestCase):
    """`run_corners.py --attach <job-id>` (issue #859): collect the fleet job an
    earlier driver submitted -- its client died, or the fleet wrote it off while
    its instance kept running -- instead of paying for a second run of the same
    decks. `klt sim --attach` launches nothing; the harness must ask it to, and
    must not wrap that in the capacity wait a submit carries."""

    JOB = "klt-sim-952967ff58a8"

    def test_recovery_uses_the_staged_receipt_and_json_job_status(self):
        guide = (SIM_DIR / "harness" / "README.md").read_text()
        receipt = "$point/out/batch-receipt.json"
        example = next((block for block in guide.split("```") if receipt in block), "")
        self.assertIn(".job_id", example)
        self.assertIn(f"point={K.BATCH_DIR}/{PointJobTests.TT}", example)
        self.assertIn(f'klt sim "$point/{K.REQUEST_NAME}" --backend batch '
                      '--job-status "$job_id" --format json', example)
        self.assertNotIn("--find-completed", example)  # unsupported for decks[] even with one point

    def test_attach_preserves_the_file_warning_in_the_documented_report(self):
        man = manifest("pll-lock")
        klt = MeasureFakeKlt(measure_mod.MeasureSpec.from_manifest(man))
        warning = {"severity": "warning", "code": "attach_files_not_compared"}

        def with_warning(cmd, **kwargs):
            proc = klt(cmd, **kwargs)
            if "--attach" in cmd:
                report = json.loads(proc.stdout)
                report["units"][0]["diagnostics"].append(warning)
                proc.stdout = json.dumps(report)
            return proc

        path = f"{K.BATCH_DIR}/report.json"
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            backend(root, gridable("pll-lock"), with_warning, attach=self.JOB).stage(units(root))
            saved = json.loads((root / path).read_text())
            self.assertIn(warning, saved["units"][0]["diagnostics"])
        # A point's own job is attributed to it, so there the warning is fatal
        # unless the attempt was staged by the submit (PointJobTests).
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            be = backend(root, man, with_warning, attach=self.JOB)
            with self.assertRaisesRegex(K.CpBatchError, warning["code"]):
                be.stage(units(root))
            self.assertIsNone(be.job_for("tt_27C_1.80V"))
            saved = json.loads((root / K.BATCH_DIR / "tt_27C_1.80V" / "report.json").read_text())
            self.assertIn(warning, saved["units"][0]["diagnostics"])
        # Inspect the option before argparse wraps paths to the terminal width.
        attach = next(a for a in cli.build_parser()._actions if "--attach" in a.option_strings)
        guide = (SIM_DIR / "harness" / "README.md").read_text()
        for token in (path, warning["code"], "attach_request_mismatch"):
            self.assertIn(token, attach.help)
            self.assertIn(token, guide)

    def test_attach_collects_the_named_job_once_and_submits_nothing(self):
        man = gridable("pll-lock")
        spec = measure_mod.MeasureSpec.from_manifest(man)
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            klt = MeasureFakeKlt(spec)
            ids = ("tt_27C_1.80V", "ss_125C_1.62V")
            be = backend(root, man, klt, attach=self.JOB)
            be.capacity_retries = 5
            be.stage(units(root, ids))
            cmd, = klt.sim_calls()
            self.assertEqual(cmd[cmd.index("--attach") + 1], self.JOB)
            self.assertEqual(cmd[cmd.index("--backend") + 1], "batch")
            # klt refuses the two flags together: attach has nothing to wait for.
            self.assertNotIn("--wait-for-capacity", cmd)
            # The same request as a submit (deck ids, outputs), and the same
            # dumps returned beside each unit for the unchanged reducer.
            (req, _decks), = klt.requests
            self.assertEqual([x["id"] for x in req["decks"]], list(ids))
            for entry in req["decks"]:
                for out in measure_mod.waveform_names(spec, f"{entry['id']}-"):
                    self.assertTrue((root / out).is_file(), out)
            # The record says which job it collected and that it submitted nothing.
            job = be.provenance()["job"]
            self.assertEqual((job["job_id"], job["attach_job_id"]), (self.JOB, self.JOB))
            note = K.execution_note(be.provenance())
            self.assertIn(f"Collected with `--attach {self.JOB}`: this run submitted nothing", note)
            self.assertIn(f"job_id: `{self.JOB}`", note)

    def test_a_failed_attach_raises_once_without_retry_or_local_fallback(self):
        man = manifest("pll-lock")
        spec = measure_mod.MeasureSpec.from_manifest(man)
        for mode in ("submit_failure", "capacity", "unsupported", "job_error"):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as d:
                root = Path(d)
                klt = MeasureFakeKlt(spec, mode=mode)
                be = backend(root, man, klt, attach=self.JOB)
                be.capacity_retries = 5
                with self.assertRaises(K.CpBatchError):
                    be.stage(units(root))
                # A capacity marker on an attach is not a refusal to wait out:
                # nothing was staged for a retry to resubmit.
                self.assertEqual(len(klt.sim_calls()), 1)
                self.assertFalse(any("ngspice" in str(c[0]) for c in klt.calls))
                with self.assertRaises(K.CpBatchError):
                    be.execute(units(root)[0])

    def test_an_omitted_or_blank_job_id_keeps_the_submit_route(self):
        man = manifest("pll-lock")
        spec = measure_mod.MeasureSpec.from_manifest(man)
        for attach in (None, "", "  "):
            with self.subTest(attach=attach), tempfile.TemporaryDirectory() as d:
                root = Path(d)
                klt = MeasureFakeKlt(spec)
                be = backend(root, man, klt, attach=attach)
                be.stage(units(root))
                plan, cmd = klt.sim_calls()
                self.assertIn("--dry-run", plan)
                self.assertNotIn("--attach", cmd)
                self.assertEqual(cmd[cmd.index("--wait-for-capacity") + 1], "600")
                self.assertNotIn("attach_job_id", be.provenance()["job"])
                self.assertNotIn("--attach", K.execution_note(be.provenance()))

    def test_build_passes_attach_to_an_unsharded_backend_and_refuses_it_for_cp(self):
        man = manifest("pll-lock")
        spiceinit = Path("spiceinit")
        be = executor_mod.build("batch", pdk=PDK, spiceinit=spiceinit, jobs=2, manifest=man,
                                log=lambda *_: None, attach_job_id=self.JOB)
        self.assertEqual(be.attach_job_id, self.JOB)
        cp_man = json.loads((SIM_DIR / "pfd-cp" / "testbench" / "tb.json").read_text())
        with self.assertRaises(executor_mod.ExecutorRefused) as caught:
            executor_mod.build("batch", pdk=PDK, spiceinit=spiceinit, jobs=2, manifest=cp_man,
                               log=lambda *_: None, attach_job_id=self.JOB)
        self.assertIn("one job per PVT point", str(caught.exception))

    def test_the_cli_refuses_attach_on_the_local_route_before_anything_runs(self):
        with tempfile.TemporaryDirectory() as d:
            h = _Harness(Path(d))
            seen = []

            def run_point(*args, **kwargs):
                seen.append(args)
                return _ok_run_point(*args, **kwargs)

            rc, out = h.run(["--attach", self.JOB], run_point)
            self.assertEqual(rc, 1)
            self.assertIn("--attach needs --executor batch", out)
            self.assertEqual(seen, [])
            self.assertFalse(h.record_path.exists())


class SelectionTests(unittest.TestCase):
    def test_batch_accepted_for_measure_manifests(self):
        for name in CAMPAIGNS:
            self.assertEqual(executor_mod.resolve_name("batch", manifest(name), ENV), "batch")

    def test_measure_manifest_does_not_auto_route(self):
        self.assertEqual(executor_mod.resolve_name(None, manifest("pll-lock"), ENV), "local")

    def test_a_manifest_with_no_analysis_block_is_still_refused(self):
        # `ac` and bare plumbing manifests joined the route in #653. What
        # stays refused is a manifest with no analysis block that is not a
        # PVT-runner manifest (`schematic`): the Fmax driver owns its route.
        for manifest in ({}, {"search": {}, "moduli": [], "criterion": {}}):
            with self.subTest(manifest=manifest):
                with self.assertRaises(executor_mod.ExecutorRefused):
                    executor_mod.resolve_name("batch", manifest, ENV)

    def test_build_batch_returns_the_backend_for_a_measure_manifest(self):
        be = executor_mod.build("batch", pdk=PDK, spiceinit=Path("x"), jobs=8,
                                manifest=manifest("loop-ripple"))
        self.assertIsInstance(be, K.CpBatchBackend)


class BufferedClkFakeKlt(MeasureFakeKlt):
    """MeasureFakeKlt handing back one caller-supplied `wrdata` dump for every
    waveform a deck declares, so the unchanged reducer can be run over what
    "came back" from the fleet."""

    def __init__(self, spec, dump: str):
        super().__init__(spec)
        self.dump = dump

    def _dump(self, name):
        return self.dump


class MeasureBatchResumeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        man = dict(manifest("clk-output"), process_corners=["tt", "ss"],
                   temps_c=[27], supply_tolerance=0.0)
        self.harness = _Harness(Path(tmp.name), manifest=man)
        spec = measure_mod.MeasureSpec.from_manifest(man)
        times, values = square_wave(
            freq_hz=250e6, duration_s=spec.tran_stop_s,
            step_s=measure_mod.parse_spice_time(spec.tran_step),
        )
        dump = "".join(f"{t:.9e} {v:.9e}\n" for t, v in zip(times, values))
        self.fleet = BufferedClkFakeKlt(spec, dump)

    def run_campaign(self, *args):
        batch = functools.partial(K.CpBatchBackend, klt="klt", runner=self.fleet,
                                  environ={"KLT_BATCH_PROVISION_SCRIPT": __file__})
        with mock.patch.object(K, "CpBatchBackend", batch):
            return self.harness.run(["--executor", "batch", "--jobs", "8", "--no-stage", *args],
                                    runner_mod.run_point, netlist=TB)

    def test_publication_only_resume_reports_the_shared_job_once(self):
        with mock.patch.object(self.harness, "fake_store_files",
                               side_effect=evidence_store.StoreError("broker unavailable")) as store:
            rc, output = self.run_campaign()
        self.assertEqual(rc, 1, output)
        self.assertIn("broker unavailable", output)
        first_render = store.call_args.kwargs["summary_text"]

        with mock.patch.object(K, "SHARD_SPICEINIT_PIN", "set num_threads=2"):
            rc, output = self.run_campaign("--resume", RECORD_ID)
        self.assertEqual(rc, 0, output)
        self.assertEqual(len(self.fleet.requests), 1)
        for record in (self.harness.record_path.read_text(), first_render):
            note = next(line for line in record.splitlines() if line.startswith("- **Execution**"))
            self.assertIn("2 deck(s) in one job", note)
            self.assertEqual(note.count("`job-1`"), 1)
            self.assertIn("The shipped `.spiceinit` appends `set num_threads=1` for each deck.", note)
            self.assertIn("s, ngspice", note)
            self.assertNotIn("oversubscribe", note)

    def test_partial_resume_reports_each_jobs_decks_and_thread_setting(self):
        save = checkpoint_mod.Checkpoint.record

        def interrupt_before_second_save(checkpoint, *args, **kwargs):
            if checkpoint.results:
                raise KeyboardInterrupt
            save(checkpoint, *args, **kwargs)

        with mock.patch.object(checkpoint_mod.Checkpoint, "record", interrupt_before_second_save):
            with self.assertRaises(KeyboardInterrupt):
                self.run_campaign()
        header, done = checkpoint_mod.load(self.harness.checkpoint_path)
        (saved_id,) = done
        rc, output = self.run_campaign("--resume", RECORD_ID)
        self.assertEqual(rc, 0, output)
        first, second = [req["decks"] for req, _ in self.fleet.requests]
        (rerun,) = second
        self.assertEqual({d["id"] for d in first} - {saved_id}, {rerun["id"]})
        self.assertEqual(header["jobs"][saved_id]["job_id"], "job-1")
        self.assertEqual(header["jobs"][saved_id]["spiceinit_pin"], "set num_threads=1")

        note = next(line for line in self.harness.record_path.read_text().splitlines()
                    if line.startswith("- **Execution**"))
        self.assertIn("2 points from 3 deck submissions across 2 jobs", note)
        pinned, unpinned = note.split("Job `job-2`")
        self.assertIn("Job `job-1`", pinned)
        self.assertIn(f"`{saved_id}`", pinned)
        self.assertIn("set num_threads=1", pinned)
        self.assertIn(f"`{rerun['id']}`", unpinned)
        self.assertIn("repository `.spiceinit` without an added thread pin", unpinned)
        self.assertNotIn("set num_threads", unpinned)

    def test_resume_from_a_checkpoint_predating_batch_job_details(self):
        # Older unsharded campaigns saved results with no per-unit job at all.
        with mock.patch.object(K.CpBatchBackend, "job_for", return_value=None), \
             mock.patch.object(self.harness, "fake_store_files",
                               side_effect=evidence_store.StoreError("broker unavailable")):
            rc, output = self.run_campaign()
        self.assertEqual(rc, 1, output)
        self.assertIn("broker unavailable", output)
        rc, output = self.run_campaign("--resume", RECORD_ID)
        self.assertEqual(rc, 0, output)
        self.assertEqual(len(self.fleet.requests), 1)
        record = self.harness.record_path.read_text()
        self.assertIn("no batch job details for 2 restored result(s)", record)
        self.assertNotIn("job_id:", record)
        self.assertNotIn("set num_threads", record)


class PointFleet(MeasureFakeKlt):
    """A fleet that remembers its jobs, for the one-job-per-point route. Like
    the real client it writes `batch-receipt.json` before the launch, and
    `--attach` compares the local decks with the submitted ones. `plan` maps a
    corner id to what happens to its next submits, in order: `timeout`,
    `capacity`, `poll_timeout`, `cancelled` or `driver_dies`; otherwise a job
    succeeds. `reported_id` maps a job to the id its report carries (`None`
    omits it), `receipts` is whether klt leaves one, and `uncompared` adds
    klt's warning that an attach's files were not compared."""

    def __init__(self, spec, plan=None, **kwargs):
        super().__init__(spec, **kwargs)
        self.plan = {corner: list(events) for corner, events in (plan or {}).items()}
        self.jobs = {}  # job id -> (corner id, submitted request, submitted deck)
        self.attached = []
        self.reported_id = lambda job: job
        self.receipts = True
        self.uncompared = False

    def _dump(self, name):
        return name  # tells the reducer's caller whose dump it read

    def launched(self):
        return [corner for corner, _req, _deck in self.jobs.values()]

    def _report(self, cmd, job, **kwargs):
        proc = super().__call__(cmd, **kwargs)
        report = json.loads(proc.stdout)
        report["environment"]["remote"]["job_id"] = self.reported_id(job)
        if self.reported_id(job) is None:
            del report["environment"]["remote"]["job_id"]
        if self.uncompared and "--attach" in cmd:
            report["units"][0]["diagnostics"].append(
                {"severity": "warning", "code": "attach_files_not_compared"})
        proc.stdout = json.dumps(report)
        return proc

    def _no_result(self, cmd, job, code, state):
        corner = self.jobs[job][0]
        report = {"mode": "decks", "status": "error", "environment": {"remote": {
            "job_id": job, "state": state}}, "units": [{
                "id": corner, "status": "error", "exit_code": None, "timed_out": False,
                "outputs": [], "missing_outputs": [],
                "diagnostics": [{"code": code, "message": f"batch job {job}: {state}"}]}]}
        return subprocess.CompletedProcess(cmd, 4, stdout=json.dumps(report), stderr="")

    def __call__(self, cmd, **kwargs):
        if cmd[1] == "--version" or "--dry-run" in cmd:
            return super().__call__(cmd, **kwargs)
        request = Path(cmd[2])
        req = json.loads(request.read_text())
        (entry,) = req["decks"]
        corner, deck = entry["id"], (request.parent / entry["deck"]).read_text()
        if "--attach" in cmd:
            job = cmd[cmd.index("--attach") + 1]
            self.attached.append(job)
            if self.jobs.get(job) != (corner, req, deck):
                error = {"error": {"code": "attach_request_mismatch", "message": f"not {job}'s decks"}}
                return subprocess.CompletedProcess(cmd, 1, stdout=json.dumps(error), stderr="")
            return self._report(cmd, job, **kwargs)
        events = self.plan.get(corner)
        event = events.pop(0) if events else None
        job = f"job-{len(self.jobs) + 1}"
        receipt = request.parent / "out" / "batch-receipt.json"
        receipt.parent.mkdir(exist_ok=True)
        if self.receipts:
            receipt.write_text(json.dumps({"job_id": job, "launch_state": "launched"}))
        if event == "capacity":
            receipt.write_text(json.dumps({"job_id": "job-refused", "launch_state": "submitted"}))
            return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="batch_no_capacity: no capacity in any")
        self.jobs[job] = (corner, req, deck)
        if event == "driver_dies":
            raise KeyboardInterrupt
        if event == "timeout":
            return self._no_result(cmd, job, "batch_job_timeout", "timeout")
        if event == "poll_timeout":
            return self._no_result(cmd, job, "batch_poll_timeout", "running")
        if event == "cancelled":
            proc = self._no_result(cmd, job, "batch_job_cancelled", "cancelled")
            # The submit had waited for capacity first, as in #892's seventh attempt.
            proc.stderr = "klt: waiting for capacity (last refusal: batch_no_capacity)\n"
            return proc
        return self._report(cmd, job, **kwargs)


class PointJobTests(unittest.TestCase):
    """`simxlong` campaigns through the normal CLI: one fleet job per PVT point
    and one resumable record (issue #897). The manifests are the committed ones.
    Only the 5,000,001-sample dump parser is replaced, by a sparse trace over the
    whole 100 us window; the judge and the measurement reducer are the harness's
    own, and every point is measured."""

    PAIR = ("--corners", "tt,ss", "--temps", "27", "--supply-tol", "0", "--subset-reason", "test")
    ONE = ("--corners", "tt", "--temps", "27", "--supply-tol", "0", "--subset-reason", "test")
    TT, SS = "tt_27c_1.80v", "ss_27c_1.80v"

    def campaign(self, name="pll-lock", plan=None, **fleet):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        man = manifest(name)
        self.spec = measure_mod.MeasureSpec.from_manifest(man)
        self.harness = _Harness(Path(tmp.name), manifest=man)
        self.fleet = PointFleet(self.spec, plan, **fleet)
        self.netlist = TB.replace("V1 VDD", "V1 VSUP") if name == "loop-ripple" else TB
        self.reduced = []
        self.stage_dir = self.harness.checkpoint_path.parent / K.BATCH_DIR

    def run_cli(self, *args, executor=("--executor", "batch")):
        batch = functools.partial(K.CpBatchBackend, klt="klt", runner=self.fleet, capacity_retries=0,
                                  environ={"KLT_BATCH_PROVISION_SCRIPT": __file__})
        # The 250 MHz clock starts 1 us before the end: a full-span trace of 250
        # cycles and not 25,000, which the reducer takes seconds over.
        times = [0.0] + [99e-6 + i * 0.5e-9 for i in range(2001)]
        clk = [(0.0, 0.0, 0.9, 1.8, 1.8, 1.8, 0.9, 0.0)[i % 8] for i in range(2001)]

        def parse(text, n_columns, **_kwargs):
            self.reduced.append(text)
            # A ripple of its own per dump, so a restored value is that point's.
            pp = 1e-3 * (1 + sum(text.encode()) % 97)
            other = [1.8 + pp * (i % 2) for i in range(len(times))]
            return times, [[0.0, *clk]] + [other] * (n_columns - 1)

        pdk = functools.partial(test_execution.make_resolved_pdk,
                                process_corners=("tt", "ff", "ss", "sf", "fs"))
        with mock.patch.object(K, "CpBatchBackend", batch), \
             mock.patch.object(test_execution, "make_resolved_pdk", pdk), \
             mock.patch.object(measure_mod, "parse_linearized_wrdata", parse):
            return self.harness.run([*executor, "--no-stage", *args],
                                    runner_mod.run_point, netlist=self.netlist)

    def saved_jobs(self):
        header, results = checkpoint_mod.load(self.harness.checkpoint_path)
        self.assertEqual(header["jobs"].keys(), results.keys())
        return {corner: job["job_id"] for corner, job in header["jobs"].items()}

    def rows(self):
        return record_table_rows(self.harness.record_path.read_text())

    def edit_checkpoint(self, edit):
        """Rewrite the checkpoint, e.g. to what an earlier revision wrote."""
        doc = json.loads(self.harness.checkpoint_path.read_text())
        edit(doc)
        self.harness.checkpoint_path.write_text(json.dumps(doc))

    def noted_jobs(self):
        """{corner id: job id} as the record's Execution bullet states it."""
        note = next(line for line in self.harness.record_path.read_text().splitlines()
                    if line.startswith("- **Execution**"))
        pairs = re.findall(r"Job `([^`]+)` supplied `([^`]+)` \(1 deck", note)
        self.assertEqual(len(pairs), len({corner for _job, corner in pairs}))
        return {corner: job for job, corner in pairs}

    def test_the_default_grid_runs_as_one_unsplit_deck_per_job(self):
        for name in ("pll-lock", "loop-ripple"):
            with self.subTest(campaign=name):
                self.campaign(name)
                points = [p.corner_id for p in corners_mod.build_matrix(
                    manifest(name), ("tt", "ff", "ss", "sf", "fs"))]
                self.assertEqual(len(points), 45)
                rc, out = self.run_cli("--jobs", "8")
                self.assertEqual(rc, 0, out)
                self.assertIn("45/45 points passed", out)
                rows = self.rows()
                self.assertEqual(len(rows), 45)
                for row in rows:
                    self.assertIn("post-lock f_out 250 MHz", row)
                    self.assertEqual("v(VDD) ripple" in row, name == "loop-ripple")
                self.assertEqual(self.fleet.launched(), points)
                for corner, req, deck in self.fleet.jobs.values():
                    self.assertEqual(req["batch"]["image_profile"], "simxlong")
                    self.assertEqual(req["options"]["max_workers"], 1)
                    self.assertEqual(len(re.findall(r"(?m)^\s*tran ", deck)), 1)
                    self.assertRegex(deck, r"(?m)^\s*tran 20p 100u ")
                # Every submit was preceded by a dry run that confirmed the profile.
                self.assertEqual(["--dry-run" in c for c in self.fleet.sim_calls()], [True, False] * 45)
                # Each point's own dump reached the reducer, once.
                self.assertEqual(self.reduced, [f"{p}-point000.raw" for p in points])
                self.assertEqual(self.noted_jobs(), {c: j for j, (c, _r, _d) in self.fleet.jobs.items()})
                self.assertNotIn("Concurrent execution", self.harness.record_path.read_text())
                for job, (corner, req, _deck) in self.fleet.jobs.items():
                    bdir = self.stage_dir / corner
                    self.assertEqual(json.loads((bdir / K.REQUEST_NAME).read_text()), req)
                    self.assertEqual(K._staged_job_id(bdir), job)
                    self.assertFalse((bdir / "out").exists())

    def test_a_fleet_timeout_stops_the_run_and_a_resume_reruns_only_what_is_missing(self):
        self.campaign(plan={self.SS: ["timeout"]})
        rc, out = self.run_cli(*self.PAIR)
        self.assertEqual(rc, 1)
        self.assertIn("batch submit failed", out)
        self.assertIn("batch_job_timeout", out)
        self.assertFalse(self.harness.record_path.exists())
        self.assertEqual(self.saved_jobs(), {self.TT: "job-1"})  # the timed-out point has no result
        self.assertEqual(self.reduced, [f"{self.TT}-point000.raw"])
        kept = {p: p.read_bytes() for p in self.stage_dir.rglob("*") if p.is_file()}

        rc, out = self.run_cli(*self.PAIR, "--resume", RECORD_ID)
        self.assertTrue(self.harness.record_path.is_file(), out)
        self.assertEqual(self.fleet.launched(), [self.TT, self.SS, self.SS])
        self.assertEqual(self.noted_jobs(), {self.TT: "job-1", self.SS: "job-3"})
        for path, content in kept.items():  # no evidence of an earlier job changed
            if "out" not in path.parts:
                self.assertEqual(path.read_bytes(), content)
        ended = self.stage_dir / f"{self.SS}.attempt-1"
        self.assertEqual(K._staged_job_id(ended), "job-2")
        self.assertEqual(K._staged_job_id(self.stage_dir / self.SS), "job-3")

    def test_an_outstanding_job_blocks_a_resume_until_it_is_attached(self):
        for event in ("driver_dies", "poll_timeout", "cancelled"):
            with self.subTest(event=event):
                self.campaign(plan={self.TT: [event]})
                if event == "driver_dies":
                    with self.assertRaises(KeyboardInterrupt):
                        self.run_cli(*self.PAIR)
                else:
                    self.assertEqual(self.run_cli(*self.PAIR)[0], 1)
                resume = (*self.PAIR, "--resume", RECORD_ID)
                rc, out = self.run_cli(*resume)
                self.assertEqual(rc, 1)
                self.assertIn("--attach job-1", out)
                # Two pending points, and no staged attempt names this job.
                rc, out = self.run_cli(*resume, "--attach", "job-9")
                self.assertEqual(rc, 1)
                self.assertIn("batch attach refused", out)
                self.assertEqual(self.fleet.attached, [])

                rc, out = self.run_cli(*resume, "--attach", "job-1")
                self.assertEqual(rc, 1)
                self.assertIn("collected job job-1; 1/2 points remain", out)
                self.assertFalse(self.harness.record_path.exists())
                self.assertEqual(self.saved_jobs(), {self.TT: "job-1"})
                self.assertEqual(self.fleet.launched(), [self.TT])  # attach launched nothing

                rc, out = self.run_cli(*resume, "--attach", "job-1")
                self.assertIn(f"already supplied the checkpointed point {self.TT}", out)
                self.assertEqual(self.fleet.launched(), [self.TT])

                rc, out = self.run_cli(*resume)
                self.assertTrue(self.harness.record_path.is_file(), out)
                self.assertEqual(self.fleet.launched(), [self.TT, self.SS])
                self.assertEqual(self.noted_jobs(), {self.TT: "job-1", self.SS: "job-2"})
                self.assertIn("Collected with `--attach job-1`", self.harness.record_path.read_text())

    def test_attaching_the_last_pending_point_writes_the_record(self):
        self.campaign(plan={self.SS: ["driver_dies"]})
        with self.assertRaises(KeyboardInterrupt):
            self.run_cli(*self.PAIR)
        _rc, out = self.run_cli(*self.PAIR, "--resume", RECORD_ID, "--attach", "job-9")
        self.assertIn("names job job-2, not that one", out)
        _rc, out = self.run_cli(*self.PAIR, "--resume", RECORD_ID, "--attach", "job-2")
        self.assertTrue(self.harness.record_path.is_file(), out)
        self.assertEqual(self.fleet.launched(), [self.TT, self.SS])
        self.assertEqual(self.noted_jobs(), {self.TT: "job-1", self.SS: "job-2"})

    def test_a_collected_point_lost_before_its_checkpoint_is_not_paid_for_twice(self):
        self.campaign()
        with mock.patch.object(checkpoint_mod.Checkpoint, "record", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                self.run_cli(*self.PAIR)
        _rc, out = self.run_cli(*self.PAIR, "--jobs", "4", "--resume", RECORD_ID)
        self.assertTrue(self.harness.record_path.is_file(), out)
        self.assertIn(f"recovering {self.TT}", out)
        self.assertEqual(self.fleet.launched(), [self.TT, self.SS])
        self.assertEqual(self.noted_jobs(), {self.TT: "job-1", self.SS: "job-2"})

    def test_a_refused_launch_does_not_block_a_resume(self):
        self.campaign(plan={self.SS: ["capacity"]})
        rc, out = self.run_cli(*self.PAIR)
        self.assertEqual(rc, 1)
        self.assertIn("fleet at capacity", out)
        _rc, out = self.run_cli(*self.PAIR, "--resume", RECORD_ID)
        self.assertTrue(self.harness.record_path.is_file(), out)
        self.assertEqual(self.fleet.launched(), [self.TT, self.SS])

    def test_only_an_attempt_known_to_be_over_is_set_aside(self):
        def report(state, *codes):
            return {"environment": {"remote": {"job_id": "j", "state": state}},
                    "units": [{"id": self.TT, "diagnostics": [{"code": c} for c in codes]}]}

        refusal = {"code": "batch_no_capacity", "withdrawn": False}
        cases = (
            (None, None, False),
            ({"job_id": "j", "launch_state": "launched"}, None, False),
            ({"job_id": "j", "launch_state": "launched", "launch_outcome_unknown": "x"}, None, False),
            ({"job_id": "j", "launch_state": "submitted", "launch_refusal": refusal}, None, True),
            ({"job_id": "j", "state": "timeout"}, None, True),
            ({"job_id": "j", "state": "done"}, report("done", "batch_outputs_missing"), False),
            ({"job_id": "j"}, report("running", "batch_poll_timeout"), False),
            ({"job_id": "j"}, report("interrupted", "batch_job_interrupted"), False),
            (None, report(None, "batch_job_timeout"), True),
            (None, report("failed"), True),
            # A cancelled job may still be running, whatever else the files say.
            ({"job_id": "j", "state": "cancelled"}, None, False),
            (None, report("cancelled", "batch_job_cancelled"), False),
            ({"job_id": "j", "state": "cancelled"}, report("failed", "batch_job_failed"), False),
            ({"job_id": "j", "state": "cancelled", "launch_refusal": refusal}, None, True),
        )
        for receipt, saved, over in cases:
            with self.subTest(receipt=receipt, report=saved), tempfile.TemporaryDirectory() as d:
                bdir = Path(d)
                (bdir / "out").mkdir()
                if receipt:
                    (bdir / "out" / "batch-receipt.json").write_text(json.dumps(receipt))
                if saved:
                    (bdir / "report.json").write_text(json.dumps(saved))
                self.assertEqual(K._attempt_over(bdir), over)

    def test_a_grid_never_submits_through_a_client_without_the_profile(self):
        for profiles in (None, ("sim", "simlong")):
            with self.subTest(profiles=profiles):
                self.campaign(profiles=profiles)
                rc, out = self.run_cli()
                self.assertEqual(rc, 1)
                self.assertIn("simxlong", out)
                self.assertEqual(self.fleet.jobs, {})
                self.assertTrue(all("--dry-run" in c for c in self.fleet.sim_calls()))

    def test_a_fresh_attach_needs_the_one_point_the_job_ran(self):
        self.campaign()
        self.run_cli(*self.PAIR)
        # The same job seen from new records, whose stage directories are empty.
        fleet, (job, other) = self.fleet, self.fleet.jobs
        one = ("--temps", "27", "--supply-tol", "0", "--subset-reason", "test", "--attach", job)
        for corners, attached in (("tt,ss", []), ("ss", [job]), ("tt", [job])):
            with self.subTest(corners=corners):
                self.campaign()
                self.fleet.jobs = dict(fleet.jobs)
                _rc, out = self.run_cli("--corners", corners, *one)
                self.assertEqual(self.fleet.attached, attached)
                self.assertEqual(list(self.fleet.jobs), [job, other])  # nothing launched
                self.assertEqual(self.harness.record_path.exists(), corners == "tt", out)
                if corners == "ss":
                    self.assertIn("attach_request_mismatch", out)
                    self.assertFalse((self.stage_dir / self.SS).exists())

    def test_a_resume_restores_each_points_measured_values(self):
        for name in ("pll-lock", "loop-ripple"):
            with self.subTest(campaign=name):
                self.campaign(name)
                self.assertEqual(self.run_cli(*self.PAIR)[0], 0)
                uninterrupted = self.rows()

                self.campaign(name, plan={self.SS: ["timeout"]})
                self.assertEqual(self.run_cli(*self.PAIR)[0], 1)
                _header, results = checkpoint_mod.load(self.harness.checkpoint_path)
                (measured,) = results[self.TT].measurements
                self.assertTrue(measured.locked)
                ripple = {r.node: r.pp for r in measured.ripple}
                self.assertEqual(set(ripple), {"VDD", "xxxtop.vctrl"} if name == "loop-ripple" else set())
                self.assertTrue(all(pp > 0 for pp in ripple.values()))

                rc, out = self.run_cli(*self.PAIR, "--resume", RECORD_ID)
                self.assertEqual(rc, 0, out)
                self.assertEqual(self.reduced, [f"{c}-point000.raw" for c in (self.TT, self.SS)])
                self.assertEqual(self.rows(), uninterrupted)

    def test_a_blank_attach_is_refused_and_launches_nothing(self):
        for blank in ("", "  "):
            with self.subTest(attach=blank):
                self.campaign()
                rc, out = self.run_cli("--attach", blank)
                self.assertEqual(rc, 1)
                self.assertIn("--attach needs a job id", out)
                self.assertEqual(self.fleet.calls, [])
                self.assertFalse(self.harness.checkpoint_path.exists())

    def test_an_attempt_staged_before_points_had_directories_is_not_resubmitted(self):
        """Before #897 the one point was staged in `batch-cp/` itself, and its
        request stated `--jobs`."""
        for interrupted_move in (False, True):
            with self.subTest(interrupted_move=interrupted_move):
                self.campaign(plan={self.TT: ["driver_dies"]})
                with self.assertRaises(KeyboardInterrupt):
                    self.run_cli(*self.ONE)
                moving = self.stage_dir.with_name(f"{K.BATCH_DIR}.moving")
                (self.stage_dir / self.TT).rename(moving)
                self.stage_dir.rmdir()
                request = json.loads((moving / K.REQUEST_NAME).read_text())
                request["options"]["max_workers"] = 8
                (moving / K.REQUEST_NAME).write_text(json.dumps(request, indent=1, sort_keys=True) + "\n")
                self.fleet.jobs["job-1"] = (self.TT, request, self.fleet.jobs["job-1"][2])
                if not interrupted_move:
                    moving.rename(self.stage_dir)
                self.edit_checkpoint(lambda doc: (
                    doc["fingerprint"].pop("unit_values"), doc["segments"][0].pop("executor")))

                rc, out = self.run_cli(*self.ONE, "--resume", RECORD_ID)
                self.assertEqual(rc, 1)
                self.assertIn("--attach job-1", out)
                self.assertEqual(self.fleet.launched(), [self.TT])
                rc, out = self.run_cli(*self.ONE, "--resume", RECORD_ID, "--attach", "job-1")
                self.assertEqual(rc, 0, out)
                self.assertEqual(self.fleet.launched(), [self.TT])
                self.assertIn("job_id: `job-1`", self.harness.record_path.read_text())

    def test_an_old_request_for_several_points_is_left_for_reconciliation(self):
        self.campaign(plan={self.TT: ["driver_dies"]})
        with self.assertRaises(KeyboardInterrupt):
            self.run_cli(*self.ONE)
        (self.stage_dir / K.REQUEST_NAME).write_text(json.dumps({"decks": [{"id": "a"}, {"id": "b"}]}))
        rc, out = self.run_cli(*self.ONE, "--resume", RECORD_ID)
        self.assertEqual(rc, 1)
        self.assertIn("not one point's alone", out)
        self.assertEqual(self.fleet.launched(), [self.TT])

    def test_points_that_share_an_id_are_refused_before_a_launch(self):
        self.campaign()
        rc, out = self.run_cli("--corners", "tt", "--temps", "27", "--supply-tol", "0.001",
                               "--subset-reason", "test")
        self.assertEqual(rc, 1)
        self.assertIn(f"share the id {self.TT}", out)
        self.assertEqual(self.fleet.calls, [])

    def test_a_resume_at_another_tolerance_with_the_same_ids_is_refused(self):
        grid = ("--corners", "tt", "--temps", "27", "--subset-reason", "test")
        for recorded in (True, False):  # False: a checkpoint from before the values were kept
            with self.subTest(recorded=recorded):
                self.campaign(plan={self.TT: ["timeout"]})
                self.assertEqual(self.run_cli(*grid, "--supply-tol", "0.1")[0], 1)
                launched = self.fleet.launched()
                self.assertEqual(launched, ["tt_27c_1.62v", self.TT])
                if not recorded:
                    self.edit_checkpoint(lambda doc: doc["fingerprint"].pop("unit_values"))
                rc, out = self.run_cli(*grid, "--supply-tol", "0.101", "--resume", RECORD_ID)
                self.assertEqual(rc, 1)
                self.assertIn("exact values", out)
                self.assertEqual(self.fleet.launched(), launched)
                rc, out = self.run_cli(*grid, "--supply-tol", "0.1", "--resume", RECORD_ID)
                self.assertEqual(rc, 0, out)

    def test_a_receipt_names_the_job_when_the_report_does_not(self):
        self.campaign()
        self.fleet.reported_id = lambda job: None
        rc, out = self.run_cli(*self.PAIR)
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.noted_jobs(), {self.TT: "job-1", self.SS: "job-2"})
        for corner, job in ((self.TT, "job-1"), (self.SS, "job-2")):
            out_dir = self.stage_dir / corner / "out"
            self.assertEqual([p.name for p in out_dir.iterdir()], [K.RECEIPT_NAME])
            self.assertEqual(K._staged_job_id(out_dir.parent), job)

    def test_a_point_without_one_unambiguous_job_is_not_checkpointed(self):
        cases = (  # report id, receipts kept, the point that stops, why
            (lambda job: "job-1", True, self.SS, "names job job-1 and the submit receipt job-2"),
            (lambda job: "job-1", False, self.SS, f"job job-1 already supplied {self.TT}"),
            (lambda job: None, False, self.TT, "neither the report nor a submit receipt names"),
        )
        for reported_id, receipts, stopped, why in cases:
            with self.subTest(why=why):
                self.campaign()
                self.fleet.reported_id, self.fleet.receipts = reported_id, receipts
                rc, out = self.run_cli(*self.PAIR)
                self.assertEqual(rc, 1)
                self.assertIn(why, out)
                self.assertFalse(self.harness.record_path.exists())
                self.assertEqual(self.saved_jobs(), {self.TT: "job-1"} if stopped == self.SS else {})
                bdir = self.stage_dir / stopped
                self.assertTrue((bdir / "report.json").is_file())
                self.assertEqual((bdir / "out" / K.RECEIPT_NAME).exists(), receipts)
                launched = self.fleet.launched()
                self.assertEqual(self.run_cli(*self.PAIR, "--resume", RECORD_ID)[0], 1)
                self.assertEqual(self.fleet.launched(), launched)

    def test_an_uncompared_attach_needs_the_submits_own_receipt(self):
        self.campaign(plan={self.TT: ["driver_dies"]})
        with self.assertRaises(KeyboardInterrupt):
            self.run_cli(*self.ONE)
        jobs = dict(self.fleet.jobs)
        self.fleet.uncompared = True
        rc, out = self.run_cli(*self.ONE, "--resume", RECORD_ID, "--attach", "job-1")
        self.assertEqual(rc, 0, out)  # the staged receipt ties these files to the job

        self.campaign(plan={self.TT: ["driver_dies"]})  # staged here, but no receipt was left
        self.fleet.receipts, self.fleet.uncompared = False, True
        with self.assertRaises(KeyboardInterrupt):
            self.run_cli(*self.ONE)
        rc, out = self.run_cli(*self.ONE, "--resume", RECORD_ID, "--attach", "job-1")
        self.assertEqual(rc, 1)
        self.assertIn("attach_files_not_compared", out)
        self.assertEqual(self.saved_jobs(), {})

        self.campaign()  # a new record, with no receipt
        self.fleet.jobs, self.fleet.uncompared = jobs, True
        for args in (("--attach", "job-1"), ("--resume", RECORD_ID, "--attach", "job-1"),
                     ("--resume", RECORD_ID)):
            with self.subTest(args=args):
                rc, out = self.run_cli(*self.ONE, *args)
                self.assertEqual(rc, 1)
                self.assertIn("attach_files_not_compared", out)
                self.assertFalse(self.harness.record_path.exists())
                self.assertEqual(self.saved_jobs(), {})
                self.assertEqual(self.fleet.launched(), [self.TT])

    def test_a_resume_on_another_executor_is_refused_before_a_point_runs(self):
        for recorded in (True, False):  # False: a checkpoint from before segments named theirs
            with self.subTest(recorded=recorded):
                self.campaign(plan={self.SS: ["timeout"]})
                self.assertEqual(self.run_cli(*self.PAIR)[0], 1)
                if not recorded:
                    self.edit_checkpoint(lambda doc: doc["segments"][0].pop("executor"))
                before = self.harness.checkpoint_path.read_bytes()
                with mock.patch.object(runner_mod, "run_point", side_effect=AssertionError("ran locally")):
                    rc, out = self.run_cli(*self.PAIR, "--resume", RECORD_ID, executor=())
                self.assertEqual(rc, 1)
                self.assertIn("Resume it with --executor batch", out)
                self.assertEqual(self.harness.checkpoint_path.read_bytes(), before)
                rc, out = self.run_cli(*self.PAIR, "--resume", RECORD_ID)
                self.assertEqual(rc, 0, out)
                self.assertEqual(self.noted_jobs(), {self.TT: "job-1", self.SS: "job-3"})

    def test_attach_ships_the_submitted_bytes_after_the_checkout_moved(self):
        man = manifest("pll-lock")
        fleet = PointFleet(measure_mod.MeasureSpec.from_manifest(man), {self.TT: ["driver_dies"]})

        def unit(root, checkout, supply="1.8"):
            text = f"** sch_path: {checkout}/sim/tb.sch\nV1 VDD GND {supply}\n" + netlist()
            return executor_mod.NgspiceUnit(corner_id=self.TT, netlist_text=text, work_dir=root,
                                            completion_marker=measure_mod.COMPLETION_MARKER, timeout_s=9)

        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            with self.assertRaises(KeyboardInterrupt):
                backend(root, man, fleet).stage_unit(unit(root, "/old"))
            be = backend(root, man, fleet, attach="job-1")
            be._repo_root = Path("/new")
            with self.assertRaisesRegex(K.CpBatchError, "differs from this run's"):
                be.stage_unit(unit(root, "/new", supply="1.9"))
            self.assertEqual(fleet.attached, [])
            be.stage_unit(unit(root, "/new"))
            self.assertEqual(be.job_for(self.TT)["job_id"], "job-1")
            self.assertEqual(fleet.launched(), [self.TT])


#: DR-008's buffered-CLK campaigns, each with the number of waveform dumps one
#: PVT point of it declares (`measure.waveform_names`): the buffered-`CLK` pin
#: measurement, the buffered half of the paired VCO sweep (six VCTRL values)
#: and the three closed-loop runs that carry the load on `CLK`.
DR008_CAMPAIGNS = {
    "clk-output": 1,
    "vco-buffered": 6,
    "pll-lock": 1,
    "pll-lock-1mhz": 1,
    "pll-lock-25mhz": 1,
}
#: The per-job overhead `klt` adds to a deck-list request's stated bound
#: (`environment.remote.job_ceiling`: `job_bound_s` = `per_unit_timeout_s` x
#: units + `overhead_s`), 120 s in the report of the #761 proof run (klt
#: 0.10.1). A request whose bound exceeds its profile's ceiling is submitted
#: with a warning and killed whole at the ceiling if it ever runs that long.
KLT_JOB_OVERHEAD_S = 120


def nominal_point(man: dict):
    """The manifest's tt / 27 degC / nominal-supply point, as `--corners tt
    --temps 27 --supply-tol 0` selects it."""
    return corners_mod.build_matrix(
        man, PDK.process_corners,
        corners_override=["tt"], temps_override=[27.0], supply_tol_override=0,
    )[0]


class BufferedClkCampaignTests(unittest.TestCase):
    """DR-008's buffered-CLK campaigns travel the `measure` route (issue
    #761): the request generator ships a PVT point as one deck whose declared
    outputs are that manifest's dumps, and a returned loaded-pin dump reduces
    -- through the unchanged `measure` reducer -- to the duty, settled
    V_OH/V_OL and 10-90 % edge figures the pin campaign exists for."""

    def test_each_dr008_point_ships_as_one_deck_with_its_manifests_dumps(self):
        for name, n_dumps in DR008_CAMPAIGNS.items():
            man = manifest(name)
            spec = measure_mod.MeasureSpec.from_manifest(man)
            point = nominal_point(man)
            with self.subTest(campaign=name), tempfile.TemporaryDirectory() as d:
                root = Path(d)
                klt = MeasureFakeKlt(spec)
                be = executor_mod.build("batch", pdk=PDK, spiceinit=root / "si", jobs=1,
                                        manifest=man, log=lambda *_: None)
                be.klt, be.runner, be._environ = "klt", klt, {
                    "KLT_BATCH_PROVISION_SCRIPT": str(root / "si"), **ENV}
                (root / "si").write_text("set ngbehavior=hsa\n")
                be.stage([runner_mod.prepare_point(man, TB, point, root)])
                (req, decks), = klt.requests
                self.assertEqual(executor_mod.resolve_name("batch", man, ENV), "batch")
                (deck,) = req["decks"]
                self.assertEqual(deck["id"], point.corner_id)
                self.assertEqual(
                    deck["outputs"],
                    measure_mod.waveform_names(spec, f"{point.corner_id}-"),
                )
                self.assertEqual(len(deck["outputs"]), n_dumps)
                self.assertEqual(deck["timeout_s"], spec.timeout_s)
                self.assertEqual(req["batch"].get("image_profile"), man.get("batch_image_profile"))
                self.assertNotIn(LOCAL_PDK, decks[point.corner_id])
                self.assertIn("$PDK_ROOT", decks[point.corner_id])
                for out in deck["outputs"]:
                    self.assertTrue((root / out).is_file(), out)

    def test_a_nominal_point_request_fits_its_profile_ceiling_but_the_full_window_lock_point(self):
        for name in DR008_CAMPAIGNS:
            man = manifest(name)
            spec = measure_mod.MeasureSpec.from_manifest(man)
            profile = executor_mod.batch_image_profile(man) or "sim"
            ceiling = executor_mod.BATCH_IMAGE_PROFILE_CEILING_S[profile]
            bound = spec.timeout_s + KLT_JOB_OVERHEAD_S
            with self.subTest(campaign=name):
                if name == "pll-lock":
                    # #629: the 100 us window's hang guard exceeds even the
                    # four-hour profile; the fleet's kill time is the ceiling,
                    # and whether a point finishes inside it is unmeasured.
                    self.assertEqual(profile, "simxlong")
                    self.assertGreater(bound, ceiling)
                else:
                    self.assertLessEqual(bound, ceiling)

    def test_a_returned_loaded_pin_dump_reduces_to_duty_levels_and_edges(self):
        man = manifest("clk-output")
        spec = measure_mod.MeasureSpec.from_manifest(man)
        point = nominal_point(man)
        edge_s = 150e-12
        times, values = square_wave(
            freq_hz=250e6, duration_s=200e-9, step_s=10e-12, edge_s=edge_s,
        )
        dump = "".join(f"{t:.9e} {v:.9e}\n" for t, v in zip(times, values))
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            klt = BufferedClkFakeKlt(spec, dump)
            be = executor_mod.build("batch", pdk=PDK, spiceinit=root / "si", jobs=1,
                                    manifest=man, log=lambda *_: None)
            be.klt, be.runner, be._environ = "klt", klt, {
                "KLT_BATCH_PROVISION_SCRIPT": str(root / "si"), **ENV}
            (root / "si").write_text("set ngbehavior=hsa\n")
            be.stage([runner_mod.prepare_point(man, TB, point, root)])
            result = runner_mod.run_point(
                PDK, root / "si", man, TB, point, root, execute=be.execute,
            )
        self.assertTrue(result.passed, result.reason)
        (m,) = result.measurements
        self.assertAlmostEqual(m.freq_hz, 250e6, places=0)
        self.assertAlmostEqual(m.duty_cycle, 0.5, places=6)
        self.assertAlmostEqual(m.rise_time_s, 0.8 * edge_s, places=15)
        self.assertAlmostEqual(m.fall_time_s, 0.8 * edge_s, places=15)
        self.assertEqual((m.n_rise_edges, m.n_fall_edges), (35, 35))
        self.assertAlmostEqual(m.v_oh, 1.8, places=6)
        self.assertAlmostEqual(m.v_ol, 0.0, places=6)
        self.assertIn("duty 50.0%", result.reason)
        self.assertIn("10-90% transition time: rise 120 ps", result.reason)
        self.assertIn("V_OH 1.8 V (meets", result.reason)
        self.assertIn("V_OL 0", result.reason)
        self.assertNotIn("MISSES", result.reason)
        self.assertEqual(be.provenance()["job"]["job_id"], "job-1")


class CeilingTests(unittest.TestCase):
    """The fleet kills a whole job at its profile's ceiling (`sim` 3600 s,
    `simlong` 7200 s) and recovers nothing, so the request states its pool
    width and profile explicitly rather than leaving them to a clamp."""

    LONG = "pll-lock-mc-negative-control"

    def stage(self, man, jobs, ceiling=None, pool=None, diagnostic=None, timeout_s=4242,
              ids=("tt_27C_1.80V", "ss_125C_1.62V", "ff_27C_1.98V")):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            spec = measure_mod.MeasureSpec.from_manifest(man)
            klt = MeasureFakeKlt(spec, ceiling=ceiling, pool=pool, diagnostic=diagnostic)
            be = executor_mod.build("batch", pdk=PDK, spiceinit=root / "si", jobs=jobs,
                                    manifest=man, log=lambda *_: None)
            be.klt, be.runner, be._environ = "klt", klt, {
                "KLT_BATCH_PROVISION_SCRIPT": str(root / "si"), **ENV}
            (root / "si").write_text("set ngbehavior=hsa\n")
            be.stage(units(root, ids, timeout_s))
            (req, _), = klt.requests
        return req, be

    def test_jobs_is_the_fleet_worker_pool_width(self):
        req, be = self.stage(gridable("pll-lock"), jobs=6, pool=6)
        self.assertEqual(req["options"]["max_workers"], 6)
        self.assertEqual(be.max_workers, 6)
        job = be.provenance()["job"]
        self.assertEqual(job["max_workers"], 6)
        self.assertEqual(job["observed_max_workers"], 6)
        self.assertIsNone(job["pool_diagnostic"])
        self.assertEqual(job["longest_deck_s"], 12.5)
        note = K.execution_note(be.provenance())
        self.assertIn("6 deck(s) at a time", note)
        self.assertNotIn("requested", note)
        self.assertNotIn("pool diagnostic", note)

    MISMATCH = {"code": "batch_max_workers_mismatch",
                "message": "options.max_workers asked for 8 workers but the fleet worker ran "
                           "the deck list on a pool of 2 (environment.max_workers)"}

    def test_reported_pool_width_reaches_the_provenance_and_the_note(self):
        # #674: the fleet ran the job on 2 workers against a request for 8.
        # The record must say what ran, not restate the request as fact.
        req, be = self.stage(gridable("pll-lock"), jobs=8, pool=2)
        self.assertEqual(req["options"]["max_workers"], 8)
        job = be.provenance()["job"]
        self.assertEqual((job["max_workers"], job["observed_max_workers"]), (8, 2))
        note = K.execution_note(be.provenance())
        self.assertIn("8 deck(s) requested at a time but the fleet ran 2 at a time", note)
        self.assertNotIn("8 deck(s) at a time", note)

    def test_absent_reported_pool_width_is_said_not_reported_never_the_request(self):
        # A report with no `environment.max_workers` says nothing about what
        # ran; the note must not fall back to the request as the fact.
        _, be = self.stage(gridable("pll-lock"), jobs=8)
        job = be.provenance()["job"]
        self.assertEqual(job["max_workers"], 8)
        self.assertIsNone(job["observed_max_workers"])
        note = K.execution_note(be.provenance())
        self.assertIn("8 deck(s) requested at a time; the pool width the fleet ran was "
                      "not reported", note)
        self.assertNotIn("8 deck(s) at a time", note)

    def test_malformed_reported_pool_width_counts_as_not_reported(self):
        for bad in ("2", 2.0, 0, -1, True):
            with self.subTest(bad=bad):
                _, be = self.stage(gridable("pll-lock"), jobs=8, pool=bad)
                job = be.provenance()["job"]
                self.assertEqual(job["max_workers"], 8)
                self.assertIsNone(job["observed_max_workers"])
                self.assertIn("the pool width the fleet ran was not reported",
                              K.execution_note(be.provenance()))

    def test_pool_diagnostic_reaches_the_provenance_and_the_note(self):
        _, be = self.stage(gridable("pll-lock"), jobs=8, pool=2, diagnostic=self.MISMATCH)
        self.assertEqual(be.provenance()["job"]["pool_diagnostic"], self.MISMATCH)
        note = K.execution_note(be.provenance())
        self.assertIn("8 deck(s) requested at a time but the fleet ran 2 at a time", note)
        self.assertIn("fleet pool diagnostic `batch_max_workers_mismatch`: " + self.MISMATCH["message"],
                      note)

    def test_pool_diagnostic_is_rendered_even_when_the_width_matches(self):
        _, be = self.stage(gridable("pll-lock"), jobs=2, pool=2, diagnostic=self.MISMATCH)
        note = K.execution_note(be.provenance())
        self.assertIn("2 deck(s) at a time; fleet pool diagnostic `batch_max_workers_mismatch`",
                      note)

    def test_no_pool_diagnostic_renders_nothing_extra(self):
        _, be = self.stage(gridable("pll-lock"), jobs=8, pool=2)
        self.assertIsNone(be.provenance()["job"]["pool_diagnostic"])
        self.assertNotIn("pool diagnostic", K.execution_note(be.provenance()))

    def test_malformed_pool_diagnostic_is_dropped(self):
        for bad in ("mismatch", ["mismatch"], 3):
            with self.subTest(bad=bad):
                _, be = self.stage(gridable("pll-lock"), jobs=8, pool=2, diagnostic=bad)
                self.assertIsNone(be.provenance()["job"]["pool_diagnostic"])
                self.assertNotIn("pool diagnostic", K.execution_note(be.provenance()))

    def test_default_profile_is_the_fleet_sim_ceiling(self):
        req, be = self.stage(manifest("pll-lock-smoke"), jobs=2)
        self.assertNotIn("image_profile", req["batch"])
        self.assertEqual(be.provenance()["job"]["image_profile"], "sim")
        self.assertIsNone(be.provenance()["job"]["ceiling_s"])
        self.assertIn("fleet image profile `sim` (whole-job ceiling 3600 s",
                      K.execution_note(be.provenance()))

    def test_manifest_profile_is_sent_and_echoed_in_the_record_note(self):
        req, be = self.stage(manifest(self.LONG), jobs=6)
        self.assertEqual(req["batch"]["image_profile"], "simlong")
        self.assertEqual(req["batch"]["runner_version_check"], "warn")
        self.assertEqual(be.provenance()["job"]["image_profile"], "simlong")
        self.assertIn("fleet image profile `simlong` (whole-job ceiling 7200 s",
                      K.execution_note(be.provenance()))

    def test_reported_ceiling_reaches_the_provenance_and_the_note(self):
        # The client's report carries its own `job_ceiling` assessment; the
        # provenance keeps it and the note prints it over the local figure.
        req, be = self.stage(manifest(self.LONG), jobs=6, ceiling=(14400.0, "fleet_config"))
        job = be.provenance()["job"]
        self.assertEqual((job["ceiling_s"], job["ceiling_source"]), (14400.0, "fleet_config"))
        note = K.execution_note(be.provenance())
        self.assertIn("fleet image profile `simlong` (whole-job ceiling 14400 s, "
                      "reported by klt: max_job_seconds from fleet_config)", note)
        self.assertNotIn("7200", note)
        self.assertNotIn("configured figure", note)

    def test_profiles_and_ceilings_are_one_structure(self):
        self.assertEqual(executor_mod.BATCH_IMAGE_PROFILES,
                         tuple(executor_mod.BATCH_IMAGE_PROFILE_CEILING_S))
        for profile, ceiling in executor_mod.BATCH_IMAGE_PROFILE_CEILING_S.items():
            with self.subTest(profile=profile):
                self.assertIsInstance(ceiling, int)
                self.assertGreater(ceiling, 0)
        self.assertEqual(executor_mod.BATCH_IMAGE_PROFILE_CEILING_S,
                         {"sim": 3600, "simlong": 7200, "simxlong": 14400})
        self.assertFalse(hasattr(K, "PROFILE_CEILING_S"))
        self.assertFalse(hasattr(K, "FLEET_JOB_CEILING_S"))

    def test_closed_loop_window_campaigns_opt_into_simxlong(self):
        # #629: one unsplit 100 us deck under the four-hour profile. The
        # harness neither refuses a single point nor clamps the manifest's own
        # budget.
        for name in ("pll-lock", "loop-ripple"):
            with self.subTest(campaign=name):
                man = manifest(name)
                self.assertEqual(executor_mod.batch_image_profile(man), "simxlong")
                self.assertEqual(man["measure"]["tran_stop"], "100u")
                req, be = self.stage(man, jobs=3, timeout_s=man["measure"]["timeout_s"],
                                     ids=("tt_27C_1.80V",))
                self.assertEqual(req["batch"]["image_profile"], "simxlong")
                (deck,) = req["decks"]
                self.assertEqual(deck["timeout_s"], man["measure"]["timeout_s"])
                self.assertEqual(req["options"]["timeout_s"], man["measure"]["timeout_s"])
                self.assertNotIn("max_job_seconds", req["batch"])
                self.assertIn("fleet image profile `simxlong` (whole-job ceiling 14400 s",
                              K.execution_note(be.provenance()))

    def test_unconfirmed_profile_never_reaches_submit(self):
        cases = (
            ("pll-lock", None, False),  # accepts any name, omits the ceiling
            ("loop-ripple", None, True),  # explicitly selects the default
            ("pll-lock", ("sim", "simlong"), False),  # rejects simxlong
            (self.LONG, None, False),  # also ignores the simlong control
        )
        for campaign, profiles, reports_profile in cases:
            man = manifest(campaign)
            spec = measure_mod.MeasureSpec.from_manifest(man)
            with self.subTest(campaign=campaign, profiles=profiles), tempfile.TemporaryDirectory() as d:
                root = Path(d)
                klt = MeasureFakeKlt(spec, profiles=profiles, reports_profile=reports_profile)
                be = backend(root, man, klt)
                with self.assertRaisesRegex(K.CpBatchError, man["batch_image_profile"]):
                    be.stage(units(root))
                self.assertTrue(klt.sim_calls())
                self.assertTrue(all("--dry-run" in cmd for cmd in klt.sim_calls()))
                self.assertEqual(klt.requests, [])

    def test_older_validating_client_can_still_submit_simlong(self):
        man = manifest(self.LONG)
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            klt = MeasureFakeKlt(measure_mod.MeasureSpec.from_manifest(man),
                                 profiles=("sim", "simlong"), reports_profile=False)
            backend(root, man, klt).stage(units(root))
            (req, _), = klt.requests
            self.assertEqual(req["batch"]["image_profile"], "simlong")

    def test_long_deck_campaign_opts_into_simlong(self):
        self.assertEqual(manifest(self.LONG)["batch_image_profile"], "simlong")

    def test_unknown_profile_is_refused_before_any_submit(self):
        with self.assertRaisesRegex(executor_mod.ExecutorRefused, "batch_image_profile"):
            executor_mod.build("batch", pdk=PDK, spiceinit=Path("x"), jobs=1,
                               manifest={**manifest("pll-lock"), "batch_image_profile": "simlonger"})


def prov(profile=None, **job):
    """A `batch` provenance dict for `execution_note()`, as `stage()` writes it
    (every field the note prints is set, so a `?` in the note can only be the
    ceiling's)."""
    return {"executor": "batch",
            "job": {"job_id": "job-1", "unit_count": 3, "image_profile": profile, **job}}


class ExecutionNoteCeilingTests(unittest.TestCase):
    """What the record's Execution bullet says about the whole-job ceiling
    (issue #639): the figure the client `klt` reported when the job report
    carries one, else this repo's own configured figure, worded so a reader
    can tell which -- `sim/` records are append-only evidence."""

    CONFIGURED = "this repo's configured figure for the profile, not a reported one"

    def test_every_profile_without_a_reported_ceiling_prints_the_configured_figure(self):
        for profile, ceiling in executor_mod.BATCH_IMAGE_PROFILE_CEILING_S.items():
            with self.subTest(profile=profile):
                note = K.execution_note(prov(profile))
                self.assertIn(f"fleet image profile `{profile}` (whole-job ceiling {ceiling} s, "
                              f"{self.CONFIGURED})", note)
                self.assertNotIn("reported by klt", note)
                self.assertNotIn("?", note)

    def test_every_profile_with_a_reported_ceiling_prints_the_reported_one(self):
        for profile in executor_mod.BATCH_IMAGE_PROFILES:
            with self.subTest(profile=profile):
                note = K.execution_note(prov(profile, ceiling_s=4200.0, ceiling_source="env"))
                self.assertIn(f"fleet image profile `{profile}` (whole-job ceiling 4200 s, "
                              "reported by klt: max_job_seconds from env)", note)
                self.assertNotIn(self.CONFIGURED, note)

    def test_reported_ceiling_wins_over_a_stale_local_figure(self):
        # #629's shape: the fleet's `simlong` ceiling moves and this repo's
        # table has not yet -- the record must carry what the job ran under.
        note = K.execution_note(prov("simlong", ceiling_s=14400.0, ceiling_source="fleet_config"))
        self.assertIn("whole-job ceiling 14400 s", note)
        self.assertNotIn("7200", note)

    def test_reported_ceiling_without_a_source_still_says_it_was_reported(self):
        note = K.execution_note(prov("sim", ceiling_s=3600))
        self.assertIn("whole-job ceiling 3600 s, reported by klt)", note)

    def test_malformed_reported_ceiling_falls_back_to_the_configured_figure(self):
        for bad in (None, "", "7200", 0, -1, float("nan"), float("inf"), True):
            with self.subTest(bad=bad):
                note = K.execution_note(prov("simlong", ceiling_s=bad,
                                              ceiling_source="fleet_config"))
                self.assertIn("whole-job ceiling 7200 s, " + self.CONFIGURED, note)
                self.assertNotIn("reported by klt", note)

    def test_non_integer_reported_ceiling_prints_as_the_report_gave_it(self):
        note = K.execution_note(prov("sim", ceiling_s=3600.5, ceiling_source="request"))
        self.assertIn("whole-job ceiling 3600.5 s", note)

    def test_profile_missing_from_the_mapping_fails_loudly(self):
        with self.assertRaises(KeyError):
            K.execution_note(prov("simlonger"))
        for profile in executor_mod.BATCH_IMAGE_PROFILES:
            K.execution_note(prov(profile))  # every known name resolves


class ExecutionNotePoolDiagnosticTests(unittest.TestCase):
    """The fleet's `pool_diagnostic` in the record's Execution bullet (issue
    #674): rendered for whatever of `code`/`message` it carries, rendered not
    at all when it carries neither."""

    def test_code_and_message(self):
        note = K.execution_note(prov(max_workers=8, observed_max_workers=2, pool_diagnostic={
            "code": "batch_max_workers_mismatch", "message": "asked for 8, ran 2"}))
        self.assertIn("fleet pool diagnostic `batch_max_workers_mismatch`: asked for 8, ran 2", note)

    def test_code_only(self):
        note = K.execution_note(prov(max_workers=8, observed_max_workers=2,
                                     pool_diagnostic={"code": "x", "message": None}))
        self.assertIn("fleet pool diagnostic `x`", note)
        self.assertNotIn("fleet pool diagnostic `x`:", note)

    def test_message_only(self):
        note = K.execution_note(prov(max_workers=8, observed_max_workers=2,
                                     pool_diagnostic={"code": None, "message": "ran 2"}))
        self.assertIn("fleet pool diagnostic: ran 2", note)

    def test_neither_renders_nothing(self):
        for diag in (None, {}, {"code": None, "message": None}):
            with self.subTest(diag=diag):
                note = K.execution_note(prov(max_workers=8, observed_max_workers=2,
                                             pool_diagnostic=diag))
                self.assertNotIn("pool diagnostic", note)


class DeckSpiceinitPinTests(unittest.TestCase):
    """The `.spiceinit` an unsharded set ships: the repo's file byte for byte,
    then `set num_threads=1` when more than one of its decks would run at
    once, and nothing added for a lone deck. The fleet runner's klt 0.10.0
    pins nothing on its own (klayout-tools#9908 first shipped in 0.10.8), and
    eight unpinned decks on a 16-vCPU instance collapsed (issue #625's job
    `klt-sim-b4bc2a9494a4`), so a multi-deck `measure` job must carry the pin
    in its shipped bytes; the record's execution note names it."""

    def shipped(self, jobs, ids):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            man = gridable("pll-lock")
            spec = measure_mod.MeasureSpec.from_manifest(man)
            klt = MeasureFakeKlt(spec)
            be = executor_mod.build("batch", pdk=PDK, spiceinit=root / "si", jobs=jobs,
                                    manifest=man, log=lambda *_: None)
            be.klt, be.runner, be._environ = "klt", klt, {
                "KLT_BATCH_PROVISION_SCRIPT": str(root / "si"), **ENV}
            (root / "si").write_text("set ngbehavior=hsa\n")
            be.stage(units(root, ids))
            shipped = (root / K.BATCH_DIR / ".spiceinit").read_text()
        return shipped, be.provenance()

    def test_decks_at_once(self):
        self.assertEqual(K.decks_at_once(9, 8), 8)
        self.assertEqual(K.decks_at_once(9, None), 9)
        self.assertEqual(K.decks_at_once(2, 8), 2)
        self.assertEqual(K.decks_at_once(1, 8), 1)

    def test_multi_deck_pool_ships_the_repo_file_then_the_pin(self):
        shipped, prov = self.shipped(jobs=8, ids=("tt_27C_1.80V", "ss_125C_1.62V"))
        self.assertTrue(shipped.startswith("set ngbehavior=hsa\n"))
        self.assertTrue(shipped.endswith(K.SHARD_SPICEINIT_PIN + "\n"))
        self.assertEqual(shipped, K.deck_spiceinit("set ngbehavior=hsa\n", deck_count=2, max_workers=8))
        self.assertEqual(prov["job"]["spiceinit_pin"], "set num_threads=1")
        self.assertIn("The shipped `.spiceinit` appends `set num_threads=1` for each deck",
                      K.execution_note(prov))

    def test_lone_deck_keeps_the_repo_file_byte_for_byte(self):
        for jobs in (1, 8):
            with self.subTest(jobs=jobs):
                shipped, prov = self.shipped(jobs=jobs, ids=("tt_27C_1.80V",))
                self.assertEqual(shipped, "set ngbehavior=hsa\n")
                self.assertIsNone(prov["job"]["spiceinit_pin"])
                self.assertNotIn("num_threads", K.execution_note(prov))

    def test_a_one_deck_pool_ships_the_repo_file_byte_for_byte(self):
        shipped, prov = self.shipped(jobs=1, ids=("tt_27C_1.80V", "ss_125C_1.62V"))
        self.assertEqual(shipped, "set ngbehavior=hsa\n")
        self.assertIsNone(prov["job"]["spiceinit_pin"])
        self.assertNotIn("num_threads", K.execution_note(prov))

    def test_omitted_pool_width_is_one_deck_each(self):
        self.assertEqual(K.deck_spiceinit("set ngbehavior=hsa\n", deck_count=2, max_workers=None),
                         K.deck_spiceinit("set ngbehavior=hsa\n", deck_count=2, max_workers=8))
        self.assertEqual(K.deck_spiceinit("set ngbehavior=hsa\n", deck_count=1, max_workers=None),
                         "set ngbehavior=hsa\n")
        self.assertEqual(K.deck_spiceinit("set ngbehavior=hsa", deck_count=1, max_workers=None),
                         "set ngbehavior=hsa")

    def test_shard_spiceinit_bytes_are_unchanged(self):
        # A resumed cp campaign's recovery compares its shipped init byte for
        # byte, so the deck variant is a separate function.
        repo = (SIM_DIR / "spiceinit").read_text()
        self.assertNotEqual(K.deck_spiceinit(repo, deck_count=2, max_workers=8), K.shard_spiceinit(repo))
        self.assertEqual(K.shard_spiceinit(repo).count(K.SHARD_SPICEINIT_PIN), 1)
        self.assertEqual(K.deck_spiceinit(repo, deck_count=2, max_workers=8).count(K.SHARD_SPICEINIT_PIN), 1)


LOCAL_PDK = str(PDK.pdk_root)

if __name__ == "__main__":
    unittest.main()
