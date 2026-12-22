v {xschem version=3.4.7 file_version=1.2
* phase_cal: one-shot calibration interval source (generated)
}
G {}
K {}
V {}
S {}
E {}
C {sky130_stdcells/dfrtp_1.sym} 0 200 0 0 {name=XLAUNCH VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} -90 180 0 0 {name=p0_0 lab=REF}
C {devices/lab_pin.sym} -90 200 0 0 {name=p0_1 lab=VDD}
C {devices/lab_pin.sym} -90 220 0 0 {name=p0_2 lab=RESETB}
C {devices/lab_pin.sym} 90 180 0 0 {name=p0_3 lab=CAL}
C {sky130_stdcells/inv_1.sym} 400 200 0 0 {name=XFALL VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 360 200 0 0 {name=p1_0 lab=REF}
C {devices/lab_pin.sym} 440 200 0 0 {name=p1_1 lab=ref_b}
C {sky130_stdcells/dfrtp_1.sym} 800 200 0 0 {name=XDONE VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 710 180 0 0 {name=p2_0 lab=ref_b}
C {devices/lab_pin.sym} 710 200 0 0 {name=p2_1 lab=CAL}
C {devices/lab_pin.sym} 710 220 0 0 {name=p2_2 lab=RESETB}
C {devices/lab_pin.sym} 890 180 0 0 {name=p2_3 lab=done}
C {sky130_stdcells/inv_1.sym} 1200 200 0 0 {name=XMODE VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 1160 200 0 0 {name=p3_0 lab=done}
C {devices/lab_pin.sym} 1240 200 0 0 {name=p3_1 lab=CAL_MODE}
C {sky130_stdcells/clkdlybuf4s25_1.sym} 1600 200 0 0 {name=XD1 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 1560 200 0 0 {name=p4_0 lab=CAL}
C {devices/lab_pin.sym} 1640 200 0 0 {name=p4_1 lab=delay1}
C {sky130_stdcells/clkdlybuf4s25_1.sym} 0 400 0 0 {name=XD2 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} -40 400 0 0 {name=p5_0 lab=delay1}
C {devices/lab_pin.sym} 40 400 0 0 {name=p5_1 lab=delay2}
C {sky130_stdcells/clkdlybuf4s25_1.sym} 400 400 0 0 {name=XD3 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 360 400 0 0 {name=p6_0 lab=delay2}
C {devices/lab_pin.sym} 440 400 0 0 {name=p6_1 lab=delay3}
C {sky130_stdcells/clkdlybuf4s25_1.sym} 800 400 0 0 {name=XD4 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 760 400 0 0 {name=p7_0 lab=delay3}
C {devices/lab_pin.sym} 840 400 0 0 {name=p7_1 lab=delay4}
C {sky130_stdcells/clkdlybuf4s25_1.sym} 1200 400 0 0 {name=XD5 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 1160 400 0 0 {name=p8_0 lab=delay4}
C {devices/lab_pin.sym} 1240 400 0 0 {name=p8_1 lab=delay5}
C {sky130_stdcells/clkdlybuf4s25_1.sym} 1600 400 0 0 {name=XD6 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 1560 400 0 0 {name=p9_0 lab=delay5}
C {devices/lab_pin.sym} 1640 400 0 0 {name=p9_1 lab=delay6}
C {sky130_stdcells/clkdlybuf4s25_1.sym} 0 600 0 0 {name=XD7 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} -40 600 0 0 {name=p10_0 lab=delay6}
C {devices/lab_pin.sym} 40 600 0 0 {name=p10_1 lab=delay7}
C {sky130_stdcells/clkdlybuf4s25_1.sym} 400 600 0 0 {name=XD8 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 360 600 0 0 {name=p11_0 lab=delay7}
C {devices/lab_pin.sym} 440 600 0 0 {name=p11_1 lab=delay8}
C {sky130_stdcells/clkdlybuf4s25_1.sym} 800 600 0 0 {name=XD9 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 760 600 0 0 {name=p12_0 lab=delay8}
C {devices/lab_pin.sym} 840 600 0 0 {name=p12_1 lab=delay9}
C {sky130_stdcells/clkdlybuf4s25_1.sym} 1200 600 0 0 {name=XD10 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 1160 600 0 0 {name=p13_0 lab=delay9}
C {devices/lab_pin.sym} 1240 600 0 0 {name=p13_1 lab=delay10}
C {sky130_stdcells/clkdlybuf4s25_1.sym} 1600 600 0 0 {name=XD11 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 1560 600 0 0 {name=p14_0 lab=delay10}
C {devices/lab_pin.sym} 1640 600 0 0 {name=p14_1 lab=delay11}
C {sky130_stdcells/clkdlybuf4s25_1.sym} 0 800 0 0 {name=XD12 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} -40 800 0 0 {name=p15_0 lab=delay11}
C {devices/lab_pin.sym} 40 800 0 0 {name=p15_1 lab=delay12}
C {sky130_stdcells/clkdlybuf4s25_1.sym} 400 800 0 0 {name=XD13 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 360 800 0 0 {name=p16_0 lab=delay12}
C {devices/lab_pin.sym} 440 800 0 0 {name=p16_1 lab=delay13}
C {sky130_stdcells/clkdlybuf4s25_1.sym} 800 800 0 0 {name=XD14 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 760 800 0 0 {name=p17_0 lab=delay13}
C {devices/lab_pin.sym} 840 800 0 0 {name=p17_1 lab=delay14}
C {sky130_stdcells/clkdlybuf4s25_1.sym} 1200 800 0 0 {name=XD15 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 1160 800 0 0 {name=p18_0 lab=delay14}
C {devices/lab_pin.sym} 1240 800 0 0 {name=p18_1 lab=delay15}
C {sky130_stdcells/clkdlybuf4s25_1.sym} 1600 800 0 0 {name=XD16 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 1560 800 0 0 {name=p19_0 lab=delay15}
C {devices/lab_pin.sym} 1640 800 0 0 {name=p19_1 lab=delay16}
C {sky130_stdcells/clkdlybuf4s25_1.sym} 0 1000 0 0 {name=XD17 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} -40 1000 0 0 {name=p20_0 lab=delay16}
C {devices/lab_pin.sym} 40 1000 0 0 {name=p20_1 lab=delay17}
C {sky130_stdcells/clkdlybuf4s25_1.sym} 400 1000 0 0 {name=XD18 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 360 1000 0 0 {name=p21_0 lab=delay17}
C {devices/lab_pin.sym} 440 1000 0 0 {name=p21_1 lab=delay18}
C {sky130_stdcells/clkdlybuf4s25_1.sym} 800 1000 0 0 {name=XD19 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 760 1000 0 0 {name=p22_0 lab=delay18}
C {devices/lab_pin.sym} 840 1000 0 0 {name=p22_1 lab=delay19}
C {sky130_stdcells/clkdlybuf4s25_1.sym} 1200 1000 0 0 {name=XD20 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 1160 1000 0 0 {name=p23_0 lab=delay19}
C {devices/lab_pin.sym} 1240 1000 0 0 {name=p23_1 lab=delay20}
C {sky130_stdcells/clkdlybuf4s25_1.sym} 1600 1000 0 0 {name=XD21 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 1560 1000 0 0 {name=p24_0 lab=delay20}
C {devices/lab_pin.sym} 1640 1000 0 0 {name=p24_1 lab=delay21}
C {sky130_stdcells/clkdlybuf4s25_1.sym} 0 1200 0 0 {name=XD22 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} -40 1200 0 0 {name=p25_0 lab=delay21}
C {devices/lab_pin.sym} 40 1200 0 0 {name=p25_1 lab=delay22}
C {sky130_stdcells/clkdlybuf4s25_1.sym} 400 1200 0 0 {name=XD23 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 360 1200 0 0 {name=p26_0 lab=delay22}
C {devices/lab_pin.sym} 440 1200 0 0 {name=p26_1 lab=delay23}
C {sky130_stdcells/clkdlybuf4s25_1.sym} 800 1200 0 0 {name=XD24 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 760 1200 0 0 {name=p27_0 lab=delay23}
C {devices/lab_pin.sym} 840 1200 0 0 {name=p27_1 lab=delay24}
C {sky130_stdcells/clkdlybuf4s25_1.sym} 1200 1200 0 0 {name=XD25 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 1160 1200 0 0 {name=p28_0 lab=delay24}
C {devices/lab_pin.sym} 1240 1200 0 0 {name=p28_1 lab=delay25}
C {sky130_stdcells/clkdlybuf4s25_1.sym} 1600 1200 0 0 {name=XD26 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 1560 1200 0 0 {name=p29_0 lab=delay25}
C {devices/lab_pin.sym} 1640 1200 0 0 {name=p29_1 lab=delay26}
C {sky130_stdcells/clkdlybuf4s25_1.sym} 0 1400 0 0 {name=XD27 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} -40 1400 0 0 {name=p30_0 lab=delay26}
C {devices/lab_pin.sym} 40 1400 0 0 {name=p30_1 lab=delay27}
C {sky130_stdcells/clkdlybuf4s25_1.sym} 400 1400 0 0 {name=XD28 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 360 1400 0 0 {name=p31_0 lab=delay27}
C {devices/lab_pin.sym} 440 1400 0 0 {name=p31_1 lab=delay28}
C {sky130_stdcells/clkdlybuf4s25_1.sym} 800 1400 0 0 {name=XD29 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 760 1400 0 0 {name=p32_0 lab=delay28}
C {devices/lab_pin.sym} 840 1400 0 0 {name=p32_1 lab=delay29}
C {sky130_stdcells/clkdlybuf4s25_1.sym} 1200 1400 0 0 {name=XD30 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 1160 1400 0 0 {name=p33_0 lab=delay29}
C {devices/lab_pin.sym} 1240 1400 0 0 {name=p33_1 lab=delay30}
C {sky130_stdcells/clkdlybuf4s25_1.sym} 1600 1400 0 0 {name=XD31 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 1560 1400 0 0 {name=p34_0 lab=delay30}
C {devices/lab_pin.sym} 1640 1400 0 0 {name=p34_1 lab=delay31}
C {sky130_stdcells/buf_4.sym} 0 1600 0 0 {name=XCLKACQ VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} -40 1600 0 0 {name=p35_0 lab=delay10}
C {devices/lab_pin.sym} 40 1600 0 0 {name=p35_1 lab=CAL_ACQ}
C {sky130_stdcells/buf_4.sym} 400 1600 0 0 {name=XCLKREL VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 360 1600 0 0 {name=p36_0 lab=delay31}
C {devices/lab_pin.sym} 440 1600 0 0 {name=p36_1 lab=CAL_REL}
C {devices/ipin.sym} 0 0 0 0 {name=port0 lab=REF}
C {devices/ipin.sym} 200 0 0 0 {name=port1 lab=RESETB}
C {devices/opin.sym} 400 0 0 0 {name=port2 lab=CAL}
C {devices/opin.sym} 600 0 0 0 {name=port3 lab=CAL_MODE}
C {devices/opin.sym} 800 0 0 0 {name=port4 lab=CAL_ACQ}
C {devices/opin.sym} 1000 0 0 0 {name=port5 lab=CAL_REL}
C {devices/ipin.sym} 1200 0 0 0 {name=port6 lab=VDD}
C {devices/ipin.sym} 1400 0 0 0 {name=port7 lab=GND}
