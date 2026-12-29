"""The spec/stimulus half of the measurement layer: the manifest schema, SPICE
literals, value formatters and the ngspice `.control` stimulus.

Split out of `measure.py` (issue #640), whose module docstring describes the
two halves of that layer; this is the first, so a narrow consumer --
`acmeasure.py` (SPICE literal parsing), `cpmeasure.py`, `report.py` (the
formatters) -- imports the schema without the trace reduction:

- SPICE literal parsing (`parse_spice_literal`, `parse_spice_time`) and the
  `MeasureError` every layer of the measurement raises;
- the `*Spec` dataclasses a `tb.json` manifest's `measure` block parses into
  (`SweepPoint` through `MeasureSpec.from_manifest`);
- the value formatters the records render with (`format_v`, `format_hz`,
  `format_s` and their `_fmt_*` implementations);
- the analysis the runner injects per PVT point: `waveform_names` and
  `build_control_block`.

Stdlib only: this module imports nothing else from `sim/harness`, and is the
bottom layer of the `measure_spec` -> `measure_waveform` -> `measure`
dependency DAG. `measure.py` re-exports every public name defined here, so
existing callers keep importing from `harness.measure` unchanged.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace

# Echoed by `build_control_block` as the last statement of the injected
# `.control` section. ngspice does not print its usual "Total analysis time"
# banner for an analysis driven from a `.control` block, so a measurement run
# needs its own completion marker -- one ngspice only reaches by executing
# every `tran` in the block.
COMPLETION_MARKER = "sim/harness: analysis complete"

_SUFFIX_EXPONENT = {
    "": 0, "f": -15, "p": -12, "n": -9, "u": -6, "m": -3,
    "k": 3, "meg": 6, "g": 9, "t": 12,
}
_TIME_RE = re.compile(
    r"^\s*([+-]?(?:[0-9]+\.?[0-9]*|\.[0-9]+))(?:[eE]([+-]?[0-9]+))?\s*([a-zA-Z]*)\s*$"
)


class MeasureError(ValueError):
    """A malformed `measure` manifest block, or an unusable waveform dump."""


def parse_spice_literal(text: str | float | int, *, kind: str = "time") -> float:
    """Parse a SPICE numeric literal (`50p`, `200n`, `40u`, `2ns`, `1meg`).

    Shared by `parse_spice_time` (time literals) and
    `sim.harness.acmeasure.parse_spice_freq` (frequency literals) -- the
    regex, suffix table, and `meg`-is-1e6 footgun are identical for both; the
    only thing that varies is the domain word (`kind`) substituted into the
    error message, e.g. "not a SPICE {kind} literal".

    SPICE's classic footgun is honored: `m` is milli and `meg` is 1e6. A
    trailing unit letter after the suffix (`ns`, `us`) is ignored, as ngspice
    itself ignores it.
    """
    if isinstance(text, (int, float)):
        return float(text)
    m = _TIME_RE.match(text)
    if not m:
        raise MeasureError(f"not a SPICE {kind} literal: {text!r}")
    coefficient, exponent, suffix = m.groups()
    suffix = suffix.lower()
    suffix_exponent = _SUFFIX_EXPONENT.get("meg" if suffix.startswith("meg") else suffix[:1])
    if suffix_exponent is None:
        raise MeasureError(f"unknown SPICE {kind} suffix in {text!r}")

    # ngspice INPevaluate accumulates all coefficient digits before applying
    # one decimal exponent. float("800.275") * 1e-9 rounds differently from
    # 800275 * 1e-12, enough to select a different linearize endpoint.
    whole, _, fraction = coefficient.lstrip("+-").partition(".")
    mantissa = 0.0
    for digit in whole + fraction:
        # Preserve INPevaluate's binary64 operation order for long literals.
        mantissa = (10.0 * mantissa + ord(digit)) - ord("0")
    power = int(exponent or 0) + suffix_exponent - len(fraction)
    try:
        factor = 10.0 ** power
    except OverflowError:
        factor = float("inf")
    return (-mantissa if coefficient.startswith("-") else mantissa) * factor


def parse_spice_time(text: str | float | int) -> float:
    """Parse a SPICE time literal (`50p`, `200n`, `40u`, `2ns`, `1meg`).

    SPICE's classic footgun is honored: `m` is milli and `meg` is 1e6. A
    trailing unit letter after the suffix (`ns`, `us`) is ignored, as ngspice
    itself ignores it.
    """
    return parse_spice_literal(text, kind="time")


def _fmt_sweep_v(v: float) -> str:
    """3 decimals, or 4 when the value needs them (per-point tables, issue #422)."""
    return f"{v:.3f}" if round(v, 3) == round(v, 6) else f"{v:.4f}"


def _fmt_v(value: float | None) -> str:
    if value is None:
        return "-"
    mag = abs(value)
    if mag >= 1.0:
        return f"{value:.4g} V"
    if mag >= 1e-3:
        return f"{value * 1e3:.4g} mV"
    return f"{value * 1e6:.4g} uV"


def format_v(value: float | None) -> str:
    """Public voltage formatter, for report.py's ripple table."""
    return _fmt_v(value)


def _fmt_hz(value: float | None) -> str:
    if value is None:
        return "-"
    if value >= 1e9:
        return f"{value / 1e9:.4g} GHz"
    if value >= 1e6:
        return f"{value / 1e6:.4g} MHz"
    if value >= 1e3:
        return f"{value / 1e3:.4g} kHz"
    return f"{value:.4g} Hz"


def _fmt_s(value: float | None) -> str:
    if value is None:
        return "-"
    if value < 1e-9:
        return f"{value * 1e12:.4g} ps"
    if value < 1e-6:
        return f"{value * 1e9:.4g} ns"
    if value < 1e-3:
        return f"{value * 1e6:.4g} us"
    return f"{value * 1e3:.4g} ms"


def format_hz(value: float | None) -> str:
    """Public alias of the internal frequency formatter, for report.py."""
    return _fmt_hz(value)


def format_s(value: float | None) -> str:
    """Public alias of the internal time formatter, for report.py."""
    return _fmt_s(value)


@dataclass(frozen=True)
class SweepPoint:
    """One value of a swept independent source within a single PVT point."""

    source: str
    value: float
    label: str


@dataclass(frozen=True)
class LockSpec:
    target_hz: float
    tolerance_frac: float
    window_cycles: int
    min_hold_cycles: int

    @property
    def summary(self) -> str:
        return (
            f"mean output frequency over every sliding window of "
            f"{self.window_cycles} output cycles stays within "
            f"+/-{self.tolerance_frac * 100:g}% of {self.target_hz / 1e6:g} MHz "
            f"through the end of the transient, with at least "
            f"{self.min_hold_cycles} cycles of in-band data after the lock instant"
        )


@dataclass(frozen=True)
class JitterSpec:
    """The `measure.jitter` block of a `tb.json` manifest, parsed.

    `max_frac` is the bound as a **fraction of the output period** (`0.01` is
    `spec/target-spec.md` row 9's ratified 1.0 %), or `None` for a campaign
    that wants the number recorded without a bound stated against it.
    """

    max_frac: float | None = None
    min_cycles: int = 20
    # Unlike `acmeasure.AcSpec.gate_on_bounds` (default `false`, because rows 6
    # and 7 are DRAFT and a harness verdict must not read as ratifying one),
    # this defaults to `true`: row 9 IS ratified, so a manifest that states the
    # bound at all is stating a ratified one, and a point that misses it cannot
    # honestly be folded into a PASS. A characterization campaign that wants
    # the number reported without gating on it says so explicitly.
    gate_on_bound: bool = True

    @property
    def summary(self) -> str:
        population = (
            f"a population of at least {self.min_cycles} consecutive post-lock "
            f"output cycles"
        )
        if self.max_frac is None:
            return (
                f"period jitter -- the standard deviation of the measured period "
                f"over {population}, divided by that population's mean period -- "
                f"is reported for each point; this manifest states no bound"
            )
        return (
            f"the standard deviation of the measured period over {population}, "
            f"divided by that population's mean period, is at most "
            f"{self.max_frac * 100:g}% "
            + (
                "(gated: a point that misses it FAILs)"
                if self.gate_on_bound
                else "(reported, but not gated on, for this manifest)"
            )
        )


@dataclass(frozen=True)
class RippleSpec:
    """The optional `measure.ripple` block: which DC-ish nodes to reduce to a
    peak-to-peak ripple figure, and over how long a settled window.

    The window is the **final** `window_s` of the transient,
    `[tran_stop - window_s, tran_stop]`. Anchoring it to the end of the run
    rather than to the measured lock instant is deliberate: the lock
    criterion is a +/- few-percent frequency band, and a loop that has just
    entered it is still slewing `VCTRL` towards its final value -- a window
    starting at the lock instant would fold that residual settling drift into
    the "ripple" figure. See `ripple_pp`.
    """

    nodes: tuple
    window_s: float

    @property
    def summary(self) -> str:
        names = ", ".join(f"v({n})" for n in self.nodes)
        return f"peak-to-peak of {names} over the final {_fmt_s(self.window_s)} of the transient"


@dataclass(frozen=True)
class QuadSpec:
    """The optional `measure.quadrature` block (issue #422): the phase offset
    of `quad`'s rising edges from `ref`'s, in degrees of `ref`'s period,
    measured edge-to-edge from the simulated waveforms (never derived from a
    closed form), plus both nodes' duty cycles, graded against stated bounds.

    Open-loop sweep grades are reported separately from the plumbing verdict.
    When lock is required, the point must also pass the post-lock phase and
    duty checks. `freq_tolerance`
    (fraction of `target_freq_hz`) bounds how far `ref`'s frequency may sit
    from the requested operating frequency for the point to be *gradable*.
    """

    ref: str
    quad: str
    target_deg: float = 90.0
    window_deg: float = 72.0
    duty_min: float = 0.45
    duty_max: float = 0.55
    target_freq_hz: float | None = None
    freq_tolerance: float = 0.10

    @property
    def summary(self) -> str:
        freq = ""
        if self.target_freq_hz is not None:
            freq = (f", post-lock mean v({self.ref}) frequency {self.target_freq_hz / 1e6:g} MHz "
                    f"+/- {self.freq_tolerance * 100:g}%")
        return (
            f"v({self.quad}) rising-edge lag behind v({self.ref}) in degrees of "
            f"v({self.ref})'s period, window {self.target_deg:g} +/- {self.window_deg:g} deg, "
            f"duty bound {self.duty_min * 100:g}-{self.duty_max * 100:g}% on both{freq}"
        )


@dataclass(frozen=True)
class TransitionSpec:
    """The optional `measure.transition` block: reduce the measured node's
    own edges to a rise/fall transition time (issue #186), reported --
    never gated -- alongside frequency/duty/jitter.

    `frac_lo`/`frac_hi` are fractions of the node's `[0, supply_v]` swing
    (the same convention `threshold_frac` uses for the 50% crossing), the
    levels a rising edge's duration is measured between (in the reverse
    order for a falling edge). The conventional figure is 10-90%
    (`frac_lo=0.1`, `frac_hi=0.9`, this module's default); `sim/jitter-floor`
    also cites 20-80% as an equally defensible alternative convention, so a
    manifest that wants it states so explicitly rather than this module
    picking for it.
    """

    frac_lo: float = 0.1
    frac_hi: float = 0.9

    @property
    def summary(self) -> str:
        return (
            f"{self.frac_lo * 100:g}-{self.frac_hi * 100:g}% transition time "
            f"(rise/fall separately), each edge's duration between linearly "
            f"interpolated crossings of {self.frac_lo:g}*VDD and "
            f"{self.frac_hi:g}*VDD"
        )


@dataclass(frozen=True)
class LevelsSpec:
    """The optional `measure.levels` block: reduce the measured node to its
    settled output levels V_OH / V_OL (issue #232), reported -- never
    gated -- alongside frequency/duty.

    `voh_min_frac` / `vol_max_frac` are the fractions of the point's own
    supply the record *compares* the levels against (the DRAFT row 15 numbers,
    0.9*VDD and 0.1*VDD); the comparison is printed as a plain
    "meets"/"misses" clause and decides nothing, so a miss is recorded as a
    miss and the bound is never edited to fit.
    """

    voh_min_frac: float = 0.9
    vol_max_frac: float = 0.1

    @property
    def summary(self) -> str:
        return (
            f"settled output levels: V_OH = median of the samples above the "
            f"threshold crossing, V_OL = median of those below it, compared "
            f"with {self.voh_min_frac:g}*VDD / {self.vol_max_frac:g}*VDD"
        )


@dataclass(frozen=True)
class MeasureSpec:
    """The `measure` block of a `tb.json` manifest, parsed."""

    node: str
    tran_step: str
    tran_stop: str
    timeout_s: int = 3600
    threshold_frac: float = 0.5
    hysteresis_frac: float = 0.15
    settle_from_s: float = 0.0
    min_edges: int = 4
    ic: tuple = ()
    uic: bool = False
    sweep: tuple = ()
    lock: LockSpec | None = None
    jitter: JitterSpec | None = None
    require_lock: bool = False
    require_oscillation: bool = True
    # For a swept campaign: how many of the swept values must oscillate for
    # the PVT point to pass. A characterization sweep deliberately runs past
    # the edges of the tuning range -- "the ring is dead at the bottom of the
    # swept range" is data, not a harness failure -- so such a manifest sets
    # `require_oscillation` false and gates on this count instead, which still
    # catches the real failure (a corner where nothing oscillates at all).
    min_oscillating_points: int = 0
    extra_nodes: tuple = field(default=())
    ripple: RippleSpec | None = None
    transition: TransitionSpec | None = None
    levels: LevelsSpec | None = None
    # The optional `measure.options` block: ngspice `.options` cards (name,
    # value) the injected analysis runs under -- see "The integrator's
    # tolerance puts a second floor under this figure" in `measure.py`'s
    # module docstring. Empty means ngspice's own defaults, and a manifest
    # that declares none gets a byte-for-byte unchanged control block.
    sim_options: tuple = field(default=())
    # The optional `measure.tran_max_step`: ngspice's TMAX, the cap on the
    # internal timestep. Unset, ngspice caps the step at `tran_step`, so the
    # dump grid and the step cap are one knob; setting it decouples them, so
    # a manifest can dump on a finer grid than it integrates on without
    # paying for a finer integration (issue #202).
    tran_max_step: str | None = None
    # `measure.quadrature` (issue #422) and the `measure.sweep.per_point`
    # table: corner_id -> that PVT point's own swept values (same length as
    # `sweep`), so a campaign can aim each corner at its own VCTRL.
    quadrature: QuadSpec | None = None
    sweep_tables: tuple = field(default=())

    def resolved(self, prefix: str):
        """This spec with `sweep` replaced by the per-point table entry for
        the PVT point named by `prefix` (`<corner_id>-`), if one exists."""
        key = prefix[:-1] if prefix.endswith("-") else prefix
        for corner_id, points in self.sweep_tables:
            if corner_id == key:
                return replace(self, sweep=points)
        return self

    @property
    def options_card(self) -> str | None:
        """The `.options` card this spec injects, or None when it states none."""
        if not self.sim_options:
            return None
        return ".options " + " ".join(f"{k}={v}" for k, v in self.sim_options)

    @property
    def tran_card(self) -> str:
        """The `tran` card `build_control_block` injects: TSTART (always 0
        in this harness) appears only when TMAX does, matching ngspice's
        positional `tran TSTEP TSTOP [TSTART [TMAX]] [UIC]`."""
        card = f"tran {self.tran_step} {self.tran_stop}"
        if self.tran_max_step is not None:
            # TMAX is the fourth positional argument, after TSTART.
            card += f" 0 {self.tran_max_step}"
        card += " uic" if self.uic else ""
        return card

    @property
    def tran_stop_s(self) -> float:
        return parse_spice_time(self.tran_stop)

    @property
    def dump_nodes(self) -> tuple:
        """Every node this spec dumps, in `wrdata` column order.

        The measured `node` is always first (so `parse_wrdata`'s two-column
        read of a dump is unchanged), then `extra_nodes`, then any ripple node
        not already listed. Duplicates are dropped, first occurrence wins.
        """
        ordered = []
        ripple_nodes = self.ripple.nodes if self.ripple else ()
        quad_nodes = (self.quadrature.ref, self.quadrature.quad) if self.quadrature else ()
        for n in (self.node,) + tuple(self.extra_nodes) + tuple(ripple_nodes) + quad_nodes:
            if n not in ordered:
                ordered.append(n)
        return tuple(ordered)

    @classmethod
    def from_manifest(cls, manifest: dict):
        block = manifest.get("measure")
        if not block:
            return None
        for required in ("node", "tran_step", "tran_stop"):
            if required not in block:
                raise MeasureError(f"manifest `measure` block is missing {required!r}")

        lock = None
        if "lock" in block:
            lk = block["lock"]
            missing = [k for k in ("target_hz", "tolerance_frac", "window_cycles") if k not in lk]
            if missing:
                raise MeasureError(
                    f"manifest `measure.lock` block is missing {', '.join(missing)}"
                )
            lock = LockSpec(
                target_hz=float(lk["target_hz"]),
                tolerance_frac=float(lk["tolerance_frac"]),
                window_cycles=int(lk["window_cycles"]),
                min_hold_cycles=int(lk.get("min_hold_cycles", lk["window_cycles"])),
            )

        require_lock = bool(block.get("require_lock", False))
        if require_lock and lock is None:
            raise MeasureError(
                "manifest `measure.require_lock` is true but there is no "
                "`measure.lock` block: no lock criterion would be applied, so an "
                "unmeasured lock could PASS"
            )

        jitter = None
        if "jitter" in block:
            jt = block["jitter"]
            if jt is None:
                jt = {}
            if not isinstance(jt, dict):
                raise MeasureError("manifest `measure.jitter` block must be an object")
            raw_max = jt.get("max_frac")
            max_frac = None if raw_max is None else float(raw_max)
            if max_frac is not None and not 0.0 < max_frac < 1.0:
                raise MeasureError(
                    f"manifest `measure.jitter.max_frac` must be a fraction of the "
                    f"output period in (0, 1) -- got {raw_max!r}; row 9's ratified "
                    f"1.0 % bound is 0.01, not 1.0"
                )
            min_cycles = int(jt.get("min_cycles", 20))
            if min_cycles < 2:
                raise MeasureError(
                    "manifest `measure.jitter.min_cycles` must be at least 2 "
                    "(a standard deviation needs two periods)"
                )
            gate_on_bound = bool(jt.get("gate_on_bound", True))
            # The two knobs are coupled -- see "A gated bound may not ask for
            # more cycles than the lock criterion guarantees" in `measure.py`'s
            # module docstring. `lock_time` only reports a lock once at least
            # `min_hold_cycles` cycles of in-band data follow the lock
            # instant, and the jitter population is exactly those cycles, so a
            # gated bound asking for more would FAIL a locked point for a
            # shortfall it was arithmetically incapable of avoiding.
            if (
                lock is not None
                and gate_on_bound
                and max_frac is not None
                and min_cycles > lock.min_hold_cycles
            ):
                raise MeasureError(
                    f"manifest `measure.jitter.min_cycles` ({min_cycles}) exceeds "
                    f"`measure.lock.min_hold_cycles` ({lock.min_hold_cycles}), and "
                    f"this manifest gates on its jitter bound. A locked point's "
                    f"jitter population is exactly the in-band cycles the lock "
                    f"criterion held for, so every locked point whose population "
                    f"lands in the {lock.min_hold_cycles}-{min_cycles} cycle gap "
                    f"would FAIL for a shortfall it could not avoid -- an artefact "
                    f"verdict recorded as a design miss. Lower min_cycles to at "
                    f"most {lock.min_hold_cycles}, raise min_hold_cycles to at "
                    f"least {min_cycles}, or set `gate_on_bound` false to report "
                    f"the number without gating on it"
                )
            jitter = JitterSpec(
                max_frac=max_frac,
                min_cycles=min_cycles,
                gate_on_bound=gate_on_bound,
            )

        sweep = ()
        sweep_tables = ()
        if "sweep" in block:
            sw = block["sweep"]
            for required in ("source", "values"):
                if required not in sw:
                    raise MeasureError(f"manifest `measure.sweep` block is missing {required!r}")
            quantity = sw.get("quantity", sw["source"])
            def _points(values):
                return tuple(
                    SweepPoint(
                        source=sw["source"],
                        value=float(v),
                        label=f"{quantity}={_fmt_sweep_v(float(v))}V",
                    )
                    for v in values
                )

            sweep = _points(sw["values"])
            per_point = sw.get("per_point") or {}
            for cid, vals in per_point.items():
                if len(vals) != len(sweep):
                    raise MeasureError(
                        f"manifest `measure.sweep.per_point[{cid!r}]` has {len(vals)} "
                        f"values; it must match `values` ({len(sweep)}) so every "
                        "point dumps the same number of waveforms"
                    )
                sweep_tables = sweep_tables + ((cid, _points(vals)),)

        ripple = None
        if "ripple" in block:
            rp = block["ripple"]
            missing = [k for k in ("nodes", "window") if k not in rp]
            if missing:
                raise MeasureError(
                    f"manifest `measure.ripple` block is missing {', '.join(missing)}"
                )
            nodes = tuple(rp["nodes"])
            if not nodes:
                raise MeasureError("manifest `measure.ripple.nodes` is empty")
            window_s = parse_spice_time(rp["window"])
            stop_s = parse_spice_time(str(block["tran_stop"]))
            if not 0.0 < window_s <= stop_s:
                raise MeasureError(
                    f"manifest `measure.ripple.window` ({rp['window']!r}) must be "
                    f"positive and no longer than tran_stop ({block['tran_stop']!r})"
                )
            if sweep:
                # A swept campaign re-runs the transient per swept value; a
                # per-sweep ripple figure is not something any campaign needs
                # yet, so refuse it rather than silently reducing only one.
                raise MeasureError("`measure.ripple` is not supported on a swept manifest")
            ripple = RippleSpec(nodes=nodes, window_s=window_s)

        transition = None
        if "transition" in block:
            trb = block["transition"]
            if trb is None or trb is True:
                trb = {}
            if not isinstance(trb, dict):
                raise MeasureError(
                    "manifest `measure.transition` block must be an object "
                    "(or `true` for the default 10-90%)"
                )
            frac_lo = float(trb.get("frac_lo", 0.1))
            frac_hi = float(trb.get("frac_hi", 0.9))
            if not 0.0 <= frac_lo < frac_hi <= 1.0:
                raise MeasureError(
                    "manifest `measure.transition` fractions must satisfy "
                    f"0 <= frac_lo < frac_hi <= 1 -- got frac_lo={frac_lo!r}, "
                    f"frac_hi={frac_hi!r}"
                )
            transition = TransitionSpec(frac_lo=frac_lo, frac_hi=frac_hi)

        levels = None
        if "levels" in block:
            lvb = block["levels"]
            if lvb is None or lvb is True:
                lvb = {}
            if not isinstance(lvb, dict):
                raise MeasureError(
                    "manifest `measure.levels` block must be an object "
                    "(or `true` for the 0.9*VDD / 0.1*VDD comparison)"
                )
            voh_min = float(lvb.get("voh_min_frac", 0.9))
            vol_max = float(lvb.get("vol_max_frac", 0.1))
            if not 0.0 <= vol_max < voh_min <= 1.0:
                raise MeasureError(
                    "manifest `measure.levels` fractions must satisfy "
                    f"0 <= vol_max_frac < voh_min_frac <= 1 -- got "
                    f"vol_max_frac={vol_max!r}, voh_min_frac={voh_min!r}"
                )
            levels = LevelsSpec(voh_min_frac=voh_min, vol_max_frac=vol_max)

        quadrature = None
        if "quadrature" in block:
            qb = block["quadrature"]
            missing = [k for k in ("ref", "quad") if k not in qb]
            if missing:
                raise MeasureError(
                    f"manifest `measure.quadrature` block is missing {', '.join(missing)}"
                )
            quadrature = QuadSpec(
                ref=qb["ref"],
                quad=qb["quad"],
                target_deg=float(qb.get("target_deg", 90.0)),
                window_deg=float(qb.get("window_deg", 72.0)),
                duty_min=float(qb.get("duty_min", 0.45)),
                duty_max=float(qb.get("duty_max", 0.55)),
                target_freq_hz=(
                    float(qb["target_freq_hz"]) if "target_freq_hz" in qb else None
                ),
                freq_tolerance=float(qb.get("freq_tolerance", 0.10)),
            )
            if not 0.0 <= quadrature.duty_min < quadrature.duty_max <= 1.0:
                raise MeasureError("`measure.quadrature` duty bounds must satisfy 0<=min<max<=1")

        sim_options = _parse_sim_options(block.get("options"))

        tran_max_step = block.get("tran_max_step")
        if tran_max_step is not None:
            tran_max_step = str(tran_max_step)
            try:
                tmax_s = parse_spice_time(tran_max_step)
            except MeasureError as exc:
                raise MeasureError(
                    f"manifest `measure.tran_max_step` is not a time: {exc}"
                ) from exc
            if not tmax_s > 0.0:
                raise MeasureError(
                    f"manifest `measure.tran_max_step` must be positive -- got "
                    f"{tran_max_step!r}"
                )

        return cls(
            node=block["node"],
            tran_step=str(block["tran_step"]),
            tran_stop=str(block["tran_stop"]),
            timeout_s=int(block.get("timeout_s", 3600)),
            threshold_frac=float(block.get("threshold_frac", 0.5)),
            hysteresis_frac=float(block.get("hysteresis_frac", 0.15)),
            settle_from_s=parse_spice_time(block.get("settle_from", 0)),
            min_edges=int(block.get("min_edges", 4)),
            ic=tuple(block.get("ic", ())),
            uic=bool(block.get("uic", False)),
            sweep=sweep,
            lock=lock,
            jitter=jitter,
            require_lock=require_lock,
            require_oscillation=bool(block.get("require_oscillation", True)),
            min_oscillating_points=int(block.get("min_oscillating_points", 0)),
            extra_nodes=tuple(block.get("extra_nodes", ())),
            ripple=ripple,
            transition=transition,
            levels=levels,
            sim_options=sim_options,
            tran_max_step=tran_max_step,
            quadrature=quadrature,
            sweep_tables=sweep_tables,
        )


# An ngspice option name is a bare identifier; a value is one numeric literal
# (optionally SPICE-suffixed). Anything else -- whitespace, a newline, a `=`,
# a quote -- could smuggle a second card into the netlist, so it is refused
# rather than escaped.
_OPTION_NAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]*$")
_OPTION_VALUE_RE = re.compile(r"^[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?[A-Za-z]*$")
# `seed` is owned by the Monte Carlo runner (one `.options seed=<N>` per
# trial, `runner.patch_netlist_mc`); a manifest-level seed would silently
# make every trial the same draw, so it is refused here.
_RESERVED_OPTIONS = frozenset({"seed"})


