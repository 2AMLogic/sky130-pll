"""`klt sim --backend batch` route for the divider Fmax campaign (issue #244).

The Fmax grid is thousands of transient runs and belongs on the Spot batch
fleet; the route there is the `klt sim` S3 job contract (the SSH-fleet
`remote` executor was retired in issue #425). This module
adapts the campaign to that route without touching the judge: every probe is
still classified by `fmax.classify_waveform` from the divider output trace.

Shape of the adaptation
-----------------------

`klt sim` owns the deck's single `.control` block, its process/temperature
axes and its waveform capture. It cannot `alter` a PULSE/PWL source, so a
probe's stimulus (period, pulse width, rail-tracking amplitude, reset) must be
fixed in the netlist body. One request ("group") therefore covers:

  * one modulus N and one supply (the supply sets V1 and the CLK/RESETB high
    level, exactly as `fmax.patch_stimulus` does in the per-unit route);
  * every requested probe frequency as its **own copy of the DUT** with its
    own `pulse(...)` CLK and `pwl(...)` RESETB sources (DUT `k` is probed at
    `freqs[k]`);
  * the process x temperature matrix as `klt sim` corners.

A group's transient runs to the longest probe window. Each probe's trace is
cut back to its own planned window (linear interpolation at the cut) before
`classify_waveform` judges it, so a probe sees the same window it would in a
dedicated run. The DUT copies share only the ideal VDD source; they do not
interact. This is a documented methodology difference from one-netlist-per-
probe, recorded in the evidence record.

Unrequested DUT copies (stage 2 groups the union of the frequencies that any
cell of the group wants) are simulated and logged but their verdicts are
discarded: only a probe the two-stage algorithm asked for is recorded.

Failure policy
--------------

A submit/poll/collect failure is **never** answered by simulating locally. A
group whose every corner failed at job level (`batch_*` diagnostics, a version
refusal, a missing report) aborts the campaign with the exact diagnostic so no
record full of non-evidence is minted. A single corner whose ngspice run
errored or timed out is an INCONCLUSIVE probe, never an electrical FAIL.

Portable cache (issue #765)
---------------------------

`klt sim` writes a submit receipt (`out/batch-receipt.json`) into a group
directory right after its job launches and before it polls, bound to the
request and the deck that were submitted. A directory that carries that
receipt but no usable report is therefore not a cold miss: the backend
re-collects the job with `klt sim --attach <job_id>`, which uploads and
launches nothing. `write_handoff` packs exactly the receipt-bearing groups
(request, netlist, receipt) so that another host's `--klt-cache` can do the
same. The receipt is trusted only for the original saved inputs whose
digests it records. For older caches, the saved deck may differ from the
rebuilt deck in xschem path comments. After an attach
attempt only a client-confirmed missing job falls through to a fresh
submission. Every other attach failure is surfaced with the receipt intact:
an interrupted or timed-out job may still be running on the fleet, and
submitting it again would pay for it twice.
"""

from __future__ import annotations

import json
import math
import re
import shutil
import subprocess
import tarfile
import threading
import time
from dataclasses import dataclass, field
from itertools import chain
from pathlib import Path

from . import checkpoint as checkpoint_mod
from . import fmax as fmax_mod
from . import report as report_mod
from . import runner as runner_mod
from .klt_submit import (
    error_envelope, preflight_batch, resolve_klt, submit_with_capacity_retry,
    terminal_capacity_diagnostic,
)
from .klt_waveform import WaveformRowError, read_klt_waveform

#: Executor name accepted by `run_fmax.py --executor`.
BATCH_EXECUTOR = "batch"

#: `klt sim` exit codes that still carry a usable report (0 pass, 3 a declared
#: limit failed; this campaign declares no limits, but 3 is harmless).
_USABLE_EXIT = (0, 3)

#: Seconds `klt sim` itself waits for fleet capacity before reporting a launch
#: refusal (request field `batch.capacity_wait_s`; the `--wait-for-capacity`
#: flag overrides it). The fleet is vCPU-budgeted and shared, so a burst of
#: submissions is refused with `batch_no_capacity` and never runs unless the
#: submit waits. Waiting inside `klt sim` re-launches the same job with
#: jittered backoff across the launch pools, while the harness-level retry
#: below resubmits the whole command, so both layers are kept.
CAPACITY_WAIT_S = 600.0

#: Job-level diagnostic codes meaning the FLEET lost the job rather than the
#: circuit failing: the Spot instance was reclaimed mid-run, so no corner of
#: the job produced a simulator result. The work is gone, not wrong, and
#: re-launching the identical request is the documented recovery. Observed on
#: this campaign at job klt-sim-f811a606a6bb (2026-11-14): one reclaim out of
#: three groups aborted the whole run, which over the declared 225-cell grid
#: (45 stage-1 jobs) makes a completed campaign a coin flip.
INTERRUPT_CODES = ("batch_job_interrupted", "batch_job_lost")
#: How many times a group whose job was reclaimed is re-launched, and the wait
#: between attempts. A reclaim is never read as an electrical verdict.
INTERRUPT_RETRIES = 3
INTERRUPT_WAIT_S = 60.0


def is_job_interruption(text: str) -> bool:
    """True when a job-level failure is the fleet losing the job (Spot reclaim)
    rather than a simulator or circuit outcome. Re-launching is then safe: no
    corner of the job produced a result to contradict."""
    return any(c in text for c in INTERRUPT_CODES)

NET_NAME = "body.spice"
REQUEST_NAME = "request.json"

#: Hex characters of the (body, request) fingerprint kept in a group cache
#: directory's name (issue #541). 48 bits make an accidental collision
#: between successive runs of one group negligible; the full digest is not
#: needed because the directory pairs the fingerprint with the request it
#: was computed from.
FINGERPRINT_LEN = 12
_XSCHEM_PATH_COMMENT = re.compile(r"^\*\*[ \t]+(?:sch|sym)_path:[ \t]+\S.*$", re.M)


