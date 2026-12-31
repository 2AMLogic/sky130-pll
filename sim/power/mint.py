#!/usr/bin/env python3
"""Mint an append-only power-campaign evidence record from `klt sim` reports (issue #233).

Inputs: one `klt sim --format json` report per block (`vco`, `divider-n4`,
`divider-n64`, `pfd-cp`, `clk-buf`), each produced from
`sim/power/testbench/<block>.request.json` (`vco`: one per window group,
`vco.<group>.request.json`) and each pointing (via
`corners[].artifacts.waveform`) at the per-corner waveform JSON it
downloaded. This module never simulates; it reduces those artifacts with
`sim/power/reduce.py`, rolls the blocks up, and writes:

    sim/power/records/<record-id>.md              the evidence record
    sim/power/reports/<record-id>/<block>.report.json   the klt reports, verbatim
    sim/power/reports/<record-id>/reduced.json    every reduced stage, machine-readable
    sim/power/netlist-snapshots/<record-id>/      the inputs that were simulated

Waveform dumps themselves are NOT committed (sim/README.md's retention policy).
A record is never edited; a re-run mints a new one (`--supersedes <id>`, or a
comma-separated list when one run re-measures several records, issue #686).
Every id named must be a record in `sim/power/records/`, or nothing is written.

    python3 sim/power/mint.py --reports-dir DIR [--supersedes ID[, ID...]]
        [--subset-reason TEXT] [--record-id ID] [--dry-run]

DIR holds `<block>.report.json` for every block, or -- when the block was run as
batch-fleet shards (`sim/power/shard.py`) -- `<block>.shard<NN>.report.json` for
every shard. Shard reports are merged into one per-block report (corner lists
concatenated; a duplicated or missing PVT point is an error, so a merge can
never silently claim the 45-point grid) and copied verbatim into the record.

Provenance: the record layout (Record ID / Claim / Spec row(s) / Netlist
provenance / Environment provenance / Corner matrix run / Methodology /
Result) follows sim/README.md and sim/harness/report.py in this repo, so
measurements/aggregate.py reads it unchanged.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
if str(HERE.parent) not in sys.path:  # `harness` is a sibling package, not installed
    sys.path.insert(0, str(HERE.parent))

import reduce as R  # noqa: E402
from harness import report as report_mod  # noqa: E402  (shared sha256 + git provenance helpers)
from harness.records_guard import RecordsGuardError, supersedes_ids  # noqa: E402

BLOCKS = ["vco", "divider-n4", "divider-n64", "pfd-cp", "clk-buf"]
F_REF_OUT_HZ = 100e6  # the gf180-pll reference point for row 12
F_LOCK_OUT_HZ = 250e6  # sim/pll-lock's closed-loop operating point
TYPICAL = ("tt", 1.80, 27.0)
CLK_STAGE = "f100m"
# Control: stages this run shares with an earlier record must agree with it.
CONTROL_RECORD = "20261221-065515-23e807a"
# 23e807a is a re-render of this run; its stage measurements live here.
CONTROL_REDUCED = HERE / "reports" / "20261221-062409-3d1ce82" / "reduced.json"
CARRY_SNAPSHOT = HERE / "netlist-snapshots" / "20261221-062409-3d1ce82"
# Blocks whose netlist and stimulus this campaign did not change, so their
# measurements may be carried forward (`--carry`) instead of re-simulated.
CARRIABLE = ["divider-n4", "divider-n64", "pfd-cp"]
CONTROL_CORNERS = [TYPICAL, ("ff", 1.62, 125.0), ("fs", 1.98, -40.0)]
CONTROL_TOL = 0.01  # relative, on supply current and on frequency
ROLLUPS = [
    # (key, label, divider block, divider stage, pfd stage, pfd f_ref)
    ("N4", "N=4, 25 MHz reference", "divider-n4", "f100m", "25m_lock", "25 MHz"),
    ("N64", "N=64, 1 MHz reference", "divider-n64", "f100m", "1m_lock", "1 MHz"),
]

SPEC_ROW_NOTE = (
    "spec/target-spec.md row 12 (Power: 'a budget at a stated frequency'). Row 12 is "
    "DRAFT and this record ratifies nothing and proposes no number: it supplies the "
    "measured sky130 per-block supply current and power, at stated frequencies, that a "
    "future decision record would have to argue a budget from. Rows 1, 19 and 20 "
    "define the PVT grid it was measured on."
)


# --------------------------------------------------------------------------- #
# collection
# --------------------------------------------------------------------------- #


def load_block_reports(reports_dir: Path, block: str) -> tuple[dict, list[Path]]:
    """The block's merged klt report and the report files it came from."""
    single = reports_dir / f"{block}.report.json"
    shards = sorted(reports_dir.glob(f"{block}.shard[0-9][0-9].report.json"))
    if single.is_file() and shards:
        raise SystemExit(f"{block}: both {single.name} and shard reports present; keep one")
    if single.is_file():
        return json.loads(single.read_text()), [single]
    if not shards:
        raise SystemExit(f"missing {single} (or {block}.shard<NN>.report.json)")
    docs = [json.loads(p.read_text()) for p in shards]
    for d in docs:  # which netlist a corner ran decides its stage table
        name = str((d.get("netlist") or {}).get("path") or "")
        for c in d.get("corners", []):
            c["_netlist"] = Path(name).name
    merged = dict(docs[0])
    corners = [c for d in docs for c in d.get("corners", [])]
    ids = [c["corner_id"] for c in corners]
    dup = sorted({i for i in ids if ids.count(i) > 1})
    if dup:
        raise SystemExit(f"{block}: PVT point(s) in more than one shard: {', '.join(dup)}")
    merged["corners"] = corners
    merged["corner_count"] = len(corners)
    merged["status"] = "pass" if all(d.get("status") == "pass" for d in docs) else "fail"
    jobs = [r for r in ((d.get("environment") or {}).get("remote") for d in docs) if r]
    merged["environment"] = {**(docs[0].get("environment") or {}), "remote_jobs": jobs}
    klts = sorted({str((d.get("provenance") or {}).get("klt_version")) for d in docs})
    merged["provenance"] = {**(docs[0].get("provenance") or {}), "klt_version": ", ".join(klts)}
    return merged, shards


