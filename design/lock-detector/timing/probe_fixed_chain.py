#!/usr/bin/env python3
"""Single-corner LOCAL probes of the committed `trk` rising deck (DR-020).

One `klt sim --backend local` run per call: an engineering check, not an
evidence record (those come from sim/run_locktiming.py on the batch fleet).
The deck and reducer are the committed ones; the options change one thing each.

  python3 design/lock-detector/timing/probe_fixed_chain.py ss 125 1.62
  python3 design/lock-detector/timing/probe_fixed_chain.py ss 125 1.62 --rel-stages 101
  python3 design/lock-detector/timing/probe_fixed_chain.py ss -40 1.62 --period-ns 40 --high-ns 27.9
"""
import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "sim"))
from harness import locktiming as L  # noqa: E402
from harness import locktiming_cli as C  # noqa: E402

PHASE = ROOT / "sim/lockdet-timing/phase/candidates"
BUF = "sky130_fd_sc_hd__buf_4"


def release_chain(stages):
    lines, previous = [], "IN"
    for i in range(1, stages + 1):
        node = "REL" if i == stages else f"rel{i}"
        lines.append(f"XREL{i} {previous} GND GND VDD VDD {node} {BUF}")
        previous = node
    return lines


def deck(text, a):
    if a.rel_stages:
        lines = text.splitlines()
        first = next(i for i, x in enumerate(lines) if x.startswith("XREL1 "))
        kept = [x for x in lines if not x.startswith("XREL")]
        text = "\n".join(kept[:first] + release_chain(a.rel_stages) + kept[first:]) + "\n"
    if a.period_ns:
        text, n = re.subn(r"^VIN .*$", "VIN IN 0 PULSE(0 @VDD@ 1.5e-07 1e-10 1e-10 "
                          f"{a.high_ns:g}n {a.period_ns:g}n)", text, flags=re.M)
        assert n == 1
    return text


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("process")
    ap.add_argument("temp_c", type=float)
    ap.add_argument("vdd_v", type=float)
    ap.add_argument("--rel-stages", type=int)
    ap.add_argument("--period-ns", type=float)
    ap.add_argument("--high-ns", type=float)
    ap.add_argument("--stop-ns", type=float, default=300.0,
                    help="transient stop; the committed window ends at 800 ns")
    ap.add_argument("--klt", default="klt")
    a = ap.parse_args()
    if (a.period_ns is None) != (a.high_ns is None):
        ap.error("--period-ns and --high-ns go together")
    cand = C.load_candidate(f"{PHASE / 'trk-rising.json'}={PHASE / 'trk.spice'}")
    cand["netlist"] = deck(cand["netlist"], a)
    cand["manifest"]["windows"]["window_stop_s"] = a.stop_ns * 1e-9
    [item] = C.plan([cand], [(a.process, a.temp_c, a.vdd_v)])
    with tempfile.TemporaryDirectory(prefix="probe-fixed-chain-") as tmp:
        work = Path(tmp)
        body = C.body_for(cand, a.vdd_v)
        (work / C.K.NET_NAME).write_text(body)
        req = C.build_group_request(cand, item["group"])
        del req["batch"]
        (work / C.K.REQUEST_NAME).write_text(json.dumps(req))
        proc = subprocess.run([a.klt, "sim", str(work / C.K.REQUEST_NAME), "-o", str(work / "out"),
                               "--backend", "local", "--format", "json"],
                              capture_output=True, text=True, timeout=900, env={**os.environ, "OMP_NUM_THREADS": "1"})
        report = json.loads(proc.stdout)
        res = {"report": report, "gdir": work, "job": {"failure": None}}
        [point] = C.points_from_report(item, res)
        row = L.reduce_point(cand["manifest"], point)
        out = {"coord": point["coord"], "deck_sha256": C.R.sha256_bytes(body.encode()),
               "engine_version": report.get("environment", {}).get("engine_version"),
               "status": row["status"], "w_acq_s": row.get("w_acq_s"), "w_rel_s": row.get("w_rel_s")}
        if a.period_ns:
            # Level of REL at each input rise: high there means the previous cycle's pulse.
            waves = point["waveforms"]
            vin, rel, half = waves["in"], waves["rel"], a.vdd_v / 2
            start, stop = 1.6e-07, a.stop_ns * 1e-9
            rises = L.crossings(vin["t"], vin["v"], half, "rising", start, stop)
            falls = L.crossings(rel["t"], rel["v"], half, "falling", start, stop)
            ups = L.crossings(rel["t"], rel["v"], half, "rising", start, stop)
            edge = next(t for t in rises if t >= 1.9e-07)
            fall = next(t for t in falls if t > edge - a.period_ns * 1e-9 + a.high_ns * 1e-9)
            out["capture"] = {"input_rise_s": edge, "rel_previous_fall_s": fall,
                              "rel_current_rise_s": next(t for t in ups if t > edge),
                              "rel_high_at_input_rise": fall > edge}
        print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
