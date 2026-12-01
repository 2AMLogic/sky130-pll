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

### Execution backend: the batch route and its status (issue #290)

`klt sim` corner requests cannot express this campaign's per-coordinate PULSE
stimulus. (The SSH-fleet `--executor remote` was retired in #425.) The harness
therefore has a dedicated route, `--executor batch` (`sim/harness/cp_klt.py`): one `klt sim`
`decks[]` entry per PVT point, run on the Spot batch fleet, with the returned
dumps reduced by the unchanged `cpmeasure` reducer. On a host that exports
`KLT_SIM_BACKEND=batch` it is chosen automatically for this manifest. A refused or failed submit is reported and
the run exits nonzero; it never falls back to a local run of the grid. See
`sim/harness/README.md`, "Batch-fleet route (`cp`, `measure`, `ac`, bare plumbing)".

**Status as of 2026-11-30: the route is proven end to end on the fleet, and a
whole point does not fit it.** The earlier blockers are gone. The fleet
runner's `klt` accepts `decks[]` (2AMLogic/klayout-tools#3303 closed; accepted
on the fleet from 2026-11-04), and the deck the harness shipped for the smoke
(netlisted through `klt netlist`, xschem 3.4.7) carries evaluated xschem
geometry, where the 2026-11-04 attempt (job
`klt-sim-bc6f8d97d18b`) had carried 354 unevaluated `expr()`
device parameters (2AMLogic/klayout-tools#4891). The one-point smoke
`../pfd-cp-smoke/` -- this campaign's nominal point (tt/27 C/1.80 V) cut to
one deck, its VCTRL 0.5 VDD row -- **passed**: record
`sim/pfd-cp-smoke/records/20261130-033845-43995c2.md`, job
`klt-sim-b8458ac51413` (`c7i.4xlarge`, spot, ngspice 47), all 16 declared
dumps returned and reduced by the unchanged `cpmeasure` reducer, operating
point equal to a local run's to the printed digits.

What the smoke also established is a limit of the route as it stands: a
**whole** point is 135 transients, about 60 s each on the fleet, so about
2.3 h in one engine, and the fleet kills a job at `BATCH_MAX_JOB_SECONDS`
(3600 s on the default `sim` profile, 7200 s on `simlong`). One `pfd-cp`
point therefore cannot complete as the one deck this route submits per PVT
point: `pfd-cp --executor batch` as it stands would be launched, billed and
then lost with the unit `batch_job_timeout`, and can mint no record. Running
the grid needs a point split across several decks of one job (issue #625).
**Do not run the 45-point grid until #625 lands.**

## Evidence discipline

Records under `records/` are append-only. A rerun mints a new record that
names the one it supersedes (`--supersedes`); an existing record is never
edited or deleted. A coordinate that has not settled is recorded as such and
answered with a new record with a longer manifest window, not an edit.

## Status of the evidence (issue #250)

- `pfd-cp` (45-point grid): **not run.** On the batch fleet one nominal
  point's 135-transient sweep is about 2.3 h in one engine (about 60 s per
  5 ps transient, measured by `../pfd-cp-smoke/`; the 4 minutes per transient
  and 9 hours per point quoted here before were the dispatch-host estimate),
  so the grid is on the order of 100-400 engine-hours. The batch route works
  end to end, but a whole point exceeds the fleet's whole-job ceiling and
  cannot be one deck: the grid waits on #625 (see above).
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
