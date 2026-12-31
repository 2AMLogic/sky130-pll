#!/usr/bin/env python3
"""Unit tests for sim/power/reduce.py (issue #233).

No PDK, ngspice or xschem required: every trace below is synthetic, built so
that the true mean supply current over a whole number of clock cycles is known
by construction.

    python3 -m unittest discover -s sim/tests -v
"""

from __future__ import annotations

import contextlib
import json
import re
import shutil
import sys
import tempfile
import unittest
from io import StringIO
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.test_support import load_module  # noqa: E402

POWER_DIR = REPO_ROOT / "sim" / "power"

reduce_mod = load_module("power_reduce", POWER_DIR / "reduce.py")
sys.path.insert(0, str(POWER_DIR))
mint_mod = load_module("power_mint", POWER_DIR / "mint.py")
shard_mod = load_module("power_shard", POWER_DIR / "shard.py")
build_mod = load_module("power_build", POWER_DIR / "build.py")
# `sim/` is on sys.path once mint.py has loaded; the shared **Supersedes**
# readers the minted record is read back with (issue #696).
import analysis_common  # noqa: E402
from harness import records_guard  # noqa: E402
from harness.records_guard import supersedes_ids  # noqa: E402

VDD = 1.8
DT = 0.05e-9


def square_clock(period: float, t_end: float, *, dt: float = DT, vdd: float = VDD):
    """Rail-to-rail clock with finite (2 samples) edges; rises at k*period."""
    n = int(round(t_end / dt)) + 1
    times = [i * dt for i in range(n)]
    vals = []
    for t in times:
        ph = (t % period) / period
        vals.append(vdd if ph < 0.5 else 0.0)
    return times, vals


def wave_with_current(period: float, t_end: float, i_fn):
    """Waveform dict with clk + a current trace (negative = sourcing, like i(v1))."""
    times, clk = square_clock(period, t_end)
    return {
        "time": times,
        "v(clk)": clk,
        "i(v1)": [-i_fn(t) for t in times],
    }


class WindowMeanTests(unittest.TestCase):
    def test_constant(self):
        t = [0.0, 1.0, 2.0, 3.0]
        self.assertAlmostEqual(reduce_mod.window_mean(t, [5.0] * 4, 0.5, 2.5), 5.0)

    def test_ramp_exact_and_end_interpolation(self):
        t = [0.0, 1.0, 2.0]
        v = [0.0, 10.0, 20.0]
        # mean of 10*x over [0.25, 1.75] is 10
        self.assertAlmostEqual(reduce_mod.window_mean(t, v, 0.25, 1.75), 10.0)

    def test_nonuniform_grid_is_time_weighted(self):
        # value 0 for 1 s then 10 for 3 s -> mean 7.5, regardless of sample count
        t = [0.0, 1.0, 1.0000001, 2.0, 3.0, 4.0]
        v = [0.0, 0.0, 10.0, 10.0, 10.0, 10.0]
        self.assertAlmostEqual(reduce_mod.window_mean(t, v, 0.0, 4.0), 7.5, places=5)

    def test_rejects_empty_and_out_of_range(self):
        t = [0.0, 1.0]
        with self.assertRaises(reduce_mod.PowerError):
            reduce_mod.window_mean(t, [0.0, 0.0], 0.5, 0.5)
        with self.assertRaises(reduce_mod.PowerError):
            reduce_mod.window_mean(t, [0.0, 0.0], 0.5, 2.0)


