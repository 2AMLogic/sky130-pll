"""The AC loop-response renderer: the criteria, the loop-gain design-point and
per-PVT tables, and the per-loop-gain-point extremes an AC record states.

Split out of `report.py` (issue #656), which stays the public compatibility
façade and the orchestrator over this module and its two siblings,
`report_measure.py` (transient) and `report_cp.py` (charge-pump sweep), and
re-exports every helper defined here. Every function takes the record's
`lines.append` as its first argument (`a`) and appends only its own bullets
and tables: `_render_ac_criteria` the "Methodology / criteria / limitations"
bullets, `_render_ac_tables` the swept loop-gain design points and the
per-point table -- which ends by calling `_render_ac_extremes` for the
worst-case-across-PVT table.

Imports only `acmeasure` (`COMPLETION_MARKER`, `format_deg`) and
`measure_spec`'s `format_hz`.
"""

from __future__ import annotations

from .acmeasure import COMPLETION_MARKER, format_deg
from .measure_spec import format_hz


def _render_ac_criteria(a, ac_spec, methodology_note: str) -> None:
    """The "Methodology / criteria / limitations" bullets for an AC record.

    An AC record's evidentiary weight rests entirely on *which half of the
    loop is simulated and which half is a parameter*, so that split is stated
    before any number is shown.
    """
    a(
        "  - Per-point criterion, part 1 (plumbing): ngspice exits 0, prints "
        f"the harness's analysis-completion marker (`{COMPLETION_MARKER}`, "
        "echoed by the injected `.control` block -- ngspice does not print its "
        'own "Total analysis time" banner for a control-driven analysis), and '
        "emits no `Error:` line."
    )
    a(
        "  - Per-point criterion, part 2 (measurement): the open-loop gain "
        f"`v({ac_spec.node})` falls through unity somewhere inside the swept "
        f"band ({format_hz(ac_spec.f_start_hz)} to "
        f"{format_hz(ac_spec.f_stop_hz)}), for every swept "
        "loop-gain point, so a crossover frequency and a phase margin exist to "
        "report. A swept point with no crossing is reported as **no "
        "crossover**, with no loop bandwidth or phase margin attributed to it."
        + ("" if ac_spec.require_crossover else " (Reported, but not gated on, for this manifest.)")
    )
    a(
        "  - Linearized model: the open-loop transfer function of a type-II "
        "charge-pump PLL is `T(s) = (Icp/2pi) * Z(s) * (2pi*Kvco/s) / N = "
        "(Icp*Kvco/N) * Z(s)/s`. `Z(s)` -- the loop filter's transimpedance -- "
        "is **simulated for real** from `design/loop-filter`'s own sky130 R/C "
        "network, so process corner and temperature move its poles and zero "
        "exactly as the device models say. Everything else collapses into the "
        "single scalar `A = Icp*Kvco/N`, applied as the AC magnitude of the "
        "injected current source and **swept parametrically** over the design "
        "points listed below. The `1/s` VCO phase integrator is an ideal VCCS "
        "into a 1 F capacitor in the testbench, not a device model."
    )
    a(
        "  - What that means for this evidence: this record measures how "
        "`f_c` and phase margin respond to the **filter's** PVT variation and "
        "to a stated range of loop-gain design points. It does **not** "
        "simulate the charge pump's or VCO's own small-signal behaviour, "
        "their per-corner gain variation (that is `sim/vco`'s record, cited in "
        "the loop-gain table's basis column), charge-pump non-idealities "
        "(finite output impedance, `UP`/`DN` mismatch, dead-zone), or any "
        "sampled-loop correction beyond the continuous-time approximation."
    )
    a(
        "  - Measurement method: the harness injects the analysis itself (an "
        "ngspice `.control` block built by `sim/harness/acmeasure.py`) -- one "
        f"`alter @{ac_spec.source.lower()}[acmag]` + one `ac dec "
        f"{ac_spec.dec_points} {ac_spec.f_start} {ac_spec.f_stop}` + one "
        "`wrdata` per swept loop-gain point, all inside a single ngspice "
        "invocation per PVT point. The reducer unwraps the phase across the "
        "sweep (so a crossover past a -180 deg wrap is not read off the wrong "
        "branch), interpolates the unity-gain crossing in log-magnitude vs. "
        "log-frequency, and reports phase margin as `180 deg + arg T` there. "
        "The dumps themselves are **not** committed -- `sim/README.md`'s "
        "retention policy treats waveform data as regenerable from the frozen "
        "netlist plus the logged environment."
    )
    bounds = []
    if ac_spec.phase_margin_floor_deg is not None:
        bounds.append(
            f"phase margin >= {ac_spec.phase_margin_floor_deg:g} deg "
            "(`spec/target-spec.md` row 7, DRAFT)"
        )
    if ac_spec.f_c_ceiling_hz is not None:
        bounds.append(
            f"f_c < {format_hz(ac_spec.f_c_ceiling_hz)} "
            f"(row 6's `f_c < f_ref/10` at f_ref = "
            f"{format_hz(ac_spec.f_ref_hz)}, DRAFT)"
        )
    if bounds:
        a(
            "  - DRAFT bounds shown alongside each measurement: "
            + "; ".join(bounds)
            + ". These are **reported, not enforced**"
            + (
                " -- this manifest does not gate its verdict on them, because "
                "rows 6 and 7 are DRAFT, not ratified, and a harness PASS must "
                "never read as a ratification (nor a FAIL as a demand to relax "
                "a target). A measurement that misses a DRAFT bound is recorded "
                "as a miss."
                if not ac_spec.gate_on_bounds
                else " by the reducer, but this manifest opts in to gating on them."
            )
        )
    a(f"  - DUT / limitations: {methodology_note}")


