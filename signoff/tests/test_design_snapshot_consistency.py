#!/usr/bin/env python3
"""Unit tests for signoff/design-snapshot-consistency.py (PDK-free, xschem-free)."""

import contextlib
import io
import pathlib
import shutil
import sys
import tempfile
import unittest

_HERE = pathlib.Path(__file__).resolve().parent
_ROOT = _HERE.parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from scripts.test_support import load_module  # noqa: E402

dsc = load_module(
    "design_snapshot_consistency",
    _ROOT / "signoff" / "design-snapshot-consistency.py",
    register=False,
)

STANDALONE = """\
** sch_path: /a/b/design/loop-filter/loop_filter.sch
**.subckt loop_filter CP GND VCTRL
*.ipin CP
XR1 Z1 CP GND sky130_fd_pr__res_xhigh_po W=1 L=2.53 mult=1 m=1
XC1 Z1 GND sky130_fd_pr__cap_mim_m3_1 W=322 L=322
+ MF=1 m=1
**.ends
.end
"""

TOP = """\
** sch_path: /x/design/top/top.sch
**.subckt top VDD GND
**.ends

* expanding   symbol:  design/loop-filter/loop_filter.sym # of pins=3
** sch_path: /other/worktree/design/loop-filter/loop_filter.sch
.subckt loop_filter CP GND VCTRL
*.ipin CP
XR1 Z1 CP GND sky130_fd_pr__res_xhigh_po W=1.0 L=2.53 mult=1 m=1
XC1   Z1 GND sky130_fd_pr__cap_mim_m3_1  W=322 L=322 MF=1
+ m=1
.ends
.end
"""


def run(top=TOP, standalone=STANDALONE):
    return dsc.check(top, {"loop_filter": standalone})


class TestConsistency(unittest.TestCase):
    def test_agreeing_copies_pass_despite_paths_and_formatting(self):
        self.assertEqual(run(), [])

    def test_stale_capacitor_size_fails_with_block_and_device(self):
        stale = TOP.replace("W=322 L=322", "W=163 L=163")
        diags = run(top=stale)
        self.assertTrue(any("loop_filter/XC1: parameter w" in d for d in diags), diags)
        self.assertTrue(any("loop_filter/XC1: parameter l" in d for d in diags), diags)

    def test_stale_value_in_standalone_only_fails(self):
        diags = run(standalone=STANDALONE.replace("L=2.53", "L=10.3"))
        self.assertTrue(any("loop_filter/XR1: parameter l" in d for d in diags), diags)

    def test_connection_change_fails(self):
        diags = run(top=TOP.replace("XC1   Z1 GND", "XC1   Z1 CP"))
        self.assertTrue(any("loop_filter/XC1: connections" in d for d in diags), diags)

    def test_model_change_fails(self):
        diags = run(top=TOP.replace("res_xhigh_po", "res_high_po"))
        self.assertTrue(any("loop_filter/XR1: connections/model" in d for d in diags), diags)

    def test_pin_order_change_fails(self):
        diags = run(top=TOP.replace("loop_filter CP GND VCTRL", "loop_filter GND CP VCTRL"))
        self.assertTrue(any("pin list differs" in d for d in diags), diags)

    def test_missing_embedded_definition_fails(self):
        top = TOP.split("* expanding")[0]
        diags = run(top=top)
        self.assertTrue(any("loop_filter: no embedded definition" in d for d in diags), diags)

    def test_duplicate_embedded_definition_fails(self):
        block = TOP.split("* expanding")[1]
        diags = run(top=TOP + "* expanding" + block)
        self.assertTrue(any("duplicate embedded definitions" in d for d in diags), diags)

    def test_missing_device_fails(self):
        top = "\n".join(l for l in TOP.splitlines() if not l.startswith("XR1")) + "\n"
        diags = run(top=top)
        self.assertTrue(any("loop_filter/XR1" in d and "missing from top" in d for d in diags), diags)

    def test_unclosed_subckt_fails(self):
        diags = run(top=TOP.replace("\n.ends\n.end", "\n.end"))
        self.assertTrue(any("never closed" in d for d in diags), diags)


