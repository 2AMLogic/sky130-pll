#!/usr/bin/env python3
"""
The three guards signoff/run-signoff.sh runs before `klt signoff --manifest`.

What each guard is for -- the grader gaps it closes, the upstream issues that
retire it -- is written up in run-signoff.sh's header comment and in
signoff/README.md ("Three guards this repo adds"). This module is their
importable body, so the guards are byte-compiled by `npm run test:compile`
and unit-tested in signoff/tests/test_manifest_guards.py; it is a module
rather than a heredoc so readme-manifest-consistency.py can share the
manifest-evidence and generic-envelope path parsing.

Stdlib only, like the rest of signoff/. Nothing here needs `klt`.

  1. check_artifact_hashes -- re-hash the artifact each cited envelope names,
     which the pinned grader could not find (layout envelopes, up to 0.8.0)
     or did not re-hash (generic envelopes). A generic envelope names one
     artifact (``provenance.input.path``) or a set of them
     (``provenance.input.paths``); a set is verified member by member and
     against its combined digest.
  2. check_superseded_layout_records -- every cited
     `layout/<block>/reports/<record-id>/` path must be the record that
     `layout/<block>/reports/LATEST` names.
  3. check_yield_citations -- a cited `klt yield` report must carry a
     well-formed `sample_size` and declare a `negative_control` on every
     measurement.

Every path inside the manifest and the envelopes is repo-relative and is
resolved against --repo-root; diagnostics name it as written.

Exit codes:
  0  every guard passes
  1  a guard failed (the first failing guard reports; the later ones do not
     run), or the manifest is unreadable
"""

import argparse
import hashlib
import json
import pathlib
import re
import sys


def iter_cited_evidence(manifest):
    """Yield ``(item, file, content_hash)`` for every entry of the manifest's
    ``evidence`` map that names a file, in manifest order.

    An entry is either a bare path string -- which pins nothing, so its
    ``content_hash`` is ``None`` -- or ``{"file": ..., "content_hash": ...}``.
    An entry of any other shape names nothing to check and is skipped."""
    for item, entry in (manifest.get("evidence") or {}).items():
        if isinstance(entry, str):
            yield item, entry, None
        elif isinstance(entry, dict) and isinstance(entry.get("file"), str):
            yield item, entry["file"], entry.get("content_hash")


def is_repo_relative(path):
    """True when ``path`` is a canonical repo-relative file path: non-empty,
    no leading ``/``, no backslash or NUL, and no empty, ``.`` or ``..``
    segment. The canonical spelling is required because the path is joined
    to the repo root verbatim -- ``pathlib`` would fold ``.`` and ``//``
    away silently, and the diagnostic would then name a file the envelope
    never named."""
    if not isinstance(path, str) or not path:
        return False
    if path.startswith("/") or "\\" in path or "\0" in path:
        return False
    return not {"", ".", ".."} & set(path.split("/"))


def _provenance_input(envelope):
    provenance = envelope.get("provenance")
    return provenance.get("input") if isinstance(provenance, dict) else None


def _repo_path_string(named):
    """The path string a ``path`` value names -- a bare string, or the
    ``path`` of a ``{"path": ..., "scope": "repo"}`` object (the opt-in
    field klayout-tools#2403 added) -- or ``None`` when it names none."""
    if isinstance(named, dict) and named.get("scope") == "repo":
        named = named.get("path")
    return named if isinstance(named, str) and named else None


def provenance_input_path(envelope):
    """The string a generic envelope names in ``provenance.input.path``, or
    ``None`` when it names none. A ``provenance.input.paths`` set is a
    separate binding and is read by `provenance_input_paths`."""
    input_block = _provenance_input(envelope)
    return _repo_path_string(input_block.get("path") if isinstance(input_block, dict) else None)


def declares_input_paths(envelope):
    """True when the envelope carries a ``provenance.input.paths`` key at
    all, even an empty or malformed one. The grader treats a present set as
    the binding that never falls back to ``path``; the guard must read the
    same key, or a malformed set would slip through as "names no path"."""
    input_block = _provenance_input(envelope)
    return isinstance(input_block, dict) and "paths" in input_block


