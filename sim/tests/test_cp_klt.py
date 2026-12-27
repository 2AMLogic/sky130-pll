#!/usr/bin/env python3
"""PDK-free tests for the `klt sim` decks[] batch route of the `cp` campaign (issue #290),
its sharded `cp` points (issue #625), the `ac` campaign `sim/loop-ac`, and the
bare-`.tran` plumbing campaign `sim/pll` (issue #653).

A fake `klt` runner reads each generated deck-list request and "simulates" it
by writing the unit trees and report a real `klt sim --backend batch` would
return (stdout/stderr streams and declared `wrdata` dumps), so the request
shape, the shard-to-unit ingest, executor selection, failure policy and the
unchanged reducer are exercised without a PDK, ngspice, AWS or a fleet.

    python3 -m unittest discover -s sim/tests -p 'test_cp_klt.py' -v
"""

from __future__ import annotations

import contextlib
import copy
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

SIM_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SIM_DIR))
sys.path.insert(0, str(SIM_DIR / "tests"))

from harness import acmeasure as ac_mod  # noqa: E402
from harness import checkpoint as checkpoint_mod  # noqa: E402
from harness import cli  # noqa: E402
from harness import cp_klt as K  # noqa: E402
from harness import cpmeasure as cp_mod  # noqa: E402
from harness import corners  # noqa: E402
from harness import executor as executor_mod  # noqa: E402
from harness import report as report_mod  # noqa: E402
from harness import runner  # noqa: E402
from harness.corners import PvtPoint  # noqa: E402
from pdk_fixture import make_resolved_pdk  # noqa: E402
from test_acmeasure import sample_response  # noqa: E402
from test_cpmeasure import MANIFEST as CP_MANIFEST, synth_dump  # noqa: E402
from test_klt_submit import (  # noqa: E402
    COLLECT_ERROR, WAIT_REFUSALS, cancelled_after_wait, collection_failure_after_wait,
    plain_collection_failure,
)

LOCAL_ROOT = "/fake/pdk-root"
PDK = make_resolved_pdk(pdk_root=Path(LOCAL_ROOT))
ENV = {"KLT_SIM_BACKEND": "batch"}
#: The pool the fleet's deck-list runner gave every request on 2026-11-30,
#: whatever `options.max_workers` asked for (its klt 0.9.0 ignored it): the
#: pool `--batch-in-job-workers` names when a runner gives fewer than asked.
OLD_RUNNER_POOL = 2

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
#: patch patterns `runner.prepare_point` needs. The largest deck exercised
#: here (ten transients plus the operating point, 1562 s at `FLEET_TRANSIENT_S`)
#: fits the 1620 s budget, as does the three-re-run diagnostic deck (852 s).
MANIFEST = {
    **copy.deepcopy(CP_MANIFEST),
    "corner_pattern": r"(\.lib\s+\S*sky130\.lib\.spice\s+)(\w+)",
    "supply_pattern": r"(V1 VDD GND )([0-9.]+)",
}
MANIFEST["cp"]["timeout_s"] = 1620
SPEC = cp_mod.CpSpec.from_manifest(MANIFEST)
GRID = cp_mod.sweep_coordinates(SPEC)  # 25 main-grid coordinates


def netlist():
    return f"* tb\n.lib {LOCAL_ROOT}/sky130A/libs.tech/combined/sky130.lib.spice tt\n.end\n"


REFUSED = ("batch backend failed: error: 12 vCPU(s) already running + 8 requested exceeds "
           "BATCH_MAX_VCPU=16")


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


def bare_netlist():
    """A plumbing testbench as `sim/pll`'s netlists: the schematic carries
    its own `.tran` card (and the `.print` that makes it run in batch mode);
    the harness injects nothing."""
    return (f"* tb\nV1 VDD GND 1.8\n"
            f".lib {LOCAL_ROOT}/sky130A/libs.tech/combined/sky130.lib.spice tt\n"
            ".tran 50p 200n\n.print tran v(CLK)\n.end\n")


def campaign_manifest(slug: str) -> dict:
    return json.loads((SIM_DIR / slug / "testbench" / "tb.json").read_text())


def fake_environ(root: Path) -> dict:
    spiceinit = root / "spiceinit"
    spiceinit.write_text("set ngbehavior=hsa\n")
    return {"KLT_BATCH_PROVISION_SCRIPT": str(spiceinit), **ENV}


