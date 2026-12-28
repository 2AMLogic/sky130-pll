import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT))

from sim.harness import klt_submit as S  # noqa: E402

CAP = SimpleNamespace(returncode=1, stdout='{"error": "batch_no_capacity"}', stderr="")
OK = SimpleNamespace(returncode=0, stdout="{}", stderr="")
BAD = SimpleNamespace(returncode=2, stdout="", stderr="boom")


def result(returncode=1, stdout="", stderr=""):
    return SimpleNamespace(returncode=returncode, stdout=stdout, stderr=stderr)


def envelope(**error):
    """`klt sim --format json`'s error envelope, indented as the client writes it
    (so it spans several lines)."""
    return json.dumps({"schema_version": 1, "error": {"command": "sim", **error}}, indent=2) + "\n"


def collection_failure_after_wait(job_id):
    return result(stdout=envelope(code="batch_collect_credentials",
                                  message="job finished but the artifact download was denied"),
                  stderr=("klt: waiting for capacity (batch_no_capacity)\n"
                          f"klt: batch job {job_id} submitting to x\n"
                          f"klt: batch job {job_id} launched\n"))


WAIT_LINE = "klt sim: waiting for capacity: 1 shard pending (last refusal: batch_no_capacity)"
VCPU_MESSAGE = ("48 vCPU running + 32 requested exceeds BATCH_MAX_VCPU=64 "
                "(capacity wait budget exhausted)")
COLLECT_ERROR = "could not collect report: artifact download denied"


def after_wait(job_id, *, stdout="", stderr=""):
    return result(stdout=stdout, stderr=f"klt: batch job {job_id} submitting to x\n{WAIT_LINE}\n{stderr}")


def exhausted_vcpu(job_id):
    return after_wait(job_id, stdout=envelope(limit="shared_vcpu_budget", message=VCPU_MESSAGE))


def truncated_refusal(job_id):
    return after_wait(job_id, stdout='{"error":')


def plain_collection_failure(job_id):
    return after_wait(job_id, stderr=f"klt: batch job {job_id} state=finished\n{COLLECT_ERROR}\n")


def refused_shards(job_id, *, coded, processes):
    diagnostic = {"severity": "error", "code": "lost_shard", "message": "shard lost: all workers busy"}
    if coded:
        diagnostic["cause_code"] = "batch_no_capacity"
    else:
        diagnostic["message"] += " [batch_no_capacity]"
    corners = [{"process": p, "temperature_c": 27, "status": "error", "diagnostics": [diagnostic]}
               for p in processes]
    return result(4, json.dumps({"corners": corners}), f"klt: batch job {job_id} submitting to x\n")


def cancelled_after_wait(job_id, *, stream, wait_first=True):
    """The fleet wrote the job off after a capacity wait and a launch (#892): the
    wait's marker is still in the output, but the outcome is the envelope, on
    either stream. `wait_first` is a launch refused then waited for; otherwise a
    first try that printed its submit line before the fleet refused it."""
    error = envelope(code="batch_job_cancelled", message=f"job {job_id} was cancelled by the fleet")
    wait = "klt: waiting for capacity (last refusal: batch_no_capacity)\n"
    submit = f"klt: batch job {job_id} submitting to x\n"
    progress = wait + submit if wait_first else submit + wait + submit
    return result(stdout=error, stderr=progress) if stream == "stdout" else result(stderr=progress + error)


def cancelled_shards(job_id):
    """A collected report whose every corner was lost to a cancelled job, after
    a wait."""
    diagnostic = {"severity": "error", "code": "lost_shard", "cause_code": "batch_job_cancelled",
                  "message": "shard lost: job cancelled by the fleet"}
    corners = [{"process": p, "temperature_c": 27, "status": "error", "diagnostics": [diagnostic]}
               for p in ("tt", "ss")]
    return after_wait(job_id, stdout=json.dumps({"corners": corners}))


# The expected detail before the attempt-specific staged ID.
WAIT_REFUSALS = ((exhausted_vcpu, f"limit shared_vcpu_budget: {VCPU_MESSAGE}"),
                 (truncated_refusal, WAIT_LINE))


REFUSED = ("8 instance(s) already running + 1 requested exceeds BATCH_MAX_CONCURRENT_INSTANCES=8 "
           "(image profile sim: fleet instance cap reached)")

