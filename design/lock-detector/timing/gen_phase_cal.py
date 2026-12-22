#!/usr/bin/env python3
"""Generate the loaded, one-shot on-chip interval discriminator for issue #844."""
import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path

import gen_phase_track as track
from gen_phase_windows import CELLS, L, LOAD_F, ROOT, SLEW_S, THR_V

CID = "cal-s25"
DELAY_CELL = "clkdlybuf4s25_1"
STAGES = {"ACQ": 10, "REL": 31}
PORTS = "REF RESETB CAL CAL_MODE CAL_ACQ CAL_REL VDD GND"
OUTPUTS = {"CAL", "CAL_MODE", "CAL_ACQ", "CAL_REL"}
ARMS = {"ref": "REF", "fb": "FBCLK"}
NORMAL = dict(enable_s=2e-9, settle_s=40e-9, window_start_s=45e-9,
              window_stop_s=105e-9, step_s=20e-12, timeout_s=600)


def source_cells():
    cells = [
        ("XLAUNCH", "dfrtp_1", ("REF", "VDD", "RESETB", "CAL")),
        ("XFALL", "inv_1", ("REF", "ref_b")),
        ("XDONE", "dfrtp_1", ("ref_b", "CAL", "RESETB", "done")),
        ("XMODE", "inv_1", ("done", "CAL_MODE")),
    ]
    prev = "CAL"
    for i in range(1, max(STAGES.values()) + 1):
        node = f"delay{i}"
        cells.append((f"XD{i}", DELAY_CELL, (prev, node)))
        prev = node
    for tap, i in STAGES.items():
        cells.append((f"XCLK{tap}", "buf_4", (f"delay{i}", f"CAL_{tap}")))
    return cells


def source():
    out = [f".subckt phase_cal {PORTS}"]
    for name, cell, pins in source_cells():
        out.append(f"{name} {' '.join(pins[:-1])} GND GND VDD VDD {pins[-1]} {CELLS}{cell}")
    return "\n".join(out + [".ends phase_cal", ""])


def schematic():
    out = L.xschem_header("phase_cal: one-shot calibration interval source (generated)")
    for i, (name, cell, pins) in enumerate(source_cells()):
        x, y = i % 5 * 400, (i // 5 + 1) * 200
        out.append(L.xschem_instance(f"sky130_stdcells/{cell}.sym", x, y,
                                     f"name={name} VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix={CELLS}"))
        offsets = track.PIN_OFFSETS["dfrtp_1" if cell == "dfrtp_1" else "buf_4"]
        for j, (pin, (dx, dy)) in enumerate(zip(pins, offsets, strict=True)):
            out.append(L.xschem_instance("devices/lab_pin.sym", x + dx, y + dy, f"name=p{i}_{j} lab={pin}"))
    for i, port in enumerate(PORTS.split()):
        kind = "opin" if port in OUTPUTS else "ipin"
        out.append(L.xschem_instance(f"devices/{kind}.sym", i * 200, 0, f"name=port{i} lab={port}"))
    return "\n".join(out) + "\n"


def inventory():
    counts = Counter(c for _, c, _ in source_cells())
    for _ in ARMS:
        counts.update(c for _, c, _ in track.instances())
    return counts


def deck(pdk, duty):
    # Specify the duty at half supply including the finite rise and fall.
    pw = 40 * duty / 100 - 0.1
    out = [f"* {CID} loaded source, REF at 25 MHz and {duty}% duty",
           *[L.extract_subckt(pdk, CELLS, cell) for cell in sorted(inventory())],
           source(), track.dut(), "VDD VDD 0 @VDD@",
           f"VRESETB RESETB 0 {L.step_pwl(NORMAL['enable_s'], SLEW_S, '@VDD@')}",
           f"XGEN {PORTS.replace('GND', '0')} phase_cal"]
    for (arm, pin), start in zip(ARMS.items(), (10, 12), strict=True):
        out += [f"V{pin} {pin} 0 PULSE(0 @VDD@ {start}n 100p 100p {pw:g}n 40n)",
                f"X{arm} {pin} CAL CAL_MODE CAL_ACQ CAL_REL RESETB {arm}_acq {arm}_rel VDD 0 phase_win_trkcal",
                *[f"C{arm}_{tap} {arm}_{tap} 0 {LOAD_F:g}" for tap in ("acq", "rel")]]
    return "\n".join(out) + "\n"


def manifest(duty):
    m = track.manifest("rising")
    m["candidate_id"] = f"{CID}-d{duty}"
    m["inventory"]["cells"] = [
        dict(name=CELLS + c, drive=c.rsplit("_", 1)[1], stage=f"{n} instances")
        for c, n in sorted(inventory().items())]
    m["inventory"]["taps"] = ["ref_acq", "ref_rel", "fb_acq", "fb_rel"]
    m["windows"] = NORMAL
    me = m["measurement"]
    for tap in ("acq", "rel"):
        me[tap].update(input="ref", tap=f"ref_{tap}")
    for k in ("tick", "raw"):
        me[k]["signal"] = "ref"
    me["startup"]["signal"] = "resetb"
    me["calibration"] = dict(launch="cal", mode="cal_mode", sample_start_s=8e-9, code_read_s=44e-9,
                             clocks={tap: f"cal_{tap}" for tap in ("acq", "rel")},
                             arms={arm: pin.lower() for arm, pin in ARMS.items()}, taps=track.TAPS)
    return m


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    L.add_pdk_arg(ap)
    pdk = Path(ap.parse_args().pdk_spice).read_text()
    timing = ROOT / "design/lock-detector/timing"
    (timing / "netlist/phase_cal.spice").write_text(source())
    (timing / "phase_cal.sch").write_text(schematic())
    out = ROOT / "sim/lockdet-timing/cal"
    (out / "candidates").mkdir(parents=True, exist_ok=True)
    index = L.index_header("sky130-pll.lockdet-timing.cal-index/1",
                           "design/lock-detector/timing/gen_phase_cal.py",
                           dict(period_s=40e-9, slew_s=SLEW_S, threshold_v=THR_V, load_f=LOAD_F), candidates={})
    for duty in (30, 70):
        m = manifest(duty)
        cid = m["candidate_id"]
        files = {"netlist": (f"candidates/{cid}.spice", deck(pdk, duty)),
                 "manifest": (f"candidates/{cid}.json", json.dumps(m, sort_keys=True, indent=1) + "\n")}
        entry = index["candidates"][cid] = {}
        for key, (name, content) in files.items():
            (out / name).write_text(content)
            entry[key] = name
            entry[key + "_sha256"] = hashlib.sha256(content.encode()).hexdigest()
    (out / "manifest.json").write_text(json.dumps(index, sort_keys=True, indent=1) + "\n")


if __name__ == "__main__":
    main()