def provenance_input_paths(envelope):
    """The raw ``provenance.input.paths`` value a generic envelope declares
    (``None`` when the key is absent), unvalidated -- `generic_input_members`
    validates it."""
    input_block = _provenance_input(envelope)
    return input_block.get("paths") if isinstance(input_block, dict) else None


def generic_input_path(envelope):
    """The repo-relative artifact a generic envelope names in
    ``provenance.input.path``, or ``None`` when it names none -- or names one
    that is not a canonical repo-relative path (``is_repo_relative``)."""
    named = provenance_input_path(envelope)
    return named if named is not None and is_repo_relative(named) else None


_SHA256_TAG_RE = re.compile(r"^sha256:[0-9a-f]{64}$")


def generic_input_members(envelope):
    """The members of a generic envelope's ``provenance.input.paths`` set, as
    ``(path, recorded content_hash)`` in envelope order.

    Raises ``ValueError`` naming the fault when the set is not a non-empty
    list of objects, each naming one path (spelled exactly as the singular
    ``path`` is: a bare string or a ``{"path": ..., "scope": "repo"}``
    object) with a ``sha256:`` digest, or when two members name the same
    path. Those are the grader's own ``unanchored_evidence`` rules, restated
    so the guard refuses what it would refuse. Whether each path is
    repo-relative is checked separately, so an invalid one can be reported
    by name."""
    raw = provenance_input_paths(envelope)
    if not isinstance(raw, list) or not raw:
        raise ValueError("is not a non-empty list")
    members = []
    for index, member in enumerate(raw):
        if not isinstance(member, dict):
            raise ValueError(f"member {index} is not an object")
        named = _repo_path_string(member.get("path"))
        if named is None:
            raise ValueError(f"member {index} names no path")
        recorded = member.get("content_hash")
        if not isinstance(recorded, str) or not _SHA256_TAG_RE.match(recorded):
            raise ValueError(f"member '{named}' records no sha256 content_hash")
        members.append((named, recorded))
    paths = [named for named, _ in members]
    repeated = sorted({named for named in paths if paths.count(named) > 1})
    if repeated:
        raise ValueError("names the same path more than once: " + ", ".join(repeated))
    return members


def input_set_digest(members):
    """The combined digest `klt signoff` records in
    ``provenance.input.content_hash`` for a set of local-path members: the
    sha256 of the lines ``<hex>  <path>\\n``, one per member -- ``<hex>`` the
    member's hash without its ``sha256:`` prefix, ``<path>`` the path as the
    envelope names it -- sorted bytewise by path, so member order does not
    matter. This is ``klayout_tools.signoff.input_set_digest`` restated in
    stdlib so the guard needs no `klt`."""
    ordered = sorted(members, key=lambda member: member[0].encode("utf-8"))
    body = "".join(f"{recorded.removeprefix('sha256:')}  {named}\n" for named, recorded in ordered)
    return _sha256_tag(body.encode("utf-8"))


def _resolves_inside_checkout(repo_root, artifact):
    """True when ``artifact`` either does not exist (its absence is the
    re-hash's finding, not an escape) or resolves -- symlinks followed --
    to a location inside ``repo_root``. `is_repo_relative` already refuses
    every ``..`` and absolute spelling; this closes the one door it leaves,
    a symlink inside the tree that points outside the checkout."""
    try:
        resolved = (repo_root / artifact).resolve(strict=True)
    except OSError:
        return True
    root = repo_root.resolve()
    return resolved == root or root in resolved.parents


def _sha256_tag(data):
    return "sha256:" + hashlib.sha256(data).hexdigest()


