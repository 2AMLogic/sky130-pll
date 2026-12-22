#!/usr/bin/env python3
"""PDK-free tests for the LOCK timing batch runner (issue #274). A fake `klt`
writes the report and waveform artifacts `klt sim` returns, from the #273
fixture waveforms; no PDK, ngspice or fleet is touched.

    python3 -m unittest discover -s sim/tests -p 'test_locktiming_cli.py' -v
"""
import bisect
import contextlib
import io
import json
import os
import re
import shutil
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import mock

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
from harness import evidence_store as E  # noqa: E402
from harness import locktiming as L  # noqa: E402
from harness import locktiming_cli as C  # noqa: E402
from test_execution import fake_put  # noqa: E402
from test_locktiming import manifest, waves  # noqa: E402

NETLIST = "* f\nV1 VDD GND @VDD@\n.lib /x/sky130.lib.spice tt\n.end\n"


def wave_json(w, drop=(), nonuniform=False, truncate=False):
    """The #273 traces resampled onto one klt-style time column."""
    names = [n for n in w if n not in drop]
    grid = sorted({x for n in names for x in w[n]["t"] if not truncate or x < 1e-6})

    def at(n, x):
        t, v = w[n]["t"], w[n]["v"]
        i = min(max(bisect.bisect_right(t, x) - 1, 0), len(t) - 2)
        return v[i] + (v[i + 1] - v[i]) * (x - t[i]) / (t[i + 1] - t[i]) if x <= t[-1] else v[-1]
    pts = [[x] + [at(n, x) for n in names] for x in grid]
    if nonuniform:
        pts[2][0] = pts[1][0]
    return {"variables": [{"name": "time"}] + [{"name": f"v({n})"} for n in names], "points": pts}


class FakeKlt:
    def __init__(self, mode=None):
        self.mode, self.calls = mode, []

    def __call__(self, cmd, **_):
        self.calls.append(cmd)
        if self.mode == "boom":
            return NS(returncode=1, stdout="", stderr="no credentials")
        if self.mode == "capacity" or (self.mode == "capacity_once" and len(self.calls) == 1):
            return NS(returncode=1, stderr="", stdout='{"error": {"message": "batch_no_capacity"}}')
        req, out = json.loads(Path(cmd[2]).read_text()), Path(cmd[cmd.index("-o") + 1])
        kw = {"missing_trace": dict(drop=("tick",)), "nonuniform": dict(nonuniform=True),
              "truncated": dict(truncate=True)}.get(self.mode, {})
        corners = []
        for p in req["corners"]["process"]:
            for t in req["corners"]["temperature_c"]:
                d = out / f"{p}_{t:g}"
                d.mkdir(parents=True, exist_ok=True)
                c = {"process": p, "temperature_c": t, "status": "pass",
                     "artifacts": {"waveform": str(d / "w.json")}, "diagnostics": [
                         {"code": "batch_runner_version", "message": "skew"}] * (
                         self.mode == "refusal")}
                if self.mode == "corner_error" and p == "ss":
                    c.update(status="error", diagnostics=[{"code": "timeout", "message": "t/o"}])
                wave = wave_json(waves(), **kw)
                if self.mode == "short_row" and p == "ss":
                    wave = {
                        "variables": [{"name": "time"}, {"name": "v(tick)"}],
                        "points": [[0, 0], [1]],
                    }
                (d / "w.json").write_text(json.dumps(wave))
                corners.append(c)
        rep = {"corners": corners[:-3] if self.mode == "partial" else corners,
               "environment": {"engine_version": "46", "remote": {
                   "job_id": f"job-{len(self.calls)}", "runner_klt_version": "0.5.0",
                   "client_klt_version": "0.7.0"}}}
        if self.mode == "unmeasured":  # real klt: exit 4 when no measurement is requested
            rep["coverage"] = {"nothing_checked": True,
                               "nothing_checked_reasons": ["no_requested_measurements"]}
        return NS(returncode=4 if self.mode in ("refusal", "exit4", "unmeasured") else 0,
                  stdout=json.dumps(rep), stderr="")


