# Post-layout (PEX) verification of the closed-loop PLL (`sim/pll-pex/`)

Runs `klt pex` against the routed, LVS-clean whole-PLL layout (`pll_top.gds` from
`layout/pll/reports/20261211-235758-ff0aeb16`, issue #18 / PR #814) and compares
the schematic netlist (`design/top/netlist/top.spice`, wrapped as
`testbench/dut_top.spice`) against the lumped-RC extracted netlist across the
ratified 45-point PVT grid (5 process corners `tt/ff/ss/sf/fs` × 3 supplies
`1.62/1.80/1.98 V` × 3 temperatures `-40/27/125 °C`, DR-003).

## Testbench (`testbench/`)

- `testbench/dut_top.spice`: derived from `design/top/netlist/top.spice` with
  the top-level `.subckt top ...` / `.ends` uncommented, trailing `.end`
  removed, and `sky130_fd_sc_hd.spice` included for `divider_intN`.
- `testbench/tb_pll_pex.spice`: warm-started (`VCTRL=CP=Z1=1.0 V`, DR-004
  `ring0=0` nudge) closed-loop PLL testbench (`N=25`, `Fref=10 MHz`, 50 fF load
  on `CLK`).
- `testbench/tb_pll_pex.json`: `klt sim` / `klt pex` request measuring
  `clk_period_10_s`, `clk_trise_s`, `clk_tfall_s`, and `idd_avg_a` across all 45
  PVT corners.

## Pin mapping note

`--pins VDD,GND,REF,RESETB,NSEL0,NSEL1,NSEL2,NSEL3,NSEL4,NSEL5,CLKOUT --rename-declared-pins --tie-declared-pins`
is passed to `klt pex` so that the extracted `.SUBCKT pll_top` promotes the
exact 11 positional ports of `top` (selecting the buffered output `CLK|CLKOUT`
rather than the internal VCO net `CLK|CLKIN|VCOCLK`).

## Reproduction

```bash
klt artifact get \
  artifact:evidence/2AMLogic__sky130-pll/c8/c89a3ce3c4fdfa7a75642e2ea7bfa2c09fb4b3cdfad7ec7a243d667640ed6210 \
  -o /tmp/pll_top.gds

PDK_ROOT="$HOME/.ciel" klt pex /tmp/pll_top.gds sim/pll-pex/testbench/tb_pll_pex.json \
  --deck sky130 --pdk sky130A --pdk-root "$HOME/.ciel" \
  --top pll_top --schematic-top top \
  --pins VDD,GND,REF,RESETB,NSEL0,NSEL1,NSEL2,NSEL3,NSEL4,NSEL5,CLKOUT \
  --rename-declared-pins --tie-declared-pins \
  --backend batch --hosts 4 --wait-for-capacity 600 \
  -o /tmp/pll_top.pex.spice \
  --envelope-out sim/pll-pex/records/<record-id>.pex.json \
  --format text
```

## Standing record

- Latest record: [`records/20261212-110400-ea81c56b.md`](records/20261212-110400-ea81c56b.md)
  (raw `klt pex` JSON envelope: [`records/20261212-110400-ea81c56b.pex.json`](records/20261212-110400-ea81c56b.pex.json))
