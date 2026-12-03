#!/usr/bin/env python3
"""Façade and layering guard for the `sim/harness/measure*.py` split (#640).

The measurement layer is three sibling modules: `measure_spec.py` (manifest
schema, SPICE literals, formatters, the ngspice `.control` stimulus),
`measure_waveform.py` (pure `wrdata` parsing and waveform primitives) and
`measure.py` itself (trace-level reduction, grading, aggregation).
`measure.py` stays the public compatibility façade: every name that lived
there before the split is still importable from it, and is the *same object*
its sibling defines -- so `except measure.MeasureError` still catches what the
lower layers raise.

These tests pin that contract and the strict `measure_spec` ->
`measure_waveform` -> `measure` dependency DAG it rests on, so neither can
regress silently.

    python3 -m unittest discover -s sim/tests -p 'test_measure_split.py'
"""

from __future__ import annotations

import ast
import subprocess
import sys
import unittest
from pathlib import Path

SIM_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SIM_DIR))

from harness import measure, measure_spec, measure_waveform  # noqa: E402

HARNESS_DIR = SIM_DIR / "harness"
SIBLINGS = (measure_spec, measure_waveform)


def _short(module) -> str:
    return module.__name__.rsplit(".", 1)[-1]


def _source_path(module) -> Path:
    return HARNESS_DIR / f"{_short(module)}.py"


def _defined_names(module, *, include_private: bool = False) -> set:
    """Names defined at module scope, optionally including private names."""
    names = set()
    for node in ast.parse(_source_path(module).read_text()).body:
        if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
            names.add(node.name)
        elif isinstance(node, ast.Assign):
            names.update(t.id for t in node.targets if isinstance(t, ast.Name))
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            names.add(node.target.id)
    prefix = "__" if include_private else "_"
    return {n for n in names if not n.startswith(prefix)}


def _relative_imports(module) -> dict:
    """`{sibling module: {imported name, ...}}` for `from .x import y, z`."""
    found = {}
    for node in ast.parse(_source_path(module).read_text()).body:
        if isinstance(node, ast.ImportFrom) and node.level == 1:
            found[node.module] = {alias.name for alias in node.names}
    return found


class FacadeReexportTests(unittest.TestCase):
    def test_every_public_sibling_name_is_reexported_as_the_same_object(self):
        for mod in SIBLINGS:
            public = _defined_names(mod)
            self.assertTrue(public, f"{mod.__name__} defines no public names?")
            for name in sorted(public):
                with self.subTest(module=mod.__name__, name=name):
                    self.assertTrue(hasattr(measure, name))
                    self.assertIs(getattr(measure, name), getattr(mod, name))

    def test_private_fmt_sweep_v_stays_bound_for_report_py(self):
        # `sim/harness/report.py` renders per-point sweep labels through
        # `measure_mod._fmt_sweep_v`; the split must keep that name bound.
        self.assertIs(measure._fmt_sweep_v, measure_spec._fmt_sweep_v)
        self.assertEqual(measure._fmt_sweep_v(0.865), "0.865")
        self.assertEqual(measure._fmt_sweep_v(1.23456), "1.2346")

    def test_reduction_layer_keeps_its_own_results(self):
        for name in ("Measurement", "QuadResult", "RippleResult"):
            self.assertEqual("harness.measure", getattr(measure, name).__module__)


class FacadeExceptionIdentityTests(unittest.TestCase):
    def test_measure_error_is_one_class_across_all_three_layers(self):
        self.assertIs(measure.MeasureError, measure_spec.MeasureError)
        self.assertIs(measure.MeasureError, measure_waveform.MeasureError)
        self.assertTrue(issubclass(measure.MeasureError, ValueError))

    def test_facade_name_catches_a_waveform_layer_refusal(self):
        # What `runner.py` relies on: an unusable dump, refused inside the
        # waveform layer, is caught by the façade's `MeasureError`.
        with self.assertRaises(measure.MeasureError):
            measure.parse_wrdata("")
        with self.assertRaises(measure.MeasureError):
            measure.parse_wrdata_columns("1 2\n", n_vectors=2)
        with self.assertRaises(measure.MeasureError):
            measure.parse_spice_time("50x")


class LayeringTests(unittest.TestCase):
    """The split's point: a strict `measure_spec` -> `measure_waveform` ->
    `measure` DAG, so a lower layer never drags the reduction layer in."""

    def test_spec_layer_imports_nothing_from_the_package(self):
        self.assertEqual({}, _relative_imports(measure_spec))

    def test_waveform_layer_depends_only_on_error_and_lockspec(self):
        self.assertEqual(
            {"measure_spec": {"MeasureError", "LockSpec"}},
            _relative_imports(measure_waveform),
        )

    def test_reduction_layer_consumes_both_lower_layers(self):
        self.assertEqual(
            {"measure_spec", "measure_waveform"}, set(_relative_imports(measure))
        )

    def test_waveform_layer_imports_without_the_reduction_layer(self):
        proc = subprocess.run(
            [
                sys.executable,
                "-c",
                "import sys, harness.measure_waveform; "
                "sys.exit('harness.measure' in sys.modules)",
            ],
            cwd=SIM_DIR,
            capture_output=True,
            text=True,
            timeout=120,
        )
        self.assertEqual(0, proc.returncode, proc.stderr)


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
