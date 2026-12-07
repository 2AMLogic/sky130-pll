#!/usr/bin/env bash
# Render this block's T1 tier verdict with `klt signoff --manifest`, and
# either write it to signoff/tier-report.json or verify the committed copy
# still matches.
#
#   bash signoff/run-signoff.sh           # regenerate signoff/tier-report.json
#   bash signoff/run-signoff.sh --check   # fail if the committed report is stale
#
# Both modes run the three guards in "Three guards this repo adds" below
# first, so a manifest edit that would have rendered a row green against
# evidence that contradicts it fails here rather than in review.
#
# The --check mode is what CI runs. It is the whole point of committing the
# report: a manifest that cites an evidence artifact which has since changed
# (a re-run DRC, an edited netlist, a moved file) re-renders differently, and
# the diff fails the build instead of the verdict quietly rotting.
#
# Run from anywhere; paths below are resolved against the repo root, and `klt`
# is invoked *from* the repo root so that relative evidence paths inside the
# manifest mean the same thing here, in CI, and on a reviewer's machine.
#
# Structure ported from the sibling canary 2AMLogic/gf180-pll
# (signoff/run-signoff.sh at commit d85287d8, 2026-09-20), per CLAUDE.md's
# "copy the proven patterns rather than reinventing" rule. Two deliberate
# differences from that source, both explained in signoff/README.md:
#   * no `--tiers-doc` override -- the pinned klt release below already
#     bundles the eleven-item checklist, so nothing needs vendoring here;
#   * the superseded-record guard below, which gf180-pll has no equivalent
#     of because it cites no evidence at all.
#
# Exit codes:
#   0  the report was written (default mode), or matches (--check)
#   1  the committed report is stale (--check), a cited artifact's live
#      bytes do not match its pinned content_hash, the manifest cites a
#      superseded evidence record, the manifest cites a `klt yield` report
#      whose own statistics do not support the row it would grade, or the
#      manifest/doc is bad
#   2  `klt` is not installed

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
MANIFEST="signoff/block-manifest.json"
REPORT="signoff/tier-report.json"

# The klt release this repo grades against. It is the one statement of the
# grader pin: CI's `checks` job and scripts/audit-headless.sh's own
# KLT_VERSION are kept equal to it (CI reads this line; the audit wrapper's
# test reads its own), and signoff/tests/ read it rather than restate it. A
# different version may parse a different checklist revision or render a
# different report shape, which shows up as a confusing `--check` diff rather
# than an obvious version mismatch -- hence the warning below.
KLT_PIN="0.10.0"

mode="write"
case "${1-}" in
  "") ;;
  --check) mode="check" ;;
  -h | --help)
    sed -n '2,31p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'
    exit 0
    ;;
  *)
    echo "error: unknown argument '$1' (expected --check or nothing)" >&2
    exit 1
    ;;
esac

cd "$REPO_ROOT"

if ! command -v klt >/dev/null 2>&1; then
  echo "error: klt not found on PATH -- install it with:" >&2
  echo "         pip install 'klayout-tools==${KLT_PIN}'" >&2
  echo "       (https://github.com/2AMLogic/klayout-tools)" >&2
  exit 2
fi

klt_version="$(klt --version 2>&1 || true)"
echo "klt: $(command -v klt) (${klt_version})" >&2
case "$klt_version" in
  *"$KLT_PIN"*) ;;
  *)
    echo "warning: this repo's committed report was rendered by klt ${KLT_PIN}." >&2
    echo "         A diff below may be version drift, not evidence drift." >&2
    ;;
esac