def _rehash(repo_root, item, envelope_file, artifact, pinned, mismatched):
    """Append a diagnostic to ``mismatched`` unless ``artifact`` exists under
    ``repo_root`` and hashes to ``pinned``."""
    if not (repo_root / artifact).is_file():
        mismatched.append(
            f"item {item}: {artifact} is missing -- {envelope_file}'s pinned "
            "content_hash cannot be re-verified because the cited artifact is "
            "gone, not merely changed"
        )
        return
    actual = _sha256_tag((repo_root / artifact).read_bytes())
    if actual != pinned:
        mismatched.append(
            f"item {item}: {artifact} hashes to {actual}, but the manifest pins {pinned}"
        )


def _check_generic_path_set(repo_root, item, envelope_file, envelope, pinned, mismatched):
    """Guard 1, generic branch, set binding: verify a ``provenance.input.paths``
    set -- what ``klt signoff --attest 1`` emits since klt 0.9.0 -- from the
    live bytes. The findings, in the order they short-circuit:

    * the set is malformed (`generic_input_members`), or a member is not a
      canonical repo-relative path or resolves outside the checkout;
    * the envelope's combined ``provenance.input.content_hash`` is not the
      manifest's pin;
    * the recorded member hashes do not combine to the recorded digest (a
      member hash rewritten without the digest);
    * a member is gone, or no longer hashes to its recorded hash."""
    try:
        members = generic_input_members(envelope)
    except ValueError as exc:
        mismatched.append(
            f"item {item}: {envelope_file} declares provenance.input.paths that {exc} -- "
            "a present path set is the binding and never falls back to "
            "provenance.input.path"
        )
        return
    outside = [
        named
        for named, _ in members
        if not is_repo_relative(named)
        or not _resolves_inside_checkout(repo_root, pathlib.Path(named))
    ]
    if outside:
        mismatched.append(
            f"item {item}: {envelope_file} names provenance.input.paths members that are "
            "not repo-relative paths inside this repository: "
            + ", ".join(f"'{named}'" for named in outside)
        )
        return
    claimed = _provenance_input(envelope).get("content_hash")
    if claimed != pinned:
        mismatched.append(
            f"item {item}: {envelope_file} claims provenance.input.content_hash "
            f"{claimed}, but the manifest pins {pinned}"
        )
        return
    derived = input_set_digest(members)
    if derived != claimed:
        mismatched.append(
            f"item {item}: {envelope_file}'s provenance.input.paths member hashes combine "
            f"to {derived}, but it claims provenance.input.content_hash {claimed}"
        )
    for named, recorded in members:
        if not (repo_root / named).is_file():
            mismatched.append(
                f"item {item}: {named} is missing -- {envelope_file}'s "
                "provenance.input.paths records it as a member, and its content_hash "
                "cannot be re-verified because the cited artifact is gone, not merely changed"
            )
            continue
        actual = _sha256_tag((repo_root / named).read_bytes())
        if actual != recorded:
            mismatched.append(
                f"item {item}: {named} hashes to {actual}, but {envelope_file}'s "
                f"provenance.input.paths records {recorded}"
            )


