#!/usr/bin/env python3
"""Single-corner LOCAL probes of the committed `trk` rising deck (DR-020).

One `klt sim --backend local` run per call: an engineering check, not an
evidence record (those come from sim/run_locktiming.py on the batch fleet).
The deck, manifest thresholds and delay measurement are the committed ones; the
options change one thing each. Only the two first-edge delays are measured (the
campaign reducer also needs a second input rise for its stimulus period).

Exit status 1 if the simulator fails, either width is absent in the first
input cycle, or the capture check cannot find the REL transitions in order.

  python3 design/lock-detector/timing/probe_fixed_chain.py ss 125 1.62
  python3 design/lock-detector/timing/probe_fixed_chain.py ss 125 1.62 --rel-stages 101
  python3 design/lock-detector/timing/probe_fixed_chain.py ss -40 1.62 --period-ns 40 --high-ns 27.9
"""
import argparse
import bisect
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
    if a.rel_stages is not None:
        lines = text.splitlines()
        first = next(i for i, x in enumerate(lines) if x.startswith("XREL1 "))
        kept = [x for x in lines if not x.startswith("XREL")]
        text = "\n".join(kept[:first] + release_chain(a.rel_stages) + kept[first:]) + "\n"
    if a.period_ns:
        text, n = re.subn(r"^VIN .*$", "VIN IN 0 PULSE(0 @VDD@ 1.5e-07 1e-10 1e-10 "
                          f"{a.high_ns:g}n {a.period_ns:g}n)", text, flags=re.M)
        assert n == 1
    return text


def level(wave, at):
    """Linearly interpolated value of `wave` at time `at`."""
    t, v = wave["t"], wave["v"]
    i = bisect.bisect_left(t, at)
    if not 0 < i < len(t):
        raise ValueError(f"time {at:g} s is outside the waveform")
    return v[i - 1] + (v[i] - v[i - 1]) * (at - t[i - 1]) / (t[i] - t[i - 1])


def capture(waves, manifest, period_s, start_s):
    """REL as a flop on the second input rise would see it, attributed by cycle.

    REL is sampled at that rise. The outcome is named only if the previous
    cycle's REL rise and fall and the current cycle's rise all exist in order
    (assumes the rising delay is shorter than the period); otherwise it is a
    `missing_*` measurement failure.
    """
    me = manifest["measurement"]["rel"]
    vin, rel, thr = waves[me["input"]], waves[me["tap"]], me["threshold_v"]
    rises = L.crossings(vin["t"], vin["v"], thr, "rising", start_s)
    if len(rises) < 2:
        return {"outcome": "missing_input_rise"}
    previous, edge = rises[0], rises[1]
    ups = L.crossings(rel["t"], rel["v"], thr, "rising", previous)
    falls = L.crossings(rel["t"], rel["v"], thr, "falling", previous)
    out = {"input_rise_s": edge, "rel_high_at_input_rise": level(rel, edge) >= thr}
    before = [t for t in ups if t < edge]
    current = [t for t in ups if edge < t < edge + period_s]
    if len(before) != 1:
        return {**out, "outcome": "missing_previous_pulse"}
    if len(current) != 1:
        return {**out, "outcome": "missing_current_pulse"}
    fall = [t for t in falls if before[0] < t < current[0]]
    if len(fall) != 1:
        return {**out, "outcome": "missing_previous_fall"}
    return {**out, "rel_previous_rise_s": before[0], "rel_previous_fall_s": fall[0],
            "rel_current_rise_s": current[0],
            "outcome": "previous_cycle_high" if out["rel_high_at_input_rise"] else "low_at_capture"}


def measure(manifest, point, period_s=None):
    """(result fields, ok) for one simulated point. Never reports a silent null."""
    out = {"status": "ok", "w_acq_s": None, "w_rel_s": None}
    if not point["sim_ok"]:
        return {**out, "status": "sim_failed", "reason": point.get("reason")}, False
    win, waves = manifest["windows"], point["waveforms"]
    for arm in ("acq", "rel"):
        try:
            out[f"w_{arm}_s"] = L.delay(waves, manifest["measurement"][arm], win, same_cycle=True)
        except L.LockTimingError as e:
            out["status"], out["reason"] = "width_absent", f"{arm}: {e}"
        except (L._Absent, L._Unsettled) as e:
            out["status"], out["reason"] = "width_absent", f"{arm}: {type(e).__name__.strip('_')}"
    ok = out["status"] == "ok"
    if period_s:
        out["capture"] = capture(waves, manifest, period_s, win["window_start_s"])
        ok = ok and not out["capture"]["outcome"].startswith("missing_")
    return out, ok


def run_local(klt, work):
    cmd = [klt, "sim", str(work / C.K.REQUEST_NAME), "-o", str(work / "out"),
           "--backend", "local", "--format", "json"]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=900,
                          env={**os.environ, "OMP_NUM_THREADS": "1"})
    if proc.returncode not in (0, 4):
        raise C.RunnerError(f"klt sim exited {proc.returncode}\n{proc.stderr}".strip())
    report = json.loads(proc.stdout)
    if not isinstance(report, dict):
        raise C.RunnerError("expected a klt sim report object")
    if proc.returncode == 4 and not C.waveform_only_exit(report):
        raise C.RunnerError("klt sim exited 4 without a passing waveform-only report")
    return report


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("process")
    ap.add_argument("temp_c", type=float)
    ap.add_argument("vdd_v", type=float)
    ap.add_argument("--rel-stages", type=int)
    ap.add_argument("--period-ns", type=float)
    ap.add_argument("--high-ns", type=float)
    ap.add_argument("--stop-ns", type=float,
                    help="transient stop; default 175, or 150 + 2 periods for the capture check "
                         "(the committed window ends at 800 ns)")
    ap.add_argument("--klt", default="klt")
    a = ap.parse_args(argv)
    if a.rel_stages is not None and a.rel_stages <= 0:
        ap.error("--rel-stages must be a positive integer")
    if (a.period_ns is None) != (a.high_ns is None):
        ap.error("--period-ns and --high-ns go together")
    if a.stop_ns is None:
        a.stop_ns = 150 + 2 * a.period_ns if a.period_ns else 175.0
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
        try:
            report = run_local(a.klt, work)
            failure = None
        except (OSError, subprocess.TimeoutExpired, ValueError, C.RunnerError) as exc:
            report, failure = {}, str(exc)
        res = {"report": report, "gdir": work, "job": {"failure": failure}}
        [point] = C.points_from_report(item, res)
        fields, ok = measure(cand["manifest"], point,
                             a.period_ns * 1e-9 if a.period_ns else None)
        print(json.dumps({"coord": point["coord"], "deck_sha256": C.R.sha256_bytes(body.encode()),
                          "engine_version": report.get("environment", {}).get("engine_version"),
                          **fields}, indent=1))
        return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
