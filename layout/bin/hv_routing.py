#!/usr/bin/env python3
"""Deterministic HV multi-layer channel routing planners for sky130-pll (#18)."""

from __future__ import annotations

import argparse
import itertools
import json
import math
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

DIVIDER_TAP_CELL = "sky130_fd_sc_hd__tapvpwrvgnd_1"
DIVIDER_TAP_ID = "divider_intN_XTAP"
DIVIDER_RAIL_PORTS = {"VDD": "VPWR", "GND": "VGND"}
DIVIDER_WELL_PORTS = frozenset({"VPB", "VNB"})
DIVIDER_LABEL_LAYERS = (
    {"layer": 67, "datatype": 5},
    {"layer": 68, "datatype": 5},
)
TOP_HIGH_LAYER_ROLE = "metal6"
TOP_HIGH_WIDTH_UM = 1.6
TOP_SUPPLY_LAYER_ROLE = "metal5"


def _pin_xy(
    reports: dict[str, dict[str, Any]],
    origins: dict[str, dict[str, float]],
    pin: dict[str, str],
) -> tuple[float, float]:
    origin = origins[pin["block"]]
    port = next(p for p in reports[pin["block"]]["ports"] if p["name"] == pin["port"])
    return (round(origin["x"] + port["x_um"], 3), round(origin["y"] + port["y_um"], 3))


def facing_margin(
    pin: dict[str, str],
    reports: dict[str, dict[str, Any]],
    origins: dict[str, dict[str, float]],
    extent: tuple[float, float, float, float],
) -> float:
    """How far a placed pin sits from the block edge its port faces (um)."""
    origin = origins[pin["block"]]
    port = next(p for p in reports[pin["block"]]["ports"] if p["name"] == pin["port"])
    x = origin["x"] + port["x_um"]
    y = origin["y"] + port["y_um"]
    x0, y0, x1, y1 = extent
    return {
        0: x1 - x,
        180: x - x0,
        90: y1 - y,
        270: y - y0,
    }[port["direction_deg"]]


def block_port_map(block: dict[str, Any]) -> dict[str, list[dict[str, str]]]:
    """Every net inside one block mapped to the `{block, port}` pins on it.

    Single-terminal nets included: the composition's router has nothing to
    draw for them, but they are still where a block terminal lands
    (`promoted_pins` below), so they belong in the map.
    """
    nets: dict[str, list[dict[str, str]]] = {}
    for group in block["groups"]:
        if group["kind"] == "stdcell":
            # A library cell is placed with no declared ports, so its nets
            # cannot be named as {block, port} pairs. Deriving them from the
            # cell's own pin labels (`blocks[].cell.ports_from_labels`,
            # klayout-tools#2927) is measured on this design and not
            # adopted: a derived port faces east by default and its via-drop
            # landing pad breaks li1/met1 spacing inside the cell
            # (klayout-tools#9525, #9526), and a parent composition naming
            # a promoted one crashes (klayout-tools#9527) -- see
            # `layout/pll/README.md`, "The divider's pins".
            continue
        for member in group["members"]:
            for port, net in member.get("ports", {}).items():
                nets.setdefault(net, []).append({"block": group["id"], "port": port})
    return nets


def _divider_cell_ports(library_spice_text: str, cell: str) -> list[str]:
    match = re.search(rf"(?m)^\.subckt\s+{re.escape(cell)}\s+(.*)$", library_spice_text)
    if match is None:
        raise ValueError(f"the standard-cell library's SPICE does not define {cell!r}")
    return match.group(1).split()


def divider_internal_port_map(
    block: dict[str, Any], library_spice_text: str
) -> dict[str, set[str]]:
    ports_by_net: dict[str, set[str]] = {}
    for group in block["groups"]:
        if group["kind"] != "stdcell":
            continue
        cell = group["params"]["cell"]
        cell_ports = _divider_cell_ports(library_spice_text, cell)
        member = group["members"][0]
        for port, net in zip(cell_ports, member["nets"], strict=True):
            if port in DIVIDER_WELL_PORTS:
                if port == "VPB":
                    ports_by_net.setdefault(net, set()).add(port)
                continue
            ports_by_net.setdefault(net, set()).add(port)
    return ports_by_net


