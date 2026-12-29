"""The transient half of the record renderer: the criteria and tables every
record whose manifest carries a `measure` block states.

Split out of `report.py` (issue #656), which stays the public compatibility
façade and the orchestrator over this module and its two siblings,
`report_ac.py` (AC loop response) and `report_cp.py` (charge-pump sweep), and
re-exports every helper defined here; `report.py`'s module docstring names
the record schema all three render into. Every function takes the record's
`lines.append` as its first argument (`a`) and appends only its own bullets
and tables, so the orchestrator owns the record's shape and a domain renderer
owns only its own wording:

- `_accuracy_line`: the record line stating a manifest's simulator-accuracy
  knobs (issue #202), shared by the PVT and the Monte Carlo criteria;
- `_render_measurement_criteria`: the "Methodology / criteria / limitations"
  bullets of a measurement record;
- `_render_measured_points_table`, `_render_mc_trials_table`,
  `_render_ripple_table`, `_render_sweep_tables` and
  `_render_quadrature_tables` (with `_format_transition`): the per-point,
  per-trial, ripple, swept-axis and CLK/CLK90 tables under `**Result**`.

Imports only `measure_spec`'s completion marker and value formatters:
formatting an already-reduced result never needs the trace reduction
(`measure.py`) that produced it, so importing this module pulls in no
reduction layer at all.
"""

from __future__ import annotations

from .measure_spec import (
    COMPLETION_MARKER,
    _fmt_sweep_v,
    format_hz,
    format_s,
    format_v,
)


def _accuracy_line(spec) -> str | None:
    """The record line stating a manifest's simulator-accuracy knobs.

    `measure.options` (an injected `.options` card) and `measure.tran_max_step`
    (ngspice's TMAX, decoupling the internal-step cap from the dump grid) --
    issue #202. None when the manifest states neither, so every record minted
    before those knobs existed renders exactly as it always did.
    """
    parts = []
    if spec.options_card is not None:
        parts.append(
            f"the transient runs under `{spec.options_card}` (manifest "
            "`measure.options`), injected ahead of the analysis, instead of "
            "ngspice's default integrator tolerances"
        )
    if spec.tran_max_step is not None:
        parts.append(
            f"ngspice's internal timestep is capped at {spec.tran_max_step} "
            "(manifest `measure.tran_max_step`, the `tran` card's TMAX) "
            f"independently of the {spec.tran_step} dump grid, so the grid "
            "the edges are interpolated on is finer than the cap the "
            "integration runs under rather than equal to it"
        )
    if not parts:
        return None
    return (
        "  - Simulator accuracy: "
        + "; ".join(parts)
        + ". Stated because at ngspice's defaults (reltol 1e-3, TMAX = the "
        "dump step) the timestep controller's own error and the dump grid's "
        "resolution show up in a free-running ring's edge times as period "
        "jitter of the order of row 9's bound -- see `sim/harness/measure.py`'s "
        "'The integrator's tolerance puts a second floor under this figure' "
        "and `sim/integrator-floor/`."
    )


