#!/usr/bin/env python3
"""Print a local engineering probe deck, or reduce its wrdata dump (no fleet record)."""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "sim"))
from harness import locktiming_cal as C, locktiming_cli as cli, pdk
from harness.measure_waveform import parse_wrdata_columns

POINTS = {"tt": (27, 1.80), "ss": (-40, 1.62), "ff": (-40, 1.98)}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("process", choices=POINTS)
    ap.add_argument("duty", type=int, choices=(30, 70))
    ap.add_argument("--wave", type=Path, help="reduce this local wave.dat instead of printing the deck")
    args = ap.parse_args()
    candidate = Path(__file__).resolve().parent / "candidates" / f"cal-s25-d{args.duty}"
    c = cli.load_candidate(f"{candidate}.json={candidate}.spice")
    m = c["manifest"]
    temp, vdd = POINTS[args.process]
    if args.wave:
        header, data = args.wave.read_text().split("\n", 1)
        axis, *vectors = header.lower().split()
        names = [v.removeprefix("v(").removesuffix(")") for v in vectors]
        if axis != "time" or sorted(names) != cli.required_traces(m):
            ap.error("wave.dat must contain time and every requested voltage exactly once")
        t, columns = parse_wrdata_columns(data, len(names))
        waves = {n: dict(t=t, v=v) for n, v in zip(names, columns, strict=True)}
        row = C.reduce_row(m, dict(coord=dict(process=args.process, temp_c=temp, vdd_v=vdd),
                                   waveforms=waves, sim_ok=True, reason=None))
        print(json.dumps(dict(duty_percent=args.duty, netlist_sha256=c["netlist_sha256"],
                              manifest_sha256=c["manifest_sha256"], row=row), indent=1))
        return
    chip = pdk.resolve(ROOT)
    if chip.resolved_commit != chip.pinned_commit:
        ap.error("local probe requires the resolved, pinned PDK")
    print(c["netlist"].replace("@VDD@", f"{vdd:g}"), end="")
    print(f'.lib "{chip.ngspice_lib}" {args.process}\n.temp {temp}')
    spec = m["measurement"]["calibration"]
    names = ["ref", "fbclk", "resetb", "cal", "cal_mode", *spec["clocks"].values()]
    for arm in ("ref", "fb"):
        names.extend(f"{arm}_{tap}" for tap in ("acq", "rel"))
    for arm in ("ref", "fb"):
        for tap in ("acq", "rel"):
            names.extend(C.bank_nodes(arm, tap, spec["taps"]))
    vectors = " ".join(f"v({n})" for n in names)
    print(f".save {vectors}\n.control\nset num_threads=1\ntran 20p 105n")
    print(f"set wr_singlescale\nset wr_vecnames\nset numdgt=15\nwrdata wave.dat {vectors}\nquit\n.endc\n.end")


if __name__ == "__main__":
    main()