def check_artifact_hashes(repo_root, cited):
    """Guard 1: re-hash the artifact each cited envelope names.

    `cited` is what `iter_cited_evidence` yields. A `klt drc`/`lvs`/`erc`
    envelope names its artifact `file` and a `klt yield` report names its
    sample-set document `samples`; either is resolved by basename beside the
    envelope, in its own append-only record directory, because the envelope
    records the absolute path of the machine that produced it. A `"kind":
    "generic"` envelope names its input in one of two shapes, both
    re-hashed from the live bytes: a single artifact in
    `provenance.input.path`, or a set in `provenance.input.paths` whose
    members are each re-hashed and checked against the combined digest
    (`_check_generic_path_set`). Every way that could go unchecked fails
    here rather than warning.

    Returns ``(diagnostics, envelopes)``, where ``envelopes`` maps each item
    whose envelope parsed to ``(file, envelope)`` -- the input guard 3 needs,
    so no envelope is parsed twice."""
    mismatched = []
    envelopes = {}
    for item, path, pinned in cited:
        if pinned is None:
            mismatched.append(
                f"item {item}: {path} pins no content_hash -- freshness is unverifiable"
            )
            continue
        envelope_path = pathlib.Path(path)
        try:
            envelope = json.loads((repo_root / path).read_text())
        except (OSError, ValueError) as exc:
            mismatched.append(f"item {item}: {path} is unreadable ({exc})")
            continue
        envelopes[item] = (path, envelope)
        if envelope.get("kind") == "generic":
            if declares_input_paths(envelope):
                _check_generic_path_set(repo_root, item, path, envelope, pinned, mismatched)
                continue
            named = provenance_input_path(envelope)
            if named is None:
                mismatched.append(
                    f"item {item}: {path} is a generic envelope that names no "
                    "repo-relative provenance.input.path artifact and no "
                    "provenance.input.paths set -- its pinned content_hash is "
                    "compared with nothing, here or by the grader"
                )
                continue
            if not is_repo_relative(named):
                mismatched.append(
                    f"item {item}: {path} names provenance.input.path '{named}', "
                    "which is not a repo-relative path inside this repository"
                )
                continue
            claimed = _provenance_input(envelope).get("content_hash")
            if claimed != pinned:
                mismatched.append(
                    f"item {item}: {path} claims provenance.input.content_hash "
                    f"{claimed}, but the manifest pins {pinned}"
                )
                continue
            _rehash(repo_root, item, path, pathlib.Path(named), pinned, mismatched)
            continue
        named = envelope.get("file")
        if not isinstance(named, str) or not named:
            named = envelope.get("samples")
        if not isinstance(named, str) or not named:
            print(
                f"warning: item {item}: {path} names no input artifact -- "
                "its pinned content_hash could not be re-hashed",
                file=sys.stderr,
            )
            continue
        artifact = envelope_path.parent / pathlib.PurePosixPath(named.replace("\\", "/")).name
        _rehash(repo_root, item, path, artifact, pinned, mismatched)
    return mismatched, envelopes


LAYOUT_RECORD_RE = re.compile(r"^(layout/[^/]+/reports)/([^/]+)/")


def check_superseded_layout_records(repo_root, cited):
    """Guard 2: every cited `layout/<block>/reports/<record-id>/` path must
    name the record `layout/<block>/reports/LATEST` points at.

    A pinned `content_hash` catches an artifact that CHANGED, not one that
    was SUPERSEDED: `layout/` records are append-only, so a fresh flow run
    mints a new `reports/<record-id>/` and leaves the cited one
    byte-identical forever. A cited path that does not match the record
    layout is skipped rather than rejected."""
    stale = []
    for item, path, _pinned in cited:
        match = LAYOUT_RECORD_RE.match(path)
        if not match:
            continue
        reports_dir, record_id = match.group(1), match.group(2)
        latest_file = pathlib.Path(reports_dir) / "LATEST"
        if not (repo_root / latest_file).is_file():
            stale.append(f"item {item}: {path} -- {latest_file} does not exist")
            continue
        latest = (repo_root / latest_file).read_text().strip()
        if latest != record_id:
            stale.append(
                f"item {item}: cites record {record_id}, but {latest_file} names {latest}"
            )
    return stale


def yield_measurements(envelope):
    """The measurements of a `klt yield` report, or None if not one.

    A yield report is identified by shape rather than by a `command` field,
    which `klt yield`'s JSON does not carry at this version: its measurements
    each own a `sample_size` verdict block (or a `yield` / `negative_control`
    block, so a report with the sizing block stripped is still recognised and
    refused as malformed), which no other envelope this repo cites produces.
    """
    measurements = envelope.get("measurements")
    if not isinstance(measurements, list) or not measurements:
        return None
    if not all(isinstance(m, dict) for m in measurements):
        return None
    markers = ("sample_size", "negative_control", "yield")
    if not any(key in m for m in measurements for key in markers):
        return None
    return measurements


