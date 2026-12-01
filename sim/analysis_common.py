"""Record-parsing and formatting helpers shared by the stdlib-only
`sim/*/analysis/` scripts.

Every script here reads committed evidence (markdown records and the per-point
netlists beside them) and restates it; they used to carry byte-identical
private copies of these helpers, so a fix to the record-table or SPICE-literal
parser had to be applied once per script. Lives at `sim/`
(not in any one experiment) because the scripts span several experiments, and
stays stdlib-only: the scripts' "stdlib-only" property is about third-party
dependencies, not about sharing one sibling module.

The scripts put this directory on `sys.path` themselves, because they are run
directly and are also loaded by path via importlib (`sim/tests/`), so
script-directory `sys.path[0]` insertion cannot be relied on.
"""

from __future__ import annotations

import math
import re
import sys
from pathlib import Path
from statistics import fmean, pstdev

REPO_ROOT = Path(__file__).resolve().parents[1]

RECORD_ID_RE = re.compile(r"^- \*\*Record ID\*\*: (?P<record_id>\S+)\s*$", re.M)

#: Column index of the `Detail` cell in a per-point PVT result table.
_DETAIL_COLUMN = 6


class AnalysisError(RuntimeError):
    pass


def repo_rel(path: Path) -> str:
    """`path` relative to the repo root when it is inside it, else as-is.

    Every real input lives under the repo; the fall-back keeps the unit tests'
    synthetic temp-directory inputs readable instead of raising.
    """
    try:
        return path.relative_to(REPO_ROOT).as_posix()
    except ValueError:
        return path.as_posix()


def emit_document(
    output: Path, text: str, *, write: bool, check: bool, prog: str
) -> int:
    """Write, check, or print a document derived from committed records."""
    if write:
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(text)
        print(f"wrote {repo_rel(output)}")
    elif check:
        if not output.is_file():
            print(f"{prog}: {output} is missing -- run --write", file=sys.stderr)
            return 1
        if output.read_text() != text:
            print(
                f"{prog}: {repo_rel(output)} does not match what the committed "
                "records re-derive -- re-run --write and read the diff",
                file=sys.stderr,
            )
            return 1
        print(f"OK: {repo_rel(output)} matches the records")
    else:
        sys.stdout.write(text)
    return 0


def cells(line: str) -> list[str] | None:
    """Split a markdown table row into its cells, or `None` if it is not one."""
    stripped = line.strip()
    if not stripped.startswith("|") or not stripped.endswith("|"):
        return None
    return [cell.strip() for cell in stripped[1:-1].split("|")]


def _norm_ws(text: str) -> str:
    """`text` with runs of whitespace collapsed -- two renderings of one card
    (`tran 20p 50u 0 200p` from a record's own block and from its
    harness-rendered identity line) compare equal on it."""
    return " ".join(text.split())


def record_id(text: str, path: Path) -> str:
    m = RECORD_ID_RE.search(text)
    if m is None:
        raise AnalysisError(f"{path}: record has no `Record ID` field")
    return m.group("record_id")


#: A record's `**Supersedes**` field (`sim/README.md`, "Status /
#: supersession language"): the one line is the field; its value is a record
#: id, a comma-separated list of them, or first-record wording.
_SUPERSEDES_FIELD_RE = re.compile(r"^[ \t]*- \*\*Supersedes\*\*:(?P<value>.*)$", re.M)


def supersedes_value(text: str) -> str | None:
    """The value of a record's `**Supersedes**` field -- the text after the
    colon -- or `None` when the record carries no such line.

    Only the value: its syntax is `sim/harness/records_guard.supersedes_ids`'s
    to define (issue #686), and a reader that re-derives it drifts, as the
    first-id-only regexes this replaces did (issue #696). Anchored on the
    field's own label, so a record id elsewhere in the record -- prose that
    mentions an earlier record, a rollup table -- is not a `Supersedes` and is
    not returned."""
    m = _SUPERSEDES_FIELD_RE.search(text)
    return None if m is None else m.group("value").strip()


