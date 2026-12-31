# Work Log

Merged PRs and closed issues from the Guide’s 30-day discovery window.

## Archives

- [2026-10](work_log/WORK_LOG_2026-10.md)
- [2026-09](work_log/WORK_LOG_2026-09.md)

## Entries

### 2026-12-30

- **PR #905**: Narrow the report facade’s private renderer imports
- **PR #904**: Remove the private KltBatchBackend artifact resolver alias
- **Issue #873** (closed): Retire unused private report renderer re-exports and their blanket compatibility test
- **Issue #867** (closed): Remove the private KltBatchBackend artifact resolver alias

### 2026-12-29

- **PR #882**: sim(vco-2x-iq-100mhz): grade DR-010 CLK/CLK90 at the 100 MHz stretch point: PASS 45/45
- **PR #902**: design: propose a fixed buf_4 chain to set the LOCK phase windows (DR-020)
- **PR #898**: sim: route pll-lock/loop-ripple measure points to the simxlong batch profile
- **PR #900**: sim: confirm internal LOCK calibration source MISS with batch records
- **Issue #858** (closed): DR-010 follow-up: grade CLK/CLK90 at the 100 MHz stretch point (200 MHz VCO)
- **Issue #899** (closed): design: choose what fixes absolute time for the LOCK calibration source (internal source misses the release floor)
- **Issue #629** (closed): sim: a whole pll-lock/loop-ripple PVT point (100 us) exceeds the batch fleet's whole-job ceiling; decide how a measure point is executed off-worker
- **Issue #844** (closed): design: generate and safely update the LOCK phase-window calibration on chip

### 2026-12-28

- **PR #895**: docs: reconcile Stage A Spot launches and screening coverage
- **Issue #584** (closed): Run the 500 MHz Stage A screening campaign on Spot and record measured job-hours

### 2026-12-27

- **PR #894**: fix(sim): retry a batch submit only when the final outcome is a capacity refusal (#892)
- **Issue #595** (closed): Recover the Stage A Spot ledger after the November 27 worker handoff
- **Issue #892** (closed): sim harness: a cancelled batch job after a capacity wait is retried as a capacity refusal, resubmitting a paid job
- **PR #891**: Complete the loaded closed-loop 50 MHz rows: sf 9/9, ss 1/9, both recovered from fleet jobs (#859)
- **PR #890**: docs(sim): record the sixth 50 MHz attempt: ss never admitted, sf finished but uncollected (#859)
- **PR #889**: sim(pll-iq-50mhz): record the loaded closed-loop 50 MHz ff row; ss and sf unrun after Spot reclamation (#859)
- **PR #887**: docs(sim): record the blocked 50 MHz batch attempt
- **PR #888**: sim(harness): drop the unreachable cp case from the unsharded outputs helper
- **PR #885**: sim(pll-iq): raise the per-deck timeout to 3400 s and record the 25 MHz ss/sf/fs and 50 MHz tt rows (#859)
- **PR #884**: sim(pll-iq-25mhz): record the loaded closed-loop 25 MHz tt row
- **Issue #859** (closed): DR-010 follow-up: check CLK/CLK90 closed-loop and with a real output load
- **Issue #886** (closed): Remove unreachable charge-pump output case from unsharded batch helper

### 2026-12-26

- **PR #883**: Pin one thread per deck for multi-deck batch sets; record #859's first attempt
- **PR #881**: sim(harness): state the cp job bound from 142 s per transient and default to 3 per shard
- **PR #879**: feat(pll): integrate and grade the loaded quadrature clock outputs
- **PR #880**: perf: filter campaign evidence during the staging walk
- **PR #877**: fix(sim): preserve PFD-CP batch results and hold the grid for reconciliation (Part of #250)
- **PR #872**: fix(sim): say why the fleet refused a batch launch and which job it staged
- **PR #875**: sim(power): shard the VCO per window group, 20 fleet jobs instead of 50 (#855)
- **PR #874**: sim(harness): run a cp point's diagnostic re-runs in an invocation of their own (#870)
- **PR #871**: sim(pfd-cp): resolution diagnostic under the one-thread pin; 45-point grid staged (part of #250)
- **Issue #876** (closed): sim(harness): state the cp job bound from the slower fleet instance (142 s/transient on m6i.4xlarge) and default to 3 transients per shard
- **Issue #878** (closed): Remove repeated directory scans from simulation evidence staging
- **Issue #869** (closed): harness: keep the fleet's refusal reason and staged job id when a batch launch is refused for capacity
- **Issue #870** (closed): sim(harness): run a cp point's diagnostic re-runs in an ngspice invocation of their own
- **Issue #625** (closed): sim: record the pfd-cp nominal point as one sharded fleet batch job
- **PR #866**: sim(pfd-cp): nominal point as one pinned sharded fleet job (#625)
- **PR #865**: fix(signoff): attest the clock buffer and grouped VCO testbenches

### 2026-12-25

- **PR #861**: feat(power): per-group VCO windows, not-oscillating class, clk_buf block (#855)
- **Issue #856** (closed): Record divider and per-block layout area for row 18 and the digital half of item 8
- **PR #863**: feat(layout): record drawn area for row 18 and cite item 8 digital (#856)
- **Issue #862** (closed): layout: keep one copy of block_port_map and _facing_margin (duplicated in pll_layout.py and hv_routing.py)
- **PR #864**: layout: keep one copy of block_port_map and facing_margin
- **Issue #332** (closed): Clock phase/output gaps for a DDR memory-controller consumer (90 deg or 2x, buffered CLK, band covers 25/50 MHz)
- **PR #860**: docs(spec): record DR-010 adoption, reconcile DR-009, re-attest item 10
- **PR #848**: feat: characterize a loaded on-chip LOCK calibration source

