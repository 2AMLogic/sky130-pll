#!/usr/bin/env python3
"""Render layout/pll/reports/<record-id>/record.md from the `klt` JSON
envelopes and extracted netlists `run-pll-layout-flow.sh` just produced.

Same evidence-record contract as `render-record.py` (the trivial-cell flow's
renderer this is modelled on): the record is the deliverable, this script is
only its typesetter -- and it exits non-zero, *after* writing the record, if
any verdict it asserts does not hold, so a silent regression is a FAIL rather
than an unnoticed one.

What it asserts, and why those are the honest claims for issue #16:

* **Coverage** -- every device card in the schematic netlist drew a layout
  primitive (no device silently skipped).
* **Device set** -- for each device-level block, the `(class, W, L)` multiset
  `klt extract` reads back out of the drawn GDS equals the schematic's own,
  and each drawn passive's extracted value equals the value its schematic
  dimensions predict.
* **Standard-cell block** -- the divider's composed cell instantiates exactly
  the schematic's standard-cell instances, each from the library cell the
  schematic names.
* **Supply flavor** -- every MOS device is a sky130 1.8 V core device
  (DR-001); no 3.3 V-class device is drawn.
* **DRC** -- asserted clean (`status == "clean"`, zero violations, zero rule
  classes). Through issue #46's pin, the only rule the deck could fire was one
  known `klt gen` limitation (the minimum-gate-length MOS unit device's
  source/drain local-metal pads abutting the gate, `li1.space.1`, one per
  device -- filed as klayout-tools#1187) that this flow could only report
  around, not clear -- DRC-clean closure was blocked on an upstream fix.
  Issue #17 bumped the `klt` pin past that fix (klayout-tools#1201, merged as
  `bd5c7f4`) and re-ran this flow: the violation is gone and DRC comes back
  genuinely clean, so this check now asserts that bar rather than the old
  "exactly this one documented rule class" workaround-shaped one -- any
  violation appearing here again, from any rule, is a FAIL.

It deliberately does **not** assert LVS: the shipped layout carries no
inter-device routing (see the record's own "What this layout is not"
section), so an LVS comparison against it could only ever report mismatch,
and asserting a mismatch would dress a known gap up as a passing check.
Since issue #18, a `klt lvs` comparison **is** attempted -- against the
routed routing-spot-check build, the one stream in the record with any
topology to compare at all -- and its result is reported verbatim (never
asserted "PASS"), so a still-substantial mismatch is recorded as evidence of
how much routing remains, not silently omitted.
"""

from __future__ import annotations

import argparse
import math
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any

_BIN_DIR = Path(__file__).resolve().parent
if str(_BIN_DIR) not in sys.path:
    sys.path.insert(0, str(_BIN_DIR))

from pll_layout import (  # noqa: E402
    MIM_AREA_CAP_F_UM2,
    MIM_PERIM_CAP_F_UM,
    MOS_MODELS,
    ROUTING_LAYER_ROLE,
    SHEET_RHO_OHM_SQ,
    read_cards,
)
from render_common import (  # noqa: E402
    git_provenance,
    klt_info,
    load_json,
    render_provenance,
    run_git,
    spec_rows_line,
)
from route_lever_tally import (  # noqa: E402
    ROUTE_REASON_BUCKETS,
    audit_multi_label_connectivity,
    declared_alias_nodes,
    merged_nodes,
    reason_bucket,
    route_stats,
    tally_row,
)

# No device card regex at all: every extracted device multiset (MOS, resistor,
# capacitor) comes from `klt extract`'s JSON `devices[]`, not from the written
# deck -- see `extracted_mos_set`, `extracted_cap_set` and `extracted_res_set`
# for why.

_load = load_json  # local alias, kept short for the calls below

#: A record directory name: `<YYYYMMDD-HHMMSS>-<short-git-sha>`. The sha is
#: whatever `git rev-parse --short HEAD` prints, and git picks that length
#: adaptively (7 hex chars for most of this repo's history, 8 once the
#: object count grew) -- so 7 *or more*, never exactly 7. Same shape
#: `flow_common.flow_new_record_id` mints and
#: `layout/tests/test_newest_record_reference.py` asserts.
_RECORD_ID_RE = re.compile(r"\d{8}-\d{6}-[0-9a-f]{7,}")


def _close(a: float, b: float) -> bool:
    return math.isclose(a, b, rel_tol=1e-6, abs_tol=1e-15)


def extracted_cap_set(extract_json: dict[str, Any]) -> Counter:
    """The extracted capacitor multiset, read from `klt extract`'s JSON.

    Taken from the structured `devices[]` array rather than from the written
    SPICE deck's `C` cards, because the deck is not a stable carrier of the
    device class: at `klayout-tools==0.4.0` a capacitor card ended in its
    model name (`C$2 \\$6 \\$9 2.4766e-12 sky130_fd_pr__model__cap_mim`), and
    at `0.6.0` it does not (`C$2 \\$6 \\$9 2.4766e-12`) -- while `M` and `R`
    cards still carry theirs. Filed upstream under this repo's friction
    protocol; see issue #157's PR for the filing.

    `devices[]` carries `class` and `params.c_f` at both pins and is `klt
    extract`'s own JSON contract, so reading the class from there is the
    stronger assertion, not a relaxed one: the same three MiM devices at the
    same three capacitances are still being compared against the plan.
    """
    cap: Counter = Counter()
    for device in extract_json.get("devices") or []:
        farads = (device.get("params") or {}).get("c_f")
        if farads is None:
            continue
        cap[(device.get("class"), float(farads))] += 1
    return cap


def extracted_res_set(extract_json: dict[str, Any]) -> Counter:
    """The extracted resistor multiset, read from `klt extract`'s JSON.

    Same reason as `extracted_cap_set`: the written deck is not a stable
    carrier. At `klayout-tools==0.6.0` a resistor was an `R` card; at `0.8.0`
    it is an `X` subcircuit card (`X$4 \\$1 \\$2 vsubs res_xhigh_po r=5060
    L=2.53U W=1U`), which an `R`-card regex silently counts as zero resistors
    (issue #304: a FAIL record with 0 extracted against 3 drawn). `devices[]`
    carries `class` and `params.r_ohm` at both pins, so the same resistors at
    the same ohms are still compared against the plan.
    """
    res: Counter = Counter()
    for device in extract_json.get("devices") or []:
        ohms = (device.get("params") or {}).get("r_ohm")
        if ohms is None:
            continue
        res[(device.get("class"), round(float(ohms), 6))] += 1
    return res


def extracted_mos_set(extract_json: dict[str, Any]) -> Counter:
    """The extracted MOS multiset, read from `klt extract`'s JSON.

    Same reason as `extracted_cap_set` and `extracted_res_set`: the written
    deck is not a stable carrier of the device class -- its card form has
    already drifted twice (a capacitor card lost its model name between
    `klayout-tools` 0.4.0 and 0.6.0; a resistor card became an `X` card
    between 0.6.0 and 0.8.0), while `devices[]` did not drift in either case.
    `devices[]` carries `class` and `params.l_um`/`params.w_um` on every MOS
    device at every pin with committed evidence, and the key shape --
    `(class, W, L)` with 6-decimal rounding -- is the same one `planned_sets()`
    builds, so the Counters compare without a mapping layer.

    Devices are picked by **class** (`set(MOS_MODELS.values())`, the one table
    `planned_sets()` also keys on) and not by `params.l_um` presence: at
    `klayout-tools==0.8.0` a `res_xhigh_po` entry carries `l_um`/`w_um` as
    well as `r_ohm`, so an l_um-based filter would count a block's bias
    resistors as MOS devices and fail its exact-Counter check.
    """
    mos: Counter = Counter()
    mos_classes = set(MOS_MODELS.values())
    for device in extract_json.get("devices") or []:
        if device.get("class") not in mos_classes:
            continue
        params = device.get("params") or {}
        width, length = params.get("w_um"), params.get("l_um")
        if width is None or length is None:
            continue
        mos[(device.get("class"), round(float(width), 6), round(float(length), 6))] += 1
    return mos


def extracted_sets(extract_json: dict[str, Any]) -> dict[str, Counter]:
    """Multisets of what `klt extract` read back out of a drawn cell."""
    return {
        "mos": extracted_mos_set(extract_json),
        "res": extracted_res_set(extract_json),
        "cap": extracted_cap_set(extract_json),
    }


