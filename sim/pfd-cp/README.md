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

The 45-point grid is tt/ff/ss/fs/sf x -40/27/125 degC x 1.62/1.80/1.98 V.
The compliance rule (both plateau magnitudes within 10 % of midrail, expected
signs, contiguous sampled VCTRL interval around 0.5 VDD) is provisional
characterization methodology, not a spec pass; unsampled boundaries are never
interpolated.

## Reproduction

```sh
python3 sim/run_corners.py pfd-cp                     # full 45-point grid, writes a record
python3 sim/run_corners.py pfd-cp-resolution          # nominal 2.5 ps vs 5 ps diagnostic
```

Each point is 135 transients of ~3.1 us at 5 ps, so the full grid is long
enough that it belongs on a fleet, not on a shared dispatch host.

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
transients, about 72 s each on the fleet (measured 2026-11-30; the #290
one-deck smoke, job `klt-sim-b8458ac51413`, had put it at about 60 s), so
about 2.7 h in one engine, against the fleet's whole-job ceiling of 3600 s
(`BATCH_MAX_JOB_SECONDS` on the default `sim` profile; a job killed there
returns every unit `batch_job_timeout` and recovers nothing). The route
cuts a point's transients, in execution order, into shards of at most
`--batch-transients-per-shard` (default 5: 27 shards, about 6 fleet minutes
each), the operating point in the first, each shard being the point's own
patched netlist with only its share of the `.control` block, and submits
the 27 shards as one job, asking for a pool of 8 workers (the fleet
instance's physical cores), in which the point is about 25 min.
`cp.timeout_s` (21600 s) remains the local whole-point timeout;
`cp.shard_timeout_s` (1800 s) is the per-shard-deck budget on this route.

**Status as of 2026-11-30: the route is proven end to end on the fleet, the
shards are built and submitted, and the fleet's runner does not run them
concurrently.** The earlier blockers are gone. The fleet runner's `klt`
accepts `decks[]` (2AMLogic/klayout-tools#3303 closed; accepted on the
fleet from 2026-11-04), and the deck the harness shipped for the smoke
(netlisted through `klt netlist`, xschem 3.4.7) carries evaluated xschem
geometry, where the 2026-11-04 attempt (job `klt-sim-bc6f8d97d18b`) had
carried 354 unevaluated `expr()` device parameters
(2AMLogic/klayout-tools#4891). The one-point smoke `../pfd-cp-smoke/` --
this campaign's nominal point (tt/27 C/1.80 V) cut to one deck, its VCTRL
0.5 VDD row -- **passed**: record
`sim/pfd-cp-smoke/records/20261130-033845-43995c2.md`, job
`klt-sim-b8458ac51413` (`c7i.4xlarge`, spot, ngspice 47), all 16 declared
dumps returned and reduced by the unchanged `cpmeasure` reducer, operating
point equal to a local run's to the printed digits.

What the sharded run then established, on three submitted nominal-point
jobs (jobs `klt-sim-b0c296051f8d`, `klt-sim-8d3382295f4f`,
`klt-sim-3be9f3d53e97`, each killed at the 3600 s ceiling with 20 of 27
shards done) and three one-deck probe jobs, is that **the fleet's deck-list
runner (image `klt` 0.9.0) runs every request with a pool of 2 workers,
whatever `options.max_workers` asks for** (asked for 8, ran 2, job
`klt-sim-b78c29874f2a`; asked for 1, ran 2, job `klt-sim-dbbb3d157038`).
At that pool the 27 shards are about 85 min in one job, over the ceiling,
and no shard sizing changes that: the thread count is not the cause (a
one-thread pin made a transient 90 s instead of 72 s, job
`klt-sim-f9dccabaf0ee`), and `klt` does not enforce its ceiling for a
deck-list request (a 6420 s bound under `enforce` was launched, job
`klt-sim-bed1d405999d`). The route therefore states the point's bound from
scheduling its indivisible shards over the measured pool (6600 s) and
**refuses the point itself** before anything is submitted or billed, naming
the cause; `--batch-in-job-workers 8` states the pool a runner that honours
the request gives (the point is then bound at 2100 s) and submits it. **No
`pfd-cp` record exists**: the nominal
point has not completed on the fleet. **Do not run the 45-point grid** until
the runner honours the pool (or the ceiling is raised, which is a fleet
decision); `pfd-cp --executor batch` refuses every point until then, by
design.

## Evidence discipline

Records under `records/` are append-only. A rerun mints a new record that
names the one it supersedes (`--supersedes`); an existing record is never
edited or deleted. A coordinate that has not settled is recorded as such and
answered with a new record with a longer manifest window, not an edit.

## Status of the evidence (issue #250)

- `pfd-cp` (45-point grid): **not run.** On the batch fleet one nominal
  point's 135-transient sweep is about 72 s per 5 ps transient, about 2.7 h
  in one engine and about 122 engine-hours for the grid (the 4 minutes per
  transient and 9 hours per point quoted here before were the dispatch-host
  estimate). As the 27 shard decks of one job it is about 85 min per point
  at the fleet runner's measured pool of 2 workers -- over the 3600 s
  ceiling, so the grid is 45 refused points today -- and about 25 min per
  point, 45 jobs of about 19 h of job wall in all, at the pool of 8 the
  request asks for. The grid waits on the runner honouring that pool (see
  above); the route refuses each point until then.
- `pfd-cp-resolution`: run once locally (a single nominal unit), record
  `sim/pfd-cp-resolution/records/20261011-011743-f9ceac9.md`, then
  re-qualified under the re-pinned open_pdks `f6eeac7` on the batch fleet as
  `sim/pfd-cp-resolution/records/20261201-013019-77885db.md` (#297; job
  `klt-sim-9be11f111d1c`; supersedes the `c6d73a3` record). Both **failed**
  identically: ngspice aborted the 2.5 ps diagnostic transients at the
  +/-0.1 ns offsets ("Timestep too small" at `xx1.rstpre`, ~2.05-2.1 us), and
  the harness marks the whole point incomplete, so neither record carries
  operating-point, plateau or charge values. A follow-up needs
  simulator-option control in the `cp` block (none exists today) or a
  different diagnostic step; a rerun must name `20261201-013019-77885db` in
  `--supersedes`.
