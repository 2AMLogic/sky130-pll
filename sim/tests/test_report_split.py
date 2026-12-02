#!/usr/bin/env python3
"""Façade and layering guard for the `sim/harness/report*.py` split (#656).

The record renderer is four sibling modules: `report_measure.py` (transient
`measure`-block criteria and tables), `report_ac.py` (AC loop response) and
`report_cp.py` (charge-pump sweep) are the domain renderers, and `report.py`
is the public compatibility façade and orchestrator over them (`render` /
`render_mc`, the provenance and digest helpers, the shared header/footer).
Every helper that lived in `report.py` before the split is still importable
from it, and is the *same object* its sibling defines -- so the
`report._accuracy_line` call in `test_measure_spec.py` and the
`report._render_sweep_tables` pointer in `records_guard.py` keep working.

These tests pin that contract and the one-way dependency it rests on: each
domain renderer imports only its own domain's reducer, never `report` and
never another renderer, and the transient renderer -- whose inputs are all
already-reduced results -- pulls in no reduction layer at all.

    python3 -m unittest discover -s sim/tests -p 'test_report_split.py'
"""

from __future__ import annotations

import ast
import subprocess
import sys
import unittest
from pathlib import Path

SIM_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SIM_DIR))

from harness import report, report_ac, report_cp, report_measure  # noqa: E402

HARNESS_DIR = SIM_DIR / "harness"
RENDERERS = (report_measure, report_ac, report_cp)

#: The partition #656 names: every helper `report.py` rendered with before
#: the split, and the one renderer that owns it now.
SPLIT = {
    "report_measure": {
        "_accuracy_line",
        "_render_measurement_criteria",
        "_format_transition",
        "_render_measured_points_table",
        "_render_mc_trials_table",
        "_render_ripple_table",
        "_render_sweep_tables",
        "_render_quadrature_tables",
    },
    "report_ac": {"_render_ac_criteria", "_render_ac_tables", "_render_ac_extremes"},
    "report_cp": {
        "_SI_PREFIXES",
        "_si",
        "_cell",
        "_render_cp_criteria",
        "_cp_sweeps",
        "_window_text",
        "_render_cp_tables",
    },
}

#: What stays in the façade: the digest pair `test_digest_helpers.py`
#: allowlists by file name, the provenance helpers narrow consumers
#: (`fmax_report.py`, `locktiming_cli.py`, `sim/power/mint.py`) import
#: `report` for, and the orchestrators and header/footer they share.
CORE = (
    "sha256_bytes",
    "sha256_file",
    "git_info",
    "make_record_id",
    "spec_rows_from_manifest",
    "_render_header",
    "_render_footer",
    "render",
    "render_mc",
)


def _short(module) -> str:
    return module.__name__.rsplit(".", 1)[-1]


def _source_path(module) -> Path:
    return HARNESS_DIR / f"{_short(module)}.py"


def _defined_names(module) -> set:
    """Every top-level name `module` *defines* (not what it imports), private
    names included -- the renderers' helpers are all `_`-prefixed."""
    names = set()
    for node in ast.parse(_source_path(module).read_text()).body:
        if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
            names.add(node.name)
        elif isinstance(node, ast.Assign):
            names.update(t.id for t in node.targets if isinstance(t, ast.Name))
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            names.add(node.target.id)
    return {n for n in names if not n.startswith("__")}


def _relative_imports(module) -> dict:
    """`{sibling module: {imported name, ...}}` for `from .x import y, z`."""
    found = {}
    for node in ast.parse(_source_path(module).read_text()).body:
        if isinstance(node, ast.ImportFrom) and node.level == 1:
            found[node.module] = {alias.name for alias in node.names}
    return found


class FacadeReexportTests(unittest.TestCase):
    def test_every_helper_a_renderer_defines_is_reexported_as_the_same_object(self):
        for mod in RENDERERS:
            defined = _defined_names(mod)
            self.assertTrue(defined, f"{mod.__name__} defines no names?")
            for name in sorted(defined):
                with self.subTest(module=mod.__name__, name=name):
                    self.assertTrue(hasattr(report, name))
                    self.assertIs(getattr(report, name), getattr(mod, name))

    def test_each_helper_the_split_names_lives_in_exactly_one_renderer(self):
        for short, helpers in SPLIT.items():
            defined = {_short(m): _defined_names(m) for m in RENDERERS}
            for name in sorted(helpers):
                with self.subTest(helper=name):
                    self.assertEqual({short}, {m for m, names in defined.items() if name in names})

    def test_core_stays_in_the_facade(self):
        for name in CORE:
            with self.subTest(name=name):
                self.assertEqual("harness.report", getattr(report, name).__module__)
                for mod in RENDERERS:
                    self.assertFalse(hasattr(mod, name), f"{mod.__name__} also defines {name}")


class LayeringTests(unittest.TestCase):
    """The split's point: one-way dependencies, so a domain renderer never
    drags in the orchestrator, another renderer, or (for the transient one)
    any reduction layer at all."""

    def test_transient_renderer_imports_only_the_measure_spec_formatters(self):
        self.assertEqual(
            {"measure_spec": {"COMPLETION_MARKER", "_fmt_sweep_v", "format_hz", "format_s", "format_v"}},
            _relative_imports(report_measure),
        )

    def test_ac_renderer_imports_only_acmeasure_and_the_hz_formatter(self):
        self.assertEqual(
            {"acmeasure": {"COMPLETION_MARKER", "format_deg"}, "measure_spec": {"format_hz"}},
            _relative_imports(report_ac),
        )

    def test_cp_renderer_imports_only_cpmeasure(self):
        self.assertEqual(
            {"cpmeasure": {"COMPLETION_MARKER", "CpSweepResult"}},
            _relative_imports(report_cp),
        )

    def test_no_renderer_imports_the_facade_the_reduction_layer_or_a_sibling(self):
        forbidden = {"report", "measure", "report_measure", "report_ac", "report_cp"}
        for mod in RENDERERS:
            imports = _relative_imports(mod)
            with self.subTest(module=mod.__name__):
                self.assertEqual(set(), forbidden & set(imports), sorted(imports))

    def test_transient_renderer_pulls_in_no_reduction_layer(self):
        # Before the split, `import harness.report` loaded `measure`,
        # `acmeasure` and `cpmeasure` even for a caller that only wanted
        # `sha256_file` / `git_info`. The transient renderer needs none of
        # them: it only formats results the reducers already produced.
        proc = subprocess.run(
            [
                sys.executable,
                "-c",
                "import sys, harness.report_measure; "
                "print('\\n'.join(sorted(m for m in sys.modules if m.startswith('harness.'))))",
            ],
            cwd=SIM_DIR,
            capture_output=True,
            text=True,
            timeout=120,
        )
        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertEqual(
            ["harness.measure_spec", "harness.report_measure"],
            proc.stdout.split(),
        )

    def test_facade_takes_the_completion_marker_from_the_schema_layer(self):
        # `render_mc` echoes `COMPLETION_MARKER`; since #656 `report.py`
        # reaches it through `measure_spec`, not through `measure`.
        imports = _relative_imports(report)
        self.assertIn("measure_spec", imports)
        self.assertNotIn("measure", imports)
        self.assertEqual({"COMPLETION_MARKER"}, imports["measure_spec"])


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
