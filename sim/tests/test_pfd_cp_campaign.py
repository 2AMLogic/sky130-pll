"""Contract tests for the sim/pfd-cp, sim/pfd-cp-resolution and sim/pfd-cp-smoke
manifests (#250, #290).

These pin the #247 measurement contract and the testbench's structure. They
are not simulation evidence; the evidence is the committed records.
"""

import json
import re
import shlex
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT))

from sim.harness import cli, corners, cpmeasure, executor, report, runner  # noqa: E402

SIM = REPO_ROOT / "sim"
VALID = tuple(json.loads((SIM / "pdk.json").read_text())["process_corners"])


def manifest(slug):
    return json.loads((SIM / slug / "testbench" / "tb.json").read_text())


class PfdCpManifestTests(unittest.TestCase):
    def setUp(self):
        self.m = manifest("pfd-cp")
        self.spec = cpmeasure.CpSpec.from_manifest(self.m)

    def test_parses_with_issue_247_stimulus(self):
        s = self.spec
        self.assertEqual(s.frequency_hz, 10e6)
        self.assertEqual(s.duty, 0.5)
        self.assertAlmostEqual(s.rise_s, 100e-12)
        self.assertAlmostEqual(s.fall_s, 100e-12)
        self.assertAlmostEqual(s.first_edge_s, 100e-9)
        self.assertEqual((s.settle_periods, s.integrate_periods), (20, 10))
        self.assertAlmostEqual(s.dump_step_s, 5e-12)
        self.assertAlmostEqual(s.max_step_s, 5e-12)

    def test_declared_grids(self):
        s = self.spec
        self.assertEqual([round(f, 1) for f in s.vctrl_fractions], [i / 10 for i in range(1, 10)])
        self.assertEqual(
            [round(o * 1e9, 6) for o in s.phase_offsets_s],
            [-25, -10, -5, -1, -0.5, -0.1, -0.05, 0, 0.05, 0.1, 0.5, 1, 5, 10, 25],
        )

    def test_is_the_full_45_point_grid(self):
        m = self.m
        self.assertEqual(sorted(m["process_corners"]), ["ff", "fs", "sf", "ss", "tt"])
        self.assertEqual(m["temps_c"], [-40, 27, 125])
        pts = corners.build_matrix(m, VALID)
        self.assertEqual(len(pts), 45)
        self.assertEqual(sorted({round(p.supply_v, 2) for p in pts}), [1.62, 1.8, 1.98])

    def test_harness_batch_example_states_the_bound_and_keeps_the_old_wall_time_historical(self):
        # Issue #876: the grid's time after the batch example is stated from
        # the bound the route states today, the cost is attributed to the job
        # that measured it, and the 27-shard wall time and its 22.6 h
        # extrapolation appear only as history -- never as the estimate.
        guide = (SIM / "harness" / "README.md").read_text()
        command = r"^python3 sim/run_corners\.py pfd-cp --executor batch(?:[ \t]+#.*)?$"
        example = re.search(command, guide, re.MULTILINE)
        self.assertIsNotNone(example, "full-grid batch example is missing")
        _, _, after_example = guide[example.end():].partition("\n```\n\n")
        estimate = " ".join(after_example.partition("\n\n")[0].split())
        self.assertTrue(estimate and not estimate.startswith("-"), "missing estimate after batch examples")
        from harness import cp_klt

        point_count = len(corners.build_matrix(self.m, VALID))
        plan = cp_klt.shard_plan(self.spec)
        bound = cp_klt.estimate_job_timeout_s(self.spec, plan)
        self.assertEqual((cp_klt.DEFAULT_TRANSIENTS_PER_SHARD, cp_klt.FLEET_TRANSIENT_S, len(plan), bound),
                         (3, 142, 45, 3495))
        self.assertIn(f"bound at **{bound} s**", estimate)
        self.assertIn(f"{point_count} x {bound} s", estimate)
        self.assertIn(f"{point_count} points", estimate)
        self.assertIn(f"{point_count * bound / 3600:.1f} hours", estimate)
        # the cost is attributed to the fleet instance and job that measured it
        self.assertIn(f"{cp_klt.FLEET_TRANSIENT_S} s per transient", estimate)
        self.assertIn("`m6i.4xlarge`", estimate)
        self.assertIn("klt-sim-67e127176813", estimate)
        # the measured wall time is not the bound, and the old figures are history
        self.assertIn("is not the bound", estimate)
        head, labelled, tail = estimate.partition("**historical**")
        self.assertTrue(labelled, "the guide must label the pre-#876 figures historical")
        self.assertNotIn("22.6 hours", head)
        self.assertIn("22.6 hours", tail)
        self.assertIn("1809 s", tail)
        self.assertNotIn(f"{point_count * bound / 3600:.1f} hours", tail)

    def test_documented_grid_resume_preserves_supersession(self):
        guide = (SIM / "pfd-cp" / "README.md").read_text()
        commands = re.findall(
            r"^  python3 sim/run_corners\.py (pfd-cp --executor batch .+)$",
            guide,
            re.MULTILINE,
        )
        self.assertEqual(len(commands), 2, "expected grid start and resume commands")
        parser = cli.build_parser()
        start, resume = (parser.parse_args(shlex.split(command)) for command in commands)
        self.assertIsNone(start.resume)
        self.assertEqual(resume.resume, "20261226-132539-8c82b07")
        self.assertEqual(start.supersedes, "20261225-231501-edafc9b")
        self.assertEqual(resume.stage_dir, start.stage_dir)
        # Three transients per shard is the default since #876 and the assumed
        # pool is the measured one; the documented settings are settings the
        # harness submits. The retry's five assumed workers state 5270 s at
        # the measured cost and are refused, which the handoff must say.
        self.assertEqual((resume.batch_transients_per_shard, resume.batch_in_job_workers), (3, None))
        from harness import cp_klt

        plan = cp_klt.shard_plan(self.spec, resume.batch_transients_per_shard)
        self.assertEqual(len(plan), 45)
        self.assertLessEqual(
            cp_klt.estimate_job_timeout_s(self.spec, plan, workers=cp_klt.MEASURED_IN_JOB_WORKERS),
            executor.BATCH_IMAGE_PROFILE_CEILING_S["sim"])
        self.assertEqual(cp_klt.estimate_job_timeout_s(self.spec, plan, workers=5), 5270)
        self.assertEqual(cp_klt.estimate_job_timeout_s(self.spec, cp_klt.shard_plan(self.spec, 5)), 3850)

        # An operator following the handoff must encounter the hold and the
        # recovery steps before the command that can submit the next point.
        handoff = guide.split("## Status of the evidence (issue #250)", 1)[1]
        before_resume = handoff.split("--resume " + resume.resume, 1)[0]
        points = corners.build_matrix(self.m, VALID)
        self.assertIn(f"hold the replacement before `{points[1].corner_id}`", before_resume)
        self.assertIn("20261226-070849-bc00b17", before_resume)
        self.assertIn("host-9524ea06", before_resume)
        self.assertIn("unit=sky130-pll-pfd-cp-" + resume.resume, before_resume)
        steps = ["systemctl --user stop", "cp -a", "--job-status", "--attach", "Only after both requests"]
        offsets = [before_resume.index(step) for step in steps]
        self.assertEqual(offsets, sorted(offsets))
        after_resume = handoff.split("--resume " + resume.resume, 1)[1]
        flat = " ".join(after_resume.split())
        self.assertIn("`--batch-in-job-workers 5` is refused at that cost (a 5270 s bound)", flat)
        self.assertIn("five transients per shard (3850 s)", flat)
        # A request staged at an earlier bound is not ingested by the current
        # harness, and an earlier one goes on to submit the next point, so the
        # handoff holds the collection instead of sending the operator there.
        before = " ".join(before_resume.split())
        self.assertIn("differs from the current inputs", before)
        self.assertIn("**Keep such a collection on hold.**", before)
        self.assertIn("do not resume an earlier harness revision", before)
        self.assertNotIn("run the resume with a harness revision", flat)

        footer = []
        report._render_footer(
            lines_append=footer.append,
            slug=resume.experiment,
            record_id=resume.resume,
            supersedes=resume.supersedes,
        )
        self.assertIn(f"- **Supersedes**: {start.supersedes}", footer)

    def test_guide_attributes_the_cost_and_labels_the_old_figures_historical(self):
        # Issue #876: the campaign guide states the route's defaults, credits
        # the 142 s to the job and instance that measured it, and keeps the
        # 90 s / 27-shard figures and the 22.6 h extrapolation as history.
        flat = " ".join((SIM / "pfd-cp" / "README.md").read_text().split())
        for text in ("about 142 s each on the fleet's `m6i.4xlarge` instances",
                     "job `klt-sim-67e127176813`",
                     "(default 3: 45 shards, issue #876)",
                     "under a 3495 s whole-job bound",
                     "is a historical figure from the faster instance",
                     "The historical measurement on `c7i.4xlarge` (2026-12-25) was 1809 s"):
            self.assertIn(text, flat)
        self.assertNotIn("about 90 s each on the", flat)
        self.assertNotIn("(default 5: 27 shards)", flat)

    def test_main_grid_has_no_diagnostic_and_row_citations_are_mechanism_only(self):
        self.assertIsNone(self.spec.diagnostic)
        self.assertEqual(self.m["spec_rows"], [10, 12])
        note = self.m["spec_rows_note"]
        self.assertIn("mechanism-only", note)
        self.assertIn("DRAFT", note)
        self.assertIn("no total-PLL-power claim", note)

    def test_op_vectors_name_the_rbias_branch(self):
        exprs = [v.expr for v in self.spec.op_vectors]
        self.assertIn("v(xx1.nb)", exprs)
        self.assertIn("@r.xx1.xrbias.rend1[i]", exprs)

    def test_control_block_uses_manifest_sources_and_declares_no_forcing(self):
        block = cpmeasure.build_cp_control_block(self.spec, 1.8, "p-")
        self.assertIn("alter VCLAMP", block)
        self.assertIn("alter VREF", block)
        self.assertIn("alter VDIV", block)
        self.assertEqual(block.count("\ntran "), 9 * 15)
        self.assertNotIn("force", block)

    def test_local_timeout_is_preserved_and_shard_budget_is_for_batch_decks(self):
        # Issue #625: `cp.timeout_s` (21600 s) stays the whole-point local
        # timeout for all 135 transients, while `cp.shard_timeout_s` (1800 s)
        # bounds one shard deck on the batch route: three transients, about 7
        # fleet minutes at the measured 142 s per transient with one thread
        # per deck (9.5 for the first, with the operating point). The
        # whole-job bound is scheduled from the indivisible shard costs over
        # the pool the fleet's runner gives a deck-list request (8, the one
        # asked for, measured 2026-12-25), and at that pool the 135-transient
        # point fits the default `sim` ceiling with the cost measured on the
        # fleet's slower instance (issue #876). At any pool below 8 it exceeds
        # it: the harness refuses it before billing.
        from harness import cp_klt

        plan = cp_klt.shard_plan(self.spec)
        self.assertEqual(len(plan), 45)
        self.assertTrue(all(len(s.coordinates) == 3 for s in plan))
        self.assertEqual(self.spec.timeout_s, 21600)
        self.assertEqual(self.spec.shard_timeout_s, 1800)
        self.assertEqual(cp_klt.shard_timeout_s_of(self.spec, self.spec.timeout_s), 1800)
        self.assertLess(self.spec.shard_timeout_s, 3600)
        self.assertEqual((cp_klt.DEFAULT_TRANSIENTS_PER_SHARD, cp_klt.FLEET_TRANSIENT_S), (3, 142))
        bound = cp_klt.estimate_job_timeout_s(self.spec, plan)
        self.assertEqual(bound, 3495)  # six decks of 3 x 142 s on the busiest worker, x1.25 + 300 s
        self.assertEqual(
            bound, cp_klt.estimate_job_timeout_s(self.spec, plan, workers=cp_klt.FLEET_PHYSICAL_CORES))
        self.assertLess(bound, 3600)
        for workers in range(1, cp_klt.FLEET_PHYSICAL_CORES):
            self.assertGreater(cp_klt.estimate_job_timeout_s(self.spec, plan, workers=workers), 3600)
        dumps = [n for s in plan for n in s.outputs(self.spec, "tt_27c_1.80v-")]
        self.assertEqual(dumps, cpmeasure.waveform_names(self.spec, "tt_27c_1.80v-"))
        self.assertEqual(len(dumps), 136)


