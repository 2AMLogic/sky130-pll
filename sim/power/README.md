# sim/power/ -- supply-current / power campaign (issues #233, #855)

Measures the sky130 supply current and power of the open-loop blocks over the
ratified PVT grid, so `spec/target-spec.md` row 12 (Power, DRAFT) has measured
data a future decision record can argue a budget from. It ratifies nothing and
proposes no number.

Blocks: `vco_ring5`, `divider_intN` (N = 4 and N = 64), `pfd_cp` (1 MHz and
25 MHz reference, the row 3 range extremes), `clk_buf` (100 MHz into the 1 pF
`CLK` load of DR-008). The lock detector is not measured. The loop filter is passive and
draws no supply current. The totals are **sums of separately simulated
open-loop blocks, not a loop measurement** (the closed loop still does not
lock, #98).

## Why this is not a `tb.json` campaign

`sim/run_corners.py` has no batch-fleet executor for a power request (its
fleet route is `--executor batch`, which carries `cp`, transient `measure`, `ac`
and bare-analysis `tb.json` manifests as per-point decks), and its reducer
(`sim/harness/measure.py`) reduces node *voltages*. This campaign is a
`klt sim` request per block instead (the fleet-native path; `klt sim` splits
the 45 corners across the batch backend), plus a small reducer for the branch
current. It therefore has **no `testbench/tb.json`**, so `run_corners.py
--list` does not list it, and its records carry their own `**Spec row(s)**`
line (which is what `measurements/aggregate.py` reads).

## Files

```
sim/power/
  build.py          regenerates everything under testbench/ from one stage table
  reduce.py         waveform -> whole-cycle mean supply current (pure; unit-tested)
  shard.py          splits a request into batch-fleet shards that partition the 45 points
  mint.py           klt reports (or shard reports, merged) -> append-only record + reduced data + snapshots
  testbench/
    tb_power_<block>.sch     xschem testbench (generated)
    <block>.body.spice       klt circuit body (generated)
    <block>.stages.json      stage table the reducer reads (generated)
    <block>.request.json     the klt sim request: 45-point grid (generated)
    vco.<group>.body.spice   per process x temperature window group (generated)
    vco.<group>.request.json   its 3-supply request
  records/<id>.md            evidence records (append-only)
  reports/<id>/              klt reports (verbatim) + reduced.json
  netlist-snapshots/<id>/    the inputs that were simulated
```

`python3 sim/power/build.py --check` fails if a committed generated file is
stale (needs `klt netlist`, which drives headless xschem, + the PDK; no
simulation).

## How a stage works

Each block's testbench runs one transient per PVT point, staged in time: an
**idle** stage (block held quiescent: VCO at VCTRL = 0 V, divider clock gated
off, PFD inputs low) followed by **active** stages at stated operating points.
`reduce.py` averages `i(V1)` over a whole number of cycles of the stage's
alignment node. **Static** power is the idle stage; **dynamic** is derived as
active minus idle (a difference, not a separate simulation).

**VCO windows.** A slow ring needs a longer stage, and a request has one
netlist and one `tran` length, so `build.py` writes one `vco.<group>` netlist
and request per process x temperature group. Stage lengths come from the
frequencies measured or bounded by the record named in `build.py`
(`SIZING_REDUCED`): at least 250 ns with 100 ns settling. `vco.request.json`
takes each stage at its longest over all groups. A stage may be classed not
oscillating only if that record measured no frequency for it at some supply of
the group; `build.py` then lengthens it until the settled window meets
`reduce.py`'s `DEAD_MIN_WINDOW_S`. Such a VCO stage with no `v(clk)`
edge and a flat node over a window of at least 5 us is classed **not
oscillating** and reported with its static current; too few edges is
**unresolved**, never that class.

`mint.py` also compares three named corners with an earlier record
(`CONTROL_RECORD`) and fails the verdict if a shared stage moved by more than
1 %.

## Running (do not hand-launch ngspice grids on the shared host)

The batch fleet kills a whole job at 3600 s and its capacity is shared with
other sweeps (instances and vCPUs are budgeted fleet-wide), and `klt sim
--hosts` only shards the local backends, so each 45-point request
is split client-side into shards that partition the grid (`shard.py`; measured
serial cost per point on a shared worker: divider-n4 95 s, pfd-cp 86 s,
divider-n64 300 s -> 5 shards per block by process corner, 15 for divider-n64
by process x supply, and 15 for vco, one per window group with its three
supplies in one job). The
grid, stimulus and averaging windows are unchanged by the split; only
`options.timeout_s` is lowered per shard so klt's serial bound fits the
ceiling.

The vco per-point cost is measured, not estimated: at the window groups' 13.65
to 48.65 us it is 50-73 s per point on the batch fleet (m6i.4xlarge spot
instances, 2026-12-26; the slowest group, `fs_m40`, 70-73 s), where scaling
the earlier 64 s at 3.35 us from a shared worker had suggested 260 to 930 s.
An `fs_m40` point was run alone first as the pilot and read before the rest of
the grid was submitted. At the 50 ps step its trace is about 1 M points per
saved vector (a 75 MiB waveform JSON), and `reduce.py` loads it whole in about
2 s.

```sh
S=/path/to/scratch
python3 sim/power/shard.py --out $S
# verify ONE shard end to end first (job id, every point run, readable
# waveforms), then the rest:
klt sim $S/pfd-cp.shard00.request.json --backend batch --format json \
    --wait-for-capacity 600 -o $S/pfd-cp.shard00.out > $S/pfd-cp.shard00.report.json
# then the remaining shards, at most 4 in flight: --batch-set keeps the bound
# itself, waits out a capacity refusal (--wait-for-capacity) and re-submits a
# member the fleet refused (--capacity-retries). A refusal that outlasts both
# is reported, never run locally:
REST=$(ls $S/*.shard*.request.json | grep -v pfd-cp.shard00)
klt sim --batch-set $REST --max-in-flight 4 --capacity-retries 3 \
    --wait-for-capacity 600 -o $S/batchset --format json > $S/batchset.envelope.json
for r in $REST; do b=$(basename $r .request.json)   # shard00 kept its own report
    cp $S/batchset/$b/report.json $S/$b.report.json; done
python3 sim/power/mint.py --reports-dir $S [--supersedes "<id>[, <id>...]"]
python3 measurements/aggregate.py --out measurements/report.md
```

Each shard's report must be saved as `$S/<block>.shard<NN>.report.json`;
`mint.py` merges them and refuses a duplicated PVT point. It records every
fleet job id.

`--supersedes` names the record(s) this run re-measures -- one id, or a
comma-separated list when one run absorbs several (`sim/README.md`, "Status /
supersession language"). Every id must name an existing
`sim/power/records/<id>.md`; a token that is not a record id, or an id with no
record, is refused before anything is written. The minter renders the ids bare,
once each, in the order given: `- **Supersedes**: <id>, <id>`.

The requests carry `"backend": "batch"`; `KLT_SIM_BACKEND` / the batch fleet
configuration come from the environment. The fleet refuses a client whose
`klt` version differs from the runner's; the record states which client was
used. The waveform dumps stay in the scratch directory (not committed,
`sim/README.md`'s retention policy).

## Provenance

Testbench wiring and netlisting adapt `sim/vco-supply-pushing/` and
`sim/harness/runner.py` (this repo); the edge extractor is
`sim/harness/measure.py::edge_times`; the record layout follows
`sim/README.md` / `sim/harness/report.py`.
