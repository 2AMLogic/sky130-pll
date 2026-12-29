"""Pure `wrdata` parsing and waveform signal-processing primitives.

The arithmetic half of the measurement layer, split out of `measure.py`
(issue #640): every function here takes sample lists or edge lists and returns
numbers or lists, touches no manifest, no netlist and no simulator, and
depends on `measure_spec` only for the `MeasureError` it raises and the
`LockSpec` `lock_time` reads. `measure.py`'s trace-level reduction
(`measure_trace`, `measure_quadrature`, `aggregate`) consumes these; narrow
consumers such as `cpmeasure.py` (`parse_wrdata_columns`), `fmax.py` and
`sim/power/reduce.py` (`edge_times`) import them without the reduction layer.

What "locked" and "period jitter" mean -- the criterion `lock_time` applies
and the dump-grid resolution floor every `period_jitter` figure carries -- is
stated once in `measure.py`'s module docstring. `measure.py` re-exports every
public name defined here, so existing callers keep importing from
`harness.measure` unchanged.
"""

from __future__ import annotations

from math import isfinite
from statistics import fmean, median, pstdev

from .measure_spec import LockSpec, MeasureError


def parse_wrdata(text: str) -> tuple:
    """Parse an ngspice `wrdata` ASCII dump into (times, values).

    `wrdata` writes one whitespace-separated row per sample, with no header:
    the x column (time) followed by the vector's value. Extra columns from
    additional vectors are ignored here -- this reducer measures one node.
    """
    times, values = [], []
    for line in text.splitlines():
        parts = line.split()
        if len(parts) < 2:
            continue
        try:
            t, v = float(parts[0]), float(parts[1])
        except ValueError:
            continue
        times.append(t)
        values.append(v)
    if not times:
        raise MeasureError("waveform dump contained no samples")
    return times, values


def parse_wrdata_columns(text: str, n_vectors: int, *, strict: bool = False) -> tuple:
    """Parse a multi-vector ngspice `wrdata` dump into (times, [values, ...]).

    Accepts both layouts ngspice can write for `n_vectors` vectors: the
    `wr_singlescale` one (`t v1 v2 ... vn`, which `build_control_block` asks
    for) and the default paired one (`t v1 t v2 ... t vn`). The first
    numeric row determines the layout of the entire dump. A width change
    could otherwise make a timestamp look like a node voltage.

    Strict mode is for harness-produced dumps with no header. Every nonblank
    row must be numeric and finite, and a paired layout must give every
    vector the same timestamp.
    """
    if n_vectors < 1:
        raise MeasureError("parse_wrdata_columns needs at least one vector")
    times = []
    columns = [[] for _ in range(n_vectors)]
    width = None
    for line_no, line in enumerate(text.splitlines(), start=1):
        parts = line.split()
        if not parts:
            continue
        try:
            nums = [float(p) for p in parts]
        except ValueError as exc:
            if strict:
                raise MeasureError(f"waveform dump row {line_no} is not numeric") from exc
            continue
        if strict and not all(isfinite(n) for n in nums):
            raise MeasureError(f"waveform dump row {line_no} contains a nonfinite value")
        if width is None:
            width = len(nums)
            if width not in (n_vectors + 1, 2 * n_vectors):
                raise MeasureError(
                    f"waveform dump row {line_no} has {width} columns; expected "
                    f"{n_vectors + 1} (single scale) or {2 * n_vectors} (paired) "
                    f"for {n_vectors} vector(s)"
                )
        elif len(nums) != width:
            raise MeasureError(
                f"waveform dump row {line_no} has {len(nums)} columns; expected "
                f"{width} from the first sample"
            )
        if width == n_vectors + 1:
            row = nums[1:]
        else:
            if strict and any(t != nums[0] for t in nums[2::2]):
                raise MeasureError(f"waveform dump row {line_no} has mismatched timestamps")
            row = nums[1::2]
        times.append(nums[0])
        for col, v in zip(columns, row):
            col.append(v)
    if not times:
        raise MeasureError("waveform dump contained no samples")
    return times, columns


