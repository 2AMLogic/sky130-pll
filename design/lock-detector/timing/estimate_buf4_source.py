#!/usr/bin/env python3
"""Estimate, not a simulation: a `buf_4`-timed source for `trkcal` (issue #899).

Inputs are committed records only. Model, at each of ff/tt/ss:

  I(N) = N*d + delta        sample interval of an N-stage source. d is one
                            `trk` release stage. delta is what the `cal-s25`
                            loaded sample clock adds beyond its own chain.
  tap  = floor((I - c)/s)   s is the width per tap in `cal-s25`; c is bounded
                            by every (interval, tap) pair observed.
  W    = W_obs + (tap - tap_obs)*s      separately for REF and FBCLK.

A source count is "certain" when every c allowed by the bound stays in band,
"possible" when some choice does. No hot (125 C) calibration data exists.
"""
import json
import math
from pathlib import Path

SIM = Path(__file__).resolve().parents[3] / "sim/lockdet-timing"
CAL = SIM / "cal/records/lt-20261229-073009-159388.json"
TRK = SIM / "phase/records/lt-20261229-102207-069213.json"
POINTS = {"ff": ("ff", -40.0, 1.98), "tt": ("tt", 27.0, 1.8), "ss": ("ss", -40.0, 1.62)}
BANDS = {"acq": (1.5, 4.0), "rel": (4.5, 10.0)}
CAL_STAGES = {"acq": 10, "rel": 31}  # gen_phase_cal.STAGES
TRK_REL_STAGES = 100
# Local trkcal probes with ideal intervals (DESIGN.md): interval ns -> tap.
IDEAL = {"ff": ((1.8, 4), (5.5, 13)), "tt": ((1.8, 3), (5.5, 9)), "ss": ((1.8, 2), (5.5, 6))}
ARMS = ("ref", "fb")


def rows(path):
    [candidate] = [c for c in json.loads(path.read_text())["candidates"]
                   if not c["candidate_id"].endswith("d70")]
    return {tuple(r["coord"][k] for k in ("process", "temp_c", "vdd_v")): r for r in candidate["rows"]}


def model():
    cal, trk, out = rows(CAL), rows(TRK), {}
    for name, coord in POINTS.items():
        c = cal[coord]["calibration"]
        interval = {t: v * 1e9 for t, v in c["intervals_s"].items()}
        outs = {k: (v["tap"], v["rising_widths_s"][0] * 1e9) for k, v in c["outputs"].items()}
        step = (outs["ref_rel"][1] - outs["ref_acq"][1]) / (outs["ref_rel"][0] - outs["ref_acq"][0])
        chain = (interval["rel"] - interval["acq"]) / (CAL_STAGES["rel"] - CAL_STAGES["acq"])
        delta = interval["acq"] - CAL_STAGES["acq"] * chain
        seen = list(IDEAL[name]) + [(interval[k.split("_")[1]], tap) for k, (tap, _) in outs.items()]
        lo = max(i - (tap + 1) * step for i, tap in seen)
        hi = min(i - tap * step for i, tap in seen)
        assert lo < hi, f"{name}: observations contradict the tap model"
        out[name] = dict(d=trk[coord]["w_rel_s"] * 1e9 / TRK_REL_STAGES, delta=delta,
                         step=step, c=(lo, hi), outs=outs)
    return out


def predict(p, arm_name, stages):
    """-> (interval_ns, possible taps, {arm: (min_w, max_w)}) for one sample clock."""
    interval = stages * p["d"] + p["delta"]
    first, last = (math.floor((interval - c) / p["step"]) for c in (p["c"][1], p["c"][0]))
    taps = [min(max(t, 0), 15) for t in range(first, last + 1)]
    widths = {}
    for arm in ARMS:
        tap_obs, w_obs = p["outs"][f"{arm}_{arm_name}"]
        widths[arm] = tuple(w_obs + (t - tap_obs) * p["step"] for t in (taps[0], taps[-1]))
    return interval, sorted(set(taps)), widths


def stage_counts(m, tap):
    """-> (certain, possible) source stage counts for one sample clock."""
    lo, hi = BANDS[tap]
    certain, possible = [], []
    for n in range(1, 201):
        per_point = []
        for p in m.values():
            _, _, w = predict(p, tap, n)
            per_point.append([(w["ref"][i], w["fb"][i]) for i in (0, 1)])
        if all(lo <= v <= hi for ends in per_point for pair in ends for v in pair):
            certain.append(n)
        if all(any(all(lo <= v <= hi for v in pair) for pair in ends) for ends in per_point):
            possible.append(n)
    return certain, possible


def main():
    m = model()
    for name, p in m.items():
        print(f"{name}: d={p['d']:.5f} delta={p['delta']:.3f} step={p['step']:.4f} "
              f"c=({p['c'][0]:.3f}, {p['c'][1]:.3f}]")
    for tap in BANDS:
        certain, possible = stage_counts(m, tap)
        print(f"{tap}: certain N={certain} possible N={possible}")
        for n in sorted({*(certain or possible)[:1], *(certain or possible)[-1:]}):
            for name, p in m.items():
                i, taps, w = predict(p, tap, n)
                text = " ".join(f"{a}={w[a][0]:.3f}..{w[a][1]:.3f}" for a in ARMS)
                print(f"  N={n} {name}: I={i:.3f} taps={taps} {text}")


if __name__ == "__main__":
    main()
