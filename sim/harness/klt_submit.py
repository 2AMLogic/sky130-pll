"""Shared `klt` binary selection and `klt sim --backend batch` submit with
capacity retry.

Every harness caller of `klt` -- `klt sim`, `klt netlist`, `klt artifact put`
-- names the binary the same way here: an explicit argument, then
`SKY130_PLL_KLT`, then PATH.

The fleet is shared and capped. A launch refused for capacity ran nothing, so
waiting and resubmitting the same job is safe; any other failure is returned
to the caller to judge. There is never a local fallback. Every retry and every
caller's terminal failure says the same thing about a refusal
(`capacity_diagnostic`): which bound the fleet names, in its own words, and
the job the attempt left staged. Stdlib only.
"""

from __future__ import annotations

import json
import os
import re
import shutil
from pathlib import Path

CAPACITY_MARKERS = ("BATCH_MAX_CONCURRENT_INSTANCES", "batch_no_capacity", "no capacity in any")
_CAPACITY_ERROR_CODES = ("batch_no_capacity", "batch_concurrency_cap")
# Values klt emits in error.limit for a refused batch launch.
_CAPACITY_LIMITS = {
    "instance_cap", "shared_vcpu_budget", "profile_vcpu_slice", "spot_pools", "unidentified",
}

#: Longest `capacity_diagnostic` line, and the longest any one of its `code`,
#: `limit` and staged job id gets within it (a job id is well under that).
DIAGNOSTIC_MAX = 400
FIELD_MAX = 64

_SUBMIT_LINE = re.compile(r"^klt: batch job (\S+) submitting to ", re.M)
_WAIT_LINE = re.compile(r"^klt(?: sim)?: waiting for capacity\b")


def _selected(klt, env):
    """The binary an explicit argument names, else `SKY130_PLL_KLT`; None when
    neither selects one."""
    return klt or env.get("SKY130_PLL_KLT")


def klt_command(klt=None, *, environ=None) -> str:
    """The `klt` command for a caller that hands it to `subprocess.run`: an
    explicit argument first, then `SKY130_PLL_KLT`, else the bare `"klt"` for
    the caller's PATH to resolve (`evidence_store.preflight` is what refuses a
    missing one). Same precedence as `resolve_klt`; never None."""
    env = os.environ if environ is None else environ
    return _selected(klt, env) or "klt"


def resolve_klt(klt=None, *, environ=None):
    """Resolve the `klt` client binary: an explicit argument first, then
    `SKY130_PLL_KLT`, then PATH. -> the path string, or None when nothing
    resolves; callers fail closed on that in `preflight_batch`."""
    env = os.environ if environ is None else environ
    return _selected(klt, env) or shutil.which("klt")


def preflight_batch(klt, *, environ=None, error_cls=RuntimeError):
    """Fail-closed environment check for the batch-fleet route: `klt` must be
    resolved and `KLT_BATCH_PROVISION_SCRIPT` must name an existing provision
    script. -> `klt` (a non-empty path string) for the caller to execute."""
    if not klt:
        raise error_cls("`klt` is not on PATH (set SKY130_PLL_KLT to its path)")
    env = os.environ if environ is None else environ
    prov = env.get("KLT_BATCH_PROVISION_SCRIPT")
    if not prov or not Path(prov).expanduser().is_file():
        raise error_cls(
            "KLT_BATCH_PROVISION_SCRIPT does not name an existing batch-fleet-provision.sh"
        )
    return klt


def is_capacity_refusal(text: str) -> bool:
    """True when a `klt sim` failure is the fleet refusing to launch for lack of
    capacity (the job never started), as opposed to a job that ran and failed."""
    return any(m in text for m in CAPACITY_MARKERS)


def _terminal_capacity_reason(text: str) -> bool:
    # Only consulted once the existing retry predicate has recognized a refusal.
    return (is_capacity_refusal(text) or "batch_concurrency_cap" in text
            or "exceeds BATCH_MAX_VCPU=" in text or "capacity wait budget exhausted" in text)


def refused_for_capacity(proc, usable_exit) -> bool:
    """The retry predicate: a non-usable exit with a capacity marker anywhere
    in the output, including progress from earlier in the invocation."""
    text = (proc.stdout or "") + (proc.stderr or "")
    return proc.returncode not in usable_exit and is_capacity_refusal(text)


def staged_job_id(proc):
    """The job this `klt sim` attempt staged, read from its submit progress line
    (`klt: batch job <id> submitting to ...`, stderr); the last such line when
    several printed. None when none did: nothing was staged, or a client that
    does not print it."""
    ids = _SUBMIT_LINE.findall(proc.stderr or "")
    return ids[-1] if ids else None