def planned_sets(block: dict[str, Any]) -> dict[str, Counter]:
    """The same multisets, predicted from the schematic-derived plan."""
    mos: Counter = Counter()
    res: Counter = Counter()
    cap: Counter = Counter()
    for group in block["groups"]:
        params = group["params"]
        if group["kind"] == "mos_array":
            mos[(params["flavor"], round(params["w_um"], 6), round(params["l_um"], 6))] += group[
                "count"
            ]
        elif group["kind"] == "res_array":
            ohms = params["length_um"] / params["width_um"] * SHEET_RHO_OHM_SQ[params["flavor"]]
            res[(f"res_{params['flavor']}_po", round(ohms, 6))] += group["count"]
        elif group["kind"] == "mim_cap":
            # Two-term MiM model, matching the curated deck's own: plate area
            # plus a perimeter/fringe term. The area term alone undercounts a
            # small plate by up to ~15%, which is what `klt extract` reported
            # before the pin bumped in issue #46.
            width, length = params["w_um"], params["l_um"]
            farads = width * length * MIM_AREA_CAP_F_UM2 + 2 * (
                width + length
            ) * MIM_PERIM_CAP_F_UM
            cap[("sky130_fd_pr__model__cap_mim", farads)] += group["count"]
    return {"mos": mos, "res": res, "cap": cap}


#: How a `gen-compose` leg's own `reason` string is bucketed for the record's
#: routing spot-check table: `route_lever_tally.ROUTE_REASON_BUCKETS`, the
#: single shared derivation (issue #548 moved it there so the lever table's
#: rows and this section's table can never disagree). `route_stats` is
#: imported from the same module; the aliases below keep the old local
#: spellings working for anything that loaded this module.
_ROUTE_REASON_BUCKETS = ROUTE_REASON_BUCKETS
_reason_bucket = reason_bucket


def _cap_sets_match(planned: Counter, extracted: Counter) -> bool:
    """Compare capacitor multisets on value with a float tolerance."""
    if sum(planned.values()) != sum(extracted.values()):
        return False
    remaining = list(extracted.elements())
    for klass, value in planned.elements():
        for index, (other_class, other_value) in enumerate(remaining):
            if other_class == klass and _close(value, other_value):
                remaining.pop(index)
                break
        else:
            return False
    return not remaining


def _parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", required=True, type=Path)
    ap.add_argument("--record-id", required=True)
    ap.add_argument("--repo-root", required=True, type=Path)
    ap.add_argument("--klt", required=True)
    ap.add_argument("--pdk-variant", required=True)
    ap.add_argument("--netlist", required=True, type=Path)
    return ap.parse_args()


# --- compute: derive `checks` (and the device-set rows the record's own
# device-set table needs) from the loaded `klt` JSON evidence. Each
# `_check_*` helper below owns exactly one of the six assertions `main()`'s
# docstring-adjacent module doc lists (coverage, supply flavor, per-block
# device set, standard-cell instantiation, top hierarchy, DRC); `_build_checks`
# is a flat, branch-free sequence over them. -----------------------------


def _check_coverage(
    plan: dict[str, Any], cards: dict[str, list[dict[str, Any]]]
) -> tuple[str, bool, str]:
    coverage_ok = True
    coverage_rows: list[tuple[str, int, int]] = []
    for block in plan["blocks"]:
        drawn = sum(group["count"] for group in block["groups"])
        schematic = len(cards[block["name"]])
        coverage_rows.append((block["name"], schematic, drawn))
        coverage_ok = coverage_ok and drawn == schematic
    return (
        "Every device card in the schematic netlist drew a layout primitive",
        coverage_ok,
        ", ".join(f"{name}: {s} -> {d}" for name, s, d in coverage_rows),
    )


def _check_supply_flavor(cards: dict[str, list[dict[str, Any]]]) -> tuple[str, bool, str]:
    mos_models = {
        card["model"]
        for block_cards in cards.values()
        for card in block_cards
        if "fet" in card["model"]
    }
    flavor_ok = bool(mos_models) and all(model.endswith("_01v8") for model in mos_models)
    return (
        "Every MOS device is a sky130 1.8 V core device (DR-001) -- no "
        "3.3 V-class device is drawn",
        flavor_ok,
        ", ".join(sorted(mos_models)),
    )


def _check_device_sets(
    out_dir: Path, plan: dict[str, Any]
) -> tuple[list[tuple[str, bool, str]], list[dict[str, Any]]]:
    checks: list[tuple[str, bool, str]] = []
    device_rows: list[dict[str, Any]] = []
    for block in plan["blocks"]:
        name = block["name"]
        planned = planned_sets(block)
        if not any(planned.values()):
            continue
        extracted = extracted_sets(_load(out_dir / f"extract.{block['cell_name']}.json"))
        mos_ok = planned["mos"] == extracted["mos"]
        res_ok = planned["res"] == extracted["res"]
        cap_ok = _cap_sets_match(planned["cap"], extracted["cap"])
        device_rows.append(
            {
                "block": name,
                "planned": planned,
                "extracted": extracted,
                "ok": mos_ok and res_ok and cap_ok,
            }
        )
        checks.append(
            (
                f"`{name}`: the `(class, W, L)` device multiset extracted from "
                "the drawn GDS equals the schematic's",
                mos_ok and res_ok and cap_ok,
                f"MOS {sum(planned['mos'].values())}, "
                f"R {sum(planned['res'].values())}, "
                f"C {sum(planned['cap'].values())}",
            )
        )
    return checks, device_rows


def _check_stdcell(out_dir: Path, plan: dict[str, Any]) -> list[tuple[str, bool, str]]:
    stdcell_blocks = [
        block
        for block in plan["blocks"]
        if any(group["kind"] == "stdcell" for group in block["groups"])
    ]
    checks: list[tuple[str, bool, str]] = []
    for block in stdcell_blocks:
        cells_block = _load(out_dir / f"cells.{block['name']}.json")
        top = next(entry for entry in cells_block["cells"] if entry["is_top"])
        expected = {
            f"{group['id']}__{group['params']['cell']}"
            for group in block["groups"]
            if group["kind"] == "stdcell"
        }
        actual = set(top["children"])
        stdcell_detail = (
            f"{block['cell_name']}: {top['instances']} instances, "
            f"{len(actual)} distinct library cells placed"
        )
        checks.append(
            (
                f"`{block['name']}`: the composed cell instantiates exactly the "
                f"schematic's {len(expected)} standard-cell instances, each from "
                "the library cell the schematic names",
                expected == actual and top["instances"] == len(expected),
                stdcell_detail,
            )
        )
    return checks


def _check_top_hierarchy(cells_top: dict[str, Any], plan: dict[str, Any]) -> tuple[str, bool, str]:
    top_cell = next(entry for entry in cells_top["cells"] if entry["is_top"])
    expected_children = {
        f"{block['cell_name']}__{block['cell_name']}" for block in plan["blocks"]
    }
    top_ok = set(top_cell["children"]) == expected_children
    return (
        f"`{plan['top_cell_name']}` instantiates all "
        f"{len(expected_children)} block cells",
        top_ok,
        ", ".join(sorted(top_cell["children"])),
    )


def _drc_is_clean(drc: dict[str, Any]) -> bool:
    return (
        drc.get("status") == "clean"
        and drc.get("violation_count") == 0
        and not drc.get("rule_counts")
    )


def _check_drc(drc: dict[str, Any]) -> tuple[str, bool, str]:
    return (
        "DRC on the shipped layout",
        _drc_is_clean(drc),
        f"status={drc.get('status')}, violation_count={drc.get('violation_count')}, "
        f"rule_counts={drc.get('rule_counts', {})}",
    )


def _build_checks(
    out_dir: Path,
    plan: dict[str, Any],
    cards: dict[str, list[dict[str, Any]]],
    cells_top: dict[str, Any],
    drc: dict[str, Any],
) -> tuple[list[tuple[str, bool, str]], list[dict[str, Any]]]:
    """The record's `checks` list and per-block device-set rows.

    Same six assertions, same order, as the pre-split `main()` built inline;
    only the "how" moved, one `_check_*` helper per assertion.
    """
    checks: list[tuple[str, bool, str]] = [
        _check_coverage(plan, cards),
        _check_supply_flavor(cards),
    ]
    device_checks, device_rows = _check_device_sets(out_dir, plan)
    checks.extend(device_checks)
    checks.extend(_check_stdcell(out_dir, plan))
    checks.append(_check_top_hierarchy(cells_top, plan))
    checks.append(_check_drc(drc))
    return checks, device_rows


