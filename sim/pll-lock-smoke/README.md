# sim/pll-lock-smoke -- one-point batch-route smoke for the pll-lock campaign (issue #365)

Proves the `klt sim` `decks[]` **batch route** (`sim/harness/cp_klt.py`,
`--executor batch`) end to end on the real Spot fleet for a transient
`measure` manifest -- the route #366 gave `sim/pll-lock` and `sim/loop-ripple`,
which until this smoke had only mocked-`klt` tests
(`sim/tests/test_measure_batch.py`): the fleet accepts the caller-composed
deck, runs it, returns the declared dump, and the unchanged `runner.judge` /
`measure` reducer read the returned file exactly as a local run's would be.
It is a **route check, not a lock measurement**, and it is **not** the
45-point grid (#218).

- `testbench/tb.json` -- the `../pll-lock/` contract cut to **one deck**: the
  nominal point (tt, 27 degC, 1.80 V), the transient cut to its first 1 us,
  started warm (below). DUT, reference, reset, the ring nudge, the 20 ps dump
  grid, TMAX 200 ps, `reltol=1e-4` and the lock criterion are the main
  campaign's, unchanged.
- The schematic is `../pll-lock/testbench/tb_pll_lock.sch`, shared, not copied.
- `records/20261130-060721-b431652.md` -- the smoke, **PASS** (see "Status").

## Why the window is one microsecond

A `pll-lock` point is one `tran 20p 100u 0 200p` transient under
`reltol=1e-4`. The batch fleet kills a whole job at `BATCH_MAX_JOB_SECONDS`
-- 3600 s on its default `sim` profile, 7200 s on `simlong` (2am
`infra/aws/batch-fleet.env`) -- and returns every unit `batch_job_timeout`,
recovering nothing; `klt sim`'s ceiling check only warns, so an over-long deck
is launched, billed and then lost. This smoke measured the fleet's speed on
this deck: **1 us of oscillating closed loop took 83.5 s** on a `c7i.4xlarge`
spot instance (29,360 internal timesteps, about 34 ps per step). A whole
`pll-lock` point is about 80 us of oscillation after its cheaper quiescent
cold start (next section), so about 1.9 h in one engine -- over the ceiling.
`pll-lock --executor batch` therefore cannot mint a record as the route
stands, exactly as `pfd-cp --executor batch` cannot (issue #625, the `cp`
analogue); the grid (#218) needs a point split across several decks of one
job or a longer ceiling. The smoke's own `timeout_s` (2400 s) is chosen so
`klt sim`'s one-unit job bound (`timeout_s` + 120 s) stays under the ceiling
too, which `sim/tests/test_harness.py` (`PllLockSmokeManifestTests`) pins.

## Why it starts warm

The smoke's one method difference from `sim/pll-lock` is the initial
condition, and it is forced by what a short window of the true cold start
contains. DR-005 starts every `pll-lock` point from a discharged loop filter
(`v(xxxtop.vctrl)=0`, `v(xxxtop.cp)=0`, `v(xxxtop.xxlf.z1)=0`). From there
the ring is **off**: the cold-start charge-pump ramp is 22-34 mV/µs (DR-005)
and this ring free-runs only above about 0.6 V, so `CLK` stays flat for
roughly the first 20 us of every point (the lock `sim/pll-lock-mc` records at
24-30 us is the end of that ramp, not a 1 us event). A window short enough to
fit the ceiling would record 0 rising edges -- a vacuous route check, and a
FAIL against the manifest's own oscillation criterion. Checked directly
before this smoke was designed: the discharged deck run for its first 200 ns
returns `v(CLK)` identically 0.

So the smoke keeps DR-004's ring nudge and initializes the three storage nodes
**charged to 0.9 V**, a committed point of the open-loop VCO record
(`sim/vco/records/20260904-163130-f3ae976.md`: 318.1 MHz at tt/27 degC/1.8 V),
well inside the tuning range. At one voltage on all three nodes no branch of
the filter carries current at t=0 -- the state a slow cold-start ramp leaves
-- so the ring oscillates from its first cycles and the PFD, charge pump,
loop filter and divider all act on real edges inside the window.

## Reproduction

```sh
python3 sim/run_corners.py pll-lock-smoke --executor batch
```

`measure` manifests are **not** auto-routed on a `KLT_SIM_BACKEND=batch` host
(only `cp` and, since #653, `ac` manifests are), so `--executor batch` is passed explicitly. A
refused or failed submit exits nonzero and writes no record; nothing is ever
run locally to stand in for the fleet. `--executor local` runs the same deck
on the host (one point; a debug aid and the cross-check below, not the smoke).

## Reading the record

A **PASS** verdict says the route carried the deck, the declared dump came
back, and the unchanged judge and reducer read it: ngspice exited 0 with the
completion marker and no `Error:` line, the 50,001-sample dump parsed, and its
264 rising edges met the manifest's oscillation criterion. The result table
is the ordinary `measure` table for one point, read with the warm start in
mind:

- the loop starts at the VCO's 0.9 V frequency (first period 3.137 ns, about
  319 MHz) and pulls down toward 250 MHz; the lock criterion is met at
  **469 ns**, with a post-lock mean of **247.6 MHz** and **50.5 %** duty over
  the rest of the window;
- that lock time is a property of this **warm** start -- the loop began inside
  its pull-in range -- and says nothing about lock time from the DR-005 cold
  start (`sim/pll-lock` owns that question, row 8);
- no period jitter is computed (the smoke carries no `jitter` block) and
  nothing is cited against a spec row.

## Status (2026-11-30): PASS

Record `records/20261130-060721-b431652.md`, minted at repo commit `b431652`
(clean tree): **1/1 points PASS**. Job `klt-sim-897f779e4753`, `c7i.4xlarge`
spot, default `sim` image profile, runner `klt` 0.9.0 / client `klt`
0.9.3.dev6087 (`runner_compatibility: match`, request feature `decks`
supported), ngspice 47 (KLU build) on an image whose PDK stamp matches this
repo's `sim/pdk.json` pin (`open_pdks f6eeac7d`, `pdk_stamp_comparison:
match`); unit duration 83.5 s, job 89 s. The deck shipped byte-for-byte
(SHA-256 `829b882e...` in the record's manifest; the fleet report's own
`deck_sha256` is the same value), the one declared dump
(`tt_27c_1.80v-point000.raw`, 1.65 MB) came back, and the unchanged
`runner.judge` and `measure` reducer read it.

**Local cross-check: the returned dump is byte-for-byte a local run's.** The
same deck (the local PDK root in place of `$PDK_ROOT`) was run once on the
dispatch host through one `ngspice -b` (ngspice 47, xschem 3.4.7, the same
`.spiceinit`, 168 s on a loaded host): its dump has the same SHA-256 as the
fleet's (`474e603f...`, 50,001 samples) and the same 264 edge times to the
last printed digit -- locked at 469.04 ns, 247.606 MHz, 50.47 % duty. So the
model library the fleet loaded is the one the local deck names, and the
reduction of the returned dump is the local code path itself.

What this record is **not**: a `pll-lock` point at its real window or cold
start, the 45-point grid, or any statement about rows 8, 9 or 14.

## Evidence discipline

Records under `records/` are append-only; a rerun mints a new record that
names the one it supersedes. The returned dumps and logs are stored in the
artifact store (DR-012) and the record's artifact manifest is committed under
`manifests/artifacts/`.
