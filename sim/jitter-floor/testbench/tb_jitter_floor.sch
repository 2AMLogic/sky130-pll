v {xschem version=3.4.7 file_version=1.2
* tb_jitter_floor.sch -- period-jitter measurement-floor negative control
* (issues #178, #636)
*
* DELIBERATELY NOT A PLL. The whole DUT is one ideal pulse voltage source and
* one load resistor: v(CLK) is a trapezoid of exactly constant period, so its
* TRUE period jitter is zero by construction. Whatever period jitter
* sim/harness/measure.py reports for it is therefore the measurement
* pipeline's own resolution floor at the dump grid the manifest declares --
* the quantity issue #178 exists to put a number on, so that
* sim/pll-lock-mc/records/20260924-222341-a9375a5.md's measured 1.584% /
* 1.851% / 3.073% RMS figures against ratified row 9's 1.0% bound can be read
* against a measured floor instead of an unquantified one, and (issue #636)
* so that sim/pll-lock-mc record 20260925-224917-3a2dd6e's 0.554-0.717%
* figures can be read against a floor measured at THEIR OWN 20 ps grid
* rather than at the 200 ps one.
*
* Why there is no sky130 device here at all: a control has to isolate the
* thing under test. The thing under test is the harness's own
* `linearize` -> `wrdata` -> `edge_times` -> `period_jitter` path, not a
* circuit, so anything that could itself jitter is removed. The sky130 .lib
* include below is kept anyway, unused, for two reasons: the harness's
* per-point corner substitution (`corner_pattern`) has something real to
* patch, and the record this testbench mints carries the same PDK/model/
* simulator environment provenance every other record under sim/ carries.
*
* No `.tran` card here on purpose -- sim/harness/measure.py injects the
* transient window, the `linearize` onto the manifest's `tran_step` grid, the
* `wrdata` dump and the completion marker from sim/jitter-floor/testbench/
* tb.json's own `measure` block, exactly as it does for every other
* measurement campaign in this repo (see sim/pll-lock/testbench/
* tb_pll_lock.sch's identical note). That is what makes the dump grid a
* manifest knob -- and this campaign's whole subject is that knob. The same
* block injects the `.options reltol=1e-4` card and the `tran` card's TMAX
* when the manifest declares `measure.options` / `measure.tran_max_step`, so
* a floor can be run at a record's own analysis settings, not only its grid.
*
* The VCLK card below is this campaign's VARIANT knob. `pulse(0 1.8 0 TR TF
* PW PER)`: PER is the exactly-constant period, TR/TF the transition time,
* and PW = PER/2 - TR keeps the 50% threshold crossings exactly half a period
* apart (SPICE measures PW between the end of the rise and the start of the
* fall). tb.json's `methodology_note` lists the variant family at each dump
* grid and, per variant, states the netlisted card verbatim in an "as run"
* block -- the per-record statement of what ran that the committed record
* carries, since DR-012 keeps the netlist bytes themselves in the fleet
* artifact store (reached by the manifest each record ends with). This file
* holds one variant at a time; the frozen netlist beside each record in the
* store remains the authoritative statement of what that record ran.
*
* Committed state: variant A1s20 -- the 20 ps grid family (issue #636):
* PER = 3.9952 ns (the 250.3 MHz post-lock output frequency trials 1, 4 and 5
* of the sim/pll-lock-mc Monte Carlo record measure), TR = TF = 2 ps (one
* tenth of the 20 ps dump grid, i.e. an edge the grid cannot resolve), under
* `tran 20p 50u 0 200p` and `.options reltol=1e-4` -- the analysis cards of
* sim/pll-lock-mc/records/20260925-224917-3a2dd6e.md itself.
*
* Provenance: schematic-capture convention (label-based wiring, one lab_pin
* per net, zero drawn wire segments) matches sim/pll-lock/testbench/
* tb_pll_lock.sch; written fresh for issue #178, no external source netlist.
}
G {}
V {}
S {}
E {}
C {devices/vsource.sym} 0 0 0 0 {name=VCLK value="pulse(0 1.8 0 2p 2p 1.9956n 3.9952n)" savecurrent=false}
C {devices/lab_pin.sym} 0 -30 0 0 {name=p1 sig_type=std_logic lab=CLK}
C {devices/gnd.sym} 0 30 0 0 {name=l1 lab=GND}
C {devices/res.sym} 300 0 0 0 {name=R1 value=1k}
C {devices/lab_pin.sym} 300 -30 0 0 {name=p2 sig_type=std_logic lab=CLK}
C {devices/gnd.sym} 300 30 0 0 {name=l2 lab=GND}
C {devices/code.sym} 600 100 0 0 {name=MODELS
only_toplevel=true
format="tcleval( @value )"
value="
** sky130 PDK model include (tt corner) -- patched per-point by sim/harness.
** No device in this testbench uses it: it is here so the harness's own
** corner substitution and this record's environment provenance are the same
** as every other campaign's. See this file's header comment.
.lib $::SKYWATER_MODELS/sky130.lib.spice tt
** No .tran/.print card here on purpose -- sim/harness/measure.py injects the
** analysis from this manifest's own measure block.
"
spice_ignore=false}
C {devices/title.sym} -200 300 0 0 {name=l3 author="2AM Logic (issues #178 and #636, period-jitter measurement-floor negative control)"}
