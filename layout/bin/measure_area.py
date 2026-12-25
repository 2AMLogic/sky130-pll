#!/usr/bin/env python3
"""Measure per-block and top-cell drawn area from committed layout (issue #856).

Reads GDSII only: no place, no route, no `klt`, no PDK. It mints one record
directory, `layout/area/reports/<record-id>/` (`record.md` + `area.json`),
which `measurements/aggregate.py` rolls up against spec row 18.

    python3 layout/bin/measure_area.py \\
        --placed layout/pll/reports/<id>/pll_top.gds \\
        --routed /path/to/fetched/route-spot-check/pll_top.gds \\
        --routed-manifest manifests/artifacts/layout-pll-<id>.manifest.json \\
        --compose-response layout/pll/reports/<id>/compose.divider_intN.response.json \\
        --record-id <YYYYMMDD-HHMMSS-commit7>

`--routed` is optional; without it the record has the placed column only.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))

import gds_area  # noqa: E402

TOP_CELL = "pll_top"
BLOCKS = ("vco_ring5", "pfd_cp", "loop_filter", "divider_intN", "clk_buf")
# sky130 `areaid.standardc`: the library's own outline of a standard cell. The
# drawn bounding box of a standard cell is larger (its n-well overhangs the
# outline, and abutted neighbours share that overhang).
STDCELL_OUTLINE = (81, 4)
STDCELL_MARKER = "__sky130_fd_sc_"

DEFINITIONS = {
    "bbox": (
        "Bounding-box area: width x height of the smallest axis-aligned "
        "rectangle enclosing every BOUNDARY, BOX and PATH element of the cell "
        "and everything it instantiates, on all layers. TEXT labels are not "
        "geometry. Includes empty space."
    ),
    "cell": (
        "Standard-cell / device area: for a block, the sum over the block "
        "cell's direct instances of each instance's footprint -- the "
        "`areaid.standardc` (81/4) outline for a sky130 standard cell, the "
        "drawn bounding box of the generated cell (including any guard ring "
        "or well it draws) for a device. Shapes drawn directly in the block "
        "cell (routing) are not counted. For the top cell, the sum of the five "
        "blocks. It is a sum, not a geometric union."
    ),
}


def block_cell(block: str) -> str:
    return f"pll_{block}__pll_{block}"


def _area_um2(box, dbu_um: float) -> float:
    return round((box[2] - box[0]) * (box[3] - box[1]) * dbu_um * dbu_um, 3)


def _bbox_um(box, dbu_um: float) -> dict[str, float]:
    return {k: round(v * dbu_um, 6) for k, v in zip(("x0", "y0", "x1", "y1"), box)}


def footprint_area_um2(lib: gds_area.Library, name: str) -> float:
    standard = STDCELL_MARKER in name
    box = lib.bbox(name, STDCELL_OUTLINE if standard else None)
    if box is None:
        what = "no areaid.standardc outline" if standard else "no drawn geometry"
        raise gds_area.GdsError(f"cell {name!r} has {what}")
    return _area_um2(box, lib.dbu_um)


def measure_block(lib: gds_area.Library, name: str) -> dict:
    box = lib.bbox(name)
    if box is None:
        raise gds_area.GdsError(f"cell {name!r} has no drawn geometry")
    cell_area = 0.0
    instances = 0
    for ref in lib.cell(name).refs:
        cell_area += len(ref.origins) * footprint_area_um2(lib, ref.cell)
        instances += len(ref.origins)
    return {
        "cell": name,
        "bbox_um": _bbox_um(box, lib.dbu_um),
        "bbox_area_um2": _area_um2(box, lib.dbu_um),
        "cell_area_um2": round(cell_area, 3),
        "instances": instances,
    }


def measure_stream(data: bytes, state: str) -> dict:
    """Areas of the five blocks and the top cell of one `pll_top` stream."""
    lib = gds_area.read(data)
    rows = {block: measure_block(lib, block_cell(block)) for block in BLOCKS}
    top_box = lib.bbox(TOP_CELL)
    rows[TOP_CELL] = {
        "cell": TOP_CELL,
        "bbox_um": _bbox_um(top_box, lib.dbu_um),
        "bbox_area_um2": _area_um2(top_box, lib.dbu_um),
        "cell_area_um2": round(sum(r["cell_area_um2"] for r in rows.values()), 3),
        "instances": sum(r["instances"] for r in rows.values()),
    }
    return {"state": state, "sha256": hashlib.sha256(data).hexdigest(), "blocks": rows}


def manifest_name_for(manifest: Path, sha256: str) -> str:
    """The stored name of the `pll_top.gds` with this hash; raise if none."""
    for entry in json.loads(manifest.read_text())["entries"]:
        if entry["sha256"] == sha256 and entry["name"].endswith("/pll_top.gds"):
            return entry["name"]
    raise ValueError(f"sha256 {sha256} is not a pll_top.gds in {manifest}")


def bbox_matches(measured: dict, response: dict) -> bool:
    return all(abs(measured["bbox_um"][k] - response["bbox_um"][k]) < 1e-6 for k in measured["bbox_um"])


def render_record(record_id: str, result: dict) -> str:
    streams = result["streams"]
    lines: list[str] = []
    a = lines.append
    a(f"# PLL layout area record: {record_id}")
    a("")
    a(
        "Drawn layout area per block and for the top cell, read from existing "
        "GDS with no new placement or routing (issue #856). These are "
        "measurements of the drawn extent, **not an area budget**, and nothing "
        "here grades spec row 18, which stays DRAFT with no number. Every value "
        "is labelled with the layout it came from and whether that layout is "
        "placed only or routed."
    )
    a("")
    a("- **Spec row(s)**: 18")
    a("")
    a("## Overall verdict: PASS")
    a("")
    a(
        "PASS means the measurement's own checks held; there is no area bound "
        "to pass or fail."
    )
    a("")
    for check in result["checks"]:
        a(f"- [x] {check}")
    a("")
    a("## Corner coverage")
    a("")
    a(
        "Drawn area is a property of the mask geometry. It does not change with "
        "process corner, voltage or temperature, so the one number per block "
        "below covers every point of the corner set (tt/ff/ss/sf/fs, "
        "1.62/1.80/1.98 V, -40/27/125 C). No per-corner table is given because "
        "it would repeat the same value 45 times."
    )
    a("")
    a("## Definitions")
    a("")
    for text in DEFINITIONS.values():
        a(f"- {text}")
    a("")
    a("## Source streams")
    a("")
    a("| Layout | State | SHA-256 of the GDS read | Stream |")
    a("|---|---|---|---|")
    for s in streams:
        a(f"| {s['label']} | {s['state']} | `{s['sha256']}` | `{s['source']}` |")
    a("")
    a("## Areas (um^2)")
    a("")
    a(
        "| Block | Cell | Layout | State | Bounding box, W x H (um) | "
        "Bounding-box area (um^2) | Standard-cell / device area (um^2) | "
        "Instances | GDS SHA-256 |"
    )
    a("|---|---|---|---|---|---|---|---|---|")
    for name in (*BLOCKS, TOP_CELL):
        for s in streams:
            r = s["blocks"][name]
            b = r["bbox_um"]
            a(
                f"| {name} | `{r['cell']}` | {s['label']} | {s['state']} | "
                f"{b['x1'] - b['x0']:.3f} x {b['y1'] - b['y0']:.3f} | "
                f"{r['bbox_area_um2']:.3f} | {r['cell_area_um2']:.3f} | "
                f"{r['instances']} | `{s['sha256']}` |"
            )
    a("")
    a("## What these figures are not")
    a("")
    a(
        "- A **placed only** stream draws no inter-device interconnect. Its "
        "extent is a floorplan's extent, not a finished block area: routing, "
        "taps, guard rings and supply distribution are absent."
    )
    a(
        "- A **routed** stream is the routed spot-check build of its own layout "
        "record; it is not the layout `layout/pll/reports/LATEST` ships. Which "
        "layout is canonical is open (issue #459). Its device generators draw "
        "more per device than the placed build's, so the two columns are not "
        "one layout before and after routing."
    )
    a(
        "- The placement is not area-optimised, and the top bounding box is "
        "mostly empty space. No lock detector is in either layout."
    )
    a("- No simulation, DRC or LVS was run for this record.")
    a("")
    a("## Reproduce")
    a("")
    a("```")
    a(result["command"])
    a("```")
    a("")
    a("The same values are in `area.json` beside this file.")
    a("")
    return "\n".join(lines)


def _rel(path: Path) -> str:
    resolved = path.resolve()
    return resolved.relative_to(REPO_ROOT).as_posix() if resolved.is_relative_to(REPO_ROOT) else path.name


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--placed", type=Path, required=True, help="placed-only pll_top.gds")
    ap.add_argument("--routed", type=Path, help="routed pll_top.gds (optional)")
    ap.add_argument("--routed-manifest", type=Path, help="artifact manifest naming --routed")
    ap.add_argument("--compose-response", type=Path, required=True)
    ap.add_argument("--record-id", required=True)
    ap.add_argument("--reports-dir", type=Path, default=REPO_ROOT / "layout/area/reports")
    args = ap.parse_args(argv)
    if bool(args.routed) != bool(args.routed_manifest):
        ap.error("--routed and --routed-manifest go together")

    placed = measure_stream(args.placed.read_bytes(), "placed only")
    placed.update(label="placed", source=_rel(args.placed))
    streams = [placed]
    checks = []

    response = json.loads(args.compose_response.read_text())
    if not bbox_matches(placed["blocks"]["divider_intN"], response):
        raise SystemExit("divider bounding box disagrees with the compose response")
    checks.append(
        "Divider bounding box of the placed stream equals "
        f"`{_rel(args.compose_response)}`"
    )

    command = [f"python3 layout/bin/measure_area.py --placed {placed['source']}"]
    if args.routed:
        routed = measure_stream(args.routed.read_bytes(), "routed")
        name = manifest_name_for(args.routed_manifest, routed["sha256"])
        routed.update(label="routed spot-check", source=name)
        streams.append(routed)
        checks.append(
            "Routed stream SHA-256 matches its entry in "
            f"`{_rel(args.routed_manifest)}`"
        )
        command = [
            f"klt artifact get '{_rel(args.routed_manifest)}#{name}' -o <dir>/pll_top.gds",
            *command,
            "  --routed <dir>/pll_top.gds",
            f"  --routed-manifest {_rel(args.routed_manifest)}",
        ]
    command += [
        f"  --compose-response {_rel(args.compose_response)}",
        f"  --record-id {args.record_id}",
    ]
    checks.append("Top cell and all five blocks measured in every stream")

    result = {
        "schema": "sky130-pll.layout.area/1",
        "record_id": args.record_id,
        "definitions": DEFINITIONS,
        "streams": streams,
        "checks": checks,
        # Continuation backslashes on every line but the `klt` fetch and the last.
        "command": "\n".join(
            line + (" \\" if i < len(command) - 1 and not line.startswith("klt ") else "")
            for i, line in enumerate(command)
        ),
    }
    out = args.reports_dir / args.record_id
    out.mkdir(parents=True)  # append-only: never overwrite a record
    (out / "area.json").write_text(json.dumps(result, indent=2) + "\n")
    (out / "record.md").write_text(render_record(args.record_id, result))
    (args.reports_dir / "LATEST").write_text(args.record_id + "\n")
    print(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