class FakeKlt:
    """A `subprocess.run` stand-in modelling `klt sim --backend batch` on a decks[] request."""

    def __init__(self, spec, mode=None, outdir_object=False):
        self.spec, self.mode, self.calls, self.requests = spec, mode, [], []
        # klt >= schema_version 4 (klayout-tools#9226) reports `outdir` as a
        # `{path, scope}` object that never carries the absolute path.
        self.outdir_object = outdir_object

    def __call__(self, cmd, capture_output=True, text=True, timeout=None):
        self.calls.append(cmd)
        if cmd[1] == "--version":
            return SimpleNamespace(returncode=0, stdout="klt 9.9.9\n", stderr="")
        req_path = Path(cmd[2])
        outdir = Path(cmd[cmd.index("-o") + 1])
        if self.mode == "capacity":
            return SimpleNamespace(returncode=1, stdout="", stderr="batch_no_capacity: no capacity in any")
        if callable(self.mode):
            return self.mode(f"job-{len(self.sim_calls())}")
        if self.mode == "capacity_envelope":
            return SimpleNamespace(returncode=1, stderr="", stdout=json.dumps(
                {"schema_version": 1, "error": {"command": "sim", "code": "batch_no_capacity",
                                                "limit": "shared_vcpu_budget", "message": REFUSED}}))
        if self.mode == "capacity_string_error":
            return SimpleNamespace(returncode=1, stdout='{"error": "batch_no_capacity"}', stderr=(
                "klt: batch job klt-sim-1 submitting to x\nbatch_no_capacity: all workers busy\n"))
        if self.mode == "capacity_staged":
            job = f"klt-sim-{len(self.sim_calls()):012x}"
            return SimpleNamespace(returncode=1, stdout="", stderr=(
                f"klt: batch job {job} submitting to <bucket>/jobs/{job}\n" + json.dumps({
                    "schema_version": 1, "error": {"command": "sim", "code": "batch_no_capacity",
                                                   "limit": "shared_vcpu_budget",
                                                   "message": REFUSED}}, indent=2) + "\n"))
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
        is_cp = isinstance(self.spec, cp_mod.CpSpec)
        units = []
        for d in req["decks"]:
            udir = outdir / d["id"]
            udir.mkdir(parents=True, exist_ok=True)
            exit_code, timed_out, status = 0, False, ("pass" if is_cp else "ok")
            out = self._stdout(d)
            if self.mode == "shard_error" and d["id"].endswith("-s02"):
                exit_code, status, out = 1, "error", "Error: there aren't any circuits.\n"
            if self.mode == "shard_timeout" and d["id"].endswith("-s02"):
                exit_code, timed_out, status, out = None, True, "timeout", ""
            if self.mode == "shard_missing_marker" and d["id"].endswith("-s02"):
                out = ""
            (udir / "stdout.bin").write_bytes(out.encode())
            (udir / "stderr.bin").write_bytes(b"")
            missing = []
            for i, name in enumerate(d["outputs"]):
                if self.mode == "missing_output" and i == 3:
                    missing.append(name)
                    continue
                (udir / name).write_text(self._dump(name))
            entry = {
                "id": d["id"], "status": status, "exit_code": exit_code, "timed_out": timed_out,
                "duration_s": (300.0 + len(units)) if is_cp else 12.5,
                "deck": d["deck"], "deck_sha256": report_mod.sha256_file(req_path.parent / d["deck"]),
                "stdout": f"{d['id']}/stdout.bin", "stderr": f"{d['id']}/stderr.bin",
                "outputs": [n for n in d["outputs"] if n not in missing],
                "missing_outputs": missing, "diagnostics": [],
            }
            units.append(entry)
            # klt 0.10.0 writes a completion record in each returned unit tree.
            key = {
                "engine": "ngspice", "deck": d["deck"], "deck_sha256": entry["deck_sha256"],
                "inputs": {i["name"]: report_mod.sha256_file(req_path.parent / i["path"])
                           for i in d["inputs"]},
                "includes": {}, "outputs": sorted(d["outputs"]), "timeout_s": d["timeout_s"],
            }
            (udir / "unit.json").write_text(json.dumps({
                "record_version": 1, "key": key, "result": entry,
                "output_sha256": {name: report_mod.sha256_file(udir / name) for name in entry["outputs"]},
            }))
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
        remote = {"job_id": f"job-{len(self.requests)}", "instance_type": "c7i.4xlarge",
                  "lifecycle": "spot"}
        env = {"engine_version": "ngspice-44", "remote": remote}
        if is_cp:
            # The pool the fleet's deck-list runner reports from klt 0.10.0
            # on: the one the request asks for (measured 2026-12-25).
            env["max_workers"] = req["options"]["max_workers"]
            remote["job_ceiling"] = {
                "basis": "caller_job_timeout", "job_bound_s": req["batch"].get("job_timeout_s"),
                "max_job_seconds": 3600, "exceeds_ceiling": False,
            }
        report = {"mode": "decks", "status": "ok", "units": units,
                  "outdir": ({"path": None, "scope": "external"} if self.outdir_object else str(outdir)),
                  "environment": env}
        return SimpleNamespace(returncode=0 if all(u["status"] in ("ok", "pass") for u in units) else 4,
                               stdout=json.dumps(report), stderr="")

    def _stdout(self, deck) -> str:
        return f"{cp_mod.COMPLETION_MARKER}\n"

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
    def test_default_plan_partitions_the_grid_once_with_op_first_and_the_reruns_alone(self):
        plan = K.shard_plan(SPEC)
        self.assertEqual([len(s.coordinates) for s in plan], [3] * 8 + [1, 0])
        self.assertEqual([c for s in plan for c in s.coordinates], GRID)  # exactly once, in order
        self.assertEqual([s.include_op for s in plan], [True] + [False] * 9)
        self.assertEqual([s.include_diagnostic for s in plan], [False] * 9 + [True])
        self.assertEqual([s.is_diagnostic for s in plan], [False] * 9 + [True])
        self.assertEqual([s.deck_suffix for s in plan], [f"-s{k:02d}" for k in range(9)] + ["-diag"])

    def test_knob_sets_the_shard_count_and_a_short_tail_is_kept(self):
        self.assertEqual([len(s.coordinates) for s in K.shard_plan(SPEC, 25)], [25, 0])
        self.assertEqual([len(s.coordinates) for s in K.shard_plan(SPEC, 6)], [6, 6, 6, 6, 1, 0])
        self.assertEqual(K.shard_plan(SPEC, 6)[-2].deck_suffix, "-s04")  # the short tail is a shard
        self.assertEqual(K.shard_plan(SPEC, 6)[-1].deck_suffix, "-diag")  # the re-runs follow it, alone
        with self.assertRaises(K.CpBatchError):
            K.shard_plan(SPEC, 0)

    def test_a_manifest_without_a_diagnostic_block_gets_no_diagnostic_deck(self):
        pfd = cp_mod.CpSpec.from_manifest(json.loads((SIM_DIR / "pfd-cp" / "testbench" / "tb.json").read_text()))
        plan = K.shard_plan(pfd)
        # Issue #876: the 135-transient point is 45 three-transient shards.
        self.assertEqual([len(s.coordinates) for s in plan], [3] * 45)
        self.assertFalse(any(s.is_diagnostic or s.include_diagnostic for s in plan))
        self.assertEqual([s.deck_suffix for s in plan][:2], ["-s00", "-s01"])
        self.assertEqual(plan[-1].deck_suffix, "-s44")
        self.assertEqual([s.include_op for s in plan], [True] + [False] * 44)

    def test_shard_outputs_partition_the_points_dumps(self):
        plan = K.shard_plan(SPEC, 6)
        outs = [set(s.outputs(SPEC, "p-")) for s in plan]
        self.assertEqual(set().union(*outs), set(cp_mod.waveform_names(SPEC, "p-")))
        self.assertEqual(sum(len(o) for o in outs), len(cp_mod.waveform_names(SPEC, "p-")))
        self.assertIn("p-cp_op.raw", outs[0])
        self.assertEqual(outs[-1], {"p-cpdiag_v02_p01.raw", "p-cpdiag_v02_p02.raw", "p-cpdiag_v02_p03.raw"})
        self.assertFalse(any({"p-cpdiag_v02_p01.raw"} & o for o in outs[:-1]))

    def test_stated_job_bound_uses_the_measured_pool_and_cost(self):
        plan = K.shard_plan(SPEC)
        # Indivisible deck costs at c = 142 s per transient: s00 = 4c = 568,
        # s01..s07 = 3c = 426, the short tail s08 = 142 and the diagnostic
        # deck = 3 x 2c = 852 (#870). On the measured pool (min(10 decks, 8
        # cores) = 8) eight decks get a worker each; the tail lands on a
        # 426 s worker and the diagnostic deck on another, so the makespan
        # is 426 + 852 = 1278 s, x1.25 + 300 s = 1898 s.
        self.assertEqual(K.MEASURED_IN_JOB_WORKERS, K.FLEET_PHYSICAL_CORES)
        self.assertEqual(K.estimate_job_timeout_s(SPEC, plan), 1898)
        # On the 2 workers the 0.9.0 runner gave every request: the busier
        # worker takes the operating-point deck, three more and the
        # diagnostic deck, 568 + 3 x 426 + 852 = 2698 s, x1.25 + 300 s = 3673 s.
        self.assertEqual(K.estimate_job_timeout_s(SPEC, plan, workers=OLD_RUNNER_POOL), 3673)

    def test_the_diagnostic_deck_is_priced_and_scheduled_like_any_other_deck(self):
        plan = K.shard_plan(SPEC)
        self.assertEqual([K.shard_cost_s(SPEC, s) for s in plan], [568] + [426] * 7 + [142, 852])
        # Without the diagnostic deck the same plan on 2 workers is 1846 s
        # (2608 s with margin and slack): the deck is counted, not
        # assumed away.
        self.assertEqual(K.estimate_job_timeout_s(SPEC, plan[:-1], workers=OLD_RUNNER_POOL), 2608)
        self.assertEqual(K.estimate_job_timeout_s(SPEC, plan, workers=OLD_RUNNER_POOL), 3673)
        res = json.loads((SIM_DIR / "pfd-cp-resolution" / "testbench" / "tb.json").read_text())
        res_spec = cp_mod.CpSpec.from_manifest(res)
        res_plan = K.shard_plan(res_spec)
        self.assertEqual([s.deck_suffix for s in res_plan], ["-s00", "-s01", "-diag"])
        self.assertEqual([K.shard_cost_s(res_spec, s) for s in res_plan], [568, 284, 852])
        self.assertEqual(K.requested_in_job_workers(res_plan), 3)
        # the diagnostic deck is the longest of three that each get a worker
        self.assertEqual(K.estimate_job_timeout_s(res_spec, res_plan), 1365)
        self.assertEqual(K.estimate_job_timeout_s(res_spec, res_plan, workers=1), 2430)  # one after the other

    def test_the_nominal_point_fits_the_default_ceiling_at_the_measured_pool(self):
        # The fleet could not finish the 135-transient point in one job on
        # 2026-11-30 (three jobs killed at 3600 s with 20 of 27 shards done):
        # its runner gave the request 2 workers, and at that pool the route
        # must state a bound the harness refuses rather than bill an hour and
        # lose everything. At the pool the runner gives since klt 0.10.0 (the
        # one asked for) the same point fits: it ran as 27 five-transient
        # shards on 2026-12-25 (job `klt-sim-9062aed27879`, `c7i.4xlarge`), and
        # as the 45 three-transient shards of the default it is bound at
        # 3495 s from the 142 s an `m6i.4xlarge` costs (issue #876).
        pfd = cp_mod.CpSpec.from_manifest(json.loads((SIM_DIR / "pfd-cp" / "testbench" / "tb.json").read_text()))
        plan = K.shard_plan(pfd)
        # On 2 workers one of them takes 23 of the 45 decks: 23 x 426 = 9798 s,
        # x1.25 + 300 s = 12548 s.
        old_runner = K.estimate_job_timeout_s(pfd, plan, workers=OLD_RUNNER_POOL)
        self.assertEqual(old_runner, 12548)
        self.assertGreater(old_runner, 3600)  # the fleet's default `sim` whole-job ceiling
        # On 8 workers: five waves of 8 and a wave of 5, so the busiest
        # worker runs six decks = 2556 s, x1.25 + 300 s = 3495 s.
        bound = K.estimate_job_timeout_s(pfd, plan)
        self.assertEqual(bound, 3495)
        self.assertLess(bound, 3600)
        self.assertGreaterEqual(bound, 135 * K.FLEET_TRANSIENT_S / K.FLEET_PHYSICAL_CORES)
        # The historical sizes at the same cost: five or four per shard is
        # bound at 3850 s whatever its wave pattern (27 decks: four waves;
        # 34: five) and refused; two per shard fits like three.
        for size, decks, bound_s in ((5, 27, 3850), (4, 34, 3850), (2, 68, 3495), (3, 45, 3495)):
            with self.subTest(size=size):
                sized = K.shard_plan(pfd, size)
                self.assertEqual(len(sized), decks)
                self.assertEqual(K.estimate_job_timeout_s(pfd, sized), bound_s)

    def test_bound_schedules_indivisible_shards_for_uneven_final_wave(self):
        # 135 transients at 14 per shard => the plan below (s00 also
        # carries op). On 8 workers, at least one worker must run two full
        # 14-transient decks before margin and slack. (A size the per-deck
        # guard refuses at this cost: the first deck is 2130 s. The scheduler
        # is what is under test here.)
        pfd = cp_mod.CpSpec.from_manifest(json.loads((SIM_DIR / "pfd-cp" / "testbench" / "tb.json").read_text()))
        plan = K.shard_plan(pfd, 14)
        self.assertEqual([len(s.coordinates) for s in plan], [14] * 9 + [9])
        bound = K.estimate_job_timeout_s(pfd, plan, workers=8)
        self.assertEqual(bound, 5270)
        self.assertGreater(bound, 2 * 14 * K.FLEET_TRANSIENT_S)

    def test_bound_caps_oversized_worker_override_at_requested_pool(self):
        # Asking for 45 assumed workers on 45 shards while the request caps
        # `options.max_workers` at 8 must still schedule onto at most 8 workers.
        pfd = cp_mod.CpSpec.from_manifest(json.loads((SIM_DIR / "pfd-cp" / "testbench" / "tb.json").read_text()))
        plan = K.shard_plan(pfd)
        at_8 = K.estimate_job_timeout_s(pfd, plan, workers=K.FLEET_PHYSICAL_CORES)
        at_45 = K.estimate_job_timeout_s(pfd, plan, workers=45)
        self.assertEqual(at_45, at_8)
        self.assertEqual(at_45, 3495)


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
            self.assertEqual(entry["timeout_s"], SPEC.timeout_s)
            self.assertEqual(entry["inputs"], [{"path": ".spiceinit", "name": ".spiceinit"}])
        self.assertEqual(req["options"], {"timeout_s": SPEC.timeout_s, "max_workers": 8})
        self.assertEqual(req["batch"], {"runner_version_check": "warn", "job_timeout_s": 1898,
                                        "job_ceiling_check": "enforce"})  # (426 + 852) s x1.25 + 300 s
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
        main = cp_mod.build_cp_control_block(SPEC, vdd, f"{cid}-", include_diagnostic=False)
        self.assertIn(main, unit.netlist_text)  # the unit's own deck: operating point and main grid
        self.assertNotIn("cpdiag", unit.netlist_text)  # ... and no re-run (#870)
        header = unit.netlist_text.replace(main, "").replace(LOCAL_ROOT, "$PDK_ROOT")
        whole = cp_mod.build_cp_control_block(SPEC, vdd, f"{cid}-")  # every line of the point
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
        reruns = control_block(decks[cid + "-diag"])
        self.assertNotIn("op", reruns)  # the re-runs alone: no operating point, no main-grid transient
        self.assertEqual(sum(ln.startswith("tran ") for ln in reruns), 3)
        self.assertEqual([ln.split()[1] for ln in reruns if ln.startswith("wrdata ")],
                         cp_mod.diagnostic_waveform_names(SPEC, f"{cid}-"))
        self.assertEqual(reruns[0], ".control")
        self.assertIn('echo "sim/harness: analysis complete"', reruns)
        # the same deck the local route patches for its own invocation, PDK root aside
        (deck,) = unit.extra_decks
        self.assertEqual(deck.suffix, "-diag")
        self.assertEqual(decks[cid + "-diag"], K.reroot_pdk(deck.netlist_text, LOCAL_ROOT))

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
        # 25 transients at 10 per shard: two full shards, a tail of 5, then
        # the re-runs alone. The first deck (11 x 142 s = 1562 s) is the
        # largest that still fits the fixture's 1620 s budget.
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            klt = FakeKlt(SPEC)
            (unit,) = make_units(root)
            make_backend(root, SPEC, klt, transients_per_shard=10).stage([unit])
            (req, decks), = klt.requests
        self.assertEqual([x["id"] for x in req["decks"]],
                         [f"{unit.corner_id}-s00", f"{unit.corner_id}-s01", f"{unit.corner_id}-s02",
                          f"{unit.corner_id}-diag"])
        self.assertEqual([len(s.coordinates) for s in K.shard_plan(SPEC, 10)], [10, 10, 5, 0])
        # the decks' dumps are the whole point's, each once, in order
        self.assertEqual(sum((x["outputs"] for x in req["decks"]), []),
                         cp_mod.waveform_names(SPEC, f"{unit.corner_id}-"))

    def test_pool_asked_for_is_one_worker_per_shard_capped_at_the_fleet_instance_cores(self):
        # What the request asks for, and what the fleet's runner (from klt
        # 0.10.0) gives it. On 2026-11-30 the runner ignored the option and
        # ran 2 whatever this said; the bound is stated from the measured
        # pool (see the bound tests), and the record carries both numbers.
        pfd = json.loads((SIM_DIR / "pfd-cp" / "testbench" / "tb.json").read_text())
        pfd.update(corner_pattern=MANIFEST["corner_pattern"], supply_pattern=MANIFEST["supply_pattern"])
        spec = cp_mod.CpSpec.from_manifest(pfd)
        self.assertEqual(len(K.shard_plan(spec)), 45)
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            klt = FakeKlt(spec)
            (unit,) = [runner.prepare_point(pfd, TB, corners.PvtPoint("tt", 27.0, 1.8), root)]
            # Two per shard is the smallest size that still fits the ceiling
            # (3495 s, like the default): 68 decks, one transient in the tail.
            make_backend(root, spec, klt, transients_per_shard=2).stage([unit])
            (req, decks), = klt.requests
        self.assertEqual(len(req["decks"]), 68)  # 135 / 2 = 67 full shards + a tail of 1
        self.assertEqual(sum(l.startswith("tran ") for l in decks[f"{unit.corner_id}-s00"].splitlines()), 2)
        self.assertEqual(sum(l.startswith("tran ") for l in decks[f"{unit.corner_id}-s67"].splitlines()), 1)
        self.assertEqual(req["options"]["max_workers"], K.FLEET_PHYSICAL_CORES)
        self.assertEqual(req["options"]["timeout_s"], spec.shard_timeout_s)
        self.assertEqual(req["batch"]["job_timeout_s"], 3495)
        self.assertEqual(sum(len(x["outputs"]) for x in req["decks"]), 136)
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            klt = FakeKlt(spec)
            (unit,) = [runner.prepare_point(pfd, TB, corners.PvtPoint("tt", 27.0, 1.8), root)]
            # One deck is the serial cost whatever the pool: 136c = 19312 s x1.25 + 300 s,
            # refused like any other bound over the ceiling.
            with self.assertRaises(K.CpBatchError) as caught:
                make_backend(root, spec, klt, transients_per_shard=135).stage([unit])
        self.assertEqual(klt.sim_calls(), [])
        for text in ("1 shard decks", "24440 s", f"min(1, {K.FLEET_PHYSICAL_CORES})",
                     f"{unit.corner_id}-s00", "19312 s", "1800 s per-deck timeout"):
            self.assertIn(text, str(caught.exception))

    def _nominal_point(self, root):
        pfd = json.loads((SIM_DIR / "pfd-cp" / "testbench" / "tb.json").read_text())
        pfd.update(corner_pattern=MANIFEST["corner_pattern"], supply_pattern=MANIFEST["supply_pattern"])
        spec = cp_mod.CpSpec.from_manifest(pfd)
        (unit,) = [runner.prepare_point(pfd, TB, corners.PvtPoint("tt", 27.0, 1.8), root)]
        return pfd, spec, unit

    def test_five_and_four_transients_per_shard_are_refused_under_the_ceiling(self):
        # Issue #876. At 142 s per transient the sizes that fit at 90 s do
        # not: 27 five-transient decks (four waves) and 34 four-transient
        # decks (five waves) are each bound at 3850 s on the 8 workers the
        # request asks for, over the fleet's 3600 s ceiling. `klt` does not
        # enforce its ceiling for a deck-list request, so the harness refuses
        # the point itself: no submit, no deck written, no local run, and the
        # refusal names the bound, the ceiling and the knob that changes it.
        for size, decks in ((5, 27), (4, 34)):
            with self.subTest(size=size), tempfile.TemporaryDirectory() as d:
                root = Path(d)
                _, spec, unit = self._nominal_point(root)
                klt = FakeKlt(spec)
                self.assertEqual(len(K.shard_plan(spec, size)), decks)
                with self.assertRaises(K.CpBatchError) as caught:
                    make_backend(root, spec, klt, transients_per_shard=size).stage([unit])
                self.assertEqual(klt.sim_calls(), [])
                self.assertFalse((root / K.BATCH_DIR).exists())
                self.assertFalse(unit.log_path.exists())
            ceiling_s = executor_mod.BATCH_IMAGE_PROFILE_CEILING_S["sim"]
            message = str(caught.exception)
            for text in (f"{unit.corner_id}", "refusing to submit", f"its {decks} shard decks are bound at 3850 s",
                         "135 transients at 142 s each", "scheduled over 8 concurrent deck(s)",
                         f"{ceiling_s} s whole-job ceiling", "batch_job_timeout",
                         "--batch-transients-per-shard", f"min({decks}, {K.FLEET_PHYSICAL_CORES})"):
                self.assertIn(text, message)
            # the per-deck budget is not what refuses them: every deck fits it
            self.assertNotIn("per-deck timeout", message)

    def test_the_nominal_point_is_refused_before_anything_is_submitted_at_a_pool_that_cannot_finish_it(self):
        # What the fleet did on 2026-11-30: its deck-list runner gave the
        # request 2 workers whatever it asked for, and three 3600 s jobs each
        # came back with 20 of 27 shards and every unit `batch_job_timeout`.
        # `klt` does not enforce its ceiling for a deck-list request (a stated
        # 6420 s bound under `enforce` was launched and ran), so the harness
        # refuses the point itself: no submit, no deck written, no local run,
        # the cause and the knob named.
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            pfd, spec, unit = self._nominal_point(root)
            klt = FakeKlt(spec)
            with self.assertRaises(K.CpBatchError) as caught:
                make_backend(root, spec, klt, in_job_workers=OLD_RUNNER_POOL).stage([unit])
            self.assertEqual(klt.sim_calls(), [])
            self.assertFalse((root / K.BATCH_DIR).exists())
            self.assertFalse(unit.log_path.exists())
        message = str(caught.exception)
        ceiling_s = executor_mod.BATCH_IMAGE_PROFILE_CEILING_S["sim"]
        for text in ("tt_27c_1.80v", "refusing to submit", "45 shard decks", "12548 s",
                     "scheduled over 2 concurrent deck(s)",
                     f"{ceiling_s} s whole-job ceiling", "batch_job_timeout",
                     f"default {K.MEASURED_IN_JOB_WORKERS}", "--batch-in-job-workers",
                     f"min(45, {K.FLEET_PHYSICAL_CORES})"):
            self.assertIn(text, message)

    def test_the_nominal_point_is_refused_at_every_assumed_pool_below_the_one_it_asks_for(self):
        # Issue #876: at 142 s per transient the 135-transient point needs
        # all 8 workers it asks for. Six assumed workers bound the default
        # 45 decks at 4560 s and the point is refused before submission,
        # although the request would still have asked for 8; no shard size
        # and no smaller pool fits (below 8, even perfectly packed work is
        # over the ceiling).
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            pfd, spec, unit = self._nominal_point(root)
            klt = FakeKlt(spec)
            plan = K.shard_plan(spec)
            self.assertEqual(K.estimate_job_timeout_s(spec, plan, workers=6), 4560)
            for workers in range(1, K.FLEET_PHYSICAL_CORES):
                for size in (2, 3, 5):
                    with self.subTest(workers=workers, size=size):
                        self.assertGreater(
                            K.estimate_job_timeout_s(spec, K.shard_plan(spec, size), workers=workers), 3600)
            with self.assertRaises(K.CpBatchError) as caught:
                make_backend(root, spec, klt, in_job_workers=6).stage([unit])
            self.assertEqual(klt.sim_calls(), [])
            self.assertFalse((root / K.BATCH_DIR).exists())
        for text in ("45 shard decks", "bound at 4560 s", "scheduled over 6 concurrent deck(s)",
                     f"min(45, {K.FLEET_PHYSICAL_CORES})", "--batch-in-job-workers"):
            self.assertIn(text, str(caught.exception))

    def test_nominal_point_refuses_oversized_deck_even_when_job_fits(self):
        # Issue #876: 17 per shard is eight decks, each with a worker of its
        # own, so the job's bound (the first deck's 18 x 142 s = 2556 s,
        # x1.25 + 300 s) is 3495 s and fits the ceiling -- but that first
        # deck outruns its per-deck budget, and it is the deck the refusal
        # names, with the shard-size knob as the remedy.
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            _, spec, unit = self._nominal_point(root)
            plan = K.shard_plan(spec, 17)
            self.assertEqual([len(s.coordinates) for s in plan], [17] * 7 + [16])
            self.assertEqual(K.estimate_job_timeout_s(spec, plan), 3495)
            klt = FakeKlt(spec)
            backend = make_backend(root, spec, klt, transients_per_shard=17)
            unit.log_path.write_text("previous run\n")
            with self.assertRaises(K.CpBatchError) as caught:
                backend.stage_unit(unit)
            message = str(caught.exception)
            for detail in (f"{unit.corner_id}-s00", "2556 s", "1800 s", "--batch-transients-per-shard"):
                self.assertIn(detail, message)
            self.assertNotIn("whole-job ceiling", message)  # the job itself fits
            self.assertEqual(klt.sim_calls(), [])
            self.assertFalse((root / K.BATCH_DIR).exists())
            self.assertEqual(unit.log_path.read_text(), "previous run\n")

    def test_the_diagnostic_deck_is_checked_against_the_deck_timeout_on_its_own(self):
        # The re-runs are one deck (#870), priced at twice a transient each:
        # 3 x 2 x 142 s = 852 s. One transient per shard keeps every main-grid
        # deck at 284 s or less, so a 500 s budget is exceeded by the
        # diagnostic deck alone -- and it is that deck the refusal names, with
        # the remedy that applies to it (the shard-size knob cannot split it).
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (unit,) = make_units(root)
            unit = replace(unit, timeout_s=500)
            klt = FakeKlt(SPEC)
            with self.assertRaises(K.CpBatchError) as caught:
                make_backend(root, SPEC, klt, transients_per_shard=1).stage([unit])
            message = str(caught.exception)
            for detail in (f"{unit.corner_id}-diag", "852 s", "500 s", "one deck of their own"):
                self.assertIn(detail, message)
            self.assertNotIn("-s00", message)
            self.assertNotIn("--batch-transients-per-shard", message)
            self.assertEqual(klt.sim_calls(), [])
        # A budget that fits it exactly lets the same point be submitted.
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (unit,) = make_units(root)
            klt = FakeKlt(SPEC)
            make_backend(root, SPEC, klt, transients_per_shard=1).stage([replace(unit, timeout_s=852)])
            self.assertEqual(len(klt.requests), 1)

    def test_no_deck_holds_both_a_main_grid_transient_and_a_diagnostic_rerun(self):
        """Issue #870, batch path: a manifest with a `cp.diagnostic` block
        ships its re-runs in a deck of their own; no `decks[]` entry holds a
        main-grid transient and a re-run together, every dump keeps its name
        and is promised exactly once."""
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            klt = FakeKlt(SPEC)
            (unit,) = make_units(root)
            make_backend(root, SPEC, klt).stage([unit])
            (req, decks), = klt.requests
            cid = unit.corner_id
        main = {cp_mod.sweep_dump_name(vi, pj, f"{cid}-") for vi, pj in GRID}
        diag = set(cp_mod.diagnostic_waveform_names(SPEC, f"{cid}-"))
        self.assertEqual(main | diag | {f"{cid}-cp_op.raw"}, set(cp_mod.waveform_names(SPEC, f"{cid}-")))
        promised = []
        for entry in req["decks"]:
            block = control_block(decks[entry["id"]])
            wrdata = [ln.split()[1] for ln in block if ln.startswith("wrdata ")]
            self.assertEqual(entry["outputs"], wrdata)  # the deck promises what its block writes
            promised += wrdata
            self.assertFalse(set(wrdata) & main and set(wrdata) & diag, entry["id"])
            if set(wrdata) & diag:
                self.assertEqual(entry["id"], f"{cid}-diag")
                self.assertEqual(set(wrdata), diag)
        self.assertEqual(promised, cp_mod.waveform_names(SPEC, f"{cid}-"))  # each dump once, names unchanged
        self.assertEqual(len(promised), len(set(promised)))

    def test_the_default_pool_states_the_bound_and_lets_the_point_be_submitted(self):
        # What the fleet does since its runner honours `options.max_workers`
        # (klt 0.10.0), at the defaults of issue #876: with no knob at all the
        # nominal `pfd-cp` point is submitted as one request of 45
        # three-transient decks covering the 135 coordinates exactly once,
        # the operating point alone in the first, bound at 3495 s from the 8
        # workers it asks for; the bound, the assumption and the requested
        # pool all reach the record, and so do the per-deck budget, the
        # one-thread pin and the measured cost.
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            pfd, spec, unit = self._nominal_point(root)
            self.assertEqual((spec.timeout_s, spec.shard_timeout_s), (21600, 1800))
            klt = FakeKlt(spec)
            be = make_backend(root, spec, klt)
            self.assertEqual((be.transients_per_shard, be.in_job_workers), (3, K.MEASURED_IN_JOB_WORKERS))
            self.assertEqual(K.FLEET_TRANSIENT_S, 142)
            be.stage([unit])
            (req, decks), = klt.requests
            sh = be.provenance()["job"]["sharding"]
            cid = unit.corner_id
        self.assertEqual(len(klt.sim_calls()), 1)
        self.assertEqual([x["id"] for x in req["decks"]], [f"{cid}-s{k:02d}" for k in range(45)])
        self.assertEqual(sum(ln.startswith("tran ") for deck in decks.values()
                             for ln in deck.splitlines()), 135)  # every coordinate once
        self.assertEqual(sum((x["outputs"] for x in req["decks"]), []), cp_mod.waveform_names(spec, f"{cid}-"))
        op_decks = [deck_id for deck_id, deck in decks.items() if f"wrdata {cid}-cp_op.raw " in deck]
        self.assertEqual(op_decks, [f"{cid}-s00"])  # the operating point only on the first deck
        self.assertEqual({deck["timeout_s"] for deck in req["decks"]}, {1800})
        self.assertEqual(req["batch"], {"runner_version_check": "warn", "job_timeout_s": 3495,
                                        "job_ceiling_check": "enforce"})
        self.assertEqual(req["options"], {"timeout_s": 1800, "max_workers": K.FLEET_PHYSICAL_CORES})
        self.assertEqual(sh["transients_per_shard"], K.DEFAULT_TRANSIENTS_PER_SHARD)
        self.assertEqual(sh["transient_s"], 142)
        self.assertEqual(sh["assumed_in_job_workers"], K.FLEET_PHYSICAL_CORES)
        self.assertEqual(sh["job_timeout_s"], 3495)
        self.assertEqual(sh["requested_max_workers"], K.FLEET_PHYSICAL_CORES)
        self.assertEqual(sh["shard_spiceinit_pin"], "set num_threads=1")
        note = K.execution_note({"job": {"sharding": sh, "job_count": 1}})
        for text in ("45 shard decks for 135 transients", "at most 3 per deck",
                     "3495 s whole-job bound", "at 142 s per transient", "over the 8 concurrent deck(s)",
                     "`options.max_workers` = 8", "the pool that ran was 8", "set num_threads=1"):
            self.assertIn(text, note)

    def test_a_smaller_assumed_pool_states_a_longer_bound_on_the_same_request(self):
        # The bound is stated from the assumed pool (`--batch-in-job-workers`),
        # not from the one the request asks for: at 4 assumed workers this
        # point's ten decks are bound at 2430 s where 8 give 1898 s, and the
        # request still asks for 8. The record says both numbers, and the
        # pool the report says ran.
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            klt = FakeKlt(SPEC)
            (unit,) = make_units(root)
            be = make_backend(root, SPEC, klt, in_job_workers=4)
            be.stage([unit])
            (req, _), = klt.requests
            sh = be.provenance()["job"]["sharding"]
        self.assertEqual(len(klt.sim_calls()), 1)
        self.assertEqual(req["batch"]["job_timeout_s"], 2430)  # 1704 s x1.25 + 300 s
        self.assertEqual(req["options"]["max_workers"], K.FLEET_PHYSICAL_CORES)
        self.assertEqual(sh["assumed_in_job_workers"], 4)
        self.assertEqual(sh["requested_max_workers"], K.FLEET_PHYSICAL_CORES)
        self.assertEqual(sh["job_timeout_s"], 2430)
        note = K.execution_note({"job": {"sharding": sh, "job_count": 1}})
        self.assertIn("over the 4 concurrent deck(s)", note)
        self.assertIn("`options.max_workers` = 8", note)

    def test_oversized_worker_override_and_uneven_wave_reach_the_request(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            pfd, spec, unit = self._nominal_point(root)
            klt = FakeKlt(spec)
            be = make_backend(root, spec, klt, in_job_workers=45)
            be.stage([unit])
            (req, _), = klt.requests
            sh = be.provenance()["job"]["sharding"]
        self.assertEqual(req["options"]["max_workers"], K.FLEET_PHYSICAL_CORES)
        self.assertEqual(req["batch"]["job_timeout_s"], 3495)
        self.assertEqual(sh["assumed_in_job_workers"], K.FLEET_PHYSICAL_CORES)

        # Six per shard: 22 full decks and a tail of 3, so on 8 workers the
        # last wave is uneven and three decks ride on each of seven workers:
        # 3 x 6 x 142 s = 2556 s, x1.25 + 300 s = 3495 s.
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            pfd, spec, unit = self._nominal_point(root)
            klt = FakeKlt(spec)
            make_backend(root, spec, klt, transients_per_shard=6).stage([unit])
            (req, _), = klt.requests
        self.assertEqual(len(req["decks"]), 23)
        self.assertEqual(req["options"]["max_workers"], 8)
        self.assertEqual(req["batch"]["job_timeout_s"], 3495)

    def test_local_whole_point_timeout_is_preserved_while_batch_uses_shard_budget(self):
        # Local path keeps the manifest's 21600 s whole-point timeout for all
        # 135 transients; batch path applies the 1800 s per-shard budget to
        # every shard deck and `options.timeout_s`.
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            pfd, spec, unit = self._nominal_point(root)
            self.assertEqual(unit.timeout_s, 21600)
            self.assertEqual(sum(ln.startswith("tran ") for ln in unit.netlist_text.splitlines()), 135)
            spiceinit = root / "spiceinit"
            spiceinit.write_text("set ngbehavior=hsa\n")
            captured = {}

            def fake_local_run(cmd, *, capture_output, text, cwd, env, timeout):
                captured["cmd"] = cmd
                captured["timeout"] = timeout
                return SimpleNamespace(returncode=0, stdout=f"{cp_mod.COMPLETION_MARKER}\n", stderr="")

            with mock.patch.object(runner.subprocess, "run", side_effect=fake_local_run):
                executor_mod.LocalBackend(pdk=PDK, spiceinit=spiceinit).execute(unit)
            self.assertEqual(captured["timeout"], 21600)

            klt = FakeKlt(spec)
            make_backend(root, spec, klt, in_job_workers=K.FLEET_PHYSICAL_CORES).stage([unit])
            (req, _), = klt.requests
        self.assertEqual(req["options"]["timeout_s"], 1800)
        self.assertTrue(all(entry["timeout_s"] == 1800 for entry in req["decks"]))

        # A `cp` manifest without an explicit `shard_timeout_s` (e.g.
        # pfd-cp-resolution with timeout_s=21600) still keeps 21600 locally
        # and caps batch shard decks at DEFAULT_SHARD_TIMEOUT_S.
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            res_man = json.loads((SIM_DIR / "pfd-cp-resolution" / "testbench" / "tb.json").read_text())
            res_man.update(corner_pattern=MANIFEST["corner_pattern"], supply_pattern=MANIFEST["supply_pattern"])
            res_spec = cp_mod.CpSpec.from_manifest(res_man)
            res_unit = runner.prepare_point(res_man, TB, corners.PvtPoint("tt", 27.0, 1.8), root)
            self.assertEqual(res_unit.timeout_s, 21600)
            klt = FakeKlt(res_spec)
            make_backend(root, res_spec, klt).stage([res_unit])
            (req, _), = klt.requests
        self.assertEqual(req["options"]["timeout_s"], K.DEFAULT_SHARD_TIMEOUT_S)
        self.assertTrue(all(entry["timeout_s"] == K.DEFAULT_SHARD_TIMEOUT_S for entry in req["decks"]))

    def test_shards_ship_the_repo_spiceinit_then_the_one_thread_pin(self):
        # A unit-staged `.spiceinit` is the init the fleet's runner uses for
        # a deck unit (`options.ngspice_init` was ignored by its 0.9.0 klt),
        # so the route ships the repo's file byte for byte -- then the
        # one-thread pin: unpinned, the eight ngspice processes of the pool a
        # point asks for oversubscribe the fleet instance (job
        # `klt-sim-b4bc2a9494a4`, 2026-12-25). The pin is the route's own
        # commented line, after the repo's settings, and nothing else changes.
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            klt = FakeKlt(SPEC)
            (unit,) = make_units(root)
            be = make_backend(root, SPEC, klt)
            be._spiceinit.write_text("set ngbehavior=hsa\noption klu")
            be.stage([unit])
            shipped = (root / K.BATCH_DIR / unit.corner_id / ".spiceinit").read_text()
        self.assertTrue(shipped.startswith("set ngbehavior=hsa\noption klu\n"))
        self.assertEqual(shipped.splitlines()[-2][:len("* sim/harness/cp_klt.py")],
                         "* sim/harness/cp_klt.py")
        self.assertEqual(shipped.splitlines()[-1], "set num_threads=1")
        self.assertEqual(shipped.count("set num_threads"), 1)

    def test_shard_spiceinit_is_the_repo_file_then_the_pin(self):
        # Pure text: the repo's settings first and unchanged (a missing final
        # newline is added), then one commented pin line. Nothing else is
        # touched, and the unsharded route never calls it.
        self.assertEqual(K.shard_spiceinit("set ngbehavior=hsa\noption klu\n"),
                         "set ngbehavior=hsa\noption klu\n"
                         "* sim/harness/cp_klt.py: one thread per shard deck; the pool a cp point "
                         "asks for oversubscribes the fleet instance otherwise (issue #625)\n"
                         "set num_threads=1\n")
        self.assertTrue(K.shard_spiceinit("set ngbehavior=hsa").startswith("set ngbehavior=hsa\n"))
        repo = (SIM_DIR / "spiceinit").read_text()
        self.assertTrue(K.shard_spiceinit(repo).startswith(repo))
        self.assertEqual(repo.count("num_threads"), 0)  # the repo's file does not pin by itself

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
                self.assertEqual(len(req["decks"]), 10)
                self.assertEqual([x["id"] for x in req["decks"]][-1], unit.corner_id + "-diag")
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
        self.assertEqual(job["deck_count"], 20)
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
        self.assertEqual(job["deck_count"], 10)
        sh = job["sharding"]
        self.assertEqual((sh["shards_per_point"], sh["transients_per_shard"], sh["transient_count"]), (10, 3, 25))
        self.assertEqual(sh["job_timeout_s"], 1898)
        self.assertEqual(sh["assumed_in_job_workers"], 8)  # min(10 decks, 8 cores)
        self.assertEqual(sh["requested_max_workers"], 8)
        self.assertEqual(sh["max_workers"], [8])  # the pool the report says ran
        self.assertEqual(sh["job_ceiling"]["basis"], "caller_job_timeout")
        self.assertEqual(sh["shard_duration_s"], {"min": 300.0, "max": 309.0, "sum": 3045.0})
        # the record's execution note says where the re-runs ran (#870)
        self.assertEqual(sh["diagnostic_deck"], {"suffix": "-diag", "rerun_count": 3})
        for text in ("job-1", "10 decks for 25 transients", "9 shard decks of at most 3",
                     "`--batch-transients-per-shard`",
                     "3 finer-grid diagnostic re-run(s) in the deck `<corner-id>-diag`",
                     "never in the same ngspice invocation as a main-grid transient",
                     "1898 s whole-job bound", "at 142 s per transient",
                     "over the 8 concurrent deck(s)", "`--batch-in-job-workers`",
                     "refused by the harness before anything is submitted",
                     "`options.max_workers` = 8", "the pool that ran was 8",
                     "min 300 s / max 309 s", "klt 9.9.9",
                     "The shipped `.spiceinit` appends `set num_threads=1`"):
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
        for shard in K.shard_plan(SPEC):  # every deck's stream, headed by its deck id
            self.assertIn(f"===== {unit.corner_id}{shard.deck_suffix} =====", log)
        self.assertEqual(log.count(cp_mod.COMPLETION_MARKER), 10)
        self.assertEqual(unit.spice_path.read_text(), unit.netlist_text.replace(LOCAL_ROOT, "$PDK_ROOT"))
        self.assertFalse((root / K.BATCH_DIR / unit.corner_id / "out").exists())  # collected tree dropped
        self.assertTrue((root / K.BATCH_DIR / unit.corner_id / K.REQUEST_NAME).is_file())
        self.assertTrue((root / K.BATCH_DIR / unit.corner_id / "report.json").is_file())

    def test_a_shard_with_a_nonzero_exit_fails_the_point_through_the_judge(self):
        root, klt, be, unit = self.stage("shard_error")
        outcome = be.execute(unit)
        passed, reason = runner.judge(outcome, unit.completion_marker, unit.timeout_s)
        self.assertFalse(passed)
        self.assertIn(f"{unit.corner_id}-s02", reason)
        self.assertIn("ngspice reported: Error: there aren't any circuits.", reason)
        self.assertNotEqual(outcome.returncode, 0)
        self.assertFalse(outcome.timed_out)

    def test_a_shard_that_timed_out_fails_the_point_as_a_timeout(self):
        root, klt, be, unit = self.stage("shard_timeout")
        outcome = be.execute(unit)
        passed, reason = runner.judge(outcome, unit.completion_marker, unit.timeout_s)
        self.assertFalse(passed)
        self.assertIn(f"{unit.corner_id}-s02", reason)
        self.assertIn("timeout", reason)
        self.assertTrue(outcome.timed_out)
        self.assertEqual(outcome.returncode, -1)

    def test_a_shard_missing_its_completion_marker_fails_the_point_naming_the_shard(self):
        # Empty stdout for shard s02 with exit code 0 and all dumps present:
        # the other four shards' markers must not satisfy the point-wide check.
        root, klt, be, unit = self.stage("shard_missing_marker")
        outcome = be.execute(unit)
        self.assertEqual(outcome.returncode, 0)
        self.assertEqual(outcome.log_text.count(cp_mod.COMPLETION_MARKER), 9)
        passed, reason = runner.judge(outcome, unit.completion_marker, unit.timeout_s)
        self.assertFalse(passed)
        self.assertIn(f"{unit.corner_id}-s02", reason)
        self.assertIn("did not print", reason)
        point = corners.PvtPoint("tt", 27.0, 1.8)
        result = runner.run_point(
            PDK, root / "spiceinit", MANIFEST, TB, point, root, execute=be.execute,
        )
        self.assertFalse(result.passed)
        self.assertIn(f"{unit.corner_id}-s02", result.reason)
        self.assertIn("did not print", result.reason)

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

    def test_a_schema4_report_ingests_every_shards_streams_and_dumps(self):
        # klayout-tools#9226: `outdir` is `{path, scope}` and an external
        # directory is deliberately not named -- the harness resolves it from
        # the `-o` it passed, so every shard's streams and dumps still land.
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        klt = FakeKlt(SPEC, outdir_object=True)
        be = make_backend(root, SPEC, klt)
        (unit,) = make_units(root)
        be.stage([unit])
        outcome = be.execute(unit)
        passed, reason = runner.judge(outcome, unit.completion_marker, unit.timeout_s)
        self.assertTrue(passed, reason)
        self.assertEqual(outcome.log_text.count(cp_mod.COMPLETION_MARKER), 10)
        for name in cp_mod.waveform_names(SPEC, f"{unit.corner_id}-"):
            self.assertTrue((root / name).is_file(), name)


#: The diagnostic re-runs' abort as the committed logs of
#: `sim/pfd-cp-resolution` carry it on stderr (the block's own marker has
#: already gone to stdout): the shape a failing re-run invocation takes.
RERUN_ABORTS = (
    'doAnalyses: TRAN:  Timestep too small; time = 2.09995e-06, timestep = 3.125e-24: '
    'trouble with node "xx1.rstpre"\n\n\ntran simulation(s) aborted\n'
    'doAnalyses: TRAN:  Timestep too small; time = 2.05005e-06, timestep = 3.125e-24: '
    'trouble with node "xx1.rstpre"\n\n\ntran simulation(s) aborted\n'
    "Error: incomplete or empty netlist\n"
)


def promised_dumps(deck_text: str) -> list:
    """The dump names a deck's `wrdata` lines write, in order."""
    return [ln.split()[1] for ln in deck_text.splitlines() if ln.startswith("wrdata ")]


class LocalDiagnosticDeckTests(unittest.TestCase):
    """Issue #870, local path: a `cp` point whose manifest declares a
    `diagnostic` block runs as one `ngspice -b` per deck -- the operating
    point and the main grid, then the re-runs alone -- through the unchanged
    `LocalBackend` and `runner.judge`, which checks each invocation on its
    own and names the one that failed."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.spiceinit = self.root / "spiceinit-src"
        self.spiceinit.write_text("set ngbehavior=hsa\n")
        (self.unit,) = make_units(self.root)
        self.cid = self.unit.corner_id
        self.prefix = f"{self.cid}-"
        self.calls = []

    def ngspice(self, *, fail=None, times_out=None, dumps=True):
        """A `subprocess.run` stand-in for `ngspice -b <deck>`: records each
        invocation (deck file, deck text, the timeout it was given), writes
        the dumps its deck promises, returns the re-runs' committed abort for
        the deck `fail` names, and raises `TimeoutExpired` for `times_out`."""
        def run(cmd, *, capture_output, text, cwd, env, timeout):
            name = cmd[2]
            deck = (Path(cwd) / name).read_text()
            self.calls.append({"deck": name, "text": deck, "timeout": timeout})
            if dumps:
                for dump in promised_dumps(deck):
                    (Path(cwd) / dump).write_text(FakeKlt(SPEC)._dump(dump))
            if name == times_out:
                raise subprocess.TimeoutExpired(cmd, timeout, output=None, stderr=None)
            if name == fail:
                return SimpleNamespace(returncode=1, stdout=f"{cp_mod.COMPLETION_MARKER}\n",
                                       stderr=RERUN_ABORTS)
            return SimpleNamespace(returncode=0, stdout=f"{cp_mod.COMPLETION_MARKER}\n", stderr="")

        return run

    def execute(self, unit=None, runner_fn=None, **kw):
        unit = unit or self.unit
        backend = executor_mod.LocalBackend(pdk=PDK, spiceinit=self.spiceinit)
        with mock.patch.object(runner.subprocess, "run", side_effect=runner_fn or self.ngspice(**kw)):
            outcome = backend.execute(unit)
        return backend, outcome

    def judge(self, outcome, unit=None):
        unit = unit or self.unit
        return runner.judge(outcome, unit.completion_marker, unit.timeout_s)

    def test_a_point_with_a_diagnostic_block_runs_one_invocation_per_deck(self):
        _, outcome = self.execute()
        cid = self.cid
        self.assertEqual([c["deck"] for c in self.calls], [f"{cid}.spice", f"{cid}-diag.spice"])
        self.assertEqual({c["timeout"] for c in self.calls}, {self.unit.timeout_s})
        main, reruns = (c["text"] for c in self.calls)
        # no invocation holds both a main-grid transient and a re-run
        self.assertIn(f"wrdata {cid}-cp_op.raw", main)
        self.assertIn(f"wrdata {cid}-cp_v00_p00.raw", main)
        self.assertNotIn("cpdiag", main)
        self.assertEqual(promised_dumps(reruns), cp_mod.diagnostic_waveform_names(SPEC, self.prefix))
        self.assertNotIn("\nop\n", reruns)
        self.assertEqual(promised_dumps(main) + promised_dumps(reruns),
                         cp_mod.waveform_names(SPEC, self.prefix))  # each dump once, names unchanged
        for name in cp_mod.waveform_names(SPEC, self.prefix):
            self.assertTrue((self.root / name).is_file(), name)  # where a one-deck run writes them
        # one outcome for the point, one entry per invocation, the ordinary judge
        self.assertEqual(outcome.corner_id, cid)
        self.assertEqual(outcome.returncode, 0)
        self.assertEqual([s.corner_id for s in outcome.shards], [cid, f"{cid}-diag"])
        passed, reason = self.judge(outcome)
        self.assertTrue(passed, reason)
        (result,), ok, why = runner._reduce_cp_measurements(SPEC, 1.8, self.root, self.prefix)
        self.assertTrue(ok, why)
        self.assertEqual(len(result.diagnostic_points), 3)
        # both decks and both logs beside the unit; the unit's log is every invocation's
        self.assertEqual((self.root / f"{cid}.spice").read_text(), self.unit.netlist_text)
        self.assertEqual((self.root / f"{cid}-diag.spice").read_text(),
                         self.unit.extra_decks[0].netlist_text)
        self.assertTrue((self.root / f"{cid}-diag.log").is_file())
        log = self.unit.log_path.read_text()
        self.assertIn(f"===== {cid} =====\n", log)
        self.assertIn(f"===== {cid}-diag =====\n", log)
        self.assertEqual(log.count(cp_mod.COMPLETION_MARKER), 2)

    def test_the_local_invocations_judge_and_reduce_like_the_batch_decks(self):
        # The same synthetic dumps through both routes: the same verdict from
        # the same judge, the same reduction from the same reducer, and the
        # re-run deck byte-identical to the one the fleet would run.
        _, outcome = self.execute()
        local = self.judge(outcome)
        (local_result,), local_ok, _ = runner._reduce_cp_measurements(SPEC, 1.8, self.root, self.prefix)
        with tempfile.TemporaryDirectory() as d:
            klt = FakeKlt(SPEC)
            (unit,) = make_units(Path(d))
            be = make_backend(Path(d), SPEC, klt)
            be.stage([unit])
            batch = self.judge(be.execute(unit), unit)
            (batch_result,), batch_ok, _ = runner._reduce_cp_measurements(
                SPEC, 1.8, Path(d), f"{unit.corner_id}-")
            (req, decks), = klt.requests
        self.assertEqual(local, batch)
        self.assertEqual(local, (True, "ok"))
        self.assertEqual((local_ok, batch_ok), (True, True))
        self.assertEqual(local_result, batch_result)
        self.assertEqual(decks[f"{self.cid}-diag"], K.reroot_pdk(self.calls[1]["text"], LOCAL_ROOT))
        self.assertEqual(req["decks"][-1]["id"], f"{self.cid}-diag")

    def test_a_failing_diagnostic_invocation_fails_the_point_naming_it(self):
        _, outcome = self.execute(fail=f"{self.cid}-diag.spice")
        passed, reason = self.judge(outcome)
        self.assertFalse(passed)
        self.assertTrue(reason.startswith(f"{self.cid}-diag: "), reason)
        self.assertIn("ngspice aborted 2 analyses", reason)
        self.assertIn('trouble with node "xx1.rstpre"', reason)
        # the main-grid invocation passed and is not blamed
        self.assertTrue(self.judge(outcome.shards[0])[0])
        self.assertNotIn(f"{self.cid}: ", reason)
        self.assertNotIn("did not print", reason)
        # ... and through `run_point` the point FAILS with that reason, unreduced
        res = runner.run_point(PDK, self.spiceinit, MANIFEST, TB, corners.PvtPoint("tt", 27.0, 1.8),
                               self.root, execute=lambda _unit: outcome)
        self.assertFalse(res.passed)
        self.assertEqual(res.reason, reason)
        self.assertEqual(res.measurements, ())

    def test_a_failing_main_grid_invocation_is_named_as_the_units_own_deck(self):
        _, outcome = self.execute(fail=f"{self.cid}.spice")
        passed, reason = self.judge(outcome)
        self.assertFalse(passed)
        self.assertTrue(reason.startswith(f"{self.cid}: "), reason)
        self.assertIn("ngspice aborted 2 analyses", reason)
        self.assertNotIn("-diag", reason)

    def test_a_diagnostic_invocation_that_times_out_fails_the_point_naming_it(self):
        _, outcome = self.execute(times_out=f"{self.cid}-diag.spice")
        self.assertTrue(outcome.timed_out)
        self.assertEqual(outcome.returncode, -1)
        passed, reason = self.judge(outcome)
        self.assertFalse(passed)
        self.assertEqual(
            reason,
            f"{self.cid}-diag: ngspice exceeded this manifest's {SPEC.timeout_s} s per-point timeout",
        )

    def test_a_rerun_of_the_unit_starts_from_a_clean_slate_including_the_diagnostic_files(self):
        stale = {name: "stale\n" for name in (
            f"{self.cid}.log", f"{self.cid}-diag.spice", f"{self.cid}-diag.log",
            f"{self.cid}-cp_op.raw", *cp_mod.diagnostic_waveform_names(SPEC, self.prefix),
        )}
        for name, text in stale.items():
            (self.root / name).write_text(text)
        base, present = self.ngspice(), {}

        def run(cmd, **kw):
            present.setdefault(cmd[2], [n for n in stale if (Path(kw["cwd"]) / n).exists()])
            return base(cmd, **kw)

        self.execute(runner_fn=run)
        self.assertEqual(present[self.cid + ".spice"], [])  # nothing stale before the first deck
        self.assertEqual([c["deck"] for c in self.calls], [f"{self.cid}.spice", f"{self.cid}-diag.spice"])
        for name in stale:  # every stale file is the new attempt's, none erased between the decks
            self.assertNotEqual((self.root / name).read_text(), "stale\n", name)
        self.assertEqual((self.root / f"{self.cid}-cp_op.raw").read_text(), "0 0.7 0.8 1e-05\n")
        self.assertEqual([c["deck"] for c in self.calls], [f"{self.cid}.spice", f"{self.cid}-diag.spice"])

    def test_the_record_note_says_where_the_reruns_ran_on_the_local_route(self):
        # The local route runs each unit through a backend of its own, so the
        # record's facts are read off the units (`local_provenance`), which
        # are pure: the same manifest and netlist give the same decks.
        self.execute()
        prov = executor_mod.local_provenance([self.unit])
        self.assertEqual(prov, {"executor": "local",
                                "invocations": {self.cid: [self.cid, f"{self.cid}-diag"]}})
        note = executor_mod.local_execution_note(prov)
        self.assertEqual(cli._executor_note(prov), note)
        self.assertIsNone(cli._executor_note(None))
        for text in ("executor: `local` (`ngspice -b` on this host, one process per deck)",
                     "Each of the 1 PVT point(s) ran as 2 ngspice invocation(s)",
                     f"`{self.cid}.spice` (the operating point and every main-grid transient)",
                     f"`{self.cid}-diag.spice` (the finer-grid diagnostic re-runs alone, never in the "
                     "same invocation as a main-grid transient)",
                     "issue #870", "fails the point naming that invocation"):
            self.assertIn(text, note)
        second = replace(self.unit, corner_id="ss_125c_1.98v")
        two = executor_mod.local_execution_note(executor_mod.local_provenance([second, self.unit]))
        self.assertIn("Each of the 2 PVT point(s) ran as 2 ngspice invocation(s): "
                      "`<corner-id>.spice` (the operating point and every main-grid transient), "
                      "then `<corner-id>-diag.spice` (the finer-grid diagnostic re-runs alone", two)
        # unlike deck sets (no manifest produces them) are listed point by point
        mixed = executor_mod.local_execution_note({
            "executor": "local",
            "invocations": {self.cid: [self.cid, f"{self.cid}-diag"], "x": ["x", "x-other"]},
        })
        self.assertIn("different sets of ngspice invocations: `tt_27c_1.80v` as 2: ", mixed)
        self.assertIn("; `x` as 2: `x.spice` (the operating point and every main-grid transient), "
                      "then `x-other.spice` (run alone)", mixed)
        # a point that is one deck contributes nothing, so a plain local record is unchanged
        plain = replace(self.unit, extra_decks=())
        self.assertIsNone(executor_mod.local_provenance([plain]))
        self.assertIsNone(executor_mod.local_execution_note(None))
        backend = executor_mod.LocalBackend(pdk=PDK, spiceinit=self.spiceinit)
        self.assertIsNone(backend.provenance())

    def test_a_manifest_without_a_diagnostic_block_is_still_one_local_invocation(self):
        pfd = json.loads((SIM_DIR / "pfd-cp" / "testbench" / "tb.json").read_text())
        pfd.update(corner_pattern=MANIFEST["corner_pattern"], supply_pattern=MANIFEST["supply_pattern"])
        (unit,) = [runner.prepare_point(pfd, TB, corners.PvtPoint("tt", 27.0, 1.8), self.root)]
        self.assertEqual(unit.extra_decks, ())
        self.assertIn(f"wrdata {unit.corner_id}-cp_v08_p14.raw", unit.netlist_text)  # the whole main grid
        _, outcome = self.execute(unit=unit, dumps=False)
        self.assertEqual([c["deck"] for c in self.calls], [f"{unit.corner_id}.spice"])
        self.assertEqual(outcome.shards, ())
        self.assertEqual(outcome.returncode, 0)
        self.assertTrue(self.judge(outcome, unit)[0])
        self.assertIsNone(executor_mod.local_provenance([unit]))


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

    def test_terminal_refusal_names_the_bound_in_the_same_words_as_each_retry(self):
        """Plain output falls back to the client's last stderr line; a JSON
        envelope contributes its code and `limit`, and today's client's submit
        line the job it staged. The terminal error and every retry line carry
        the same diagnostic (issue #869)."""
        structured = f"batch_no_capacity, limit shared_vcpu_budget: {REFUSED}"
        for mode, detail in (("capacity", "batch_no_capacity: no capacity in any"),
                             ("capacity_envelope", structured),
                             ("capacity_string_error",
                              "batch_no_capacity: all workers busy; staged job klt-sim-1"),
                             ("capacity_staged", f"{structured}; staged job klt-sim-{3:012x}")):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as d:
                klt = FakeKlt(SPEC, mode=mode)
                be = make_backend(Path(d), SPEC, klt, capacity_retries=2)
                lines = []
                be._log = lines.append
                with self.assertRaises(K.CpBatchError) as cm:
                    be.stage(make_units(Path(d)))
                self.assertEqual(str(cm.exception),
                                 f"fleet at capacity ({detail}); gave up after 2 retries")
                retried = [l for l in lines if "fleet at capacity" in l]
                self.assertEqual([l.rsplit("; ", 1)[1] for l in retried],
                                 ["retry 1/2 in 120s", "retry 2/2 in 120s"])
                self.assertEqual([re.search(r"\((.*)\); retry", l).group(1) for l in retried],
                                 [detail.replace(f"klt-sim-{3:012x}", f"klt-sim-{n:012x}")
                                  for n in (1, 2)])
                self.assert_no_local_ngspice(klt)

    def failure_after_wait(self, response, submits):
        """Run one `stage` against a `klt` that always answers `response`;
        `submits` is how many paid jobs that costs."""
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            klt = FakeKlt(SPEC, mode=response)
            backend = make_backend(root, SPEC, klt, capacity_retries=1)
            with self.assertRaises(K.CpBatchError) as caught:
                backend.stage(make_units(root))
        self.assertEqual(len(klt.sim_calls()), submits)
        return str(caught.exception)

    def test_a_collection_failure_after_a_capacity_wait_is_not_resubmitted(self):
        """A job that waited, launched and then failed to collect is not a
        refusal to wait out: one submission, and the failure as klt said it."""
        self.assertEqual(self.failure_after_wait(collection_failure_after_wait, 1),
                         "klt refused the request: batch_collect_credentials: "
                         "job finished but the artifact download was denied")
        failure = self.failure_after_wait(plain_collection_failure, 1)
        self.assertIn(COLLECT_ERROR, failure)
        self.assertNotIn("fleet at capacity", failure)
        self.assertNotIn("gave up", failure)

    def test_a_cancelled_job_after_a_capacity_wait_is_not_resubmitted(self):
        """The fleet wrote the job off after a capacity wait and a launch
        (#892): the driver reports that and pays for no replacement."""
        self.assertEqual(self.failure_after_wait(lambda job: cancelled_after_wait(job, stream="stdout"), 1),
                         "klt refused the request: batch_job_cancelled: job job-1 was cancelled by the fleet")
        failure = self.failure_after_wait(lambda job: cancelled_after_wait(job, stream="stderr"), 1)
        self.assertIn("klt sim exit 1 with no JSON report: ", failure)
        self.assertIn("batch_job_cancelled", failure)
        self.assertNotIn("fleet at capacity", failure)

    def test_exhausted_wait_raises_with_final_refusal_and_job(self):
        for response, detail in WAIT_REFUSALS:
            with self.subTest(response=response.__name__):
                self.assertIn(f"fleet at capacity ({detail}; staged job job-2)",
                              self.failure_after_wait(response, 2))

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
            bare = executor_mod.NgspiceUnit(corner_id="tt_27c_1.80v", netlist_text=TB, work_dir=root,
                                            completion_marker=cp_mod.COMPLETION_MARKER, timeout_s=SPEC.timeout_s)
            with self.assertRaisesRegex(K.CpBatchError, r"expected exactly one \.control block"):
                make_backend(root, SPEC, FakeKlt(SPEC)).stage([bare])


class AcFakeKlt(FakeKlt):
    """FakeKlt for `ac` decks: each declared dump is a synthetic frequency
    response for its swept loop-gain point (`test_acmeasure.sample_response`)."""

    def _dump(self, name):
        i = int(name.split("-ac")[1][:3])
        freqs, reals, imags = sample_response(self.spec.loop_gain[i].scalar)
        return "".join(f"{f!r} {r!r} {im!r}\n" for f, r, im in zip(freqs, reals, imags))


class BareFakeKlt(FakeKlt):
    """FakeKlt for a bare plumbing deck: nothing is declared, and the returned
    stdout carries ngspice's own completion banner -- or does not
    (`marker=False`), as a run that exited 0 without finishing would leave it."""

    def __init__(self, mode=None, marker=True, outdir_object=False):
        super().__init__(None, mode, outdir_object=outdir_object)
        self.marker = marker

    def _dump(self, name):
        raise AssertionError(f"a bare deck declares no output, got {name!r}")

    def _stdout(self, deck):
        return "Total analysis time (seconds) = 0.5\n" if self.marker else ""


def prepared(manifest: dict, netlist_text: str, root: Path, points):
    """The units `run_corners.py` would stage, through the real `prepare_point`."""
    return [runner.prepare_point(manifest, netlist_text, PvtPoint(*p), root) for p in points]


class AcDeckTests(unittest.TestCase):
    """Issue #653: an `ac` manifest rides the deck-list route. Its patched
    deck (the harness-composed `alter`/`ac`/`wrdata` sweep set) ships as one
    entry per PVT point with every dump declared through
    `acmeasure.waveform_names`, and the returned dumps are judged and reduced
    exactly as a local run's would be."""

    def setUp(self):
        self.manifest = campaign_manifest("loop-ac")
        self.spec = ac_mod.AcSpec.from_manifest(self.manifest)

    def backend(self, root, klt):
        return K.CpBatchBackend(pdk=PDK, spiceinit=root / "spiceinit", ac_spec=self.spec,
                                klt="klt", runner=klt, log=lambda *_: None,
                                sleep=lambda _s: None, environ=fake_environ(root))

    def test_one_deck_per_point_declaring_every_ac_dump(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            klt = AcFakeKlt(self.spec)
            units = prepared(self.manifest, netlist(), root, (("tt", 27, 1.8), ("ss", 125, 1.8)))
            self.backend(root, klt).stage(units)
            (req, decks), = klt.requests
            for entry, unit in zip(req["decks"], units):
                want = ac_mod.waveform_names(self.spec, f"{unit.corner_id}-")
                self.assertEqual(entry["id"], unit.corner_id)
                self.assertEqual(entry["outputs"], want)
                self.assertEqual(entry["timeout_s"], self.spec.timeout_s)
                # the shipped deck is the patched netlist itself (PDK root
                # rerooted), control block and all: nothing else is injected
                self.assertEqual(decks[unit.corner_id], K.reroot_pdk(unit.netlist_text, LOCAL_ROOT))
                for name in want:
                    self.assertEqual(decks[unit.corner_id].count(f"wrdata {name} "), 1)
                    self.assertTrue((root / name).is_file(), name)  # back beside the unit
            for field in ("netlist", "corners", "analysis", "measurements", "monte_carlo"):
                self.assertNotIn(field, req)

    def test_returned_dumps_judge_and_reduce_like_a_local_run(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            klt = AcFakeKlt(self.spec)
            (unit,) = prepared(self.manifest, netlist(), root, (("tt", 27, 1.8),))
            be = self.backend(root, klt)
            be.stage([unit])
            outcome = be.execute(unit)
            passed, reason = runner.judge(outcome, unit.completion_marker, unit.timeout_s)
            self.assertTrue(passed, reason)
            measurements, ok, why = runner._reduce_ac_measurements(self.spec, root, f"{unit.corner_id}-")
        self.assertTrue(ok, why)
        self.assertEqual(len(measurements), len(self.spec.loop_gain))
        self.assertTrue(all(m.crossed for m in measurements))


class BareDeckTests(unittest.TestCase):
    """Issue #653: a plumbing manifest (no analysis block; its schematic
    carries the `.tran` card) rides the deck-list route with no injected
    control block and no declared output. Completion is ngspice's own banner
    in the returned log, read by the shared judge -- never a harness-echoed
    marker or the existence of a file."""

    def setUp(self):
        self.manifest = campaign_manifest("pll")

    def stage(self, root, klt, **kw):
        (unit,) = prepared(self.manifest, bare_netlist(), root, (("tt", 27, 1.8),))
        be = K.CpBatchBackend(pdk=PDK, spiceinit=root / "spiceinit", plumbing=True, klt="klt",
                              runner=klt, log=lambda *_: None, sleep=lambda _s: None,
                              environ=fake_environ(root), **kw)
        be.stage([unit])
        return unit, be

    def test_the_bare_deck_ships_unchanged_with_no_declared_output(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            klt = BareFakeKlt()
            unit, be = self.stage(root, klt)
            (req, decks), = klt.requests
            (entry,) = req["decks"]
            self.assertEqual(entry["outputs"], [])
            self.assertEqual((entry["timeout_s"], unit.completion_marker), (300, runner.COMPLETION_MARKER))
            # byte-for-byte the patched netlist (PDK root rerooted): the
            # schematic's own `.tran` runs, and no `.control` is injected
            self.assertEqual(decks[unit.corner_id], K.reroot_pdk(unit.netlist_text, LOCAL_ROOT))
            self.assertIn(".tran 50p 200n\n.print tran v(CLK)\n", decks[unit.corner_id])
            self.assertNotIn(".control", decks[unit.corner_id])
            self.assertEqual(be.provenance()["job"]["job_id"], "job-1")

    def test_the_native_banner_in_the_returned_log_passes_the_shared_judge(self):
        with tempfile.TemporaryDirectory() as d:
            unit, be = self.stage(Path(d), BareFakeKlt())
            outcome = be.execute(unit)
            self.assertEqual(outcome.returncode, 0)
            self.assertIn("Total analysis time", outcome.log_text)
            passed, reason = runner.judge(outcome, unit.completion_marker, unit.timeout_s)
        self.assertTrue(passed, reason)

    def test_zero_exit_without_the_native_banner_fails_the_shared_judge(self):
        with tempfile.TemporaryDirectory() as d:
            unit, be = self.stage(Path(d), BareFakeKlt(marker=False))
            outcome = be.execute(unit)
            self.assertEqual(outcome.returncode, 0)
            passed, reason = runner.judge(outcome, unit.completion_marker, unit.timeout_s)
        self.assertFalse(passed)
        self.assertIn("did not print 'Total analysis time' (run did not finish)", reason)

    def test_a_schema4_report_ingests_the_log_from_the_outdir_the_harness_passed(self):
        # klayout-tools#9226: `outdir` is `{path, scope}`; an external directory
        # is deliberately not named in the report, and the harness -- the caller
        # that passed `-o` -- resolves it itself.
        with tempfile.TemporaryDirectory() as d:
            unit, be = self.stage(Path(d), BareFakeKlt(outdir_object=True))
            outcome = be.execute(unit)
            passed, reason = runner.judge(outcome, unit.completion_marker, unit.timeout_s)
        self.assertTrue(passed, reason)
        self.assertIn("Total analysis time", outcome.log_text)

    def test_a_failed_submit_raises_and_never_runs_locally(self):
        for mode in ("submit_failure", "capacity", "unsupported", "job_error"):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as d:
                klt = BareFakeKlt(mode=mode)
                with self.assertRaises(K.CpBatchError):
                    self.stage(Path(d), klt, capacity_retries=1)
                self.assertFalse(any("ngspice" in str(c[0]) for c in klt.calls))
                for c in klt.calls:
                    if len(c) > 1 and c[1] == "sim":
                        self.assertEqual(c[c.index("--backend") + 1], "batch")


class ReportOutdirTests(unittest.TestCase):
    """`_report_outdir`: where a list report's unit evidence lives."""

    BDIR = Path("/stage/batch-cp")

    def test_a_schema3_report_echoes_the_absolute_outdir_and_it_is_honoured(self):
        self.assertEqual(K._report_outdir({"outdir": "/elsewhere/out"}, self.BDIR), Path("/elsewhere/out"))

    def test_a_schema4_external_outdir_resolves_to_the_outdir_the_harness_passed(self):
        report = {"schema_version": 4, "outdir": {"path": None, "scope": "external"}}
        self.assertEqual(K._report_outdir(report, self.BDIR), self.BDIR / "out")

    def test_a_schema4_repo_outdir_resolves_the_same_way(self):
        # The harness always passes an absolute `-o`, so whatever scope klt
        # reports, the collection directory is the one it passed.
        report = {"schema_version": 4, "outdir": {"path": "sim/build/x/batch-cp/out", "scope": "repo"}}
        self.assertEqual(K._report_outdir(report, self.BDIR), self.BDIR / "out")

    def test_a_report_with_no_outdir_falls_back_to_the_passed_one(self):
        for report in ({}, {"outdir": None}, {"outdir": ""}):
            with self.subTest(report=report):
                self.assertEqual(K._report_outdir(report, self.BDIR), self.BDIR / "out")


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
        self.assertEqual(be.transients_per_shard, K.DEFAULT_TRANSIENTS_PER_SHARD)
        self.assertEqual(be.in_job_workers, K.MEASURED_IN_JOB_WORKERS)
        self.assertEqual(be._supply_pattern, MANIFEST["supply_pattern"])
        be10 = executor_mod.build("batch", pdk=PDK, spiceinit=Path("x"), jobs=8, manifest=MANIFEST,
                                  transients_per_shard=10)
        self.assertEqual(be10.transients_per_shard, 10)
        be8 = executor_mod.build("batch", pdk=PDK, spiceinit=Path("x"), jobs=8, manifest=MANIFEST,
                                 in_job_workers=8)
        self.assertEqual(be8.in_job_workers, 8)
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "si").write_text("set ngbehavior=hsa\n")
            klt = FakeKlt(SPEC)
            be = executor_mod.build("batch", pdk=PDK, spiceinit=root / "si", jobs=8, manifest=MANIFEST,
                                    log=lambda *_: None, transients_per_shard=10)
            be.klt, be.runner, be._sleep = "klt", klt, (lambda _s: None)
            be._environ = {"KLT_BATCH_PROVISION_SCRIPT": str(root / "si"), **ENV}
            be.stage(make_units(root))
            (req, _), = klt.requests
        self.assertEqual([x["id"] for x in req["decks"]],
                         ["tt_27c_1.80v-s00", "tt_27c_1.80v-s01", "tt_27c_1.80v-s02", "tt_27c_1.80v-diag"])
        self.assertEqual(req["options"]["max_workers"], 4)  # one worker per deck, all under 8

    def test_build_batch_returns_the_cp_backend_and_honours_jobs(self):
        # `--jobs` is the fleet job's worker-pool width: a campaign sized to the
        # whole-job ceiling must not be stretched over ceil(n / 2) serial waves.
        be = executor_mod.build("batch", pdk=PDK, spiceinit=Path("x"), jobs=8, manifest=MANIFEST)
        self.assertIsInstance(be, K.CpBatchBackend)
        self.assertEqual(be.max_workers, 8)
        self.assertIsNone(be.image_profile)
        be = executor_mod.build("batch", pdk=PDK, spiceinit=Path("x"), jobs=0, manifest=MANIFEST)
        self.assertEqual(be.max_workers, 1)

    def test_build_batch_for_a_measure_manifest_honours_jobs_without_cp_sharding(self):
        man = json.loads((SIM_DIR / "loop-ripple" / "testbench" / "tb.json").read_text())
        be = executor_mod.build("batch", pdk=PDK, spiceinit=Path("x"), jobs=8, manifest=man)
        self.assertEqual(be.max_workers, 8)
        self.assertIsNone(be._supply_pattern)


class CheckpointPerPointTests(unittest.TestCase):
    """Finding #4: each sharded `cp` point is judged, reduced and checkpointed
    (result + job provenance) before the next point's fleet job is submitted,
    so a reconciled failure on point 2 resumes at point 2 without re-submitting
    point 1 and carries both jobs' provenance into the final record."""

    def test_recovery_requires_proof_for_every_shard_before_purging(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (unit,) = make_units(root)
            fleet = FakeKlt(SPEC)
            make_backend(root, SPEC, fleet).stage_unit(unit)
            bdir = root / K.BATCH_DIR / unit.corner_id
            out = bdir / "out"
            shard = out / f"{unit.corner_id}-s00"
            op = shard / f"{unit.corner_id}-cp_op.raw"
            derived = root / op.name
            original = derived.read_bytes()
            proof = shard / "unit.json"
            record = json.loads(proof.read_bytes())
            key = record["key"]
            deck = bdir / key["deck"]
            for case, path, changed in (
                ("altered IREF", op, b"0 0.7 0.8 2e-05\n"),
                ("missing proof", proof, None),
                ("missing hashes", proof, {**record, "output_sha256": {}}),
                ("missing init digest", proof, {**record, "key": {**key, "inputs": {}}}),
                ("wrong deck digest", proof, {**record, "key": {**key, "deck_sha256": "wrong"}}),
            ):
                with self.subTest(case=case):
                    saved = path.read_bytes()
                    if changed is None:
                        path.unlink()
                    elif path == proof:
                        path.write_text(json.dumps(changed))
                    else:
                        path.write_bytes(changed)
                    with self.assertRaisesRegex(K.CpBatchError, "reconcile the fleet job"):
                        make_backend(root, SPEC, fleet).stage_unit(unit)
                    self.assertEqual(derived.read_bytes(), original)
                    self.assertTrue(out.is_dir())
                    self.assertEqual(len(fleet.sim_calls()), 1)
                    path.write_bytes(saved)

            # Even a path-only edit to the staged deck breaks the job's
            # original byte digest. Only the regenerated deck may move.
            deck.write_text("** sch_path: /other/tb.sch\n" + deck.read_text())
            with self.assertRaisesRegex(K.CpBatchError, "different deck digest"):
                make_backend(root, SPEC, fleet).stage_unit(unit)
            self.assertEqual(derived.read_bytes(), original)

    def test_interrupted_collection_keeps_the_request_and_reuses_the_job(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (unit,) = make_units(root)
            fleet = FakeKlt(SPEC)
            first = make_backend(root, SPEC, fleet)
            # klt returned, but the driver died before the point was ingested.
            with mock.patch.object(first, "_ingest_cp_point", side_effect=KeyboardInterrupt):
                with self.assertRaises(KeyboardInterrupt):
                    first.stage_unit(unit)
            bdir = root / K.BATCH_DIR / unit.corner_id
            request = (bdir / K.REQUEST_NAME).read_bytes()
            report = (bdir / "report.json").read_bytes()
            output = next((bdir / "out").rglob("*.raw"))
            original = output.read_bytes()
            fleet.mode = "submit_failure"

            # A changed request or incomplete collection must leave the old job intact.
            with self.assertRaisesRegex(K.CpBatchError, "differs from the current inputs"):
                make_backend(root, SPEC, fleet, transients_per_shard=4).stage_unit(unit)
            self.assertEqual(output.read_bytes(), original)
            output.unlink()
            with self.assertRaisesRegex(K.CpBatchError, unit.corner_id):
                make_backend(root, SPEC, fleet).stage_unit(unit)
            self.assertEqual(len(fleet.sim_calls()), 1)
            self.assertEqual((bdir / K.REQUEST_NAME).read_bytes(), request)
            self.assertEqual((bdir / "report.json").read_bytes(), report)
            output.write_bytes(original)

            receipt = bdir / "out" / "batch-receipt.json"
            receipt.write_text(json.dumps({"job_id": "different-job"}))
            with self.assertRaisesRegex(K.CpBatchError, "different jobs"):
                make_backend(root, SPEC, fleet).stage_unit(unit)
            receipt.write_text(json.dumps({"job_id": "job-1"}))

            # A restored staging tree can still carry the old absolute outdir.
            restored = root / "restored"
            restored.mkdir()
            (root / K.BATCH_DIR).rename(restored / K.BATCH_DIR)
            unit = replace(unit, work_dir=restored)
            resumed = make_backend(root, SPEC, fleet)
            resumed.stage_unit(unit)
            self.assertEqual(len(fleet.sim_calls()), 1)
            self.assertEqual(resumed.job_for(unit.corner_id)["job_id"], "job-1")
            outcome = resumed.execute(unit)
            passed, reason = runner.judge(outcome, unit.completion_marker, unit.timeout_s)
            self.assertTrue(passed, reason)
            self.assertEqual((restored / output.name).read_bytes(), original)

    def test_resume_across_shard_settings_change(self):
        # Before #625, a checkpoint stored the bound and pool but neither
        # the 72 s estimate nor whether the shipped init pinned threads.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            first, second = make_units(root, "tt_27C_1.80V", "ss_27C_1.80V")
            fleet = FakeKlt(SPEC)
            original = make_backend(root, SPEC, fleet)
            original.stage_unit(first)
            saved = original.job_for(first.corner_id)
            saved["sharding"] = {
                "shards_per_point": 5, "transients_per_shard": 5, "transient_count": 25,
                "job_timeout_s": 2190, "assumed_in_job_workers": 2, "requested_max_workers": 5,
                "max_workers": 2, "shard_duration_s": saved["sharding"]["shard_duration_s"],
                "job_ceiling": {"basis": "caller_job_timeout", "job_bound_s": 2190,
                                "max_job_seconds": 3600, "exceeds_ceiling": False},
            }
            resumed = make_backend(root, SPEC, fleet)
            resumed.restore_jobs({first.corner_id: saved})
            old_note = K.execution_note(resumed.provenance())
            self.assertIn("2190 s whole-job bound", old_note)
            self.assertIn("over the 2 concurrent deck(s)", old_note)
            self.assertNotIn("s per transient", old_note)
            self.assertNotIn("num_threads", old_note)
            self.assertNotIn("default 8", old_note)

            resumed.stage_unit(second)
            note = K.execution_note(resumed.provenance())
            old, new = note.split("Job `job-2`")
            self.assertIn("Job `job-1`", old)
            self.assertIn("2190 s whole-job bound", old)
            self.assertNotIn("s per transient", old)
            self.assertNotIn("num_threads", old)
            self.assertIn("1898 s whole-job bound", new)
            self.assertIn("142 s per transient", new)
            # the old job's settings predate the diagnostic deck (#870) and are
            # described without it; the new job says where the re-runs ran
            self.assertNotIn("-diag", old)
            self.assertIn("diagnostic re-run(s) in the deck `<corner-id>-diag`", new)
            self.assertIn("set num_threads=1", new)

    def test_completed_point_and_job_provenance_are_checkpointed_before_next_submit(self):
        from test_execution import fake_put

        two_point_manifest = {
            **copy.deepcopy(MANIFEST),
            "claim": "cp per-point checkpoint fixture -- not a design claim",
            "spec_rows": [],
            "spec_rows_note": "fixture only",
            "schematic": "tb_cp_fake.sch",
            "process_corners": ["tt", "ss"],
            "temps_c": [27],
            "supply_nominal": 1.8,
            "supply_tolerance": 0.0,
            "methodology_note": "fixture only",
            "analysis": "cp fixture",
        }
        record_id = "20261202-000000-cpckpt1"

        class FailOnSecondPointKlt(FakeKlt):
            def __init__(self, spec):
                super().__init__(spec)
                self.fail_on_call = 2
                self.sim_attempts = 0
                self.job_seq = 0

            def __call__(self, cmd, capture_output=True, text=True, timeout=None):
                if len(cmd) > 1 and cmd[1] == "sim":
                    self.sim_attempts += 1
                    if self.fail_on_call is not None and self.sim_attempts == self.fail_on_call:
                        self.calls.append(cmd)
                        return SimpleNamespace(
                            returncode=1, stdout="", stderr="batch backend failed: upload denied"
                        )
                    self.job_seq += 1
                    proc = super().__call__(cmd, capture_output=capture_output, text=text, timeout=timeout)
                    report = json.loads(proc.stdout)
                    report["environment"]["remote"]["job_id"] = f"job-{self.job_seq}"
                    proc.stdout = json.dumps(report)
                    return proc
                return super().__call__(cmd, capture_output=capture_output, text=text, timeout=timeout)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            exp_dir = root / "cp-ckpt"
            tb_dir = exp_dir / "testbench"
            tb_dir.mkdir(parents=True)
            (tb_dir / "tb.json").write_text(json.dumps(two_point_manifest, indent=2))
            provision = root / "provision.sh"
            provision.write_text("#!/bin/sh\n")
            klt = FailOnSecondPointKlt(SPEC)
            real_store_files = cli.evidence_store_mod.store_files
            real_build = executor_mod.build

            def build_with_fake_klt(*a, **kw):
                be = real_build(*a, **kw)
                be.klt = "klt"
                be.runner = klt
                be._sleep = lambda _s: None
                return be

            def fake_store_files(files, **kw):
                return real_store_files(files, **dict(kw, repo_root=root, put=fake_put))

            def run_cli(extra_argv, netlist):
                out = io.StringIO()
                env = {
                    **os.environ,
                    "KLT_SIM_BACKEND": "batch",
                    "KLT_BATCH_PROVISION_SCRIPT": str(provision),
                }
                with mock.patch.object(cli.pdk_mod, "resolve", return_value=PDK), \
                     mock.patch.object(cli.pdk_mod, "tool_versions", return_value={"ngspice": "stub", "xschem": "stub"}), \
                     mock.patch.object(cli.runner_mod, "netlist_schematic", return_value=netlist), \
                     mock.patch.object(cli.report_mod, "make_record_id", return_value=record_id), \
                     mock.patch.object(cli.evidence_store_mod, "preflight", return_value=None), \
                     mock.patch.object(cli.evidence_store_mod, "store_files", fake_store_files), \
                     mock.patch.object(cli.executor_mod, "build", side_effect=build_with_fake_klt), \
                     mock.patch.dict(os.environ, env, clear=True):
                    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
                        rc = cli.main([str(tb_dir), "--executor", "batch", "--no-stage"] + extra_argv)
                return rc, out.getvalue()

            # Segment 1: point 1 (tt_27c_1.80v) completes; point 2 fails to submit.
            paths = (
                "** sch_path: /old/sim/pfd-cp/testbench/tb_pfd_cp.sch\n"
                "** sym_path: /old/design/pfd-cp/pfd_cp.sym\n"
                "** sch_path: /old/design/pfd-cp/pfd_cp.sch\n"
            )
            old_netlist = paths.replace("/old/", f"{cli.REPO_ROOT}/") + TB
            rc1, out1 = run_cli([], old_netlist)
            self.assertEqual(rc1, 1, out1)
            self.assertIn("upload denied", out1)
            self.assertEqual(len(klt.sim_calls()), 2)
            self.assertEqual(len(klt.requests), 1)
            self.assertTrue(all(d["id"].startswith("tt_27c_1.80v-") for d in klt.requests[0][0]["decks"]))
            self.assertEqual([d["id"] for d in klt.requests[0][0]["decks"]][-1], "tt_27c_1.80v-diag")

            record_path = exp_dir / "records" / f"{record_id}.md"
            ckpt_path = root / "build" / "cp-ckpt" / record_id / checkpoint_mod.CHECKPOINT_NAME
            self.assertFalse(record_path.exists())
            self.assertTrue(ckpt_path.is_file())
            header, done = checkpoint_mod.load(ckpt_path)
            self.assertEqual(list(done), ["tt_27c_1.80v"])
            self.assertTrue(done["tt_27c_1.80v"].passed)
            self.assertEqual(list(header["jobs"]), ["tt_27c_1.80v"])
            self.assertEqual(header["jobs"]["tt_27c_1.80v"]["job_id"], "job-1")
            settings = header["jobs"]["tt_27c_1.80v"]["sharding"]
            self.assertEqual(settings["transient_s"], 142)
            self.assertEqual(settings["shard_spiceinit_pin"], "set num_threads=1")
            restored = make_backend(root, SPEC, klt)
            restored.restore_jobs(header["jobs"])
            with mock.patch.object(K, "FLEET_TRANSIENT_S", 123), \
                 mock.patch.object(K, "SHARD_SPICEINIT_PIN", "set num_threads=2"):
                note = K.execution_note(restored.provenance())
            self.assertIn("142 s per transient", note)
            self.assertIn("set num_threads=1", note)

            # The absence of a report alone does not prove that nothing launched.
            staged = ckpt_path.parent / K.BATCH_DIR / "ss_27c_1.80v"
            request = (staged / K.REQUEST_NAME).read_bytes()
            klt.fail_on_call = None
            blocked, message = run_cli(["--resume", record_id], old_netlist)
            self.assertEqual(blocked, 1, message)
            self.assertIn("reconcile the fleet job", message)
            self.assertEqual(len(klt.sim_calls()), 2)
            self.assertEqual((staged / K.REQUEST_NAME).read_bytes(), request)

            # The fake fleet confirms the upload was denied before launch.
            # Archive the attempt outside the evidence tree before retrying.
            staged.rename(root / "denied-upload")
            # A second interruption after ingest, before the checkpoint write,
            # must leave the original job available to the next --resume.
            with mock.patch.object(checkpoint_mod.Checkpoint, "record", side_effect=KeyboardInterrupt):
                with self.assertRaises(KeyboardInterrupt):
                    run_cli(["--resume", record_id], old_netlist)
            self.assertTrue((staged / "out").is_dir())
            self.assertEqual(len(klt.sim_calls()), 3)
            # The original checkout is gone. The new one produces the same
            # circuit and shard controls with different xschem path comments.
            replacement = root / "replacement"
            (replacement / "sim").mkdir(parents=True)
            (replacement / "sim/spiceinit").write_bytes((cli.REPO_ROOT / "sim/spiceinit").read_bytes())
            current_netlist = paths.replace("/old/", f"{replacement}/") + TB
            resume = ["--resume", record_id]
            recover = K._recover_cp_report
            finish = K.CpBatchBackend.finish_unit

            def check_exclusive():
                # A second CLI invocation must stop before loading a stale
                # checkpoint, even with the first driver's collection intact.
                with mock.patch.object(checkpoint_mod, "resume") as load:
                    rc, message = run_cli(resume, current_netlist)
                    self.assertEqual(rc, 1, message)
                    self.assertIn("another driver", message)
                    load.assert_not_called()

            def pause_after_validation(*args, **kwargs):
                report = recover(*args, **kwargs)
                check_exclusive()
                return report

            def pause_before_cleanup(*args):
                check_exclusive()
                finish(*args)

            with mock.patch.object(cli, "REPO_ROOT", replacement), \
                 mock.patch.object(cli.report_mod, "git_info", return_value={"sha": "abcdef0", "dirty": False}), \
                 mock.patch.object(K, "_recover_cp_report", side_effect=pause_after_validation), \
                 mock.patch.object(K.CpBatchBackend, "finish_unit", pause_before_cleanup):
                rc2, out2 = run_cli(resume, current_netlist)
            self.assertEqual(rc2, 0, out2)
            self.assertEqual(len(klt.sim_calls()), 3)  # +1 for point 2 only; point 1 never resubmitted
            self.assertEqual(len(klt.requests), 2)
            self.assertFalse((staged / "out").exists())
            self.assertTrue(all(d["id"].startswith("ss_27c_1.80v-") for d in klt.requests[1][0]["decks"]))
            self.assertTrue(record_path.is_file())
            self.assertFalse(ckpt_path.exists())
            record_text = record_path.read_text()
            self.assertIn("`job-1`, `job-2`", record_text)
            self.assertIn("2 job(s)", record_text)
            self.assertIn("20 deck(s)", record_text)


if __name__ == "__main__":
    unittest.main()