### 2026-12-24

- **Issue #830** (closed): Requirement from sky130-usb2-phy: 12 MHz ±0.25 % reference, 144 MHz and 30 MHz outputs from one VCO, jitter < 4.17 ns

### 2026-12-23

- **PR #839**: Bump Repo Skills 0.29.20 -> 0.29.29

### 2026-12-22

- **PR #851**: Measure and grade LOCK calibration waveforms
- **Issue #850** (closed): Extract LOCK calibration waveform reduction and regression tests
- **PR #849**: fix: record the split-temperature grouping in LOCK timing records
- **PR #841**: test(lockdet): record trkcal PVT grid evidence for the DR-017 gate
- **PR #840**: refactor(lockdet): share phase-window renderers and manifests
- **Issue #843** (closed): sim: report actual job grouping in split-temperature LOCK timing records
- **Issue #831** (closed): LOCK: characterize the DR-017 PVT-tracking phase window before standalone integration
- **Issue #838** (closed): Share phase-window generator rendering and measurement manifests
- **PR #836**: feat(lockdet): prototype reference-calibrated phase windows
- **PR #835**: docs(spec): add proposed DR-018 consumer clock scope record

### 2026-12-21

- **PR #833**: docs: reconcile signoff README LVS rationale with the routed match
- **Issue #832** (closed): signoff: reconcile item 4 README rationale with the routed LVS match
- **PR #829**: docs: refresh the roadmap to 2026-12-21
- **PR #827**: feat(sim): record 45-point per-block power campaign evidence
- **Issue #794** (closed): Localise the routed spot-check's GND|VDD merge so the klt route-vs-route gap can be filed generically
- **Issue #233** (closed): sim: no sky130 power measurement exists, so spec row 12 cannot be re-budgeted

### 2026-12-17

- **PR #825**: Bump Repo Skills 0.27.3 -> 0.29.20

### 2026-12-15

- **PR #824**: docs(spec): ratify DR-017 phase-window response, re-attest item 10
- **Issue #823** (closed): Decide the response to the DR-017 LOCK phase-window miss

### 2026-12-12

- **PR #818**: feat(sim): add post-layout PEX testbench and 45-corner PVT evidence for pll_top
- **PR #821**: docs(signoff): update item 11 rationale for routed whole-PLL ERC
- **PR #819**: feat(erc): verify whole-PLL supply connectivity on routed layout
- **PR #817**: fix: report top supply layers and clean LVS comparison details
- **Issue #820** (closed): Update the T1 signoff README for the routed whole-PLL ERC record
- **Issue #156** (closed): T1 item 11: verify whole-PLL supply connectivity on the routed layout
- **Issue #815** (closed): layout record renderer: derive supply layers on every path and disclose the LVS pin-set difference on a clean match
- **PR #814**: feat(layout): complete whole-PLL HV routing and record clean LVS match
- **Issue #18** (closed): Get the PLL netlist-vs-layout LVS-clean via klt (T1 item 4)

### 2026-12-11

- **PR #812**: feat(layout): promote divider terminals and route inter-block nets
- **PR #811**: docs(layout): record PLL layout evidence at klt 615fc69a
- **PR #810**: fix(layout): route the clock buffer ground from the loop filter
- **PR #809**: docs(layout): consolidate klt pin guidance
- **Issue #434** (closed): Collapse the layout klt pin narrative: 156 comment lines for 2 pins, with stale copies in layout/README.md and setup-venv.sh

### 2026-12-10

- **PR #808**: refactor(sim): drop unused mim_cap_ff helper from variant_generator
- **Issue #554** (closed): Remove the unused mim_cap_ff helper with the incorrect C1 example
- **Issue #636** (closed): sim(jitter-floor): measure the null-control floor at the 20 ps grid so the current pll-lock-mc record can be restated
- **PR #806**: feat: route the top level's lifted supply above the blocks; the routed spot-check is short-free (#18)
- **PR #804**: fix(layout): PLL flow no longer moves the held reports/LATEST
- **Issue #803** (closed): layout: the PLL flow re-writes reports/LATEST on every run, re-breaking the deliberate hold (#459)
- **PR #802**: layout: bump klt to the klayout-tools#9624 merge and re-measure routed LVS (#18)

### 2026-12-09

- **PR #801**: layout: bump klt to the klayout-tools#9622 merge and re-measure the routed spot-check (#18)
- **PR #800**: docs(layout): fix three stale cross-references in the PLL layout README
- **Issue #799** (closed): layout/pll/README.md: three stale/incomplete cross-references around the inter-block-direction subsection
- **PR #798**: docs(layout): measure inter-block legs with a stated port direction (#18)
- **PR #796**: docs(layout): localise the routed GND|VDD short to a route crossing block-owned metal (#18)
- **PR #793**: layout: bump klt to the klayout-tools#9607 merge and re-measure the routed spot-check (#18)
- **PR #792**: signoff: guard characterization summary counts against the report
- **PR #790**: layout: bump klt to the gen-compose port-fix commit and re-measure the divider (Part of #18)
- **PR #789**: layout(pll): measure ports_from_labels on the divider and record it as not adopted
- **Issue #791** (closed): signoff: characterization-report.json's summary prose is four re-pins behind the record counts it attests

### 2026-12-08

- **PR #788**: feat: resolve the PLL LVS reference, tie bodies, declare top wiring
- **PR #786**: sim: record divider Fmax boundaries for N=63 across the 45-point PVT matrix
- **Issue #244** (closed): sim: record divider Fmax boundaries across PVT for digital T1 characterization

### 2026-12-07

