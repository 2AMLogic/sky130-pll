v {xschem version=3.4.7 file_version=1.2
* Loaded DR-010 PLL, 50 MHz output at N=5 and 10 MHz reference.
* The supply patch scales both stimuli. tb.json supplies the transient and ICs.
}
G {}
V {}
S {}
E {}
C {design/top/top_iq.sym} 0 0 0 0 {name=XXTOP}
C {devices/lab_pin.sym} 0 -240 0 0 {name=p1 sig_type=std_logic lab=VDD}
C {devices/lab_pin.sym} 0 240 0 0 {name=p2 sig_type=std_logic lab=GND}
C {devices/lab_pin.sym} -130 -180 0 0 {name=p3 sig_type=std_logic lab=REF}
C {devices/lab_pin.sym} -130 -140 0 0 {name=p4 sig_type=std_logic lab=RESETB}
C {devices/lab_pin.sym} -130 -100 0 0 {name=p5 sig_type=std_logic lab=GND}
C {devices/lab_pin.sym} -130 -60 0 0 {name=p6 sig_type=std_logic lab=GND}
C {devices/lab_pin.sym} -130 -20 0 0 {name=p7 sig_type=std_logic lab=VDD}
C {devices/lab_pin.sym} -130 20 0 0 {name=p8 sig_type=std_logic lab=GND}
C {devices/lab_pin.sym} -130 60 0 0 {name=p9 sig_type=std_logic lab=GND}
C {devices/lab_pin.sym} -130 100 0 0 {name=p10 sig_type=std_logic lab=GND}
C {devices/lab_pin.sym} 130 0 0 0 {name=p11 sig_type=std_logic lab=CLK}
C {devices/capa.sym} 300 0 0 0 {name=CL m=1 value=1p}
C {devices/lab_pin.sym} 300 -30 0 0 {name=p90 sig_type=std_logic lab=CLK}
C {devices/lab_pin.sym} 300 30 0 0 {name=p91 sig_type=std_logic lab=GND}
C {devices/vsource.sym} 600 0 0 0 {name=V1 value="'vrail'" savecurrent=false}
C {devices/lab_pin.sym} 600 -30 0 0 {name=p12 sig_type=std_logic lab=VDD}
C {devices/gnd.sym} 600 30 0 0 {name=l1 lab=GND}
C {devices/vsource.sym} 800 0 0 0 {name=V2 value="pulse(0 'vrail' 0 1n 1n 49n 100n)" savecurrent=false}
C {devices/lab_pin.sym} 800 -30 0 0 {name=p13 sig_type=std_logic lab=REF}
C {devices/gnd.sym} 800 30 0 0 {name=l2 lab=GND}
C {devices/lab_pin.sym} 130 40 0 0 {name=p15 sig_type=std_logic lab=CLK90}
C {devices/capa.sym} 420 0 0 0 {name=CL90 m=1 value=1p}
C {devices/lab_pin.sym} 420 -30 0 0 {name=p92 sig_type=std_logic lab=CLK90}
C {devices/gnd.sym} 420 30 0 0 {name=l3 lab=GND}
C {devices/vsource.sym} 1000 0 0 0 {name=V3 value="pwl(0 0 60n 0 61n 'vrail')" savecurrent=false}
C {devices/lab_pin.sym} 1000 -30 0 0 {name=p14 sig_type=std_logic lab=RESETB}
C {devices/gnd.sym} 1000 30 0 0 {name=l4 lab=GND}
C {devices/code.sym} 1300 300 0 0 {name=MODELS
only_toplevel=true
format="tcleval( @value )"
value="
.lib $::SKYWATER_MODELS/sky130.lib.spice tt
.include $::SKYWATER_STDCELLS/sky130_fd_sc_hd.spice
.param vrail=1.8
"
spice_ignore=false}
