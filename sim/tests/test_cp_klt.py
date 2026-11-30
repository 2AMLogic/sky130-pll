#!/usr/bin/env python3
"""PDK-free tests for the `klt sim` decks[] batch route of the `cp` campaign (issue #290)
and its sharded `cp` points (issue #625).

A fake `klt` runner reads each generated deck-list request and "simulates" it
by writing the unit trees and report a real `klt sim --backend batch` would
return (stdout/stderr streams and declared `wrdata` dumps), so the request
shape, the shard-to-unit ingest, executor selection, failure policy and the
unchanged reducer are exercised without a PDK, ngspice, AWS or a fleet.

    python3 -m unittest discover -s sim/tests -p 'test_cp_klt.py' -v
"""

from __future__ import annotations

import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

SIM_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SIM_DIR))
sys.path.insert(0, str(SIM_DIR / "tests"))

from harness import cp_klt as K  # noqa: E402
from harness import cpmeasure as cp_mod  # noqa: E402
from harness import corners  # noqa: E402
from harness import executor as executor_mod  # noqa: E402
from harness import runner  # noqa: E402
from pdk_fixture import make_resolved_pdk  # noqa: E402
from test_cpmeasure import MANIFEST as CP_MANIFEST, synth_dump  # noqa: E402

LOCAL_ROOT = "/fake/pdk-root"
PDK = make_resolved_pdk(pdk_root=Path(LOCAL_ROOT))
ENV = {"KLT_SIM_BACKEND": "batch"}

#: A patched netlist's source: the supply line the manifest's `supply_pattern`
#: finds (the shard control blocks are rebuilt at that voltage) and the `.lib`
#: line the corner pattern patches.
TB = (
    "* tb\nV1 VDD GND 1.8\n"
    f".lib {LOCAL_ROOT}/sky130A/libs.tech/combined/sky130.lib.spice tt\n"
    ".GLOBAL GND\n.end\n"
)
#: The `cp` test manifest as a campaign manifest: the #247-contract block of
#: `test_cpmeasure` (a 5 x 5 grid plus a 3-point diagnostic) with the two
#: patch patterns `runner.prepare_point` needs and a 77 s per-deck budget.
MANIFEST = {
    **copy.deepcopy(CP_MANIFEST),
    "corner_pattern": r"(\.lib\s+\S*sky130\.lib\.spice\s+)(\w+)",
    "supply_pattern": r"(V1 VDD GND )([0-9.]+)",
}
MANIFEST["cp"]["timeout_s"] = 77
SPEC = cp_mod.CpSpec.from_manifest(MANIFEST)
GRID = cp_mod.sweep_coordinates(SPEC)  # 25 main-grid coordinates


def netlist():
    return f"* tb\n.lib {LOCAL_ROOT}/sky130A/libs.tech/combined/sky130.lib.spice tt\n.end\n"


def point_units(root: Path, *ids: str):
    """PVT points patched exactly as a run patches them (`runner.prepare_point`):
    `ids` are `<corner>_<temp>C_<supply>V`, e.g. `tt_27C_1.80V`."""
    units = []
    for i in ids:
        corner, temp, supply = i.split("_")
        point = corners.PvtPoint(corner=corner, temp_c=float(temp[:-1]), supply_v=float(supply[:-1]))
        units.append(runner.prepare_point(MANIFEST, TB, point, root))
    return units


def make_units(root: Path, *ids: str):
    return point_units(root, *(ids or ("tt_27C_1.80V",)))


