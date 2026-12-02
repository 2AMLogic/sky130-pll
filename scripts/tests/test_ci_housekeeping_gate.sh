#!/usr/bin/env bash
# Tests for scripts/ci-housekeeping-gate.sh and the wiring of its decision in
# .github/workflows/ci.yml (#694).
#
# Four layers, each cheap and PDK-free:
#   1. the decision on fixture path lists (--paths-from): which path sets are
#      housekeeping-only, under which event, and the fail-closed edges;
#   2. the decision on a real git diff in a throwaway repo, including the
#      stored-evidence regression: a work_log/ file whose bytes equal a stored
#      blob is housekeeping-only, so the heavy steps are skipped for it -- and
#      the always-run manifest check still fails on it;
#   3. the workflow: every heavy step of `checks` carries the gate, the
#      structural step does not, `checks` is off the nightly schedule,
#      concurrency cancels only pull_request runs, its comment records that a
#      pending `main` push run superseded by a newer push is an accepted
#      no-verdict `cancelled` (#715), and there is no trigger-level paths
#      filter;
#   4. the soundness invariant (#716): no gated heavy step reads a
#      housekeeping path -- the signoff inventory names none, and no test
#      file refers to one beyond a pinned allowlist of throwaway-fixture
#      literals.
set -u
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
gate="$here/../ci-housekeeping-gate.sh"
manifest_check="$here/../check_artifact_manifests.py"
root="$(cd "$here/../.." && pwd)"
workflow="$root/.github/workflows/ci.yml"

T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
fails=0; n=0
ok()  { n=$((n+1)); echo "ok $n - $1"; }
bad() { n=$((n+1)); fails=$((fails+1)); echo "not ok $n - $1"; }
expect() { # desc cond-exit
  if [ "$2" -eq 0 ]; then ok "$1"; else bad "$1"; fi
}

# run_gate EVENT [gate args...]: stdout in $T/out (the verdict line), the
# explanation in $T/err; sets rc and verdict.
run_gate() {
  local event="$1"; shift
  if [ -n "$event" ]; then
    bash "$gate" --event "$event" "$@" > "$T/out" 2> "$T/err"; rc=$?
  else
    # No --event: assert the gate's factory default, so clear the ambient
    # GITHUB_EVENT_NAME that Actions exports (the gate defaults to it).
    env -u GITHUB_EVENT_NAME bash "$gate" "$@" > "$T/out" 2> "$T/err"; rc=$?
  fi
  verdict="$(tail -n 1 "$T/out")"
}
expect_verdict() { # desc want
  local cond=0
  [ "$rc" -eq 0 ] && [ "$verdict" = "$2" ] && [ "$(wc -l < "$T/out")" -eq 1 ] || cond=1
  expect "$1" "$cond"
  [ "$cond" -eq 0 ] || { echo "    rc=$rc verdict='$verdict'"; cat "$T/err"; }
}
paths() { printf '%s\0' "$@" > "$T/paths"; }

# =============================================================================
# 1. the decision on fixture path lists
# =============================================================================
house=('WORK_LOG.md' 'WORK_PLAN.md' 'work_log/2026-12-01.md'
       '.loom/scripts/worktree.sh' '.claude/settings.json'
       '.agents/skills/y/SKILL.md')

paths "${house[@]}"
run_gate pull_request --paths-from "$T/paths"
expect_verdict "PR: only housekeeping paths -> heavy steps skipped" heavy=false
grep -q 'housekeeping' "$T/err"
expect "PR: the skip names its reason" $?

paths work_log/a.md sim/pdk.json
run_gate pull_request --paths-from "$T/paths"
expect_verdict "PR: a housekeeping path plus one sim/ path -> heavy steps run" heavy=true
grep -qF 'sim/pdk.json' "$T/err"
expect "PR: the run names the first non-housekeeping path" $?

