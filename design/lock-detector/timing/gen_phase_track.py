#!/usr/bin/env python3
"""Generate the reference-calibrated DR-017 phase window `trkcal` (#831).

A calibration edge and two sample clocks select taps of the shared delay
line. The same line and balanced mux trees then delay the measurement input.
The calibration intervals, rather than fixed tap counts, set the widths.
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "sim"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from harness import locktiming as L  # noqa: E402
from gen_phase_windows import CELLS, DELAY, LOAD_F, PERIOD, SLEW_S, THR_V, WIDTH, WIN  # noqa: E402

CID = "trkcal"
TAPS = 16
STAGES_PER_TAP = 8
CAL_START = 30e-9
CAL_END = 60e-9
CAL_MODE_END = 75e-9
# Allow for the input mux, flop setup and four output mux stages.
SAMPLE_OFFSETS = {"ACQ": 1.8e-9, "REL": 5.5e-9}
PORTS = "IN CAL CAL_MODE CAL_ACQ CAL_REL RSTB ACQ REL VDD GND"

# Signal pin coordinates of the pinned xschem symbols, in SPICE pin order
# (power and bulk pins are set through symbol attributes).
PIN_OFFSETS = {
    "buf_4": ((-40, 0), (40, 0)),
    "dfrtp_1": ((-90, -20), (-90, 0), (-90, 20), (90, -20)),
    "mux2_1": ((-40, -20), (-40, 20), (-40, 60), (40, 0)),
}


def instances():
    """Return the common cell connectivity for the DUT and xschem schematic."""
    cells = [("XINPUT", "mux2_1", ("IN", "CAL", "CAL_MODE", "tap0"))]
    previous = "tap0"
    for i in range(1, TAPS):
        for j in range(1, STAGES_PER_TAP + 1):
            node = f"tap{i}" if j == STAGES_PER_TAP else f"d{i}_{j}"
            cells.append((f"XD{i}_{j}", "buf_4", (previous, node)))
            previous = node

    for tap in SAMPLE_OFFSETS:
        # A rising calibration edge produces a thermometer code. The reset
        # flops retain it after CAL is removed. tap0 is the zero-delay choice.
        for i in range(1, TAPS):
            cells.append((f"X{tap}FF{i}", "dfrtp_1",
                          (f"CAL_{tap}", f"tap{i}", "RSTB", f"q{tap}{i}")))
        # At each split, q[mid] selects the half containing the latest tap
        # reached before sampling. Every leaf traverses the same mux depth.
        nodes = [f"tap{i}" for i in range(TAPS)]
        stride = 1
        while len(nodes) > 1:
            next_nodes = []
            for j in range(0, len(nodes), 2):
                mid = (j + 1) * stride
                node = tap if len(nodes) == 2 else f"m{tap}{stride}_{j}"
                cells.append((f"X{tap}MUX{stride}_{j}", "mux2_1",
                              (nodes[j], nodes[j + 1], f"q{tap}{mid}", node)))
                next_nodes.append(node)
            nodes = next_nodes
            stride *= 2
    return cells


def dut():
    out = [f".subckt phase_win_{CID} {PORTS}"]
    for name, cell, pins in instances():
        inputs = " ".join(pins[:-1])
        out.append(f"{name} {inputs} GND GND VDD VDD {pins[-1]} {CELLS}{cell}")
    return "\n".join(out + [".ends", ""])


def deck(pdk_text, *, control=False):
    amp = "0.6" if control else "@VDD@"
    # IN is unchanged from #275; the calibration inputs are independent of
    # the measurement stimulus and use the same absolute times at every PVT.
    return "\n".join([
        f"* phase-window calibrated candidate {CID}{' NEGATIVE CONTROL (IN peaks at 0.6 V)' if control else ''}",
        "* cells inlined verbatim from sky130_fd_sc_hd.spice (open_pdks pin in sim/pdk.json)",
        *[L.extract_subckt(pdk_text, CELLS, cell) for cell in sorted(PIN_OFFSETS)],
        dut(),
        "VDD VDD 0 @VDD@",
        f"VIN IN 0 PULSE(0 {amp} {DELAY:g} {SLEW_S:g} {SLEW_S:g} {WIDTH:g} {PERIOD:g})",
        f"VRSTB RSTB 0 {L.step_pwl(WIN['enable_s'], SLEW_S, '@VDD@')}",
        f"VCAL CAL 0 PWL(0 0 {CAL_START:g} 0 {CAL_START + SLEW_S:g} @VDD@ "
        f"{CAL_END:g} @VDD@ {CAL_END + SLEW_S:g} 0)",
        f"VMODE CAL_MODE 0 PWL(0 @VDD@ {CAL_MODE_END:g} @VDD@ {CAL_MODE_END + SLEW_S:g} 0)",
        *[f"V{tap} CAL_{tap} 0 {L.step_pwl(CAL_START + offset, SLEW_S, '@VDD@')}"
          for tap, offset in SAMPLE_OFFSETS.items()],
        f"XDUT IN CAL CAL_MODE CAL_ACQ CAL_REL RSTB ACQ REL VDD 0 phase_win_{CID}",
        f"CACQ ACQ 0 {LOAD_F:g}", f"CREL REL 0 {LOAD_F:g}", ""])


def manifest(edge):
    pr = lambda tap: dict(input="in", tap=tap, threshold_v=THR_V, input_edge=edge, tap_edge=edge)
    sig = lambda s: dict(signal=s, threshold_v=THR_V, edge="rising")
    cells = instances()
    inv = {"cells": [{"name": CELLS + cell, "drive": cell.rsplit("_", 1)[-1],
                      "stage": f"{sum(c == cell for _, c, _ in cells)} instances"}
                     for cell in sorted(PIN_OFFSETS)],
           "taps": ["acq", "rel"], "dividers": ["none: tick is the stimulus"]}
    return L.base_manifest("phase-windows", f"{CID}-{edge}", inventory=inv,
                           measurement={"load_f": LOAD_F, "slew_s": SLEW_S, "acq": pr("acq"), "rel": pr("rel"),
                                        "tick": sig("in"), "raw": sig("in"), "startup": sig("rstb")},
                           windows=dict(WIN))


def schematic():
    """Label every connected pin; the same instance list generates SPICE."""
    out = L.xschem_header("phase_track_calibrated: reference-calibrated selectable taps (generated)")
    for index, (name, cell, pins) in enumerate(instances()):
        x, y = (index % 5) * 400, (index // 5 + 1) * 200
        out.append(L.xschem_instance(f"sky130_stdcells/{cell}.sym", x, y,
                                     f"name={name} VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix={CELLS}"))
        for pin, (dx, dy) in zip(pins, PIN_OFFSETS[cell], strict=True):
            out.append(L.xschem_instance("devices/lab_pin.sym", x + dx, y + dy,
                                         f"name=p{index}_{dx}_{dy} lab={pin}"))
    for index, port in enumerate(PORTS.split()):
        symbol = "opin" if port in SAMPLE_OFFSETS else "ipin"
        out.append(L.xschem_instance(f"devices/{symbol}.sym", index * 200, 0,
                                     f"name=port{index} lab={port}"))
    return "\n".join(out) + "\n"


def main():
    ap = argparse.ArgumentParser()
    L.add_pdk_arg(ap)
    pdk = Path(ap.parse_args().pdk_spice).read_text()
    timing = ROOT / "design/lock-detector/timing"
    phase = ROOT / "sim/lockdet-timing/phase"
    out = phase / "candidates"
    (timing / "netlist/phase_track_calibrated.spice").write_text(
        "* generated by gen_phase_track.py; DUT subcircuit only\n" + dut())
    (timing / "phase_track_calibrated.sch").write_text(schematic())
    (out / f"{CID}.spice").write_text(deck(pdk))
    (out / "control-track-calibrated.spice").write_text(deck(pdk, control=True))
    for edge in ("rising", "falling"):
        (out / f"{CID}-{edge}.json").write_text(json.dumps(manifest(edge), indent=1, sort_keys=True) + "\n")
    h = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
    idx = L.index_header("sky130-pll.lockdet-timing.phase-track-calibrated-index/1",
                         "design/lock-detector/timing/gen_phase_track.py",
                         {"load_f": LOAD_F, "slew_s": SLEW_S, "threshold_v": THR_V, **WIN,
                          "input_period_s": PERIOD, "input_first_rise_s": DELAY, "input_width_s": WIDTH,
                          "cal_start_s": CAL_START, "cal_end_s": CAL_END, "cal_mode_end_s": CAL_MODE_END,
                          "cal_sample_offsets_s": SAMPLE_OFFSETS},
                         candidates={f"{CID}-{edge}": {"netlist": f"candidates/{CID}.spice",
                            "manifest": f"candidates/{CID}-{edge}.json", "taps": TAPS,
                            "stages_per_tap": STAGES_PER_TAP,
                            "manifest_sha256": h(out / f"{CID}-{edge}.json"),
                            "netlist_sha256": h(out / f"{CID}.spice")}
                            for edge in ("rising", "falling")})
    (phase / "manifest-track-calibrated.json").write_text(json.dumps(idx, indent=1, sort_keys=True) + "\n")
    print("generated", CID)


if __name__ == "__main__":
    main()
