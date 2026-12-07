#!/usr/bin/env bash
# CI housekeeping gate (#694): decides whether a pull request changed only
# housekeeping paths, so that the expensive steps of the `checks` job in
# .github/workflows/ci.yml can be skipped for that one run.
#
# Prints exactly one line, `heavy=true` or `heavy=false`, and exits 0. The
# workflow runs each heavy step under `if: steps.housekeeping.outputs.heavy
# != 'false'`, so the heavy steps run unless this script says `false` in so
# many words: every way the decision can fail to be made -- an event other
# than pull_request, a diff that cannot be computed, an empty diff -- lands on
# running them.
#
# Housekeeping set. A changed path is housekeeping when it is one of the two
# files, or is under one of the directories:
#
#   WORK_LOG.md   WORK_PLAN.md   work_log/   .loom/   .claude/   .agents/
#
# Only the heavy steps are gated (npm run lint, npm run test, Install klt and
# signoff/run-signoff.sh --check). The four tree-wide structural checks of
# structural checks of check:base always run, and that is what makes the set
# safe: scripts/check_artifact_manifests.py hashes every tracked blob, so a
# work_log/ file carrying stored-evidence bytes still fails the job, and
# .loom/scripts/check-xschem-embedded-quotes.sh is executed even when the diff
# changed that checker itself. Nothing else the heavy steps run reads the
# housekeeping paths: the lint drivers exclude .loom/, .claude/ and .agents/ as
# installer-owned (scripts/lint_common.sh), and the test suites refer to
# work_log/ and WORK_LOG.md in no fixture of their own.
#
# Usage:
#   bash scripts/ci-housekeeping-gate.sh [--repo DIR] [--event NAME]
#                                        [--base REV] [--head REV]
#   bash scripts/ci-housekeeping-gate.sh --paths-from FILE [--event NAME]
#
#   --repo DIR         repository to diff in (default: $GITHUB_WORKSPACE, or .)
#   --event NAME       event name (default: $GITHUB_EVENT_NAME); only
#                      pull_request can ever print heavy=false
#   --base REV         base of the diff (default: HEAD^1, the first parent of
#                      the pull_request merge commit actions/checkout emits,
#                      i.e. the base branch tip the PR was merged into)
#   --head REV         head of the diff (default: HEAD)
#   --paths-from FILE  the changed paths, NUL-separated exactly as
#                      `git diff --name-only -z` writes them, instead of a
#                      diff (fixture tests; `-` for stdin)
#
# Exit codes: 0 (always, for a decision either way); 2 usage error.
set -u

tool=ci-housekeeping-gate
usage() {
  cat <<USAGE
Usage: bash scripts/${tool}.sh [--repo DIR] [--event NAME] [--base REV] [--head REV]
       bash scripts/${tool}.sh --paths-from FILE [--event NAME]

Prints heavy=true or heavy=false: whether the expensive steps of the checks job
must run. Only a pull_request whose every changed path is housekeeping
(WORK_LOG.md, WORK_PLAN.md, work_log/, .loom/, .claude/, .agents/) prints
heavy=false; anything else, including a diff that cannot be computed, prints
heavy=true.

  --repo DIR         repository to diff in (default: \$GITHUB_WORKSPACE, or .)
  --event NAME       event name (default: \$GITHUB_EVENT_NAME)
  --base REV         base of the diff (default: HEAD^1)
  --head REV         head of the diff (default: HEAD)
  --paths-from FILE  NUL-separated changed paths instead of a diff (- for stdin)
USAGE
}

repo="${GITHUB_WORKSPACE:-.}"
event="${GITHUB_EVENT_NAME:-}"
base='HEAD^1'
head=HEAD
paths_from=''
while [ "$#" -gt 0 ]; do
  case "$1" in
    --repo)        [ "$#" -ge 2 ] || { usage >&2; exit 2; }; repo="$2"; shift 2 ;;
    --event)       [ "$#" -ge 2 ] || { usage >&2; exit 2; }; event="$2"; shift 2 ;;
    --base)        [ "$#" -ge 2 ] || { usage >&2; exit 2; }; base="$2"; shift 2 ;;
    --head)        [ "$#" -ge 2 ] || { usage >&2; exit 2; }; head="$2"; shift 2 ;;
    --paths-from)  [ "$#" -ge 2 ] || { usage >&2; exit 2; }; paths_from="$2"; shift 2 ;;
    -h|--help)     usage; exit 0 ;;
    *) echo "$tool: unknown option '$1'" >&2; usage >&2; exit 2 ;;
  esac
done

is_housekeeping() {
  case "$1" in
    WORK_LOG.md | WORK_PLAN.md | work_log/* | .loom/* | .claude/* | .agents/*) return 0 ;;
    *) return 1 ;;
  esac
}

# decide: reads NUL-separated changed paths on stdin into the verdict.
decide() {
  verdict='heavy=true'
  if [ "$event" != pull_request ]; then
    reason="event is '${event:-unset}', not pull_request -- every push, schedule and dispatch run runs the full job"
    return
  fi
  local total=0 path
  local -a other=()
  while IFS= read -r -d '' path || [ -n "$path" ]; do
    total=$((total + 1))
    is_housekeeping "$path" || other+=("$path")
  done
  if [ "$total" -eq 0 ]; then
    reason='the diff is empty'
  elif [ "${#other[@]}" -gt 0 ]; then
    reason="$total path(s) changed and ${#other[@]} of them are not housekeeping, first: ${other[0]}"
  else
    verdict='heavy=false'
    reason="a pull request changing only housekeeping paths ($total path(s)) -- the heavy steps are skipped, the tree-wide structural checks still run"
  fi
}

if [ -n "$paths_from" ]; then
  if [ "$paths_from" = - ]; then
    decide
  elif [ -r "$paths_from" ]; then
    decide < "$paths_from"
  else
    verdict='heavy=true'
    reason="cannot read the path list $paths_from"
  fi
else
  list="$(mktemp)" || { echo "heavy=true"; exit 0; }
  # --no-renames: a move between the two trees is a delete plus an add, and
  # both sides must be classified (sim/x.json -> work_log/x.json deletes a
  # file the heavy steps read). -z: a path is raw bytes up to its NUL.
  if git -C "$repo" diff --name-only -z --no-renames "$base" "$head" > "$list" 2>/dev/null; then
    decide < "$list"
  else
    verdict='heavy=true'
    reason="cannot diff $base..$head in $repo"
  fi
  rm -f "$list"
fi

echo "$tool: $verdict -- $reason" >&2
echo "$verdict"