def _parse_sim_options(raw) -> tuple:
    """Parse the optional `measure.options` block into ((name, value), ...)."""
    if raw is None:
        return ()
    if not isinstance(raw, dict):
        raise MeasureError(
            "manifest `measure.options` block must be an object mapping an "
            "ngspice option name to its value (e.g. {\"reltol\": \"1e-4\"})"
        )
    pairs = []
    for name, value in raw.items():
        if not isinstance(name, str) or not _OPTION_NAME_RE.match(name):
            raise MeasureError(
                f"manifest `measure.options` key {name!r} is not a bare ngspice "
                f"option name"
            )
        if name.lower() in _RESERVED_OPTIONS:
            raise MeasureError(
                f"manifest `measure.options` may not set {name!r}: the Monte "
                f"Carlo runner owns it (one `.options seed=<N>` per trial), and "
                f"a manifest-level value would make every trial the same draw"
            )
        if isinstance(value, bool) or not isinstance(value, (str, int, float)):
            raise MeasureError(
                f"manifest `measure.options.{name}` must be a number or a "
                f"numeric string -- got {value!r}"
            )
        text = str(value).strip()
        if not _OPTION_VALUE_RE.match(text):
            raise MeasureError(
                f"manifest `measure.options.{name}` must be one numeric literal "
                f"-- got {value!r}"
            )
        pairs.append((name.lower(), text))
    return tuple(pairs)