def _load_spot_check(
    out_dir: Path, plan: dict[str, Any] | None = None
) -> dict[str, Any] | None:
    """The routing spot-check's evidence, or `None` if the flow skipped it."""
    spot_dir = out_dir / "route-spot-check"
    spot_path = spot_dir / "build.json"
    if not spot_path.is_file():
        return None
    lvs_path = spot_dir / "lvs.json"
    extract = _load(spot_dir / "extract.json")
    ref_spice_path = spot_dir / "reference.spice"
    plan_data = plan
    if plan_data is None and (out_dir / "plan.json").is_file():
        plan_data = _load(out_dir / "plan.json")
    connectivity_audit: dict[str, Any] | None = None
    if (
        plan_data is not None
        and ref_spice_path.is_file()
        and extract.get("devices")
    ):
        connectivity_audit = audit_multi_label_connectivity(
            spot_dir, plan_data, ref_spice_path.read_text()
        )
    return {
        "build": _load(spot_path),
        "drc": _load(spot_dir / "drc.json"),
        "extract": extract,
        "merged_nodes": merged_nodes(spot_dir, missing_ok=False),
        "declared_alias_nodes": declared_alias_nodes(spot_dir, missing_ok=False),
        "connectivity_audit": connectivity_audit,
        "routing": route_stats(spot_dir),
        "lvs": _load(lvs_path) if lvs_path.is_file() else None,
        # Issue #18: one `klt lvs` per library cell the schematic
        # instantiates -- the PDK cell's own GDS against the definition the
        # emitted reference carries (`lvs.libcell.<cell>.json`).
        "lvs_cells": {
            path.name[len("lvs.libcell.") : -len(".json")]: _load(path)
            for path in sorted(spot_dir.glob("lvs.libcell.*.json"))
            if not path.name.endswith(".request.json")
        },
    }


def _check_lvs_reference(spot: dict[str, Any]) -> tuple[str, bool, str] | None:
    """The `klt lvs` reference resolves every standard-cell call, correctly.

    Two facts, both from `klt lvs`'s own reports: the whole-design compare
    reports no `reference.unresolved_subckt_call` (the reference carries the
    library's definitions), and every per-cell compare matches -- the
    appended definition of each instantiated library cell is the PDK's own
    layout of that cell, sizes included. `None` when the record carries no
    per-cell evidence (a record minted before issue #18 added the check).
    """
    cells = spot.get("lvs_cells") or {}
    if not cells:
        return None
    lvs = spot["lvs"] or {}
    unresolved = (lvs.get("category_counts") or {}).get(
        "reference.unresolved_subckt_call", 0
    )
    failed = sorted(
        cell for cell, report in cells.items() if report.get("status") != "match"
    )
    if unresolved or failed:
        detail = []
        if unresolved:
            detail.append(f"{unresolved} unresolved subcircuit call(s)")
        if failed:
            detail.append("per-cell compare not `match` for " + ", ".join(failed))
        return (
            "The `klt lvs` reference resolves its standard cells",
            False,
            "; ".join(detail),
        )
    return (
        "The `klt lvs` reference resolves its standard cells",
        True,
        f"0 unresolved subcircuit calls; all {len(cells)} instantiated library cells "
        "match their own PDK layout",
    )


def _load_routing_levers_rows(out_dir: Path) -> list[dict[str, Any]] | None:
    """The routing-lever ladder's rows, or `None` when this run kept none.

    `run-pll-layout-flow.sh` writes `routing-levers.json` into the out-dir
    when `PLL_ROUTING_LEVERS_SUMMARY` names the earlier runs' rows (issue
    #548): one row per cumulative lever step, the last row being *this*
    run, merged in by `route_lever_tally.py merge` from this run's own
    envelopes. `None` (file absent) renders a record shaped exactly like
    the pre-#548 ones.
    """
    path = out_dir / "routing-levers.json"
    if not path.is_file():
        return None
    rows = _load(path)
    if not isinstance(rows, list) or not rows:
        raise SystemExit(f"{path}: expected a non-empty JSON array of rows")
    return rows


def _check_levers_final_row(out_dir: Path, rows: list[dict[str, Any]], record_id: str) -> tuple[str, bool, str]:
    """The lever table's final row must be this run's own tally.

    The rows file is assembled across runs, so its last entry could in
    principle be stale or name the wrong run -- this check re-derives the
    row from *this* run's envelopes (`route_lever_tally.tally_row`) and
    fails the record if any headline number disagrees, so the table cannot
    quietly ship a number this run's own evidence contradicts.
    """
    final = rows[-1]
    if final.get("record_id") != record_id:
        return (
            "Routing-lever table's final row is this run",
            False,
            f"last row names record `{final.get('record_id')}`, not `{record_id}`",
        )
    live = tally_row(out_dir, record_id, final.get("label", ""), final.get("levers", []))
    compared = ("legs_total", "legs_drawn", "nets_routed", "nets_partial",
                "nets_unrouted", "shorted_nodes", "routed_drc_violations",
                "lvs_status", "lvs_mismatches")
    drift = [key for key in compared if final.get(key) != live.get(key)]
    return (
        "Routing-lever table's final row is this run's own tally "
        "(re-derived from this run's envelopes and compared field by field)",
        not drift,
        "all headline fields agree" if not drift else f"drift in: {drift}",
    )


# --- render: each `_render_*` helper appends one `## `-headed markdown
# section (or, for the header, the record's title + intro) to the shared
# `lines` list via `a = lines.append` -- the same convention `render-record.py`
# uses. `main()` calls them in the record's own section order. -------------


def _render_header(a: Any, args: argparse.Namespace, netlist_display: str) -> None:
    a(f"# PLL layout record: {args.record_id}")
    a("")
    a(
        "Device-level layout of the closed-loop PLL schematic "
        f"(`{netlist_display}`), drawn by `layout/bin/run-pll-layout-flow.sh` "
        "(issue #16). Read this file first; everything else in this directory "
        "is the raw `klt` evidence it summarises."
    )
    a("")
    # Emitted from layout/pll/spec-rows.json, so every record states its
    # spec/target-spec.md mapping (or an explicit "measures none") in its own
    # body -- see render_common.spec_rows_line and measurements/README.md.
    a(f"- **Spec row(s)**: {spec_rows_line(args.out_dir)}")
    reports_dir = Path(args.repo_root) / "layout" / "pll" / "reports"
    # The record this one supersedes is the *newest committed* record, which
    # is not necessarily what `LATEST` names: LATEST is deliberately pinned
    # to the record `signoff/run-signoff.sh` item 3 cites until #459
    # re-points it, so it trails the newest record by any number of mints.
    # Reading the newest record directory (not LATEST) keeps the chain of
    # "supersedes" links unbroken between the records LATEST skips over --
    # restricted to *git-tracked* directories, so an uncommitted
    # measurement run staged under reports/ by a re-run of the flow can
    # never claim to be the superseded record.
    tracked = run_git(args.repo_root, "ls-files", "--", "layout/pll/reports").split()
    tracked_dirs = {
        path.split("/")[3]
        for path in tracked
        if len(path.split("/")) > 4 and _RECORD_ID_RE.fullmatch(path.split("/")[3])
    }
    prior = max(
        (name for name in tracked_dirs if name != args.record_id), default=""
    )
    if not prior:
        latest = reports_dir / "LATEST"
        prior = latest.read_text().strip() if latest.is_file() else ""
    if prior and prior != args.record_id:
        a(f"- **Supersedes**: `{prior}` (the newest record when this one was minted; it is kept unedited)")
    a("")


def _render_verdict(a: Any, checks: list[tuple[str, bool, str]], all_pass: bool) -> None:
    a("## Overall verdict: " + ("PASS" if all_pass else "FAIL"))
    a("")
    for desc, ok, detail in checks:
        a(f"- [{'x' if ok else ' '}] {desc} -- {detail}")
    a("")


_NUMBER_WORDS = {1: "one", 2: "two", 3: "three", 4: "four", 5: "five", 6: "six", 7: "seven", 8: "eight"}


def _block_count_words(source: dict[str, Any]) -> str:
    """Block count as a word, taken from a plan or build dict -- never typed in."""
    n = len(source["blocks"])
    return _NUMBER_WORDS.get(n, str(n))


