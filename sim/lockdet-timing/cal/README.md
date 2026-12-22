# Internal phase calibration source discriminator

The `cal-s25` experiment replaces the four ideal calibration sources of
`trkcal` with a one-shot reference launch, a tapped clock-delay chain and a
falling-edge mode change. The source drives separate REF and FBCLK copies
of the complete #831 line. Each output sees 10 fF. The runners use a fixed
0.9 V crossing threshold, including at the two off-nominal supplies.

**Local engineering evidence.** [Probe cp-20261222-132246-482106](probes/cp-20261222-132246-482106.json)
holds the four measured rows, both arms' raw thermometer codes in tap order
1 through 15, and both normal rising widths for every output. This is the
first record for this candidate (`supersedes: null`). It was measured with
ngspice 47 and the pinned combined library. The DC solve completed via
true gmin stepping at all four points. The fast REF release width was
3.913 ns against the 4.5 ns floor. [Design limits and handoff](../../../design/lock-detector/DESIGN.md#internal-calibration-source).

**Batch evidence is outstanding.** The local probe has no fleet job or
artifact manifest. The batch path requires the provisioner and the artifact
broker. A new candidate starts its own lineage. Leave the existing phase
and watchdog records in place.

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