class FakeKlt:
    """A `subprocess.run` stand-in modelling `klt sim --backend batch` on a decks[] request."""

    def __init__(self, spec, mode=None):
        self.spec, self.mode, self.calls, self.requests = spec, mode, [], []

    def __call__(self, cmd, capture_output=True, text=True, timeout=None):
        self.calls.append(cmd)
        if cmd[1] == "--version":
            return SimpleNamespace(returncode=0, stdout="klt 9.9.9\n", stderr="")
        req_path = Path(cmd[2])
        outdir = Path(cmd[cmd.index("-o") + 1])
        if self.mode == "capacity":
            return SimpleNamespace(returncode=1, stdout="", stderr="batch_no_capacity: no capacity in any")
        if self.mode == "submit_failure":
            return SimpleNamespace(returncode=1, stdout="", stderr="batch backend failed: upload denied")
        if self.mode == "unsupported":
            return SimpleNamespace(returncode=1, stdout="", stderr="request.decks: unknown field; netlist is required")
        if self.mode == "corner_report":
            return SimpleNamespace(returncode=0, stdout=json.dumps({"corners": [], "mode": "corners"}), stderr="")
        if self.mode == "envelope":
            # klt's own refusal of a request before any launch: an over-ceiling
            # stated bound under `job_ceiling_check: enforce`.
            return SimpleNamespace(returncode=1, stderr="klt sim: error: backend 'batch' refused", stdout=json.dumps(
                {"schema_version": 1, "error": {"command": "sim", "code": "batch_job_ceiling_exceeded",
                                                 "message": "backend 'batch' refused before submission: "
                                                            "batch job bound 9000s ... exceeds max_job_seconds 3600s"}}))
        req = json.loads(req_path.read_text())
        self.requests.append((req, {d["id"]: (req_path.parent / d["deck"]).read_text() for d in req["decks"]}))
        units = []
        for d in req["decks"]:
            udir = outdir / d["id"]
            udir.mkdir(parents=True, exist_ok=True)
            exit_code, timed_out, status = 0, False, "pass"
            out = f"{cp_mod.COMPLETION_MARKER}\n"
            if self.mode == "shard_error" and d["id"].endswith("-s02"):
                exit_code, status, out = 1, "error", "Error: there aren't any circuits.\n"
            if self.mode == "shard_timeout" and d["id"].endswith("-s02"):
                exit_code, timed_out, status, out = None, True, "timeout", ""
            (udir / "stdout.bin").write_bytes(out.encode())
            (udir / "stderr.bin").write_bytes(b"")
            missing = []
            for i, name in enumerate(d["outputs"]):
                if self.mode == "missing_output" and i == 3:
                    missing.append(name)
                    continue
                (udir / name).write_text(self._dump(name))
            units.append({
                "id": d["id"], "status": status, "exit_code": exit_code, "timed_out": timed_out,
                "duration_s": 300.0 + len(units),
                "stdout": f"{d['id']}/stdout.bin", "stderr": f"{d['id']}/stderr.bin",
                "outputs": [n for n in d["outputs"] if n not in missing],
                "missing_outputs": missing, "diagnostics": [],
            })
        if self.mode == "drop_shard":
            units = [u for u in units if not u["id"].endswith("-s02")]
        if self.mode == "job_error":
            for u in units:
                u["status"] = "error"
                u["diagnostics"] = [{"code": "batch_poll_timeout", "message": "poll timed out"}]
        if self.mode == "runner_old":
            for u in units:
                u["status"] = "error"
                u["diagnostics"] = [{"code": "batch_job_failed", "message":
                                      "job command exited 1: request is missing required field: netlist"}]
        report = {"mode": "decks", "status": "ok", "units": units, "outdir": str(outdir),
                  "environment": {"engine_version": "ngspice-44", "max_workers": 8,
                                  "remote": {"job_id": f"job-{len(self.requests)}", "instance_type": "c7i.4xlarge",
                                             "lifecycle": "spot",
                                             "job_ceiling": {"basis": "caller_job_timeout", "job_bound_s": req["batch"].get("job_timeout_s"),
                                                             "max_job_seconds": 3600, "exceeds_ceiling": False}}}}
        return SimpleNamespace(returncode=0 if all(u["status"] == "pass" for u in units) else 4,
                               stdout=json.dumps(report), stderr="")

    def _dump(self, name):
        if name.endswith("cp_op.raw"):
            return "0 0.7 0.8 1e-05\n"
        pj = int(name.split("_p")[1][:2])
        return synth_dump(self.spec, self.spec.phase_offsets_s[pj])

    def sim_calls(self):
        return [c for c in self.calls if len(c) > 1 and c[1] == "sim"]