def _render_layout_is(a: Any, plan: dict[str, Any], build: dict[str, Any], out_dir: Path) -> None:
    a("## What this layout is")
    a("")
    a(
        "A **device-level floorplan**: every device the schematic declares is "
        "physically drawn, at the schematic's own W/L, in a matched array "
        "grouped by `(flavor, W, L)`, and "
        f"the {_block_count_words(plan)} blocks are composed into "
        f"one `{plan['top_cell_name']}` cell. The device set is derived from "
        "the schematic netlist at build time -- nothing about it is typed in "
        "by hand -- which is what makes the device-set checks above "
        "reproducible rather than declarative."
    )
    a("")
    if (out_dir / "renders" / "overview.png").is_file():
        a("![composed PLL layout](renders/overview.png)")
        a("")
        a(
            "(All layers, `klt render`. Left to right in the strip along the "
            "top: the divider's standard-cell row; below it the PFD/charge "
            "pump's device groups and its 300 um bias resistor; right: the "
            "loop filter's three MiM capacitors; far right: the VCO's ring "
            "and buffer devices.)"
        )
        a("")
    a("| Block | Cell | Schematic devices | Groups | Placed size (um) |")
    a("| --- | --- | --- | --- | --- |")
    for entry in build["blocks"]:
        size = entry["size_um"]
        a(
            f"| `{entry['name']}` | `{entry['cell_name']}` | "
            f"{entry['device_count']} | {entry['group_count']} | "
            f"{size[0]} x {size[1]} |"
        )
    top_size = build["top"]["size_um"]
    a(
        f"| **top** | `{build['top']['cell_name']}` | "
        f"{sum(e['device_count'] for e in build['blocks'])} | "
        f"{len(build['blocks'])} | {top_size[0]} x {top_size[1]} |"
    )
    a("")


def _lvs_is_clean_match(lvs: dict[str, Any] | None) -> bool:
    if not isinstance(lvs, dict):
        return False
    return lvs.get("status") == "match" and lvs.get("error_count", 0) == 0


def _render_layout_is_not(
    a: Any,
    build: dict[str, Any],
    drc: dict[str, Any],
    spot: dict[str, Any] | None = None,
) -> None:
    a("## What this layout is not")
    a("")
    a(
        "- **Shipped stream is unrouted.** No inter-device interconnect is drawn "
        "in the root `pll_top.gds` (`--no-route`). The full schematic topology "
        "*is* recorded, machine-derived, in `plan.json` (every group member "
        "carries its schematic device name and its port-to-net mapping), and "
        f"{sum(e['declared_nets'] for e in build['blocks'])} nets are declared "
        f"across the {_block_count_words(build)} blocks. See the routed build "
        "section below (`route-spot-check/`)."
    )
    violation_count = drc.get("violation_count")
    verdict = "DRC-clean" if _drc_is_clean(drc) else "Not DRC-clean"
    unit = "violation" if violation_count == 1 else "violations"
    a(
        f"- **{verdict}.** {violation_count} {unit} on the shipped layout. "
        "See the [August DRC result](../20260821-080803-b0c10bd/drc.json) for "
        "the `li1.space.1` measurement before the klayout-tools#1201 fix."
    )
    spot_lvs = (spot or {}).get("lvs")
    if _lvs_is_clean_match(spot_lvs):
        counts = spot_lvs.get("counts") or {}
        nets = counts.get("nets") or {}
        devices = counts.get("devices") or {}
        spot_drc = (spot or {}).get("drc") or {}
        a(
            "- **LVS-clean on the routed build (`route-spot-check/`).** The "
            "shipped root stream carries no routing and is not compared; "
            "`klt lvs` against the routed `route-spot-check/pll_top.gds` "
            f"reports `status: match`, 0 errors "
            f"({nets.get('matched', 0)}/{nets.get('reference', 0)} reference nets, "
            f"{devices.get('matched', 0)}/{devices.get('reference', 0)} reference devices, "
            f"routed DRC {spot_drc.get('violation_count')} violations) -- see "
            "the LVS section below for warnings-only entries and body verification."
        )
    else:
        a(
            "- **Not LVS-clean.** The shipped stream carries no routing, so no "
            "`klt lvs` run is attempted against it (a foregone mismatch is not "
            "evidence). `klt lvs` *is* run against the routed routing-spot-check "
            "build below, and reports a large, honestly-recorded mismatch -- see "
            "the spot-check's own LVS section for the counts and why. LVS "
            "closure is issue #18."
        )
    a(
        "- **Not a verified circuit.** Nothing here is a claim against "
        "`spec/target-spec.md`; no simulation was run from this layout "
        "(PEX is issue #21)."
    )
    a("")


