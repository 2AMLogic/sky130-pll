# Work Log Archive — 2026-10

Sections moved byte-for-byte from [WORK_LOG.md](../WORK_LOG.md) by `loom-daemon work-docs archive`.

### 2026-10-30

- **PR #390**: sim: add single-corner 2x-VCO duty testbench; fleet run blocked by model-library load

### 2026-10-29

- **Issue #154** (closed): README: embed the fleet burndown chart (one line)

### 2026-10-27

- **PR #383**: chore: bump klayout-tools pin to 0.8.0 and re-render tier report
- **Issue #382** (closed): Bump klayout-tools pin 0.6.0, 0.7.0 → 0.8.0

### 2026-10-23

- **PR #377**: feat: route LOCK timing group bytes through the artifact store
- **PR #376**: feat: store PLL layout flow outputs in the artifact store
- **Issue #373** (closed): Route run_locktiming.py evidence bytes through the artifact store
- **Issue #371** (closed): Route layout flow reports through the artifact store (manifest in git, bytes via klt artifact)
- **PR #372**: feat: store run evidence bytes in the artifact store, commit manifest and record
- **Issue #370** (closed): Adopt the common artifact store for sim evidence (manifests in git, bytes via klt artifact)

### 2026-10-22

- **PR #366**: feat(sim): route transient measure campaigns through the batch decks[] executor

### 2026-10-21

- **PR #362**: Bump Repo Skills 0.24.3 -> 0.24.7
- **Issue #103** (closed): Re-run full sim/pll-lock 45-point PVT grid against widened harness defaults (depends on #102)

### 2026-10-20

- **PR #345**: sim: add behavioral study of the I/Q /2 quadrature output and correct proposal
- **Issue #344** (closed): Test proposed quadrature clock timing with a bounded behavioral model (#332 / DR-010)
- **PR #299**: build: re-pin open_pdks to f6eeac7 and resolve the PDK via ciel with a SOURCES revision check
- **Issue #296** (closed): Re-pin open_pdks to f6eeac7 and move PDK install/search to ciel 2.6.1 (part of #295)
- **PR #353**: feat: add N=20 divider bench and mandatory-probe Stage A Fmax configuration
- **Issue #352** (closed): Prepare divide-by-20 bench and explicit 500 MHz screening probe for #333; no campaign execution
- **PR #351**: docs: add 0.95 V VCTRL point to proposed Stage A VCO matrix
- **PR #350**: refactor: remove dead locals and unused imports in power generators and tests
- **Issue #349** (closed): Remove dead locals and unused imports flagged by ruff F401/F841 (sim/power, signoff, sim/tests)
- **Issue #347** (closed): docs: Stage A request's added VCTRL points miss the 500 MHz crossing at 19 of 45 PVT points
- **PR #346**: docs: propose Stage A campaign request for 500 MHz screening

### 2026-10-19

- **PR #342**: docs: add DR-011 proposed bounded feasibility plan for a 500 MHz output
- **PR #341**: docs: propose quarter-cycle phase vs multiplied-clock output (DR-010)
- **Issue #339** (closed): Propose a phase-shifted or multiplied-clock output interface for v1 (follow-on to #332)

### 2026-10-17

- **PR #335**: docs(spec): add DR-009 recording phase-output scope and consumer clock-gap dispositions
- **PR #330**: feat(signoff): declare partition boundary and inventory items 1, 9, 10
- **PR #328**: refactor: share test module loader, table-row and sha256 helpers
- **Issue #326** (closed): Consolidate the importlib path-loader copied across 13 test files
- **PR #325**: refactor: share injected_from_pwl and parse_floor_records via analysis_common
- **Issue #324** (closed): Share injected_from_pwl and parse_floor_records via sim/analysis_common (residual duplicates)
- **PR #322**: refactor: share parse_floor_record via sim/analysis_common
- **Issue #321** (closed): Consolidate triplicated parse_floor_record into sim/analysis_common.py
- **PR #318**: refactor(sim): share SPICE-literal and floor-netlist parsing across analysis scripts
- **Issue #316** (closed): Consolidate duplicated SPICE-literal and floor-record parsing left in sim analysis scripts
- **PR #315**: refactor(sim): share klt batch capacity-retry submit across runners
- **PR #313**: refactor(sim): share record-table helpers across analysis scripts
- **Issue #314** (closed): Consolidate triplicated klt-sim capacity-retry submit loop (fmax_klt / cp_klt / locktiming_cli)
- **Issue #312** (closed): Consolidate helpers copy-pasted across the sim/*/analysis scripts

### 2026-10-16