# `.loom/scripts/check-xschem-embedded-quotes.sh` is itself under the
# housekeeping set: that is sound only because the xschem check always runs
# (asserted in layer 3), so the gate must not need a carve-out for it.
paths .loom/scripts/check-xschem-embedded-quotes.sh
run_gate pull_request --paths-from "$T/paths"
expect_verdict "PR: a .loom/-only diff is housekeeping-only (the xschem check is wired to always run)" heavy=false

for p in .github/workflows/ci.yml scripts/lint-json.sh package.json sim/a.json \
         README.md design/x.md; do
  paths "$p"
  run_gate pull_request --paths-from "$T/paths"
  expect_verdict "PR: $p alone is not housekeeping" heavy=true
done

# Near misses: the set is two exact file names plus directory prefixes.
for p in WORK_LOG.md.bak work_log.md WORK_PLAN.md/x .loom.md x/.loom/y.md \
         work_logx/a.md; do
  paths "$p"
  run_gate pull_request --paths-from "$T/paths"
  expect_verdict "PR: near-miss '$p' is not housekeeping" heavy=true
done

# One event decides everything: the same housekeeping-only list runs the heavy
# steps under every other event, and under no event at all.
for ev in push schedule workflow_dispatch; do
  paths "${house[@]}"
  run_gate "$ev" --paths-from "$T/paths"
  expect_verdict "$ev: the same housekeeping-only list -> heavy steps run" heavy=true
done
paths "${house[@]}"
run_gate '' --paths-from "$T/paths"
expect_verdict "no event name -> heavy steps run" heavy=true

# Fail-closed edges: nothing to show, or nothing readable, runs everything.
: > "$T/paths"
run_gate pull_request --paths-from "$T/paths"
expect_verdict "PR: an empty diff -> heavy steps run" heavy=true
run_gate pull_request --paths-from "$T/missing"
expect_verdict "PR: an unreadable path list -> heavy steps run" heavy=true

# =============================================================================
# 2. the decision on a real git diff, and the stored-evidence regression
# =============================================================================
R="$T/repo"; mkdir -p "$R/manifests/artifacts" "$R/work_log"
git -C "$R" init -q
git -C "$R" config user.email loom@example.invalid
git -C "$R" config user.name loom
commit() { git -C "$R" add -A && git -C "$R" commit -qm "$1"; }

# A valid stored-evidence manifest (the fixture shape of
# test_check_artifact_manifests.py) whose one entry is these 13 bytes.
sha="$(printf 'stored bytes\n' | python3 -c \
  'import hashlib, sys; print(hashlib.sha256(sys.stdin.buffer.read()).hexdigest())')"
cat > "$R/manifests/artifacts/b-r1.manifest.json" <<EOF
{"schema_version": 1, "entries": [{"sha256": "$sha", "size": 13, "kind": "evidence", "name": "sim/b/corners/r1/tt.log", "producer": {"tool": "klt", "version": "0.7.1", "loom.repo": "o/r", "commit": null}, "uri": "artifact:evidence/o__r/${sha:0:2}/$sha"}]}
EOF
echo "entry" > "$R/work_log/entry.md"
commit base

# An ordinary work-log edit: housekeeping-only, so the heavy steps are skipped
# for a PR -- and the always-run manifest check passes on it.
echo "entry 2" >> "$R/work_log/entry.md"
commit "work log"
run_gate pull_request --repo "$R" --base HEAD~1 --head HEAD
expect_verdict "PR (git diff): an ordinary work-log edit -> heavy steps skipped" heavy=false
python3 "$manifest_check" --repo "$R" --tree HEAD > "$T/mout" 2>&1
expect "PR (git diff): the always-run manifest check passes on the ordinary edit" $?