def superseded_ids(records: list[Path]) -> set[str]:
    """Every record id some record in `records` names on its `Supersedes`
    line -- every id of a list (issue #686), read by the parser that defines
    the field's syntax (`records_guard.supersedes_ids`, issue #696).

    Standing is derived, never stored (sim/README.md, "Status / supersession
    language"): a re-qualified variant leaves the record it superseded beside
    it, at the same settings, so these ids are what tells the two apart. A
    token that is not a record id is refused, never dropped: dropped, the
    record it would have named stays current.

    `records_guard` is the one harness module an analysis script reads, and
    it is imported here, inside the function: most callers of this module
    never inspect `Supersedes`, and they do not load the harness for it."""
    from harness.records_guard import RecordsGuardError, supersedes_ids

    superseded = set()
    for path in records:
        try:
            superseded.update(
                supersedes_ids(
                    supersedes_value(path.read_text()), where=f"{path}: **Supersedes**"
                )
            )
        except RecordsGuardError as exc:
            raise AnalysisError(str(exc)) from exc
    return superseded


def table_rows(
    text: str, header: list[str], path: Path | None = None
) -> list[list[str]]:
    """Read the data rows following the record's expected result table header.

    The table ends at the next markdown heading: a record minted after DR-012
    carries a second table under `## Stored evidence` (its artifact manifest's
    object list), which is neither a result row nor a malformed one. A blank
    line does not end it -- rows are still collected across one, as before.
    """
    prefix = f"{path}: " if path is not None else ""
    rows = []
    seen_header = False
    for line in text.splitlines():
        if seen_header and re.match(r"#{1,6}\s", line):
            break
        row = cells(line)
        if row is None:
            continue
        if row == header:
            seen_header = True
            continue
        if not seen_header or set("".join(row)) <= {"-", ":"}:
            continue
        if len(row) != len(header):
            raise AnalysisError(f"{prefix}result row has {len(row)} cells: {line!r}")
        rows.append(row)
    if not seen_header:
        raise AnalysisError(
            f"{prefix}record has no result table with the expected header"
        )
    return rows


def single_point_detail(text: str, path: Path, header: list[str]) -> str:
    """The `Detail` cell of a record whose result table (matched by `header`)
    holds exactly one row."""
    rows = table_rows(text, header, path)
    if len(rows) != 1:
        raise AnalysisError(f"{path}: expected exactly one PVT point, found {len(rows)}")
    return rows[0][_DETAIL_COLUMN]


def pct(frac: float | None) -> str:
    return "-" if frac is None else f"{100.0 * frac:.3f}%"


def ps(seconds: float | None) -> str:
    return "-" if seconds is None else f"{1e12 * seconds:.1f} ps"


# --- frequency cells and the swept-axis table ----------------------------------

_HZ_UNITS = {"Hz": 1.0, "kHz": 1e3, "MHz": 1e6, "GHz": 1e9}

#: One data row of the `- **Swept-axis measurements**` table
#: `sim/harness/report.py` renders under a record's bullet (so indented).
_SWEPT_ROW_RE = re.compile(
    r"^\s*\|\s*(?P<corner>\w+)\s*\|\s*(?P<temp>-?[\d.]+)\s*\|"
    r"\s*(?P<supply>[\d.]+)\s*\|\s*(?P<swept>[\d.]+)\s*\|"
    r"\s*(?P<freq>[^|]+?)\s*\|\s*(?P<duty>[^|]*?)\s*\|\s*(?P<note>[^|]*?)\s*\|\s*$"
)


