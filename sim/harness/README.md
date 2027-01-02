# sim/harness/ — testbench manifest format

`sim/run_corners.py <slug>` runs the experiment declared at
`sim/<slug>/testbench/tb.json` across a PVT (process/voltage/temperature)
point matrix and writes an append-only evidence record — see `sim/README.md`
for the record schema and directory conventions this package writes into.

Stdlib only, no virtualenv. Package layout:

```
sim/harness/
  pdk.py         resolve the sky130 PDK install (PDK_ROOT/PDK, ciel, sim/pdk.json)
  corners.py     build the PVT point matrix from a manifest + CLI overrides
  montecarlo.py  build the Monte Carlo trial matrix from a manifest + CLI overrides
  runner.py      xschem-netlist once, patch per point/trial, run ngspice, judge pass/fail
  checkpoint.py  crash-safe per-point progress, and the --resume path's guards
  measure.py     reduce a transient to frequency / duty / lock time / period jitter (public entry point; re-exports the two below)
  measure_spec.py     `measure` manifest schema, SPICE literals, formatters, ngspice `.control` stimulus
  measure_waveform.py pure `wrdata` parsing and waveform primitives (edges, frequency, duty, lock, jitter)
  acmeasure.py   reduce an AC sweep to loop bandwidth / phase margin / gain margin
  cpmeasure.py   charge-pump current/charge analysis (`cp` block): control generation + reducers
  report.py      public entry point for append-only records/<record-id>.md evidence, assembled using the three renderers below
  report_measure.py   transient `measure`-block criteria and per-point / MC-trial / ripple / sweep / quadrature tables
  report_ac.py   AC loop-response criteria, loop-gain + PVT tables, PVT extremes
  report_cp.py   charge-pump sweep criteria and operating-point / compliance / phase tables
  cli.py         argparse glue: --check-env / --print-env / --list / <slug> [--mc]
```

This package's shape is adapted from `2AMLogic/gf180-pll`'s own `sim/harness/`
(source commit `3e3814c11ce6f0781ecfbefb0d109981c4e5eb21`) per this repo's
`CLAUDE.md` harness-bootstrap rule. Issue #2 stood up the plumbing half only —
gf180-pll's PLL-specific derived-measurement modules (lock detection, jitter
reduction, divider-ratio checks, ...) had no counterpart here while there was
no PLL netlist to measure. The reduction half has since been filled in against
this repo's own DUT: `measure.py` (issue #52, period jitter added for the
ratified row 9 by #158) and `acmeasure.py`.

## `tb.json` manifest schema

```json
{
  "schema": "sky130-pll.harness.tb/1",
  "claim": "one-sentence statement of what this experiment substantiates",
  "spec_rows": [6, 7],
  "spec_rows_note": "why these rows (or, with an empty spec_rows, why none)",
  "schematic": "tb_foo.sch",
  "corner_pattern": "regex, one capture group ending right before the corner token",
  "supply_pattern": "regex, one capture group ending right before the supply value (or null -- see below)",
  "process_corners": ["tt", "ss", "ff"],
  "temps_c": [-40, 27, 125],
  "supply_nominal": 1.8,
  "supply_tolerance": 0.1,
  "methodology_note": "one clause on what this experiment's DUT is (and is not), spliced into the record's per-point criterion line",
  "analysis": "the ngspice analysis this DUT's schematic runs, e.g. \"DC operating point (`.op`)\" or \"transient (`.tran 50p 200n`)\"",
  "executor": "local"
}
```