def _render_ac_tables(a, results, ac_spec) -> None:
    """Loop-gain design-point provenance, then the full per-point AC table."""
    a("")
    a("- **Swept loop-gain design points** (`A = Icp * Kvco / N`, applied as the "
      "injected AC magnitude):")
    a("")
    a("  | Label | Icp | Kvco | N | A | Basis |")
    a("  |---|---|---|---|---|---|")
    for g in ac_spec.loop_gain:
        a(
            f"  | `{g.label}` | {g.icp_a * 1e6:g} uA | {g.kvco_hz_per_v / 1e6:g} MHz/V | "
            f"{g.n_divide:g} | {g.scalar:.4g} | {g.basis} |"
        )
    a("")
    a("- **Loop-dynamics measurements** (one row per PVT point x loop-gain point):")
    a("")
    a("  | Corner | Temp (C) | Loop-gain point | f_c | Phase margin | Gain margin | Row 6 | Row 7 |")
    a("  |---|---|---|---|---|---|---|---|")
    for r in results:
        p = r.point
        for m in r.measurements:
            gm = "-" if m.gain_margin_db is None else f"{m.gain_margin_db:.1f} dB"
            row6 = "-" if m.meets_fc_ceiling is None else ("meets" if m.meets_fc_ceiling else "**miss**")
            row7 = "-" if m.meets_pm_floor is None else ("meets" if m.meets_pm_floor else "**miss**")
            a(
                f"  | {p.corner} | {p.temp_c:g} | `{m.label}` | "
                f"{format_hz(m.crossover_hz)} | "
                f"{format_deg(m.phase_margin_deg)} | {gm} | {row6} | {row7} |"
            )
        if len(r.measurements) < len(ac_spec.loop_gain):
            a(
                f"  | {p.corner} | {p.temp_c:g} | (remaining) | - | - | - | - | - | "
            )
    a("")
    a(
        "  The `Row 6` / `Row 7` columns compare each measurement against "
        "`spec/target-spec.md`'s **DRAFT** bounds for loop bandwidth and phase "
        "margin. They are annotations on the data, not a verdict: no row here "
        "is ratified, and per `CLAUDE.md` ratification is a separate "
        "decision-record act argued on its own merits."
    )
    _render_ac_extremes(a, results, ac_spec)


def _render_ac_extremes(a, results, ac_spec) -> None:
    """Per-loop-gain-point worst case across the PVT matrix.

    This is the shape a row-6/row-7 decision record actually needs to cite:
    not "it was fine at nominal" but "across the corner matrix this campaign
    ran, the margin was never worse than X".
    """
    a("")
    a("- **Worst case across the PVT matrix, per loop-gain point**:")
    a("")
    a("  | Loop-gain point | Min phase margin (corner) | Max f_c (corner) | Points with no crossover |")
    a("  |---|---|---|---|")
    for i, g in enumerate(ac_spec.loop_gain):
        pm_worst = None
        fc_worst = None
        no_cross = 0
        for r in results:
            if i >= len(r.measurements):
                continue
            m = r.measurements[i]
            if not m.crossed:
                no_cross += 1
                continue
            tag = f"{r.point.corner}/{r.point.temp_c:g}C"
            if pm_worst is None or m.phase_margin_deg < pm_worst[0]:
                pm_worst = (m.phase_margin_deg, tag)
            if fc_worst is None or m.crossover_hz > fc_worst[0]:
                fc_worst = (m.crossover_hz, tag)
        pm_txt = "-" if pm_worst is None else f"{pm_worst[0]:.1f} deg ({pm_worst[1]})"
        fc_txt = "-" if fc_worst is None else f"{format_hz(fc_worst[0])} ({fc_worst[1]})"
        a(f"  | `{g.label}` | {pm_txt} | {fc_txt} | {no_cross} |")
    a("")
