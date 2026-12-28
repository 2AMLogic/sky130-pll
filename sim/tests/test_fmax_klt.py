#!/usr/bin/env python3
"""PDK-free tests for the `klt sim --backend batch` route of the Fmax campaign.

A fake `klt` runner reads the generated request and body netlist, "simulates"
a model divider and writes the report and waveform artifacts `klt sim` would
return, so the grouping, stimulus coupling, window cut, failure policy and
campaign reducer are exercised without a PDK, ngspice, AWS or a fleet.

The same fake also models the two client behaviours the cache handoff relies
on (issue #765): the submit receipt `klt sim` writes right after a launch,
and `--attach <job_id>` re-collecting a retained job without submitting.

    python3 -m unittest discover -s sim/tests -p 'test_fmax_klt.py' -v
"""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import re
import subprocess
import sys
import tarfile
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

SIM_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SIM_DIR))
sys.path.insert(0, str(SIM_DIR / "tests"))

from harness import executor as executor_mod  # noqa: E402
from harness import fmax as F  # noqa: E402
from harness import fmax_cli as C  # noqa: E402
from harness import fmax_klt as K  # noqa: E402
from harness import report as R  # noqa: E402
from pdk_fixture import make_resolved_pdk  # noqa: E402
from test_fmax import MANIFEST, SPEC, make_cells, output_edges, trace  # noqa: E402
from test_klt_submit import (  # noqa: E402
    COLLECT_ERROR, WAIT_REFUSALS, cancelled_after_wait, collection_failure_after_wait,
    plain_collection_failure, refused_shards,
)

NETLIST = """* fake testbench
**.subckt tb
XXXDIV VDD GND CLK RESETB VDD VDD GND GND GND GND FBCLK divider_intN
V1 VDD GND 1.8
V2 CLK GND pulse(0 1.8 0 12.5p 12.5p 442p 909p)
V3 RESETB GND pwl(0 0 5n 0 6n 1.8)
.lib /fake/sky130.lib.spice tt
.include /fake/cells.spice
.subckt divider_intN VDD GND CLK RESETB A B C D E F FBCLK
.ends
.GLOBAL GND
.end
"""

REFUSED = ("batch backend failed: error: 12 vCPU(s) already running + 8 requested exceeds "
           "BATCH_MAX_VCPU=16")


def refusal(n):
    """The diagnostic the harness prints for the fake's n-th invocation's refusal."""
    return (f"fleet at capacity (batch_no_capacity, limit shared_vcpu_budget: {REFUSED}; "
            f"staged job klt-sim-{n:04x})")


def _attempts_per_group(fake, calls=None) -> dict:
    """`klt sim` submissions per group directory, from the fake's recorded
    argv. The campaign chunks one cell into several groups, so a per-group
    count is what a retry policy is actually asserting about."""
    counts: dict = {}
    for cmd in (fake.calls if calls is None else calls):
        gdir = Path(cmd[2]).parent.name
        counts[gdir] = counts.get(gdir, 0) + 1
    return counts


def _attached_groups(fake) -> set:
    return {Path(req).parent.name for _job, req in fake.attaches}


