# signoff/ — this block's gap to T1, graded rather than hand-read

`signoff/tier-report.json` is **this block's T1 verdict of record**. It is
machine-rendered by `klt signoff --manifest` from `signoff/block-manifest.json`
and re-checked in CI. Nothing in this repository hand-maintains a parallel
met/unmet checklist; if a sentence anywhere claims this block does or does not
clear a T1 item, the report is what settles it.

Today the verdict is **10 of 22 T1 rows met** — items 1 (design sources), 3
(DRC clean), 9 (testbenches shipped) and 10 (repo hygiene), once per
partition, and item 8 (characterization report), once per partition — and `tier: null`. Every other row is `unmet` with `reason:
"no_evidence"`. That is the correct, expected result for a block at this
repo's stated maturity (see the root `README.md`'s status section), and an
almost-entirely-`unmet` report is an honest machine-readable statement of the
gap. It is worth more than a prose checklist nobody re-reads, and it is the
reason this directory exists before the evidence does rather than after.

## Files

| File | What it is |
| --- | --- |
| `block-manifest.json` | The block manifest: this block's `block` name, its `kind`, and the evidence envelope cited per T1 item. Hand-edited. |
| `evidence/characterization-report.json` | The `"kind": "generic"` envelope item 8 cites over `measurements/report.md`, with that report's SHA-256 pinned. Hand-edited, like the manifest; its `summary` states what the citation does **not** assert (see "Item 8" below). |
| `tier-report.json` | `klt signoff --manifest … --format json` output. **Generated — do not edit.** Re-render with `bash signoff/run-signoff.sh`. |
| `run-signoff.sh` | Renders the report (`bash signoff/run-signoff.sh`) or verifies the committed one (`--check`, which is what CI runs), after three guards `klt signoff` does not apply itself (see "Three guards this repo adds"). |
| `manifest_guards.py` | The body of those three guards, which `run-signoff.sh` invokes before `klt signoff --manifest`; the header comment of `run-signoff.sh` says what each checks and why. A stdlib-only module (not a heredoc) so `npm run test:compile` byte-compiles it, `signoff/tests/` drives it in-process, and `readme-manifest-consistency.py` shares its manifest-evidence and generic-envelope path parsing. Needs no `klt`. |
| `readme-manifest-consistency.py` | Checks this README and `docs/t1-gap.md` against the manifest and the rendered report: item 3's record IDs, every "N of M T1 rows met" phrase, the block kind, that item 8's envelope summary names every row its report records as FAIL or without evidence, and that this README restates no full 64-hex `sha256:` pin literal — the manifest and the cited envelopes are the authoritative holders of pin values, and hand-restated copies have gone stale on re-pin (see "Item 3"/"Item 8"). Needs no `klt`; runs in `npm run check:ci`. |
| `item6_preconditions.py` | Re-derives, from the repo's own artifacts, which of T1 item 6's preconditions are still outstanding — the facts case **4b** below used to carry only in prose. Needs no `klt`, no PDK and no network; `--check` runs in `npm run check:ci`. |
| `item6-preconditions.md` | That derivation. **Generated — do not edit.** Re-render with `python3 signoff/item6_preconditions.py --write`. Row 3 also states whether the control's `detected` verdict is *reachable* over the cited campaign at all, and rows 3 and 5 both name what it would cost to satisfy them together — see `sim/pll-lock-mc/analysis/negative-control/reachability.md`, which measures and derives both. |

## Reproducing

```sh
pip install 'klayout-tools==0.10.0'
bash signoff/run-signoff.sh --check    # verify the committed report
bash signoff/run-signoff.sh            # re-render it after changing the manifest

# item 6's outstanding preconditions -- no klt, no PDK, no network
python3 signoff/item6_preconditions.py --check    # verify (also run by check:ci)
python3 signoff/item6_preconditions.py --write    # re-derive
```

No PDK, no KLayout binary, and no layout input are needed: the grader only
reads committed JSON plus its own bundled checklist. The CI `checks` job runs
`--check` on every push and pull request. That is what stops this verdict from
rotting — see "Negative controls" below for the eight ways it is demonstrated to
fail rather than rot.