def make_backend(root, spec, klt, **kw):
    spiceinit = root / "spiceinit"
    spiceinit.write_text("set ngbehavior=hsa\n")
    environ = {"KLT_BATCH_PROVISION_SCRIPT": str(spiceinit), **ENV}
    kw.setdefault("max_workers", None)  # as executor.build builds a cp backend
    kw.setdefault("supply_pattern", MANIFEST["supply_pattern"])
    return K.CpBatchBackend(pdk=PDK, spiceinit=spiceinit, cp_spec=spec, klt="klt", runner=klt,
                            log=lambda *_: None, sleep=lambda _s: None, environ=environ, **kw)


def control_block(deck_text: str) -> list:
    """The deck's `.control ... .endc` lines."""
    lines = deck_text.splitlines()
    a, b = lines.index(".control"), lines.index(".endc")
    return lines[a:b + 1]


class ShardPlanTests(unittest.TestCase):
    def test_default_plan_partitions_the_grid_once_with_op_first_and_diagnostic_last(self):
        plan = K.shard_plan(SPEC)
        self.assertEqual([len(s.coordinates) for s in plan], [5, 5, 5, 5, 5])
        self.assertEqual([c for s in plan for c in s.coordinates], GRID)  # exactly once, in order
        self.assertEqual([s.include_op for s in plan], [True, False, False, False, False])
        self.assertEqual([s.include_diagnostic for s in plan], [False, False, False, False, True])
        self.assertEqual([s.deck_suffix for s in plan], ["-s00", "-s01", "-s02", "-s03", "-s04"])

    def test_knob_sets_the_shard_count_and_a_short_tail_is_kept(self):
        self.assertEqual(len(K.shard_plan(SPEC, 25)), 1)
        self.assertEqual(len(K.shard_plan(SPEC, 6)), 5)  # 6, 6, 6, 6, 1
        self.assertEqual(len(K.shard_plan(SPEC, 6)[-1].coordinates), 1)
        with self.assertRaises(K.CpBatchError):
            K.shard_plan(SPEC, 0)

    def test_shard_outputs_partition_the_points_dumps(self):
        plan = K.shard_plan(SPEC, 6)
        outs = [set(s.outputs(SPEC, "p-")) for s in plan]
        self.assertEqual(set().union(*outs), set(cp_mod.waveform_names(SPEC, "p-")))
        self.assertEqual(sum(len(o) for o in outs), len(cp_mod.waveform_names(SPEC, "p-")))
        self.assertIn("p-cp_op.raw", outs[0])
        self.assertTrue({n for n in outs[-1] if "cpdiag" in n})

    def test_stated_job_bound_covers_the_estimate_and_fits_the_default_ceiling(self):
        plan = K.shard_plan(SPEC)
        # 25 transients + op + 3 diagnostic at double = 32 x 60 s = 1920 s serial,
        # over min(5 shards, 4 assumed workers) = 480 s, x1.25 + 300 s.
        self.assertEqual(K.estimate_job_timeout_s(SPEC, plan), 900)
        pfd = cp_mod.CpSpec.from_manifest(json.loads((SIM_DIR / "pfd-cp" / "testbench" / "tb.json").read_text()))
        bound = K.estimate_job_timeout_s(pfd, K.shard_plan(pfd))
        self.assertLess(bound, 3600)  # the fleet's default `sim` whole-job ceiling
        self.assertGreaterEqual(bound, 135 * K.FLEET_TRANSIENT_S / 8)  # and above its 8-core wall time