# The same path list under both events: the PR run skips, the push runs.
git -C "$R" diff --name-only -z --no-renames HEAD~1 HEAD > "$T/paths"
run_gate pull_request --paths-from "$T/paths"
expect_verdict "the work-log-only path list as a PR event -> heavy steps skipped" heavy=false
run_gate push --paths-from "$T/paths"
expect_verdict "the work-log-only path list as a push event -> nothing skipped" heavy=true
run_gate push --repo "$R" --base HEAD~1 --head HEAD
expect_verdict "push (git diff): an ordinary work-log edit -> nothing skipped" heavy=true

# Default revisions: the first parent of the checked-out commit and HEAD.
run_gate pull_request --repo "$R"
expect_verdict "PR (git diff): the default base is the first parent" heavy=false

# The regression: a work_log/ file carrying the stored bytes is still only a
# work_log/ change, so the gate still skips the heavy steps -- and the
# structural check that always runs catches what the heavy steps would have.
printf 'stored bytes\n' > "$R/work_log/copy.md"
commit "copy"
run_gate pull_request --repo "$R" --base HEAD~1 --head HEAD
expect_verdict "PR: a stored-evidence copy under work_log/ is still housekeeping-only" heavy=false
python3 "$manifest_check" --repo "$R" --tree HEAD > "$T/mout" 2>&1; mrc=$?
mcond=0; [ "$mrc" -eq 1 ] && grep -qF 'work_log/copy.md' "$T/mout" || mcond=1
expect "PR: the always-run manifest check fails on the stored-evidence copy and names it" "$mcond"
[ "$mcond" -eq 0 ] || cat "$T/mout"

# A rename out of the tree the heavy steps read is a delete plus an add, not a
# housekeeping-only change: the gate disables rename detection so both sides
# of the move are listed.
mkdir -p "$R/sim"
echo '{"a": 1, "b": 2}' > "$R/sim/a.json"
commit "json"
git -C "$R" mv sim/a.json work_log/a.json
commit "move"
run_gate pull_request --repo "$R" --base HEAD~1 --head HEAD
expect_verdict "PR: a rename sim/ -> work_log/ is not housekeeping-only" heavy=true
grep -qF 'sim/a.json' "$T/err"
expect "PR: the rename's deleted side is what the verdict names" $?

# The diff cannot be computed: a bad revision, or not a repository at all.
run_gate pull_request --repo "$R" --base no-such-rev --head HEAD
expect_verdict "PR: a diff that cannot be computed (bad revision) -> heavy steps run" heavy=true
run_gate pull_request --repo "$T/not-a-repo"
expect_verdict "PR: a diff that cannot be computed (not a repo) -> heavy steps run" heavy=true

bash "$gate" --nonsense > "$T/out" 2>&1; rc=$?
[ "$rc" -eq 2 ] && grep -qi 'usage' "$T/out"
expect "an unknown option fails with usage and exit 2" $?

# =============================================================================
# 3. the workflow wiring
# =============================================================================
# One line per step of the `checks` job: "gated" or "ungated", then the step's
# first line (its name, or `uses:`). Steps are the six-space `- ` items under
# `steps:`; a step's `if:` sits at eight spaces.
awk '
  function flush() {
    if (label != "") print (gated ? "gated" : "ungated") "\t" label
    label = ""; gated = 0
  }
  /^  [A-Za-z0-9_-]+:[[:space:]]*$/ { job = $1; insteps = 0; flush(); next }
  job == "checks:" && /^    steps:/ { insteps = 1; next }
  job == "checks:" && insteps && /^      - / { flush(); label = $0; sub(/^      - /, "", label); next }
  job == "checks:" && insteps && /^        if:/ && /steps\.housekeeping\.outputs\.heavy != .false./ { gated = 1 }
  END { flush() }
' "$workflow" > "$T/steps"

[ "$(grep -c '^gated' "$T/steps")" -eq 4 ]
expect "ci.yml: exactly the four heavy steps of checks carry the gate" $?
for frag in 'name: npm run lint' 'name: npm run test' 'Install klt' 'signoff/run-signoff.sh --check'; do
  grep -q "^gated.*$frag" "$T/steps"
  expect "ci.yml: heavy step '$frag' is gated" $?
