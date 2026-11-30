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
- `records/20261130-033845-43995c2.md` -- the smoke, **PASS** (see "Status").

## Why one deck is one VCTRL row

A whole `pfd-cp` point is 135 transients of 3.2 us at a 5 ps maximum step
(640k steps each). On the fleet one such transient takes about 60 s (measured
2026-11-30: this smoke's 15 transients plus the operating point ran in 902 s
on a `c7i.4xlarge` spot instance, job `klt-sim-b8458ac51413`, about 0.094 ms
per step), so a point is about 2.3 h of one engine. The batch fleet kills a
whole job at `BATCH_MAX_JOB_SECONDS` -- 3600 s on its default `sim` profile,
7200 s on `simlong` (2am `infra/aws/batch-fleet.env`) -- so a `pfd-cp` point
cannot complete as the one deck the route submits per PVT point. This smoke
keeps the point's midrail row (15 transients, a quarter of an hour) so that
the whole deck finishes well inside the ceiling; its own `timeout_s` (2400 s)
is chosen so `klt sim`'s one-unit job bound (`timeout_s` + 120 s) stays under
it too, which `sim/tests/test_pfd_cp_campaign.py` pins.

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

## Status (2026-11-30): PASS

Record `records/20261130-033845-43995c2.md`, minted at repo commit `43995c2`
(clean tree): **1/1 points PASS**. Job `klt-sim-b8458ac51413`, `c7i.4xlarge`
spot, default `sim` image profile, runner `klt` 0.9.0 / client `klt`
0.9.3.dev6091, ngspice 47 on an image whose PDK stamp matches this repo's
`sim/pdk.json` pin (`open_pdks f6eeac7d`); unit duration 902 s, job 911 s.
The deck shipped byte-for-byte (SHA-256 `e11b5e07...` in the record's
manifest) carries evaluated xschem geometry and every one of the 16 declared
dumps (operating point + 15 coordinates, 41.6 MB each) came back, was judged
by the unchanged `runner.judge` and reduced by the unchanged `cpmeasure`
reducer: the phase curve at 0.5 VDD is complete over all 15 offsets, every
coordinate settled, and the directional plateaus, zero-offset charge and
phase slope are populated for this row.

A local cross-check on the dispatch host (one `ngspice -b` parse probe of
this point's `pfd-cp` deck -- same netlist and operating point, truncated
after the first 200 ns of transient: ngspice 47, xschem 3.4.7, the same
`.spiceinit`) gave the identical operating point: NB 0.652285917 V, PB
0.712648234 V, IREF -1.80737085e-06 A, the fleet dump's three values to every
printed digit. So the model library the fleet loaded is the one the local deck
names, and the returned transient dumps went through the same reducer code a
local run's would; the full-length transients themselves were not run locally
for comparison (the point is never run locally for this campaign).

What this record is **not**: the nominal `pfd-cp` point (one VCTRL row of
nine), the 45-point grid, or any statement about spec rows 10 or 12.

## Evidence discipline

Records under `records/` are append-only; a rerun mints a new record that
names the one it supersedes. The returned dumps and logs are stored in the
artifact store (DR-012) and the record's artifact manifest is committed under
`manifests/artifacts/`.
