"""Shared re-run guard for the PVT / Monte Carlo / Fmax record writers.

`CLAUDE.md`: `sim/` results are append-only evidence -- a re-run mints a new
record that names the one it supersedes. The lock-timing lane enforces that
mechanically (`locktiming_cli.write_record` refuses a re-run without
`--supersedes`); the PVT / `--mc` / Fmax lanes only refused re-minting the
*same record id*, so a re-run that forgot `--supersedes` minted a record
whose `**Supersedes**:` line falsely said "(none -- first record for this
claim)" (issue #503).

`cli._run_experiment` (PVT and `--mc`) and `fmax_cli.cmd` call `check()`
before any simulation starts, with two checks:

1. every id a given `--supersedes` names must be a record that exists in the
   lane's `records/` directory (a typo'd pointer must not land);
2. with no `--supersedes`, no existing record may carry the new run's
   collision key.

`--supersedes` names one record or, comma-separated, several (issue #686): a
re-qualification that re-measures a whole campaign absorbs every record the
campaign accumulated, and each of them is superseded by it. One field, one
syntax -- `supersedes_ids` reads the `**Supersedes**` line of a committed
record and the flag alike, and `report._render_footer` writes the form it
reads back.

The collision key is the *re-run identity*: normalized claim text + the
lane's matrix block + the netlist SHA-256 + the run's analysis identity.
It is deliberately not "any prior record in the directory": a directory
legitimately holds same-claim records that do not supersede one another
(`sim/divider-n64`'s incremental corner subsets, `sim/jitter-calibration`'s
one-netlist-per-variant sweep) -- those differ in the matrix block and/or
the netlist digest, so a dir-level guard would refuse them. The analysis
axis covers the families that differ in *neither*: the injected cards
(`.options`, the `tran` card) and the swept values come from the manifest's
`measure` block at run time, so two runs of the same netlist at the same
points can still be different analyses (`sim/integrator-floor`'s tolerance
variants, `sim/vco-2x-duty`'s refined VCTRL grids -- issue #503's review).
The driver renders the canonical identity into the record as an
`**Analysis identity**` line of the matrix block, so a committed record
parses back exactly what the driver keyed on; records minted before the
line existed are recovered from their own rendered text (the
`- Simulator accuracy:` bullet's `.options` card, the `- Analysis:`
bullet's `tran` card, the `**Swept-axis measurements**` table), and a
record whose analysis nothing can recover keys on the empty identity --
never a false refusal.

Digest discipline (issue #441): this module hashes nothing. It compares
digest strings the caller obtained through `report.sha256_bytes` /
`report.sha256_file`.

Parsing reads the committed record schema (sim/README.md): the `- **Claim**:`
line, one of the three matrix blocks (`**Corner matrix run**` for PVT,
`**Statistical sampling point**` for Monte Carlo, `**Search / corner matrix
run**` for Fmax), the `- **Netlist provenance**` line's SHA-256, and the
`- **Supersedes**:` line in any of its attested forms (bare id, backticked id
with trailing prose, a comma-separated list of either, or one of the two
"first record" wordings).

Stdlib only; no PDK, no simulation -- the unit tests over `sim/tests/` run
without either.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

RECORD_ID_RE = re.compile(r"\d{8}-\d{6}-[0-9a-f]{7}")
NETLIST_SHA_RE = re.compile(r"SHA-256 `([0-9a-f]{64})`")

_PVT_HEADER = "- **Corner matrix run**:"
_MC_HEADER = "- **Statistical sampling point**:"
_FMAX_HEADER = "- **Search / corner matrix run**:"


class RecordsGuardError(RuntimeError):
    """A record-write the append-only rule refuses; the caller turns this
    into a non-zero exit naming what to do."""


@dataclass(frozen=True)
class ExistingRecord:
    id: str
    supersedes: tuple[str, ...]  # every id on its **Supersedes** line; () = none
    claim: str
    matrix_key: tuple
    netlist_sha: str
    analysis: str = ""

    @property
    def collision_key(self) -> tuple:
        return (_norm_ws(self.claim), self.matrix_key, self.netlist_sha, self.analysis)


def _norm_ws(text: str | None) -> str:
    return " ".join((text or "").split())


def _canon_temp(v) -> str:
    """One canonical spelling of a temperature, independent of which lane's
    `%g` / `str()` formatting produced the record line."""
    return repr(float(v))


def _canon_supply(v) -> str:
    return f"{float(v):.2f}"


def _csv(values: str):
    return [v.strip() for v in values.split(",") if v.strip()]


def fmt_sweep_value(v) -> str:
    """One canonical spelling of a swept value: the 3-decimals form (4 when
    the value needs them) `report._render_sweep_tables` renders into the
    `**Swept-axis measurements**` table, so a value recovered from a
    committed record's table and the same value from a manifest's `measure`
    block canonicalize identically."""
    v = float(v)
    return f"{v:.3f}" if round(v, 3) == round(v, 6) else f"{v:.4f}"


def analysis_identity(*, options_card: str | None = None,
                      tran_card: str | None = None,
                      sweep_groups: tuple = ()) -> str:
    """The canonical analysis identity: the injected `.options` card, the
    injected `tran` card, then one `sweep[...]` part per swept PVT point
    (its corner/temp/supply group and its swept values, in the order the
    manifest lists them), `'; '`-joined. Drivers build it from the run's
    own inputs, `report` renders it verbatim into the record's matrix
    block, and `_recover_analysis` reconstructs the same string from the
    text a pre-`**Analysis identity**` record already renders."""
    parts = [card for card in (options_card, tran_card) if card]
    for group, values in sorted(sweep_groups):
        parts.append(f"sweep[{group[0]}/{group[1]}/{group[2]}]={','.join(values)}")
    return "; ".join(parts)


def measure_analysis_identity(spec, units) -> str:
    """The PVT / `--mc` run's analysis identity from its `MeasureSpec` and
    units. `spec` is None for a plumbing manifest (no `measure` block):
    nothing is injected, the analysis lives in the netlist itself and the
    netlist digest already covers it, so the identity is empty. `units` are
    `corners.PvtPoint`s or `montecarlo.McTrial`s, duck-typed for the fields
    read here."""
    if spec is None:
        return ""
    groups = []
    seen = set()
    for u in units:
        group = (u.corner, _canon_temp(u.temp_c), _canon_supply(u.supply_v))
        if group in seen:
            continue
        seen.add(group)
        prefix = getattr(u, "corner_id", None)
        sweep = (spec.resolved(f"{prefix}-").sweep if prefix is not None
                 else spec.sweep)
        if sweep:
            groups.append((group, tuple(fmt_sweep_value(p.value) for p in sweep)))
    return analysis_identity(
        options_card=spec.options_card,
        tran_card=spec.tran_card,
        sweep_groups=tuple(groups),
    )


def fmax_search_identity(spec) -> str:
    """The Fmax lane's analysis identity: the search grid the campaign
    probed (bounds, resolution, coarse stride, mandatory probes) -- the
    axis a refinement round turns, in the lane where the netlist digest and
    the cell set alone cannot tell a refined grid from the grid it
    refined. The per-probe stimulus/criterion inputs are rendered as prose
    but not keyed: they are not recoverable from a committed record's text
    with enough certainty to key on."""
    s = spec.search
    parts = [
        f"search {s.f_min_hz / 1e6:g}-{s.f_max_hz / 1e6:g} MHz @ "
        f"{s.resolution_hz / 1e6:g} MHz, stride {s.coarse_stride}"
    ]
    if spec.mandatory_probes_hz:
        parts.append(
            "mandatory "
            + ",".join(f"{m / 1e6:g} MHz" for m in spec.mandatory_probes_hz)
        )
    return "; ".join(parts)


_BACKTICKED_TRAN_CARD_RE = re.compile(r"`(tran [^`]+)`")
_BACKTICKED_OPTIONS_CARD_RE = re.compile(r"`(\.options [^`]+)`")
_SEARCH_BULLET_RE = re.compile(
    r"grid ([\d.]+)-([\d.]+) MHz at ([\d.]+) MHz resolution; "
    r"stage 1 probes every (\d+)th"
)
_SWEEP_TABLE_MARKER = "- **Swept-axis measurements** ("
_ANALYSIS_IDENTITY_PREFIX = "- **Analysis identity**:"


def _recover_analysis(lines: list[str], lane: str) -> str:
    """Best-effort reconstruction of a committed record's analysis identity
    from the text it already renders, for records minted before the
    `**Analysis identity**` line existed. The `- Measurement method:` bullet
    citing `sim/harness/measure.py` is the gate: a record without it was
    not driven by a `measure` block (plumbing, AC or charge-pump lane), its
    analysis lives in its netlist, and the identity is empty -- exactly
    what `measure_analysis_identity` keys a `spec=None` run on."""
    if lane in ("pvt", "mc"):
        if not any(
            line.strip().startswith("- Measurement method:")
            and "sim/harness/measure.py" in line
            for line in lines
        ):
            return ""
        options_card = None
        tran_card = None
        rows: list[tuple[str, str, str, str]] = []
        sweep_col = None
        table_state = 0  # 0 outside, 1 marker seen (header may follow blanks), 2 rows
        for line in lines:
            text = line.strip()
            if text.startswith("- Simulator accuracy:"):
                found = _BACKTICKED_OPTIONS_CARD_RE.search(text)
                if found is not None:
                    options_card = found.group(1)
            elif text.startswith("- Analysis:"):
                found = _BACKTICKED_TRAN_CARD_RE.search(text)
                if found is not None:
                    tran_card = found.group(1)
                # A Monte Carlo record renders the injected `.options` card
                # here rather than in a `- Simulator accuracy:` bullet
                # (`report.render_mc`'s methodology block); recovering it
                # keeps a legacy MC record's key equal to what a fresh re-run
                # of its manifest builds.
                if options_card is None:
                    found = _BACKTICKED_OPTIONS_CARD_RE.search(text)
                    if found is not None:
                        options_card = found.group(1)
            elif text.startswith(_SWEEP_TABLE_MARKER):
                table_state, sweep_col = 1, None
            elif table_state == 1 and text.startswith("|"):
                cells = [c.strip() for c in text.strip("|").split("|")]
                for i, cell in enumerate(cells):
                    if cell.endswith(" (V)") and cell != "Supply (V)":
                        sweep_col = i
                table_state = 2
            elif table_state == 2 and text.startswith("|"):
                # A `|---|` separator row is skipped, not treated as the
                # table's end.
                if set(text) - {"|", "-", " "}:
                    cells = [c.strip() for c in text.strip("|").split("|")]
                    if sweep_col is not None and len(cells) > sweep_col:
                        rows.append(
                            (cells[0], cells[1], cells[2], cells[sweep_col])
                        )
            elif table_state and text:
                table_state = 0
        groups: dict[tuple, list[str]] = {}
        for corner, temp, supply, value in rows:
            try:
                groups.setdefault(
                    (corner, _canon_temp(temp), _canon_supply(supply)), []
                ).append(fmt_sweep_value(float(value)))
            except ValueError:
                continue
        return analysis_identity(
            options_card=options_card,
            tran_card=tran_card,
            sweep_groups=tuple(groups.items()),
        )
    if lane == "fmax":
        for line in lines:
            text = line.strip()
            if not text.startswith("- Search:"):
                continue
            found = _SEARCH_BULLET_RE.search(text)
            if found is None:
                return ""
            f_min, f_max, res, stride = (float(g) for g in found.groups())
            return (
                f"search {f_min:g}-{f_max:g} MHz @ {res:g} MHz, "
                f"stride {int(stride)}"
            )
        return ""
    return ""


def _canon_pvt_block(lines: list[str]) -> tuple:
    corners, temps, supplies, total, note, subset = None, None, None, None, "", ""
    for line in lines:
        text = line.strip()
        if text.startswith("- Process corners:"):
            corners = tuple(sorted(set(_csv(text.split(":", 1)[1]))))
        elif text.startswith("- Temperatures (deg C):"):
            temps = tuple(sorted({_canon_temp(v) for v in _csv(text.split(":", 1)[1])}))
        elif text.startswith("- Supplies (V):"):
            value = text.split(":", 1)[1]
            supplies = (
                "n/a"
                if "not applicable" in value
                else tuple(sorted({_canon_supply(v) for v in _csv(value)}))
            )
        elif text.startswith("- Total points:"):
            total = int(text.split(":", 1)[1])
        elif text.startswith("- Corner-set note:"):
            note = _norm_ws(text.split(":", 1)[1])
        elif text.startswith("- **Subset of the manifest's default grid**:"):
            subset = _norm_ws(text.split(":", 1)[1])
    missing = [
        name
        for name, value in (
            ("Process corners", corners),
            ("Temperatures (deg C)", temps),
            ("Supplies (V)", supplies),
            ("Total points", total),
        )
        if value is None
    ]
    if missing:
        raise RecordsGuardError(
            f"record's **Corner matrix run** block lacks {', '.join(missing)}"
        )
    return ("pvt", corners, temps, supplies, total, note, subset)


def _canon_mc_block(lines: list[str]) -> tuple:
    corner, temp, supply, mismatch, process, trials, subset = (
        None,
        None,
        None,
        None,
        None,
        None,
        "",
    )
    for line in lines:
        text = line.strip()
        if text.startswith("- Base process corner:"):
            corner = text.split(":", 1)[1].split("(netlisted")[0].strip()
        elif text.startswith("- Temperature (deg C):"):
            temp = _canon_temp(text.split(":", 1)[1])
        elif text.startswith("- Supply (V):"):
            supply = _canon_supply(text.split(":", 1)[1])
        elif text.startswith("- Mismatch sampling"):
            mismatch = text.rsplit(":", 1)[1].strip() == "on"
        elif text.startswith("- Process sampling"):
            process = text.rsplit(":", 1)[1].strip() == "on"
        elif text.startswith("- Trials:"):
            head = text.split(":", 1)[1]
            trials = int(head.split("(")[0].strip())
        elif text.startswith("- **Subset/override of the manifest's default"):
            subset = _norm_ws(text.split(":", 1)[1])
    missing = [
        name
        for name, value in (
            ("Base process corner", corner),
            ("Temperature (deg C)", temp),
            ("Supply (V)", supply),
            ("Mismatch sampling", mismatch),
            ("Process sampling", process),
            ("Trials", trials),
        )
        if value is None
    ]
    if missing:
        raise RecordsGuardError(
            f"record's **Statistical sampling point** block lacks {', '.join(missing)}"
        )
    return ("mc", corner, temp, supply, mismatch, process, trials, subset)


def _canon_fmax_block(lines: list[str]) -> tuple:
    moduli, corners, temps, supplies, cells, subset = (None, None, None, None, None, "")
    for line in lines:
        text = line.strip()
        if text.startswith("- Moduli:"):
            moduli = tuple(sorted({int(v) for v in _csv(text.split(":", 1)[1])}))
        elif text.startswith("- Process corners:"):
            corners = tuple(sorted(set(_csv(text.split(":", 1)[1]))))
        elif text.startswith("- Temperatures (deg C):"):
            temps = tuple(sorted({_canon_temp(v) for v in _csv(text.split(":", 1)[1])}))
        elif text.startswith("- Supplies (V):"):
            supplies = tuple(sorted({_canon_supply(v) for v in _csv(text.split(":", 1)[1])}))
        elif text.startswith("- Cells (modulus x PVT point):"):
            cells = int(text.split(":", 1)[1].split(";")[0].strip())
        elif text.startswith("- **Subset of the manifest's default grid**:"):
            subset = _norm_ws(text.split(":", 1)[1])
    missing = [
        name
        for name, value in (
            ("Moduli", moduli),
            ("Process corners", corners),
            ("Temperatures (deg C)", temps),
            ("Supplies (V)", supplies),
            ("Cells (modulus x PVT point)", cells),
        )
        if value is None
    ]
    if missing:
        raise RecordsGuardError(
            f"record's **Search / corner matrix run** block lacks {', '.join(missing)}"
        )
    return ("fmax", moduli, corners, temps, supplies, cells, subset)


def _parse_supersedes(line: str, path: Path) -> tuple[str, ...]:
    value = line.split(":", 1)[1].strip()
    return supersedes_ids(value, where=f"{path}: **Supersedes**")


# One token of a **Supersedes** list: an id, bare or backticked. The lookahead
# ends the id at the token's edge, a closing backtick or the next separator,
# so a token that merely *starts* like an id (`...-073b241abc`) is not one.
_SUPERSEDES_TOKEN_RE = re.compile(r"`?(?P<id>\d{8}-\d{6}-[0-9a-f]{7})`?(?=$|[\s,])")


_RECORD_ID_ANYWHERE_RE = re.compile(r"\d{8}-\d{6}-[0-9a-f]{7}")


def supersedes_ids(value: str | None, *, where: str = "**Supersedes**") -> tuple[str, ...]:
    """The record ids a `**Supersedes**` value names, in the order written and
    without repeats; `()` for a first record.

    One syntax for the committed line and the `--supersedes` flag (issue
    #686): either "first record" wording, a bare id, a backticked id, or a
    comma-separated list of either -- the form `report._render_footer`
    writes. Whitespace around a token and a trailing comma are tolerated. A
    backticked id may carry prose after its closing backtick (`vco`'s
    widening note); that prose ends the list, so a comma inside it is not a
    separator -- and it must follow the last id: a record id after prose is
    refused, not dropped. Any other token that is not a record id is refused rather
    than dropped: dropped, it would leave a re-measured record current in
    the rollup -- the gap issue #686 closes. `where` names the line in that
    refusal."""
    text = (value or "").strip()
    if value is None or text.startswith("(none") or re.match(r"none\b", text):
        return ()
    ids: list[str] = []
    parts = text.split(",")
    for n, raw in enumerate(parts):
        token = raw.strip()
        if not token:
            continue
        found = _SUPERSEDES_TOKEN_RE.match(token)
        if found is None:
            raise RecordsGuardError(f"{where}: {token!r} is not a record id")
        if found.group("id") not in ids:
            ids.append(found.group("id"))
        if token[found.end():]:
            # Prose after an id ends the list -- unless a record id still
            # follows in the line, which the break would silently drop.
            tail = token[found.end():] + ",".join(parts[n + 1:])
            if _RECORD_ID_ANYWHERE_RE.search(tail):
                raise RecordsGuardError(
                    f"{where}: {token!r} carries prose but more record ids "
                    f"follow it; put prose only after the last id: {value!r}"
                )
            break
    if not ids:
        raise RecordsGuardError(
            f"{where}: not a record id or a comma-separated list of them: {value!r}"
        )
    return tuple(ids)


def parse_record(path: Path) -> ExistingRecord | None:
    """Parse one committed record file; `None` for a file in `records/` that
    is not a SPICE-lane record -- a stray note, or a different record genre
    like sim/phase-quadrature-model's PDK-free model records, which carry
    neither a netlist digest nor a matrix block. A file carrying exactly one
    of those two markers (a truncated lane record) is refused."""
    lines = path.read_text().splitlines()
    record_id, claim_parts, netlist_sha, supersedes = None, None, None, ()
    matrix_key: tuple | None = None
    analysis: str | None = None
    i = 0
    while i < len(lines):
        line = lines[i]
        if line.startswith("- **Record ID**:"):
            record_id = line.split(":", 1)[1].strip()
        elif line.startswith("- **Claim**:"):
            claim_parts = [line.split(":", 1)[1]]
            j = i + 1
            while (
                j < len(lines)
                and lines[j].strip()
                and not lines[j].startswith("- **")
            ):
                claim_parts.append(lines[j])
                j += 1
        elif line.startswith("- **Netlist provenance**:"):
            found = NETLIST_SHA_RE.search(line)
            if found is not None:
                netlist_sha = found.group(1)
        elif line.startswith((_PVT_HEADER, _MC_HEADER, _FMAX_HEADER)):
            j = i + 1
            block: list[str] = []
            while j < len(lines) and (
                lines[j].startswith(("  ", "\t")) or not lines[j].strip()
            ):
                if lines[j].strip():
                    block.append(lines[j])
                j += 1
            header = _PVT_HEADER if line.startswith(_PVT_HEADER) else (
                _MC_HEADER if line.startswith(_MC_HEADER) else _FMAX_HEADER
            )
            if header == _PVT_HEADER:
                matrix_key = _canon_pvt_block(block)
            elif header == _MC_HEADER:
                matrix_key = _canon_mc_block(block)
            else:
                matrix_key = _canon_fmax_block(block)
            for block_line in block:
                if block_line.strip().startswith(_ANALYSIS_IDENTITY_PREFIX):
                    analysis = _norm_ws(
                        block_line.strip().split(":", 1)[1]
                    )
        elif line.startswith("- **Supersedes**:"):
            supersedes = _parse_supersedes(line, path)
        i += 1
    if record_id is None:
        return None
    if netlist_sha is None and matrix_key is None:
        # A different record genre: e.g. sim/phase-quadrature-model's
        # PDK-free model records live in a records/ dir too but carry neither
        # a netlist digest nor a matrix block, and no lane writer targets
        # them. Skip, don't refuse.
        return None
    problems = []
    if netlist_sha is None:
        problems.append("a **Netlist provenance** line with a SHA-256")
    if matrix_key is None:
        problems.append("a matrix block (**Corner matrix run**, **Statistical "
                        "sampling point** or **Search / corner matrix run**)")
    if problems:
        raise RecordsGuardError(f"{path}: committed record lacks {' and '.join(problems)}")
    if record_id in supersedes:
        # The smallest possible cycle in a chain the guard below walks
        # forward; a committed-record defect to fix by hand, like any other.
        raise RecordsGuardError(
            f"{path}: **Supersedes** names the record itself ({record_id})"
        )
    if analysis is None:
        analysis = _recover_analysis(lines, matrix_key[0])
    return ExistingRecord(
        id=record_id,
        supersedes=supersedes,
        claim=_norm_ws(" ".join(claim_parts)) if claim_parts is not None else "",
        matrix_key=matrix_key,
        netlist_sha=netlist_sha,
        analysis=analysis,
    )


def scan_records(records_dir: Path) -> list[ExistingRecord]:
    if not records_dir.is_dir():
        return []
    records = []
    for path in sorted(records_dir.glob("*.md")):
        parsed = parse_record(path)
        if parsed is not None:
            records.append(parsed)
    return sorted(records, key=lambda r: r.id)


def pvt_matrix_key(*, points, manifest_has_supply: bool, corner_note, subset_reason) -> tuple:
    """The new run's PVT matrix key, in the exact shape `_canon_pvt_block`
    produces from a committed record's block."""
    return (
        "pvt",
        tuple(sorted({p.corner for p in points})),
        tuple(sorted({_canon_temp(p.temp_c) for p in points})),
        "n/a"
        if not manifest_has_supply
        else tuple(sorted({_canon_supply(p.supply_v) for p in points})),
        len(points),
        _norm_ws(corner_note),
        _norm_ws(subset_reason),
    )


def mc_matrix_key(*, trials, subset_reason) -> tuple:
    """The new run's Monte Carlo matrix key (one `**Statistical sampling
    point**` block: all trials share the point, seeds vary)."""
    first = trials[0]
    return (
        "mc",
        first.corner,
        _canon_temp(first.temp_c),
        _canon_supply(first.supply_v),
        bool(first.mismatch),
        bool(first.process),
        len(trials),
        _norm_ws(subset_reason),
    )


def fmax_matrix_key(*, cells, subset_reason) -> tuple:
    """The new run's Fmax matrix key. The block's "probes run" count is an
    *outcome* (unknown before the search runs), so the key carries the cell
    set but not it -- a re-run of the same cells on the same netlist is the
    collision this guard exists for, whatever the probe count turns out to
    be."""
    return (
        "fmax",
        tuple(sorted({c.modulus.n for c in cells})),
        tuple(sorted({c.point.corner for c in cells})),
        tuple(sorted({_canon_temp(c.point.temp_c) for c in cells})),
        tuple(sorted({_canon_supply(c.point.supply_v) for c in cells})),
        len(cells),
        _norm_ws(subset_reason),
    )


def check(
    *,
    records_dir: Path,
    claim: str,
    matrix_key: tuple,
    netlist_sha: str,
    supersedes: str | None,
    analysis: str = "",
) -> None:
    """Refuse a record write that would violate the append-only rule:
    `--supersedes` naming no record in `records_dir` -- every id of a
    comma-separated list must exist -- or, when no `--supersedes` is given,
    an existing record carrying this run's collision key. `analysis` is the
    run's canonical analysis identity (`measure_analysis_identity` /
    `fmax_search_identity`). Raises `RecordsGuardError`; a caller catches it
    and exits non-zero before simulating."""
    records = scan_records(records_dir)
    named = supersedes_ids(supersedes, where="--supersedes")
    if named:
        known = {r.id for r in records}
        missing = [s for s in named if s not in known]
        if missing:
            raise RecordsGuardError(
                f"--supersedes {', '.join(repr(s) for s in missing)} "
                f"names no record in {records_dir}"
            )
        return
    key = (_norm_ws(claim), matrix_key, netlist_sha, _norm_ws(analysis))
    matching = [r for r in records if r.collision_key == key]
    if not matching:
        return
    # `records` is sorted by id, so a fork (two records naming the same
    # predecessor) keeps the newest successor -- deterministic, and a fork
    # is malformed history the guard has no way to repair. A record naming
    # several predecessors (issue #686) is one successor of each of them.
    successor_of: dict[str, str] = {}
    for r in records:
        for named_id in r.supersedes:
            successor_of[named_id] = r.id
    current, matched = matching[-1].id, matching[-1].id
    visited = {current}
    while current in successor_of:
        current = successor_of[current]
        if current in visited:
            raise RecordsGuardError(
                f"{records_dir}: malformed supersede chain -- {current} "
                "is part of a cycle; records are append-only, so this is a "
                "committed-record defect to fix by hand, not by re-running"
            )
        visited.add(current)
    message = (
        f"same claim, matrix, netlist and analysis are already recorded in "
        f"{records_dir} ({matched}); records are append-only -- a re-run "
        f"mints a new record naming the one it supersedes: pass "
        f"--supersedes {current}"
    )
    if current != matched:
        message += (
            f" (the claim's current record -- {matched} is already superseded by it)"
        )
    raise RecordsGuardError(message)