def parse_hz(text: str) -> float | None:
    """`"318.1 MHz"` -> `3.181e8`. `"-"` (no measurement) -> `None`.

    Accepts exactly the four units `sim/harness/measure.format_hz` renders,
    each behind a positive finite number; anything else raises, so a malformed
    cell (`"abc MHz"`) or a value that is not a frequency (`0`, negative,
    `nan`, `inf`) can never read as a measurement. Like `spice_literal`,
    deliberately a local parser rather than an import of the harness
    formatter: an `analysis/` script takes no dependency on the harness.
    """
    text = text.strip()
    if text in {"-", ""}:
        return None
    parts = text.split()
    if len(parts) != 2 or parts[1] not in _HZ_UNITS:
        raise AnalysisError(f"unparseable frequency cell: {text!r}")
    try:
        value = float(parts[0])
    except ValueError:
        raise AnalysisError(f"unparseable frequency cell: {text!r}") from None
    if not math.isfinite(value) or value <= 0.0:
        raise AnalysisError(f"frequency cell is not a positive finite value: {text!r}")
    return value * _HZ_UNITS[parts[1]]


def parse_swept_table(record_text: str) -> list[dict]:
    """The rows of a record's `- **Swept-axis measurements**` table, in file order.

    One dict per `(PVT point, swept value)` row: `corner`, `temp_c`,
    `supply_v`, `vctrl_v` (the swept value, VCTRL in every record that
    carries this table), `freq_hz` (`None` for `-`) and `oscillating` (the
    `Note` cell is not `no oscillation`). The table ends at the next `- **`
    bullet whether or not a row has been read yet, so an empty one can never
    borrow rows from a later section's table; a missing or empty table raises.
    """
    lines = record_text.splitlines()
    start = None
    for i, line in enumerate(lines):
        if line.startswith("- **Swept-axis measurements**"):
            start = i
            break
    if start is None:
        raise AnalysisError("record has no `Swept-axis measurements` table")

    rows: list[dict] = []
    for line in lines[start + 1 :]:
        if line.strip().startswith("- **"):
            break  # next bullet section: the table is over
        m = _SWEPT_ROW_RE.match(line)
        if not m:
            continue
        rows.append(
            {
                "corner": m.group("corner"),
                "temp_c": float(m.group("temp")),
                "supply_v": float(m.group("supply")),
                "vctrl_v": float(m.group("swept")),
                "freq_hz": parse_hz(m.group("freq")),
                "oscillating": m.group("note").strip() != "no oscillation",
            }
        )
    if not rows:
        raise AnalysisError("`Swept-axis measurements` table parsed to zero rows")
    return rows


# --- per-point netlist reading -------------------------------------------------

_SUFFIXES = {"f": 1e-15, "p": 1e-12, "n": 1e-9, "u": 1e-6, "m": 1e-3}
_LITERAL_RE = re.compile(r"^([+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)\s*([a-zA-Z]*)$")

#: The `Record`-level header of the one-row per-point PVT result table.
PVT_HEADER = ["Corner", "Temp (C)", "Supply (V)", "Verdict", "f_out", "Duty", "Detail"]
#: Per-trial columns in a Monte Carlo result table.
MC_HEADER = [
    "Trial",
    "Seed",
    "Verdict",
    "Locked",
    "Time-to-lock",
    "f_out (post-lock)",
    "Duty",
    "Period jitter",
    "Detail",
]
#: The `THIS RECORD'S VARIANT: <id> --` line a jitter-floor / jitter-calibration
#: record carries in its manifest note.
VARIANT_RE = re.compile(r"THIS RECORD'S VARIANT: (?P<variant>[A-Za-z0-9]+) --")

