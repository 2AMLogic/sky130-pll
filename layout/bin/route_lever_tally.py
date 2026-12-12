#!/usr/bin/env python3
"""Derive one routing-lever measurement row from a flow run's own evidence.

Issue #548's deliverable is the measurement: the routed spot-check was
re-run once per lever (cumulatively), and the final record carries a
before/after table. Every number in that table comes from a run's own `klt`
JSON envelopes -- this module is the single place that derivation lives, so
the table's rows and the record's own routing spot-check section can never
disagree about what a run reported.

Two entry points:

* ``tally_row(run_dir, record_id, label, levers)`` -- one row dict (also
  imported by ``render-pll-record.py`` for its cross-check of the final
  row).
* the CLI: ``route_lever_tally.py row --run-dir … --record-id … --label …
  --levers a,b,c`` prints one row as JSON; ``… merge --prior rows.json
  --run-dir …`` appends this run's row to a copy of ``rows.json`` on
  stdout (the flow stores the merged file next to the record, so the
  ladder's evidence travels with it).

Each row carries the sha256 of every envelope its numbers derive from, so
a row in the final record's table is verifiable against the artifact store
(``klt artifact get <sha256>``) with no manifest of its own.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any

_BIN_DIR = Path(__file__).resolve().parent
if str(_BIN_DIR) not in sys.path:
    sys.path.insert(0, str(_BIN_DIR))

from render_common import load_json as _load

# --- leg-reason bucketing (shared with render-pll-record.py) ----------------
#
# How a `gen-compose` leg's own `reason` string is bucketed. Each entry is
# (substring, label); the first matching substring wins, so order matters.
# The strings are the router's own (`legs[].reason` in a compose response),
# not this module's paraphrase -- the label column of a table built from
# these is the router's vocabulary, quoted.

ROUTE_REASON_BUCKETS: tuple[tuple[str, str], ...] = (
    (
        "comes within",
        "would come closer to an already-drawn route than the resolved deck's "
        "own same-layer minimum spacing (the router's spacing-aware collision "
        "check, new at `klayout-tools==0.6.0` -- it is why the routed "
        "spot-check's own DRC no longer reports `met1.space.1`)",
    ),
    (
        "crosses already-routed net",
        "would cross an already-drawn route (the router's own route-vs-route "
        "collision check, klayout-tools#1057)",
    ),
    (
        "bare-poly gate",
        "terminates on a bare-poly gate with no contacted landing pad "
        "(`params.gate_contact`, klayout-tools#492 -- this flow does not opt in)",
    ),
    (
        "side *away* from its own pin",
        "would enter a block on the side its port does not face (the router's "
        "own-block approach rule: a leg may reach a port only from the "
        "direction the port faces, and a composed block exposes one port "
        "per net)",
    ),
    (
        "through unrelated block",
        "backbone would plough through an unrelated block's bbox (no routing "
        "channel between abutted groups)",
    ),
    (
        "through its own pin's block",
        "backbone would plough through its own pin's block (no routing channel "
        "inside a matched array)",
    ),
)

#: Short forms for the lever table's reason columns -- the full labels above
#: are what the record's spot-check section spells out; a table row only
#: needs the distinguishing head of each.
REASON_SHORT_LABELS: dict[str, str] = {
    ROUTE_REASON_BUCKETS[0][1]: "same-layer spacing",
    ROUTE_REASON_BUCKETS[1][1]: "route-vs-route",
    ROUTE_REASON_BUCKETS[2][1]: "bare-poly gate",
    ROUTE_REASON_BUCKETS[3][1]: "wrong-side approach",
    ROUTE_REASON_BUCKETS[4][1]: "unrelated block",
    ROUTE_REASON_BUCKETS[5][1]: "own pin's block",
}

#: Envelopes whose sha256 a row cites: everything its numbers derive from.
_EVIDENCE_GLOBS = (
    "route-spot-check/build.json",
    "route-spot-check/compose.*.response.json",
    "route-spot-check/extract.json",
    "route-spot-check/drc.json",
    "route-spot-check/lvs.json",
)

#: A node the extractor labels with more than one declared net name.
_MULTI_LABEL_NODE_RE = re.compile(r"[A-Za-z_0-9]+(?:\|[A-Za-z_0-9]+)+")


def reason_bucket(reason: str | None) -> str:
    for needle, label in ROUTE_REASON_BUCKETS:
        if needle in (reason or ""):
            return label
    return "other"


def route_stats(spot_dir: Path, include_top: bool = True) -> dict[str, Any]:
    """Aggregate what the routed spot-check's own compose responses report.

    Everything here is read back out of `klt gen-compose`'s responses -- net
    `status`, per-leg `routed`, and the router's own `reason` string for a
    leg it declined to draw. Nothing is inferred from the drawn stream.

    `include_top=False` leaves out the top-level composition's own nets
    (issue #18 declares inter-block connectivity there), for a per-block
    tally that matches the per-block `build.json` rows.
    """
    status: Counter = Counter()
    reasons: Counter = Counter()
    legs = drawn = 0
    for path in sorted(spot_dir.glob("compose.*.response.json")):
        if not include_top and path.name == "compose.top.response.json":
            continue
        for net in _load(path).get("nets", []) or []:
            status[net.get("status") or ("routed" if net.get("routed") else "unrouted")] += 1
            for leg in net.get("legs") or []:
                legs += 1
                if leg.get("routed"):
                    drawn += 1
                else:
                    reasons[reason_bucket(leg.get("reason"))] += 1
    return {"status": status, "legs": legs, "drawn_legs": drawn, "reasons": reasons}


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _evidence_map(run_dir: Path) -> dict[str, str]:
    evidence: dict[str, str] = {}
    for pattern in _EVIDENCE_GLOBS:
        for path in sorted(run_dir.glob(pattern)):
            evidence[path.relative_to(run_dir).as_posix()] = _sha256(path)
    return evidence


def _supply_status(spot_dir: Path, supplies: list[str]) -> dict[str, dict[str, str]]:
    """Per block, per supply net, the router's own net `status`."""
    out: dict[str, dict[str, str]] = {}
    for path in sorted(spot_dir.glob("compose.*.response.json")):
        block = path.name.split(".")[1]
        if block == "top":
            continue
        statuses = {
            net["net"]: net.get("status", "unrouted")
            for net in _load(path).get("nets", []) or []
            if net.get("net") in supplies
        }
        if statuses:
            out[block] = statuses
    return out


def _expected_alias_sets(spot_dir: Path) -> list[set[str]]:
    build_path = spot_dir / "build.json"
    if not build_path.is_file():
        return []
    build = _load(build_path)
    return [set(group) for group in build.get("expected_label_aliases") or []]


def _is_declared_alias(node: str, alias_sets: list[set[str]]) -> bool:
    if not alias_sets:
        return False
    labels = set(node.split("|"))
    return any(labels.issubset(group) for group in alias_sets)


def _all_multi_label_nodes(spot_dir: Path, *, missing_ok: bool = True) -> list[str]:
    spice = spot_dir / "pll_top.spice"
    if missing_ok and not spice.is_file():
        return []
    return sorted(set(_MULTI_LABEL_NODE_RE.findall(spice.read_text())))


def declared_alias_nodes(spot_dir: Path, *, missing_ok: bool = True) -> list[str]:
    alias_sets = _expected_alias_sets(spot_dir)
    if not alias_sets:
        return []
    return [
        node
        for node in _all_multi_label_nodes(spot_dir, missing_ok=missing_ok)
        if _is_declared_alias(node, alias_sets)
    ]


def merged_nodes(spot_dir: Path, *, missing_ok: bool = True) -> list[str]:
    """Return sorted, distinct unexplained multi-label nodes from the extracted netlist.

    A tally can lack a netlist. The record requires it as evidence for
    its drawn-short claim, so it passes `missing_ok=False`.
    """
    alias_sets = _expected_alias_sets(spot_dir)
    return [
        node
        for node in _all_multi_label_nodes(spot_dir, missing_ok=missing_ok)
        if not _is_declared_alias(node, alias_sets)
    ]


def _fold_spice_lines(text: str) -> list[str]:
    folded: list[str] = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("*"):
            continue
        if line.startswith("+") and folded:
            folded[-1] = f"{folded[-1]} {line[1:].strip()}"
        else:
            folded.append(line)
    return folded


def _parse_subckt_pin_terminals(
    reference_spice_text: str,
) -> tuple[dict[str, list[str]], dict[str, dict[str, set[tuple[str, str]]]], dict[str, str]]:
    subckt_ports: dict[str, list[str]] = {}
    pin_terms: dict[str, dict[str, set[tuple[str, str]]]] = {}
    res_bulk_nets: dict[str, str] = {}
    current_name: str | None = None
    current_ports: set[str] = set()
    for line in _fold_spice_lines(reference_spice_text):
        low = line.lower()
        if low.startswith(".subckt "):
            toks = line.split()
            current_name = toks[1]
            ports = toks[2:]
            subckt_ports[current_name] = ports
            current_ports = set(ports)
            pin_terms[current_name] = {p: set() for p in ports}
            continue
        if low.startswith(".ends"):
            current_name = None
            current_ports = set()
            continue
        if current_name is None or line.startswith("."):
            continue
        toks = line.split()
        non_kv = [t for t in toks if "=" not in t]
        if len(non_kv) < 4:
            continue
        model = non_kv[-1].lower()
        nets = non_kv[1:-1]
        if "nfet" in model or "pfet" in model:
            cls = "nfet" if "nfet" in model else "pfet"
            if len(nets) >= 4:
                for term_name, net in zip(("sd", "g", "sd", "b"), nets[:4]):
                    if net in current_ports:
                        pin_terms[current_name][net].add((cls, term_name))
        elif "res_xhigh_po" in model and len(nets) >= 3:
            res_bulk_nets[non_kv[0]] = nets[2]
    return subckt_ports, pin_terms, res_bulk_nets


def _normalize_extracted_terminal(dev_class: str, term: str) -> str:
    if dev_class in ("nfet", "pfet"):
        return "sd" if term in ("d", "s") else term
    if "res" in dev_class:
        return "ab" if term in ("a", "b") else term
    if "cap" in dev_class:
        return "ab" if term in ("a", "b") else term
    return term


def _extracted_group_id(device: dict[str, Any]) -> str:
    path = device.get("instance_path") or []
    if len(path) >= 2:
        cell = str(path[1].get("cell") or "")
        return cell.split("__", 1)[0]
    if len(path) == 1:
        return str(path[0].get("cell") or "").split("__", 1)[0]
    return ""


def audit_multi_label_connectivity(
    spot_dir: Path,
    plan: dict[str, Any],
    reference_spice_text: str,
) -> dict[str, Any]:
    """Check each multi-label net's allowed (layout group, device class, terminal type).

    A standard-cell instance or a MOS array is one group. Its devices share
    allowances, so this check cannot distinguish every connection within it.
    """
    extract_path = spot_dir / "extract.json"
    extract = _load(extract_path) if extract_path.is_file() else {}
    devices = extract.get("devices") or []
    subckt_ports, subckt_pin_terms, res_bulk_nets = _parse_subckt_pin_terminals(
        reference_spice_text
    )

    block_port_to_top: dict[tuple[str, str], str] = {}
    top_labels: dict[str, set[str]] = {}
    for row in plan.get("top_wiring") or []:
        block_port_to_top[(row["block"], row["port"])] = row["net"]
        top_labels.setdefault(row["net"], set()).update({row["net"], row["port"]})

    def canonical_net(block_name: str, local_net: str) -> str:
        return block_port_to_top.get((block_name, local_net), f"{block_name}.{local_net}")

    allowed: dict[str, set[tuple[str, str, str]]] = {}
    label_sets: dict[str, set[str]] = {}
    for top_net, lbls in top_labels.items():
        label_sets.setdefault(top_net, set()).update(lbls)

    for block in plan.get("blocks") or []:
        bname = block["name"]
        for group in block.get("groups") or []:
            gid = group["id"]
            kind = group["kind"]
            if kind == "mos_array":
                flavor = group["params"]["flavor"]
                for member in group.get("members") or []:
                    for port, lnet in (member.get("ports") or {}).items():
                        cnet = canonical_net(bname, lnet)
                        term = "g" if port.endswith("_G") else "sd"
                        allowed.setdefault(cnet, set()).add((gid, flavor, term))
                        label_sets.setdefault(cnet, set()).add(lnet)
                    bulk = member.get("bulk")
                    if bulk:
                        cnet = canonical_net(bname, bulk)
                        allowed.setdefault(cnet, set()).add((gid, flavor, "b"))
                        label_sets.setdefault(cnet, set()).add(bulk)
            elif kind == "res_array":
                for member in group.get("members") or []:
                    for lnet in (member.get("ports") or {}).values():
                        cnet = canonical_net(bname, lnet)
                        allowed.setdefault(cnet, set()).add((gid, "res_xhigh_po", "ab"))
                        label_sets.setdefault(cnet, set()).add(lnet)
                    bulk_net = res_bulk_nets.get(member.get("device", ""), "GND")
                    cnet = canonical_net(bname, bulk_net)
                    allowed.setdefault(cnet, set()).add((gid, "res_xhigh_po", "w"))
                    label_sets.setdefault(cnet, set()).add(bulk_net)
            elif kind == "mim_cap":
                for member in group.get("members") or []:
                    for lnet in (member.get("ports") or {}).values():
                        cnet = canonical_net(bname, lnet)
                        allowed.setdefault(cnet, set()).add(
                            (gid, "sky130_fd_pr__model__cap_mim", "ab")
                        )
                        label_sets.setdefault(cnet, set()).add(lnet)
            elif kind == "stdcell":
                cell = group["params"]["cell"]
                ports = subckt_ports.get(cell) or []
                pin_map = subckt_pin_terms.get(cell) or {}
                for member in group.get("members") or []:
                    for port, lnet in zip(ports, member.get("nets") or []):
                        cnet = canonical_net(bname, lnet)
                        label_sets.setdefault(cnet, set()).update({lnet, port})
                        for cls, term in pin_map.get(port, ()):
                            allowed.setdefault(cnet, set()).add((gid, cls, term))

    multi_nodes: set[str] = set()
    for dev in devices:
        for net_name in (dev.get("nets") or {}).values():
            if "|" in net_name:
                multi_nodes.add(net_name)

    findings: list[dict[str, Any]] = []
    node_to_canonical: dict[str, str] = {}
    for node in sorted(multi_nodes):
        lbls = set(node.split("|"))
        matches = [cnet for cnet, s in label_sets.items() if lbls.issubset(s)]
        if len(matches) != 1:
            findings.append(
                {
                    "node": node,
                    "reason": "no unique schematic net owns these labels",
                    "candidates": sorted(matches),
                }
            )
            continue
        node_to_canonical[node] = matches[0]

    for dev in devices:
        dev_class = dev.get("class", "")
        gid = _extracted_group_id(dev)
        for term, net_name in (dev.get("nets") or {}).items():
            cnet = node_to_canonical.get(net_name)
            if cnet is None:
                continue
            norm_term = _normalize_extracted_terminal(dev_class, term)
            if (gid, dev_class, norm_term) not in allowed.get(cnet, ()):
                findings.append(
                    {
                        "node": net_name,
                        "canonical_net": cnet,
                        "group": gid,
                        "class": dev_class,
                        "terminal": term,
                        "device": dev.get("name"),
                        "reason": "unexpected device terminal on multi-label node",
                    }
                )

    return {
        "passed": not findings,
        "audited_nodes": len(multi_nodes),
        "findings": findings,
    }


def tally_row(
    run_dir: Path,
    record_id: str,
    label: str,
    levers: list[str],
) -> dict[str, Any]:
    """One measurement row, derived entirely from `run_dir`'s evidence."""
    spot_dir = run_dir / "route-spot-check"
    stats = route_stats(spot_dir)
    drc = _load(spot_dir / "drc.json")
    lvs_path = spot_dir / "lvs.json"
    lvs = _load(lvs_path) if lvs_path.is_file() else {}
    build_path = spot_dir / "build.json"
    build = _load(build_path) if build_path.is_file() else {}
    levers_block = build.get("routing_levers") or {}
    supplies = levers_block.get("supply_nets") or ["VDD", "GND"]
    return {
        "record_id": record_id,
        "label": label,
        "levers": list(levers),
        "legs_total": stats["legs"],
        "legs_drawn": stats["drawn_legs"],
        "nets_routed": stats["status"].get("routed", 0),
        "nets_partial": stats["status"].get("partial", 0),
        "nets_unrouted": stats["status"].get("unrouted", 0),
        "declined_reasons": {
            REASON_SHORT_LABELS.get(reason, reason): count
            for reason, count in stats["reasons"].most_common()
        },
        # Historical key for the count of unexplained multi-label nodes.
        "shorted_nodes": len(merged_nodes(spot_dir)),
        "routed_drc_violations": drc.get("violation_count", 0),
        "lvs_status": lvs.get("status"),
        "lvs_mismatches": lvs.get("mismatch_count"),
        "lvs_top_categories": dict(
            Counter(lvs.get("category_counts", {})).most_common(3)
        ),
        "supply_status": _supply_status(spot_dir, supplies),
        "evidence_sha256": _evidence_map(run_dir),
    }


def _parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("row", "merge"):
        p = sub.add_parser(name)
        p.add_argument("--run-dir", required=True, type=Path)
        p.add_argument("--record-id", required=True)
        p.add_argument("--label", default="")
        p.add_argument("--levers", default="", help="comma-separated lever names")
    sub.choices["merge"].add_argument(
        "--prior", required=True, type=Path, help="rows JSON from earlier runs"
    )
    return ap.parse_args()


def _expand_levers(spec: str) -> list[str]:
    """Expand a lever spec ("all"/"none"/csv) to canonical names, sorted.

    Shares `pll_layout.parse_route_levers` so the tally row, the flow and
    the generator can never disagree about what a spec spells.
    """
    from pll_layout import parse_route_levers

    return sorted(parse_route_levers(spec))


def main() -> int:
    args = _parse_args()
    levers = _expand_levers(args.levers)
    row = tally_row(args.run_dir, args.record_id, args.label, levers)
    if args.cmd == "row":
        print(json.dumps(row, indent=2) + "\n")
        return 0
    prior = _load(args.prior)
    if not isinstance(prior, list):
        raise SystemExit(f"--prior must be a JSON array of rows: {args.prior}")
    print(json.dumps(prior + [row], indent=2) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