class ReduceStageTests(unittest.TestCase):
    PERIOD = 10e-9

    def stage(self, **kw):
        base = {
            "id": "s", "kind": "active", "label": "s",
            "t0": 20e-9, "t1": 120e-9, "settle": 20e-9, "cycles": 4,
        }
        base.update(kw)
        return base

    def test_whole_cycle_mean_is_exact_where_fixed_window_is_not(self):
        # Current = I0 while the clock is high, 3*I0 while low: cycle mean 2*I0.
        i0 = 100e-6

        def i_fn(t):
            return i0 if (t % self.PERIOD) < self.PERIOD / 2 else 3 * i0

        wave = wave_with_current(self.PERIOD, 150e-9, i_fn)
        res = reduce_mod.reduce_stage(
            wave, self.stage(), align_node="v(clk)", supply_v=VDD
        )
        self.assertTrue(res.ok, res.reason)
        self.assertAlmostEqual(res.i_a, 2 * i0, delta=0.01 * i0)
        self.assertAlmostEqual(res.f_hz, 1 / self.PERIOD, delta=1e6)
        self.assertAlmostEqual(res.p_w, res.i_a * VDD)
        self.assertEqual(res.cycles, 4)
        # a deliberately misaligned half-cycle window is biased by ~I0/9: the
        # error the whole-cycle alignment exists to remove.
        times, i_vec = wave["time"], wave["i(v1)"]
        t_a = 40e-9
        misaligned = -reduce_mod.window_mean(times, i_vec, t_a, t_a + 4.5 * self.PERIOD)
        self.assertGreater(abs(misaligned - 2 * i0), 0.02 * i0)

    def test_window_starts_at_first_edge_after_settle(self):
        wave = wave_with_current(self.PERIOD, 150e-9, lambda t: 50e-6)
        res = reduce_mod.reduce_stage(
            wave, self.stage(settle=23e-9), align_node="v(clk)", supply_v=VDD
        )
        self.assertTrue(res.ok, res.reason)
        # edges rise at multiples of 10 ns (interpolated through the half-swing)
        self.assertAlmostEqual(res.window[0], 50e-9, delta=0.2e-9)  # t0 20 ns + settle 23 ns = 43 ns
        self.assertAlmostEqual(res.window[1] - res.window[0], 40e-9, delta=0.2e-9)

    def test_too_few_edges_is_a_failure_not_a_number(self):
        wave = wave_with_current(self.PERIOD, 150e-9, lambda t: 50e-6)
        res = reduce_mod.reduce_stage(
            wave, self.stage(cycles=40), align_node="v(clk)", supply_v=VDD
        )
        self.assertFalse(res.ok)
        self.assertIsNone(res.i_a)
        self.assertIn("rising edges", res.reason)

    def test_missing_vector_reported(self):
        wave = wave_with_current(self.PERIOD, 150e-9, lambda t: 50e-6)
        res = reduce_mod.reduce_stage(
            wave, self.stage(), align_node="v(nope)", supply_v=VDD
        )
        self.assertFalse(res.ok)
        self.assertIn("no vector", res.reason)

    def test_idle_stage_plain_mean_and_edge_count(self):
        times = [i * DT for i in range(int(150e-9 / DT) + 1)]
        wave = {
            "time": times,
            "v(clk)": [0.0] * len(times),
            "i(v1)": [-2e-6] * len(times),
        }
        stage = {"id": "idle", "kind": "idle", "t0": 0.0, "t1": 100e-9, "settle": 60e-9}
        res = reduce_mod.reduce_stage(wave, stage, align_node="v(clk)", supply_v=VDD)
        self.assertTrue(res.ok)
        self.assertAlmostEqual(res.i_a, 2e-6)
        self.assertEqual(res.edges_in_window, 0)
        self.assertAlmostEqual(res.p_w, 2e-6 * VDD)

    def test_idle_stage_flags_unexpected_activity(self):
        wave = wave_with_current(self.PERIOD, 150e-9, lambda t: 1e-6)
        stage = {"id": "idle", "kind": "idle", "t0": 0.0, "t1": 100e-9, "settle": 20e-9}
        res = reduce_mod.reduce_stage(wave, stage, align_node="v(clk)", supply_v=VDD)
        self.assertTrue(res.ok)
        self.assertGreater(res.edges_in_window, 0)

    def test_threshold_tracks_the_points_own_supply(self):
        # A 1.62 V rail: half-swing 0.81 V. A clock that only reaches 1.62 V must
        # still count; a threshold pinned at 0.9 V would also, but one pinned
        # at the 1.98 V corner's 0.99 V would not.
        times, clk = square_clock(self.PERIOD, 150e-9, vdd=1.62)
        wave = {"time": times, "v(clk)": clk, "i(v1)": [-1e-6] * len(times)}
        res = reduce_mod.reduce_stage(
            wave, self.stage(), align_node="v(clk)", supply_v=1.62
        )
        self.assertTrue(res.ok, res.reason)

    def test_reduce_point_covers_every_stage(self):
        wave = wave_with_current(self.PERIOD, 150e-9, lambda t: 50e-6)
        doc = {
            "align_node": "v(clk)",
            "stages": [
                {"id": "idle", "kind": "idle", "t0": 0.0, "t1": 15e-9, "settle": 5e-9},
                self.stage(),
            ],
        }
        out = reduce_mod.reduce_point(wave, doc, supply_v=VDD)
        self.assertEqual([r.stage_id for r in out], ["idle", "s"])


class VariableWindowTests(unittest.TestCase):
    """A slow VCO stage and the not-oscillating class (issue #855)."""

    PERIOD = 100e-9  # 10 MHz

    def stage(self, length, settle, **kw):
        return {"id": "v0700", "kind": "active", "label": "slow", "t0": 0.0,
                "t1": length, "settle": settle, "cycles": 3,
                "may_not_oscillate": True, **kw}

    def reduce(self, wave, stage):
        return reduce_mod.reduce_stage(wave, stage, align_node="v(clk)", supply_v=VDD)

    def flat(self, level, t_end=6.5e-6):
        times = [i * 1e-9 for i in range(int(round(t_end / 1e-9)) + 1)]
        return {"time": times, "v(clk)": [level] * len(times),
                "i(v1)": [-7e-6] * len(times)}

    def test_slow_trace_rejected_by_the_old_window_is_measured_in_a_sized_one(self):
        wave = wave_with_current(self.PERIOD, 1e-6, lambda t: 30e-6)
        old = self.reduce(wave, self.stage(250e-9, 100e-9))
        self.assertFalse(old.ok)
        self.assertFalse(old.not_oscillating)
        self.assertIn("rising edges", old.reason)
        length_ns, settle_ns = build_mod.stage_window_ns(1 / self.PERIOD, True)
        new = self.reduce(wave, self.stage(length_ns * 1e-9, settle_ns * 1e-9))
        self.assertTrue(new.ok, new.reason)
        self.assertAlmostEqual(new.f_hz, 10e6, delta=0.05e6)
        self.assertAlmostEqual(new.i_a, 30e-6)

    def test_fast_stage_keeps_the_original_window(self):
        self.assertEqual(build_mod.stage_window_ns(100e6, True), (250.0, 100.0))

    def test_flat_node_over_a_long_window_is_not_oscillating(self):
        res = self.reduce(self.flat(VDD), self.stage(6.5e-6, 1e-6))
        self.assertTrue(res.ok, res.reason)
        self.assertTrue(res.not_oscillating)
        self.assertIsNone(res.f_hz)
        self.assertEqual(res.edges_in_window, 0)
        self.assertAlmostEqual(res.swing_v, 0.0)
        self.assertAlmostEqual(res.i_a, 7e-6)
        self.assertAlmostEqual(res.window[1] - res.window[0], 5.5e-6)

    def test_short_window_or_swinging_node_stays_unresolved(self):
        short = self.reduce(self.flat(0.0), self.stage(1e-6, 100e-9))
        # edgeless, but the node creeps by 0.4 V: not flat
        wave = self.flat(0.0)
        wave["v(clk)"] = [0.4 * t / 6.5e-6 for t in wave["time"]]
        creeping = self.reduce(wave, self.stage(6.5e-6, 0.0))
        not_vco = self.reduce(self.flat(0.0), self.stage(6.5e-6, 1e-6, may_not_oscillate=False))
        for res in (short, creeping, not_vco):
            self.assertFalse(res.ok)
            self.assertFalse(res.not_oscillating)

    def test_too_few_edges_is_not_classed_as_not_oscillating(self):
        wave = wave_with_current(2e-6, 7e-6, lambda t: 1e-6)
        res = self.reduce(wave, self.stage(7e-6, 1e-6))
        self.assertFalse(res.ok)
        self.assertFalse(res.not_oscillating)

    def test_group_netlists_differ_only_in_the_stimulus_card(self):
        tb = POWER_DIR / "testbench"
        doc = json.loads((tb / "vco.stages.json").read_text())
        self.assertEqual(len(doc["groups"]), 15)

        def strip(name):
            lines = (tb / name).read_text().splitlines()
            start = next(i for i, ln in enumerate(lines) if ln.startswith("V2 "))
            end = start + 1
            while lines[end].startswith("+"):
                end += 1
            return lines[:start] + lines[end:]

        for group in doc["groups"]:
            self.assertEqual(strip(f"vco.{group}.body.spice"), strip("vco.body.spice"), group)


