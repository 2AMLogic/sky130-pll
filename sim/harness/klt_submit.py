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

#: Longest `capacity_diagnostic` line, and the longest any one of its `code`,
#: `limit` and staged job id gets within it (a job id is well under that).
DIAGNOSTIC_MAX = 400
FIELD_MAX = 64

_SUBMIT_LINE = re.compile(r"^klt: batch job (\S+) submitting to ", re.M)

#: A top-level JSON object opens in column 0; nested ones are indented.
_JSON_LINE = re.compile(r"^\{", re.M)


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


def refused_for_capacity(proc, usable_exit) -> bool:
    """True when `proc` is a `klt sim` result the fleet refused to launch for
    capacity: a non-usable exit whose output carries a capacity marker. This is
    what `submit_with_capacity_retry` keeps retrying."""
    text = (proc.stdout or "") + (proc.stderr or "")
    return proc.returncode not in usable_exit and is_capacity_refusal(text)


def staged_job_id(proc):
    """The job this `klt sim` attempt staged, read from its submit progress line
    (`klt: batch job <id> submitting to ...`, stderr); the last such line when
    several printed. None when none did: nothing was staged, or a client that
    does not print it."""
    ids = _SUBMIT_LINE.findall(proc.stderr or "")
    return ids[-1] if ids else None


def _last_line(text) -> str:
    """The last non-empty line of `text` that is not klt's submit progress line,
    which names a job (`staged_job_id`) rather than a reason."""
    return next((l.strip() for l in reversed((text or "").splitlines())
                 if l.strip() and not _SUBMIT_LINE.match(l)), "")


def _one_line(text, limit) -> str:
    """`text` collapsed onto one line and cut to `limit` characters."""
    line = " ".join(text.split())
    return line if len(line) <= limit else line[:limit - 3] + "..."


def _line_documents(text) -> list:
    """Every complete top-level JSON object that starts a line of `text`. A
    truncated document yields nothing, not the objects nested inside it."""
    out = []
    for m in _JSON_LINE.finditer(text):
        try:
            out.append(json.JSONDecoder().raw_decode(text, m.start())[0])
        except ValueError:
            continue
    return out


def _envelope_fields(error):
    """(`code`, `limit`, `message`) of an envelope's `error` object, each ""
    when absent."""
    return tuple(str(error.get(k) or "").strip() for k in ("code", "limit", "message"))


def _error_envelope(*streams):
    """The fields of the first JSON error envelope in `streams`, in order, that
    says anything; None when there is none. A stream that decodes as one
    document is read as that alone (an older client's whole stdout); otherwise
    each top-level object starting a line is tried (today's client writes the
    envelope to stderr after its progress lines)."""
    for text in streams:
        if not text:
            continue
        try:
            docs = [json.loads(text)]
        except ValueError:
            docs = _line_documents(text)
        for doc in docs:
            if isinstance(doc, dict) and isinstance(doc.get("error"), dict):
                fields = _envelope_fields(doc["error"])
                if any(fields):
                    return fields
    return None


def capacity_diagnostic(proc) -> str:
    """One line of at most `DIAGNOSTIC_MAX` characters saying why the fleet
    refused the launch and which job it left staged: `fleet at capacity (<code>,
    limit <limit>: <message>; staged job <id>)`, built from the JSON error
    envelope's `error.code`, `error.limit` and `error.message`. Without a
    complete envelope that carries one of those, it falls back to the last
    non-empty stderr line that is not the submit progress line. The reason is
    what gets cut to fit, never the staged job. Whatever klt printed, the line
    says the fleet was at capacity."""
    env = _error_envelope(proc.stdout, proc.stderr)
    if env is not None:
        code, limit, message = env
        bound = [_one_line(code, FIELD_MAX)] if code else []
        if limit:
            bound.append(f"limit {_one_line(limit, FIELD_MAX)}")
        detail = ", ".join(bound)
        if message:
            detail += (": " if detail else "") + message
    else:
        detail = _last_line(proc.stderr)
    job = staged_job_id(proc)
    staged = f"staged job {_one_line(job, FIELD_MAX)}" if job else ""
    if detail and staged:
        staged = "; " + staged
    detail = _one_line(detail, DIAGNOSTIC_MAX - len("fleet at capacity ()") - len(staged)) + staged
    return f"fleet at capacity ({detail or 'no detail'})"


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