STDERR_REFUSAL = result(stderr=(
    "klt: batch job klt-sim-3f1a9c2d7e5b submitting to <bucket>/jobs/klt-sim-3f1a9c2d7e5b\n"
    + envelope(message=REFUSED, code="batch_concurrency_cap", limit="instance_cap",
               image_profile="sim", pool_error_counts={})))

STDOUT_REFUSAL = result(stdout='{"error": {"message": "batch_no_capacity"}}')


def submit(results, retries=2, usable=(0, 3)):
    calls, waits, logs = [], [], []

    def runner(cmd, **kw):
        calls.append((cmd, kw))
        r = results[len(calls) - 1]
        if isinstance(r, Exception):
            raise r
        return r

    out = S.submit_with_capacity_retry(
        ["klt"], runner=runner, timeout=7, usable_exit=usable, retries=retries, wait_s=1.5,
        sleep=waits.append, log=logs.append, label="L")
    return out, calls, waits, logs


class TerminalCapacityDiagnostic(unittest.TestCase):
    def test_lost_shard_with_another_cause_does_not_make_a_group_refusal(self):
        report = json.loads(refused_shards("job-2", coded=False, processes=("tt", "ss")).stdout)
        # A structured cause takes precedence even if the message mentions a prior refusal.
        report["corners"][0]["diagnostics"][0]["cause_code"] = "batch_collect_credentials"
        failure = S.job_level_failure(report)
        self.assertIsNone(failure)
        proc = after_wait("job-2", stdout=json.dumps(report))
        self.assertIsNone(S.terminal_capacity_diagnostic(proc, (0, 3), has_results=True, job_failure=failure))

    def test_a_collection_error_code_is_not_a_refusal_on_either_stream(self):
        error = envelope(code="batch_collect_credentials",
                         message="artifact download failed after a batch_no_capacity wait")
        for proc in (result(stdout=error),
                     result(stderr="klt: waiting for capacity (batch_no_capacity)\n" + error)):
            with self.subTest(proc=proc):
                self.assertFalse(S.refused_for_capacity(proc, (0, 3)))
                self.assertIsNone(S.terminal_capacity_diagnostic(proc, (0, 3)))

    def test_a_cancelled_job_after_a_wait_is_not_a_refusal(self):
        for stream in ("stdout", "stderr"):
            for wait_first in (True, False):
                proc = cancelled_after_wait("job-1", stream=stream, wait_first=wait_first)
                with self.subTest(stream=stream, wait_first=wait_first):
                    self.assertTrue(S.is_capacity_refusal(proc.stderr))
                    self.assertFalse(S.refused_for_capacity(proc, (0, 3)))
                    self.assertIsNone(S.terminal_capacity_diagnostic(proc, (0, 3)))

    def test_a_report_of_cancelled_shards_after_a_wait_is_not_a_refusal(self):
        proc = cancelled_shards("job-1")
        failure = S.job_level_failure(json.loads(proc.stdout))
        self.assertIsNone(failure)
        self.assertFalse(S.refused_for_capacity(proc, (0, 3)))
        self.assertIsNone(S.terminal_capacity_diagnostic(
            proc, (0, 3), has_results=True, job_failure=failure))

    def test_capacity_envelopes_keep_their_detail(self):
        legacy = result(stdout=envelope(message="all workers busy"), stderr="batch_no_capacity")
        self.assertEqual(S.terminal_capacity_diagnostic(legacy, (0, 3)),
                         "fleet at capacity (all workers busy)")
        self.assertEqual(S.terminal_capacity_diagnostic(STDERR_REFUSAL, (0, 3)),
                         S.capacity_diagnostic(STDERR_REFUSAL))

    def test_a_legacy_error_message_takes_precedence_over_wait_progress(self):
        proc = result(stdout=envelope(message="artifact download failed"),
                      stderr="klt sim: waiting for capacity: last refusal: batch_no_capacity\n")
        self.assertFalse(S.refused_for_capacity(proc, (0, 3)))
        self.assertIsNone(S.terminal_capacity_diagnostic(proc, (0, 3)))

    def test_final_refusal_after_a_wait_keeps_its_reason_and_staged_job(self):
        for response, detail in WAIT_REFUSALS:
            with self.subTest(response=response.__name__):
                proc = response("job-31")
                expected = f"fleet at capacity ({detail}; staged job job-31)"
                self.assertTrue(S.refused_for_capacity(proc, (0, 3)))
                self.assertEqual(S.capacity_diagnostic(proc), expected)
                self.assertEqual(S.terminal_capacity_diagnostic(proc, (0, 3)), expected)

    def test_plain_collection_failure_after_wait_is_not_retried(self):
        proc = plain_collection_failure("job-31")
        self.assertFalse(S.refused_for_capacity(proc, (0, 3)))
        self.assertIsNone(S.terminal_capacity_diagnostic(proc, (0, 3)))

    def test_uncoded_capacity_bound_with_an_unmarked_message(self):
        proc = after_wait("job-31", stdout=envelope(limit="shared_vcpu_budget", message="all workers busy"))
        self.assertEqual(S.terminal_capacity_diagnostic(proc, (0, 3)),
                         "fleet at capacity (limit shared_vcpu_budget: all workers busy; staged job job-31)")

    def test_wait_fallback_uses_the_latest_wait(self):
        proc = truncated_refusal("job-31")
        proc.stderr = "klt: waiting for capacity (batch_concurrency_cap)\n" + proc.stderr
        self.assertEqual(S.terminal_capacity_diagnostic(proc, (0, 3)),
                         f"fleet at capacity ({WAIT_LINE}; staged job job-31)")

    def test_plain_final_vcpu_refusal_uses_the_existing_retry_gate(self):
        self.assertFalse(S.refused_for_capacity(result(stderr=VCPU_MESSAGE), (0, 3)))
        self.assertEqual(S.terminal_capacity_diagnostic(after_wait("job-31", stderr=VCPU_MESSAGE), (0, 3)),
                         f"fleet at capacity ({VCPU_MESSAGE}; staged job job-31)")

    def test_plain_and_string_stdout_collection_errors_override_the_wait(self):
        for stdout in (COLLECT_ERROR, json.dumps({"error": COLLECT_ERROR})):
            with self.subTest(stdout=stdout):
                self.assertIsNone(S.terminal_capacity_diagnostic(after_wait("job-31", stdout=stdout), (0, 3)))


