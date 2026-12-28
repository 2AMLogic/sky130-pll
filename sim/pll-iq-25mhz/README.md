# Loaded closed-loop CLK and CLK90

The 25 and 50 MHz campaigns use the [dual-output schematic](../../design/top/top_iq.sch).
The ring drives the resettable I/Q divide-by-two. Its I output drives the
programmable feedback counter and the CLK buffer. Its Q output drives an
identical CLK90 buffer. Both benches connect a 1 pF lumped capacitor from each
exported pin to ground and measure those same two pins. The load models the
provisional receiver capacitance authorized in [#859](https://github.com/2AMLogic/sky130-pll/issues/859).

## Operating points and grading

| Output | Reference | N | Ring at lock | Initial filter voltage | CLK90 rising-edge lag | Duty at each pin |
|---|---|---|---|---|---|---|
| 25 MHz | 5 MHz | 5 | 50 MHz | 0.7175 V | 90° ± 81° | 45–55% |
| 50 MHz | 10 MHz | 5 | 100 MHz | 0.7669 V | 90° ± 72° | 45–55% |

Each frequency covers 45 points. Cross tt, ff, ss, sf and fs with −40, 27
and 125 °C and with 1.62, 1.80 and 1.98 V. The reference and reset high
levels track each point's supply. The phase and duty bounds are the DRAFT
#422 comparison limits, before pad, skew and jitter allocations. Rows 2,
14 and 15 remain DRAFT.

This check measures operation after a warm start. All corners of a frequency
start with CP, VCTRL and the filter's Z1 at the center of the nominal #422
VCTRL bracket. The ring's RING0 starts at 0 V. Only the initial condition
sets these voltages. The charge pump controls the filter throughout the
transient. Both dividers are in reset through 60 ns and release on a 1 ns ramp.

The transient lasts 20 µs. Discard the first 5 µs. On loaded CLK, apply the
existing harness frequency-lock criterion. It requires at least 41 rising
edges and finds the earliest edge after which all 20-cycle sliding mean
frequencies stay within ±5% of target through the end of the trace, with
at least 20 cycles of hold. A stopped clock loses lock once the pending
20-cycle window is already too long to reach the lower frequency bound.
Threshold crossings use half the point's VDD and
15% of VDD hysteresis.

Over complete cycles from that lock instant, pair each CLK rising edge with
the one CLK90 rising edge in the same CLK period. Report mean lag in degrees
of the individual CLK periods and each pin's mean high-time fraction. A pass
requires lock, one-to-one edge pairing, and all the table limits. The #422
frequency comparison also requires the mean CLK frequency within ±10% of
target. For an unlocked point, report available post-settling measurements
as diagnostics and grade the point FAIL. A timeout or engine error also fails
the point. A missing waveform quantity has no numeric value.

## Batch execution and the $50 cap

On the fleet worker that will submit the jobs, check the batch provisioner
and DR-012 broker access from the repository root before staging a row:

```sh
python3 - <<'PY'
from pathlib import Path
from sim.harness import evidence_store, klt_submit

klt = klt_submit.preflight_batch(klt_submit.resolve_klt())
evidence_store.preflight(Path.cwd(), klt=klt)
PY
```

Both manifests select the batch executor. Start with one process row (nine
decks) and check its billed cost, longest deck and observed pool width before
submitting another row. Use one job per process and frequency and include
all three temperatures and supplies. For example:

```sh
python3 sim/run_corners.py pll-iq-25mhz --executor batch --jobs 8 \
  --corners tt --subset-reason "One of five DR-003 process rows within the campaign cap"
```

Use the same invocation with `pll-iq-50mhz` and each remaining process
name. The runner publishes an append-only record per row through the
artifact broker. Keep the record IDs and account for each of the 90 requested
points, including any row that could not be launched.

For planning, the [single-output warm-start smoke](../pll-lock-smoke/records/20261130-060721-b431652.md)
took 83.5 engine-seconds per simulated microsecond, as recorded in
[#629](https://github.com/2AMLogic/sky130-pll/issues/629). At that rate a 20 µs
deck takes about 1,670 s, or 3,340 s for nine decks in two waves. The I/Q
top and its operating frequencies differ, so use the first row to measure
the actual rate. Each deck has a 3,400 s timeout (raised from 2,700 s on
2026-12-27, see "Per-deck timeout" below). Two waves plus startup fit
the 7,200 s `simlong` ceiling. A smaller pool may time out the entire job.

Ten jobs at the 2 h ceiling allow up to 20 instance-hours of job runtime.
At a confirmed maximum of $2 per instance-hour this budgets $40 for runtime
and leaves $10 for launch, storage and other charges. Check the available rate
and overhead before launching. Charge each attempt, including a lost or
timed-out job, against the same $50 cap. Stop with the remaining points
marked unrun if their cost cannot be bounded by the balance.

## Status of the evidence (issue #859)

### First attempt, 2026-12-26: no record, no spend

A builder session (2026-12-26 18:29-21:30 UTC, dispatch worker
`loom-crew-12`, tree `1c935a3f` plus the thread pin of `f89c2b39`) tried the
first row, 25 MHz `tt`, and the fleet admitted no job. Every point of both
grids is **unrun**; nothing was measured and no limit was touched.

Prerequisites, checked before submitting: `KLT_ARTIFACT_BROKER` answered
`/healthz` and `evidence_store.preflight` passed; `KLT_BATCH_PROVISION_SCRIPT`
named `infra/aws/batch-fleet-provision.sh`; client `klt` 0.10.13.dev218.

**Thread pin.** The first submission was stopped before launch and re-staged
with the pin the harness now ships (`sim/harness/README.md`, "Thread pin of a
multi-deck set"). The unsharded route had shipped the repo's `.spiceinit`
unpinned, the fleet's runner image reported `klt` 0.10.0 on 2026-12-26
(`sim/pfd-cp-resolution/records/20261226-101643-644e10a.md`), and 0.10.0
pins nothing for a deck list on its own. In the 2026-12-25 charge-pump
benchmark (job `klt-sim-b4bc2a9494a4`), eight unpinned decks ran about
350 times slower than a deck alone. Extrapolating that slowdown to the
nine-deck loaded I/Q row at `--jobs 8` suggested all nine points could
time out. The fleet never launched the I/Q row. Its requested pool of eight
matches the eight physical cores on the 16-vCPU `m7i.4xlarge` and
`m6i.4xlarge` instances in the `simlong` profile.

**Fleet admission.** The re-staged job stayed `pending` for 56 minutes of
capacity wait across three `klt --wait-for-capacity 600` passes; the first,
unpinned one, 28 minutes before it. Every launch was
refused `batch_no_capacity` at limit `shared_vcpu_budget`; the harness
diagnostic, verbatim:

```
error: 96 vCPU already running + 128 vCPU in flight (launches admitted but
not yet in the inventory, 2am#9936) + 64 vCPU of it under 2 durable
request(s) of finished job(s) -- diagnostic only, still counted (2am#10251)
+ 32 vCPU...
```

`klt sim --list-jobs` read 64-96 vCPU in use plus 128-224 vCPU reserved, of a
224 vCPU shared budget, at every sample from 18:48 to 20:00 UTC: 4 to 7
launch reservations of 32 vCPU each, the oldest over 40 hours old. Two of them,
64 vCPU, were durable requests of finished jobs. The `simlong` slice (64 vCPU)
was not the bound; the shared budget was. Other sweeps' jobs were launched
during the same window, so admission is a race that this row did not win.

| Attempt | Row | Record id (never written) | Staged job(s) | Outcome | Spend |
|---|---|---|---|---|---|
| 1, 18:36 UTC, unpinned | 25 MHz `tt` | `20261226-183620-1c935a3` | `klt-sim-992d402980e3` | Pending 28 min; stopped and cancelled to re-stage with the pin | $0.00 |
| 2, 19:05 UTC, pinned | 25 MHz `tt` | `20261226-190504-1c935a3` | `klt-sim-d2bbdcd7744e`, `klt-sim-34d9dac51391` | `batch_no_capacity` on every launch; stopped at 20:00 UTC, past the cutoff for a row to finish in the session | $0.00 |

No instance ran for this campaign, so the $50 cap is whole. The staged jobs
were cancelled so none launches later without a driver waiting for it.

### Second attempt, 2026-12-26: three process rows recorded, 63 points unrun

A builder session (2026-12-26 20:53-23:53 UTC, dispatch worker
`loom-crew-3`, tree `87f99340`) ran the probe row, then submitted the other
nine. Three process rows are recorded, 27 of the 90 points: 19 pass and 8
fail on the per-deck timeout. The other 63 points are **unrun**. All 90 are
accounted for in the ledger below. No limit was touched and the first attempt's
section above is unchanged.

Prerequisites, checked before submitting: `KLT_ARTIFACT_BROKER` answered
`/healthz`, `evidence_store.preflight` and `klt_submit.preflight_batch`
passed, `KLT_BATCH_PROVISION_SCRIPT` named `infra/aws/batch-fleet-provision.sh`.
Client `klt` 0.10.14.dev14; fleet runner klt 0.10.0, ngspice 47.

**Probe row.** 25 MHz `tt`, record
[`20261226-205632-87f9934`](records/20261226-205632-87f9934.md). Its first
`klt sim` pass was refused `batch_no_capacity` at `shared_vcpu_budget` after
the 600 s wait and left `klt-sim-f8dfe87bddbc` staged; the harness retried
and its second pass was admitted. The first job's final state is `cancelled`,
with no start recorded (see the spend paragraph below). Submitted 21:09:10 UTC, launched 21:10:11
UTC as `klt-sim-0c29d7f7f7b5` on `m6i.4xlarge` spot, terminal 21:59:20 UTC.
The fleet ran the nine decks 8 at a time as requested, with the pin in the
shipped bytes. Deck durations ran 1341 to 1791 s, about 70 to 90
engine-seconds per simulated microsecond against the 83.5 the estimate above
assumed. Job wall 2949 s from launch to the collected result (the fleet's own
`elapsed_seconds` is 2918), 0.82 instance-hours. All nine points locked at
5.00 to 5.04 us; CLK90 lags 91.07 to 92.52 deg against 90 +/- 81; CLK duty
50.00 to 50.05% and CLK90 duty 49.69 to 49.92% against 45 to 55%.

**Two more rows.** Both were admitted on the first staggered launch and ran
on `m6i.4xlarge` spot. 25 MHz `ff`,
[record `20261226-220123-87f9934`](records/20261226-220123-87f9934.md), job
`klt-sim-07a90c7936a5`, launched 22:03:18 UTC, terminal 23:18 UTC: **8/9
pass**. Deck durations ran 2047 to 2700 s, 102 to 135 engine-seconds per
simulated microsecond, about half again what `tt` costs. `ff` at -40 C and
1.98 V exceeded the manifest's 2700 s per-deck timeout, so that point is
graded FAIL with no numeric value; the committed timeout stands and the miss
is recorded as a miss. The eight passing points lock at 5.00 to 5.04 us with
CLK90 lags 90.08 to 92.53 deg, CLK duty 49.96 to 50.04% and CLK90 duty 49.72
to 49.94%. 50 MHz `fs`,
[record `20261226-220123-87f9934`](../pll-iq-50mhz/records/20261226-220123-87f9934.md),
job `klt-sim-e8cfca0d2b4f`, launched 22:02:23 UTC, terminal 23:24 UTC:
**2/9 pass**. Seven of its nine decks ran to the 2700 s per-deck timeout
(durations 2240 to 2700 s), so seven points are graded FAIL with no numeric
value; the committed timeout stands. The two that finished, `fs` at 125 C
and 1.62 V and 1.98 V, lock at 5.02 us with CLK90 lags 89.40 and 90.55 deg,
CLK duty 50.02 to 50.07% and CLK90 duty 49.70 to 49.85%.

**What the timeouts say.** The per-deck cost differed widely between the
three rows: `tt` at a 50 MHz ring ran 67 to 90 engine-seconds per simulated
microsecond, `ff` at the same ring 102 to 135, and `fs` at a 100 MHz ring
past 135. These rows do not isolate the cause: `tt` and `ff` share a nominal
ring frequency and differ in process corner, and the 50 MHz row changes both.
The 2700 s per-deck timeout committed with the benches does not cover a 20 us transient at the fast corners, and 8 of the 27
recorded points fail on it rather than on a measured quantity. The timeout
is part of the committed procedure and was not changed here; whether to
raise it, and whether two waves of a longer deck still fit the 7200 s
ceiling, is a decision for the issue, not for the run.

**Same-second launches lose rows.** The nine rows were first launched in one
command, all in the same second. Seven were turned away before staging and
before any spend: six by the campaign lock, because same-second launches of
one frequency mint the same record id (`another driver owns campaign ...`),
and one by the artifact broker's rate limit on the DR-012 preflight
(`HTTP 429: busy`). The seven were relaunched 3 s apart at 22:03:17 to
22:03:35 UTC; all seven then submitted.

**What bounded the other seven.** The `simlong` slice, not the shared budget
alone: `BATCH_SIMLONG_MAX_VCPU` is 64 vCPU, four 16-vCPU jobs, and from
22:02 UTC two of the four were this campaign's own running rows. Each of the
seven had two `klt sim` passes refused to the cutoff and a third in flight;
of the 14 completed refusals 10 named `profile_vcpu_slice` and 4 named
`shared_vcpu_budget`. The slice diagnostic, verbatim:

```
error: 32 vCPU already running in the simlong slice + 32 vCPU in flight
(launches admitted but not yet in the inventory, 2am#9936) + 1 instance(s)
of up to 32 vCPU exceeds the simlong slice BATCH_SIMLONG_MAX_VCPU=64 ...
```

The shared budget stayed oversubscribed as in the first attempt: 48 to 96
vCPU in use plus 128 to 224 reserved of 224 at every sample from 20:54 to
22:26 UTC. Brief windows of 16 to 48 vCPU opened three times before the
probe was admitted and each was taken by another sweep's job within one to
two minutes. The
slice frees only when a job in it ends, and the campaign's own two rows
ended at 23:18 and 23:24 UTC, past the point at which another row could
finish inside the session. The seven drivers were stopped at 22:32 UTC and
the 21 jobs they had staged were cancelled, none launched.

| Row | Record id | Fleet job | Launched (UTC) | Job wall | Longest deck | Outcome | Spend bound |
|---|---|---|---|---|---|---|---|
| 25 MHz `tt`, first pass | `20261226-205632-87f9934` | `klt-sim-f8dfe87bddbc` | not launched | - | - | `batch_no_capacity`: `shared_vcpu_budget`; final state `cancelled` | $0.00 |
| 25 MHz `tt` | `20261226-205632-87f9934` | `klt-sim-0c29d7f7f7b5` | 21:10:11 | 2949 s | 1791 s | 9/9 pass | $1.64 |
| 25 MHz `ff` | `20261226-220123-87f9934` | `klt-sim-07a90c7936a5` | 22:03:18 | 4535 s | 2700 s | 8/9 pass | $2.52 |
| 50 MHz `fs` | `20261226-220123-87f9934` | `klt-sim-e8cfca0d2b4f` | 22:02:23 | 4923 s | 2700 s | 2/9 pass | $2.74 |
| 25 MHz `ss`, `sf`, `fs`; 50 MHz `tt`, `ss`, `ff`, `sf` | never written | 21 staged, all cancelled | not launched | - | - | `batch_no_capacity`: `profile_vcpu_slice` (10), `shared_vcpu_budget` (4) | $0.00 |

**Spend.** The fleet report carries no billed cost, so spend is stated as
instance-hours at the $2 per instance-hour bound the budget above uses; the
on-demand list rate of `m6i.4xlarge` is $0.768 and Spot prices below it.
The probe used 0.82 instance-hours, at most $1.64; 25 MHz `ff` 1.26
instance-hours, at most $2.52; 50 MHz `fs` 1.37 instance-hours, at most
$2.74. Runtime spend is then at most $6.90 of the $50 cap.

The probe's first job adds nothing to it. `klt sim --job-status`, read on
2026-12-27 UTC after the session, reports `klt-sim-f8dfe87bddbc` as
`cancelled` (status updated 2026-12-26 22:18:34 UTC) with no start time,
elapsed time or instance, and the same for the first attempt's three jobs.
The 21 jobs of the unrun rows are not listed by id here and were not re-read.

Of the $43.10 that runtime has not used, the procedure above sets aside $10 for
launch, storage and other charges. The fleet report measures none of those,
so the whole allowance stays held against them, leaving $33.10 for the runtime
of further attempts. Seven rows at the 2 h job ceiling and the $2 bound need
at most $28, with no allowance for a repeated row.

### Per-deck timeout: 2,700 s raised to 3,400 s (2026-12-27, before the third attempt)

`timeout_s` is an execution budget, not an acceptance limit: it changes no
phase, duty, lock or frequency threshold. The second attempt's measured
durations are the reason to raise it. Per-deck cost grew with the row: 25 MHz
`tt` 1341 to 1791 s, 25 MHz `ff` 2047 to 2700 s with one deck at the 2700 s
cap, 50 MHz `fs` 2240 to 2700 s with seven decks at the cap. A 20 us deck at
the fast corners needs more than 2700 s, and the four unrun 50 MHz rows run
the same 100 MHz ring. The cap, not the loop, decided 8 of the 27 recorded
points.

Both manifests now set `timeout_s: 3400`. The bound is the whole-job ceiling:
at pool width 8 the ninth deck starts when the first of the other eight ends,
so the worst case is two deck budgets back to back. 2 x 3400 = 6800 s leaves
at least 400 s of the 7200 s `simlong` ceiling for start-up and collection;
in the recorded jobs the overhead over the decks was under 60 s. 3500 s would
leave under 200 s. A deck that needs more than 3400 s is graded FAIL on the
timeout, as before.

The eight points that timed out at 2700 s stand as recorded FAILs. To retry
25 MHz `ff` or 50 MHz `fs`, run all nine points of that process row in one
job and use `--supersedes` to name its original record. The rollup replaces
the entire record. A retry at just one temperature would drop the results
at the other two. If the full row exceeds the job ceiling or the remaining
budget, leave the original record current.

### Third attempt, 2026-12-27: four rows recorded, 27 points unrun

A builder session (2026-12-27, from 00:55 UTC, dispatch worker
`host-d3f91a0f`) raised the per-deck timeout as the section above records,
committed it (tree `1474431`) and launched the seven unrun rows 4 s apart,
from 01:01:41 to 01:02:29 UTC. Prerequisites, checked before submitting:
`KLT_ARTIFACT_BROKER` answered `/healthz`, the DR-012 preflight passed and
`KLT_BATCH_PROVISION_SCRIPT` named `infra/aws/batch-fleet-provision.sh`.
Client `klt` 0.10.14.dev58; fleet runner klt 0.10.0, ngspice 47. All seven
passed the preflight and submitted; the same-second losses of the second
attempt did not recur. Four rows are recorded, 36 of the 90 points: 35 pass
and one fails on the per-deck timeout. The 27 points of the other three
rows are **unrun**.

**Fleet admission.** The shared budget was oversubscribed from 00:57 to about
01:50 UTC: 80 to 96 vCPU in use plus 128 to 160 vCPU reserved of 224, the
reservations including the durable requests of finished jobs the first
attempt named, the oldest 47 h old. The fleet admitted two rows on their
first pass, 25 MHz `ss` and 50 MHz `tt`. The other five were refused
`batch_no_capacity` on every pass until the reservations cleared: by 01:51
UTC, 22 refusals among them, 15 naming `profile_vcpu_slice` and 7
`shared_vcpu_budget`. The slice diagnostic, verbatim:

```
error: 32 vCPU already running in the simlong slice + 32 vCPU in flight
(launches admitted but not yet in the inventory, 2am#9936) + 1 instance(s)
of up to 32 vCPU exceeds the simlong slice BATCH_SIMLONG_MAX_VCPU=64 ...
```

The 32 vCPU running were this campaign's own two rows, as in the second
attempt. From about 01:51 UTC the inventory showed no launch reservations and
11 to 13 instances running, so the durable requests had been reconciled; the
slice, not the shared budget, was the bound from then on.

**25 MHz `ss`.** Record
[`20261227-010142-1474431`](records/20261227-010142-1474431.md), job
`klt-sim-f757d998b152`, `m6i.4xlarge` spot, launched 01:02:34 UTC, terminal
01:55:57 UTC: **9/9 pass**. Deck durations 1470 to 2009 s, 74 to 100
engine-seconds per simulated microsecond; the longest deck had 1391 s of the
3400 s budget to spare. Job wall 3203 s (the fleet's `elapsed_seconds` is
3176), 0.89 instance-hours. All nine lock at 5.00 to 5.04 us; CLK90 lags
91.46 to 92.63 deg against 90 +/- 81; CLK duty 50.00 to 50.05% and CLK90
duty 49.61 to 49.88% against 45 to 55%.

**50 MHz `tt`.** Record
[`20261227-010217-1474431`](../pll-iq-50mhz/records/20261227-010217-1474431.md),
job `klt-sim-ce37bb684a78`, `m6i.4xlarge` spot, launched 01:03:10 UTC,
terminal 02:34:36 UTC: **8/9 pass**. Eight decks ran 2434 to 3347 s, 122 to
167 engine-seconds per simulated microsecond, and four of them finished
within 85 s of the 3400 s budget. `tt` at -40 C and 1.98 V exceeded 3400 s
and is graded FAIL with no numeric value. At the earlier 2700 s budget eight
of these nine decks would have timed out, all but the one at 125 C and
1.98 V. The eight passing points lock at
5.00 to 5.02 us with CLK90 lags 91.46 to 93.07 deg, CLK duty 49.98 to 50.11%
and CLK90 duty 49.39 to 49.83%. Job wall 5486 s (the fleet's
`elapsed_seconds` is 5449), 1.52 instance-hours. The slowest deck is at
-40 C and the fastest at 125 C, as in the 50 MHz `fs` row.

**25 MHz `sf` and `fs`.** Both were admitted on their fifth `klt sim` pass,
submitted 01:51:48 and 01:51:51 UTC, right after the fleet's launch
reservations cleared, and ran on `m6i.4xlarge` spot. 25 MHz `sf`, record
[`20261227-010209-1474431`](records/20261227-010209-1474431.md), job
`klt-sim-89ed4f73114e`, launched 01:58:13 UTC, terminal 02:49:39 UTC:
**9/9 pass**. Deck durations 1312 to 1938 s, 66 to 97 engine-seconds per
simulated microsecond. All nine lock at 5.00 to 5.04 us; CLK90 lags 92.97 to
94.24 deg, CLK duty 50.04 to 50.09% and CLK90 duty 49.64 to 49.91%. 25 MHz
`fs`, record
[`20261227-010213-1474431`](records/20261227-010213-1474431.md), job
`klt-sim-a5e36dfe5b81`, launched 01:54:13 UTC, terminal 02:45:08 UTC:
**9/9 pass**. Deck durations 1292 to 1850 s, 65 to 92 engine-seconds per
simulated microsecond. All nine lock at 5.00 to 5.04 us; CLK90 lags 89.01 to
90.95 deg, CLK duty 49.96 to 50.03% and CLK90 duty 49.74 to 49.95%. Job
walls 3086 s and 3055 s, 0.86 and 0.85 instance-hours.

**Rows stopped to fit the session.** 50 MHz `ss`, `sf` and `ff` were stopped
at 02:04 UTC and their 14 staged jobs cancelled, none launched. A 50 MHz row
is about 90 min of job wall (the `tt` row took 91), so a launch after 02:04
could not finish inside the session, and a waiting driver would have taken a
`simlong` slot for a row with nothing to collect it.

| Row | Record id | Fleet job | Launched (UTC) | Job wall | Longest deck | Outcome | Spend bound |
|---|---|---|---|---|---|---|---|
| 25 MHz `ss` | `20261227-010142-1474431` | `klt-sim-f757d998b152` | 01:02:34 | 3203 s | 2009 s | 9/9 pass | $1.78 |
| 50 MHz `tt` | `20261227-010217-1474431` | `klt-sim-ce37bb684a78` | 01:03:10 | 5486 s | 3400 s | 8/9 pass | $3.05 |
| 25 MHz `fs` | `20261227-010213-1474431` | `klt-sim-a5e36dfe5b81` | 01:54:13 | 3055 s | 1850 s | 9/9 pass | $1.70 |
| 25 MHz `sf` | `20261227-010209-1474431` | `klt-sim-89ed4f73114e` | 01:58:13 | 3086 s | 1938 s | 9/9 pass | $1.72 |
| 50 MHz `ss`, `sf`, `ff` | never written | 14 staged, all cancelled | not launched | - | - | `batch_no_capacity` to the 02:04 UTC stop: `profile_vcpu_slice` (9), `shared_vcpu_budget` (5) | $0.00 |

**Spend.** Job wall runs from launch to terminal status. The four jobs
totalled 14,830 s (about 4.12 instance-hours). At $2 per instance-hour,
rounding the total up to the next cent gives **$8.24**. The table rounds
each job up separately, so those bounds sum to $8.25. The 14 cancelled
jobs never launched.

Including the second attempt's $6.90, runtime spend over all three attempts
is at most **$15.14** of the $50 cap. Of the $34.86 remaining, $10 stays
reserved for launch, storage and other charges, leaving **$24.86** for runtime.

**What the raised timeout showed.** The 50 MHz `tt` row is the first at a
100 MHz ring to record most of its points: at 2700 s, eight of its nine
decks would have timed out, as seven of nine did in the `fs` row. One deck
still needs more than 3400 s, `tt` at -40 C and 1.98 V, and the four decks
within 85 s of the budget show the 50 MHz rows are close to it everywhere
but at 125 C. The 25 MHz rows stay well inside: every `ss`, `sf` and `fs`
deck finished by 2009 s. Across the four rows the slowest deck is always at
-40 C and the fastest at 125 C. The `ff` row at 50 MHz, which ran over
2700 s at a 50 MHz ring, can be expected to exceed 3400 s at most of its
points.

### Fourth attempt, 2026-12-27 (03:55 UTC session)

At revision `71a186fc`, the 50 MHz `ss` invocation stopped before
submission. The DR-012 preflight reported that `KLT_ARTIFACT_BROKER` was
unset in the Codex session. A separate batch preflight confirmed that
`KLT_BATCH_PROVISION_SCRIPT` was also unset. The same prerequisites apply
to `sf` and `ff`, so those rows were left unsubmitted.

Zero jobs were staged or launched. This attempt added **$0.00** and
produced no record or artifact manifest. The cumulative runtime bound is
**$15.14**. Reserving $10 for other charges leaves **$24.86** for runtime
under the $50 cap.

### Fifth attempt, 2026-12-27: 50 MHz `ff` recorded, Spot reclamation took `ss` and `sf`

A builder session (2026-12-27, from 05:23 UTC, dispatch worker
`loom-crew-12`, tree `87e271ec`) ran the preflight above in its own session
at 05:25:47 UTC, the check the fourth attempt failed, and launched the three
unrun 50 MHz rows 4 s apart, from 05:27:14 to 05:27:22 UTC, with the
committed benches, 3400 s timeout and grading. Prerequisites, checked before
submitting: `KLT_ARTIFACT_BROKER` answered `/healthz`,
`klt_submit.preflight_batch` and `evidence_store.preflight` passed, and
`KLT_BATCH_PROVISION_SCRIPT` named `infra/aws/batch-fleet-provision.sh`.
Client `klt` 0.10.14.dev85; fleet runner klt 0.10.0, ngspice 47. One row is
recorded: 50 MHz `ff`, **9/9 pass**, 9 of the 90 points. The 18 points of
50 MHz `ss` and `sf` are **unrun**: both jobs were reclaimed by Spot about
80 minutes in. No limit was touched and the sections above are unchanged.

**Fleet admission.** The fleet read 176 vCPU in use and nothing reserved of
224, 10 instances, at 05:25:57 UTC. `ss` and `sf` were admitted on their
first `klt sim` pass and ran on `m6i.4xlarge` spot: `ss` as
`klt-sim-3ecb1229b3ea`, launched 05:27:53 UTC, and `sf` as
`klt-sim-ceb9589bb9c5`, launched 05:28:30 UTC. At 05:28:13 UTC the shared
budget read 192 vCPU in use plus 32 reserved of 224, those two launches.
`ff` was refused `batch_no_capacity` at `profile_vcpu_slice` on its first
two passes, each after the 600 s capacity wait, and was admitted on its
third, as `klt-sim-74901b4a74d9`, `m6i.4xlarge` spot, launched 05:57:54 UTC
after a 286 s wait. The slice diagnostic, verbatim:

```
error: 64 vCPU already running in the simlong slice + 1 instance(s) of up to
32 vCPU exceeds the simlong slice BATCH_SIMLONG_MAX_VCPU=64, and only 0
type(s) fit the 0 vCPU left (floor 2) -- the spot quota is shared with
ci-spot ...
```

The slice held this campaign's own two rows and other sweeps' jobs. The
two refused passes left `klt-sim-cf66355d384a` and `klt-sim-62af07a702e8`
staged; neither launched, and both were cancelled at 07:25 UTC once the
admitted job had been collected.

**50 MHz `ff`.** Record
[`20261227-052722-87e271e`](../pll-iq-50mhz/records/20261227-052722-87e271e.md),
job `klt-sim-74901b4a74d9`, `m6i.4xlarge` spot, launched 05:57:54 UTC,
terminal 07:20:20 UTC: **9/9 pass**. Deck durations 2198 to 3054 s, 110 to
153 engine-seconds per simulated microsecond; the longest deck, `ff` at
-40 C and 1.98 V, had 346 s of the 3400 s budget to spare, where the 25 MHz
`ff` row's slowest deck had needed over 2700 s at half the ring frequency.
All nine points lock at 5.00 to 5.02 us with CLK90 lags 91.19 to 92.66 deg
against 90 +/- 72; CLK duty 49.90 to 50.12% and CLK90 duty 49.49 to 49.81%
against 45 to 55%. As in every recorded row, the slowest deck is at -40 C
and the fastest at 125 C. Job wall 4946 s (the fleet's `elapsed_seconds` is
4933), 1.37 instance-hours.

**Grading limits for this record.** Its methodology states the sliding lock
window, the phase window and the duty bounds. The reducer also grades each
point's post-lock mean CLK frequency against **50 MHz +/- 10%**
(`measure.quadrature.freq_tolerance`), separate from the +/- 5% sliding lock
window. All nine reported frequencies are inside it. The record is left as
written; later records render this limit from the manifest.

**Spot reclamation took `ss` and `sf`.** Both admitted rows ran for about
80 minutes and were then reclaimed. `klt sim --job-status` reports each as
`interrupted`, "spot reclamation notice received; job did not complete --
re-run it": `ss` at 06:48:00 UTC and `sf` at 06:48:02 UTC, 4807 s and 4772 s
after launch (the fleet's `elapsed_seconds`, 4792 and 4757, is 15 s shorter
for each; the ledger uses the longer launch-to-reclamation interval). The 50 MHz `tt` row needed 5486 s and this attempt's `ff` row
4946 s, so both were reclaimed 2 to 12 min short of a completed row's job
wall, and neither produced a result for any point. The clients kept
waiting for the fleet's `reconcile` to relaunch the jobs and gave up after
1813 s of continuous `interrupted`, past klt's 1800 s
`batch.interrupted_grace_s`, with no relaunch observed; each driver then
exited with `batch_job_interrupted` and wrote no record. A relaunch would
have restarted every deck from its first point, so a row relaunched at 07:18
UTC could not have finished inside the session either. `klt sim --cancel`
refused both at 07:19 UTC (`nothing to cancel, nothing written`): neither
job has a pending or running instance, and both remain `interrupted` on the
fleet.

**Recovering an interrupted row.** `run_corners.py --resume <record-id>` does
not recover the job. For a `measure` row it deletes the record's `batch-cp/`
directory, submit receipt included, and submits all nine decks as a new paid
job, which can run alongside a `reconcile` relaunch of the original. The
original job ids are in the table below. The staged request and receipt are
under `sim/pll-iq-50mhz/corners/<record-id>/batch-cp/` on `loom-crew-12`;
copy that directory elsewhere before any rerun. If `klt sim --job-status`
shows a relaunched or finished job, collect it from the copy without
launching anything: `klt sim request.json --backend batch --attach <job-id>
-o <new-dir>`. The harness has no step that turns such a collection into a
record. A client that died while its job ran, as in the sixth attempt, can
instead be replaced: rerun the row with `--resume <record-id>` and
`SKY130_PLL_KLT` pointing at a wrapper that turns the submit into
`--attach <job-id>` on the same request, which collects that job into the
record under its original id and submits nothing. That has been exercised
only as far as attaching to the running job, not through to a record.

Since the seventh attempt this is a documented step: `run_corners.py
--attach <job-id>`, with `--resume <record-id>` when the dead driver's
checkpoint survives on the host and without it otherwise, collects the job
into a record and submits nothing. Both recovered records below were
collected that way.

| Row | Record id | Fleet job | Launched (UTC) | Job wall | Longest deck | Outcome | Spend bound |
|---|---|---|---|---|---|---|---|
| 50 MHz `ff` | `20261227-052722-87e271e` | `klt-sim-74901b4a74d9` | 05:57:54 | 4946 s | 3054 s | 9/9 pass | $2.75 |
| 50 MHz `ss` | never written (`20261227-052714-87e271e`) | `klt-sim-3ecb1229b3ea` | 05:27:53 | 4807 s to reclamation | none collected | `interrupted`: Spot reclaimed at 06:48:00 UTC, no result | $2.68 |
| 50 MHz `sf` | never written (`20261227-052718-87e271e`) | `klt-sim-ceb9589bb9c5` | 05:28:30 | 4772 s to reclamation | none collected | `interrupted`: Spot reclaimed at 06:48:02 UTC, no result | $2.66 |
| 50 MHz `ff`, passes 1 and 2 | `20261227-052722-87e271e` | `klt-sim-cf66355d384a`, `klt-sim-62af07a702e8` | not launched | - | - | `batch_no_capacity`: `profile_vcpu_slice`; both cancelled at 07:25 UTC | $0.00 |

**Spend.** Job wall runs from launch to terminal status, and for a reclaimed
job to the reclamation. The `ff` job ran 4946 s, 1.37 instance-hours, at most
$2.75. The two reclaimed jobs totalled 9579 s, about 2.66 instance-hours,
at most **$5.33**, for no record. This attempt added at most **$8.07**,
rounding the three jobs' total up to the next cent; the table rounds each
job up separately, so its bounds sum to $8.09. The two cancelled jobs never
launched.

Including the earlier attempts' $15.14, runtime spend over all five attempts
is at most **$23.21** of the $50 cap. Of the $26.79 remaining, $10 stays
reserved for launch, storage and other charges, leaving **$16.79** for
runtime. The two `interrupted` jobs have no running instance; if the fleet's
`reconcile` relaunches either, it runs up to 2 h more per job, at most $4
each, and the next attempt must read both statuses before staging anything.

**What reclamation means for a row.** A 50 MHz row needs 80 to 90 min of
job wall and nothing in the request protects it: the fleet's `reconcile`
relaunches an interrupted job, but nothing checkpoints, so a long deck
restarts from its first point. Two of three rows launched together were
reclaimed within 2 s of each other at about 80 min, which suggests a shared
Spot pool event rather than two independent ones. `klt sim` accepts
`batch.capacity: "on-demand"` for the same profile on capacity Spot cannot
reclaim, at the fleet's on-demand rate and outside the Spot vCPU budget; the
harness's `build_request` does not yet send it, and choosing it is a change
to the procedure above and a decision for the issue, not for a run.

### Sixth attempt, 2026-12-27 (08:17 UTC session): no record; the admitted row finished after the fleet recorded it cancelled

A builder session (2026-12-27, from 08:17 UTC, dispatch worker
`loom-crew-10`, tree `8302620`) ran the preflight in its own session at
08:18:19 UTC and it passed: `KLT_ARTIFACT_BROKER` and
`KLT_BATCH_PROVISION_SCRIPT` were both set, and `klt_submit.preflight_batch`
and `evidence_store.preflight` returned without error. Client `klt`
0.10.14.dev484. It read both interrupted jobs first: `klt-sim-3ecb1229b3ea`
and `klt-sim-ceb9589bb9c5` were still `interrupted`, `updated_at` 06:48:00
and 06:48:02 UTC, no instance, so the fifth attempt's ledger stands with no
unseen relaunch. **No 50 MHz point was recorded: the 18 points of `ss` and
`sf` remain unrecorded**, 72 of 90 recorded, and this attempt added at most
$4.00 of runtime. The nine `sf` decks did run: their outputs are on the fleet,
uncollected and ungraded (see "The admitted `sf` job").

**Fleet reads need a profile on this host.** The provision script defaults to
an AWS profile `2am-admin` that does not exist here, where `AWS_PROFILE` is
`sccache`; `status`, `admission` and `spend` fail with `The config profile
(2am-admin) could not be found` until given `--profile batch-runner-submit`.
With it, at 08:19:18 UTC the `simlong` admission preview read `admitted` on
`m7i.4xlarge` or `m6i.4xlarge`, and at 08:19:20 UTC the fleet read 176 vCPU
in use plus 32 reserved of 224 with three `simlong` jobs running, one slot
free in the 64 vCPU slice. The live Spot rate for `m6i.4xlarge` read $0.2715
to $0.3192 per hour across AZs; the ledger keeps the $2 bound.

**Admission.** The two rows were launched 4 s apart at 08:20 UTC with the
committed invocation, the 3400 s timeout and grading: `ss` as record
`20261227-082023-8302620` (segment started 08:20:25 UTC) and `sf` as
`20261227-082027-8302620` (08:20:29 UTC). At 08:19:48 UTC, 37 s before the
first `klt sim` pass began, another sweep's `klt-sim-3d58229a5538` took the
free slot and the slice held four jobs from then. Each pass stages a job,
waits the 600 s capacity wait and is refused or admitted; the driver waits
120 s between passes. Two bounds refused passes, in the fleet's words:

```
error: 64 vCPU already running in the simlong slice + 1 instance(s) of up to
32 vCPU exceeds the simlong slice BATCH_SIMLONG_MAX_VCPU=64, and only 0
type(s) fit the 0 vCPU left (floor 2) -- the spot quota is shared with
ci-spot ...
```

and `shared_vcpu_budget`, `224 vCPU already running + 32 vCPU held by 1 other
launch(es) with unconfirmed admission ... exceeds BATCH_MAX_VCPU=224` on pass
1 and, on passes 4 and 5, `176 vCPU already running + 64 vCPU in flight` and
`192 vCPU already running + 32 vCPU in flight + 32 vCPU held`. Slots that
freed at 08:47 and 09:00 UTC went to other sweeps' jobs on their first pass.

| Row | Record id | Pass (UTC) | Staged job | Outcome | Spend bound |
|---|---|---|---|---|---|
| 50 MHz `ss` | never written (`20261227-082023-8302620`) | 1, 08:20:25 | `klt-sim-6576f7508c95` | `batch_no_capacity`: `shared_vcpu_budget`; cancelled 09:23 UTC, never launched | $0.00 |
| 50 MHz `ss` | | 2, 08:32:39 | `klt-sim-1afee1345eeb` | `batch_no_capacity`: `profile_vcpu_slice`; cancelled 09:23 UTC | $0.00 |
| 50 MHz `ss` | | 3, 08:44:57 | `klt-sim-a0c23b4cafea` | `batch_no_capacity`: `profile_vcpu_slice`; cancelled 09:23 UTC | $0.00 |
| 50 MHz `ss` | | 4, 08:57:13 | `klt-sim-82e681936a20` | `batch_no_capacity`: `shared_vcpu_budget`; cancelled 09:23 UTC | $0.00 |
| 50 MHz `ss` | | 5, 09:09:26 | `klt-sim-40eac0e02936` | `batch_no_capacity`: `shared_vcpu_budget`; cancelled 09:23 UTC | $0.00 |
| 50 MHz `ss` | | 6, 09:21:43 | `klt-sim-6538b11f0a51` | pass interrupted 09:22:27 UTC, 44 s in; no launch record; cancelled 11:07:57 UTC | $0.00 |
| 50 MHz `sf` | never written (`20261227-082027-8302620`) | 1, 08:20:29 | `klt-sim-ba27e3d93430` | `batch_no_capacity`: `profile_vcpu_slice`; cancelled 09:23 UTC | $0.00 |
| 50 MHz `sf` | | 2, 08:32:42 | `klt-sim-fc7861895f07` | `batch_no_capacity`: `profile_vcpu_slice`; cancelled 09:24 UTC | $0.00 |
| 50 MHz `sf` | | 3, 08:44:59 | `klt-sim-0700a53ea0ba` | `batch_no_capacity`: `profile_vcpu_slice`; cancelled 09:24 UTC | $0.00 |
| 50 MHz `sf` | | 4, 08:57:13 | `klt-sim-952967ff58a8` | **admitted**: `m6i.4xlarge` spot, launched 09:03:37 UTC; recorded `lost` and cancelled by the fleet 09:36:43 UTC, 1992 s after its start record; status later `done`, outputs uncollected | $4.00 |

**The admitted `sf` job.** `klt-sim-952967ff58a8` was admitted 386 s into its
fourth pass and launched as `i-036559867d3ea6bcc`, `m6i.4xlarge` spot in
us-east-1d, start record 09:03:31 UTC, instance 09:03:37 UTC. Its last
`status.json` refresh was 09:04:14 UTC, `detail: executing`, 23 s in, and
none after. At 09:36:43 UTC, as another sweep's `simlong` job ended and two
launched, the fleet wrote the job's end record with `outcome: cancelled`,
`wall_clock_sec: 1992`, and its otel record with `outcome: lost`. No client
of this session asked for that cancel: `klt sim --cancel` is the only caller
of the fleet's cancel in klt, and this session ran it on the eight refused
jobs above. Neither that cancel nor a re-issued `klt sim --cancel` at 09:50:40
UTC could terminate the instance (`WARNING: could not terminate
i-036559867d3ea6bcc ... its capacity is not released`).

**The job was not dead.** Read again about 10:54 UTC, during review of this
entry, `klt sim --job-status`
reports `done`, `elapsed_seconds` 5125, `updated_at` 10:29:16 UTC, and the
job's S3 prefix holds `outputs/report.json` and a log and rawfile for each of
the nine decks, written 10:29:15 to 10:29:17 UTC. The `lost` outcome and the
`cancelled` status of 09:36:43 were what the fleet recorded then, not the end
of the run. **Those outputs have not been collected or graded**, so this
ledger claims no pass or fail for any `sf` point.

**Instance lifetime.** At 10:53:49 UTC EC2 reported `i-036559867d3ea6bcc`
`terminated`, state reason `Client.InstanceInitiatedShutdown`, launch time
09:03:37 UTC. EC2 gave no termination timestamp, so the observation is the
bound: at most 6612 s of instance life, under the 7200 s ceiling. The ledger
keeps the ceiling charge, 2.0 instance-hours, at most **$4.00**.

**What this session got wrong.** At 09:22 UTC it stopped both drivers on the
reading that neither row had been admitted, which was wrong for `sf`: its
client was polling the running job. The check that produced the wrong reading
matched uploaded deck names beginning `ss_`/`sf_`; the fleet stores them as
`sha-<digest>-sf_-40c_1.62v.spice`, and the digest is of deck bytes, so a
match on `-sf_` after `sha-` identifies this campaign's jobs. The interrupt
killed the client, not the job. At 09:33 UTC the session resumed the row as
`run_corners.py ... --resume 20261227-082027-8302620` with `SKY130_PLL_KLT`
pointing at a wrapper that replaced the harness's submit with
`--attach klt-sim-952967ff58a8`, so the unmodified harness attached to the
same job and submitted nothing. That attach saw the job `running`, then the
09:36:43 cancel, and exited `batch_job_cancelled`; the driver wrote no
record, as it does for any failed batch submit. That route reaches a job
whose client died without staging a replacement and without a harness change,
but it has not yet carried a job through to a record; a `--attach` flag on
`run_corners.py` would make it a documented step instead of a wrapper.

**Reading a driver while it waits.** The driver's retry lines (`fleet at
capacity (...; staged job klt-sim-...)`) go to stdout, which Python
block-buffers when it is redirected, so a log file stays empty until the
driver exits; this session saw five refusals only after the interrupt
flushed them. Run the driver with `python3 -u`, or read the fleet's
inventory and `klt sim --job-status`, and budget 600 s per pass plus 120 s
between passes against the time left to collect a row.

**Spend.** This attempt added at most **$4.00**, the admitted job charged to
the 2 h ceiling. Including the earlier
attempts' $23.21, runtime spend over all six attempts is at most
**$27.21** of the $50 cap. Of the $22.79 remaining, $10 stays reserved for
launch, storage and other charges, leaving **$12.79** for runtime: three rows
at the 2 h ceiling ($4 each), or two with $4.79 to spare. The eight refused
jobs have no launch record, and neither does the interrupted pass's
`klt-sim-6538b11f0a51`; all nine are `cancelled`.

### Seventh attempt, 2026-12-27 (11:59 UTC session): both rows recovered, 90 of 90 points recorded

A builder session (2026-12-27, from 11:59 UTC, dispatch worker
`loom-crew-9`, tree `480797d8`) ran the preflight above in its own session
at 12:00:06 UTC and it passed: `KLT_ARTIFACT_BROKER` and
`KLT_BATCH_PROVISION_SCRIPT` were both set, and `klt_submit.preflight_batch`
and `evidence_store.preflight` returned without error. Client `klt`
0.10.14.dev691+gdc18df03ad5a. It read the fleet jobs first, at 12:00:15 to
12:00:20 UTC:

| Job | Row | Read at 12:00 UTC | Instance | Conclusion |
|---|---|---|---|---|
| `klt-sim-952967ff58a8` | 50 MHz `sf`, sixth attempt pass 4 | `done`, `elapsed_seconds` 5125, `updated_at` 10:29:16 UTC; `outputs/` and `inputs/` present under its S3 prefix | `m6i.4xlarge` (spot, us-east-1), terminated 10:53 UTC | collected below; nothing relaunched |
| `klt-sim-3ecb1229b3ea` | 50 MHz `ss`, fifth attempt | `interrupted`, spot reclamation, `updated_at` 06:48:00 UTC | none | no relaunch in the 5 h since; nothing to collect |
| `klt-sim-ceb9589bb9c5` | 50 MHz `sf`, fifth attempt | `interrupted`, spot reclamation, `updated_at` 06:48:02 UTC | none | same; superseded by the sixth attempt's `sf` job |
| `klt-sim-6538b11f0a51` | 50 MHz `ss`, sixth attempt pass 6 | `cancelled`, `updated_at` 11:07:57 UTC | none | never launched |

So the fifth attempt's ledger stands with no unseen `reconcile` relaunch:
both reclaimed jobs have had no instance since 06:48 UTC. Their staged
requests and receipts stay on `loom-crew-12`, which this session cannot
read; neither job has an output to collect, and `ss` is run fresh below.

**Fleet reads.** The provision script's default profile `2am-admin` does not
exist here either; `status`, `admission` and `spend` need
`--profile batch-runner-submit`. At 12:02:17 UTC the fleet read 64 vCPU in
use of 224 with four `sim` instances running and no `simlong` job; at
12:02:25 UTC the `simlong` admission preview read `admitted` on
`m7i.4xlarge`, `m6i.4xlarge` or `c7i.8xlarge`. The live Spot rate for
`m6i.4xlarge` read $0.2687 to $0.3712 per hour across AZs at 12:02:30 UTC;
the ledger keeps the $2 bound. By 12:16 UTC the shared budget was full
again (224 vCPU in use), so the window was the one the sixth attempt did
not get.

**50 MHz `ss`: launched.** The committed invocation, with the 3400 s timeout
and grading, started at 12:03:15 UTC as record
`20261227-120315-480797d` (tree `480797d8`, the commit the issue verifies).
Its nine decks were uploaded at 12:03:20 UTC, `sha-604601cb174a2511-ss_-40c_1.62v.spice`
among them, the digest every sixth-attempt `ss` pass uploaded, so the decks
are byte-identical to that attempt's. The pass was admitted 256 s in, inside
its `--wait-for-capacity 600` window: `klt-sim-54dae1f66ed1`, `m6i.4xlarge`
spot in us-east-1d, start record 12:07:54 UTC showing `executing`. The
driver ran detached with `python3 -u`, and the job id was read from the
upload time under `jobs/` and the fleet's instance inventory, since the
client's launch line is captured by the driver and not visible while it
waits. Its client was cancelled out from under it at 13:02 UTC
(below); the row was collected at 13:55 UTC as **1/9 pass**, eight decks
timed out at 3400 s.

**50 MHz `sf`: recovered, 9/9 pass.** Record
[`20261227-121501-b06e640`](../pll-iq-50mhz/records/20261227-121501-b06e640.md),
job `klt-sim-952967ff58a8` (launched 09:03:37 UTC, `done` at 10:29:16 UTC,
5125 s), collected in 36 s at 12:15 UTC: **9/9 pass**. Nothing was
simulated and nothing was submitted for this record. Deck durations 2317
to 3230 s, 116 to 162 engine-seconds per simulated microsecond, on the
pool of 8 the fleet reports; the longest deck, `sf` at -40 C and 1.98 V,
had 170 s of the 3400 s budget to spare. All nine points lock at 5.00 to
5.02 us with CLK90 lags 93.43 to 95.60 deg against 90 +/- 72; CLK duty
50.07 to 50.19% and CLK90 duty 49.28 to 49.81% against 45 to 55%; CLK
frequency 49.99 to 50 MHz against 50 MHz +/- 10%. As in every recorded
row, the slowest deck is at -40 C and the fastest at 125 C.

**How `sf` was collected.** The README's two routes were the klt attach
(`klt sim request.json --backend batch --attach <job-id>`) and the resume
wrapper (`--resume` plus a `SKY130_PLL_KLT` shim). The resume route needs
the record's checkpoint, which is in the sixth attempt's tree on
`loom-crew-10` and not on this host. This session made the attach a
documented step instead: `run_corners.py --attach <job-id>` (commit
`b06e640`, `sim/harness/cp_klt.py`), which builds the same decks and
request a submit would and runs `klt sim --attach` on them. klt reads the
job's own `inputs/request.json`, refuses a job whose deck ids differ from
the run's, polls and collects it, and launches nothing; the capacity wait
is dropped for that invocation (klt refuses the two flags together) and a
failed attach is not retried. The record's execution note names the job
and says the run submitted nothing. The invocation:

```sh
python3 sim/run_corners.py pll-iq-50mhz --executor batch --jobs 8 \
  --corners sf --subset-reason "One of five DR-003 process rows within the campaign cap" \
  --attach klt-sim-952967ff58a8
```

**What the collection verified.** The job's S3 `inputs/` hold nine decks
named `sha-<digest>-sf_<temp>_<supply>.spice`; all nine digests equal the
SHA-256 values the record's manifest lists for the decks this run built
from the committed bench, so the fleet ran byte-for-byte the decks the
committed harness produces today. The record's netlist snapshot hash
equals the `ff` record's (`20261227-052722-87e271e`), so both rows are the
same circuit revision. The record id is new (`...-b06e640`), not the
sixth attempt's staged `20261227-082027-8302620`, because the collection
is a record written from this tree; the record carries the job id, and
the ledger below links the two.

**The fleet cancelled the `ss` job while its instance kept running.** At
13:02:47 UTC, 3311 s after launch, `status.json` was written `cancelled`
and at 13:02:55 UTC the fleet wrote the job's end record; no client of
this session asked for that cancel, and two other sweeps' `simlong` jobs
launched at 13:05:17 and 13:06:00 UTC. The client polling the job exited
`batch_job_cancelled`. The driver then read that as a capacity refusal --
the invocation's captured output still held the `batch_no_capacity` lines
from its earlier 256 s wait, which the retry predicate matches anywhere
in the output -- and began a 120 s sleep before resubmitting the row as a
new paid job. This session stopped the driver inside that sleep: the
staging directory holds only the original request and decks, no second
job was uploaded, and nothing was replaced. EC2 showed `i-079ad8cc6b3401ff1`
`running` at 13:11 UTC, so, as in the sixth attempt, the cancel was the
fleet's record and not the end of the run. The instance was left to
finish, and the job was read again instead of paid for again.

**50 MHz `ss`: recovered, 1/9 pass.** Record
[`20261227-120315-480797d`](../pll-iq-50mhz/records/20261227-120315-480797d.md),
job `klt-sim-54dae1f66ed1` (`m6i.4xlarge` spot in us-east-1d, launched
12:07:36 UTC, `failed` with klt's exit 4 at 13:53:44 UTC, 6368 s from launch). The worker's own final status write replaced
the fleet's `cancelled` with `done` at 13:53:44 UTC, with a log and
rawfile for each of the nine decks under `outputs/`, and the row was
collected at 13:55 UTC with the checkpoint the dead driver left
on this host:

```sh
python3 sim/run_corners.py pll-iq-50mhz --executor batch --jobs 8 \
  --corners ss --subset-reason "One of five DR-003 process rows within the campaign cap" \
  --resume 20261227-120315-480797d --attach klt-sim-54dae1f66ed1
```

The record keeps its original id and says it ran in two segments: the
first submitted the job at 12:03 UTC from `480797d8`, the second attached
to it and submitted nothing. Deck durations: `ss` at 125 C and 1.98 V ran 2942 s and **passed** -- lock at
5.02 us, CLK90 lag 92.38 deg against 90 +/- 72, CLK duty 50.10% and CLK90 duty
49.76% against 45 to 55%, 50 MHz. The other eight decks -- all three at -40 C,
all three at 27 C, and 125 C at 1.62 and 1.80 V -- each ran to the manifest's
3400 s per-deck timeout and were killed with no dump, so they are **FAIL**
with every waveform quantity missing. That is the row's own result, recorded
as the committed grading grades it: the `ss` decks are slower than every row
so far (`ff` 2198 to 3054 s, `sf` 2317 to 3230 s, `tt` 2434 to 3347 s), and
the timeout this record was graded against is not raised here. The job's pool
was 8 as requested, so the nine decks ran as eight at once and then the ninth
alone: 3400 s plus 2942 s is the 6353 s the fleet reports.


**Spend.** The `sf` collection added **$0.00**: its job's ceiling charge of
$4.00 was booked to the sixth attempt, and an attach submits nothing.
The `ss` job ran 6368 s from launch to its terminal status, 1.77 instance-hours,
at most **$3.54** at the $2 bound; EC2 showed its instance `terminated` at
13:54 UTC, so this is a closed charge, not a ceiling. This attempt added at
most **$3.54**. Runtime spend over all seven attempts is at most **$30.75**
of the $50 cap. Of the $19.25 remaining, $10 stays reserved for
launch, storage and other charges, leaving **$$9.25** for runtime.
### Point ledger

| Frequency | Process row | Points | Record | Status |
|---|---|---|---|---|
| 25 MHz | tt | 9 | [`20261226-205632-87f9934`](records/20261226-205632-87f9934.md) | recorded, 9/9 pass |
| 25 MHz | ff | 9 | [`20261226-220123-87f9934`](records/20261226-220123-87f9934.md) | recorded, 8/9 pass (1 FAIL, 1 timed out) |
| 25 MHz | ss | 9 | [`20261227-010142-1474431`](records/20261227-010142-1474431.md) | recorded, 9/9 pass |
| 25 MHz | sf | 9 | [`20261227-010209-1474431`](records/20261227-010209-1474431.md) | recorded, 9/9 pass |
| 25 MHz | fs | 9 | [`20261227-010213-1474431`](records/20261227-010213-1474431.md) | recorded, 9/9 pass |
| 50 MHz | tt | 9 | [`20261227-010217-1474431`](../pll-iq-50mhz/records/20261227-010217-1474431.md) | recorded, 8/9 pass (1 FAIL, 1 timed out) |
| 50 MHz | fs | 9 | [`20261226-220123-87f9934`](../pll-iq-50mhz/records/20261226-220123-87f9934.md) | recorded, 2/9 pass (7 FAIL, 7 timed out) |
| 50 MHz | ff | 9 | [`20261227-052722-87e271e`](../pll-iq-50mhz/records/20261227-052722-87e271e.md) | recorded, 9/9 pass |
| 50 MHz | ss | 9 | [`20261227-120315-480797d`](../pll-iq-50mhz/records/20261227-120315-480797d.md) | recorded, 1/9 pass (8 FAIL, 8 timed out at 3400 s); collected from job `klt-sim-54dae1f66ed1` after the fleet wrote it cancelled |
| 50 MHz | sf | 9 | [`20261227-121501-b06e640`](../pll-iq-50mhz/records/20261227-121501-b06e640.md) | recorded, 9/9 pass; collected from the sixth attempt's job `klt-sim-952967ff58a8` |

90 points recorded: 73 passing and 17 failing on the per-deck timeout (eight
at 2700 s, nine at 3400 s); none unrecorded. Every row is one record, and
no point failed for losing lock.

### What the next attempt needs

No row is unrun: each of the ten process rows at 25 and 50 MHz has a
record, and the 17 timeout FAILs above are recorded misses, not gaps. The
campaign's evidence is complete against the ruling's two frequencies and
the DR-003 grid; nothing below authorizes another launch.

- **The two fifth-attempt jobs stay `interrupted` on the fleet** with no
  instance (`klt-sim-3ecb1229b3ea`, `klt-sim-ceb9589bb9c5`), and
  `klt-sim-6538b11f0a51` (sixth attempt, `ss` pass 6) stays `cancelled`,
  never launched. `klt sim --cancel` refused the first two at 07:19 UTC
  (`nothing to cancel, nothing written`). A `reconcile` relaunch of either
  would be spend this ledger has not seen; read both statuses before any
  further batch work on this campaign, and account for a relaunch if one
  happened.
- **Collect before replacing.** `run_corners.py --attach <job-id>` now
  collects a job an earlier driver submitted, with `--resume <record-id>`
  when that driver's checkpoint survives on the host and without it
  otherwise. Read `klt sim --job-status` first; a job whose instance EC2
  still shows `running` is not dead, whatever its `status.json` says.
- **A cancel is not a capacity refusal.** In the seventh attempt the
  driver's client exited `batch_job_cancelled` after the fleet cancelled
  the running `ss` job, and the retry predicate read that as
  `fleet at capacity` because the invocation's captured output still held
  the `batch_no_capacity` lines from its earlier 256 s wait; the driver
  would have resubmitted the row as a new paid job 120 s later and was
  stopped by hand. The predicate in `sim/harness/klt_submit.py` matches a
  capacity marker anywhere in the output, so a cancelled job whose
  submission had waited for capacity is retried. Until that is fixed, a
  driver whose job the fleet cancels must be stopped before its next
  retry; stopping the driver does not stop the job.
- **The fleet cancelled two of this campaign's running jobs** while their
  instances kept running to completion: `sf` in the sixth attempt (33 min
  in) and `ss` in the seventh (55 min in, two minutes before two other
  sweeps' `simlong` jobs launched). No client of either session asked for
  either cancel. Both jobs wrote their own final status over the fleet's
  `cancelled`, which is what made them collectable.
- A 50 MHz `ss` retry would need more than the 3400 s per-deck timeout for
  eight of its nine decks. That is a change to the committed bench and to
  the whole-job arithmetic (eight decks at once plus a ninth, within the
  7200 s `simlong` ceiling), so it is a decision for the issue, not for a
  run; the record above stands until a decision record changes the
  budget.
- The harness gap above and the fleet's cancel-while-running behaviour
  are recorded here for the issue; neither changes a recorded result.

### Optional retries of the timed-out rows

Retry 25 MHz `ff`, 50 MHz `fs` or 50 MHz `tt` only as a complete nine-point
replacement. Use one job per row with all three temperatures and supplies.
In particular, a `--temps=-40` retry of 50 MHz `tt` would remove six passing
measurements from the current report. If the full row cannot fit the 7200 s
ceiling or the remaining budget, keep the timeout recorded.

A 50 MHz `ss` replacement is not in that list's reach: eight of its nine
decks ran past 3400 s, so the row needs a longer per-deck timeout than the
committed bench sets, and that is a decision for the issue (see "What the
next attempt needs").

Choose the command for the row being retried. Each `--supersedes` names the
record in that frequency's own directory.

```sh
python3 sim/run_corners.py pll-iq-25mhz --executor batch --jobs 8 \
  --corners ff --subset-reason "One of five DR-003 process rows within the campaign cap" \
  --supersedes 20261226-220123-87f9934

python3 sim/run_corners.py pll-iq-50mhz --executor batch --jobs 8 \
  --corners fs --subset-reason "One of five DR-003 process rows within the campaign cap" \
  --supersedes 20261226-220123-87f9934

python3 sim/run_corners.py pll-iq-50mhz --executor batch --jobs 8 \
  --corners tt --subset-reason "One of five DR-003 process rows within the campaign cap" \
  --supersedes 20261227-010217-1474431
```
