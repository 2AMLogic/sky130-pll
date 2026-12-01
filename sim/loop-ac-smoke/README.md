# sim/loop-ac-smoke -- one-point batch-route smoke for the loop-ac campaign (issue #653)

Proves the `klt sim` `decks[]` **batch route** (`sim/harness/cp_klt.py`,
`--executor batch`) end to end on the real Spot fleet for an **`ac`
manifest** -- the route issue #653 gave `sim/loop-ac`, which until this smoke
had only mocked-`klt` tests (`sim/tests/test_cp_klt.py`, `AcDeckTests`). The
fleet accepts the harness-composed deck, runs it, returns every declared dump,
and the unchanged `runner.judge` / `acmeasure` reducer read the returned files
exactly as a local run's would be. It is a **route check, not a loop-dynamics
measurement**, and it is **not** the 21-point grid.

- `testbench/tb.json` -- the `../loop-ac/` contract cut to **one deck**: the
  nominal point (tt, 27 degC), with the `ac` block copied verbatim (40
  points/decade from 100 Hz to 100 MHz over the four swept loop-gain points,
  the DRAFT row-6/row-7 bounds reported but not gated). The supply axis is
  not exercised, as in the parent campaign: the DUT is passive and has no
  supply terminal (`supply_pattern` is null).
- The schematic is `../loop-ac/testbench/tb_loop_ac.sch`, shared, not copied.
- `records/20261201-022246-ef7ae8d.md` -- the smoke, **PASS** (see "Status").

## What the route does with an `ac` manifest

The schematic carries no `.ac` card; the harness composes the whole analysis
itself (`acmeasure.build_ac_control_block`): one `alter` of the injected
source's `acmag` + one `ac dec` + one `wrdata` per swept loop-gain point,
inside a single ngspice invocation, ending in the block's own completion
marker. That patched deck ships **byte-for-byte** as one `decks[]` entry per
PVT point, and the entry's declared `outputs` are exactly the dumps the
control block promises (`acmeasure.waveform_names`, `<corner_id>-ac000..003.raw`).
The returned dumps are copied back beside the unit and the returned stdout is
judged against the `ac` block's marker, so nothing about judging or reducing
differs from the local path.

`ac` manifests **are** auto-routed on a `KLT_SIM_BACKEND=batch` host (like
`cp`, unlike `measure`): their decks are cheap -- this one ran in under four
seconds on the fleet -- so the dispatch-host rule (a grid never runs locally
there) applies without launching a job the whole-job ceiling will kill.

## Reproduction

```sh
python3 sim/run_corners.py loop-ac-smoke --executor batch
```

A refused or failed submit exits nonzero and writes no record; nothing is ever
run locally to stand in for the fleet. `--executor local` runs the same deck
on the host (one point; a debug aid, not the smoke).

## Reading the record

A **PASS** verdict says the route carried the deck, the four declared dumps
came back, and the unchanged judge and reducer read them: ngspice exited 0
with the completion marker and no `Error:` line, each dump parsed, and each
of the four swept points had a unity-gain crossing. The result row is the
ordinary `ac` row for one point:

| swept point | f_c | phase margin |
|---|---|---|
| `lf-sizing-point-v2` | 452.3 kHz | 56.0 deg |
| `cp-landed-icp` | 219.4 kHz | 49.0 deg |
| `measured-kvco-min` | 303.9 kHz | 53.7 deg |
| `measured-kvco-max` | 678.6 kHz | 53.8 deg |

Those are **the same values, to the printed digit, as the tt/27 degC row of
the parent campaign's local record** (`sim/loop-ac/records/20260904-204534-3fcd920.md`),
which is the cross-check that matters for a route smoke: the model library
the fleet loaded is the one the local deck names, and the reduction of the
returned dumps is the local code path itself.

## Status (2026-12-01): PASS

Record `records/20261201-022246-ef7ae8d.md`, minted at repo commit `ef7ae8d`
(clean tree): **1/1 points PASS**. Job `klt-sim-d02e92cd68d4`, `c7i.4xlarge`
spot, default `sim` image profile, runner `klt` 0.9.0 / client `klt`
0.9.3.dev6234+g6c59ae56d8d5 (`runner_compatibility: match`), ngspice 47 (KLU
build) on an image whose PDK stamp matches this repo's `sim/pdk.json` pin;
unit duration 3.9 s, job 11 s. The deck shipped byte-for-byte (the fleet
report's own `deck_sha256` is `6daa1889...`), the four declared dumps came
back, none was missing, and the unchanged `runner.judge` and `acmeasure`
reducer read them.

What this record is **not**: the 21-point grid, a re-qualification of
`sim/loop-ac` (that is #297's, and it waits on this route), or any statement
about rows 6 or 7 being met -- both rows are DRAFT and nothing here ratifies
them.

## Evidence discipline

Records under `records/` are append-only; a rerun mints a new record that
names the one it supersedes. The returned dumps and logs are stored in the
artifact store (DR-012) and the record's artifact manifest is committed under
`manifests/artifacts/`.