def corner_key(c: dict) -> tuple:
    vdd = next(iter(c["supply_v"].values()))
    return (c["process"], round(float(vdd), 3), float(c["temperature_c"]))


def corner_stages_doc(block: str, netlist: str, key: tuple, stages_doc: dict) -> dict:
    """The stage table of the netlist a corner ran: the block's own, or that of
    the corner's window group. Anything else stops the mint, because another
    table's windows would average the wrong time ranges without raising."""
    groups = stages_doc.get("groups", {})
    if netlist == f"{block}.body.spice" or (not netlist and not groups):
        return stages_doc
    process, _vdd, temp = key
    group = f"{process}_{'m' if temp < 0 else ''}{abs(int(temp))}"
    if netlist == f"{block}.{group}.body.spice" and group in groups:
        return {**stages_doc, "stages": groups[group]}
    raise SystemExit(
        f"{block}: corner {process}/{temp:g}C ran netlist '{netlist}', which is neither "
        f"{block}.body.spice nor a window group '{group}' in the stage table")


def reduce_block(block: str, report: dict, stages_doc: dict) -> dict:
    """{corner_key: {"stages": {id: StageResult}, "status", "errors": [...]}}"""
    out = {}
    for c in report.get("corners", []):
        key = corner_key(c)
        entry = {"status": c.get("status"), "stages": {}, "errors": [], "xchk": {}}
        for m in c.get("measurements", []):
            if m["name"].startswith("i_xchk_") and m.get("value") is not None:
                entry["xchk"][m["name"][len("i_xchk_"):]] = -float(m["value"])
        netlist = c.get("_netlist") or Path(
            str((report.get("netlist") or {}).get("path") or "")).name
        doc = corner_stages_doc(block, netlist, key, stages_doc)
        wf = (c.get("artifacts") or {}).get("waveform")
        if not wf or not Path(wf).is_file():
            entry["errors"].append("no waveform artifact for this corner")
        else:
            try:
                wave = R.load_waveform(wf)
                for r in R.reduce_point(wave, doc, supply_v=key[1]):
                    entry["stages"][r.stage_id] = r
            except (R.PowerError, KeyError, ValueError) as exc:
                entry["errors"].append(f"waveform reduction failed: {exc}")
        out[key] = entry
    return out


def carry_block(block: str, reference: dict) -> dict:
    """`reduce_block`'s result for a block taken from the earlier run's stage
    measurements. Refused unless the netlist, stage table and request are
    byte-identical to what that run simulated."""
    for suffix in ("body.spice", "stages.json", "request.json"):
        name = f"{block}.{suffix}"
        if (HERE / "testbench" / name).read_bytes() != (CARRY_SNAPSHOT / name).read_bytes():
            raise SystemExit(f"--carry {block}: {name} differs from the simulated snapshot")
    out = {}
    for e in reference[block].values():
        stages = {
            sid: R.StageResult(
                sid, "idle" if sid == "idle" else "active", sid, v["ok"],
                reason=v["reason"], i_a=v["i_a"], p_w=v["p_w"], f_hz=v["f_hz"],
                window=tuple(v["window_s"]) if v["window_s"] else None,
                cycles=v["cycles"], edges_in_window=v["edges"])
            for sid, v in e["stages"].items()
        }
        out[(e["process"], round(float(e["vdd"]), 3), float(e["temp_c"]))] = {
            "status": None, "stages": stages, "errors": e["errors"], "xchk": {}}
    return out


def stage_i(data: dict, key: tuple, sid: str):
    e = data.get(key)
    if not e:
        return None
    r = e["stages"].get(sid)
    return r.i_a if r is not None and r.ok else None


def vco_points(data: dict, key: tuple) -> list:
    e = data.get(key)
    if not e:
        return []
    return [(r.f_hz, r.i_a) for r in e["stages"].values()
            if r.kind == "active" and r.ok]


def rollup(all_data: dict, keys: list, f_out: float, spec: tuple) -> dict:
    """Per-corner sum-of-blocks at output frequency `f_out`."""
    _k, _label, div_block, div_stage, pfd_stage, _f = spec
    rows = {}
    for key in keys:
        vdd = key[1]
        vco_a, vco_note = R.interpolate_at_frequency(vco_points(all_data["vco"], key), f_out)
        vco_s = stage_i(all_data["vco"], key, "idle")
        div_a = stage_i(all_data[div_block], key, div_stage)
        div_s = stage_i(all_data[div_block], key, "idle")
        pfd_a = stage_i(all_data["pfd-cp"], key, pfd_stage)
        pfd_s = stage_i(all_data["pfd-cp"], key, "idle")
        buf_a = stage_i(all_data["clk-buf"], key, CLK_STAGE)
        buf_s = stage_i(all_data["clk-buf"], key, "idle")
        parts_a = [vco_a, div_a, pfd_a, buf_a]
        parts_s = [vco_s, div_s, pfd_s, buf_s]
        if None in parts_a or None in parts_s:
            why = [
                f"{n}: {v}" if isinstance(v, str) else f"{n}: active stage not reduced"
                for n, v in (("vco", vco_a if vco_a is not None else vco_note),
                             ("divider", div_a), ("pfd", pfd_a), ("clk_buf", buf_a))
                if v is None or isinstance(v, str)
            ]
            why += [f"{n}: idle stage not reduced" for n, s in
                    (("vco", vco_s), ("divider", div_s), ("pfd", pfd_s),
                     ("clk_buf", buf_s)) if s is None]
            rows[key] = {"ok": False, "reason": "; ".join(why)}
            continue
        i_tot, i_stat = sum(parts_a), sum(parts_s)
        rows[key] = {
            "ok": True, "vdd": vdd,
            "i_total_a": i_tot, "i_static_a": i_stat, "i_dynamic_a": i_tot - i_stat,
            "p_total_w": i_tot * vdd, "p_static_w": i_stat * vdd,
            "p_dynamic_w": (i_tot - i_stat) * vdd,
            "blocks_a": {"vco": vco_a, "divider": div_a, "pfd": pfd_a, "clk_buf": buf_a},
            "bracket_hz": bracket(vco_points(all_data["vco"], key), f_out),
        }
    return rows