def _render_measurement_criteria(a, spec, methodology_note: str) -> None:
    """The "Methodology / criteria / limitations" bullets for a record whose
    manifest carries a `measure` block.

    A measurement record's per-point criterion is deliberately *stricter* than
    the plumbing one the rest of this package uses: a point that ngspice ran
    to completion still FAILS if the DUT did not do what the manifest says it
    must. Both halves are stated so a reader can tell which one a FAIL came
    from.
    """
    a(
        "  - Per-point criterion, part 1 (plumbing): ngspice exits 0, prints "
        f"the harness's analysis-completion marker (`{COMPLETION_MARKER}`, "
        "echoed by the injected `.control` block -- ngspice does not print its "
        "own \"Total analysis time\" banner for a control-driven analysis), and "
        "emits no `Error:` line."
    )
    if spec.lock is not None:
        a(
            "  - Per-point criterion, part 2 (measurement): the loop **locks** "
            f"within the transient window. Lock criterion: {spec.lock.summary}. "
            "Time-to-lock is the earliest instant satisfying it. A point that "
            "never satisfies it is reported as **no lock** -- its final-window "
            "mean frequency is still shown, explicitly labelled as *not* a "
            "locked output frequency, so it can never be misread as one."
            + ("" if spec.require_lock else " (Reported, but not gated on, for this manifest.)")
        )
    else:
        a(
            "  - Per-point criterion, part 2 (measurement): the measured node "
            f"`v({spec.node})` oscillates -- at least {spec.min_edges} rising "
            f"crossings of {spec.threshold_frac:g}*VDD after "
            f"{format_s(spec.settle_from_s)} of settling. A swept "
            "point that does not is reported as **no oscillation**, with no "
            "frequency attributed to it."
            + (
                ""
                if spec.require_oscillation
                else (
                    " A characterization sweep deliberately runs past the edges "
                    "of the tuning range, so an individual dead swept value is "
                    "recorded as data rather than gating the point; this "
                    f"manifest instead requires at least {spec.min_oscillating_points} "
                    "of the swept values to oscillate."
                )
            )
        )
    a(
        "  - Measurement method: the harness injects the analysis itself (an "
        "ngspice `.control` block built by `sim/harness/measure.py`), "
        f"`linearize`s `v({spec.node})` onto the transient's own "
        f"{spec.tran_step} grid and `wrdata`-dumps it; the reducer then "
        "extracts hysteresis-guarded, linearly-interpolated threshold "
        f"crossings at {spec.threshold_frac:g}*VDD (the threshold tracks each "
        "point's own swept supply, not the nominal rail) and derives frequency, "
        "duty cycle and time-to-lock from them. The dumps themselves are "
        "**not** committed -- `sim/README.md`'s retention policy treats "
        "waveform data as regenerable from the frozen netlist plus the logged "
        "environment."
    )
    if spec.require_lock and spec.quadrature is not None:
        a(f"  - Loaded outputs: {spec.quadrature.summary}. A pass requires lock and "
          "exactly one quadrature rising edge per complete reference-output cycle. "
          "Phase and both duties are means after lock. For an unlocked point, the "
          "table reports the available means after settling as diagnostics.")
    if _accuracy_line(spec) is not None:
        a(_accuracy_line(spec))
    if spec.ripple is not None:
        a(
            f"  - Ripple (reported, not gated on): {spec.ripple.summary}. The "
            "ripple nodes are `linearize`d onto the same "
            f"{spec.tran_step} grid and dumped alongside the clock, and "
            "`sim/harness/measure.py`'s `ripple_pp` takes min/max/peak-to-peak "
            "over the window's samples -- so any excursion narrower than that "
            "grid step is attenuated by the resampling, and the figure is the "
            "ripple at that grid's bandwidth. The window is marked **in lock** "
            "only if the lock criterion above was already met at the window's "
            "start; otherwise the figure is shown but labelled as not "
            "ripple-in-lock evidence."
        )
    if spec.transition is not None:
        a(
            f"  - Transition time (reported, not gated on; issue #186): "
            f"{spec.transition.summary}, from the same "
            f"`v({spec.node})` samples the frequency/duty/jitter reduction "
            f"above already extracted edges from -- rise and fall are reported "
            f"separately (a single-ended current-starved ring's PMOS/NMOS "
            f"tail legs are not assumed symmetric) as the mean over every "
            f"edge that completes a monotonic crossing of both levels at or "
            f"after the same population start instant (the lock instant, or "
            f"`settle_from` when the manifest declares no lock criterion)."
        )
    if spec.levels is not None:
        a(
            f"  - Output levels (reported, not gated on; issue #232): "
            f"{spec.levels.summary}, over the same `v({spec.node})` samples "
            f"and the same population start instant as the figures above. The "
            f"\"meets\"/\"MISSES\" wording compares against the point's own "
            f"supply and the DRAFT spec row 15 fractions; it is a report, not a "
            f"verdict, and the fractions are never edited to fit a result. The "
            f"load the node drives is whatever the testbench schematic "
            f"instantiates -- the spec row's \"stated load\" is "
            f"spec/decision-records/DR-008-clk-output-load-and-buffer-scope.md."
        )
    a(
        "  - Not measured here: loop bandwidth and phase margin are open-loop "
        "quantities and need their own AC/linearized-model testbench -- see "
        "`sim/harness/measure.py`'s module docstring for why they are "
        "deliberately out of this reducer's scope, and `sim/loop-ac/` for the "
        "campaign that does measure them."
    )
    a(f"  - DUT / limitations: {methodology_note}")