class GeneratedWindowTests(unittest.TestCase):
    """The committed tables must be able to satisfy the reducer (issue #855)."""

    TABLE = POWER_DIR / "testbench" / "vco.stages.json"

    def tables(self):
        doc = json.loads(self.TABLE.read_text())
        yield "envelope", doc["stages"]
        for name, group in doc["groups"].items():
            yield name, group

    def test_every_may_not_oscillate_stage_can_reach_the_floor(self):
        for name, stages in self.tables():
            marked = [s for s in stages if s.get("may_not_oscillate")]
            self.assertTrue(marked, name)
            for s in marked:
                window = s["t1"] - (s["t0"] + s["settle"])
                self.assertGreaterEqual(window, reduce_mod.DEAD_MIN_WINDOW_S,
                                        f"{name} {s['id']}")

    def test_a_dead_ring_is_classed_in_every_generated_marked_stage(self):
        for name, stages in self.tables():
            for s in (s for s in stages if s.get("may_not_oscillate")):
                mid = (s["t0"] + s["settle"] + s["t1"]) / 2  # a sample in the window
                wave = {"time": [s["t0"], mid, s["t1"]], "v(clk)": [VDD] * 3,
                        "i(v1)": [-1e-6] * 3}
                res = reduce_mod.reduce_stage(wave, s, align_node="v(clk)", supply_v=VDD)
                self.assertTrue(res.not_oscillating, f"{name} {s['id']}: {res.reason}")

    def test_only_stages_the_sizing_record_never_measured_are_marked(self):
        points = json.loads(build_mod.SIZING_REDUCED.read_text())["vco"].values()
        for name, steps in build_mod.vco_windows().items():
            mine = [p["stages"] for p in points
                    if build_mod.group_name(p["process"], p["temp_c"]) == name]
            for v, (_length, _settle, dead) in zip(build_mod.VCO_LADDER, steps):
                self.assertEqual(
                    dead,
                    any(v not in build_mod.measured_frequencies(st) for st in mine),
                    f"{name} {v}")

    def test_sizing_a_point_with_one_measured_stage_names_the_problem(self):
        stages = {"v1000": {"ok": True, "f_hz": 1e8, "edges": 4}}
        with self.assertRaisesRegex(ValueError, "0.650 V: 1 measured"):
            build_mod.estimate_frequency(stages, 0.65)


class InterpolationTests(unittest.TestCase):
    def test_interpolates_between_bracketing_stages(self):
        pts = [(50e6, 10e-6), (150e6, 30e-6), (300e6, 60e-6)]
        i, note = reduce_mod.interpolate_at_frequency(pts, 100e6)
        self.assertAlmostEqual(i, 20e-6)
        self.assertIn("interpolated", note)

    def test_exact_hit_returns_measured_value(self):
        pts = [(100e6, 20e-6), (200e6, 40e-6)]
        i, _ = reduce_mod.interpolate_at_frequency(pts, 200e6)
        self.assertAlmostEqual(i, 40e-6)

    def test_never_extrapolates(self):
        pts = [(150e6, 30e-6), (300e6, 60e-6)]
        i, note = reduce_mod.interpolate_at_frequency(pts, 100e6)
        self.assertIsNone(i)
        self.assertIn("outside", note)

    def test_needs_two_points_and_ignores_unmeasured(self):
        i, note = reduce_mod.interpolate_at_frequency([(100e6, 1e-6), (None, None)], 100e6)
        self.assertIsNone(i)
        self.assertIn("fewer than two", note)