def plan_analog_hv_routes(
    block: dict[str, Any],
    reports: dict[str, dict[str, Any]],
    origins: dict[str, dict[str, float]],
    extent: tuple[float, float, float, float],
    *,
    bridge_side: str = "E",
) -> tuple[list[dict[str, Any]], dict[tuple[str, str], tuple[str, str, float, float]]]:
    x0, y0, x1, y1 = extent
    nets = block_port_map(block)
    group_kind = {g["id"]: g["kind"] for g in block["groups"]}
    for group in block["groups"]:
        if group["kind"] != "mos_array":
            continue
        if not any(p["name"] == "TAP_S" for p in reports[group["id"]]["ports"]):
            continue
        bulks = {member["bulk"] for member in group["members"]}
        if len(bulks) != 1:
            raise ValueError(f"{group['id']}: devices disagree on bulk net {sorted(bulks)}")
        nets.setdefault(bulks.pop(), []).append({"block": group["id"], "port": "TAP_S"})

    def assign_escape(pin: dict[str, str]) -> tuple[str, float, float]:
        gid, pname = pin["block"], pin["port"]
        px, py = _pin_xy(reports, origins, pin)
        rep = reports[gid]
        ox, oy = origins[gid]["x"], origins[gid]["y"]
        if group_kind[gid] == "res_array":
            if pname == "R0_A":
                return ("N", round(ox + rep["bbox_um"]["x0"] - 1.2, 3), py)
            return ("N", px, py)
        if pname == "TAP_S":
            return ("S", round(ox + rep["bbox_um"]["x0"] - 0.85, 3), py)
        s_ys = sorted(
            {
                round(oy + p["y_um"], 3)
                for p in rep["ports"]
                if p["name"].startswith("U") and p["name"].endswith("_S")
            }
        )
        unit = pname.split("_")[0]
        p_s = next(p for p in rep["ports"] if p["name"] == f"{unit}_S")
        p_d = next(p for p in rep["ports"] if p["name"] == f"{unit}_D")
        xs = round(ox + p_s["x_um"], 3)
        xd = round(ox + p_d["x_um"], 3)
        if len(s_ys) == 1:
            if pname.endswith("_S"):
                return ("S", xs, py)
            if pname.endswith("_D"):
                return ("S", xd, py)
            return ("N", px, py)
        p_u_s = round(oy + p_s["y_um"], 3)
        side = "N" if p_u_s > (s_ys[0] + s_ys[-1]) / 2.0 else "S"
        if pname.endswith("_S"):
            return (side, xs, py)
        if pname.endswith("_D"):
            return (side, xd, py)
        return (side, round(xd + 0.90, 3), py)

    escapes: dict[tuple[str, str], tuple[str, str, float, float]] = {}
    for net_name, plist in sorted(nets.items()):
        for pin in plist:
            escapes[(pin["block"], pin["port"])] = (net_name, *assign_escape(pin))

    min_ex = min((v[2] for v in escapes.values()), default=x0)
    max_ex = max((v[2] for v in escapes.values()), default=x1)
    y_south_next = round(y0 - 1.6, 3)
    y_north_next = round(y1 + 1.6, 3)
    x_bridge_next = (
        round(min(x0, min_ex) - 1.6, 3)
        if bridge_side == "W"
        else round(max(x1, max_ex) + 1.6, 3)
    )
    x_bridge_step = -0.85 if bridge_side == "W" else 0.85

    connectivity: list[dict[str, Any]] = []
    for net_name, plist in sorted(nets.items()):
        if len(plist) < 2:
            continue
        s_pins = sorted(
            [p for p in plist if escapes[(p["block"], p["port"])][1] == "S"],
            key=lambda p: escapes[(p["block"], p["port"])][2],
        )
        n_pins = sorted(
            [p for p in plist if escapes[(p["block"], p["port"])][1] == "N"],
            key=lambda p: escapes[(p["block"], p["port"])][2],
        )
        legs: list[dict[str, Any]] = []

        def leg_between(
            pa: dict[str, str], pb: dict[str, str], track_y: float
        ) -> dict[str, Any]:
            _, _, exa, _ = escapes[(pa["block"], pa["port"])]
            _, _, exb, _ = escapes[(pb["block"], pb["port"])]
            pxa, pya = _pin_xy(reports, origins, pa)
            pxb, pyb = _pin_xy(reports, origins, pb)
            wps: list[list[Any]] = []
            if abs(exa - pxa) > 1e-4:
                wps.append([exa, pya, "metal3"])
                start_role = "metal2"
            else:
                start_role = "metal3"
            wps.append([exa, track_y, "metal4"])
            wps.append([exb, track_y, "metal3"])
            if abs(exb - pxb) > 1e-4:
                wps.append([exb, pyb, "metal2"])
            return {
                "from_pin": pa,
                "to_pin": pb,
                "layer_role": start_role,
                "waypoints_um": wps,
            }

        s_y: float | None = None
        if s_pins:
            s_y = y_south_next
            y_south_next = round(y_south_next - 1.0, 3)
            for pa, pb in itertools.pairwise(s_pins):
                legs.append(leg_between(pa, pb, s_y))
        n_y: float | None = None
        if n_pins:
            n_y = y_north_next
            y_north_next = round(y_north_next + 1.0, 3)
            for pa, pb in itertools.pairwise(n_pins):
                legs.append(leg_between(pa, pb, n_y))
        if s_pins and n_pins and s_y is not None and n_y is not None:
            pa = s_pins[0] if bridge_side == "W" else s_pins[-1]
            pb = n_pins[0] if bridge_side == "W" else n_pins[-1]
            _, _, exa, _ = escapes[(pa["block"], pa["port"])]
            _, _, exb, _ = escapes[(pb["block"], pb["port"])]
            pxa, pya = _pin_xy(reports, origins, pa)
            pxb, pyb = _pin_xy(reports, origins, pb)
            xb = x_bridge_next
            x_bridge_next = round(x_bridge_next + x_bridge_step, 3)
            wps = []
            if abs(exa - pxa) > 1e-4:
                wps.append([exa, pya, "metal3"])
                start_role = "metal2"
            else:
                start_role = "metal3"
            wps.extend(
                [
                    [exa, s_y, "metal4"],
                    [xb, s_y, "metal3"],
                    [xb, n_y, "metal4"],
                    [exb, n_y, "metal3"],
                ]
            )
            if abs(exb - pxb) > 1e-4:
                wps.append([exb, pyb, "metal2"])
            legs.append(
                {
                    "from_pin": pa,
                    "to_pin": pb,
                    "layer_role": start_role,
                    "waypoints_um": wps,
                }
            )
        connectivity.append({"net": net_name, "pins": plist, "legs": legs})
    return connectivity, escapes