- **PR #784**: sim: record divider Fmax boundaries for N=64 across the 45-point PVT matrix
- **PR #781**: fix: record buffered-CLK campaigns and read batch trees from -o
- **PR #783**: fix(sim): discharged cold start for sim/pll; re-mint grid 45/45
- **PR #358**: layout: re-qualify layout evidence under open_pdks f6eeac7
- **PR #776**: perf: decode each packed Fmax corner waveform once per reduction pass
- **PR #777**: fix: cold-start pll-lock-25mhz (DR-005) and re-mint its 45-point grid
- **PR #778**: refactor(sim): retire the schema-1 checkpoint resume shim
- **PR #779**: perf(sim): stage each divider Fmax batch corner log once
- **PR #772**: refactor(measurements): read Supersedes through records_guard.supersedes_ids
- **Issue #232** (closed): design: CLK is the raw VCO node — add an output stage so rows 14/15 have a pin to measure
- **Issue #782** (closed): sim/pll: two PVT points fail on the same t=0 operating-point overflow that measure.ic resolved for sim/pll-lock-25mhz
- **Issue #298** (closed): Re-qualify cited layout reference records under open_pdks f6eeac7 (part of #295)
- **Issue #774** (closed): Decode each packed divider Fmax waveform once per corner
- **Issue #633** (closed): sim/pll-lock-25mhz: five PVT points abort with an ngspice 'out of range for ^' numeric blow-up on the first full-grid run
- **Issue #769** (closed): sim/harness: retire the schema-1 checkpoint resume shim; the PDK re-pin already refuses every checkpoint it covered
- **Issue #773** (closed): Stage each divider Fmax batch corner log once
- **Issue #766** (closed): Remove measurements/aggregate.py's private Supersedes parser: read the field with records_guard.supersedes_ids, the one definition
- **PR #771**: docs(sim): append buffered-CLK sizing note to negative-control README
- **PR #770**: feat(sim): make the divider-Fmax batch cache portable across hosts
- **PR #775**: chore: bump klayout-tools grader pin to 0.10.0 and re-attest
- **PR #763**: test(sim): prove the buffered-CLK batch route on the loaded CLK pin
- **PR #767**: refactor(sim): drop cp_klt's second copy of the fleet job ceiling
- **Issue #667** (closed): sim(pll-lock-mc-negative-control): re-read the C1-over-C2 sizing bracket against the buffered-CLK DUT
- **Issue #765** (closed): sim(harness): make the divider-Fmax batch cache portable by re-collecting jobs by id (N=63/N=64 cannot land in one step)
- **Issue #645** (closed): signoff: bump klayout-tools grader pin past 0.8.0 once klayout-tools#2771 ships in a release
- **Issue #761** (closed): Buffered-CLK campaigns: fleet-native request path and reducer
- **Issue #764** (closed): sim(harness): retire cp_klt.FLEET_JOB_CEILING_S, a second copy of the fleet ceiling #639 unified, read by a cp guard that ignores the request's image_profile

### 2026-12-05

- **PR #759**: docs(layout): measure the gen-compose layer-suggestion search on the PLL blocks

### 2026-12-03

- **PR #737**: chore: refresh vendored Repo Skills to v0.27.3, retiring /repo:remote
- **PR #756**: refactor: share simulation test helpers and simplify pushing analysis
- **Issue #736** (closed): Retire remaining /repo:remote (repo-remote.sh) references; replace with runbook steps
- **Issue #755** (closed): Remove dead leftovers in pushing.py and test_executor.py; dedupe fake_put and split-guard AST helpers

### 2026-12-02

- **PR #753**: test: split waveform and SPICE time tests by measurement layer
- **PR #751**: fix: cite the measured pre-fix DRC run in PLL records
- **PR #750**: Bump Repo Skills 0.26.1 -> 0.27.3
- **PR #749**: test: move manifest and stimulus tests into test_measure_spec.py
- **PR #746**: refactor: inline batch record notes and consolidate measurement imports
- **Issue #752** (closed): Split the 46 waveform-primitive tests out of test_measure.py into test_measure_waveform.py
- **Issue #610** (closed): Stop recomputing historical DRC violations from the current PLL layout
- **Issue #748** (closed): Group the 38 manifest and stimulus tests in a dedicated measurement suite
- **Issue #744** (closed): Remove dead post-#425 executor-note wrapper, redundant lazy imports in cp_klt.py, and unused sim/harness helpers
- **PR #743**: test: share jitter-floor fixtures across simulation tests
- **Issue #742** (closed): Deduplicate floor-record fixtures, synthetic MC dicts, and scratch-dir setup across sim/tests/test_jitter_floor.py and sim/tests/test_vco_clk_transition.py
- **PR #635**: feat(sim): shard a cp PVT point across the decks of one batch job and refuse it over the fleet's ceiling at the measured pool
- **Issue #259** (closed): design: characterize LOCK timing primitives and watchdog over PVT
- **PR #739**: refactor: dedupe signoff readme check stderr reports and test setup
- **PR #730**: refactor: read bracket_floor's own step through analysis_common.stated_cards
- **Issue #738** (closed): Deduplicate stderr reporting in signoff/readme-manifest-consistency.py and test-repo scaffolding in signoff/tests/test_readme_manifest_consistency.py
- **Issue #720** (closed): Remove private _ANALYSIS_IDENTITY_TRAN_RE in bracket_floor.py; reuse analysis_common.stated_cards

### 2026-12-01