def _klt_receipt_digest(request: dict) -> str:
    """What `klt sim --backend batch` records as a submit receipt's
    `request_sha256`: canonical JSON of the request minus the submission-only
    `batch` fields, which never change what the job computes. Written here
    from the client's documented contract, not shared with the harness, so
    the harness has to compute the same thing on its own to agree."""
    batch = {k: v for k, v in (request.get("batch") or {}).items()
             if k not in ("capacity_wait_s", "max_concurrent_jobs")}
    doc = {**request, "batch": batch} if batch else {k: v for k, v in request.items() if k != "batch"}
    return hashlib.sha256(
        json.dumps(doc, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _envelope(returncode: int, message: str, code) -> SimpleNamespace:
    """A failed `klt ... --format json` invocation: no stdout report, the
    error envelope on stderr, exit 1."""
    err = {"command": "sim", "message": message}
    if code is not None:
        err["code"] = code
    return SimpleNamespace(returncode=returncode, stdout="",
                           stderr=json.dumps({"schema_version": 1, "error": err}, indent=2) + "\n")


class FakeKlt:
    """A `subprocess.run` stand-in modelling `klt sim --backend batch`.

    `version` is what `klt --version` prints and `attach_mode` is how
    `--attach <job_id>` answers once the job is known to the fleet; the
    fleet's memory of launched jobs (`retained`) survives between runs, as
    the real one survives a dead client.
    """

    def __init__(self, fmax_for=lambda n, corner: 1337e6, mode=None, version="0.10.0",
                 attach_mode=None):
        self.fmax_for, self.mode, self.version = fmax_for, mode, version
        self.attach_mode = attach_mode
        self.calls = []        # every fresh `klt sim` submission
        self.attaches = []     # (job id, request path) of every `--attach`
        self.attach_cmds = []  # the full argv of every `--attach`
        self.retained = {}     # job id -> the receipt identity it was launched with
        self.gone = set()      # launched job ids whose job.json has since expired

    def __call__(self, cmd, capture_output=True, text=True, timeout=None):
        if cmd[1:] == ["--version"]:
            if self.version is None:
                raise OSError("cannot spawn klt")
            return SimpleNamespace(returncode=0, stdout=f"klt {self.version}\n", stderr="")
        if "--attach" in cmd:
            return self._attach(cmd)
        self.calls.append(cmd)
        req_path = Path(cmd[2])
        outdir = Path(cmd[cmd.index("-o") + 1])
        req = json.loads(req_path.read_text())
        body = (req_path.parent / req["netlist"]).read_text()
        if self.mode == "capacity_then_ok" and len(self.calls) <= 2:
            return SimpleNamespace(returncode=1, stderr="", stdout=json.dumps({"error": {
                "message": "batch backend failed: error: 8 instance(s) already running + 1 "
                           "requested exceeds BATCH_MAX_CONCURRENT_INSTANCES=8"}}))
        if self.mode == "capacity_forever":
            return SimpleNamespace(returncode=1, stderr="", stdout=json.dumps({"error": {
                "message": "batch_no_capacity", "code": "batch_no_capacity"}}))
        if callable(self.mode):
            return self.mode(f"job-{len(self.calls)}")
        if self.mode == "capacity_staged_forever":
            job = f"klt-sim-{len(self.calls):04x}"
            return SimpleNamespace(returncode=1, stdout="", stderr=(
                f"klt: batch job {job} submitting to <bucket>/jobs/{job}\n" + json.dumps({
                    "schema_version": 1, "error": {"command": "sim", "code": "batch_no_capacity",
                                                   "limit": "shared_vcpu_budget",
                                                   "message": REFUSED}}, indent=2) + "\n"))
        if self.mode == "capacity_corners":
            # Only tt is reported, even if the request included ss.
            corner = {"process": "tt", "temperature_c": 27, "status": "error",
                      "diagnostics": [{"code": "batch_no_capacity", "message": "refused"}]}
            return SimpleNamespace(returncode=1, stdout=json.dumps({"corners": [corner]}), stderr=(
                f"klt: batch job job-{len(self.calls)} submitting to x\nbatch_no_capacity: all workers busy\n"))
        if self.mode == "no_json":
            return SimpleNamespace(returncode=1, stdout="", stderr="boom: no credentials")
        # launch succeeded: from here the job exists on the fleet whatever the client does
        job_id = f"klt-sim-{len(self.calls):04d}"
        self._launch(job_id, outdir, req, body)
        if self.mode == "die_after_launch":
            # the client dies while polling: the receipt is on disk, no report
            return SimpleNamespace(returncode=1, stdout="", stderr=f"killed polling {job_id}")
        if self.mode == "version_refusal":
            msg = "the fleet runner runs klt 0.5.0 but the submitting client is 0.7.0"
            corners = [{"corner_id": "x", "process": p, "temperature_c": t, "status": "error",
                        "diagnostics": [{"code": "batch_job_failed", "message": msg}],
                        "artifacts": {}} for p in req["corners"]["process"]
                       for t in req["corners"]["temperature_c"]]
            return SimpleNamespace(returncode=4, stdout=json.dumps({"corners": corners}), stderr="")
        if self.mode in ("interrupted_then_ok", "interrupted_forever"):
            # count per GROUP, not globally: groups are submitted concurrently,
            # so "the first attempt" is only well defined per group
            seen = len([c for c in self.calls if Path(c[2]).parent == req_path.parent])
            if self.mode == "interrupted_forever" or seen <= 1:
                # a Spot reclaim: the job is lost, so EVERY corner carries the
                # job-level diagnostic and none carries a simulator result
                msg = ("job klt-sim-deadbeef stayed 'interrupted' (Spot reclaimed) "
                       "for 1827s, past batch.interrupted_grace_s=1800s")
                corners = [{"corner_id": f"{p}/novdd/{t:g}C", "process": p,
                            "temperature_c": t, "status": "error",
                            "diagnostics": [{"code": "batch_job_interrupted",
                                             "message": msg}], "artifacts": {}}
                           for p in req["corners"]["process"]
                           for t in req["corners"]["temperature_c"]]
                return SimpleNamespace(returncode=4, stderr="",
                                       stdout=json.dumps({"corners": corners}))
        return SimpleNamespace(returncode=0, stdout=json.dumps(
            self._report(req_path, outdir, req, body, job_id)), stderr="")

    def _launch(self, job_id, outdir, req, body):
        """What the client does between `launch` and its first poll: write
        the submit receipt, bound to the request and the deck it submitted."""
        excluded = {(e["process"], e["temperature_c"]) for e in req.get("exclude", [])}
        unit_count = sum((p, t) not in excluded for p in req["corners"]["process"]
                         for t in req["corners"]["temperature_c"])
        identity = {"request_sha256": _klt_receipt_digest(req),
                    "netlist_sha256": R.sha256_bytes(body.encode())}
        self.retained[job_id] = identity
        outdir.mkdir(parents=True, exist_ok=True)
        (outdir / K.RECEIPT_NAME).write_text(json.dumps({
            "job_id": job_id, "jobs_prefix": "jobs", "region": "us-east-1",
            "profile": "batch-runner-submit", "launched_at": "2026-12-07T00:00:00+00:00",
            **identity, "unit_count": unit_count, "state": None,
        }, indent=2, sort_keys=True) + "\n")

    def _attach(self, cmd):
        """`klt sim <request> -o <out> --backend batch --format json --attach
        <job_id>`: verify the local receipt, look the job up, collect it.
        Nothing is submitted."""
        job_id = cmd[cmd.index("--attach") + 1]
        req_path = Path(cmd[2])
        outdir = Path(cmd[cmd.index("-o") + 1])
        self.attaches.append((job_id, str(req_path)))
        self.attach_cmds.append(list(cmd))
        req = json.loads(req_path.read_text())
        body = (req_path.parent / req["netlist"]).read_text()
        receipt_path = outdir / K.RECEIPT_NAME
        if receipt_path.is_file():
            receipt = json.loads(receipt_path.read_text())
            if (receipt.get("job_id") == job_id
                    and receipt.get("request_sha256") != _klt_receipt_digest(req)):
                return _envelope(1, f"batch backend failed: --attach {job_id}: the supplied "
                                  "request is not the request this job was submitted from",
                                 "resume_fingerprint_mismatch")
        if job_id not in self.retained or job_id in self.gone:
            # since klt 0.10.0 this code is reserved for a plain "not found"
            return _envelope(1, f"batch backend failed: no batch job {job_id!r} in the "
                             "configured bucket under prefix 'jobs' (never submitted, wrong "
                             "bucket/profile/region, or expired)", "batch_unknown_job")
        mode = self.attach_mode
        if mode == "closure":
            # a receipt whose include closure no other host can re-verify
            return _envelope(1, f"batch backend failed: --attach {job_id}: cannot verify the "
                             "submitted include closure on this host (receipt recorded "
                             "unverifiable include entries, keyed to never match a later run)",
                             "resume_fingerprint_mismatch")
        if mode == "access":
            return _envelope(1, "batch backend failed: aws s3api head-object (job.json) "
                             "failed (exit 255): An error occurred (AccessDenied): Access "
                             "Denied", None)
        if mode == "throttle":
            return _envelope(1, "batch backend failed: aws s3api head-object (job.json) "
                             "failed: RequestTimeout", None)
        if mode in ("interrupted", "poll_timeout"):
            code = "batch_job_interrupted" if mode == "interrupted" else "batch_poll_timeout"
            corners = [{"corner_id": f"{p}/novdd/{t:g}C", "process": p, "temperature_c": t,
                        "status": "error", "diagnostics": [{"code": code, "message": mode}],
                        "artifacts": {}} for p in req["corners"]["process"]
                       for t in req["corners"]["temperature_c"]]
            return SimpleNamespace(returncode=4, stdout=json.dumps({"corners": corners}), stderr="")
        if mode == "malformed":
            return SimpleNamespace(returncode=0, stdout="klt sim: done", stderr="")
        if mode == "expired":
            raise subprocess.TimeoutExpired(cmd, 1)
        if mode == "oserror":
            raise OSError("cannot spawn klt")
        return SimpleNamespace(returncode=0, stdout=json.dumps(
            self._report(req_path, outdir, req, body, job_id)), stderr="")

    def _report(self, req_path, outdir, req, body, job_id):
        n = int(re.search(r"n(\d+)_", req_path.parent.name).group(1))
        duts = {}
        for m in re.finditer(r"^VCLK_(\d+) CLK_\d+ GND pulse\(.* ([\d.]+)p\)$", body, re.M):
            duts[int(m.group(1))] = 1 / (float(m.group(2)) * 1e-12)
        supply = float(re.search(r"^V1 VDD GND ([\d.]+)", body, re.M).group(1))
        excluded = {(e["process"], e["temperature_c"]) for e in req.get("exclude", [])}
        stop = float(re.search(r"([\d.]+)n$", req["analysis"]["args"]).group(1)) * 1e-9
        corners = []
        for p in req["corners"]["process"]:
            for t in req["corners"]["temperature_c"]:
                if (p, t) in excluded:
                    continue
                cdir = outdir / f"{p}_novdd_{t:g}C"
                cdir.mkdir(parents=True, exist_ok=True)
                # `logless`: the report names a log the job never left behind
                if self.mode != "logless" or p != "ss":
                    (cdir / "ngspice.log").write_text(f"log {p} {t}\n")
                c = {"corner_id": f"{p}/novdd/{t:g}C", "process": p, "temperature_c": t,
                     "supply_v": {}, "status": "pass", "diagnostics": [], "measurements": [],
                     "artifacts": {"log": str(cdir / "ngspice.log"),
                                   "waveform": str(cdir / "waveform.raw.json")}}
                if self.mode == "corner_error" and p == "ss":
                    c["status"] = "error"
                    c["diagnostics"] = [{"code": "timeout", "message": "corner timed out"}]
                    c["artifacts"] = {}
                    corners.append(c)
                    continue
                cols = []
                for k in sorted(duts):
                    plan = F.stimulus_for(SPEC, n, duts[k], supply)
                    good = duts[k] <= self.fmax_for(n, p)
                    edges = output_edges(plan, skip_cycles=set() if good else set(range(1, 400, 2)))
                    # model trace on the group's common (longer) window
                    tt, vv = trace(plan, edges)
                    cols.append((tt, vv))
                grid_t = sorted({x for tt, _ in cols for x in tt} | {stop})

                def at(tt, vv, x):
                    if x >= tt[-1]:
                        return vv[-1]
                    import bisect
                    i = bisect.bisect_right(tt, x) - 1
                    if i < 0:
                        return vv[0]
                    t0, t1 = tt[i], tt[i + 1]
                    return vv[i] if t1 == t0 else vv[i] + (vv[i + 1] - vv[i]) * (x - t0) / (t1 - t0)

                pts = [[x] + [at(tt, vv, x) for tt, vv in cols] for x in grid_t]
                wave = {"variables": [{"index": 0, "name": "time", "type": "time"}] + [
                    {"index": i + 1, "name": f"v(fbclk_{k})", "type": "voltage"}
                    for i, k in enumerate(sorted(duts))], "points": pts}
                if self.mode == "short_row" and p == "ss":
                    wave["points"] = [[0, 0], [1]]
                (cdir / "waveform.raw.json").write_text(json.dumps(wave))
                corners.append(c)
        return {"status": "pass", "corners": corners, "environment": {
            "engine_version": "46", "remote": {
                "job_id": job_id, "instance_type": "m7i.4xlarge",
                "lifecycle": "spot", "runner_klt_version": "0.5.0",
                "client_klt_version": "0.7.0"}}}


def backend_for(tmp, runner):
    return K.KltBatchBackend(spec=SPEC, manifest=MANIFEST, work_dir=Path(tmp), klt="klt",
                             runner=runner, log=lambda *_: None)


def run_campaign(cells, runner, tmp):
    grid = F.grid(SPEC.search)
    backend = backend_for(tmp, runner)
    backend.preflight = lambda: None
    C.run_campaign(cells, grid, manifest=MANIFEST, spec=SPEC,
                   netlists={c.modulus.n: NETLIST for c in cells}, work_dir=Path(tmp),
                   backend=backend, jobs=1, log=lambda *_: None)
    return grid, backend


class BodyConstruction(unittest.TestCase):
    def group(self, freqs, n=25, supply=1.8):
        g = K.Group(n=n, supply_v=supply)
        for k, f in enumerate(freqs):
            g.freqs[f] = k
        return g

    def test_one_dut_copy_per_frequency_with_coupled_stimulus(self):
        g = self.group([1000e6, 2000e6])
        body, plans = K.build_body(NETLIST, MANIFEST, SPEC, g)
        self.assertEqual(len(re.findall(r"^XXXDIV_\d", body, re.M)), 2)
        for k, f in enumerate([1000e6, 2000e6]):
            plan = F.stimulus_for(SPEC, 25, f, 1.8)
            self.assertIn(f"VCLK_{k} CLK_{k} GND {plan.clk_card}", body)
            self.assertIn(f"VRST_{k} RESETB_{k} GND {plan.reset_card}", body)
            self.assertIn(f"CLK_{k} RESETB_{k}", body)
            self.assertAlmostEqual(plans[f].expected_out_period_s, 25 / f, places=15)
        self.assertIn(".save v(fbclk_0) v(fbclk_1)", body)

    def test_klt_owned_cards_and_old_sources_are_removed(self):
        body, _ = K.build_body(NETLIST, MANIFEST, SPEC, self.group([1000e6]))
        self.assertNotIn(".lib", body)
        self.assertNotIn("\n.end\n", body)
        self.assertNotIn("V2 CLK", body)
        self.assertNotIn("V3 RESETB", body)
        self.assertIn(".include /fake/cells.spice", body)

    def test_supply_sets_rail_and_clock_high_level(self):
        body, _ = K.build_body(NETLIST, MANIFEST, SPEC, self.group([1000e6], supply=1.62))
        self.assertIn("V1 VDD GND 1.62", body)
        self.assertIn("pulse(0 1.62 ", body)
        self.assertIn("pwl(0 0 5000p 0 6000p 1.62)", body)

    def test_testbench_shape_is_enforced(self):
        with self.assertRaises(F.FmaxError):
            K.build_body(NETLIST.replace("XXXDIV", "RXXDIV"), MANIFEST, SPEC, self.group([1e9]))

    def test_request_excludes_unrequested_pairs(self):
        g = self.group([1000e6])
        g.processes, g.temps = ["tt", "ss"], [27.0, 125.0]
        g.needed = {("tt", 27.0), ("ss", 125.0)}
        req = K.build_request(SPEC, g, 1e-7, timeout_s=100, max_workers=2)
        self.assertEqual(req["backend"], "batch")
        self.assertEqual(len(req["exclude"]), 2)
        self.assertEqual(req["options"]["waveforms"], True)

    def test_request_leaves_the_saved_set_to_the_body_save_card(self):
        """`build_body` emits `.save v(fbclk_k)` for exactly the traces the
        reducer reads. klt's default `save_mode: "all"` emits a generated
        `save all` that supersedes it and dumps every internal node: measured
        at 7.9 GB for one corner of one 4-DUT group on the fleet (job
        klt-sim-70bcac3db8d5, 2026-11-14), which is multiple TB over the
        declared 225-cell grid. The request must keep handing the saved set
        back to the netlist."""
        g = self.group([1000e6, 1100e6])
        req = K.build_request(SPEC, g, 1e-7, timeout_s=100, max_workers=2)
        self.assertEqual(req["options"]["save_mode"], "netlist")
        self.assertEqual(req["options"]["waveforms"], True)
        # the body must then carry the .save the request is deferring to, and
        # it must name every DUT copy the measurements reference
        body, _plans = K.build_body(NETLIST, MANIFEST, SPEC, g)
        save = [l for l in body.splitlines() if l.lower().startswith(".save")]
        self.assertEqual(len(save), 1, body)
        for k in range(len(g.freqs)):
            self.assertIn(f"v(fbclk_{k})", save[0])
            self.assertIn(f"v(fbclk_{k})", req["measurements"][k]["spice"])
        # and nothing may widen it back to every node
        self.assertNotIn("save all", body.lower())

    def test_request_asks_klt_sim_to_wait_for_fleet_capacity(self):
        """The fleet is vCPU-budgeted: a submit that does not wait is refused
        with `batch_no_capacity` and never runs (observed on this campaign,
        2026-10-09). `batch.capacity_wait_s` makes `klt sim` re-launch the same
        job with backoff instead of failing the step."""
        req = K.build_request(SPEC, self.group([1000e6]), 1e-7, timeout_s=100, max_workers=2)
        self.assertEqual(req["batch"]["capacity_wait_s"], K.CAPACITY_WAIT_S)
        self.assertGreaterEqual(req["batch"]["capacity_wait_s"], 600.0)
        # the runner-skew policy must survive alongside it
        self.assertEqual(req["batch"]["runner_version_check"], "warn")

    def test_clip_trace_interpolates_at_the_window_end(self):
        t, v = K.clip_trace([0.0, 1.0, 2.0, 3.0], [0.0, 1.0, 2.0, 3.0], 2.5)
        self.assertEqual(t[-1], 2.5)
        self.assertAlmostEqual(v[-1], 2.5)


class Chunking(unittest.TestCase):
    def test_frequencies_are_chunked_in_ascending_order(self):
        cells = make_cells(ns=(25,), corners=("tt",))
        grid = F.grid(SPEC.search)
        reqs = [(cells[0], i, grid[i]) for i in F.coarse_indices(len(grid), SPEC.search.coarse_stride)]
        with tempfile.TemporaryDirectory() as tmp:
            groups, index = backend_for(tmp, FakeKlt())._groups(reqs)
        self.assertEqual([len(g.freqs) for g in groups], [4, 4, 2])
        self.assertEqual(sorted(index), sorted((25, 1.8, grid[i]) for _, i, _ in reqs))
        lows = [min(g.freqs) for g in groups]
        self.assertEqual(lows, sorted(lows))

    def test_chunk_size_is_a_backend_setting(self):
        cells = make_cells(ns=(25,), corners=("tt",))
        grid = F.grid(SPEC.search)
        reqs = [(cells[0], i, grid[i]) for i in F.coarse_indices(len(grid), SPEC.search.coarse_stride)]
        with tempfile.TemporaryDirectory() as tmp:
            backend = K.KltBatchBackend(spec=SPEC, manifest=MANIFEST, work_dir=Path(tmp),
                                        klt="klt", runner=FakeKlt(), chunk_size=2,
                                        log=lambda *_: None)
            groups, index = backend._groups(reqs)
        self.assertEqual([len(g.freqs) for g in groups], [2, 2, 2, 2, 2])
        self.assertEqual(sorted(index), sorted((25, 1.8, grid[i]) for _, i, _ in reqs))

    def test_cache_key_encodes_membership_so_packings_cannot_collide(self):
        # #244 (2026-11-19): cache reuse trusts the group key blindly, so
        # re-slicing the same frequencies with a different --chunk-size must
        # not collide with a report collected under another packing -- the
        # cached waveform's DUT k would be a different frequency and the
        # verdict silent nonsense. Different packing -> different keys; the
        # same packing re-derived -> identical keys.
        cells = make_cells(ns=(25,), corners=("tt",))
        grid = F.grid(SPEC.search)
        reqs = [(cells[0], i, grid[i]) for i in F.coarse_indices(len(grid), SPEC.search.coarse_stride)]
        with tempfile.TemporaryDirectory() as tmp:
            def groups_for(chunk_size):
                backend = K.KltBatchBackend(spec=SPEC, manifest=MANIFEST, work_dir=Path(tmp),
                                            klt="klt", runner=FakeKlt(), chunk_size=chunk_size,
                                            log=lambda *_: None)
                return backend._groups(reqs)[0]
            groups4 = groups_for(4)
            groups2 = groups_for(2)
            groups2_again = groups_for(2)
        keys4 = [g.key for g in groups4]
        keys2 = [g.key for g in groups2]
        self.assertEqual(keys2, [g.key for g in groups2_again])
        self.assertEqual(len(set(keys4)), len(keys4))
        self.assertEqual(len(set(keys2)), len(keys2))
        self.assertFalse(set(keys4) & set(keys2))


class CampaignViaFakeKlt(unittest.TestCase):
    def test_short_row_is_inconclusive_and_next_probe_passes(self):
        cells = make_cells(corners=("ss", "tt"))
        with tempfile.TemporaryDirectory() as tmp:
            fake = FakeKlt(mode="short_row")
            backend = backend_for(tmp, fake)
            backend.preflight = lambda: None
            requests = [(cell, 0, 1e9) for cell in cells]
            args = dict(netlists={25: NETLIST}, stage_no=1, probe_id=C.probe_id)
            bad, good = backend.run(requests, **args)
            self.assertEqual(bad.verdict.status, F.INCONCLUSIVE)
            self.assertIn("row 2: expected 2 columns, got 1", bad.verdict.reason)
            self.assertEqual(good.verdict.status, F.PASS, good.verdict.reason)
            fake.mode = None
            recovered = backend.run(requests, **args)
            self.assertTrue(all(probe.verdict.status == F.PASS for probe in recovered))
            self.assertEqual(len(fake.calls), 1)
            self.assertEqual([job for job, _ in fake.attaches], [bad.extra["batch_job_id"]])

    def test_each_corner_waveform_is_decoded_once_per_reduction_pass(self):
        cells = make_cells(corners=("ss", "tt"))
        freqs = (0.5e9, 1e9, 1.5e9, 2e9)  # one packed group: four DUTs per waveform
        requests = [(cell, k, f) for cell in cells for k, f in enumerate(freqs)]
        reads: list[Path] = []
        grading_reads: list[Path] = []
        decode = K.read_klt_waveform

        def counting_decode(path):
            reads.append(Path(path))
            return decode(path)

        with tempfile.TemporaryDirectory() as tmp:
            backend = backend_for(tmp, FakeKlt(mode="short_row"))
            backend.preflight = lambda: None
            grade_corner = backend._grade_corner

            def record_grading_reads(*args):
                start = len(reads)
                graded = grade_corner(*args)
                grading_reads.extend(reads[start:])
                return graded

            with (mock.patch.object(K, "read_klt_waveform", counting_decode),
                  mock.patch.object(backend, "_grade_corner", record_grading_reads)):
                results = backend.run(requests, netlists={25: NETLIST}, stage_no=1,
                                      probe_id=C.probe_id)
                gdir = Path(tmp) / "klt" / backend.jobs[0]["dir"]
                waves = sorted(gdir.glob("out/*/waveform.raw.json"))
                self.assertEqual(len(waves), 2)
                self.assertCountEqual(grading_reads, waves)
                # Collection validation also reads each waveform before grading.
                self.assertCountEqual(reads, waves * 2)
                # The same probes, each graded on a decode of its own: the
                # rows a per-probe reader would record.
                reads.clear()
                report = json.loads((gdir / "report.json").read_text())
                expected = []
                for cell in cells:
                    corner = K.find_corner(report, cell.point.corner, 27.0)
                    wave_file = gdir / "out" / f"{cell.point.corner}_novdd_27C" / "waveform.raw.json"
                    for k, f in enumerate(freqs):
                        expected.append(K.judge_corner_probe(
                            corner, K.CornerWaveform(wave_file), k,
                            F.stimulus_for(SPEC, 25, f, 1.8), SPEC))
                self.assertEqual(sorted(reads), sorted(waves * len(freqs)))
            self.assertEqual(
                [(r.probe_id, r.verdict) for r in results],
                [(C.probe_id(cell, f), v) for (cell, _, f), v in zip(requests, expected)],
            )
            ss = results[:len(freqs)]
            self.assertEqual([r.cell.point.corner for r in ss], ["ss"] * len(freqs))
            short_row = f"ss_novdd_27C/waveform.raw.json: row 1: expected {len(freqs) + 1} columns, got 2"
            for r in ss:
                self.assertEqual(r.verdict.status, F.INCONCLUSIVE)
                self.assertTrue(r.verdict.reason.endswith(short_row), r.verdict.reason)
            self.assertEqual([r.verdict.status for r in results[len(freqs):]],
                             [F.PASS, F.PASS, F.FAIL, F.FAIL])
            self.assertEqual([r.extra["dut_index"] for r in results], list(range(len(freqs))) * 2)
            for r in results:
                self.assertEqual(r.extra["batch_group"], gdir.name)
                self.assertEqual(r.netlist_sha256, R.sha256_file(gdir / K.NET_NAME))
                self.assertEqual(r.log_file, f"{gdir.name}_{r.cell.point.corner}_27C.log")
                self.assertTrue((Path(tmp) / r.log_file).is_file())
                cdir = gdir / "out" / f"{r.cell.point.corner}_novdd_27C"
                self.assertEqual(r.log_sha256, R.sha256_file(cdir / "ngspice.log"))

    def test_finds_the_modeled_boundary_as_an_adjacent_bracket(self):
        cells = make_cells(ns=(4, 25), corners=("tt", "ss"))
        cap = {"tt": 1337e6, "ss": 1110e6}
        with tempfile.TemporaryDirectory() as tmp:
            grid, backend = run_campaign(cells, FakeKlt(lambda n, c: cap[c]), tmp)
            res = [F.fmax_bracket(c.observed, grid) for c in cells]
            for cell, b in zip(cells, res):
                self.assertEqual(b.status, F.BRACKETED, b.detail)
                self.assertLessEqual(b.pass_hz, cap[cell.point.corner])
                self.assertGreater(b.fail_hz, cap[cell.point.corner])
            p = cells[0].probes[0]
            for key in ("batch_job_id", "batch_group", "netlist_sha256", "log_sha256", "log_file"):
                self.assertTrue(p[key], key)
            self.assertTrue((Path(tmp) / p["log_file"]).is_file())
            self.assertTrue(backend.jobs)

    def test_degraded_divider_is_detected_as_lost_division(self):
        cells = make_cells(ns=(25,), corners=("tt",))
        with tempfile.TemporaryDirectory() as tmp:
            grid, _ = run_campaign(cells, FakeKlt(lambda n, c: 0.0), tmp)
        self.assertEqual(F.fmax_bracket(cells[0].observed, grid).status, F.CENSORED_LOW)

    def test_one_failing_corner_is_inconclusive_not_a_measured_failure(self):
        cells = make_cells(ns=(25,), corners=("tt", "ss"))
        with tempfile.TemporaryDirectory() as tmp:
            grid, _ = run_campaign(cells, FakeKlt(mode="corner_error"), tmp)
        ss = next(c for c in cells if c.point.corner == "ss")
        self.assertTrue(all(s == F.INCONCLUSIVE for s in ss.observed.values()))
        self.assertTrue(all("simulator" in p["reason"] for p in ss.probes))
        tt = next(c for c in cells if c.point.corner == "tt")
        self.assertIn(F.PASS, tt.observed.values())

    def test_job_level_refusal_aborts_with_the_diagnostic_and_never_runs_locally(self):
        cells = make_cells(ns=(25,), corners=("tt",))
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(K.KltBatchError) as cm:
                run_campaign(cells, FakeKlt(mode="version_refusal"), tmp)
        self.assertIn("fleet runner runs klt 0.5.0", str(cm.exception))

    def test_capacity_refusal_is_retried_then_succeeds(self):
        cells = make_cells(ns=(25,), corners=("tt",))
        fake = FakeKlt(mode="capacity_then_ok")
        with tempfile.TemporaryDirectory() as tmp:
            backend = backend_for(tmp, fake)
            backend.sleep = lambda s: None
            backend.preflight = lambda: None
            C.run_campaign(cells, F.grid(SPEC.search), manifest=MANIFEST, spec=SPEC,
                           netlists={25: NETLIST}, work_dir=Path(tmp), backend=backend,
                           jobs=1, log=lambda *_: None)
        self.assertTrue(any(F.PASS in c.observed.values() for c in cells))
        self.assertGreater(len(fake.calls), 2)

    def test_spot_reclaim_is_relaunched_then_succeeds(self):
        """A reclaimed job lost the work; it did not measure anything. Observed
        at job klt-sim-f811a606a6bb (2026-11-14), where one reclaim out of
        three groups aborted the whole run. Re-launching the identical request
        is the documented recovery and is what lets a 45-job campaign finish."""
        cells = make_cells(ns=(25,), corners=("tt",))
        fake = FakeKlt(mode="interrupted_then_ok")
        with tempfile.TemporaryDirectory() as tmp:
            backend = backend_for(tmp, fake)
            backend.sleep = lambda s: None
            backend.preflight = lambda: None
            C.run_campaign(cells, F.grid(SPEC.search), manifest=MANIFEST, spec=SPEC,
                           netlists={25: NETLIST}, work_dir=Path(tmp), backend=backend,
                           jobs=1, log=lambda *_: None)
        self.assertTrue(any(F.PASS in c.observed.values() for c in cells))
        # the group whose job was reclaimed was submitted twice; it then passed
        self.assertEqual(max(_attempts_per_group(fake).values()), 2)
        # the reclaim must not survive as an electrical verdict anywhere
        for c in cells:
            for probe in c.probes:
                self.assertNotIn("batch_job_interrupted", probe.get("reason", ""))

    def test_persistent_spot_reclaim_aborts_rather_than_recording_a_failure(self):
        """A reclaim that never clears is an execution error, not a measured
        frequency boundary: the campaign must abort, never publish a bracket."""
        cells = make_cells(ns=(25,), corners=("tt",))
        fake = FakeKlt(mode="interrupted_forever")
        with tempfile.TemporaryDirectory() as tmp:
            backend = backend_for(tmp, fake)
            backend.sleep = lambda s: None
            backend.preflight = lambda: None
            backend.interrupt_retries = 2
            with self.assertRaises(K.KltBatchError) as cm:
                C.run_campaign(cells, F.grid(SPEC.search), manifest=MANIFEST, spec=SPEC,
                               netlists={25: NETLIST}, work_dir=Path(tmp), backend=backend,
                               jobs=1, log=lambda *_: None)
        self.assertIn("batch_job_interrupted", str(cm.exception))
        # every group it attempted: first submit + exactly 2 re-launches
        for group_dir, n in _attempts_per_group(fake).items():
            self.assertEqual(n, 3, group_dir)
        self.assertFalse(any(c.observed for c in cells))

    def test_a_non_interruption_job_failure_is_never_relaunched(self):
        """Only a lost job is re-launched. A runner-skew refusal is a real
        answer about the request and must abort on the first reply."""
        cells = make_cells(ns=(25,), corners=("tt",))
        fake = FakeKlt(mode="version_refusal")
        with tempfile.TemporaryDirectory() as tmp:
            backend = backend_for(tmp, fake)
            backend.sleep = lambda s: None
            backend.preflight = lambda: None
            with self.assertRaises(K.KltBatchError):
                C.run_campaign(cells, F.grid(SPEC.search), manifest=MANIFEST, spec=SPEC,
                               netlists={25: NETLIST}, work_dir=Path(tmp), backend=backend,
                               jobs=1, log=lambda *_: None)
        # one reply per group, never a re-launch
        for group_dir, n in _attempts_per_group(fake).items():
            self.assertEqual(n, 1, group_dir)

    def test_is_job_interruption_discriminates_the_codes(self):
        self.assertTrue(K.is_job_interruption("batch_job_interrupted: Spot reclaimed"))
        self.assertFalse(K.is_job_interruption("batch_no_capacity"))
        self.assertFalse(K.is_job_interruption("batch_job_failed: runner skew"))

    def test_persistent_capacity_refusal_aborts_without_local_fallback(self):
        cells = make_cells(ns=(25,), corners=("tt",))
        with tempfile.TemporaryDirectory() as tmp:
            backend = backend_for(tmp, FakeKlt(mode="capacity_forever"))
            backend.sleep = lambda s: None
            backend.capacity_retries = 2
            backend.preflight = lambda: None
            with self.assertRaises(K.KltBatchError) as cm:
                C.run_campaign(cells, F.grid(SPEC.search), manifest=MANIFEST, spec=SPEC,
                               netlists={25: NETLIST}, work_dir=Path(tmp), backend=backend,
                               jobs=1, log=lambda *_: None)
        self.assertIn("batch_no_capacity", str(cm.exception))
        self.assertIn(": fleet at capacity (batch_no_capacity: batch_no_capacity)",
                      str(cm.exception))

    def test_persistent_staged_refusal_aborts_naming_the_bound_and_the_staged_job(self):
        """The abort carries the same diagnostic as every retry line: the bound
        the fleet named, in its own words, and the job the last attempt staged.
        Groups run concurrently, so the test reads the job ids off the output
        instead of assuming an invocation order; every attempt but each group's
        last is logged as a retry, and a refused launch is never a recorded job
        (issue #869)."""
        cells = make_cells(ns=(25,), corners=("tt",))
        fake = FakeKlt(mode="capacity_staged_forever")
        lines = []
        with tempfile.TemporaryDirectory() as tmp:
            backend = backend_for(tmp, fake)
            backend.log = lines.append
            backend.sleep = lambda s: None
            backend.capacity_retries = 2
            backend.preflight = lambda: None
            with self.assertRaises(K.KltBatchError) as cm:
                C.run_campaign(cells, F.grid(SPEC.search), manifest=MANIFEST, spec=SPEC,
                               netlists={25: NETLIST}, work_dir=Path(tmp), backend=backend,
                               jobs=1, log=lambda *_: None)
        gkey, diagnostic = re.fullmatch(r"(\S+): klt sim exit 1 with no JSON report: (.*)",
                                        str(cm.exception)).groups()
        final = int(re.search(r"staged job klt-sim-([0-9a-f]+)\)$", diagnostic)[1], 16)
        self.assertEqual(diagnostic, refusal(final))
        retried = [l for l in lines if "fleet at capacity" in l]
        self.assertEqual(len(retried), len(fake.calls) - len(_attempts_per_group(fake)))
        earlier = [int(n, 16) for n, _ in re.findall(
            rf"^  {re.escape(gkey)}: fleet at capacity .*staged job klt-sim-([0-9a-f]+)\); "
            r"retry (\d)/2 in 120s$", "\n".join(retried), re.M)]
        self.assertEqual(len(earlier), 2)
        self.assertLess(earlier[0], earlier[1])
        self.assertLess(earlier[1], final)
        self.assertIn(f"  {gkey}: {refusal(earlier[0])}; retry 1/2 in 120s", retried)
        self.assertIn(f"  {gkey}: {refusal(earlier[1])}; retry 2/2 in 120s", retried)
        self.assertFalse(backend.jobs)

    def test_refusal_in_corner_report_keeps_the_diagnostic_and_final_staged_job(self):
        for corners, reason in (
                (("tt",), "batch_no_capacity: refused"),
                (("tt", "ss"), "incomplete report, not cached: no usable record for corner ss 27C")):
            with self.subTest(corners=corners), tempfile.TemporaryDirectory() as tmp:
                cells = make_cells(corners=corners)
                backend = backend_for(tmp, FakeKlt(mode="capacity_corners"))
                backend.preflight = lambda: None
                backend.sleep = lambda s: None
                backend.capacity_retries = 1
                lines = []
                backend.log = lines.append
                with self.assertRaises(K.KltBatchError) as cm:
                    backend.run([(cell, 0, 1e9) for cell in cells], netlists={25: NETLIST},
                                stage_no=1, probe_id=C.probe_id)
                self.assertIn(reason, str(cm.exception))
                detail = "fleet at capacity (batch_no_capacity: all workers busy; staged job"
                self.assertIn(f"{detail} job-2)", str(cm.exception))
                self.assertIn(f"{detail} job-1); retry 1/1 in 120s", "\n".join(lines))
                if "ss" in corners:
                    self.assertEqual(list(backend.cache_dir.glob("*/report.json")), [])

    def failure_after_wait(self, response, submits):
        """Run one stage against a `klt` that always answers `response`;
        `submits` is how many paid jobs that costs."""
        fake = FakeKlt(mode=response)
        with tempfile.TemporaryDirectory() as tmp:
            backend = backend_for(tmp, fake)
            backend.preflight = lambda: None
            backend.sleep = lambda s: None
            backend.capacity_retries = 1
            with self.assertRaises(K.KltBatchError) as caught:
                backend.run([(c, 0, 1e9) for c in make_cells(corners=("tt",))],
                            netlists={25: NETLIST}, stage_no=1, probe_id=C.probe_id)
        self.assertEqual(len(fake.calls), submits)
        return str(caught.exception)

    def test_a_collection_failure_after_a_capacity_wait_is_not_resubmitted(self):
        """A job that waited, launched and then failed to collect is not a
        refusal to wait out: one submission, and the failure as klt said it."""
        failure = self.failure_after_wait(collection_failure_after_wait, 1)
        self.assertIn("batch_collect_credentials", failure)
        self.assertIn("job finished but the artifact download was denied", failure)
        self.assertNotIn("fleet at capacity", failure)
        failure = self.failure_after_wait(plain_collection_failure, 1)
        self.assertIn(COLLECT_ERROR, failure)
        self.assertNotIn("fleet at capacity", failure)

    def test_a_cancelled_job_after_a_capacity_wait_is_not_resubmitted(self):
        """The fleet wrote the job off after a capacity wait and a launch
        (#892): the driver reports that and pays for no replacement."""
        failure = self.failure_after_wait(lambda job: cancelled_after_wait(job, stream="stderr"), 1)
        self.assertIn('"batch_job_cancelled"', failure)
        self.assertIn("job job-1 was cancelled by the fleet", failure)
        self.assertNotIn("fleet at capacity", failure)

    def test_exhausted_wait_raises_with_final_refusal_and_job(self):
        for response, detail in WAIT_REFUSALS:
            with self.subTest(response=response.__name__):
                self.assertIn(f"fleet at capacity ({detail}; staged job job-2)",
                              self.failure_after_wait(response, 2))

    def test_nonobject_report_keeps_final_staged_refusal_on_validation_error(self):
        def refused(job_id):
            return SimpleNamespace(returncode=4, stdout="[]", stderr=(
                f"klt: batch job {job_id} submitting to x\nbatch_no_capacity: all workers busy\n"))

        error = self.failure_after_wait(refused, 2)
        self.assertIn("expected a report object with a corners array", error)
        self.assertIn("fleet at capacity (batch_no_capacity: all workers busy; staged job job-2)", error)

    def test_missing_report_aborts(self):
        cells = make_cells(ns=(25,), corners=("tt",))
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(K.KltBatchError) as cm:
                run_campaign(cells, FakeKlt(mode="no_json"), tmp)
        self.assertIn("no credentials", str(cm.exception))

    def test_collected_reports_are_reused_on_rerun(self):
        cells = make_cells(ns=(25,), corners=("tt",))
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp) / "cache"
            fake = FakeKlt()
            b1 = K.KltBatchBackend(spec=SPEC, manifest=MANIFEST, work_dir=Path(tmp), cache_dir=cache,
                                   klt="klt", runner=fake, log=lambda *_: None)
            b1.preflight = lambda: None
            C.run_campaign(cells, F.grid(SPEC.search), manifest=MANIFEST, spec=SPEC,
                           netlists={25: NETLIST}, work_dir=Path(tmp), backend=b1, jobs=1,
                           log=lambda *_: None)
            first = len(fake.calls)
            cells2 = make_cells(ns=(25,), corners=("tt",))
            fake2 = FakeKlt()
            b2 = K.KltBatchBackend(spec=SPEC, manifest=MANIFEST, work_dir=Path(tmp), cache_dir=cache,
                                   klt="klt", runner=fake2, log=lambda *_: None)
            b2.preflight = lambda: None
            C.run_campaign(cells2, F.grid(SPEC.search), manifest=MANIFEST, spec=SPEC,
                           netlists={25: NETLIST}, work_dir=Path(tmp), backend=b2, jobs=1,
                           log=lambda *_: None)
        self.assertGreater(first, 0)
        self.assertEqual(fake2.calls, [])
        self.assertEqual(cells[0].observed, cells2[0].observed)
        # the reuse keeps the original submission's job ids and body hashes
        self.assertEqual([p["batch_job_id"] for p in cells[0].probes],
                         [p["batch_job_id"] for p in cells2[0].probes])
        self.assertEqual([p["netlist_sha256"] for p in cells[0].probes],
                         [p["netlist_sha256"] for p in cells2[0].probes])

    def _cached_campaign(self, tmp, cache, runner, cells, netlist):
        b = K.KltBatchBackend(spec=SPEC, manifest=MANIFEST, work_dir=Path(tmp), cache_dir=cache,
                              klt="klt", runner=runner, log=lambda *_: None)
        b.preflight = lambda: None
        C.run_campaign(cells, F.grid(SPEC.search), manifest=MANIFEST, spec=SPEC,
                       netlists={c.modulus.n: netlist for c in cells}, work_dir=Path(tmp),
                       backend=b, jobs=1, log=lambda *_: None)

    def test_a_body_change_resubmits_under_a_new_cache_key(self):
        """The group cache key fingerprints the body and the request
        (issue #541): a rerun with a changed netlist under the same cache
        submits again instead of reusing the old report while stamping it
        with the new body's hash. Each probe then names the body of its own
        submission, and the first generation stays in the cache root."""
        revised = NETLIST.replace("/fake/cells.spice", "/fake/revised.spice")
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp) / "cache"
            self._cached_campaign(tmp, cache, FakeKlt(),
                                  make_cells(ns=(25,), corners=("tt",)), NETLIST)
            first = {d.name for d in cache.iterdir()}
            for name in first:
                self.assertIn("/fake/cells.spice", (cache / name / K.NET_NAME).read_text())

            cells2 = make_cells(ns=(25,), corners=("tt",))
            fake2 = FakeKlt()
            self._cached_campaign(tmp, cache, fake2, cells2, revised)
            self.assertTrue(fake2.calls)  # a stale reuse would submit nothing
            for c in cells2:
                for p in c.probes:
                    gdir = cache / p["batch_group"]
                    self.assertNotIn(p["batch_group"], first)
                    self.assertIn("/fake/revised.spice", (gdir / K.NET_NAME).read_text())
                    self.assertEqual(p["netlist_sha256"], R.sha256_file(gdir / K.NET_NAME))
            # the first generation's report and body survive the second run
            for name in first:
                self.assertTrue((cache / name / "report.json").is_file())
                self.assertIn("/fake/cells.spice", (cache / name / K.NET_NAME).read_text())

    def test_corner_expansion_collects_the_added_corner(self):
        """A corner subset collected first must not be handed to a later
        full-matrix run of the same group (issue #541): the corner set is
        part of the request, hence of the cache key, so the expansion
        submits and the added corner gets an electrical verdict rather
        than INCONCLUSIVE 'corner missing from the report'."""
        cap = {"tt": 1337e6, "ss": 1110e6}
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp) / "cache"
            self._cached_campaign(tmp, cache, FakeKlt(lambda n, c: cap[c]),
                                  make_cells(ns=(25,), corners=("tt",)), NETLIST)
            first = {d.name for d in cache.iterdir()}

            both = make_cells(ns=(25,), corners=("tt", "ss"))
            fake2 = FakeKlt(lambda n, c: cap[c])
            self._cached_campaign(tmp, cache, fake2, both, NETLIST)
            self.assertTrue(fake2.calls)
            grid = F.grid(SPEC.search)
            ss = next(c for c in both if c.point.corner == "ss")
            self.assertEqual(F.fmax_bracket(ss.observed, grid).status, F.BRACKETED)
            for c in both:
                for p in c.probes:
                    gdir = cache / p["batch_group"]
                    self.assertEqual(p["netlist_sha256"], R.sha256_file(gdir / K.NET_NAME))
                    self.assertNotIn("corner missing", p["reason"])
            for name in first:
                self.assertTrue((cache / name / "report.json").is_file())

    def test_a_legacy_cache_directory_cannot_supply_a_hit(self):
        """A group directory named before the (body, request) fingerprint
        (`s1_n25_1.80v_c0`, the scheme this cache used until issue #541)
        is a cold miss even with a readable successful report in it: the
        first run submits, and the entry it writes is what an identical
        rerun then reuses."""
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp) / "cache"
            self._cached_campaign(tmp, cache, FakeKlt(),
                                  make_cells(ns=(25,), corners=("tt",)), NETLIST)
            legacy = set()
            for d in sorted(p for p in cache.iterdir() if p.is_dir()):
                old = cache / d.name.rsplit("_", 1)[0]
                if old != d and not old.exists():
                    d.rename(old)
                    legacy.add(old.name)
            self.assertTrue(legacy)

            fake2 = FakeKlt()
            self._cached_campaign(tmp, cache, fake2,
                                  make_cells(ns=(25,), corners=("tt",)), NETLIST)
            self.assertTrue(fake2.calls)  # the legacy report is not a hit
            for name in legacy:
                self.assertTrue((cache / name / "report.json").is_file())

            fake3 = FakeKlt()
            self._cached_campaign(tmp, cache, fake3,
                                  make_cells(ns=(25,), corners=("tt",)), NETLIST)
            self.assertEqual(fake3.calls, [])  # the new entry hits