def parse_linearized_wrdata(text: str, n_vectors: int, *, step_s: float, stop_s: float) -> tuple:
    """Read a complete, uniform ngspice `linearize` grid before measuring it.

    The harness runs `tran` from time zero and passes the two card literals
    through `parse_spice_time`. ngspice's linearize emits
    int(TSTOP / TSTEP + 1.5) samples, indexed from zero. Validate
    each timestamp as well as the count, so duplicate, shifted or missing
    samples cannot be mistaken for a stopped clock or valid interpolated
    edges. Allow for the default printed timestamp precision (nine
    significant digits), but never tolerate a displacement of a grid step.
    """
    try:
        times, columns = parse_wrdata_columns(text, n_vectors, strict=True)
    except MeasureError as exc:
        raise MeasureError(f"incomplete evidence: {exc}") from exc

    if not (isfinite(step_s) and step_s > 0 and isfinite(stop_s) and stop_s > 0):
        raise MeasureError("linearized waveform requires positive finite TSTEP and TSTOP")
    # Match com_linearize's order of operations. Moving the +1 outside
    # the cast can lose a row when the ratio is just below a half step.
    expected_count = int(stop_s / step_s + 1.5)
    if len(times) != expected_count:
        raise MeasureError(
            f"incomplete evidence: waveform dump has {len(times)} samples; "
            f"expected {expected_count} on the {step_s:g} s sampling grid"
        )
    tolerance = min(step_s / 4, stop_s * 1e-8)
    for i, t in enumerate(times):
        expected = i * step_s
        if abs(t - expected) > tolerance:
            raise MeasureError(
                f"incomplete evidence: waveform sample {i + 1} is at {t:.9g} s; "
                f"expected {expected:.9g} s on the sampling grid"
            )
    return times, columns


def ripple_pp(times, values, t_from: float, t_to: float | None = None) -> tuple | None:
    """(min, max, peak-to-peak) of `values` over samples with
    `t_from <= t <= t_to` (`t_to=None` means through the end of the trace).

    Returns None when no sample falls inside the window -- never a zero
    ripple, which would read as a (spuriously perfect) measurement.

    This is a plain extremum statistic over the *samples it is given*: on a
    dump `linearize`d onto a uniform grid, any excursion narrower than the
    grid step is attenuated by the resampling, so the result is the ripple
    as seen at that grid's bandwidth, not an unbounded-bandwidth peak.
    """
    window = [
        v for t, v in zip(times, values) if t >= t_from and (t_to is None or t <= t_to)
    ]
    if not window:
        return None
    lo, hi = min(window), max(window)
    return lo, hi, hi - lo


def edge_times(times, values, threshold: float, hysteresis: float = 0.0) -> tuple:
    """Interpolated threshold-crossing times, split into rising and falling.

    A crossing is only *accepted* once the signal has travelled past the far
    hysteresis rail (`threshold +/- hysteresis`), which rejects ringing that
    re-crosses the threshold without completing a real transition; the time
    reported is still the interpolated crossing of `threshold` itself, not of
    the rail, so the measurement is not biased by the hysteresis band.
    """
    hi = threshold + hysteresis
    lo = threshold - hysteresis
    rising, falling = [], []
    state = "high" if values[0] >= threshold else "low"
    for i in range(1, len(values)):
        v = values[i]
        if state == "low" and v >= hi:
            rising.append(_interpolate_back(times, values, i, threshold, rising_edge=True))
            state = "high"
        elif state == "high" and v <= lo:
            falling.append(_interpolate_back(times, values, i, threshold, rising_edge=False))
            state = "low"
    return rising, falling


def _interpolate_back(times, values, i: int, threshold: float, *, rising_edge: bool) -> float:
    """Linearly interpolate the crossing of `threshold` at or before sample `i`.

    Walks back to the last sample on the far side of `threshold` so the
    interpolation happens across the pair that actually brackets it, even
    when the accepted-crossing sample `i` is further along the transition
    (which is the normal case once hysteresis is in play).
    """
    j = i
    while j > 0:
        prev = values[j - 1]
        if (rising_edge and prev < threshold) or (not rising_edge and prev > threshold):
            break
        j -= 1
    v0, v1 = values[j - 1], values[j]
    t0, t1 = times[j - 1], times[j]
    if v1 == v0:
        return t1
    return t0 + (threshold - v0) * (t1 - t0) / (v1 - v0)