- **PR #734**: refactor: share scan_summary and test tree helpers in measurements
- **PR #732**: refactor: drop dead remote-backend plumbing from fmax_cli.py
- **PR #731**: refactor: reuse harness format_hz in supply-pushing analysis instead of a private copy
- **PR #733**: refactor: share superseded_ids in analysis_common for both floor analyses
- **PR #725**: test: assert lockdet-timing index manifests carry sim/pdk.json's open_pdks pin
- **PR #723**: docs: record accepted superseding of pending main push CI runs
- **PR #722**: test: assert no gated CI check reads a housekeeping path
- **PR #717**: sim: regenerate lockdet-timing index manifests under the f6eeac7 pin
- **PR #714**: refactor: dedupe lockdet-timing generator helpers into harness/locktiming
- **Issue #729** (closed): Deduplicate scan_summary in measurements/aggregate.py and record-tree scaffolding in measurements/tests/test_aggregate.py
- **Issue #728** (closed): Remove dead post-#425 remote-backend plumbing in sim/harness/fmax_cli.py
- **Issue #724** (closed): Deduplicate _fmt_hz in sim/vco-supply-pushing/analysis/pushing.py via harness.measure_spec.format_hz
- **Issue #727** (closed): Share superseded_ids in sim/analysis_common.py; remove duplicate loop from jitter_floor.py and bracket_floor.py
- **Issue #726** (closed): lockdet-timing pin guard passes vacuously if a live index loses its pdk_pin key
- **Issue #721** (closed): CI: record the pull_request concurrency cancel on the first PR that receives a second push (#699 follow-up)
- **Issue #719** (closed): No automated guard that the lockdet-timing generators are a no-op (index pdk_pin can go stale again)
- **Issue #716** (closed): CI: guard the housekeeping gate's soundness invariant (no gated heavy check may read a housekeeping path)
- **Issue #715** (closed): CI: a merge burst can leave an intermediate main commit with no CI verdict (concurrency group added in #700)
- **Issue #713** (closed): lockdet-timing index manifests carry a stale pdk_pin after the f6eeac7 re-pin
- **Issue #710** (closed): Dedupe shared helpers between gen_watchdog.py and gen_phase_windows.py
- **Issue #699** (closed): CI: measure one housekeeping-only PR's checks duration with the #694 gate live
- **Issue #694** (closed): CI small items: lint 889 JSON files in one process, PR concurrency, housekeeping-only skips, nightly re-runs checks
- **PR #700**: ci: lint JSON in one process, cancel superseded PR runs, skip heavy checks on housekeeping-only PRs, drop the nightly checks run
- **PR #712**: docs: drop stale check:ci claim from _corners_dir docstring
- **Issue #709** (closed): sim/harness/cli.py:106 docstring names `check:ci` as a --no-write invoker, which it is not
- **PR #708**: test(sim): dedupe divider manifest tests, render mock and local imports in test_harness.py
- **Issue #707** (closed): Deduplicate divider manifest tests, report.render mocks, and 32 local imports in sim/tests/test_harness.py
- **PR #703**: ci: drop the duplicate sim/selftest.sh tail from check:ci and re-attest items 9/10
- **Issue #693** (closed): CI runs the same 1,064-test sim/tests suite four times per job (about 87% of the run)
- **PR #705**: docs: drop stale jitter_floor.py comparison from calibration.py
- **PR #702**: sim: read Supersedes lists in both floor analyses and validate power mint --supersedes
- **Issue #704** (closed): calibration.py's docstring cites jitter_floor.py as harness-free; it no longer is
- **Issue #696** (closed): sim: handle Supersedes lists in both floor analyses and validate power mint inputs
- **PR #698**: test: share one minimal-manifest helper in measurement parser tests
- **PR #697**: refactor(sim): dedupe stdlib imports and pass-through run_point stub
- **PR #691**: sim: let a record's Supersedes line name every record it replaces
- **PR #689**: fix(measurements): scope supersession to the experiment and read Supersedes like records_guard
- **PR #688**: docs(measurements, sim): state the one-record Supersedes rule the rollup follows and record the #210 audit legs' re-pin disposition
- **PR #685**: docs(design): move the divider-family citations to their f6eeac7 records
- **PR #684**: docs(design): clarify cold-start capture windows from the ten-voltage VCO sweep
- **PR #683**: docs(design): move the vco and vco-supply-pushing citations to their f6eeac7 records
- **PR #682**: sim: unpin "the current record" from schematic and analysis prose, widen the guard beyond tb.json
- **PR #678**: docs(design): move the loop-ac, pll and pfd-cp-resolution citations to their f6eeac7 records
- **Issue #695** (closed): Remove 54 repeated local stdlib imports and duplicate pass-through stubs in sim/tests/test_execution.py
- **Issue #692** (closed): Remove repeated clock and timing fields from measurement parser tests
- **Issue #690** (closed): measurements: aggregate.py cannot read the backticked-with-prose Supersedes form, so a superseded vco record stays current in report.md
- **Issue #687** (closed): measurements: the rollup's supersession resolver disagrees with the sim tree's own guard (keyed by bare id; defeated by trailing prose)
- **Issue #686** (closed): sim: a record's Supersedes line names one record, so a re-qualification that absorbs several records of one campaign leaves the absorbed ones current in the rollup
- **Issue #681** (closed): design: the cold-start capture window reads 0.201 V on the ten-point vco record (0.222 V on the six-point predecessor); DR-005 still cites the six-point figure
- **Issue #679** (closed): sim: two non-manifest files still pin "the current record <id>", outside #673's tb.json guard
- **Issue #677** (closed): Batch record says the pool width was "not reported" when the report carries environment.remote.concurrency
- **PR #675**: sim(pll, jitter-floor): unpin "the current record" from tb.json prose and guard against it
- **PR #676**: fix(sim): batch record states the pool width the fleet reported, not the request
- **PR #672**: sim(loop-ac, pll): mint the f6eeac7 records on the batch fleet and record loop-ac's identical figures and pll's standing FAIL
- **PR #671**: sim(lf-c1-jitter-sensitivity): mint the four f6eeac7 arm records on the batch fleet and record the held C1 bracket
- **PR #668**: test(sim): pin report_ac's linearized-model and evidence-meaning caveat bullets by text
- **PR #669**: sim(lf-c2-jitter-sensitivity): record the f6eeac7 correction as a dated note
- **Issue #673** (closed): sim/pll/testbench/tb.json's claim text pins a superseded record id, so every new record splices a stale sentence
- **Issue #674** (closed): Batch records state the requested deck concurrency as if observed, contradicted by the fleet's own pool_diagnostic
- **Issue #666** (closed): sim/tests: report_ac's two static evidentiary-caveat bullets are still unpinned
- **Issue #663** (closed): lf-c2-jitter-sensitivity: f6eeac7 re-qualification measures a ~5x larger C2 sensitivity than the superseded records (+41% vs +8% at 8.8x reduction)
- **PR #665**: test(sim): pin the AC record text of report_ac's three renderers
- **PR #664**: sim(lf-c2-jitter-sensitivity): mint the three f6eeac7 arm records on the batch fleet and record the larger C2 sensitivity
- **PR #661**: refactor: split sim/harness/report.py into three domain renderers
- **PR #660**: sim(harness): carry ac and bare-.tran manifests on the decks[] batch route and prove both on the fleet
- **PR #659**: sim(harness): report a Timestep-too-small abort as the FAIL cause, not the exit-time complaint
- **PR #657**: refactor: extract signoff guard heredoc into manifest_guards.py
- **PR #655**: sim(pfd-cp-resolution): mint the f6eeac7 record on the batch fleet and re-pin the item-8 rollup to it
- **Issue #662** (closed): sim/harness: report_ac.py's three renderers have no committed test
- **Issue #656** (closed): Split sim/harness/report.py (1,277 lines) into transient, AC, and charge-pump renderer modules
- **Issue #654** (closed): sim(harness): a failed unit's verdict quotes ngspice's exit-time 'incomplete or empty netlist' instead of the 'Timestep too small' abort that caused it
- **Issue #653** (closed): sim(harness): --executor batch refuses ac manifests and bare-.tran plumbing manifests; carry both on the decks[] route
- **Issue #652** (closed): Extract signoff/run-signoff.sh's 215-line Python guard heredoc and deduplicate signoff checks and tests
- **PR #651**: sim(divider): start the lock population at the RESETB release in all six divider manifests
- **PR #650**: sim: re-qualify divider-n63/n64 and integrator-floor under open_pdks f6eeac7 on the batch fleet
- **Issue #649** (closed): sim(harness): the lock detector accepted a pre-reset glitch edge as the lock instant (divider-n64 sf/27 C/1.98 V)