The pins here remain deliberately **independent**: the **grader** is `klt`
0.10.0 -- `KLT_PIN` in `run-signoff.sh`, which CI's `checks` job reads and
installs and which `scripts/audit-headless.sh` keeps equal to its own
`KLT_VERSION` -- and the DRC envelope it grades is
produced by whatever `layout/requirements.txt` pins, which moves on the layout
flow's own schedule. The sim harness's `pdk-smoke` job and the layout flow keep
their own 0.8.0 literals on purpose; each pin governs one thing. They coincided at 0.6.0 as of issue #157 and diverged when the grader
moved to 0.7.0 (issue #200) — a coincidence of timing, never a coupling, and neither pin may be bumped on
the assumption the other moved with it. Both versions are recorded in the
report — the grader's as `build`, the envelope's inside the citation's own
provenance — so the two pins never have to be inferred.

Note also that item 3's `input_verified` is committed as `true` since the
grader moved to 0.10.0 (issue #645). Up to 0.8.0 it was `null` in every grading
context except the exact worktree that produced the envelope: the layout
flow's envelopes record a host-specific absolute path, and the grader resolved
a path against the evidence file's own directory only when it was relative, so
it correctly declined to claim it had re-hashed the artifact. 0.10.0 ships
[klayout-tools#2771](https://github.com/2AMLogic/klayout-tools/pull/2771)
(closing #2340): the grader now also tries the basename beside the envelope --
the resolution guard 1 below always made -- and re-hashes `pll_top.gds` for
real. For item 8 it was `null` by construction at the 0.6.0 pin (`klt` 0.6.0 never
re-hashed a `generic` envelope's input) and is `true` since the grader moved to
0.7.0 (issue #200), which verifies the repo-relative path an envelope names in
`provenance.input.path` — the opt-in field
[klayout-tools#2403](https://github.com/2AMLogic/klayout-tools/issues/2403)
added. Guard 1 below still re-hashes both -- item 3's by basename beside the
envelope, item 8's at that repo-relative path -- as defence in depth, and
because the guard fails where the grader only discloses.

## Block kind: `mixed-signal`, and the partition boundary

`kind: "mixed-signal"`, confirmed against this block rather than assumed: the
loop contains both a transistor-level analog signal path and a logic block
built entirely from PDK standard cells. The checklist requires a mixed-signal
claim to state its partition boundary explicitly, so a reviewer can tell which
evidence covers which silicon. The boundary is exactly the standard-cell
boundary, and it is machine-visible in the netlists (`grep -l sky130_fd_sc_hd
design/*/netlist/*.spice` returns the divider and the top-level integration
netlist that instantiates it, and no other block):

- **Digital partition** — the programmable integer-N feedback divider,
  `design/divider/divider_intN.sch` (netlist
  `design/divider/netlist/divider_intN.spice`), whose every gate is an
  instance of a `sky130_fd_sc_hd` standard cell.
- **Analog partition** — everything else: the ring-oscillator VCO
  (`design/vco/vco_ring5.sch`), the tri-state PFD and charge pump
  (`design/pfd-cp/pfd_cp.sch`, which draws its own logic at transistor level
  rather than from the cell library), and the passive loop filter
  (`design/loop-filter/loop_filter.sch`).

The digital partition is **not an RTL flow**: there is no RTL source, no
synthesis step, and no place-and-route — the divider is hand-captured as an
xschem schematic that instantiates library cells, and its layout is those
cells abutted in one row by `layout/bin/pll_layout.py`. The checklist's
"full-custom digital sub-case" is written for the case where no compatible
open standard-cell library exists; here one does exist and is used, and only
the RTL/synthesis/P&R half is absent. The consequence for grading is the same
either way — items 1, 2, 5 and 11 for this partition will be satisfied by the
Analog column's artifacts (schematic + netlist, drawn GDS, SPICE PVT sweeps),
not by `klt sta`/`klt functional-verification`/`klt place-and-route` outputs
this repo has no flow to produce — but the *reason* differs from the sub-case
as written, so it is stated here rather than borrowed.

## Items 1, 9, 10: tool-attested inventories

Items 1, 9 and 10 are cited from envelopes produced by `klt signoff --attest
{1,9,10} --inventory <file>` (klt 0.10.0, the pin). Nothing here hand-writes an
envelope or a hash; each envelope's `status` is derived from the checks klt ran.

- `signoff/inventory/` -- one `schema_version: 1` inventory per attested row
  (`item1-analog`, `item1-digital`, `item9-analog`, `item9-digital`,
  `item10`).
- `signoff/evidence/attest-<inventory>.json` -- the produced envelope. The
  manifest keys `1.analog`, `1.digital`, `9.analog`, `9.digital` and `10` each
  pin the envelope's `provenance.input.content_hash`. For items 9 and 10 that
  is the inventory's own content hash (the one artifact the envelope binds).
  For item 1, since klt 0.9.0
  ([klayout-tools#4764](https://github.com/2AMLogic/klayout-tools/issues/4764)),
  it is the **combined digest** of the set the envelope binds -- every
  inventoried source and netlist plus the inventory itself, listed one
  `{"path", "content_hash"}` member each in `provenance.input.paths` -- so a
  source edit fails the manifest row without `--attest --check` having to run.
- `run-signoff.sh --check` re-attests every envelope
  (`klt signoff --attest N --inventory F --check ENVELOPE`), so editing an
  inventoried file, a netlist snapshot, or a pin fails the build instead of
  leaving a stale `met`. Regenerate with
  `klt signoff --attest N --inventory F -o signoff/evidence/attest-<name>.json`,
  re-pin with `klt signoff --manifest signoff/block-manifest.json --repin`
  (it rewrites a pin only where the grader itself re-derived the live hash, and
  reports every entry it left alone), then `bash signoff/run-signoff.sh`. A
  tool-produced envelope is never hand-edited.

What each attests, and what it does not:

- Item 1: schematics plus derived netlist snapshots; freshness is
  `signoff/design-snapshot-consistency.py` (snapshot-to-snapshot consistency,
  not a schematic equivalence proof). `design/top` is listed under analog (the
  integration level). `design/lock-detector` has no block-level schematic and
  is not inventoried.
- Item 9 covers the `tb.json` manifests, `tb_*.sch` schematics and power
  requests backing each partition. The analog inventory includes the SPICE
  body for each VCO window group and the clock buffer's SPICE body and stage
  table. Both inventories include `sim/selftest.sh` and `sim/pdk.json`.
  The cold start runs `bash sim/selftest.sh` in its headless default mode.
  The pins are the open_pdks commit, ngspice 46 and klt 0.10.0.
  It does not run simulations. The open_pdks re-pin (#295-#299) changes
  `sim/pdk.json` and will turn item 9 stale by design.
  **`pins.tools.klt` tracks the attestor.** Since klt 0.10.0 the attestor
  compares it with its own version, at generation and again under `--check`,
  so a grader bump fails item 9 until the pin follows. It is not the sim
  harness's klt pin (the `pdk-smoke` job keeps its own literal in
  `.github/workflows/ci.yml`): it records which klt attested the shipped
  testbenches. After a bump, move it with the released form rather than by
  hand, once per partition, and verify through the ordinary check:

  ```sh
  for partition in analog digital; do
    klt signoff --attest 9 --inventory "signoff/inventory/item9-${partition}.json" \
      --update-tool-pin -o "signoff/evidence/attest-item9-${partition}.json"
    klt signoff --attest 9 --inventory "signoff/inventory/item9-${partition}.json" \
      --check "signoff/evidence/attest-item9-${partition}.json"
  done
  ```

  `--update-tool-pin` rewrites the inventory's klt pin only after the
  re-attestation passed, and the second command is the same check CI runs.
  Since 0.10.0 every testbench also emits a `dependency_binding` row, so an
  envelope from before it is drift until re-attested once.
- Item 10: README, LICENSE, `ci.yml` and the tracked `spec/` files, with
  `npm run check:ci` as a `local_only` check: `--check` carries its committed
  outcome rather than re-running it (CI runs it as the preceding step, and
  re-running it here would nest the signoff tests). The PDK smoke job is not
  declared.
- Item 2 (layout) takes a GDS or OASIS stream directly via
  `klt signoff --attest 2 --input <stream>`. Both item 2 rows are still
  `unmet / no_evidence` pending credential-free verification of the exact
  routed GDS member in the artifact store and citation of its attestation.
  [#379](https://github.com/2AMLogic/sky130-pll/issues/379) tracks that work
  (see point 3 under "Why every other row is `unmet`").

Negative control (measured, scratch edit reverted): appending one space to
`design/vco/netlist/vco_ring5.spice` makes `klt signoff --attest 1 --inventory
signoff/inventory/item1-analog.json --check signoff/evidence/attest-item1-analog.json`
exit 3 with `drift: attestation.checks.9.content_hash`.

### Adding or removing a decision record: the item 10 re-attestation chain, in the same PR

`spec/decision-records/README.md` -- the decision-record index -- is one of
the files the item 10 inventory hashes, so **adding or removing a decision
record always drifts the committed item 10 envelope**: the required index-row
edit changes that pinned hash, and `run-signoff.sh --check` (the second CI
gate) exits 1 until the same PR re-attests. A new record *file* itself is not
asserted until it is listed in `signoff/inventory/item10.json` -- it is the
index row that triggers the chain. The chain, concretely (step 0 is the
inventory edit the regeneration text above presupposes; steps 1-3 are that
text, specialized to item 10):

0. for a **new** record, first add its path to the `hygiene` array in
   `signoff/inventory/item10.json` -- the array is an explicit enumeration,
   so an unlisted record is not attested, and following steps 1-3 alone ends
   green with the new record silently missing; for a removal, drop its path;
1. `klt signoff --attest 10 --inventory signoff/inventory/item10.json -o
   signoff/evidence/attest-item10.json` (klt 0.10.0, the pin -- e.g. via
   `uvx --from "klayout-tools==0.10.0"` where the host `klt` is not 0.10.0).
   This runs `npm run check:ci`, so finish every other edit first;
2. when the record set changed, re-pin the inventory hash for key `10` in
   `signoff/block-manifest.json` (the manifest pins the inventory's content
   hash, which the envelope's `provenance.input.content_hash` repeats -- an
   index-row-only edit leaves the inventory byte-identical and this pin
   unchanged). `klt signoff --manifest signoff/block-manifest.json --repin`
   does this mechanically;
3. `bash signoff/run-signoff.sh` to re-render `signoff/tier-report.json`.

Worked precedent: `092453b`, `a0201ae` and `33872097` (the DR-015, DR-016 and
DR-017 index rows), each touching the same four files -- the inventory (the
new record added), the re-attested envelope, the re-pinned manifest and the
re-rendered tier report.

## Item 3 (met, both partitions), and what it does and does not say

Item 3 cites
`layout/pll/reports/20261020-164647-ba142d6/drc.json` — the DRC envelope of
the record `layout/pll/reports/LATEST` currently names — with its input
pinned, in the manifest's item-3 `content_hash`, to the SHA-256 of the
`pll_top.gds` committed in that same record directory. This README does not
restate that pin value — the manifest is its only authoritative holder, and
a restated copy goes stale on the next re-pin — because guard 1 re-hashes
the envelope's input from its live bytes on every run (see "Three guards
this repo adds"). It is cited once,
with a kind-independent `"3"` key, so it grades both partitions' rows: the
stream it ran on is the composed `pll_top` cell, which contains both
partitions' devices.

Item 3 requires the deck's coverage gaps to be **enumerated in the claim** —
`klt signoff` reports them beside the row but explicitly does not grade them,
so a `met` verdict is not evidence that they were disclosed. Quoted verbatim
from the cited envelope's own `coverage` block:

- **`deck_scope`** (17) — the chapters of the sky130 DRM this deck transcribes
  at all: `cap2m`, `capm`, `ct`, `difftap`, `li`, `licon`, `m1`, `m2`, `m3`,
  `m4`, `m5`, `nwell`, `poly`, `via`, `via2`, `via3`, `via4`. Everything else
  in the DRM — density, antenna, latch-up, ESD, seal ring, and the rest — is
  outside what "clean" was measured inside.
- **`layers_in_stream_without_rules`** (17) — layers this stream draws that
  the deck has no rule for: `64/5`, `64/16`, `64/59`, `66/13`, `67/5`,
  `67/16`, `68/5`, `68/16`, `78/44`, `79/20`, `81/4`, `83/44`, `93/44`,
  `94/20`, `95/20`, `122/16`, `236/0`.
- **`rules_skipped`** (35) — rules the deck carries that this run did not
  evaluate, because a layer they read is absent from this stream:
  `capm.enclosing.via3.1`, `capm.separation.via3.1`, `capm2.enclosing.via4.1`,
  `capm2.separation.via4.1`, `capm2.space.1`, `capm2.width.1`,
  `met1.enclosing.via.1`, `met2.area.1`, `met2.enclosing.via.1`,
  `met2.enclosing.via2.1`, `met2.holes_area.1`, `met2.space.1`,
  `met2.width.1`, `met3.enclosing.via2.1`, `met3.enclosing.via3.1`,
  `met4.area.1`, `met4.enclosing.capm2.1`, `met4.enclosing.via3.1`,
  `met4.enclosing.via4.1`, `met4.holes_area.1`, `met4.space.1`,
  `met4.width.1`, `met5.area.1`, `met5.enclosing.via4.1`,
  `met5.holes_area.1`, `met5.space.1`, `met5.width.1`, `via.space.1`,
  `via.width.1`, `via2.space.1`, `via2.width.1`, `via3.space.1`,
  `via3.width.1`, `via4.space.1`, `via4.width.1`.

**Read that third list against `layout/pll/README.md`'s "Not routed"**: every
skipped rule is a via or upper-metal (or MiM-capacitor) rule, and those layers
are absent precisely because the shipped stream carries no inter-device
routing. That holds for the six `met2`/`met4`/`met5` `.area.1` /
`.holes_area.1` entries too: minimum-area and minimum-enclosed-hole-area are
rules of the `m2`/`m4`/`m5` chapters, all three of which are inside
`deck_scope` above — they are *not* density-chapter rules, so their presence
in this list does not contradict the `deck_scope` bullet's exclusion of
density. They are skipped for the same reason as the rest: no `met2`, `met4`
or `met5` geometry exists in an unrouted stream to have an area at all.
Only 9 of the deck's 17 layers were checked at all. So the honest
reading of this row is: *the composed PLL stream is clean of every rule this
deck could evaluate on an unrouted layout* — not "this block's finished layout
is DRC clean". Drawing the routing will re-open 35 rules that have never run
against this design, and the row can legitimately go red when it does. That is
the expected direction of travel, not a regression to be argued away.

This same record already carries evidence for exactly one of those 35 rules,
and it complicates the forecast rather than simply confirming it. The
record's own routed spot-check
(`layout/pll/reports/20261020-164647-ba142d6/route-spot-check/drc.json`)
reports `status: "clean"`, zero violations — but not because a full route
passed `met1.space.1` clean. Per that same record's `record.md` ("Routing
spot-check"), the router's spacing-aware collision check (new at `klt`
0.6.0) declined 51 of the 929 undrawn two-pin legs specifically because
drawing them would violate `met1.space.1`, which is exactly why the rule no
longer appears in the spot-check's violation list. The zero reflects legs
the router refused to draw, not legs it drew and that passed, so it does not
establish that a fully-routed `pll_top` stays clean of `met1.space.1` once
those legs are actually routed. An earlier, now-superseded record's own
routed spot-check
(`layout/pll/reports/20260906-195205-4a08c71/route-spot-check/drc.json`, <!-- signoff-historical-record -->
cited by this block-manifest before issue #157's pin bump) shows the failure
mode directly: `status: "violations"`, `rule_counts: {"met1.space.1": 2}` —
on a rule that is not in the `rules_skipped` list above, so it was fully
evaluated against the unrouted stream and passed there, and failed only once
enough routing existed to trigger it. So the routing caveat above is not only
a forecast: this design has already tripped it once, and the only reason the
currently cited record's own spot-check does not show it again is that the
router declined to draw the legs that would have.

Two further disclosures that belong with the claim:

- The deck is `klt`'s own curated `sky130` deck, pinned by content hash in
  the cited envelope's `provenance.deck.content_hash` — the value lives only
  there, not restated in this README, so it cannot go stale here — and the
  envelope records `released: false` for it — `klt`'s deck-history
  lookup did not confirm that this deck revision ships in any released
  `klayout-tools` version. It is not a foundry signoff runset, and this row
  is not a foundry signoff result.
- `coverage.voltage_domain_warnings` is empty, which is the expected result
  for a 1.8 V core-device-only design (DR-001).

## Item 8 (met, both partitions), and what it does and does not say

Item 8 is cited under the keys `"8.analog"` and `"8.digital"`, both at
`signoff/evidence/characterization-report.json`, a `"kind": "generic"`
envelope — the only kind item 8 accepts at the pinned `klt` — whose
`provenance.input.content_hash` and the manifest's two item-8 pins are the
same value: the SHA-256 of the committed `measurements/report.md`. This
README deliberately does not restate that value — the manifest and the
envelope are its authoritative holders, and a restated copy goes stale on
the next re-pin — while guard 1 re-hashes that file from its live bytes on
every run.

**Why the report is the artifact item 8 names, for the analog partition.**
Item 8's text asks for "one aggregated, current artifact summarizing
per-spec-row performance across conditions, with the evidence record each
verdict rests on". `measurements/report.md` is generated by
`measurements/aggregate.py` from every current `sim/*/records/*.md` and
`layout/*/reports/*/record.md`. It has one table keyed by
`spec/target-spec.md` row number, and each row lists every evidence record that
bears on it, that record's own verdict, and a citation to it.
`measurements/tests/test_report_freshness.py` fails `npm run test` whenever the
committed file is not what the aggregator would emit from the evidence on
`main` today, so "current" is checked rather than asserted. The records it
cites are this repo's PVT campaigns, so the records carry "across
conditions". The report itself carries verdicts and citations, not numeric
figures; the numbers are in the records it points to.

**Why the digital partition is cited, and its limits.** Item 8 adds, for a
mixed-signal digital partition, "Fmax, area, and power across the corner set,
not just functional pass/fail". The report carries all three for
`divider_intN`:

- **Fmax.** Its Fmax section holds 45-corner records for moduli 4
  (`sim/divider-fmax/records/20261116-065229-beef805.md`, which supersedes the
  2026-11-14 record via a resumed re-run that reproduced its per-cell table
  exactly), 5 (`sim/divider-fmax/records/20261118-194915-d81bccb.md`), 25
  (`sim/divider-fmax/records/20261120-113813-afcb8cb.md`), 63
  (`sim/divider-fmax/records/20261208-001114-45e830a.md`) and 64
  (`sim/divider-fmax/records/20261207-175245-9510d00.md`). Other moduli were
  not run, some cells are censored or non-monotonic, and each result is for an
  ideal input clock.
- **Power.** Row 12 cites `sim/power`, an open-loop measurement of
  `divider_intN` alone under an ideal input clock, at N=4 and N=64 only.
- **Area.** Row 18 cites `layout/area/`, drawn area read from committed GDS.
  It does not vary with process, voltage or temperature, so one value per
  layout covers the corner set. The `LATEST` divider is placed only; the routed
  value comes from a spot-check stream that is not the `LATEST` layout
  ([#459](https://github.com/2AMLogic/sky130-pll/issues/459)). No area budget
  exists.

`signoff/tests/test_generic_envelope_guard.py` fails if the report loses any
of the three while `8.digital` is cited.

**What `status: "pass"` asserts, and what it does not.** It asserts only that
the report is the artifact item 8 names. It does **not** assert that any spec
row is met, and it turns no FAIL and no missing evidence into a pass. From the
report as pinned:

- **FAIL rows.** Row 3 (reference input: the 1 MHz and 25 MHz closed-loop
  records), row 8 (lock time: every record), row 9 (period jitter, ratified by
  DR-006: both deterministic `sim/pll-lock` records; only the
  `sim/pll-lock-mc` Monte Carlo record passes), row 12 (power: the 45-point
  `sim/power` per-block record
  [20261221-065515-23e807a](../sim/power/records/20261221-065515-23e807a.md),
  which reports 180 block-corners executed and 166 fully reduced. The VCO has
  22 unresolved ladder stages across 14 corners. At 3 of the 45 corners its
  measured stages do not bracket 100 MHz, leaving 6 of 90 roll-ups unavailable.
  The row's `sim/pll-pex` record is PASS) and row 14 (output duty
  cycle: every closed-loop record; the 45-point `sim/clk-output` loaded-pin
  record, `sim/clk-output/records/20261207-155848-e6f8af5.md`, is the row's only
  PASS).
- **No-evidence rows.** Rows 0, 1, 11, 16, 17, 19 and 20.
- Row 10 (reference spur) cites the [nominal charge-pump sweep](../sim/pfd-cp/records/20261225-231501-edafc9b.md).
  Its PASS covers execution at tt, 27 °C and 1.80 V. The standalone UP/DN
  charge asymmetry is partial evidence for row 10. The sweep leaves ripple
  in lock and the spur level unmeasured. The same record contributes bias
  and pump currents to row 12, with no measurement of total PLL power.
- Row 15 (output levels and drive) cites the 45-point `sim/clk-output`
  loaded-pin record, a PASS against DRAFT bounds. The 45-corner PEX record adds
  schematic-to-extracted startup comparisons for CLK period (row 2), whole-PLL
  average supply current (row 12) and transitions into 50 fF (row 15). Both
  netlists met the startup testbench limits at all 45 corners. Rows 2 and 5 also
  list the buffered VCO tuning sweep `sim/vco-buffered` alongside the unbuffered
  `sim/vco` records. [PEX startup evidence](../sim/pll-pex/records/20261212-115357-aff3100.md)
- The `sim/power` record (row 12) adds the open-loop supply current and power of
  `vco_ring5`, `divider_intN` (N=4 and N=64) and `pfd_cp` (1 MHz and 25 MHz
  reference), each at all 45 corners, rolled up as a sum of separately simulated
  blocks at a 100 MHz output. It is not a loop measurement, it ratifies nothing
  and it proposes no budget; row 12 stays DRAFT. The FAIL records incomplete measurement coverage.
  At 5 of 9 fs corners for N=4 and 7 of 9 for N=64, summed idle current
  exceeds summed active current, giving negative derived dynamic power. For
  N=64 the two positive fs values are 35.10 µW at −40 °C and 10.74 µW at
  27 °C, both at 1.62 V.
- **DRAFT rows.** Every row except 0, 1, 9, 19 and 20 is still DRAFT, so a
  PASS listed against a DRAFT row is evidence bearing on that row, not a
  verdict against a binding bound.

The envelope's `summary` says the same. `readme-manifest-consistency.py` (in
`npm run check:ci`) re-derives the FAIL and no-evidence rows from the pinned
report and fails if the summary stops naming any of them.

**Re-pinning.** `measurements/report.md` changes whenever new evidence lands:
the freshness test forces the regeneration, and every regeneration changes at
least the `Generated:` timestamp. Guard 1 then fails `--check` until the
citation is re-pinned. Re-pinning is more than a hash update. Read the
regenerated report, update the envelope's `summary` if any row moved, then set
the new SHA-256 in both the envelope's `provenance.input.content_hash` and the
manifest's pin, and re-render. A row that newly reads FAIL goes into the
summary as a FAIL. It is never a reason to drop the citation or soften the
summary.

## Why every other row is `unmet`

All 12 remaining T1 rows (22 less the 10 met) render `reason: "no_evidence"`
— the manifest cites nothing for them. That single machine code covers six
materially different situations, and the difference is the point of this
section.

**1. The artifact exists, but not as a `klt` JSON envelope.** The `sim/`
campaigns under `sim/*/records/*.md` are this repo's own Markdown-plus-raw-log
record format, produced by `sim/run_corners.py`, not by `klt sim`. `klt
signoff` grades envelopes, so none of that evidence is citable as it stands.
This bears most directly on item 5.

**2. The required evidence is still incomplete.** For item 4 (LVS clean) a
matching result is now recorded — on a later dated record, not on the stream
the signoff currently selects — and the manifest does not cite it yet. Two
records have to be told apart:

- **The selected stream is the unrouted one.** `layout/pll/reports/LATEST`
  names `layout/pll/reports/20261020-164647-ba142d6/`, the record whose
  `drc.json` item 3 cites. Its root `pll_top.gds` carries no inter-device
  routing, so no `klt lvs` run is attempted against it, and the routed
  spot-check under that record's own `route-spot-check/` reports a large,
  honest mismatch: `status: "mismatch"`, 0/105 reference nets and 0/95
  reference devices matched (its `lvs.json` is committed). Citing that would
  be citing a failing artifact for the claim.
- **A routed match exists, in a later dated record
  ([`20261211-235758-ff0aeb16`](../layout/pll/reports/20261211-235758-ff0aeb16/record.md),
  2026-12-11; issue #18, closed through PR #814).** `klt lvs` compared that
  record's `route-spot-check/pll_top.gds` — the same floorplan re-run with the
  router enabled, 339/339 two-pin legs drawn — against the authored schematic
  and reports `status: "match"`, 0 errors, 310/310 reference nets and 579/579
  reference devices matched, `net.supply_fragmented: 0` and
  `body_verification.status: "verified"`. Its scope is what the record
  discloses, no more. `power_connectivity.status` is `unchecked`: the
  reference form is `subckt-call`, whose `VDD`/`GND` take part in the ordinary
  compare, so the separate pin-to-net check was never asked — which this item
  reads as "does not apply here", never as "verified". It carries six
  warnings-only entries, which a claim must list:
  `device.geometry_not_compared` (2), `device.placeholder_value` (2),
  `topology` (1) and `topology.flattened` (1).
  And its reference is a derived form of `design/top/netlist/top.spice` (the
  top-level `.subckt`/`.ends` uncommented, the standard-cell library's
  definitions appended), not the committed netlist as committed. The routed
  GDS and the LVS JSON are not committed files: both are members of the
  artifact store, named in that record's
  [DR-012 artifact manifest](../manifests/artifacts/layout-pll-20261211-235758-ff0aeb16.manifest.json).
  Only its `record.md` and `errata.md` are in git (the erratum bounds what the
  record's multi-label audit establishes and corrects its top-level supply
  layer assignment; it restates the LVS match unchanged).

The manifest still leaves item 4 uncited, so `4.analog` and `4.digital` both
render `unmet / no_evidence`. Formal T1 citation work is tracked in
[#380](https://github.com/2AMLogic/sky130-pll/issues/380). Guard 2 (below)
requires a cited layout report to come from the record named by `LATEST`.
Moving `LATEST` depends on verifying artifact-store evidence
([#459](https://github.com/2AMLogic/sky130-pll/issues/459)). Verification
also blocks the item 2 citation
([#379](https://github.com/2AMLogic/sky130-pll/issues/379), point 3 below).
The routed ERC evidence on that same stream is point 4 below.

Item 5 additionally needs a ratified
spec: `spec/target-spec.md` ratifies only rows 0, 1, 9, 19 and 20, so a corner
verdict against any other row is provisional by construction.

For item 7, the [45-corner PEX startup record](../sim/pll-pex/records/20261212-115357-aff3100.md)
compares early CLK period, transition times and supply current for the
schematic and the netlist extracted from the routed whole-PLL layout.
The signoff manifest leaves item 7 uncited, so both partitions render
`unmet / no_evidence`. Issue #21 tracks the remaining closed-loop
comparisons on both netlists for lock time (row 8), in-lock RMS period
jitter (row 9) and duty cycle (row 14).

**3. The routed layout still needs verifiable evidence.** With klt 0.10.0,
`klt signoff --attest 2 --input <stream>` checks that the layout is
readable, has a nonempty top cell and uses database units on grid. All three
checks pass on the committed `pll_top.gds` selected by `LATEST` (the
unrouted October stream in point 2). That attestation covers only that file.
The grader would also render item 2 `met` if given the DRC report cited for
item 3.

The manifest leaves `2.analog` and `2.digital` uncited, so both render
`unmet / no_evidence`. [#379](https://github.com/2AMLogic/sky130-pll/issues/379)
tracks credential-free verification of the exact routed
`route-spot-check/pll_top.gds` store member in the December record and
citation of the item 2 attestation for that stream.

**4. A real, clean `klt` envelope exists — now for the routed PLL, still
uncited in the manifest pending T1 signoff integration.** Item **11** (power
delivery, structural) remains uncited in `signoff/block-manifest.json`, so both
item 11 rows (`11.analog` and `11.digital`) stay graded `unmet` with `reason:
"no_evidence"` in `signoff/tier-report.json`. Two dated `klt erc --format json`
records sit under `layout/pll/erc-reports/`, covering two different streams and
check scopes:

- **Superseded unrouted record
  ([`20261020-165500-ba142d6`](../layout/pll/erc-reports/20261020-165500-ba142d6/record.md)).**
  Pinned to the unrouted `pll_top.gds` item 3 currently cites, that run
  reported `erc_status: "clean"` (`status: "clean_partial"`,
  `erc_finding_count: 0`), establishing two of item 11's three ERC rules — one
  electrical island per declared supply and zero supply shorts — over
  `VPWR`/`VGND` from the divider's abutted `sky130_fd_sc_hd` standard-cell row
  alone, while the unrouted analog blocks carried no supply labels or rails.
  The third rule, `erc.missing_tie`, was **not computed** (`no_ties_declared`):
  the spec omitted `ties[]` because declaring one collapsed a standard-cell
  layout into a single island and reported a false supply short
  ([klayout-tools#2169](https://github.com/2AMLogic/klayout-tools/issues/2169)),
  and `klt erc`'s own contract is that an omitted `ties[]` means the rule never
  runs — so the zero in that report was an absence of evidence, not evidence of
  absence. Citing that superseded envelope would have rendered item 11 green on
  two thirds of a claim over one partition — the same trade §3 declines — so
  the manifest declined to cite it.
- **Current routed record
  ([`20261212-125500-372b29aa`](../layout/pll/erc-reports/20261212-125500-372b29aa/record.md),
  selected by `layout/pll/erc-reports/LATEST`).** Produced under issue #156 (PR
  #819) with the updated `layout/pll/erc-supply-spec.json` (`--deck sky130`)
  against the routed PLL stream (`route-spot-check/pll_top.gds`, retained in
  the artifact store under
  [layout record `20261211-235758-ff0aeb16`](../layout/pll/reports/20261211-235758-ff0aeb16/record.md),
  issue #18 / PR #814), this run supersedes `20261020-165500-ba142d6`. It
  reports `erc_status: "clean"` and `erc_finding_count: 0` across the full
  `li1`..`met5` stackup: one connected electrical island each for `VDD` and
  `GND` (zero `erc.unconnected_net`, with per-block cross-checks confirming
  every block that uses a rail — including all 44 `VPWR` and 44 `VGND` divider
  labels tied to promoted `VDD`/`GND` ports — lands on those top-level
  islands), zero `erc.supply_short` (including `erc.supply_short.substrate`),
  and zero findings from the enabled `nwell_tie` rule
  (`erc_coverage.missing_tie_checked: true`, `skipped: []`, `inapplicable: []`,
  after confirming `klayout-tools#2169` is resolved in the pinned layout `klt`
  build). Its overall `status: "clean_partial"` reflects sky130's built-in
  antenna table covering `poly`..`met2` only (no built-in `met3`..`met5`
  antenna limits; all 161 gate nets report `antenna_verdict: "pass_partial"`).
  Because sky130 uses a native p-substrate with no drawn `pwell` layer, no
  drawn `well_layer` exists for a marker-driven `ties[]` entry; the record
  documents p-substrate ties via independent tap-geometry inspection on the
  same routed stream (all 28 `tap.drawing` shapes — 14 N+ on `VDD` and 14 P+ on
  `GND` — contacted through 211 `licon1` contacts) and the routed LVS evidence
  in
  [layout record `20261211-235758-ff0aeb16`](../layout/pll/reports/20261211-235758-ff0aeb16/record.md)
  (`status: "match"`, 310/310 nets, 579/579 devices, 0 errors,
  `net.supply_fragmented: 0`, and `body_verification.status: "verified"`).

The full read is `docs/t1-gap.md` § "Item 11 in detail"; #147 stood up the
initial spec and report, and #156 closed with the routed whole-PLL run. Formal
citation of item 11 in `signoff/block-manifest.json` belongs to the T1 gap work
tracked in #380, and citing it is not a one-line manifest edit. Guard 2 below
matches `layout/<dir>/reports/<record-id>/…` literally; a citation under the
sibling `layout/pll/erc-reports/…` tree does not match that pattern and would
be silently skipped, leaving the new citation with no superseded-record check
at all. Extending the pattern — alongside the co-cited routed LVS report that
`klt signoff` requires for item 11 and the layout `LATEST` pointer alignment
(#459) — is part of the work of citing item 11, not a follow-up to it.

**4b. A real `klt` envelope exists, but it declares no negative control — so
citing it is still refused, now by guard 3's narrowed form, while the grader
itself says "undersized".** Item **6** (statistical claims carry Monte Carlo
evidence) is the second instance of the partial-evidence trade §4 originally
declined, arriving from the opposite direction: item 11's superseded
divider-only envelope
([`20261020-165500-ba142d6`](../layout/pll/erc-reports/20261020-165500-ba142d6/record.md))
was *clean* on two thirds of its ERC rules with `erc.missing_tie` uncomputed
(before [`20261212-125500-372b29aa`](../layout/pll/erc-reports/20261212-125500-372b29aa/record.md)
covered the routed PLL and enabled `nwell_tie`), while item 6's envelope is an
honest report of a **failing, unsized** campaign that the pre-0.7.0 grader
graded as passing. It is also the one instance of that trade this repo stopped
taking on trust: §3's and §4's declines are prose, enforced only by whoever
reads them, while this one is a check (issue #182 — see "Three guards this repo
adds" below, guard 3).

The campaign and the report both exist. `sim/pll-lock-mc/records/20260924-222341-a9375a5.md`
is row 9's Monte Carlo population (5 seeded local-mismatch + process draws at
`tt`/125 °C/1.80 V), and `sim/pll-lock-mc/analysis/yield-evidence/klt-yield-report.json`
is a stock `klt yield --format json` envelope over it against row 9's ratified
1.0 % bound — the exact shape `klt signoff` classifies as `kind: "yield"`, the
only kind item 6 accepts. What that envelope says:

- `yield.empirical.estimate` **0.0** — not one of the 3 draws that produced a
  measurement met the bound (95 % CI `[0, 0.7076]`).
- `capability.cpk` **−0.491**, `sigma_to_spec` **−1.473** — the fitted mean
  (2.169 %) is outside the limit, not merely close to it.
- `sample_size.verdict` **`insufficient`**: `n` = 3, `observed_ci_halfwidth`
  ±0.354 against a ±0.01 target, `required_n` **183**.
- run-level warnings: no measurement declared a `target_yield` (so nothing could
  be failed), and **no measurement declared a `negative_control`** — the
  deterministic negative control item 6's own checklist text requires.

**What changed with the grader (issue #200).** Up to `klt` 0.6.0, `klt signoff`
graded a yield citation passing when `status` was `"pass"` or `"reported"` —
and `"reported"` is exactly what a measurement with no `target_yield` produces
— while consulting neither `sample_size.verdict` nor the missing-negative-control
warning
([klayout-tools#2467](https://github.com/2AMLogic/klayout-tools/issues/2467)).
Citing this report then rendered item 6 **`met`** on a campaign whose own
artifact says its estimate is unsized and which carries no self-check, so §3's
trade applied and nothing was cited. `klt` 0.7.0 (the release this repo now
pins, which carries the fix) reads the self-report. Measured on the 0.7.0
release over disposable copies of this report with its `sample_size.verdict` and
`negative_control` varied (`signoff/tests/test_yield_citation_guard.py` re-runs
this on every CI run), item 6's analog row renders:

| `sample_size.verdict` | `negative_control` | rendered by `klt` 0.7.0 |
| --- | --- | --- |
| `insufficient` | none, or any verdict | `unmet` / `undersized_sample` |
| `sufficient` | `verdict: not_detected` | `unmet` / `negative_control_not_detected` |
| `sufficient` | `verdict: detected` | `met` |
| `sufficient` | none declared | **`met`**, `yield_campaign.negative_control` = `"not_declared"` |
| absent, or a verdict other than the two the verb emits | `detected` | **`met`**, `yield_campaign.sample_size` = `null` |

The first two rows are the grader's to render now, which is the "evidence exists
and is undersized" outcome #182's second acceptance path asked for: an honest
`unmet` row said by the tool rather than by a README. The last two rows are the
**asymmetry #2467 does not close**, and they are why guard 3 is narrowed rather
than retired: the grader leaves a campaign that declares no control at all, and
a malformed `sample_size`, as `met`. Item 6's checklist text asks for a
deterministic negative control, so this repo refuses the first, and a
self-report the grader cannot read is refused rather than passed through.

**Can #182's second reading be cited today? No — for a reason this section did
not anticipate.** The committed report
(`yield-evidence/klt-yield-report.json`) declares **no** `negative_control`
(`measurements[0].negative_control` is `null`), so guard 3 still refuses to
render a manifest that cites it, even though the grader would now render the
row `unmet` / `undersized_sample` rather than `met`. The citation becomes
makeable once a `klt yield` report that declares a control exists (#215's
control campaign; `klt yield` itself is still not runnable from this repo's pin,
[klayout-tools#2466](https://github.com/2AMLogic/klayout-tools/issues/2466)).
At that point an undersized-but-controlled report is citable as an honest
`unmet`, with no guard edit needed. This PR changes no production citation;
#182 owns that change.

The 0.7.0 re-render of `tier-report.json` (item 6 uncited) is otherwise a
checklist-text-and-provenance diff: `t1_met_count` stays **3**; the only
behavioural difference is item 8's `input_verified`, now `true` (see above).

What makes the decline the honest call rather than a technicality is item 6's
own checklist text, which asks for four things: a recorded seed, a sample count,
a **deterministic negative control**, and results **combined with, not instead
of, process corners**. **Which of them are outstanding is not asserted here.**
`signoff/item6-preconditions.md` re-derives all four — plus guard 3's sizing
condition — from the artifact and field that settles each one, and
`python3 signoff/item6_preconditions.py --check` runs in `npm run check:ci`.
Read that document for the current state; this section argues the *decision*,
not the facts.

That split exists because the facts went stale here once already, quietly. This
section used to say "`sim/pll-lock`'s manifest declares no `measure.jitter`
block; that is issue #180" — and kept saying it after #180 landed the block (PR
#189). The conclusion survived, but for a different reason than the one written
down: the deterministic grid's column is now *declared* and has still never been
*run*, so no committed `sim/pll-lock` record carries a period-jitter figure to
combine the statistical axis with (the full-grid re-run against the current
manifest defaults is #103). A prose list of five machine-readable facts is a
list that rots between the commit that changes one and the reader who notices;
the generated document is the fix.

Behind the rows that read `unmet` sit three decisions, and all three are this
section's to make rather than that document's to report:

- **Which control counts.** `klt yield`'s `negative_control` takes *a
  known-bad variant's own samples of the same measurement* — here, draws of
  `period_jitter_rms_pct` from this DUT. Neither control this repo has built is
  that. `sim/jitter-floor` (#178) is a **null** control: an ideal source whose
  true jitter is zero, which measures the pipeline's resolution floor. The
  control #185 asks for is a **known-bad measurement input**: an ideal source at
  a known *nonzero* injected jitter, which calibrates reported against injected.
  Both are load-bearing, and neither is a degraded *design* — so declaring
  either one's samples as this campaign's `negative_control` would
  claim the statistics separate this population from a degraded PLL when what
  they separate it from is an ideal pulse source. That is the decision #182
  reserved to itself, made here: **the control item 6 still lacks is a seeded,
  deliberately degraded variant of the DUT, re-drawn through this same Monte
  Carlo campaign** — none of the controls this repo has, or has planned
  elsewhere, is one. That control is #195, filed rather than built here: it is a
  new Monte Carlo sub-campaign with its own cost and its own open question about
  what to degrade, not a re-reading of an existing record.
- **Whether a control could fire at all — and therefore what to buy first.**
  That question was assumed rather than checked for as long as item 6's control
  has been outstanding, and #195's own text flagged it as the cheaper thing to
  settle before spending simulator time. It is now settled, against spending it:
  `sim/pll-lock-mc/analysis/negative-control/reachability.md` measures that
  `klt yield` reports `detected` only when the control's empirical yield *and*
  its interval's upper bound are strictly below the nominal's estimate and
  interval lower bound. Both of this campaign's nominal figures are **zero**,
  under both censored-draw mappings, and a control's own two figures are
  proportions of a draw count — so **no control, at any population size, at any
  degradation, can be `detected` here**. Eleven committed `klt yield` probes
  check that rather than quote it, over three thresholds straddled one draw
  apart, so the `not_detected` rows are known not to be a broken probe.
  **What this changes**: item 6's control is gated on *the design meeting
  ratified row 9*, not on simulator time. Buying #195, or the sized campaign,
  or both, before that would buy a control that cannot fire.
- **How good the design has to get, and what the citation then costs.** The
  bullet above left "enough draws" as a direction. It is now a number, derived
  from the same two fields and checked against every committed probe's own
  interval bounds, verdict, `required_n` and sample-size state before the
  document will render. Two results change what this repo should expect to
  spend. First, **the sizing and `detected` conditions pull against each other**:
  `klt yield` sizes an estimate with an exact zero-failures interval at a pass
  rate of exactly 0 or exactly 1 and a normal approximation in between, so
  `required_n` *peaks in the middle* — this campaign is "sized" at 183 today
  only because no draw passes, and the first draws that pass make it unsized
  (`required_n` 209 at 182 of 183, 1797 at 9 of 183). Second, therefore, **the
  target is a pass rate and it is essentially 100 %**: the cheapest population
  that is both sized and `detected` is 183 measurable draws with none missing
  the bound, against a control at `klt yield`'s own 2-draw floor — ≈ 409 h,
  roughly the ≈ 400 h this repo has quoted all along but conditional on a pass
  rate nobody had stated. A design meeting row 9 half the time costs ≈ 50× that.
  **Part-way is the expensive place to stop**, which is the opposite of the
  intuition that any improvement brings the citation nearer. The design gap is
  **#202**, filed against that table because until it was derived there was no
  target to file it against. One correction falls out of the same derivation:
  probe 4's `not_detected` at five draws a side is a fact about the
  `n_control = n_nominal` diagonal, not about small populations — the identical
  5-of-5 nominal against a **6**-draw control is `detected`, so #195 is smaller
  than its own estimate assumed, and still not buyable first.
- **That last "not buyable first" has since expired, and the control is now
  built but not yet run.** #202 landed: `sim/pll-lock-mc`'s superseding record
  `20260925-224917-3a2dd6e.md` has **5 of 5 draws locking and meeting row 9**
  (0.554–0.717 % RMS), which is the 5-of-5 nominal population the bullet above
  names — so the `detected` conjunct is reachable for the first time, at a
  **six**-draw control. `sim/pll-lock-mc-negative-control/` is that control's
  committed testbench (#195): the same campaign with `design/loop-filter`'s `C1`
  at a twelfth of its drawn area and nothing else changed, sized against
  `sim/lf-c1-jitter-sensitivity`'s own measurement of what that does to period
  jitter. **It has no record yet**, so every verdict in this section stands
  exactly as written and item 6 stays `unmet` — and it would stay `unmet` even
  with the control fired, because the *other* condition (a sized estimate, graded
  `undersized_sample` by the 0.7.0 grader) is untouched by it. What the control closes is one of two preconditions, which
  is what `signoff/item6-preconditions.md` row 3 tracks. The reports that
  section reads were re-derived against the superseding record in #215 (row 3
  now states that `detected` is reachable from the report's own two fields);
  the control's campaign itself was submitted once to the batch fleet there
  and killed at the fleet's longest whole-job ceiling (7200 s, job
  `klt-sim-5849d2befba1`), so what it waits on is #629's ceiling decision,
  not arithmetic.
- **Whether to size the campaign.** `sim/pll-lock-mc/analysis/README.md` is the
  full read: ≈ 400 h of simulator time to sharpen an interval around an
  already-negative Cpk, while the 200 ps measurement-resolution floor #178
  quantifies is the uncertainty that actually binds. The bullets above add two
  further reasons, measured rather than argued: probe `p2` is exactly this
  campaign widened to `required_n` = 183 with row 9 still missed on every draw,
  and its control is still `not_detected`, so sizing does not supply the other
  outstanding precondition as a side effect — and the 183 that figure rests on
  is the zero-failures branch, the size of a campaign that fails everywhere,
  which stops being the right size the moment the design starts passing. That
  README also records why `klt yield` cannot be run from this repo's own pin at
  all
  ([klayout-tools#2466](https://github.com/2AMLogic/klayout-tools/issues/2466)),
  which gates *re-running* the report even once the control exists — though the
  build that produced every `klt yield` artifact here is now a committed script
  (`sim/pll-lock-mc/analysis/klt-yield-env.sh`) that regenerates and diffs them,
  so "built by hand" is no longer the recipe even while CI still cannot run it.

Item 6 becomes citable *as a green row* when every precondition in that document
reads `met` — not before, and not by re-reading the same report more generously.
It becomes citable *as an honest `unmet`* sooner: once the report declares a
control. The split is the grader's and guard 3's: since `klt` 0.7.0 the grader
renders an undersized sample or a control that did not fire `unmet`, so no green
row can rest on them; **guard 3 is what stays binding** for the one thing the
grader waves through — `run-signoff.sh` exits 1 on a report with no
`negative_control` block (or a malformed `sample_size`), naming the measurement.
So nothing here has to be re-argued when the control arrives; the citation
becomes the mechanical manifest edit #182 always said it would be. What the reachability finding changes is the *order* the two
arrive in, not the gate: the design work on row 9 (#202) comes first, because
until it lands the control's `detected` verdict is unreachable rather than
merely unmet, and a declared control that does not fire (graded `unmet` /
`negative_control_not_detected` by 0.7.0) still needs a `klt yield` run to
declare a control at all. And the two do not arrive
separately: the derivation above shows they are satisfied together, at a pass
rate of essentially 100 %, or not at all without paying an order of magnitude
more for the campaign.

**5. The item is a per-partition row whose column this repo cannot produce
yet.** The digital partition's items 1, 2, 5 and 11 will be answered by the
Analog column's artifacts (see "Block kind" above), which do not exist as
envelopes either — not by RTL-flow artifacts. Nothing is being withheld here
that a synthesis flow would have produced.

T2, T3 and T4 render as single ladder rows, always `unmet` with `reason:
"tier_not_supported"`: they need commercial signoff tools, fab access, or
production data, none of which this repo has a mechanism to check.

## Three guards this repo adds

`run-signoff.sh` runs three checks before rendering (their body is
`manifest_guards.py`). The first two exist
because the grader's freshness model leaves two doors open that matter for an
append-only evidence repo; the third because, even at `klt` 0.7.0, the grader renders a `klt yield`
citation with no declared negative control (or a malformed `sample_size`) `met`. All three are demonstrated below.

1. **The cited artifact is re-hashed.** `klt signoff` re-hashes a citation's
   input artifact when it can find it, and discloses the answer as the
   citation's `input_verified`. Up to `klt` 0.8.0 it could not find this
   repo's: the layout flow's envelopes record the absolute path of the machine
   that produced them (`/Users/…/pll_top.gds`), and the grader resolved a path
   against the evidence file's own directory only when that path was
   *relative* — so item 3's citation reported `input_verified: null`, and the
   pinned hash was only ever compared to another claim. An edit to the
   committed `pll_top.gds` would then have left the envelope claiming the old
   hash, the pin matching it, and the row green. The tool gap was tracked
   upstream as
   [klayout-tools#2340](https://github.com/2AMLogic/klayout-tools/issues/2340)
   (cross-confirmed from this repo, per `CLAUDE.md`'s friction protocol) and is
   fixed in 0.10.0 (klayout-tools#2771, issue #645): the grader now also tries
   the basename beside the envelope, and reports `input_verified: true`. The
   guard stays as defence in depth, and because it *fails* where the grader
   only discloses. It resolves the artifact by basename beside the envelope in
   its own record directory and hashes it for real. If the artifact cannot be
   found there at all — deleted, not merely edited — that is a failure too,
   not a warning: an unreadable pin is exactly as unverified as a missing
   re-hash, and the guard fails loudly rather than silently declining to check
   (issue #163; see negative control 5 below).

   **Which key names the artifact depends on the verb**: `klt drc`/`lvs`/`erc`
   envelopes call it `file`, a `klt yield` report calls its sample-set document
   `samples`. Both are read (issue #182). Before that, a yield citation hit the
   "names no input artifact" branch — warn, skip, keep going — so its pin was
   never checked against anything (negative control 7 below).

   **A `"kind": "generic"` envelope (item 8) is checked hardest, because the
   pinned grader checked it least** (issue #224): `klt` 0.6.0 never re-hashed
   a generic envelope's input (0.7.0 does, via the opt-in path below). Its artifact is not beside the envelope
   either, so the envelope names it in `provenance.input.path` as
   `{"path": "measurements/report.md", "scope": "repo"}`, and the guard
   re-hashes it from the repo root. (`source` is informational only; `klt`
   never reads it, and neither does the guard.) Every way that could go
   unchecked fails instead of warning. These cases all fail: no
   `provenance.input.path`, a path that is not a canonical repo-relative file
   path (absolute, `..`, backslash, or a `.`-prefixed, empty or trailing
   segment -- `.` itself included, which names the repo root, not a file), a
   missing file, or an
   envelope whose own `provenance.input.content_hash` disagrees with the
   manifest's pin (negative control 9 below). For item 8 this part of the
   guard became redundant with the grader once the pin moved past
   klayout-tools#2403 (0.7.0, issue #200); it is kept as defence in depth, and
   its tests still pin the failure cases.

   **A path set (`provenance.input.paths`) is checked member by member**
   (issue #645). That is the other shape a generic envelope takes: since
   `klt` 0.9.0 (klayout-tools#4764) `klt signoff --attest 1` binds every
   inventoried source and netlist plus the inventory itself, one
   `{"path", "content_hash"}` member each, and records the combined digest of
   the set as `provenance.input.content_hash` -- which is what the manifest
   pins for `1.analog` and `1.digital`. The guard requires a non-empty,
   well-formed set; refuses a member that is not a canonical repo-relative
   path or that resolves -- symlinks followed -- outside the checkout;
   re-hashes every member against its recorded hash; re-derives the combined
   digest from the recorded member hashes and refuses one that was rewritten
   without it; and, as for the singular shape, refuses an envelope whose
   digest disagrees with the manifest's pin. A present `paths` is the binding
   and never falls back to `path`, malformed set included -- the grader's own
   rule, so the two never disagree about what an envelope binds. Items 9 and
   10 stay singular: each pins its inventory alone. The cases are pinned in
   `signoff/tests/test_path_set_envelope_guard.py`.
2. **The cited record must be the one `LATEST` names.** A pinned hash catches
   an artifact that *changed*; it cannot catch one that was *superseded*.
   `layout/` records are append-only, so a fresh flow run mints a new
   `reports/<record-id>/` and leaves the cited one byte-identical forever —
   the manifest would keep citing a report that is no longer the latest, the
   hash would keep matching, and item 3 (which asks for the **latest** `klt
   drc` report) would stay green against superseded evidence. The guard
   compares every cited `layout/<dir>/reports/<record-id>/…` path against
   `layout/<dir>/reports/LATEST`. That path shape is matched literally, and a
   cited path that does not match it is skipped rather than rejected — so a
   future citation under a differently-named sibling record tree (the live
   example is `layout/pll/erc-reports/`, item 11's, see §4 above) gets no
   superseded-record check until the pattern is widened to cover it.
3. **A cited `klt yield` report must be well-formed and declare a negative
   control** (narrowed in issue #200; its original, wider form is issue #182's).
   Up to `klt` 0.6.0 the grader read such a citation's `status` and nothing
   else — and `status` is `"reported"`, graded as passing, for any measurement
   that declares no `target_yield` (klayout-tools#2467) — so guard 3 refused
   any report that was undersized or whose control had not fired. `klt` 0.7.0
   grades both itself (`unmet` / `undersized_sample`, `unmet` /
   `negative_control_not_detected`), so those refusals are retired: an honest
   "evidence exists and is undersized" is allowed to render as an `unmet` row.
   Two things the 0.7.0 grader still passes as `met` stay this guard's, because
   retiring the guard wholesale would re-open them: **(a)** a measurement that
   declares no `negative_control` block (the grader reports it as
   `negative_control: "not_declared"` and leaves acceptability to "the
   claimant's call"; item 6's checklist asks for a deterministic negative
   control, so this repo's call is that it is not acceptable), and **(b)** a
   malformed `sample_size` — absent, or a `verdict` other than the verb's
   `sufficient`/`insufficient` — which 0.7.0 grades `met` with
   `sample_size: null`. Nothing else about the report is judged: a *failing*
   campaign is still citable, and should be. The guard's retirement condition
   is now narrower too: it retires when the grader renders an undeclared control
   `unmet` itself. Its cases are exercised against the real 0.7.0 grader and,
   in-process, in `signoff/tests/test_yield_citation_guard.py`.

## Negative controls

A gate that cannot fail is not a gate — the same discipline
`layout/trivial-cell/`'s injected-defect fixtures apply to the DRC/LVS flow.
All nine properties were demonstrated against a scratch copy of the cited
record — the first four before this directory was committed, the fifth (the
missing-artifact case, issue #163) once it was found, the sixth and seventh when
guard 3 landed (issue #182, against the real committed
`yield-evidence/klt-yield-report.json` cited from a scratch manifest), the
eighth when `item6_preconditions.py` landed (issue #182 again — that one is
demonstrated by `signoff/tests/test_item6_preconditions.py` on every CI run
rather than once by hand, because unlike the others it needs no `klt`), and
the ninth when item 8 was cited (issue #224 — against the real committed
`measurements/report.md`, then restored; its guard-side cases also run on
every CI run in `signoff/tests/test_generic_envelope_guard.py`, in-process):

| Injected fault | Result |
| --- | --- |
| A byte appended to `pll_top.gds` (the artifact moves under the pin) | guard 1 fails: `hashes to sha256:d563871e… but the manifest pins sha256:939f97e0…`, exit 1 |
| `layout/pll/reports/LATEST` re-pointed at a newer record (the citation is superseded) | guard 2 fails: `cites record <old id>, but … LATEST names <new id>`, exit 1 — this one is not hypothetical: it is exactly what fired when issue #157's pin bump re-ran the layout flow, and it is why that PR re-points the manifest and re-renders the report |
| The envelope's own `provenance.input.content_hash` changed (it ran against a different revision than the claim) | `klt signoff` re-grades item 3 `unmet` / `stale_evidence`, `t1_met_count` 2 → 0, the committed report no longer matches, `--check` exits 1 |
| One field of the committed `tier-report.json` hand-edited | `--check` prints the diff (`"t1_met_count": 99` → `2`) and exits 1 |
| `pll_top.gds` deleted outright (not edited — the cited artifact is simply gone) | guard 1 fails: `layout/pll/reports/<record>/pll_top.gds is missing -- layout/pll/reports/<record>/drc.json's pinned content_hash cannot be re-verified because the cited artifact is gone, not merely changed`, exit 1. This is the one case guard 1 used to let through (issue #163): re-run against the pre-fix script with the identical scratch record, `rm pll_top.gds` printed only `warning: … not found` and `--check` still reported `signoff/tier-report.json is current.` and exited 0 — the exact false-pass the fix above closes. |
| Item 6 cited at `yield-evidence/klt-yield-report.json`, pinned correctly to its sample document (the report as committed before #215's re-derivation; the re-derived report still declares no control, so the same refusal stands) | guard 3 fails, exit 1: `measurement 'period_jitter_rms_pct': no negative_control is declared -- nothing demonstrates these statistics can detect a degraded design`. (Before the grader moved to 0.7.0 it also named `sample_size.verdict is 'insufficient'`; that is now the grader's `unmet` / `undersized_sample`, and the guard no longer refuses it.) Without the guard the same manifest renders item 6 `unmet` / `undersized_sample` under 0.7.0 — the pre-0.7.0 false green (`t1_met_count` 2 → 4) is gone for this report, but a *sized* report with no control would render `met`. The converse is checked too, so the guard is a gate and not a blanket refusal: `signoff/tests/test_yield_citation_guard.py` cites scratch copies with a declared control (sized or not, `detected` or `not_detected`) and all pass the guard, while an undeclared or non-block control, an absent `sample_size`, and an unknown verdict are refused. |
| The same citation pinned to the report's own SHA-256 instead of its sample document's | guard 1 fails: `sim/pll-lock-mc/analysis/yield-evidence/mc-samples.json hashes to sha256:2416e830… but the manifest pins sha256:ccc0b324…`, exit 1. Re-run against the pre-#182 script with the identical manifest, this printed only `warning: … names no input artifact -- its pinned content_hash could not be re-hashed` and rendered anyway: the pin was compared to nothing at all. It survived only because `klt signoff` independently re-hashes what a yield report names (that path is relative, unlike the layout envelopes' — see guard 1) and graded the row `stale_evidence`. A pin nobody checks that happens to be caught by the grader is not a guard. |
| Any one of item 6's preconditions flipped state (a `negative_control` declared, `sample_size.verdict` → `sufficient`, a `sim/pll-lock` record carrying a period-jitter column, `monte_carlo.process` turned off, the manifest citing item 6 while a row is still `unmet`) | `python3 signoff/item6_preconditions.py --check` exits 1, naming the document as drifted, and `npm run check:ci` fails. Measured on the real repo for the case most likely to arrive first: dropping a scratch `sim/pll-lock` record carrying a `Period jitter` column into `records/` flips row 4b to `met`, takes the summary from `3 of 6 preconditions outstanding` to `2 of 6`, and `--check` exits 1 — removing it again restores `is current.` and exit 0. Both directions are pinned in CI too: `signoff/tests/test_item6_preconditions.py` drives every row from a synthetic fact set in its met **and** its unmet state, so the document is shown to report the repo rather than to hardcode `unmet` — the same objection guard 3 had to answer. It also fails closed: an input artifact that is missing, unparseable, or not the shape claimed raises rather than rendering a document that has quietly dropped a fact. |
| One byte of `measurements/report.md` changed (the characterization report moves under item 8's pin), either appended or overwritten in place | guard 1 fails, exit 1: `item 8.analog: measurements/report.md hashes to sha256:ac4469c1…, but the manifest pins sha256:9e7e1de4…` (appended space; overwriting the first byte in place instead hashes to `sha256:dbf7a355…` and fails the same way). Restoring the file restores `is current.` and exit 0. **Without the guard the tamper is invisible**: `klt signoff --manifest` run directly on the overwritten file renders a byte-identical report with item 8 still `met`, because the grader compares the pin only with the envelope's own claim and never re-hashes a generic envelope's input. |

## Why the checklist is not vendored here

The sibling canary `2AMLogic/gf180-pll` vendors a pinned copy of
`design-evidence-tiers.md` and passes `--tiers-doc`, because the `klt` release
available when it was written (0.5.0) bundled a **ten**-item checklist and T1
item 11 had landed upstream days earlier. That bridge is unnecessary here:
`klayout-tools` 0.10.0 (the pin) bundles the eleven-item checklist, so this repo grades
against the copy inside the pinned wheel and vendors nothing. The report
records which document it used and pins its content
(`source_doc` plus `source_doc_content_hash`), so a checklist that changes
under a fixed `klt` pin is visible in the diff rather than silent.

Bump discipline, mirrored from `layout/requirements.txt`: pin an exact version,
never a floating release; state what the bump picks up; re-render the report
and **read the diff** — a row that changes colour across a `klt` bump is a
finding about the grader, not about this block.

## Provenance

Structure and much of the wording of `run-signoff.sh` and this README are
ported from the sibling canary `2AMLogic/gf180-pll`
(`signoff/run-signoff.sh`, `signoff/README.md` at commit `d85287d8`,
2026-09-20), per `CLAUDE.md`'s instruction to copy the proven patterns rather
than reinvent them and to record provenance where we do. The evidence, the
verdict, the partition boundary, the item-3 disclosure, the item-8 citation
and its disclosure, the three guards and
`item6_preconditions.py` are this block's own.