def waveform_names(spec: MeasureSpec, prefix: str = "") -> list:
    """Per-run waveform dump filenames, in swept order.

    `prefix` namespaces the dumps per PVT point, since every point of a run
    shares one `corners/<record-id>/` working directory.

    The `.raw` extension is load-bearing, not cosmetic: `sim/README.md`'s
    retention policy keeps waveform dumps *out* of the committed evidence
    trail (they are regenerable from the frozen netlist plus the logged
    environment), and the repo's root `.gitignore` implements that with a
    tree-wide `*.raw` rule. A dump written under any other extension would be
    swept into the record's committed `corners/<record-id>/` directory.
    """
    n = max(1, len(spec.sweep))
    return [f"{prefix}point{i:03d}.raw" for i in range(n)]


def build_control_block(spec: MeasureSpec, prefix: str = "") -> str:
    """Compose the `.ic` cards plus the `.control` section for one PVT point."""
    spec = spec.resolved(prefix)
    lines = []
    if spec.options_card is not None:
        lines.append(spec.options_card)
    lines += [f".ic {card}" for card in spec.ic]
    lines.append(".control")
    lines.append("set filetype=ascii")
    tran = spec.tran_card
    nodes = spec.dump_nodes
    vectors = " ".join(f"v({n})" for n in nodes)
    multi = len(nodes) > 1
    if multi:
        # One shared time column instead of ngspice's default (scale, value)
        # pair per vector, so a multi-node dump reads as `t v1 v2 ...`.
        # `parse_wrdata_columns` accepts either layout regardless, and a
        # single-node dump is identical under both, so the single-node
        # control block is left byte-for-byte as it always was.
        lines.append("set wr_singlescale")
    # `save` is load-bearing on a long window, not an optimisation: ngspice
    # otherwise retains every node voltage and branch current of the whole
    # hierarchy for every timepoint, and a lock-capable transient across a
    # few-hundred-node DUT exhausts memory ("Setting the output memory is not
    # possible") long before it reaches the stop time. Only the nodes this
    # reducer actually measures are kept.
    lines.append(f"save {vectors}")
    names = waveform_names(spec, prefix)
    points = spec.sweep or (None,)
    for i, point in enumerate(points):
        if point is not None:
            lines.append(f"alter {point.source} {point.value:g}")
        lines.append(tran)
        # `linearize` with arguments builds a *new* plot holding only the
        # vectors it names, and makes that plot current -- so every dumped
        # vector has to be named here, or `wrdata` below would not find it.
        lines.append(f"linearize {vectors}" if multi else f"linearize v({spec.node})")
        lines.append(f"wrdata {names[i]} {vectors}")
        # Free the swept point's plot before the next one: a sweep campaign
        # runs every point inside one ngspice invocation, so without this the
        # retained plots accumulate across the whole sweep.
        lines.append("destroy all")
    lines.append(f'echo "{COMPLETION_MARKER}"')
    lines.append(".endc")
    return "\n".join(lines) + "\n"