### 2026-11-30

- **PR #647**: docs(work-log): drop 86 foreign entries and fix 2 canonical forms
- **Issue #643** (closed): WORK_LOG.md: 55 historical entries have the wrong PR/Issue kind and number
- **PR #644**: sim(harness): split measure.py into spec, waveform and reduction modules
- **Issue #640** (closed): Split sim/harness/measure.py (1,915 lines) into spec/stimulus, waveform, and reduction modules
- **PR #641**: fix: prefer the reported job ceiling in a batch record's note
- **Issue #639** (closed): sim(harness): the fleet whole-job ceiling printed into a record is a hardcoded local table, not a reported fact
- **PR #638**: feat(sim): fleet deck jobs honour --jobs and pick a batch profile
- **PR #637**: sim(jitter-floor/pll-lock-mc): measure the null-control floor at the 20 ps grid and restate the current record against it
- **PR #634**: sim: re-qualify seven cited records under open_pdks f6eeac7 on the batch fleet
- **PR #632**: docs(sim): fix executor.py docstring claiming batch is cp-only
- **Issue #631** (closed): sim: executor.py's module docstring still says the batch backend is cp-only (stale since #366)
- **PR #628**: refactor: share spec_rows validation via scripts/spec_rows.py
- **Issue #627** (closed): Consolidate spec_rows validation and formatting across sim, layout, and measurements
- **PR #630**: sim: prove the measure decks[] batch route on the fleet with a one-point pll-lock smoke and record the deck's cost per microsecond
- **Issue #365** (closed): sim: extend --executor batch (klt decks[] route) to the pll-lock and loop-ripple transient campaigns
- **PR #626**: sim: prove the cp decks[] batch route on the fleet with a one-deck pfd-cp smoke and record the whole-job ceiling
- **Issue #290** (closed): sim: klt decks[] batch route for the PFD/charge-pump (cp) campaign, with one-point smoke
- **PR #624**: fix(sim): report a malformed --apply manifest as exit 2, not a traceback
- **Issue #623** (closed): make_vctrl_tables.py: a malformed --apply manifest tracebacks instead of the documented exit 2
- **PR #622**: refactor(sim): share parse_hz and swept-table parsing via analysis_common
- **Issue #621** (closed): Share swept-axis table and frequency-cell parsing across sim/*/analysis/ scripts via sim/analysis_common.py
- **PR #620**: fix: select pll_layout.py's klt via --klt, SKY130_PLL_KLT, then PATH
- **Issue #619** (closed): pll_layout.py --klt still defaults to "klt", bypassing the shared klt_command selection

### 2026-11-29

- **PR #618**: fix: honor --klt and SKY130_PLL_KLT in evidence puts and netlisting
- **Issue #617** (closed): Share klt binary resolution across evidence_store, netlisting and the layout/LOCK CLIs

### 2026-11-28

- **PR #615**: ci: install xschem in pdk-smoke from the sha256-pinned release asset
- **Issue #613** (closed): CI: install xschem from the checksum-pinned public release in pdk-smoke
- **Issue #616** (closed): Consider covering .github/xschem-pin.json and the vendored installer in T1 item 10's hygiene inventory
- **PR #525**: ci: build fleet-pinned xschem 3.4.7 instead of noble apt 3.4.4
- **Issue #523** (closed): xschem pin migration: migrate sky130-pll to the fleet 3.4.7

