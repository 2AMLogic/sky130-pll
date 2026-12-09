#!/usr/bin/env python3
"""Measure `blocks[].cell.ports_from_labels` on the divider's 42 library cells.

Issue #18. Takes the shipped build's `compose.divider_intN.request.json`
(placement only: 42 library cells, no ports, no wiring) and, per variant, adds
the label-derived ports and the divider's own signal nets, then runs
`klt gen-compose`, `klt drc` and `klt extract` on the result. Writes the
request, response and tool envelopes under --out-dir; touches nothing in the
default flow. Supply nets (VDD/GND) are not declared: the cells' rails abut in
the one row, and this trial measures signal routing only.

  divider_ports_trial.py --build-dir <layout/pll/build/<id>> --plan plan.json \
      --out-dir <dir> --klt layout/.venv/bin/klt --direction 90
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

SUPPLY = {"VDD", "GND", "VPWR", "VGND", "VPB", "VNB"}
# li1 / met1 pin-label layers of sky130_fd_sc_hd (label datatype 5).
LABEL_LAYERS = [{"layer": 67, "datatype": 5}, {"layer": 68, "datatype": 5}]


def lib_ports(spice: str, cell: str) -> list[str]:
    m = re.search(rf"(?m)^\.subckt\s+{re.escape(cell)}\s+(.*)$", spice)
    if not m:
        raise SystemExit(f"{cell} not in library spice")
    return m.group(1).split()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--build-dir", required=True, type=Path)
    ap.add_argument("--out-dir", required=True, type=Path)
    ap.add_argument("--klt", required=True)
    ap.add_argument("--library-spice", type=Path, default=Path(
        os.path.expanduser("~/.ciel/sky130A/libs.ref/sky130_fd_sc_hd/spice/sky130_fd_sc_hd.spice")))
    ap.add_argument("--direction", type=int, choices=(0, 90, 180, 270), default=None,
                    help="direction_deg for every derived port (omit to measure the no-side case)")
    ap.add_argument("--minimal-ladder", action="store_true",
                    help="routing.minimal_ladder (klayout-tools#9526): size the port-layer pad at the deck floor")
    a = ap.parse_args()

    req = json.loads((a.build_dir / "compose.divider_intN.request.json").read_text())
    plan = json.loads((a.build_dir / "plan.json").read_text())
    block = next(b for b in plan["blocks"] if b["name"] == "divider_intN")
    spice = a.library_spice.read_text()
    a.out_dir.mkdir(parents=True, exist_ok=True)

    by_id = {b["id"]: b for b in req["blocks"]}
    nets: dict[str, list[dict[str, str]]] = {}
    for g in block["groups"]:
        cell = g["params"]["cell"]
        ports = lib_ports(spice, cell)
        member = g["members"][0]
        names = []
        for port, net in zip(ports, member["nets"], strict=True):
            if port in SUPPLY:
                continue
            names.append(port)
            nets.setdefault(net, []).append({"block": g["id"], "port": port})
        spec: dict = {"layers": LABEL_LAYERS, "names": names}
        if a.direction is not None:
            spec["direction_deg"] = a.direction
        by_id[g["id"]]["cell"] = {
            "cell_name": cell, "gds_path": by_id[g["id"]]["generator_report"]["gds_path"],
            "bbox_um": by_id[g["id"]]["generator_report"]["bbox_um"],
            "ports_from_labels": spec}
        del by_id[g["id"]]["generator_report"]

    terminals = [p for p in block["ports"] if p not in SUPPLY]
    req["connectivity"] = [{"net": n, "pins": p} for n, p in sorted(nets.items()) if len(p) >= 2]
    req["pins"] = [{"net": n, "block": nets[n][0]["block"], "port": nets[n][0]["port"]}
                   for n in terminals if n in nets]
    req["routing"] = {"layer_role": "metal2", "width_um": 0.3, "cross_block_layer_role": "metal3"}
    if a.minimal_ladder:
        req["routing"]["minimal_ladder"] = True
    name = (f"dir{a.direction}" if a.direction is not None else "nodir") + ("_ml" if a.minimal_ladder else "")
    req["options"] = {"cell_name": f"pll_divider_trial_{name}", "output": f"divider_{name}.gds"}
    rq = a.out_dir / f"compose.divider.{name}.request.json"
    rq.write_text(json.dumps(req, indent=1))

    def run(*cmd: str, out: str) -> int:
        p = subprocess.run([a.klt, *cmd], cwd=a.out_dir, capture_output=True, text=True)
        (a.out_dir / out).write_text(p.stdout)
        if p.stderr:
            (a.out_dir / (out + ".stderr")).write_text(p.stderr)
        print(f"{' '.join(cmd[:2])} -> rc={p.returncode}", file=sys.stderr)
        return p.returncode

    # gds_path is relative to the request's directory; re-anchor it.
    for b in req["blocks"]:
        gp = Path(b["cell"]["gds_path"])
        if not gp.is_absolute():
            b["cell"]["gds_path"] = os.path.relpath((a.build_dir / gp).resolve(), a.out_dir)
    rq.write_text(json.dumps(req, indent=1))
    rc = run("gen-compose", rq.name, "--format", "json", out=f"compose.divider.{name}.response.json")
    if (a.out_dir / f"divider_{name}.gds").exists():  # rc 3 = some nets unrouted; the stream is still written
        gds = f"divider_{name}.gds"
        run("drc", gds, "--deck", "sky130", "--format", "json", out=f"drc.{name}.json")
        run("extract", gds, "--deck", "sky130", "--top", f"pll_divider_trial_{name}",
            "-o", f"divider_{name}.extract.spice", "--format", "json", out=f"extract.{name}.json")
        # LVS against `.subckt divider_intN` of the shipped build's reference
        # (library definitions included), both sides flattened.
        ref = a.build_dir / "route-spot-check"
        lvs_req = {
            "schema": "klt.lvs.request/1", "engine": "klayout",
            "layout": {"file": gds, "deck": "sky130", "top": f"pll_divider_trial_{name}"},
            "reference": {
                "netlist": os.path.relpath(ref / "reference.spice", a.out_dir),
                "top": "divider_intN", "form": "subckt-call", "deck": "sky130",
                "device_map": json.loads((ref / "reference.device_map.json").read_text())},
            "options": {"flatten_reference": True, "flatten_layout": True, "combine_devices": True}}
        (a.out_dir / f"lvs.{name}.request.json").write_text(json.dumps(lvs_req, indent=1))
        run("lvs", f"lvs.{name}.request.json", "--format", "json", out=f"lvs.{name}.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