- **PR #306**: Bump Repo Skills 0.24.1 -> 0.24.3

### 2026-10-15

- **PR #302**: design: add provisional buffered CLK output stage and 1 pF load contract (DR-008)
- **PR #301**: sim: shard the power campaign to fit the batch fleet job ceiling
- **PR #292**: sim: add klt sim decks[] batch route for the pfd-cp campaign
- **PR #289**: Bump Repo Skills 0.19.5 -> 0.24.1
- **PR #288**: loom: unpin verdict-staleness-guard.sh (2am#4345 Q7)

### 2026-10-14

- **PR #286**: lockdet: resumable append-only grid runner; partial wdb grid (#276)

### 2026-10-13

- **PR #285**: design: wdb watchdog nominal, split-temp runner and incomplete-grid evidence (#276)
- **PR #284**: design: watchdog primitive, controls and partial timing handoff (#276)
### 2026-10-12

- **PR #281**: sim: full PVT grids for LOCK phase-window delay chains (measured miss)
- **Issue #275** (closed): design: measure acquisition and release delay-chain PVT envelopes
- **PR #280**: design: phase-window delay-chain candidates and PVT evidence (#275)
- **PR #279**: sim: add fixed-stimulus batch runner for LOCK timing primitives
- **Issue #274** (closed): sim: add fixed-stimulus batch runner for LOCK timing primitives
- **PR #277**: sim: define LOCK timing measurement schema and reducer
- **Issue #273** (closed): sim: define LOCK timing measurement schema and reducer

### 2026-10-11

- **PR #270**: docs(sim/pfd-cp): full-grid campaign still blocked on batch route (Part of #250)
- **PR #268**: sim: pfd-cp campaign testbench/manifest and nominal resolution record (Part of #250)

### 2026-10-10

- **PR #266**: sim: wire charge-pump analysis through PVT execution and records
- **Issue #249** (closed): sim: wire charge-pump analysis through PVT execution and records
- **PR #263**: sim: implement signed charge-pump analysis and synthetic reducers
- **Issue #248** (closed): sim: implement signed charge-pump analysis and synthetic reducers
- **Issue #246** (closed): sim: run and commit the divider Fmax full-grid record (follow-up to #244)

### 2026-10-09

- **PR #257**: sim: klt batch route for the divider Fmax campaign with capacity retry (part of #244)
- **PR #256**: Add opt-in headless audit bootstrap wrapper
- **Issue #253** (closed): Auditor Capability Request: Python 3 unavailable for headless repository checks
- **PR #254**: spec: propose the provisional LOCK detector contract with an executable reference (#237)
- **Issue #237** (closed): Specify and test the provisional LOCK detector contract before hardware integration
- **PR #252**: docs: refresh stale status prose in design/ and sim/ READMEs
- **Issue #230** (closed): Refresh stale status statements in design/README.md and sim/README.md
- **PR #245**: sim: divider Fmax characterization campaign (part of #244)
- **PR #243**: verification: inert guard reproduction for /tmp mktemp templates (part of #239)
- **PR #241**: design: regenerate stale top snapshot and guard hierarchical consistency
- **Issue #240** (closed): design: regenerate the stale top-level loop-filter snapshot and guard hierarchical consistency
- **PR #238**: sim: supply-current/power campaign harness (part of #233)

### 2026-10-08

- **PR #234**: signoff: bump grader to klayout-tools 0.7.0 and narrow guard 3 (#200)
- **Issue #200** (closed): signoff: klayout-tools#2467 has landed — bump the grader pin and decide what guard 3 becomes
- **PR #229**: README: dated, pointer-based status summary (fix stale claims)
- **PR #226**: signoff: cite the characterization report for T1 item 8 (analog partition)
- **Issue #227** (closed): README status section is stale: claims no PLL sim or layout evidence
- **Issue #224** (closed): T1 item 8: decide and record the characterization-report citation now that #22 has closed

### 2026-10-07

- **PR #222**: ci: run on GitHub-hosted runners; the shared self-hosted runner is retired

### 2026-10-04

- **PR #221**: Consolidate duplicated C1/C2 variant generator mechanics
- **Issue #220** (closed): Consolidate duplicated C1/C2 variant generator mechanics

### 2026-10-02

- **Issue #195** (closed): sim(pll-lock-mc): T1 item 6's negative control needs a degraded *design* variant, which this repo has none of

### 2026-10-01

- **Issue #173** (closed): Sweep host cannot load ngspice/xschem: Homebrew dylibs fail code-signature validation (mig callout failed)
- **Issue #172** (closed): CI runs stuck in queued status for 3.5+ hours (self-hosted runner likely offline)