def group_fingerprint(body: str, request_text: str) -> str:
    """Deterministic fingerprint of the (body, request) pair a group's cache
    directory is keyed on (issue #541). Each input enters as its own SHA-256
    digest, so the pair has exactly one encoding whatever the inputs contain:
    two fixed-length hex strings concatenated and re-hashed. Any change to
    the netlist body or to the serialized request -- corner set, criterion
    window, timeout, save mode, stimulus coupling -- turns the key cold."""
    return report_mod.sha256_bytes(
        (report_mod.sha256_bytes(body.encode())
         + report_mod.sha256_bytes(request_text.encode())).encode()
    )


#: `klt sim`'s submit receipt, written into the `-o` directory right after a
#: launch succeeds and before the first poll, so it survives a client that
#: dies while polling. It names the fleet job and binds it to the request
#: and the deck that were submitted (issue #765).
RECEIPT_NAME = "batch-receipt.json"
#: A job id is one command-line token (`--attach <job_id>`).
_JOB_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*\Z")
#: `batch` request fields klt leaves out of a receipt's `request_sha256`
#: because they never change what the job computes.
_SUBMISSION_ONLY_BATCH_FIELDS = ("capacity_wait_s", "max_concurrent_jobs")
#: Top-level `error.code` of `klt sim --attach` for a job id with no
#: `job.json` in the bucket: never submitted, wrong bucket/profile/region, or
#: expired. klt 0.10.0 reserved the code for that plain "not found" answer;
#: older clients answered a credentials or throttling failure the same way,
#: so on them it proves nothing (klt 0.10.0 changelog, its issue #5613).
ATTACH_JOB_GONE_CODE = "batch_unknown_job"
ATTACH_TRUSTED_KLT = (0, 10, 0)
#: What the handoff archive carries per receipt-bearing group directory,
#: relative to it: the inputs a re-attach validates, and the receipt that
#: names the job. Reports and simulator outputs are re-collected, not carried.
HANDOFF_MEMBERS = (REQUEST_NAME, NET_NAME, "out/" + RECEIPT_NAME)
_UNPROBED = object()


def receipt_request_sha256(request: dict) -> str:
    """The digest `klt sim` records as a submit receipt's `request_sha256`:
    canonical JSON (sorted keys, compact separators) of the request without
    the submission-only `batch` fields."""
    batch = request.get("batch")
    if batch == {}:
        request = {k: v for k, v in request.items() if k != "batch"}
    elif isinstance(batch, dict) and any(k in batch for k in _SUBMISSION_ONLY_BATCH_FIELDS):
        kept = {k: v for k, v in batch.items() if k not in _SUBMISSION_ONLY_BATCH_FIELDS}
        request = ({**request, "batch": kept} if kept
                   else {k: v for k, v in request.items() if k != "batch"})
    return report_mod.sha256_bytes(
        json.dumps(request, sort_keys=True, separators=(",", ":")).encode())


def klt_version_tuple(text: str) -> tuple | None:
    """The `x.y.z` in `klt --version`'s output, else None. A dev build's
    suffix is ignored (`0.10.1.dev779+g2a47560fb31d` is 0.10.1)."""
    m = re.search(r"(\d+)\.(\d+)\.(\d+)", text or "")
    return tuple(int(x) for x in m.groups()) if m else None


def read_receipt(gdir: Path):
    """klt's submit receipt in a group directory; None when it is absent,
    unreadable or not a JSON object."""
    try:
        receipt = json.loads((gdir / "out" / RECEIPT_NAME).read_bytes())
    except (OSError, ValueError):
        return None
    return receipt if isinstance(receipt, dict) else None


def receipt_job_id(gdir: Path, body: str, request_text: str) -> tuple:
    """Identify the job bound to these inputs, including on a local report hit."""
    receipt = read_receipt(gdir)
    if receipt is None:
        return None, f"no readable submit receipt under out/{RECEIPT_NAME}"
    job_id = receipt.get("job_id")
    if not isinstance(job_id, str) or not _JOB_ID_RE.fullmatch(job_id):
        return None, "the submit receipt names no job id"
    if receipt.get("request_sha256") != receipt_request_sha256(json.loads(request_text)):
        return None, "the submit receipt was not written for the saved request"
    if receipt.get("netlist_sha256") != report_mod.sha256_bytes(body.encode()):
        return None, "the submit receipt was not written for the saved netlist"
    return job_id, ""


def handoff_job_id(gdir: Path, body: str, request_text: str) -> tuple:
    """Attach only with the exact files the job was submitted with."""
    for name, text in ((REQUEST_NAME, request_text), (NET_NAME, body)):
        try:
            saved = (gdir / name).read_bytes()
        except OSError:
            return None, f"saved {name} is missing"
        if saved != text.encode():
            return None, f"saved {name} is not the group's current input"
    return receipt_job_id(gdir, body, request_text)


def handoff_groups(cache_dir: Path) -> list:
    """`[(group directory, job id)]` for every group under a cache root whose
    submit receipt names a job -- collected or not, since a collected job is
    re-collected by the same attach. A group that never launched has no
    receipt and cannot be re-collected."""
    found = []
    for gdir in sorted(p for p in Path(cache_dir).iterdir() if p.is_dir()):
        job_id = (read_receipt(gdir) or {}).get("job_id")
        if isinstance(job_id, str) and _JOB_ID_RE.fullmatch(job_id):
            found.append((gdir.name, job_id))
    return found


def write_handoff(cache_dir: Path, dest: Path) -> list:
    """Archive the receipt-bearing groups of `cache_dir` for another host
    (see `HANDOFF_MEMBERS`), each under its path relative to the cache root,
    so extracting the archive under a new `--klt-cache` root is the whole
    handoff. -> `handoff_groups(cache_dir)`, the groups included."""
    groups = handoff_groups(cache_dir)
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    partial = dest.with_name(dest.name + ".partial")
    with tarfile.open(partial, "w:gz") as tar:
        for name, _job_id in groups:
            for member in HANDOFF_MEMBERS:
                tar.add(Path(cache_dir) / name / member, arcname=f"{name}/{member}")
    partial.replace(dest)
    return groups


