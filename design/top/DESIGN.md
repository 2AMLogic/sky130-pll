# Top-level integration — design rationale (issue #28)

## Dual-output closed loop

`top_iq.sch` implements the DR-010 interface. The VCO clocks `divider_iq`
at twice the output frequency. Its I output clocks `divider_intN` and the
CLK buffer. Its Q output drives a second instance of the same buffer for
CLK90. The integer counter returns FBCLK to the PFD. Both dividers share
the active-low reset. The characterization loads connect at the exported pins.

Use `top_iq.sym` for the loaded I/Q benches. The routed single-output design
and its existing benches use `top.sym`. Layout and LVS records for that
design apply to the single-output hierarchy. The I/Q campaign, including
the connection of each 1 pF load, is described in the
[campaign procedure](../../sim/pll-iq-25mhz/README.md).

Regenerate the dual-output connectivity snapshot from the repository root:

```sh
source sim/bin/pdk-env.sh
klt netlist --rcfile sim/xschemrc --erc --relative-paths \
  -o design/top/netlist/top_iq.spice design/top/top_iq.sch
```

The original `clk_buf.spice` and `top.spice` snapshots used the manual
evaluation of PDK geometry expressions documented in the
[buffer design](../clk-buf/DESIGN.md). That evaluation rounded `nrd` and
`nrs` to six decimal places. Regeneration with klt 0.10.0, xschem 3.4.7
at the pinned source revision and the pinned sky130A PDK evaluates those
expressions directly, giving `0.0120833333333333` and `0.0241666666666667`
for the second-stage PMOS and NMOS, respectively. The regenerated buffer
and single-output parent now agree with the I/Q parent, which reproduced
byte for byte. The signoff snapshot consistency check covers both parents,
including `divider_iq` in the dual-output parent.

## Single-output closed loop

