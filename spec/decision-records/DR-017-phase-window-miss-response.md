# DR-017: measured phase-window band miss and selection of a PVT-tracking window

- **Status**: ratified. Operator ruling on issue #823 (2026-12-15, attended
  `/fleet:decide` round `20261214-r42`, question `r42-b02`, option `a`): ratify
  DR-017 and pursue a PVT-tracking phase window; both DR-007 bands stay. The
  ratifying action is the approval and merge of this record's dedicated
  ratification PR through the ratification workflow (see "Status notes").
  The ruling ratifies this record only: DR-007 stays `proposed`, spec row 16
  stays DRAFT, and every band value below is unchanged.
- **Date**: 2026-11-15
- **Author**: Builder agent (issue #438)
- **Ratifies against / input to**: responds to the measured phase-window miss
  of #275 (`sim/lockdet-timing/phase/README.md`); ratified by the operator
  ruling on #823; input to #260 (standalone LOCK circuit), #261 and #231
- **Supersedes**: none

## Context

DR-007's Table 2 bands the hardware phase windows: `W_acq` 1.5–4.0 ns and
`W_rel` 4.5–10.0 ns, with the strict invariants `W_acq,max < W_rel,min` and
`W_rel,max < 12 ns` (`sim/harness/locktiming.py` lines 36–40; DR-007 Table 2,
lines 112–122). The 45-point PVT characterization of the two delay-chain
candidates (#275) is complete — four records, one per candidate × edge
polarity, each 45/45 `OK` — and **no candidate meets the bands**. Every
extreme sits at the same corners (fastest ff/−40 °C/1.98 V, slowest
ss/−40 °C/1.62 V), and the spread is dominated by process and supply (about
2.4×), not temperature.

Because the phase products miss their bands, `handoff_ready` is false and the
lock-detector line (#260, #261, #231; spec row 16, still DRAFT) is blocked.
When this record was proposed, `design/lock-detector/DESIGN.md` (Verdict)
recorded #260 as blocked "pending a separately argued superseding decision
record". The two tested chain lengths per cell establish the misses for the
built candidates. To estimate what a change in tap count could achieve, this
record extrapolates their measured delays under proportional scaling. The
operator selected the tracking-window response on #823 (2026-12-15).

### Measured envelope (all four 45/45 records)

The four #275 phase records listed below used open_pdks `c6d73a35`. All
phase measurements and estimates derived from them in this record refer to
that pin. The generator now uses `f6eeac7` (`sim/pdk.json`). The phase
campaign README documents that the inlined cell decks match across the two
pins. A window measurement also depends on the corner models.

The table rounds to 0.001 ns. Per-stage values are chain delays divided by
the built stage counts in `sim/lockdet-timing/phase/README.md`: 7 acquisition
and 18 release stages of `sky130_fd_sc_hd__clkdlybuf4s50_1` (`s50`), or
14 and 39 stages of `sky130_fd_sc_hd__clkdlybuf4s25_1` (`s25`). Interior
stages drive another cell input, while the final stage drives a 10 fF load.
For example, at ff/−40 °C/1.98 V, the two `s50` rising chains average
269.276 ps/stage over 7 stages and 263.614 ps/stage over 18 stages.

| record | candidate · polarity | `W_acq` measured (ns) | `W_rel` measured (ns) | per-stage acq (ns) | per-stage rel (ns) |
|---|---|---|---|---|---|
| `lt-20261012-215440-502985` | `s50` rising | 1.885 – 4.584 | 4.745 – 11.573 | 0.269 – 0.655 | 0.264 – 0.643 |
| `lt-20261012-215409-824834` | `s50` falling | 1.583 – 3.633 | 4.001 – 9.205 | 0.226 – 0.519 | 0.222 – 0.511 |
| `lt-20261012-220148-142698` | `s25` rising | 1.748 – 4.064 | 4.748 – 11.064 | 0.125 – 0.290 | 0.122 – 0.284 |
| `lt-20261012-220219-074618` | `s25` falling | 1.677 – 3.776 | 4.591 – 10.376 | 0.120 – 0.270 | 0.118 – 0.266 |

Both Table 2 invariants pass in all four records (the reducer's cross-window
checks): max(`W_acq`) < min(`W_rel`) strict, and max(`W_rel`) < 12 ns strict.
All four built candidate/polarity combinations miss the release band. Both
rising-edge candidates also miss the acquisition band.

### Band-fit arithmetic

For each chain and edge, let `d_min` and `d_max` be the minimum and maximum
measured delay divided by the built stage count. The proportional model
estimates the width at a different count `k` as `W(k) = k · d` at each PVT
point. It assumes the same average stage delay at the new length. The
measurements above leave the end-load contribution at untested lengths open.

For a band `[L, U]`, the model allows real counts from `L/d_min` through
`U/d_max` when `d_max/d_min ≤ U/L`. A positive integer count fits exactly
when **`ceil(L/d_min) ≤ floor(U/d_max)`**. The table uses unrounded record
values, with the acquisition and release averages taken from their respective
chains.

| candidate · polarity | acquisition counts in model | minimum release count | maximum release count | measured release ratio |
|---|---|---:|---:|---:|
| `s50` rising | 6 | 18 | 15 | 2.44 |
| `s50` falling | 7 (built) | 21 | 19 | 2.30 |
| `s25` rising | 13 | 37 | 35 | 2.33 |
| `s25` falling | 13 or 14 (14 built) | 39 | 37 | 2.26 |

All four release ratios exceed the band's ratio of 10.0/4.5 ≈ 2.222.
Under proportional scaling, every release interval is empty, so the model
predicts that changing the tap count alone would miss at least one band.
A physical verdict for another length would require its own measurements
or a bound on how its average stage delay changes with length.

## Decision

The operator selected **a PVT-tracking window** on #823 (2026-12-15, option
`a`, alternative B below). Both built candidates missed the release band,
and the proportional estimate gives no release tap count for either cell.
The ruling retains both DR-007 Table 2 bands and directs the follow-up
design toward a standard-cell structure that can hold the window widths in
nanoseconds across PVT. Whether tracking can achieve that is a hypothesis
for characterization. The absolute time reference or compensation mechanism
and its residual spread are open design questions.

Standalone implementation in #260 requires a passing 45-point physical
characterization record for the selected PVT-tracking window structure, with
complete coverage in both edge polarities, rising-edge windows within both
DR-007 bands, and strict passes for both invariants under the existing
reducer (see "Confirming measurement"). Until that record passes, #260 and
#261 stay blocked and spec row 16 stays DRAFT.

## Alternatives considered

### A. A different fixed delay primitive (swap the cell, keep the chain)

A different fixed-delay cell would need a release spread ratio at most
10.0/4.5 under the proportional model and an integer count in each band.
The proposed chain lengths would still need physical characterization.

- **Characterization cost.** The measured release ratios of 2.26–2.44 in the
  four phase records all exceed 10.0/4.5. The `buf_1` watchdog ring also
  showed a 2.30× tick spread in its own 45-point record
  (`lt-20261105-202135-163927`, pin `f6eeac7`). The earlier watchdog trial
  with `dlygate4sd3_1` encountered a BSIM4 model abort at ss (see "Rejected
  predecessor" in `design/lock-detector/DESIGN.md`). A search for a different
  cell would require a new campaign. The fixed-delay swap was option `b` on
  #823. The operator selected option `a`, the tracking window.
- **Invariant re-check.** The DR-007 bands imply both invariants.
  `W_acq,max ≤ 4.0 < 4.5 ≤ W_rel,min` and `W_rel,max ≤ 10.0 < 12 ns` hold by
  construction for any primitive that meets both bands.

### B. A PVT-tracking window (selected on #823, option `a`)

DR-007 requires a standard-cell realization. If two matched paths have
delays `s·a` and `s·b` at a corner, their difference `s·(a−b)` retains the
same fractional drift as the common factor `s`. Their ratio `a/b` cancels
that factor but has no time units. The follow-up design must identify what
sets the absolute width in nanoseconds and characterize the residual
variation for that mechanism. The four fixed-chain records provide no bound
on that variation.

- **Implementation and validation.** A new structure needs schematics, decks
  and characterization. In #260 the assembled circuit must also validate the
  mapping from the primitive's delay to the window half-width, including
  setup/hold and clock-to-Q offsets, actual tap loads and slew. The phase
  campaign used a 10 fF load and 100 ps input slew.
- **Invariant re-check.** The reducer compares the *largest* acquisition
  width with the *smallest* release width across the entire grid. These
  widths can occur at different corners even when both widths move together
  at each corner. The tracking campaign must measure both envelopes to
  establish `W_acq,max < W_rel,min` and `W_rel,max < 12 ns`.

### C. Superseding band values (re-center or widen Table 2)

Rewrite the bands to cover a measured envelope, e.g. `W_rel` [4.7, 11.1] ns
for `s25` rising.

- **Cost.** The hard ceiling `W_rel,max < 12 ns` is 0.3 × `T_ref,min`
  (25 MHz, 30 % duty, DR-007 §2). It keeps a jittering `FBCLK` edge inside
  the pairing interval `I_k`. The measured `s50` rising release maximum
  reaches 11.573 ns. Choosing a new limit requires independent evidence
  about locked jitter and static offset from #231 and a superseding,
  operator-ratified DR. On #823 the operator deferred band revision
  (option `c`).
- **Invariant re-check.** Illustrative bands [1.7, 4.1] and [4.7, 11.1] ns
  contain the `s25` rising measurements and guarantee 0.6 ns of separation
  and 0.9 ns below the pairing limit. For `s50` rising, [1.8, 4.6] and
  [4.74, 11.6] ns include the measured release minimum of 4.745048 ns and
  leave 0.14 ns and 0.4 ns, respectively. For `s50` falling, a release floor
  at the measured minimum (4.001074 ns) is about 1.074 ps above the 4.0 ns
  acquisition ceiling. Rounding the proposed floor down to 4.0 ns would let
  the bands touch and lose the guarantee of strict separation. Both original
  DR-007 bands apply under the selected option.

### Confirming measurement required for #260

Characterize the selected tracking structure over the same grid as #275.
Generate decks for the proposed realization, run the complete tt/ff/ss/fs/sf × −40/27/125 °C ×
1.62/1.8/1.98 V grid in both edge polarities through the batch backend, and
reduce with `sim/harness/locktiming.py`'s **unchanged** bands and invariants.
The confirmation passes iff the record is `physical`, `complete: true` (45/45
`OK`), with `W_acq` and `W_rel` inside 1.5–4.0 ns and 4.5–10.0 ns at every
rising point (the DR-007 selection basis; falling recorded alongside) and
both invariants strict-pass. A nominal single-corner smoke precedes the grid,
as in #275. Assembled-circuit validation of the flop-offset assumption then
belongs to #260 and is a separate gate. This record does not run any of it,
and neither does its ratification: the operator's ruling keeps this passing
45-point record as the condition for standalone implementation in #260.

## Consequences

- **Unblocks the route, not the line**: with this record ratified, #260's
  phase-window blocker is lifted as to the route — #261 and #231 get a
  direction to design against, the PVT-tracking window — and stays closed as
  to standalone implementation, conditional on the evidence gate above. Until
  a 45/45 phase record for the tracking structure passes,
  `design/lock-detector/DESIGN.md`'s verdict stands and row 16 stays DRAFT.
- **Disposition of the fixed chains.** The #275 records document misses at
  the built lengths. The proportional model predicts a release miss at
  other counts of each cell. The operator chose a new tracking structure
  for characterization.
- **DR-007 is untouched**: Tables 1 and 2, the band constants and the
  executable reference stay as they are; `ContractValues`
  (`design/lock-detector/tests/test_lockdet_ref.py`) keeps pinning them. A
  tracking realization lives inside the existing contract; only alternative
  C would require a superseding DR and an operator-ratified band edit.
- **Characterization cost.** The selected route requires a new realization
  and a full 45-point campaign before standalone LOCK implementation.

## Status notes

This record was `proposed` from 2026-11-15 (#438, PR #490) until its
ratification by the operator ruling on #823 (2026-12-15, attended
`/fleet:decide` round `20261214-r42`, question `r42-b02`, option `a` — "Ratify
DR-017 and pursue a PVT-tracking phase window; both DR-007 bands stay.
Standalone implementation in #260 still waits for passing 45-point PVT
evidence."). Agents do not self-ratify, so the ruling is carried by a
**dedicated ratification PR** — the one that lands this status change — and
the approval and merge of that PR through the ratification workflow is the
ratifying action. Standalone implementation in #260 and #261 remains blocked
and spec row 16 remains DRAFT until a complete 45-point physical record for
the selected PVT-tracking structure passes the "Confirming measurement" gate.
Nothing here changes DR-007's status, any band, threshold or spec row, and no
simulation was run for this record or for its ratification; the confirming
measurement above is named, not performed.