def bracket(points: list, f_target: float) -> tuple:
    """The two measured VCO frequencies on either side of `f_target`; None for
    a side with no measured stage."""
    fs = [f for f, _i in points if f is not None]
    return (max((f for f in fs if f <= f_target), default=None),
            min((f for f in fs if f >= f_target), default=None))


def negative_dynamic_lines(rows: dict) -> list:
    """A note for every rolled-up corner whose DERIVED dynamic power is negative.

    That happens when the summed idle-stage current exceeds the summed active-stage
    current: the idle stage is a held-quiescent bias state, not leakage alone, so the
    static/dynamic split does not describe such a corner. The total is the measured
    active-stage sum and is unaffected."""
    neg = sorted((k for k, v in rows.items() if v["ok"] and v["i_dynamic_a"] < 0),
                 key=lambda k: (k[0], k[2], k[1]))
    if not neg:
        return []
    return [
        f"  {len(neg)} corner(s) above show a NEGATIVE derived dynamic power "
        f"({', '.join(key_label(k) for k in neg)}): the summed idle-stage current exceeds "
        "the summed active-stage current there (the idle stage is a held-quiescent bias "
        "state, not leakage alone), so the static/dynamic split does not describe those "
        "corners; the I_total and P_total columns are the measured active-stage sums and "
        "are unaffected.",
        "",
    ]


# --------------------------------------------------------------------------- #
# formatting
# --------------------------------------------------------------------------- #


def fmt_i(a) -> str:
    if a is None:
        return "-"
    if abs(a) < 1e-7:
        return f"{a * 1e9:.2f} nA"
    return f"{a * 1e6:.2f} uA" if abs(a) < 1e-3 else f"{a * 1e3:.3f} mA"


def fmt_p(w) -> str:
    if w is None:
        return "-"
    if abs(w) < 1e-7:
        return f"{w * 1e9:.2f} nW"
    return f"{w * 1e6:.2f} uW" if abs(w) < 1e-3 else f"{w * 1e3:.4f} mW"


def fmt_f(f) -> str:
    if f is None:
        return "-"
    return f"{f / 1e6:.2f} MHz" if f < 1e9 else f"{f / 1e9:.3f} GHz"


def key_label(k: tuple) -> str:
    return f"{k[0]}/{k[2]:g}C/{k[1]:.2f}V"


def summary_rows(rows: dict) -> list:
    ok = {k: v for k, v in rows.items() if v["ok"]}
    out = []
    if TYPICAL in ok:
        out.append(("typical (tt, 27 C, 1.80 V)", TYPICAL, ok[TYPICAL]))
    if ok:
        kmax = max(ok, key=lambda k: ok[k]["p_total_w"])
        kmin = min(ok, key=lambda k: ok[k]["p_total_w"])
        out.append(("maximum total power over the grid", kmax, ok[kmax]))
        out.append(("minimum total power over the grid", kmin, ok[kmin]))
        hot = {k: v for k, v in ok.items() if k[2] == 125.0}
        if hot:
            kh = max(hot, key=lambda k: hot[k]["p_static_w"])
            out.append(("maximum static power (125 C)", kh, hot[kh]))
    return out


def rollup_tables(title: str, rows: dict, full: bool = True) -> list:
    lines = [f"  **{title}**", "",
             "  | Case | Corner | I_total | P_static | P_dynamic (active - idle) | P_total |",
             "  |---|---|---|---|---|---|"]
    for label, k, v in summary_rows(rows):
        lines.append(
            f"  | {label} | {key_label(k)} | {fmt_i(v['i_total_a'])} | {fmt_p(v['p_static_w'])} "
            f"| {fmt_p(v['p_dynamic_w'])} | {fmt_p(v['p_total_w'])} |"
        )
    missing = [k for k, v in rows.items() if not v["ok"]]
    if missing:
        lines.append("")
        lines.append(f"  {len(missing)} corner(s) could not be rolled up (see per-corner table).")
    if full:
        lines += ["", "  Per-corner (all grid points):", "",
                  "  | Corner | VDD (V) | VCO bracket (MHz) | I_vco | I_divider | I_pfd | I_clk_buf "
                  "| P_static | P_dynamic | P_total |",
                  "  |---|---|---|---|---|---|---|---|---|---|"]
        for k in sorted(rows, key=lambda k: (k[0], k[2], k[1])):
            v = rows[k]
            if v["ok"]:
                b = v["blocks_a"]
                lines.append(
                    f"  | {key_label(k)} | {k[1]:.2f} "
                    f"| {' / '.join('-' if f is None else f'{f / 1e6:.1f}' for f in v['bracket_hz'])} "
                    f"| {fmt_i(b['vco'])} | {fmt_i(b['divider'])} | {fmt_i(b['pfd'])} "
                    f"| {fmt_i(b['clk_buf'])} | {fmt_p(v['p_static_w'])} "
                    f"| {fmt_p(v['p_dynamic_w'])} | {fmt_p(v['p_total_w'])} |"
                )
            else:
                lines.append(f"  | {key_label(k)} | {k[1]:.2f} | not rolled up: {v['reason']} | | | | | | | |")
    return lines


