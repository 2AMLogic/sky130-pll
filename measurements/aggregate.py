#!/usr/bin/env python3
"""Aggregate sim/ and layout/ evidence records into one per-spec-row report.

Issue #22 (T1 item 8): a characterization report format/aggregator that rolls
up per-spec-row `sim/*/records/*.md` (PVT-corner) and
`layout/*/reports/*/record.md` (DRC/LVS) evidence records into a single
markdown (or JSON) table keyed by `spec/target-spec.md` row number.

This is a **rollup** tool, not an evidence generator: it never simulates,
extracts, or measures anything itself -- it only reads the append-only
records `sim/`/`layout/` already committed and reports what they say. See
`measurements/README.md` for the report format and the spec-row citation
convention a `sim/`/`layout/` record uses to appear against a specific row.

Issue #152 closed the gap that made this report structurally empty: the
citation convention was documented but adopted by nothing, so every row read
"No evidence" no matter how much real evidence landed. The citation is now
declared once per experiment (`sim/<slug>/testbench/tb.json`'s `spec_rows`,
`layout/<block>/spec-rows.json`), stamped into every newly-minted record by
the renderers, and -- for records minted before the convention, which are
append-only and must not be edited -- resolved from that same declaration
here.

Standard library only, mirroring `sim/run_corners.py` and
`layout/bin/render-record.py`'s "no extra runtime dependency" convention.

    python3 measurements/aggregate.py --out measurements/report.md
    python3 measurements/aggregate.py --format json
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]

# scripts/spec_rows.py lives at the repo root (shared with
# sim/harness/report.py and layout/bin/render_common.py -- sim/, layout/ and
# measurements/ are otherwise independent trees per CLAUDE.md's
# harness-bootstrap convention), so it isn't reachable by package-relative
# import. It is stdlib-only, like this module.
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.spec_rows import SpecRowsError, parse_spec_rows_declaration  # noqa: E402


# An evidence record (either style) declares which spec/target-spec.md row(s)
# it substantiates by including a line such as:
#
#   - **Spec row(s)**: 8, 9
#
# anywhere in its body, or an explicit
#
#   - **Spec row(s)**: none -- <why this record measures no spec row>
#
# `sim/harness/report.py` and `layout/bin/render_common.py` emit that line
# into every record they mint, from the experiment's own `spec_rows`
# declaration -- so the convention is carried by construction rather than by
# an author remembering it (issue #152).
SPEC_ROWS_RE = re.compile(r"\*\*Spec row\(s\)\*\*:\s*([0-9,\s]+)")
# ... and this matches the *presence* of the line whatever follows the colon,
# so "declared none" is distinguishable from "never declared anything".
SPEC_ROWS_LINE_RE = re.compile(r"\*\*Spec row\(s\)\*\*:\s*(\S.*)")

# Where a record's row citation came from. Records minted before the
# convention existed carry no line of their own; for those the aggregator
# falls back to the experiment's own mutable declaration (see
# `_declared_spec_rows`) rather than editing the record, which `sim/README.md`
# and `layout/pll/README.md` forbid outright ("written once and never edited
# or deleted after creation, even to fix a typo").
SOURCE_RECORD = "record"
SOURCE_MANIFEST = "manifest"
SOURCE_UNDECLARED = "undeclared"
SOURCE_MALFORMED = "malformed"

# A record ID is always <YYYYMMDD>-<HHMMSS>-<short-git-sha> (sim/README.md,
# layout/README.md; the sha is seven characters, `sim/harness/report.py`'s
# `make_record_id`). Unanchored, and otherwise identical to
# `sim/harness/records_guard.RECORD_ID_RE`, so that a `**Supersedes**` line
# resolves here exactly the way the sim tree's own guard resolves it: the
# first record id on the line, wherever it sits (issue #687).
RECORD_ID_RE = re.compile(r"\d{8}-\d{6}-[0-9a-f]{7}")


def _parse_spec_row_refs(text: str) -> list[int]:
    m = SPEC_ROWS_RE.search(text)
    if not m:
        return []
    rows: list[int] = []
    for token in m.group(1).split(","):
        token = token.strip()
        if token.isdigit():
            rows.append(int(token))
    return rows


@dataclass
class SpecRowCitation:
    """Which spec rows a record claims, and on whose authority."""

    rows: list[int]
    source: str  # one of the SOURCE_* constants above
    note: str = ""


def _record_citation(text: str) -> SpecRowCitation | None:
    """The citation a record states in its own body, if it states one."""
    line = SPEC_ROWS_LINE_RE.search(text)
    if not line:
        return None
    rows = _parse_spec_row_refs(text)
    value = line.group(1).strip()
    if rows:
        return SpecRowCitation(rows=rows, source=SOURCE_RECORD, note=value)
    if value.lower().startswith("none"):
        return SpecRowCitation(rows=[], source=SOURCE_RECORD, note=value)
    # A line that is neither row numbers nor an explicit "none" is a typo, not
    # a claim -- surface it rather than silently reading it as "no rows".
    return SpecRowCitation(rows=[], source=SOURCE_MALFORMED, note=value)


def _read_declaration(path: Path, key_holder) -> SpecRowCitation | None:
    """Read a `spec_rows` / `spec_rows_note` declaration out of a JSON file.

    Returns `None` -- "no declaration found", `SOURCE_UNDECLARED` -- only when
    there is nothing declared: the file does not exist, or it is a JSON
    object with no `spec_rows` key. That is the legacy path's one legitimate
    "undeclared" case (a declaration that predates the convention).

    Everything else that is not a well-formed declaration comes back as
    `SOURCE_MALFORMED` with the reason in `note`, under the same contract the
    renderers enforce (`scripts/spec_rows.parse_spec_rows_declaration`): the
    file is unreadable or not JSON, it is not an object, `spec_rows` is not a
    list of non-negative integers, or it is `[]` without a note. This used to
    be a hand-rolled comprehension that had drifted from the renderers -- it
    read `[]` without a note and `"spec_rows": "6, 7"` as `SOURCE_MANIFEST`,
    silently dropped non-integer entries, kept negative ones, and read
    corrupt JSON as `SOURCE_UNDECLARED` -- so a typo in a manifest could
    quietly move a record to no row at all. Surfaced, it is caught by the
    repo-wide guard in `measurements/tests/test_spec_row_citations.py`.

    `key_holder` is the repo-relative path the declaration is attributed to;
    it names the file in the error note and in a valid citation's fallback
    note.
    """
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError) as e:
        return SpecRowCitation(
            rows=[], source=SOURCE_MALFORMED, note=f"`{key_holder}` is not readable JSON: {e}"
        )
    if isinstance(data, dict) and "spec_rows" not in data:
        return None
    try:
        rows, note = parse_spec_rows_declaration(data, where=f"`{key_holder}`")
    except SpecRowsError as e:
        return SpecRowCitation(rows=[], source=SOURCE_MALFORMED, note=str(e))
    return SpecRowCitation(
        rows=rows,
        source=SOURCE_MANIFEST,
        note=note or f"declared by `{key_holder}`",
    )


def _declared_spec_rows(repo_root: Path, kind: str, block: str) -> SpecRowCitation | None:
    """The experiment's own declaration, used only when a record has none.

    `sim/` and `layout/` records are append-only -- a record minted before
    this convention existed cannot be edited to add the citation line. Its
    experiment's declaration is the append-only-safe place to state the
    mapping instead: `sim/<slug>/testbench/` and `layout/<block>/` are both
    explicitly mutable (`sim/README.md`'s append-only rule names `testbench/`
    as an exception), and the declaration is what the renderers now stamp into
    every newly-minted record anyway, so the two can only agree.

    This is a shrinking legacy path, not a parallel convention: every record
    minted from here on carries its own line and never reaches this fallback.
    """
    if kind == "sim":
        rel = Path("sim") / block / "testbench" / "tb.json"
    else:
        rel = Path("layout") / block / "spec-rows.json"
    return _read_declaration(repo_root / rel, rel.as_posix())


def _resolve_citation(
    text: str, *, repo_root: Path, kind: str, block: str
) -> SpecRowCitation:
    """Record's own citation first; the experiment's declaration second."""
    own = _record_citation(text)
    if own is not None:
        return own
    declared = _declared_spec_rows(repo_root, kind, block)
    if declared is not None:
        return declared
    return SpecRowCitation(rows=[], source=SOURCE_UNDECLARED)


def _truncate(text: str, limit: int = 160) -> str:
    text = " ".join(text.split())
    if len(text) <= limit:
        return text
    return text[: limit - 1].rstrip() + "\N{HORIZONTAL ELLIPSIS}"


@dataclass
class SpecRow:
    number: int
    parameter: str
    anchor: str
    draft_target: str


@dataclass
class EvidenceRecord:
    record_id: str
    kind: str  # "sim" or "layout"
    block: str  # experiment slug (sim) or cell name (layout)
    claim: str
    verdict: str  # "PASS" / "FAIL" / "UNKNOWN"
    detail: str
    spec_rows: list[int]
    path: Path  # repo-root-relative
    supersedes: tuple[str, ...] = ()  # every id on its **Supersedes** line
    spec_rows_source: str = SOURCE_RECORD
    spec_rows_note: str = ""

    def citation(self) -> str:
        return f"`{self.path.as_posix()}`"

    @property
    def key(self) -> tuple[str, str, str]:
        """`(kind, block, record_id)`: the identity supersession is keyed on.

        A record id is minted per campaign -- `<date>-<time>-<commit7>` at
        one-second resolution (`sim/harness/report.make_record_id`) -- so two
        experiments can carry the same id, and `records_guard` only validates
        a `Supersedes` pointer within one campaign's own `records/`. The
        experiment is what makes the id unique, so it belongs in the key
        (issue #687).
        """
        return (self.kind, self.block, self.record_id)

    def declared_in(self) -> str:
        """The experiment declaration a manifest-sourced citation came from."""
        return (
            f"sim/{self.block}/testbench/tb.json"
            if self.kind == "sim"
            else f"layout/{self.block}/spec-rows.json"
        )

    def rows_provenance(self) -> str:
        """Human-readable "on whose authority" for the rows above."""
        if self.spec_rows_source == SOURCE_MANIFEST:
            return (
                f"declared by `{self.declared_in()}`; the record itself "
                "predates the citation convention and is append-only"
            )
        if self.spec_rows_source == SOURCE_UNDECLARED:
            return "no spec-row declaration found"
        if self.spec_rows_source == SOURCE_MALFORMED:
            return "malformed `**Spec row(s)**` citation"
        return "cited by the record itself"


def parse_spec_rows(spec_path: Path) -> list[SpecRow]:
    """Parse the `## Summary table` of spec/target-spec.md.

    Each row is `| N | [Parameter](#anchor) | draft target | source |
    open question |`; only the first three columns are used here.
    """
    row_re = re.compile(
        r"^\|\s*(\d+)\s*\|\s*\[([^\]]+)\]\(#([^)]+)\)\s*\|\s*([^|]+?)\s*\|"
    )
    rows: list[SpecRow] = []
    for line in spec_path.read_text().splitlines():
        m = row_re.match(line)
        if not m:
            continue
        rows.append(
            SpecRow(
                number=int(m.group(1)),
                parameter=m.group(2).strip(),
                anchor=m.group(3).strip(),
                draft_target=m.group(4).strip(),
            )
        )
    rows.sort(key=lambda r: r.number)
    return rows


def _parse_supersedes(value: str) -> tuple[str, ...]:
    """The record ids a `**Supersedes**` field names, in order and without
    repeats, read the way the sim tree's own guard reads it
    (`sim/harness/records_guard._parse_supersedes`).

    The field is one id, a comma-separated list of them (issue #686 -- a
    re-qualification that re-measures several records names them all), a
    backticked id followed by prose, or one of the two "first record"
    wordings. Each comma-separated token is *searched* for its id, so the
    prose form still resolves (issue #687). Where the guard refuses an
    unparseable value at write time, a committed record is only read: a
    value naming no id supersedes nothing.
    """
    if value.startswith("(none") or re.match(r"none\b", value):
        return ()
    ids: list[str] = []
    for token in value.split(","):
        found = RECORD_ID_RE.search(token)
        if found and found.group(0) not in ids:
            ids.append(found.group(0))
    return tuple(ids)


_SIM_FIELD_RE = {
    "record_id": re.compile(r"^-\s*\*\*Record ID\*\*:\s*(.+)$", re.MULTILINE),
    "claim": re.compile(r"^-\s*\*\*Claim\*\*:\s*(.+)$", re.MULTILINE),
    "supersedes": re.compile(r"^-\s*\*\*Supersedes\*\*:\s*(.+)$", re.MULTILINE),
}
_SIM_OVERALL_RE = re.compile(
    r"\*\*Overall:\s*(PASS|FAIL)\*\*(?:\s*\(([^)]*)\))?"
)


def parse_sim_record(path: Path, *, repo_root: Path) -> EvidenceRecord:
    """Parse a `sim/<slug>/records/<record-id>.md` evidence record.

    Schema: `sim/README.md` / `sim/harness/report.py`.
    """
    text = path.read_text()

    def field_value(name: str, default: str = "") -> str:
        m = _SIM_FIELD_RE[name].search(text)
        return m.group(1).strip() if m else default

    record_id = field_value("record_id", default=path.stem)
    claim = field_value("claim")

    overall = _SIM_OVERALL_RE.search(text)
    verdict = overall.group(1) if overall else "UNKNOWN"
    detail = (overall.group(2) or "").strip() if overall else ""

    supersedes = _parse_supersedes(field_value("supersedes"))

    slug = path.relative_to(repo_root).parts[1]  # sim/<slug>/records/<id>.md
    citation = _resolve_citation(text, repo_root=repo_root, kind="sim", block=slug)

    return EvidenceRecord(
        record_id=record_id,
        kind="sim",
        block=slug,
        claim=claim,
        verdict=verdict,
        detail=detail,
        spec_rows=citation.rows,
        path=path.relative_to(repo_root),
        supersedes=supersedes,
        spec_rows_source=citation.source,
        spec_rows_note=citation.note,
    )


_LAYOUT_VERDICT_RE = re.compile(r"^##\s*Overall verdict:\s*(PASS|FAIL)\s*$", re.MULTILINE)
_LAYOUT_CHECKLIST_ITEM_RE = re.compile(r"^-\s*\[( |x)\]", re.MULTILINE)


def parse_layout_record(path: Path, *, repo_root: Path) -> EvidenceRecord:
    """Parse a `layout/<block>/reports/<record-id>/record.md` evidence record.

    Schema: `layout/README.md` / `layout/bin/render-record.py`. The record ID
    is authoritatively the containing directory name (the render script has
    no separate "Record ID" bullet the way sim records do, though it does
    stamp one under "## Provenance" as a cross-check).
    """
    text = path.read_text()
    record_id = path.parent.name

    lines = text.splitlines()
    claim_lines: list[str] = []
    for line in lines[1:]:  # skip the "# ... record: <id>" H1
        if line.startswith("## "):
            break
        if line.strip():
            claim_lines.append(line.strip())
    claim = " ".join(claim_lines)

    verdict_match = _LAYOUT_VERDICT_RE.search(text)
    verdict = verdict_match.group(1) if verdict_match else "UNKNOWN"

    detail = ""
    if verdict_match:
        section_start = verdict_match.end()
        next_heading = text.find("\n## ", section_start)
        section = text[section_start : next_heading if next_heading != -1 else None]
        items = _LAYOUT_CHECKLIST_ITEM_RE.findall(section)
        if items:
            checked = sum(1 for c in items if c == "x")
            detail = f"{checked}/{len(items)} checks passed"

    block = path.relative_to(repo_root).parts[1]  # layout/<block>/reports/<id>/record.md
    citation = _resolve_citation(text, repo_root=repo_root, kind="layout", block=block)

    return EvidenceRecord(
        record_id=record_id,
        kind="layout",
        block=block,
        claim=claim,
        verdict=verdict,
        detail=detail,
        spec_rows=citation.rows,
        path=path.relative_to(repo_root),
        supersedes=(),
        spec_rows_source=citation.source,
        spec_rows_note=citation.note,
    )


def discover_evidence(repo_root: Path) -> list[EvidenceRecord]:
    records: list[EvidenceRecord] = []
    for p in sorted(repo_root.glob("sim/*/records/*.md")):
        records.append(parse_sim_record(p, repo_root=repo_root))
    for p in sorted(repo_root.glob("layout/*/reports/*/record.md")):
        records.append(parse_layout_record(p, repo_root=repo_root))
    return records


def _layout_latest_ids(repo_root: Path, records: list[EvidenceRecord]) -> dict[str, str]:
    """block -> the record id its `reports/LATEST` pointer names, if any."""
    latest: dict[str, str] = {}
    for block in {r.block for r in records if r.kind == "layout"}:
        latest_file = repo_root / "layout" / block / "reports" / "LATEST"
        if latest_file.is_file():
            latest[block] = latest_file.read_text().strip()
    return latest


def compute_superseded_ids(
    repo_root: Path, records: list[EvidenceRecord]
) -> set[tuple[str, str, str]]:
    """`EvidenceRecord.key`s of the records a newer record (sim) or a
    `LATEST` pointer (layout) marks as no longer current.

    Mirrors each tree's own status/supersession convention rather than
    inventing a new one: sim/README.md's "Status / supersession language"
    (`Supersedes` field on the newer record -- every id of a list, issue
    #686) and layout/README.md's
    `reports/LATEST` pointer. A record naming itself supersedes nothing by
    that token: the rollup never omits a record over its own malformed line.

    Both are scoped to the experiment, as each tree defines them: a sim
    record's `Supersedes` target is resolved among that record's own
    `sim/<slug>/records/`, and a `LATEST` pointer governs only its own
    `layout/<block>/reports/`. Keyed on the bare id, one experiment's
    supersession reached every experiment holding the same id (issue #687).
    The result holds only records that exist, so its size is exactly the
    number excluded from the rollup.
    """
    named: set[tuple[str, str, str]] = set()
    for r in records:
        named.update(
            (r.kind, r.block, s) for s in r.supersedes if s != r.record_id
        )
    latest_by_block = _layout_latest_ids(repo_root, records)

    superseded: set[tuple[str, str, str]] = set()
    for r in records:
        if r.key in named:
            superseded.add(r.key)
        if r.kind != "layout":
            continue
        latest = latest_by_block.get(r.block)
        if latest and r.record_id != latest:
            superseded.add(r.key)
    return superseded


# Divider Fmax records (issue #244; sim/harness/fmax_report.py) carry a
# per-cell boundary table under this heading. The columns are a contract with
# the renderer -- change them together.
FMAX_TABLE_HEADING = "### Fmax boundary per cell"
FMAX_CELL_STATUSES = ("BRACKETED", "NON_MONOTONIC", "CENSORED_HIGH", "CENSORED_LOW", "INCONCLUSIVE")


@dataclass
class FmaxCell:
    modulus: int
    corner: str
    temp_c: str
    supply_v: str
    status: str
    pass_mhz: float | None
    fail_mhz: float | None


def parse_fmax_cells(text: str) -> list[FmaxCell]:
    """The per-cell boundary rows of an Fmax record, or [] for any other record."""
    lines = text.splitlines()
    try:
        start = lines.index(FMAX_TABLE_HEADING)
    except ValueError:
        return []

    def num(cell: str) -> float | None:
        try:
            return float(cell.strip())
        except ValueError:
            return None

    cells: list[FmaxCell] = []
    seen_table = False
    for line in lines[start + 1 :]:
        if not line.startswith("|"):
            if seen_table:
                break
            continue
        seen_table = True
        cols = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cols) < 9 or not cols[0].isdigit() or cols[4] not in FMAX_CELL_STATUSES:
            continue
        cells.append(
            FmaxCell(int(cols[0]), cols[1], cols[2], cols[3], cols[4], num(cols[5]), num(cols[6]))
        )
    return cells


@dataclass
class ReportData:
    generated_at: str
    spec_rows: list[SpecRow]
    rows: dict[int, list[EvidenceRecord]]
    unmapped: list[EvidenceRecord]
    total_scanned: int
    superseded_count: int
    # (record, cells) for every current Fmax record, in discovery order.
    fmax: list = field(default_factory=list)


def build_report(spec_rows: list[SpecRow], records: list[EvidenceRecord], *, repo_root: Path) -> ReportData:
    superseded = compute_superseded_ids(repo_root, records)
    current = [r for r in records if r.key not in superseded]

    rows: dict[int, list[EvidenceRecord]] = {row.number: [] for row in spec_rows}
    unmapped: list[EvidenceRecord] = []
    for rec in current:
        matched_any = False
        for n in rec.spec_rows:
            if n in rows:
                rows[n].append(rec)
                matched_any = True
        if not matched_any:
            unmapped.append(rec)

    fmax = []
    for rec in current:
        record_file = repo_root / rec.path
        if rec.kind != "sim" or not record_file.is_file():
            continue
        cells = parse_fmax_cells(record_file.read_text())
        if cells:
            fmax.append((rec, cells))

    return ReportData(
        generated_at=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        spec_rows=spec_rows,
        rows=rows,
        unmapped=unmapped,
        total_scanned=len(records),
        superseded_count=len(superseded),
        fmax=fmax,
    )


def _all_current(data: ReportData) -> list[EvidenceRecord]:
    """Every current record exactly once, mapped or not (a record may appear
    against several rows; the citation-provenance counts must not double it).
    """
    seen: dict[str, EvidenceRecord] = {}
    for recs in list(data.rows.values()) + [data.unmapped]:
        for rec in recs:
            seen.setdefault(f"{rec.kind}:{rec.path.as_posix()}", rec)
    return list(seen.values())


def _fmax_mhz(value: float | None) -> str:
    return "--" if value is None else f"{value:g}"


def _render_fmax_section(a, data: ReportData) -> None:
    """Per-modulus Fmax bounds across each current Fmax record's PVT cells.

    Every figure is a bracket end, never a bare maximum: the lowest *verified
    passing* probe across the BRACKETED/NON_MONOTONIC cells, with the failing
    probe adjacent to it in that same cell. Cells that are censored or
    inconclusive are counted and named, not folded into a number.
    """
    a("## Divider Fmax boundaries (digital characterization, Fmax component only)")
    a("")
    a(
        "Rolled up from `sim/*/records/*.md` Fmax records (`### Fmax boundary per "
        "cell` tables). This is the Fmax component of the digital characterization "
        "that `signoff` item 8 names for a mixed-signal digital partition. It "
        "**does not make item 8 met**: power (row 12) and area (row 18) still have "
        "no evidence, and spec row 4 stays DRAFT. Each bound is an ideal-input "
        "result over a stated search grid and is only ever a verified-pass / "
        "adjacent-fail bracket, or a censored/inconclusive count."
    )
    a("")
    if not data.fmax:
        a("No Fmax record has been committed yet.")
        a("")
        return
    a(
        "| Modulus N | Cells | Status counts | Lowest verified pass across bracketed cells (MHz) "
        "| At corner (process / deg C / V) | Adjacent failing probe in that cell (MHz) | Citation |"
    )
    a("|---|---|---|---|---|---|---|")
    for rec, cells in data.fmax:
        for n in sorted({c.modulus for c in cells}):
            mine = [c for c in cells if c.modulus == n]
            counts = ", ".join(
                f"{s}: {sum(1 for c in mine if c.status == s)}"
                for s in FMAX_CELL_STATUSES
                if any(c.status == s for c in mine)
            )
            bracketed = [
                c for c in mine if c.status in ("BRACKETED", "NON_MONOTONIC") and c.pass_mhz is not None
            ]
            if bracketed:
                w = min(bracketed, key=lambda c: (c.pass_mhz, c.corner, c.temp_c, c.supply_v))
                where = f"{w.corner} / {w.temp_c} / {w.supply_v}"
                lo, fail = _fmax_mhz(w.pass_mhz), _fmax_mhz(w.fail_mhz)
            else:
                where, lo, fail = "--", "--", "--"
            a(f"| {n} | {len(mine)} | {counts} | {lo} | {where} | {fail} | {rec.citation()} |")
    a("")


def render_markdown(data: ReportData) -> str:
    lines: list[str] = []
    a = lines.append
    a("# PLL characterization report")
    a("")
    a(
        f"Generated: {data.generated_at} by `measurements/aggregate.py` -- "
        "this file is a **derived rollup**, not append-only evidence itself; "
        "re-run the aggregator to refresh it (see `measurements/README.md`)."
    )
    a("")
    a(
        "Rolls up every `sim/*/records/*.md` and `layout/*/reports/*/"
        "record.md` evidence record into one table, keyed by "
        "`spec/target-spec.md` row number. **A populated row is not a passing "
        "row.** Rows 0, 1, 9, 19 and 20 of `spec/target-spec.md` are ratified "
        "(`DR-001`/`DR-002`/`DR-003`/`DR-006`); every other numeric row an "
        "evidence record appears against is still DRAFT. For a DRAFT row, a "
        "record listed against it is *evidence bearing on that row* -- the "
        "measured input a future decision record would argue the row from -- "
        "never a verdict on it, and never a substitute for the ratification "
        "act itself. For a **ratified** row the record's verdict does grade "
        "against a binding bound, and a FAIL there is a recorded miss against "
        "the spec (never a reason to relax it -- see `CLAUDE.md`). Read each "
        "record before quoting it either way: its "
        "own `Verdict` column here is the record's overall pass/fail, which "
        "for several campaigns means \"the harness ran and recorded what "
        "happened\", including recorded non-lock."
    )
    a("")
    a("## Per-spec-row summary")
    a("")
    a("| Row | Parameter | DRAFT target (unratified except rows 0/1/9/19/20 -- see spec/target-spec.md) | Evidence | Verdict | Citation |")
    a("|---|---|---|---|---|---|")
    for row in data.spec_rows:
        matches = data.rows.get(row.number, [])
        target = _truncate(row.draft_target, 100)
        if not matches:
            a(f"| {row.number} | {row.parameter} | {target} | No evidence | -- | -- |")
            continue
        for i, rec in enumerate(matches):
            num_cell = str(row.number) if i == 0 else ""
            param_cell = row.parameter if i == 0 else ""
            target_cell = target if i == 0 else ""
            evidence = f"{rec.kind}/{rec.block} ({rec.record_id})"
            citation = rec.citation()
            if rec.spec_rows_source == SOURCE_MANIFEST:
                citation += f" -- rows via `{rec.declared_in()}`"
            a(f"| {num_cell} | {param_cell} | {target_cell} | {evidence} | {rec.verdict} | {citation} |")
    a("")
    a("## Evidence found, not mapped to a spec row")
    a("")
    a(
        "Harness-plumbing evidence, negative controls, and anything whose "
        "citation does not resolve to a row of `spec/target-spec.md` -- "
        "listed here rather than silently dropped. The **Why unmapped** "
        "column says which: a record that *declares* it measures no spec row "
        "is doing the right thing, while `no spec-row declaration found` or "
        "`malformed ...` is a gap to close (see `measurements/README.md`)."
    )
    a("")
    if not data.unmapped:
        a("(none)")
    else:
        a("| Kind | Block | Record | Claim | Verdict | Detail | Why unmapped | Citation |")
        a("|---|---|---|---|---|---|---|---|")
        for rec in data.unmapped:
            if rec.spec_rows:
                why = (
                    "cites row(s) "
                    + ", ".join(str(n) for n in rec.spec_rows)
                    + " -- no such row in spec/target-spec.md"
                )
            elif rec.spec_rows_source in (SOURCE_RECORD, SOURCE_MANIFEST):
                why = f"declares it measures no spec row ({rec.rows_provenance()})"
            else:
                why = rec.rows_provenance()
            a(
                f"| {rec.kind} | {rec.block} | {rec.record_id} | "
                f"{_truncate(rec.claim)} | {rec.verdict} | {rec.detail} | "
                f"{why} | {rec.citation()} |"
            )
    a("")
    _render_fmax_section(a, data)
    a("## Scan summary")
    a("")
    a(f"- Evidence records scanned: {data.total_scanned}")
    current_count = data.total_scanned - data.superseded_count
    a(f"- Current (non-superseded): {current_count}")
    a(
        "- Superseded (excluded from the tables above; still retained, "
        f"append-only, under `sim/`/`layout/`): {data.superseded_count}"
    )
    by_record = sum(
        1 for r in _all_current(data) if r.spec_rows_source == SOURCE_RECORD
    )
    by_manifest = sum(
        1 for r in _all_current(data) if r.spec_rows_source == SOURCE_MANIFEST
    )
    undeclared = sum(
        1
        for r in _all_current(data)
        if r.spec_rows_source in (SOURCE_UNDECLARED, SOURCE_MALFORMED)
    )
    a(f"- Spec-row citation stated by the record itself: {by_record}")
    a(
        "- Spec-row citation resolved from the experiment's own declaration "
        "(`sim/<slug>/testbench/tb.json` / `layout/<block>/spec-rows.json`) "
        "because the record predates the convention and is append-only: "
        f"{by_manifest}"
    )
    a(f"- **Current records with no spec-row declaration at all: {undeclared}**")
    a("")
    return "\n".join(lines)


def render_json(data: ReportData) -> str:
    def rec_dict(rec: EvidenceRecord) -> dict:
        return {
            "record_id": rec.record_id,
            "kind": rec.kind,
            "block": rec.block,
            "claim": rec.claim,
            "verdict": rec.verdict,
            "detail": rec.detail,
            "spec_rows": rec.spec_rows,
            "spec_rows_source": rec.spec_rows_source,
            "spec_rows_note": rec.spec_rows_note,
            "path": rec.path.as_posix(),
            "supersedes": rec.supersedes,
        }

    payload = {
        "generated_at": data.generated_at,
        "rows": [
            {
                "number": row.number,
                "parameter": row.parameter,
                "draft_target": row.draft_target,
                "evidence": [rec_dict(r) for r in data.rows.get(row.number, [])],
            }
            for row in data.spec_rows
        ],
        "unmapped_evidence": [rec_dict(r) for r in data.unmapped],
        "scan_summary": {
            "total_scanned": data.total_scanned,
            "superseded": data.superseded_count,
            "current": data.total_scanned - data.superseded_count,
            "cited_by_record": sum(
                1 for r in _all_current(data) if r.spec_rows_source == SOURCE_RECORD
            ),
            "cited_by_manifest": sum(
                1 for r in _all_current(data) if r.spec_rows_source == SOURCE_MANIFEST
            ),
            "undeclared": sum(
                1
                for r in _all_current(data)
                if r.spec_rows_source in (SOURCE_UNDECLARED, SOURCE_MALFORMED)
            ),
        },
    }
    return json.dumps(payload, indent=2) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument(
        "--repo-root",
        type=Path,
        default=REPO_ROOT,
        help="repository root to scan (default: this script's repo)",
    )
    ap.add_argument(
        "--spec",
        type=Path,
        default=None,
        help="path to target-spec.md (default: <repo-root>/spec/target-spec.md)",
    )
    ap.add_argument(
        "--format",
        choices=["markdown", "json"],
        default="markdown",
    )
    ap.add_argument(
        "--out",
        type=Path,
        default=None,
        help="write the report here instead of stdout",
    )
    args = ap.parse_args(argv)

    repo_root = args.repo_root.resolve()
    spec_path = args.spec or (repo_root / "spec" / "target-spec.md")

    spec_rows = parse_spec_rows(spec_path)
    records = discover_evidence(repo_root)
    data = build_report(spec_rows, records, repo_root=repo_root)

    output = render_markdown(data) if args.format == "markdown" else render_json(data)

    if args.out:
        args.out.write_text(output)
    else:
        sys.stdout.write(output)
    return 0


if __name__ == "__main__":
    sys.exit(main())