#: The period-jitter figure a floor/calibration record's `Detail` cell reports.
JITTER_IN_DETAIL_RE = re.compile(
    r"period jitter (?P<pct>[\d.]+)% RMS over (?P<cycles>\d+) cycles"
)
MC_JITTER_CELL_RE = re.compile(r"^(?P<pct>[\d.]+)% \((?P<cycles>\d+) cycles\)$")
PULSE_RE = re.compile(
    r"^VCLK\s+\S+\s+\S+\s+pulse\(\s*(?P<v1>\S+)\s+(?P<v2>\S+)\s+(?P<td>\S+)\s+"
    r"(?P<tr>\S+)\s+(?P<tf>\S+)\s+(?P<pw>\S+)\s+(?P<per>[^)\s]+)\s*\)",
    re.M | re.I,
)
#: Tolerates the optional `[TSTART [TMAX]]` positionals -- the form a manifest
#: with `measure.tran_max_step` injects, `tran 20p 50u 0 200p` -- and a
#: trailing `uic`, which the `sim/vco-clk-transition` netlist carries.
TRAN_RE = re.compile(
    r"^tran\s+(?P<step>\S+)\s+(?P<stop>\S+)(?:\s+\S+){0,2}(?:\s+uic)?\s*$", re.M
)
#: The `**Analysis identity**` line `sim/harness/report.py` renders from the
#: cards it injected (`.options`, the `tran` card, ...): a record's own
#: harness-written statement of its analysis, a `; `-joined list of cards.
ANALYSIS_IDENTITY_RE = re.compile(
    r"^\s*- \*\*Analysis identity\*\*: (?P<cards>.*)$", re.M
)
_PWL_HEAD_RE = re.compile(r"^VCLK\s+\S+\s+\S+\s+pwl\([ \t]*\r?\n", re.M | re.I)


def spice_literal(text: str) -> float:
    """Parse a SPICE literal (`200p`, `3.9170n`, `1.8`, `0`).

    Deliberately a local parser rather than an import of
    `sim/harness/measure.parse_spice_time`: an `analysis/` script reads
    committed evidence and must keep running when the harness moves, so it
    takes no dependency on the harness package. `meg` is not accepted -- no
    literal in this evidence trail uses it, and mapping `m` to milli (SPICE's
    convention, which this does) is the only footgun that matters for the
    cards read here.
    """
    m = _LITERAL_RE.match(text.strip())
    if not m:
        raise AnalysisError(f"not a SPICE literal: {text!r}")
    value, suffix = float(m.group(1)), m.group(2).lower()
    if not suffix:
        return value
    if suffix.startswith("meg") or suffix[0] not in _SUFFIXES:
        raise AnalysisError(f"unknown SPICE suffix in {text!r}")
    return value * _SUFFIXES[suffix[0]]


def committed_netlists(experiment: Path, record_id: str) -> list[Path]:
    """The committed per-point netlists of record `record_id` -- never the
    `tb_` deck beside them. Empty for a record minted after DR-012, whose
    netlist bytes live in the artifact store rather than in git."""
    return sorted(
        p
        for p in (experiment / "corners" / record_id).glob("*.spice")
        if not p.name.startswith("tb_")
    )


def point_netlist(experiment: Path, record_id: str) -> Path:
    """The one committed per-point netlist of record `record_id`."""
    corners = experiment / "corners" / record_id
    netlists = committed_netlists(experiment, record_id)
    if len(netlists) != 1:
        raise AnalysisError(
            f"{corners}: expected exactly one committed per-point netlist, found "
            f"{len(netlists)}"
        )
    return netlists[0]


def stated_cards(record_text: str, experiment: Path, record_id: str) -> str:
    """The injected analysis cards of one record, as its own committed evidence
    states them, one card per line: the harness-rendered `**Analysis
    identity**` line when the record carries one (every record minted after
    issue #503 -- a `; `-joined list of cards, split back here), else its one
    committed per-point netlist (records minted before the line existed, whose
    netlists predate DR-012's artifact store and are in git)."""
    identity = ANALYSIS_IDENTITY_RE.search(record_text)
    if identity is not None:
        return "\n".join(identity.group("cards").split("; "))
    return point_netlist(experiment, record_id).read_text()


def tran_card(netlist: str, path: Path) -> tuple[float, float]:
    """`(step_s, stop_s)` of the text's `tran <step> <stop>` card."""
    m = TRAN_RE.search(netlist)
    if m is None:
        raise AnalysisError(f"{path}: no injected `tran <step> <stop>` card")
    return spice_literal(m.group("step")), spice_literal(m.group("stop"))