class KltBatchError(RuntimeError):
    """The batch route could not produce evidence. Aborts the campaign; the
    message carries the diagnostic verbatim for the PR/issue."""


@dataclass
class Group:
    n: int
    supply_v: float
    freqs: dict = field(default_factory=dict)  # freq_hz -> DUT index
    processes: list = field(default_factory=list)
    temps: list = field(default_factory=list)
    needed: set = field(default_factory=set)  # (process, temp_c) pairs a request wants
    chunk: int = 0

    @property
    def key(self) -> str:
        # The cache dir keys collected reports by group key, and reuse trusts
        # the key blindly (`report.json` is_file()). The key therefore has to
        # identify the group's MEMBERSHIP, not just its chunk index: changing
        # `chunk_size` re-slices the same frequencies into different groups
        # that would otherwise collide on `c<k>` and silently reuse a report
        # whose waveform DUT `k` is a different frequency (measured 2026-11-19,
        # #244: the N=25 campaign moved to --chunk-size 2 for the fleet's
        # 3600 s whole-job ceiling). The hash is over the member frequencies
        # only -- supply and N are already in the prefix.
        members = ",".join(str(f) for f in sorted(self.freqs))
        tag = report_mod.sha256_bytes(members.encode())[:8]
        return f"n{self.n}_{self.supply_v:.2f}v_c{self.chunk}_{tag}"

    @property
    def excluded(self) -> list:
        """Process x temperature pairs of the axes' product that nobody asked for."""
        return [{"process": p, "temperature_c": t}
                for p in self.processes for t in self.temps if (p, t) not in self.needed]


# --------------------------------------------------------------------------- #
# netlist body
# --------------------------------------------------------------------------- #

_LIB_RE = re.compile(r"^\.lib\s+\S*sky130\.lib\.spice\s+\w+\s*$", re.IGNORECASE)
_END_RE = re.compile(r"^\.end\s*$", re.IGNORECASE)


def build_body(netlist_text: str, manifest: dict, spec, group: Group) -> tuple:
    """(body_text, {freq_hz: ProbePlan}) for one group.

    Starts from the unpatched testbench netlist, sets the supply with the
    manifest's `supply_pattern`, removes the testbench's single CLK/RESETB
    sources, the process `.lib` card (klt owns the process axis) and `.end`,
    and replaces the one DUT instance by one copy per probe frequency.
    """
    text = runner_mod._substitute_corner_and_supply(
        netlist_text, manifest, "tt", group.supply_v
    )
    lines = text.splitlines()
    dut_idx = [
        i for i, l in enumerate(lines)
        if l[:1] in "Xx" and {"CLK", "RESETB", "FBCLK"} <= set(l.split())
    ]
    if len(dut_idx) != 1:
        raise fmax_mod.FmaxError(
            f"expected exactly one DUT instance with CLK/RESETB/FBCLK, found {len(dut_idx)}"
        )
    dut_tokens = lines[dut_idx[0]].split()
    for net in ("CLK", "RESETB", "FBCLK"):
        if dut_tokens.count(net) != 1:
            raise fmax_mod.FmaxError(f"DUT instance must connect {net} exactly once")

    plans, block, saves = {}, [], []
    for freq, k in sorted(group.freqs.items(), key=lambda kv: kv[1]):
        plan = fmax_mod.stimulus_for(spec, group.n, freq, group.supply_v)
        plans[freq] = plan
        toks = [{"CLK": f"CLK_{k}", "RESETB": f"RESETB_{k}", "FBCLK": f"FBCLK_{k}"}.get(t, t)
                for t in dut_tokens]
        toks[0] = f"{dut_tokens[0]}_{k}"
        block += [
            " ".join(toks),
            f"VCLK_{k} CLK_{k} GND {plan.clk_card}",
            f"VRST_{k} RESETB_{k} GND {plan.reset_card}",
        ]
        saves.append(f"v(fbclk_{k})")

    out = []
    n_clk = n_rst = 0
    for i, l in enumerate(lines):
        if i == dut_idx[0]:
            out += block
        elif fmax_mod._CLK_SRC_RE.match(l):
            n_clk += 1
        elif fmax_mod._RST_SRC_RE.match(l):
            n_rst += 1
        elif _LIB_RE.match(l) or _END_RE.match(l.strip()):
            continue
        else:
            out.append(l)
    if n_clk != 1 or n_rst != 1:
        raise fmax_mod.FmaxError(
            f"expected one CLK pulse and one RESETB pwl source, found {n_clk} and {n_rst}"
        )
    out.append(".save " + " ".join(saves))
    return "\n".join(out) + "\n", plans


def build_request(spec, group: Group, stop_s: float, *, timeout_s: int,
                  max_workers: int) -> dict:
    """The `klt sim` request for one group (netlist referenced as NET_NAME)."""
    n_dut = len(group.freqs)
    req = {
        "netlist": NET_NAME,
        "engine": "ngspice",
        "backend": "batch",
        "models": {"pdk": "sky130A", "lib": "libs.tech/combined/sky130.lib.spice"},
        "corners": {
            "process": list(group.processes),
            "temperature_c": list(group.temps),
        },
        "analysis": {
            "kind": "tran",
            "args": f"{fmax_mod._si(spec.criterion.tran_step_s)} {stop_s * 1e9 * 1.000001:.7g}n",
        },
        "measurements": [
            {"name": f"fbclk_{k}_max", "spice": f".meas tran fbclk_{k}_max MAX v(fbclk_{k})",
             "unit": "V"}
            for k in range(n_dut)
        ],
        "options": {
            "timeout_s": timeout_s,
            "keep_artifacts": True,
            "waveforms": True,
            "max_workers": max_workers,
            # `build_body` emits `.save v(fbclk_0) ... v(fbclk_k)`: the reducer
            # reads only those output traces, and the `.meas` cards name only
            # those nodes. klt's default `save_mode: "all"` emits a generated
            # `save all` that SUPERSEDES that card, so every internal node of
            # every DUT copy lands in the ASCII rawfile -- measured at 7.9 GB
            # for ONE corner of one 4-DUT group (job klt-sim-70bcac3db8d5,
            # 2026-11-14), i.e. multiple TB over the declared 225-cell grid.
            # "netlist" hands the saved set back to the body's own `.save`.
            "save_mode": "netlist",
        },
        # The fleet runner image pins an older klt than a current client; the
        # request uses only options that older runner implements (corners,
        # tran, .meas, waveforms, artifacts), so skew is warned, not enforced.
        "batch": {"runner_version_check": "warn",
                  "capacity_wait_s": CAPACITY_WAIT_S},
    }
    if group.excluded:
        req["exclude"] = group.excluded
    return req