done
grep -q '^ungated.*Tree-wide structural checks' "$T/steps"
expect "ci.yml: the tree-wide structural checks are never gated" $?
grep -q '^ungated.*Housekeeping-only' "$T/steps"
expect "ci.yml: the gate step itself is never gated" $?
grep -q '^ungated.*uses: actions/checkout' "$T/steps"
expect "ci.yml: checkout is never gated" $?
grep -q '^ungated.*uses: actions/setup-python' "$T/steps"
expect "ci.yml: setup-python is never gated" $?
# The gate step is the first non-checkout step, so its output exists before
# any step reads it.
[ "$(sed -n 2p "$T/steps")" = "$(printf 'ungated\tname: Housekeeping-only pull request? (decides whether the heavy steps run)')" ]
expect "ci.yml: the gate step runs before every gated step" $?

# The gate fails closed in the workflow too: only an exact 'false' skips.
[ "$(grep -c "if: steps.housekeeping.outputs.heavy != 'false'" "$workflow")" -eq 4 ]
expect "ci.yml: every gate reads '!= false', so a missing output runs the heavy steps" $?

# The structural step is the four tree-wide checks of check:base, verbatim.
grep -qF './.loom/scripts/check-xschem-embedded-quotes.sh &&' "$workflow" \
  && grep -qF 'python3 signoff/readme-manifest-consistency.py &&' "$workflow" \
  && grep -qF 'python3 signoff/design-snapshot-consistency.py &&' "$workflow" \
  && grep -qF 'python3 scripts/check_artifact_manifests.py --tree HEAD' "$workflow"
expect "ci.yml: the structural step runs the xschem, two signoff-consistency and artifact-manifest checks" $?
# Checkout must carry the history the gate diffs against.
job_block() { # job -> the job's lines, up to the next job
  awk -v want="  $1:" '$0 == want { j = 1; next } j && /^  [A-Za-z]/ { exit } j' "$workflow"
}
job_block checks | grep -qE '^          fetch-depth: (0|[2-9][0-9]*)$'
expect "ci.yml: checks checks out enough history for the merge commit's parents" $?

# `checks` is off the nightly schedule; pdk-smoke keeps it.
job_block checks | grep -qx "    if: github.event_name != 'schedule'"
expect "ci.yml: checks does not run on the schedule trigger" $?
job_block pdk-smoke | grep -q "github.event_name == 'schedule' ||"
expect "ci.yml: pdk-smoke still runs on the schedule trigger" $?
grep -qF 'does not run on the nightly schedule' "$workflow"
expect "ci.yml: the header comment says checks is off the nightly schedule" $?

# Concurrency: a per-ref group, cancelling in progress only for pull requests.
grep -qx 'concurrency:' "$workflow"
expect "ci.yml: has a workflow-level concurrency block" $?
grep -E '^  group: ' "$workflow" > "$T/group"
[ "$(wc -l < "$T/group")" -eq 1 ] && grep -q 'github\.ref }}' "$T/group"
expect "ci.yml: the concurrency group is per ref" $?
grep -E '^  cancel-in-progress: ' "$workflow" > "$T/cancel"
[ "$(wc -l < "$T/cancel")" -eq 1 ] \
  && [ "$(cat "$T/cancel")" = "  cancel-in-progress: \${{ github.event_name == 'pull_request' }}" ]
expect "ci.yml: cancel-in-progress is true only for pull_request events" $?

