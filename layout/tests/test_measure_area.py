"""Tests for layout/bin/gds_area.py and measure_area.py (issue #856).

Fixtures are GDSII streams built here, so the expected areas are known by
construction. Standard library only: nothing here may skip for a missing
module.
"""

from __future__ import annotations

import json
import struct
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "layout" / "bin"))

import gds_area  # noqa: E402
import measure_area  # noqa: E402


def rec(rtype: int, dtype: int, payload: bytes = b"") -> bytes:
    if len(payload) % 2:
        payload += b"\0"
    return struct.pack(">HBB", 4 + len(payload), rtype, dtype) + payload


def i2(rtype: int, *values: int) -> bytes:
    return rec(rtype, 2, struct.pack(f">{len(values)}h", *values))


def i4(rtype: int, *values: int) -> bytes:
    return rec(rtype, 3, struct.pack(f">{len(values)}i", *values))


def real8(value: float) -> bytes:
    if value == 0:
        return b"\0" * 8
    exponent = 64
    while value >= 1:
        value, exponent = value / 16, exponent + 1
    while value < 1 / 16:
        value, exponent = value * 16, exponent - 1
    return bytes([exponent]) + int(value * (1 << 56)).to_bytes(7, "big")


def rect(x0, y0, x1, y1, layer=68, datatype=20) -> bytes:
    xy = (x0, y0, x1, y0, x1, y1, x0, y1, x0, y0)
    return rec(0x08, 0) + i2(0x0D, layer) + i2(0x0E, datatype) + i4(0x10, *xy) + rec(0x11, 0)


def sref(name: str, x: int, y: int, angle: float | None = None, mirror=False) -> bytes:
    out = rec(0x0A, 0) + rec(0x12, 6, name.encode())
    if mirror or angle is not None:
        out += rec(0x1A, 1, struct.pack(">H", 0x8000 if mirror else 0))
    if angle is not None:
        out += rec(0x1C, 5, real8(angle))
    return out + i4(0x10, x, y) + rec(0x11, 0)


def library(cells: dict[str, bytes]) -> bytes:
    out = i2(0x00, 600) + rec(0x03, 5, real8(1e-3) + real8(1e-9))
    for name, body in cells.items():
        out += i2(0x05, *[0] * 12) + rec(0x06, 6, name.encode()) + body + rec(0x07, 0)
    return out + rec(0x04, 0)


STDCELL = "x__sky130_fd_sc_hd__inv_1"


def fixture(extra_top: bytes = b"", extra_divider: bytes = b"") -> bytes:
    """A pll_top with known areas (1 dbu = 1 nm).

    Each block holds two instances. The divider's are standard cells: a
    2 x 1 um outline with a well overhanging to 3 x 1.5 um. The others' are
    1 x 3 um devices.
    """
    cells = {
        STDCELL: rect(0, 0, 2000, 1000, 81, 4) + rect(-500, -250, 2500, 1250, 64, 20),
        "dev": rect(0, 0, 1000, 3000),
    }
    for block in measure_area.BLOCKS:
        child = STDCELL if block == "divider_intN" else "dev"
        body = sref(child, 0, 0) + sref(child, 5000, 0)
        if block == "divider_intN":
            body += extra_divider
        cells[measure_area.block_cell(block)] = body
    cells["pll_top"] = (
        b"".join(
            sref(measure_area.block_cell(b), 0, 10000 * n)
            for n, b in enumerate(measure_area.BLOCKS)
        )
        + extra_top
    )
    return library(cells)