def check_yield_citations(envelopes):
    """Guard 3: a cited `klt yield` report must be well-formed and must
    declare a negative control on every measurement.

    `envelopes` is what `check_artifact_hashes` returns. Sizing, and whether
    a declared control fired, are graded by `klt signoff` (>= 0.7.0), not
    here; what the grader still passes through as `met` is refused: a
    `sample_size` that is absent or whose `verdict` is not one of the verb's
    two values, and a measurement with no `negative_control` block."""
    unsupported = []
    for item, (path, envelope) in envelopes.items():
        measurements = yield_measurements(envelope)
        if measurements is None:
            continue
        for index, measurement in enumerate(measurements):
            name = measurement.get("name") or f"#{index}"
            sample_size = measurement.get("sample_size")
            verdict = sample_size.get("verdict") if isinstance(sample_size, dict) else None
            if verdict not in ("sufficient", "insufficient"):
                unsupported.append(
                    f"item {item}: {path}: measurement '{name}': sample_size.verdict is "
                    f"{verdict!r}, not 'sufficient' or 'insufficient' -- malformed "
                    "self-report, which the grader would pass through"
                )
            control = measurement.get("negative_control")
            if not isinstance(control, dict):
                unsupported.append(
                    f"item {item}: {path}: measurement '{name}': no negative_control is "
                    "declared -- nothing demonstrates these statistics can detect a "
                    "degraded design"
                )
    return unsupported


def _report(header, lines, remediation):
    print(f"error: {header}", file=sys.stderr)
    for line in lines:
        print(f"  {line}", file=sys.stderr)
    print(f"       {remediation}", file=sys.stderr)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument(
        "--repo-root",
        type=pathlib.Path,
        default=pathlib.Path(__file__).resolve().parent.parent,
        help="repository root every manifest and envelope path is resolved against",
    )
    ap.add_argument(
        "manifest",
        nargs="?",
        default="signoff/block-manifest.json",
        help="the block manifest to check (relative paths resolve against --repo-root)",
    )
    args = ap.parse_args(argv)
    repo_root = args.repo_root
    manifest_file = pathlib.Path(args.manifest)
    if not manifest_file.is_absolute():
        manifest_file = repo_root / manifest_file
    try:
        manifest = json.loads(manifest_file.read_text())
    except (OSError, ValueError) as exc:
        print(f"error: cannot read manifest {args.manifest}: {exc}", file=sys.stderr)
        return 1

    cited = list(iter_cited_evidence(manifest))

    mismatched, envelopes = check_artifact_hashes(repo_root, cited)
    if mismatched:
        _report(
            "a cited artifact does not match its pinned content_hash:",
            mismatched,
            "The evidence moved under the claim. Re-run the flow that produces it, "
            "cite the new record, and re-render with `bash signoff/run-signoff.sh`. "
            "For a generic envelope (item 8), re-read the artifact first: re-pin it "
            "in both the envelope and the manifest only after its summary still "
            "describes the new bytes (signoff/README.md). For a tool-attested envelope "
            "(items 1, 9 and 10), re-attest it from its inventory rather than editing "
            f"it, then re-pin with `klt signoff --manifest {args.manifest} --repin`.",
        )
        return 1

    stale = check_superseded_layout_records(repo_root, cited)
    if stale:
        _report(
            "the manifest cites a superseded evidence record:",
            stale,
            "T1 item 3 asks for the LATEST report. Re-point "
            f"{args.manifest} at the current record (and re-pin its content_hash), "
            "then re-render with `bash signoff/run-signoff.sh`.",
        )
        return 1

    unsupported = check_yield_citations(envelopes)
    if unsupported:
        _report(
            "a cited klt yield report does not support the row it would grade:",
            unsupported,
            "`klt signoff` (>= 0.7.0) grades an undersized sample or a declared "
            "control that did not fire as `unmet`, but still renders a campaign that "
            "declares no negative control, or a report with a malformed sample_size, "
            "`met` -- so citing this would green item 6 over an artifact that "
            "contradicts it. Declare a negative_control on every measurement (its "
            "verdict is graded upstream) and re-run `klt yield`, or cite nothing.",
        )
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
