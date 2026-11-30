#!/usr/bin/env python3
"""Derive per-corner VCTRL tables for the graded issue-#422 campaigns.

Reads a `sim/vco-2x-iq-scan/records/<id>.md` swept-axis table (VCTRL vs f_out
per PVT point) and, for each point and each target output frequency, estimates
the VCTRL that gives it by a local quadratic through ln(f) vs VCTRL on the
three oscillating scan samples nearest the target. It then emits a short
bracket (`estimate + offsets`) so the graded campaign *measures* a few
neighbouring VCTRL values and grades the one inside the frequency band: the
estimate only chooses where to look, it is never the evidence.

    python3 make_vctrl_tables.py RECORD.md --target-hz 25e6 --offsets=-0.006,0,0.006 \
        --apply sim/vco-2x-iq-25mhz/testbench/tb.json

Stdlib only. Without --apply it prints the table as JSON.

The swept-axis table is read through `sim/analysis_common.parse_swept_table`,
the parser every `analysis/` script shares, so a record without one is refused
rather than read as an empty table. Every corner the table mentions is
reported: one with fewer than three oscillating samples -- none at all
included -- is listed on stderr and makes the exit status nonzero; it is
never silently dropped.

Exit status: 0 every corner got an estimate; 1 at least one corner has fewer
than three oscillating samples; 2 the record has no readable swept-axis table,
or the manifest passed to --apply cannot be read or written.
"""
import argparse
import json
import math
import sys
from pathlib import Path

# `sim/analysis_common.py` holds the helpers every analysis script shares. These
# scripts are run directly and also loaded by path via importlib (sim/tests),
# so `sim/` goes on sys.path explicitly rather than relying on script-directory
# insertion.
_SIM_DIR = Path(__file__).resolve().parents[2]
if str(_SIM_DIR) not in sys.path:
    sys.path.insert(0, str(_SIM_DIR))

from analysis_common import AnalysisError, parse_swept_table  # noqa: E402


def parse_scan(text):
    """`{corner_id: [(vctrl, f_hz), ...]}` from the record's swept-axis table.

    Every corner the table mentions is a key, holding its oscillating samples
    only: a point that never oscillated is present with `[]` rather than
    absent, so the caller reports it instead of losing it.
    """
    pts = {}
    for row in parse_swept_table(text):
        cid = f"{row['corner']}_{row['temp_c']:g}c_{row['supply_v']:.2f}v"
        pts.setdefault(cid, [])
        if row["oscillating"] and row["freq_hz"] is not None:
            pts[cid].append((row["vctrl_v"], row["freq_hz"]))
    return {k: sorted(set(v)) for k, v in pts.items()}


def estimate_vctrl(samples, target_hz):
    """Local quadratic (Lagrange) through ln f over the 3 samples nearest the target."""
    if len(samples) < 3:
        return None
    lt = math.log(target_hz)
    ordered = sorted(samples, key=lambda s: abs(math.log(s[1]) - lt))[:3]
    xs = [math.log(f) for _, f in ordered]  # interpolate V as a function of ln f
    ys = [v for v, _ in ordered]
    total = 0.0
    for i in range(3):
        term = ys[i]
        for j in range(3):
            if i != j:
                term *= (lt - xs[j]) / (xs[i] - xs[j])
        total += term
    lo, hi = min(ys), max(ys)
    span = hi - lo
    return min(max(total, lo - span), hi + span)


def read_manifest(path):
    """The parsed `--apply` manifest: a JSON object with a `measure.sweep`
    object in it, which is the only part of it `main()` writes into.

    Anything else raises `AnalysisError`, so it is reported like an unreadable
    record instead of ending the run in a traceback: `json.load` raises
    `JSONDecodeError` or `UnicodeDecodeError` (both `ValueError`) on text that
    is not JSON, and a missing key or a level that is not an object raises
    `KeyError` / `TypeError` on the subscript.
    """
    try:
        with path.open() as fh:
            d = json.load(fh)
    except ValueError as e:
        raise AnalysisError(f"{path}: manifest is not valid JSON ({e})") from e
    try:
        sweep = d["measure"]["sweep"]
    except (KeyError, TypeError) as e:
        raise AnalysisError(
            f"{path}: manifest has no measure.sweep to write into ({e!r})"
        ) from e
    if not isinstance(sweep, dict):
        raise AnalysisError(f"{path}: manifest measure.sweep is not an object")
    return d


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("record")
    ap.add_argument("--target-hz", type=float, required=True)
    ap.add_argument("--offsets", default="-0.006,0,0.006")
    ap.add_argument("--apply", metavar="TB_JSON")
    a = ap.parse_args(argv)
    offsets = [float(x) for x in a.offsets.split(",")]
    table, missing = {}, []
    try:
        scan = parse_scan(Path(a.record).read_text())
        for cid, samples in sorted(scan.items()):
            est = estimate_vctrl(samples, a.target_hz)
            if est is None:
                missing.append(cid)
                continue
            table[cid] = [round(est + o, 4) for o in offsets]
        if missing:
            print(f"no estimate (fewer than 3 oscillating samples): {missing}", file=sys.stderr)
        if a.apply:
            tb_json = Path(a.apply)
            d = read_manifest(tb_json)
            d["measure"]["sweep"]["values"] = [round(0.8 + o, 4) for o in offsets]
            d["measure"]["sweep"]["per_point"] = table
            with tb_json.open("w") as fh:
                json.dump(d, fh, indent=2)
                fh.write("\n")
        else:
            print(json.dumps(table, indent=1))
    except (AnalysisError, OSError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(main())