def _receipt(cache: Path, group: str) -> dict:
    return json.loads((cache / group / "out" / K.RECEIPT_NAME).read_text())


def _handoff(cache_a: Path, cache_b: Path, dest: Path) -> list:
    """Move cache_a's receipt-bearing groups to a second cache root the way
    another host receives them: pack, extract under a new root."""
    names = [name for name, _job in K.write_handoff(cache_a, dest)]
    with tarfile.open(dest) as tar:
        tar.extractall(cache_b, filter="data")
    return names


class CacheHandoff(unittest.TestCase):
    """The batch cache travels between hosts through klt's submit receipt
    (issue #765): a group directory that carries a receipt for exactly its
    own request and netlist is re-collected with `--attach <job_id>` instead
    of being submitted again."""

    def _backend(self, tmp, cache, fake, log=None, **kw):
        b = K.KltBatchBackend(spec=SPEC, manifest=MANIFEST, work_dir=Path(tmp), cache_dir=cache,
                              klt="klt", runner=fake, log=log or (lambda *_: None), **kw)
        b.preflight = lambda: None
        return b

    def _campaign(self, cells, tmp, cache, fake, log=None, netlist=NETLIST, **kw):
        b = self._backend(tmp, cache, fake, log=log, **kw)
        C.run_campaign(cells, F.grid(SPEC.search), manifest=MANIFEST, spec=SPEC,
                       netlists={c.modulus.n: netlist for c in cells}, work_dir=Path(tmp),
                       backend=b, jobs=1, log=lambda *_: None)
        return b

    def _probe(self, backend, netlist=NETLIST, n=25, corners=("tt",)):
        cells = make_cells(ns=(n,), corners=corners)
        return backend.run([(cell, 0, 800e6) for cell in cells], netlists={n: netlist},
                           stage_no=1, probe_id=C.probe_id)

    def _each_stage1_group_fails(self, tmp, cache, fake, **kw) -> list:
        """Run every stage-1 group through `_run_group`, each expected to
        raise, one at a time (a pooled run stops at the first failure and
        cancels the groups not yet started). -> the error messages."""
        b = self._backend(tmp, cache, fake, **kw)
        grid = F.grid(SPEC.search)
        cells = make_cells(ns=(25,), corners=("tt",))
        requests = [(c, i, grid[i]) for c in cells for i in F.stage1_indices(grid, SPEC)]
        errors = []
        for g in b._groups(requests)[0]:
            with self.assertRaises(K.KltBatchError) as cm:
                b._run_group(g, NETLIST, 1)
            errors.append(str(cm.exception))
        return errors

    def _abandoned(self, tmp, cache, fake, **kw) -> list:
        """A first run whose client dies polling every stage-1 job it
        launched."""
        return self._each_stage1_group_fails(tmp, cache, fake, **kw)

    def test_a_dead_client_leaves_a_receipt_and_another_cache_root_attaches(self):
        """Stage 1 launches, then the client is killed before any report is
        written. The receipts survive; packed and extracted under a different
        `--klt-cache` root, the next run re-attaches to every retained job
        and the unchanged reducer reads the collected artifacts."""
        fake = FakeKlt(mode="die_after_launch")
        with tempfile.TemporaryDirectory() as tmp:
            cache_a, cache_b = Path(tmp) / "cache-a", Path(tmp) / "cache-b"
            errors = self._abandoned(tmp, cache_a, fake)
            launched = set(_attempts_per_group(fake))
            self.assertGreaterEqual(len(launched), 3)
            self.assertTrue(all("no JSON report" in e for e in errors), errors)
            for name in launched:
                receipt = _receipt(cache_a, name)
                self.assertRegex(receipt["job_id"], r"^klt-sim-[0-9a-f]+$")
                self.assertFalse((cache_a / name / "report.json").exists(), name)

            names = _handoff(cache_a, cache_b, Path(tmp) / "handoff.tar.gz")
            self.assertEqual(sorted(names), sorted(launched))
            with tarfile.open(Path(tmp) / "handoff.tar.gz") as tar:
                self.assertEqual(sorted(tar.getnames()),
                                 sorted(f"{n}/{m}" for n in launched for m in K.HANDOFF_MEMBERS))

            fake.mode = None
            before = len(fake.calls)
            cells = make_cells(ns=(25,), corners=("tt",))
            logs = []
            backend = self._campaign(cells, tmp, cache_b, fake, log=logs.append)
            # every handed-off group was attached, by the job its receipt names,
            # and none of them was submitted again
            self.assertEqual(Counter(j for j, _ in fake.attaches),
                             Counter(_receipt(cache_b, n)["job_id"] for n in launched))
            self.assertEqual(_attached_groups(fake), launched)
            # the documented re-attach: the group's own request and `-o`, so
            # the client finds the receipt where it wrote it, and no more
            for cmd in fake.attach_cmds:
                gdir = Path(cmd[2]).parent
                self.assertEqual(cmd, ["klt", "sim", str(gdir / K.REQUEST_NAME), "-o",
                                       str(gdir / "out"), "--backend", "batch", "--format",
                                       "json", "--attach", _receipt(cache_b, gdir.name)["job_id"]])
            fresh = set(_attempts_per_group(fake, fake.calls[before:]))
            self.assertFalse(fresh & launched)  # the refinement stage submits its own groups
            self.assertTrue(any("re-attaching to batch job" in line for line in logs), logs)
            # the same electrical verdicts a direct run gives, under the
            # original submission's job ids
            ref_tmp = Path(tmp) / "ref"
            ref_tmp.mkdir()
            ref = make_cells(ns=(25,), corners=("tt",))
            self._campaign(ref, ref_tmp, Path(tmp) / "cache-ref", FakeKlt())
            self.assertEqual([[c.observed] for c in cells], [[c.observed] for c in ref])
            self.assertEqual([[(p["probe_id"], p["status"], p["reason"]) for p in c.probes]
                              for c in cells],
                             [[(p["probe_id"], p["status"], p["reason"]) for p in c.probes]
                              for c in ref])
            for cell in cells:
                for p in cell.probes:
                    self.assertEqual(p["netlist_sha256"],
                                     R.sha256_file(cache_b / p["batch_group"] / K.NET_NAME))
                    self.assertTrue(p["log_sha256"], p)
                    self.assertEqual(p["log_sha256"], R.sha256_file(Path(tmp) / p["log_file"]), p)
                    if p["batch_group"] in launched:
                        self.assertEqual(p["batch_job_id"],
                                         _receipt(cache_b, p["batch_group"])["job_id"])
            attached = {j["dir"]: j["collected_by"] for j in backend.jobs if j["dir"] in launched}
            self.assertEqual(attached, {n: "attach" for n in launched})
            self.assertTrue(all(j["collected_by"] == "submit" for j in backend.jobs
                                if j["dir"] not in launched))
            # the collected report is cached like a submission's: a third run
            # on that root touches the fleet for nothing
            self.assertTrue(all((cache_b / n / "report.json").is_file() for n in launched))
            fake3 = FakeKlt()
            self._campaign(make_cells(ns=(25,), corners=("tt",)), tmp, cache_b, fake3)
            self.assertEqual((fake3.calls, fake3.attaches), ([], []))

    def test_handoff_job_id_names_why_a_receipt_is_not_trusted(self):
        """Each binding of the receipt to its directory is checked on its
        own: the job id, the saved inputs, the request digest and the
        netlist digest."""
        fake = FakeKlt(mode="die_after_launch")
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp) / "cache"
            self._abandoned(tmp, cache, fake)
            gdir = cache / next(iter(_attempts_per_group(fake)))
            body = (gdir / K.NET_NAME).read_text()
            request = (gdir / K.REQUEST_NAME).read_text()
            receipt_path = gdir / "out" / K.RECEIPT_NAME
            receipt = json.loads(receipt_path.read_text())

            def why():
                return K.handoff_job_id(gdir, body, request)

            job_id = receipt["job_id"]
            self.assertEqual(why(), (job_id, ""))
            for field, value, reason in (
                    ("job_id", "--submit-only", "names no job id"),
                    ("job_id", "", "names no job id"),
                    ("request_sha256", "0" * 64, "not written for the saved request"),
                    ("netlist_sha256", "0" * 64, "not written for the saved netlist")):
                with self.subTest(field=field, value=value):
                    receipt_path.write_text(json.dumps({**receipt, field: value}))
                    job, got = why()
                    self.assertIsNone(job)
                    self.assertIn(reason, got)
            # a receipt that names no deck cannot show the saved deck is the
            # one it was launched for: a miss
            no_digest = {k: v for k, v in receipt.items() if k != "netlist_sha256"}
            for variant in (no_digest, {**receipt, "netlist_sha256": None}):
                receipt_path.write_text(json.dumps(variant))
                self.assertIsNone(why()[0])
                self.assertIn("not written for the saved netlist", why()[1])
            receipt_path.write_text("{not json")
            self.assertEqual(why()[1], "no readable submit receipt under out/" + K.RECEIPT_NAME)
            receipt_path.unlink()
            self.assertEqual(why()[1], "no readable submit receipt under out/" + K.RECEIPT_NAME)
            receipt_path.write_text(json.dumps(receipt))
            self.assertEqual(why(), (job_id, ""))
            self.assertEqual(K.handoff_job_id(gdir, body + "* edited\n", request)[1],
                             f"saved {K.NET_NAME} is not the group's current input")
            self.assertEqual(K.handoff_job_id(gdir, body, request + " ")[1],
                             f"saved {K.REQUEST_NAME} is not the group's current input")
            (gdir / K.REQUEST_NAME).unlink()
            self.assertEqual(K.handoff_job_id(gdir, body, request)[1],
                             f"saved {K.REQUEST_NAME} is missing")

    def test_a_usable_local_report_avoids_every_fleet_call(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp) / "cache"
            fake = FakeKlt()
            first = make_cells(ns=(25,), corners=("tt",))
            self._campaign(first, tmp, cache, fake)
            self.assertTrue(fake.calls)
            fake2 = FakeKlt()
            second = make_cells(ns=(25,), corners=("tt",))
            backend = self._campaign(second, tmp, cache, fake2)
            self.assertEqual((fake2.calls, fake2.attaches), ([], []))
            self.assertTrue(backend.jobs)
            self.assertEqual({j["collected_by"] for j in backend.jobs}, {"reuse"})
            self.assertEqual([p["batch_job_id"] for p in first[0].probes],
                             [p["batch_job_id"] for p in second[0].probes])

    def test_an_absent_receipt_takes_the_fresh_path_without_attaching(self):
        """A group the fleet refused to launch has its inputs on disk but no
        receipt: there is no job to re-collect."""
        fake = FakeKlt(mode="capacity_forever")
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp) / "cache"
            self._abandoned(tmp, cache, fake, capacity_retries=1, sleep=lambda s: None)
            refused = set(_attempts_per_group(fake))
            self.assertTrue(refused)
            for name in refused:
                self.assertTrue((cache / name / K.REQUEST_NAME).is_file(), name)
                self.assertFalse((cache / name / "out" / K.RECEIPT_NAME).exists(), name)
            fake2 = FakeKlt()
            self._campaign(make_cells(ns=(25,), corners=("tt",)), tmp, cache, fake2)
            self.assertEqual(fake2.attaches, [])
            attempts = _attempts_per_group(fake2)
            for name in refused:
                self.assertEqual(attempts.get(name), 1, name)

    def test_a_receipt_for_changed_inputs_takes_the_fresh_path_without_attaching(self):
        """A receipt is trusted only for exactly the request and netlist in
        its directory: an edited request, an edited deck or a receipt whose
        digest belongs to another request are all cold misses, and the fresh
        path replaces the edited files with the group's own inputs."""
        fake = FakeKlt(mode="die_after_launch")
        with tempfile.TemporaryDirectory() as tmp:
            cache_b = Path(tmp) / "cache-b"
            self._abandoned(tmp, Path(tmp) / "cache-a", fake)
            names = sorted(_handoff(Path(tmp) / "cache-a", cache_b, Path(tmp) / "h.tar.gz"))
            self.assertGreaterEqual(len(names), 3)
            edited = {}

            g = cache_b / names[0]
            req = json.loads((g / K.REQUEST_NAME).read_text())
            req["options"]["timeout_s"] += 1
            (g / K.REQUEST_NAME).write_text(json.dumps(req, indent=1, sort_keys=True) + "\n")
            edited[names[0]] = K.REQUEST_NAME
            g = cache_b / names[1]
            (g / K.NET_NAME).write_text((g / K.NET_NAME).read_text() + "* edited deck\n")
            edited[names[1]] = K.NET_NAME
            g = cache_b / names[2]
            receipt = _receipt(cache_b, names[2])
            receipt["request_sha256"] = "0" * 64
            (g / "out" / K.RECEIPT_NAME).write_text(json.dumps(receipt, indent=2, sort_keys=True))
            edited[names[2]] = "out/" + K.RECEIPT_NAME
            untouched = set(names) - set(edited)

            fake.mode = None
            logs = []
            before = len(fake.calls)
            self._campaign(make_cells(ns=(25,), corners=("tt",)), tmp, cache_b, fake, log=logs.append)
            fresh = _attempts_per_group(fake, fake.calls[before:])
            for name, what in edited.items():
                self.assertEqual(fresh.get(name), 1, (name, what))   # submitted afresh ...
                self.assertNotIn(name, _attached_groups(fake), (name, what))  # ... without attaching
                self.assertTrue(any(line.startswith(f"  {name}: submit receipt not trusted (")
                                    for line in logs),
                                (name, what))
            self.assertEqual(_attached_groups(fake) & set(names), untouched)
            self.assertFalse(fresh.keys() & untouched)
            # the fresh path overwrote each edited input with the group's own
            self.assertNotIn("edited deck", (cache_b / names[1] / K.NET_NAME).read_text())
            self.assertNotEqual(_receipt(cache_b, names[2])["request_sha256"], "0" * 64)

    def test_the_handoff_carries_only_groups_with_a_submit_receipt(self):
        """Collected or not, a group with a receipt can be re-collected and
        travels; a group that never launched, or whose receipt names no job,
        cannot and does not. Reports and simulator outputs never travel."""
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp) / "cache"
            self._campaign(make_cells(ns=(25,), corners=("tt",)), tmp, cache, FakeKlt())
            collected = sorted(d.name for d in cache.iterdir() if d.is_dir())
            self.assertTrue(all((cache / n / "report.json").is_file() for n in collected))

            def plant(name, files):
                for rel, text in files.items():
                    p = cache / name / rel
                    p.parent.mkdir(parents=True, exist_ok=True)
                    p.write_text(text)

            inputs = {K.REQUEST_NAME: "{}\n", K.NET_NAME: "* deck\n"}
            receipt = json.dumps({"job_id": "klt-sim-00000000c0de", "state": None})
            plant("s2_n25_1.80v_c0_000000000001", {**inputs, "out/" + K.RECEIPT_NAME: receipt})
            plant("s2_n25_1.80v_c0_000000000002", inputs)
            plant("s2_n25_1.80v_c0_000000000003",
                  {**inputs, "out/" + K.RECEIPT_NAME: json.dumps({"state": None})})
            plant("s2_n25_1.80v_c0_000000000004",
                  {**inputs, "out/" + K.RECEIPT_NAME: "{not json"})
            (cache / "notes.txt").write_text("not a group\n")

            carried = "s2_n25_1.80v_c0_000000000001"
            dest = Path(tmp) / "handoff.tar.gz"
            listed = K.write_handoff(cache, dest)
            self.assertEqual([n for n, _ in listed], sorted(collected + [carried]))
            self.assertEqual(dict(listed)[carried], "klt-sim-00000000c0de")
            with tarfile.open(dest) as tar:
                self.assertEqual(sorted(tar.getnames()), sorted(
                    f"{n}/{m}" for n, _ in listed for m in K.HANDOFF_MEMBERS))
            # extracting it under another root gives every listed group a
            # receipt and nothing else
            root = Path(tmp) / "elsewhere"
            _handoff(cache, root, Path(tmp) / "again.tar.gz")
            for name, _ in listed:
                self.assertTrue((root / name / "out" / K.RECEIPT_NAME).is_file(), name)
                self.assertFalse((root / name / "report.json").exists(), name)
                self.assertEqual(sorted(p.relative_to(root / name).as_posix()
                                        for p in (root / name).rglob("*") if p.is_file()),
                                 sorted(K.HANDOFF_MEMBERS), name)

    def test_a_receipt_is_bound_to_the_request_klt_hashed(self):
        """The harness recomputes the receipt's `request_sha256` the way the
        client does, for the real request shape the campaign builds."""
        fake = FakeKlt()
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp) / "cache"
            self._campaign(make_cells(ns=(25,), corners=("tt", "ss")), tmp, cache, fake)
            for name in _attempts_per_group(fake):
                request = json.loads((cache / name / K.REQUEST_NAME).read_text())
                receipt = _receipt(cache, name)
                self.assertIn("capacity_wait_s", request["batch"])
                self.assertEqual(K.receipt_request_sha256(request), receipt["request_sha256"], name)
                self.assertEqual(receipt["netlist_sha256"], R.sha256_file(cache / name / K.NET_NAME))
        # the submission-only batch fields are outside the digest; everything
        # that changes what the job computes is inside it
        req = K.build_request(SPEC, K.Group(n=25, supply_v=1.8), 1e-7, timeout_s=100, max_workers=2)
        req["batch"]["poll_timeout_s"] = 1000
        base = K.receipt_request_sha256(req)

        def digest(**changes):
            return K.receipt_request_sha256({**req, **changes})

        for field in ("capacity_wait_s", "max_concurrent_jobs"):
            self.assertEqual(digest(batch={**req["batch"], field: 7}), base)
        self.assertNotEqual(digest(batch={**req["batch"], "poll_timeout_s": 1001}), base)
        self.assertNotEqual(digest(options={**req["options"], "timeout_s": 101}), base)
        bare = {k: v for k, v in req.items() if k != "batch"}
        self.assertEqual(K.receipt_request_sha256(bare),
                         K.receipt_request_sha256({**bare, "batch": {}}))

    def test_a_confirmed_missing_job_falls_through_to_the_submit_path(self):
        """`batch_unknown_job` from a client that reserves it for a plain
        "not found": the job is gone, so the group is submitted afresh and
        the fresh launch's receipt replaces the spent one."""
        fake = FakeKlt(mode="die_after_launch")
        with tempfile.TemporaryDirectory() as tmp:
            cache_b = Path(tmp) / "cache-b"
            self._abandoned(tmp, Path(tmp) / "cache-a", fake)
            names = _handoff(Path(tmp) / "cache-a", cache_b, Path(tmp) / "h.tar.gz")
            spent = {n: _receipt(cache_b, n)["job_id"] for n in names}
            fake.gone = set(fake.retained)
            fake.mode = None
            logs = []
            before = len(fake.calls)
            cells = make_cells(ns=(25,), corners=("tt",))
            self._campaign(cells, tmp, cache_b, fake, log=logs.append)
            fresh = _attempts_per_group(fake, fake.calls[before:])
            self.assertEqual(Counter(j for j, _ in fake.attaches if j in fake.gone),
                             Counter(spent.values()))
            for name in names:
                self.assertEqual(fresh.get(name), 1, name)
                self.assertNotEqual(_receipt(cache_b, name)["job_id"], spent[name])
            self.assertTrue(any("is gone" in line for line in logs), logs)
            self.assertTrue(any(F.PASS in c.observed.values() for c in cells))

    def test_attach_failures_keep_the_receipt_and_never_resubmit(self):
        """Everything but a confirmed missing job is surfaced with the
        receipt intact, so the same job can be retried: an interrupted job
        may still be recovered by the fleet, a poll timeout may still be
        running, and an access, transport, malformed or mismatched reply says
        nothing about the job at all. None of them submits, and none of them
        is reduced to an electrical verdict."""
        expected = {"interrupted": "batch_job_interrupted", "poll_timeout": "batch_poll_timeout",
                    "malformed": "klt sim: done", "access": "AccessDenied",
                    "throttle": "RequestTimeout", "expired": "did not complete",
                    "oserror": "did not complete", "closure": "resume_fingerprint_mismatch"}
        for case in expected:
            with self.subTest(attach_mode=case), tempfile.TemporaryDirectory() as tmp:
                fake = FakeKlt(mode="die_after_launch")
                cache_b = Path(tmp) / "cache-b"
                self._abandoned(tmp, Path(tmp) / "cache-a", fake)
                names = _handoff(Path(tmp) / "cache-a", cache_b, Path(tmp) / "h.tar.gz")
                before = {n: (cache_b / n / "out" / K.RECEIPT_NAME).read_bytes() for n in names}
                fake.mode, fake.attach_mode = None, case
                # every handed-off group, one at a time
                errors = self._each_stage1_group_fails(tmp, cache_b, fake)
                self.assertEqual(len(errors), len(names))
                for error in errors:
                    self.assertIn("--attach", error)
                    self.assertIn(expected[case], error)
                self.assertEqual(Counter(j for j, _ in fake.attaches),
                                 Counter(_receipt(cache_b, n)["job_id"] for n in names))
                self.assertFalse(_attempts_per_group(fake, fake.calls[len(names):]))
                for n in names:
                    self.assertEqual((cache_b / n / "out" / K.RECEIPT_NAME).read_bytes(), before[n], n)
                    self.assertFalse((cache_b / n / "report.json").exists(), n)
                # and as a campaign: it aborts and records no verdict at all
                n_calls, n_attaches = len(fake.calls), len(fake.attaches)
                cells = make_cells(ns=(25,), corners=("tt",))
                with self.assertRaises(K.KltBatchError):
                    self._campaign(cells, tmp, cache_b, fake)
                self.assertFalse(_attempts_per_group(fake, fake.calls[n_calls:]))
                self.assertGreater(len(fake.attaches), n_attaches)
                self.assertFalse(any(c.observed or c.probes for c in cells))

    def test_an_unknown_job_on_an_older_client_is_surfaced_not_resubmitted(self):
        """Before klt 0.10.0 the same `batch_unknown_job` code also answered
        a credentials or throttling failure, so on such a client it is not a
        confirmed absence and must not trigger a submission."""
        fake = FakeKlt(mode="die_after_launch", version="0.9.2.dev111")
        with tempfile.TemporaryDirectory() as tmp:
            cache_b = Path(tmp) / "cache-b"
            self._abandoned(tmp, Path(tmp) / "cache-a", fake)
            names = _handoff(Path(tmp) / "cache-a", cache_b, Path(tmp) / "h.tar.gz")
            fake.gone = set(fake.retained)
            fake.mode = None
            before = len(fake.calls)
            with self.assertRaises(K.KltBatchError) as cm:
                self._campaign(make_cells(ns=(25,), corners=("tt",)), tmp, cache_b, fake)
            self.assertIn(K.ATTACH_JOB_GONE_CODE, str(cm.exception))
            self.assertFalse(_attempts_per_group(fake, fake.calls[before:]))
            for n in names:
                self.assertTrue((cache_b / n / "out" / K.RECEIPT_NAME).is_file(), n)

    def test_the_client_version_decides_what_batch_unknown_job_means(self):
        self.assertEqual(K.klt_version_tuple("klt 0.10.1.dev779+g2a47560fb31d\n"), (0, 10, 1))
        self.assertEqual(K.klt_version_tuple("klt 0.10.0"), (0, 10, 0))
        self.assertEqual(K.klt_version_tuple("klt 0.9.2.dev111"), (0, 9, 2))
        self.assertIsNone(K.klt_version_tuple("klt latest"))
        self.assertIsNone(K.klt_version_tuple(""))
        for version, trusted in (("0.10.0", True), ("0.10.1.dev779+g2a47560fb31d", True),
                                 ("0.9.2.dev111", False), ("0.8.0", False), ("latest", False)):
            with self.subTest(version=version), tempfile.TemporaryDirectory() as tmp:
                b = self._backend(tmp, Path(tmp) / "cache", FakeKlt(version=version))
                self.assertEqual(b.trusts_job_gone_code(), trusted)
        with tempfile.TemporaryDirectory() as tmp:
            b = self._backend(tmp, Path(tmp) / "cache", FakeKlt(version=None))
            self.assertFalse(b.trusts_job_gone_code())  # an unanswerable probe is not trusted

    def test_a_checkout_root_change_does_not_change_the_group_key_or_the_deck(self):
        """xschem's `** sch_path:` comments name the checkout; the same DUT
        from another root must hit the same cache directory (issue #765)."""
        def netlist(root):
            return NETLIST.replace(
                "**.subckt tb", f"** sch_path: {root}/sim/divider-n64/tb.sch\n**.subckt tb")
        fake = FakeKlt(mode="die_after_launch")
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp) / "cache"
            decks = []
            for root in ("/work/a", "/work/b"):
                b = self._backend(tmp, cache, fake, repo_root=root)
                g = b._groups([(c, 0, 800e6) for c in make_cells(ns=(25,), corners=("tt",))])[0][0]
                if not decks:
                    with self.assertRaises(K.KltBatchError):
                        b._run_group(g, netlist(root), 1)
                else:
                    b._run_group(g, netlist(root), 1)   # attaches under the other root
                decks.append(sorted(cache.glob("*/" + K.NET_NAME))[-1].read_text())
            self.assertEqual(decks[0], decks[1])
            self.assertNotIn("/work/", decks[0])
            self.assertEqual(len(_attempts_per_group(fake)), 1)
            self.assertEqual(len(fake.calls), 1)       # second root attached, never resubmitted
            self.assertEqual(len(fake.attaches), 1)

    def test_an_electrical_netlist_change_still_starts_cold(self):
        fake = FakeKlt(mode="die_after_launch")
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp) / "cache"
            for text in (NETLIST, NETLIST.replace("V1 VDD GND 1.8", "V1 VDD GND 1.7") + "R1 a b 1\n"):
                b = self._backend(tmp, cache, fake, repo_root="/work/a")
                g = b._groups([(c, 0, 800e6) for c in make_cells(ns=(25,), corners=("tt",))])[0][0]
                with self.assertRaises(K.KltBatchError):
                    b._run_group(g, text, 1)
            self.assertEqual((len(fake.calls), len(fake.attaches)), (2, 0))

    def test_pre_upgrade_completed_cache_and_handoff_keep_the_submitted_deck(self):
        snapshot_path = SIM_DIR / "divider-n64/netlist-snapshots/20260911-074438-073b241.spice"
        snapshot = snapshot_path.read_text()
        old_root = snapshot.splitlines()[0].split(": ", 1)[1].split("/sim/", 1)[0]
        for handoff in (False, True):
            with self.subTest(handoff=handoff), tempfile.TemporaryDirectory() as tmp:
                old_cache = Path(tmp) / "old_cache"
                fake = FakeKlt(mode="die_after_launch" if handoff else None)
                old = self._backend(tmp, old_cache, fake)  # pre-upgrade body was verbatim
                if handoff:
                    with self.assertRaises(K.KltBatchError):
                        self._probe(old, snapshot, n=64)
                else:
                    result, = self._probe(old, snapshot, n=64)
                    self.assertEqual(result.verdict.status, F.PASS)
                gdir = next(old_cache.iterdir())
                deck = (gdir / K.NET_NAME).read_bytes()
                self.assertIn(old_root.encode(), deck)
                job_id, = fake.retained
                if handoff:
                    cache = Path(tmp) / "new_cache"
                    self.assertEqual(_handoff(old_cache, cache, Path(tmp) / "handoff.tgz"),
                                     [gdir.name])
                    root = "/work/new-checkout"
                else:
                    (gdir / "out" / K.RECEIPT_NAME).unlink()
                    cache, root = old_cache, old_root
                fake.mode = None
                backend = self._backend(tmp, cache, fake, repo_root=root)
                result, = self._probe(backend, snapshot.replace(old_root, root), n=64)
                self.assertEqual(result.verdict.status, F.PASS)
                self.assertEqual(result.extra["batch_job_id"], job_id)
                self.assertEqual(result.netlist_sha256, R.sha256_bytes(deck))
                job, = backend.jobs
                self.assertEqual(job["dir"], gdir.name)
                self.assertEqual(job["collected_by"], "attach" if handoff else "reuse")
                self.assertEqual(len(fake.calls), 1)
                self.assertEqual([job for job, _ in fake.attaches], [job_id] if handoff else [])
                exported = Path(tmp) / "exported"
                backend.export_jobs(exported)
                self.assertEqual((exported / gdir.name / K.NET_NAME).read_bytes(), deck)

    def test_legacy_fingerprinted_cache_does_not_match_a_changed_deck(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp) / "cache"
            fake = FakeKlt()
            netlist = "** sch_path: /work/old/tb.sch\n" + NETLIST
            self._probe(self._backend(tmp, cache, fake), netlist)
            changed = netlist.replace("/work/old/", "/work/new/") + "Rextra a b 1k\n"
            backend = self._backend(tmp, cache, fake, repo_root="/work/new")
            self._probe(backend, changed)
            self.assertEqual(len(fake.calls), 2)
            self.assertEqual(fake.attaches, [])
            self.assertEqual(backend.jobs[0]["collected_by"], "submit")

    def test_an_incomplete_attach_report_is_not_cached_and_attaches_again(self):
        class Partial(FakeKlt):
            def _attach(self, cmd):
                if self.attach_mode == "empty_corner":
                    self.attaches.append((cmd[cmd.index("--attach") + 1], cmd[2]))
                    return SimpleNamespace(returncode=0, stdout=json.dumps({"corners": [{}]}), stderr="")
                return super()._attach(cmd)
        fake = Partial(mode="die_after_launch")
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp) / "cache"
            self._abandoned(tmp, cache, fake)
            fake.mode, fake.attach_mode = None, "empty_corner"
            n = len(fake.calls)
            self.assertGreater(n, 0)
            for _ in range(2):
                errors = self._each_stage1_group_fails(tmp, cache, fake)
                self.assertTrue(all("incomplete report" in e for e in errors), errors)
            self.assertEqual(list(cache.glob("*/report.json")), [])
            self.assertEqual(len(fake.calls), n)       # nothing resubmitted
            self.assertEqual(len(fake.attaches), 2 * n)  # attached again, not reused

    def test_a_report_for_another_job_is_not_cached(self):
        class WrongJob(FakeKlt):
            def _report(self, *args):
                report = super()._report(*args)
                report["environment"]["remote"]["job_id"] = "another-job"
                return report

        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp) / "cache"
            fake = WrongJob()
            backend = self._backend(tmp, cache, fake)
            for source in ("submit", "attach"):
                with self.subTest(source=source):
                    with self.assertRaisesRegex(K.KltBatchError, "report names job 'another-job'"):
                        self._probe(backend)
                    self.assertFalse(list(cache.glob("*/report.json")))
            self.assertEqual((len(fake.calls), len(fake.attaches)), (1, 1))

    def test_local_report_must_identify_the_job_in_the_receipt(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp) / "cache"
            fake = FakeKlt()
            backend = self._backend(tmp, cache, fake)
            passing, = self._probe(backend)
            self.assertEqual(passing.verdict.status, F.PASS)
            fake.fmax_for = lambda n, corner: 0
            changed_deck = NETLIST + "Rextra a b 1k\n"
            failing, = self._probe(backend, changed_deck)
            self.assertEqual(failing.verdict.status, F.FAIL)
            self.assertNotEqual(passing.netlist_sha256, failing.netlist_sha256)
            job = failing.extra["batch_job_id"]
            source = cache / passing.extra["batch_group"] / "report.json"
            dest = cache / failing.extra["batch_group"] / "report.json"
            for missing_id in (False, True):
                with self.subTest(missing_id=missing_id):
                    foreign = json.loads(source.read_bytes())
                    if missing_id:
                        del foreign["environment"]["remote"]["job_id"]
                    dest.write_text(json.dumps(foreign))
                    recovered, = self._probe(backend, changed_deck)
                    self.assertEqual(recovered.verdict.status, F.FAIL)
                    self.assertEqual(recovered.extra["batch_job_id"], job)
                    self.assertEqual(backend.jobs[-1]["collected_by"], "attach")
            self.assertEqual([j for j, _ in fake.attaches], [job, job])
            self.assertEqual(len(fake.calls), 2)

    def test_incomplete_artifacts_recover_on_the_recorded_job(self):
        def damage(artifacts, defect):
            if defect == "missing log":
                Path(artifacts["log"]).unlink()
            else:
                Path(artifacts["waveform"]).write_text('{"variables":')

        class DamagedCollection(FakeKlt):
            defect = None

            def _report(self, *args):
                report = super()._report(*args)
                if self.defect:
                    damage(report["corners"][0]["artifacts"], self.defect)
                return report

        for source in ("local", "attach", "submit"):
            for defect in ("missing log", "unreadable waveform"):
                with self.subTest(source=source, defect=defect), tempfile.TemporaryDirectory() as tmp:
                    cache = Path(tmp) / "cache"
                    fake = DamagedCollection()
                    backend = self._backend(tmp, cache, fake)
                    if source == "local":
                        self._probe(backend)
                        report_path, = cache.glob("*/report.json")
                        damage(json.loads(report_path.read_bytes())["corners"][0]["artifacts"], defect)
                    elif source == "attach":
                        first = self._backend(tmp, Path(tmp) / "sender", fake)
                        fake.mode = "die_after_launch"
                        with self.assertRaises(K.KltBatchError):
                            self._probe(first)
                        _handoff(first.cache_dir, cache, Path(tmp) / "handoff.tgz")
                        fake.mode = None
                    if source != "local":
                        fake.defect = defect
                        with self.assertRaisesRegex(K.KltBatchError, defect):
                            self._probe(backend)
                        self.assertFalse(list(cache.glob("*/report.json")))
                    fake.defect = None
                    job, = fake.retained
                    for collected_by in ("attach", "reuse"):
                        result, = self._probe(backend)
                        self.assertEqual(backend.jobs[-1]["collected_by"], collected_by)
                        self.assertEqual(result.extra["batch_job_id"], job)
                        self.assertEqual(result.verdict.status, F.PASS)
                        self.assertEqual(result.log_sha256, R.sha256_file(Path(tmp) / result.log_file))
                    self.assertEqual(len(fake.calls), 1)
                    self.assertEqual([j for j, _ in fake.attaches],
                                     [job, job] if source == "attach" else [job])

    def test_attach_retries_malformed_corners_without_caching_them(self):
        class DamagedReport(FakeKlt):
            def _attach(self, cmd):
                proc = super()._attach(cmd)
                report = json.loads(proc.stdout)
                corner = report["corners"][0]
                if self.attach_mode == "unknown_status":
                    corner["status"] = "unknown-to-schema"
                elif self.attach_mode == "missing_waveform":
                    corner["artifacts"]["waveform"] = "missing.raw.json"
                proc.stdout = json.dumps(report)
                return proc

        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp) / "cache"
            fake = DamagedReport(mode="die_after_launch")
            backend = self._backend(tmp, cache, fake)
            with self.assertRaises(K.KltBatchError):
                self._probe(backend)
            fake.mode = None
            for mode, diagnostic in (("unknown_status", "unsupported status"),
                                     ("missing_waveform", "missing waveform")):
                fake.attach_mode = mode
                with self.assertRaisesRegex(K.KltBatchError, diagnostic):
                    self._probe(backend)
                self.assertFalse(list(cache.glob("*/report.json")))
            fake.attach_mode = None
            result, = self._probe(backend)
            self.assertEqual(result.verdict.status, F.PASS)
            self.assertEqual(backend.jobs[0]["collected_by"], "attach")
            self.assertEqual((len(fake.calls), len(fake.attaches)), (1, 3))

    def test_malformed_local_reports_recover_from_the_receipt(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp) / "cache"
            fake = FakeKlt()
            backend = self._backend(tmp, cache, fake)
            self._probe(backend)
            report_path, = cache.glob("*/report.json")
            for bad_report in (None, [], {"corners": [None]}, "bad-status", "missing-waveform"):
                with self.subTest(report=bad_report):
                    if bad_report == "bad-status":
                        bad_report = json.loads(report_path.read_text())
                        bad_report["corners"][0]["status"] = "unknown-to-schema"
                    elif bad_report == "missing-waveform":
                        report = json.loads(report_path.read_text())
                        Path(report["corners"][0]["artifacts"]["waveform"]).unlink()
                        bad_report = report
                    report_path.write_text(json.dumps(bad_report))
                    result, = self._probe(backend)
                    self.assertEqual(result.verdict.status, F.PASS)
                    self.assertEqual(backend.jobs[-1]["collected_by"], "attach")
            self.assertEqual((len(fake.calls), len(fake.attaches)), (1, 5))

    def test_a_simulator_error_without_a_waveform_can_be_attached_and_reused(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp) / "cache"
            fake = FakeKlt(mode="die_after_launch")
            backend = self._backend(tmp, cache, fake)
            with self.assertRaises(K.KltBatchError):
                self._probe(backend, corners=("tt", "ss"))
            fake.mode = "corner_error"
            for collected_by in ("attach", "reuse"):
                good, bad = self._probe(backend, corners=("tt", "ss"))
                self.assertEqual(good.verdict.status, F.PASS)
                self.assertEqual(bad.verdict.status, F.INCONCLUSIVE)
                self.assertIn("corner timed out", bad.verdict.reason)
                self.assertEqual(backend.jobs[-1]["collected_by"], collected_by)
            self.assertEqual((len(fake.calls), len(fake.attaches)), (1, 1))

    def test_all_shards_refused_abort_and_their_report_cannot_supply_a_cache_hit(self):
        corners = ("tt", "ss")
        for coded in (False, True):
            with self.subTest(coded=coded), tempfile.TemporaryDirectory() as tmp:
                def refused(job_id):
                    proc = refused_shards(job_id, coded=coded, processes=corners)
                    if coded:
                        proc.stderr += "klt: previous job: batch_job_interrupted\n"
                    return proc

                fake = FakeKlt(mode=refused)
                cache = Path(tmp) / "cache"
                backend = self._backend(tmp, cache, fake, capacity_retries=1, sleep=lambda _: None)
                with self.assertRaises(K.KltBatchError) as caught:
                    self._probe(backend, corners=corners)
                self.assertIn("fleet at capacity", str(caught.exception))
                self.assertIn("all workers busy", str(caught.exception))
                self.assertIn("staged job job-2", str(caught.exception))
                self.assertEqual(len(fake.calls), 2)
                self.assertFalse(backend.jobs)

                # Older harnesses saved this report as collected. A rerun must resubmit.
                group, = cache.iterdir()
                (group / "report.json").write_text(refused("job-2").stdout)
                fake.mode = None
                probes = self._probe(backend, corners=corners)
                self.assertEqual([p.verdict.status for p in probes], [F.PASS, F.PASS])
                self.assertEqual((len(fake.calls), backend.jobs[-1]["collected_by"]), (3, "submit"))

    def test_repeated_refusals_on_one_corner_preserve_its_usable_peer(self):
        fake = FakeKlt()

        def mixed(cmd, **kw):
            proc = fake(cmd, **kw)
            report = json.loads(proc.stdout)
            corner = next(c for c in report["corners"] if c["process"] == "ss")
            corner.update(status="error", artifacts={}, diagnostics=[
                {"code": "lost_shard", "cause_code": "batch_no_capacity", "message": "shard lost"},
                {"code": "batch_no_capacity", "message": "first pool full"},
                {"code": "batch_no_capacity", "message": "second pool full"}])
            return SimpleNamespace(returncode=4, stdout=json.dumps(report), stderr=proc.stderr)

        with tempfile.TemporaryDirectory() as tmp:
            backend = self._backend(tmp, Path(tmp) / "cache", mixed, capacity_retries=1, sleep=lambda _: None)
            good, refused = self._probe(backend, corners=("tt", "ss"))
            self.assertEqual((good.verdict.status, refused.verdict.status), (F.PASS, F.INCONCLUSIVE))
            self.assertIn("second pool full", refused.verdict.reason)

    def test_a_nested_or_truncated_envelope_is_not_evidence_the_job_is_gone(self):
        text = '{"diagnostics":[\n  {"error":{"code":"batch_unknown_job"}}\n'
        self.assertIsNone(K.error_envelope(text))
        self.assertIsNone(K.error_envelope('{"error":{"code":"batch_unknown_job"}} trailing'))

    def test_a_nested_missing_job_error_does_not_submit_again(self):
        class ArrayError(FakeKlt):
            def _attach(self, cmd):
                proc = super()._attach(cmd)
                if self.attach_mode == "array":
                    proc.returncode, proc.stdout = 1, ""
                    proc.stderr = ('klt sim: collecting\n'
                                   '[\n{"error":{"code":"batch_unknown_job"}}\n]\n')
                return proc

        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp) / "cache"
            fake = ArrayError(mode="die_after_launch", attach_mode="array")
            backend = self._backend(tmp, cache, fake)
            with self.assertRaises(K.KltBatchError):
                self._probe(backend)
            fake.mode = None
            with self.assertRaisesRegex(K.KltBatchError, "batch_unknown_job"):
                self._probe(backend)
            self.assertFalse(list(cache.glob("*/report.json")))
            fake.attach_mode = None
            result, = self._probe(backend)
            self.assertEqual(result.verdict.status, F.PASS)
            self.assertEqual((len(fake.calls), len(fake.attaches)), (1, 2))

    def test_a_failing_version_probe_is_not_a_trusted_client(self):
        class Failing(FakeKlt):
            def __call__(self, cmd, **kw):
                if cmd[1:] == ["--version"]:
                    return SimpleNamespace(returncode=1, stdout="",
                                           stderr="RuntimeError: requires klt 0.10.0")
                return super().__call__(cmd, **kw)
        with tempfile.TemporaryDirectory() as tmp:
            self.assertFalse(self._backend(tmp, Path(tmp) / "c", Failing()).trusts_job_gone_code())

    def test_reuse_restores_the_saved_inputs_the_export_ships(self):
        fake = FakeKlt()
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp) / "cache"
            cells = make_cells(ns=(25,), corners=("tt",))
            b = self._campaign(cells, tmp, cache, fake)
            deck = sorted(cache.glob("*/" + K.NET_NAME))[0]
            good = deck.read_text()
            deck.write_text("* another group's deck\n")
            self._campaign(make_cells(ns=(25,), corners=("tt",)), tmp, cache, FakeKlt())
            self.assertEqual(deck.read_text(), good)

    def test_error_envelope_is_found_on_either_stream_after_progress_lines(self):
        err = K.error_envelope('klt sim: batch job klt-sim-1 launched\n'
                               '{"schema_version": 1,\n  "error": {\n    "command": "sim",\n'
                               '    "message": "no batch job",\n'
                               '    "code": "batch_unknown_job"\n  }\n}\n')
        self.assertEqual((err["code"], err["message"]), ("batch_unknown_job", "no batch job"))
        self.assertIsNone(K.error_envelope('{"status": "pass", "corners": []}'))
        self.assertIsNone(K.error_envelope(""))
        self.assertIsNone(K.error_envelope("klt sim: error: boom"))


