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

### Point ledger

| Frequency | Process row | Points | Record | Why unrun |
|---|---|---|---|---|
| 25 MHz | tt, ff, ss, sf, fs | 9 each, 45 | none | `batch_no_capacity` (`shared_vcpu_budget`); `tt` was submitted and refused, the other rows were held behind the probe row |
| 50 MHz | tt, ff, ss, sf, fs | 9 each, 45 | none | not submitted: held behind the 25 MHz `tt` probe row |

### What the next attempt needs

- A fleet window in which `klt sim --list-jobs` shows the shared vCPU budget
  with room for 16 vCPU, or the two finished-job reservations retired by the
  fleet operator's `reconcile`.
- Then the procedure above, unchanged: one row first, read its cost, longest
  deck and pool width, then the other nine. At `--jobs 8`, each request
  with two or more decks ships the pin and the record identifies it.
- Each row takes about an hour of job wall at the README's estimate. Budget
  the session for the wait as well as the run: this attempt spent 84 minutes
  in the queue across two submissions before a single deck started.