class SubmitWithCapacityRetry(unittest.TestCase):
    def test_predicate(self):
        self.assertTrue(S.is_capacity_refusal("x no capacity in any region"))
        self.assertFalse(S.is_capacity_refusal("simulation failed"))

    def test_retries_then_succeeds(self):
        (proc, attempts), calls, waits, logs = submit([CAP, CAP, OK])
        self.assertIs(proc, OK)
        self.assertEqual((attempts, len(calls), waits), (2, 3, [1.5, 1.5]))
        self.assertEqual(calls[0][1]["timeout"], 7)
        self.assertIn("retry 1/2", logs[0])

    def test_persistent_refusal_stops_at_bound(self):
        (proc, attempts), calls, _, _ = submit([CAP] * 5)
        self.assertIs(proc, CAP)
        self.assertEqual((attempts, len(calls)), (2, 3))

    def test_other_failure_not_retried(self):
        (proc, attempts), calls, _, _ = submit([BAD, OK])
        self.assertEqual((proc, attempts, len(calls)), (BAD, 0, 1))

    def test_usable_exit_not_retried(self):
        refused_but_usable = SimpleNamespace(returncode=4, stdout="batch_no_capacity", stderr="")
        (_, attempts), _, _, _ = submit([refused_but_usable], usable=(0, 3, 4))
        self.assertEqual(attempts, 0)

    def test_runner_errors_propagate(self):
        with self.assertRaises(subprocess.TimeoutExpired):
            submit([subprocess.TimeoutExpired("klt", 7)])

    def test_each_retry_logs_that_attempts_refusal(self):
        """The retry line keeps its number and delay and adds the diagnostic of
        the attempt it gives up on: the bound the fleet named and the job that
        attempt staged (issue #869)."""
        (out, attempts), calls, waits, logs = submit([STDERR_REFUSAL, STDOUT_REFUSAL, OK])
        self.assertIs(out, OK)
        self.assertEqual((attempts, len(calls), waits), (2, 3, [1.5, 1.5]))
        self.assertEqual(logs, [
            f"L: fleet at capacity (batch_concurrency_cap, limit instance_cap: {REFUSED}; "
            f"staged job klt-sim-3f1a9c2d7e5b); retry 1/2 in 1.5s",
            "L: fleet at capacity (batch_no_capacity); retry 2/2 in 1.5s",
        ])

    def test_a_refusal_without_detail_still_says_capacity_and_retries_as_usual(self):
        (out, attempts), calls, waits, logs = submit([result(stdout="batch_no_capacity")] * 5)
        self.assertEqual((attempts, len(calls), waits), (2, 3, [1.5, 1.5]))
        self.assertEqual({l.strip("L: ") for l in logs},
                         {"fleet at capacity (no detail); retry 1/2 in 1.5s",
                          "fleet at capacity (no detail); retry 2/2 in 1.5s"})

    def test_a_launched_job_that_failed_after_a_wait_makes_one_call(self):
        """A capacity wait, then a launch, then a failure (#892). The wait's
        marker is progress, not the outcome: nothing is resubmitted."""
        legacy = result(stdout=envelope(message="artifact download failed"),
                        stderr="klt sim: waiting for capacity: last refusal: batch_no_capacity\n")
        for proc in (cancelled_after_wait("job-1", stream="stdout"),
                     cancelled_after_wait("job-1", stream="stderr"),
                     collection_failure_after_wait("job-1"), plain_collection_failure("job-1"), legacy):
            with self.subTest(proc=proc):
                (out, attempts), calls, waits, logs = submit([proc, OK])
                self.assertEqual((out, attempts, len(calls)), (proc, 0, 1))
                self.assertEqual((waits, logs), ([], []))

    def test_a_report_is_resubmitted_only_when_every_corner_was_refused(self):
        """A collected report means the job ran. It is a refusal when every
        corner says the fleet refused; a cancelled job, or one that produced a
        usable corner, is returned to the caller."""
        refused = refused_shards("job-1", coded=True, processes=("tt", "ss"))
        (out, attempts), calls, waits, _ = submit([refused, OK])
        self.assertEqual((out, attempts, len(calls), waits), (OK, 1, 2, [1.5]))
        mixed = json.loads(refused.stdout)
        mixed["corners"][1] = {"process": "ss", "temperature_c": 27, "status": "pass", "diagnostics": []}
        decks = after_wait("job-1", stdout=json.dumps({"mode": "decks", "units": [
            {"id": "a", "diagnostics": [{"code": "batch_no_capacity", "message": "refused"}]}]}))
        for proc in (cancelled_shards("job-1"), result(4, json.dumps(mixed), refused.stderr), decks):
            with self.subTest(proc=proc):
                (out, attempts), calls, waits, _ = submit([proc, OK])
                self.assertEqual((out, attempts, len(calls), waits), (proc, 0, 1, []))

    def assert_one_call(self, proc):
        (out, attempts), calls, waits, logs = submit([proc, OK, OK])
        self.assertEqual((out, attempts, len(calls)), (proc, 0, 1))
        self.assertEqual((waits, logs), ([], []))

    def test_an_inconclusive_outcome_after_a_launch_makes_one_call(self):
        """A truncated error must not erase a confirmed launch, before or after
        the latest wait: the job may still be running."""
        for launch in ("klt sim: batch job job-1 launched; re-attach with `klt sim`",
                       "klt: batch job job-1 state=running elapsed=60s",
                       "klt sim: batch job job-1 state=no status.json yet elapsed=60s",
                       "klt: batch job job-1 no readable status.json elapsed=60s",
                       "klt sim: shards 1/2 launched, 0 launching, 1 pending, 0 collected"):
            for stderr in (f"{WAIT_LINE}\n{launch}\n", f"{launch}\n{WAIT_LINE}\n"):
                for proc in (after_wait("job-1", stderr=stderr + '{"error":'),
                             after_wait("job-1", stdout='{"error":', stderr=stderr)):
                    with self.subTest(proc=proc):
                        self.assert_one_call(proc)

    def test_a_signal_death_is_an_unknown_outcome(self):
        for proc in (result(-9, stderr=f"klt: batch job job-1 submitting to x\n{WAIT_LINE}\n"),
                     result(-9, stdout='{"error": "batch_no_capacity"}')):
            with self.subTest(proc=proc):
                self.assert_one_call(proc)

    def test_a_malformed_report_after_a_wait_makes_one_call(self):
        for report in ({"status": "error", "corners": {}}, {"status": "error", "corners": []},
                       {"status": "error", "units": []}, {"corners": {"tt": "error"}}):
            with self.subTest(report=report):
                self.assert_one_call(after_wait("job-1", stdout=json.dumps(report)))

    def test_a_refusal_envelope_with_an_empty_corners_array_is_retried(self):
        refusal = result(stdout=json.dumps({"corners": [], "error": {"code": "batch_no_capacity"}}))
        (out, attempts), calls, waits, _ = submit([refusal, OK])
        self.assertEqual((out, attempts, len(calls), waits), (OK, 1, 2, [1.5]))

    def test_an_unknown_limit_without_a_wait_makes_one_call(self):
        self.assert_one_call(result(stdout='{"error": {"limit": "other"}}'))

    def test_a_final_refusal_after_a_wait_is_still_retried(self):
        for response, _ in WAIT_REFUSALS:
            with self.subTest(response=response.__name__):
                (out, attempts), calls, waits, _ = submit([response("job-1"), OK])
                self.assertEqual((out, attempts, len(calls), waits), (OK, 1, 2, [1.5]))