# Three guards `klt signoff` does not apply for us, run before the render.
#
# 1. Artifact re-hash. `klt signoff` re-hashes a cited envelope's input
#    artifact when it can find it, and discloses the answer as the citation's
#    `input_verified`. Up to klt 0.8.0 it could not find this repo's layout
#    artifact: the layout flow's envelopes record the *absolute* path of the
#    machine that produced them, and the grader resolved a path against the
#    evidence file's own directory only when that path was *relative* -- so
#    `input_verified` was `null` and the pinned hash was compared to another
#    claim, never to a file. An edit to the committed artifact would then be
#    invisible: the envelope still claims the old hash, the pin still matches
#    it, the row stays green. klt 0.10.0 ships the fix (klayout-tools#2771,
#    closing #2340): the grader now also tries the basename beside the
#    envelope, the same resolution this guard always made, and reports
#    `input_verified: true` for item 3. The guard stays as defence in depth,
#    and because it fails where the grader only discloses. It resolves the
#    artifact by basename beside the envelope, in its own append-only record
#    directory, and re-hashes it for real.
#
#    Which key names that artifact depends on the verb: `klt drc`/`lvs`/`erc`
#    envelopes name it `file`, while a `klt yield` report names its sample-set
#    document `samples`. Both are read here, so a yield citation's pin is
#    re-hashed rather than skipped with a "names no input artifact" warning.
#
#    A `"kind": "generic"` envelope (T1 item 8's only accepted kind) names
#    its input in one of two shapes, and both are verified here from the live
#    bytes:
#
#    * one artifact in `provenance.input.path` -- a bare repo-relative string,
#      or `{"path": <repo-relative>, "scope": "repo"}`, the opt-in field
#      klayout-tools#2403 added. Item 8's hand-written envelope and the
#      tool-attested item 9 and item 10 envelopes (each pins its inventory)
#      use this shape; its artifact is not beside the envelope -- this repo's
#      characterization report lives at `measurements/report.md` -- so the
#      guard re-hashes the named path from the repo root.
#    * a set in `provenance.input.paths` (klt >= 0.9.0, klayout-tools#4764):
#      one `{"path": ..., "content_hash": ...}` member per inventoried file
#      plus the inventory itself, and `provenance.input.content_hash` is the
#      combined digest of the set. `klt signoff --attest 1` emits it, so a
#      source or netlist edit fails the manifest row on its own. A present
#      `paths` is the binding and never falls back to the singular form.
#
#    In either shape the envelope's own `provenance.input.content_hash` must
#    equal the manifest's pin, so the envelope and the manifest cannot
#    disagree about which bytes were cited. For a set, every member must
#    moreover be a canonical repo-relative path that resolves inside the
#    checkout, must re-hash to its recorded hash, and the recorded member
#    hashes must combine to the recorded digest. A generic envelope that
#    names neither shape, names an invalid or escaping path, names a file
#    that is gone, or disagrees with the pin fails here rather than warning.
#
# 2. Superseded record.
#
# A pinned `content_hash` catches an evidence artifact that CHANGED. It cannot
# catch an evidence artifact that was SUPERSEDED: `layout/` records are
# append-only, so a fresh flow run mints a new `reports/<record-id>/` directory
# and leaves the cited one byte-identical forever. The manifest would keep
# citing a report that is no longer this block's latest, the hash would keep
# matching, and the row would stay green against stale evidence -- exactly the
# rot this directory exists to prevent, arriving by the one door the hash pin
# leaves open. T1 item 3 says "latest `klt drc` JSON report", so "latest" is
# what gets checked: every cited path under `layout/<dir>/reports/<record-id>/`
# must name the record `layout/<dir>/reports/LATEST` points at.
#
# 3. A cited `klt yield` report must be well-formed and must declare a
#    negative control.
#
# History. Up to `klt` 0.6.0 the grader scored a yield citation on the report's
# `status` alone, and `status` is `"reported"` -- graded as passing -- for any
# measurement that declares no `target_yield`, i.e. one that *can never fail*.
# Neither the report's `sample_size.verdict` nor its missing-negative-control
# warning was consulted (klayout-tools#2467), so a report saying in its own body
# "this estimate is unsized" and "nothing here demonstrates these statistics can
# detect a degraded design" still rendered T1 item 6 `met` -- the false pass
# issue #182 exists to keep out of this manifest. This guard refused all of it.
#
# Today (`klt` 0.7.0, which carries #2467/PR #2480). The grader now reads the
# campaign's self-report. Measured against the 0.7.0 release (see
# signoff/README.md case 4b and signoff/tests/test_yield_citation_guard.py):
#
#   sample_size.verdict   negative_control      item 6 renders
#   -------------------   -------------------   --------------------------------
#   insufficient          any                   unmet / undersized_sample
#   sufficient            verdict not_detected  unmet / negative_control_not_detected
#   sufficient            verdict detected      met
#   sufficient            none declared         met, negative_control "not_declared"
#
# So the first two refusals this guard used to make are now the grader's to
# make, and an honest "evidence exists and is undersized" or "the control did
# not fire" is allowed to render as an `unmet` row instead of being blocked here.
# Two things the grader does NOT do remain this guard's:
#
#   * a campaign that declares NO negative control still renders `met` (the
#     grader leaves whether that is acceptable "the claimant's call"). Item 6's
#     checklist text asks for a deterministic negative control, and this repo's
#     call is that an undeclared one is not acceptable: every measurement must
#     declare a `negative_control` block, else the citation is refused;
#   * a report whose `sample_size` is absent or whose `verdict` is not one of
#     the verb's two values (`sufficient`, `insufficient`) is malformed, and
#     0.7.0 grades it `met` with `sample_size: null` rather than failing it.
#     Malformed self-report is refused here, not passed through to the grader.
#
# What this guard no longer checks, deliberately: that the verdicts are
# `sufficient`/`detected`. Those are graded by `klt signoff` itself, and
# duplicating them would only stop the tool from saying "evidence exists and is
# undersized" (issue #200). The `negative_control.verdict` of a *declared*
# control is likewise the grader's to judge. Note that a control over a
# zero-yield campaign cannot reach `detected` (see
# sim/pll-lock-mc/analysis/negative-control/reachability.md); the grader now
# reports that as `unmet` rather than this guard refusing it.