def _render_routing_spotcheck(
    a: Any,
    spot: dict[str, Any],
    build: dict[str, Any],
    drc: dict[str, Any],
    extract_top: dict[str, Any],
    plan: dict[str, Any],
    out_dir: Path,
) -> None:
    """The "why the shipped layout is unrouted" section.

    Only called when `spot` is not `None` (the caller's `if spot:` guard) --
    the largest single markdown section, so it gets its own helper per the
    issue's proposed approach.
    """
    spot_blocks = spot["build"]["blocks"]
    routed = sum(entry["routed_nets"] for entry in spot_blocks)
    declared = sum(entry["declared_nets"] for entry in spot_blocks)
    routing = spot["routing"]
    all_legs_drawn = routing["legs"] > 0 and routing["drawn_legs"] == routing["legs"]
    a(
        "## Routed build (`route-spot-check/`)"
        if all_legs_drawn and _lvs_is_clean_match(spot.get("lvs"))
        else "## Routing spot-check (why the shipped layout is unrouted)"
    )
    a("")
    merged = spot["merged_nodes"]
    block_status = route_stats(out_dir / "route-spot-check", include_top=False)["status"]
    partial = block_status.get("partial", 0)
    if all_legs_drawn:
        a(
            "The same floorplan was re-run with `klt gen-compose`'s router enabled "
            f"(`route-spot-check/`). Of {declared} nets declared inside the "
            f"blocks it drew {routed} in full and {partial} in part, leaving "
            f"{block_status.get('unrouted', 0)} unrouted -- "
            f"{routing['drawn_legs']} of {routing['legs']} two-pin legs drawn "
            "across the blocks and the top level (0 declined legs)."
        )
        a("")
    else:
        a(
            "The same build was re-run with `klt gen-compose`'s router enabled "
            f"(`route-spot-check/`). Of {declared} nets declared inside the "
            f"blocks it drew {routed} in full and {partial} in part, leaving "
            f"{block_status.get('unrouted', 0)} with no geometry at all -- "
            f"{routing['drawn_legs']} of {routing['legs']} two-pin legs drawn "
            "across the blocks and the top level. "
            "The router declined the rest, with its own reason per leg:"
        )
        a("")
        a("| Why a leg was not drawn | Legs |")
        a("| --- | --- |")
        for label, count in routing["reasons"].most_common():
            a(f"| {label} | {count} |")
        a("")
    top_routing = _top_level_routing(out_dir)
    if top_routing["legs"]:
        a(
            f"({top_routing['legs']} of these legs are the top level's "
            "inter-block legs -- see the top-level connectivity section "
            "below for the declared nets and the per-block terminals.)"
        )
        a("")
    if merged:
        a(
            f"**Unexplained multi-label nodes: {len(merged)}.** "
            "These extracted nodes may contain unintended connections."
        )
        a("")
        for node in merged:
            a(f"- `{node}`")
        a("")
    else:
        a("**0 unexplained multi-label nodes.**")
        a("")
    aliases = spot.get("declared_alias_nodes") or []
    audit = spot.get("connectivity_audit")
    if aliases:
        alias_list = ", ".join(f"`{node}`" for node in aliases)
        a(
            f"The extracted netlist has {len(aliases)} name-level alias candidates "
            f"({alias_list}). Each candidate's label spellings fit a "
            "schematic-derived alias set."
        )
        a("")
    if audit is not None:
        audited_count = audit.get("audited_nodes", 0)
        findings_list = audit.get("findings") or []
        if audit.get("passed"):
            a(
                f"Multi-label device-terminal connectivity audit: PASS "
                f"({audited_count}/{audited_count} extracted multi-label nodes "
                "audited against schematic device-instance and terminal ownership; "
                "0 unexpected device terminals)."
            )
        else:
            a(
                f"Multi-label device-terminal connectivity audit: FAIL "
                f"({len(findings_list)} unexpected device-terminal finding(s) across "
                f"{audited_count} audited multi-label nodes)."
            )
        a("")
    else:
        a(
            "A connection to a same-named pin on the wrong instance can pass "
            "this check. Establishing connectivity requires a device-terminal "
            "connectivity audit. The shipped stream is unrouted, and the routed "
            "spot-check still leaves many block-internal nets undrawn."
        )
        a("")
    a(
        f"Its DRC reports {spot['drc'].get('violation_count')} "
        f"violations ({spot['drc'].get('rule_counts')}) against "
        f"{drc.get('violation_count')} for the unrouted build, and its "
        f"extraction finds {spot['extract'].get('net_count')} nets against "
        f"{extract_top.get('net_count')} for the unrouted build. Most of "
        "that difference is expected as routes join pads that extraction "
        "counts separately in the unrouted stream."
    )
    a("")
    a("Per-block routing outcome from the spot-check:")
    a("")
    a("| Block | Declared nets | Fully routed | Not fully routed |")
    a("| --- | --- | --- | --- |")
    for entry in spot_blocks:
        a(
            f"| `{entry['name']}` | {entry['declared_nets']} | "
            f"{entry['routed_nets']} | {entry['unrouted_nets']} |"
        )
    a("")
    tap_notes = [
        f"`{entry['name']}` adds 1 physical `{entry['tap_cell']}` well/substrate tap cell (0 transistors)"
        for entry in spot_blocks
        if entry.get("tap_cell")
    ]
    if tap_notes:
        a("Routed-only physical tap cells: " + "; ".join(tap_notes) + ".")
        a("")
    routed_top_gds = out_dir / "route-spot-check" / f"{build.get('top', {}).get('cell_name', 'pll_top')}.gds"
    if routed_top_gds.is_file():
        a(
            f"(The routed top-level stream `route-spot-check/{routed_top_gds.name}` is "
            "retained in the artifact store alongside `route-spot-check/drc.json` and "
            "`route-spot-check/lvs.json`; intermediate sub-block GDS streams are deleted "
            "after DRC/extract/LVS.)"
        )
    else:
        a(
            "(The spot-check's own GDS streams are deleted by the flow after "
            "its DRC/extract run -- the JSON envelopes are the evidence, and "
            "`run-pll-layout-flow.sh` regenerates the streams on demand.)"
        )
    a("")
    lvs = spot["lvs"]
    a("### LVS (spot-check)")
    a("")
    if lvs is None:
        a(
            "`klt lvs` was not run for this record (no "
            "`route-spot-check/lvs.json`)."
        )
    elif "error" in lvs:
        a(
            "`klt lvs` itself errored rather than returning a comparison "
            f"-- `{lvs['error'].get('message')}`."
        )
    else:
        counts = lvs.get("counts", {})
        nets = counts.get("nets", {})
        devices = counts.get("devices", {})
        a(
            f"`klt lvs` compared the spot-check's routed "
            f"`{build['top']['cell_name']}` against the authored schematic "
            "(`reference.spice`: the same netlist `pll_layout.py` derives "
            "the plan from, with its top level's `.subckt`/`.ends` "
            "uncommented so `klt lvs`'s SPICE reader recognises it and -- "
            "issue #18 -- the standard-cell library's definitions of every "
            "cell the schematic instantiates appended, their SI-scaled sizes "
            "re-expressed in the micrometres the library means; "
            "`reference.device_map.json` names the library's device wrappers "
            "the pinned deck does not know). Both sides flattened first, "
            "since this flow's composed block names (`pll_pfd_cp`, ...) "
            "differ from the schematic's own subcircuit names (`pfd_cp`, "
            "...) and `klt lvs` does not resolve that across un-flattened "
            "circuit boundaries; `options.combine_devices` on, so the "
            "parallel devices both sides draw are folded before the compare."
        )
        a("")
        if _lvs_is_clean_match(lvs):
            a(
                f"**Status: `match`**, 0 errors "
                f"({lvs.get('mismatch_count', 0)} warnings-only entries) -- "
                f"{nets.get('matched', 0)}/{nets.get('reference', 0)} "
                f"reference nets matched ({nets.get('layout', 0)} in the "
                "layout), "
                f"{devices.get('matched', 0)}/{devices.get('reference', 0)} "
                f"reference devices matched ({devices.get('layout', 0)} in "
                "the layout)."
            )
        else:
            a(
                f"**Status: `{lvs.get('status')}`, "
                f"{lvs.get('mismatch_count')} mismatches** -- "
                f"nets {nets.get('matched', 0)}/{nets.get('reference', 0)} "
                f"reference nets matched ({nets.get('layout', 0)} in the "
                "layout), devices "
                f"{devices.get('matched', 0)}/{devices.get('reference', 0)} "
                f"reference devices matched ({devices.get('layout', 0)} in "
                "the layout)."
            )
        a("")
        cat_counts = lvs.get("category_counts", {})
        if cat_counts:
            table_head = (
                "| Warning category (0 errors) | Count |"
                if _lvs_is_clean_match(lvs)
                else "| Mismatch category | Count |"
            )
            a(table_head)
            a("| --- | --- |")
            for category, count in sorted(
                cat_counts.items(), key=lambda item: -item[1]
            ):
                a(f"| `{category}` | {count} |")
            a("")
        a(
            _supply_fragmentation_sentence(
                lvs,
                spot["build"].get("routing_levers") or {},
                spot["build"].get("blocks"),
            )
        )
        a("")
        _render_lvs_reference_cells(a, spot, plan)
        body = lvs.get("body_verification") or {}
        findings = ", ".join(
            f"{entry.get('device_count')} {entry.get('class')}" for entry in body.get("findings") or []
        )
        if body.get("status") == "verified":
            a(
                "**Device bodies: `body_verification.status` is `verified`** "
                "-- every MOS body resolves to a real net. With the tap-ring "
                "lever on, each matched array is enclosed in a guard ring "
                "whose tie pads are wired onto the devices' body net, so "
                "`klt extract` reads each body back on the net the "
                "schematic gives it (`GND` for every NMOS through the common "
                "substrate, `VDD` for the PMOS wells)."
            )
        else:
            a(
                "**Device bodies: `body_verification.status` is "
                f"`{body.get('status')}`**"
                + (f" -- {findings} bodies resolve against a deck-synthesized net" if findings else "")
                + ". A guard ring ties a body only once its tie pads are "
                "wired onto the body net (the tap-ring lever) and those "
                "legs are drawn."
            )
        a("")
        if _lvs_is_clean_match(lvs):
            power_status = (lvs.get("power_connectivity") or {}).get("status", "unchecked")
            a(
                f"Whole-PLL `klt lvs` matched all {nets.get('matched', 0)}/{nets.get('reference', 0)} "
                f"reference nets and {devices.get('matched', 0)}/{devices.get('reference', 0)} "
                f"reference devices with 0 errors (`power_connectivity.status`: `{power_status}` "
                "because `reference.form` is `subckt-call` where `VDD`/`GND` participate directly "
                "in the topology compare). Warnings-only entries are listed in the table above "
                "(secondary passive geometry/placeholder values from `subckt-call` conversion, "
                "0-device `pnp` class, and flattened reference hierarchy)."
            )
            a("")
        else:
            gaps: list[str] = ["the per-block routing residual"]
            if top_routing["legs"] and top_routing["drawn_legs"] < top_routing["legs"]:
                gaps.append("the inter-block legs the router declines")
            if any(entry.get("unpromoted_ports") for entry in spot_blocks):
                gaps.append("the divider block's unexposed terminals")
            else:
                gaps.append("the divider block's internal wiring")
            missing_pins = (spot["build"].get("top") or {}).get("unpromoted_chip_pins")
            if missing_pins:
                names = ", ".join(f"`{pin}`" for pin in missing_pins)
                gaps.append(f"unpromoted chip terminals ({names})")
            a(
                f"Known layout gaps include {', '.join(gaps[:-1])} and {gaps[-1]}. "
                "The routing tally does not localize the remaining LVS mismatches."
            )
            a("")
        _render_top_level(a, spot, out_dir)