class CapacityDiagnostic(unittest.TestCase):
    """One bounded line for every retry and every caller's terminal failure."""

    def test_envelope_names_the_bound_the_message_and_the_staged_job(self):
        self.assertEqual(
            S.capacity_diagnostic(STDERR_REFUSAL),
            f"fleet at capacity (batch_concurrency_cap, limit instance_cap: {REFUSED}; "
            "staged job klt-sim-3f1a9c2d7e5b)")

    def test_envelope_on_stdout_of_an_older_client(self):
        self.assertEqual(S.capacity_diagnostic(STDOUT_REFUSAL), "fleet at capacity (batch_no_capacity)")
        self.assertEqual(S.capacity_diagnostic(result(stdout='{"error": {"code": "x"}}')),
                         "fleet at capacity (x)")

    def test_plain_output_falls_back_to_the_last_stderr_line(self):
        plain = result(stderr="klt: warning: image pointer unreadable\nklt sim: backend 'batch' "
                              "refused: no capacity in any region\n\n")
        self.assertEqual(S.capacity_diagnostic(plain),
                         "fleet at capacity (klt sim: backend 'batch' refused: "
                         "no capacity in any region)")

    def test_an_unusable_envelope_falls_back_too(self):
        truncated = '{"schema_version": 1, "error": {"message": "batch_no_capacity"'
        self.assertEqual(S.capacity_diagnostic(result(stdout=truncated, stderr="batch_no_capacity")),
                         "fleet at capacity (batch_no_capacity)")
        self.assertEqual(S.capacity_diagnostic(result(stdout=truncated)),
                         "fleet at capacity (no detail)")
        not_an_object = result(stderr='{"error": "batch_no_capacity"}')
        self.assertEqual(S.capacity_diagnostic(not_an_object),
                         'fleet at capacity ({"error": "batch_no_capacity"})')

    def test_nothing_usable_still_says_capacity(self):
        self.assertEqual(S.capacity_diagnostic(result(stdout="batch_no_capacity")),
                         "fleet at capacity (no detail)")
        submit_line_only = result(stderr="klt: batch job klt-sim-1 submitting to "
                                         "<bucket>/jobs/klt-sim-1\nbatch_no_capacity\n")
        self.assertEqual(S.capacity_diagnostic(submit_line_only),
                         "fleet at capacity (batch_no_capacity; staged job klt-sim-1)")
        self.assertEqual(S.capacity_diagnostic(result(
            stdout="batch_no_capacity",
            stderr="klt: batch job klt-sim-1 submitting to <bucket>/jobs/klt-sim-1\n")),
            "fleet at capacity (staged job klt-sim-1)")

    def test_a_report_document_is_read_as_that_alone(self):
        """A valid report (one document, no `error` object) whose corners carry
        the refusal is not an envelope: the stderr fallback applies."""
        report = result(stdout=json.dumps({"corners": [{"status": "error", "diagnostics": [
            {"code": "batch_no_capacity", "message": "no capacity in any"}]}]}),
                        stderr="klt: batch job klt-sim-1 submitting to <bucket>/jobs/klt-sim-1\n")
        self.assertEqual(S.capacity_diagnostic(report),
                         "fleet at capacity (staged job klt-sim-1)")
        self.assertEqual(S.capacity_diagnostic(result(stdout=json.dumps(
            {"corners": [], "error": {"code": "batch_no_capacity", "limit": "spot_pools"}}))),
            "fleet at capacity (batch_no_capacity, limit spot_pools)")

    def test_one_bounded_line(self):
        d = S.capacity_diagnostic(result(stdout=json.dumps({"error": {
            "code": "batch_no_capacity", "message": "line one\nline two\n" + "x" * 1000}})))
        head = "fleet at capacity (batch_no_capacity: line one line two "
        self.assertTrue(d.startswith(head), d)
        self.assertTrue(d.endswith("x...)"), d)
        self.assertEqual(len(d), S.DIAGNOSTIC_MAX)

    def test_retry_diagnostic_escapes_control_characters(self):
        proc = result(stdout=envelope(code="batch_no_capacity", message="all\bworkers \x1b[31mbusy"))
        _, _, _, logs = submit([proc, OK])
        self.assertEqual(logs, [r"L: fleet at capacity (batch_no_capacity: all\x08workers "
                                r"\x1b[31mbusy); retry 1/2 in 1.5s"])

    def test_every_field_is_bounded_and_the_staged_job_survives(self):
        long = "a\n" + "y" * 480
        job = "klt-sim-3f1a9c2d7e5b"
        submit_line = f"klt: batch job {job} submitting to x\n"
        d = S.capacity_diagnostic(result(
            stdout=json.dumps({"error": {"code": long, "limit": long, "message": long}}),
            stderr=submit_line))
        self.assertNotIn("\n", d)
        self.assertLessEqual(len(d), S.DIAGNOSTIC_MAX)
        self.assertTrue(d.endswith(f"; staged job {job})"), d)
        plain = S.capacity_diagnostic(result(stderr=submit_line + "z" * 1000))
        self.assertEqual(len(plain), S.DIAGNOSTIC_MAX)
        self.assertTrue(plain.endswith(f"...; staged job {job})"), plain)
        huge_id = S.capacity_diagnostic(result(
            stderr=f"klt: batch job {'j' * 900} submitting to x\nbatch_no_capacity"))
        self.assertLessEqual(len(huge_id), S.DIAGNOSTIC_MAX)

    def test_an_envelope_without_detail_falls_back_to_stderr(self):
        for empty in ('{"error": {}}', '{"error": {"code": "", "message": "  "}}'):
            self.assertEqual(S.capacity_diagnostic(result(
                stdout=empty, stderr="batch_no_capacity: all workers busy")),
                "fleet at capacity (batch_no_capacity: all workers busy)")

    def test_a_nested_error_in_a_truncated_document_is_not_an_envelope(self):
        for indent in (0, 2):
            with self.subTest(indent=indent):
                report = json.dumps({"corners": [{"error": {"message": "previous warning"}}]},
                                    indent=indent)
                truncated = report[:report.rindex("]")]
                self.assertEqual(S.capacity_diagnostic(result(
                    stdout=truncated, stderr="batch_no_capacity: all workers busy")),
                    "fleet at capacity (batch_no_capacity: all workers busy)")

    def test_indented_envelope_after_submit_progress(self):
        stderr = ("klt: batch job job-1 submitting to x\n  "
                  + envelope(code="batch_no_capacity", limit="instance_cap", message="busy"))
        self.assertEqual(
            S.capacity_diagnostic(result(stdout='{"error": {}}', stderr=stderr)),
            "fleet at capacity (batch_no_capacity, limit instance_cap: busy; staged job job-1)")

    def test_staged_job_is_the_last_submit_line_or_absent(self):
        twice = result(stderr="klt: batch job a submitting to x\nklt: batch job b submitting to y\n")
        self.assertEqual(S.staged_job_id(twice), "b")
        self.assertIsNone(S.staged_job_id(result()))
        self.assertIsNone(S.staged_job_id(result(stderr="klt: batch a submitting to x")))