def _format_transition(m) -> str:
    """`Transition (rise/fall)` cell text -- `-` when the manifest carries no
    `measure.transition` block, or when neither edge direction measured a
    figure for this point (`m` itself is still non-`None` in that case)."""
    if m is None or (m.rise_time_s is None and m.fall_time_s is None):
        return "-"
    rise = format_s(m.rise_time_s) if m.rise_time_s is not None else "-"
    fall = format_s(m.fall_time_s) if m.fall_time_s is not None else "-"
    return f"{rise} / {fall}"


def _render_loaded_iq_points(a, results) -> None:
    a("  | Corner | Temp (C) | Supply (V) | Verdict | Locked | Time-to-lock | "
      "Achieved CLK frequency | CLK90 lag (deg) | CLK duty | CLK90 duty | Detail |")
    a("  |---|---|---|---|---|---|---|---|---|---|---|")
    for r in results:
        p = r.point
        m = r.measurements[0] if r.measurements else None
        q = m.quad if m else None
        freq = q.freq_hz if q else None
        lag = f"{q.offset_mean_deg:.2f}" if q and q.offset_mean_deg is not None else "-"
        duty_i = f"{q.duty_ref:.2%}" if q and q.duty_ref is not None else "-"
        duty_q = f"{q.duty_quad:.2%}" if q and q.duty_quad is not None else "-"
        locked = "-" if m is None else ("yes" if m.locked else "no")
        cells = [p.corner, f"{p.temp_c:g}", f"{p.supply_v:.2f}", "PASS" if r.passed else "FAIL",
                 locked, format_s(m.lock_time_s if m else None), format_hz(freq),
                 lag, duty_i, duty_q, r.reason]
        a("  | " + " | ".join(cells) + " |")


def _render_measured_points_table(a, results, spec) -> None:
    """Per-point result table for an unswept measurement record."""
    if spec.require_lock and spec.quadrature is not None:
        _render_loaded_iq_points(a, results)
        return
    lock_mode = spec.lock is not None
    transition_mode = spec.transition is not None
    transition_col = " Transition (rise/fall) |" if transition_mode else ""
    transition_sep = "---|" if transition_mode else ""
    if lock_mode:
        a(
            "  | Corner | Temp (C) | Supply (V) | Verdict | Locked | "
            f"Time-to-lock | f_out (post-lock) | Duty |{transition_col} Detail |"
        )
        a(f"  |---|---|---|---|---|---|---|---|{transition_sep}---|")
    else:
        a(f"  | Corner | Temp (C) | Supply (V) | Verdict | f_out | Duty |{transition_col} Detail |")
        a(f"  |---|---|---|---|---|---|{transition_sep}---|")
    for r in results:
        p = r.point
        verdict = "PASS" if r.passed else "FAIL"
        m = r.measurements[0] if r.measurements else None
        duty = f"{m.duty_cycle * 100:.1f}%" if (m and m.duty_cycle is not None) else "-"
        transition_cell = f" {_format_transition(m)} |" if transition_mode else ""
        if lock_mode:
            locked = "-" if m is None else ("yes" if m.locked else "**no**")
            t_lock = format_s(m.lock_time_s) if m else "-"
            fout = format_hz(m.freq_hz) if m else "-"
            a(
                f"  | {p.corner} | {p.temp_c:g} | {p.supply_v:.2f} | {verdict} | "
                f"{locked} | {t_lock} | {fout} | {duty} |{transition_cell} {r.reason} |"
            )
        else:
            fout = format_hz(m.freq_hz) if m else "-"
            a(
                f"  | {p.corner} | {p.temp_c:g} | {p.supply_v:.2f} | {verdict} | "
                f"{fout} | {duty} |{transition_cell} {r.reason} |"
            )


