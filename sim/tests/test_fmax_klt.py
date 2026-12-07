#!/usr/bin/env python3
"""PDK-free tests for the `klt sim --backend batch` route of the Fmax campaign.

A fake `klt` runner reads the generated request and body netlist, "simulates"
a model divider and writes the report and waveform artifacts `klt sim` would
return, so the grouping, stimulus coupling, window cut, failure policy and
campaign reducer are exercised without a PDK, ngspice, AWS or a fleet.

    python3 -m unittest discover -s sim/tests -p 'test_fmax_klt.py' -v
"""

from __future__ import annotations

import json
import re
import sys
import tempfile
import unittest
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


def _attempts_per_group(fake) -> dict:
    """`klt sim` submissions per group directory, from the fake's recorded
    argv. The campaign chunks one cell into several groups, so a per-group
    count is what a retry policy is actually asserting about."""
    counts: dict = {}
    for cmd in fake.calls:
        gdir = Path(cmd[2]).parent.name
        counts[gdir] = counts.get(gdir, 0) + 1
    return counts


class FakeKlt:
    """A `subprocess.run` stand-in modelling `klt sim --backend batch`."""

    def __init__(self, fmax_for=lambda n, corner: 1337e6, mode=None):
        self.fmax_for, self.mode, self.calls = fmax_for, mode, []

    def __call__(self, cmd, capture_output=True, text=True, timeout=None):
        self.calls.append(cmd)
        req_path = Path(cmd[2])
        outdir = Path(cmd[cmd.index("-o") + 1])
        req = json.loads(req_path.read_text())
        body = (req_path.parent / req["netlist"]).read_text()
        if self.mode == "version_refusal":
            msg = "the fleet runner runs klt 0.5.0 but the submitting client is 0.7.0"
            corners = [{"corner_id": "x", "process": p, "temperature_c": t, "status": "error",
                        "diagnostics": [{"code": "batch_job_failed", "message": msg}],
                        "artifacts": {}} for p in req["corners"]["process"]
                       for t in req["corners"]["temperature_c"]]
            return SimpleNamespace(returncode=4, stdout=json.dumps({"corners": corners}), stderr="")
        if self.mode == "capacity_then_ok" and len(self.calls) <= 2:
            return SimpleNamespace(returncode=1, stderr="", stdout=json.dumps({"error": {
                "message": "batch backend failed: error: 8 instance(s) already running + 1 "
                           "requested exceeds BATCH_MAX_CONCURRENT_INSTANCES=8"}}))
        if self.mode == "capacity_forever":
            return SimpleNamespace(returncode=1, stderr="", stdout=json.dumps({"error": {
                "message": "batch_no_capacity", "code": "batch_no_capacity"}}))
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
        if self.mode == "no_json":
            return SimpleNamespace(returncode=1, stdout="", stderr="boom: no credentials")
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
        report = {"status": "pass", "corners": corners, "environment": {
            "engine_version": "46", "remote": {
                "job_id": f"klt-sim-{len(self.calls):04d}", "instance_type": "m7i.4xlarge",
                "lifecycle": "spot", "runner_klt_version": "0.5.0",
                "client_klt_version": "0.7.0"}}}
        return SimpleNamespace(returncode=0, stdout=json.dumps(report), stderr="")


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
            backend = backend_for(tmp, FakeKlt(mode="short_row"))
            backend.preflight = lambda: None
            bad, good = backend.run(
                [(cell, 0, 1e9) for cell in cells],
                netlists={25: NETLIST},
                stage_no=1,
                probe_id=C.probe_id,
            )
        self.assertEqual(bad.verdict.status, F.INCONCLUSIVE)
        self.assertIn("row 2: expected 2 columns, got 1", bad.verdict.reason)
        self.assertEqual(good.verdict.status, F.PASS, good.verdict.reason)

    def test_each_corner_waveform_is_decoded_once_per_reduction_pass(self):
        cells = make_cells(corners=("ss", "tt"))
        freqs = (0.5e9, 1e9, 1.5e9, 2e9)  # one packed group: four DUTs per waveform
        requests = [(cell, k, f) for cell in cells for k, f in enumerate(freqs)]
        reads: list = []
        decode = K.read_klt_waveform

        def counting_decode(path):
            reads.append(Path(path))
            return decode(path)

        with tempfile.TemporaryDirectory() as tmp:
            backend = backend_for(tmp, FakeKlt(mode="short_row"))
            backend.preflight = lambda: None
            with mock.patch.object(K, "read_klt_waveform", counting_decode):
                results = backend.run(requests, netlists={25: NETLIST}, stage_no=1,
                                      probe_id=C.probe_id)
                gdir = Path(tmp) / "klt" / backend.jobs[0]["dir"]
                waves = sorted(gdir.glob("out/*/waveform.raw.json"))
                self.assertEqual(len(waves), 2)
                self.assertEqual(sorted(reads), waves)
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


if __name__ == "__main__":
    unittest.main()
