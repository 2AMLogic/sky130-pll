"""Render the append-only sim/<slug>/records/<record-id>.md evidence record.

Schema follows sim/README.md (adapted from 2AMLogic/gf180-pll's sim/README.md,
itself adapted from 2AMLogic/gf180-bandgap's convention).

Four modules since issue #656, and this file is the core and the public
compatibility façade over the other three: `report_measure.py` renders the
transient `measure`-block criteria and tables (per-point, Monte Carlo trial,
ripple, swept-axis and CLK/CLK90 quadrature), `report_ac.py` the AC
loop-response criteria, loop-gain and PVT tables, and `report_cp.py` the
charge-pump sweep criteria and tables. Each of those takes the record's
`lines.append` and appends only its own bullets and tables; this file keeps
what every record shares -- the canonical digests (`sha256_bytes`,
`sha256_file`) and Git provenance (`git_info`, `make_record_id`), the
`spec_rows` adapter, the header and the footer -- plus the `render` (PVT)
and `render_mc` (Monte Carlo) orchestrators that call the domain renderers in
record order, and re-exports every helper that moved, so `report._accuracy_line`
and the `_render_*` functions are still reached as `harness.report.<name>`.
"""

from __future__ import annotations

import hashlib
import platform
import sys
from datetime import datetime, timezone
from pathlib import Path

from .corners import PvtPoint
from .montecarlo import McTrial
from .pdk import ResolvedPdk
from .measure_spec import COMPLETION_MARKER
from .records_guard import supersedes_ids
from .report_ac import (
    _render_ac_criteria,
    _render_ac_extremes,
    _render_ac_tables,
)
from .report_cp import (
    _SI_PREFIXES,
    _cell,
    _cp_sweeps,
    _render_cp_criteria,
    _render_cp_tables,
    _si,
    _window_text,
)
from .report_measure import (
    _accuracy_line,
    _format_transition,
    _quadrature_measurement_cells,
    _render_loaded_iq_points,
    _render_mc_trials_table,
    _render_measured_points_table,
    _render_measurement_criteria,
    _render_quadrature_tables,
    _render_ripple_table,
    _render_sweep_tables,
)

# scripts/git_status.py and scripts/spec_rows.py live at the repo root
# (shared with layout/bin/render_common.py and, for spec_rows,
# measurements/aggregate.py -- sim/, layout/ and measurements/ are otherwise
# independent trees per CLAUDE.md's harness-bootstrap convention), so they
# aren't reachable via the package-relative imports above.
_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from scripts.git_status import is_dirty, run_git  # noqa: E402
from scripts.spec_rows import (  # noqa: E402
    SpecRowsError,
    format_spec_rows,
    parse_spec_rows_declaration,
)


def sha256_bytes(b: bytes) -> str:
    """Canonical bytes digest for the harness (issue #441).

    Text callers encode at the call site (`sha256_bytes(text.encode())`).
    Together with `sha256_file` below this is the harness' whole digest
    surface; the one deliberate exception is
    `evidence_store.sha256_file_with_size`, which is stdlib-only by design.
    """

    return hashlib.sha256(b).hexdigest()


def sha256_file(path: Path) -> str:
    """Canonical file digest for the harness: the hex digest, nothing else.

    `evidence_store.sha256_file_with_size` is the streaming variant that also
    reports the byte count a manifest entry needs; it returns a 2-tuple and is
    deliberately named apart from this one.
    """

    return sha256_bytes(path.read_bytes())


def git_info(repo_root: Path, ignore_prefixes: tuple = ()) -> dict:
    """Resolve HEAD and whether the tree was dirty when the run started."""

    sha = run_git(repo_root, "rev-parse", "HEAD")
    # --untracked-files=all is load-bearing: git's default collapses a wholly
    # untracked tree to its parent directory ("?? sim/pdk-smoke/corners/"),
    # which no per-record prefix can match, so every record would read dirty
    # again.
    status = run_git(repo_root, "status", "--porcelain", "--untracked-files=all")
    return {"sha": sha, "dirty": is_dirty(status, ignore_prefixes)}