def _render_mc_trials_table(a, results, spec) -> None:
    """Per-trial result table for a Monte Carlo campaign against a
    measurement manifest -- `_render_measured_points_table`'s Monte Carlo
    twin, keyed by (trial, seed) instead of (corner, temp, supply), with a
    Period jitter column called out explicitly rather than left to the
    Detail note alone, since row 9 is this campaign's usual reason to exist.
    """
    lock_mode = spec.lock is not None
    jitter_mode = spec.jitter is not None
    header = ["Trial", "Seed", "Verdict"]
    if lock_mode:
        header += ["Locked", "Time-to-lock", "f_out (post-lock)", "Duty"]
    else:
        header += ["f_out", "Duty"]
    if jitter_mode:
        header.append("Period jitter")
    header.append("Detail")
    a("  | " + " | ".join(header) + " |")
    a("  |" + "---|" * len(header))
    for r in results:
        t = r.trial
        verdict = "PASS" if r.passed else "FAIL"
        m = r.measurements[0] if r.measurements else None
        duty = f"{m.duty_cycle * 100:.1f}%" if (m and m.duty_cycle is not None) else "-"
        row = [str(t.trial), str(t.seed), verdict]
        if lock_mode:
            locked = "-" if m is None else ("yes" if m.locked else "**no**")
            t_lock = format_s(m.lock_time_s) if m else "-"
            fout = format_hz(m.freq_hz) if m else "-"
            row += [locked, t_lock, fout, duty]
        else:
            fout = format_hz(m.freq_hz) if m else "-"
            row += [fout, duty]
        if jitter_mode:
            if m is None or m.period_jitter_frac is None:
                row.append("-")
            else:
                row.append(f"{m.period_jitter_frac * 100:.3f}% ({m.jitter_cycles} cycles)")
        row.append(r.reason)
        a("  | " + " | ".join(row) + " |")


def _render_ripple_table(a, results, spec) -> None:
    """Per-point ripple table for a manifest with a `measure.ripple` block.

    One column pair (pp, [min..max]) per ripple node, plus whether the window
    was in lock -- a ripple figure from a point that never locked is still
    shown (it is what the rail/control node did), but is explicitly marked as
    not ripple-in-lock evidence.
    """
    nodes = spec.ripple.nodes
    a("")
    a(f"- **Ripple** ({spec.ripple.summary}; reported, not gated on):")
    a("")
    head = " | ".join(f"v({n}) pp | v({n}) min..max" for n in nodes)
    a(f"  | Corner | Temp (C) | Supply (V) | Window in lock | {head} |")
    a("  |---|---|---|---|" + "---|---|" * len(nodes))
    for r in results:
        p = r.point
        m = r.measurements[0] if r.measurements else None
        by_node = {x.node: x for x in (m.ripple if m else ())}
        if not by_node:
            in_lock = "-"
        else:
            flag = next(iter(by_node.values())).in_lock
            in_lock = "n/a" if flag is None else ("yes" if flag else "**no**")
        cells = []
        for n in nodes:
            x = by_node.get(n)
            if x is None or x.pp is None:
                cells.append("- | -")
            else:
                cells.append(f"{format_v(x.pp)} | {x.v_min:.5g}..{x.v_max:.5g} V")
        a(
            f"  | {p.corner} | {p.temp_c:g} | {p.supply_v:.2f} | {in_lock} | "
            + " | ".join(cells)
            + " |"
        )