# The cost of `main` sharing one group is recorded on the block itself
# (issue #715): GitHub replaces a *pending* run when a newer one is queued in
# the group, so a burst of merges leaves intermediate `main` commits with a
# `cancelled` (job-less, no verdict) run. The comment must say that this is
# accepted, cite ci-principles rule 2 for the trade-off and rule 6 for
# `cancelled` never reading as a pass, and tell the job-less case apart from
# a run cancelled after it started.
grep -qF 'a pending `main` push run is not protected' "$workflow" \
  && grep -qF 'accepted here (issue #715)' "$workflow" \
  && grep -qF 'ci-principles.md' "$workflow" \
  && grep -qF 'rule 2 endorses' "$workflow" \
  && grep -qF 'read as a pass (rule 6)' "$workflow" \
  && grep -qF 'cancelled after it started (it has jobs)' "$workflow"
expect "ci.yml: the concurrency comment accepts superseded pending main push runs (ci-principles rules 2 and 6)" $?

# No trigger-level paths filter: a skipped job would never report the required
# check, which stalls the merge.
! grep -qE '^  paths(-ignore)?:' "$workflow"
expect "ci.yml: no trigger-level paths/paths-ignore filter" $?

# The local entry points keep their meaning.
grep -qF '"check:ci": "npm run check:base"' "$root/package.json"
expect "package.json: check:ci is unchanged" $?
grep -qF 'scripts/tests/test_ci_housekeeping_gate.sh' "$root/package.json"
expect "package.json: the gate test is part of test:shell" $?

# =============================================================================
# 4. the soundness invariant (#716): no gated heavy step reads a housekeeping
#    path
# =============================================================================
# The gate skips the heavy steps for a housekeeping-only pull request (layer
# 1). That is sound only while no heavy step can fail because of a file in the
# set -- the invariant stated in the gate's header. The lint drivers' half of
# it is checked by test_lint_drivers.sh ("vendored trees' syntax errors are
# not reported"); the two couplings the header merely asserts are checked here.