class LogStaging(unittest.TestCase):
    """A packed group runs one ngspice log per (group, corner) and every probe
    of that corner cites it (issue #773): the reducer prepares that file once
    per pass and the record writer stages it once, while the probe rows, their
    verdicts and the staged evidence stay exactly what a per-probe copy gave."""

    CAP = {"tt": 1337e6, "ss": 1110e6}
    RID = "20260101-000000-abcdef0"

    @contextlib.contextmanager
    def _counted(self):
        """Count every `shutil.copy2` and `report.sha256_file` call made inside
        the block: `(copies, hashes)`, copies as `(src, dst)`."""
        copies, hashes = [], []
        copy2, sha256_file = K.shutil.copy2, K.report_mod.sha256_file

        def counted_copy2(src, dst, *a, **kw):
            copies.append((Path(src), Path(dst)))
            return copy2(src, dst, *a, **kw)

        def counted_sha256_file(path, *a, **kw):
            hashes.append(Path(path))
            return sha256_file(path, *a, **kw)

        with mock.patch.object(K.shutil, "copy2", counted_copy2), \
                mock.patch.object(K.report_mod, "sha256_file", counted_sha256_file):
            yield copies, hashes

    @staticmethod
    def _by_log(rows) -> dict:
        shared = {}
        for p in rows:
            shared.setdefault(p["log_file"], []).append(p)
        return shared

    @staticmethod
    def _source_log(tmp, p) -> Path:
        """The fake's own `ngspice.log` for a row's (group, corner)."""
        return (Path(tmp) / "klt" / p["batch_group"] / "out"
                / f"{p['corner']}_novdd_{p['temp_c']:g}C" / "ngspice.log")

    def test_reducer_prepares_each_group_corner_log_once(self):
        cells = make_cells(ns=(25,), corners=("tt", "ss"))
        with tempfile.TemporaryDirectory() as tmp:
            with self._counted() as (copies, hashes):
                run_campaign(cells, FakeKlt(lambda n, c: self.CAP[c]), tmp)
            shared = self._by_log([p for c in cells for p in c.probes])
            # the default four-DUT packing: several probes per (group, corner)
            self.assertGreater(max(len(ps) for ps in shared.values()), 1)
            self.assertLess(len(shared), sum(len(ps) for ps in shared.values()))
            # one copy into the work dir and one hash of the source per log
            self.assertEqual(Counter(d.name for _, d in copies), Counter({n: 1 for n in shared}))
            self.assertEqual(Counter(hashes),
                             Counter({self._source_log(tmp, ps[0]): 1 for ps in shared.values()}))
            # the rows share the file's name and digest, and both are the file's
            for name, ps in shared.items():
                self.assertEqual({p["log_sha256"] for p in ps},
                                 {R.sha256_file(Path(tmp) / name)})

    def test_probe_rows_match_a_per_probe_reference(self):
        """Order, verdicts, filenames, digests and provenance are what
        resolving, copying and hashing the log separately per probe gives."""
        cells = make_cells(ns=(25,), corners=("tt", "ss"))
        with tempfile.TemporaryDirectory() as tmp:
            run_campaign(cells, FakeKlt(lambda n, c: self.CAP[c]), tmp)
            rows = [p for c in cells for p in c.probes]
            members = {}
            for p in rows:
                members.setdefault(p["batch_group"], set()).add(p["freq_hz"])
            grid = F.grid(SPEC.search)
            stage1 = F.stage1_indices(grid, SPEC)
            for cell in cells:
                # stage 2 refines from the stage-1 observations alone
                stage2 = F.refine_indices({i: cell.observed[i] for i in stage1})
                expected = [(1, grid[i]) for i in stage1] + [(2, grid[i]) for i in stage2]
                self.assertEqual([(p["stage"], p["freq_hz"]) for p in cell.probes], expected)
                cap = self.CAP[cell.point.corner]
                for p in cell.probes:
                    gdir = Path(tmp) / "klt" / p["batch_group"]
                    self.assertEqual(p["probe_id"], C.probe_id(cell, p["freq_hz"]))
                    self.assertEqual(p["status"], F.PASS if p["freq_hz"] <= cap else F.FAIL)
                    self.assertEqual(p["log_file"],
                                     f"{p['batch_group']}_{p['corner']}_{p['temp_c']:g}C.log")
                    self.assertEqual(p["log_sha256"], R.sha256_file(self._source_log(tmp, p)))
                    self.assertEqual(R.sha256_file(Path(tmp) / p["log_file"]), p["log_sha256"])
                    self.assertEqual(p["netlist_sha256"], R.sha256_file(gdir / K.NET_NAME))
                    self.assertEqual(p["dut_index"],
                                     sorted(members[p["batch_group"]]).index(p["freq_hz"]))
            for g in members:
                self.assertEqual(len({p["batch_job_id"] for p in rows if p["batch_group"] == g}), 1)

    def _check_missing_log(self, mode, *, judged):
        """Run the campaign with every `ss` corner lacking its log: its rows
        keep `("", None)`, are never copied or hashed and stage nothing,
        while the collected `tt` logs are still prepared once."""
        with tempfile.TemporaryDirectory() as tmp:
            with self._counted() as (copies, hashes):
                cells = make_cells(ns=(25,), corners=("tt", "ss"))
                run_campaign(cells, FakeKlt(lambda n, c: self.CAP[c], mode=mode), tmp)
            rows = [p for c in cells for p in c.probes]
            gone = [p for p in rows if p["corner"] == "ss"]
            kept = self._by_log([p for p in rows if p["corner"] == "tt"])
            self.assertTrue(gone and kept)
            self.assertEqual({(p["log_file"], p["log_sha256"]) for p in gone}, {("", None)})
            if judged:
                self.assertNotIn(F.INCONCLUSIVE, {p["status"] for p in gone})
            else:
                self.assertEqual({p["status"] for p in gone}, {F.INCONCLUSIVE})
            self.assertEqual(Counter(d.name for _, d in copies), Counter({n: 1 for n in kept}))
            self.assertEqual(Counter(hashes),
                             Counter({self._source_log(tmp, ps[0]): 1 for ps in kept.values()}))
            corners_dir = Path(tmp) / "corners"
            corners_dir.mkdir()
            C.stage_probe_logs(rows, Path(tmp), corners_dir)
            self.assertEqual(sorted(p.name for p in corners_dir.iterdir()), sorted(kept))

    def test_a_corner_without_artifacts_keeps_an_empty_name_and_a_null_digest(self):
        """`corner_error`: the `ss` corners are simulator trouble and carry no
        artifacts."""
        self._check_missing_log("corner_error", judged=False)

    def test_a_named_log_that_is_absent_keeps_an_empty_name_and_a_null_digest(self):
        """`logless`: the `ss` corners completed and name a log the job never
        left behind. Since #765 the collection refuses such a report
        (`missing log for corner`), so the reducer's own guard is pinned by
        letting one through."""
        with mock.patch.object(K, "save_collected_report", return_value=None):
            self._check_missing_log("logless", judged=True)

    def _write_record(self, runner, tmp):
        """`run_fmax.py --executor batch` end to end (N=25 at tt/ss, 27 C,
        nominal supply, default packing) through the record writer. The PDK,
        netlister, store and record id are stubbed; the reducer and the
        staging are the real ones. Returns `(rc, probes.json rows, the files
        given to the store, the corners directory, the work directory)`."""

        class FakeBackend(K.KltBatchBackend):
            def __init__(self, **kw):
                super().__init__(runner=runner, **kw)
                self.preflight = lambda: None
                work_dirs.append(Path(kw["work_dir"]))

        root = Path(tmp)
        work_dirs = []
        manifest = root / "sim" / "divider-fmax" / "testbench" / "fmax.json"
        manifest.parent.mkdir(parents=True)
        manifest.write_bytes((SIM_DIR / "divider-fmax" / "testbench" / "fmax.json").read_bytes())
        stored = []
        with mock.patch.object(C, "REPO_ROOT", root), \
                mock.patch.object(C.pdk_mod, "resolve",
                                  return_value=make_resolved_pdk(process_corners=("tt", "ss"))), \
                mock.patch.object(C.pdk_mod, "tool_versions", return_value={}), \
                mock.patch.object(C.runner_mod, "netlist_schematic", return_value=NETLIST), \
                mock.patch.object(C.evidence_store_mod, "preflight", return_value=None), \
                mock.patch.object(C.evidence_store_mod, "store_files",
                                  side_effect=lambda files, **kw: stored.append((files, kw))), \
                mock.patch.object(C.records_guard, "check", return_value=None), \
                mock.patch.object(R, "make_record_id", return_value=self.RID), \
                mock.patch.object(C.fmax_report, "render", return_value="record"), \
                mock.patch.object(K, "KltBatchBackend", FakeBackend), \
                contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(io.StringIO()):
            rc = C.main(["divider-fmax", "--executor", "batch", "--moduli", "25",
                         "--corners", "tt,ss", "--temps", "27", "--supply-tol", "0",
                         "--subset-reason", "test"])
        files, kw = stored[0]
        corners_dir = root / "sim" / "build" / "divider-fmax" / self.RID
        self.assertEqual(kw["rid"], self.RID)
        self.assertEqual(len(work_dirs), 1)
        return (rc, json.loads((corners_dir / "probes.json").read_text()), files, corners_dir,
                work_dirs[0])

    def test_record_writer_stages_each_collected_log_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self._counted() as (copies, hashes):
                rc, rows, files, corners_dir, work_dir = self._write_record(
                    FakeKlt(lambda n, c: self.CAP[c]), tmp)
            self.assertEqual(rc, 0)
            shared = self._by_log(rows)
            self.assertGreater(max(len(ps) for ps in shared.values()), 1)
            sources = Counter({self._source_log(work_dir, ps[0]): 1 for ps in shared.values()})
            # the reducer: each (group, corner) log copied into the work dir
            # and hashed once (the per-job export under the corners dir is apart)
            reducer = [(s, d) for s, d in copies if d.parent == work_dir and d.suffix == ".log"]
            self.assertEqual(Counter(d.name for _, d in reducer), Counter({n: 1 for n in shared}))
            self.assertEqual(Counter(h for h in hashes if h.name == "ngspice.log"), sources)
            # the record writer: each distinct log copied into the corners dir once
            staged = [(s, d) for s, d in copies if d.parent == corners_dir]
            self.assertEqual(Counter(d.name for _, d in staged), Counter({n: 1 for n in shared}))
            # the store is given each log once, under the name the rows cite,
            # with the bytes the rows' digests were taken from; the rest of
            # the corners directory is the probe rows and the per-job export
            names = [name for _, name in files]
            prefix = f"sim/divider-fmax/corners/{self.RID}/"
            inside = [n[len(prefix):] for n in names if n.startswith(prefix)]
            self.assertEqual(sorted(n for n in inside if "/" not in n),
                             sorted({*shared, "probes.json"}))
            self.assertTrue(all(n.startswith("jobs/") for n in inside if "/" in n))
            self.assertEqual([n for n in names if not n.startswith(prefix)],
                             [f"sim/divider-fmax/netlist-snapshots/{self.RID}.spice"])
            for path, name in files:
                if name.startswith(prefix) and name[len(prefix):] in shared:
                    self.assertEqual(R.sha256_file(path), shared[name[len(prefix):]][0]["log_sha256"])