Top-level closed-loop schematic for the sky130 PLL, the integration step of
the `#14` decomposition. This document records the wiring rationale behind
`top.sch`/`top.sym` — how the four already-standalone blocks (#24 VCO, #25
PFD + charge pump, #26 loop filter, #27 divider) are connected into the
standard integer-N charge-pump PLL closed loop. **No `sim/` evidence record
exists for this schematic** (that is #23 plus the PVT campaign gated on the
spec rows each block still targets) — this issue's own scope is connectivity,
not verified closed-loop behavior. Issue #44 fixed a SPICE instance-naming
defect inside the divider block that had been blocking any ngspice run of
this netlist (see "Verification performed for this issue" below) and
confirmed, with an ad hoc (not committed) ngspice transient run, that the
regenerated `top.spice` now elaborates and simulates to completion — still
not a `sim/` evidence record or a performance claim, just confirmation the
netlist is simulatable.

## Forward design, not reverse-engineered

This is the textbook charge-pump integer-N PLL loop topology — PFD compares
a reference clock against a divided feedback clock, drives a charge pump,
which drives a loop filter, which drives a VCO, whose output both is the PLL
output and feeds the divider that closes the loop — described in every
standard PLL text (Gardner, Best, Razavi) and used throughout the published
charge-pump PLL literature. Nothing here originates in another chip's
silicon or netlist, per `CLAUDE.md`'s reverse-engineering-free rule. This
issue adds **no new active or passive devices** — it is purely a
hierarchical instantiation and wiring of the four block schematics already
authored (and independently reviewed/merged) by #24, #25, #26, #27.

## Scope: wiring the closed loop, not re-deriving any block's sizing

This issue's job is schematic-level connectivity: instantiate the four
existing block symbols and connect them into the closed loop described
below. It does **not** re-open, resize, or resimulate any individual
block's own devices — every block's own `DESIGN.md` (topology choice, sizing
rationale, device tables) stands as authored by its own issue. See "Known
coordination gap not resolved here" below for the one place this
deliberately stops short of a full reconciliation.

## Topology and wiring

```
        REF                                    CP                 VCTRL
top --------> [ PFD + charge pump ] --------> [ loop filter ] -----------> [ VCO ] ---> CLK ---> top
                     ^        (#25)                  (#26)                  (#24)        |
                     | DIV                                                                |
                     |                                                                    |
                     +------------------------------ FBCLK <---------- VCOCLK ---- [ divider ] <--- RESETB, NSEL[5:0]
                                                                                        (#27)              (from top)
```

Concretely, in `top.sch`:

| Net | From | To |
|---|---|---|
| `REF` | top-level input pin | `pfd_cp.REF` |
| `FBCLK` | `divider_intN.FBCLK` | `pfd_cp.DIV` |
| `CP` | `pfd_cp.CP` | `loop_filter.CP` |
| `VCTRL` | `loop_filter.VCTRL` | `vco_ring5.VCTRL` |
| `VCOCLK` | `vco_ring5.CLK` | `divider_intN.CLK` **and** `clk_buf.CLKIN` (issue #232) |
| `CLK` | `clk_buf.CLKOUT` | top-level output pin (the buffered `VCOCLK`; issue #232) |
| `RESETB` | top-level input pin | `divider_intN.RESETB` |
| `NSEL0`..`NSEL5` | top-level input pins | `divider_intN.NSEL0`..`NSEL5` |
| `VDD`, `GND` | top-level supply pins | `pfd_cp`, `vco_ring5`, `divider_intN` (all three; `loop_filter` has no `VDD` pin — purely passive, see `design/loop-filter/DESIGN.md`) |

This is exactly the topology the issue text specifies (`REF -> PFD <-
divider feedback; PFD -> charge pump -> loop filter -> VCO control input;
VCO output -> CLK and -> divider input`) — no additional signal paths, no
auxiliary acquisition circuitry, matching the tri-state PFD's own
self-contained frequency-acquisition behavior documented in
`design/pfd-cp/DESIGN.md` (a tri-state PFD needs no separate
frequency-acquisition aid).

## Schematic-capture method: net labels, not drawn wires

Every net above is realized in `top.sch` using this repo's established
label-based wiring convention (the same one all four block schematics
already use internally, with **zero** explicit wire/`N` segments in any of
them): a `devices/ipin.sym` / `opin.sym` / `iopin.sym` / `lab_pin.sym`
instance is placed exactly coincident with each block instance's own pin
location (computed from the block's placement offset plus its symbol's own
pin coordinates), tagged with a `lab=<net>` attribute. Two pins carrying the
same `lab=` value are the same net, regardless of their placement distance
from each other — the standard xschem net-label mechanism this repo already
relies on throughout `design/vco/vco_ring5.sch`, `design/pfd-cp/pfd_cp.sch`,
`design/loop-filter/loop_filter.sch`, and `design/divider/divider_intN.sch`.
Each hierarchical port name (`VDD`, `GND`, `REF`, `RESETB`, `NSEL0..NSEL5`,
`CLK`) has exactly one `ipin`/`opin`/`iopin` declaration (the actual port
declarator xschem's netlister emits `.ipin`/`.opin`/`.iopin` for); any
additional touch point on the same net elsewhere in the schematic uses a
plain `lab_pin.sym` copy, matching the convention every other `.sym`'s own
schematic already established for reusing one label at multiple physical
locations.

## Interface adaptation: none needed

Every signal crossing a block boundary in this schematic needed **no**
level shifting, buffering, or other adaptation, because all four blocks were
independently designed against the identical ratified supply flavor
(`DR-001`, `spec/target-spec.md` row 0: sky130 1.8 V core devices,
`sky130_fd_pr__{n,p}fet_01v8` for the VCO and PFD/charge pump,
`sky130_fd_sc_hd` standard cells — themselves built from the same core
devices — for the divider):

- **Digital signals** (`REF`, `FBCLK`/`DIV`, `CLK`, `RESETB`, `NSEL[5:0]`)
  are all already rail-to-rail `VDD`/`GND` sky130 1.8 V logic on both sides
  of every boundary they cross. In particular:
  - `vco_ring5.CLK` is driven by the VCO's own tapered output buffer
    (`MBUFB_*`, sized `W=16/8 µm` specifically "for adequate drive into
    whatever external/testbench load `CLK` sees," per
    `design/vco/DESIGN.md`) — its fan-out of two (`divider_intN.CLK` and,
    since issue #232, `clk_buf.CLKIN`) is the net `VCOCLK`. Before #232 the
    top-level `CLK` pin was this same net, with no output stage and no stated
    load; issue #232 added `design/clk-buf` (a two-inverter chain, see its
    `DESIGN.md` and `spec/decision-records/DR-008-clk-output-load-and-buffer-scope.md`)
    so the exported `CLK` pin is the buffered net. The divider stays on
    `VCOCLK`, so its input timing is unchanged.
  - `divider_intN.FBCLK` is a registered standard-cell output
    (`sky130_fd_sc_hd__dfxtp_2`, `design/divider/DESIGN.md` "Output
    register") — already a clean, glitch-free, full-swing digital signal,
    suitable to drive `pfd_cp.DIV`'s edge-detector input directly.
  - `pfd_cp.REF`/`pfd_cp.DIV` are plain PFD inputs feeding a 3-inverter
    edge-detector delay chain (`design/pfd-cp/DESIGN.md` "PFD
    implementation") — no special drive-strength requirement beyond a
    standard sky130 1.8 V logic input.
- **Analog signals** (`CP`, `VCTRL`) are already in the `0`–`VDD` range each
  neighboring block's own device sizing assumes:
  - `pfd_cp.CP` is the charge pump's own current-injection output node,
    whose compliance range (`design/pfd-cp/DESIGN.md` "Headroom analysis")
    is exactly what `loop_filter.CP` is designed to accept as an input
    (`design/loop-filter/DESIGN.md` documents `CP` as "driven by the charge
    pump's output" as its intended usage).
  - `loop_filter.VCTRL` drives `vco_ring5.VCTRL` directly — a MOSFET gate
    (no static current, per `design/loop-filter/DESIGN.md`'s "Vctrl headroom
    analysis," "no static current flows through `R3` in steady state"), so
    the loop filter's own output impedance does not need to drive any real
    load current, and the VCO's ~0.8–1.6 V demonstrated free-running
    `VCTRL` range (`design/vco/DESIGN.md`'s sanity-check table) is the same
    range the loop filter's own DC operating-point analysis assumes
    `VCTRL` settles into.

No new device (level shifter, buffer, resistor divider) is added anywhere in
`top.sch` — the four blocks' own device-level design choices already made
them electrically compatible at their shared boundaries.

## Programming interface: `NSEL[5:0]` and `RESETB` exposed as top-level pins

Consistent with `design/divider/DESIGN.md`'s own scope note ("Whoever
instantiates this block ... is responsible for strapping `NSEL[5:0]` to
`VDD`/`GND` ... to select N," naming this integration sub-issue explicitly),
`top.sch` exposes `NSEL0`..`NSEL5` and `RESETB` as plain top-level input
pins rather than hardwiring them to a fixed value internally. This keeps the
divide ratio and reset configurable by whatever testbench or higher-level
integration eventually instantiates `top.sym` (a future closed-loop
testbench, #23), rather than baking a specific `N` into the schematic here —
consistent with row 4's own "static configuration" v1 scope (a testbench or
board-level strap sets the value, not this schematic).

## Known coordination gap not resolved here: loop filter's `Icp` placeholder

`design/loop-filter/DESIGN.md` (issue #26) was authored before
`design/pfd-cp/` existed on `main`, using a documented **`Icp = 5 µA`
placeholder** (its own "Coordination note" section) specifically because the
real value from #25 was not yet available; its R1/C1/C2/R3/C3 sizing
equations are parameterized precisely so a real `Icp` could be dropped in
and the values recomputed once available. `design/pfd-cp/DESIGN.md` (#25)
subsequently landed **`Icp = 10 µA`** — 2x the loop filter's placeholder —
independently justified against its own bias-branch/mirror sizing, and its
own "Coordination note" section explicitly assigns reconciling the two to
"the integration sub-issue tracked on `#14`" (this issue).

**This issue does not perform that reconciliation.** Recomputing
`loop_filter.sch`'s component values is a sizing change to an
already-reviewed, already-merged sibling schematic (#26), not a wiring /
connectivity change — conflating the two in one PR would mix a pure
integration change with a design-value change to a different block, harder
to review and revert independently. `top.sch` wires `pfd_cp.CP` directly to
`loop_filter.CP` exactly as designed by each block; the mismatch between the
loop filter's `Icp` design point (5 µA) and the charge pump's actual output
current (10 µA) means the loop filter's realized zero/pole frequencies and
phase margin (`design/loop-filter/DESIGN.md`'s "Component values" /
"Realized loop performance" tables) are computed against a design point
that is now known to be off by 2x from the actual upstream block — a real,
open gap, not silently glossed over here. **This is flagged as a natural
follow-up** (recompute `design/loop-filter/loop_filter.sch`'s `R1`/`C1`/
`C2`/`R3`/`C3` against `Icp = 10 µA`) rather than built into this
connectivity-only PR. No `spec/target-spec.md` row is affected either way —
rows 5 (Kvco), 6 (loop bandwidth), 7 (phase margin) all stay DRAFT.

## No closed-loop simulation performed

**No `sim/` evidence exists for this schematic; no transient, AC, or
lock-time simulation was run.** Per this issue's own scope (and the
constraint given to this Builder), closed-loop verification is #23 (a
testbench for this exact hierarchy) plus whatever PVT campaign follows
once the DRAFT spec rows each block targets are ratified. Nothing in this
document is a claim against `spec/target-spec.md` — consistent with
`CLAUDE.md`'s "no claim without a testbench" rule.

## Known gap: closed-loop cold-start convergence (issue #98)

A later campaign than the one above now exists: `sim/pll-lock` (issue #52,
widened to the full DR-003 45-point PVT grid by #89/#99) is a real, committed
closed-loop cold-start evidence record against this schematic — the
statement in "No closed-loop simulation performed" above was accurate for
issue #28's own authoring-time scope, not for the repository's current
state. The current record,
`sim/pll-lock/records/20260905-193322-0f1934d.md` (against `top.sch` at or
after #95's loop-filter re-size), shows **3 of 45** points locking within
the manifest's 3 µs transient window; the other 42 fail, split between two
dominant modes: "no oscillation" (0 rising edges observed) and "no lock
within window" (the loop free-runs at a frequency far from 250 MHz and
never satisfies the lock criterion before the transient ends).

Issue #98 asked, before any `Icp`/loop-filter/VCO-bias redesign is
attempted, whether these failures are a real cold-start convergence problem
or a `tran_stop` measurement-window artifact (the manifest's 3 µs window is
far shorter than `spec/target-spec.md` row 8's DRAFT <100 µs lock-time
budget). A small number of informal, uncommitted single-point diagnostics
(ad hoc ngspice runs in a scratch directory, not a `sim/` evidence record —
same convention as `design/vco/DESIGN.md`'s own "informal sanity check"
table) were run against two of the 45 points to probe this, both at
`tt`/27 °C and `tt`/125 °C, 1.80 V, both baseline "no oscillation" verdicts:

1. **Re-running the exact committed manifest for `tt`/27 °C/1.80 V**
   reproduces "no oscillation" in ~2 minutes of wall time (well under the
   manifest's 1800 s per-point timeout) — this is a fast, clean convergence
   to a non-oscillating DC operating point, not a slow/stiff simulation
   that might resolve given more time. This is consistent with SPICE's
   exact-device-symmetry idealization: an odd-stage ring oscillator with
   perfectly identical devices and no explicit asymmetry can settle at (and
   never depart from) a degenerate fixed point that real, mismatched,
   noisy silicon would not sit at indefinitely — a known simulation
   artifact for symmetric ring oscillators, though not something this pass
   fully separates from a genuine silicon startup risk (that needs Monte
   Carlo mismatch/noise injection, out of this issue's scope).
2. **Forcing the harness's own documented cold-start nudge**
   (`measure.ic: ["v(xxxtop.xxvco.ring0)=0"]`, `sim/harness/measure.py`'s
   already-supported `ic` manifest field) breaks that degeneracy: the VCO
   free-runs from the start of the transient in both diagnostics below.
3. **`tt`/125 °C/1.80 V, kicked, `tran_stop` widened to 30 µs**: **locks at
   26.32 µs**, f_out 251.5 MHz, 50.1% duty — inside the DRAFT <100 µs row-8
   budget. For this corner, the baseline "no oscillation" verdict was
   entirely explained by the combination of (1) and the 3 µs window being
   too short to see the eventual lock — not a real design defect.
4. **`tt`/27 °C/1.80 V, kicked, a direct 5 µs ngspice transient** (not run
   through the harness) shows a different, un-window-fixable failure: the
   VCO free-runs at ~1.07 GHz — near the top of its own informally-measured
   tuning range (`design/vco/DESIGN.md`'s sanity-check table) — and `VCTRL`
   creeps monotonically toward `VDD` for the entire window with no sign of
   correction. Inspecting the divider's `FBCLK` output directly shows it
   pulses exactly once, at reset release, and then **never toggles again**
   for the rest of the 5 µs window (~5000 VCO cycles, versus the ~25-cycle
   period `FBCLK` should show if the divider were counting normally). With
   `FBCLK` dead, the PFD/charge pump has no negative-feedback signal at all
   and keeps pumping `VCTRL` toward the rail — a genuine loss-of-feedback
   lockup, not a slow convergence. No amount of additional simulated time
   would fix this corner as currently designed; root-causing *why*
   `divider_intN`'s counter chain (`sky130_fd_sc_hd__dfrtp_2`-based, see
   `design/divider/DESIGN.md`) stops toggling once driven at a free-running
   VCO frequency well above the 250 MHz target was not completed in this
   pass.

**Update (issue #104): point 4's `FBCLK` dropout has since been
root-caused.** See `design/divider/DESIGN.md` → "Issue #104: root cause of
the `FBCLK` dropout at high `CLK` frequency" for the full evidence. Summary,
so this section is not misread on its own: the dropout is a **setup-time
(retiming) failure of the divider's own ripple-borrow → zero-detect →
reload-mux path**, not a flip-flop speed limit, not a Boolean logic bug, and
not a reset-release race (the last two are ruled out by direct measurement —
the same netlist divides by exactly 25 at 250–765 MHz at `tt`/27 °C/1.80 V
and at 1.07 GHz at `ff`/−40 °C/1.98 V, and a five-point sweep of the
reset-release phase across a full `CLK` period changes nothing at either a
passing or a failing frequency). The measured maximum correct-division
frequency is ≈765–780 MHz at `tt`/27 °C/1.80 V and ≈475–500 MHz at
`ss`/125 °C/1.62 V. Above it, a mistimed borrow drops the counter into a
short limit cycle in the upper half of the count space (modulo 16 over
[16, 31] at 1.07 GHz) that never reaches zero, so `ZERO` — and therefore
`FBCLK` — never asserts again. That is why the lockup is permanent rather
than transient, and it is one-way: the railed `VCTRL` that pushes the VCO
past the divider's limit is then sustained by the very loss of feedback it
caused. Two consequences for this section's conclusion below: (a) the 42
failing points of `sim/pll-lock/records/20260905-193322-0f1934d.md` cannot be
read as loop-filter/`Icp` evidence for any point whose VCO transits above
that limit, because feedback is simply absent there; and (b) the divider is
*correct at the 250 MHz target at every corner probed*, so this is a
trap the loop can fall into, not a reason the loop cannot reach its target.
Fixing it is a divider-retiming follow-up (#107), deliberately not attempted
in #104 (which was scoped to root-cause only).

**Conclusion**: both of #98's competing hypotheses are real, and — at least
across these two probed corners — they compound *differently* per corner;
neither "it's just the window" nor "it's just VCO self-start" is a correct
blanket explanation. This means the existing `sim/pll-lock` manifest (3 µs
window, no cold-start nudge) cannot currently distinguish "would lock given
a fair chance" from "genuinely broken" for most of the 42 failing points —
attempting an `Icp`/loop-filter/VCO-bias redesign against that evidence risks
tuning against a measurement artifact rather than the real defect. Widening
`tran_stop` and adding a committed cold-start nudge to `sim/pll-lock`'s
manifest, then re-running the full 45-point grid, is a harness-fix
prerequisite to any such redesign — tracked as a follow-up (#100:
`sim/pll-lock/testbench/tb.json`, `sim/run_corners.py`), together with
root-causing the `divider_intN` `FBCLK` dropout above, rather than attempted
in this pass. This section reflects issue #98's own acceptance criterion
("determine whether failures are real, artifact, or both") as its complete,
evidence-based answer for the two corners probed; it is not itself a
45-point re-run and does not substitute for one.

### Harness-defaults follow-up (issue #100, item 1)

The harness-fix prerequisite named above has now landed:
`sim/pll-lock/testbench/tb.json` carries the cold-start nudge and widened
window as **permanent manifest defaults** rather than one-off diagnostic
overrides — `measure.ic: ["v(xxxtop.xxvco.ring0)=0"]`, `measure.tran_stop`
`3u` → `100u` (matching row 8's own DRAFT budget), and `measure.timeout_s`
`1800` → `10800` to accommodate the larger per-point wall-clock cost.
`spec/decision-records/DR-004-pll-lock-cold-start-nudge-and-window.md`
argues the full justification for why the nudge is representative of real
silicon startup behavior (breaking a SPICE exact-device-symmetry
idealization no real, mismatched, noisy device has) rather than papering
over a genuine defect, including why it does not risk manufacturing a false
lock (point 4 above — a nudged corner that still fails to lock for an
unrelated reason still correctly reports "no lock within window").

This change was smoke-tested, not full-grid-verified, before landing: the
new `.control` block (`sim/harness/measure.py`'s `build_control_block`)
generates the expected `.ic v(xxxtop.xxvco.ring0)=0` / `tran 200p 100u`
cards from the updated manifest, and a bounded (900 s), uncommitted
single-point run at `tt`/27 °C/1.80 V — the exact corner the nudge targets
— launched a real ngspice invocation against the widened-window netlist
that ran for the full bounded window without a netlist/parse error before
being cut off (100 µs is well beyond what fits in a 900 s smoke-test
budget; the existing 30 µs diagnostic above already cost 25–40 minutes of
wall time). This confirms the new defaults are syntactically and
operationally valid, not that any specific corner's verdict changed — that
determination is `#100` item 2's full re-run, not this pass.

This change is **methodology only** — no design file changed, and
`spec/target-spec.md` row 8 stays DRAFT. It does not itself constitute a
new `sim/pll-lock` evidence record: `20260905-193322-0f1934d.md` (recorded
against the prior 3 µs/no-nudge defaults) remains the most recent committed
full-grid baseline until a fresh 45-point re-run against these new defaults
lands. That re-run, and root-causing the `divider_intN` `FBCLK` dropout
(point 4 above), are `#100`'s items 2 and 3 — still open, still tracked
there, and still not attempted in this pass.

### Divider `FBCLK` dropout, root-caused (issue #100, item 3)

`design/divider/DESIGN.md`'s new "Measured finding (issue #98/#100)" section
answers what point 4 above left open. A standalone digital-only diagnostic —
`divider_intN` alone, driven by an **ideal** clock source at a fixed
frequency, completely decoupled from the VCO/PFD/charge pump/loop filter —
reproduces the exact failure mode: clean divide-by-25 operation through at
least 800 MHz input clock, and a complete, deterministic `FBCLK` dropout
(zero rising edges over hundreds of input cycles) at 950 MHz and above. This
is a real synchronous-counter timing-closure limit of the
`sky130_fd_sc_hd`-based borrow chain/output register (see that section for
the full per-frequency table and methodology) — **not** a cold-start reset
race, not an analog loop-dynamics artifact, and not a measurement-window
artifact, since the isolated digital testbench has none of those things:
`RESETB` releases once at the start and the clock runs clean and steady for
the rest of each run.

This closes item 3's open question ("a fundamental timing limit of the
chosen standard cells... a bug in the borrow-chain/zero-detect logic, or a
cold-start reset-release race") with a measured answer: **a fundamental
timing limit**, somewhere between 800 MHz and 950 MHz input clock — well
below the ~1.09 GHz ceiling the VCO's own sanity-check table demonstrated
and below `design/divider/DESIGN.md`'s own original (now-corrected)
plausibility claim that closure held "comfortably inside" that range.

**What this means for #98's redesign direction.** The divider's ceiling is
comfortably above the 250 MHz closed-loop lock target itself (demonstrated
clean through 800 MHz) — a locked loop is not at risk. The risk is entirely
a **cold-start transient** one: `sim/pll-lock`'s baseline record's dominant
failure signature (`VCTRL` pinned near a rail, output frequency far above
250 MHz, `FBCLK` presumably dead) is now explained end-to-end — the VCO's
very steep, wide-open tuning range (`design/vco/DESIGN.md`: ~145 MHz–
~1.09 GHz across its own demonstrated `VCTRL` span, far exceeding row 5's
DRAFT `Kvco` bound) lets an uncontrolled cold-start `VCTRL` reach the
divider's broken band before the loop has any working feedback to correct
it, at which point feedback is permanently gone and `VCTRL` has nothing
pulling it back. Two independent classes of fix follow from this, not yet
attempted:

1. **Keep the divider as-is; bound the cold-start `VCTRL` excursion**
   below ~800 MHz-equivalent via the VCO-bias/`Icp`/loop-filter levers issue
   #98 already scoped (e.g. a charge-pump current or loop-filter time
   constant that slows or clamps the initial `VCTRL` ramp so the VCO never
   transits the divider's broken band during acquisition). This does not
   touch an already-reviewed digital block's standard-cell sizing.
2. **Fix the divider's own timing closure** (faster-drive-strength cells on
   the borrow-chain/output-register critical path, a retimed/pipelined
   counter, or the dual-modulus-prescaler escalation `design/divider/
   DESIGN.md`'s "Retiming" section already named as a candidate) so the
   divider tracks the VCO's full demonstrated range regardless of what the
   loop does during acquisition.

Neither is implemented in this pass — this section is the root-cause finding
`#100` item 3 asked for, not the redesign itself. `#100`'s remaining scope
(full 45-point re-run) is only informative **after** one of the two paths
above is chosen and implemented; re-running the full grid against the
harness-only defaults change (item 1, landed) without addressing this root
cause would be expected to reproduce substantially the same failure pattern,
since the underlying mechanism (cold-start `VCTRL` transiting a digitally-
broken frequency band) is unaffected by a wider window or a startup nudge.

**A note on per-point cost, measured directly in this pass**: a single
`sim/pll-lock` point (`tt`/27 °C/1.80 V) run to completion against the new
100 µs-window/nudge defaults did not finish inside 57 minutes of wall time
on a heavily contended multi-agent host before being stopped as no longer
needed (the digital-only diagnostic above had already isolated the real
defect by then) — consistent with, and considerably more pessimistic than,
this document's own earlier "25-40 minutes" smoke-test estimate for a 30 µs
window. A full 45-point re-run at these defaults is realistically a
multi-hour-to-multi-day serial campaign on a shared host, not a
single-sitting task; `#100` item 2 should budget accordingly (dedicated/
batch execution, or parallelized across points, rather than a single
interactive run).

### The campaign was not measuring a cold start at all (issue #98)

Everything above — including this section's own two-corner diagnostics, and
`DR-004`'s startup-nudge/window reasoning — assumed that `sim/pll-lock`'s
transients begin at a power-on state. They do not, and that assumption is
now measured to be false.

`sim/harness/measure.py`'s `build_control_block` emits `tran <step> <stop>`
with no `uic`, so every point starts from ngspice's **transient operating
point**. For this closed loop that operating point is not a cold start: in
DC the ring sits at its metastable midrail equilibrium, so `CLK` is static,
the divider's `FBCLK` never toggles, the PFD's `UP`/`DN` are static, and the
charge pump's output node settles wherever the static leakage balance puts
it with only the (DC-open) loop-filter capacitors attached. Measured over
fifteen PVT points, the `VCTRL` every transient has actually been starting
from ranges across **the entire supply rail** — 1.9 µV at `ff`/−40 °C/
1.80 V, 0.900 V at `ss`/−40 °C/1.80 V, 1.601 V at `ss`/27 °C/1.98 V,
1.800 V at `fs`/125 °C/1.80 V — as a function of PVT corner, and it moves
when an unrelated node's `.ic` card is added.

Cross-referencing those starting voltages against the committed open-loop
VCO record (`sim/vco/records/20260904-163130-f3ae976.md`; its `f6eeac7`
re-qualification `sim/vco/records/20261130-070036-4154748.md` reproduces
the predecessor's six swept `VCTRL` values at every PVT point to within
0.256 %) accounts for
essentially every verdict in the current committed closed-loop baseline:
the "no oscillation" points are the ones whose operating point put `VCTRL`
at ~0 V (a genuine cold start, but with a then-3 µs window far too short to
ramp anywhere); the high-frequency "no lock" points started above the
divider's 800 MHz ceiling with the feedback path already dead, and their
reported final-window frequencies match the open-loop record's frequency at
that same control voltage to within a few percent; and **all three
"locks" started with `VCTRL` already inside the loop's pull-in range of that
corner's own 250 MHz control voltage** — the loop was initialized
approximately locked, and the reported 1.38–1.71 µs "time-to-lock" is the
lock detector's settle-plus-hold latency, not an acquisition transient.

This also explains the pattern issue #98 flagged as suspicious — that the
locking-corner set changed almost completely between records rather than
growing outward. What is fragile to small parameter shifts is not the loop's
cold-start trajectory; it is the DC operating-point solution, which has no
physical meaning here.

**Fix, landed with this section**: `sim/pll-lock/testbench/tb.json`'s
`measure.ic` now also pins the loop filter's three storage nodes discharged
— `v(xxxtop.vctrl)=0`, `v(xxxtop.cp)=0`, `v(xxxtop.xxlf.z1)=0` (`C1`'s
internal node; `C1` is 20x `C2` and 64x `C3`, so initializing only the
output node would leave the dominant capacitor arbitrarily charged).
Verified: t = 0 `VCTRL` is then exactly 0.000 V at all six corners re-probed,
the same corners that previously started between 0.900 V and 1.800 V. Full
argument, evidence tables and rejected alternatives (including why `uic` is
the wrong tool for this manifest):
`spec/decision-records/DR-005-pll-lock-cold-start-initial-conditions.md`.

**Consequence for the existing records.** Per `CLAUDE.md`'s append-only
rule the four committed `sim/pll-lock` records stay exactly as they are, and
this section does not supersede them — but their per-point verdicts are not
cold-start lock measurements, and the "1 of 45" / "3 of 45" lock counts
cited by issue #98, by `docs/chipalooza/challenge-4-proposal.md` § 6 and by
this document's own text above should be read as artifacts of the
operating-point solver until the re-run tracked in #103 lands.

### What a cold-start settling-time fix would actually have to target (#98)

With the initialization defect understood, the cold-start acquisition
problem can be stated quantitatively for the first time. Three measured
inputs, all from committed evidence or from informal probes described below:

1. **Cold-start charge-pump current.** During acquisition the divider's
   `FBCLK` is absent or far slower than `REF`, so the PFD holds `UP`
   asserted and the pump sources a near-constant current. Measured by
   driving `design/pfd-cp/`'s `pfd_cp` block open-loop (`REF` at the
   testbench's own 10 MHz stimulus, `DIV` strapped to `GND`, the `CP` node
   clamped by a DC source, averaged over 800 ns): **7.05 µA at `tt`/27 °C/
   1.80 V**, essentially flat in the pump's output-voltage compliance range
   (7.048 / 7.040 / 7.032 / 7.019 / 6.945 µA at `V(CP)` = 0.1 / 0.4 / 0.7 /
   0.9 / 1.2 V). Across PVT extremes: 4.91 µA (`ss`/−40 °C/1.62 V),
   6.50 µA (`ss`/125 °C/1.62 V), 7.08 µA (`fs`/−40 °C/1.98 V), 7.50 µA
   (`ff`/−40 °C/1.98 V) — a 1.53x spread, far tighter than the VCO's own
   2.53x `Kvco` spread. Note this is meaningfully below the 10 µA design
   point `design/loop-filter/DESIGN.md` sizes against.
2. **Loop-filter charge store.** `C1 + C2 + C3` = 207.6 + 10.42 + 3.23 =
   **221.25 pF** (`design/loop-filter/DESIGN.md`'s component table). On the
   ~10 µs timescale of acquisition all three are effectively in parallel
   (`R1·C1` = 1.09 µs, `R3·C3` = 34 ns, both short against it).
3. **Where the VCO's frequency lands per control voltage**, per corner —
   the committed open-loop VCO record
   `sim/vco/records/20261130-070036-4154748.md` (the `f6eeac7`
   re-qualification, #297) sweeps ten `VCTRL` values per PVT point.
   It supersedes `20260904-163130-f3ae976.md`. At the six shared voltages,
   the largest frequency difference is 0.256 % (rounded). The ramp table
   below uses the ten-point record for its 250 MHz crossings.

**The acquisition ramp.** `dVCTRL/dt = Icp/(C1+C2+C3)` = 22.2 mV/µs at the
slowest measured corner (`ss`/−40 °C/1.62 V) to 33.9 mV/µs at the fastest
(`ff`/−40 °C/1.98 V). Ramping from 0 V to that corner's own 250 MHz control
voltage therefore takes:

| PVT point | measured cold-start `Icp` | `dVCTRL/dt` | `VCTRL` at 250 MHz | ramp time |
|---|---|---|---|---|
| `ff`/−40 °C/1.98 V | 7.50 µA | 33.9 mV/µs | 0.870 V | 25.7 µs |
| `tt`/27 °C/1.80 V | 7.05 µA | 31.9 mV/µs | 0.869 V | 27.3 µs |
| `fs`/−40 °C/1.98 V | 7.08 µA | 32.0 mV/µs | 0.922 V | 28.8 µs |
| `ss`/125 °C/1.62 V | 6.50 µA | 29.4 mV/µs | 0.873 V | 29.7 µs |
| `ss`/−40 °C/1.62 V | 4.91 µA | 22.2 mV/µs | 0.912 V | 41.1 µs |

**Confirmed in the closed loop.** Those numbers are built from an open-loop
pump measurement and a component table, so they were checked against the
real thing: a 6 µs closed-loop transient of the committed netlist snapshot
with the corrected initial conditions in place starts at `VCTRL` = 0.0000 V
and ramps linearly — 0.0517 V at 0.6 µs, 0.1282 V at 3 µs, 0.2237 V at 6 µs
— i.e. **31.8 mV/µs measured at `tt`/27 °C/1.80 V against 31.9 mV/µs
predicted**, a 0.3 % agreement between two independent measurements. The
same run at `sf`/125 °C/1.80 V (the corner whose operating point previously
started `VCTRL` at 1.790 V) likewise starts at exactly 0.0000 V and ramps at
37.3 mV/µs. Both runs completed in about 7 minutes of wall time — the ring
is off for the whole window, so there is no GHz-rate oscillation to resolve,
which is worth knowing when budgeting the full re-run: a genuine cold-start
point is cheap for its first ~25 µs and only becomes expensive once the ring
starts.

A longer single-corner attempt in the same pass — `tt`/27 °C/1.80 V out to
45 µs, i.e. past the predicted 27.3 µs lock point — reached only ~8 µs of
simulated time in about an hour of wall clock and was lost before finishing.
That run shared a heavily contended multi-agent host with up to eight other
ngspice processes for most of its life, so it is a **contention-inflated
lower bound on throughput, not a clean per-point cost measurement**; read it
alongside the 57-minutes-and-unfinished figure recorded above rather than as
a refinement of it. The actionable form for #103 is the shape rather than
the number: acquisition is cheap while the ring is off and expensive once it
starts, so per-point cost is dominated by however much simulated time
follows the ~25 µs mark, and points should be run with dedicated cores
rather than packed onto a shared host.

This is a **hard floor** on cold-start lock time — no loop can lock before
its control node has been charged to the voltage the lock frequency needs.
It is 26–41 µs, versus `spec/target-spec.md` row 8's DRAFT `< 100 µs`
budget: the design fits, but with only 2.4x margin at the worst measured
corner, and the campaign's original 3 µs window was 9–14x too short to have
ever observed a lock. It also directly quantifies the mechanism #81
hypothesized: #95's `C1` re-size (53.25 pF → 207.6 pF) multiplied this
acquisition ramp by ~3.7x.

**The capture window.** The ramp does not stop at 250 MHz — it keeps going
until the loop captures. `design/divider/DESIGN.md` measures the divider
clean through 800 MHz and completely dead at 950 MHz, and once `FBCLK` dies
the loop has no feedback and `VCTRL` runs to the rail irrecoverably. So the
loop has exactly the `VCTRL` interval between its own 250 MHz point and its
own 800 MHz point to capture in. Log-interpolating the committed open-loop
ten-`VCTRL` VCO record (`sim/vco/records/20261130-070036-4154748.md`) at all
45 ratified PVT points:

| Corner | T (°C) | VDD (V) | `VCTRL` @ 250 MHz | `VCTRL` @ 800 MHz | capture window ΔV | f at `VCTRL` = VDD* |
|---|---|---|---|---|---|---|
| tt | −40 | 1.62 | 0.883 | 1.594 | 0.710 | 806 MHz |
| tt | −40 | 1.80 | 0.883 | 1.153 | 0.270 | 1182 MHz |
| tt | −40 | 1.98 | 0.888 | 1.116 | 0.227 | 1614 MHz |
| tt | 27 | 1.62 | 0.863 | 1.525 | 0.662 | 828 MHz |
| tt | 27 | 1.80 | 0.869 | 1.196 | 0.327 | 1126 MHz |
| tt | 27 | 1.98 | 0.881 | 1.153 | 0.273 | 1470 MHz |
| tt | 125 | 1.62 | 0.849 | 1.597 | 0.748 | 807 MHz |
| tt | 125 | 1.80 | 0.865 | 1.316 | 0.451 | 1038 MHz |
| tt | 125 | 1.98 | 0.882 | 1.252 | 0.370 | 1295 MHz |
| ff | −40 | 1.62 | 0.856 | 1.230 | 0.373 | 931 MHz |
| ff | −40 | 1.80 | 0.861 | 1.082 | 0.222 | 1365 MHz |
| ff | −40 | 1.98 | 0.870 | 1.071 | **0.201** | 1814 MHz |
| ff | 27 | 1.62 | 0.835 | 1.251 | 0.416 | 949 MHz |
| ff | 27 | 1.80 | 0.848 | 1.116 | 0.268 | 1278 MHz |
| ff | 27 | 1.98 | 0.863 | 1.106 | 0.243 | 1651 MHz |
| ff | 125 | 1.62 | 0.826 | 1.344 | 0.518 | 903 MHz |
| ff | 125 | 1.80 | 0.846 | 1.198 | 0.352 | 1139 MHz |
| ff | 125 | 1.98 | 0.866 | 1.183 | 0.317 | 1465 MHz |
| ss | −40 | 1.62 | 0.912 | never within the rail | 0.708 (to the rail) | 696 MHz |
| ss | −40 | 1.80 | 0.907 | 1.282 | 0.376 | 1034 MHz |
| ss | −40 | 1.98 | 0.910 | 1.169 | 0.260 | 1430 MHz |
| ss | 27 | 1.62 | 0.890 | never within the rail | 0.730 (to the rail) | 719 MHz |
| ss | 27 | 1.80 | 0.891 | 1.345 | 0.454 | 994 MHz |
| ss | 27 | 1.98 | 0.899 | 1.224 | 0.325 | 1316 MHz |
| ss | 125 | 1.62 | 0.873 | never within the rail | 0.747 (to the rail) | 719 MHz |
| ss | 125 | 1.80 | 0.884 | 1.471 | 0.588 | 924 MHz |
| ss | 125 | 1.98 | 0.898 | 1.337 | 0.439 | 1186 MHz |
| sf | −40 | 1.62 | 0.855 | never within the rail | 0.765 (to the rail) | 765 MHz |
| sf | −40 | 1.80 | 0.852 | 1.134 | 0.282 | 1152 MHz |
| sf | −40 | 1.98 | 0.858 | 1.084 | 0.226 | 1613 MHz |
| sf | 27 | 1.62 | 0.828 | 1.563 | 0.736 | 815 MHz |
| sf | 27 | 1.80 | 0.834 | 1.167 | 0.333 | 1123 MHz |
| sf | 27 | 1.98 | 0.846 | 1.119 | 0.272 | 1479 MHz |
| sf | 125 | 1.62 | 0.805 | 1.533 | 0.727 | 825 MHz |
| sf | 125 | 1.80 | 0.824 | 1.258 | 0.434 | 1056 MHz |
| sf | 125 | 1.98 | 0.845 | 1.191 | 0.347 | 1326 MHz |
| fs | −40 | 1.62 | 0.914 | 1.506 | 0.593 | 831 MHz |
| fs | −40 | 1.80 | 0.914 | 1.182 | 0.268 | 1193 MHz |
| fs | −40 | 1.98 | 0.922 | 1.150 | 0.228 | 1614 MHz |
| fs | 27 | 1.62 | 0.894 | 1.538 | 0.644 | 825 MHz |
| fs | 27 | 1.80 | 0.901 | 1.247 | 0.347 | 1111 MHz |
| fs | 27 | 1.98 | 0.916 | 1.194 | 0.278 | 1483 MHz |
| fs | 125 | 1.62 | 0.887 | never within the rail | 0.733 (to the rail) | 784 MHz |
| fs | 125 | 1.80 | 0.900 | 1.370 | 0.470 | 1001 MHz |
| fs | 125 | 1.98 | 0.920 | 1.313 | 0.393 | 1267 MHz |

*Each row uses the ten swept `(VCTRL, f)` pairs for that PVT point from
`sim/vco/records/20261130-070036-4154748.md`. The sweep voltages are
0.8, 0.9, 0.95, 1.0, 1.05, 1.10, 1.15, 1.2, 1.4 and 1.6 V. Between
adjacent voltages, the calculation interpolates ln(f) linearly in `VCTRL`.
The last column estimates the rail frequency by extrapolating the top
segment beyond 1.6 V. At the five PVT points marked "never within the
rail", even the extrapolated frequency is below 800 MHz. Their ΔV runs
from the 250 MHz crossing to the rail.*

The same calculation on the six-point predecessor,
`sim/vco/records/20260904-163130-f3ae976.md`, reproduces all 45 rows of
the earlier table. Adding 0.95, 1.05, 1.10 and 1.15 V (#583) resolves
more of the tuning curve. Across the two records, 38 of 45 rows change.
The 250 MHz crossing moves by at most 3 mV and the 800 MHz crossing
by −28 to +3 mV. At 19 of the 40 points that reach 800 MHz, the crossing
fell between 1.0 and 1.2 V, where the six-point chord across the concave
curve overestimated the voltage needed.

At `ff`/−40 °C/1.98 V, the narrowest window is **0.201 V**, or **5.9 µs**
at that corner's ramp rate of 33.9 mV/µs. DR-005 cites the six-point
predecessor's 0.222 V and 6.5 µs at this corner. The tables in this
section supersede those figures for future `Kvco` sizing under #98 and
#103. The next narrowest windows are 0.222 V at `ff`/−40 °C/1.80 V and
0.226 V at `sf`/−40 °C/1.98 V.

The earlier “over 50 µs” estimate applies to the ramp from cold start
(0 V) to the rail, assuming the ramp rate stays constant. Two corners
with measured pump current illustrate the distinction. At
`ss`/125 °C/1.62 V (29.4 mV/µs), the 0.747 V window takes 25.4 µs to
traverse, and the full 1.62 V ramp takes 55 µs. At `ss`/−40 °C/1.62 V
(22.2 mV/µs), the 0.708 V window takes 31.9 µs and the full ramp takes
73 µs. The widest voltage window is 0.765 V at `sf`/−40 °C/1.62 V.
Using that tabulated width and the slowest measured rate (22.2 mV/µs)
gives 34.5 µs. That corner's own ramp rate is unknown. The ramp table
covers five corners, and the closed-loop check gives a sixth rate at `sf`/125 °C/1.80 V (37.3 mV/µs).

Counting rows with `f` at `VCTRL` = VDD above 800 MHz gives **40 of 45**
PVT points. At each of those points, failure to capture inside the window
is unrecoverable. The other five are the “never within the rail” rows.

**Which design levers actually move this, and which do not.** Working from
`design/loop-filter/DESIGN.md`'s own sizing derivation, `C1 = Icp·Kv·
sec(φm)/(2π·N·ωc²)` with `Kv = 2π·Kvco`, so the acquisition ramp time is

```
t_ramp = V_op · C1 / Icp = V_op · Kvco · sec(φm) / (N · ωc²)
```

— **`Icp` cancels**. Raising the charge-pump current does not shorten
cold-start acquisition at all, as long as the loop filter is re-sized to
hold loop bandwidth and phase margin fixed, because `C1` scales with `Icp`
by construction. The same cancellation makes the individual loop-filter
component values non-levers: they are outputs of `(Icp, Kvco, N, f_c, φm)`,
not free parameters. That rules out two of the three directions issue #98
named. What is left:

- **`Kvco` (linear).** The only unconstrained lever, and it improves three
  independent things at once: it shortens the acquisition ramp
  proportionally, it *widens* the capture window (a gentler tuning slope
  puts more `VCTRL` between the 250 MHz point and the 800 MHz cliff), and it
  shrinks the 2.53x loop-gain spread `design/loop-filter/DESIGN.md` is
  currently paying 3.7x capacitor area to absorb. `spec/target-spec.md`
  row 5 already carries an instruction to re-derive a `Kvco` bound, and
  `design/vco/DESIGN.md` already names the sizing levers (longer tail-device
  `L`, source degeneration, or a narrower usable `VCTRL` range).
- **`ωc` (quadratic)** — but row 6 caps it at `f_ref/10`, and
  `design/loop-filter/DESIGN.md`'s worst-corner crossover already sits ~8 %
  under that ceiling. Essentially no headroom.
- **`N` (linear)**, and the divider's own timing closure (#107) as an
  independent way to remove the 800 MHz cliff rather than avoid it.

**Not attempted here, and why.** No sizing change is made in this pass. A
`Kvco` re-size is a real design change, and this issue's own acceptance
criteria require any design change to be substantiated by a fresh full
45-point `sim/pll-lock` re-run — which must in turn run against the
corrected initialization this section lands, not against the defective one
every existing record was produced under. The correct order is: land the
initialization fix (this pass), re-run the grid (#103), then argue a `Kvco`
target against that record. Sizing a VCO against the existing evidence would
be tuning against a measurement artifact.

## No spec edits

Nothing in `spec/target-spec.md` is edited by this issue. All DRAFT rows
(2, 4, 5, 6, 7, 9, 10, 13, 14, 17, 18) referenced by any block's own
`DESIGN.md` stay DRAFT; the discussion above is design-time wiring
rationale, not a ratification. Any change to those rows still requires its
own decision record (`spec/decision-records/DR-NNN`), argued on its own
merits, per `CLAUDE.md`.

## Files

- `top.sch` — top-level schematic (4 hierarchical block instances: `pfd_cp`,
  `loop_filter`, `vco_ring5`, `divider_intN`; no new active/passive devices),
  wired per the topology table above using this repo's established
  net-label convention.
- `top.sym` — block symbol (`VDD`, `GND` inout; `REF`, `RESETB`,
  `NSEL0`..`NSEL5` in; `CLK` out), generated for consistency with the
  per-block convention (`design/README.md`) in case a future higher-level
  schematic (e.g. a closed-loop testbench, #23) needs to instantiate the
  whole PLL hierarchically — not instantiated anywhere in this issue's own
  scope.
- `netlist/top.spice` — connectivity-only netlist snapshot, generated and
  verified per the command in `../README.md`; expands the full four-block
  hierarchy (`pfd_cp` 60 devices, `loop_filter` 5 devices, `vco_ring5` 26
  devices, `divider_intN` 29 standard-cell instances).

## Verification performed for this issue

- `xschem -n -q -x --rcfile sim/xschemrc design/top/top.sch -o
  design/top/netlist` — exits 0, no stdout/stderr output (no netlister
  errors or warnings). The resulting `top.spice` shows the top-level
  `.subckt top VDD GND REF RESETB NSEL0 NSEL1 NSEL2 NSEL3 NSEL4 NSEL5 CLK`
  instantiating all four blocks with the exact connectivity in the topology
  table above:
  ```
  XXPFDCP VDD GND REF FBCLK CP pfd_cp
  XXLF CP GND VCTRL loop_filter
  XXVCO VDD GND VCTRL CLK vco_ring5
  XXDIV VDD GND CLK RESETB NSEL0 NSEL1 NSEL2 NSEL3 NSEL4 NSEL5 FBCLK divider_intN
  ```
  confirming: `pfd_cp.CP` -> `loop_filter.CP`; `loop_filter.VCTRL` ->
  `vco_ring5.VCTRL`; `vco_ring5.CLK` -> both the top-level `CLK` output and
  `divider_intN.CLK` (the feedback tap); `divider_intN.FBCLK` ->
  `pfd_cp.DIV` (closing the loop); and each block's own internal 60/5/26/29
  device expansion is unchanged from its own standalone netlist snapshot.
- The symbol (`top.sym`) was checked the same way the four sibling blocks'
  own `DESIGN.md`s document: instantiating it from a throwaway top-level
  schematic (not committed) and confirming xschem descends into `top.sch`
  and expands the full four-block hierarchy under the instance call
  `X<name> VDD GND REF RESETB NSEL0 NSEL1 NSEL2 NSEL3 NSEL4 NSEL5 CLK top`
  — i.e. the symbol's pin order matches the schematic's pin declaration
  order and hierarchical instantiation nets correctly. (The same
  throwaway-instantiation check reproduces the same nonzero `xschem` exit
  code (`10`) `design/pfd-cp/DESIGN.md`, `design/loop-filter/DESIGN.md`, and
  `design/vco/DESIGN.md` each already document and attribute to a dangling
  top-level `ipin`/`opin` port structure in this checker pattern, common to
  all sibling blocks checked this way, not a defect specific to this new
  symbol.)

## Issue #44: divider standard-cell instance names broke ngspice, fixed

The first time anyone actually pointed ngspice at this netlist (while
building #23's `sim/pll/testbench/tb_pll.sch`), the run failed immediately:
29 `sky130_fd_sc_hd__*` standard-cell instances inside
`design/divider/divider_intN.sch` were named with plain descriptive names
(`CNT0`, `LDMUX0`, `QINV0`, `DECXOR1`, `BORAND2`, `ZDET`, `FBFF`, ...) that
collide with SPICE's implicit element-type-by-first-letter convention (`C`
is a capacitor prefix, `L` an inductor, `Q` a BJT, `D` a diode, `B` a
behavioral source, `Z` a MESFET, `F` a CCCS), instead of the `X` prefix
SPICE requires for a subcircuit call — `mal formed B source instance`,
`warning, can't find model`, and `unknown parameter` errors, all traced to
this issue.

`xschem`'s netlister does not enforce SPICE's device-type-by-prefix rule, so
this defect was invisible to every netlisting-only check this document and
`design/divider/DESIGN.md` previously recorded — this document's own
"Verification performed" section above only ever ran `xschem -n -q -x`, not
ngspice, against `top.spice`, so it could not have caught this.

**Fixed by #44**: all 29 instances in `design/divider/divider_intN.sch`
renamed with an `X` prefix (pure instance-name rename, no connectivity,
pin-order, or device change); `design/divider/netlist/divider_intN.spice`
and this directory's `netlist/top.spice` regenerated from the updated
schematic via the same `xschem -n -q -x` command above (still exits 0). A
diff of the regenerated `top.spice` against its pre-fix version shows only
the instance-name column changing for the 29 renamed lines (identical
nodes, identical `sky130_fd_sc_hd__*` subcircuit calls, identical pin
order) plus the expected `sch_path`/`sym_path` comment lines (these always
reflect the absolute path of whichever machine/worktree last ran the
netlister — not a content change).

**ngspice verification (ad hoc, not a `sim/` evidence record)**: copied
`sim/pll/testbench/tb_pll.sch` (from the in-flight #23 PR) into a scratch
directory, netlisted it against this fixed `design/top/top.sch` with the
same `xschem -n -q -x --rcfile sim/xschemrc` invocation, added the
`sky130_fd_sc_hd` PDK spice deck (`libs.ref/sky130_fd_sc_hd/spice/sky130_fd_sc_hd.spice`)
alongside the existing `sky130.lib.spice tt` corner include, and ran
`ngspice -b` with a `.control run .endc` block. The transient (`.tran 50p
200n`) ran to completion (`ngspice` exit 0); grepping the run log for `mal
formed`, `can't find model`, and `unknown parameter` found none. This
confirms the closed-loop netlist is simulatable end to end post-fix — it is
not a lock-time, frequency, or jitter claim, and it does not replace the
`sim/pll/` evidence record #23 is responsible for minting.

## `sim/pll/testbench/tb_pll.sch` was still missing the stdcell include (issue #52)

The ad hoc verification above added the `sky130_fd_sc_hd` PDK spice deck to
its own **scratch copy** of `tb_pll.sch` — that addition never landed in the
committed testbench. `sim/pll/testbench/tb_pll.sch` (the real, committed
manifest #23's own evidence record ran against) kept only the primitive-device
`.lib .../sky130.lib.spice tt` include, which does not define the
`sky130_fd_sc_hd__*` subcircuit bodies `design/divider/divider_intN.sch`
instantiates — so the committed testbench still failed with `Error: unknown
subckt: ... sky130_fd_sc_hd__dfrtp_2` even after #47's X-prefix fix, and
`sim/pll/records/20260819-061455-f61b6d4.md` (0/27 FAIL) is stale evidence of
that gap, not of #47's own defect. Fixed by issue #52: `.include
$::SKYWATER_STDCELLS/sky130_fd_sc_hd.spice` added to `tb_pll.sch`'s own
`MODELS` code block (the same `$::SKYWATER_STDCELLS` xschemrc variable the
PDK's own `libs.tech/xschem/xschemrc` already defines) — see
`sim/pll/records/` for the re-run that supersedes the stale FAIL record.

The #52 re-run (`sim/pll/records/20260819-123508-fe0e6df.md`, open_pdks
`c6d73a3`) showed 17/27 points PASS. Its remaining 10 failed in two ways,
both traced in the raw per-point logs rather than left unexplained: 6
exceeded this manifest's 300 s per-point timeout (the transient makes very
slow progress rather than erroring out), and 4 hit an ngspice
numeric-overflow error (`Error: <huge value>, 2 out of range for ^`) inside
a loop filter resistor's body-diode model — `b.xxxtop.xxlf.xr1.brbody` (R1)
in two of the per-point logs (`ff`/27 °C/1.80 V, `tt`/−40 °C/1.62 V) and
`b.xxxtop.xxlf.xr3.brbody` (R3) in the other two (`ff`/125 °C/1.62 V,
`ss`/−40 °C/1.80 V) — i.e. `VCTRL` (or an adjacent loop-filter node) was
being driven to a bias extreme outside that primitive device model's
well-conditioned range.

That record is superseded, not edited: the standing record is
`sim/pll/records/20261201-113841-7477182.md`, the same manifest re-qualified
under the re-pinned open_pdks `f6eeac7` on the batch fleet (#297, job
`klt-sim-a95853b46a15`). It is **still a FAIL, and recorded as one: 43/45
points PASS.** No point timed out (longest deck 38.6 s against the 300 s
budget), and the two failures are the predecessor's overflow class, now both
in R3 (`b.xxxtop.xxlf.xr3.brbody`: `tt`/−40 °C/1.80 V and `fs`/27 °C/1.98 V).
The pass count is **not** a like-for-like movement: the standing record runs
the manifest's declared 45-point grid (five corners) where the predecessor
ran 27 (three), on a DUT that has since gained the re-sized loop filter
(#95), the reworked `divider_intN` and the buffered `CLK` stage (DR-008),
with ngspice 47 on the fleet against ngspice 46 locally — the predecessor's
ten FAILs all PASS, one predecessor PASS now FAILs, and one of the 18 new
`sf`/`fs` points FAILs. The manifest cites no spec row and states no
tolerance, so there is no ratified bound to miss, and nothing in it is
attributed to `open_pdks`.

That record is superseded in turn, not edited (#782): the standing record
is `sim/pll/records/20261207-185536-2577c2e.md`, the same manifest with
`DR-005`'s four `.ic` discharged-cold-start cards added to `tb_pll.sch`'s
own `MODELS` block beside its `.tran` card, run on the batch fleet (job
`klt-sim-72c647392d7d`). It is **PASS, 45/45 points**, with zero `Error:`
lines — the campaign's first grid with no solver-abort row. It stays a
plumbing verdict about the harness, not about the loop: `CLK` is flat
for the whole 200 ns window at every point, now from the physical
discharged start (near 0 V) rather than a solver-chosen operating point
(the VDD rail at the two probed corners). Measured cost of the cards:
each deck takes 76–160 s on the fleet against ≤ 38.6 s before, inside the
300 s budget, and dynamic gmin stepping still occurs at 28 of the 45
points (a `Note:`, not an `Error:`); neither is explained here.

The overflow failure mode was read as consistent with the open
`Icp`/loop-filter/`Kvco` coordination gap described below (the
`sim/pll-lock` cold-start lock campaign) rather than with a new testbench
or harness defect: this testbench's 200 ns window captures the loop in
its initial, uncontrolled transient, which is exactly where an
under-damped or badly-conditioned loop would produce large swings and
slow convergence. **That reading is refuted for the two overflow points
of the superseded record (#782)**: a paired single-corner A/B on their
exact stored decks reproduced both `Error:` lines and values
byte-identically without initial-condition cards and removed them with
`DR-005`'s four, and under line-buffered stdout the line precedes all
transient output — it is the t=0 operating-point solve diverging in a
Newton iteration through R3's behavioural body (the same artefact #633
measured for `sim/pll-lock-25mhz`), not a `VCTRL` bias extreme the
circuit reaches during the transient. The predecessor's four overflow
points (`c6d73a3`, R1 and R3) were not re-probed and are not re-attributed
here. The coordination gap itself is a separate, still-open matter with
its own evidence in the `sim/pll-lock` section below; this 200 ns window
was never evidence for it. Reconciling that gap remains out of scope for
the testbench issues (#52, #782: measurement/campaign work only, no block
redesign) — see the `sim/pll-lock` section below for the tracking
context.

## `sim/pll-lock` (issue #52): the closed loop does not lock within a few
microseconds of cold start, at the corners run so far

A new sibling testbench, `sim/pll-lock/testbench/tb_pll_lock.sch` +
`sim/harness/measure.py`'s injected `.control`-block analysis, drives this
same closed loop from a cold start (RESETB power-on, `VCTRL` starting
wherever the loop filter's own initial condition lands) for several
microseconds instead of #23's 200 ns plumbing window, and measures whether
`CLK` locks to `N * Fref` = 250 MHz. The first committed record
(`sim/pll-lock/records/20260819-122135-fe0e6df.md`, a 3-point tt/ss/ff
subset at 27 °C/1.80 V — the full PVT grid is deferred to a follow-up issue
given the per-point simulation cost observed in this environment) shows:

- **tt**: `CLK` never oscillates within the 3 µs window at all — consistent
  with `VCTRL` still ramping up from a discharged loop filter capacitor
  toward the VCO's own documented ~0.8 V oscillation threshold
  (`design/vco/DESIGN.md`), not yet having crossed it.
- **ss**: `CLK` does oscillate, but at 941 MHz — far above the 250 MHz
  target — and never settles into the lock tolerance band within the window.
- **ff**: the point exceeded this manifest's per-point simulation timeout
  before finishing.

This is exactly the "Coordination note" gap above made visible in
simulation: `Icp` (charge-pump current) vs. the loop filter's `R`/`C` sizing
vs. the VCO's `Kvco` were each sized in their own block's issue without a
closed-loop time-constant check, and that gap plausibly shows up here as
"lock takes longer than a few microseconds" (or does not happen within this
window at all) rather than as a netlisting or convergence defect. This
observation is evidence for a future decision record / design issue against
spec rows 6 (loop bandwidth) and 8 (lock time) — reconciling the
`Icp`/loop-filter/`Kvco` coordination gap is explicitly **not** done by
issue #52 (its own Non-goals section: measurement/campaign work only, no
block redesign).

## Row 9 (period jitter): the design-attributable budget at the Monte Carlo base point (issue #202)

`sim/pll-lock-mc/records/20260924-222341-a9375a5.md` measured 1.584 %,
1.851 % and 3.073 % period jitter on its three locked draws, against ratified
row 9's 1.0 % bound (`DR-006`). Issue #202 names **VCO sensitivity to `VCTRL`
ripple** as "a plausible first suspect … but nothing in this repo has measured
it yet, so treat that as a hypothesis to test rather than a diagnosis."

This section tests that hypothesis from the design side, by converting row 9
into the control-node and supply-node disturbance budgets it implies at that
campaign's own operating point. It introduces no new measurement: every input
is read out of a committed record, and the arithmetic is shown so a reader can
re-derive it. It is the design-side companion to `sim/integrator-floor`
(issue #202 / PR #209), which attacked the same question from the simulator's
side.

**Outcome, stated up front.** The control node *is* the binding path, by about
10x over the supply — so #202 named the right node. But the loop cannot source
anything like the ripple a 1.5–3.1 % figure needs, so the named mechanism was
never the cause of those misses, and the superseding campaign
(`sim/pll-lock-mc/records/20260925-224917-3a2dd6e.md`, issue #202 / PR #211)
confirms it: the identical five seeds at corrected integrator settings lock
5/5 and meet row 9 5/5, at 0.554–0.717 %. **No netlist is changed.** What the
budget below adds that the record does not is the *margin*: 0.554–0.717 %
against a 1.0 % bound is 1.4–1.8x, at one PVT point, on a conversion that is
linear in a tuning slope varying ~2.5x across the ratified grid.

### The operating point, from committed evidence

The Monte Carlo base point is `tt`/125 °C/1.80 V, `N` = 25 against a 10 MHz
reference, so `f_out` = 250 MHz and one reference period spans 25 output
cycles. `sim/vco/records/20261130-070036-4154748.md` measures the open-loop
ring at exactly that (corner, temperature, supply):

| `VCTRL` | `f_out` |
|---|---|
| 0.800 V | 163.8 MHz |
| 0.900 V | 314.7 MHz |

- **Local tuning slope** (the one a small ripple sees, *not* the record's own
  endpoint-to-endpoint summary of 975.6 MHz/V over 0.800–1.600 V, which
  averages in the compressed top of the range):
  `Kvco = (314.7 − 163.8) MHz / 0.100 V` = **1509 MHz/V**.
- **Control voltage at the 250 MHz lock point**, log-interpolated between
  those two measured points: **0.865 V** — consistent with the 0.869 V this
  document's own cold-start table lists for `tt`/27 °C/1.80 V.
- **Supply pushing at that bias**, from
  `sim/vco-supply-pushing/records/20261130-070617-4154748.md`'s derived
  `S_span` column at `tt`/125 °C (−77.7 %/V at `VCTRL` = 0.800 V, −49.3 %/V at
  0.900 V), linearly interpolated to 0.865 V: **−59.3 %/V**.

### Row 9 restated as two disturbance budgets

Both disturbance paths are slow compared with the output period — the loop's
own self-generated ripple is at `f_ref` = 10 MHz, i.e. one cycle per 25 output
cycles — so consecutive output periods follow the instantaneous frequency and
the measured period-jitter figure is, to first order, the RMS *fractional
frequency* deviation:

```
sigma_T / T  ~=  sigma_f / f  =  ( Kvco * sigma_VCTRL  +  f * S * sigma_VDD ) / f
```

Setting each path alone to consume the whole 1.0 % bound gives the budget for
that path (pk-pk figures assume an approximately sinusoidal ripple at `f_ref`,
`pk-pk = 2*sqrt(2) * RMS`):

| Path | Sensitivity | Row-9 budget, RMS | Row-9 budget, pk-pk |
|---|---|---|---|
| `VCTRL` ripple | `Kvco` = 1509 MHz/V | **1.66 mV** | **4.69 mV** |
| `VDD` ripple | `S` = 59.3 %/V | **16.9 mV** | **47.7 mV** |

**The control node is the binding path, by an order of magnitude** — about
10x tighter than the rail. That much of issue #202's hypothesis is confirmed:
if this design ever misses row 9 for a reason inside the loop, `VCTRL` ripple
is where to look first, not the supply. `sim/loop-ripple`'s manifest (issue
#166, **unrun** — no records exist under `sim/loop-ripple/records/`) measures
exactly the two quantities these two budgets are written in, which is what
would close this budget with a number instead of leaving it a bound.

### What the recorded misses would require

Scaling the `VCTRL` row linearly, the superseded record's three figures
correspond to:

| Recorded period jitter | Implied `VCTRL` ripple, pk-pk |
|---|---|
| 1.584 % (trial 2) | 7.4 mV |
| 1.851 % (trial 3) | 8.7 mV |
| 3.073 % (trial 5) | 14.4 mV |

Against the committed loop-filter component values (`R1` = 5235 Ω,
`C1` = 207.6 pF, `C2` = 10.42 pF, `R3`/`C3` pole at 4.71 MHz, i.e.
`R3*C3` = 34 ns) and `Icp` = 10 µA, a hand check of whether the loop can even
produce that much (order-of-magnitude, not a measurement):

- On the timescale of a lock-state PFD pulse `C1` is a short (`R1*C1` = 1.09 µs),
  so the step at `CP` during a pulse is at most `Icp*R1` = **52 mV** — less,
  once `C2` is allowed to slow it.
- The `R3`/`C3` stage averages a pulse of width `t_p << R3*C3` down by roughly
  `t_p / (R3*C3)`, so putting 14.4 mV pk-pk on `VCTRL` needs `t_p` ~ 9.4 ns,
  and 7.4 mV needs ~4.8 ns.
- 9.4 ns of a 100 ns reference period is a **34° static phase error** every
  reference cycle, in lock; 4.8 ns is 17°. A type-II charge-pump loop in lock
  emits reset-delay-width pulses, not tens of degrees of standing error.

So the loop's own reference spur is roughly an order of magnitude short of
explaining the recorded figures, and the supply path is two orders short.
**The named suspect does not account for a 1.5–3.1 % miss.** That is an
independent, design-side corroboration of what `sim/integrator-floor`
(PR #209) measured from the simulator's side: at the tolerances the superseded
record ran under, a ring with *zero* true jitter by construction reported
1.543 % — more than the whole row-9 budget. PR #209 also reports (in its
description, as an uncommitted diagnostic rather than a `sim/` record) 0.77–
1.05 mV pk-pk of `VCTRL` ripple in the closed loop, which is 16–22 % of the
4.69 mV budget above and lands in the same place this derivation does.

### Checked against the superseding record

`sim/pll-lock-mc/records/20260925-224917-3a2dd6e.md` (issue #202 / PR #211)
re-ran the identical five seeds at the corrected integrator settings and
**passed 5/5**, with all five draws locking and all five meeting row 9:

| Trial | Period jitter | Implied `VCTRL` ripple, pk-pk (this section's conversion) | Fraction of the row-9 budget |
|---|---|---|---|
| 1 | 0.554 % | 2.60 mV | 55 % |
| 2 | 0.669 % | 3.14 mV | 67 % |
| 3 | 0.717 % | 3.36 mV | 72 % |
| 4 | 0.633 % | 2.97 mV | 63 % |
| 5 | 0.600 % | 2.81 mV | 60 % |

Three things follow, and the third is the honest caveat.

1. **The prediction held in direction and order of magnitude.** This section
   said the loop's own disturbance is worth a few tenths of a percent, not
   1.5–3.1 %. The measured figures are 0.554–0.717 %.
2. **But the margin is 1.4–1.8x, not the 4–6x the uncommitted #209 ripple
   probe implied.** Row 9 is met, and it is met with more than half of its
   budget already spent. This is a transient simulation with no device noise
   sources, and the `VDD` in this testbench is an ideal source, so essentially
   the whole measured figure is deterministic disturbance reaching `VCTRL` —
   the path this section identifies as binding.
3. **Inverting the conversion does not reproduce #209's probe, and that gap is
   not resolved here.** 0.554–0.717 % implies ≥2.6–3.4 mV pk-pk of effective
   control-node disturbance (≥, because the pk-pk column assumes a sinusoid and
   a pulse-shaped ripple has a higher crest factor for the same RMS), against
   the 0.77–1.05 mV pk-pk PR #209 reports. The two disagree by 2.5–4.4x, so
   either the ripple is larger than that uncommitted probe measured, or part of
   the measured jitter arrives by a path this two-term budget does not model.
   `sim/loop-ripple` (issue #166) measures the `VCTRL` pk-pk figure directly
   and is what settles it; until it runs, the budget above is a bound and the
   0.77–1.05 mV figure is an uncommitted probe, and neither is a measurement of
   this loop's in-lock ripple on the record.

**The margin does not transfer off this point.** The campaign samples one PVT
point, and the conversion is linear in the *local* tuning slope, which
`sim/vco`'s 45-point record measures as varying by ~2.5x across the ratified
grid (692–1751 MHz/V endpoint-to-endpoint). A draw at a steeper point converts
the same ripple into proportionally more jitter, and 1.4–1.8x is not a large
enough margin to assume that survives. That is `sim/pll-lock`'s PVT half
(issue #103), not this campaign's.

### The lever, if design margin is needed: `Kvco`

Both budgets above, and the loop's two other known closed-loop weaknesses,
move on the *same* parameter — and it is the one this repo has already
identified twice as the only lever with real headroom:

| Quantity | Dependence on `Kvco` | Where it is already recorded |
|---|---|---|
| Row-9 `VCTRL`-ripple budget | `sigma_VCTRL <= 0.01 * f / Kvco` — **inversely** proportional | this section |
| Cold-start acquisition time | `t_ramp = V_op * Kvco * sec(phi_m) / (N * omega_c^2)` — **linear**; `Icp` and the individual `R`/`C` values cancel exactly | `design/loop-filter/DESIGN.md`, "Cold-start acquisition time: measured, and why `Icp` is not a lever" |
| Capture window before the divider's 800 MHz cliff | widens as the slope flattens (minimum 0.201 V on the ten-`VCTRL` record, previously 0.222 V on its six-point predecessor) | this document, "What a cold-start settling-time fix would actually have to target" |
| Loop-gain spread the fixed filter must absorb | 2.53x today (692–1751 MHz/V) | `design/loop-filter/DESIGN.md`, "Choosing a single `Kvco` for a fixed filter" |

`design/vco/DESIGN.md` already names the implementation levers for a gentler
slope (longer tail-device `L`, source degeneration, a narrower usable `VCTRL`
range) and already records, under its issue-#98 update, that `Kvco` is "the
only lever with real headroom". **This section adds row 9 to that list, with the
arithmetic behind it; it does not change `vco_ring5.sch`.**

### Why no netlist is changed by issue #202

Three reasons, in order of weight:

1. **There is no measured design defect.** Every figure that motivated #202
   was taken at ngspice's default tolerances, where the campaign's own null
   control reports more than the entire bound (`sim/integrator-floor`).
   `sim/pll-lock-mc/testbench/tb.json` now declares `.options reltol=1e-4` and
   a 20 ps dump grid, and the superseding campaign under those settings
   (`20260925-224917-3a2dd6e`) **passes row 9 on 5 of 5 draws**. Changing a
   netlist that meets its ratified row, to fix a miss that turned out to be
   the simulator's, would be a claim without a testbench — which `CLAUDE.md`
   forbids — and would invalidate every other committed campaign in the repo.
2. **The budget above says the named mechanism was never the one.** A 2–3x
   miss needs 7–14 mV pk-pk on `VCTRL`; the loop cannot source it in lock.
3. **A `Kvco` re-size is not a local edit.** `R1`/`C1`/`C2`/`R3`/`C3` are
   *outputs* of `(Icp, Kvco, N, f_c, phi_m)`, so a new slope re-derives the
   whole loop filter, and the evidence chain that would have to be re-run
   behind it is `sim/vco` (45 points), `sim/loop-ac` (21 points x 4 loop-gain
   points), `sim/vco-supply-pushing` (45 points), `sim/pll-lock` (issue #103),
   `sim/pll-lock-mc` itself, and the `layout/` + `signoff/` chain that sits on
   the ring's geometry. That is the right price to pay for a measured miss and
   the wrong one to pay for an unmeasured one.

**Relationship to issues #159 and #166** (both open, both about the VCO's
supply behaviour): this section **consumes** #159's delivered half — the
committed `sim/vco-supply-pushing` record — as an input, and **supersedes
neither**. It does not re-derive or restate spec row 13, which stays DRAFT by
DR-006's explicit decision. #166 (`sim/loop-ripple`, unrun) is named above as
the campaign that would replace the `VCTRL`/`VDD` *budgets* here with measured
*values*; nothing in this section pre-empts what it will find, and nothing here
changes either issue's scope.

### No spec edits

Row 9 and `DR-006` are untouched by this section. A campaign that misses a
ratified row is recorded as a miss (`CLAUDE.md`); the superseded record
`20260924-222341-a9375a5` stands as written, and `20260925-224917-3a2dd6e`
names it rather than replacing it on disk.