### 2026-11-27

- **Issue #593** (closed): Remove duplicate spot-check parser, JSON loader, and unchecked git call across layout/bin/render-pll-record.py and route_lever_tally.py
- **PR #601**: fix: propagate PLL record lookup errors and share shorted-node parsing
- **Issue #607** (closed): Simplify checkpoint lookup so a clone can resume a staged worktree run
- **PR #609**: fix: recover worktree checkpoints when resuming from a clone
- **Issue #606** (closed): Use the standard normal quantile in Monte Carlo sample sizing
- **PR #608**: refactor: use NormalDist for Monte Carlo sample sizing
- **PR #596**: docs: record the Stage A fleet ledger checkpoint and validated requests
- **Issue #602** (closed): Share klt waveform decoding so a truncated sample fails only its corner
- **PR #605**: fix: validate klt waveform row widths before reducing corners
- **Issue #603** (closed): Reuse sim/variant_generator.py in gen_tb.py and remove dead loop-filter reads in gen_c1_variant.py / gen_c2_variant.py
- **PR #604**: refactor(sim): share schematic drift checks across variant generators
- **Issue #594** (closed): Deduplicate markdown table parser, document emit loop, and dead PWL regex across sim/*/analysis/ scripts via sim/analysis_common.py
- **PR #600**: refactor: share analysis table parsing and report output
- **Issue #597** (closed): Consolidate Git exclusions and snapshot hashing in the simulation record header
- **PR #599**: refactor: derive git exclusions and netlist digest in the record header

### 2026-11-26

- **PR #590**: docs: record the Stage A Spot preflight and submission blockers
- **Issue #586** (closed): sim/vco-buffered no longer mirrors sim/vco's VCTRL sweep: six values against ten
- **PR #589**: docs(sim): tie the buffered VCO sweep to its six-value baseline
- **Issue #583** (closed): Add four VCTRL sweep values to the Stage A VCO bench
- **PR #587**: feat(sim): extend the VCO tuning sweep from six to ten VCTRL values

### 2026-11-24

- **Issue #575** (closed): layout: the supply plane and the cross-block fallback plane are both `metal3` — measure an exclusive supply plane
- **PR #580**: docs: record rejected exclusive-supply-plane routing trial

### 2026-11-23

- **Issue #563** (closed): Share the calibration cycle-count check across both jitter reports
- **PR #564**: fix: share the calibration cycle-count check across both jitter readers
- **Issue #548** (closed): layout: re-measure the routed PLL spot-check with the klt routing levers the generator never requests (second plane, per-net layers, interior channels)
- **PR #559**: feat: measure the klt routing levers the routed spot-check never requested (second plane, interior channels, per-net supply/fanout planes)

### 2026-11-22

- **Issue #570** (closed): Remove private git helper and dead local in sim/power/mint.py: share report.git_info and make_record_id
- **PR #571**: refactor(sim/power): mint provenance via harness.report git_info/make_record_id
- **Issue #568** (closed): Share batch-fleet klt resolution and preflight in sim/harness/klt_submit.py
- **PR #569**: refactor: share klt resolution and batch preflight in klt_submit
- **Issue #565** (closed): Remove netlist_with_xschem in sim/power/build.py: share runner.netlist_schematic
- **PR #566**: power: netlist build.py through runner.netlist_schematic, drop raw xschem copy
- **Issue #560** (closed): Compute charge-pump gate intervals once per waveform
- **PR #562**: sim: reuse one gate-interval classification per charge-pump point
- **Issue #557** (closed): Share the successful clock reduction in _measure_clock
- **PR #558**: refactor: consolidate the two successful clock paths in _measure_clock

### 2026-11-21

- **Issue #553** (closed): gitignore the daemon's account-ranking runtime files
- **PR #556**: chore: ignore loom-daemon account-ranking runtime file

### 2026-11-20

- **Issue #550** (closed): Use the CI manifest validator before installing stored evidence
- **PR #552**: sim: validate stored-evidence manifests with the CI checker's schema
- **Issue #549** (closed): Pass the prepared NgspiceUnit directly to the PVT and Monte Carlo executor
- **PR #555**: refactor: hand the prepared NgspiceUnit to _run_ngspice_and_judge
- **PR #546**: sim: record divider Fmax boundaries for N=25 across the 45-point PVT matrix
- **Issue #541** (closed): sim/harness: the batch resume cache key does not fingerprint the request, so a manifest/spec change silently reuses stale reports
- **PR #542**: fix: fingerprint the klt batch cache key with the body and request
- **Issue #540** (closed): Reject the meg suffix before the evidence parser treats it as milli
- **PR #544**: fix: reject meg-prefixed SPICE literals in evidence analysis

### 2026-11-19

- **PR #539**: sim: add --chunk-size to the Fmax batch route and fingerprint cache keys by group membership
- **PR #508**: sim: record divider Fmax boundaries for N=5 across the 45-point PVT matrix

### 2026-11-18

- **PR #534**: ci: install pinned klt in the pdk-smoke job
- **Issue #526** (closed): pdk-smoke CI job cannot pass: --record selftest runs with no $KLT_ARTIFACT_BROKER

### 2026-11-17