class LoadWaveformTests(unittest.TestCase):
    def test_declared_vectors_without_samples_raise_a_power_error(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "empty.json"
            path.write_text(json.dumps({"variables": [{"name": "time"}], "points": []}))
            with self.assertRaises(reduce_mod.PowerError):
                reduce_mod.load_waveform(path)

    def test_wrong_row_width_records_an_error_only_on_its_corner(self):
        variables = [{"name": name} for name in ("time", "I(v1)", "v(clk)")]
        stages = {
            "align_node": "v(clk)",
            "stages": [{"id": "idle", "kind": "idle", "t0": 0, "t1": 1, "settle": 0}],
        }
        with tempfile.TemporaryDirectory() as td:
            corners = [
                {
                    "process": p,
                    "temperature_c": 27,
                    "supply_v": {"v1": VDD},
                    "status": "pass",
                    "artifacts": {"waveform": str(Path(td) / p)},
                }
                for p in ("ss", "tt")
            ]
            good_row = [1, -2e-6, 0]
            first_row = [0, -2e-6, 0]
            (Path(td) / "tt").write_text(
                json.dumps({"variables": variables, "points": [first_row, good_row]})
            )
            for bad_row in ([1], [*good_row, 99]):
                with self.subTest(width=len(bad_row)):
                    (Path(td) / "ss").write_text(
                        json.dumps(
                            {"variables": variables, "points": [first_row, bad_row]}
                        )
                    )
                    result = mint_mod.reduce_block(
                        "divider-n4", {"corners": corners}, stages
                    )
                    bad, good = (result[(p, VDD, 27)] for p in ("ss", "tt"))
                    self.assertEqual(bad["stages"], {})
                    self.assertIn(
                        f"row 2: expected 3 columns, got {len(bad_row)}",
                        bad["errors"][0],
                    )
                    self.assertEqual(good["errors"], [])
                    self.assertAlmostEqual(good["stages"]["idle"].i_a, 2e-6)

    def test_round_trip_lowercases_names(self):
        doc = {
            "plotname": "Transient Analysis",
            "variables": [
                {"index": 0, "name": "time", "type": "time"},
                {"index": 1, "name": "I(v1)", "type": "current"},
            ],
            "points": [[0.0, -1e-6], [1e-9, -2e-6]],
        }
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "w.json"
            p.write_text(json.dumps(doc))
            w = reduce_mod.load_waveform(p)
        self.assertEqual(w["i(v1)"], [-1e-6, -2e-6])
        self.assertEqual(w["time"], [0.0, 1e-9])


def _stage(sid, i_a, kind="active", f_hz=None, ok=True):
    return reduce_mod.StageResult(sid, kind, sid, ok, i_a=i_a, p_w=None, f_hz=f_hz)


class RollupTests(unittest.TestCase):
    KEY = ("tt", 1.8, 27.0)

    def data(self, **over):
        vco = {
            "idle": _stage("idle", 2e-6, "idle"),
            "a": _stage("a", 20e-6, f_hz=50e6),
            "b": _stage("b", 60e-6, f_hz=150e6),
        }
        div = {"idle": _stage("idle", 1e-6, "idle"), "f100m": _stage("f100m", 10e-6)}
        pfd = {"idle": _stage("idle", 3e-6, "idle"), "25m_lock": _stage("25m_lock", 14e-6)}
        buf = {"idle": _stage("idle", 4e-6, "idle"), "f100m": _stage("f100m", 200e-6)}
        d = {
            "clk-buf": {self.KEY: {"stages": buf, "errors": [], "xchk": {}}},
            "vco": {self.KEY: {"stages": vco, "errors": [], "xchk": {}}},
            "divider-n4": {self.KEY: {"stages": div, "errors": [], "xchk": {}}},
            "pfd-cp": {self.KEY: {"stages": pfd, "errors": [], "xchk": {}}},
        }
        d.update(over)
        return d

    def test_sum_of_blocks_and_static_dynamic_split(self):
        rows = mint_mod.rollup(self.data(), [self.KEY], 100e6, mint_mod.ROLLUPS[0])
        r = rows[self.KEY]
        self.assertTrue(r["ok"])
        # vco interpolated to 100 MHz = 40 uA; + 10 divider + 14 pfd + 200 clk_buf
        self.assertAlmostEqual(r["i_total_a"], 264e-6)
        self.assertAlmostEqual(r["i_static_a"], 10e-6)  # 2 + 1 + 3 + 4
        self.assertAlmostEqual(r["i_dynamic_a"], 254e-6)
        self.assertAlmostEqual(r["p_total_w"], 264e-6 * 1.8)
        self.assertEqual(r["bracket_hz"], (50e6, 150e6))
        self.assertAlmostEqual(r["p_static_w"] + r["p_dynamic_w"], r["p_total_w"])

    def test_unbracketed_target_is_not_rolled_up(self):
        rows = mint_mod.rollup(self.data(), [self.KEY], 400e6, mint_mod.ROLLUPS[0])
        self.assertFalse(rows[self.KEY]["ok"])
        # the record must say WHY: the measured span, never a bare block name
        self.assertEqual(rows[self.KEY]["reason"],
                         "vco: target 400.0 MHz outside the measured 50.0-150.0 MHz span")

    def test_failed_stage_reason_names_the_block_and_stage(self):
        d = self.data()
        d["pfd-cp"][self.KEY]["stages"]["25m_lock"] = _stage("25m_lock", None, ok=False)
        d["divider-n4"][self.KEY]["stages"]["idle"] = _stage("idle", None, "idle", ok=False)
        rows = mint_mod.rollup(d, [self.KEY], 100e6, mint_mod.ROLLUPS[0])
        self.assertFalse(rows[self.KEY]["ok"])
        self.assertEqual(rows[self.KEY]["reason"],
                         "pfd: active stage not reduced; divider: idle stage not reduced")

    def test_negative_derived_dynamic_is_called_out(self):
        rows = mint_mod.rollup(self.data(), [self.KEY], 100e6, mint_mod.ROLLUPS[0])
        self.assertEqual(mint_mod.negative_dynamic_lines(rows), [])
        d = self.data()
        d["vco"][self.KEY]["stages"]["idle"] = _stage("idle", 280e-6, "idle")
        rows = mint_mod.rollup(d, [self.KEY], 100e6, mint_mod.ROLLUPS[0])
        self.assertLess(rows[self.KEY]["i_dynamic_a"], 0)
        self.assertAlmostEqual(rows[self.KEY]["i_total_a"], 264e-6)  # the total is the active sum
        text = "\n".join(mint_mod.negative_dynamic_lines(rows))
        self.assertIn("1 corner(s) above show a NEGATIVE derived dynamic power (tt/27C/1.80V)", text)
        self.assertIn("I_total and P_total columns", text)

    def test_bracket_reports_a_missing_side_as_none(self):
        pts = [(150e6, 1e-6), (None, 2e-6)]
        self.assertEqual(mint_mod.bracket(pts, 100e6), (None, 150e6))
        self.assertEqual(mint_mod.bracket(pts, 200e6), (150e6, None))

    def test_failed_stage_blocks_rollup(self):
        d = self.data()
        d["pfd-cp"][self.KEY]["stages"]["25m_lock"] = _stage("25m_lock", None, ok=False)
        rows = mint_mod.rollup(d, [self.KEY], 100e6, mint_mod.ROLLUPS[0])
        self.assertFalse(rows[self.KEY]["ok"])

    def test_corner_key_reads_the_klt_corner_shape(self):
        c = {"process": "ss", "supply_v": {"v1": 1.62}, "temperature_c": -40}
        self.assertEqual(mint_mod.corner_key(c), ("ss", 1.62, -40.0))

    def test_unit_formatting(self):
        self.assertEqual(mint_mod.fmt_i(5e-10), "0.50 nA")
        self.assertEqual(mint_mod.fmt_i(14e-6), "14.00 uA")
        self.assertEqual(mint_mod.fmt_p(2.5e-3), "2.5000 mW")


class ShardTests(unittest.TestCase):
    def test_every_block_partitions_the_45_point_grid(self):
        for block in shard_mod.BLOCKS:
            full = json.loads((POWER_DIR / "testbench" / f"{block}.request.json").read_text())
            shards = shard_mod.shard_requests(block, full)
            pts = [shard_mod.grid_points(r) for r in shards]
            self.assertEqual(sum(len(p) for p in pts), 45, block)
            self.assertEqual(set().union(*pts), shard_mod.grid_points(full), block)
            expected = {"vco": 15, "divider-n64": 15}.get(block, 5)
            self.assertEqual(len(shards), expected, block)
            self.assertLessEqual(max(len(p) for p in pts), 9, block)

    def test_vco_shard_keeps_a_window_group_whole(self):
        full = json.loads((POWER_DIR / "testbench" / "vco.request.json").read_text())
        for r in shard_mod.shard_requests("vco", full):
            self.assertEqual(len(r["corners"]["process"]), 1)
            self.assertEqual(len(r["corners"]["temperature_c"]), 1)
            self.assertEqual(len(shard_mod.grid_points(r)), 3)
            self.assertEqual(r["options"]["timeout_s"], 1120)

    def test_serial_bound_fits_the_fleet_ceiling(self):
        for block in shard_mod.BLOCKS:
            full = json.loads((POWER_DIR / "testbench" / f"{block}.request.json").read_text())
            for r in shard_mod.shard_requests(block, full):
                n = len(shard_mod.grid_points(r))
                self.assertLessEqual(r["options"]["timeout_s"] * n + 120, 3600, block)
                self.assertGreaterEqual(r["options"]["timeout_s"], 370, block)

    def test_shard_leaves_the_rest_of_the_request_untouched(self):
        full = json.loads((POWER_DIR / "testbench" / "pfd-cp.request.json").read_text())
        for r in shard_mod.shard_requests("pfd-cp", full):
            self.assertEqual({k: v for k, v in r.items() if k not in ("corners", "options")},
                             {k: v for k, v in full.items() if k not in ("corners", "options")})
            self.assertEqual({k: v for k, v in r["options"].items() if k != "timeout_s"},
                             {k: v for k, v in full["options"].items() if k != "timeout_s"})


class WindowGroupTableTests(unittest.TestCase):
    """A corner is only ever reduced with the windows of the netlist it ran."""

    KEY = ("fs", 1.8, -40.0)
    DOC = {"stages": ["envelope"], "groups": {"fs_m40": ["fs_m40"]}}

    def stages(self, netlist, key=KEY, doc=DOC):
        return mint_mod.corner_stages_doc("vco", netlist, key, doc)["stages"]

    def test_group_and_envelope_netlists_pick_their_own_table(self):
        self.assertEqual(self.stages("vco.fs_m40.body.spice"), ["fs_m40"])
        self.assertEqual(self.stages("vco.body.spice"), ["envelope"])

    def test_a_netlist_without_a_matching_table_stops_the_mint(self):
        cases = {
            "unknown group": ("vco.fs_27.body.spice", (self.KEY[0], 1.8, 27.0)),
            "another corner's group": ("vco.fs_m40.body.spice", ("tt", 1.8, 27.0)),
            "no netlist recorded": ("", self.KEY),
            "foreign netlist": ("other.body.spice", self.KEY),
        }
        for label, (netlist, key) in cases.items():
            with self.subTest(label), self.assertRaises(SystemExit) as caught:
                self.stages(netlist, key)
            self.assertIn("vco", str(caught.exception))


class MergeShardReportsTests(unittest.TestCase):
    def _corner(self, proc):
        return {"corner_id": f"{proc}/1.800V/27C", "process": proc,
                "supply_v": {"v1": 1.8}, "temperature_c": 27, "status": "pass"}

    def _write(self, d, name, procs, status="pass"):
        (d / name).write_text(json.dumps({
            "status": status, "corner_count": len(procs),
            "corners": [self._corner(p) for p in procs],
            "environment": {"remote": {"job_id": f"job-{name}"}},
            "provenance": {"klt_version": "0.7.1"},
        }))

    def test_merges_shards_in_order_and_keeps_every_job(self):
        with tempfile.TemporaryDirectory() as t:
            d = Path(t)
            self._write(d, "vco.shard00.report.json", ["tt"])
            self._write(d, "vco.shard01.report.json", ["ff"], status="fail")
            rep, files = mint_mod.load_block_reports(d, "vco")
            self.assertEqual([c["process"] for c in rep["corners"]], ["tt", "ff"])
            self.assertEqual(rep["corner_count"], 2)
            self.assertEqual(rep["status"], "fail")
            self.assertEqual(len(rep["environment"]["remote_jobs"]), 2)
            self.assertEqual(len(files), 2)

    def test_duplicate_point_is_refused(self):
        with tempfile.TemporaryDirectory() as t:
            d = Path(t)
            self._write(d, "vco.shard00.report.json", ["tt"])
            self._write(d, "vco.shard01.report.json", ["tt"])
            with self.assertRaises(SystemExit):
                mint_mod.load_block_reports(d, "vco")

    def test_single_report_and_missing_report(self):
        with tempfile.TemporaryDirectory() as t:
            d = Path(t)
            with self.assertRaises(SystemExit):
                mint_mod.load_block_reports(d, "vco")
            self._write(d, "vco.report.json", ["tt"])
            rep, files = mint_mod.load_block_reports(d, "vco")
            self.assertEqual(files, [d / "vco.report.json"])
            self._write(d, "vco.shard00.report.json", ["ff"])
            with self.assertRaises(SystemExit):
                mint_mod.load_block_reports(d, "vco")


class MintProvenanceTests(unittest.TestCase):
    """mint.render/main git provenance goes through harness.report (issue #570)."""

    KEY = ("tt", 1.8, 27.0)
    RECORD_ID = "20990101-000000-abcdef0"

    def _campaign(self):
        specs_by_block = {
            "vco": [("idle", 2e-6, "idle", None),
                    ("a", 20e-6, "active", 50e6),
                    ("b", 60e-6, "active", 150e6)],
            "divider-n4": [("idle", 1e-6, "idle", None),
                           ("f100m", 10e-6, "active", None),
                           ("f250m", 12e-6, "active", None)],
            "pfd-cp": [("idle", 3e-6, "idle", None),
                       ("25m_lock", 14e-6, "active", None),
                       ("1m_lock", 13e-6, "active", None)],
        }
        specs_by_block["divider-n64"] = specs_by_block["divider-n4"]
        specs_by_block["clk-buf"] = [("idle", 4e-6, "idle", None),
                                     ("f100m", 200e-6, "active", None)]

        def stages(specs):
            return {sid: _stage(sid, i_a, kind, f_hz=f_hz)
                    for sid, i_a, kind, f_hz in specs}

        def stage_doc(specs):
            return {"stages": [
                {"id": sid, "kind": kind, "label": sid, "vctrl": 0.9,
                 "t0": 0.0, "t1": 1e-6, "settle": 0.5e-6}
                for sid, _i_a, kind, _f in specs
            ]}

        all_data = {b: {self.KEY: {"stages": stages(s), "errors": [], "xchk": {}}}
                    for b, s in specs_by_block.items()}
        stages_docs = {b: stage_doc(s) for b, s in specs_by_block.items()}
        return all_data, stages_docs

    def _render(self, git_result, campaign=None):
        all_data, stages_docs = campaign or self._campaign()
        reports = {b: {} for b in mint_mod.BLOCKS}
        with mock.patch.object(mint_mod.report_mod, "git_info",
                               return_value=git_result) as gi:
            text = mint_mod.render(self.RECORD_ID, reports, all_data,
                                   stages_docs, None, None)
        return text, gi

    def test_idle_cross_check_and_buffer_load_in_record(self):
        data, docs = self._campaign()
        data["vco"][self.KEY]["xchk"]["idle"] = 2.25e-6
        text, _ = self._render({"sha": "a" * 40, "dirty": False}, (data, docs))
        self.assertIn("at worst 12.5 % (vco, stage `idle`", text)
        self.assertIn("settled window for idle", text)
        self.assertIn("cannot establish which estimate is more accurate", text)
        self.assertIn("`V1` also supplies the current to charge the 1 pF output load", text)
        self.assertNotIn("absent output loads", text)

    def test_render_delegates_git_provenance_with_run_output_prefixes(self):
        _text, gi = self._render({"sha": "0" * 40, "dirty": False})
        gi.assert_called_once_with(
            mint_mod.REPO_ROOT,
            ignore_prefixes=(
                f"sim/power/records/{self.RECORD_ID}.md",
                f"sim/power/reports/{self.RECORD_ID}/",
                f"sim/power/netlist-snapshots/{self.RECORD_ID}/",
            ),
        )

    def test_render_repo_commit_line_reflects_clean_and_dirty(self):
        for dirty in (False, True):
            text, _gi = self._render({"sha": "a" * 40, "dirty": dirty})
            expected = f"  - Repo commit: `{'a' * 40}`" + (" (dirty)" if dirty else "")
            self.assertIn(expected, text)

    def test_incomplete_vco_ladder_preserves_both_bracketed_rollups(self):
        for missing in (False, True):
            with self.subTest(missing=missing):
                data, docs = self._campaign()
                docs["vco"]["stages"].append({
                    "id": "slow", "kind": "active", "label": "low VCTRL", "vctrl": 0.7,
                })
                if not missing:
                    data["vco"][self.KEY]["stages"]["slow"] = _stage("slow", None, ok=False)
                text, _ = self._render({"sha": "a" * 40, "dirty": False}, (data, docs))
                self.assertIn("| vco | 1 | 1 | 1 |", text)
                self.assertIn("**Overall: FAIL** (5 block-corners executed, 4 fully reduced", text)
                self.assertIn("0 of 2 roll-up corners unavailable", text)

    def test_total_points_counts_union_of_unequal_grids(self):
        data, docs = self._campaign()
        pfd = data["pfd-cp"]
        pfd[("ff", 1.8, 27.0)] = pfd.pop(self.KEY)
        text, _ = self._render({"sha": "a" * 40, "dirty": False}, (data, docs))
        self.assertIn("Total points: 2\n", text)
        self.assertIn("union of the block grids", text)
        self.assertIn("vco: 1, divider-n4: 1, divider-n64: 1, pfd-cp: 1, clk-buf: 1", text)
        self.assertNotIn("same grid for each block", text)

    def test_nominal_frequency_table_preserves_millivolt_setpoints(self):
        data, docs = self._campaign()
        docs["vco"]["stages"][2]["vctrl"] = 0.775
        text, _ = self._render({"sha": "a" * 40, "dirty": False}, (data, docs))
        self.assertIn("| 0.775 V | 150.00 MHz |", text)

    def test_rollup_includes_clk_buf_and_names_what_is_excluded(self):
        """`clk_buf` is in the sum (issue #855); the lock detector is named as
        excluded and the sum is called open-loop and schematic-level."""
        text, _gi = self._render({"sha": "a" * 40, "dirty": False})
        self.assertIn("output buffer `clk_buf`", text)
        self.assertIn("Excluded: the lock detector", text)
        self.assertNotIn("Excluded: the top-level output buffer", text)
        self.assertIn("SUM OF OPEN-LOOP BLOCKS", text)
        self.assertIn("at schematic level", text)
        self.assertIn("These simulations do not test closed-loop lock.", text)
        self.assertNotIn("still does not lock", text)
        self.assertNotIn("none exist in the design", text)

    def test_rendered_record_parses_with_the_shared_records_guard(self):
        """test_records_guard replays every committed sim/*/records/*.md through
        sim/harness/records_guard, so a power record must carry an integer
        `Total points` and a SHA-256 on its **Netlist provenance** line."""
        text, _gi = self._render({"sha": "a" * 40, "dirty": False})
        self.assertIn("\n  - Total points: 1\n", text)
        # the synthetic campaign shares no plausible values with the control
        self.assertIn("(5 block-corners executed, 5 fully reduced", text)
        self.assertIn("control FAILED", text)
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / f"{self.RECORD_ID}.md"
            path.write_text(text)
            parsed = records_guard.parse_record(path)
        self.assertIsNotNone(parsed)
        self.assertEqual(parsed.matrix_key[4], 1)
        self.assertRegex(parsed.netlist_sha, r"^[0-9a-f]{64}$")
        self.assertEqual(parsed.analysis, "")  # no `measure` block drove it

    def test_combined_netlist_sha_covers_every_block_in_block_order(self):
        d = {b: "0" * 64 for b in mint_mod.BLOCKS}
        base = mint_mod.combined_netlist_sha(d)
        for b in mint_mod.BLOCKS:
            self.assertNotEqual(base, mint_mod.combined_netlist_sha({**d, b: "1" * 64}), b)
        self.assertEqual(base, mint_mod.combined_netlist_sha(dict(reversed(list(d.items())))))

    def _run_main(self, argv):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            for b in mint_mod.BLOCKS:
                (d / f"{b}.report.json").write_text(json.dumps({"corners": []}))
            with mock.patch.object(mint_mod.report_mod, "git_info",
                                   return_value={"sha": "0" * 40, "dirty": False}), \
                 contextlib.redirect_stdout(StringIO()):
                return mint_mod.main([*argv, "--reports-dir", str(d)])

    def test_main_delegates_record_id_to_report_mod(self):
        with mock.patch.object(mint_mod.report_mod, "make_record_id",
                               return_value="unittest-record") as mri:
            rc = self._run_main(["--dry-run"])
        self.assertEqual(rc, 0)
        mri.assert_called_once_with(mint_mod.REPO_ROOT)

    def test_main_explicit_record_id_skips_make_record_id(self):
        with mock.patch.object(mint_mod.report_mod, "make_record_id") as mri:
            rc = self._run_main(["--dry-run", "--record-id", "unittest-record"])
        self.assertEqual(rc, 0)
        mri.assert_not_called()


class CarryForwardTests(unittest.TestCase):
    """`--carry` takes an unchanged block from the earlier run (issue #855)."""

    def test_carried_block_reproduces_the_earlier_stage_values(self):
        reference = json.loads(mint_mod.CONTROL_REDUCED.read_text())
        data = mint_mod.carry_block("pfd-cp", reference)
        self.assertEqual(len(data), 45)
        old = reference["pfd-cp"]["tt/27C/1.80V"]["stages"]["1m_lock"]["i_a"]
        self.assertEqual(mint_mod.stage_i(data, mint_mod.TYPICAL, "1m_lock"), old)

    def test_a_changed_netlist_is_refused(self):
        with tempfile.TemporaryDirectory() as td:
            shutil.copytree(POWER_DIR / "testbench", Path(td) / "testbench")
            (Path(td) / "testbench" / "pfd-cp.body.spice").write_text("changed\n")
            with mock.patch.object(mint_mod, "HERE", Path(td)):
                with self.assertRaises(SystemExit):
                    mint_mod.carry_block("pfd-cp", {})


class MintSupersedesTests(unittest.TestCase):
    """`mint.main`'s `--supersedes` is validated against `records/<id>.md`
    before anything is written and rendered in the form the shared readers
    read back (issue #696). The CLI runs against a temporary copy of
    `sim/power/` so both its predecessors and its outputs are the test's own."""

    RECORD_ID = "20990101-000000-abcdef0"
    A = "20990101-000001-abcdef0"
    B = "20990101-000002-abcdef0"
    ABSENT = "20990101-000003-abcdef0"

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.here = Path(tmp.name)
        shutil.copytree(POWER_DIR / "testbench", self.here / "testbench")
        (self.here / "records").mkdir()
        for rid in (self.A, self.B):
            (self.here / "records" / f"{rid}.md").write_text(
                f"# Record {rid}\n\n- **Record ID**: {rid}\n"
            )
        self.reports_dir = self.here / "reports-in"
        self.reports_dir.mkdir()
        for b in mint_mod.BLOCKS:
            (self.reports_dir / f"{b}.report.json").write_text(json.dumps({"corners": []}))
        patcher = mock.patch.object(mint_mod, "HERE", self.here)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _mint(self, *argv):
        """Run the CLI with every block report in place; the printed record."""
        out = StringIO()
        with mock.patch.object(mint_mod.report_mod, "git_info",
                               return_value={"sha": "0" * 40, "dirty": False}), \
             contextlib.redirect_stdout(out):
            mint_mod.main([*argv, "--record-id", self.RECORD_ID,
                           "--reports-dir", str(self.reports_dir)])
        return out.getvalue()

    def _supersedes_ids(self, text: str) -> tuple[str, ...]:
        """The ids the shared readers find on the minted record's line."""
        return supersedes_ids(analysis_common.supersedes_value(text))

    def assert_nothing_written(self):
        self.assertFalse((self.here / "records" / f"{self.RECORD_ID}.md").exists())
        self.assertFalse((self.here / "reports" / self.RECORD_ID).exists())
        self.assertFalse((self.here / "netlist-snapshots" / self.RECORD_ID).exists())

    def test_no_flag_renders_no_supersedes_line(self):
        text = self._mint("--dry-run")
        self.assertIsNone(analysis_common.supersedes_value(text))
        self.assertEqual(self._supersedes_ids(text), ())

    def test_one_existing_id_renders_bare(self):
        text = self._mint("--dry-run", "--supersedes", self.A)
        self.assertIn(f"- **Supersedes**: {self.A}\n", text)
        self.assertEqual(self._supersedes_ids(text), (self.A,))

    def test_a_quoted_repeated_list_renders_each_id_once_in_order(self):
        text = self._mint("--dry-run", "--supersedes", f"`{self.B}`, {self.A}, {self.B}`,")
        self.assertIn(f"- **Supersedes**: {self.B}, {self.A}\n", text)
        self.assertEqual(self._supersedes_ids(text), (self.B, self.A))

    def test_an_absent_second_id_is_refused_before_writing(self):
        for value in (f"{self.A}, {self.ABSENT}", self.ABSENT):
            with self.subTest(value=value):
                with self.assertRaises(SystemExit) as ctx:
                    self._mint("--supersedes", value)
                self.assertIn("--supersedes", str(ctx.exception))
                self.assertIn(str(self.here / "records" / f"{self.ABSENT}.md"), str(ctx.exception))
                self.assert_nothing_written()

    def test_a_malformed_second_token_is_refused_before_writing(self):
        for value in (f"{self.A}, bad-token", f"{self.A}, {self.B}abc"):
            with self.subTest(value=value):
                with self.assertRaises(SystemExit) as ctx:
                    self._mint("--supersedes", value)
                self.assertIn("--supersedes", str(ctx.exception))
                self.assertIn("is not a record id", str(ctx.exception))
                self.assert_nothing_written()


class ToBodyTests(unittest.TestCase):
    """build.to_body: xschem netlist text -> `klt sim` circuit body."""

    def test_strips_klt_netlist_inputs_line(self):
        # Newer `klt netlist` prepends this provenance header; the committed
        # bodies must not carry it (issue #565).
        text = (
            '** klt-netlist-inputs: {"pdk_variant": null, "xschem_version": "3.4.7"}\n'
            "** sch_path: /machine/local/tb_power_vco.sch\n"
            "** sym_path: /machine/local/vco_ring5.sym\n"
            "X1 VDD GND VCTRL CLK vco_ring5\n"
            ".end\n"
        )
        body = build_mod.to_body(text)
        self.assertNotIn("klt-netlist-inputs", body)
        self.assertNotIn("/machine/local", body)
        self.assertIn("** sch_path: (machine-local path elided)", body)
        self.assertIn("** sym_path: (machine-local path elided)", body)
        self.assertIn("X1 VDD GND VCTRL CLK vco_ring5", body)
        self.assertNotRegex(body, r"(?m)^\.end$")

    def test_input_without_klt_header_is_byte_stable(self):
        # klayout-tools==0.8.0 emits no `** klt-netlist-inputs:` line; its
        # committed bodies must survive the strip unchanged.
        text = "** sch_path: /machine/local/tb.sch\nR1 a b 1k\n.end\n"
        self.assertEqual(
            build_mod.to_body(text),
            "** sch_path: (machine-local path elided)\nR1 a b 1k\n",
        )

    def test_rejects_lib_and_control_cards(self):
        for bad in (".lib /pdk/sky130.lib.spice tt\n.end\n",
                    ".control\n.endc\n.end\n"):
            with self.assertRaises(SystemExit):
                build_mod.to_body(bad)

    def test_rewrites_machine_local_pdk_root(self):
        text = ".include /home/me/pdks/sky130A/libs.ref/sky130_fd_pr/pfet.spice\n.end\n"
        body = build_mod.to_body(text)
        self.assertIn(
            ".include $PDK_ROOT/sky130A/libs.ref/sky130_fd_pr/pfet.spice\n", body
        )


def _test_block() -> dict:
    """Minimal block dict exercising every key build_block consumes."""
    return {
        "sources": [("v", "V2", "VCTRL", "pwl(0 0)")],
        "name": "vco",
        "dut": "design/vco/vco_ring5.sym",
        "dut_name": "XXVCO",
        "pins": {"VDD": "VDD", "GND": "GND", "VCTRL": "VCTRL", "CLK": "CLK"},
        "code": "", "stdcells": False,
        "align_node": "v(clk)", "save": ["v(clk)", "i(v1)"],
        "tran_step": "50p", "tran_stop": "1u", "uic": True,
        "stages": [{"id": "idle", "kind": "idle", "label": "idle",
                    "t0": 0.0, "t1": 100e-9, "settle": 60e-9}],
        "title": "unit-test block", "timeout_s": 60, "note": "unit-test note",
    }


class BuildBlockTests(unittest.TestCase):
    """build.build_block delegates netlisting to runner.netlist_schematic."""

    def test_delegates_to_runner_netlist_schematic(self):
        seen = {}
        netlist_text = (
            '** klt-netlist-inputs: {"xschem_version": "9.9"}\n'
            "** sch_path: /machine/local/tb_power_vco.sch\n"
            "X1 VDD GND VCTRL CLK vco_ring5\n"
            ".end\n"
        )

        def fake(pdk, xschemrc, schematic, out_dir, repo_root):
            seen.update(pdk=pdk, xschemrc=xschemrc, schematic=schematic,
                        out_dir=out_dir, repo_root=repo_root,
                        sch_text=schematic.read_text())
            return netlist_text

        with mock.patch.object(build_mod.runner_mod, "netlist_schematic", fake):
            out = build_mod.build_block(_test_block(), pdk="pdk-sentinel")
        self.assertIs(seen["pdk"], "pdk-sentinel")
        self.assertEqual(seen["xschemrc"], build_mod.REPO_ROOT / "sim" / "xschemrc")
        self.assertEqual(seen["schematic"].name, "tb_power_vco.sch")
        self.assertEqual(seen["sch_text"], out["tb_power_vco.sch"])
        self.assertEqual(seen["out_dir"], seen["schematic"].parent)
        self.assertEqual(seen["repo_root"], build_mod.REPO_ROOT)
        body = out["vco.body.spice"]
        self.assertNotIn("klt-netlist-inputs", body)
        self.assertNotRegex(body, r"(?m)^\.end$")
        self.assertTrue(body.endswith("\n.save v(clk) i(v1)\n"))
        stages = json.loads(out["vco.stages.json"])
        self.assertEqual(stages["block"], "vco")
        req = json.loads(out["vco.request.json"])
        self.assertEqual(req["netlist"], "vco.body.spice")
        self.assertEqual(req["analysis"]["args"], "50p 1u uic")

    def test_netlist_error_becomes_system_exit(self):
        def boom(*args, **kwargs):
            raise build_mod.runner_mod.NetlistError("klt netlist failed (exit 1)")

        with mock.patch.object(build_mod.runner_mod, "netlist_schematic", boom):
            with self.assertRaises(SystemExit):
                build_mod.build_block(_test_block(), pdk=object())


class BuildSourceTests(unittest.TestCase):
    """Host rule: netlisting goes through `klt netlist`, never raw xschem."""

    def test_no_raw_xschem_invocation(self):
        src = (POWER_DIR / "build.py").read_text()
        self.assertIsNone(re.search(r'["\']xschem["\']', src))
        self.assertNotIn("netlist_with_xschem", src)


if __name__ == "__main__":
    unittest.main()
