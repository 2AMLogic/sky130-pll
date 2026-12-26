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

DIAGNOSTIC_MAX = 300

_SUBMIT_LINE = re.compile(r"^klt: batch job (\S+) submitting to ", re.M)

_JSON_LINE = re.compile(r"^[ \t]*(\{)", re.M)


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


def _one_line(text) -> str:
    """`text` collapsed onto one line and cut to `DIAGNOSTIC_MAX` characters, the
    longest refusal detail a diagnostic keeps."""
    line = " ".join(text.split())
    return line if len(line) <= DIAGNOSTIC_MAX else line[:DIAGNOSTIC_MAX - 3] + "..."


def _line_documents(text) -> list:
    """Every JSON document that starts a line of `text` and decodes."""
    out = []
    for m in _JSON_LINE.finditer(text):
        try:
            out.append(json.JSONDecoder().raw_decode(text, m.end() - 1)[0])
        except ValueError:
            continue
    return out


def _error_envelope(*streams):
    """The `error` object of the first JSON error envelope in `streams`, in
    order; None when there is none. A stream that decodes as one document is read
    as that alone (an older client's whole stdout); otherwise each document
    starting a line is tried (today's client writes the envelope to stderr after
    its progress lines)."""
    for text in streams:
        if not text:
            continue
        try:
            docs = [json.loads(text)]
        except ValueError:
            docs = _line_documents(text)
        for doc in docs:
            if isinstance(doc, dict) and isinstance(doc.get("error"), dict):
                return doc["error"]
    return None


def capacity_diagnostic(proc) -> str:
    """One bounded line saying why the fleet refused the launch and which job it
    left staged: `fleet at capacity (<code>, limit <limit>: <message>; staged
    job <id>)`, built from the JSON error envelope's `error.code`, `error.limit`
    and `error.message`. Plain output, or an envelope that does not decode, falls
    back to the last non-empty stderr line that is not the submit progress line.
    Whatever klt printed, the line says the fleet was at capacity."""
    env = _error_envelope(proc.stdout, proc.stderr)
    if env is not None:
        bound = [str(env["code"])] if env.get("code") else []
        if env.get("limit"):
            bound.append(f"limit {env['limit']}")
        detail = ", ".join(bound)
        message = _one_line(str(env.get("message") or ""))
        if message:
            detail += (": " if detail else "") + message
    else:
        detail = _one_line(_last_line(proc.stderr))
    job = staged_job_id(proc)
    if job:
        detail += ("; " if detail else "") + f"staged job {job}"
    return f"fleet at capacity ({detail})" if detail else "fleet at capacity (no detail)"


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
