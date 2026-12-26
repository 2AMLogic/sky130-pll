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
and writes no record. `--executor local` runs the point on the host as two
decks (a single point; a debug aid).

**How the point is cut (issue #870).** The three 2.5 ps re-runs never share
an ngspice invocation with a main-grid transient. The re-runs are always a
deck of their own, `tt_27c_1.80v-diag`, cut from the same patched netlist as
the main-grid deck or decks. Locally there are two `ngspice -b` invocations
from one clean slate: `tt_27c_1.80v` (the operating point and the five 5 ps
transients) and `tt_27c_1.80v-diag`. On the batch route the default of three
transients per shard (issue #876) gives three `decks[]` entries of one job:
`tt_27c_1.80v-s00` (the operating point and three transients),
`tt_27c_1.80v-s01` (the other two) and `tt_27c_1.80v-diag`, run concurrently
at the pool the request asks for. The records below predate that default;
their batch jobs carried one main-grid deck. Each deck is judged on its own (exit code, completion
marker, no `Error:` line), so the point passes only when both did and a
failing one is named in the verdict (`tt_27c_1.80v-diag: ...`). Dump names
are unchanged, and the record's execution note says where the re-runs ran.

## Records (append-only; each supersedes the one before it)

| Record | Where | Verdict | What it established |
|---|---|---|---|
| `records/20261011-011743-f9ceac9.md` | local, open_pdks `c6d73a3` | FAIL (0/1) | the 2.5 ps transients at the +/-0.1 ns offsets abort |
| `records/20261201-013019-77885db.md` | batch fleet, open_pdks `f6eeac7` (#297, job `klt-sim-9be11f111d1c`) | FAIL (0/1) | the same abort under the re-pinned PDK on the fleet, at the same instants |
| `records/20261226-074158-bc00b17.md` | batch fleet, pinned shard deck (#250, job `klt-sim-f99e373d76fd`) | FAIL (0/1) | the same abort with one thread per ngspice, on runner `klt` 0.10.0 / ngspice 47; the abort is not a thread-count effect |
| `records/20261226-101643-644e10a.md` | batch fleet, re-runs alone in their own deck (#870, job `klt-sim-0d1bf8b09180`) | FAIL (0/1) | the same two aborts with no main-grid transient in the re-runs' invocation; the -0.1 ns re-run stops at 2.09995 us as the first analysis of its own process |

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
drives the dead-zone delay chain. The same two aborts, at the same
instants, occur when the re-runs are the only analyses of their ngspice
invocation (the #870 record below).

## Status (2026-12-26): the re-runs abort alone as well; the comparison is still open

Record `records/20261226-101643-644e10a.md` ran the re-runs in a deck of
their own (issue #870; job `klt-sim-0d1bf8b09180`, `m6i.4xlarge` spot,
runner `klt` 0.10.0 / ngspice 47, one thread per deck, the two decks of the
point at once). The main deck passed: the operating point and all five 5 ps
transients completed (614 s). The re-run deck failed (564 s): the -0.1 ns
re-run, **the first analysis of its ngspice process**, stopped at 2.09995
us, and the +0.1 ns re-run at 2.05005 us; only the zero-offset re-run
completed. The judge failed the point as `tt_27c_1.80v-diag: ngspice
aborted 2 analyses: ...`, so this record, like the three before it, carries
no operating-point, plateau or charge values.

That settles the question #870 was opened with, and against the expectation
of the probe below: **a re-run does not need a main-grid transient before
it to abort.** What precedes a re-run in its invocation is therefore not
the trigger, or not the whole of it. The probe deck that completed and this
record's re-run deck both start with the -0.1 ns, 2.5 ps transient, so they
differ in something else; `tt_27c_1.80v-diag.spice` is in the record's
stored evidence (hash-verified) and is the deck to diff a completing one
against. The `save` set, the shipped `.spiceinit` (`hsa`, KLU,
`num_threads=1`) and the output settings are the candidates; none is tested
here. One invocation per re-run would not have changed this run's -0.1 ns
result. The remedy is a simulator-level fix or that deck difference, not a
tolerance change, and numerical resolution at +/-0.1 ns -- and for the phase
slope derived from those offsets -- remains unverified. A rerun must name
`20261226-101643-644e10a` in `--supersedes`.

What the 2026-12-26 session established before that, from one-deck probe
jobs on the fleet (each a caller-composed deck of this testbench's own
netlist and control lines, run through `klt sim`; a probe mints no record):

- **The -0.1 ns transient completed at 2.5 ps in a probe deck.** Job
  `klt-sim-efe23b1eeaba` (`m6i.4xlarge`
  spot, runner `klt` 0.10.0, ngspice 47, eight one-thread decks at once) ran
  the -0.1 ns, midrail, 2.5 ps transient **alone** in a deck, under the
  default options and under seven variants (`method=gear`, `reltol=1e-4`,
  `itl4=100`, `method=gear reltol=1e-4`, `trtol=1`, `cshunt=1e-15`,
  `method=gear trtol=1`): all eight completed the full 3.2 us (241-247 s
  each). Reducing those dumps with the unchanged `cpmeasure` reducer put
  `Qnet` within 0.15 % across the seven non-`cshunt` decks at that offset.
- **Why that probe completed and the #870 record's re-run deck did not is
  open.** The earlier reading -- that the analyses before the re-run in the
  one-deck shard trigger the abort -- does not survive the #870 record,
  whose -0.1 ns re-run had nothing before it and aborted all the same. A
  probe varying the preceding analyses was never admitted by the fleet.
- **The zero-offset coordinate completed at 2.5 ps in every deck**,
  and the aborted re-runs are written as full-length dumps by
  `linearize` (flat after the abort), so a dump's existence is no evidence
  that its transient finished: the judge reads the abort from the log and
  fails the point, which is why no record carries values.

The unchanged `cpmeasure` reducer applied to two completed scratch
waveforms from the 2026-12-26 run gave zero-offset `Qnet` of +0.8358 fC at
5 ps and +0.8709 fC at 2.5 ps. The change was 4 % of `Qnet` and 0.1 % of
the charge throughput, within the diagnostic's 5 % material-fraction rule,
with the same sign. Minimum UP and DN widths were 1029.8 ps and 1015.4 ps
at both steps. Numerical resolution at +/-0.1 ns and for the phase slope
derived from those offsets remains unverified.

## Evidence discipline

Records under `records/` are append-only; a rerun mints a new record that
names the one it supersedes. The #870 record's [artifact manifest](../../manifests/artifacts/pfd-cp-resolution-20261226-101643-644e10a.manifest.json)
lists five SPICE files (both decks, the unit's deck, the netlisted testbench
and its snapshot), two logs and two JSON files; the record before it
[stores](../../manifests/artifacts/pfd-cp-resolution-20261226-074158-bc00b17.manifest.json)
the one-deck shard. The staging filter excludes `*.raw`. The zero-offset
files `tt_27c_1.80v-cp_v00_p02.raw` (5 ps) and
`tt_27c_1.80v-cpdiag_v00_p02.raw` (2.5 ps) can be read from a run's staging
directory (`${XDG_CACHE_HOME:-$HOME/.cache}/sky130-pll/sim-stage/pfd-cp-resolution/<record-id>/`)
if its scratch files are still available.

To regenerate the waveforms, use a record's `klt artifact get` command to
fetch the manifest entry ending in `tt_27c_1.80v-s00.spice`. In a scratch
directory, replace the deck's `$PDK_ROOT` token with the path to the pinned
`open_pdks` tree (`f6eeac7`), copy `sim/spiceinit` to `.spiceinit` and
append `set num_threads=1`. Run `ngspice -b tt_27c_1.80v-s00.spice` with
ngspice 47. Check the log because ngspice can leave dumps from aborted
analyses. Reduce the two completed zero-offset files with
`cpmeasure.reduce_cp_point`, using the diagnostic manifest's `CpSpec`,
`vdd=1.8`, `vi=0` and `pj=2`.