# --------------------------------------------------------------------------- #
# reduction (PDK-free, testable with a synthetic report)
# --------------------------------------------------------------------------- #


def clip_trace(times: list, values: list, stop_s: float) -> tuple:
    """Cut a trace to [0, stop_s], interpolating the value at stop_s."""
    if not times or times[-1] <= stop_s:
        return times, values
    t_out, v_out = [], []
    for i, t in enumerate(times):
        if t <= stop_s:
            t_out.append(t)
            v_out.append(values[i])
        else:
            t0, v0 = times[i - 1], values[i - 1]
            frac = (stop_s - t0) / (t - t0) if t > t0 else 0.0
            if t0 < stop_s:
                t_out.append(stop_s)
                v_out.append(v0 + frac * (values[i] - v0))
            break
    return t_out, v_out


def corner_dir_key(process: str, temp_c: float) -> str:
    return f"{process}_{temp_c:g}C"


def find_corner(report: dict, process: str, temp_c: float):
    for c in report.get("corners", []):
        if c.get("process") == process and abs(float(c.get("temperature_c")) - temp_c) < 1e-9:
            return c
    return None


def job_level_failure(report: dict) -> str | None:
    """A message when the report shows the job itself did not run (no usable
    simulator result for any corner), else None."""
    corners = report.get("corners") or []
    if not corners:
        error = report.get("error")
        err = error.get("message") if isinstance(error, dict) else error
        err = err or "no corners in report"
        return f"no usable report: {err}"
    if not isinstance(corners, list):
        return None
    job_codes = []
    for c in corners:
        if not isinstance(c, dict):
            return None
        diagnostics = c.get("diagnostics") or []
        if not isinstance(diagnostics, list):
            return None
        for d in diagnostics:
            if isinstance(d, dict) and str(d.get("code", "")).startswith("batch_"):
                job_codes.append(d)
    if len(job_codes) >= len(corners):
        return "; ".join(sorted({f"{d['code']}: {d.get('message', '')}" for d in job_codes}))
    return None


_SIMULATOR_TROUBLE = ("error", "inconclusive", "not_checked")
_COMPLETED_CORNER = ("pass", "fail")


def artifact_path(path, gdir: Path):
    if not isinstance(path, str) or not path or "\0" in path:
        return None
    p = Path(path)
    for base in (Path.cwd(), gdir, gdir / "out"):
        candidate = base / p
        try:
            if candidate.is_file():
                return candidate
        except OSError:
            continue
    return None


def validate_report(report, group: Group, gdir: Path, expected_job_id: str | None,
                    *, for_reuse: bool = False) -> str | None:
    """Raise for an incomplete collection or return the fleet failure diagnostic.
    Freshly collected malformed samples can still be graded per corner (#602).
    Re-collect them on a later run instead of reusing that report.
    """
    if not isinstance(report, dict) or not isinstance(report.get("corners"), list):
        raise ValueError("expected a report object with a corners array")
    environment = report.get("environment", {})
    if not isinstance(environment, dict) or not isinstance(environment.get("remote", {}), dict):
        raise ValueError("invalid report environment")
    seen = set()
    for corner in report["corners"]:
        if not isinstance(corner, dict):
            raise ValueError("expected a corner object")
        process, temp = corner.get("process"), corner.get("temperature_c")
        try:
            valid_temp = type(temp) in (int, float) and math.isfinite(temp)
        except OverflowError:
            valid_temp = False
        if not isinstance(process, str) or not valid_temp:
            raise ValueError("invalid corner process or temperature")
        if (process, temp) in seen:
            raise ValueError(f"duplicate record for corner {process} {temp}C")
        seen.add((process, temp))
        status = corner.get("status")
        if status not in _COMPLETED_CORNER + _SIMULATOR_TROUBLE:
            raise ValueError(f"unsupported status {status!r} for corner {process} {temp}C")
        diagnostics = corner.get("diagnostics", [])
        if not isinstance(diagnostics, list) or any(not isinstance(d, dict) for d in diagnostics):
            raise ValueError(f"invalid diagnostics for corner {process} {temp}C")
        if not isinstance(corner.get("artifacts", {}), dict):
            raise ValueError(f"invalid artifacts for corner {process} {temp}C")
    if not report["corners"]:
        raise ValueError("no corner records in report")
    # Job-level failures can omit the id. Preserve their fleet diagnostics.
    failure = job_level_failure(report)
    reported_job = environment.get("remote", {}).get("job_id")
    if not failure and expected_job_id is not None and reported_job != expected_job_id:
        raise ValueError(f"report names job {reported_job!r}, expected {expected_job_id!r}")

    for process, temp_c in sorted(group.needed):
        corner = find_corner(report, process, temp_c)
        where = f"corner {process} {temp_c:g}C"
        if corner is None:
            raise ValueError(f"no usable record for {where}")
        if corner["status"] in _COMPLETED_CORNER:
            complete = _check_corner_artifacts(corner.get("artifacts", {}), group, gdir, where)
            if for_reuse and not complete:
                raise ValueError(f"incomplete waveform samples for {where}")

    return failure


