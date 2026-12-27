"""Shared `klt` binary selection and `klt sim --backend batch` submit with
capacity retry.

Every harness caller of `klt` -- `klt sim`, `klt netlist`, `klt artifact put`
-- names the binary the same way here: an explicit argument, then
`SKY130_PLL_KLT`, then PATH.

The fleet is shared and capped. A launch refused for capacity ran nothing, so
waiting and resubmitting the same job is safe; any other failure is returned
to the caller to judge. Only the invocation's final outcome is a refusal: a
job that waited for capacity, launched and then failed is returned, not
resubmitted, though its wait printed a capacity marker. Nor is an outcome that
cannot be read when klt was killed by a signal or had reported a launch: the
remote job may be running. There is never a local fallback. Every retry and every caller's terminal failure says the same thing
about a refusal (`capacity_diagnostic`): which bound the fleet names, in its
own words, and the job the attempt left staged. Stdlib only.
"""

from __future__ import annotations

import json
import os
import re
import shutil
from dataclasses import dataclass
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
# Progress klt prints only once a job (or at least one shard) has launched.
_LAUNCH_LINE = re.compile(
    r"^klt(?: sim)?: (?:batch job \S+ (?:launched\b|state=|no readable status\.json\b"
    r"|had been submitted but never launched\b)|shards [1-9]\d*/\d+ launched\b)", re.M)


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
    """True when the text carries a capacity marker. Wait progress carries one
    too (`last refusal: batch_no_capacity`), so this is a fact about text, not
    about how an invocation ended: that is `refused_for_capacity`."""
    return any(m in text for m in CAPACITY_MARKERS)


def _terminal_capacity_reason(text: str) -> bool:
    # Consulted on the output after the latest wait, never on the wait itself.
    return (is_capacity_refusal(text) or "batch_concurrency_cap" in text
            or "exceeds BATCH_MAX_VCPU=" in text or "capacity wait budget exhausted" in text)


@dataclass(frozen=True)
class JobFailure:
    reason: str
    capacity_refused: bool = False


def _fleet_failure(diagnostic, where: str) -> JobFailure | None:
    if not isinstance(diagnostic, dict):
        raise ValueError(f"invalid diagnostics for {where}: expected a diagnostic object")
    code, message = diagnostic.get("code"), diagnostic.get("message", "")
    if not isinstance(code, str) or not code.strip() or not isinstance(message, str):
        raise ValueError(f"invalid diagnostics for {where}: expected a code and a text message")
    if code == "lost_shard":
        # klt appends the refusal code in brackets. Newer clients also report
        # cause_code, which takes precedence over any text in the message.
        cause = diagnostic.get("cause_code")
        if cause is None:
            suffix = re.search(r"\[(\w+)\]\s*$", message)
            cause = suffix[1] if suffix else None
        elif not isinstance(cause, str):
            raise ValueError(f"invalid diagnostics for {where}: expected a text cause_code")
        if cause not in _CAPACITY_ERROR_CODES:
            return None
        if cause not in message:
            message = f"{message} [{cause}]"
        return JobFailure(f"{code}: {message}", capacity_refused=True)
    if code.startswith("batch_"):
        return JobFailure(f"{code}: {message}", capacity_refused=code in _CAPACITY_ERROR_CODES)
    return None


def job_level_failure(report: dict) -> JobFailure | None:
    """Validate every corner's diagnostics and summarize a whole-job failure."""
    corners = report.get("corners", [])
    if not isinstance(corners, list):
        raise ValueError("expected a corners array")
    if not corners:
        error = report.get("error")
        reason = error.get("message") if isinstance(error, dict) else error
        return JobFailure(f"no usable report: {reason or 'no corners in report'}")

    failures_by_corner = []
    for corner in corners:
        if not isinstance(corner, dict):
            raise ValueError("expected a corner object")
        diagnostics = corner.get("diagnostics", [])
        where = f"corner {corner.get('process')} {corner.get('temperature_c')}C"
        if not isinstance(diagnostics, list):
            raise ValueError(f"invalid diagnostics for {where}: expected an array")
        corner_failures = []
        for diagnostic in diagnostics:
            failure = _fleet_failure(diagnostic, where)
            if failure:
                corner_failures.append(failure)
        failures_by_corner.append(corner_failures)
    if not all(failures_by_corner):
        return None
    failures = [failure for corner in failures_by_corner for failure in corner]
    return JobFailure("; ".join(sorted({f.reason for f in failures})),
                      capacity_refused=all(f.capacity_refused for f in failures))


def _report_document(stdout) -> dict | None:
    """The report on stdout: a complete document with `corners` or deck-list
    `units`, well formed or not. None for other output, and for an error
    envelope that only carries them empty (or not as a list)."""
    try:
        report = json.loads(stdout or "")
    except (ValueError, TypeError):
        return None
    if not isinstance(report, dict):
        return None
    values = [report[k] for k in ("corners", "units") if k in report]
    if not values:
        return None
    collected = any(isinstance(v, list) and v for v in values)
    return report if collected or not report.get("error") else None


def refused_for_capacity(proc, usable_exit, *, has_results=False,
                         job_failure: JobFailure | None = None) -> bool:
    """The retry predicate: the final outcome of the invocation is the fleet
    refusing to launch for capacity, as opposed to a job that was launched --
    after a wait, perhaps -- and then failed. A capacity marker in the wait
    progress of an earlier refusal is not the outcome: an explicit error code,
    a report or a reported failure decides, and only output that says nothing
    else keeps the wait. A signal death, or an inconclusive outcome after a
    launch, leaves the remote job's fate unknown: never a refusal."""
    if proc.returncode in usable_exit or proc.returncode < 0:
        return False
    if has_results:
        return bool(job_failure and job_failure.capacity_refused)
    report = _report_document(proc.stdout)
    if report is not None:
        try:
            failure = job_level_failure(report)
        except ValueError:
            return False
        return bool(failure and failure.capacity_refused)
    lines, wait = _stderr_after_wait(proc.stderr)
    errors = (_read_error(proc.stdout), _read_error("\n".join(lines)))
    fields = _error_fields(*errors)
    code, limit, message = fields or ("", "", "")
    if code:
        return code in _CAPACITY_ERROR_CODES
    if limit in _CAPACITY_LIMITS:
        return True
    if _LAUNCH_LINE.search(proc.stderr or ""):
        return False
    if fields or wait:
        # Without an explicit code or capacity bound, prefer a reported failure
        # to a historical wait. If the output says nothing, only a wait counts.
        reasons = [r for r in (message, *errors) if isinstance(r, str) and r]
        if not reasons:
            return bool(wait)
        return any(_terminal_capacity_reason(r) for r in reasons)
    return is_capacity_refusal((proc.stdout or "") + (proc.stderr or ""))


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
    """Fit printable text and visible control-character escapes on one line."""
    line = " ".join(text.split())
    if not line.isprintable():
        line = "".join(c if c.isprintable() else ascii(c)[1:-1] for c in line)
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
                                 job_failure: JobFailure | None = None) -> str | None:
    """Explain a terminal refusal using the final outcome of this invocation."""
    if not refused_for_capacity(proc, usable_exit, has_results=has_results, job_failure=job_failure):
        return None

    lines, wait = _stderr_after_wait(proc.stderr)
    fields = _error_fields(_read_error(proc.stdout), _read_error("\n".join(lines)))
    detail = lines[-1] if lines else (job_failure.reason if has_results else wait)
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