class PfdCpTestbenchTests(unittest.TestCase):
    SCH = (SIM / "pfd-cp" / "testbench" / "tb_pfd_cp.sch").read_text()

    def test_instantiates_the_unchanged_dut_symbol_on_its_real_ports(self):
        self.assertIn("{design/pfd-cp/pfd_cp.sym}", self.SCH)
        labels = set(re.findall(r"lab=(\w+)\}", self.SCH))
        self.assertTrue({"VDD", "GND", "REF", "DIV", "CP"} <= labels)

    def test_clamp_positive_terminal_is_cp(self):
        m = re.search(r"vsource\.sym\} (\d+) (\d+) 0 0 \{name=VCLAMP", self.SCH)
        self.assertIsNotNone(m)
        x, y = m.group(1), m.group(2)
        # the label above the source (its positive pin) is CP
        self.assertRegex(self.SCH, rf"lab_pin\.sym\}} {x} {int(y) - 30} 0 0 \{{name=\w+ sig_type=std_logic lab=CP\}}")

    def test_no_analysis_or_forcing_cards_in_schematic(self):
        body = self.SCH.split("}\nG {}", 1)[1]
        for card in (".tran", ".op", ".ic", ".nodeset", ".alter"):
            self.assertNotIn(card, body)

    def test_dut_files_are_not_touched_by_this_campaign(self):
        # the testbench reaches the block only via the symbol; no copy of the
        # block's schematic lives under sim/
        self.assertEqual(list((SIM / "pfd-cp").rglob("pfd_cp.sch")), [])

    def test_patches_cleanly(self):
        netlist = (
            "* tb\nV1 VDD GND 1.8\n.lib /p/sky130.lib.spice tt\n.GLOBAL GND\n.end\n"
        )
        m = manifest("pfd-cp")
        spec = cpmeasure.CpSpec.from_manifest(m)
        point = corners.PvtPoint(corner="fs", temp_c=125.0, supply_v=1.98)
        out = runner.patch_netlist(netlist, m, point, cp_spec=spec)
        self.assertIn(".lib /p/sky130.lib.spice fs", out)
        self.assertIn("V1 VDD GND 1.98", out)
        self.assertIn(".temp 125", out)
        self.assertIn(cpmeasure.COMPLETION_MARKER, out)


