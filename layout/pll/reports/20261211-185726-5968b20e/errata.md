# Erratum for PLL layout record 20261211-185726-5968b20e

- The routing spot-check found **0 unexplained multi-label nodes and 11
  name-level alias candidates**. The candidate check compares extracted label
  spellings with schematic-derived sets. A connection to a same-named pin
  on the wrong instance can pass this check. Establishing whether those
  nodes connect the intended terminals requires a device-terminal
  connectivity audit. This corrects the [routing spot-check prose](record.md#routing-spot-check-why-the-shipped-layout-is-unrouted).
- The whole-PLL LVS comparison matched **4 of 310 nets and 21 of 579 devices**
  and reported **1,856 mismatches**. The per-cell LVS table independently
  checks the standard-cell definitions against their PDK GDS.
  See [LVS spot-check](record.md#lvs-spot-check).
- The router drew **12 of 12 declared inter-block legs**, covering all six
  inter-block nets. The routed build exposed **10 of 11 chip pins**. The
  schematic connects the output `CLK` to `clk_buf.CLKOUT`, and the build
  still needs to promote `CLK` to a `pll_top` pin. Block-internal routing is
  also incomplete. These observations leave the locations of the remaining
  LVS mismatches open. See [top-level connectivity](record.md#top-level-connectivity-issue-18).