- **`spec_rows`** (**required**) — the `spec/target-spec.md` row numbers this
  experiment measures, e.g. `[6, 7]`. Rendered into every record this
  manifest mints as `- **Spec row(s)**: 6, 7 -- <spec_rows_note>`, which is
  the citation `measurements/aggregate.py` rolls the characterization report
  up on (issue #152 — see `measurements/README.md`). An experiment that
  measures **no** spec row declares `"spec_rows": []` and must then supply a
  `spec_rows_note` arguing why: "measures none" is a claim, not a default.
  `run_corners.py` fails fast on a missing or malformed declaration —
  before resolving the PDK or simulating a point — rather than minting a
  record that silently drops out of the report. A `monte_carlo` block may
  override both keys for `--mc` records (see below). **Citing a row is not
  claiming it**: every row cited today is DRAFT, and ratification stays a
  separate decision-record act.
- **`schematic`** — path relative to the manifest's own `testbench/`
  directory. Netlisted once per run via `xschem -x -n -s -q --rcfile
  sim/xschemrc`; the corner/temperature/supply axes are then applied by
  regex-patching the netlisted text, not by re-netlisting per point (the DUT
  topology does not change across a PVT sweep).
- **`corner_pattern` / `supply_pattern`** — each a Python regex with exactly
  one capturing group: the text immediately *before* the value the harness
  overwrites. `runner.patch_netlist` replaces `group(1) + <new value>` for
  every match. This keeps the harness generic — it never needs to understand
  the DUT's topology, only where in its own netlisted text the process
  corner (a `.lib ... <corner>` line) and the supply (a voltage source's DC
  value) live. Temperature is not pattern-based: a `.temp <T>` card is always
  inserted immediately before the netlist's final, standalone `.end` line.
  `supply_pattern` may be `null` (or omitted) for a DUT with no supply
  terminal — see the `ac` block section below, which is where that case
  arises. `corner_pattern` is always required.
- **`process_corners`** — must be a subset of `sim/pdk.json`'s
  `process_corners` list (the corners the installed sky130 PDK's combined
  ngspice library actually defines `.lib` sections for).
- **`temps_c`** / **`supply_nominal`** / **`supply_tolerance`** — the default
  PVT grid for this experiment. Supply points are
  `nominal*(1-tol), nominal, nominal*(1+tol)` (tolerance `0` collapses to a
  single nominal point). A CLI override (`--corners`/`--temps`/
  `--supply-tol`) narrows this for a fast pass, and requires
  `--subset-reason` to be recorded when writing evidence — see
  `sim/README.md`'s subset-justification rule.
- **`executor`** (optional, default `"local"`) — where this experiment's
  units run (`local` or `batch`). `--executor` on the command line overrides
  it. A `"remote"` value is refused (retired in #425). See "Where a unit
  runs" below.
- **`methodology_note`** / **`analysis`** — free text, spliced verbatim into
  the record's "Methodology / criteria / limitations" line
  (`report.render`/`render_mc`) so that line describes *this* manifest's DUT
  and analysis type rather than a hardcoded sentence. A Monte Carlo campaign
  may override either under its own `monte_carlo` block (falling back to the
  top-level value if absent). Optional — a manifest that omits either falls
  back to a `(no ... stated in manifest)` placeholder rather than failing.

## Running

```sh
python3 sim/run_corners.py --check-env        # PDK + ngspice + xschem availability
python3 sim/run_corners.py --print-env        # `export PDK_ROOT=... PDK=...` for eval
python3 sim/run_corners.py --list             # known experiment slugs
python3 sim/run_corners.py pdk-smoke          # full manifest grid, writes a record
python3 sim/run_corners.py pdk-smoke --no-write   # run, print pass/fail, write nothing
python3 sim/run_corners.py pdk-smoke \
  --corners tt --temps 27 --supply-tol 0 \
  --subset-reason "fast selftest pass, not a design claim"
python3 sim/run_corners.py pdk-smoke --jobs 8            # 8 points at a time
python3 sim/run_corners.py pdk-smoke --jobs 8 \
  --resume 20260911-071500-730c24b                       # finish an interrupted run
python3 sim/run_corners.py pdk-smoke --stage-dir /scratch # work outside the checkout
python3 sim/run_corners.py pdk-smoke --no-stage           # work inside it, always
```

### Long campaigns: `--jobs` and `--resume`

`--jobs N`/`-j N` (default `1`) runs `N` PVT points — or `--mc` trials —
concurrently, each as its own `ngspice -b` process against its own patched
copy of the netlist. `--resume <record-id>` finishes an interrupted run of
that record id: each point is checkpointed to `checkpoint.json` in the run's
working directory the instant it completes (see the next section for where
that is), and a resume re-runs only what is missing, refusing outright if the
manifest, the netlisted DUT, the resolved PDK build, the run mode, the
executor or the requested point list have changed since the checkpoint was
written. Points are compared by their exact corner, temperature and supply, not
by `<corner-id>`, which rounds the supply to two decimals. A selection in which
two points share an id is refused before anything runs.

Each recording driver takes an exclusive lock on the campaign's working
directory before netlisting or reading the checkpoint. A second driver
using that directory exits. The lock lasts through checkpointing, cleanup
and record publication, and the operating system releases it on process exit.

A resume is deliberately *not* refused for being run from a different
checkout than the one that started the campaign: the fingerprint's netlist
hash is taken over the netlist text with the checkout path factored out of
xschem's `** sch_path:`/`** sym_path:` comments
(`checkpoint.canonical_netlist_text`), so the same DUT netlisted from a new
worktree matches, while a netlist that includes a *different* schematic still
does not. Sharded charge-pump recovery uses the same comparison for decks.
The simulated netlist and the record's `netlist-snapshots/<record-id>.spice`
keep xschem's verbatim text.

That moved the checkpoint schema to version 2. A checkpoint of any other
version is refused, never adapted: the campaign is re-run and mints a new
record.

Both are execution-model only. The record is still rendered once, from the
full point list in manifest order, after the last point lands — so a
parallel or resumed run produces one complete record or none at all, and its
rows read exactly like a serial run's. Implementation and the reasoning
behind each guard: `sim/harness/checkpoint.py`'s module docstring and
`cli._iter_unit_results`. Operator-facing detail: `sim/README.md`'s
"Interrupted and parallel runs".

### Staging a campaign's work outside the checkout

A campaign's working files — the netlisted DUT, each unit's patched
`<corner-id>.spice`, its `<corner-id>.log`, its `<corner-id>-*.raw` waveform
dumps and the `--resume` checkpoint — used to be written straight into
`sim/<slug>/corners/<record-id>/`, i.e. inside the checkout the harness was
invoked from. That is fine in a clone and fatal in a **linked git worktree**,
which another process may remove while the campaign runs: issue #212 records a
4 h 26 min Monte Carlo campaign whose worktree was deleted beneath five live
ngspice processes, taking with it the checkpoint that would have made the
finished trials resumable.

So the harness now chooses the working directory (`sim/harness/staging.py`):

| Checkout | Work goes to |
|---|---|
| a clone (`.git` is a directory) | `sim/build/<slug>/<record-id>/` — the git-ignored scratch tree |
| a linked worktree (`.git` is a *file*) | `$XDG_CACHE_HOME/sky130-pll/sim-stage/<slug>/<record-id>/` |

`--stage-dir DIR` (or `$SKY130_PLL_SIM_SCRATCH`) names the staging root
explicitly — for a host whose cache directory is small, or to stage a
main-clone run deliberately; `--no-stage` keeps the work in the scratch tree
anywhere. A staged run prints where its work went on the first line.

When the record is written, the committed artifact classes are put in the
artifact store and named in the run's manifest (DR-012); **nothing is copied
into the checkout**, from a staging directory or from the scratch tree, so the
evidence trail is the same manifest either way. Waveform dumps and the
checkpoint are not stored: the first are excluded from the committed trail by
`sim/README.md`'s retention policy, and the second is transient run state that
is deleted the moment the record exists. What stays in the work directory after
a successful run is therefore pure scratch, and can be deleted once the record
is committed.

Recovering a campaign whose worktree is gone needs no flags and no guessing —
the staging path is derived from the slug and record id only, so from any
checkout:

```sh
python3 sim/run_corners.py pll-lock-mc --mc --jobs 5 --resume 20260924-222341-a9375a5
```

reloads every completed trial and simulates only the rest. A resume follows
the checkpoint: if the staging root holds none for that record id but
`sim/<slug>/corners/<record-id>/` does (a campaign started before DR-012, when
a clone run still worked in the tree, or before this seam existed), it resumes
in the tree instead.

Staging changes nothing about what a campaign measures, and nothing about the
evidence: the record's schema, its text and the set of artifacts stored for it
are identical either way, which is why a staged run records no provenance
about having been staged. It is where ngspice's scratch lived, not a fact about
the DUT.

### Where a unit runs: `--executor {local,batch}`

`--executor` selects the **execution backend** — where each unit's
`ngspice -b` process actually runs. It is the only thing the flag changes:
netlist patching, the pass/fail judge, the measurement reducer, and the
evidence record are identical for every backend.

| Executor | Runs units | Dependencies |
|---|---|---|
| `local` (default) | as subprocesses on this host | stdlib only |
| `batch` | on the Spot batch fleet through `klt sim` (see "Batch-fleet route (`cp`, `measure`, `ac`, bare plumbing)") | `klt` |

```sh
python3 sim/run_corners.py divider --executor local           # default; today's behaviour
```

A manifest may opt in permanently with a top-level `"executor": "batch"`
key; `--executor` on the command line always wins.

**`--executor remote` was retired (issue #425).** It was the SSH-fleet
`RemoteBackend` added in #146: it pushed shards through
`klayout_tools.remote_fleet`, was configured by `SKY130_PLL_REMOTE_*`
environment variables, and silently fell back to `local` on any host not
provisioned for it. The decision reverses #146 and gives up the path that
waited on 2AMLogic/2am#934. `--executor remote` (or a manifest
`"executor": "remote"`) is now refused; `--executor batch` is the fleet
route. The committed records and the empty `remote` slot in
`sim/executor-equivalence/` are append-only and untouched; a dated note
there supersedes the slot.

#### The seam

The backend interface is a small ABC in `sim/harness/executor.py`:

```
ExecutionBackend
  .stage(units)   -> prepare the whole set (batch: submit the fleet request)
  .execute(unit)  -> NgspiceUnit -> NgspiceOutcome (log text + return code)
  .provenance()   -> what to record about the execution model
```

`runner.prepare_point` / `prepare_mc_trial` turn a PVT point or Monte Carlo
trial into an `NgspiceUnit` (patched netlist + completion marker + timeout)
without running it; `runner.judge` turns an `NgspiceOutcome` back into
`(passed, reason)`. **`judge` is the single judge for every backend** — it
reads the collected log text and the unit's return code and nothing else, so
a unit simulated on a fleet instance is judged by exactly the criterion a
local unit is. That is the property the seam exists to preserve, and
`sim/tests/test_executor.py` pins it.

The `local` backend is not merely the default; it is a *different call
shape*. `cli._run_experiment` invokes `run_point` / `run_mc_trial` with
exactly the six positional arguments they always took and passes no
`execute=` keyword at all, so nothing this seam added can be reached by a
default run. A plain `--executor local` record therefore carries no
execution-model text it did not carry before this seam existed.

Per-point pass/fail is a **plumbing** criterion, not a design measurement:
ngspice must exit 0, print its analysis-completion marker, and emit no
`Error:` line for that PVT point's patched netlist. A campaign that measures
an actual circuit quantity extends the manifest with a `measure` block (see
below), which layers a stricter *measurement* criterion on top of the same
plumbing check.

## Measurement campaigns (`measure` manifest block)

Issue #52 closed the gap this package's own module docstring used to flag:
"sky130-pll does not yet [carry PLL-specific measurement modules] — issue #2
stands up the harness plumbing only". `sim/harness/measure.py` is that
measurement layer. A manifest that declares a top-level `measure` block hands
the *analysis itself* to the harness — the testbench schematic carries no
`.tran` card of its own (see `sim/pll-lock/testbench/tb_pll_lock.sch` and
`sim/vco/testbench/tb_vco.sch` for the pattern) — so the transient window,
waveform capture, and reduction are all manifest knobs rather than schematic
edits:

```json
{
  "measure": {
    "node": "CLK",
    "tran_step": "200p",
    "tran_stop": "3u",
    "timeout_s": 1800,
    "threshold_frac": 0.5,
    "hysteresis_frac": 0.15,
    "settle_from": "0",
    "min_edges": 4,
    "ic": ["v(xxxvco.ring0)=0"],
    "uic": false,
    "lock": {
      "target_hz": 250000000,
      "tolerance_frac": 0.05,
      "window_cycles": 20,
      "min_hold_cycles": 20
    },
    "jitter": {
      "max_frac": 0.01,
      "min_cycles": 200,
      "gate_on_bound": true
    },
    "require_lock": false,
    "sweep": {"source": "V2", "quantity": "VCTRL", "values": [0.6, 0.8, 1.0]},
    "require_oscillation": false,
    "min_oscillating_points": 2,
    "extra_nodes": []
  }
}
```

- **`node`** — the node measured for frequency/duty/lock (`v(<node>)`, e.g.
  `CLK` for a top-level pin, or a hierarchical path like `xxxtop.vctrl` for an
  internal node — see the caveat below on hierarchical vector names).
- **`tran_step`/`tran_stop`** — the injected `tran` card's arguments, as SPICE
  time literals (`200p`, `3u`, `40u`, ...). This is the knob that makes a
  lock-capable window a manifest edit instead of a schematic edit.
- **`timeout_s`** — per-point ngspice wall-clock budget (default 3600). A
  closed-loop cold-start transient is far more expensive to simulate than a
  short plumbing window; a point that blows this budget is recorded as a
  timed-out FAIL, not a crashed harness run.
- **`threshold_frac`/`hysteresis_frac`** — the crossing threshold and
  hysteresis band, both **fractions of that PVT point's own supply** (so the
  same manifest reads correctly at 1.62 V and 1.98 V, not just the nominal
  rail).
- **`settle_from`** — discard rising edges before this SPICE time literal
  when computing frequency/duty (startup transient exclusion for an unswept
  oscillation measurement).
- **`min_edges`** — how many post-settle rising edges must be observed for a
  point to count as "oscillating" at all.
- **`ic`/`uic`** — `.ic` cards and the `tran ... uic` flag, for a DUT (like a
  free-running ring oscillator) whose noiseless DC operating point is an
  unstable equilibrium a simulator can otherwise sit on indefinitely.
- **`lock`** — when present, the point is judged by the sliding-window lock
  criterion (see `sim/harness/measure.py`'s module docstring for the exact
  definition) instead of plain oscillation. `require_lock` (default `false`)
  controls whether a point that never locks FAILs the point or is recorded as
  data ("no lock within this window, at this corner" is itself a finding a
  v1 canary campaign may want to *record*, not paper over — see
  `sim/pll-lock/testbench/tb.json`). If a manifest also defines `quadrature`,
  requiring lock means the point must pass the post-lock phase and duty
  checks, including exactly one quadrature rising edge per complete
  reference-output cycle.
- **`jitter`** — when present, the reducer additionally extracts
  `spec/target-spec.md` **row 9 (period jitter)**, which `DR-006` ratified on
  2026-09-23: the standard deviation of the measured period `T_k` over a
  population of consecutive output cycles taken after lock, divided by that
  population's mean period. The population's periods come from the *same*
  interpolated rising edges frequency and duty are derived from, and its start
  instant is the record's own `t_lock` (or `settle_from` for a manifest with no
  `lock` block) — there is deliberately no second lock criterion. Sub-keys:
  - **`max_frac`** (optional, default none) — the bound, as a **fraction of
    the output period**. Row 9's ratified 1.0 % is `0.01`; a value outside
    `(0, 1)` is rejected outright, so `1.0` (the percentage written into the
    fraction's slot, a bound nothing could fail) cannot silently turn a gated
    campaign into a no-op. Omit it for a campaign that wants the number
    recorded with no bound stated against it.
  - **`min_cycles`** (optional, default `20`) — the smallest population that
    counts as evidence. A shorter one yields **no jitter number at all**,
    reported as such, rather than a figure computed from too little data.
  - **`gate_on_bound`** (optional, default `true`) — whether a stated
    `max_frac` gates the point's verdict. This defaults *on*, unlike the `ac`
    block's `gate_on_bounds` below, because row 9 is ratified while rows 6/7
    are DRAFT: a manifest stating this bound is stating a ratified one, and a
    point that misses it cannot honestly be folded into a PASS. Set it `false`
    for a characterization campaign that wants the number reported without
    gating. Per `CLAUDE.md`, a point that misses is **recorded as a miss** —
    the bound is never relaxed to make a campaign pass.

  A point that never locked is attributed **no** period jitter (row 9 is
  stated "in lock", and the final-window cycles are not substituted for a
  post-lock population), and is not failed a second time for lacking one — its
  own "no lock" line is the finding, and `require_lock` decides whether that
  fails the point. `measure.aggregate` folds the bound into the point's
  `(passed, reason)` verdict: a point over the bound fails naming its own
  number, and a point that *owed* a jitter figure but produced none fails
  distinctly (gating on a bound the campaign could not measure is not a PASS).
- **`sweep`** — when present, one ngspice invocation per PVT point runs
  `len(values)` transients, altering `source`'s DC value between each (e.g.
  a VCO's `VCTRL` bias) and dumping one waveform per swept value. Used by
  `sim/vco`'s frequency-vs-VCTRL characterization. `require_oscillation`
  (only meaningful when `sweep` is absent) and `min_oscillating_points`
  (meaningful when `sweep` is present) control whether a dead point/dead
  swept value fails the whole point outright or is recorded as
  characterization data — a campaign that deliberately sweeps past the edge
  of a tuning range wants the latter.
- **`extra_nodes`** — additional `v(...)` vectors saved and dumped alongside
  `node`, for diagnostic visibility. **Caveat**: a node's ngspice vector name
  after hierarchical flattening does not always match the schematic label
  syntax that works fine for `save`/`display` post-run introspection — an
  internal node one level down a hierarchy (e.g. the loop filter's `VCTRL`,
  which is internal to `design/top/top.sch`'s `top` subckt, itself
  instantiated as `XXXTOP`) may need to be discovered empirically (netlist by
  hand, `save all` + `tran` + `run` + `display` in a scratch `.control`
  block, per this section) rather than assumed from the schematic's own net
  label. Getting it wrong surfaces as `Error: no such vector <name>` and
  aborts that point's `wrdata` — a hard failure, not a silent one, but it
  costs a wasted run to discover. `sim/pll-lock`'s manifest does not declare
  `extra_nodes` for this reason: `CLK` (a genuine top-level pin) is the only
  node it needs for frequency/duty/lock, and the VCTRL diagnostic was not
  worth chasing for issue #52's scope.

Every measurement record renders a stricter criterion than the plain
plumbing table: "ngspice ran to completion" is necessary but not
sufficient — see `report._render_measurement_criteria` for the exact
wording a record carries, and `sim/pll-lock/records/` /
`sim/vco/records/` for real examples.

### What `measure` deliberately does not cover

Loop bandwidth and phase margin are **not** extracted by this reducer —
they are open-loop quantities, and pulling them out of a closed-loop
transient needs either a broken-loop AC testbench or a step-response fit
whose accuracy is dominated by the fit's own assumptions, neither of which
this transient reducer attempts. See `sim/harness/measure.py`'s module
docstring for the full scoping rationale (issue #52 explicitly allows
deferring this to a dedicated AC/linearized-model testbench). That
testbench now exists — see the `ac` block below.

## Divider Fmax campaign (`sim/run_fmax.py`, issue #244)

`sim/divider-fmax/testbench/fmax.json` declares a frequency-boundary
characterization of the standalone divider, separate from the fixed-frequency
`sim/divider*/` campaigns (which are unchanged). It is not a `tb.json`
experiment: the harness `sweep` mechanism alters a DC source and cannot move a
pulse period, so this campaign has its own manifest schema
(`sky130-pll.harness.fmax/1`) and driver, reusing the harness's netlisting,
corner patching, executor seam, judge and edge reducer.

- **One frequency drives everything.** A probe at CLK frequency `f` derives the
  CLK `pulse(...)` period, pulse width, supply-tracking amplitude, the RESETB
  `pwl`, the expected division period `N/f` and the transient window from that
  one number (`harness/fmax.py: stimulus_for`), then rewrites exactly one CLK
  source and one RESETB source in the netlisted modulus testbench.
- **Declared in the manifest:** search bounds, grid resolution, coarse stride,
  edge time, duty, reset sequence, modulus set (each pointing at an existing
  `sim/divider*/` schematic), and the per-period criterion.
- **Search:** stage 1 probes every `coarse_stride`-th grid point (plus the top);
  stage 2 probes the grid points inside the lowest pass-to-fail transition.
  Monotonicity is observed, never assumed.
- **Verdicts:** a probe is PASS (every steady-state output period within
  tolerance of `N/f`, no leading/trailing silence), FAIL (a completed
  simulation whose output misses that, including too few edges) or
  INCONCLUSIVE (timeout, `Error:`, missing marker, missing/unreadable/truncated
  dump). A cell is BRACKETED (highest verified pass + adjacent failing grid
  probe), NON_MONOTONIC, CENSORED_HIGH/CENSORED_LOW, or INCONCLUSIVE; there is
  never an unbracketed maximum. A record is FAIL if any cell is INCONCLUSIVE or
  CENSORED_LOW.
- **Provenance:** `sim/divider-fmax/corners/<record-id>/probes.json` holds one
  entry per probe (frequency, derived period/width/target, verdict and reason,
  netlist SHA-256, log SHA-256) next to the raw per-probe logs; waveform dumps
  follow the usual no-commit retention policy.

```bash
# plan only, no PDK needed
python3 sim/run_fmax.py divider-fmax --dry-run
# the full-grid campaign (5 moduli x 45 PVT points, ~2250 coarse probes plus
# refinement) -- Spot batch fleet only. Always pass --klt-cache: the campaign
# is longer than one session and the cache is what makes it resumable.
python3 sim/run_fmax.py divider-fmax --executor batch --klt-jobs 2 \
    --klt-cache ~/fmax-cache-244
# one cell / one probe, locally (a probe writes no record)
python3 sim/run_fmax.py divider-fmax --no-write --executor local --moduli 25 \
    --corners tt --temps 27 --supply-tol 0 --probe-mhz 1100
```

### Running the full grid on the batch fleet

The full grid does not fit in one invocation, and three fleet realities decide
whether it finishes at all. All three are handled in `harness/fmax_klt.py`;
they are recorded here because each one silently produced *no* evidence before
it was understood (measured 2026-11-14 on klt 0.9.2.dev1022).

- **Resume through `--klt-cache`.** Stage 1 is 45 jobs (15 `(N, supply)` keys x
  3 chunks of at most 4 DUT copies), each carrying up to 15 corners; stage 2
  adds a comparable number. At `--klt-jobs 2` and roughly 10-20 min of fleet
  wall per job, a cold full grid is several hours. The 3-chunks packing is the
  default (`--chunk-size 4`); moduli whose slowest groups exceed the fleet's
  whole-job ceiling need `--chunk-size 2` (see the ceiling bullet below), so
  their stage 1 is 15 jobs per modulus (3 supplies x 5 chunks of at most 2),
  not 9. Re-running the **same**
  command with the **same** `--klt-cache` directory reuses every collected
  report (`reusing collected report ...`) and re-submits only the groups that
  are missing or whose job failed, so the campaign accumulates across runs.
  The group directory name carries a SHA-256 fingerprint of the netlist body
  and the complete request (issue #541), so reuse only happens when both are
  identical: a manifest/spec change -- netlist content, corner set, criterion
  window, timeout, save mode -- keys a new directory and starts cold, leaving
  the earlier generation's evidence in place. Directories from before the
  fingerprint lack it and are always cold misses.
  A record is written only by the invocation in which every cell completes.
  A group that has a submit receipt but no usable report -- its client died
  while polling -- is re-collected from the fleet rather than submitted
  again (see the handoff below).
- **The saved node set must stay narrow.** `build_body` emits
  `.save v(fbclk_0) ... v(fbclk_k)`, which is exactly what the reducer reads
  and what the `.meas` cards name. klt's default `options.save_mode: "all"`
  emits a generated `save all` that *supersedes* that card, so every internal
  node of every DUT copy lands in the ASCII rawfile: measured at **7.9 GB for
  one corner of one 4-DUT group**, i.e. multiple TB over the declared grid.
  The request therefore sets `save_mode: "netlist"`, which hands the saved set
  back to the body's own `.save` -- the same corner then costs **4.7 MB**.
- **The fleet kills a whole job at 3600 s; heavy chunks must be split with
  `--chunk-size`.** The fleet's `BATCH_MAX_JOB_SECONDS` is 3600 s
  (`fleet_config`, measured 2026-11-19), and one job runs its corners
  concurrently but each corner simulates the whole group body, so a group's
  wall need scales with its slowest probe window x DUT count. The request
  budgets that as `min(max(1800, 4 x window_ns x n_dut), 8 h)`; N=4 and N=5
  sit at the 1800 s floor and always fit. N=25 does not: chunk 0 of
  `(N=25, 1.62 V)` holds the four slowest frequencies (window 381 ns at
  800 MHz), budgets 6096 s, and job `klt-sim-322a814fc369` was killed at the
  3600 s ceiling with every probe lost (`batch_job_timeout`) -- a kill that
  re-launching cannot fix, because the identical request needs the same wall.
  `--chunk-size 2` re-slices each (N, supply) into groups of at most 2 DUTs
  (budget ~3048 s, measured N=25 stage-1 light chunks completing in ~9 min),
  which fits. Use it for every modulus whose slowest chunk would budget past
  the ceiling: a chunk's window is `6 ns + 12 x N/f_min`, so N >= 25 needs
  `--chunk-size 2` and N >= 63 budgets ~3800 s even at one DUT per job -- if
  the fleet still kills those, the ceiling itself (`BATCH_MAX_JOB_SECONDS`)
  is the operator lever, not this harness. Cache keys fingerprint the group's
  member frequencies, so reports collected under one packing are never
  reused for another (`n25_1.62v_c0_58b41846`); a packing change starts
  those groups cold by design.
- **Capacity refusal and Spot reclaim are execution errors, never verdicts.**
  The fleet is vCPU-budgeted, so a submit that does not wait is refused with
  `batch_no_capacity` and never runs; the request sets
  `batch.capacity_wait_s: 600` so `klt sim` re-launches with backoff. A job
  whose Spot instance is reclaimed (`batch_job_interrupted`) loses the work
  without producing any corner result, so it is re-launched up to
  `INTERRUPT_RETRIES` times. Neither is ever reduced to a FAIL: a reclaim that
  will not clear aborts the campaign instead of publishing a boundary. Any
  other job-level failure (e.g. runner skew) aborts on the first reply. Each
  retry the harness makes, and the abort after the last one, logs one line
  saying why the fleet refused (`klt_submit.capacity_diagnostic`): the klt
  error envelope's `code`, `limit` and message, or the client's last stderr
  line for plain output, and the job the attempt staged.

The driver refuses to simulate a grid on the host it was started on: if
`--executor local` is asked for more than `--max-local-probes` (default 1)
units, it stops before running ngspice. Any subset run that is
recorded needs `--subset-reason`. The per-cell bounds roll up into
`measurements/report.md` ("Divider Fmax boundaries"); that section does not
make signoff item 8 met (power and area have no evidence) and does not ratify
spec row 4.

**Land the grid one modulus at a time.** Without `--klt-cache` the cache
defaults inside the deleted scratch `TemporaryDirectory`, so nothing
accumulates at all, and until issue #765 the `--klt-cache` reuse above was
plain local-filesystem reuse of collected reports: a finished job could not be
re-collected on a different machine, so accumulating a grid across sessions
required every session to land on the same dispatch host, which the fleet does
not guarantee — three whole-grid attempts (2026-10-09, 2026-10-10, 2026-11-14)
each burned fleet time and minted nothing before this was understood. The
handoff below removes that constraint; it does not make a grid small. One
modulus (`--moduli N`) is the full 45-point DR-003 matrix and 9 stage-1 jobs —
small enough to finish cold on any host — and one record per modulus covers the
same declared cells (measured 2026-11-14, modulus 4: 737 probes, 34 batch
jobs, ~2 h wall, `--klt-jobs 2`). Run one modulus per session with
`--klt-cache <dir>` and a `--subset-reason` naming the slice, hand the cache on
when a session ends early, and commit its record before starting the next; the
aggregate rollup composes multiple current Fmax records, so per-modulus records
need no parser change.

**Handing the cache to another host (`--klt-handoff`, issue #765).** A group
directory is more than its collected report. `klt sim` writes a submit receipt,
`<group>/out/batch-receipt.json`, the moment a job launches and before it
polls, bound to the request and the deck it submitted (`request_sha256`,
`netlist_sha256`). When `--klt-cache` finds a directory with no usable report
but a receipt for exactly its own `request.json` and `body.spice` -- the saved
inputs byte-identical to the ones the run rebuilds, and the receipt's digests
matching them -- it re-collects that job with `klt sim --attach <job_id>`
instead of submitting it again. `--attach` uploads and launches nothing: it
waits for the job the fleet already holds (still running, or finished with its
outputs retained) and collects its report, waveform and log through the
unchanged reducer, under the original submission's job id. This applies on the
host that submitted (a client killed while polling leaves the receipt behind)
and on any host that receives the directory:

```bash
# on the host whose session is ending, after the campaign command has
# returned or aborted (no PDK, netlist or fleet access needed)
python3 sim/run_fmax.py divider-fmax --klt-cache ~/fmax-cache-244 \
    --klt-handoff ~/fmax-244-handoff.tar.gz
# move the archive to the next host by whatever transfer the operator
# permits, extract it under that host's cache root, and rerun the same
# campaign with the same --klt-cache, --chunk-size and grid flags (the
# rebuilt request and electrical deck must match the saved ones)
mkdir -p ~/fmax-cache-244 && tar -xzf fmax-244-handoff.tar.gz -C ~/fmax-cache-244
python3 sim/run_fmax.py divider-fmax --executor batch --klt-jobs 2 \
    --klt-cache ~/fmax-cache-244 ...
```

- **What travels.** Per receipt-bearing group directory, keeping its path
  relative to the cache root: `request.json`, `body.spice` and
  `out/batch-receipt.json` -- nothing else. Reports and simulator outputs
  (`out/<corner>/...`) are left out and re-collected on the receiving host.
  A reusable report covers every requested corner and matches the job ID in
  any verified receipt. Each completed corner needs its local simulator log
  and a readable waveform with the requested traces. If collection is
  incomplete, rerunning with the receipt collects the same job again.
  The command lists each carried group with its job id, a manifest to name in
  an issue note. A group the fleet refused to launch has no receipt and is
  not carried (the next run simply submits it); a group whose report was
  already collected is carried, since its finished job is cheaper to
  re-collect than to run again.
- **When a receipt is not trusted.** The saved inputs must be byte-identical
  to what the run rebuilds, and the receipt's `request_sha256` and
  `netlist_sha256` must match them. An edited request or deck, a receipt for
  another job's inputs, an unreadable receipt or a directory that only looks
  like a group all take the ordinary submission path, which overwrites the
  saved inputs (`submit receipt not trusted (...)`).
- **Caches from before path canonicalization.** The harness also checks
  earlier fingerprinted directories for the group. It verifies the saved
  fingerprint and request and compares the decks with xschem path comments
  ignored. Reuse and attach keep the original deck bytes, so the receipt
  and the exported evidence still identify what ran on the fleet.
- **What the client must support.** After an attach attempt only a job the
  client confirms missing falls through to a fresh submission, and
  `klt sim --attach` answers `error.code: batch_unknown_job` for an absent
  job contract only since **klt 0.10.0**; older clients answered a credentials
  or throttling failure with the same code. The harness reads `klt --version`
  and resubmits only when a client at 0.10.0 or later returns that code in
  a complete JSON error response. Everything else an attach can
  report -- the job still `interrupted` (the fleet may still re-launch it), a
  poll timeout (it may still be running), a malformed reply, an access or
  transport error, a receipt whose include closure cannot be verified on this
  host -- aborts the campaign with the diagnostic and leaves the receipt in
  place: re-running attaches to the same job again, and nothing is submitted
  twice or reduced to an electrical FAIL. To force a fresh submission for one
  group, delete its `out/batch-receipt.json`.
- **A session killed outright** still leaves every launched group's receipt on
  disk (the client, not the harness, writes it), so `--klt-handoff` can be run
  on that cache at any later time from any shell; only a group whose `klt
  sim` never got past launch is absent from the archive.

The client contract above was checked against the installed klt
(0.10.1.dev779) with a read-only `--attach` to an absent job id (2026-12-07):
the receipt digest the harness computes is the one the client verifies, and
the missing-job answer is the stderr envelope named here. The handoff and
each attach failure are covered PDK-free by the fake-runner tests
(`python3 -m unittest discover -s sim/tests -p 'test_fmax*.py'`). A real
cross-host collection has not been run yet; the N=63 and N=64 records of
issue #244 are its first use.

**Re-running a modulus that already has a committed record: pass
`--supersedes <record-id>`.** A resume of the 2026-11-14 modulus-4 cache on the
same host (loom-worker-4, 2026-11-16) re-collected all 34 groups, submitted
nothing, resolved 45/45 cells in about two minutes and reproduced the committed
record's per-cell table exactly — but without `--supersedes` the minted record
asserts "first record for this claim", false on a tree that already holds one,
and the rollup lists the modulus twice with identical numbers. Naming the prior
record keeps the rollup to one current row per modulus and leaves the
superseded record in git untouched.

## Loop-dynamics campaigns (`ac` manifest block)

A manifest that declares a top-level `ac` block instead of a `measure`
block runs an **AC small-signal sweep** rather than a transient, and is
reduced by `sim/harness/acmeasure.py` into the two numbers
`spec/target-spec.md` rows 6 (loop bandwidth) and 7 (phase margin) are
owed. A manifest declares one analysis mode or the other, never both
(`cli.cmd_run` rejects a manifest carrying both blocks).

```json
{
  "supply_pattern": null,
  "corner_note": "optional prose about why this manifest's corner set is what it is",
  "ac": {
    "node": "phi",
    "source": "I1",
    "f_start": "100",
    "f_stop": "100meg",
    "points_per_decade": 40,
    "timeout_s": 600,
    "f_ref_hz": 8000000.0,
    "phase_margin_floor_deg": 45,
    "f_c_ceiling_frac_of_f_ref": 0.1,
    "gate_on_bounds": false,
    "require_crossover": true,
    "loop_gain": [
      {
        "label": "lf-sizing-point",
        "icp_a": 5e-06,
        "kvco_hz_per_v": 460000000.0,
        "n_divide": 20,
        "basis": "where these three numbers came from, verbatim into the record"
      }
    ]
  }
}
```

- **`node`** — the netlist node carrying the dimensionless open-loop gain
  `T(j*omega)`. Unity gain is 0 dB; the low-frequency asymptote of a
  type-II loop sits at −180°.
- **`source`** — the independent current source whose **AC magnitude**
  carries the loop-gain scalar. One
  `alter @<source>[acmag] = <A>` + one `ac dec` + one `wrdata` is emitted
  per `loop_gain` entry, all inside a single ngspice invocation per PVT
  point, so the sky130 model library is parsed once per point rather than
  once per swept value.
- **`loop_gain`** — the swept axis. For a charge-pump PLL,
  `T(s) = (Icp/2π)·Z(s)·(2π·Kvco/s)/N = (Icp·Kvco/N)·Z(s)/s`: only `Z(s)`
  is frequency-dependent, so the charge pump, VCO and divider collapse into
  the scalar `A = Icp·Kvco/N` and only the loop filter has to be in the
  netlist. Each entry's **`basis`** is copied verbatim into the record, so
  a reader can tell a block's own DESIGN.md assumption from a committed
  `sim/` measurement from a hand guess.
- **`phase_margin_floor_deg`** / **`f_ref_hz`** +
  **`f_c_ceiling_frac_of_f_ref`** — DRAFT spec bounds, **reported**
  alongside each measurement (a `meets` / `**miss**` column in the record),
  not enforced. Set `gate_on_bounds` true to make a miss fail the point;
  leave it false while the rows are DRAFT, so a harness PASS is never
  readable as a ratification (nor a FAIL as a demand to relax a target).
- **`require_crossover`** — when true (the default), a swept point whose
  gain never falls through unity in the swept band FAILs. Either way the
  point is reported as **no crossover** with no bandwidth or margin
  attributed to it — the AC counterpart of `measure.py`'s "no lock"
  discipline.
- **`supply_pattern: null`** — legal, and meaningful: it declares that this
  DUT has **no supply terminal**, so there is nothing in its netlist a
  supply substitution could honestly patch. The alternative — adding a
  decorative supply source to the testbench so a regex has something to
  match — would fake an axis that was never exercised. The record says so
  explicitly in place of its supply row. `corner_pattern` stays mandatory:
  process corner and temperature do move a passive sky130 network.

`sim/loop-ac/` is the first campaign of this shape.

## Charge-pump current/charge analysis (`cp` manifest block)

`sim/harness/cpmeasure.py` (issue #248, part of #247) is the **pure analysis
layer** for isolated PFD/charge-pump characterization: manifest parser,
deterministic ngspice control generation, dump parsing and reducers. It does
not dispatch simulations or render records -- wiring it into `runner.py`,
`cli.py` and `report.py` is issue #249, and the physical campaign is #250.
Nothing in it is physical evidence, and it states **no spec bound**.

A manifest declares exactly one analysis block: `cp` together with `measure`
or `ac` is rejected by `CpSpec.from_manifest`. Unknown keys, non-finite
numbers, non-increasing `vctrl_fractions`, plateau/slope offsets that the
sweep does not sample, and a diagnostic grid that is not finer than the main
grid are all rejected at parse time.

```json
"cp": {
  "clamp_source": "VCLAMP", "ref_source": "VREF", "div_source": "VDIV",
  "up_gate": {"node": "x1.up", "active": "high"},
  "dn_gate": {"node": "x1.dnb", "active": "low"},
  "frequency_hz": "10meg", "duty": 0.5, "rise_s": "100p", "fall_s": "100p",
  "first_edge_s": "100n",
  "vctrl_fractions": [0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9],
  "phase_offsets_s": ["-25n", "-10n", "-5n", "-1n", "-0.5n", "-0.1n", "-0.05n", 0,
                      "0.05n", "0.1n", "0.5n", "1n", "5n", "10n", "25n"],
  "settle_periods": 20, "integrate_periods": 10,
  "dump_step_s": "5p", "max_step_s": "5p",
  "op": {"vectors": [{"label": "NB", "expr": "v(x1.nb)"}]},
  "diagnostic": {"dump_step_s": "2.5p", "max_step_s": "2.5p",
                 "vctrl_fraction": 0.5, "phase_offsets_s": ["-0.1n", 0, "0.1n"]}
}
```

(The values above are the #247 contract; they are manifest-owned, and the
module hard-codes none of them. `plateau_offset_s` defaults to 25 ns,
`slope_offset_s` to 0.1 ns, `compliance_tolerance` to 0.1 and
`settle_tolerance` to 0.05; the last two are provisional methodology.)

**Units.** Time in seconds, current in amperes, charge in coulombs, slope in
C/s (numerically amperes), voltage in volts. SPICE literals (`25n`, `10meg`)
are parsed with `measure.parse_spice_time`, whose semantics are unchanged.

**Polarity.** Positive phase offset means DIV rises later than REF. The
clamp source runs from CP (positive terminal) to ground, so ngspice's
`i(<clamp>)` is positive when the pump delivers charge into CP (UP) and
negative for DN. The reducer never flips the sign; a source wired the other
way inverts every result.

**Windows.** A REF rising edge is the 50% crossing; edge `k` is at
`first_edge_s + k/f`. Each coordinate integrates `integrate_periods` complete
periods starting at `first_edge_s + settle_periods/f`, by trapezoids on the
native timestamps with linearly interpolated boundaries. A window not inside
the dump is an error, never truncated. Per-cycle `Qnet`, `Qplus`, `Qminus`,
their mean and sample standard deviation are kept; a `settled` flag records
whether the last cycle differs from the first by more than `settle_tolerance`
of the charge throughput (the remedy is a new record with a longer window).

**Analyses and outputs.** `build_cp_control_block(spec, vdd, prefix)` emits
the OP (REF = DIV = 0 via flat pulses, clamp at 0.5 VDD) to its own
`<prefix>cp_op.raw`, then one transient per VCTRL x phase coordinate to
`<prefix>cp_v<VV>_p<PP>.raw`, then the finer-grid diagnostic transients to
`<prefix>cpdiag_v<VV>_p<PP>.raw`. `coordinates=` (a list of `(vi, pj)`
pairs of `sweep_coordinates(spec)`), `include_op=` and `include_diagnostic=`
restrict the block to part of the point; `waveform_names` takes the same
three and names exactly that part's dumps. Every shard keeps the whole
point's header, `save` set and completion marker and every transient keeps
its dump name, so a point cut into such blocks reduces exactly as one deck
-- which is how the batch route cuts a point into the shard decks of one
job ("Batch-fleet route (`cp`, `measure`, `ac`, bare plumbing)"). A block
holding both a main-grid transient and a diagnostic re-run is never *run*,
though: `build_cp_diagnostic_block` composes the re-runs alone, and both
routes give that block an ngspice invocation of its own (issue #870 -- the
re-runs abort after the main grid in one process; see "Harness
integration"). `reduce_cp_sweep` consumes a
`{filename: text}` mapping and returns a `CpSweepResult`; a missing, short,
non-finite or malformed dump yields an *unavailable* result that keeps its
sweep coordinates and a reason string. Nothing is silently defaulted.

**Reductions.**
`Qnet = ∫I dt`, `Qplus = ∫max(I,0) dt`, `Qminus = -∫min(I,0) dt`;
asymmetry `(Qplus-Qminus)/(Qplus+Qminus)` (unavailable if the denominator is
empty -- never "perfect matching"). *Limitation*: this is net-output
asymmetry; opposing branch currents that conduct simultaneously cancel in the
clamp current and cannot be separated by it. Plateau current is the mean over
the middle half of each complete exclusive UP (or DN) pulse, selected by the
observed gate voltages at VDD/2, from the `+plateau_offset_s` (UP, expected
positive) and `-plateau_offset_s` (DN, expected negative) cases; no exclusive
pulse means unavailable. Minimum UP/DN pulse widths are reported per
coordinate; the phase slope is the central difference of `Qnet` over
`±slope_offset_s`. The descriptive compliance window, per direction, is the
contiguous run of *sampled* VCTRL fractions around 0.5 whose plateau has the
expected sign and a magnitude within `compliance_tolerance` of the midrail
magnitude (no interpolation; unavailable if midrail is invalid; not a spec
pass). `compare_resolution` reports the change in `Qnet` and minimum pulse
widths between the main and finer grids, flags sign changes and material
changes (`diagnostic.material_fraction`, default 5%), and sets
`converged=False` for either; it is an accuracy diagnostic, not a design
bound.

### Harness integration (issue #249)

`cp` is a third, mutually exclusive analysis branch beside `measure` and `ac`
in `runner.prepare_point`/`run_point`, `cli.cmd_run` and `report.render`.

- **Validation**: a `cp` block combined with `measure` or `ac` is rejected
  before any unit runs (`CpError`, a `MeasureError`, so the CLI exits 1). A
  `cp` manifest has no Monte Carlo mode: `--mc` refuses it instead of running
  it as a plumbing-only check.
- **Preparation / execution**: the unit's control block is
  `build_cp_control_block(spec, point.supply_v, "<corner-id>-")` without
  the diagnostic re-runs -- the operating point and the main grid, the
  whole of them in one deck; the completion marker and whole-point local
  timeout (`cp.timeout_s`) are the `cp` block's. **The finer-grid diagnostic
  re-runs never run after a main-grid transient in the same ngspice
  invocation (issue #870):** composed that way, the 2.5 ps re-runs at the
  +/-0.1 ns offsets of `sim/pfd-cp-resolution` abort ("Timestep too small"
  at `xx1.rstpre`) in every record of that campaign, while the same
  transient alone in an invocation completes. A manifest with a
  `diagnostic` block therefore gives the unit one further deck,
  `<corner-id>-diag` (`runner.cp_diagnostic_deck`), the same patched
  netlist with only the re-run lines
  (`cpmeasure.build_cp_diagnostic_block`). Local execution runs one
  `ngspice -b` per deck from a single clean slate (`run_ngspice_locally`),
  each with `cp.timeout_s`, and hands the judge one outcome with one entry
  per invocation. The batch route cuts the main deck into shard decks and
  ships the re-runs as one more deck of their own, `<corner-id>-diag`
  (`cp.shard_timeout_s`, or `cp.timeout_s` capped at
  `cp_klt.DEFAULT_SHARD_TIMEOUT_S`, bounds one deck there), judges every
  deck's completion individually, checkpoints each completed point and its
  job provenance before submitting the next point, and reduces the
  returned files with the same code ("Batch-fleet route (`cp`, `measure`,
  `ac`, bare plumbing)"). Dumps are named
  `<corner-id>-cp*.raw`, so `purge_unit_artifacts` (local) and
  `CpBatchBackend.stage` (batch) clear a previous attempt's files first and
  the collected dumps land where the local run writes them.
- **Verdict**: a unit PASSes when every invocation completed -- exit 0, the
  completion marker, no `Error:` line, no aborted analysis, each invocation
  judged on its own so a failing one is named (`<corner-id>-diag: ngspice
  aborted 2 analyses: ...`, or the point's own id for the main deck) -- and
  *every* promised dump (operating point, main grid, diagnostic) exists and
  parses. An unavailable
  plateau, slope or compliance window is a measurement outcome, reported with
  its reason in the record, not an execution failure. The provisional
  tolerances never gate a verdict. A failed unit still carries its
  `CpSweepResult` (with explicit unavailable entries) when ngspice completed.
- **Resume**: the whole `CpSweepResult` tree is registered in
  `checkpoint._SERIALIZABLE` and round-trips with its coordinates, operating
  point, unavailable reasons and resolution deltas.
- **Record**: the methodology states the stimulus, sweeps, windows and
  polarity; the result adds operating-point and compliance, per-VCTRL
  plateau/zero-offset-charge/slope, the midrail phase curve, an explicit
  unavailable-entries list and the resolution diagnostic. The manifest's
  `spec_rows`/`spec_rows_note` supply the (mechanism-only) row citation that
  `measurements/aggregate.py` discovers without any aggregator change.

### Batch-fleet route (`cp`, `measure`, `ac`, bare plumbing): `--executor batch` (issue #290)

The deck-list route carries four kinds of manifest: a `cp` block, a transient
`measure` block, an `ac` block, and a bare-analysis **plumbing** manifest
whose schematic carries its own analysis card and so has no analysis block at
all. Each ships every PVT point's patched netlist as one `decks[]` entry and
brings the unit's artifacts back beside it, so `runner.judge` and the
unchanged reducers read them exactly as for a local run.

`klt sim` corner requests own the deck's single `.control` block and cannot
`alter` a PULSE source, so a `cp` manifest cannot be a corner request. It
travels as a `klt sim` **deck-list request** (`decks[]`) instead, which runs a
caller-composed deck byte-for-byte on the Spot batch fleet. `sim/harness/cp_klt.py`
(`CpBatchBackend`, an `ExecutionBackend`) submits one request per PVT point:
one `decks[]` entry per **shard** of the point (issue #625, below), `deck` =
that shard's patched netlist, `inputs` = `sim/spiceinit` as `.spiceinit`,
`outputs` = the dumps that shard's control block writes
(`cpmeasure.waveform_names` over its coordinates). The returned dumps land in
the unit's own working directory and the returned streams become its log, so
`runner.judge` and the unchanged `cpmeasure` reducer read them exactly as for a
local run.

```
python3 sim/run_corners.py pfd-cp --executor batch      # explicit; the full 45-point grid, one job per point
KLT_SIM_BACKEND=batch python3 sim/run_corners.py pfd-cp # chosen automatically for cp
python3 sim/run_corners.py pfd-cp --executor batch --batch-transients-per-shard 3  # the default, explicit
python3 sim/run_corners.py pfd-cp --executor batch --corners tt --temps 27 --supply-tol 0 \
  --subset-reason "#625 nominal point" --supersedes 20261225-231501-edafc9b
```

The full-grid commands submit one fleet job per point and run them
sequentially. With the defaults each point is one job of 45 three-transient
shard decks bound at **3495 s** (issue #876: 142 s per transient, measured on
the fleet's `m6i.4xlarge`, job `klt-sim-67e127176813`), so the 45 points are at
most 45 x 3495 s, about 43.7 hours, of fleet job time if every job ran to its
bound (#250). A point's measured wall time is shorter and is not the bound:
1809 s on 2026-12-25 and 2442 s on 2026-12-26. The **historical** figures
predate that measurement and are kept only for the records that cite them:
the nominal point's 1809 s of job wall (27 five-transient shards on
`c7i.4xlarge`, about 90 s per transient) extrapolates to 22.6 hours for 45
points. That job was submitted under a 3450 s bound (72 s per transient, four
assumed workers). The 2550 s bound is what 90 s later gave for the same 27
shards at eight workers, and the separate 2026-12-26 job
`klt-sim-67e127176813` was killed at it.

- **Sharded `cp` points (issue #625)**: a whole `cp` point in one deck outruns
  the fleet's whole-job ceiling (`BATCH_MAX_JOB_SECONDS`, 3600 s on the
  default `sim` profile; a job the fleet kills there returns every unit
  `batch_job_timeout` and recovers nothing). The route therefore cuts a
  point's transients, in execution order, into contiguous shards of at most
  `--batch-transients-per-shard` (default `cp_klt.DEFAULT_TRANSIENTS_PER_SHARD`
  = 3; `pfd-cp`'s 135 transients are 45 shards), the operating point riding in
  the first. A manifest's finer-grid diagnostic re-runs are one more deck of
  their own, `<corner_id>-diag`, after the last transient shard and never in
  a deck with a main-grid transient (issue #870): `shard_plan` appends it
  only when the `cp` block declares a `diagnostic`, prices it at twice a
  transient per re-run (`shard_cost_s`), schedules it into the stated job
  bound and checks it against the per-deck timeout like any other deck, so
  `pfd-cp` (no diagnostic) keeps 45 shards and its 3495 s bound. Every shard is
  the point's own patched netlist with only its share of the `.control` block
  (`cpmeasure.build_cp_control_block(..., coordinates=...)`; the supply is read
  back from the deck through the manifest's `supply_pattern`, so the `alter`
  lines are byte-identical), and the shards travel in **one job** per point,
  where they can run concurrently. The CLI stages, judges, reduces and
  checkpoints one PVT point (result and job provenance) before submitting
  the next. The collection under `batch-cp/<corner_id>/out/` stays until
  the checkpoint is saved. On resume, a staged request for a pending point
  blocks a second submit. Recovery checks each shard's `unit.json` against
  the original deck and `.spiceinit` bytes and verifies every waveform hash
  before replacing derived files. The request and init must match exactly.
  Only checkout prefixes in xschem path comments may differ between the
  original and regenerated decks. If proof is missing or inconsistent,
  preserve the staging directory and reconcile the job with the fleet
  before retrying. See the [PFD-CP handoff](../pfd-cp/README.md#status-of-the-evidence-issue-250).
  `_ingest_cp_point` maps every shard back to its unit (dumps beside it under their own names,
  shard streams concatenated into its log, and per-shard outcomes checked
  individually by `runner.judge` so a missing completion marker, nonzero
  exit or timeout in any shard fails the point naming that shard ID).
  `cp.timeout_s` stays the whole-point local timeout (21600 s for
  `pfd-cp`); `cp.shard_timeout_s` (1800 s for `pfd-cp`, or `cp.timeout_s`
  capped at `cp_klt.DEFAULT_SHARD_TIMEOUT_S` when omitted) is the
  **per-shard-deck** budget on this route. Before staging, the harness checks
  each shard's estimated cost, including its operating point or diagnostic
  re-runs, against that timeout. An oversized shard prevents submission of
  the entire point even when the whole job fits the fleet ceiling.
- **What the fleet does with the shards (measured 2026-11-30, 2026-12-25 and
  2026-12-26)**: from `klt` 0.10.0 the deck-list runner gives a request the pool
  it asks for (job `klt-sim-9062aed27879`: asked for 8; its report says
  `max_workers: 8`; so did job `klt-sim-67e127176813` on 2026-12-26). On
  2026-11-30 the runner (image `klt` 0.9.0) ran
  every request with a **pool of 2** whatever `options.max_workers` said --
  asked for 8, ran 2 (job `klt-sim-b78c29874f2a`); asked for 1, ran 2
  (`klt-sim-dbbb3d157038`) -- at which pool the 27 shards of `pfd-cp`'s
  nominal point are about 85 min in one job, and three submitted runs (jobs
  `klt-sim-b0c296051f8d`, `klt-sim-8d3382295f4f`, `klt-sim-3be9f3d53e97`)
  were each killed at the 3600 s ceiling with 20 of 27 shards done and every
  unit `batch_job_timeout`. A 3.2 us / 5 ps transient costs about
  **142 s** with 8 one-thread shard decks in flight on the fleet's
  `m6i.4xlarge` (`cp_klt.FLEET_TRANSIENT_S`, issue #876: the 24
  five-transient shards that completed in job `klt-sim-67e127176813`,
  2026-12-26, took 706-719 s each) and 90 s on `c7i.4xlarge`
  (job `klt-sim-9062aed27879`, 2026-12-25: a five-transient shard 450 s, the
  first with the operating point 447 s), 72 s unpinned
  at a pool of 2 and 60 s as one deck alone. **The pool needs the pin:**
  unpinned, each `ngspice` starts an OpenMP team of its own, and eight of
  them on a 16-vCPU instance collapse -- job `klt-sim-b4bc2a9494a4`
  (`m6i.4xlarge`, 2026-12-25) ran eight shard decks for their whole 1800 s
  budgets with the first transient at 268 ns of 3.2 us, and was killed at
  its stated bound with nothing recovered. So for a `cp` point's shard decks
  the route ships the repo's `.spiceinit` with `set num_threads=1` appended
  (`cp_klt.shard_spiceinit`); the pin had cost 90 s against 72 s at the pool
  of 2 (job `klt-sim-f9dccabaf0ee`), which is why it was not shipped then,
  and it changes nothing for unsharded sets or the local path. What did
  **not** matter: `options.ngspice_init` (ignored by the 0.9.0 runner for a
  deck unit: a job declaring it ran with ngspice's defaults, no `hsa`, SPARSE
  not KLU, job `klt-sim-b78c29874f2a`; a unit-staged `.spiceinit` input is
  the init it honours, and is what this route ships).
- **A bound from the measured pool, refused by the harness when it does not
  fit**: the point's whole-job bound schedules its indivisible shard decks
  (at `cp_klt.FLEET_TRANSIENT_S` per transient) onto at most
  `min(--batch-in-job-workers, options.max_workers)` concurrent workers
  (default `cp_klt.MEASURED_IN_JOB_WORKERS` = 8, the pool the runner
  gives), then applies x1.25 plus 300 s to the scheduled makespan:
  **3495 s** for `pfd-cp`'s nominal point (45 shards over 8 workers: six
  waves), which fits the fleet's ceiling on the default `sim` profile
  (`executor.BATCH_IMAGE_PROFILE_CEILING_S["sim"]`, the one mapping of
  issue #639). The bound is not a wall time: it is what a job is killed at,
  and it is stated from the slower of the two instances the fleet's `sim`
  profile hands out (issue #876). At 142 s per transient, five or four
  transients per shard give a 3850 s bound (27 or 34 decks) and are refused;
  three and two give 3495 s. No assumed pool below 8 fits at any shard size,
  so `--batch-in-job-workers` below 8 is refused for `pfd-cp` as well (6
  assumed workers: 4560 s). Over that ceiling, and the
  route **refuses the point itself** -- `CpBatchError` naming the bound, the
  ceiling and both knobs, before any deck is written or anything is billed,
  never a local run: at the pool of 2 the 0.9.0 runner gave, the same point
  is bound at 12548 s. It does not lean on `klt` for this:
  an older client assessed the ceiling only on the corner path and launched
  a deck-list probe with a 6420 s bound under `enforce` (job
  `klt-sim-bed1d405999d`). The request still states the bound under
  `enforce` -- and the bound is also the job's kill time (`job.json`'s
  `timeout_seconds`, clamped to the ceiling). That is how the 2026-12-26
  grid job was lost: bound at 2550 s from the 90 s a `c7i.4xlarge` costs, it
  ran on an `m6i.4xlarge` at 142 s and was killed with 24 of 27 shards done
  (job `klt-sim-67e127176813`). The earlier figures are historical, kept for
  the records that cite them: the record of 2026-12-25 was run with
  `--batch-in-job-workers 4` and the then-current 72 s estimate (a 3450 s
  bound, refused today) and took 1809 s. The 2550 s bound is the later
  estimate for 27 five-transient shards at 90 s and eight workers. The
  request asks for `options.max_workers` = `min(shards,
  cp_klt.FLEET_PHYSICAL_CORES)` (8 being the physical-core count of the
  fleet's smallest `sim` instance). Passing an override above
  `options.max_workers` is capped at the pool the request actually asks
  for. The record's execution note carries the shard count, both knobs, the
  stated bound, the pool the job's report shows and the shard durations.
  Each checkpointed job also carries the cost used for its bound and the
  thread pin shipped with its decks, so a checkpoint written before the cost
  changed keeps the inputs it ran with. On resume, the note identifies jobs
  with different settings and omits details absent from older checkpoints.
- **Selection**: on a host that exports `KLT_SIM_BACKEND=batch`, a `cp` or an
  `ac` manifest with no `--executor`/`"executor"` key resolves to `batch`
  (`executor.resolve_name`): both are cheap decks, so the dispatch-host rule (a
  grid never runs locally there) applies to them without launching a job the
  whole-job ceiling will kill. A `measure` manifest and a bare plumbing
  manifest use the route only when asked for: a `measure` deck can outlast the
  ceiling (below), and "no analysis block" is not a positive identification of
  a deck the route knows how to carry, so a plumbing manifest is admitted only
  with a `schematic` (one the PVT runner can run). `--executor remote` is
  **refused** (retired, #425), and so is `--executor batch` for anything else
  (`{}`; the Fmax driver's `search` manifest, which owns its own route, #417).
  An explicit `--executor local` is still honoured (a single debug point).
- **No fallback, ever**: a submit failure, a capacity refusal (retried by waiting
  and resubmitting the same job, never by running locally), a `klt` or fleet
  runner that does not accept `decks[]` (`DecksUnsupported`), a point the
  harness refuses because its stated bound exceeds the fleet's ceiling, a
  request `klt` itself refuses before launch, a shard missing from the
  report, or a job-level `batch_*` diagnostic raises `CpBatchError`; the CLI
  prints the exact error, exits nonzero and writes no record. A unit that ran
  but returned a nonzero exit, timed out or lacked a declared output
  (`missing_outputs`) -- in any of its shards -- is a failed unit through the
  ordinary judge/reducer.
- **Deck difference**: this host's absolute PDK root is rewritten to `$PDK_ROOT`
  in the shipped deck (a deck-list request leaves `$VAR` targets to the
  executing host); the record states this and carries the job id, instance type,
  lifecycle, ngspice version and runner/client `klt` versions. The model library
  is the fleet image's, not the local pinned install.
- **Pool width and fleet profile**: `--jobs N` is the fleet job's worker-pool
  width (`options.max_workers`): N decks run at once on the job instance, as N
  units would locally, so keep N at or below the instance's physical cores
  (8 on the 16-vCPU rows). Under `simxlong` each point is a job of its own and
  the points are submitted one after another, so `--jobs` changes nothing
  there. A manifest's `"batch_image_profile"` key selects the
  fleet profile the job launches under -- `"simlong"` for the opt-in 7200 s
  whole-job ceiling instead of the default `sim`'s 3600 s, or `"simxlong"` for
  the opt-in 14400 s one (issue #629; `sim/pll-lock` and `sim/loop-ripple`)
  (`executor.batch_image_profile`; anything else is refused before a submit).
  Before submitting on either extended profile, the harness dry-runs the
  staged deck list with the selected `klt` and checks
  `job_ceiling.image_profile`. For the existing `simlong` route, clients such
  as `klt 0.10.0` omit the ceiling assessment. They must accept `simlong` and
  reject an otherwise identical dry run with an unknown profile name. The record's
  Execution bullet carries the profile the fleet reported, the pool width the
  fleet reported the job ran (`environment.max_workers`), the longest deck's
  duration and any `environment.remote.pool_diagnostic` the report carried.
  The width is stated as what ran, never as the request restated as fact: a
  report whose width differs from `--jobs` reads "N deck(s) requested at a
  time but the fleet ran M at a time", one with no `environment.max_workers`
  reads "requested ...; the pool width the fleet ran was not reported" (both
  land in the provenance as `job.observed_max_workers`, `None` when absent,
  beside the requested `job.max_workers`; issue #674). Its whole-job ceiling
  is the one the client `klt` reported in the job's
  `environment.remote.job_ceiling` (with the source it resolved it from) when
  the report carries one, else this repo's configured figure for the profile
  (`executor.BATCH_IMAGE_PROFILE_CEILING_S`, the one mapping the profile names
  are the keys of), labelled as such: a record must not state a configured
  belief as a reported fact (issue #639).
- **Transient `measure` campaigns (issue #365)**: `sim/pll-lock` and
  `sim/loop-ripple` take the same route with `--executor batch`, unsharded:
  the whole pending set is one `klt sim` request (one job, `--jobs` decks at
  a time) and each point's
  patched deck (manifest-owned `tran` window plus `wrdata` dumps) is one
  `decks[]` entry; `outputs` are `measure.waveform_names` (`<corner_id>-pointNNN.raw`),
  copied back beside the unit so the unchanged `measure` reducer and judge read
  them. Same failure policy (raise, no record, no local fallback). These
  manifests are **not** auto-routed on a `KLT_SIM_BACKEND=batch` host: pass
  `--executor batch` explicitly.
- **Thread pin of a multi-deck set (issue #859)**: when more than one of
  the set's decks would run at once (`--jobs` above 1 with at least two
  decks), the shipped `.spiceinit` is the repo's file with
  `set num_threads=1` appended (`cp_klt.deck_spiceinit`), the same pin a
  `cp` point's shard decks carry; a lone deck keeps the repo's file byte
  for byte. The fleet's runner image reported klt 0.10.0 on 2026-12-26,
  which pins nothing on its own (klayout-tools#9908 first shipped in
  0.10.8), and eight unpinned decks on a 16-vCPU instance collapsed (the
  `klt-sim-b4bc2a9494a4` measurement above), so a `--jobs 8` `measure` job
  must carry the pin in its bytes. The record's Execution bullet names the
  pin when one was shipped. Each checkpointed point retains its job ID
  and the setting shipped with that request. If a resume submits more decks,
  the record identifies which results came from each job. The 2026-11-30
  smoke run below submitted one deck. The [25 MHz campaign record](../pll-lock-25mhz/records/20261130-072528-4154748.md)
  from the same day reports 45 decks in one job at `--jobs 1`.
- **Fleet status of the `measure` route (2026-11-30)**: proven end to end.
  `sim/pll-lock-smoke/records/20261130-060721-b431652.md` (job
  `klt-sim-897f779e4753`, `c7i.4xlarge` spot, ngspice 47, one 50,001-sample
  `wrdata` dump, PASS): the fleet ran the warm-started 1 us `pll-lock` deck
  byte-for-byte, returned the dump, and the unchanged judge and reducer read
  it to the same lock time, frequency and duty a local run of the same deck
  gives -- the returned dump is byte-identical to the local run's. The smoke
  starts warm because from DR-005's discharged loop filter `CLK` is flat for
  the first ~20 us (see `sim/pll-lock-smoke/README.md`).
- **`ac` campaigns (issue #653)**: `sim/loop-ac` takes the same route. The
  harness already composes the whole deck (`acmeasure.build_ac_control_block`:
  one `alter` of the source's acmag + one `ac dec` + one `wrdata` per swept
  loop-gain point, ending in the block's own completion marker), so the deck
  ships as is and `outputs` are `acmeasure.waveform_names`
  (`<corner_id>-ac000..NNN.raw`), copied back beside the unit for the
  unchanged `acmeasure` reducer. An `ac` manifest **is** auto-routed on a
  `KLT_SIM_BACKEND=batch` host, like `cp`: its decks are cheap (seconds), so
  there is no ceiling to outlast. Same failure policy.
- **Bare-analysis plumbing campaigns (issue #653)**: a manifest with no
  `cp`/`measure`/`ac` block (`sim/pll`: the schematic carries its own
  `.tran 50p 200n` plus the `.print` that makes it run in batch mode) ships
  its patched netlist **unchanged** -- the harness injects no `.control` block
  -- and the `decks[]` entry declares **no output**. The unit is judged on the
  returned simulator log alone: the unchanged `runner.judge` requires ngspice's
  exit 0, no `Error:` line, and ngspice's **own** `Total analysis time` banner
  (`runner.COMPLETION_MARKER`) in the collected stdout+stderr. The harness never
  echoes that marker and no file's existence is ever completion evidence, so a
  run that exits 0 without finishing fails as `did not print 'Total analysis
  time' (run did not finish)`. That the fleet accepts an output-less deck is
  **measured, not assumed** -- route (a) of issue #653 shipped because the
  smoke selected it: `sim/pll-smoke/records/20261201-022811-5fe81cc.md` (job
  `klt-sim-14759c167d3f`, `c7i.4xlarge` spot, ngspice 47, unit 9.6 s, PASS).
  The request went out with `"outputs": []`, the fleet ran it
  (`exit_code` 0, `missing_outputs` `[]`), and the returned log carried the
  native banner, which is what `runner.judge` read (see `sim/pll-smoke/README.md`).
  Plumbing manifests are **not** auto-routed: pass `--executor batch`
  explicitly. There is no "refuse before submit" outcome and no local fallback
  for them.
- **Fleet status of the `ac` route (2026-12-01)**: proven end to end.
  `sim/loop-ac-smoke/records/20261201-022246-ef7ae8d.md` (job
  `klt-sim-d02e92cd68d4`, `c7i.4xlarge` spot, ngspice 47, longest deck 3.9 s,
  PASS): the fleet ran the harness-composed AC sweep set byte-for-byte, returned
  the four declared dumps, and the unchanged judge and reducer read the nominal
  point to the same crossover and phase margin a local run of the same deck
  gives (`sim/loop-ac/records/20260904-204534-3fcd920.md`, tt/27 degC:
  452.3 kHz / 56.0 deg, 219.4 kHz / 49.0 deg, 303.9 kHz / 53.7 deg,
  678.6 kHz / 53.8 deg).
- **Fleet status of the sharded `cp` route (2026-12-25)**: proven end to end on
  a whole point. `sim/pfd-cp/records/20261225-231501-edafc9b.md` (job `klt-sim-9062aed27879`, `c7i.4xlarge` spot,
  default `sim` profile, runner klt 0.10.0, ngspice 47; 27 pinned shard
  decks at the pool of 8 the report shows; the historical sizing, 72 s per
  transient over four assumed workers, bound 3450 s; 1809 s of job wall;
  12061 s of engine time; PASS): all 136 declared dumps of the
  `pfd-cp` nominal point came back, and the unchanged judge and reducer read
  them. A first run of the same request without the pin (job
  `klt-sim-b4bc2a9494a4`) was killed at its bound with no transient
  finished (above).
- **Tests**: `sim/tests/test_cp_klt.py` (`cp`, `ac` and bare decks: mocked
  `klt`, stdlib only), `sim/tests/test_measure_batch.py` (mocked `klt`, stdlib only).
- **Fleet status (2026-11-30)**: proven end to end. The fleet runner (image
  with `klt` 0.9.0) accepts `decks[]`, runs the caller-composed deck
  byte-for-byte, returns every declared dump, and the unchanged judge and
  reducer read them: `sim/pfd-cp-smoke/records/20261130-033845-43995c2.md`
  (job `klt-sim-b8458ac51413`, `c7i.4xlarge` spot, ngspice 47, 16 dumps, PASS),
  with the returned operating point equal to a local run's to the printed
  digits. Two earlier failures are closed: the runner's `klt` rejecting
  `decks[]` (2AMLogic/klayout-tools#3303, runner image rebuilt) and a deck
  carrying unevaluated xschem `expr()` geometry, which fails on the fleet as
  it does locally -- netlist through `klt netlist` with an xschem that
  evaluates `expr()` (2AMLogic/klayout-tools#3482, #4891).
- **Whole-job ceiling**: the fleet kills a job at `BATCH_MAX_JOB_SECONDS`
  (3600 s on the default `sim` profile, 7200 s on `simlong`, 14400 s on
  `simxlong`; 2am `infra/aws/batch-fleet.env`) and returns every unit `batch_job_timeout`,
  recovering nothing. The default ceiling check in `klt sim` allows an
  over-long deck to launch. Older clients can also omit the warning for a
  deck list. On the fleet a `cp` transient (3.2 us at
  5 ps) takes about 142 s at the pool the route asks for on an
  `m6i.4xlarge` (90 s on a `c7i.4xlarge`); a whole `cp`
  point is 135 of them, about 5.3 h in one engine -- over the ceiling
  as one deck -- and 1809 s as the 27 pinned shards of one job on a
  `c7i.4xlarge` (2026-12-25, historical), which fit
  it (issue #625; see "What the fleet does with the shards"). At 142 s the
  default 45 shards are bound at 3495 s (issue #876). The bound the
  route states is the job's kill time, so it still refuses a point whose
  bound does not fit. Size a one-deck `cp` to the ceiling, as
  `sim/pfd-cp-smoke/` does. A transient `measure` deck is bound
  the same way: on the fleet 1 us of the oscillating closed loop costs about
  83 s (`sim/pll-lock-smoke/`), so a `pll-lock` or `loop-ripple` point (100 us)
  is about 1.9 h in one engine and cannot be the one deck this route submits
  per PVT point under `sim` or `simlong`. Outside `simxlong` (next bullet) a
  `measure` set is one job: it cannot be sharded, so its wall time is
  `ceil(n_decks / w) x (longest deck)`, and that product -- not the
  per-deck `timeout_s` -- has to fit the profile's ceiling. `w` is the pool
  the fleet actually runs (`environment.max_workers`), not the `--jobs`
  requested: a request for eight has run on two (above). Budget a measured or
  conservative pool, and check before launching. Measured 2026-11-30 (job `klt-sim-5849d2befba1`, `m7i.4xlarge`
  spot, `simlong`, `--jobs 6`): six 50 us cold-start decks of the
  `pll-lock-mc` DUT at `tt`/125 degC under `reltol=1e-4` (the negative
  control's campaign, `sim/pll-lock-mc-negative-control/`) did **not** finish
  inside 7200 s and came back `batch_job_timeout`, nothing recovered. So the
  warm 1 us smoke's 83 s/µs does not extend to a cold start (it would have put
  a 50 µs draw near 70 minutes).
- **The four-hour route (`simxlong`, issue #629)**: `sim/pll-lock` and
  `sim/loop-ripple` set `"batch_image_profile": "simxlong"` (14400 s whole-job
  ceiling). Each PVT point stays one unsplit 100 us deck (operator ruling on
  #629: splitting the time axis and stitching is not authorized). The ceiling
  bounds the whole job and a job killed there recovers nothing, so **each
  point is a job of its own** (issue #897): one request, one deck, in
  `batch-cp/<corner-id>/` of the run's stage directory. Any selection works,
  the default 45 points included:

  ```sh
  python3 sim/run_corners.py pll-lock --executor batch
  python3 sim/run_corners.py pll-lock --executor batch --resume <record-id>
  ```

  The CLI stages, judges, reduces and checkpoints a point (its result and its
  job's provenance) before it submits the next. There is one record at the end,
  whose Execution bullet names the job that supplied each point. The points run
  one after another whatever `--jobs` says, so a grid is days of driver time:
  45 points at the one measured deck time below would be about 82 h.

  - **A job that returns no result stops the run.** A timeout at the ceiling
    (`batch_job_timeout`), like any other failure of the route, exits nonzero,
    gives that point no result and writes no record. The points already
    checkpointed stay. `--resume` with the same selection skips them and
    starts at the point that failed. (A deck that ran and misses its
    criterion is a result: it is recorded as FAIL and the run continues.)
  - **A resume never launches over a job that may be running.** What it does
    with a pending point that already has a `batch-cp/<corner-id>/`:

    | The staged attempt | On `--resume` |
    |---|---|
    | complete collection that was not checkpointed yet | verified and ingested, nothing submitted |
    | the fleet ended the job without a result, or refused to launch it | kept as `<corner-id>.attempt-N`, then submitted again |
    | anything else (driver died, `batch_poll_timeout`, cancelled, incomplete files) | refused, naming the job id to `--attach` |

    A cancelled job is not known to be over: two that the fleet cancelled ran on
    to a collectable result (`sim/pll-iq-25mhz/README.md`). Attach it. If the
    fleet shows the job and its instance over without a result, or the
    directory holds no job id and the fleet has no job for the point, rename the
    directory to `<corner-id>.attempt-N` and resume. An attempt staged in
    `batch-cp/` itself, as a single point was before #897, is moved to its
    `<corner-id>/` and treated the same way.
  - **Each point needs one job of its own.** The report and the receipt may not
    name different jobs, one of them must name a job, and that job may not have
    supplied another point. Otherwise the run stops before the checkpoint and
    keeps the files for reconciliation.
  - **Recover an outstanding job with `--resume <record-id> --attach <job-id>`.**
    Repeat the run's own corner selection. The harness finds the point whose
    staged receipt names that job, checks that this run would stage the same
    request and deck, and has klt collect the job. It checkpoints that one
    point and submits nothing. If points remain it says so and exits nonzero
    without a record: resume again without `--attach`. A job id that no
    pending point's receipt names is refused before klt is asked, unless
    only one point is pending. In that case klt's own comparison with the
    submitted files decides, which is how a single-point run attaches from a
    new record id.

  Further limits:
  - **The dispatch client must support `simxlong`.** A client that validates
    only `sim` and `simlong` rejects the new name. A client that ignores the
    selector can return `status: valid` and silently use the default profile.
    The harness stops before submission in both cases: `_confirm_image_profile`
    dry-runs the staged deck list and requires a valid `decks` plan whose
    `job_ceiling.image_profile` is the requested name. Client support landed
    upstream in klayout-tools PR 12630 (which closed klayout-tools#10889) and
    is in `klt 0.10.19.dev385+gcd702798191d`, the client that submitted the
    nominal point below. Its dry run of that deck returned `status: valid`,
    `job_ceiling.image_profile: simxlong`, `max_job_seconds: 14400`
    (`fleet_config`), `check: warn`: the request's serial bound (172,920 s:
    the deck's `timeout_s` plus klt's 120 s startup) exceeds the ceiling,
    which is a warning, not a refusal.
  - **Measured: the nominal point fits (2027-01-02, issue #897).** Run as
    this section prescribes, from `06190275` with the client above: the
    `tt`/27 degC/1.80 V point as one deck at `--jobs 1` (request sha256
    `94a425ec9d04298e`). The fleet refused the first launch for capacity
    (`batch_no_capacity`, `shared_vcpu_budget`: 1136 vCPU accounted against
    `BATCH_MAX_VCPU=1024`, after klt's own 600 s capacity wait), which the
    route's capacity retry absorbs: the resubmission launched as job
    `klt-sim-4dff3f358a46` (`m6i.4xlarge` spot, 16 vCPU / 8 physical cores,
    one deck) at 2027-01-02T14:04:43Z. Each resubmission stages a fresh job
    id, so the id that matters is the one in the receipt. The deck returned
    complete in **6578.4 s** (1 h 50 min), klt reporting the ceiling as
    14400 s (`max_job_seconds` from `fleet_config`): 7822 s to spare, 46 %
    of the ceiling used, 65.8 s/us averaged over the 100 us window. The
    unchanged judge and reducer read it to a lock at 29.33 us, 250.1 MHz,
    50.5 % duty and 0.402 % RMS period jitter over 17,675 cycles -- PASS
    -- in `sim/pll-lock/records/20270102-134925-0619027.md` (runner klt
    0.10.15, ngspice 47). Submit to record took 2 h 06 min, 13 min of it
    the capacity refusal and retry.
  - **The ceiling, measured against the one point.** This is one point of
    evidence, not a fit for the grid. The earlier 1.9 h
    figure extrapolated a warm 1 us smoke at 83 s/us; the cold start at
    `tt`/27 degC came in under it, at 65.8 s/us. The slow corners (`ss`, 125 degC) are unmeasured under
    this profile, and the 2026-11-30 `tt`/125 degC cold-start decks did not
    finish 50 us in 7200 s six at a time. A timeout is a recorded miss of
    the route, not a reason to split the axis; a longer ceiling needs an
    operator ruling.
  - **The manifests' `timeout_s` (172800 s) does not extend it.** It is the
    per-deck hang guard; the fleet kills the job at the profile's ceiling
    whatever the request states.
  - **Save the latest job ID.** A job can outlive its driver. While
    `_submit` waits for klt and captures its output, read the receipt in
    the run's stage directory (`job_id`, `launch_state`, `launched_at`).
    Save `job_id` outside that directory and update it after every capacity
    retry. Every point uses a `decks[]` request, which this client
    cannot look up by content. Run these commands from the stage directory
    to see `state` and, when available, `started_at` and `instance`. The
    default text output omits `started_at`.

    ```sh
    point=batch-cp/tt_27c_1.80v  # just batch-cp for a manifest without simxlong
    job_id=$(jq -er '.job_id' "$point/out/batch-receipt.json") &&
      klt sim "$point/request.json" --backend batch --job-status "$job_id" --format json
    ```

  - **Without the stage directory, attach from the submitting checkout's
    absolute path.** With `--resume` the harness attaches using the staged
    files themselves, so the checkout may have moved. An attach from a new
    record id, or for a manifest without `simxlong` (which restages
    `batch-cp/`, so save a copy first), rebuilds the deck instead.
    Use the same commit, corner selection, schematics, manifest and harness
    inputs. xschem embeds the absolute path in `** sch_path:` and
    `** sym_path:` comments, so moving the checkout changes the deck's
    SHA-256 and klt refuses it. If the worktree is gone, recreate it at the
    original path and commit.
    For `klt-sim-4dff3f358a46` that is
    `/home/ubuntu/GitHub/sky130-pll/.loom/worktrees/issue-897` at `06190275`:
    an offline staging of the point gives the submitted deck's SHA-256
    (`e5afa8bd13cc7186...`) with that path in the comments, and a different
    one with any other. The
    harness `--attach` has collected a `measure` job before
    (`sim/pll-iq-25mhz/README.md`, "How `sf` was collected") but has not yet
    been exercised on a `simxlong` job.
  - **Check the attach report even on success.** klt refuses the attach
    with `attach_request_mismatch` if it detects different deck IDs or
    different staged decks, inputs or include files. The comparison excludes
    PDK files resolved on the worker. When the upload alone cannot establish
    a match, klt can check the collected report and verified completion records.
    If evidence is still missing, a passing unit can carry the warning
    `attach_files_not_compared`. Check `units[].diagnostics` in the attach
    run's `batch-cp/report.json` (`batch-cp/<corner-id>/report.json` under
    `simxlong`) for that warning. If present, verify the
    local files against the original submission before using the result. Under
    `simxlong` the harness stops on it, without a result, when the attach staged
    the files itself: attach with `--resume` from the run that submitted the
    job, whose staged receipt ties the files to it.

  Size any other `measure` deck to its ceiling, as `sim/pll-lock-smoke/` does.

## Monte Carlo (`--mc`)

`sim/run_corners.py <slug> --mc` runs a **statistical variation** campaign
instead of a PVT sweep: many trials at one fixed (corner, temperature,
supply) point, each drawing a fresh random sample of sky130's device-level
process/mismatch variation, rather than many fixed named PVT points. Issue #20
stood up the *capability* generically; **what a given `--mc` record supports
depends entirely on whether its manifest also declares a `measure` block** —
see "Per-trial criterion" below and `sim/README.md`'s Monte Carlo section.

```sh
python3 sim/run_corners.py pdk-smoke --mc                  # manifest's monte_carlo config, writes a record
python3 sim/run_corners.py pdk-smoke --mc --no-write       # run, print pass/fail, write nothing
python3 sim/run_corners.py pdk-smoke --mc \
  --mc-trials 3 --subset-reason "fast selftest pass, not a design claim"
python3 sim/run_corners.py pll-lock-mc --mc -j 5           # a measuring campaign: row 9 period jitter per draw
```

### Sampling mechanism

sky130's own ngspice models already wire up Monte Carlo sampling via two
`.param` switches that gate `agauss()`/`gauss()` calls inside the shipped
device models (e.g. `sky130_fd_pr__res_generic_po`'s `tc1`/`tc2` slope params
in `libs.tech/ngspice/r+c.mrp1monte.spice`, and the same convention wired
into the BSIM4 device models):

- **`MC_PR_SWITCH`** — die-to-die / lot-to-lot *process* variation. Defined
  (default `0`) in every corner's `.lib` section, not tied to a particular
  corner name. One draw applies uniformly to every instance of a primitive in
  the netlist (correlated across instances).
- **`MC_MM_SWITCH`** — within-die device *mismatch*. The `<corner>_mm` `.lib`
  sections (`tt_mm`, `ss_mm`, `ff_mm`, ...) default this to `1`; the plain
  sections (`tt`, `ss`, `ff`, ...) default it to `0`. Each device instance
  gets its own independent draw.

`sim/harness/runner.patch_netlist_mc` selects the trial's `.lib` section
(`<corner>_mm` when mismatch sampling is enabled, else the plain corner),
overrides both `.param`s to the trial's `mismatch`/`process` settings, and
injects a per-trial `.options seed=<N>` card before `.end` — ngspice's global
RNG seed, which every `agauss()`/`gauss()` call in the included models reads
from. This was verified empirically against this repo's pinned sky130
install: a fixed seed reproduces the same device draw exactly; a different
seed draws differently. See `sim/harness/montecarlo.py`'s module docstring
for the verification detail and `sim/pdk-smoke/records/` for the first
harness self-test record produced this way.

### `monte_carlo` manifest block

```json
{
  "monte_carlo": {
    "claim": "one-sentence statement of what this MC campaign substantiates",
    "corner": "tt",
    "temp_c": 27,
    "supply_v": 1.8,
    "mismatch": true,
    "process": true,
    "trials": 10,
    "seed_base": 1
  }
}
```

- **`corner`** — the base process corner (must be a member of `sim/pdk.json`'s
  `process_corners`, same rule as PVT's `process_corners`). The `_mm` suffix
  is applied automatically when `mismatch` is on; do not include it here.
- **`temp_c`** / **`supply_v`** — the single fixed PVT point every trial in
  this campaign runs at (a Monte Carlo campaign resamples device variation at
  one point; it does not cross a PVT grid — run separate `--mc` invocations,
  or a future PVT × MC campaign type, if multiple PVT points each need their
  own trial set).
- **`mismatch`** / **`process`** — whether `MC_MM_SWITCH`/`MC_PR_SWITCH` are
  on for this campaign. At least one must be `true`: with both off, every
  trial is identical to a plain PVT point run N times, which is not a Monte
  Carlo campaign.
- **`trials`** — how many independent draws to run.
- **`seed_base`** — the first trial's ngspice RNG seed; trial *i*'s seed is
  `seed_base + i - 1`, so seeds are reproducible and sequential.
- **`claim`** — used instead of the manifest's top-level `claim` for `--mc`
  records, since an MC campaign's claim (what does this trial matrix
  substantiate) is typically distinct from its PVT sibling's.
- **`spec_rows`** / **`spec_rows_note`** — likewise override the top-level
  declaration for `--mc` records, for the same reason: a statistical
  campaign may bear on different `spec/target-spec.md` rows than its PVT
  sibling. Omit them and the top-level declaration applies unchanged.

`--mc-corner` / `--mc-trials` / `--mc-seed-base` / `--mc-temp` / `--mc-supply`
/ `--mc-mismatch` / `--no-mc-mismatch` / `--mc-process` / `--no-mc-process`
override the manifest's `monte_carlo` block the same way `--corners`/
`--temps`/`--supply-tol` override the PVT grid, and require `--subset-reason`
when combined with `--write` — see `sim/README.md`'s subset-justification
rule.

### Per-trial criterion

A Monte Carlo trial is judged by exactly the checks its own manifest earns,
which is the same rule a PVT point follows (`runner.run_point` vs.
`runner.run_mc_trial` — the measurement reduction, `_reduce_measurements`, is
shared verbatim between them):

- **A manifest with no `measure` block** (e.g. `sim/pdk-smoke`'s) gets the
  **plumbing** criterion only: ngspice must exit 0, print the harness's
  analysis-completion marker, and emit no `Error:` line. That proves the
  sampling mechanism runs to completion, seed by seed — it is not, by itself,
  a claim about any circuit quantity's statistical distribution landing
  inside a spec limit.
- **A manifest that also declares `measure`** (e.g. `sim/pll-lock-mc`'s) gets
  the plumbing criterion **plus** the manifest's own measurement gate.
  `runner.patch_netlist_mc` appends the same manifest-owned `.control` block
  `measure.build_control_block` writes for a PVT point *after* the trial's
  `MC_MM_SWITCH`/`MC_PR_SWITCH`/`seed`/`.temp` cards, so each trial runs the
  manifest's transient window against its own sampled device draw, dumps the
  same waveform, and is reduced by the same threshold-crossing extractor.
  A trial's `McTrialResult.measurements` then carries the same `Measurement`
  a PVT point's would (frequency, duty cycle, time-to-lock, period jitter),
  and a manifest-stated bound the draw misses — e.g. row 9's period-jitter
  bound under `measure.jitter.gate_on_bound` — fails that trial rather than
  being folded into a plumbing-only PASS.

`report.render_mc` follows the same split: a plumbing-only campaign renders
the `Trial | Seed | Verdict | Detail` table, while a measuring campaign
renders the per-trial measurement columns (`_render_mc_trials_table`, the
Monte Carlo twin of `_render_measured_points_table`, with an explicit
**Period jitter** column when the manifest declares `measure.jitter`) and
states the measurement criterion in the record's own methodology section.
