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
the actual rate. Each deck has a 2,700 s timeout. Two waves plus startup fit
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

### Second attempt, 2026-12-26: two process rows recorded, 72 points open

A builder session (2026-12-26 20:53-23:53 UTC, dispatch worker
`loom-crew-3`, tree `87f99340`) ran the probe row, then submitted the other
nine. Two process rows are recorded, 18 of the 90 points, and 17 of those
pass. 50 MHz `fs` was launched and had not returned when this section was
written (9 points); the other 63 points are **unrun**. All 73 are listed in
the ledger below. No limit was touched and the first attempt's
section above is unchanged.

Prerequisites, checked before submitting: `KLT_ARTIFACT_BROKER` answered
`/healthz`, `evidence_store.preflight` and `klt_submit.preflight_batch`
passed, `KLT_BATCH_PROVISION_SCRIPT` named `infra/aws/batch-fleet-provision.sh`.
Client `klt` 0.10.14.dev14; fleet runner klt 0.10.0, ngspice 47.

**Probe row.** 25 MHz `tt`, record
[`20261226-205632-87f9934`](records/20261226-205632-87f9934.md). Its first
`klt sim` pass was refused `batch_no_capacity` at `shared_vcpu_budget` after
the 600 s wait and left `klt-sim-f8dfe87bddbc` staged; the harness retried
and its second pass was admitted. Submitted 21:09:10 UTC, launched 21:10:11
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
to 49.94%. 50 MHz `fs`, job `klt-sim-e8cfca0d2b4f`, launched 22:02:23 UTC,
had not returned when this section was written.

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
were still running at 22:52 UTC; the first ended at 23:18 UTC, past the
point at which another row could finish inside the session. The seven drivers were stopped at 22:32 UTC and
the 21 jobs they had staged were cancelled, none launched.

| Row | Record id | Fleet job | Launched (UTC) | Job wall | Longest deck | Outcome | Spend bound |
|---|---|---|---|---|---|---|---|
| 25 MHz `tt` | `20261226-205632-87f9934` | `klt-sim-0c29d7f7f7b5` | 21:10:11 | 2949 s | 1791 s | 9/9 pass | $1.64 |
| 25 MHz `ff` | `20261226-220123-87f9934` | `klt-sim-07a90c7936a5` | 22:03:18 | 4535 s | 2700 s | 8/9 pass | $2.52 |
| 50 MHz `fs` | `20261226-220123-87f9934` | `klt-sim-e8cfca0d2b4f` | 22:02:23 | running at 23:05 UTC | - | not returned | at most $4.00 |
| 25 MHz `ss`, `sf`, `fs`; 50 MHz `tt`, `ss`, `ff`, `sf` | never written | 21 staged, all cancelled | not launched | - | - | `batch_no_capacity`: `profile_vcpu_slice` (10), `shared_vcpu_budget` (4) | $0.00 |

**Spend.** The fleet report carries no billed cost, so spend is stated as
instance-hours at the $2 per instance-hour bound the budget above uses; the
on-demand list rate of `m6i.4xlarge` is $0.768 and Spot prices below it.
The probe used 0.82 instance-hours, at most $1.64; 25 MHz `ff` 1.26
instance-hours, at most $2.52. The row still running is bounded at the 2 h
ceiling, $4. The campaign's spend is then at most $8.16 of the $50 cap, with
at least $41.84 left.

### Point ledger

| Frequency | Process row | Points | Record | Status |
|---|---|---|---|---|
| 25 MHz | tt | 9 | [`20261226-205632-87f9934`](records/20261226-205632-87f9934.md) | recorded, 9/9 pass |
| 25 MHz | ff | 9 | [`20261226-220123-87f9934`](records/20261226-220123-87f9934.md) | recorded, 8/9 pass (1 FAIL, 1 timed out) |
| 25 MHz | ss, sf, fs | 9 each, 27 | none | unrun: `batch_no_capacity` (`profile_vcpu_slice`, `shared_vcpu_budget`) to the session cutoff; 9 staged jobs cancelled, none launched |
| 50 MHz | fs | 9 | none yet; record id `20261226-220123-87f9934` when the job returns | launched 22:02:23 UTC as `klt-sim-e8cfca0d2b4f`, not returned by the session cutoff |
| 50 MHz | tt, ss, ff, sf | 9 each, 36 | none | unrun: `batch_no_capacity` (`profile_vcpu_slice`, `shared_vcpu_budget`) to the session cutoff; 12 staged jobs cancelled, none launched |

17 points recorded and passing; 9 launched and not returned by the cutoff;
63 unrun.

### What the next attempt needs

- 50 MHz `fs` was launched and had not returned at the cutoff. Its driver
  runs detached from the session that started it and writes
  `records/20261226-220123-87f9934.md` if this checkout still exists;
  otherwise `--resume 20261226-220123-87f9934` with the same `--corners fs`
  and `--subset-reason` completes it from the staged checkpoint without new
  spend (issue #212). Read `klt sim --job-status klt-sim-e8cfca0d2b4f` before
  paying for the row again.
- The seven unrun rows in the ledger, with the procedure above and the same
  invocation. Launch rows one at a time, a few seconds apart: same-second
  launches of one frequency share a record id and the campaign lock turns the
  duplicates away before staging, and a burst of DR-012 preflights is
  answered `HTTP 429: busy`. Neither costs anything, but both lose the row.
- `simlong` runs at most four jobs at once across the fleet, this campaign's
  own rows included, so the rows also queue behind each other. A row is
  about 49 minutes of job wall on `m6i.4xlarge`; seven rows are about three
  hours of fleet time even if every launch is admitted at once.
- The shared budget was oversubscribed at every sample of this session too,
  with the same durable requests of finished jobs. The fleet operator's
  `reconcile` from the first attempt still applies.