def block_table(block: str, data: dict, stages_doc: dict) -> list:
    lines = [f"  **{block}** -- per-stage supply current at the typical corner "
             "(tt, 27 C, 1.80 V) and the grid extremes", "",
             "  | Stage | f (align node) | I typ | I min over grid | I max over grid | max at |",
             "  |---|---|---|---|---|---|"]
    for s in stages_doc["stages"]:
        sid = s["id"]
        vals = {k: stage_i(data, k, sid) for k in data}
        good = {k: v for k, v in vals.items() if v is not None}
        typ = vals.get(TYPICAL)
        ftyp = None
        e = data.get(TYPICAL)
        if e and sid in e["stages"] and e["stages"][sid].ok:
            ftyp = e["stages"][sid].f_hz
        if good:
            kmax = max(good, key=good.get)
            kmin = min(good, key=good.get)
            lines.append(
                f"  | {s['label']} | {fmt_f(ftyp)} | {fmt_i(typ)} | {fmt_i(good[kmin])} "
                f"| {fmt_i(good[kmax])} | {key_label(kmax)} |"
            )
        else:
            lines.append(f"  | {s['label']} | - | - | - | - | no corner reduced |")
    return lines


def vco_freq_table(data: dict, stages_doc: dict) -> list:
    lines = ["  VCO output frequency per VCTRL stage (typical corner):", "",
             "  | VCTRL | f_out | I_supply | P (1.80 V) |", "  |---|---|---|---|"]
    e = data.get(TYPICAL)
    for s in stages_doc["stages"]:
        if s["kind"] != "active" or not e:
            continue
        r = e["stages"].get(s["id"])
        if r is not None and r.ok:
            lines.append(f"  | {s['vctrl']:.2f} V | {fmt_f(r.f_hz)} | {fmt_i(r.i_a)} | {fmt_p(r.p_w)} |")
    return lines


def at_250(all_data: dict, keys: list) -> list:
    lines = ["  Per-block at the sim/pll-lock operating frequency (250 MHz output / divider input); "
             "NOT summed (no N=25 divider and no 10 MHz PFD point was simulated; `clk_buf` was simulated at 100 MHz only, so it has no row):", "",
             "  | Block | Case | I typ | P typ | P max over grid | max at |", "  |---|---|---|---|---|---|"]
    # VCO interpolated at 250 MHz
    def vco_val(k):
        i, _ = R.interpolate_at_frequency(vco_points(all_data["vco"], k), F_LOCK_OUT_HZ)
        return i
    series = [
        ("vco_ring5", "interpolated to 250 MHz", vco_val),
        ("divider N=4", "250 MHz input", lambda k: stage_i(all_data["divider-n4"], k, "f250m")),
        ("divider N=64", "250 MHz input", lambda k: stage_i(all_data["divider-n64"], k, "f250m")),
    ]
    for name, case, fn in series:
        vals = {k: fn(k) for k in keys}
        good = {k: v * k[1] for k, v in vals.items() if v is not None}
        if not good:
            lines.append(f"  | {name} | {case} | - | - | - | no corner reduced |")
            continue
        kmax = max(good, key=good.get)
        typ_i = vals.get(TYPICAL)
        lines.append(
            f"  | {name} | {case} | {fmt_i(typ_i)} | {fmt_p(good.get(TYPICAL))} "
            f"| {fmt_p(good[kmax])} | {key_label(kmax)} |"
        )
    return lines


def stage_classes(data: dict, stage_ids: list) -> tuple:
    """(not-oscillating [(key, sid, result)], unresolved [(key, sid, reason)])."""
    dead, unresolved = [], []
    for key in sorted(data, key=lambda k: (k[0], k[2], k[1])):
        for sid in stage_ids:
            r = data[key]["stages"].get(sid)
            if r is None:
                why = "; ".join(data[key]["errors"]) or "stage not reduced"
                unresolved.append((key, sid, why))
            elif not r.ok:
                unresolved.append((key, sid, r.reason))
            elif r.not_oscillating:
                dead.append((key, sid, r))
    return dead, unresolved


def stage_class_lines(data: dict, stage_ids: list) -> list:
    dead, unresolved = stage_classes(data, stage_ids)
    lines = [
        "- **VCO stages classed as not oscillating**:",
        "",
        "  A stage is in this class only if `v(clk)` showed no rising or falling edge AND "
        f"its peak-to-peak swing stayed below {R.DEAD_SWING_FRAC * 100:.0f} % of VDD over a "
        f"settled window of at least {R.DEAD_MIN_WINDOW_S * 1e6:g} us. It says nothing "
        "oscillates faster than one over the window. Its current is the window mean "
        "(static). A stage with too few edges, or a shorter window, stays unresolved.",
        "",
    ]
    if not dead:
        lines.append("  None: every VCO stage at every PVT point was measured or is listed as unresolved.")
    else:
        lines += ["  | Corner | Stage | Window (us) | Edges | v(clk) swing (V) | Static current |",
                  "  |---|---|---|---|---|---|"]
        for k, sid, r in dead:
            lines.append(
                f"  | {key_label(k)} | {sid} | {(r.window[1] - r.window[0]) * 1e6:.2f} "
                f"| {r.edges_in_window} | {r.swing_v:.4f} | {fmt_i(r.i_a)} |"
            )
    if unresolved:
        lines += ["", "  Unresolved VCO stages:", ""]
        lines += [f"  - {key_label(k)} {sid}: {why}" for k, sid, why in unresolved]
    lines.append("")
    return lines