# 4a. signoff/run-signoff.sh --check reads signoff/block-manifest.json and
#     every signoff/inventory/*.json, and hands each inventoried path to klt
#     signoff: no string value in those files may be a housekeeping path.
#     Every string value is put to the gate itself -- one --paths-from list
#     per value, prose and argv elements included -- so the classification is
#     the gate's, not a second copy of it.
inventory=( "$root"/signoff/inventory/*.json "$root/signoff/block-manifest.json" )
present=0
for f in "${inventory[@]}"; do [ -f "$f" ] || present=1; done
expect "inventory: the inventory files and the block manifest are present" "$present"

# json_strings FILES: every string value in the JSON documents, NUL-separated.
json_strings() {
  python3 - "$@" <<'PY'
import json
import sys


def strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, list):
        for item in value:
            yield from strings(item)
    elif isinstance(value, dict):
        for item in value.values():
            yield from strings(item)


for path in sys.argv[1:]:
    with open(path, "rb") as handle:
        for string in strings(json.load(handle)):
            sys.stdout.buffer.write(string.encode() + b"\0")
PY
}
json_strings "${inventory[@]}" > "$T/strings"
expect "inventory: every inventory file and the block manifest parses" $?
[ -s "$T/strings" ]
expect "inventory: they carry at least one string value" $?
: > "$T/housekeeping"
while IFS= read -r -d '' string; do
  [ "$(printf '%s\0' "$string" | bash "$gate" --event pull_request --paths-from - 2>/dev/null)" = heavy=false ] \
    && printf '%s\n' "$string" >> "$T/housekeeping"
done < "$T/strings"
[ -s "$T/strings" ] && [ ! -s "$T/housekeeping" ]
expect "inventory: no string value in the inventory or the block manifest is a housekeeping path" $?
[ ! -s "$T/housekeeping" ] || { echo "    the gate skips on these:"; sed 's/^/      /' "$T/housekeeping"; }

# 4b. The content pattern for 4c. A regex over file contents cannot call the
#     gate's case statement, so the set is spelled out here and tied back to
#     the gate: the pattern must see every fixture path the gate skips on --
#     house[@], one sample per housekeeping alternative (layer 1). A new
#     alternative in the gate comes with a new sample there, and fails here
#     until the pattern sees it too. It matches the bare tokens, so a path
#     assembled at runtime (a stem plus a suffix, a path joined from parts)
#     is seen as well; the boundary classes keep work_logx and WORK_LOGGER
#     out. POSIX ERE, not the GNU \b extension.
hk_re='(^|[^A-Za-z0-9_])(work_log|WORK_LOG|WORK_PLAN)([^A-Za-z0-9_]|$)|\.(loom|claude|agents)([^A-Za-z0-9_]|$)'
cond=0
for p in "${house[@]}"; do
  grep -qE "$hk_re" <<< "$p" || { cond=1; echo "    the pattern misses '$p'"; }
done
expect "pattern: sees every housekeeping fixture path the gate skips on" "$cond"

# 4c. npm run test reads no committed housekeeping path: no file under a
#     test:unit root, or in a directory test:shell runs a script from, has a
#     line naming one beyond the allowlist below. Both lists come from
#     package.json, so a root added there is scanned with no edit here. The
#     allowlist is exact in both directions -- a file is listed with the
#     number of its matching lines, and a new matching line in a listed file,
#     a matching line anywhere else, or a stale entry all fail. Every listed
#     line is a literal for a throwaway repository (built under mktemp, or a
#     fake /tmp/repo) or an assertion that such a path is absent from a lint
#     listing; none reads a committed file. This file scans itself, so a line
#     added here or removed here that names the set means a new number.
pkg="$root/package.json"
mapfile -t unit_roots < <(grep -oE -- '--start-directory [^ ]+' "$pkg" | awk '{print $2}')
shell_tests="$(grep -oE '"test:shell": *"[^"]*"' "$pkg" | sed -E 's/^"test:shell": *"//; s/"$//')"
mapfile -t shell_dirs < <(grep -oE 'bash [^ &|;]+\.sh' <<< "$shell_tests" | sed -E 's#^bash ##; s#/[^/]*$##' | sort -u)
mapfile -t scan_roots < <(printf '%s\n' "${unit_roots[@]}" "${shell_dirs[@]}" | sort -u)
cond=0
[ "${#unit_roots[@]}" -gt 0 ] && [ "${#shell_dirs[@]}" -gt 0 ] || cond=1
for d in "${scan_roots[@]}"; do [ -d "$root/$d" ] || cond=1; done
expect "tests: every test:unit root and test:shell directory is found in package.json and exists" "$cond"
[ "$cond" -eq 0 ] || echo "    roots: ${scan_roots[*]:-none}"

: > "$T/hits"
while IFS= read -r -d '' f; do
  c="$(grep -cE "$hk_re" "$root/$f")"
  [ "$c" -eq 0 ] || printf '%s %s\n' "$f" "$c" >> "$T/hits"
done < <(git -C "$root" ls-files -z -- "${scan_roots[@]}")

cat > "$T/allow" <<'X'
# file  matching lines
scripts/tests/test_ci_housekeeping_gate.sh 21
scripts/tests/test_lint_drivers.sh 14
sim/tests/test_staging.py 4
X
grep -v '^#' "$T/allow" > "$T/allow.pinned"
diff -u "$T/allow.pinned" "$T/hits" > "$T/diff"
expect "tests: no file under the test roots names a housekeeping path beyond the pinned allowlist" $?
if [ -s "$T/diff" ]; then
  cat "$T/diff"
  # Only the files whose line moved: the allowlisted files that did not
  # change are not what the failure is about.
  grep -E '^[-+][^-+]' "$T/diff" | sed -E 's/^[-+]//' | awk '{print $1}' | sort -u > "$T/drifted"
  while IFS= read -r f; do
    grep -nE "$hk_re" "$root/$f" | sed "s|^|$f:|"
  done < "$T/drifted"
fi

echo "1..$n"; [ "$fails" -eq 0 ]