class RefusedForCapacity(unittest.TestCase):
    """The invocation's final outcome decides. A capacity marker is the
    outcome only when nothing later in the output says otherwise."""

    def test_a_refusal_envelope_on_either_stream(self):
        self.assertTrue(S.refused_for_capacity(STDOUT_REFUSAL, (0, 3)))
        self.assertTrue(S.refused_for_capacity(STDERR_REFUSAL, (0, 3)))

    def test_usable_exit_is_never_a_refusal(self):
        self.assertFalse(S.refused_for_capacity(result(3, stdout="batch_no_capacity"), (0, 3)))

    def test_other_failures_are_left_to_the_caller(self):
        self.assertFalse(S.refused_for_capacity(BAD, (0, 3)))
        self.assertFalse(S.refused_for_capacity(
            result(stderr="klt: batch job a submitting to x\nupload denied"), (0, 3)))


class ResolveKlt(unittest.TestCase):
    def test_explicit_argument_wins(self):
        self.assertEqual(S.resolve_klt("bin/klt", environ={"SKY130_PLL_KLT": "other/klt"}),
                         "bin/klt")

    def test_env_var_before_path_lookup(self):
        self.assertEqual(S.resolve_klt(None, environ={"SKY130_PLL_KLT": "env/klt"}), "env/klt")

    def test_path_lookup_last(self):
        with mock.patch.object(S.shutil, "which", return_value="/usr/bin/klt"):
            self.assertEqual(S.resolve_klt(None, environ={}), "/usr/bin/klt")

    def test_unresolved_returns_none(self):
        with mock.patch.object(S.shutil, "which", return_value=None):
            self.assertIsNone(S.resolve_klt(None, environ={}))

    def test_explicit_klt_is_returned_unresolved(self):
        # `--klt klt` names the bare command; it is not re-resolved through PATH
        # (a test's injected runner takes the command as given).
        with mock.patch.object(S.shutil, "which", return_value=None):
            self.assertEqual(S.resolve_klt("klt", environ={}), "klt")

    def test_env_klt_skips_the_path_lookup(self):
        with mock.patch.object(S.shutil, "which") as which:
            self.assertEqual(S.resolve_klt(None, environ={"SKY130_PLL_KLT": "env/klt"}), "env/klt")
            which.assert_not_called()


