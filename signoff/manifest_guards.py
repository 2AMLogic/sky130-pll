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
     which the pinned grader cannot find (layout envelopes) or did not
     re-hash (generic envelopes).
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


def provenance_input_path(envelope):
    """The string a generic envelope names in ``provenance.input.path`` --
    a bare string, or the ``path`` of a ``{"path": ..., "scope": "repo"}``
    object (the opt-in field klayout-tools#2403 added) -- or ``None`` when it
    names none."""
    input_block = _provenance_input(envelope)
    named = input_block.get("path") if isinstance(input_block, dict) else None
    if isinstance(named, dict) and named.get("scope") == "repo":
        named = named.get("path")
    return named if isinstance(named, str) and named else None


def generic_input_path(envelope):
    """The repo-relative artifact a generic envelope names in
    ``provenance.input.path``, or ``None`` when it names none -- or names one
    that is not a canonical repo-relative path (``is_repo_relative``)."""
    named = provenance_input_path(envelope)
    return named if named is not None and is_repo_relative(named) else None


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


def check_artifact_hashes(repo_root, cited):
    """Guard 1: re-hash the artifact each cited envelope names.

    `cited` is what `iter_cited_evidence` yields. A `klt drc`/`lvs`/`erc`
    envelope names its artifact `file` and a `klt yield` report names its
    sample-set document `samples`; either is resolved by basename beside the
    envelope, in its own append-only record directory, because the envelope
    records the absolute path of the machine that produced it. A `"kind":
    "generic"` envelope names its artifact in `provenance.input.path`, which
    is re-hashed at that repo-relative path; at the pinned klt nothing else
    re-hashes it, so every way that could go unchecked fails here rather
    than warning.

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
            named = provenance_input_path(envelope)
            if named is None:
                mismatched.append(
                    f"item {item}: {path} is a generic envelope that names no "
                    "repo-relative provenance.input.path artifact -- its pinned "
                    "content_hash cannot be re-hashed, and klt signoff at the "
                    "pinned version never re-hashes it either"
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
            "describes the new bytes (signoff/README.md).",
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