def mean_frequency(rising, t_from: float | None = None) -> float | None:
    """Mean frequency over the rising edges at or after `t_from`."""
    edges = [t for t in rising if t_from is None or t >= t_from]
    if len(edges) < 2:
        return None
    return (len(edges) - 1) / (edges[-1] - edges[0])


def duty_cycle(rising, falling, t_from: float | None = None) -> float | None:
    """Mean high-time / period over complete cycles at or after `t_from`."""
    ratios = []
    for k in range(len(rising) - 1):
        r, nxt = rising[k], rising[k + 1]
        if t_from is not None and r < t_from:
            continue
        fall = next((f for f in falling if r < f < nxt), None)
        if fall is None:
            continue
        period = nxt - r
        if period <= 0:
            continue
        ratios.append((fall - r) / period)
    if not ratios:
        return None
    return fmean(ratios)


def transition_times(
    times,
    values,
    v_lo: float,
    v_hi: float,
    frac_lo: float = 0.1,
    frac_hi: float = 0.9,
    t_from: float | None = None,
) -> tuple:
    """Rise/fall transition durations of the measured node (issue #186).

    A rising edge's duration is the time between its linearly interpolated
    crossing of `v_lo + frac_lo*(v_hi - v_lo)` and its crossing of
    `v_lo + frac_hi*(v_hi - v_lo)` (the reverse order, high level first, for
    a falling edge) -- the same linear-interpolation-between-the-bracketing-
    sample-pair method `edge_times`/`_interpolate_back` use for a single
    threshold, applied at two levels instead of one.

    Returns `(rise_times, fall_times)`, each a list of durations in seconds,
    one entry per edge that completes a **monotonic** crossing of both
    levels in the expected direction: an excursion that reverses before
    reaching the far level (e.g. ringing that re-crosses the near level) is
    silently dropped rather than contributing a bogus duration, mirroring
    `edge_times`' treatment of a crossing that never resolves. An edge whose
    near-level crossing lands before `t_from` is excluded, the same
    settle/lock-window convention `duty_cycle`/`mean_frequency` use.

    `v_lo`/`v_hi` are the node's assumed rail-to-rail swing (typically `0`
    and the PVT point's own supply voltage, mirroring `threshold_frac`'s
    convention), not a per-edge measured extremum -- a node that does not
    swing rail-to-rail under-reports both levels' separation and so
    over-reports the transition time, which is a property of the DUT stated
    once by the caller, not inferred edge-by-edge.
    """
    if frac_hi <= frac_lo:
        raise MeasureError(
            f"transition_times needs frac_lo < frac_hi -- got frac_lo={frac_lo!r}, "
            f"frac_hi={frac_hi!r}"
        )
    lo = v_lo + frac_lo * (v_hi - v_lo)
    hi = v_lo + frac_hi * (v_hi - v_lo)
    rises, falls = [], []
    pending_rise: float | None = None  # interpolated `lo` crossing time, going up
    pending_fall: float | None = None  # interpolated `hi` crossing time, going down
    for i in range(1, len(values)):
        t0, t1 = times[i - 1], times[i]
        v0, v1 = values[i - 1], values[i]
        if v0 != v1:
            if v0 < lo <= v1:
                pending_rise = t0 + (lo - v0) * (t1 - t0) / (v1 - v0)
            if pending_rise is not None and v0 < hi <= v1:
                t_hi = t0 + (hi - v0) * (t1 - t0) / (v1 - v0)
                if t_from is None or pending_rise >= t_from:
                    rises.append(t_hi - pending_rise)
                pending_rise = None

            if v0 > hi >= v1:
                pending_fall = t0 + (hi - v0) * (t1 - t0) / (v1 - v0)
            if pending_fall is not None and v0 > lo >= v1:
                t_lo = t0 + (lo - v0) * (t1 - t0) / (v1 - v0)
                if t_from is None or pending_fall >= t_from:
                    falls.append(t_lo - pending_fall)
                pending_fall = None

        # A reversal before the far level completes cancels the pending
        # crossing rather than letting the next excursion complete it with a
        # stale start time.
        if pending_rise is not None and v1 < lo:
            pending_rise = None
        if pending_fall is not None and v1 > hi:
            pending_fall = None
    return rises, falls