class Base(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.tmp = Path(td.name)
        os.environ["KLT_BATCH_PROVISION_SCRIPT"] = str(self.tmp / "prov.sh")
        (self.tmp / "prov.sh").write_text("")
        self.cands = self.make(("p1", "c0"), ("p2", "c1"))
        self.clock = (datetime(2026, 1, 1) + timedelta(seconds=i) for i in range(100))
        self.root = self.tmp / "repo"  # stands in for the repo: manifests + sim/build
        self.puts = []
        self.store = C.GroupStore(self.root, put=self.put, preflight=lambda root: None)

    def put(self, files, repo_root):
        self.puts.append([n for _, n in files])
        return fake_put(files, repo_root)

    def make(self, *uids):
        out = []
        for i, (prod, cid) in enumerate(uids):
            m = dict(manifest(prod), candidate_id=cid)
            (self.tmp / f"m{i}.json").write_text(json.dumps(m))
            (self.tmp / f"n{i}.spice").write_text(NETLIST)
            out.append(f"{self.tmp}/m{i}.json={self.tmp}/n{i}.spice")
        return out

    def cli(self, *extra, runner=None, cands=None, now=None, store=None):
        args = [a for c in (cands or self.cands) for a in ("--candidate", c)] + list(extra)
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = C.main(args, runner=runner or FakeKlt(), sleep=lambda s: None,
                        now=now or (lambda: next(self.clock)), store=store or self.store)
        return rc, out.getvalue(), err.getvalue()

    def fix(self, *extra, **kw):
        shutil.rmtree(self.tmp / "rec", ignore_errors=True) if kw.pop("fresh", False) else None
        return self.cli("--fixture", "--records-dir", str(self.tmp / "rec"), "--klt", "klt",
                        *extra, **kw)

    def rec(self, i=-1):
        return json.loads(sorted((self.tmp / "rec").glob("*.json"))[i].read_text())


class DryRun(Base):
    def test_plans_without_jobs(self):
        k = FakeKlt()
        rc, out, _ = self.cli("--dry-run", runner=k)
        plan = json.loads(out)
        self.assertEqual((rc, k.calls, plan["points_label"]), (0, [], "SUBSET_POINTS:nominal"))
        g = plan["groups"][0]
        self.assertEqual((len(plan["groups"]), g["key"], g["corners"]),
                         (2, "p1.c0_1.80v", [["tt", 27.0]]))
        self.assertEqual(g["required_traces"], ["in", "raw", "tap", "tick"])
        self.assertEqual(g["request"]["corners"], {"process": ["tt"], "temperature_c": [27.0]})
        plan = json.loads(self.cli("--dry-run", "--points", "all")[1])
        self.assertEqual((plan["points_label"], len(plan["groups"])), ("all", 6))
        self.assertEqual(sum(len(g["corners"]) for g in plan["groups"]), 90)
        plan = json.loads(self.cli("--dry-run", "--points", "all", "--split-temps")[1])
        self.assertEqual((len(plan["groups"]), sum(len(g["corners"]) for g in plan["groups"])),
                         (18, 90))
        self.assertIn("p1.c0_1.62v_-40c", [g["key"] for g in plan["groups"]])

    def test_bad_inputs_refused_before_submit(self):
        k = FakeKlt()
        for extra, cands, msg in ((["--required-products", "p1,p2"], None, "3 distinct"),
                                  (["--dry-run"], [self.cands[1]] * 2, "duplicate"),
                                  (["--fixture", "--klt", "k"], None, "records-dir")):
            rc, _, err = self.cli(*extra, cands=cands, runner=k)
            self.assertEqual((rc, k.calls), (1, []))
            self.assertIn(msg, err)
        (self.tmp / "n0.spice").write_text("no placeholder\n")
        self.assertIn("@VDD@", self.cli("--dry-run")[2])


class Run(Base):
    def test_short_row_fails_only_the_affected_point(self):
        points = [("ss", 27.0, 1.8), ("tt", 27.0, 1.8)]
        run = C.execute(
            [C.load_candidate(self.cands[0])],
            points,
            work=self.tmp,
            klt="klt",
            runner=FakeKlt("short_row"),
        )
        bad, good = run["candidates"][0]["rows"]
        self.assertEqual(bad["status"], L.SIM_FAILED)
        self.assertIn("row 2: expected 2 columns, got 1", bad["reason"])
        self.assertEqual(good["status"], L.OK)

    def test_round_trip_and_provenance(self):
        k = FakeKlt()
        rc, _, err = self.fix("--points", "all", "--required-products", "p1,p2,p3", runner=k)
        self.assertEqual((rc, len(k.calls)), (0, 6), err)
        rec = self.rec()
        self.assertEqual((rec["evidence_class"], rec["points_scope"]), ("fixture", "all"))
        self.assertEqual((rec["handoff"]["products_absent"], rec["handoff"]["handoff_ready"]),
                         (["p3"], False))
        for c in rec["candidates"]:
            self.assertEqual(c["result"]["verdict"], L.PASS, c["result"]["failed"])
            self.assertEqual(len(c["manifest_sha256"]), 64)
        j = rec["jobs"][0]
        self.assertEqual((j["job_id"], j["exit_code"], j["version_skew"], j["pdk"]["pdk"]),
                         ("job-1", 0, True, "sky130A"))
        man = json.loads((self.root / j["evidence_manifest"]).read_text())
        self.assertEqual(sorted(e["name"].rsplit("/", 1)[1] for e in man["entries"]),
                         ["body.spice", "report.json", "request.json"])  # stderr.log is empty
        stage = self.root / "sim" / "build" / "lockdet-timing"
        body = next(stage.glob(f"*/{j['group']}.*/body.spice")).read_text()
        self.assertIn("V1 VDD GND 1.62", body)
        self.assertNotIn(".lib", body)
        self.assertIn(".save v(in)", body)

    def test_shared_candidate_id_across_products(self):
        self.cands = self.make(("p1", "c0"), ("p2", "c0"))
        self.assertEqual(self.fix()[0], 0)
        rec = self.rec()
        self.assertEqual([j["group"] for j in rec["jobs"]], ["p1.c0_1.80v", "p2.c0_1.80v"])
        self.assertEqual([len(c["rows"]) for c in rec["candidates"]], [1, 1])
        self.assertEqual(rec["points_scope"], "SUBSET_POINTS:nominal")
        self.assertEqual({c["result"]["verdict"] for c in rec["candidates"]}, {L.INCONCLUSIVE})
        stage = self.root / "sim" / "build" / "lockdet-timing"
        for j in rec["jobs"]:
            report = next(stage.glob(f"*/{j['group']}.*/report.json"))
            self.assertEqual(json.loads(report.read_text())["environment"]["remote"]["job_id"],
                             j["job_id"])

    def failing(self, mode, status):
        rc, _, err = self.fix("--points", "all", runner=FakeKlt(mode), fresh=True)
        self.assertEqual(rc, 0, err)
        rec = self.rec()
        for c in rec["candidates"]:
            self.assertEqual(c["result"]["verdict"], L.INCONCLUSIVE)
            self.assertIn(status, {r["status"] for r in c["rows"]})
        return rec

    def test_unmeasured_exit4_is_usable_only_with_the_exact_report(self):
        rc, _, err = self.fix("--points", "all", runner=FakeKlt("unmeasured"), fresh=True)
        self.assertEqual(rc, 0, err)
        rec = self.rec()
        self.assertTrue(all(j["failure"] is None and j["exit_code"] == 4 for j in rec["jobs"]))
        self.assertEqual(rec["evidence_class"], "fixture")
        self.assertIn(L.OK, {r["status"] for c in rec["candidates"] for r in c["rows"]})

    def test_failures_never_pass(self):
        self.assertIn("no JSON report", self.failing("boom", L.SIM_FAILED)["jobs"][0]["failure"])
        self.assertTrue(self.failing("refusal", L.SIM_FAILED)["jobs"][0]["failure"]
                        .startswith("batch_runner_version"))
        self.assertEqual(self.failing("exit4", L.SIM_FAILED)["jobs"][0]["failure"],
                         "klt sim exit 4")
        rows = self.failing("corner_error", L.SIM_FAILED)["candidates"][0]["rows"]
        self.assertTrue(all("timeout" in r["reason"] for r in rows if r["coord"]["process"] == "ss"))
        rows = [r for c in self.failing("partial", L.SIM_FAILED)["candidates"] for r in c["rows"]]
        self.assertIn("corner missing from the report", {r["reason"] for r in rows})
        self.failing("missing_trace", L.MALFORMED)
        self.failing("nonuniform", L.MALFORMED)
        self.failing("truncated", L.INSUFFICIENT_SETTLING)

    def test_capacity_retry_then_fail(self):
        k = FakeKlt("capacity_once")
        self.assertEqual((self.fix(runner=k)[0], len(k.calls)), (0, 3))
        k = FakeKlt("capacity")
        self.fix(runner=k, fresh=True)
        self.assertEqual(len(k.calls), 62)  # 31 attempts per group, then recorded failure
        self.assertIn("capacity", self.rec()["jobs"][0]["failure"])

    def test_physical_class_needs_real_jobs(self):
        ok = {"jobs": [{"job_id": "j", "failure": None}]}
        self.assertEqual(C.evidence_class(ok, False), "physical")
        self.assertEqual(C.evidence_class(ok, True), "fixture")
        self.assertEqual(C.evidence_class({"jobs": [{"job_id": None, "failure": "x"}]}, False),
                         "incomplete-not-physical")

    def test_grouping_describes_the_job_groups_the_record_carries(self):
        """A combined record's `grouping` is read off against its own
        `jobs[].group` keys in both modes (issue #843)."""
        key = re.compile(r"p1\.c0_(\d\.\d\d)v(?:_([+-]\d+)c)?")
        want = {False: "one klt request per (product, candidate) x supply; "
                       "process x temperature as klt corners",
                True: "one klt request per (product, candidate) x supply x temperature; "
                      "process as klt corners"}
        for extra in ((), ("--split-temps",)):
            rc, _, err = self.fix("--points", "all", *extra, cands=self.cands[:1], fresh=True)
            self.assertEqual(rc, 0, err)
            rec = self.rec()
            axes = [key.fullmatch(j["group"]).groups() for j in rec["jobs"]]
            supplies, temps = {a[0] for a in axes}, {a[1] for a in axes}
            # the job groups, not the flag, say whether a request is one temperature
            per_temp = temps != {None}
            self.assertEqual((len(supplies), temps, len(axes)),
                             (3, {"-40", "+27", "+125"}, 9) if per_temp else (3, {None}, 3))
            self.assertEqual(per_temp, bool(extra))
            self.assertEqual(rec["grouping"], want[per_temp])



class Evidence(Base):
    def tracked_bytes(self):
        """Every file the run left under records/ other than JSON records."""
        return [p for p in (self.tmp / "rec").rglob("*") if p.is_file() and p.suffix != ".json"]

    def test_no_bytes_in_records_and_manifest_cited(self):
        self.assertEqual(self.fix()[0], 0)
        self.assertEqual(self.tracked_bytes(), [])
        rec = self.rec()
        for j in rec["jobs"]:
            self.assertRegex(j["evidence_manifest"], r"^manifests/artifacts/lockdet-timing-.*\.manifest\.json$")
            self.assertTrue((self.root / j["evidence_manifest"]).is_file())
        (g,) = [p for p in (self.tmp / "rec" / "groups").glob("*/p1*.json")]
        self.assertEqual(json.loads(g.read_text())["job"]["evidence_manifest"],
                         rec["jobs"][0]["evidence_manifest"])
        self.assertEqual(len(self.puts), 2)

    def test_failed_group_still_stores_stderr(self):
        self.assertEqual(self.fix(runner=FakeKlt("boom"))[0], 0)
        names = [n for put in self.puts for n in put]
        self.assertTrue(any(n.endswith("/stderr.log") for n in names))
        self.assertFalse(any(n.endswith("/report.json") for n in names))

    def test_put_failure_fails_closed(self):
        def boom(files, repo_root):
            raise E.StoreError("klt artifact put x failed (exit 1): nope")
        rc, _, err = self.fix(store=C.GroupStore(self.root, put=boom, preflight=lambda r: None))
        self.assertEqual(rc, 1)
        self.assertIn("evidence NOT stored", err)
        self.assertEqual(list((self.tmp / "rec").rglob("*.json")), [])  # no record at all
        self.assertFalse((self.root / "manifests").exists())
        self.assertTrue(list((self.root / "sim" / "build").rglob("request.json")))  # kept

    def test_preflight_refuses_before_any_job(self):
        def no_broker(root):
            raise E.StoreError("no artifact broker configured ($KLT_ARTIFACT_BROKER is unset)")
        k = FakeKlt()
        rc, _, err = self.fix(runner=k, store=C.GroupStore(self.root, preflight=no_broker))
        self.assertEqual((rc, k.calls), (1, []))
        self.assertIn("no fallback to committing the bytes", err)
        self.assertFalse((self.tmp / "rec").exists())

    def test_dry_run_needs_no_broker(self):
        def no_broker(root):
            raise E.StoreError("unset")
        self.assertEqual(self.cli("--dry-run", store=C.GroupStore(self.root, preflight=no_broker))[0], 0)

    def test_hash_mismatch_from_put_files_is_a_store_error(self):
        def lying(files, repo_root):
            raise E.StoreError("klt manifest entry for x does not match the file's local sha256/size")
        rc, _, err = self.fix(store=C.GroupStore(self.root, put=lying, preflight=lambda r: None))
        self.assertEqual(rc, 1)
        self.assertIn("does not match", err)

    def test_resume_cites_stored_bytes_and_stores_each_group_once(self):
        args = ("--points", "all", "--split-temps")
        self.assertEqual(self.fix(*args, "--max-groups", "3")[0], 0)
        self.assertEqual(len(self.puts), 3)
        self.assertEqual(self.fix(*args, "--resume")[0], 0)
        self.assertEqual(len(self.puts), 18)  # 3 + 15, none re-stored
        rec = self.rec()
        self.assertEqual(len({j["evidence_manifest"] for j in rec["jobs"]}), 18)

    def test_existing_manifest_is_never_overwritten(self):
        self.assertEqual(self.fix()[0], 0)
        m = next((self.root / "manifests" / "artifacts").iterdir())
        stem = m.name[len("lockdet-timing-"):-len(".manifest.json")]
        with self.assertRaises(E.StoreError):
            self.store.store_group("mid", stem, self.tmp)


    def test_lineage_bytes_are_pointed_to_not_restored_and_only_for_resume(self):
        src = self.tmp / "src"
        src.mkdir()
        (src / "request.json").write_text('{"same": 1}\n')
        (src / "report.json").write_text('{"new": 2}\n')
        old = self.root / "sim" / "lockdet-timing" / "records" / "old"
        old.mkdir(parents=True)
        (old / "request.json").write_text('{"same": 1}\n')
        m = self.store.store_group("mid", "a.1", src, lineage=[old])
        entries = {e["name"].rsplit("/", 1)[-1]: e
                   for e in json.loads((self.root / m).read_text())["entries"]}
        self.assertEqual(entries["request.json"]["supplied_by"],
                         "sim/lockdet-timing/records/old/request.json")
        self.assertNotIn("uri", entries["request.json"])
        self.assertIn("uri", entries["report.json"])
        self.assertEqual([n.rsplit("/", 1)[-1] for n in self.puts[-1]], ["report.json"])
        m2 = self.store.store_group("mid", "a.2", src)  # no lineage: nothing omitted
        self.assertTrue(all("uri" in e for e in
                            json.loads((self.root / m2).read_text())["entries"]))


class KltSelection(Base):
    """`--klt` names the binary for `klt artifact put` as well as `klt sim`
    (issue #617): the store's real preflight and put receive it. With no
    `--klt` the store gets None and `SKY130_PLL_KLT` / PATH decide."""

    def own_store(self, *extra):
        """`main` building its own `GroupStore` (none injected), with PATH
        holding no `klt`; `E.preflight` records the call and refuses."""
        k = FakeKlt()
        args = [a for c in self.cands for a in ("--candidate", c)] + [
            "--fixture", "--records-dir", str(self.tmp / "rec"), *extra]
        err = io.StringIO()
        with mock.patch.dict(os.environ, {"PATH": "/nonexistent"}, clear=True), \
                mock.patch.object(E, "preflight", side_effect=E.StoreError("stop")) as pre, \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            rc = C.main(args, runner=k, sleep=lambda s: None, now=lambda: next(self.clock))
        self.assertEqual((rc, k.calls), (1, []))  # refused before any fleet job
        self.assertIn("cannot store evidence", err.getvalue())
        return pre

    def test_cli_klt_reaches_the_store_preflight_before_any_job(self):
        self.own_store("--klt", "bin/klt").assert_called_once_with(C.REPO_ROOT, klt="bin/klt")

    def test_cli_without_klt_leaves_the_selection_to_the_environment(self):
        self.own_store().assert_called_once_with(C.REPO_ROOT, klt=None)

    def test_group_store_passes_klt_to_the_real_put_files(self):
        src = self.tmp / "src"
        src.mkdir()
        (src / "report.json").write_text("{}\n")
        store = C.GroupStore(self.root, klt="bin/klt")
        with mock.patch.object(E, "put_files",
                               side_effect=lambda files, root, **kw: fake_put(files, root)) as put:
            mpath = store.store_group("mid", "a.1", src)
        args, kw = put.call_args.args, put.call_args.kwargs
        self.assertEqual(([n for _, n in args[0]], args[1], kw),
                         (["sim/lockdet-timing/groups/mid/a.1/report.json"], self.root, {"klt": "bin/klt"}))
        self.assertTrue((self.root / mpath).is_file())


class Resume(Base):
    def groups(self):
        return sorted((self.tmp / "rec" / "groups").glob("*/*.json"))

    def test_bounded_runs_resume_and_finalize(self):
        k1 = FakeKlt()
        rc, out, err = self.fix("--points", "all", "--split-temps", "--max-groups", "4",
                                runner=k1)
        self.assertEqual((rc, len(k1.calls), len(self.groups())), (0, 4, 4), err)
        self.assertIn("no combined record written", out)
        self.assertEqual(list((self.tmp / "rec").glob("*.json")), [])
        before = {g: g.read_bytes() for g in self.groups()}
        k2 = FakeKlt()
        rc, _, err = self.fix("--points", "all", "--split-temps", "--resume", runner=k2)
        self.assertEqual((rc, len(k2.calls)), (0, 14), err)  # 18 groups - 4 done
        self.assertEqual(len(self.groups()), 18)
        for g, b in before.items():
            self.assertEqual(g.read_bytes(), b)  # prior records untouched
        rec = self.rec()
        self.assertEqual(len(rec["jobs"]), 18)
        for c in rec["candidates"]:
            self.assertEqual((c["result"]["verdict"], c["result"]["complete"]), (L.PASS, True))

    def test_only_selects_groups(self):
        k = FakeKlt()
        rc, out, err = self.fix("--points", "all", "--split-temps", "--only", r"1\.80v_\+27c",
                                runner=k)
        self.assertEqual((rc, len(k.calls)), (0, 2), err)  # two candidates
        self.assertIn("no combined record written", out)

    def test_failed_group_is_rerun_and_names_what_it_supersedes(self):
        self.assertEqual(self.fix("--points", "all", "--split-temps", "--max-groups", "1",
                                  runner=FakeKlt("boom"))[0], 0)
        (first,) = self.groups()
        k = FakeKlt()
        rc, _, err = self.fix("--points", "all", "--split-temps", "--resume",
                              "--max-groups", "1", runner=k)
        self.assertEqual((rc, len(k.calls), len(self.groups())), (0, 1, 2), err)
        new = [g for g in self.groups() if g != first][0]
        self.assertEqual(json.loads(new.read_text())["supersedes"], first.stem)
        self.assertTrue(first.is_file())

    def test_finalize_incomplete_grades_missing_as_not_pass(self):
        rc, out, err = self.fix("--points", "all", "--split-temps", "--max-groups", "2",
                                "--finalize-incomplete")
        self.assertEqual(rc, 0, err)
        for c in self.rec()["candidates"]:
            self.assertFalse(c["result"]["complete"])
            self.assertNotEqual(c["result"]["verdict"], L.PASS)


class Retention(Base):
    def test_append_only_and_supersession(self):
        t0 = datetime(2026, 1, 1)
        self.assertEqual(self.fix(now=lambda: t0)[0], 0)
        first = sorted((self.tmp / "rec").glob("*.json"))[0]
        before = first.read_bytes()
        for extra, msg in (((), "--supersedes"), (("--supersedes", "nope"), "names no record"),
                           (("--supersedes", first.stem), "append-only")):
            rc, _, err = self.fix(*extra, now=lambda: t0)  # same id: collision is refused
            self.assertEqual(rc, 1)
            self.assertIn(msg, err)
        rc, _, err = self.fix("--supersedes", first.stem, now=lambda: t0 + timedelta(seconds=1))
        self.assertEqual(rc, 0, err)
        self.assertEqual((self.rec(0)["supersedes"], self.rec(1)["supersedes"]), (None, first.stem))
        self.assertEqual(first.read_bytes(), before)

    def test_missing_provisioning_is_refused(self):
        os.environ["KLT_BATCH_PROVISION_SCRIPT"] = str(self.tmp / "absent.sh")
        k = FakeKlt()
        rc, _, err = self.fix(runner=k)
        self.assertEqual((rc, k.calls), (1, []))
        self.assertIn("no local fallback", err)


if __name__ == "__main__":
    unittest.main()