class RequestShapeTests(unittest.TestCase):
    def test_a_point_is_one_request_of_shard_decks_whose_union_is_the_whole_sweep(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            klt = FakeKlt(SPEC)
            (unit,) = make_units(root)
            make_backend(root, SPEC, klt).stage([unit])
            (req, decks), = klt.requests
            cid = unit.corner_id
        ids = [cid + s.deck_suffix for s in K.shard_plan(SPEC)]
        self.assertEqual([x["id"] for x in req["decks"]], ids)
        outs = [x["outputs"] for x in req["decks"]]
        self.assertEqual(sum(outs, []), cp_mod.waveform_names(SPEC, f"{cid}-"))  # each dump once, in order
        for entry in req["decks"]:
            self.assertEqual(entry["deck"], f"{entry['id']}.spice")
            self.assertEqual(entry["timeout_s"], 77)  # the cp block's budget, per deck
            self.assertEqual(entry["inputs"], [{"path": ".spiceinit", "name": ".spiceinit"}])
        self.assertEqual(req["options"], {"timeout_s": 77})  # the pool is the fleet's own
        self.assertEqual(req["batch"], {"runner_version_check": "warn", "job_timeout_s": 900,
                                        "job_ceiling_check": "enforce"})
        for field in ("netlist", "corners", "analysis", "measurements", "monte_carlo"):
            self.assertNotIn(field, req)
        self.assertEqual(req["backend"], "batch")
        self.assertEqual(req["models"], {"pdk": "sky130A"})
        self.assertEqual(len(klt.sim_calls()), 1)

    def test_each_shard_deck_is_the_points_netlist_with_its_share_of_the_control_block(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            klt = FakeKlt(SPEC)
            (unit,) = make_units(root)
            make_backend(root, SPEC, klt).stage([unit])
            (req, decks), = klt.requests
            cid = unit.corner_id
        vdd = 1.8
        whole = cp_mod.build_cp_control_block(SPEC, vdd, f"{cid}-")
        self.assertIn(whole, unit.netlist_text)  # the local deck carries the whole point
        header = unit.netlist_text.replace(whole, "").replace(LOCAL_ROOT, "$PDK_ROOT")
        all_tran = [ln for ln in whole.splitlines() if ln.startswith(("alter VCLAMP", "tran ", "wrdata "))]
        seen = []
        for shard in K.shard_plan(SPEC):
            deck = decks[cid + shard.deck_suffix]
            block = shard.control_block(SPEC, vdd, f"{cid}-")
            self.assertEqual(deck.replace(block, "").replace(LOCAL_ROOT, "$PDK_ROOT"), header)
            self.assertNotIn(LOCAL_ROOT, deck)
            self.assertIn(".lib $PDK_ROOT/sky130A/libs.tech", deck)
            self.assertIn(".temp 27", deck)
            self.assertTrue(deck.rstrip().endswith(".end"))
            self.assertEqual(control_block(deck), block.splitlines())
            self.assertEqual(block.splitlines()[0], ".control")
            self.assertIn('echo "sim/harness: analysis complete"', block.splitlines())
            self.assertIn("save i(vclamp) v(x1.up) v(x1.dnb) v(x1.nb) v(x1.pb) @r.x1.rbias[i]", block)
            seen += [ln for ln in block.splitlines() if ln.startswith(("alter VCLAMP", "tran ", "wrdata "))]
        self.assertEqual(seen, all_tran)  # the shards' transients are the whole point's, each once
        self.assertEqual(sum(ln.startswith(f"wrdata {cid}-cp_op.raw ") for ln in seen), 1)
        self.assertEqual(control_block(decks[cid + "-s00"])[4], "alter VCLAMP 0.9")  # the op at midrail, once
        self.assertEqual(sum(ln.startswith("tran ") for ln in seen), 25 + 3)

    def test_unit_netlist_text_is_untouched_by_staging(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (unit,) = make_units(root)
            before = unit.netlist_text
            make_backend(root, SPEC, FakeKlt(SPEC)).stage([unit])
            self.assertEqual(unit.netlist_text, before)
            self.assertIn(LOCAL_ROOT, before)
            self.assertNotIn(LOCAL_ROOT, unit.spice_path.read_text())  # the shipped whole-point deck

    def test_knob_changes_the_decks_per_point(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            klt = FakeKlt(SPEC)
            (unit,) = make_units(root)
            make_backend(root, SPEC, klt, transients_per_shard=25).stage([unit])
            (req, decks), = klt.requests
        self.assertEqual([x["id"] for x in req["decks"]], [f"{unit.corner_id}-s00"])
        self.assertEqual(req["decks"][0]["outputs"], cp_mod.waveform_names(SPEC, f"{unit.corner_id}-"))

    def test_submit_uses_batch_backend_and_never_local(self):
        with tempfile.TemporaryDirectory() as d:
            klt = FakeKlt(SPEC)
            make_backend(Path(d), SPEC, klt).stage(make_units(Path(d)))
        submit = klt.sim_calls()[0]
        self.assertEqual(submit[submit.index("--backend") + 1], "batch")
        self.assertEqual(submit[submit.index("--wait-for-capacity") + 1], "600")

    def test_each_point_is_its_own_request_and_job(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            klt = FakeKlt(SPEC)
            units = make_units(root, "tt_27C_1.62V", "ss_125C_1.62V")
            be = make_backend(root, SPEC, klt)
            be.stage(units)
            self.assertEqual(len(klt.requests), 2)
            for (req, decks), unit in zip(klt.requests, units):
                self.assertEqual(len(req["decks"]), 5)
                self.assertTrue(all(x["id"].startswith(unit.corner_id + "-s") for x in req["decks"]))
                first = decks[f"{unit.corner_id}-s00"]
                self.assertIn(f".temp {unit is units[1] and 125 or 27}", first)
                self.assertIn(f"sky130.lib.spice {unit is units[1] and 'ss' or 'tt'}", first)
                self.assertIn("alter VCLAMP 0.162", first)  # 0.1 x 1.62 V: the point's own supply
            prov = be.provenance()
            note = K.execution_note(prov)
        job = prov["job"]
        self.assertEqual(job["job_ids"], ["job-1", "job-2"])
        self.assertIsNone(job["job_id"])
        self.assertEqual(job["job_count"], 2)
        self.assertEqual(job["unit_count"], 2)
        self.assertEqual(job["deck_count"], 10)
        self.assertIn("`job-1`, `job-2`", note)
        self.assertIn("c7i.4xlarge", note)

    def test_provenance_records_klt_version_job_and_sharding(self):
        with tempfile.TemporaryDirectory() as d:
            be = make_backend(Path(d), SPEC, FakeKlt(SPEC))
            be.stage(make_units(Path(d)))
            prov = be.provenance()
            note = K.execution_note(prov)
        job = prov["job"]
        self.assertEqual(prov["executor"], "batch")
        self.assertEqual(job["installed_klt_version"], "klt 9.9.9")
        self.assertEqual(job["job_id"], "job-1")
        self.assertEqual(job["job_ids"], ["job-1"])
        self.assertEqual(job["instance_type"], "c7i.4xlarge")
        self.assertEqual(job["deck_count"], 5)
        sh = job["sharding"]
        self.assertEqual((sh["shards_per_point"], sh["transients_per_shard"], sh["transient_count"]), (5, 5, 25))
        self.assertEqual(sh["job_timeout_s"], 900)
        self.assertEqual(sh["max_workers"], [8])
        self.assertEqual(sh["job_ceiling"]["basis"], "caller_job_timeout")
        self.assertEqual(sh["shard_duration_s"], {"min": 300.0, "max": 304.0, "sum": 1510.0})
        for text in ("job-1", "5 shard decks", "at most 5", "900 s whole-job bound",
                     "`batch.job_ceiling_check` to `enforce`", "the report shows 8",
                     "min 300 s / max 304 s", "klt 9.9.9"):
            self.assertIn(text, note)


class IngestTests(unittest.TestCase):
    def stage(self, mode=None, **kw):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        klt = FakeKlt(SPEC, mode=mode)
        be = make_backend(root, SPEC, klt, **kw)
        (unit,) = make_units(root)
        be.stage([unit])
        return root, klt, be, unit

    def test_returned_dumps_reduce_through_cpmeasure_like_a_local_run(self):
        root, klt, be, unit = self.stage()
        outcome = be.execute(unit)
        passed, reason = runner.judge(outcome, unit.completion_marker, unit.timeout_s)
        self.assertTrue(passed, reason)
        self.assertEqual(outcome.returncode, 0)
        (result,), ok, why = runner._reduce_cp_measurements(SPEC, 1.8, root, f"{unit.corner_id}-")
        self.assertTrue(ok, why)
        self.assertEqual(len(result.points), 25)
        self.assertTrue(result.op.available)
        self.assertEqual(len(result.diagnostic_points), 3)
        for name in cp_mod.waveform_names(SPEC, f"{unit.corner_id}-"):
            self.assertTrue((root / name).is_file(), name)
        log = unit.log_path.read_text()
        for shard in K.shard_plan(SPEC):  # every shard's stream, headed by its deck id
            self.assertIn(f"===== {unit.corner_id}{shard.deck_suffix} =====", log)
        self.assertEqual(log.count(cp_mod.COMPLETION_MARKER), 5)
        self.assertEqual(unit.spice_path.read_text(), unit.netlist_text.replace(LOCAL_ROOT, "$PDK_ROOT"))
        self.assertFalse((root / K.BATCH_DIR / unit.corner_id / "out").exists())  # collected tree dropped
        self.assertTrue((root / K.BATCH_DIR / unit.corner_id / K.REQUEST_NAME).is_file())
        self.assertTrue((root / K.BATCH_DIR / unit.corner_id / "report.json").is_file())

    def test_a_shard_with_a_nonzero_exit_fails_the_point_through_the_judge(self):
        root, klt, be, unit = self.stage("shard_error")
        outcome = be.execute(unit)
        passed, reason = runner.judge(outcome, unit.completion_marker, unit.timeout_s)
        self.assertFalse(passed)
        self.assertIn("ngspice reported: Error: there aren't any circuits.", reason)
        self.assertNotEqual(outcome.returncode, 0)
        self.assertFalse(outcome.timed_out)

    def test_a_shard_that_timed_out_fails_the_point_as_a_timeout(self):
        root, klt, be, unit = self.stage("shard_timeout")
        outcome = be.execute(unit)
        passed, reason = runner.judge(outcome, unit.completion_marker, unit.timeout_s)
        self.assertFalse(passed)
        self.assertIn("timeout", reason)
        self.assertTrue(outcome.timed_out)
        self.assertEqual(outcome.returncode, -1)

    def test_a_shard_lacking_a_declared_output_fails_the_point_explicitly(self):
        root, klt, be, unit = self.stage("missing_output")
        outcome = be.execute(unit)
        self.assertIn("missing_outputs", outcome.log_text)
        _, ok, why = runner._reduce_cp_measurements(SPEC, 1.8, root, f"{unit.corner_id}-")
        self.assertFalse(ok)
        self.assertIn("no CP waveform dump", why)

    def test_a_shard_missing_from_the_report_raises(self):
        with self.assertRaises(K.CpBatchError) as cm:
            self.stage("drop_shard")
        self.assertIn("shard missing from the deck-list report", str(cm.exception))


class FailurePathTests(unittest.TestCase):
    def stage(self, mode, **kw):
        with tempfile.TemporaryDirectory() as d:
            klt = FakeKlt(SPEC, mode=mode)
            be = make_backend(Path(d), SPEC, klt, **kw)
            be.stage(make_units(Path(d)))
            return be, klt

    def assert_no_local_ngspice(self, klt):
        for c in klt.calls:
            self.assertNotIn("ngspice", c[0])
            if len(c) > 1 and c[1] == "sim":
                self.assertEqual(c[c.index("--backend") + 1], "batch")

    def test_submit_failure_raises_with_the_error(self):
        with self.assertRaises(K.CpBatchError) as cm:
            self.stage("submit_failure")
        self.assertIn("upload denied", str(cm.exception))

    def test_capacity_refusal_retries_then_raises_without_local_fallback(self):
        with tempfile.TemporaryDirectory() as d:
            klt = FakeKlt(SPEC, mode="capacity")
            be = make_backend(Path(d), SPEC, klt, capacity_retries=2)
            with self.assertRaises(K.CpBatchError) as cm:
                be.stage(make_units(Path(d)))
            self.assertIn("capacity", str(cm.exception))
            self.assertEqual(len(klt.sim_calls()), 3)  # 1 + 2 retries
            self.assert_no_local_ngspice(klt)

    def test_an_over_ceiling_request_is_refused_by_klt_before_launch_not_run_locally(self):
        with self.assertRaises(K.CpBatchError) as cm:
            self.stage("envelope")
        self.assertIn("batch_job_ceiling_exceeded", str(cm.exception))
        self.assertIn("max_job_seconds 3600s", str(cm.exception))
        self.assertNotIsInstance(cm.exception, K.DecksUnsupported)

    def test_decks_unsupported_is_named_not_run_locally(self):
        for mode in ("unsupported", "corner_report"):
            with self.subTest(mode=mode), self.assertRaises(K.DecksUnsupported):
                self.stage(mode)

    def test_fleet_runner_without_decks_support_is_named(self):
        with self.assertRaises(K.DecksUnsupported) as cm:
            self.stage("runner_old")
        self.assertIn("fleet runner", str(cm.exception))

    def test_batch_level_shard_diagnostic_raises(self):
        with self.assertRaises(K.CpBatchError) as cm:
            self.stage("job_error")
        self.assertIn("batch_poll_timeout", str(cm.exception))

    def test_missing_provision_script_or_klt_raises_before_any_submit(self):
        with tempfile.TemporaryDirectory() as d:
            klt = FakeKlt(SPEC)
            be = make_backend(Path(d), SPEC, klt)
            be._environ = {}
            with self.assertRaises(K.CpBatchError):
                be.stage(make_units(Path(d)))
            self.assertEqual(klt.calls, [])

    def test_execute_never_runs_an_unstaged_unit_locally(self):
        with tempfile.TemporaryDirectory() as d:
            be = make_backend(Path(d), SPEC, FakeKlt(SPEC))
            (unit,) = make_units(Path(d))
            with self.assertRaises(K.CpBatchError):
                be.execute(unit)

    def test_no_caller_of_the_failure_paths_reaches_ngspice(self):
        for mode in ("submit_failure", "envelope", "unsupported", "corner_report", "runner_old", "job_error",
                     "drop_shard", "shard_error", "shard_timeout"):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as d:
                klt = FakeKlt(SPEC, mode=mode)
                be = make_backend(Path(d), SPEC, klt)
                try:
                    be.stage(make_units(Path(d)))
                except K.CpBatchError:
                    pass
                self.assert_no_local_ngspice(klt)


class ShardHelperTests(unittest.TestCase):
    def test_replace_control_block_needs_exactly_one_block(self):
        deck = "a\n.control\nx\n.endc\nb\n"
        self.assertEqual(K.replace_control_block(deck, ".control\ny\n.endc\n"), "a\n.control\ny\n.endc\nb\n")
        for bad in ("a\nb\n", ".control\nx\n.endc\n.control\ny\n.endc\n"):
            with self.assertRaises(K.CpBatchError):
                K.replace_control_block(bad, ".control\ny\n.endc\n")

    def test_supply_is_read_through_the_manifest_pattern(self):
        self.assertEqual(K.supply_v_of("V1 VDD GND 1.62\n", MANIFEST["supply_pattern"], "x"), 1.62)
        with self.assertRaisesRegex(K.CpBatchError, "supply_pattern"):
            K.supply_v_of("V1 VDD GND 1.8\n", None, "x")
        with self.assertRaisesRegex(K.CpBatchError, "matched nothing"):
            K.supply_v_of("nothing here\n", MANIFEST["supply_pattern"], "x")

    def test_a_point_without_a_control_block_cannot_be_staged(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            bare = executor_mod.NgspiceUnit(corner_id="tt_27c_1.80v", netlist_text=netlist(), work_dir=root,
                                            completion_marker=cp_mod.COMPLETION_MARKER, timeout_s=77)
            with self.assertRaises(K.CpBatchError):
                make_backend(root, SPEC, FakeKlt(SPEC)).stage([bare])


class SelectionTests(unittest.TestCase):
    CP = {"cp": {"x": 1}}

    def test_cp_on_batch_host_routes_to_batch_by_default(self):
        self.assertEqual(executor_mod.resolve_name(None, self.CP, ENV), "batch")

    def test_cp_off_batch_host_and_non_cp_stay_local(self):
        self.assertEqual(executor_mod.resolve_name(None, self.CP, {}), "local")
        self.assertEqual(executor_mod.resolve_name(None, {}, ENV), "local")

    def test_explicit_local_is_honoured(self):
        self.assertEqual(executor_mod.resolve_name("local", self.CP, ENV), "local")

    def test_remote_for_cp_on_batch_host_is_refused(self):
        with self.assertRaises(executor_mod.ExecutorRefused):
            executor_mod.resolve_name("remote", self.CP, ENV)
        with self.assertRaises(executor_mod.ExecutorRefused):
            executor_mod.resolve_name(None, {**self.CP, "executor": "remote"}, ENV)

    def test_batch_for_non_cp_manifest_is_refused(self):
        with self.assertRaises(executor_mod.ExecutorRefused):
            executor_mod.resolve_name("batch", {}, ENV)

    def test_batch_for_fmax_shaped_manifest_stays_refused_here(self):
        # The Fmax driver resolves `batch` itself (fmax_cli); the shared
        # resolver is deliberately not widened (#417).
        fmax_like = {"search": {}, "moduli": [], "criterion": {}}
        with self.assertRaises(executor_mod.ExecutorRefused):
            executor_mod.resolve_name("batch", fmax_like, ENV)

    def test_build_batch_returns_the_sharded_cp_backend(self):
        be = executor_mod.build("batch", pdk=PDK, spiceinit=Path("x"), jobs=8, manifest=MANIFEST)
        self.assertIsInstance(be, K.CpBatchBackend)
        self.assertIsNone(be.max_workers)  # the pool is the fleet instance's own
        self.assertEqual(be.transients_per_shard, K.DEFAULT_TRANSIENTS_PER_SHARD)
        self.assertEqual(be._supply_pattern, MANIFEST["supply_pattern"])
        be15 = executor_mod.build("batch", pdk=PDK, spiceinit=Path("x"), jobs=8, manifest=MANIFEST,
                                  transients_per_shard=15)
        self.assertEqual(be15.transients_per_shard, 15)

    def test_build_batch_for_a_measure_manifest_keeps_its_explicit_pool(self):
        man = json.loads((SIM_DIR / "loop-ripple" / "testbench" / "tb.json").read_text())
        be = executor_mod.build("batch", pdk=PDK, spiceinit=Path("x"), jobs=8, manifest=man)
        self.assertEqual(be.max_workers, 2)
        self.assertIsNone(be._supply_pattern)


if __name__ == "__main__":
    unittest.main()
