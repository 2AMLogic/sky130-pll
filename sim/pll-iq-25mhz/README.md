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