class KltCommand(unittest.TestCase):
    """The command handed to `subprocess.run`: same precedence as `resolve_klt`,
    but it keeps the bare `klt` when nothing selects a binary (the caller's
    PATH resolves it), so it is never None."""

    def test_explicit_argument_wins(self):
        self.assertEqual(S.klt_command("bin/klt", environ={"SKY130_PLL_KLT": "other/klt"}),
                         "bin/klt")

    def test_env_var_before_the_bare_command(self):
        self.assertEqual(S.klt_command(None, environ={"SKY130_PLL_KLT": "env/klt"}), "env/klt")

    def test_nothing_selected_keeps_the_bare_command(self):
        with mock.patch.object(S.shutil, "which", return_value="/usr/bin/klt") as which:
            self.assertEqual(S.klt_command(None, environ={}), "klt")
            which.assert_not_called()

    def test_reads_os_environ_by_default(self):
        with mock.patch.dict(os.environ, {"SKY130_PLL_KLT": "env/klt"}, clear=True):
            self.assertEqual(S.klt_command(), "env/klt")


class PreflightBatch(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.tmp = Path(td.name)
        self.prov = self.tmp / "prov.sh"
        self.prov.write_text("")

    def env(self, prov=None):
        return {"KLT_BATCH_PROVISION_SCRIPT": str(self.prov if prov is None else prov)}

    def test_passing_check_returns_klt(self):
        self.assertEqual(S.preflight_batch("bin/klt", environ=self.env()), "bin/klt")

    def test_missing_klt(self):
        with self.assertRaises(RuntimeError) as cm:
            S.preflight_batch(None, environ=self.env())
        self.assertEqual(str(cm.exception),
                         "`klt` is not on PATH (set SKY130_PLL_KLT to its path)")

    def test_missing_provision_variable(self):
        with self.assertRaises(RuntimeError) as cm:
            S.preflight_batch("bin/klt", environ={})
        self.assertEqual(str(cm.exception),
                         "KLT_BATCH_PROVISION_SCRIPT does not name an existing "
                         "batch-fleet-provision.sh")

    def test_nonexistent_provision_script(self):
        with self.assertRaises(RuntimeError) as cm:
            S.preflight_batch("bin/klt", environ=self.env(prov=self.tmp / "absent.sh"))
        self.assertEqual(str(cm.exception),
                         "KLT_BATCH_PROVISION_SCRIPT does not name an existing "
                         "batch-fleet-provision.sh")

    def test_custom_error_class(self):
        class Marker(RuntimeError):
            pass

        with self.assertRaises(Marker):
            S.preflight_batch(None, environ=self.env(), error_cls=Marker)


if __name__ == "__main__":
    unittest.main()