def choose_clear_promoted_pins(
    block: dict[str, Any],
    reports: dict[str, dict[str, Any]],
    origins: dict[str, dict[str, float]],
    extent: tuple[float, float, float, float],
    escapes: dict[tuple[str, str], tuple[str, str, float, float]],
) -> list[dict[str, Any]]:
    by_net = block_port_map(block)
    pins: list[dict[str, Any]] = []
    for port in block["ports"]:
        candidates = by_net.get(port)
        if not candidates:
            continue

        def pin_score(pin: dict[str, str]) -> tuple[int, float, float]:
            px, py = _pin_xy(reports, origins, pin)
            net_p, _, ex_p, _ = escapes[(pin["block"], pin["port"])]
            straight = 1 if abs(ex_p - px) < 1e-4 else 0
            min_dx = 999.0
            for onet, oside, oex, oey in escapes.values():
                if onet == net_p:
                    continue
                if (oside == "N" and oey <= py + 0.6) or (oside == "S" and oey >= py - 0.6):
                    min_dx = min(min_dx, abs(oex - px))
            margin = facing_margin(pin, reports, origins, extent)
            return (straight, min(min_dx, 2.0), -margin)

        best = max(candidates, key=pin_score)
        pins.append({"net": port, **best})
    return pins


def plan_loop_filter_routes(
    block: dict[str, Any],
    reports: dict[str, dict[str, Any]],
    origins: dict[str, dict[str, float]],
    extent: tuple[float, float, float, float],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    nets = block_port_map(block)
    group_kind = {g["id"]: g["kind"] for g in block["groups"]}
    res_ids = [g["id"] for g in block["groups"] if g["kind"] == "res_array"]
    cap_ids = [g["id"] for g in block["groups"] if g["kind"] == "mim_cap"]

    res_y1 = max(origins[gid]["y"] + reports[gid]["bbox_um"]["y1"] for gid in res_ids)
    y_detour = round(res_y1 + 1.2, 3)
    lower_caps = [
        gid for gid in cap_ids if origins[gid]["y"] < max(origins[c]["y"] for c in cap_ids)
    ]
    y_lower_cap_y0 = min(origins[gid]["y"] + reports[gid]["bbox_um"]["y0"] for gid in lower_caps)
    y_lower_cap_y1 = max(origins[gid]["y"] + reports[gid]["bbox_um"]["y1"] for gid in lower_caps)
    y_z1_ch = round((res_y1 + y_lower_cap_y0) / 2.0 + 0.3, 3)
    y_ch_lo = round(y_lower_cap_y1 + 1.4, 3)
    y_ch_hi = round(y_ch_lo + 1.4, 3)
    min_x0 = min(origins[gid]["x"] + reports[gid]["bbox_um"]["x0"] for gid in reports)
    x_west_in = round(min_x0 - 2.25, 3)
    x_west_out = round(x_west_in - 1.5, 3)
    min_y0 = min(origins[gid]["y"] + reports[gid]["bbox_um"]["y0"] for gid in reports)
    y_south_in = round(min_y0 - 1.0, 3)
    y_south_out = round(y_south_in - 1.2, 3)

    connectivity: list[dict[str, Any]] = []
    if "GND" in nets:
        connectivity.append({"net": "GND", "layer_role": "metal3", "pins": nets["GND"]})
    if "Z1" in nets:
        z_pins = nets["Z1"]
        r_pin = next(p for p in z_pins if group_kind[p["block"]] == "res_array")
        c_pin = next(p for p in z_pins if group_kind[p["block"]] == "mim_cap")
        rx, _ = _pin_xy(reports, origins, r_pin)
        cx, _ = _pin_xy(reports, origins, c_pin)
        connectivity.append(
            {
                "net": "Z1",
                "layer_role": "metal5",
                "pins": z_pins,
                "legs": [
                    {
                        "from_pin": r_pin,
                        "to_pin": c_pin,
                        "layer_role": "metal5",
                        "waypoints_um": [[rx, y_z1_ch], [cx, y_z1_ch]],
                    }
                ],
            }
        )
    cp_west_res: dict[str, str] | None = None
    if "CP" in nets:
        cp_pins = nets["CP"]
        r_pins = sorted(
            [p for p in cp_pins if group_kind[p["block"]] == "res_array"],
            key=lambda p: _pin_xy(reports, origins, p)[0],
        )
        c_pin = next(p for p in cp_pins if group_kind[p["block"]] == "mim_cap")
        cp_west_res = r_pins[0]
        r_east = r_pins[-1]
        rx0, _ = _pin_xy(reports, origins, cp_west_res)
        rx1, _ = _pin_xy(reports, origins, r_east)
        cx, _ = _pin_xy(reports, origins, c_pin)
        connectivity.append(
            {
                "net": "CP",
                "layer_role": "metal2",
                "pins": cp_pins,
                "legs": [
                    {
                        "from_pin": cp_west_res,
                        "to_pin": r_east,
                        "layer_role": "metal2",
                        "waypoints_um": [[rx0, y_detour], [rx1, y_detour]],
                    },
                    {
                        "from_pin": r_east,
                        "to_pin": c_pin,
                        "layer_role": "metal5",
                        "waypoints_um": [
                            [rx1, y_south_out],
                            [x_west_out, y_south_out],
                            [x_west_out, y_ch_hi],
                            [cx, y_ch_hi],
                        ],
                    },
                ],
            }
        )
    if "VCTRL" in nets:
        v_pins = nets["VCTRL"]
        r_pin = next(p for p in v_pins if group_kind[p["block"]] == "res_array")
        c_pin = next(p for p in v_pins if group_kind[p["block"]] == "mim_cap")
        rx, _ = _pin_xy(reports, origins, r_pin)
        cx, _ = _pin_xy(reports, origins, c_pin)
        connectivity.append(
            {
                "net": "VCTRL",
                "layer_role": "metal5",
                "pins": v_pins,
                "legs": [
                    {
                        "from_pin": r_pin,
                        "to_pin": c_pin,
                        "layer_role": "metal5",
                        "waypoints_um": [
                            [rx, y_south_in],
                            [x_west_in, y_south_in],
                            [x_west_in, y_ch_lo],
                            [cx, y_ch_lo],
                        ],
                    }
                ],
            }
        )

    pins: list[dict[str, Any]] = []
    for port in block["ports"]:
        cands = nets.get(port) or []
        if not cands:
            continue
        if port == "CP" and cp_west_res is not None:
            pins.append({"net": port, **cp_west_res, "request": {"direction_deg": 270}})
        elif port == "VCTRL":
            r_pin = next(p for p in cands if group_kind[p["block"]] == "res_array")
            pins.append({"net": port, **r_pin, "request": {"direction_deg": 270}})
        else:
            best = min(cands, key=lambda p: facing_margin(p, reports, origins, extent))
            pins.append({"net": port, **best})
    return connectivity, pins


def _ray_conflict_dist(
    x1: float, y1: float, s1: str, x2: float, y2: float, s2: str
) -> float:
    dx = abs(x1 - x2)
    if s1 == s2:
        return dx
    yn, ys = (y1, y2) if s1 == "N" else (y2, y1)
    return max(dx, yn - ys) if yn >= ys else dx


def plan_divider_hv_routes(
    block: dict[str, Any],
    reports: dict[str, dict[str, Any]],
    origins: dict[str, dict[str, float]],
    row_width_um: float,
    library_spice_text: str,
    inst_cands: dict[tuple[str, str], list[tuple[float, float, float, float, tuple[int, int], float]]],
    cell_rails: dict[str, dict[str, tuple[float, float]]],
    tap_info: dict[str, Any],
) -> tuple[
    list[dict[str, Any]],
    dict[str, dict[str, float]],
    list[dict[str, Any]],
    list[dict[str, Any]],
]:
    sig_nets: dict[str, list[dict[str, str]]] = {}
    pin_to_net: dict[tuple[str, str], str] = {}
    for group in block["groups"]:
        gid = group["id"]
        cell = group["params"]["cell"]
        for port, net in zip(
            _divider_cell_ports(library_spice_text, cell),
            group["members"][0]["nets"],
            strict=True,
        ):
            if port in DIVIDER_WELL_PORTS or port in DIVIDER_RAIL_PORTS.values():
                continue
            sig_nets.setdefault(net, []).append({"block": gid, "port": port})
            pin_to_net[(gid, port)] = net

    chosen_pin: dict[tuple[str, str], tuple[float, float, float, float, tuple[int, int], str]] = {}
    for key in sorted(inst_cands.keys(), key=lambda k: (len(inst_cands[k]), inst_cands[k][0][0])):
        net = pin_to_net[key]
        best = None
        best_sc = (-1.0, -1.0)
        for wx, wy, lx, ly, lay, d_lbl in inst_cands[key]:
            for side in ("N", "S"):
                min_clear = 999.0
                for okey, (ox_, oy_, _, _, _, oside) in chosen_pin.items():
                    if abs(ox_ - wx) > 2.5 or pin_to_net[okey] == net:
                        continue
                    min_clear = min(min_clear, _ray_conflict_dist(wx, wy, side, ox_, oy_, oside))
                natural = 1.0 if ((side == "N" and wy >= 1.36) or (side == "S" and wy < 1.36)) else 0.0
                sc = (min(min_clear, 0.70), natural * 0.1 - d_lbl * 0.01)
                if sc > best_sc:
                    best_sc = sc
                    best = (wx, wy, lx, ly, lay, side)
        assert best is not None
        chosen_pin[key] = best

    blocks_field: list[dict[str, Any]] = []
    for group in block["groups"]:
        gid = group["id"]
        cell = group["params"]["cell"]
        rep = reports[gid]
        cports: list[dict[str, Any]] = [
            {
                "name": rn,
                "layer": {"layer": 68, "datatype": 20},
                "x_um": cell_rails[cell][rn][0],
                "y_um": cell_rails[cell][rn][1],
                "width_um": 0.48,
                "direction_deg": 90 if rn == "VPWR" else 270,
            }
            for rn in ("VPWR", "VGND")
        ]
        for port in _divider_cell_ports(library_spice_text, cell):
            if (gid, port) not in chosen_pin:
                continue
            _, _, lx, ly, lay, side = chosen_pin[(gid, port)]
            cports.append(
                {
                    "name": port,
                    "layer": {"layer": lay[0], "datatype": lay[1]},
                    "x_um": lx,
                    "y_um": ly,
                    "width_um": 0.28,
                    "direction_deg": 90 if side == "N" else 270,
                }
            )
        blocks_field.append(
            {
                "id": gid,
                "generator_report": {
                    "generator": "library",
                    "cell_name": cell,
                    "gds_path": rep["gds_path"],
                    "bbox_um": rep["bbox_um"],
                    "ports": cports,
                },
            }
        )

    origins_out = dict(origins)
    first_gds = reports[block["groups"][0]["id"]]["gds_path"]
    origins_out[DIVIDER_TAP_ID] = {"x": round(row_width_um, 3), "y": 0.0}
    blocks_field.append(
        {
            "id": DIVIDER_TAP_ID,
            "generator_report": {
                "generator": "library",
                "cell_name": tap_info["cell_name"],
                "gds_path": first_gds,
                "bbox_um": tap_info["bbox_um"],
                "ports": tap_info["ports"],
            },
        }
    )

    y_south_next = -1.2
    y_north_next = 3.9
    x_bridge_next = -1.6
    connectivity: list[dict[str, Any]] = []
    for net_name, plist in sorted(sig_nets.items()):
        if len(plist) < 2:
            continue
        s_pins = sorted(
            [p for p in plist if chosen_pin[(p["block"], p["port"])][5] == "S"],
            key=lambda p: chosen_pin[(p["block"], p["port"])][0],
        )
        n_pins = sorted(
            [p for p in plist if chosen_pin[(p["block"], p["port"])][5] == "N"],
            key=lambda p: chosen_pin[(p["block"], p["port"])][0],
        )
        legs: list[dict[str, Any]] = []

        def chain_side(
            side_pins: list[dict[str, str]],
            track_y: float,
            is_north: bool,
            out_legs: list[dict[str, Any]],
        ) -> list[dict[str, str]]:
            clusters: list[list[dict[str, str]]] = []
            for p in side_pins:
                px = chosen_pin[(p["block"], p["port"])][0]
                if (
                    clusters
                    and abs(
                        px
                        - chosen_pin[(clusters[-1][-1]["block"], clusters[-1][-1]["port"])][0]
                    )
                    < 0.90
                ):
                    clusters[-1].append(p)
                else:
                    clusters.append([p])
            reps_cl: list[dict[str, str]] = []
            for cl in clusters:
                reps_cl.append(cl[0])
                if len(cl) > 1:
                    y_j = round(3.25 if is_north else -0.55, 3)
                    for pa, pb in itertools.pairwise(cl):
                        out_legs.append(
                            {
                                "from_pin": pa,
                                "to_pin": pb,
                                "layer_role": "metal3",
                                "waypoints_um": [
                                    [chosen_pin[(pa["block"], pa["port"])][0], y_j],
                                    [chosen_pin[(pb["block"], pb["port"])][0], y_j],
                                ],
                            }
                        )
            for pa, pb in itertools.pairwise(reps_cl):
                out_legs.append(
                    {
                        "from_pin": pa,
                        "to_pin": pb,
                        "layer_role": "metal3",
                        "waypoints_um": [
                            [chosen_pin[(pa["block"], pa["port"])][0], track_y, "metal4"],
                            [chosen_pin[(pb["block"], pb["port"])][0], track_y, "metal3"],
                        ],
                    }
                )
            return reps_cl

        s_y: float | None = None
        s_reps: list[dict[str, str]] = []
        if s_pins:
            s_y = y_south_next
            y_south_next = round(y_south_next - 1.0, 3)
            s_reps = chain_side(s_pins, s_y, False, legs)
        n_y: float | None = None
        n_reps: list[dict[str, str]] = []
        if n_pins:
            n_y = y_north_next
            y_north_next = round(y_north_next + 1.0, 3)
            n_reps = chain_side(n_pins, n_y, True, legs)
        if s_reps and n_reps and s_y is not None and n_y is not None:
            pa, pb = s_reps[0], n_reps[0]
            xb = x_bridge_next
            x_bridge_next = round(x_bridge_next - 0.85, 3)
            legs.append(
                {
                    "from_pin": pa,
                    "to_pin": pb,
                    "layer_role": "metal3",
                    "waypoints_um": [
                        [chosen_pin[(pa["block"], pa["port"])][0], s_y, "metal4"],
                        [xb, s_y, "metal3"],
                        [xb, n_y, "metal4"],
                        [chosen_pin[(pb["block"], pb["port"])][0], n_y, "metal3"],
                    ],
                }
            )
        connectivity.append({"net": net_name, "pins": plist, "legs": legs})

    pins: list[dict[str, Any]] = []
    for terminal in block["ports"]:
        if terminal in DIVIDER_RAIL_PORTS:
            pins.append(
                {
                    "net": terminal,
                    "block": DIVIDER_TAP_ID,
                    "port": DIVIDER_RAIL_PORTS[terminal],
                    "request": {"direction_deg": 90 if terminal == "VDD" else 270},
                }
            )
        elif terminal in sig_nets:
            pins.append({"net": terminal, **sig_nets[terminal][0]})
    return blocks_field, origins_out, connectivity, pins


def plan_top_full_hv_routes(
    connectivity: list[dict[str, Any]],
    block_reports: list[dict[str, Any]],
    origins: dict[str, dict[str, float]],
    drawn_bboxes: dict[str, dict[str, float]],
) -> list[dict[str, Any]]:
    world_port: dict[tuple[str, str], tuple[float, float]] = {}
    for report in block_reports:
        cid = report["cell_name"]
        ox, oy = origins[cid]["x"], origins[cid]["y"]
        for port in report.get("ports") or []:
            world_port[(cid, port["name"])] = (
                round(ox + port["x_um"], 3),
                round(oy + port["y_um"], 3),
            )

    y_s1 = round(math.floor(min(bb["y0"] for bb in drawn_bboxes.values())) - 5.0, 1)
    y_s2 = round(y_s1 - 5.0, 1)
    y_s3 = round(y_s2 - 5.0, 1)
    x_e = round(math.ceil(max(bb["x1"] for bb in drawn_bboxes.values())) + 6.0, 1)
    x_ch01 = round(
        (drawn_bboxes["pll_pfd_cp"]["x1"] + drawn_bboxes["pll_loop_filter"]["x0"]) / 2.0, 2
    )
    y_mid_bay = round(
        (drawn_bboxes["pll_pfd_cp"]["y1"] + drawn_bboxes["pll_divider_intN"]["y0"]) / 2.0, 1
    )
    y_above_lf = round(
        (drawn_bboxes["pll_loop_filter"]["y1"] + drawn_bboxes["pll_clk_buf"]["y0"]) / 2.0, 1
    )
    y_n1 = round(math.ceil(max(bb["y1"] for bb in drawn_bboxes.values())) + 5.0, 1)
    y_n2 = round(y_n1 + 7.0, 1)

    out: list[dict[str, Any]] = []
    for entry in connectivity:
        net = entry["net"]
        if net == "CP":
            px, _ = world_port[("pll_pfd_cp", "CP")]
            lx, _ = world_port[("pll_loop_filter", "CP")]
            out.append(
                {
                    **entry,
                    "layer_role": TOP_HIGH_LAYER_ROLE,
                    "width_um": TOP_HIGH_WIDTH_UM,
                    "waypoints_um": [[px, y_s2], [lx, y_s2]],
                }
            )
        elif net == "VCTRL":
            lx, _ = world_port[("pll_loop_filter", "VCTRL")]
            vx, _ = world_port[("pll_vco_ring5", "VCTRL")]
            out.append(
                {
                    **entry,
                    "layer_role": TOP_HIGH_LAYER_ROLE,
                    "width_um": TOP_HIGH_WIDTH_UM,
                    "waypoints_um": [[lx, y_s1], [vx, y_s1]],
                }
            )
        elif net == "FBCLK":
            px, _ = world_port[("pll_pfd_cp", "DIV")]
            dx, _ = world_port[("pll_divider_intN", "FBCLK")]
            out.append(
                {
                    **entry,
                    "layer_role": TOP_SUPPLY_LAYER_ROLE,
                    "waypoints_um": [[px, y_mid_bay], [dx, y_mid_bay]],
                }
            )
        elif net == "VCOCLK":
            vx, vy = world_port[("pll_vco_ring5", "CLK")]
            bx, _ = world_port[("pll_clk_buf", "CLKIN")]
            dx, _ = world_port[("pll_divider_intN", "CLK")]
            out.append(
                {
                    **entry,
                    "layer_role": TOP_SUPPLY_LAYER_ROLE,
                    "legs": [
                        {
                            "from_pin": {"block": "pll_vco_ring5", "port": "CLK"},
                            "to_pin": {"block": "pll_clk_buf", "port": "CLKIN"},
                            "layer_role": TOP_SUPPLY_LAYER_ROLE,
                            "waypoints_um": [[x_e, vy], [x_e, y_n1], [bx, y_n1]],
                        },
                        {
                            "from_pin": {"block": "pll_clk_buf", "port": "CLKIN"},
                            "to_pin": {"block": "pll_divider_intN", "port": "CLK"},
                            "layer_role": TOP_SUPPLY_LAYER_ROLE,
                            "waypoints_um": [[bx, y_n1], [dx, y_n1]],
                        },
                    ],
                }
            )
        elif net == "GND":
            px, _ = world_port[("pll_pfd_cp", "GND")]
            dx, _ = world_port[("pll_divider_intN", "GND")]
            bx, _ = world_port[("pll_clk_buf", "GND")]
            _, ly = world_port[("pll_loop_filter", "GND")]
            vx, _ = world_port[("pll_vco_ring5", "GND")]
            out.append(
                {
                    **entry,
                    "layer_role": TOP_SUPPLY_LAYER_ROLE,
                    "legs": [
                        {
                            "from_pin": {"block": "pll_pfd_cp", "port": "GND"},
                            "to_pin": {"block": "pll_vco_ring5", "port": "GND"},
                            "layer_role": TOP_SUPPLY_LAYER_ROLE,
                            "waypoints_um": [[px, y_s3], [vx, y_s3]],
                        },
                        {
                            "from_pin": {"block": "pll_pfd_cp", "port": "GND"},
                            "to_pin": {"block": "pll_loop_filter", "port": "GND"},
                            "layer_role": TOP_SUPPLY_LAYER_ROLE,
                            "waypoints_um": [
                                [px, y_s3],
                                [x_ch01, y_s3],
                                [x_ch01, ly, "metal3"],
                            ],
                        },
                        {
                            "from_pin": {"block": "pll_pfd_cp", "port": "GND"},
                            "to_pin": {"block": "pll_clk_buf", "port": "GND"},
                            "layer_role": TOP_SUPPLY_LAYER_ROLE,
                            "waypoints_um": [
                                [px, y_s3],
                                [x_ch01, y_s3],
                                [x_ch01, y_above_lf],
                                [bx, y_above_lf],
                            ],
                        },
                        {
                            "from_pin": {"block": "pll_clk_buf", "port": "GND"},
                            "to_pin": {"block": "pll_divider_intN", "port": "GND"},
                            "layer_role": TOP_SUPPLY_LAYER_ROLE,
                            "waypoints_um": [[bx, y_above_lf], [dx, y_above_lf]],
                        },
                    ],
                }
            )
        elif net == "VDD":
            pins_v = sorted(
                entry["pins"], key=lambda p: world_port[(p["block"], p["port"])][0]
            )
            legs_v = []
            for pa, pb in itertools.pairwise(pins_v):
                xa, _ = world_port[(pa["block"], pa["port"])]
                xb, _ = world_port[(pb["block"], pb["port"])]
                legs_v.append(
                    {
                        "from_pin": pa,
                        "to_pin": pb,
                        "layer_role": TOP_HIGH_LAYER_ROLE,
                        "width_um": TOP_HIGH_WIDTH_UM,
                        "waypoints_um": [[xa, y_n2], [xb, y_n2]],
                    }
                )
            out.append(
                {
                    **entry,
                    "layer_role": TOP_HIGH_LAYER_ROLE,
                    "width_um": TOP_HIGH_WIDTH_UM,
                    "legs": legs_v,
                }
            )
        else:
            out.append(dict(entry))
    return out


def _klt_python(klt_bin: str) -> str:
    executable = shutil.which(klt_bin)
    if executable:
        bin_dir = Path(executable).resolve().parent
        for name in ("python", "python3"):
            interpreter = shutil.which(str(bin_dir / name))
            if interpreter:
                return interpreter
    return sys.executable


def inspect_divider_stdcells_via_klt(
    klt_bin: str,
    pdk: str,
    lib_gds: Path,
    lib_spice: Path,
    block: dict[str, Any],
    origins: dict[str, dict[str, float]],
) -> tuple[
    dict[tuple[str, str], list[tuple[float, float, float, float, tuple[int, int], float]]],
    dict[str, dict[str, tuple[float, float]]],
    dict[str, Any],
]:
    payload = {
        "pdk": pdk,
        "lib_gds": str(lib_gds),
        "lib_spice": str(lib_spice),
        "groups": block["groups"],
        "origins": origins,
    }
    proc = subprocess.run(
        [_klt_python(klt_bin), str(Path(__file__).resolve()), "inspect-stdcells"],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        check=True,
    )
    data = json.loads(proc.stdout)
    inst_cands = {
        (item["gid"], item["port"]): [
            (c[0], c[1], c[2], c[3], (c[4][0], c[4][1]), c[5]) for c in item["candidates"]
        ]
        for item in data["inst_cands"]
    }
    cell_rails = {
        cell: {rn: (xy[0], xy[1]) for rn, xy in rails.items()}
        for cell, rails in data["cell_rails"].items()
    }
    return inst_cands, cell_rails, data["tap_info"]


def inspect_drawn_bboxes_via_klt(
    klt_bin: str,
    out_dir: Path,
    block_reports: list[dict[str, Any]],
    origins: dict[str, dict[str, float]],
) -> dict[str, dict[str, float]]:
    payload = {
        "out_dir": str(out_dir),
        "items": [
            {
                "cell_name": report["cell_name"],
                "gds_path": report["gds_path"],
                "origin": origins[report["cell_name"]],
            }
            for report in block_reports
        ],
    }
    proc = subprocess.run(
        [_klt_python(klt_bin), str(Path(__file__).resolve()), "inspect-bboxes"],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(proc.stdout)


def _cli_inspect_stdcells(payload: dict[str, Any]) -> dict[str, Any]:
    import klayout.db as pya
    from klayout_tools.gen_compose_port_access import (
        LabelNets,
        _label_candidates,
        parse_ports_from_labels,
    )
    from klayout_tools.gen_compose_port_search import (
        _first_rejection,
        _grid_candidates,
        _keepout_region,
        _min_spacing_um,
        _resolve_via_drop_layer,
        _stack_obstacles,
        _stack_sizes,
        landing_pad_half_dbu,
        mfg_grid_um,
        pdk_family,
        resolve_route_layer,
    )

    variant = payload["pdk"]
    lib_spice_text = Path(payload["lib_spice"]).read_text()
    groups = payload["groups"]
    origins = payload["origins"]

    layout = pya.Layout()
    layout.read(payload["lib_gds"])
    mcon_li = layout.find_layer(67, 44)
    met1_li = layout.find_layer(68, 20)
    li1_li = layout.find_layer(67, 20)

    cell_regions: dict[str, tuple[Any, Any, Any]] = {}
    for group in groups:
        gid = group["id"]
        cell = group["params"]["cell"]
        c = layout.cell(cell)
        t = pya.Trans(round(origins[gid]["x"] * 1000), 0)
        cell_regions[gid] = (
            pya.Region(c.begin_shapes_rec(li1_li)).transformed(t),
            pya.Region(c.begin_shapes_rec(mcon_li)).transformed(t),
            pya.Region(c.begin_shapes_rec(met1_li)).transformed(t),
        )

    target_layer = resolve_route_layer(variant, "metal3")
    cell_legal_cache: dict[str, dict[str, list[Any]]] = {}
    cell_rails: dict[str, dict[str, list[float]]] = {}
    for group in groups:
        cell = group["params"]["cell"]
        if cell in cell_legal_cache:
            continue
        c = layout.cell(cell)
        cands_lbl = _label_candidates(layout, c, [(67, 5), (68, 5)])
        mcon_reg = pya.Region(c.begin_shapes_rec(mcon_li))
        met1_reg = pya.Region(c.begin_shapes_rec(met1_li))
        all_pnames = [
            p for p in _divider_cell_ports(lib_spice_text, cell) if p not in DIVIDER_WELL_PORTS
        ]
        sig_pnames = [p for p in all_pnames if p not in ("VPWR", "VGND")]
        cell_rails[cell] = {
            rn: [
                round(cands_lbl[rn][0][1] / 1000.0, 3),
                round(cands_lbl[rn][0][2] / 1000.0, 3),
            ]
            for rn in ("VPWR", "VGND")
        }
        spec = parse_ports_from_labels(
            {
                "layers": [dict(layer) for layer in DIVIDER_LABEL_LAYERS],
                "names": sig_pnames,
                "direction_deg": 90,
                "access": {"up_to": "metal3", "grid_um": 0.04},
            },
            cell,
        )
        ln = LabelNets(cell, layout, c, spec, variant)
        nets_m = ln.nets
        dbu = nets_m.dbu
        legal_by_pin: dict[str, list[Any]] = {}
        for entry in spec["names"]:
            pname = entry["name"]
            pre = None
            for _, lx_d, ly_d in cands_lbl.get(pname, []):
                pt_box = pya.Region(pya.Box(lx_d - 1, ly_d - 1, lx_d + 1, ly_d + 1))
                if not (mcon_reg & pt_box).is_empty() and not (met1_reg & pt_box).is_empty():
                    pre = (lx_d / 1000.0, ly_d / 1000.0)
                    break
            if pre is not None:
                legal_by_pin[pname] = [[round(pre[0], 3), round(pre[1], 3), [68, 20], 0.0]]
                continue
            net, metal, lx, ly = ln.ports[pname]
            ladder, err = _resolve_via_drop_layer(nets_m.deck, target_layer, metal)
            if err is not None:
                raise RuntimeError(err)
            hop_pads_um, cuts_um = _stack_sizes(
                variant, ladder, None, True, (metal, target_layer)
            )
            pad_half: dict[tuple[int, int], int] = {}
            cut_half: dict[tuple[int, int], int] = {}
            for via, lower, upper in ladder:
                for m in (lower, upper):
                    pad_half[m] = max(
                        pad_half.get(m, 0),
                        landing_pad_half_dbu(hop_pads_um[m, via], cuts_um[via], dbu),
                    )
                cut_half[via] = max(1, math.ceil(cuts_um[via] / (2 * dbu) - 1e-9))
            space_dbu = {
                p: round(_min_spacing_um(variant, p) / dbu)
                for p in {**pad_half, **cut_half}
            }
            obstacles, self_region = _stack_obstacles(nets_m, net, pad_half, cut_half)
            keepout = _keepout_region(nets_m, [])
            mfg = mfg_grid_um(pdk_family(variant), metal) or dbu
            mfg_dbu = max(1, round(mfg / dbu))
            step = max(mfg_dbu, (round(0.04 / dbu) // mfg_dbu) * mfg_dbu)
            pts, _ = _grid_candidates(
                nets_m.net_shapes(net, metal), (lx, ly), step, 2000, mfg_dbu
            )
            legal_by_pin[pname] = [
                [
                    round(cx_d * dbu, 3),
                    round(cy_d * dbu, 3),
                    [metal[0], metal[1]],
                    round(math.hypot((cx_d - lx) * dbu, (cy_d - ly) * dbu), 4),
                ]
                for cx_d, cy_d in pts
                if _first_rejection(
                    cx_d, cy_d, pad_half, cut_half, space_dbu, obstacles, keepout, self_region
                )
                is None
            ]
        cell_legal_cache[cell] = legal_by_pin

    inst_cands: list[dict[str, Any]] = []
    for idx, group in enumerate(groups):
        gid = group["id"]
        cell = group["params"]["cell"]
        ox = origins[gid]["x"]
        nb_li1, nb_mcon, nb_met1 = pya.Region(), pya.Region(), pya.Region()
        for nb_i in (idx - 1, idx + 1):
            if 0 <= nb_i < len(groups):
                r1, r2, r3 = cell_regions[groups[nb_i]["id"]]
                nb_li1 += r1
                nb_mcon += r2
                nb_met1 += r3
        for port, _ in zip(
            _divider_cell_ports(lib_spice_text, cell), group["members"][0]["nets"], strict=True
        ):
            if port in DIVIDER_WELL_PORTS or port in ("VPWR", "VGND"):
                continue
            filtered = []
            for lx, ly, lay, d_lbl in cell_legal_cache[cell][port]:
                wx, wy = round(ox + lx, 3), round(ly, 3)
                wx_d, wy_d = round(wx * 1000), round(wy * 1000)
                if tuple(lay) == (67, 20):
                    if not (
                        nb_li1 & pya.Region(pya.Box(wx_d - 320, wy_d - 320, wx_d + 320, wy_d + 320))
                    ).is_empty():
                        continue
                    if not (
                        nb_mcon
                        & pya.Region(pya.Box(wx_d - 280, wy_d - 280, wx_d + 280, wy_d + 280))
                    ).is_empty():
                        continue
                    if not (
                        nb_met1
                        & pya.Region(pya.Box(wx_d - 305, wy_d - 305, wx_d + 305, wy_d + 305))
                    ).is_empty():
                        continue
                else:
                    if not (
                        nb_met1
                        & pya.Region(pya.Box(wx_d - 305, wy_d - 305, wx_d + 305, wy_d + 305))
                    ).is_empty():
                        continue
                filtered.append([wx, wy, lx, ly, lay, d_lbl])
            inst_cands.append({"gid": gid, "port": port, "candidates": filtered})

    tap_cell = layout.cell(DIVIDER_TAP_CELL)
    tap_bb = tap_cell.dbbox()
    tap_lbl = _label_candidates(layout, tap_cell, [(67, 5), (68, 5)])
    tap_info = {
        "cell_name": DIVIDER_TAP_CELL,
        "bbox_um": {
            "x0": round(tap_bb.left, 4),
            "y0": round(tap_bb.bottom, 4),
            "x1": round(tap_bb.right, 4),
            "y1": round(tap_bb.top, 4),
        },
        "ports": [
            {
                "name": "VPWR",
                "layer": {"layer": 68, "datatype": 20},
                "x_um": 0.35,
                "y_um": round(tap_lbl["VPWR"][0][2] / 1000.0, 3),
                "width_um": 0.48,
                "direction_deg": 90,
            },
            {
                "name": "VGND",
                "layer": {"layer": 68, "datatype": 20},
                "x_um": round(tap_lbl["VGND"][0][1] / 1000.0, 3),
                "y_um": round(tap_lbl["VGND"][0][2] / 1000.0, 3),
                "width_um": 0.48,
                "direction_deg": 270,
            },
        ],
    }
    return {"inst_cands": inst_cands, "cell_rails": cell_rails, "tap_info": tap_info}


def _cli_inspect_bboxes(payload: dict[str, Any]) -> dict[str, dict[str, float]]:
    import klayout.db as pya

    out_dir = Path(payload["out_dir"])
    result: dict[str, dict[str, float]] = {}
    for item in payload["items"]:
        ly = pya.Layout()
        ly.read(str(out_dir / item["gds_path"]))
        db = ly.top_cell().dbbox()
        ox, oy = item["origin"]["x"], item["origin"]["y"]
        result[item["cell_name"]] = {
            "x0": round(ox + db.left, 3),
            "y0": round(oy + db.bottom, 3),
            "x1": round(ox + db.right, 3),
            "y1": round(oy + db.top, 3),
        }
    return result


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=("inspect-stdcells", "inspect-bboxes"))
    args = ap.parse_args()
    payload = json.loads(sys.stdin.read())
    if args.cmd == "inspect-stdcells":
        out = _cli_inspect_stdcells(payload)
    else:
        out = _cli_inspect_bboxes(payload)
    print(json.dumps(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
