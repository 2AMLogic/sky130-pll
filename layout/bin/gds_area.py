"""Read just enough of a GDSII stream to measure layout areas (issue #856).

Standard library only, on purpose: `npm run test` runs in CI before any
`klayout` install, so a reader that imported it would be silently untested
there. The subset handled is what the committed layout streams use --
BOUNDARY, BOX, PATH, SREF, AREF -- with orthogonal (multiple of 90 degree),
unit-magnification placements. Anything outside that subset raises rather
than returning an approximate number. TEXT elements are labels, not drawn
geometry, and are ignored.

All coordinates are database units (integers).
"""

from __future__ import annotations

import math
import struct
from dataclasses import dataclass, field

# Record types.
HEADER, UNITS, ENDLIB, BGNSTR, STRNAME, ENDSTR = 0x00, 0x03, 0x04, 0x05, 0x06, 0x07
BOUNDARY, PATH, SREF, AREF, TEXT, LAYER, DATATYPE = 0x08, 0x09, 0x0A, 0x0B, 0x0C, 0x0D, 0x0E
WIDTH, XY, ENDEL, SNAME, COLROW, NODE = 0x0F, 0x10, 0x11, 0x12, 0x13, 0x15
STRANS, MAG, ANGLE, PATHTYPE, BOX, BOXTYPE = 0x1A, 0x1B, 0x1C, 0x21, 0x2D, 0x2E
BGNEXTN, ENDEXTN = 0x30, 0x31

Box = tuple[int, int, int, int]  # x0, y0, x1, y1


class GdsError(ValueError):
    pass


@dataclass
class Ref:
    cell: str
    mirror: bool
    quarter_turns: int
    origins: list[tuple[int, int]]

    def place(self, box: Box, origin: tuple[int, int]) -> Box:
        """`box` in child coordinates, as seen from the parent."""
        points = []
        for x, y in ((box[0], box[1]), (box[2], box[3])):
            if self.mirror:  # reflect about the x axis, then rotate
                y = -y
            for _ in range(self.quarter_turns):
                x, y = -y, x
            points.append((x + origin[0], y + origin[1]))
        return _bbox_of(points)


@dataclass
class Cell:
    name: str
    shapes: list[tuple[int, int, Box]] = field(default_factory=list)  # layer, datatype, bbox
    refs: list[Ref] = field(default_factory=list)


@dataclass
class Library:
    dbu_um: float
    cells: dict[str, Cell]
    _cache: dict = field(default_factory=dict)
    _visiting: set = field(default_factory=set)

    def cell(self, name: str) -> Cell:
        if name not in self.cells:
            raise GdsError(f"no cell named {name!r} in this stream")
        return self.cells[name]

    def bbox(self, name: str, layer: tuple[int, int] | None = None) -> Box | None:
        """Bounding box of `name`'s drawn geometry, hierarchy included.

        With `layer`, only shapes on that (layer, datatype). `None` if the
        cell draws nothing that qualifies.
        """
        key = (name, layer)
        if key in self._visiting:
            raise GdsError(f"recursive hierarchy through cell {name!r}")
        if key not in self._cache:
            self._visiting.add(key)
            cell = self.cell(name)
            boxes = [b for l, d, b in cell.shapes if layer is None or (l, d) == layer]
            for ref in cell.refs:
                child = self.bbox(ref.cell, layer)
                if child is not None:
                    boxes.extend(ref.place(child, o) for o in ref.origins)
            self._cache[key] = _union(boxes)
            self._visiting.discard(key)
        return self._cache[key]


def _bbox_of(points) -> Box:
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    return (min(xs), min(ys), max(xs), max(ys))


def _union(boxes: list[Box]) -> Box | None:
    if not boxes:
        return None
    return (
        min(b[0] for b in boxes),
        min(b[1] for b in boxes),
        max(b[2] for b in boxes),
        max(b[3] for b in boxes),
    )


def _records(data: bytes):
    pos = 0
    while pos + 4 <= len(data):
        length, rtype, _ = struct.unpack_from(">HBB", data, pos)
        if length < 4 or pos + length > len(data):
            raise GdsError(f"bad record length {length} at byte {pos}")
        yield rtype, data[pos + 4 : pos + length]
        if rtype == ENDLIB:
            return
        pos += length
    raise GdsError("stream ends before ENDLIB")


def _ints(payload: bytes, code: str = "i") -> list[int]:
    size = struct.calcsize(code)
    return list(struct.unpack(f">{len(payload) // size}{code}", payload))


def _real8(payload: bytes) -> float:
    """GDSII 8-byte real: sign bit, excess-64 base-16 exponent, 56-bit mantissa."""
    first = payload[0]
    mantissa = int.from_bytes(payload[1:8], "big") / float(1 << 56)
    value = mantissa * 16.0 ** ((first & 0x7F) - 64)
    return -value if first & 0x80 else value


