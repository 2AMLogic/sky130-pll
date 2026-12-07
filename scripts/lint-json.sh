#!/usr/bin/env bash
# Parse-check every tracked `.json` file under the four repo-owned data roots:
# sim, layout, measurements, signoff.
#
# The coverage set is discovered from `git ls-files`, not enumerated here, so a
# JSON file added under the roots is checked by construction. It replaces the
# inline `find | xargs json.tool` pipeline in package.json's `lint` target,
# which could pass vacuously: an empty discovered list -- or a `find` that
# failed on a missing root, its non-zero status swallowed on the left-hand
# side of the pipe -- left the pipeline exiting 0 without parsing anything
# (#482).
#
# The roots are an include filter by construction: a repo-wide
# `git ls-files -- '*.json'` would also reach vendored installer trees
# (`.loom/`, `.claude/`, `.agents/`) this repository does not own, so this
# driver never widens past the four roots. The rest of the mechanism (option
# parsing, git-repo guard, discovery, the empty-set guard, skip handling,
# summary) lives in scripts/lint_common.sh, shared with the other lint
# drivers; this wrapper supplies only the glob, the check and the message
# wording.
#
# One process for the whole set (#694). The per-file loop this driver used --
# `python3 -m json.tool` once per file -- spent ~24 s per CI run on this repo's
# 889 files (the #694 audit), nearly all of it interpreter start-up. The batch
# hook below hands the whole coverage set to a single `python3 -I` process
# instead: it reads
# NUL-separated (relative, absolute) path pairs on stdin -- raw bytes, so a
# path in any encoding survives the round trip -- parses each file with
# `json.load`, the same decode `json.tool` performs before it pretty-prints,
# and writes back the relative path of every file that failed to parse. The
# contract is unchanged: every failing file is still named, and a checker that
# cannot run at all is exit 2, never a pass.
#
# Usage:
#   bash scripts/lint-json.sh            check every discovered file
#   bash scripts/lint-json.sh --list     print the coverage set only
#
# Runs from any directory: the repo root is derived from this script's own
# location, not from the caller's cwd.
#
# Output goes to /dev/null; the check is pass/fail per file, not a formatter.
#
# Exit codes: 0 every file parsed; 1 at least one malformed file;
# 2 usage error or a discovery failure (not a git repo, empty coverage set,
# the batch checker unable to run).
LINT_TOOL=lint-json
LINT_GLOB='*.json'
LINT_FILTER=roots
LINT_ROOTS=("sim/" "layout/" "measurements/" "signoff/")
LINT_NOUN_PLURAL='JSON files'
LINT_UNIT='file(s)'
LINT_CHECKER='json.load'
LINT_ACTION='json.load every tracked JSON file under sim, layout,
               measurements, signoff'

# The batch checker. Exit 0: ran to completion, every file parsed. Exit 3: ran
# to completion, stdout carries the NUL-terminated relative paths that failed.
# Any other status (an uncaught exception, no python3 on PATH) means it did not
# run to completion, and the caller refuses to certify the set.
LINT_JSON_BATCH=$(cat <<'PY'
import json
import sys


def main():
    # printf '%s\0' writes pairs (relative, absolute); the trailing empty
    # item after the last NUL, and an empty pair from an empty set, drop out.
    items = sys.stdin.buffer.read().split(b"\0")
    failed = []
    for rel, path in zip(items[0::2], items[1::2]):
        if not rel:
            continue
        try:
            with open(path, "rb") as fp:
                json.load(fp)
        except (OSError, ValueError, RecursionError):
            failed.append(rel)
    if failed:
        sys.stdout.buffer.write(b"".join(path + b"\0" for path in failed))
        return 3
    return 0


sys.exit(main())
PY
)

lint_check_batch() {
  local out rc path
  out="$(mktemp)" || return 1
  python3 -I -c "$LINT_JSON_BATCH" > "$out"; rc=$?
  case "$rc" in
    0 | 3) ;;
    *)
      echo "$LINT_TOOL: the batch checker exited $rc -- the coverage set is not certified" >&2
      rm -f "$out"
      return 1
      ;;
  esac
  while IFS= read -r -d '' path; do failed+=("$path"); done < "$out"
  rm -f "$out"
  return 0
}

. "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/lint_common.sh"