def pulse_floor_point(
    experiment: Path, record_id: str, record_text: str | None = None
) -> dict:
    """What a null-control (`pulse` clock) record injected.

    The period and edge come from its `VCLK ... pulse(...)` card and the grid
    from its `tran` card. Both are read from the committed per-point netlist
    beside the record when there is one (every record minted before DR-012).
    A record minted after it keeps its netlist in the artifact store, so for
    those the record's own text is the committed statement of the two cards:
    a `pulse(...)` card and a `tran` card, each at the start of its own line
    (the "as run" block the manifest's note carries). The stated `tran` card
    is cross-checked against the `**Analysis identity**` line the harness
    renders from the injected deck itself, so the hand-written copy of it is
    never load-bearing; the netlisted bytes stay authoritative for a reader
    with broker access. Requires a symmetric edge (TR == TF).
    """
    if committed_netlists(experiment, record_id):
        path = point_netlist(experiment, record_id)
        cards = path.read_text()
        source = "netlist"
    else:
        if record_text is None:
            raise AnalysisError(
                f"{experiment / 'corners' / record_id}: no committed per-point "
                "netlist, and no record text to read the cards from"
            )
        path = experiment / "records" / f"{record_id}.md"
        cards = record_text
        source = "record"
    pulse = PULSE_RE.search(cards)
    if pulse is None:
        raise AnalysisError(
            f"{path}: no `VCLK ... pulse(...)` card"
            + (
                " at the start of a line -- a record minted after DR-012 must "
                "state its netlisted card verbatim (the netlist itself is in "
                "the artifact store)"
                if source == "record"
                else ""
            )
        )
    if pulse.group("tr") != pulse.group("tf"):
        raise AnalysisError(
            f"{path}: this restatement assumes a symmetric edge (TR == TF), "
            f"got {pulse.group('tr')} / {pulse.group('tf')}"
        )
    step_s, stop_s = tran_card(cards, path)
    if source == "record":
        identity = ANALYSIS_IDENTITY_RE.search(record_text)
        if identity is None:
            raise AnalysisError(
                f"{path}: states a `tran` card but carries no "
                "`**Analysis identity**` line to cross-check it against"
            )
        identity_tran = TRAN_RE.search(
            "\n".join(identity.group("cards").split("; "))
        )
        if identity_tran is None:
            raise AnalysisError(
                f"{path}: its `**Analysis identity**` line states no `tran` card"
            )
        stated = TRAN_RE.search(cards)
        if _norm_ws(stated.group(0)) != _norm_ws(identity_tran.group(0)):
            raise AnalysisError(
                f"{path}: the stated `{_norm_ws(stated.group(0))}` card disagrees "
                "with the harness-rendered `**Analysis identity**` line "
                f"(`{_norm_ws(identity_tran.group(0))}`)"
            )
    return {
        "netlist_path": path,
        "card_source": source,
        "period_s": spice_literal(pulse.group("per")),
        "edge_s": spice_literal(pulse.group("tr")),
        "step_s": step_s,
        "stop_s": stop_s,
    }


def pwl_points(netlist: str, path: Path) -> list[tuple[float, float]]:
    """The `(time_s, volts)` pairs of the committed `VCLK ... pwl(...)` card."""
    m = _PWL_HEAD_RE.search(netlist)
    if m is None:
        raise AnalysisError(
            f"{path}: no `VCLK <n+> <n-> pwl(` card -- is this a "
            "sim/jitter-calibration per-point netlist?"
        )
    points: list[tuple[float, float]] = []
    closed = False
    for line in netlist[m.end():].splitlines():
        body = line.strip()
        if not body.startswith("+"):
            raise AnalysisError(f"{path}: `pwl(` card ends without a closing `+ )` line")
        body = body[1:].strip()
        if body == ")":
            closed = True
            break
        fields = body.split()
        if len(fields) % 2:
            raise AnalysisError(
                f"{path}: `pwl(` continuation line has an odd field count: {line!r}"
            )
        for t_text, v_text in zip(fields[0::2], fields[1::2]):
            points.append((spice_literal(t_text), spice_literal(v_text)))
    if not closed:
        raise AnalysisError(f"{path}: `pwl(` card is never closed")
    if len(points) < 4:
        raise AnalysisError(f"{path}: `pwl(` card holds only {len(points)} points")
    times = [t for t, _ in points]
    if any(b <= a for a, b in zip(times, times[1:])):
        raise AnalysisError(f"{path}: `pwl(` times are not strictly increasing")
    return points