- **PR #532**: signoff: delete README pin-literal restatements; guard rejects full sha256: literals in prose
- **Issue #476** (closed): signoff: README item 8 quotes a stale pin literal, one re-pin behind the manifest
- **PR #531**: ci: drop 'labeled' from the pull_request trigger and re-attest item 10
- **Issue #487** (closed): ci: every Loom label write re-runs the full headless check suite, and races post-verdict.sh's exact-head CI gate
- **PR #529**: ci: run pdk-smoke selftest without --record (no artifact broker on CI)
- **PR #528**: records: add run-pdk-smoke to .github/labels.yml outside the Loom block
- **Issue #527** (closed): run-pdk-smoke label exists only on the forge; record it outside the Loom block in .github/labels.yml
- **PR #522**: docs(signoff): number the item-10 inventory edit as step 0 of the re-attestation chain
- **Issue #520** (closed): docs(signoff): the item 10 chain should number the inventory edit as its own step for a NEW decision record
- **PR #516**: sim/harness: refuse a PVT/MC/Fmax re-run with no --supersedes, as the lock-timing lane already does
- **Issue #503** (closed): sim/harness: PVT/Fmax record writer accepts a re-run with no --supersedes; the lock-timing lane already guards it
- **PR #519**: docs(signoff): document the item 10 re-attestation chain for decision-record edits
- **Issue #491** (closed): docs(signoff): adding a decision-record index row requires the item 10 re-attestation chain — undocumented
- **PR #517**: test: pin the lint drivers' non-git diagnostic, not just its exit code
- **Issue #504** (closed): Derived-list lint suites do not independently pin the non-git guard (empty-set guard masks its removal)

### 2026-11-16

- **PR #514**: test: convert the last two duck-typed PDK stand-ins to make_resolved_pdk
- **Issue #495** (closed): sim/tests: two duck-typed PDK stand-ins remain outside #472's scope
- **PR #513**: docs: link the executor-equivalence retirement note from its README and correct three stale inbound citations
- **Issue #462** (closed): sim/executor-equivalence/README.md still documents the retired --executor remote path as live
- **PR #512**: layout: drop stale repo-root comment and dead sys.path inserts from renderers
- **Issue #480** (closed): render-record.py's repo-root sys.path block outlived its reason: the comment names a module the file no longer imports
- **PR #510**: refactor(scripts): consolidate the three lint drivers onto one shared core
- **Issue #507** (closed): Consolidate three copy-pasted lint drivers (json/python/shell) into one shared core; vendored-prefix lists have already drifted
- **PR #505**: fix(signoff): report check 1's manifest-shape fault under its own header, name the marker in the mismatch remediation
- **PR #501**: test(sim): make targeted test-module runs independent of import order
- **PR #500**: fix: fail loudly when test:compile and lint discover nothing
- **PR #492**: docs(ROADMAP): re-point the stored-evidence hold at #459, reword the LOCK sentence, re-anchor the header
- **Issue #486** (closed): docs(ROADMAP): refresh the stale #304 hold and the LOCK-circuit wording, and re-anchor the header
- **Issue #482** (closed): test:compile passes vacuously on an empty git ls-files result (the loud-failure guard lint-shell-syntax.sh already has)
- **Issue #481** (closed): signoff check 1: failure output never names the historical-record marker, and reuses the README-mismatch header for a manifest-shape fault
- **Issue #463** (closed): sim/tests/test_executor.py RecursionErrors when run standalone: import-order-dependent store_files snapshot
- **PR #489**: fix: drop unused mim_cap_ff from two variant-generator imports
- **PR #449**: docs: state the repository is public and list every tracked top-level directory
- **PR #499**: sim: commit divider Fmax modulus-4 rerun superseding 20261114-191601-519a411
- **PR #498**: test: pin fmax_klt.BATCH_EXECUTOR as a known executor
- **PR #494**: fix: derive the PLL record's stdcell instance count from the plan
- **PR #493**: test: swap the last two SimpleNamespace PDK stand-ins for the shared ResolvedPdk fixture
- **PR #497**: fix(sim/tests): capture the real store_files before the fixture patch
- **Issue #473** (closed): Narrow two unused mim_cap_ff imports and their inert F401 suppressions
- **Issue #439** (closed): docs: README and CLAUDE.md still say this repository is private
- **Issue #472** (closed): sim/tests: two SimpleNamespace PDK stand-ins remain after the _StubPdk dedupe
- **Issue #502** (closed): test: measure whether cp_klt.BATCH_EXECUTOR needs the same EXECUTORS pin as fmax (premise unverified)
- **Issue #451** (closed): Derive the record's schematic-instance count from the plan, not a typed-in 29
- **Issue #488** (closed): Pin the fmax_klt.BATCH_EXECUTOR <-> executor.EXECUTORS coupling with a one-line test
- **Issue #485** (closed): test_executor.LocalExecutorUnchangedTests: RecursionError in _fake_store_files fixture (4 errors, pre-existing)
- **PR #490**: DR-017: phase-window band miss response (proposed)
- **PR #483**: sim: drop ExecutionBackend.stage()'s return value
- **PR #465**: sim: divider Fmax evidence record for modulus 4 (DR-003 PVT slice)
- **PR #484**: fix: render run_fmax's --executor choices without the duplicated batch entry
- **Issue #477** (closed): run_fmax.py --executor lists 'batch' twice in its argparse choices
- **Issue #461** (closed): Remove ExecutionBackend.stage()'s return value: a self-replacement seam only a fallback needed
- **Issue #438** (closed): design: propose a response to the measured LOCK phase-window miss (new proposed decision record)

### 2026-11-15