class FixtureAreaTests(unittest.TestCase):
    def test_known_areas(self):
        blocks = measure_area.measure_stream(fixture(), "placed only")["blocks"]
        divider = blocks["divider_intN"]
        # x -0.5..7.5 um, y -0.25..1.25 um
        self.assertEqual(divider["bbox_area_um2"], 12.0)
        self.assertEqual(divider["cell_area_um2"], 4.0)  # two 2 x 1 outlines
        self.assertEqual(blocks["vco_ring5"]["bbox_area_um2"], 18.0)  # 6 x 3
        self.assertEqual(blocks["vco_ring5"]["cell_area_um2"], 6.0)
        self.assertEqual(blocks["pll_top"]["cell_area_um2"], 4 * 6.0 + 4.0)
        self.assertEqual(blocks["pll_top"]["instances"], 10)

    def test_far_away_shape_changes_the_bbox_figure_only(self):
        base = measure_area.measure_stream(fixture(), "placed only")["blocks"]
        far = rect(100_000, 100_000, 100_100, 100_100)
        moved = measure_area.measure_stream(fixture(extra_divider=far), "placed only")["blocks"]
        self.assertGreater(
            moved["divider_intN"]["bbox_area_um2"], base["divider_intN"]["bbox_area_um2"]
        )
        self.assertGreater(moved["pll_top"]["bbox_area_um2"], base["pll_top"]["bbox_area_um2"])
        self.assertEqual(
            moved["divider_intN"]["cell_area_um2"], base["divider_intN"]["cell_area_um2"]
        )

    def test_rotation_mirror_path_and_text(self):
        path = (
            rec(0x09, 0) + i2(0x0D, 68) + i2(0x0E, 20) + i2(0x21, 2) + i4(0x0F, 200)
            + i4(0x10, 0, 0, 1000, 0) + rec(0x11, 0)
        )
        label = rec(0x0C, 0) + i2(0x0D, 68) + i2(0x16, 5) + i4(0x10, 9000, 9000) + rec(0x19, 6, b"A") + rec(0x11, 0)
        lib = gds_area.read(
            library(
                {
                    "leaf": rect(0, 0, 300, 100),
                    "path": path + label,
                    "turned": sref("leaf", 0, 0, angle=90.0),
                    "flipped": sref("leaf", 10, 10, mirror=True),
                }
            )
        )
        self.assertEqual(lib.bbox("path"), (-100, -100, 1100, 100))
        self.assertEqual(lib.bbox("turned"), (-100, 0, 0, 300))
        self.assertEqual(lib.bbox("flipped"), (10, -90, 310, 10))

    def test_non_orthogonal_reference_is_refused(self):
        data = library({"leaf": rect(0, 0, 1, 1), "top": sref("leaf", 0, 0, angle=45.0)})
        with self.assertRaises(gds_area.GdsError):
            gds_area.read(data)

    def test_recursive_hierarchy_is_refused(self):
        data = library(
            {
                "a": rect(0, 0, 1, 1) + sref("b", 0, 0),
                "b": rect(0, 0, 9, 9) + sref("a", 0, 0),
            }
        )
        lib = gds_area.read(data)
        with self.assertRaisesRegex(gds_area.GdsError, "recursive hierarchy"):
            lib.bbox("a")

class CommittedRecordTests(unittest.TestCase):
    """The committed record still says what its committed streams measure."""

    def setUp(self):
        reports = REPO_ROOT / "layout" / "area" / "reports"
        latest = (reports / "LATEST").read_text().strip()
        self.result = json.loads((reports / latest / "area.json").read_text())
        self.record = (reports / latest / "record.md").read_text()

    def test_record_is_the_rendering_of_its_json(self):
        self.assertEqual(
            self.record,
            measure_area.render_record(self.result["record_id"], self.result),
        )

    def test_placed_column_reproduces_from_the_committed_gds(self):
        placed = self.result["streams"][0]
        self.assertEqual(placed["state"], "placed only")
        again = measure_area.measure_stream((REPO_ROOT / placed["source"]).read_bytes(), placed["state"])
        self.assertEqual(again["sha256"], placed["sha256"])
        self.assertEqual(again["blocks"], placed["blocks"])

    def test_divider_bbox_agrees_with_the_compose_response(self):
        placed = self.result["streams"][0]
        response = json.loads(
            (REPO_ROOT / placed["source"]).with_name("compose.divider_intN.response.json").read_text()
        )
        self.assertTrue(measure_area.bbox_matches(placed["blocks"]["divider_intN"], response))


if __name__ == "__main__":
    unittest.main()
