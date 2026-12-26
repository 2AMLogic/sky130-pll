# sim/pfd-cp -- standalone PFD + charge-pump campaign (issue #250, part of #247)

Characterizes the **unchanged** `design/pfd-cp/pfd_cp.sch` in isolation, through
its actual ports `VDD GND REF DIV CP`. There is no VCO, loop filter or divider,
and no internal node is forced. It is mechanism evidence only: it cites spec
row 10 (the UP/DN charge-asymmetry half; the ripple-in-lock half is #166) and
gives row 12 prerequisite context (bias/Icp). It measures no assembled-loop
power and ratifies nothing; both rows stay DRAFT.

- `testbench/tb_pfd_cp.sch` -- DUT + supply `V1` + stimulus `VREF`/`VDIV` +
  ideal clamp `VCLAMP` from CP to ground. Positive `i(VCLAMP)` is charge
  delivered into CP (UP); negative is DN.
- `testbench/tb.json` -- the whole campaign contract (the `cp` block, see
  `sim/harness/README.md` "Charge-pump current/charge analysis"): 10 MHz, 50 %
  duty, 100 ps edges, first REF edge at 100 ns, positive offset = DIV later
  than REF, VCTRL/VDD = 0.1..0.9, 15 phase offsets from -25 ns to +25 ns,
  20 settle + 10 integrated periods, 5 ps dump/max step, and the
  operating-point vectors (NB, PB and the RBIAS reference-branch current,
  `@r.xx1.xrbias.rend1[i]`, reported with ngspice's sign). Gate nodes
  `xx1.up` (active high, drives the PMOS switch through `UPB`) and `xx1.dn`
  (active high, gates the NMOS switch) select exclusive-pulse samples.
- `../pfd-cp-resolution/` -- the separately identified **nominal finer-grid
  diagnostic** (tt, 27 degC, 1.8 V; zero and +/-0.1 ns at midrail, 2.5 ps vs
  5 ps). It is its own slug so its record cannot be mistaken for the grid.
- `../pfd-cp-smoke/` -- the **one-deck batch-route smoke** (issue #290): this
  campaign's nominal point cut to the VCTRL 0.5 VDD row, run once through the
  `klt sim` fleet route to prove it end to end. Also its own slug.
- `records/20261225-231501-edafc9b.md` -- the **nominal point** (tt, 27 degC, 1.80 V; all 135
  transients) run once through the sharded batch route as one fleet job
  (issue #625): **PASS**. A one-point subset of the grid, recorded as such;
  not the grid.

The 45-point grid is tt/ff/ss/fs/sf x -40/27/125 degC x 1.62/1.80/1.98 V.
The compliance rule (both plateau magnitudes within 10 % of midrail, expected
signs, contiguous sampled VCTRL interval around 0.5 VDD) is provisional
characterization methodology, not a spec pass; unsampled boundaries are never
interpolated.

## Reproduction

```sh
python3 sim/run_corners.py pfd-cp --executor batch      # full 45-point grid: one fleet job per point (#250)
python3 sim/run_corners.py pfd-cp --executor batch --corners tt --temps 27 --supply-tol 0 \
  --subset-reason "#625 nominal point" --supersedes 20261225-231501-edafc9b
python3 sim/run_corners.py pfd-cp-resolution            # nominal 2.5 ps vs 5 ps diagnostic
```

Each point is 135 transients of ~3.1 us at 5 ps, about 90 s each on the
fleet at the pool the route asks for, so the full grid is long enough that it
belongs on a fleet, not on a shared dispatch host: one point is one job of
about 30 min there (measured 2026-12-25, below), so the 45-point grid is
45 such jobs, about 22.6 h of job wall run one after another.

### Execution backend: the sharded batch route (issues #290 and #625)

`klt sim` corner requests cannot express this campaign's per-coordinate PULSE
stimulus. (The SSH-fleet `--executor remote` was retired in #425.) The harness
therefore has a dedicated route, `--executor batch` (`sim/harness/cp_klt.py`):
each PVT point travels as a `klt sim` `decks[]` request run on the Spot batch
fleet, with the returned dumps reduced by the unchanged `cpmeasure` reducer.
On a host that exports `KLT_SIM_BACKEND=batch` it is chosen automatically
for this manifest. A refused or failed submit is reported and the run exits
nonzero; it never falls back to a local run of the grid. See
`sim/harness/README.md`, "Batch-fleet route (`cp`, `measure`, `ac`, bare plumbing)".

**One point is one job of shard decks (#625).** A whole point is 135
transients, about 90 s each on the fleet with 8 shard decks in
flight (measured 2026-12-25; 72 s at a pool of 2 on 2026-11-30, and the #290
one-deck smoke, job `klt-sim-b8458ac51413`, had put a deck alone at about
60 s), so about 3.4 h in one engine, against the fleet's whole-job
ceiling of 3600 s (`BATCH_MAX_JOB_SECONDS` on the default `sim` profile; a
job killed there returns every unit `batch_job_timeout` and recovers
nothing). The route cuts a point's transients, in execution order, into
shards of at most `--batch-transients-per-shard` (default 5: 27 shards),
the operating point in the first, each shard being the point's own patched
netlist with only its share of the `.control` block, and submits the 27
shards as one job, asking for a pool of 8 workers (the fleet instance's
physical cores). The fleet's runner gives it that pool (from `klt` 0.10.0;
before, it ran 2 whatever was asked), each deck pinned to one thread
(`set num_threads=1` appended to the shipped `.spiceinit`: unpinned, eight
`ngspice` processes oversubscribe the instance and a transient does not
finish in half an hour), and the nominal point took 1809 s of job wall:
a five-transient shard ran 450 s and the first, with the operating
point, 447 s. `cp.timeout_s` (21600 s) remains the local whole-point
timeout; `cp.shard_timeout_s` (1800 s) is the per-shard-deck budget on this
route.

**Status as of 2026-12-25: the nominal point has run once through the route as
one job and passed.** Record `records/20261225-231501-edafc9b.md`, job `klt-sim-9062aed27879` (`c7i.4xlarge`,
spot, default `sim` profile, runner klt 0.10.0 / client klt 0.10.12.dev16+g9ff9a5764e1a,
ngspice 47): 1809 s of job wall, the job's report saying the pool that ran
was 8, all 136 declared dumps (the operating point and the 135
transients) returned, judged by the unchanged `runner.judge` and reduced by
the unchanged `cpmeasure` reducer: **1/1 PASS**, every coordinate settled. The operating point (NB 0.65229 V, PB 0.71265 V, IREF -1.8074e-06 A) equals the `pfd-cp-smoke` record's to the printed digits. It is a
one-point subset of the grid (tt / 27 degC / 1.80 V), recorded as such; no
other PVT point is measured by it.

The submitted revision `edafc9b8` used 72 s per transient and
`--batch-in-job-workers 4`. The busiest worker was scheduled for seven
five-transient decks, giving the recorded bound of 3450 s
(35 × 72 s × 1.25 + 300 s). At eight workers that estimate gave 2100 s,
291 s above the observed wall time. The current default uses the measured
90 s per transient at eight workers and gives a 2550 s bound.

**History (2026-11-30).** The route was first proven end to end on the
fleet by the one-point smoke `../pfd-cp-smoke/` -- this campaign's nominal
point (tt/27 C/1.80 V) cut to one deck, its VCTRL 0.5 VDD row -- which
**passed**: record `sim/pfd-cp-smoke/records/20261130-033845-43995c2.md`,
job `klt-sim-b8458ac51413` (`c7i.4xlarge`, spot, ngspice 47), all 16
declared dumps returned and reduced by the unchanged `cpmeasure` reducer,
operating point equal to a local run's to the printed digits. (The fleet
runner's `klt` had come to accept `decks[]`, 2AMLogic/klayout-tools#3303,
and the deck the harness shipped, netlisted through `klt netlist`, xschem
3.4.7, carries evaluated xschem geometry, where the 2026-11-04 attempt, job
`klt-sim-bc6f8d97d18b`, had carried 354 unevaluated `expr()` device
parameters, 2AMLogic/klayout-tools#4891.) The sharded run then found that
**the fleet's deck-list runner (image `klt` 0.9.0) ran every request with a
pool of 2 workers, whatever `options.max_workers` asked for** (asked for 8,
ran 2, job `klt-sim-b78c29874f2a`; asked for 1, ran 2, job
`klt-sim-dbbb3d157038`). At that pool the 27 shards are about 85 min in one
job, over the ceiling, and no shard sizing changed that: three submitted
nominal-point jobs (jobs `klt-sim-b0c296051f8d`, `klt-sim-8d3382295f4f`,
`klt-sim-3be9f3d53e97`) were each killed at the 3600 s ceiling with 20 of
27 shards done, and `klt` does not enforce its ceiling for a deck-list
request (a 6420 s bound under `enforce` was launched, job
`klt-sim-bed1d405999d`). A one-thread pin was tried and dropped: it made a
transient 90 s instead of 72 s at that pool (job `klt-sim-f9dccabaf0ee`).
No `pfd-cp` record existed until 2026-12-25.

**The pool needs the pin (2026-12-25).** The runner image was rebuilt at `klt`
0.10.0 and gives a request the pool it asks for, but the first run at that
pool collapsed: job `klt-sim-b4bc2a9494a4` (`m6i.4xlarge`, 2026-12-25) ran
eight unpinned shard decks at once, each `ngspice` with an OpenMP team of
its own, and in 1800 s no deck finished its first transient (268 ns of
3.2 us, about 350x slower than a deck alone); the job was killed at its
stated bound with nothing recovered. The route now ships the repo's
`.spiceinit` with `set num_threads=1` appended for a `cp` point's shard
decks only (`cp_klt.shard_spiceinit`; unsharded sets and the local path are
unchanged), and at the pool of 8 a transient costs 90 s. The
harness still states each point's whole-job bound from the pool it assumes
the runner gives (`--batch-in-job-workers`, default 8) and refuses a
point whose bound exceeds the ceiling before anything is submitted or
billed; a runner that gives fewer workers than asked for is a smaller knob
value, not a code change.

## Evidence discipline

Records under `records/` are append-only. A rerun mints a new record that
names the one it supersedes (`--supersedes`); an existing record is never
edited or deleted. A coordinate that has not settled is recorded as such and
answered with a new record with a longer manifest window, not an edit.

## Status of the evidence (issue #250)

- `pfd-cp` (45-point grid): **driver stopped at 1/45 on 2026-12-26.**
  Campaign `20261226-070849-bc00b17` covers tt/ff/ss/fs/sf x -40/27/125
  degC x 1.62/1.80/1.98 V. It started with one sharded batch job per point:

  ```sh
  python3 sim/run_corners.py pfd-cp --executor batch --supersedes 20261225-231501-edafc9b
  ```

  The driver stopped at 09:26 UTC with `tt_-40c_1.62v` checkpointed as PASS
  (job `klt-sim-6acc2eb25bc2`, `m6i.4xlarge` spot, all 27 shards passed,
  2442 s of job wall). The next point, `tt_-40c_1.80v`, had been waiting for
  fleet capacity since 08:17 UTC. The driver exited before collecting its
  job ID or result, so that request may still be queued or may have run
  since then. The checkpoint only skips points whose results it contains.

  Before resuming, use the fleet client's `klt sim --list-jobs` or ask the
  fleet operator to check the submission at about 08:17 UTC on 2026-12-26.
  Match the job to the staged `batch-cp/tt_-40c_1.80v/request.json` and its
  `tt_-40c_1.80v-sNN` decks. With the matching ID, use
  `klt sim <request.json> --job-status <job-id>` to check its state. Let a
  pending or running job settle and preserve any completed output for
  recovery. The harness's `--resume` submits each unfinished point anew,
  so run it only after confirming the old request can no longer run and
  resolving any result it produced.

  Resume with the same campaign inputs and access to the original staging
  directory or a restored copy of it, including `checkpoint.json`. A linked
  worktree defaults to `${XDG_CACHE_HOME:-$HOME/.cache}/sky130-pll/sim-stage/`.
  If the directory was restored elsewhere, pass `--stage-dir DIR`, where
  `DIR` contains `pfd-cp/20261226-070849-bc00b17/`. Keep the predecessor in
  the resume command so the completed grid supersedes the nominal record.

  ```sh
  python3 sim/run_corners.py pfd-cp --executor batch --resume 20261226-070849-bc00b17 --supersedes 20261225-231501-edafc9b
  ```

  The record is rendered once, from the full point list in manifest order,
  after the last point lands; an interrupted run mints nothing, so the
  nominal point's record below remains the standing `pfd-cp` evidence until
  the grid completes. On 2026-12-25 the nominal point's job wall was 1809 s
  (45 points: about 22.6 h of job wall, submitted one after another); on
  2026-12-26, with the fleet contended, the first grid point took about
  18 min of capacity wait, 2442 s of job wall on an `m6i.4xlarge` and about
  10 min of collection and reduction, so a point is 60-75 min of wall time
  and the grid is a multi-session campaign by construction.
- `pfd-cp-resolution`: the numerical comparison is **still open**; see
  `../pfd-cp-resolution/README.md`. Four records stand, all **FAIL**:
  `20261011-011743-f9ceac9.md` (local), `20261201-013019-77885db.md` (batch
  fleet, #297), `20261226-074158-bc00b17.md` (batch fleet, one thread per
  ngspice) and `20261226-101643-644e10a.md` (the current record, #870: the
  2.5 ps re-runs alone in a deck of their own, job `klt-sim-0d1bf8b09180`).
  In each, ngspice stops the 2.5 ps re-runs at the +/-0.1 ns offsets
  ("Timestep too small" at `xx1.rstpre`, 2.09995 us and 2.05005 us), so the
  harness marks the whole point incomplete and no record carries
  operating-point, plateau or charge values. The abort is not a thread-count
  effect (one thread per deck in the last two records) and, since #870, not
  an effect of the main-grid transients before it: in the #870 record the
  -0.1 ns re-run was the first analysis of its own ngspice process and
  stopped at the same instant, while an earlier probe deck
  (`klt-sim-efe23b1eeaba`) ran the same transient to the end. What differs
  between that probe deck and the harness's is the open question. The
  scratch reduction at zero offset gives `Qnet` +0.8358 fC at 5 ps and
  +0.8709 fC at 2.5 ps, within the diagnostic's 5 % rule. Numerical
  resolution at +/-0.1 ns and for the phase slope derived from those
  offsets remains unverified.
- `pfd-cp-smoke`: PASS (see `../pfd-cp-smoke/README.md`).
- `records/20261225-231501-edafc9b.md`: the **nominal point** (tt, 27 degC,
  1.80 V; all 135 transients) run once through the sharded batch route as
  one fleet job (issue #625): **PASS**. A one-point subset of the grid,
  recorded as such; not the grid. Its measured bias and pump currents are
  cited in `design/pfd-cp/DESIGN.md` beside the design estimates.