class TestCommittedSnapshots(unittest.TestCase):
    def test_iq_feedback_and_buffer_connections(self):
        text = (_ROOT / "design/top/netlist/top_iq.spice").read_text()
        definitions, errors = dsc.parse_definitions(text)
        self.assertEqual(errors, [])
        top, = definitions["top_iq"]
        devices = {name: nodes for name, (nodes, _) in top["devices"].items()}
        self.assertEqual(devices["XXVCO"], ("VDD", "GND", "VCTRL", "VCOCLK", "vco_ring5"))
        self.assertEqual(devices["XXIQ"], ("VDD", "GND", "VCOCLK", "RESETB", "I", "Q", "divider_iq"))
        self.assertEqual(devices["XXDIV"], ("VDD", "GND", "I", "RESETB", "NSEL0", "NSEL1",
                                            "NSEL2", "NSEL3", "NSEL4", "NSEL5", "FBCLK", "divider_intN"))
        self.assertEqual(devices["XXPFDCP"], ("VDD", "GND", "REF", "FBCLK", "CP", "pfd_cp"))
        self.assertEqual(devices["XXBUF"], ("VDD", "GND", "I", "CLK", "clk_buf"))
        self.assertEqual(devices["XXBUF90"], ("VDD", "GND", "Q", "CLK90", "clk_buf"))

    def test_repo_snapshots_agree(self):
        self.assertEqual(dsc.main(["--repo-root", str(_ROOT)]), 0)


class TestSnapshotGate(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = pathlib.Path(directory.name)
        for source in (_ROOT / "design").glob("*/netlist/*.spice"):
            target = self.root / source.relative_to(_ROOT)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)

    def change(self, path, old, new):
        snapshot = self.root / path
        text = snapshot.read_text()
        self.assertIn(old, text)
        snapshot.write_text(text.replace(old, new))

    def gate_failure(self):
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr), contextlib.redirect_stdout(io.StringIO()):
            status = dsc.main(["--repo-root", str(self.root)])
        self.assertEqual(status, 1, stderr.getvalue())
        return stderr.getvalue()

    def test_shared_block_drift_in_iq_parent_fails(self):
        parent = "design/top/netlist/top_iq.spice"
        self.change(parent, "W=24 nf=1", "W=25 nf=1")
        self.assertIn(f"{parent}: clk_buf/XMB2_P: parameter w", self.gate_failure())

    def test_iq_divider_standalone_drift_fails(self):
        self.change("design/divider-iq/netlist/divider_iq.spice",
                    "sky130_fd_sc_hd__dfrtp_2", "sky130_fd_sc_hd__dfrtp_1")
        self.assertIn("design/top/netlist/top_iq.spice: divider_iq/XFI: connections/model",
                      self.gate_failure())

    def test_missing_iq_divider_definition_fails(self):
        parent = "design/top/netlist/top_iq.spice"
        self.change(parent, ".subckt divider_iq ", ".subckt missing_divider_iq ")
        self.assertIn(f"{parent}: divider_iq: no embedded definition", self.gate_failure())

    def test_same_shared_child_is_checked_in_both_parents(self):
        self.change("design/clk-buf/netlist/clk_buf.spice", "W=24 nf=1", "W=25 nf=1")
        diagnostics = self.gate_failure()
        for parent in ("top", "top_iq"):
            self.assertIn(f"design/top/netlist/{parent}.spice: clk_buf/XMB2_P: parameter w",
                          diagnostics)

    def test_missing_iq_parent_fails(self):
        parent = "design/top/netlist/top_iq.spice"
        (self.root / parent).unlink()
        self.assertIn(parent, self.gate_failure())


if __name__ == "__main__":
    unittest.main()
