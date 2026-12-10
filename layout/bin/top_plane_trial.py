#!/usr/bin/env python3
"""Measure the plane the top level routes its supplies on (issue #18).

Takes a routed build's `compose.top.request.json` -- every block already
composed and its GDS still on disk -- and, per variant, sets or removes
`connectivity[].layer_role` on the named supply nets. Nothing else in the
request changes, so the five block compositions are the build's own and a
row differs from another only in the top-level request. Each variant gets
`klt gen-compose`, `klt drc`, `klt extract` and the flow's own `klt lvs`
request, then one `route_lever_tally.tally_row` row. With `--store` the
variants' envelopes go to the artifact store as one manifest and nothing is
committed beside it. The default flow is not touched.

  pll_layout.py --netlist design/top/netlist/top.spice --out-dir <build> \\
      --klt <klt> --emit-lvs-reference --route-levers all
  top_plane_trial.py --build-dir <build> --out-dir <dir> --klt <klt> \\
      --variant block-plane:VDD=metal3,GND=metal3 --variant lifted:VDD=metal5,GND=metal2

`NET=none` in a variant removes the net's `layer_role`, leaving its plane to
the router.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
_BIN_DIR = Path(__file__).resolve().parent
for path in (str(REPO_ROOT), str(_BIN_DIR)):
    if path not in sys.path:
        sys.path.insert(0, path)

import route_lever_tally as rlt  # noqa: E402
from render_common import load_json  # noqa: E402

DECK = "sky130"
TOP_CELL = "pll_top"
#: What a tally row and the `klt lvs` request read from the build rather
#: than from a variant: the build summary, the LVS reference and the five
#: block compositions (the top-level request is each variant's own).
SHARED = ("build.json", "reference.spice", "reference.device_map.json")


def parse_variant(spec: str) -> tuple[str, dict[str, str]]:
    name, _, assignments = spec.partition(":")
    roles = {}
    for item in filter(None, assignments.split(",")):
        net, _, role = item.partition("=")
        if not name or not net or not role:
            raise SystemExit(
                f"malformed variant {spec!r} -- expected NAME:NET=ROLE[,NET=ROLE]"
            )
        roles[net] = role
    return name, roles


def run(klt: str, cwd: Path, out_name: str, *args: str) -> int:
    proc = subprocess.run([klt, *args], cwd=cwd, capture_output=True, text=True)
    (cwd / out_name).write_text(proc.stdout)
    if proc.stderr:
        (cwd / (out_name + ".stderr")).write_text(proc.stderr)
    return proc.returncode


def measure_variant(klt: str, build: Path, request: dict, shared: list[Path],
                    out: Path, name: str, roles: dict[str, str]) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    for path in shared:
        shutil.copy2(path, out / path.name)
    top = json.loads(json.dumps(request))
    for entry in top["connectivity"]:
        if entry["net"] not in roles:
            continue
        entry.pop("layer_role", None)
        if roles[entry["net"]] != "none":
            entry["layer_role"] = roles[entry["net"]]
    # gds_path is relative to the build dir; re-anchor it to this variant's.
    for block in top["blocks"]:
        gds = Path(block["generator_report"]["gds_path"])
        if not gds.is_absolute():
            block["generator_report"]["gds_path"] = os.path.relpath(build / gds, out)
    (out / "compose.top.request.json").write_text(json.dumps(top, indent=2) + "\n")
    rc = run(klt, out, "compose.top.response.json", "gen-compose",
             "compose.top.request.json", "--format", "json")
    if not (out / f"{TOP_CELL}.gds").is_file():
        raise SystemExit(f"variant {name}: gen-compose exit {rc}, no {TOP_CELL}.gds")
    run(klt, out, "drc.json", "drc", f"{TOP_CELL}.gds", "--deck", DECK, "--format", "json")
    run(klt, out, "extract.json", "extract", f"{TOP_CELL}.gds", "--deck", DECK,
        "--top", TOP_CELL, "-o", f"{TOP_CELL}.spice", "--format", "json")
    lvs = {
        "schema": "klt.lvs.request/1",
        "engine": "klayout",
        "layout": {"file": f"{TOP_CELL}.gds", "deck": DECK, "top": TOP_CELL},
        "reference": {
            "netlist": "reference.spice", "top": "top", "form": "subckt-call",
            "deck": DECK,
            "device_map": json.loads((out / "reference.device_map.json").read_text()),
        },
        "options": {"flatten_reference": True, "flatten_layout": True,
                    "combine_devices": True},
    }
    (out / "lvs.request.json").write_text(json.dumps(lvs, indent=2) + "\n")
    run(klt, out, "lvs.json", "lvs", "lvs.request.json", "--format", "json")
    row = rlt.tally_row(out.parent, name, name, [
        f"{net}={role}" for net, role in sorted(roles.items())
    ])
    categories = load_json(out / "lvs.json").get("category_counts") or {}
    row["plane_request"] = roles
    row["supply_fragmented"] = categories.get("net.supply_fragmented", 0)
    row["drc_rules"] = load_json(out / "drc.json").get("rule_counts")
    (out.parent / "tally.json").write_text(json.dumps(row, indent=2) + "\n")
    return {k: v for k, v in row.items() if k != "evidence_sha256"}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--build-dir", required=True, type=Path,
                    help="a routed build dir whose block GDS files still exist")
    ap.add_argument("--out-dir", required=True, type=Path)
    ap.add_argument("--klt", required=True)
    ap.add_argument("--variant", action="append", required=True, type=parse_variant,
                    help="NAME:NET=ROLE[,NET=ROLE]; ROLE 'none' unpins the net")
    ap.add_argument("--store", action="store_true",
                    help="store every variant under --out-dir in the artifact store")
    ap.add_argument("--store-name", default="top-plane-trial/" + time.strftime("%Y%m%d", time.gmtime()),
                    help="evidence name prefix under layout/pll/")
    a = ap.parse_args()

    build = a.build_dir.resolve()
    request = json.loads((build / "compose.top.request.json").read_text())
    missing = [name for name in SHARED if not (build / name).is_file()]
    if missing:
        raise SystemExit(f"{build} is not a routed build dir: no {', '.join(missing)}")
    shared = [build / name for name in SHARED]
    shared += sorted(p for p in build.glob("compose.*.response.json")
                     if p.name != "compose.top.response.json")
    rows = [
        measure_variant(a.klt, build, request, shared, a.out_dir / name / "route-spot-check",
                        name, roles)
        for name, roles in a.variant
    ]
    (a.out_dir / "tally.json").write_text(json.dumps(rows, indent=2) + "\n")
    for row in rows:
        print(json.dumps(row), flush=True)

    if a.store:
        from sim.harness import evidence_store

        evidence_store.preflight(REPO_ROOT, klt=a.klt)
        prefix = f"layout/pll/{a.store_name}"
        rid = a.store_name.replace("/", "-")
        files: list[tuple[Path, str]] = []
        for name, _ in a.variant:
            files += evidence_store.stage_files(a.out_dir / name, f"{prefix}/{name}")
        manifest, _ = evidence_store.put_files(files, REPO_ROOT, klt=a.klt)
        mpath = evidence_store.manifest_path(REPO_ROOT, "layout-pll", rid)
        evidence_store.install_manifest(manifest, mpath)
        print(f"stored {len(files)} objects: {mpath.relative_to(REPO_ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