class CliBatchRoute(unittest.TestCase):
    """`run_fmax.py --executor batch` must get past executor resolution (#417)."""

    def _run(self, argv):
        import contextlib
        import io
        from unittest import mock

        reached = []

        class StubBackend:
            def __init__(self, **kw):
                reached.append(kw)

            def preflight(self):
                raise K.KltBatchError("stub: batch submit layer reached")

        pdk = make_resolved_pdk(process_corners=("tt",))
        err = io.StringIO()
        with mock.patch.object(C.pdk_mod, "resolve", return_value=pdk), \
                mock.patch.object(C.runner_mod, "netlist_schematic", return_value=NETLIST), \
                mock.patch.object(C.evidence_store_mod, "preflight", return_value=None), \
                mock.patch.object(K, "KltBatchBackend", StubBackend), \
                mock.patch.dict("os.environ", {}, clear=False), \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            rc = C.main(argv)
        return rc, err.getvalue(), reached

    def test_batch_reaches_the_submit_layer_without_executor_refusal(self):
        rc, err, reached = self._run(["divider-fmax", "--executor", "batch", "--moduli", "25",
                                      "--corners", "tt", "--temps", "27", "--supply-tol", "0",
                                      "--no-write"])
        self.assertEqual(len(reached), 1, err)
        self.assertIn("submit layer reached", err)
        self.assertNotIn("implemented for", err)
        self.assertEqual(rc, 1)
        self.assertEqual(reached[0]["chunk_size"], 4)

    def test_chunk_size_flag_reaches_the_batch_backend(self):
        _rc, err, reached = self._run(["divider-fmax", "--executor", "batch", "--moduli", "25",
                                       "--corners", "tt", "--temps", "27", "--supply-tol", "0",
                                       "--no-write", "--chunk-size", "2"])
        self.assertEqual(len(reached), 1, err)
        self.assertEqual(reached[0]["chunk_size"], 2)

    def test_non_positive_chunk_size_is_refused_before_any_submit(self):
        rc, err, reached = self._run(["divider-fmax", "--executor", "batch", "--moduli", "25",
                                      "--corners", "tt", "--temps", "27", "--supply-tol", "0",
                                      "--no-write", "--chunk-size", "0"])
        self.assertEqual(reached, [])
        self.assertEqual(rc, 1)
        self.assertIn("--chunk-size must be >= 1", err)

    def test_local_refusal_message_names_batch_as_the_spot_route(self):
        rc, err, _ = self._run(["divider-fmax", "--executor", "local", "--max-local-probes", "0",
                                "--moduli", "25", "--corners", "tt", "--temps", "27",
                                "--supply-tol", "0", "--no-write"])
        self.assertEqual(rc, 1)
        self.assertIn("use --executor batch", err)

    def test_the_fmax_batch_route_name_is_a_known_executor(self):
        self.assertIn(K.BATCH_EXECUTOR, executor_mod.EXECUTORS)