def make_record_id(repo_root: Path) -> str:
    ts = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    sha = git_info(repo_root)["sha"][:7]
    return f"{ts}-{sha}"


def spec_rows_from_manifest(
    manifest: dict, *, section: dict | None = None
) -> tuple[list[int], str]:
    """Resolve the `(rows, note)` behind a record's `**Spec row(s)**:` line.

    The declaration contract itself lives in `scripts/spec_rows.py`
    (`parse_spec_rows_declaration`) and is tested there; this is the sim
    adapter over it. `SpecRowsError` and `format_spec_rows` are re-exported
    from the same module because `cli.py` / `fmax_cli.py` catch the former
    and `cli.py` / `fmax_report.py` call the latter through this module.

    `spec_rows` is a **required** manifest key, not an optional one: the
    citation convention `measurements/README.md` documents decayed precisely
    because it depended on an author remembering it per record (issue #152).
    Making it mandatory at the manifest -- the one mutable file per
    experiment, per `sim/README.md`'s append-only rule -- means every record
    this harness ever mints carries the line by construction. It is raised
    before any point is simulated (see `sim/harness/cli.py`) so a forgotten
    or malformed declaration costs a second, not a corner run.

    `section` is an optional per-mode override block (today: the manifest's
    `monte_carlo` block), consulted only when it carries its own `spec_rows`
    key -- the same fall-back shape `claim`/`methodology_note`/`analysis`
    already use in `sim/harness/cli.py`.
    """
    return parse_spec_rows_declaration(manifest, section=section)


def _render_header(
    *,
    lines_append,
    record_id: str,
    slug: str,
    claim: str,
    spec_rows_line: str,
    pdk: ResolvedPdk,
    tool_versions: dict,
    repo_root: Path,
    netlist_snapshot: Path,
) -> None:
    """Append the `# Record` through `Host` lines shared by `render` (PVT),
    `render_mc` (Monte Carlo) and the Fmax renderer -- same schema, see
    sim/README.md.

    Owns the two derived header inputs so every renderer follows one rule:
    the Git "dirty" check excludes only this run's own new artifacts (corner
    directory, record, frozen netlist) -- an uncommitted edit to the testbench
    itself still marks the record dirty, because that genuinely affects what
    the evidence means -- and the netlist SHA-256 is read from the supplied
    `netlist_snapshot` path.
    """
    git = git_info(
        repo_root,
        ignore_prefixes=(
            f"sim/{slug}/corners/{record_id}/",
            f"sim/{slug}/records/{record_id}.md",
            f"sim/{slug}/netlist-snapshots/{record_id}.spice",
        ),
    )
    netlist_sha = sha256_file(netlist_snapshot)
    a = lines_append
    a(f"# Record {record_id}")
    a("")
    a(f"- **Record ID**: {record_id}")
    a(f"- **Claim**: {claim}")
    a(f"- **Spec row(s)**: {spec_rows_line}")
    a(
        f"- **Netlist provenance**: schematic (`sim/{slug}/testbench/`), "
        f"frozen at `sim/{slug}/netlist-snapshots/{record_id}.spice`, "
        f"SHA-256 `{netlist_sha}`"
    )
    a("- **Environment provenance**:")
    a(f"  - PDK: ciel `{pdk.variant}`, open_pdks `{pdk.resolved_commit or 'unknown'}`"
      + (f" (**MISMATCH** vs. pinned `{pdk.pinned_commit}`)" if pdk.commit_mismatch else ""))
    a(f"  - Model library: `{pdk.ngspice_lib}`")
    a(f"  - Simulator: {tool_versions.get('ngspice') or 'unknown'}; "
      f"schematic capture: {tool_versions.get('xschem') or 'unknown'}")
    a(f"  - Repo commit: `{git['sha']}`" + (" (dirty)" if git["dirty"] else ""))
    a(f"  - Host: {platform.system()} {platform.machine()}")