def parse_floor_record(record_path: Path, experiment: Path) -> dict:
    """One `sim/jitter-floor` null-control variant: its reported floor and what
    produced it (period, edge and grid step -- read from the record's own
    committed per-point netlist, or, for a record minted after DR-012, from
    the cards its own text states; see `pulse_floor_point`)."""
    text = record_path.read_text()
    rid = record_id(text, record_path)
    variant = VARIANT_RE.search(text)
    if variant is None:
        raise AnalysisError(
            f"{record_path}: no `THIS RECORD'S VARIANT: <id> --` line -- is this a "
            "sim/jitter-floor record?"
        )
    detail = single_point_detail(text, record_path, PVT_HEADER)
    jitter = JITTER_IN_DETAIL_RE.search(detail)
    if jitter is None:
        raise AnalysisError(f"{record_path}: point reports no period jitter: {detail!r}")
    point = pulse_floor_point(experiment, rid, text)
    return {
        "record_id": rid,
        "path": record_path,
        "variant": variant.group("variant"),
        "floor_frac": float(jitter.group("pct")) / 100.0,
        "cycles": int(jitter.group("cycles")),
        "period_s": point["period_s"],
        "edge_s": point["edge_s"],
        "step_s": point["step_s"],
        "stop_s": point["stop_s"],
        # Which committed file the cards were read from: the per-point
        # netlist, or (DR-012) the record itself.
        "card_source": point["card_source"],
        "netlist": repo_rel(point["netlist_path"]),
    }


def parse_floor_record_set(experiment: Path) -> list[dict]:
    """Every `sim/jitter-floor` record, parsed, across every dump grid the
    experiment holds a family at. No one-grid assertion here: that is
    `parse_floor_records`'s, once a caller has said which grid it means."""
    records = sorted((experiment / "records").glob("*.md"))
    if not records:
        raise AnalysisError(f"{experiment}/records/ holds no record")
    return [parse_floor_record(p, experiment) for p in records]


def family_at_grid(parsed: list[dict], step_s: float, experiment: Path) -> list[dict]:
    """The members of an already-parsed `sim/jitter-floor` record set whose
    dump grid is `step_s`. An empty family is refused, naming the grids the
    experiment does hold: a floor at one grid says nothing about another."""
    at_grid = [r for r in parsed if math.isclose(r["step_s"], step_s, rel_tol=1e-9)]
    if not at_grid:
        raise AnalysisError(
            f"{experiment}/records/ holds no record at the {1e12 * step_s:g} ps "
            "dump grid; its families are at "
            + ", ".join(f"{1e12 * s:g} ps" for s in sorted({r["step_s"] for r in parsed}))
        )
    return at_grid


def parse_floor_records(experiment: Path, step_s: float | None = None) -> list[dict]:
    """The `sim/jitter-floor` family at ONE dump grid.

    `step_s` names the grid: only records whose injected `tran` step equals
    it are returned, and an experiment holding no record at that grid is
    refused. Unset, every record is returned and they must share one grid --
    the refusal this function has always made, kept for a caller that has
    not said which grid it means. `sim/jitter-floor` holds one family per
    dump grid a `sim/pll-lock-mc` record was minted at (issue #636), and a
    floor at one grid says nothing about the floor at another.
    """
    parsed = parse_floor_record_set(experiment)
    if step_s is None:
        steps = {r["step_s"] for r in parsed}
        if len(steps) != 1:
            raise AnalysisError(
                "the floor records do not share one dump grid "
                f"({sorted(steps)}); this restatement compares floors at one grid"
            )
        return parsed
    return family_at_grid(parsed, step_s, experiment)