def _check_corner_artifacts(artifacts, group: Group, gdir: Path, where: str) -> bool:
    log = artifact_path(artifacts.get("log"), gdir)
    if log is None:
        raise ValueError(f"missing log for {where}")
    try:
        with log.open("rb") as stream:
            stream.read(1)
    except OSError as exc:
        raise ValueError(f"unreadable log for {where}: {exc}") from exc

    wave = artifact_path(artifacts.get("waveform"), gdir)
    if wave is None:
        raise ValueError(f"missing waveform for {where}")
    try:
        names, points = read_klt_waveform(wave)
        if names[:1] != ["time"]:
            raise ValueError("missing time column")
        columns = [0] + [names.index(f"v(fbclk_{k})") for k in group.freqs.values()]
        if any(type(row[col]) not in (float, int) or not math.isfinite(row[col])
               for row in points for col in columns):
            raise ValueError("non-numeric or non-finite sample")
        return bool(points)
    except WaveformRowError:
        # The reducer reports this corner as INCONCLUSIVE and grades its peers.
        return False
    except (OSError, ValueError, KeyError, TypeError, OverflowError) as exc:
        raise ValueError(f"unreadable waveform for {where}: {exc}") from exc


def save_collected_report(report, group: Group, gdir: Path, job_id: str | None,
                          *, attached: bool, refusal: str | None = None) -> str | None:
    source = f"klt sim --attach {job_id}" if attached else "klt sim"
    try:
        failure = validate_report(report, group, gdir, job_id)
    except ValueError as exc:
        detail = f"{exc}; {refusal}" if refusal else str(exc)
        raise KltBatchError(f"{gdir.name}: {source}: incomplete report, not cached: {detail}") from exc
    if failure and attached:
        raise KltBatchError(f"{gdir.name}: {source}: the job produced no usable "
                            f"corner results: {failure}")
    (gdir / "report.json").write_text(json.dumps(report, indent=1, sort_keys=True) + "\n")
    return failure


class CornerWaveform:
    """One group-corner's waveform, read and validated once during reduction
    (issue #774): the first probe to reach the read
    decodes the file and the rest of the corner's probes reuse it. A file that
    could not be read keeps the reason in `error`, so every probe reports the
    same unreadable waveform. The reducer drops the object once that corner's
    probes are graded, which releases the samples."""

    def __init__(self, path):
        self.path = Path(path)
        self.names = self.points = None
        self.error: str | None = None
        self._decoded = False

    def decode(self) -> None:
        if self._decoded:
            return
        self._decoded = True
        try:
            self.names, self.points = read_klt_waveform(self.path)
        except (OSError, ValueError, KeyError) as e:
            self.error = str(e)


def judge_corner_probe(corner, waveform: CornerWaveform | None, k: int, plan, spec) -> fmax_mod.ProbeVerdict:
    """Verdict for DUT `k` in one corner's waveform: simulator trouble ->
    INCONCLUSIVE; a completed trace -> the per-period criterion. `waveform` is
    the corner's shared read, decoded by the first probe to get this far."""
    if corner is None:
        return fmax_mod.ProbeVerdict(fmax_mod.INCONCLUSIVE, "corner missing from the report")
    if corner.get("status") in _SIMULATOR_TROUBLE:
        diag = "; ".join(f"{d.get('code')}: {d.get('message', '')}"
                         for d in corner.get("diagnostics") or []) or corner.get("status")
        return fmax_mod.ProbeVerdict(fmax_mod.INCONCLUSIVE, f"simulator: {diag}")
    if waveform is None or not waveform.path.is_file():
        return fmax_mod.ProbeVerdict(fmax_mod.INCONCLUSIVE, "no waveform artifact for the corner")
    waveform.decode()
    if waveform.error is not None:
        return fmax_mod.ProbeVerdict(fmax_mod.INCONCLUSIVE, f"unreadable waveform: {waveform.error}")
    try:
        col = waveform.names.index(f"v(fbclk_{k})")
        times = [p[0] for p in waveform.points]
        values = [p[col] for p in waveform.points]
    except ValueError as e:
        return fmax_mod.ProbeVerdict(fmax_mod.INCONCLUSIVE, f"unreadable waveform: {e}")
    times, values = clip_trace(times, values, plan.tran_stop_s)
    return fmax_mod.classify_waveform(
        times, values, plan,
        threshold_frac=spec.criterion.threshold_frac,
        hysteresis_frac=spec.criterion.hysteresis_frac,
    )


# --------------------------------------------------------------------------- #
# the backend
# --------------------------------------------------------------------------- #


@dataclass
class ProbeResult:
    cell: object
    idx: int
    freq: float
    probe_id: str
    plan: object
    verdict: object
    netlist_sha256: str
    log_file: str
    log_sha256: str | None
    extra: dict


