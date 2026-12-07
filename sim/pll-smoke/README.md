# sim/pll-smoke -- one-point batch-route smoke for the pll plumbing campaign (issue #653)

Answers one question about the `klt sim` `decks[]` **batch route**
(`sim/harness/cp_klt.py`, `--executor batch`) for a manifest with **no
analysis block**, on the real Spot fleet rather than by assumption: **does the
fleet accept a deck that declares no output?** Issue #653's revision left two
routes for the `pll` campaign and made this smoke the thing that picks one:

- **route (a)**, if the fleet accepts an empty `outputs` list: submit the bare
  deck unchanged, with nothing declared;
- **route (b)**, if it rejects it: have the harness append a minimal `.control`
  block that writes one sentinel dump and declare only that sentinel.

**The answer is route (a): the fleet accepted the output-less deck, ran it, and
returned its log.** That is the route that ships; no `.control` block is
injected for a plumbing manifest and `sim/tests/test_cp_klt.py`
(`BareDeckTests`) pins the shipped shape. It is a **route check, not a PLL
performance claim**: a 200 ns window is two reference periods and far short of
a lock transient.

- `testbench/tb.json` -- the `../pll/` contract cut to **one deck**: the
  nominal point (tt, 27 degC, 1.80 V) of the full PLL grid. No `measure`,
  `ac` or `cp` block; the harness's plumbing default applies (300 s per
  point).
- Both campaigns use `../pll/testbench/tb_pll.sch` directly. Its four DR-005
  `.ic` cards discharge the VCO ring and loop-filter storage nodes for the
  operating-point solve. The schematic also supplies `.tran 50p 200n` and
  `.print tran v(CLK)`.
- The **PASS** in [the December 1 smoke record](records/20261201-022811-5fe81cc.md)
  covers the earlier deck, which started from the unconstrained DC operating
  point. The shared schematic gained its cold-start cards in #782.

## What the route does with a bare deck

The patched netlist -- corner, supply and `.temp` applied, this host's PDK
root rewritten to `$PDK_ROOT` -- ships **byte-for-byte** as one `decks[]`
entry. The harness injects nothing: no `.control` block, no dump, and the
entry's `outputs` is `[]`. The returned stdout+stderr become the unit's log,
and the unchanged `runner.judge` reads that log against ngspice's **own**
`Total analysis time` completion banner (`runner.COMPLETION_MARKER`): exit 0,
the banner present, no `Error:` line.

Two things this route deliberately does **not** do, and the mocked tests pin
both:

- The harness never echoes the completion marker. For a control-driven
  analysis (`cp`, `measure`, `ac`) ngspice prints no banner of its own, so the
  block echoes one -- but a bare deck's banner is ngspice's, and a run that
  exits 0 without finishing fails as `did not print 'Total analysis time' (run
  did not finish)` (`test_zero_exit_without_the_native_banner_fails_the_shared_judge`).
- No file's existence is ever completion evidence. There is no sentinel, so
  there is nothing whose presence could be mistaken for a finished run.

A refused or failed submit raises `CpBatchError` and writes no record; there is
no "refuse before submit" outcome for a plumbing manifest and nothing is ever
run locally to stand in for the fleet. Plumbing manifests are **not**
auto-routed on a `KLT_SIM_BACKEND=batch` host: pass `--executor batch`
explicitly.

## Reproduction

```sh
python3 sim/run_corners.py pll-smoke --executor batch
```

`--executor local` runs the same deck on the host (one point; a debug aid,
not the smoke).

## Reading the record

A **PASS** verdict says exactly one thing: the fleet ran the deck and the
simulator finished -- ngspice exited 0, printed `Total analysis time`, and
emitted no `Error:` line. The detail column reads `ok`, the plumbing
criterion's own word. The 200 ns window is unlocked and the record extracts
no waveform; nothing in it speaks to lock time, frequency or jitter.

## Status (2026-12-01): PASS -- the fleet accepts an output-less deck

Record `records/20261201-022811-5fe81cc.md`, minted at repo commit `5fe81cc`
(clean tree): **1/1 points PASS**. Job `klt-sim-14759c167d3f`, `c7i.4xlarge`
spot, default `sim` image profile, runner `klt` 0.9.0 / client `klt`
0.9.3.dev6234+g6c59ae56d8d5 (`runner_compatibility: match`), ngspice 47 (KLU
build) on an image whose PDK stamp matches this repo's `sim/pdk.json` pin
(`pdk_stamp_comparison: match`); unit duration 9.6 s, job 16 s.

The evidence that route (a) is what ran, from the request and the fleet's own
report rather than from this prose:

- the submitted request's `decks[0].outputs` is `[]` (`timeout_s` 300);
- the fleet report's unit carries `exit_code` 0, `outputs` `[]`,
  `missing_outputs` `[]`, `timed_out` false, no diagnostics;
- the shipped deck holds `.tran 50p 200n`, `.print tran v(CLK)` and the
  injected `.temp 27`, and no `.control` block; the staged deck file's SHA-256
  (`1e06bf43...`) is the fleet report's own `deck_sha256`;
- the returned log (4,278 lines, mostly the `.print` table) carries ngspice's
  native `Total analysis time (seconds) = 4.85744` and no `Error:` line, and
  that log is what `runner.judge` read.

What this record is **not**: a re-qualification of `sim/pll` (that is #297's,
and it waits on this route), a lock measurement, or any statement about a
spec row.

## Evidence discipline

Records under `records/` are append-only; a rerun mints a new record that
names the one it supersedes. The returned logs are stored in the artifact
store (DR-012) and the record's artifact manifest is committed under
`manifests/artifacts/`.