def injected_from_pwl(points: list, path: Path) -> dict:
    """The exact figure the committed edge schedule injects.

    Every rising segment of the card runs from `v_low` to `v_high` linearly, so
    the `threshold_frac * v_high` crossing sits at the segment's midpoint when
    `threshold_frac` is 0.5 -- which is what this campaign's manifest declares
    and what `_assert_threshold` pins. The returned `injected_frac` is
    `pstdev(T_k)/mean(T_k)` over those crossings: the **same** estimator
    `sim/harness/measure.period_jitter` applies to the reduced edges, so the
    reported and injected figures are the same quantity and are comparable
    without any conversion.
    """
    v_high = max(v for _, v in points)
    v_low = min(v for _, v in points)
    if v_high <= v_low:
        raise AnalysisError(f"{path}: `pwl(` card does not swing")
    rising, edge_widths = [], []
    for (t0, v0), (t1, v1) in zip(points, points[1:]):
        if v0 == v_low and v1 == v_high:
            rising.append(0.5 * (t0 + t1))
            edge_widths.append(t1 - t0)
    if len(rising) < 3:
        raise AnalysisError(
            f"{path}: `pwl(` card holds only {len(rising)} rising transitions"
        )
    if max(edge_widths) - min(edge_widths) > 1e-15:
        raise AnalysisError(
            f"{path}: this restatement assumes one transition time for the whole "
            f"schedule, got {min(edge_widths):g}..{max(edge_widths):g} s"
        )
    periods = [b - a for a, b in zip(rising, rising[1:])]
    mean_period = fmean(periods)
    if mean_period <= 0:
        raise AnalysisError(f"{path}: the committed schedule has a non-positive period")
    return {
        "injected_frac": pstdev(periods) / mean_period,
        "period_s": mean_period,
        "edge_s": edge_widths[0],
        "cycles": len(periods),
        "v_high": v_high,
        "v_low": v_low,
    }


def parse_calibration_point(record_path: Path, experiment: Path) -> dict:
    """One `sim/jitter-calibration` record's shared parse: the reported RMS
    period jitter, the committed PWL schedule it pairs with, and the check
    that keeps the two figures over the same population.

    Both jitter readers restate this record -- the calibration curve
    (`sim/jitter-calibration/analysis/calibration.py`) pairs the reported
    figure against the injected one, and the Monte Carlo restatement
    (`sim/pll-lock-mc/analysis/jitter_floor.py`) brackets a draw's residual
    over the period-matched family -- and their parsers had drifted: only the
    curve checked the record's reported cycle count against the schedule's
    own, so the restatement would have derived a floor from a mismatched
    population. The check lives here so both refuse it. Each caller still
    reads its own variant label (the curve takes the generator's stamp off the
    netlist; the restatement takes the record's manifest note) and does its
    own report-specific arithmetic.
    """
    text = record_path.read_text()
    rid = record_id(text, record_path)
    detail = single_point_detail(text, record_path, PVT_HEADER)
    jitter = JITTER_IN_DETAIL_RE.search(detail)
    if jitter is None:
        raise AnalysisError(f"{record_path}: point reports no period jitter: {detail!r}")
    netlist_path = point_netlist(experiment, rid)
    netlist = netlist_path.read_text()
    step_s, stop_s = tran_card(netlist, netlist_path)
    schedule = injected_from_pwl(pwl_points(netlist, netlist_path), netlist_path)
    reported_cycles = int(jitter.group("cycles"))
    if reported_cycles != schedule["cycles"]:
        raise AnalysisError(
            f"{record_path}: the reducer formed a {reported_cycles}-cycle population "
            f"but the committed schedule holds {schedule['cycles']} periods -- the "
            "reported and injected figures are not over the same population"
        )
    return {
        "record_id": rid,
        "path": record_path,
        "netlist_path": netlist_path,
        "netlist": repo_rel(netlist_path),
        "reported_frac": float(jitter.group("pct")) / 100.0,
        "cycles": reported_cycles,
        "step_s": step_s,
        "stop_s": stop_s,
        **schedule,
    }