- **PR #479**: signoff: scope check 1's record regex and exempt historical citations by explicit marker
- **PR #437**: docs: roadmap as of 2026-11-13
- **PR #468**: test: dedupe the parallel DirtyFlagTests into scripts/tests/test_git_status.py
- **PR #466**: build: share the check:ci/check:all prefix as check:base; derive test:compile from git ls-files
- **PR #469**: sim: remove unwired helpers to_supplied and split_static_dynamic
- **PR #464**: test: dedupe seven duck-typed PDK stubs into one real-ResolvedPdk fixture
- **PR #460**: sim: drop the ExecutionBackend.requested fallback marker
- **Issue #458** (closed): Simplify signoff check 1: replace the 200-char prose sniff + unscoped record regex with an explicit historical marker
- **Issue #456** (closed): package.json: check:all silently skips three checks check:ci runs, and test:compile misses scripts/ (the two lists #446 scoped out)
- **Issue #454** (closed): Dedupe the seven PDK stub classes in sim/tests: four shapes for one 8-field frozen dataclass, three contradicting its as_env
- **Issue #448** (closed): Dedupe the two parallel DirtyFlagTests: scripts/git_status.py is tested twice through re-export shims, and layout's real git_provenance is untested
- **Issue #447** (closed): Remove two dead-on-arrival harness helpers kept alive only by their own tests (to_supplied, split_static_dynamic)
- **Issue #440** (closed): Remove ExecutionBackend.requested: a fallback marker left behind by #425
- **PR #470**: chore(sim): drop dead to_float helper and inert F401 noqa suppressions
- **PR #471**: refactor: read the record renderer's MOS multiset from extract JSON, not deck M cards
- **PR #452**: build: discover shell scripts for bash -n lint instead of enumerating them
- **Issue #475** (closed): test:compile's find directory list has the same drift as lint's old bash -n chain: scripts/*.py gets no py_compile
- **Issue #455** (closed): layout: render-pll-record.py still parses MOS devices from the written deck, the last card-prefix regex
- **Issue #453** (closed): Remove three dead Python symbols and the inert noqa suppressions hiding them
- **Issue #446** (closed): Replace package.json lint's hand-listed `bash -n` chain with a discovery loop (the list has already drifted)

### 2026-11-14

- **PR #467**: docs: surface the newest buffered-top layout record beside LATEST, with a freshness test
- **PR #444**: fix: derive the record's li1.space.1 count from the plan, not a literal
- **PR #416**: layout: count extracted resistors from klt JSON; mint passing buffered-top record
- **Issue #443** (closed): render-pll-record: the same li1.space.1 count is stated twice per record, once derived and once typed in
- **Issue #304** (closed): layout: draw clk_buf and re-mint the top-level layout record against the buffered top (split from #303)
- **PR #445**: refactor: collapse the six duplicated sim/ sha256 helpers onto one canonical pair
- **PR #442**: sim: keep divider Fmax batch jobs small, waiting and reclaim-tolerant
- **Issue #450** (closed): layout: layout/pll/reports/LATEST names a record its successor declares superseded
- **Issue #441** (closed): sim/harness: consolidate the four duplicated sha256 helpers (two share a name with different return types)
- **Issue #80** (closed): Champion: Merge-Risk Hold Digest

### 2026-11-13

- **PR #432**: refactor(sim): drop dead staging.promote() and correct the in-tree promotion docs
- **Issue #430** (closed): Remove dead staging.promote() and the docs that still describe in-tree promotion

### 2026-11-12

- **PR #428**: Bump Repo Skills 0.25.10 -> 0.26.1

### 2026-11-11

- **PR #427**: refactor(sim): retire the --executor remote path, keep local and batch
- **Issue #425** (closed): Remove --executor remote: never produced a record, superseded by batch

### 2026-11-10

- **PR #423**: feat(sim): I/Q divide-by-2 cell and 90-point PVT quadrature campaign
- **Issue #422** (closed): DR-010 evidence: PVT corners and a simulated I/Q divide-by-2 for the 2x VCO CLK/CLK90 path

### 2026-11-07

- **PR #421**: Bump Repo Skills 0.25.1 -> 0.25.10

### 2026-11-06

- **PR #418**: fmax: resolve --executor batch in fmax_cli, not the cp/measure resolver
- **PR #411**: design: complete wdb 45-point watchdog grid, watchdog PASS, combined handoff graded
- **Issue #276** (closed): design: measure independent watchdog and publish LOCK timing handoff
- **PR #415**: fix: skip pinned boilerplate bytes when staging run evidence
- **PR #412**: layout: derive PLL record block count from plan and mint buffered-top record
- **Issue #417** (closed): run_fmax.py --executor batch: stop executor.resolve_name refusing the fmax manifest
- **Issue #414** (closed): layout: PLL evidence store must skip files whose bytes are already committed (PR #412 manifest fails check_artifact_manifests)

### 2026-11-04

- **PR #407**: sim: buffered-top nominal-point records for 1 MHz and 25 MHz references
- **Issue #303** (closed): sim: paired buffered-CLK closed-loop runs and layout/LVS for clk_buffer (follow-up to #232)
- **PR #405**: feat(signoff): attest T1 items 1, 9 and 10 with klt and re-attest in --check
- **Issue #329** (closed): Declare the partition boundary and cite T1 items 1, 9 and 10 with artifact-anchored evidence

### 2026-11-03

- **PR #402**: harness: skip boilerplate .spiceinit when staging stored evidence
- **Issue #400** (closed): Stored-evidence manifest check rejects boilerplate .spiceinit whose bytes match committed copies (blocks PR #398)

### 2026-11-02

- **PR #398**: sim: record 2x-VCO oscillation and duty at 50/100/200/400 MHz (tt/27C/1.8V, batch fleet)
- **Issue #387** (closed): Single-corner 2x VCO duty and CLK-CLK90 offset measurement for DR-010 (tt/27C/1.8V, batch, cap $20)

### 2026-11-01

- **PR #395**: refactor(sim): remove unused batch_spec helper from cp_klt
- **Issue #394** (closed): Remove unused cp_klt.batch_spec helper
- **PR #392**: Bump Repo Skills 0.24.7 -> 0.25.1