def _render_lvs_reference_cells(a: Any, spot: dict[str, Any], plan: dict[str, Any]) -> None:
    """Issue #18's reference-resolution table: one `klt lvs` per library cell."""
    cells = spot.get("lvs_cells") or {}
    if not cells:
        return
    instances: Counter = Counter(
        group["params"]["cell"]
        for block in plan["blocks"]
        for group in block["groups"]
        if group["kind"] == "stdcell"
    )
    a(
        "**Standard-cell reference checks.** For each distinct library cell "
        "the schematic instantiates, `klt lvs` compares the PDK cell's GDS "
        "with the definition "
        "`reference.spice` carries (sizes and device map included, both "
        "sides unflattened, devices combined)."
    )
    a("")
    a("| Library cell | Instances | `klt lvs` vs the PDK cell's GDS | Nets matched | Devices matched |")
    a("| --- | --- | --- | --- | --- |")
    for cell, report in cells.items():
        report_counts = report.get("counts", {})
        status = f"`{report.get('status')}`" if "error" not in report else f"errored: `{report['error'].get('message')}`"
        cell_nets = report_counts.get("nets", {})
        cell_devices = report_counts.get("devices", {})
        a(
            f"| `{cell}` | {instances.get(cell, 0)} | {status} | "
            f"{cell_nets.get('matched', 0)}/{cell_nets.get('reference', 0)} | "
            f"{cell_devices.get('matched', 0)}/{cell_devices.get('reference', 0)} |"
        )
    a("")
    a(
        "The appended definitions carry the library's device sizes as bare "
        "micrometres (`w=0.42`) rather than its own SI-scaled spelling "
        "(`w=420000u`): a `klt` that does not honour the library's "
        "`.option scale` reads the latter as 420000 um (klayout-tools#9069), "
        "and with that spelling none of these cells match. Whether the pin "
        "in use still needs the rewrite is stated in the friction table in "
        "`layout/pll/README.md`, not here."
    )
    a("")


def _top_level_routing(out_dir: Path) -> dict[str, Any]:
    """The top-level compose response's own nets and per-leg verdicts."""
    response = _load(out_dir / "route-spot-check" / "compose.top.response.json")
    status: Counter = Counter()
    reasons: Counter = Counter()
    legs = drawn = 0
    for net in response.get("nets", []) or []:
        status[net.get("status") or "unrouted"] += 1
        for leg in net.get("legs") or []:
            legs += 1
            if leg.get("routed"):
                drawn += 1
            else:
                reasons[reason_bucket(leg.get("reason"))] += 1
    return {"status": status, "legs": legs, "drawn_legs": drawn, "reasons": reasons,
            "nets": [net["net"] for net in response.get("nets", []) or []],
            "routed": [net["net"] for net in response.get("nets", []) or [] if net.get("routed")],
            "unrouted": response.get("unrouted_nets") or [],
            "ports": [p["name"] for p in response.get("ports") or []]}


def _supply_fragmentation_sentence(
    lvs: dict[str, Any],
    levers_block: dict[str, Any],
    blocks: list[dict[str, Any]] | None = None,
) -> str:
    """The record's one-line reading of `klt lvs`'s `net.supply_fragmented`.

    "One node" is claimed only for a run whose request put the supplies where
    that can hold (the `top-supply-plane` lever on) and whose compare found
    no fragmented supply; an absent category alone does not establish it.
    """
    fragmented = (lvs.get("category_counts") or {}).get("net.supply_fragmented", 0)
    all_exposed = blocks is not None and not any(
        entry.get("unpromoted_ports") for entry in blocks
    )
    return (
        f"**Supplies: `net.supply_fragmented` reports {fragmented}.** "
        + (
            "A supply the layout splits is one the reference joins."
            if fragmented
            else (
                "Each supply reads back as one node across every block that uses that supply."
                if all_exposed
                else "Each supply reads back as one node across every block "
                "that exposes it (the divider exposes none of its terminals)."
            )
            if levers_block.get("top_supply_layer_role")
            else ""
        )
    )


def _top_supply_planes(levers_block: dict[str, Any]) -> str:
    """The `top-supply-plane` lever's own statement; "" when the lever is off."""
    if levers_block.get("block_hv_routing"):
        return (
            "With the `block-hv-routing` lever on, every block routes internally on "
            "`metal2`/`metal3`/`metal4` (with `loop_filter` adding `metal5` MiM top-plate "
            "drops), while the top level routes `VDD`, `CP`, and `VCTRL` on `metal6` "
            "(1.6 um) and `GND`, `FBCLK`, and `VCOCLK` on `metal5` (`loop_filter`'s "
            "`GND` steps onto `metal3` outside the MiM capacitor bottom plate so no "
            "`via3` lands outside `capm`)."
        )
    role = levers_block.get("top_supply_layer_role")
    if not role:
        return ""
    lifted = levers_block.get("top_supply_lifted_nets") or []
    base = levers_block.get("top_supply_base_nets") or []
    return (
        "The `top-supply-plane` lever routes "
        + (", ".join(f"`{net}`" for net in lifted) or "no supply")
        + f" on `{role}`, above every plane a block routes on, so an "
        "inter-block backbone meets block-internal metal only through its "
        "own via ladder"
        + (
            "; it pins "
            + ", ".join(f"`{net}`" for net in base)
            + f" to the base plane `{ROUTING_LAYER_ROLE}` instead, because a "
            "promoted pin drawn on a plate above the metal stack cannot be "
            "landed on from above"
            if base
            else ""
        )
        + ". On the blocks' own supply plane the same legs composed "
        "`routed: true` straight through a block's other-supply metal "
        "(klayout-tools#9621)."
    )


def _render_top_level(a: Any, spot: dict[str, Any], out_dir: Path) -> None:
    """Issue #18's top-level connectivity: what the top composition declares."""
    top = spot["build"]["top"]
    levers_block = spot["build"].get("routing_levers") or {}
    a("### Top-level connectivity (issue #18)")
    a("")
    if not levers_block.get("top_connectivity"):
        a(
            "The top-level composition declares no connectivity in this run "
            "(the `top-connectivity` lever is off)."
        )
        a("")
        return
    a(
        "Each block's `gen-compose` request promotes its terminals to ports "
        "of the composed cell (`pins[]`), and the top-level composition "
        "consumes those responses as nested blocks and declares the "
        "schematic's own inter-block wiring between the promoted ports "
        "(from `plan.json`'s `top_wiring`). Terminals per block:"
    )
    a("")
    a("| Block | Terminals | Promoted to a composed port | Not exposed |")
    a("| --- | --- | --- | --- |")
    for entry in spot["build"]["blocks"]:
        ports = entry.get("promoted_ports") or []
        missing = entry.get("unpromoted_ports") or []
        a(
            f"| `{entry['name']}` | {len(ports) + len(missing)} | "
            f"{', '.join(f'`{p}`' for p in ports) or '--'} | "
            f"{', '.join(f'`{p}`' for p in missing) or '--'} |"
        )
    a("")
    unexposed = [entry for entry in spot["build"]["blocks"] if entry.get("unpromoted_ports")]
    if unexposed:
        plural = len(unexposed) > 1
        names = ", ".join(f"`{entry['name']}`" for entry in unexposed)
        a(
            f"{names} expose{'' if plural else 's'} none of "
            f"{'their' if plural else 'its'} terminals: every group in "
            f"{'those blocks is' if plural else 'that block is'} a library "
            "cell placed with no declared ports, so no terminal has a pin "
            "to promote. The pinned `gen-compose` can derive a library "
            "cell's ports from its own pin labels "
            "(`blocks[].cell.ports_from_labels`, klayout-tools#2927), but "
            "whether that is adopted on this design is a measured "
            "trade-off, not a fixed fact of the pin: the klayout-tools "
            "issues it was measured against (klayout-tools#9525, "
            "klayout-tools#9526, klayout-tools#9527) are "
            "tracked, and their current state and the measurement are in "
            f"`layout/pll/README.md`, \"The divider's pins\" and \"The "
            "divider's pins, re-measured\". Until a block's ports are "
            f"declared, the internal wiring of {'those blocks' if plural else 'that block'}, and "
            f"{'their' if plural else 'its'} share of every top-level net, "
            "remain undeclared."
        )
        a("")
    planes = _top_supply_planes(levers_block)
    if planes:
        a(planes)
        a("")
    top_routing = _top_level_routing(out_dir)
    missing_pins = top.get("unpromoted_chip_pins")
    if missing_pins is None:
        pin_status = "This build summary does not report unpromoted chip terminals."
    elif missing_pins:
        names = ", ".join(f"`{pin}`" for pin in missing_pins)
        pin_status = f"Chip terminals still to promote to `pll_top` pins: {names}."
    else:
        pin_status = "All schematic chip terminals are promoted."
    a(
        f"The top level declared {len(top_routing['nets'])} net(s) between "
        f"blocks -- {', '.join(f'`{n}`' for n in top_routing['nets']) or '--'} "
        f"-- and drew {top_routing['drawn_legs']} of {top_routing['legs']} legs"
        + (
            f" ({', '.join(f'`{n}`' for n in top_routing['routed'])} in full)."
            if top_routing["routed"]
            else "; none in full."
        )
        + f" The chip's own terminals promoted to `pll_top` pins: "
        f"{', '.join(f'`{p}`' for p in top.get('promoted_pins') or []) or '--'}. "
        + pin_status
        + (" The router's reason per declined leg:" if top_routing["reasons"] else "")
    )
    a("")
    if top_routing["reasons"]:
        a("| Why a leg was not drawn | Legs |")
        a("| --- | --- |")
        for label, count in top_routing["reasons"].most_common():
            a(f"| {label} | {count} |")
        a("")
    if not top_routing["drawn_legs"]:
        approach = top_routing["reasons"].get(_ROUTE_REASON_BUCKETS[3][1], 0)
        other = sum(count for label, count in top_routing["reasons"].items() if label != _ROUTE_REASON_BUCKETS[3][1])
        a(
            f"No inter-block leg is drawn. {approach} of the declined legs "
            "are refused by the router's own-block approach rule: a leg may "
            "approach a port only from the side that port faces, and a "
            "composed block exposes one port per net, so a net spanning "
            "three or more blocks in a row needs its middle blocks entered "
            "from both sides -- which this shelf-packed floorplan's "
            "terminals do not face."
            + (
                f" The other {other} clear that rule and are declined by the "
                "spacing-aware collision check at their landing pad."
                if other
                else ""
            )
            + " That is a property of the router's port model at this "
            "placement, not a missing declaration -- the wiring itself is "
            "now declared, and the tool's own verdict on each leg is on "
            "record above."
        )
    elif top_routing["drawn_legs"] == top_routing["legs"]:
        a(
            "All declared inter-block legs are drawn across the blocks."
        )
    else:
        a(
            "The drawn inter-block legs are the first top-level wires this "
            "flow has produced; the declined ones are the router's own "
            "verdict above."
        )
    a("")