def control_check(all_data: dict, reference: dict, carried: tuple = ()) -> dict:
    """Compare every stage shared with `reference` (a reduced.json document) at
    CONTROL_CORNERS. {"rows": [...], "ok": bool}; a corner with nothing to
    compare fails the control."""
    rows, ok = [], True
    for key in CONTROL_CORNERS:
        n, di, df = 0, (0.0, "-"), (0.0, "-")
        for b in BLOCKS:
            if b in carried:  # identical by construction: not a control
                continue
            old = reference.get(b, {}).get(key_label(key), {}).get("stages", {})
            new = all_data[b].get(key, {}).get("stages", {})
            for sid, o in old.items():
                r = new.get(sid)
                if not o["ok"] or r is None or not r.ok or not o["i_a"]:
                    continue
                n += 1
                di = max(di, (abs(r.i_a / o["i_a"] - 1), f"{b} {sid}"))
                if o["f_hz"] and r.f_hz:
                    df = max(df, (abs(r.f_hz / o["f_hz"] - 1), f"{b} {sid}"))
        passed = bool(n) and di[0] <= CONTROL_TOL and df[0] <= CONTROL_TOL
        ok = ok and passed
        rows.append({"key": key, "n": n, "di": di, "df": df, "ok": passed})
    return {"rows": rows, "ok": ok}


def control_lines(control: dict) -> list:
    lines = [
        f"- **Control against record `{CONTROL_RECORD}`** (stage measurements in "
        f"`{CONTROL_REDUCED.relative_to(REPO_ROOT)}`): every stage measured by both runs, "
        f"at three corners, within {CONTROL_TOL * 100:g} % in supply current and frequency.",
        "",
        "  | Corner | Shared stages | Worst current difference | Worst frequency difference | Result |",
        "  |---|---|---|---|---|",
    ]
    for c in control["rows"]:
        lines.append(
            f"  | {key_label(c['key'])} | {c['n']} | {c['di'][0] * 100:.3f} % ({c['di'][1]}) "
            f"| {c['df'][0] * 100:.3f} % ({c['df'][1]}) | {'PASS' if c['ok'] else 'FAIL'} |"
        )
    lines.append("")
    return lines


# --------------------------------------------------------------------------- #
# record
# --------------------------------------------------------------------------- #


def resolve_supersedes(value: str | None, records_dir: Path) -> str | None:
    """The `**Supersedes**` line's value for `--supersedes`, or `None` for a
    first record: every id the flag names, validated against `records_dir`,
    kept once each in the order written, bare and comma-space separated -- the
    form `records_guard.supersedes_ids` reads back (issue #686).

    A token that is not a record id, or an id with no `records/<id>.md`, is
    refused: a silently dropped id would leave the record it re-measured
    current in the rollup (issue #696)."""
    try:
        ids = supersedes_ids(value, where="--supersedes")
    except RecordsGuardError as exc:
        raise SystemExit(str(exc)) from exc
    missing = [
        records_dir / f"{i}.md" for i in ids if not (records_dir / f"{i}.md").is_file()
    ]
    if missing:
        raise SystemExit("--supersedes: no record " + ", ".join(str(p) for p in missing))
    return ", ".join(ids) or None


def netlist_digests() -> dict:
    """{netlist stem: SHA-256} of every committed body netlist: per block, the
    block's own and then its window groups'."""
    return {p.name[:-len(".body.spice")]: report_mod.sha256_file(p)
            for b in BLOCKS for p in netlist_files(b)}


def netlist_files(block: str) -> list:
    tb = HERE / "testbench"
    return [tb / f"{block}.body.spice", *sorted(tb.glob(f"{block}.*.body.spice"))]


def combined_netlist_sha(digests: dict) -> str:
    """One digest over the netlist digests, `<stem> <sha256>` per line in
    BLOCKS order (a block's window groups follow it, sorted): the value on the record's provenance line, so it changes when
    any block's netlist does. `sim/harness/records_guard` reads exactly one
    `SHA-256` there from every committed record."""
    return report_mod.sha256_bytes(
        "".join(f"{n} {digests[n]}\n" for n in sorted(
            digests, key=lambda n: (BLOCKS.index(n.split(".")[0]), n))).encode()
    )


