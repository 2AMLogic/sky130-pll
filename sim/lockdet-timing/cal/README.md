# Internal phase calibration source discriminator

The `cal-s25` experiment replaces the four ideal calibration sources of
`trkcal` with a one-shot reference launch, a tapped clock-delay chain and a
falling-edge mode change. The source drives separate REF and FBCLK copies
of the complete #831 line. Each output sees 10 fF. The runners use a fixed
0.9 V crossing threshold, including at the two off-nominal supplies.

**Verdict: MISS.** The fast release width is below the 4.5 ns floor in
the batch records and in the earlier local probe. See [Batch results](#batch-results).

**Local engineering evidence.** [Probe cp-20261222-132246-482106](probes/cp-20261222-132246-482106.json)
holds the four measured rows, both arms' raw thermometer codes in tap order
1 through 15, and both normal rising widths for every output. This is the
first record for this candidate (`supersedes: null`). It was measured with
ngspice 47 and the pinned combined library. The DC solve completed via
true gmin stepping at all four points. The fast REF release width was
3.913 ns against the 4.5 ns floor. [Design limits and handoff](../../../design/lock-detector/DESIGN.md#internal-calibration-source).

A new candidate starts its own lineage. Leave the existing phase and
watchdog records in place.

## Batch results

Two physical records, `supersedes: null`, PDK pin `f6eeac7d`:

- [lt-20261229-073009-159388](records/lt-20261229-073009-159388.json):
  `cal-s25-d30` at the three discriminator points.
- [lt-20261229-071856-488203](records/lt-20261229-071856-488203.json):
  `cal-s25-d70` at nominal.

Both records carry verdict **MISS**, for different reasons. The `d30`
record has `w_rel` MISS. The `d70` nominal widths are in band
(`INCONCLUSIVE` for a subset), and its MISS comes only from `tick`, for the
reason given under [Reproduction](#reproduction). `tick` is also a MISS in
the `d30` record. All four one-unit jobs completed
(ngspice 47), and each group manifest under `manifests/artifacts/` passed
`klt artifact verify` (DR-013). The fleet runner was `klt` 0.10.0 and the
client 0.10.15.dev961, which each job records as `version_skew`.

As in the local probe, the DC solve at all four points needed true gmin
stepping after dynamic gmin stepping failed. Each batch report records this
as a `nonconvergence` warning with `dc_homotopy_recovery`, and the point
passed with a waveform reaching the transient stop time. The reports are in
the artifact store under their group manifests.

Intervals are launch to sample in ns. Widths are the first and second
normal rising edge, input to output, in ns. Probe values are from
`cp-20261222-132246-482106`. The last column is batch minus probe in ps,
taking the larger signed value of the two edges. The raw tap codes agree in
every row.

| Point | Duty | Output | Interval, batch (probe) | Tap, batch (probe) | Widths, batch | Widths, probe | Δ (ps) |
|---|---:|---|---:|---:|---:|---:|---:|
| ff | 30% | `fb_acq` | 1.3469 (1.3430) | 3 (3) | 1.5565 / 1.5565 | 1.5396 / 1.5396 | +16.9 |
| ff | 30% | `fb_rel` | 3.8696 (3.8649) | 9 (9) | 3.9549 / 3.9549 | 3.9166 / 3.9166 | +38.3 |
| ff | 30% | `ref_acq` | 1.3469 (1.3430) | 3 (3) | 1.5565 / 1.5565 | 1.5396 / 1.5396 | +16.9 |
| ff | 30% | `ref_rel` | 3.8696 (3.8649) | 9 (9) | 3.9410 / 3.9410 | 3.9134 / 3.9134 | +27.5 |
| tt | 30% | `fb_acq` | 1.8604 (1.8604) | 3 (3) | 2.1116 / 2.1116 | 2.1116 / 2.1116 | 0.0 |
| tt | 30% | `fb_rel` | 5.3960 (5.3960) | 9 (9) | 5.3611 / 5.3611 | 5.3611 / 5.3611 | 0.0 |
| tt | 30% | `ref_acq` | 1.8604 (1.8604) | 3 (3) | 2.1108 / 2.1108 | 2.1108 / 2.1108 | 0.0 |
| tt | 30% | `ref_rel` | 5.3960 (5.3960) | 9 (9) | 5.3588 / 5.3588 | 5.3588 / 5.3588 | 0.0 |
| tt | 70% | `fb_acq` | 1.8604 (1.8604) | 3 (3) | 2.1115 / 2.1115 | 2.1115 / 2.1115 | 0.0 |
| tt | 70% | `fb_rel` | 5.3960 (5.3960) | 9 (9) | 5.3610 / 5.3610 | 5.3610 / 5.3610 | 0.0 |
| tt | 70% | `ref_acq` | 1.8604 (1.8604) | 3 (3) | 2.1107 / 2.1107 | 2.1107 / 2.1107 | 0.0 |
| tt | 70% | `ref_rel` | 5.3960 (5.3960) | 9 (9) | 5.3587 / 5.3588 | 5.3587 / 5.3588 | 0.0 |
| ss | 30% | `fb_acq` | 3.0883 (3.0879) | 3 (3) | 3.1172 / 3.1172 | 3.1248 / 3.1248 | -7.6 |
| ss | 30% | `fb_rel` | 8.9735 (8.9732) | 11 (11) | 9.3545 / 9.3545 | 9.3596 / 9.3595 | -5.0 |
| ss | 30% | `ref_acq` | 3.0883 (3.0879) | 3 (3) | 3.1174 / 3.1174 | 3.1248 / 3.1248 | -7.4 |
| ss | 30% | `ref_rel` | 8.9735 (8.9732) | 11 (11) | 9.3546 / 9.3547 | 9.3595 / 9.3595 | -4.9 |

The nominal rows match the probe. The ss widths are up to 8 ps lower and
the ff widths up to 38.3 ps higher than the probe. The verdict is unchanged:
the ff release widths, 3.941 ns (REF) and 3.955 ns (FBCLK), miss the floor
by more than 0.54 ns.

## Reproduction

From the repository root, regenerate in an isolated worktree with the
pinned PDK and run the topology and readout checks.

```sh
python3 design/lock-detector/timing/gen_phase_track.py
python3 design/lock-detector/timing/gen_phase_cal.py
python3 -m unittest discover -s sim/tests -p 'test_lock*.py'
git diff --exit-code
```

To reproduce a local engineering row, select a process and duty pair from
the probe record. The process selects that row's temperature and supply.
Each run gets a fresh scratch directory. The deck exports only the observed
vectors. The second command using `probe.py` reads the actual header and
applies the same waveform reduction as the batch path.

```sh
P=sim/lockdet-timing/cal
D=$(mktemp -d)
cp sim/spiceinit "$D/.spiceinit"
python3 "$P/probe.py" ff 30 > "$D/probe.cir"
(cd "$D" && ngspice -b probe.cir -o ngspice.log)
python3 "$P/probe.py" ff 30 --wave "$D/wave.dat"
```

For batch evidence, run the following on a host with `klt`,
`KLT_BATCH_PROVISION_SCRIPT` and `KLT_ARTIFACT_BROKER`. The nominal 70%
deck checks the alternate duty. The 30% deck measures exactly the three
discriminator coordinates, one group per supply. Use `--dry-run` to inspect
the coordinates and all 71 saved vectors without submitting. On a rerun of
a recorded matrix supply `--supersedes <record-id>`. Verify each returned
group manifest with `klt artifact verify` before citing a physical record.

```sh
P=sim/lockdet-timing/cal
for entry in d70:nominal d30:cal-probe; do
  C="$P/candidates/cal-s25-${entry%:*}"
  python3 sim/run_locktiming.py --candidate "$C.json=$C.spice" \
    --points "${entry#*:}" --records-dir "$P/records"
done
```

The batch result grades `w_acq`, `w_rel` and both cross-window limits over
every normal rising width in `calibration.outputs` on both REF and FBCLK.
The scalar row fields `w_acq_s` and `w_rel_s` report the first REF edge.
The runner's generic `tick` and `raw` fields observe REF here. At 25 MHz
their period is 40 ns, giving a `tick` MISS against the separate watchdog
band even at nominal. Read the individual width verdicts.
A subset inside the phase bands gives `INCONCLUSIVE` for those bands.