def _render_sweep_tables(a, results, spec) -> None:
    """Full swept-axis measurement table plus a per-point slope summary.

    This is the characterization data itself, not a summary of it: one row per
    (PVT point, swept value), so a later decision record can cite individual
    numbers rather than a verdict.
    """
    quantity = spec.sweep[0].label.split("=")[0] if spec.sweep else "sweep"
    a("")
    a(f"- **Swept-axis measurements** ({quantity} vs. output frequency, per PVT point):")
    a("")
    a(f"  | Corner | Temp (C) | Supply (V) | {quantity} (V) | f_out | Duty | Note |")
    a("  |---|---|---|---|---|---|---|")
    for r in results:
        p = r.point
        for sweep_point, m in zip(spec.resolved(f"{p.corner_id}-").sweep, r.measurements):
            duty = f"{m.duty_cycle * 100:.1f}%" if m.duty_cycle is not None else "-"
            note = "-" if m.oscillating else "no oscillation"
            a(
                f"  | {p.corner} | {p.temp_c:g} | {p.supply_v:.2f} | "
                f"{_fmt_sweep_v(sweep_point.value)} | {format_hz(m.freq_hz)} | "
                f"{duty} | {note} |"
            )
        if len(r.measurements) < len(spec.sweep):
            a(
                f"  | {p.corner} | {p.temp_c:g} | {p.supply_v:.2f} | (remaining) | - | - | "
                "point aborted before this swept value |"
            )
    a("")
    a(f"- **Per-point tuning summary** (endpoint-to-endpoint slope over the swept {quantity} range):")
    a("")
    a(f"  | Corner | Temp (C) | Supply (V) | Oscillating {quantity} range (V) | f_min | f_max | Mean slope |")
    a("  |---|---|---|---|---|---|---|")
    for r in results:
        p = r.point
        live = [
            (sp, m)
            for sp, m in zip(spec.resolved(f"{p.corner_id}-").sweep, r.measurements)
            if m.oscillating and m.freq_hz is not None
        ]
        if len(live) < 2:
            a(
                f"  | {p.corner} | {p.temp_c:g} | {p.supply_v:.2f} | "
                "(fewer than 2 oscillating points) | - | - | - |"
            )
            continue
        v_lo, v_hi = live[0][0].value, live[-1][0].value
        f_lo, f_hi = live[0][1].freq_hz, live[-1][1].freq_hz
        slope = (f_hi - f_lo) / (v_hi - v_lo) if v_hi != v_lo else float("nan")
        a(
            f"  | {p.corner} | {p.temp_c:g} | {p.supply_v:.2f} | "
            f"{v_lo:.3f}-{v_hi:.3f} | {format_hz(f_lo)} | "
            f"{format_hz(f_hi)} | {slope / 1e6:.4g} MHz/V |"
        )
    a("")
    a(
        "  The slope column is an **endpoint-to-endpoint mean over the whole "
        "swept range**, not a local small-signal gain, and the underlying "
        "curve is strongly non-linear -- read the per-swept-value table above "
        "for the shape. It is reported as characterization data; nothing here "
        "ratifies a spec row."
    )


def _quadrature_measurement_cells(qr, *, show_range: bool = False) -> str:
    offset = "-"
    if qr.offset_mean_deg is not None:
        offset = f"{qr.offset_mean_deg:.1f}"
        if show_range:
            offset += f" [{qr.offset_min_deg:.1f}..{qr.offset_max_deg:.1f}]"
    duty_ref = f"{qr.duty_ref:.1%}" if qr.duty_ref is not None else "-"
    duty_quad = f"{qr.duty_quad:.1%}" if qr.duty_quad is not None else "-"
    return f"{format_hz(qr.freq_hz)} | {offset} | {duty_ref} | {duty_quad}"


