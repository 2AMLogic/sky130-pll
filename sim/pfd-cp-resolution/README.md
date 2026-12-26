# sim/pfd-cp-resolution -- nominal numerical-resolution diagnostic (issue #250)

The **accuracy diagnostic of the `pfd-cp` campaign's own numerical
resolution** at one nominal point. It re-runs the zero and +/-0.1 ns phase
offsets at midrail VCTRL with 2.5 ps dump spacing and 2.5 ps ngspice maximum
step, against the 5 ps main grid, and publishes the change in integrated
charge and minimum pulse width. It is its own slug so its record can never be
mistaken for the grid (`../pfd-cp/`), and it measures **no spec row**: the
`pfd-cp` record owns the row 10 / row 12 citations.

- `testbench/tb.json` -- the `../pfd-cp/` contract cut to one point (tt,
  27 degC, 1.80 V; VCTRL 0.5 VDD only) with five offsets (-25 ns, -0.1 ns, 0,
  +0.1 ns, +25 ns), plus a `diagnostic` block that re-runs the -0.1 ns, 0 and
  +0.1 ns coordinates at 2.5 ps. Stimulus, window (20 settle + 10 integrated
  periods), operating-point vectors and reduction are the main grid's,
  unchanged; a diagnostic step not finer than the main grid's is rejected at
  parse time.
- The schematic is `../pfd-cp/testbench/tb_pfd_cp.sch`, shared, not copied:
  the DUT is the unchanged `design/pfd-cp/pfd_cp.sch` through its actual
  ports `VDD GND REF DIV CP`.

## Reproduction

```sh
python3 sim/run_corners.py pfd-cp-resolution --supersedes <previous record id>
```

On a host that exports `KLT_SIM_BACKEND=batch` the `batch` executor is chosen
automatically for a `cp` manifest; a refused or failed submit exits nonzero
and writes no record. `--executor local` runs the same deck on the host (a
single point; a debug aid).

## Records (append-only; each supersedes the one before it)

| Record | Where | Verdict | What it established |
|---|---|---|---|
| `records/20261011-011743-f9ceac9.md` | local, open_pdks `c6d73a3` | FAIL (0/1) | the 2.5 ps transients at the +/-0.1 ns offsets abort |
| `records/20261201-013019-77885db.md` | batch fleet, open_pdks `f6eeac7` (#297, job `klt-sim-9be11f111d1c`) | FAIL (0/1) | the same abort under the re-pinned PDK on the fleet, at the same instants |
| `records/20261226-074158-bc00b17.md` | batch fleet, pinned shard deck (#250, job `klt-sim-f99e373d76fd`) | FAIL (0/1) | the same abort with one thread per ngspice, on runner `klt` 0.10.0 / ngspice 47; the abort is not a thread-count effect |

## The failure, exactly

In every run the five 5 ps transients (operating point included) complete,
then in the diagnostic re-runs ngspice stops two of the three:

```
doAnalyses: TRAN:  Timestep too small; time = 2.09995e-06, timestep = 3.125e-24: trouble with node "xx1.rstpre"
doAnalyses: TRAN:  Timestep too small; time = 2.05005e-06, timestep = 3.125e-24: trouble with node "xx1.rstpre"
```

The -0.1 ns re-run aborts at 2.09995 us and the +0.1 ns re-run at 2.05005 us;
the zero-offset re-run completes. Both instants fall in the last settling
period (2.0-2.1 us), just before the integrated window opens at 2.1 us, and
both are instants where two source edge breakpoints meet: at -0.1 ns DIV's
100 ps rising edge ends exactly where REF's begins (2.09995 us is both), and
at +0.1 ns REF's falling edge ends exactly where DIV's begins (2.05005 us is
both). The same coincidences recur every period; which one the simulator
fails at depends on the step history.
ngspice then exits through "Error: incomplete or empty netlist" (batch mode
finds no analysis card outside the aborted `.control` block), the harness's
`runner.judge` fails the point naming the shard and the aborted analyses, and
the record carries no operating-point, plateau or charge values -- including
for the coordinates that did complete. `xx1.rstpre` is the output of the
PFD's reset-gate NAND (`RSTG_NAND` inverter, minimum-length devices) that
drives the dead-zone delay chain.

## Status (2026-12-26): numerical comparison still open

The numerical comparison the campaign owes is therefore still open. What the
2026-12-26 session established, from one-deck probe jobs on the fleet (each a
caller-composed deck of this testbench's own netlist and control lines, run
through `klt sim`; a probe mints no record):

- **The abort is not intrinsic to the 2.5 ps step at these offsets, and not
  to the simulator options.** Job `klt-sim-efe23b1eeaba` (`m6i.4xlarge`
  spot, runner `klt` 0.10.0, ngspice 47, eight one-thread decks at once) ran
  the -0.1 ns, midrail, 2.5 ps transient **alone** in a deck, under the
  default options and under seven variants (`method=gear`, `reltol=1e-4`,
  `itl4=100`, `method=gear reltol=1e-4`, `trtol=1`, `cshunt=1e-15`,
  `method=gear trtol=1`): all eight completed the full 3.2 us (241-247 s
  each). Reducing those dumps with the unchanged `cpmeasure` reducer put
  `Qnet` within 0.15 % across the seven non-`cshunt` variants, so the
  integration method and tolerance are second-order here next to the step
  size.
- **What differs in the failing deck is what precedes the re-run in the same
  ngspice invocation.** The harness runs the operating point, the five 5 ps
  transients and the three 2.5 ps re-runs in one invocation (one shard deck
  for this five-coordinate manifest); the probe ran the re-run first. Which
  preceding analysis carries the state that makes ngspice fail at the
  coincident breakpoints above is the open question; a deck-shape probe
  (operating point + re-run; 5 ps transient + re-run; re-run + re-run;
  operating point + the three re-runs alone) was submitted to the fleet to
  answer it; its request was submitted three times on 2026-12-26 and each
  waited out `klt sim`'s 600 s capacity budget refused for
  `batch_no_capacity` or pending (last job id `klt-sim-d368ad7a1031`), so
  it has no outcome yet and issue #870 carries it.
- **The zero-offset coordinate did complete at 2.5 ps in the failing deck**,
  and the two aborted re-runs are written as full-length dumps by
  `linearize` (flat after the abort), so a dump's existence is no evidence
  that its transient finished: the judge reads the abort from the log and
  fails the point, which is why the record carries no values.

A usable result needs the diagnostic re-runs to run in an invocation of
their own (a harness change to how a `cp` point is cut into shard decks and
to the one-invocation local deck), or a simulator-level fix; it is tracked
as issue #870. A rerun must name `20261226-074158-bc00b17` in
`--supersedes`.

Until then the 5 ps grid's numerical resolution has been checked at zero
offset only, from the two completed zero-offset transients of the 2026-12-26
run's raw dumps (reduced with the unchanged reducer; not a record):
`Qnet` +0.8358 fC at 5 ps against +0.8709 fC at 2.5 ps, a change of 4 % of
`Qnet` and 0.1 % of the charge throughput, inside the diagnostic's 5 %
material-fraction rule with no sign change; minimum UP and DN widths
1029.8 ps and 1015.4 ps at both steps. The +/-0.1 ns offsets -- the pair
the campaign's phase slope is taken from -- are unchecked, and the grid's
points there should be read with that open.

## Evidence discipline

Records under `records/` are append-only; a rerun mints a new record that
names the one it supersedes. The returned dumps and logs are stored in the
artifact store (DR-012) and each record's artifact manifest is committed
under `manifests/artifacts/`.