class PfdCpResolutionManifestTests(unittest.TestCase):
    def setUp(self):
        self.m = manifest("pfd-cp-resolution")
        self.spec = cpmeasure.CpSpec.from_manifest(self.m)

    def test_is_one_nominal_point_with_a_finer_diagnostic(self):
        pts = corners.build_matrix(self.m, VALID)
        self.assertEqual(len(pts), 1)
        self.assertEqual((pts[0].corner, pts[0].temp_c, round(pts[0].supply_v, 2)), ("tt", 27.0, 1.8))
        d = self.spec.diagnostic
        self.assertAlmostEqual(d.dump_step_s, 2.5e-12)
        self.assertAlmostEqual(d.max_step_s, 2.5e-12)
        self.assertEqual([round(o * 1e9, 6) for o in sorted(d.phase_offsets_s)], [-0.1, 0.0, 0.1])

    def test_shares_the_main_campaign_testbench_and_stimulus(self):
        main = manifest("pfd-cp")
        self.assertEqual((SIM / "pfd-cp-resolution" / "testbench" / self.m["schematic"]).resolve(),
                         (SIM / "pfd-cp" / "testbench" / "tb_pfd_cp.sch").resolve())
        self.assertEqual(self.m["cp"]["frequency_hz"], main["cp"]["frequency_hz"])
        self.assertEqual(self.m["cp"]["dump_step_s"], main["cp"]["dump_step_s"])

    def test_cites_no_spec_row_and_says_why(self):
        self.assertEqual(self.m["spec_rows"], [])
        self.assertTrue(self.m["spec_rows_note"])

    def test_reruns_never_share_a_deck_with_a_main_grid_transient(self):
        # Issue #870: on the local route the re-runs are the unit's one
        # further deck, on the batch route a shard deck of their own. Neither
        # deck holds a main-grid transient, together the decks promise every
        # dump exactly once under its unchanged name, and the re-run control
        # block is the same text on both routes.
        from harness import cp_klt

        netlist = "* tb\nV1 VDD GND 1.8\n.lib /p/sky130.lib.spice tt\n.GLOBAL GND\n.end\n"
        point = corners.build_matrix(self.m, VALID)[0]
        with tempfile.TemporaryDirectory() as tmp:
            unit = runner.prepare_point(self.m, netlist, point, Path(tmp))
        prefix = point.corner_id + "-"
        (deck,) = unit.extra_decks
        self.assertEqual(deck.suffix, cpmeasure.DIAGNOSTIC_DECK_SUFFIX)
        local_decks = {unit.corner_id: unit.netlist_text, unit.corner_id + deck.suffix: deck.netlist_text}
        plan = cp_klt.shard_plan(self.spec)
        # Five main-grid coordinates at the default three per shard (#876):
        # two transient shards, then the re-runs alone.
        self.assertEqual([s.deck_suffix for s in plan], ["-s00", "-s01", "-diag"])
        batch_decks = {point.corner_id + s.deck_suffix: s.control_block(self.spec, 1.8, prefix)
                       for s in plan}
        self.assertEqual(list(batch_decks),
                         [point.corner_id + "-s00", point.corner_id + "-s01", point.corner_id + "-diag"])
        main = {cpmeasure.sweep_dump_name(vi, pj, prefix)
                for vi, pj in cpmeasure.sweep_coordinates(self.spec)}
        reruns = set(cpmeasure.diagnostic_waveform_names(self.spec, prefix))
        self.assertEqual(reruns, {f"{prefix}cpdiag_v00_p01.raw", f"{prefix}cpdiag_v00_p02.raw",
                                  f"{prefix}cpdiag_v00_p03.raw"})
        for route, decks in (("local", local_decks), ("batch", batch_decks)):
            promised = []
            for name, text in decks.items():
                dumps = [ln.split()[1] for ln in text.splitlines() if ln.startswith("wrdata ")]
                promised += dumps
                self.assertFalse(set(dumps) & main and set(dumps) & reruns, (route, name))
            self.assertEqual(promised, cpmeasure.waveform_names(self.spec, prefix), route)
        self.assertIn(batch_decks[point.corner_id + "-diag"], local_decks[point.corner_id + "-diag"])