def _path_box(points, width: int, pathtype: int, bgn: int, end: int) -> Box:
    if width < 0:
        raise GdsError("absolute (negative) PATH width is not supported")
    half = width / 2
    if pathtype == 0:
        bgn = end = 0
    elif pathtype in (1, 2):
        bgn = end = half
    elif pathtype != 4:
        raise GdsError(f"unsupported PATHTYPE {pathtype}")
    corners = []
    last = len(points) - 2
    for i, ((ax, ay), (bx, by)) in enumerate(zip(points, points[1:])):
        length = math.hypot(bx - ax, by - ay)
        if not length:
            continue
        ux, uy = (bx - ax) / length, (by - ay) / length
        head = bgn if i == 0 else 0
        tail = end if i == last else 0
        for px, py in ((ax - ux * head, ay - uy * head), (bx + ux * tail, by + uy * tail)):
            corners.append((px - uy * half, py + ux * half))
            corners.append((px + uy * half, py - ux * half))
    if not corners:
        raise GdsError("PATH with no segment of non-zero length")
    x0, y0, x1, y1 = _bbox_of(corners)
    return (math.floor(x0), math.floor(y0), math.ceil(x1), math.ceil(y1))


def read(data: bytes) -> Library:
    """Parse a GDSII stream into a `Library`."""
    cells: dict[str, Cell] = {}
    dbu_um = None
    cell: Cell | None = None
    element: int | None = None
    attrs: dict = {}
    for rtype, payload in _records(data):
        if rtype == UNITS:
            dbu_um = _real8(payload[8:16]) * 1e6
        elif rtype == STRNAME:
            name = payload.rstrip(b"\0").decode("ascii")
            if name in cells:
                raise GdsError(f"cell {name!r} is defined twice")
            cell = cells[name] = Cell(name)
        elif rtype in (BOUNDARY, PATH, SREF, AREF, TEXT, BOX, NODE):
            element, attrs = rtype, {}
        elif rtype == LAYER:
            attrs["layer"] = _ints(payload, "h")[0]
        elif rtype in (DATATYPE, BOXTYPE):
            attrs["datatype"] = _ints(payload, "h")[0]
        elif rtype == PATHTYPE:
            attrs["pathtype"] = _ints(payload, "h")[0]
        elif rtype == WIDTH:
            attrs["width"] = _ints(payload)[0]
        elif rtype == BGNEXTN:
            attrs["bgn"] = _ints(payload)[0]
        elif rtype == ENDEXTN:
            attrs["end"] = _ints(payload)[0]
        elif rtype == XY:
            values = _ints(payload)
            attrs["xy"] = list(zip(values[::2], values[1::2]))
        elif rtype == SNAME:
            attrs["sname"] = payload.rstrip(b"\0").decode("ascii")
        elif rtype == STRANS:
            flags = _ints(payload, "H")[0]
            if element in (SREF, AREF) and flags & 0x0006:
                raise GdsError("absolute magnification/angle is not supported")
            attrs["mirror"] = bool(flags & 0x8000)
        elif rtype == MAG:
            # A label's magnification is display only; a reference's is geometry.
            if element in (SREF, AREF) and _real8(payload) != 1.0:
                raise GdsError("magnified references are not supported")
        elif rtype == ANGLE:
            attrs["angle"] = _real8(payload)
        elif rtype == COLROW:
            attrs["colrow"] = _ints(payload, "h")
        elif rtype == ENDEL:
            if cell is None:
                raise GdsError("element outside a cell")
            _finish_element(cell, element, attrs)
            element = None
        elif rtype == ENDSTR:
            cell = None
    if dbu_um is None:
        raise GdsError("stream has no UNITS record")
    return Library(dbu_um=dbu_um, cells=cells)


def _finish_element(cell: Cell, element: int | None, attrs: dict) -> None:
    if element in (BOUNDARY, BOX):
        cell.shapes.append((attrs["layer"], attrs["datatype"], _bbox_of(attrs["xy"])))
    elif element == PATH:
        box = _path_box(
            attrs["xy"],
            attrs.get("width", 0),
            attrs.get("pathtype", 0),
            attrs.get("bgn", 0),
            attrs.get("end", 0),
        )
        cell.shapes.append((attrs["layer"], attrs["datatype"], box))
    elif element in (SREF, AREF):
        turns, rest = divmod(attrs.get("angle", 0.0), 90.0)
        if rest:
            raise GdsError("only multiple-of-90-degree references are supported")
        xy = attrs["xy"]
        if element == SREF:
            origins = [xy[0]]
        else:
            # XY = origin, origin + cols * column step, origin + rows * row step.
            cols, rows = attrs["colrow"]
            (ox, oy), (cx, cy), (rx, ry) = xy
            origins = [
                (
                    ox + (cx - ox) * i // cols + (rx - ox) * j // rows,
                    oy + (cy - oy) * i // cols + (ry - oy) * j // rows,
                )
                for i in range(cols)
                for j in range(rows)
            ]
        cell.refs.append(
            Ref(attrs["sname"], attrs.get("mirror", False), int(turns) % 4, origins)
        )