def _render_footer(
    *,
    lines_append,
    slug: str,
    record_id: str,
    supersedes: str | None,
) -> None:
    """Append the `Links` / `Timestamp / author` / `Supersedes` lines shared
    by `render` (PVT) and `render_mc` (Monte Carlo) -- same schema, see
    sim/README.md.

    `supersedes` is the run's `--supersedes` value: one record id or a
    comma-separated list (issue #686). It is written in canonical form --
    bare ids, `, `-joined; one id bare, as every committed record has it --
    through the same parse `records_guard` reads the line back with, so a
    minted record round-trips whatever whitespace the caller passed.
    """
    a = lines_append
    a("- **Links**:")
    a(f"  - Testbench: `sim/{slug}/testbench/`")
    a(f"  - Netlist snapshot: `sim/{slug}/netlist-snapshots/{record_id}.spice`")
    a(f"  - Raw logs: `sim/{slug}/corners/{record_id}/`")
    a(f"- **Timestamp / author**: {datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}, agent-builder")
    named = supersedes_ids(supersedes)
    a(f"- **Supersedes**: {', '.join(named) if named else '(none -- first record for this claim)'}")


def render(
    *,
    record_id: str,
    slug: str,
    claim: str,
    spec_rows_line: str,
    pdk: ResolvedPdk,
    tool_versions: dict,
    repo_root: Path,
    netlist_snapshot: Path,
    points: list[PvtPoint],
    results,  # list[PointResult]
    subset_reason: str | None,
    supersedes: str | None,
    methodology_note: str,
    analysis: str,
    spec=None,
    ac_spec=None,
    cp_spec=None,
    manifest_has_supply: bool = True,
    corner_note: str | None = None,
    execution_note: str | None = None,
    analysis_identity: str = "",
) -> str:
    passed = [r for r in results if r.passed]
    failed = [r for r in results if not r.passed]

    lines: list[str] = []
    a = lines.append
    _render_header(
        lines_append=a,
        record_id=record_id,
        slug=slug,
        claim=claim,
        spec_rows_line=spec_rows_line,
        pdk=pdk,
        tool_versions=tool_versions,
        repo_root=repo_root,
        netlist_snapshot=netlist_snapshot,
    )
    a("- **Corner matrix run**:")
    corners_used = sorted({p.corner for p in points})
    temps_used = sorted({p.temp_c for p in points})
    supplies_used = sorted({p.supply_v for p in points})
    a(f"  - Process corners: {', '.join(corners_used)}")
    a(f"  - Temperatures (deg C): {', '.join(str(t) for t in temps_used)}")
    if manifest_has_supply:
        a(f"  - Supplies (V): {', '.join(f'{v:.2f}' for v in supplies_used)}")
    else:
        a(
            "  - Supplies (V): **not applicable** -- this manifest declares a "
            "`null` `supply_pattern` because its DUT has no supply terminal, so "
            "there is nothing in the netlist a supply substitution could patch. "
            "The supply axis of the ratified PVT grid (`spec/target-spec.md` "
            "row 1 x `DR-003`) is not exercised here; see the DUT / limitations "
            "note for where supply dependence enters this claim instead."
        )
    a(f"  - Total points: {len(points)}")
    if corner_note:
        a(f"  - Corner-set note: {corner_note}")
    if subset_reason:
        a(f"  - **Subset of the manifest's default grid**: {subset_reason}")
    if analysis_identity:
        a(f"  - **Analysis identity**: {analysis_identity}")
    if execution_note:
        a(f"- **Execution**: {execution_note}")
    a("- **Methodology / criteria / limitations**:")
    if spec is not None:
        _render_measurement_criteria(a, spec, methodology_note)
    elif ac_spec is not None:
        _render_ac_criteria(a, ac_spec, methodology_note)
    elif cp_spec is not None:
        _render_cp_criteria(a, cp_spec, methodology_note)
    else:
        a(
            "  - Per-point criterion: ngspice exits 0, prints its analysis-"
            "completion marker, and emits no `Error:` line. This is a **harness "
            "plumbing check** (does xschem+ngspice+sky130 run this DUT to "
            f"completion at this PVT point?), not a design measurement -- {methodology_note}"
        )
    a(f"  - Analysis: {analysis}.")
    a("- **Result**:")
    a("")
    if spec is not None and not spec.sweep:
        _render_measured_points_table(a, results, spec)
        if spec.ripple is not None:
            _render_ripple_table(a, results, spec)
    else:
        a("  | Corner | Temp (C) | Supply (V) | Verdict | Detail |")
        a("  |---|---|---|---|---|")
        for r in results:
            p = r.point
            verdict = "PASS" if r.passed else "FAIL"
            supply = f"{p.supply_v:.2f}" if manifest_has_supply else "n/a"
            a(f"  | {p.corner} | {p.temp_c:g} | {supply} | {verdict} | {r.reason} |")
    a("")
    overall = "PASS" if not failed else "FAIL"
    a(f"  - **Overall: {overall}** ({len(passed)}/{len(results)} points passed)")
    if spec is not None and spec.sweep:
        _render_sweep_tables(a, results, spec)
        if spec.quadrature is not None:
            _render_quadrature_tables(a, results, spec)
    if ac_spec is not None:
        _render_ac_tables(a, results, ac_spec)
    if cp_spec is not None:
        _render_cp_tables(a, results, cp_spec)
    _render_footer(lines_append=a, slug=slug, record_id=record_id, supersedes=supersedes)
    a("")
    return "\n".join(lines)