class PfdCpSmokeManifestTests(unittest.TestCase):
    """sim/pfd-cp-smoke: the one-point batch-route smoke of issue #290 -- the
    main grid's midrail VCTRL row at the nominal point, as one deck."""

    def setUp(self):
        self.m = manifest("pfd-cp-smoke")
        self.spec = cpmeasure.CpSpec.from_manifest(self.m)
        self.main = manifest("pfd-cp")

    def test_is_one_nominal_point_as_one_deck(self):
        pts = corners.build_matrix(self.m, VALID)
        self.assertEqual(len(pts), 1)
        self.assertEqual((pts[0].corner, pts[0].temp_c, round(pts[0].supply_v, 2)), ("tt", 27.0, 1.8))
        block = cpmeasure.build_cp_control_block(self.spec, 1.8, "p-")
        self.assertEqual(block.count("\ntran "), len(self.spec.phase_offsets_s))

    def test_is_the_main_grids_midrail_vctrl_row(self):
        main = cpmeasure.CpSpec.from_manifest(self.main)
        self.assertEqual(self.spec.vctrl_fractions, (0.5,))
        self.assertEqual(self.spec.phase_offsets_s, main.phase_offsets_s)

    def test_shares_the_main_campaign_testbench_stimulus_and_window(self):
        self.assertEqual(
            (SIM / "pfd-cp-smoke" / "testbench" / self.m["schematic"]).resolve(),
            (SIM / "pfd-cp" / "testbench" / "tb_pfd_cp.sch").resolve(),
        )
        for key in (
            "frequency_hz", "duty", "rise_s", "fall_s", "first_edge_s", "settle_periods",
            "integrate_periods", "dump_step_s", "max_step_s", "op",
        ):
            self.assertEqual(self.m["cp"][key], self.main["cp"][key], key)
        self.assertIsNone(self.spec.diagnostic)

    def test_one_deck_fits_the_fleet_whole_job_ceiling(self):
        # `klt sim` bounds a one-unit job at its per-unit timeout plus 120 s,
        # and the fleet kills the job at the ceiling; the main grid's own
        # whole-point local timeout (21600 s for 9 x 15 transients) exceeds
        # the smoke's 15-transient budget, while its per-shard batch budget
        # (`shard_timeout_s` = 1800 s) fits below it.
        ceiling_s = executor.BATCH_IMAGE_PROFILE_CEILING_S["sim"]
        self.assertLessEqual(self.spec.timeout_s + 120, ceiling_s)
        self.assertGreater(self.main["cp"]["timeout_s"], self.spec.timeout_s)
        self.assertLess(self.main["cp"]["shard_timeout_s"], self.spec.timeout_s)
        self.assertLessEqual(self.main["cp"]["shard_timeout_s"] + 120, ceiling_s)

    def test_cites_no_spec_row_and_says_why(self):
        self.assertEqual(self.m["spec_rows"], [])
        self.assertTrue(self.m["spec_rows_note"])
        self.assertIn("not a characterization", self.m["claim"])

    def test_patches_cleanly_and_declares_one_dump_per_coordinate(self):
        netlist = "* tb\nV1 VDD GND 1.8\n.lib /p/sky130.lib.spice tt\n.GLOBAL GND\n.end\n"
        point = corners.build_matrix(self.m, VALID)[0]
        out = runner.patch_netlist(netlist, self.m, point, cp_spec=self.spec)
        self.assertIn(".lib /p/sky130.lib.spice tt", out)
        self.assertIn("V1 VDD GND 1.8", out)
        self.assertIn(".temp 27", out)
        self.assertIn(cpmeasure.COMPLETION_MARKER, out)
        self.assertEqual(len(cpmeasure.waveform_names(self.spec, point.corner_id + "-")), 1 + 15)


if __name__ == "__main__":
    unittest.main()
