# sim/pfd-cp-smoke -- one-point batch-route smoke for the pfd-cp campaign (issue #290)

Proves the `klt sim` `decks[]` **batch route** (`sim/harness/cp_klt.py`,
`--executor batch`) end to end on the real Spot fleet, on a real `cp` workload:
the fleet accepts the caller-composed deck, runs it, returns every declared
dump, and the unchanged `runner.judge` / `cpmeasure` reducer read the returned
files exactly as a local run's would be. It is a **route check, not a
characterization of the charge pump**, and it is **not** the 45-point grid
(`../pfd-cp/`, issue #250).

- `testbench/tb.json` -- the `../pfd-cp/` contract cut to **one deck**: the
  nominal point (tt, 27 degC, 1.80 V) at the single VCTRL 0.5 VDD row, with all
  15 phase offsets. Stimulus, window (20 settle + 10 integrated periods, 5 ps
  dump and maximum step), operating-point vectors and reduction are the main
  grid's, unchanged; only the coordinate grid is cut.
- The schematic is `../pfd-cp/testbench/tb_pfd_cp.sch`, shared, not copied.

## Why one deck is one VCTRL row

A whole `pfd-cp` point is 135 transients of 3.2 us at a 5 ps maximum step
(640k steps each). The fleet runs one such transient in about 75 s
(measured: five 60k-step transients plus the operating point in 42.4 s on a
`c7i.4xlarge` spot instance, job `klt-sim-f5ae9a955ff8`, 2026-11-30), so a
point is about 2.9 h of one engine. The batch fleet kills a whole job at
`BATCH_MAX_JOB_SECONDS` -- 3600 s on its default `sim` profile, 7200 s on
`simlong` (2am `infra/aws/batch-fleet.env`) -- so a `pfd-cp` point cannot
complete as the one deck the route submits per PVT point. This smoke keeps
the point's midrail row (15 transients, about 20 min) so that the whole deck
finishes well inside the ceiling; its own `timeout_s` (2400 s) is chosen so
`klt sim`'s one-unit job bound (`timeout_s` + 120 s) stays under it too, which
`sim/tests/test_pfd_cp_campaign.py` pins.

Running the 45-point grid therefore needs a point split across several decks
of one job (or a longer ceiling); it is not something this route can carry as
it stands. That is issue #625. See `../pfd-cp/README.md`, "Execution backend".

## Reproduction

```sh
python3 sim/run_corners.py pfd-cp-smoke --executor batch
```

On a host that exports `KLT_SIM_BACKEND=batch` the `batch` executor is chosen
automatically for any `cp` manifest. A refused or failed submit exits nonzero
and writes no record; nothing is ever run locally to stand in for the fleet.
`--executor local` still runs the same deck on the host (a single point; a
debug aid, not the smoke).

## Reading the record

A **PASS** verdict says the route carried the deck and every declared dump came
back, parsed and reduced. The record's tables are the ordinary `cpmeasure`
tables for one PVT point at one VCTRL row: the phase curve at 0.5 VDD is
complete for this point (all 15 offsets), while the directional plateaus, the
zero-offset charge and the compliance windows are whatever one VCTRL row can
support -- a compliance window over a single sampled VCTRL is not a window.
The numbers are real nominal-point measurements of that row, but one row of
nine is not the `pfd-cp` point and nothing here is cited against a spec row.

## Evidence discipline

Records under `records/` are append-only; a rerun mints a new record that
names the one it supersedes. The returned dumps and logs are stored in the
artifact store (DR-012) and the record's artifact manifest is committed under
`signoff/evidence/`.