def render_mc(
    *,
    record_id: str,
    slug: str,
    claim: str,
    spec_rows_line: str,
    pdk: ResolvedPdk,
    tool_versions: dict,
    repo_root: Path,
    netlist_snapshot: Path,
    trials: list[McTrial],
    results,  # list[McTrialResult]
    subset_reason: str | None,
    supersedes: str | None,
    methodology_note: str,
    analysis: str,
    execution_note: str | None = None,
    spec=None,
    analysis_identity: str = "",
) -> str:
    """Render a Monte Carlo evidence record. Same append-only schema and
    directory conventions as `render` (PVT) -- see sim/README.md -- adapted
    for a statistical trial matrix instead of a PVT point matrix: trials
    share one (corner, temp, supply) point (see `montecarlo.McTrial`) and
    vary only by RNG seed, so the record states that point once instead of
    per row, and states the MC_MM_SWITCH/MC_PR_SWITCH sampling configuration
    that applied to every trial.

    `spec` is the manifest's parsed `measure` block, `None` for a
    plumbing-only manifest (e.g. `sim/pdk-smoke`'s) -- the same argument
    `render`'s PVT path takes, threaded through so a statistical campaign
    against a measurement manifest (e.g. `sim/pll-lock`'s `measure.lock` /
    `measure.jitter`) states the same per-trial criterion and result columns
    a PVT record of that manifest would, instead of only the harness-plumbing
    check every Monte Carlo record used to be limited to.
    """
    passed = [r for r in results if r.passed]
    failed = [r for r in results if not r.passed]

    first = trials[0]

    lines: list[str] = []
    a = lines.append
    _render_header(
        lines_append=a,
        record_id=record_id,
        slug=slug,
        claim=claim,
        spec_rows_line=spec_rows_line,
        pdk=pdk,
        tool_versions=tool_versions,
        repo_root=repo_root,
        netlist_snapshot=netlist_snapshot,
    )
    a("- **Statistical sampling point**:")
    a(f"  - Base process corner: {first.corner} (netlisted as `{first.lib_corner}`)")
    a(f"  - Temperature (deg C): {first.temp_c:g}")
    a(f"  - Supply (V): {first.supply_v:.2f}")
    a(f"  - Mismatch sampling (`MC_MM_SWITCH`): {'on' if first.mismatch else 'off'}")
    a(f"  - Process sampling (`MC_PR_SWITCH`): {'on' if first.process else 'off'}")
    a(f"  - Trials: {len(trials)} (seeds {trials[0].seed}..{trials[-1].seed}, "
      f"one ngspice `.options seed=<N>` per trial)")
    if subset_reason:
        a(f"  - **Subset/override of the manifest's default `monte_carlo` config**: {subset_reason}")
    if analysis_identity:
        a(f"  - **Analysis identity**: {analysis_identity}")
    if execution_note:
        a(f"- **Execution**: {execution_note}")
    a("- **Methodology / criteria / limitations**:")
    a(
        "  - Sampling mechanism: sky130's own `MC_MM_SWITCH` (within-die "
        "mismatch, via the corner's `*_mm` `.lib` section) and `MC_PR_SWITCH` "
        "(die-to-die process variation, every corner section) parameters, "
        "which gate `agauss()`/`gauss()` calls already present in the shipped "
        "device models. Each trial's draw is seeded by a distinct ngspice "
        "`.options seed=<N>` card -- reproducible per trial, independent "
        "across trials. See `sim/harness/montecarlo.py`'s module docstring."
    )
    if spec is None:
        a(
            "  - Per-trial criterion: ngspice exits 0, prints its analysis-"
            "completion marker, and emits no `Error:` line. This is a **harness "
            "plumbing check** (does the sky130 statistical-sampling mechanism "
            f"run this DUT to completion, seed by seed?), not a statistical-spec "
            f"measurement -- {methodology_note}"
        )
    else:
        a(
            "  - Per-trial criterion, part 1 (plumbing): ngspice exits 0, prints "
            f"the harness's analysis-completion marker (`{COMPLETION_MARKER}`, "
            "echoed by the injected `.control` block), and emits no `Error:` "
            "line -- the same check every other unit in this package uses."
        )
        if spec.lock is not None:
            a(
                "  - Per-trial criterion, part 2 (measurement): the loop "
                f"**locks** within the transient window. Lock criterion: "
                f"{spec.lock.summary}. A trial that never satisfies it is "
                "reported as **no lock**, exactly as a PVT point would be, "
                "and (per row 9's own wording) contributes no period-jitter "
                "figure either -- it is not charged as a jitter failure, "
                "because a design that has not converged has no post-lock "
                "population to measure jitter over."
                + ("" if spec.require_lock else " (Reported, but not gated on, for this manifest.)")
            )
        if spec.jitter is not None:
            a(f"  - Period jitter (row 9): {spec.jitter.summary}.")
        a(
            "  - Measurement method: the same manifest-owned `.control` block "
            "a PVT point's `measure` block injects (`sim/harness/measure.py`'s "
            "`build_control_block`) is appended after this trial's "
            "`MC_MM_SWITCH`/`MC_PR_SWITCH`/seed cards, so each trial runs the "
            "manifest's transient window against its own sampled device draw "
            "and is reduced by the same threshold-crossing extractor a PVT "
            "point's dump is. The waveform dumps themselves are **not** "
            "committed -- `sim/README.md`'s retention policy treats them as "
            "regenerable from the frozen netlist plus the logged environment."
        )
        if _accuracy_line(spec) is not None:
            a(_accuracy_line(spec))
        a(f"  - {methodology_note}")
    a(f"  - Analysis: {analysis}.")
    a("- **Result**:")
    a("")
    if spec is None:
        a("  | Trial | Seed | Verdict | Detail |")
        a("  |---|---|---|---|")
        for r in results:
            t = r.trial
            verdict = "PASS" if r.passed else "FAIL"
            a(f"  | {t.trial} | {t.seed} | {verdict} | {r.reason} |")
    else:
        _render_mc_trials_table(a, results, spec)
    a("")
    overall = "PASS" if not failed else "FAIL"
    a(f"  - **Overall: {overall}** ({len(passed)}/{len(results)} trials passed)")
    _render_footer(lines_append=a, slug=slug, record_id=record_id, supersedes=supersedes)
    a("")
    return "\n".join(lines)
