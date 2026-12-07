# `sim/vco-buffered/` — what the CLK buffer does to the ring's tuning curve

Issue #232, `DR-008`. `design/top/top.sch` taps the ring for the `CLK` pin
through `design/clk-buf`, and a buffer has input capacitance: added to the
ring-side node it can shift the frequency the divider sees. This campaign is
the buffered half of a paired measurement of that shift. It holds
`sim/vco`'s open-loop ring, six `VCTRL` values, 45-point grid, transient and
simulator defaults, adds the buffer driving `DR-008`'s provisional 1 pF load,
and reads the frequency where `design/top` taps the ring for the divider
(`vcoclk`). Nothing here simulates on its own: this page reads committed
records, and every number below is a difference between two cells of them.

## The three records

| Side | Record | Minted under | Grid |
|---|---|---|---|
| Buffered | [`records/20261207-160457-098408e.md`](records/20261207-160457-098408e.md) | open_pdks `f6eeac7`, ngspice 47, batch fleet (job `klt-sim-264885e46a48`) | 45 points × 6 `VCTRL` values, 270/270 oscillating, 45/45 PASS |
| Unbuffered, the declared baseline | [`../vco/records/20260904-163130-f3ae976.md`](../vco/records/20260904-163130-f3ae976.md) | `c6d73a3`, ngspice 46, local | 45 × 6 |
| Unbuffered, same-pin control | [`../vco/records/20261130-070036-4154748.md`](../vco/records/20261130-070036-4154748.md) | `f6eeac7`, ngspice 47, batch fleet | 45 × 10 (the six shared values used) |

The buffered manifest's claim names the `…163130` record as its comparison
record, so that is the baseline. It was minted under a different PDK pin, a
different ngspice and on a different host, so the `…070036` re-qualification
of the same unbuffered bench is read beside it: whatever the buffered grid
does against *both* is the buffer's, and whatever the two unbuffered records
do against each other is the re-pin's.

## Method

For every (corner, temperature, supply, `VCTRL`) cell the two records share,
take the `f_out` cell of each `**Swept-axis measurements**` table as printed
and compute Δ = (f_buffered − f_unbuffered) / f_unbuffered. The oscillation
state of each cell is compared the same way. The endpoint slope of a point is
(f at 1.6 V − f at 0.8 V) / 0.8 V. No waveform is re-reduced; the records'
printed cells are the data.

## Result

**The buffer's input capacitance moves the ring's tuning curve by less than
one and a half percent at every one of the 270 shared cells, and by less
than a tenth of a percent on average.** No cell changes oscillation state on
either side, and the grid's lowest and highest frequencies are the baseline's
own to the printed digit (56.45 MHz at fs/−40 °C/1.98 V, `VCTRL` 0.8 V; 1.525
GHz).

Δ per `VCTRL` value, buffered against the declared baseline (45 PVT points
each):

| `VCTRL` | mean Δ | least Δ | greatest Δ |
|---|---|---|---|
| 0.8 V | −0.004 % | −0.080 % | +0.000 % |
| 0.9 V | +0.006 % | −0.089 % | +0.139 % |
| 1.0 V | −0.002 % | −0.298 % | +0.266 % |
| 1.2 V | +0.021 % | −0.444 % | +0.288 % |
| 1.4 V | +0.042 % | −0.359 % | +0.951 % |
| 1.6 V | +0.025 % | −0.690 % | +1.424 % |
| all 270 | +0.014 % (mean \|Δ\| 0.087 %) | −0.690 % | +1.424 % |

80 of the 270 cells are identical to the printed digit; of the rest 92 read
higher and 98 lower. Four cells move by more than 0.5 % and none by more than
2 %:

| Cell (`VCTRL`) | baseline | buffered | Δ against the baseline | Δ against the same-pin control |
|---|---|---|---|---|
| ff / −40 °C / 1.62 V (1.6 V) | 926.8 MHz | 940.0 MHz | +1.42 % | +1.42 % |
| ff / −40 °C / 1.80 V (1.6 V) | 1.257 GHz | 1.272 GHz | +1.19 % | +1.11 % |
| ff / −40 °C / 1.80 V (1.4 V) | 1.157 GHz | 1.168 GHz | +0.95 % | +0.78 % |
| ff / 125 °C / 1.98 V (1.6 V) | 1.160 GHz | 1.152 GHz | −0.69 % | −0.69 % |

The same comparison against the same-pin unbuffered record reads the same:
mean +0.013 %, mean \|Δ\| 0.086 %, 87 cells identical, the same two extremes.
That control record differs from the declared baseline by a mean \|Δ\| of
0.025 % and at most 0.26 %, so the re-pin is an order of magnitude smaller
than the buffer's largest moves and cannot be what they are made of.

The endpoint slope (0.8 → 1.6 V) spans 694.4–1750.4 MHz/V buffered and moves
by a mean of +0.03 %, at most +1.71 % (ff / −40 °C / 1.62 V: 965.0 → 981.5
MHz/V, the low end of that point unchanged at 154.8 MHz). Duty at the
ring-side tap moves by −0.7 to +1.2 points.

## Caveats

- **Printed precision.** The records print `f_out` to four significant
  digits, so one printed step is about 0.1 % at 100 MHz and at 1 GHz alike.
  A \|Δ\| below that is at the resolution of the cells, which is where most
  of them sit; the mean is a figure about cells at that resolution, not a
  sub-0.1 % measurement. The four cells above are clear of it.
- **Where the large cells are.** Three of the four are `ff`, −40 °C, at the
  top of the `VCTRL` range — the fastest corner of the grid, in cells whose
  period is 16–21 of the 50 ps dump steps. The trend is stated as observed,
  not attributed to a device-level cause; nothing here isolates the buffer's
  input capacitance from its loading of the ring's output stage by anything
  other than the topology difference between the two benches.
- **One node.** This is the ring-side tap, open loop. The buffer's output —
  the pin's own duty, levels and edges under the 1 pF load — is
  `sim/clk-output`'s measurement, and the closed-loop view is the
  `pll-lock` family's.
- **Two manifests, not one.** The buffered and unbuffered benches are
  separate testbenches whose netlists differ by the buffer and load, as
  intended, and by xschem's path comments; `sim/vco`'s own record was not
  re-run for this comparison.

## What it means for the spec rows

`spec/target-spec.md` rows 2 (output band) and 5 (Kvco) are DRAFT and this
campaign declares itself measured input to them, not a ratification. The
input has two parts, each with its own bound. For **frequency** (row 2),
adding the `DR-008` buffer leaves the free-running tuning range that the
unbuffered `sim/vco` records report unchanged to within 0.1 % at 202 of 270
cells, within 0.5 % at 266, and within 1.5 % at all 270. For the **tuning
slope** (row 5), 44 of the 45 endpoint slopes (one per PVT point) are within
1.5 % of the baseline's; the exception is ff / −40 °C / 1.62 V at +1.71 %
(965.0 → 981.5 MHz/V), so the slope is not bounded by 1.5 % at every point,
and the 202/266/270 counts are not slope counts. The mean slope change is
+0.03 %. Any row-2 argument built on `sim/vco`'s frequency figures stands as
built; a row-5 argument built on `sim/vco`'s slopes must allow for the +1.71 %
point. The closed-loop consequences are not this record's.
