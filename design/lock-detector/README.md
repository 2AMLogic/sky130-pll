# design/lock-detector/ — behavioral reference and timing primitives

This directory holds the **executable behavioral reference** for the
proposed `LOCK` contract in
[`spec/decision-records/DR-007-lock-detector-provisional-contract.md`](../../spec/decision-records/DR-007-lock-detector-provisional-contract.md)
(status: proposed; spec row 16 stays DRAFT). The standalone detector schematic, symbol and
netlist are tracked under #260.

| File | What it is |
|---|---|
| `lockdet_ref.py` | Deterministic, event-driven model of `LOCK` from `REF`/`FBCLK`/`RESETB` edge streams plus an independent watchdog tick. Integer-picosecond time. Stdlib only. |
| `tests/test_lockdet_ref.py` | Literal expected `LOCK` transitions for every case DR-007 lists, plus the two negative controls (frequency qualification removed, watchdog removed). |
| `tests/test_harness_comparison.py` | Runs `sim/harness/measure.py::lock_time` with `sim/pll-lock/testbench/tb.json`'s lock block (both read-only) on the same synthetic streams. Shows where harness frequency-lock and hardware `LOCK` agree and where they differ. |

Run:

```sh
python3 -m unittest discover -s design/lock-detector/tests -p 'test_*.py'
```

`npm run test:unit` runs these tests too.

[DESIGN.md](DESIGN.md) links the phase-window and watchdog records. The
loaded on-chip calibration source misses the fast release floor, confirmed
by batch record
[`lt-20261229-073009-159388`](../../sim/lockdet-timing/cal/records/lt-20261229-073009-159388.json)
(three discriminator points). Record
[`lt-20261229-071856-488203`](../../sim/lockdet-timing/cal/records/lt-20261229-071856-488203.json)
covers 70% duty at nominal. Its earlier
[engineering probe](../../sim/lockdet-timing/cal/probes/cp-20261222-132246-482106.json)
and [reproduction instructions](../../sim/lockdet-timing/cal/README.md)
cover the internal launch, both sample clocks and both loaded lines.

The proposed response to that miss is a fixed `buf_4` delay chain
([recommendation](DESIGN.md#absolute-time-reference-recommendation-issue-899),
DR-020 proposed, #901).

**Evidential scope.** These are behavioral-reference results on ideal edges.
They are not circuit, PVT or silicon evidence, and they are not row 16
evidence for `measurements/report.md`. The model runs at the nominal values in
DR-007 Table 1. The PVT bands a circuit must meet (Table 2) are checked here
only as arithmetic invariants.