def _render_quadrature_tables(a, results, spec) -> None:
    """CLK/CLK90 offset + duty tables for a `measure.quadrature` manifest (issue #422).

    First every swept value (nothing dropped), then one graded row per PVT
    point: the swept value whose measured `f_out` is nearest the manifest's
    `target_freq_hz`, chosen before that row's quadrature is read -- so a
    CLK90 that stopped or doubled at the nearest value is that point's FAIL,
    not a reason to grade a passing neighbour instead (PR #882 review). A
    swept value whose `clk` itself did not oscillate has no frequency to
    compare and is listed as such. A point with no swept value inside the
    frequency tolerance is reported as a miss in the tally -- it is never
    omitted. A point with any swept value unmeasured (a missing or unreadable
    dump, or one with unusable samples) is a miss too: which value is nearest
    is then unknown, so no measured neighbour is graded in its place.
    """
    q = spec.quadrature
    a("")
    a(f"- **CLK/CLK90 quadrature** (simulated, not measured silicon; {q.summary}; "
      "thresholds are DRAFT/unratified; reported, not gated on):")
    a("")
    a("  | Corner | Temp (C) | Supply (V) | VCTRL (V) | f_out | Offset mean [min..max] (deg) | CLK duty | CLK90 duty | In freq band | Grade |")
    a("  |---|---|---|---|---|---|---|---|---|---|")
    graded = []
    for r in results:
        p = r.point
        sweep = spec.resolved(f"{p.corner_id}-").sweep
        best = None
        for sp, m in zip(sweep, r.measurements):
            qr = m.quad
            if qr is None or qr.freq_hz is None:
                a(f"  | {p.corner} | {p.temp_c:g} | {p.supply_v:.2f} | {_fmt_sweep_v(sp.value)} | - | - | - | - | - | no oscillation |")
                continue
            band = "-" if qr.freq_in_band is None else ("yes" if qr.freq_in_band else "no")
            a(
                f"  | {p.corner} | {p.temp_c:g} | {p.supply_v:.2f} | {_fmt_sweep_v(sp.value)} | "
                f"{_quadrature_measurement_cells(qr, show_range=True)} | {band} | {qr.grade} |"
            )
            if q.target_freq_hz:
                err = abs(qr.freq_hz - q.target_freq_hz)
                if best is None or err < best[0]:
                    best = (err, sp, qr)
        missing = sweep[len(r.measurements):]
        for sp in missing:
            a(f"  | {p.corner} | {p.temp_c:g} | {p.supply_v:.2f} | {_fmt_sweep_v(sp.value)} | - | - | - | - | - | not measured |")
        incomplete = None
        if missing:
            values = ", ".join(_fmt_sweep_v(sp.value) for sp in missing)
            why = r.reason.replace("|", "/").replace("\n", " ")
            incomplete = f"incomplete bracket, VCTRL {values} V not measured: {why}"
            best = None
        graded.append((p, best, incomplete))
    a("")
    a(f"- **Graded point per PVT point** (swept value nearest {format_hz(q.target_freq_hz)}; "
      f"must be within +/-{q.freq_tolerance * 100:g}% to count):")
    a("")
    a("  | Corner | Temp (C) | Supply (V) | VCTRL (V) | f_out | Offset (deg) | CLK duty | CLK90 duty | Verdict | Why |")
    a("  |---|---|---|---|---|---|---|---|---|---|")
    n_pass = 0
    for p, best, incomplete in graded:
        if incomplete:
            a(f"  | {p.corner} | {p.temp_c:g} | {p.supply_v:.2f} | - | - | - | - | - | **FAIL** | "
              f"{incomplete} |")
            continue
        if best is None or not best[2].freq_in_band:
            f_txt = format_hz(best[2].freq_hz) if best else "-"
            a(f"  | {p.corner} | {p.temp_c:g} | {p.supply_v:.2f} | - | {f_txt} | - | - | - | **FAIL** | "
              "no swept value reached the target frequency band (a recorded miss, not dropped) |")
            continue
        _, sp, qr = best
        ok = qr.grade == "PASS"
        n_pass += ok
        a(
            f"  | {p.corner} | {p.temp_c:g} | {p.supply_v:.2f} | {_fmt_sweep_v(sp.value)} | "
            f"{_quadrature_measurement_cells(qr)} | "
            f"{'PASS' if ok else '**FAIL**'} | {'; '.join(qr.reasons) or '-'} |"
        )
    a("")
    a(f"  Quadrature tally: {n_pass}/{len(graded)} PVT points pass this frequency's grading.")