def _stderr_after_wait(text: str) -> tuple[list[str], str]:
    """Return stderr lines after the latest wait, plus that wait as a fallback."""
    lines = []
    last_wait = ""
    for raw in (text or "").splitlines():
        line = raw.strip()
        if _WAIT_LINE.match(line):
            last_wait = line
            lines.clear()
        elif line and not _SUBMIT_LINE.match(line):
            lines.append(line)
    return lines, last_wait


def _one_line(text, limit) -> str:
    """`text` collapsed onto one line and cut to `limit` characters."""
    line = " ".join(text.split())
    return line if len(line) <= limit else line[:limit - 3] + "..."


def _read_error(text: str) -> dict | str | None:
    """Extract a complete document's top-level error, or the client's plain text."""
    start = re.search(r"(?m)^[ \t]*[\[{]", text or "")
    if start is None:
        return (text or "").strip() or None
    try:
        doc = json.loads(text[start.start():])
    except ValueError:
        return None
    error = doc.get("error") if isinstance(doc, dict) else None
    return error if isinstance(error, (str, dict)) else None


def error_envelope(text: str) -> dict | None:
    """Read a complete JSON error document after klt's progress lines."""
    error = _read_error(text)
    return error if isinstance(error, dict) else None


def _error_fields(*errors):
    """Return the first envelope's usable error fields from either stream."""
    for error in errors:
        if isinstance(error, dict):
            fields = tuple(str(error.get(k) or "").strip() for k in ("code", "limit", "message"))
            if any(fields):
                return fields
    return None


def _format_capacity_diagnostic(proc, fields, fallback) -> str:
    """Fit the reason and staged job together on one bounded line."""
    if fields is not None:
        code, limit, message = fields
        bound = [_one_line(code, FIELD_MAX)] if code else []
        if limit:
            bound.append(f"limit {_one_line(limit, FIELD_MAX)}")
        detail = ", ".join(bound)
        if message:
            detail += (": " if detail else "") + message
    else:
        detail = fallback
    job = staged_job_id(proc)
    staged = f"staged job {_one_line(job, FIELD_MAX)}" if job else ""
    if detail and staged:
        staged = "; " + staged
    detail = _one_line(detail, DIAGNOSTIC_MAX - len("fleet at capacity ()") - len(staged)) + staged
    return f"fleet at capacity ({detail or 'no detail'})"


def capacity_diagnostic(proc) -> str:
    """Format the error envelope or last stderr reason and the staged job."""
    lines, wait = _stderr_after_wait(proc.stderr)
    fields = _error_fields(_read_error(proc.stdout), _read_error("\n".join(lines)))
    return _format_capacity_diagnostic(proc, fields, lines[-1] if lines else wait)


def terminal_capacity_diagnostic(proc, usable_exit, *, has_results=False,
                                 job_failure: str | None = None) -> str | None:
    """Explain a terminal refusal using the final outcome of this invocation."""
    if not refused_for_capacity(proc, usable_exit):
        return None
    if has_results and not _terminal_capacity_reason(job_failure or ""):
        return None

    lines, wait = _stderr_after_wait(proc.stderr)
    errors = (_read_error(proc.stdout), _read_error("\n".join(lines)))
    fields = _error_fields(*errors)
    code, limit, message = fields or ("", "", "")
    if code:
        if code not in _CAPACITY_ERROR_CODES:
            return None
    elif limit not in _CAPACITY_LIMITS and (fields or wait):
        # Without an explicit code or capacity bound, prefer a reported failure
        # to a historical wait. If the output is incomplete, keep the wait.
        reasons = [r for r in (job_failure, message, *errors) if isinstance(r, str) and r]
        if reasons and not any(_terminal_capacity_reason(r) for r in reasons):
            return None

    detail = lines[-1] if lines else job_failure or wait
    return _format_capacity_diagnostic(proc, fields, detail)


def submit_with_capacity_retry(cmd, *, runner, timeout, usable_exit, retries, wait_s, sleep,
                               log, label):
    """Run `cmd`, resubmitting while the fleet refuses for capacity, at most
    `retries` times, `wait_s` apart; each retry logs `capacity_diagnostic` of the
    attempt it gives up on. -> (proc, attempts), `attempts` being the number of
    retries made. `OSError` / `subprocess.TimeoutExpired` from `runner` propagate;
    each caller owns how that failure is reported."""
    attempt = 0
    while True:
        proc = runner(cmd, capture_output=True, text=True, timeout=timeout)
        if attempt < retries and refused_for_capacity(proc, usable_exit):
            attempt += 1
            log(f"{label}: {capacity_diagnostic(proc)}; retry {attempt}/{retries} in {wait_s:g}s")
            sleep(wait_s)
            continue
        return proc, attempt