class KltBatchBackend:
    """Runs [(cell, grid_index, freq)] request lists through `klt sim`."""

    name = BATCH_EXECUTOR
    _artifact = staticmethod(artifact_path)  # also used by the lock-timing harness

    def __init__(self, *, spec, manifest, work_dir: Path, cache_dir: Path | None = None,
                 klt: str | None = None, runner=None, log=print, max_jobs: int = 2,
                 chunk_size: int = 4, capacity_retries: int = 30,
                 capacity_wait_s: float = 120.0, sleep=time.sleep,
                 interrupt_retries: int = INTERRUPT_RETRIES,
                 interrupt_wait_s: float = INTERRUPT_WAIT_S, repo_root=None):
        self.spec, self.manifest = spec, manifest
        #: The checkout root xschem's path comments are made relative to
        #: before the deck is fingerprinted and submitted (issue #765).
        self.repo_root = repo_root
        self.work_dir = Path(work_dir)
        self.cache_dir = Path(cache_dir) if cache_dir else self.work_dir / "klt"
        self.klt = resolve_klt(klt)
        self.runner = runner or subprocess.run  # injectable for tests
        self.log = log
        self.max_jobs = max(1, max_jobs)
        self.chunk_size = max(1, chunk_size)
        self.capacity_retries, self.capacity_wait_s, self.sleep = capacity_retries, capacity_wait_s, sleep
        self.interrupt_retries, self.interrupt_wait_s = interrupt_retries, interrupt_wait_s
        self._lock = threading.Lock()
        self.jobs: list = []  # per-group provenance
        self._client_version = _UNPROBED

    # -- preflight ------------------------------------------------------- #

    def preflight(self) -> None:
        preflight_batch(self.klt, error_cls=KltBatchError)

    # -- grouping -------------------------------------------------------- #

    def _groups(self, requests) -> list:
        """Group requests into jobs: per (N, supply), the requested frequencies
        sorted ascending and cut into chunks of at most `chunk_size` DUT copies
        (a chunk's transient runs to its slowest probe's window, so neighbours
        in frequency waste the least simulated time)."""
        by_key: dict = {}
        for cell, _idx, freq in requests:
            by_key.setdefault((cell.modulus.n, cell.point.supply_v), set()).add(freq)
        groups = []
        for (n, supply), freqs in sorted(by_key.items()):
            ordered = sorted(freqs)
            for c, lo in enumerate(range(0, len(ordered), self.chunk_size)):
                g = Group(n=n, supply_v=supply, chunk=c)
                for k, f in enumerate(ordered[lo:lo + self.chunk_size]):
                    g.freqs[f] = k
                groups.append(g)
        index = {}
        for g in groups:
            for f in g.freqs:
                index[(g.n, g.supply_v, f)] = g
        for cell, _idx, freq in requests:
            g = index[(cell.modulus.n, cell.point.supply_v, freq)]
            g.needed.add((cell.point.corner, cell.point.temp_c))
            if cell.point.corner not in g.processes:
                g.processes.append(cell.point.corner)
            if cell.point.temp_c not in g.temps:
                g.temps.append(cell.point.temp_c)
        return groups, index

    # -- one group ------------------------------------------------------- #

    def _run_group(self, group: Group, netlist_text: str, stage_no: int) -> dict:
        # xschem writes this checkout's absolute paths into `** sch_path:` /
        # `** sym_path:` comments. They are not electrical, but they would
        # otherwise reach the submitted deck and its cache key, so the same
        # DUT from another checkout root would never match a handed-off
        # receipt (issue #765). The comments are rewritten relative to the
        # checkout, as the checkpoint fingerprint does.
        netlist_text = checkpoint_mod.canonical_netlist_text(netlist_text, self.repo_root)
        body, plans = build_body(netlist_text, self.manifest, self.spec, group)
        stop = max(p.tran_stop_s for p in plans.values())
        crit = self.spec.criterion
        n_dut = len(group.freqs)
        # Fleet ngspice measured ~1.3 s of wall per simulated ns per DUT copy;
        # budget 3x that (and never less than the manifest's per-probe timeout).
        timeout_s = min(max(crit.timeout_s, int(4.0 * stop * 1e9 * n_dut)), 8 * 3600)
        req = build_request(
            self.spec, group, stop, timeout_s=timeout_s,
            max_workers=max(1, len(group.needed)),
        )
        req["batch"]["poll_timeout_s"] = timeout_s + 3600
        request_text = json.dumps(req, indent=1, sort_keys=True) + "\n"
        # The cache key fingerprints everything the job ran: the body above
        # and the complete request, poll timeout included (issue #541). A
        # manifest/spec change that alters either therefore starts cold
        # instead of reusing a report collected under the old inputs while
        # stamping it with the freshly rebuilt body's hash. Directories from
        # before the fingerprint (`s1_n25_1.80v_c0`) lack it, never match,
        # and keep their collected evidence on disk.
        prefix = f"s{stage_no}_{group.key}_"
        fresh_dir = self.cache_dir / (prefix + group_fingerprint(body, request_text)[:FINGERPRINT_LEN])
        legacy = self._legacy_group_inputs(fresh_dir, prefix, body, request_text)
        for gdir, submitted_body in chain(((fresh_dir, body),), legacy):
            gkey = gdir.name
            report_path = gdir / "report.json"
            try:
                report = json.loads(report_path.read_bytes())
                expected_id, _ = receipt_job_id(gdir, submitted_body, request_text)
                reusable = validate_report(report, group, gdir, expected_id, for_reuse=True) is None
            except (OSError, ValueError):
                reusable = False
            if reusable:
                self.log(f"  {gkey}: reusing collected report {report_path}")
                collected_by = "reuse"
                # Keep exported evidence consistent with the report's fingerprint.
                for name, text in ((NET_NAME, submitted_body), (REQUEST_NAME, request_text)):
                    path = gdir / name
                    try:
                        current = path.read_bytes()
                    except OSError:
                        current = None
                    if current != text.encode():
                        path.write_bytes(text.encode())
                break
            # No usable report, but the directory may still name a job the
            # fleet holds. Attach with the exact deck bound to the receipt.
            job_id, why = handoff_job_id(gdir, submitted_body, request_text)
            if job_id:
                report = self._attach(gdir, gkey, job_id, timeout_s, group)
                if report is not None:
                    collected_by = "attach"
                    break
            elif (gdir / "out" / RECEIPT_NAME).exists():
                self.log(f"  {gkey}: submit receipt not trusted ({why})")
        else:
            gdir, gkey, submitted_body = fresh_dir, fresh_dir.name, body
            gdir.mkdir(parents=True, exist_ok=True)
            (gdir / NET_NAME).write_bytes(body.encode())
            (gdir / REQUEST_NAME).write_bytes(request_text.encode())
            report, failure = self._submit(group, gdir, gkey, timeout_s, body, request_text)
            if failure:
                raise KltBatchError(f"{gkey}: batch job produced no usable corner results: {failure}")
            collected_by = "submit"
        remote = (report.get("environment") or {}).get("remote") or {}
        with self._lock:
            self.jobs.append({
                "group": gkey, "stage": stage_no, "modulus": group.n, "supply_v": group.supply_v,
                "dut_count": n_dut, "job_id": remote.get("job_id"),
                "instance_type": remote.get("instance_type"),
                "lifecycle": remote.get("lifecycle"),
                "runner_klt_version": remote.get("runner_klt_version"),
                "client_klt_version": remote.get("client_klt_version"),
                "engine_version": (report.get("environment") or {}).get("engine_version"),
                "netlist_sha256": report_mod.sha256_bytes(submitted_body.encode()),
                "collected_by": collected_by,
                "dir": gkey,
            })
        return {"report": report, "plans": plans, "body": submitted_body, "gdir": gdir,
                "job_id": remote.get("job_id")}

    def _legacy_group_inputs(self, fresh_dir: Path, prefix: str, body: str, request_text: str):
        """Find pre-canonicalization entries for the same electrical deck.

        Search only this group's fingerprinted directories. The old digest
        hashes the original body, so a checkout change cannot be verified
        using the current checkout's path prefix.
        """
        electrical_body = _XSCHEM_PATH_COMMENT.sub("", body)
        for gdir in sorted(self.cache_dir.glob(prefix + "?" * FINGERPRINT_LEN)):
            if gdir == fresh_dir or not gdir.is_dir():
                continue
            try:
                if (gdir / REQUEST_NAME).read_bytes() != request_text.encode():
                    continue
                saved_body = (gdir / NET_NAME).read_bytes().decode()
            except (OSError, UnicodeError):
                continue
            if (_XSCHEM_PATH_COMMENT.sub("", saved_body) == electrical_body
                    and gdir.name == prefix + group_fingerprint(saved_body, request_text)[:FINGERPRINT_LEN]):
                yield gdir, saved_body

    def _submit(self, group: Group, gdir: Path, gkey: str, timeout_s: int,
                body: str, request_text: str) -> tuple:
        """Submit and collect the group's report, including job-level failures."""
        # A Spot reclaim loses the job without producing any corner result,
        # so re-launching the identical request is safe and is the only way
        # a 45-job campaign finishes. Every other job-level failure, and
        # every per-corner outcome, is left exactly as the fleet reported it.
        attempt = 0
        while True:
            self.log(f"  {gkey}: submitting {len(group.freqs)} DUT(s) x "
                     f"{len(group.needed)} corner(s) to the batch fleet")
            cmd = [self.klt, "sim", str(gdir / REQUEST_NAME), "-o", str(gdir / "out"),
                   "--backend", "batch", "--format", "json"]
            try:
                proc, _ = submit_with_capacity_retry(
                    cmd, runner=self.runner, timeout=timeout_s + 3600 + 1800,
                    usable_exit=_USABLE_EXIT, retries=self.capacity_retries,
                    wait_s=self.capacity_wait_s, sleep=self.sleep, log=self.log,
                    label=f"  {gkey}")
            except (OSError, subprocess.TimeoutExpired) as e:
                raise KltBatchError(f"{gkey}: klt sim did not complete: {e}") from e
            (gdir / "stderr.log").write_text(proc.stderr or "")
            try:
                report = json.loads(proc.stdout)
            except ValueError:
                refusal = terminal_capacity_diagnostic(proc, _USABLE_EXIT)
                raise KltBatchError(
                    f"{gkey}: klt sim exit {proc.returncode} with no JSON report: "
                    f"{refusal or (proc.stderr or proc.stdout or '').strip()[-1500:]}"
                ) from None
            has_corners = isinstance(report, dict) and bool(report.get("corners"))
            refusal = terminal_capacity_diagnostic(
                proc, _USABLE_EXIT, has_results=has_corners,
                job_failure=job_level_failure(report) if has_corners else None)
            if proc.returncode not in _USABLE_EXIT and isinstance(report, dict) and not has_corners:
                raise KltBatchError(
                    f"{gkey}: klt sim exit {proc.returncode}: "
                    f"{refusal or json.dumps(report.get('error', report))[:1500]}"
                )
            job_id, _ = receipt_job_id(gdir, body, request_text)
            failure = save_collected_report(report, group, gdir, job_id, attached=False, refusal=refusal)
            if (failure and attempt < self.interrupt_retries
                    and is_job_interruption(failure)):
                attempt += 1
                self.log(f"  {gkey}: fleet lost the job ({failure[:200]}); "
                         f"re-launch {attempt}/{self.interrupt_retries} in "
                         f"{self.interrupt_wait_s:g}s")
                self.sleep(self.interrupt_wait_s)
                continue
            if refusal and failure:  # refused in the corner diagnostics
                failure = f"{refusal}; {failure}"
            return report, failure

    # -- re-collecting a submitted job (issue #765) ----------------------- #

    def _attach(self, gdir: Path, gkey: str, job_id: str, timeout_s: int,
                group: Group) -> dict | None:
        """Re-collect the job a group's submit receipt names (`klt sim
        --attach`, which uploads and launches nothing) -> its report, or
        None only when the client confirms the job is gone. Every other
        outcome raises with the diagnostic and leaves the receipt in place:
        the job may still be running on the fleet, so the same id can be
        retried and nothing is submitted twice."""
        cmd = [self.klt, "sim", str(gdir / REQUEST_NAME), "-o", str(gdir / "out"),
               "--backend", "batch", "--format", "json", "--attach", job_id]
        self.log(f"  {gkey}: re-attaching to batch job {job_id} from its submit receipt")
        try:
            proc = self.runner(cmd, capture_output=True, text=True, timeout=timeout_s + 3600 + 1800)
        except (OSError, subprocess.TimeoutExpired) as e:
            raise KltBatchError(f"{gkey}: klt sim --attach {job_id} did not complete: {e}") from e
        (gdir / "stderr.log").write_text(proc.stderr or "")
        report = None
        try:
            doc = json.loads(proc.stdout or "")
            if isinstance(doc, dict) and doc.get("corners"):
                report = doc
        except ValueError:
            pass
        if report is None:
            err = error_envelope(proc.stderr) or error_envelope(proc.stdout) or {}
            if (proc.returncode != 0 and err.get("code") == ATTACH_JOB_GONE_CODE
                    and self.trusts_job_gone_code()):
                self.log(f"  {gkey}: batch job {job_id} is gone ({ATTACH_JOB_GONE_CODE}); "
                         "submitting afresh")
                return None
            detail = (json.dumps(err, sort_keys=True)[:1500] if err
                      else (proc.stderr or proc.stdout or "").strip()[-1500:])
            raise KltBatchError(
                f"{gkey}: klt sim --attach {job_id} exit {proc.returncode}: {detail}")
        # Only a report that is this job's and covers every corner the group
        # asked for is cached: a partial answer written here would be reused
        # forever. Raising leaves the receipt, so the next run attaches again.
        save_collected_report(report, group, gdir, job_id, attached=True)
        self.log(f"  {gkey}: collected batch job {job_id} by attach")
        return report

    def client_version(self) -> tuple | None:
        """The `klt` client's `x.y.z`, probed once through the runner; None
        when `klt --version` cannot be run or parsed."""
        with self._lock:
            if self._client_version is _UNPROBED:
                try:
                    proc = self.runner([self.klt, "--version"],
                                       capture_output=True, text=True, timeout=120)
                    text = (proc.stdout or "") + (proc.stderr or "")
                    # A failing probe's output is an error message, not a
                    # version answer, whatever numbers it mentions.
                    if proc.returncode != 0 or "klt" not in text.lower():
                        text = ""
                except (OSError, subprocess.TimeoutExpired):
                    text = ""
                self._client_version = klt_version_tuple(text.strip())
            return self._client_version

    def trusts_job_gone_code(self) -> bool:
        """True when `batch_unknown_job` from this client is a confirmed
        absence (`ATTACH_TRUSTED_KLT` or later). Never on an older client,
        where the same code also answered a transport failure, nor on one
        whose version cannot be read."""
        version = self.client_version()
        return version is not None and version >= ATTACH_TRUSTED_KLT

    # -- public ---------------------------------------------------------- #

    def run(self, requests, *, netlists, stage_no: int, probe_id) -> list:
        """Run requests -> [ProbeResult]. `netlists` maps N -> unpatched text."""
        import concurrent.futures

        self.preflight()
        groups, index = self._groups(requests)
        with concurrent.futures.ThreadPoolExecutor(max_workers=self.max_jobs) as pool:
            runs = list(pool.map(lambda g: self._run_group(g, netlists[g.n], stage_no), groups))
        run_of = {id(g): r for g, r in zip(groups, runs)}
        # Grade one group-corner at a time so its waveform is read once for all
        # of that corner's probes and released before the next corner's is
        # loaded (issue #774); the results still come back in request order.
        corners: dict = {}  # (group, process, temp) -> [(position, cell, idx, freq)]
        for pos, (cell, idx, freq) in enumerate(requests):
            group = index[(cell.modulus.n, cell.point.supply_v, freq)]
            key = (id(group), cell.point.corner, cell.point.temp_c)
            corners.setdefault(key, (group, []))[1].append((pos, cell, idx, freq))
        results: list = [None] * len(requests)
        for (_, process, temp_c), (group, probes) in corners.items():
            graded = self._grade_corner(run_of[id(group)], group, process, temp_c, probes, probe_id)
            for pos, result in graded:
                results[pos] = result
        return results

    def _grade_corner(self, run, group: Group, process: str, temp_c: float, probes: list,
                      probe_id) -> list:
        """[(request position, ProbeResult)] for the probes of one
        group-corner, judged against that corner's waveform, which is read
        once here and released on return (issue #774)."""
        report, plans, gdir = run["report"], run["plans"], run["gdir"]
        body_sha = report_mod.sha256_bytes(run["body"].encode())
        corner = find_corner(report, process, temp_c)
        wave, log_name, log_sha = None, "", None
        if corner is not None:
            arts = corner.get("artifacts") or {}
            path = self._artifact(arts.get("waveform"), gdir)
            if path:
                wave = CornerWaveform(path)
            lg = self._artifact(arts.get("log"), gdir)
            if lg and lg.is_file():
                log_name = f"{gdir.name}_{corner_dir_key(process, temp_c)}.log"
                shutil.copy2(lg, self.work_dir / log_name)
                log_sha = report_mod.sha256_file(lg)
        graded = []
        for pos, cell, idx, freq in probes:
            plan = plans[freq]
            verdict = judge_corner_probe(corner, wave, group.freqs[freq], plan, self.spec)
            graded.append((pos, ProbeResult(
                cell=cell, idx=idx, freq=freq, probe_id=probe_id(cell, freq), plan=plan,
                verdict=verdict, netlist_sha256=body_sha, log_file=log_name,
                log_sha256=log_sha,
                extra={"batch_job_id": run["job_id"], "batch_group": gdir.name,
                       "dut_index": group.freqs[freq]},
            )))
        return graded

    def provenance(self) -> dict:
        return {"executor": BATCH_EXECUTOR, "jobs": list(self.jobs)}

    def export_jobs(self, dest: Path) -> None:
        """Copy each group's request, body, report and stderr next to the record."""
        for j in self.jobs:
            src = self.cache_dir / j["dir"]
            dst = dest / j["dir"]
            dst.mkdir(parents=True, exist_ok=True)
            for name in (REQUEST_NAME, NET_NAME, "report.json", "stderr.log"):
                if (src / name).is_file():
                    shutil.copy2(src / name, dst / name)


def execution_note(prov: dict) -> str:
    jobs = prov.get("jobs") or []
    types = sorted({j.get("instance_type") or "?" for j in jobs})
    runners = sorted({str(j.get("runner_klt_version")) for j in jobs})
    clients = sorted({str(j.get("client_klt_version")) for j in jobs})
    engines = sorted({str(j.get("engine_version")) for j in jobs})
    return (
        f"executor: `batch` (`klt sim --backend batch`, S3 job contract), {len(jobs)} job(s), "
        f"instance_type: {', '.join('`%s`' % t for t in types)}, ngspice {', '.join(engines)}, "
        f"runner klt {', '.join(runners)} / client klt {', '.join(clients)}. Job ids and "
        "per-job requests/netlists are under this record's corners directory (`jobs/`). "
        "Each group runs one DUT copy per probe frequency in a single deck and each probe's "
        "trace is cut to its own planned window before the unchanged per-period criterion "
        "judges it; the process model library is the one baked into the fleet image "
        "(not the local pinned install), so the model identity is the image's."
    )