def _render_routing_levers(
    a: Any,
    rows: list[dict[str, Any]],
    spot: dict[str, Any],
) -> None:
    """The issue-#548 lever-ladder measurement table.

    Only called when `routing-levers.json` exists in the out-dir (the flow
    writes it when `PLL_ROUTING_LEVERS_SUMMARY` points at the earlier
    steps' rows); the final row is this record's own run and was
    field-checked by `_check_levers_final_row` above.
    """
    levers_block = (spot["build"].get("routing_levers") or {})
    a("## Routing-lever measurement (issue #548)")
    a("")
    a(
        "The spot-check above was re-measured once per shipped routing lever "
        "the generator had never requested, applied cumulatively in the "
        "issue's order, one full flow run per step. Every row below is "
        "derived from that run's own `klt` envelopes by "
        "`layout/bin/route_lever_tally.py` (the row also carries each "
        "envelope's sha256 -- fetch any of them from the artifact store with "
        "`klt artifact get <sha256>`); the first row is the committed "
        "baseline record, quoted from its own `record.md`. The levers this "
        "record's own run requests:"
    )
    a("")
    if levers_block:
        a(f"- `routing.cross_block_layer_role = {levers_block.get('cross_block_layer_role')!r}` -- a second plane for same-block self-net legs (klayout-tools#1168)")
        a(f"- `mos_array` `interior_channel_um = {levers_block.get('interior_channel_um')!r}` on every multi-unit matched array, routed build only (klayout-tools#1531/#1835)")
        a(f"- per-net `connectivity[].layer_role = {levers_block.get('supply_layer_role')!r}` for the supplies {levers_block.get('supply_nets')}, ordered ahead of every signal net (klayout-tools#1655)")
        a(f"- per-net `connectivity[].layer_role = {levers_block.get('fanout_layer_role')!r}` for the {len(levers_block.get('fanout_nets') or [])} highest-pin-count signal nets {levers_block.get('fanout_nets')} (derived from the plan, not typed in)")
        if levers_block.get("tap_ports"):
            a(
                "- `mos_array` `add_guard_ring = True` on every matched array, "
                f"its {len(levers_block['tap_ports'])} tie pads "
                f"({', '.join(levers_block['tap_ports'])}) wired onto the "
                "devices' body net (klayout-tools#1493), routed build only "
                "(issue #18)"
            )
        if levers_block.get("top_connectivity"):
            a(
                "- `pins[]` promoting each block's terminals to ports of its "
                "composed cell, and top-level `connectivity[]` between those "
                "ports from the schematic's own wiring (klayout-tools#1189 "
                "nesting) -- issue #18"
            )
        if levers_block.get("top_supply_layer_role"):
            a(
                "- top-level `connectivity[].layer_role = "
                f"{levers_block['top_supply_layer_role']!r}` for "
                f"{levers_block.get('top_supply_lifted_nets') or []} and "
                f"{ROUTING_LAYER_ROLE!r} for "
                f"{levers_block.get('top_supply_base_nets') or []} -- the "
                "`top-supply-plane` lever (issue #18)"
            )
        a("")
    a("| Step (run) | Levers requested | Legs drawn | Nets full / partial / none | Declined legs by reason | Unexplained multi-label nodes | Routed DRC | LVS |")
    a("| --- | --- | --- | --- | --- | --- | --- | --- |")
    for row in rows:
        reasons = "; ".join(
            f"{label} {count}"
            for label, count in (row.get("declined_reasons") or {}).items()
        ) or "--"
        levers = ", ".join(row.get("levers") or []) or "none"
        a(
            f"| `{row['record_id']}` ({row.get('label') or '--'}) | {levers} | "
            f"{row['legs_drawn']} / {row['legs_total']} | "
            f"{row['nets_routed']} / {row['nets_partial']} / {row['nets_unrouted']} | "
            f"{reasons} | {row['shorted_nodes']} | "
            f"{row['routed_drc_violations']} | "
            f"`{row['lvs_status']}`, {row['lvs_mismatches']} |"
        )
    a("")
    a("### Reading the ladder")
    a("")
    by_levers = {tuple(row.get("levers") or []): row for row in rows}
    totals = ", ".join(str(row["legs_total"]) for row in rows)
    a(
        "**The legs-total column is not a fixed basis.** The bundle router "
        "decomposes a multi-pin net into two-pin legs from the trunk it "
        "picks, and the trunk changes with the lever set (the supplies "
        f"going first, onto their own plane, re-picks trunks for everything "
        f"after them) -- {totals} legs across these runs. Compare *nets "
        "routed in full* and the decline reasons, not leg percentages "
        "across rows."
    )
    a("")
    step_a = by_levers.get(("cross-block-plane",))
    if step_a and (step_a["shorted_nodes"] or step_a["routed_drc_violations"]):
        a(
            "**Second-plane spot-check.** The "
            "cross-block-plane-only step carries "
            f"{step_a['shorted_nodes']} unexplained multi-label node(s) and "
            f"{step_a['routed_drc_violations']} DRC violation(s). The final "
            f"run reports {rows[-1]['shorted_nodes']} unexplained multi-label "
            "nodes. The earlier via-drop collision is documented in "
            "[klayout-tools#7024](https://github.com/2AMLogic/klayout-tools/issues/7024)."
        )
        a("")
    final = rows[-1]
    prior = rows[-2] if len(rows) > 1 else final
    if final["routed_drc_violations"] > prior["routed_drc_violations"]:
        a(
            "**The fanout-plane lever buys legs at a DRC cost.** The last "
            f"step adds {final['legs_drawn'] - prior['legs_drawn']} legs "
            f"and {final['routed_drc_violations'] - prior['routed_drc_violations']} "
            "more routed-build DRC violations "
            f"({prior['routed_drc_violations']} -> {final['routed_drc_violations']}): "
            "the per-net higher planes' via-drop ladders land on "
            "intermediate planes where the spacing check does not model "
            "them -- the same ladder-footprint gap the #1962 discussion "
            "records as rejections, here surfacing as drawn violations. "
            "Both are reported upstream (#7024 carries the family)."
        )
        a("")
    residual_crossings = (final.get("declined_reasons") or {}).get("route-vs-route", 0)
    a(
        "**What the remainder needs.** With every shipped lever enabled, "
        f"{residual_crossings} legs are still declined as crossing an "
        "already-drawn route, one net at a time in `connectivity[]` "
        "order. The layer-suggestion search that closed "
        "klayout-tools#1962 upstream was measured on this design and "
        "returns no assignment (see `layout/pll/README.md`); the residual "
        "is placement-structural, and the top-level composition's own "
        "verdict is in the top-level connectivity section above."
    )
    a("")
    supplies = sorted(
        {net for statuses in (final.get("supply_status") or {}).values() for net in statuses}
    )
    a("### Supply rails under the supply-plane lever")
    a("")
    for supply in supplies:
        per_block = {
            block: statuses[supply]
            for block, statuses in (final.get("supply_status") or {}).items()
            if supply in statuses
        }
        full = [b for b, s in per_block.items() if s == "routed"]
        not_full = {b: s for b, s in per_block.items() if s != "routed"}
        detail = ", ".join(f"`{b}`: {s}" for b, s in sorted(not_full.items()))
        a(
            f"- **`{supply}`**: routes in full inside "
            f"{', '.join(f'`{b}`' for b in sorted(full)) or '-- no block--'}"
            + (f"; not fully routed in {detail}" if detail else "")
            + "."
        )
    a("")
    if (spot["build"].get("routing_levers") or {}).get("top_connectivity"):
        a(
            "No supply routes as a single island *across* blocks in this "
            "build either: the top-level composition declares the supplies "
            "between the blocks' promoted ports, and the router declines "
            "every one of those inter-block legs (see the top-level "
            "connectivity section above), so each block's rail is still "
            "drawn inside that block only. The declaration issue #156 "
            "needed from this record now exists; a design-wide rail also "
            "needs the inter-block legs to draw."
        )
    else:
        a(
            "No supply routes as a single island *across* blocks, and none "
            "can in this build: the top-level composition declares no "
            "connectivity at all (the `top-connectivity` lever is off, so "
            "the composed block cells promote no ports), so each block's "
            "rail is drawn inside that block only."
        )
    a("")
    a(
        "Full `klt lvs` closure (issue #18) remains open on the residual "
        "declined legs tabulated above; see the issue-#548 report on "
        "klayout-tools#1962 for the generic residual with every shipped "
        "lever enabled."
    )
    a("")