def output_levels(times, values, threshold: float, t_from: float | None = None) -> tuple:
    """`(v_oh, v_ol, v_max, v_min)` of a rail-to-rail trace from `t_from`.

    V_OH / V_OL are the *medians* of the samples above / below `threshold`
    (the clock's own crossing level), not the extremes: a ringing edge
    overshoots the rail by a few mV for a few samples, and an extreme would
    report that overshoot as the level. The true extremes are returned too so
    a record can print both. The dump is `linearize`d onto a uniform grid, so
    a sample median is a time-weighted median. Any element is `None` when the
    window holds no sample on that side of the threshold (a stuck node has a
    V_OH or a V_OL, never both).
    """
    highs, lows, every = [], [], []
    for t, v in zip(times, values):
        if t_from is not None and t < t_from:
            continue
        every.append(v)
        (highs if v > threshold else lows).append(v)
    if not every:
        return None, None, None, None
    return (
        median(highs) if highs else None,
        median(lows) if lows else None,
        max(every),
        min(every),
    )


def lock_time(rising, spec: LockSpec) -> tuple:
    """Apply the harness's one lock criterion (stated in `measure.py`'s module
    docstring, "What 'locked' means here"). Returns (locked, time_to_lock)."""
    w = spec.window_cycles
    if len(rising) < w + 1 + spec.min_hold_cycles:
        return False, None
    n_windows = len(rising) - w
    target, tol = spec.target_hz, spec.tolerance_frac
    last_out_of_band = -1
    for i in range(n_windows):
        span = rising[i + w] - rising[i]
        if span <= 0:
            last_out_of_band = i
            continue
        f = w / span
        if abs(f - target) > tol * target:
            last_out_of_band = i
    first = last_out_of_band + 1
    if first >= n_windows:
        return False, None
    # Cycles of in-band data remaining after the candidate lock instant.
    if (len(rising) - 1) - first < spec.min_hold_cycles:
        return False, None
    return True, rising[first]


def period_jitter(rising, t_from: float | None = None) -> tuple:
    """Row 9's quantity. Returns `(jitter_frac, n_cycles)`.

    `jitter_frac` is `pstdev(T_k) / mean(T_k)` over the consecutive cycles
    `T_k = rising[k+1] - rising[k]` whose *opening* edge is at or after
    `t_from` -- i.e. the population is the cycles the loop ran through after
    the caller's chosen start instant, never a cycle straddling it. It is a
    fraction; the percentage `spec/target-spec.md` row 9 states is
    `100 * jitter_frac`.

    Callers pass `t_from=t_lock` (see `lock_time`) so the population is the
    post-lock one row 9 is stated over. This function does not re-derive
    edges and does not apply a lock criterion of its own -- see `measure.py`'s
    module docstring, "What period jitter means here".

    `jitter_frac` is `None` (with `n_cycles` still reported) when there are
    fewer than two periods in the population, or when the population's mean
    period is non-positive: too little data is reported as too little data,
    never as a jitter of zero.

    **This figure carries the dump grid's resolution floor**, and at a tight
    bound that floor can be a large fraction of it -- 2.371 % of the output
    period for a 200 ps grid at one of `sim/pll-lock-mc`'s own measured
    periods, against a 1.0 % bound. The floor is measured (`sim/jitter-floor/`)
    rather than argued, it can only *inflate* this number (the per-edge error
    is independent and adds in quadrature), and the grid a defensible row-9
    figure needs is stated in `measure.py`'s module docstring under "The dump
    grid puts a floor under this figure". Read a number from here together
    with the `tran_step` that produced it.
    """
    edges = [t for t in rising if t_from is None or t >= t_from]
    periods = [b - a for a, b in zip(edges, edges[1:])]
    n_cycles = len(periods)
    if n_cycles < 2:
        return None, n_cycles
    mean_period = fmean(periods)
    if mean_period <= 0:
        return None, n_cycles
    return pstdev(periods) / mean_period, n_cycles