def render(record_id: str, reports: dict, all_data: dict, stages_docs: dict,
           supersedes: str | None, subset_reason: str | None,
           carried: tuple = ()) -> str:
    keys_by_block = {b: sorted(all_data[b]) for b in BLOCKS}
    grid = sorted(set().union(*[set(v) for v in keys_by_block.values()]))
    procs = sorted({k[0] for k in grid})
    temps = sorted({k[2] for k in grid})
    vdds = sorted({k[1] for k in grid})
    full = len(grid) == 45 and all(len(keys_by_block[b]) == 45 for b in BLOCKS)

    rollups = {spec[0]: rollup(all_data, grid, F_REF_OUT_HZ, spec) for spec in ROLLUPS}
    n_total = sum(len(keys_by_block[b]) for b in BLOCKS)
    n_carried = sum(len(keys_by_block[b]) for b in carried)
    counted = (f"({n_carried} of them carried forward, not re-simulated)"
               if carried else "executed")
    envs = {b: (reports[b].get("environment") or {}) for b in BLOCKS}
    remote = {b: envs[b].get("remote_jobs") or ([envs[b]["remote"]] if envs[b].get("remote") else [])
              for b in BLOCKS}
    prov = {b: (reports[b].get("provenance") or {}) for b in BLOCKS}
    klt_versions = sorted({str(prov[b].get("klt_version")) for b in BLOCKS if b not in carried})
    git = report_mod.git_info(
        REPO_ROOT,
        ignore_prefixes=(
            f"sim/power/records/{record_id}.md",
            f"sim/power/reports/{record_id}/",
            f"sim/power/netlist-snapshots/{record_id}/",
        ),
    )

    L = []
    L.append(f"# Record {record_id}")
    L.append("")
    L.append(f"- **Record ID**: {record_id}")
    L.append(
        "- **Claim**: Measured sky130 supply current and power of the open-loop blocks "
        "(`vco_ring5`, `divider_intN` at N=4 and N=64, `pfd_cp` at the reference-range "
        "extremes, `clk_buf` at 100 MHz into 1 pF) over the ratified PVT grid, with the static (idle) and dynamic "
        "(active minus idle) parts reported separately, rolled up as a SUM OF BLOCKS at a "
        "stated 100 MHz output frequency (issues #233, #855). This is measured design input, "
        "not a spec claim and not a closed-loop measurement: it ratifies nothing and "
        "proposes no budget number."
    )
    L.append(f"- **Spec row(s)**: 12 -- {SPEC_ROW_NOTE}")
    if supersedes:
        L.append(f"- **Supersedes**: {supersedes}")
    digests = netlist_digests()
    L.append("- **Netlist provenance**: schematics `sim/power/testbench/tb_power_*.sch`, netlisted by "
             "`sim/power/build.py` (`vco.<group>` netlists differ from `vco` only in the VCTRL "
             "stimulus timing); frozen under "
             f"`sim/power/netlist-snapshots/{record_id}/`; combined SHA-256 "
             f"`{combined_netlist_sha(digests)}` over the `body.spice` SHA-256 values "
             "listed below in order:")
    for name, sha in digests.items():
        L.append(f"  - `{name}.body.spice` SHA-256 `{sha}`")
    L.append("- **Environment provenance**:")
    L.append(f"  - klt: {', '.join(klt_versions)} (`klt sim`, ngspice engine, PDK `sky130A`)")
    pdk = next((prov[b].get("pdk") for b in BLOCKS if prov[b].get("pdk")), None)
    if pdk:
        L.append(f"  - PDK: {json.dumps(pdk, sort_keys=True)}")
    L.append(f"  - Repo commit: `{git['sha']}`" + (" (dirty)" if git["dirty"] else ""))
    for b in BLOCKS:
        if b in carried:
            L.append(
                f"  - `{b}`: NOT re-simulated. Stage measurements carried forward from "
                f"`{CONTROL_REDUCED.relative_to(REPO_ROOT)}` (record `{CONTROL_RECORD}`), "
                "whose netlist, stage table and request are byte-identical to this one's; "
                "its fleet jobs are listed in that record"
            )
            continue
        for r in remote[b]:
            L.append(
                f"  - `{b}` ran on the batch fleet: job `{r.get('job_id')}`, "
                f"`{r.get('instance_type')}`, lifecycle `{r.get('lifecycle')}`, "
                f"{r.get('elapsed_seconds')} s elapsed"
            )
        if b not in carried and not remote[b]:
            L.append(f"  - `{b}`: no `environment.remote` in the report (ran locally)")
    L.append("- **Corner matrix run**:")
    L.append(f"  - Process corners: {', '.join(procs)}")
    L.append(f"  - Temperatures (deg C): {', '.join(f'{t:g}' for t in temps)}")
    L.append(f"  - Supplies (V): {', '.join(f'{v:.2f}' for v in vdds)}")
    L.append(f"  - Total points: {len(grid)}")
    L.append("  - Corner-set note: the total is the size of the union of the block grids. Points per block: "
             f"{', '.join(f'{b}: {len(keys_by_block[b])}' for b in BLOCKS)}.")
    if full:
        L.append("  - The full ratified 5 x 3 x 3 = 45-point grid (rows 19/20/1) was run for every block; no subset.")
    else:
        L.append(f"  - **Subset of the manifest's default grid**: {subset_reason or '(reason not stated)'}")
    L.append("- **Methodology / criteria / limitations**:")
    for text in METHOD_LINES:
        L.append(f"  - {text}")
    L.append("- **Result**:")
    L.append("")
    L.append("  | Block | Block-corners executed | Block-corners with incomplete reductions | Unresolved stages |")
    L.append("  |---|---|---|---|")
    n_incomplete = n_unresolved = 0
    for block in BLOCKS:
        data = all_data[block]
        stage_ids = [s["id"] for s in stages_docs[block]["stages"]]
        incomplete = unresolved = 0
        for key, entry in data.items():
            missing = sum(stage_i(data, key, sid) is None for sid in stage_ids)
            unresolved += missing
            if missing or entry["errors"]:
                incomplete += 1
        L.append(f"  | {block} | {len(data)} | {incomplete} | {unresolved} |")
        n_incomplete += incomplete
        n_unresolved += unresolved
    L.append("")
    unrolled = sum(1 for rows in rollups.values() for row in rows.values() if not row["ok"])
    vco_ids = [s["id"] for s in stages_docs["vco"]["stages"]]
    n_dead = len(stage_classes(all_data["vco"], vco_ids)[0])
    control = control_check(all_data, json.loads(CONTROL_REDUCED.read_text()), carried)
    verdict = ("PASS" if n_total and not n_incomplete and not unrolled and control["ok"]
               else "FAIL")
    L.append(
        f"  - **Overall: {verdict}** ({n_total} block-corners {counted}, "
        f"{n_total - n_incomplete} fully reduced, {n_unresolved} unresolved stages, "
        f"{unrolled} of {sum(len(r) for r in rollups.values())} roll-up corners unavailable, "
        f"{n_dead} VCO stage(s) classed not oscillating, control "
        f"{'passed' if control['ok'] else 'FAILED'}). PASS requires every stage measured or "
        "classed as not oscillating, a roll-up at every corner and a passing control. "
        "An unresolved VCO stage still permits interpolation when measured stages bracket "
        "100 MHz. Row 12 has no numeric budget."
    )
    L.append("")
    L.append("- **Roll-up at 100 MHz output (SUM OF OPEN-LOOP BLOCKS, not a loop measurement)**:")
    L.append("")
    L.append(
        "  Included: `vco_ring5` (interpolated in output frequency to 100 MHz between "
        "the bracketing VCTRL stages; no extrapolation), `divider_intN` driven at 100 MHz, "
        "`pfd_cp` at the stated reference frequency in the lock-like condition "
        "(DIV lagging REF by 100 ps) and the output buffer `clk_buf` (`design/clk-buf`, "
        "`XBUF` in `design/top`) driven at 100 MHz into 1 pF (DR-008); P_static and "
        "P_total include all four. Excluded: the lock detector (outside these power "
        "testbenches), the loop filter (passive, no supply current) and every testbench "
        "source."
    )
    L.append("")
    for spec in ROLLUPS:
        L += rollup_tables(f"{spec[1]} -- divider driven at 100 MHz", rollups[spec[0]])
        L += negative_dynamic_lines(rollups[spec[0]])
        L.append("")
    L.append("- **Per-block results**:")
    L.append("")
    for b in BLOCKS:
        L += block_table(b, all_data[b], stages_docs[b])
        L.append("")
        if b == "vco":
            L += vco_freq_table(all_data[b], stages_docs[b])
            L.append("")
    L += at_250(all_data, grid)
    L.append("")
    L += stage_class_lines(all_data["vco"], vco_ids)
    L += control_lines(control)
    L.append("- **Cross-check against the in-simulator fixed-window `.meas` cards**:")
    L.append("")
    worst = []
    for b in BLOCKS:
        for k in keys_by_block[b]:
            e = all_data[b][k]
            for sid, r in e["stages"].items():
                x = e["xchk"].get(sid)
                if r.ok and x is not None and r.i_a:
                    worst.append((abs(x - r.i_a) / abs(r.i_a), b, k, sid))
    if worst:
        worst.sort(reverse=True)
        frac, b, k, sid = worst[0]
        fr = sorted(w[0] for w in worst)
        median = fr[len(fr) // 2]
        L.append(
            f"  Over {len(worst)} stage-corners the reducer and the second-half-of-stage "
            f"`.meas AVG` differ by a median of {median * 100:.2f} % and at worst "
            f"{frac * 100:.1f} % ({b}, stage `{sid}`, {key_label(k)}). "
            "The reducer averages whole cycles for oscillating stages and the settled "
            "window for idle or non-oscillating stages. The comparison shows sensitivity "
            "to the averaging window and cannot establish which estimate is more accurate."
        )
    else:
        L.append("  No overlapping stage-corners to compare.")
    L.append("")
    L.append("- **Machine-readable data**: "
             f"`sim/power/reports/{record_id}/reduced.json` (every stage of every corner).")
    L.append("")
    return "\n".join(L)


METHOD_LINES = [
    "Stimulus: ONE transient per PVT point per block, staged in time (`sim/power/build.py` "
    "emits the schematic, request and stage table from one definition). Each testbench "
    "has a single supply source `V1` on the DUT's VDD net; `i(V1)` is the block's own "
    "supply current. Stimulus sources and the `.ic` card draw no current from `V1`. "
    "For `clk_buf`, `V1` also supplies the current to charge the 1 pF output load. "
    "Supply values 1.62/1.80/1.98 V are applied to `V1` by the "
    "`klt sim` supply axis; stimulus amplitudes track the point's own VDD.",
    "Reduction: `sim/power/reduce.py` averages `i(V1)` over an integer number of cycles of "
    "the stage's alignment node (VCO output; divider output = one whole divider period; PFD "
    "reference), starting at the first rising edge (0.5*VDD, 15 % hysteresis) after the "
    "stage's settling time. The idle stage is a plain mean over its settled window. "
    "Unit tests: `sim/tests/test_power.py`. Power = mean current x the point's own VDD.",
    "Stimulus summary: VCO -- VCTRL held at 0 V (idle: the starved ring is quiescent), then "
    "0.65-1.60 V in fifteen stages, 3 whole cycles averaged after settling. Stage length and "
    "settling are sized per process x temperature group (one netlist each, at the group's "
    "slowest supply) from the frequencies record 20261221-065515-23e807a measured or "
    "bounded there: at least 250 ns with 100 ns settling, longer for slow stages "
    "(`sim/power/testbench/vco.stages.json`, `groups`). A stage that record measured no "
    "frequency for is lengthened to meet the not-oscillating window floor. The sizing "
    "estimate sets window length only. CLK buffer -- CLKIN low (idle), then a rail-to-rail 100 MHz CLKIN with "
    "100 ps edges, 20 whole cycles averaged, 1 pF on CLKOUT. Divider -- "
    "RESETB released, input clock gated off (idle), then a rail-to-rail 100 MHz and a "
    "250 MHz input clock; one whole divider output period averaged after one warm-up "
    "period. PFD/CP -- REF and DIV low (idle), then 25 MHz and 1 MHz (the row 3 reference "
    "range extremes), each with DIV lagging REF by 100 ps (lock-like) and by a "
    "quarter period (acquisition-like, the high-activity bound); CP held at 0.9 V "
    "by an ideal source.",
    "Static vs dynamic: 'static' is the idle-stage current (leakage plus any bias that flows "
    "with the block quiescent); 'dynamic' is DERIVED as active minus idle at the same "
    "corner, so it includes any switching-dependent bias or short-circuit current. They are "
    "not separately simulated components. At 125 C the static column reports hot-corner idle power.",
    "100 MHz roll-up: the VCO value is interpolated linearly in output frequency between "
    "the two measured VCTRL stages that bracket 100 MHz at that corner; where 100 MHz is not "
    "bracketed the corner is reported as not rolled up. The divider is driven at 100 MHz "
    "(its input is the VCO output). For N=4 the reference is 25 MHz; for N=64 the nearest "
    "simulated reference extreme is 1 MHz (the true 100/64 = 1.5625 MHz reference was not "
    "simulated; the PFD figure at 1 MHz slightly understates it). N=4 and N=64 are the "
    "range extremes (row 4); intermediate N were not run.",
    "NOT a loop measurement: the totals are sums of four separately simulated open-loop "
    "blocks, at schematic level. They contain no interaction between blocks (no real VCO loading on the divider, "
    "no real divider output edge into the PFD, CP held by an ideal source instead of the "
    "loop filter) and say nothing about the assembled loop, which still does not lock "
    "(issue #98). The VCO's own CLK buffer is inside `vco_ring5` and is counted. The "
    "top-level output buffer `clk_buf` is measured with an ideal 100 ps-edge input, not the "
    "VCO's own edges (so its short-circuit current is not that of the assembled design), and "
    "its current includes charging the 1 pF load; the VCO stage does not see its input "
    "capacitance. The lock detector is excluded: these power testbenches do not include it. "
    "Its phase-window and watchdog circuits have separate timing evidence in "
    "`design/lock-detector/DESIGN.md`. No pad driver is in the design.",
    "Simulator accuracy: ngspice default tolerances, `tran` step capped at the manifest's "
    "step (VCO 50 ps, divider 20/40 ps, PFD 100 ps); no `reltol` tightening. Average current "
    "is far less sensitive to integrator tolerance than edge timing (see "
    "`sim/tolerance-audit/README.md`), but no tolerance audit was run on this campaign. "
    "VCO frequency (hence its 100 MHz interpolation point) inherits that campaign's "
    "documented frequency uncertainty at the fast end.",
    "Not measured: supply-ripple or transient-supply behaviour, any mismatch Monte Carlo "
    "(local-mismatch spread of the currents), interconnect parasitics (schematic-level "
    "devices only, no layout), the loop filter, and PFD behaviour with a non-zero charge-pump "
    "load current. Row 12's numeric budget is not proposed here.",
]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--reports-dir", required=True, type=Path)
    ap.add_argument("--record-id")
    ap.add_argument("--supersedes")
    ap.add_argument("--subset-reason")
    ap.add_argument("--carry", action="append", default=[], choices=CARRIABLE,
                    help="take this unchanged block from the earlier run instead of a report")
    ap.add_argument("--dry-run", action="store_true", help="print the record, write nothing")
    args = ap.parse_args(argv)
    supersedes = resolve_supersedes(args.supersedes, HERE / "records")

    reports, stages_docs, all_data, report_files = {}, {}, {}, {}
    for b in BLOCKS:
        stages_docs[b] = json.loads((HERE / "testbench" / f"{b}.stages.json").read_text())
        if b in args.carry:
            reference = json.loads(CONTROL_REDUCED.read_text())
            reports[b], report_files[b] = {}, []
            all_data[b] = carry_block(b, reference)
            continue
        reports[b], report_files[b] = load_block_reports(args.reports_dir, b)
        all_data[b] = reduce_block(b, reports[b], stages_docs[b])

    record_id = args.record_id or report_mod.make_record_id(REPO_ROOT)
    rec_path = HERE / "records" / f"{record_id}.md"
    if rec_path.exists():
        raise SystemExit(f"{rec_path} exists; records are append-only (mint a new id)")
    text = render(record_id, reports, all_data, stages_docs, supersedes, args.subset_reason,
                  tuple(args.carry))
    if args.dry_run:
        print(text)
        return 0

    (HERE / "records").mkdir(exist_ok=True)
    rec_path.write_text(text)
    rep_dir = HERE / "reports" / record_id
    rep_dir.mkdir(parents=True)
    snap_dir = HERE / "netlist-snapshots" / record_id
    snap_dir.mkdir(parents=True)
    for b in BLOCKS:
        for rp in report_files[b]:
            shutil.copy(rp, rep_dir / rp.name)
        inputs = [HERE / "testbench" / f"{b}.stages.json"]
        for body in netlist_files(b):
            inputs += [body, body.with_name(body.name.replace(".body.spice", ".request.json"))]
        for path in inputs:
            shutil.copy(path, snap_dir / path.name)
    reduced = {
        b: {
            key_label(k): {
                "process": k[0], "vdd": k[1], "temp_c": k[2],
                "errors": e["errors"],
                "stages": {
                    sid: {"ok": r.ok, "reason": r.reason, "i_a": r.i_a, "p_w": r.p_w,
                          "f_hz": r.f_hz, "window_s": list(r.window) if r.window else None,
                          "cycles": r.cycles, "edges": r.edges_in_window,
                          "not_oscillating": r.not_oscillating, "swing_v": r.swing_v}
                    for sid, r in e["stages"].items()
                },
            }
            for k, e in sorted(all_data[b].items())
        }
        for b in BLOCKS
    }
    (rep_dir / "reduced.json").write_text(json.dumps(reduced, indent=1) + "\n")
    print(f"wrote {rec_path.relative_to(REPO_ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