class HandoffCli(unittest.TestCase):
    """`run_fmax.py --klt-handoff` packs a cache for another host."""

    def test_klt_handoff_packs_the_cache_without_a_pdk_or_a_fleet(self):
        import contextlib
        import io
        from unittest import mock

        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp) / "cache"
            carried = "s1_n25_1.80v_c0_000000000001"
            for name, job in ((carried, "klt-sim-00000000c0de"),
                              ("s1_n25_1.80v_c0_000000000002", None)):
                d = cache / name
                (d / "out").mkdir(parents=True)
                (d / K.REQUEST_NAME).write_text("{}\n")
                (d / K.NET_NAME).write_text("* deck\n")
                if job:
                    (d / "out" / K.RECEIPT_NAME).write_text(json.dumps({"job_id": job}))
            archive = Path(tmp) / "handoff.tar.gz"
            out = io.StringIO()
            with mock.patch.object(C.pdk_mod, "resolve", side_effect=AssertionError("PDK resolved")), \
                    mock.patch.object(C.runner_mod, "netlist_schematic",
                                      side_effect=AssertionError("netlisted")), \
                    contextlib.redirect_stdout(out):
                rc = C.main(["divider-fmax", "--klt-cache", str(cache),
                             "--klt-handoff", str(archive)])
            self.assertEqual(rc, 0, out.getvalue())
            with tarfile.open(archive) as tar:
                self.assertEqual(sorted(tar.getnames()),
                                 sorted(f"{carried}/{m}" for m in K.HANDOFF_MEMBERS))
            # the listing a Builder can paste into an issue note
            self.assertIn("klt-sim-00000000c0de", out.getvalue())
            self.assertIn(carried, out.getvalue())
            self.assertNotIn("000000000002", out.getvalue())

    def test_klt_handoff_without_a_cache_is_refused(self):
        import contextlib
        import io

        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            rc = C.main(["divider-fmax", "--klt-handoff", "handoff.tar.gz"])
        self.assertEqual(rc, 1)
        self.assertIn("--klt-handoff needs --klt-cache", err.getvalue())


if __name__ == "__main__":
    unittest.main()