def _render_device_set(a: Any, device_rows: list[dict[str, Any]], out_dir: Path, plan: dict[str, Any]) -> None:
    a("## Device set: schematic vs. extracted")
    a("")
    a(
        "`klt extract` reads the drawn stream back into a netlist with no "
        "knowledge of the plan that produced it, so this table compares two "
        "independently-derived multisets."
    )
    a("")
    a("| Block | Kind | Schematic (from netlist) | Extracted (from GDS) | Match |")
    a("| --- | --- | --- | --- | --- |")
    for row in device_rows:
        for kind, label in (("mos", "MOS (class, W um, L um)"), ("res", "resistors (class, ohm)"), ("cap", "capacitors (class, F)")):
            planned = row["planned"][kind]
            extracted = row["extracted"][kind]
            if not planned and not extracted:
                continue
            ok = (
                _cap_sets_match(planned, extracted)
                if kind == "cap"
                else planned == extracted
            )
            a(
                f"| `{row['block']}` | {label} | "
                f"{sum(planned.values())}: {_fmt_counter(planned)} | "
                f"{sum(extracted.values())}: {_fmt_counter(extracted)} | "
                f"{'yes' if ok else '**NO**'} |"
            )
    a("")
    a(
        "The standard-cell block extracts as "
        f"{_stdcell_device_count(out_dir, plan)} transistors rather than its "
        f"{_stdcell_instance_count(plan)} schematic instances -- those are the "
        "library cells' own internal devices, which is what a standard-cell "
        "block's layout *is*; the instance-level check above is the one that "
        "compares like with like."
    )
    a("")


def _render_flow(a: Any) -> None:
    a("## Flow")
    a("")
    a("1. `pll_layout.py` parses the schematic netlist and derives the plan (`plan.json`).")
    a("2. `klt gen mos_array` / `klt gen res_array` per matched device group.")
    a("3. `klt draw` per MiM capacitor (plate geometry -- no generator exists; see README).")
    a("4. Each divider standard cell is taken from the PDK's own library GDS.")
    a("5. `klt gen-compose` (explicit placement) per block, then once more for the top cell.")
    a("6. `klt drc` / `klt extract` / `klt cells` over the result -- the evidence in this directory.")
    a("")


def _render_links(a: Any, build: dict[str, Any]) -> None:
    a("## Links")
    a("")
    a("The raw outputs below are in the artifact store, not in git (DR-012); they are")
    a("named by their manifest `name` (this record's directory + the path shown), see")
    a("\"Stored evidence\" at the end of this record.")
    a("")
    a("- `plan.json` -- the schematic-derived layout plan (device set + full port/net map)")
    a("- `build.json` -- placement/composition summary")
    a(f"- `{build['top']['gds_path']}` -- **the layout**")
    a("- `drc.json`, `extract.json`, `pll_top.spice`")
    a("- `cells.top.json` -- composed cell hierarchy")
    a("- `renders/overview.png`, `render.json`")
    a("- `report.md` -- combined `klt report --format github-summary` rendering")
    a("")


def main() -> int:
    args = _parse_args()

    out_dir: Path = args.out_dir
    plan = _load(out_dir / "plan.json")
    build = _load(out_dir / "build.json")
    drc = _load(out_dir / "drc.json")
    extract_top = _load(out_dir / "extract.json")
    cells_top = _load(out_dir / "cells.top.json")
    cards = read_cards(args.netlist.read_text())

    checks, device_rows = _build_checks(out_dir, plan, cards, cells_top, drc)
    levers_rows = _load_routing_levers_rows(out_dir)
    if levers_rows:
        checks.append(_check_levers_final_row(out_dir, levers_rows, args.record_id))
    spot = _load_spot_check(out_dir, plan=plan)
    if spot:
        reference_check = _check_lvs_reference(spot)
        if reference_check is not None:
            checks.append(reference_check)
        audit = spot.get("connectivity_audit")
        if audit is not None:
            checks.append(
                (
                    "Multi-label device-terminal connectivity audit",
                    bool(audit.get("passed")),
                    (
                        f"{audit.get('audited_nodes', 0)} multi-label nodes audited, "
                        f"{len(audit.get('findings') or [])} unexpected device-terminal findings"
                    ),
                )
            )
    all_pass = all(ok for _, ok, _ in checks)

    klt_version, pdk_info = klt_info(args.klt, args.pdk_variant)
    sha, branch, dirty = git_provenance(args.repo_root, out_dir)

    try:
        netlist_display = args.netlist.resolve().relative_to(
            args.repo_root.resolve()
        ).as_posix()
    except ValueError:  # pragma: no cover - netlist outside the repo
        netlist_display = args.netlist.as_posix()

    lines: list[str] = []
    a = lines.append
    _render_header(a, args, netlist_display)
    _render_verdict(a, checks, all_pass)
    _render_layout_is(a, plan, build, out_dir)
    _render_layout_is_not(a, build, drc, spot=spot)
    if spot:
        _render_routing_spotcheck(a, spot, build, drc, extract_top, plan, out_dir)
        if levers_rows:
            _render_routing_levers(a, levers_rows, spot)
    _render_device_set(a, device_rows, out_dir, plan)
    _render_flow(a)
    render_provenance(
        a, args, klt_version, pdk_info, drc, sha, branch, dirty,
        netlist_display=netlist_display,
    )
    _render_links(a, build)

    print("\n".join(lines))
    return 0 if all_pass else 1


def _fmt_counter(counter: Counter) -> str:
    if not counter:
        return "--"
    parts = []
    for key, count in sorted(counter.items(), key=lambda item: str(item[0])):
        rendered = "/".join(f"{part:g}" if isinstance(part, float) else str(part) for part in key)
        parts.append(f"{count}x {rendered}")
    return "; ".join(parts)


def _stdcell_device_count(out_dir: Path, plan: dict[str, Any]) -> int:
    total = 0
    for block in plan["blocks"]:
        if not any(group["kind"] == "stdcell" for group in block["groups"]):
            continue
        path = out_dir / f"extract.{block['cell_name']}.json"
        if path.is_file():
            total += _load(path).get("device_count", 0)
    return total


def _stdcell_instance_count(plan: dict[str, Any]) -> int:
    # `sum(group["count"])` is the same expression `_check_coverage`'s `drawn`
    # tally uses, so this sentence and the record's own coverage row state the
    # same count by construction (issue #451: the typed-in `29` this replaced
    # agreed with that row only at mint time).
    return sum(
        group["count"]
        for block in plan["blocks"]
        for group in block["groups"]
        if group["kind"] == "stdcell"
    )


if __name__ == "__main__":
    sys.exit(main())