# The three guards above, as an importable module (signoff/manifest_guards.py),
# so they are byte-compiled by `npm run test:compile`, unit-tested under
# signoff/tests/, and share their path parsing with
# signoff/readme-manifest-consistency.py. A guard failure exits 1 and stops
# this script here (set -e), before `klt signoff` is invoked.
python3 "$REPO_ROOT/signoff/manifest_guards.py" --repo-root "$REPO_ROOT" "$MANIFEST"

# `klt signoff --manifest` exits 3 when the block is not yet T1 -- which is
# the expected, honest state of this block today (see signoff/README.md). Only
# 0 (T1 reached) and 3 (not yet T1) are verdicts; anything else is a tool or
# input error and must not be written out as if it were a report.
tmp="$(mktemp)"
trap 'rm -f "$tmp"' EXIT
status=0
klt signoff \
  --manifest "$MANIFEST" \
  --format json >"$tmp" || status=$?

case "$status" in
  0 | 3) ;;
  *)
    echo "error: klt signoff exited $status -- not a tier verdict" >&2
    cat "$tmp" >&2
    exit 1
    ;;
esac

if [ "$mode" = "check" ]; then
  # Re-attest items 1, 9 and 10 (issue #329): each committed envelope under
  # signoff/evidence/attest-*.json is rebuilt from its inventory by
  # `klt signoff --attest N --inventory F --check ENVELOPE`, which fails when an
  # inventoried file, a freshness command, the cold start or a pin has drifted.
  # Skipped when the repo carries no inventories (scratch repos in the tests).
  if [ -d signoff/inventory ]; then
    for inv in signoff/inventory/item*.json; do
      [ -e "$inv" ] || continue
      name="$(basename "$inv" .json)"
      item="${name#item}"
      item="${item%%-*}"
      if ! klt signoff --attest "$item" --inventory "$inv" \
        --check "signoff/evidence/attest-${name}.json" >&2; then
        echo "error: item $item attestation (${name}) is stale or failing -- re-attest with:" >&2
        echo "         klt signoff --attest $item --inventory $inv -o signoff/evidence/attest-${name}.json" >&2
        echo "       then re-pin its inventory hash in $MANIFEST and re-render." >&2
        exit 1
      fi
    done
  fi
  if ! diff -u "$REPORT" "$tmp"; then
    echo >&2
    echo "error: $REPORT is stale -- re-render it with:" >&2
    echo "         bash signoff/run-signoff.sh" >&2
    echo "       and read signoff/README.md before updating any claim it backs." >&2
    exit 1
  fi
  echo "$REPORT is current." >&2
  exit 0
fi

cp "$tmp" "$REPORT"
echo "wrote $REPORT" >&2
