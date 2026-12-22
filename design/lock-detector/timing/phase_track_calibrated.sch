v {xschem version=3.4.7 file_version=1.2
* phase_track_calibrated: reference-calibrated selectable taps (generated)
}
G {}
K {}
V {}
S {}
E {}
C {sky130_stdcells/mux2_1.sym} 0 200 0 0 {name=XINPUT VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} -40 180 0 0 {name=p0_-40_-20 lab=IN}
C {devices/lab_pin.sym} -40 220 0 0 {name=p0_-40_20 lab=CAL}
C {devices/lab_pin.sym} -40 260 0 0 {name=p0_-40_60 lab=CAL_MODE}
C {devices/lab_pin.sym} 40 200 0 0 {name=p0_40_0 lab=tap0}
C {sky130_stdcells/buf_4.sym} 400 200 0 0 {name=XD1_1 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 360 200 0 0 {name=p1_-40_0 lab=tap0}
C {devices/lab_pin.sym} 440 200 0 0 {name=p1_40_0 lab=d1_1}
C {sky130_stdcells/buf_4.sym} 800 200 0 0 {name=XD1_2 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 760 200 0 0 {name=p2_-40_0 lab=d1_1}
C {devices/lab_pin.sym} 840 200 0 0 {name=p2_40_0 lab=d1_2}
C {sky130_stdcells/buf_4.sym} 1200 200 0 0 {name=XD1_3 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 1160 200 0 0 {name=p3_-40_0 lab=d1_2}
C {devices/lab_pin.sym} 1240 200 0 0 {name=p3_40_0 lab=d1_3}
C {sky130_stdcells/buf_4.sym} 1600 200 0 0 {name=XD1_4 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 1560 200 0 0 {name=p4_-40_0 lab=d1_3}
C {devices/lab_pin.sym} 1640 200 0 0 {name=p4_40_0 lab=d1_4}
C {sky130_stdcells/buf_4.sym} 0 400 0 0 {name=XD1_5 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} -40 400 0 0 {name=p5_-40_0 lab=d1_4}
C {devices/lab_pin.sym} 40 400 0 0 {name=p5_40_0 lab=d1_5}
C {sky130_stdcells/buf_4.sym} 400 400 0 0 {name=XD1_6 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 360 400 0 0 {name=p6_-40_0 lab=d1_5}
C {devices/lab_pin.sym} 440 400 0 0 {name=p6_40_0 lab=d1_6}
C {sky130_stdcells/buf_4.sym} 800 400 0 0 {name=XD1_7 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 760 400 0 0 {name=p7_-40_0 lab=d1_6}
C {devices/lab_pin.sym} 840 400 0 0 {name=p7_40_0 lab=d1_7}
C {sky130_stdcells/buf_4.sym} 1200 400 0 0 {name=XD1_8 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 1160 400 0 0 {name=p8_-40_0 lab=d1_7}
C {devices/lab_pin.sym} 1240 400 0 0 {name=p8_40_0 lab=tap1}
C {sky130_stdcells/buf_4.sym} 1600 400 0 0 {name=XD2_1 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 1560 400 0 0 {name=p9_-40_0 lab=tap1}
C {devices/lab_pin.sym} 1640 400 0 0 {name=p9_40_0 lab=d2_1}
C {sky130_stdcells/buf_4.sym} 0 600 0 0 {name=XD2_2 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} -40 600 0 0 {name=p10_-40_0 lab=d2_1}
C {devices/lab_pin.sym} 40 600 0 0 {name=p10_40_0 lab=d2_2}
C {sky130_stdcells/buf_4.sym} 400 600 0 0 {name=XD2_3 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 360 600 0 0 {name=p11_-40_0 lab=d2_2}
C {devices/lab_pin.sym} 440 600 0 0 {name=p11_40_0 lab=d2_3}
C {sky130_stdcells/buf_4.sym} 800 600 0 0 {name=XD2_4 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 760 600 0 0 {name=p12_-40_0 lab=d2_3}
C {devices/lab_pin.sym} 840 600 0 0 {name=p12_40_0 lab=d2_4}
C {sky130_stdcells/buf_4.sym} 1200 600 0 0 {name=XD2_5 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 1160 600 0 0 {name=p13_-40_0 lab=d2_4}
C {devices/lab_pin.sym} 1240 600 0 0 {name=p13_40_0 lab=d2_5}
C {sky130_stdcells/buf_4.sym} 1600 600 0 0 {name=XD2_6 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 1560 600 0 0 {name=p14_-40_0 lab=d2_5}
C {devices/lab_pin.sym} 1640 600 0 0 {name=p14_40_0 lab=d2_6}
C {sky130_stdcells/buf_4.sym} 0 800 0 0 {name=XD2_7 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} -40 800 0 0 {name=p15_-40_0 lab=d2_6}
C {devices/lab_pin.sym} 40 800 0 0 {name=p15_40_0 lab=d2_7}
C {sky130_stdcells/buf_4.sym} 400 800 0 0 {name=XD2_8 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 360 800 0 0 {name=p16_-40_0 lab=d2_7}
C {devices/lab_pin.sym} 440 800 0 0 {name=p16_40_0 lab=tap2}
C {sky130_stdcells/buf_4.sym} 800 800 0 0 {name=XD3_1 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 760 800 0 0 {name=p17_-40_0 lab=tap2}
C {devices/lab_pin.sym} 840 800 0 0 {name=p17_40_0 lab=d3_1}
C {sky130_stdcells/buf_4.sym} 1200 800 0 0 {name=XD3_2 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 1160 800 0 0 {name=p18_-40_0 lab=d3_1}
C {devices/lab_pin.sym} 1240 800 0 0 {name=p18_40_0 lab=d3_2}
C {sky130_stdcells/buf_4.sym} 1600 800 0 0 {name=XD3_3 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 1560 800 0 0 {name=p19_-40_0 lab=d3_2}
C {devices/lab_pin.sym} 1640 800 0 0 {name=p19_40_0 lab=d3_3}
C {sky130_stdcells/buf_4.sym} 0 1000 0 0 {name=XD3_4 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} -40 1000 0 0 {name=p20_-40_0 lab=d3_3}
C {devices/lab_pin.sym} 40 1000 0 0 {name=p20_40_0 lab=d3_4}
C {sky130_stdcells/buf_4.sym} 400 1000 0 0 {name=XD3_5 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 360 1000 0 0 {name=p21_-40_0 lab=d3_4}
C {devices/lab_pin.sym} 440 1000 0 0 {name=p21_40_0 lab=d3_5}
C {sky130_stdcells/buf_4.sym} 800 1000 0 0 {name=XD3_6 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 760 1000 0 0 {name=p22_-40_0 lab=d3_5}
C {devices/lab_pin.sym} 840 1000 0 0 {name=p22_40_0 lab=d3_6}
C {sky130_stdcells/buf_4.sym} 1200 1000 0 0 {name=XD3_7 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 1160 1000 0 0 {name=p23_-40_0 lab=d3_6}
C {devices/lab_pin.sym} 1240 1000 0 0 {name=p23_40_0 lab=d3_7}
C {sky130_stdcells/buf_4.sym} 1600 1000 0 0 {name=XD3_8 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 1560 1000 0 0 {name=p24_-40_0 lab=d3_7}
C {devices/lab_pin.sym} 1640 1000 0 0 {name=p24_40_0 lab=tap3}
C {sky130_stdcells/buf_4.sym} 0 1200 0 0 {name=XD4_1 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} -40 1200 0 0 {name=p25_-40_0 lab=tap3}
C {devices/lab_pin.sym} 40 1200 0 0 {name=p25_40_0 lab=d4_1}
C {sky130_stdcells/buf_4.sym} 400 1200 0 0 {name=XD4_2 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 360 1200 0 0 {name=p26_-40_0 lab=d4_1}
C {devices/lab_pin.sym} 440 1200 0 0 {name=p26_40_0 lab=d4_2}
C {sky130_stdcells/buf_4.sym} 800 1200 0 0 {name=XD4_3 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 760 1200 0 0 {name=p27_-40_0 lab=d4_2}
C {devices/lab_pin.sym} 840 1200 0 0 {name=p27_40_0 lab=d4_3}
C {sky130_stdcells/buf_4.sym} 1200 1200 0 0 {name=XD4_4 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 1160 1200 0 0 {name=p28_-40_0 lab=d4_3}
C {devices/lab_pin.sym} 1240 1200 0 0 {name=p28_40_0 lab=d4_4}
C {sky130_stdcells/buf_4.sym} 1600 1200 0 0 {name=XD4_5 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 1560 1200 0 0 {name=p29_-40_0 lab=d4_4}
C {devices/lab_pin.sym} 1640 1200 0 0 {name=p29_40_0 lab=d4_5}
C {sky130_stdcells/buf_4.sym} 0 1400 0 0 {name=XD4_6 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} -40 1400 0 0 {name=p30_-40_0 lab=d4_5}
C {devices/lab_pin.sym} 40 1400 0 0 {name=p30_40_0 lab=d4_6}
C {sky130_stdcells/buf_4.sym} 400 1400 0 0 {name=XD4_7 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 360 1400 0 0 {name=p31_-40_0 lab=d4_6}
C {devices/lab_pin.sym} 440 1400 0 0 {name=p31_40_0 lab=d4_7}
C {sky130_stdcells/buf_4.sym} 800 1400 0 0 {name=XD4_8 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 760 1400 0 0 {name=p32_-40_0 lab=d4_7}
C {devices/lab_pin.sym} 840 1400 0 0 {name=p32_40_0 lab=tap4}
C {sky130_stdcells/buf_4.sym} 1200 1400 0 0 {name=XD5_1 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 1160 1400 0 0 {name=p33_-40_0 lab=tap4}
C {devices/lab_pin.sym} 1240 1400 0 0 {name=p33_40_0 lab=d5_1}
C {sky130_stdcells/buf_4.sym} 1600 1400 0 0 {name=XD5_2 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 1560 1400 0 0 {name=p34_-40_0 lab=d5_1}
C {devices/lab_pin.sym} 1640 1400 0 0 {name=p34_40_0 lab=d5_2}
C {sky130_stdcells/buf_4.sym} 0 1600 0 0 {name=XD5_3 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} -40 1600 0 0 {name=p35_-40_0 lab=d5_2}
C {devices/lab_pin.sym} 40 1600 0 0 {name=p35_40_0 lab=d5_3}
C {sky130_stdcells/buf_4.sym} 400 1600 0 0 {name=XD5_4 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 360 1600 0 0 {name=p36_-40_0 lab=d5_3}
C {devices/lab_pin.sym} 440 1600 0 0 {name=p36_40_0 lab=d5_4}
C {sky130_stdcells/buf_4.sym} 800 1600 0 0 {name=XD5_5 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 760 1600 0 0 {name=p37_-40_0 lab=d5_4}
C {devices/lab_pin.sym} 840 1600 0 0 {name=p37_40_0 lab=d5_5}
C {sky130_stdcells/buf_4.sym} 1200 1600 0 0 {name=XD5_6 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 1160 1600 0 0 {name=p38_-40_0 lab=d5_5}
C {devices/lab_pin.sym} 1240 1600 0 0 {name=p38_40_0 lab=d5_6}
C {sky130_stdcells/buf_4.sym} 1600 1600 0 0 {name=XD5_7 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 1560 1600 0 0 {name=p39_-40_0 lab=d5_6}
C {devices/lab_pin.sym} 1640 1600 0 0 {name=p39_40_0 lab=d5_7}
C {sky130_stdcells/buf_4.sym} 0 1800 0 0 {name=XD5_8 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} -40 1800 0 0 {name=p40_-40_0 lab=d5_7}
C {devices/lab_pin.sym} 40 1800 0 0 {name=p40_40_0 lab=tap5}
C {sky130_stdcells/buf_4.sym} 400 1800 0 0 {name=XD6_1 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 360 1800 0 0 {name=p41_-40_0 lab=tap5}
C {devices/lab_pin.sym} 440 1800 0 0 {name=p41_40_0 lab=d6_1}
C {sky130_stdcells/buf_4.sym} 800 1800 0 0 {name=XD6_2 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 760 1800 0 0 {name=p42_-40_0 lab=d6_1}
C {devices/lab_pin.sym} 840 1800 0 0 {name=p42_40_0 lab=d6_2}
C {sky130_stdcells/buf_4.sym} 1200 1800 0 0 {name=XD6_3 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 1160 1800 0 0 {name=p43_-40_0 lab=d6_2}
C {devices/lab_pin.sym} 1240 1800 0 0 {name=p43_40_0 lab=d6_3}
C {sky130_stdcells/buf_4.sym} 1600 1800 0 0 {name=XD6_4 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 1560 1800 0 0 {name=p44_-40_0 lab=d6_3}
C {devices/lab_pin.sym} 1640 1800 0 0 {name=p44_40_0 lab=d6_4}
C {sky130_stdcells/buf_4.sym} 0 2000 0 0 {name=XD6_5 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} -40 2000 0 0 {name=p45_-40_0 lab=d6_4}
C {devices/lab_pin.sym} 40 2000 0 0 {name=p45_40_0 lab=d6_5}
C {sky130_stdcells/buf_4.sym} 400 2000 0 0 {name=XD6_6 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 360 2000 0 0 {name=p46_-40_0 lab=d6_5}
C {devices/lab_pin.sym} 440 2000 0 0 {name=p46_40_0 lab=d6_6}
C {sky130_stdcells/buf_4.sym} 800 2000 0 0 {name=XD6_7 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 760 2000 0 0 {name=p47_-40_0 lab=d6_6}
C {devices/lab_pin.sym} 840 2000 0 0 {name=p47_40_0 lab=d6_7}
C {sky130_stdcells/buf_4.sym} 1200 2000 0 0 {name=XD6_8 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 1160 2000 0 0 {name=p48_-40_0 lab=d6_7}
C {devices/lab_pin.sym} 1240 2000 0 0 {name=p48_40_0 lab=tap6}
C {sky130_stdcells/buf_4.sym} 1600 2000 0 0 {name=XD7_1 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 1560 2000 0 0 {name=p49_-40_0 lab=tap6}
C {devices/lab_pin.sym} 1640 2000 0 0 {name=p49_40_0 lab=d7_1}
C {sky130_stdcells/buf_4.sym} 0 2200 0 0 {name=XD7_2 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} -40 2200 0 0 {name=p50_-40_0 lab=d7_1}
C {devices/lab_pin.sym} 40 2200 0 0 {name=p50_40_0 lab=d7_2}
C {sky130_stdcells/buf_4.sym} 400 2200 0 0 {name=XD7_3 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 360 2200 0 0 {name=p51_-40_0 lab=d7_2}
C {devices/lab_pin.sym} 440 2200 0 0 {name=p51_40_0 lab=d7_3}
C {sky130_stdcells/buf_4.sym} 800 2200 0 0 {name=XD7_4 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 760 2200 0 0 {name=p52_-40_0 lab=d7_3}
C {devices/lab_pin.sym} 840 2200 0 0 {name=p52_40_0 lab=d7_4}
C {sky130_stdcells/buf_4.sym} 1200 2200 0 0 {name=XD7_5 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 1160 2200 0 0 {name=p53_-40_0 lab=d7_4}
C {devices/lab_pin.sym} 1240 2200 0 0 {name=p53_40_0 lab=d7_5}
C {sky130_stdcells/buf_4.sym} 1600 2200 0 0 {name=XD7_6 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 1560 2200 0 0 {name=p54_-40_0 lab=d7_5}
C {devices/lab_pin.sym} 1640 2200 0 0 {name=p54_40_0 lab=d7_6}
C {sky130_stdcells/buf_4.sym} 0 2400 0 0 {name=XD7_7 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} -40 2400 0 0 {name=p55_-40_0 lab=d7_6}
C {devices/lab_pin.sym} 40 2400 0 0 {name=p55_40_0 lab=d7_7}
C {sky130_stdcells/buf_4.sym} 400 2400 0 0 {name=XD7_8 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 360 2400 0 0 {name=p56_-40_0 lab=d7_7}
C {devices/lab_pin.sym} 440 2400 0 0 {name=p56_40_0 lab=tap7}
C {sky130_stdcells/buf_4.sym} 800 2400 0 0 {name=XD8_1 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 760 2400 0 0 {name=p57_-40_0 lab=tap7}
C {devices/lab_pin.sym} 840 2400 0 0 {name=p57_40_0 lab=d8_1}
C {sky130_stdcells/buf_4.sym} 1200 2400 0 0 {name=XD8_2 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 1160 2400 0 0 {name=p58_-40_0 lab=d8_1}
C {devices/lab_pin.sym} 1240 2400 0 0 {name=p58_40_0 lab=d8_2}
C {sky130_stdcells/buf_4.sym} 1600 2400 0 0 {name=XD8_3 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 1560 2400 0 0 {name=p59_-40_0 lab=d8_2}
C {devices/lab_pin.sym} 1640 2400 0 0 {name=p59_40_0 lab=d8_3}
C {sky130_stdcells/buf_4.sym} 0 2600 0 0 {name=XD8_4 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} -40 2600 0 0 {name=p60_-40_0 lab=d8_3}
C {devices/lab_pin.sym} 40 2600 0 0 {name=p60_40_0 lab=d8_4}
C {sky130_stdcells/buf_4.sym} 400 2600 0 0 {name=XD8_5 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 360 2600 0 0 {name=p61_-40_0 lab=d8_4}
C {devices/lab_pin.sym} 440 2600 0 0 {name=p61_40_0 lab=d8_5}
C {sky130_stdcells/buf_4.sym} 800 2600 0 0 {name=XD8_6 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 760 2600 0 0 {name=p62_-40_0 lab=d8_5}
C {devices/lab_pin.sym} 840 2600 0 0 {name=p62_40_0 lab=d8_6}
C {sky130_stdcells/buf_4.sym} 1200 2600 0 0 {name=XD8_7 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 1160 2600 0 0 {name=p63_-40_0 lab=d8_6}
C {devices/lab_pin.sym} 1240 2600 0 0 {name=p63_40_0 lab=d8_7}
C {sky130_stdcells/buf_4.sym} 1600 2600 0 0 {name=XD8_8 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 1560 2600 0 0 {name=p64_-40_0 lab=d8_7}
C {devices/lab_pin.sym} 1640 2600 0 0 {name=p64_40_0 lab=tap8}
C {sky130_stdcells/buf_4.sym} 0 2800 0 0 {name=XD9_1 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} -40 2800 0 0 {name=p65_-40_0 lab=tap8}
C {devices/lab_pin.sym} 40 2800 0 0 {name=p65_40_0 lab=d9_1}
C {sky130_stdcells/buf_4.sym} 400 2800 0 0 {name=XD9_2 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 360 2800 0 0 {name=p66_-40_0 lab=d9_1}
C {devices/lab_pin.sym} 440 2800 0 0 {name=p66_40_0 lab=d9_2}
C {sky130_stdcells/buf_4.sym} 800 2800 0 0 {name=XD9_3 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 760 2800 0 0 {name=p67_-40_0 lab=d9_2}
C {devices/lab_pin.sym} 840 2800 0 0 {name=p67_40_0 lab=d9_3}
C {sky130_stdcells/buf_4.sym} 1200 2800 0 0 {name=XD9_4 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 1160 2800 0 0 {name=p68_-40_0 lab=d9_3}
C {devices/lab_pin.sym} 1240 2800 0 0 {name=p68_40_0 lab=d9_4}
C {sky130_stdcells/buf_4.sym} 1600 2800 0 0 {name=XD9_5 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 1560 2800 0 0 {name=p69_-40_0 lab=d9_4}
C {devices/lab_pin.sym} 1640 2800 0 0 {name=p69_40_0 lab=d9_5}
C {sky130_stdcells/buf_4.sym} 0 3000 0 0 {name=XD9_6 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} -40 3000 0 0 {name=p70_-40_0 lab=d9_5}
C {devices/lab_pin.sym} 40 3000 0 0 {name=p70_40_0 lab=d9_6}
C {sky130_stdcells/buf_4.sym} 400 3000 0 0 {name=XD9_7 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 360 3000 0 0 {name=p71_-40_0 lab=d9_6}
C {devices/lab_pin.sym} 440 3000 0 0 {name=p71_40_0 lab=d9_7}
C {sky130_stdcells/buf_4.sym} 800 3000 0 0 {name=XD9_8 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 760 3000 0 0 {name=p72_-40_0 lab=d9_7}
C {devices/lab_pin.sym} 840 3000 0 0 {name=p72_40_0 lab=tap9}
C {sky130_stdcells/buf_4.sym} 1200 3000 0 0 {name=XD10_1 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 1160 3000 0 0 {name=p73_-40_0 lab=tap9}
C {devices/lab_pin.sym} 1240 3000 0 0 {name=p73_40_0 lab=d10_1}
C {sky130_stdcells/buf_4.sym} 1600 3000 0 0 {name=XD10_2 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 1560 3000 0 0 {name=p74_-40_0 lab=d10_1}
C {devices/lab_pin.sym} 1640 3000 0 0 {name=p74_40_0 lab=d10_2}
C {sky130_stdcells/buf_4.sym} 0 3200 0 0 {name=XD10_3 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} -40 3200 0 0 {name=p75_-40_0 lab=d10_2}
C {devices/lab_pin.sym} 40 3200 0 0 {name=p75_40_0 lab=d10_3}
C {sky130_stdcells/buf_4.sym} 400 3200 0 0 {name=XD10_4 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 360 3200 0 0 {name=p76_-40_0 lab=d10_3}
C {devices/lab_pin.sym} 440 3200 0 0 {name=p76_40_0 lab=d10_4}
C {sky130_stdcells/buf_4.sym} 800 3200 0 0 {name=XD10_5 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 760 3200 0 0 {name=p77_-40_0 lab=d10_4}
C {devices/lab_pin.sym} 840 3200 0 0 {name=p77_40_0 lab=d10_5}
C {sky130_stdcells/buf_4.sym} 1200 3200 0 0 {name=XD10_6 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 1160 3200 0 0 {name=p78_-40_0 lab=d10_5}
C {devices/lab_pin.sym} 1240 3200 0 0 {name=p78_40_0 lab=d10_6}
C {sky130_stdcells/buf_4.sym} 1600 3200 0 0 {name=XD10_7 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 1560 3200 0 0 {name=p79_-40_0 lab=d10_6}
C {devices/lab_pin.sym} 1640 3200 0 0 {name=p79_40_0 lab=d10_7}
C {sky130_stdcells/buf_4.sym} 0 3400 0 0 {name=XD10_8 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} -40 3400 0 0 {name=p80_-40_0 lab=d10_7}
C {devices/lab_pin.sym} 40 3400 0 0 {name=p80_40_0 lab=tap10}
C {sky130_stdcells/buf_4.sym} 400 3400 0 0 {name=XD11_1 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 360 3400 0 0 {name=p81_-40_0 lab=tap10}
C {devices/lab_pin.sym} 440 3400 0 0 {name=p81_40_0 lab=d11_1}
C {sky130_stdcells/buf_4.sym} 800 3400 0 0 {name=XD11_2 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 760 3400 0 0 {name=p82_-40_0 lab=d11_1}
C {devices/lab_pin.sym} 840 3400 0 0 {name=p82_40_0 lab=d11_2}
C {sky130_stdcells/buf_4.sym} 1200 3400 0 0 {name=XD11_3 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 1160 3400 0 0 {name=p83_-40_0 lab=d11_2}
C {devices/lab_pin.sym} 1240 3400 0 0 {name=p83_40_0 lab=d11_3}
C {sky130_stdcells/buf_4.sym} 1600 3400 0 0 {name=XD11_4 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 1560 3400 0 0 {name=p84_-40_0 lab=d11_3}
C {devices/lab_pin.sym} 1640 3400 0 0 {name=p84_40_0 lab=d11_4}
C {sky130_stdcells/buf_4.sym} 0 3600 0 0 {name=XD11_5 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} -40 3600 0 0 {name=p85_-40_0 lab=d11_4}
C {devices/lab_pin.sym} 40 3600 0 0 {name=p85_40_0 lab=d11_5}
C {sky130_stdcells/buf_4.sym} 400 3600 0 0 {name=XD11_6 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 360 3600 0 0 {name=p86_-40_0 lab=d11_5}
C {devices/lab_pin.sym} 440 3600 0 0 {name=p86_40_0 lab=d11_6}
C {sky130_stdcells/buf_4.sym} 800 3600 0 0 {name=XD11_7 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 760 3600 0 0 {name=p87_-40_0 lab=d11_6}
C {devices/lab_pin.sym} 840 3600 0 0 {name=p87_40_0 lab=d11_7}
C {sky130_stdcells/buf_4.sym} 1200 3600 0 0 {name=XD11_8 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 1160 3600 0 0 {name=p88_-40_0 lab=d11_7}
C {devices/lab_pin.sym} 1240 3600 0 0 {name=p88_40_0 lab=tap11}
C {sky130_stdcells/buf_4.sym} 1600 3600 0 0 {name=XD12_1 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 1560 3600 0 0 {name=p89_-40_0 lab=tap11}
C {devices/lab_pin.sym} 1640 3600 0 0 {name=p89_40_0 lab=d12_1}
C {sky130_stdcells/buf_4.sym} 0 3800 0 0 {name=XD12_2 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} -40 3800 0 0 {name=p90_-40_0 lab=d12_1}
C {devices/lab_pin.sym} 40 3800 0 0 {name=p90_40_0 lab=d12_2}
C {sky130_stdcells/buf_4.sym} 400 3800 0 0 {name=XD12_3 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 360 3800 0 0 {name=p91_-40_0 lab=d12_2}
C {devices/lab_pin.sym} 440 3800 0 0 {name=p91_40_0 lab=d12_3}
C {sky130_stdcells/buf_4.sym} 800 3800 0 0 {name=XD12_4 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 760 3800 0 0 {name=p92_-40_0 lab=d12_3}
C {devices/lab_pin.sym} 840 3800 0 0 {name=p92_40_0 lab=d12_4}
C {sky130_stdcells/buf_4.sym} 1200 3800 0 0 {name=XD12_5 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 1160 3800 0 0 {name=p93_-40_0 lab=d12_4}
C {devices/lab_pin.sym} 1240 3800 0 0 {name=p93_40_0 lab=d12_5}
C {sky130_stdcells/buf_4.sym} 1600 3800 0 0 {name=XD12_6 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 1560 3800 0 0 {name=p94_-40_0 lab=d12_5}
C {devices/lab_pin.sym} 1640 3800 0 0 {name=p94_40_0 lab=d12_6}
C {sky130_stdcells/buf_4.sym} 0 4000 0 0 {name=XD12_7 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} -40 4000 0 0 {name=p95_-40_0 lab=d12_6}
C {devices/lab_pin.sym} 40 4000 0 0 {name=p95_40_0 lab=d12_7}
C {sky130_stdcells/buf_4.sym} 400 4000 0 0 {name=XD12_8 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 360 4000 0 0 {name=p96_-40_0 lab=d12_7}
C {devices/lab_pin.sym} 440 4000 0 0 {name=p96_40_0 lab=tap12}
C {sky130_stdcells/buf_4.sym} 800 4000 0 0 {name=XD13_1 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 760 4000 0 0 {name=p97_-40_0 lab=tap12}
C {devices/lab_pin.sym} 840 4000 0 0 {name=p97_40_0 lab=d13_1}
C {sky130_stdcells/buf_4.sym} 1200 4000 0 0 {name=XD13_2 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 1160 4000 0 0 {name=p98_-40_0 lab=d13_1}
C {devices/lab_pin.sym} 1240 4000 0 0 {name=p98_40_0 lab=d13_2}
C {sky130_stdcells/buf_4.sym} 1600 4000 0 0 {name=XD13_3 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 1560 4000 0 0 {name=p99_-40_0 lab=d13_2}
C {devices/lab_pin.sym} 1640 4000 0 0 {name=p99_40_0 lab=d13_3}
C {sky130_stdcells/buf_4.sym} 0 4200 0 0 {name=XD13_4 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} -40 4200 0 0 {name=p100_-40_0 lab=d13_3}
C {devices/lab_pin.sym} 40 4200 0 0 {name=p100_40_0 lab=d13_4}
C {sky130_stdcells/buf_4.sym} 400 4200 0 0 {name=XD13_5 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 360 4200 0 0 {name=p101_-40_0 lab=d13_4}
C {devices/lab_pin.sym} 440 4200 0 0 {name=p101_40_0 lab=d13_5}
C {sky130_stdcells/buf_4.sym} 800 4200 0 0 {name=XD13_6 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 760 4200 0 0 {name=p102_-40_0 lab=d13_5}
C {devices/lab_pin.sym} 840 4200 0 0 {name=p102_40_0 lab=d13_6}
C {sky130_stdcells/buf_4.sym} 1200 4200 0 0 {name=XD13_7 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 1160 4200 0 0 {name=p103_-40_0 lab=d13_6}
C {devices/lab_pin.sym} 1240 4200 0 0 {name=p103_40_0 lab=d13_7}
C {sky130_stdcells/buf_4.sym} 1600 4200 0 0 {name=XD13_8 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 1560 4200 0 0 {name=p104_-40_0 lab=d13_7}
C {devices/lab_pin.sym} 1640 4200 0 0 {name=p104_40_0 lab=tap13}
C {sky130_stdcells/buf_4.sym} 0 4400 0 0 {name=XD14_1 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} -40 4400 0 0 {name=p105_-40_0 lab=tap13}
C {devices/lab_pin.sym} 40 4400 0 0 {name=p105_40_0 lab=d14_1}
C {sky130_stdcells/buf_4.sym} 400 4400 0 0 {name=XD14_2 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 360 4400 0 0 {name=p106_-40_0 lab=d14_1}
C {devices/lab_pin.sym} 440 4400 0 0 {name=p106_40_0 lab=d14_2}
C {sky130_stdcells/buf_4.sym} 800 4400 0 0 {name=XD14_3 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 760 4400 0 0 {name=p107_-40_0 lab=d14_2}
C {devices/lab_pin.sym} 840 4400 0 0 {name=p107_40_0 lab=d14_3}
C {sky130_stdcells/buf_4.sym} 1200 4400 0 0 {name=XD14_4 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 1160 4400 0 0 {name=p108_-40_0 lab=d14_3}
C {devices/lab_pin.sym} 1240 4400 0 0 {name=p108_40_0 lab=d14_4}
C {sky130_stdcells/buf_4.sym} 1600 4400 0 0 {name=XD14_5 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 1560 4400 0 0 {name=p109_-40_0 lab=d14_4}
C {devices/lab_pin.sym} 1640 4400 0 0 {name=p109_40_0 lab=d14_5}
C {sky130_stdcells/buf_4.sym} 0 4600 0 0 {name=XD14_6 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} -40 4600 0 0 {name=p110_-40_0 lab=d14_5}
C {devices/lab_pin.sym} 40 4600 0 0 {name=p110_40_0 lab=d14_6}
C {sky130_stdcells/buf_4.sym} 400 4600 0 0 {name=XD14_7 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 360 4600 0 0 {name=p111_-40_0 lab=d14_6}
C {devices/lab_pin.sym} 440 4600 0 0 {name=p111_40_0 lab=d14_7}
C {sky130_stdcells/buf_4.sym} 800 4600 0 0 {name=XD14_8 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 760 4600 0 0 {name=p112_-40_0 lab=d14_7}
C {devices/lab_pin.sym} 840 4600 0 0 {name=p112_40_0 lab=tap14}
C {sky130_stdcells/buf_4.sym} 1200 4600 0 0 {name=XD15_1 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 1160 4600 0 0 {name=p113_-40_0 lab=tap14}
C {devices/lab_pin.sym} 1240 4600 0 0 {name=p113_40_0 lab=d15_1}
C {sky130_stdcells/buf_4.sym} 1600 4600 0 0 {name=XD15_2 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 1560 4600 0 0 {name=p114_-40_0 lab=d15_1}
C {devices/lab_pin.sym} 1640 4600 0 0 {name=p114_40_0 lab=d15_2}
C {sky130_stdcells/buf_4.sym} 0 4800 0 0 {name=XD15_3 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} -40 4800 0 0 {name=p115_-40_0 lab=d15_2}
C {devices/lab_pin.sym} 40 4800 0 0 {name=p115_40_0 lab=d15_3}
C {sky130_stdcells/buf_4.sym} 400 4800 0 0 {name=XD15_4 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 360 4800 0 0 {name=p116_-40_0 lab=d15_3}
C {devices/lab_pin.sym} 440 4800 0 0 {name=p116_40_0 lab=d15_4}
C {sky130_stdcells/buf_4.sym} 800 4800 0 0 {name=XD15_5 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 760 4800 0 0 {name=p117_-40_0 lab=d15_4}
C {devices/lab_pin.sym} 840 4800 0 0 {name=p117_40_0 lab=d15_5}
C {sky130_stdcells/buf_4.sym} 1200 4800 0 0 {name=XD15_6 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 1160 4800 0 0 {name=p118_-40_0 lab=d15_5}
C {devices/lab_pin.sym} 1240 4800 0 0 {name=p118_40_0 lab=d15_6}
C {sky130_stdcells/buf_4.sym} 1600 4800 0 0 {name=XD15_7 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 1560 4800 0 0 {name=p119_-40_0 lab=d15_6}
C {devices/lab_pin.sym} 1640 4800 0 0 {name=p119_40_0 lab=d15_7}
C {sky130_stdcells/buf_4.sym} 0 5000 0 0 {name=XD15_8 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} -40 5000 0 0 {name=p120_-40_0 lab=d15_7}
C {devices/lab_pin.sym} 40 5000 0 0 {name=p120_40_0 lab=tap15}
C {sky130_stdcells/dfrtp_1.sym} 400 5000 0 0 {name=XACQFF1 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 310 4980 0 0 {name=p121_-90_-20 lab=CAL_ACQ}
C {devices/lab_pin.sym} 310 5000 0 0 {name=p121_-90_0 lab=tap1}
C {devices/lab_pin.sym} 310 5020 0 0 {name=p121_-90_20 lab=RSTB}
C {devices/lab_pin.sym} 490 4980 0 0 {name=p121_90_-20 lab=qACQ1}
C {sky130_stdcells/dfrtp_1.sym} 800 5000 0 0 {name=XACQFF2 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 710 4980 0 0 {name=p122_-90_-20 lab=CAL_ACQ}
C {devices/lab_pin.sym} 710 5000 0 0 {name=p122_-90_0 lab=tap2}
C {devices/lab_pin.sym} 710 5020 0 0 {name=p122_-90_20 lab=RSTB}
C {devices/lab_pin.sym} 890 4980 0 0 {name=p122_90_-20 lab=qACQ2}
C {sky130_stdcells/dfrtp_1.sym} 1200 5000 0 0 {name=XACQFF3 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 1110 4980 0 0 {name=p123_-90_-20 lab=CAL_ACQ}
C {devices/lab_pin.sym} 1110 5000 0 0 {name=p123_-90_0 lab=tap3}
C {devices/lab_pin.sym} 1110 5020 0 0 {name=p123_-90_20 lab=RSTB}
C {devices/lab_pin.sym} 1290 4980 0 0 {name=p123_90_-20 lab=qACQ3}
C {sky130_stdcells/dfrtp_1.sym} 1600 5000 0 0 {name=XACQFF4 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 1510 4980 0 0 {name=p124_-90_-20 lab=CAL_ACQ}
C {devices/lab_pin.sym} 1510 5000 0 0 {name=p124_-90_0 lab=tap4}
C {devices/lab_pin.sym} 1510 5020 0 0 {name=p124_-90_20 lab=RSTB}
C {devices/lab_pin.sym} 1690 4980 0 0 {name=p124_90_-20 lab=qACQ4}
C {sky130_stdcells/dfrtp_1.sym} 0 5200 0 0 {name=XACQFF5 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} -90 5180 0 0 {name=p125_-90_-20 lab=CAL_ACQ}
C {devices/lab_pin.sym} -90 5200 0 0 {name=p125_-90_0 lab=tap5}
C {devices/lab_pin.sym} -90 5220 0 0 {name=p125_-90_20 lab=RSTB}
C {devices/lab_pin.sym} 90 5180 0 0 {name=p125_90_-20 lab=qACQ5}
C {sky130_stdcells/dfrtp_1.sym} 400 5200 0 0 {name=XACQFF6 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 310 5180 0 0 {name=p126_-90_-20 lab=CAL_ACQ}
C {devices/lab_pin.sym} 310 5200 0 0 {name=p126_-90_0 lab=tap6}
C {devices/lab_pin.sym} 310 5220 0 0 {name=p126_-90_20 lab=RSTB}
C {devices/lab_pin.sym} 490 5180 0 0 {name=p126_90_-20 lab=qACQ6}
C {sky130_stdcells/dfrtp_1.sym} 800 5200 0 0 {name=XACQFF7 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 710 5180 0 0 {name=p127_-90_-20 lab=CAL_ACQ}
C {devices/lab_pin.sym} 710 5200 0 0 {name=p127_-90_0 lab=tap7}
C {devices/lab_pin.sym} 710 5220 0 0 {name=p127_-90_20 lab=RSTB}
C {devices/lab_pin.sym} 890 5180 0 0 {name=p127_90_-20 lab=qACQ7}
C {sky130_stdcells/dfrtp_1.sym} 1200 5200 0 0 {name=XACQFF8 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 1110 5180 0 0 {name=p128_-90_-20 lab=CAL_ACQ}
C {devices/lab_pin.sym} 1110 5200 0 0 {name=p128_-90_0 lab=tap8}
C {devices/lab_pin.sym} 1110 5220 0 0 {name=p128_-90_20 lab=RSTB}
C {devices/lab_pin.sym} 1290 5180 0 0 {name=p128_90_-20 lab=qACQ8}
C {sky130_stdcells/dfrtp_1.sym} 1600 5200 0 0 {name=XACQFF9 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 1510 5180 0 0 {name=p129_-90_-20 lab=CAL_ACQ}
C {devices/lab_pin.sym} 1510 5200 0 0 {name=p129_-90_0 lab=tap9}
C {devices/lab_pin.sym} 1510 5220 0 0 {name=p129_-90_20 lab=RSTB}
C {devices/lab_pin.sym} 1690 5180 0 0 {name=p129_90_-20 lab=qACQ9}
C {sky130_stdcells/dfrtp_1.sym} 0 5400 0 0 {name=XACQFF10 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} -90 5380 0 0 {name=p130_-90_-20 lab=CAL_ACQ}
C {devices/lab_pin.sym} -90 5400 0 0 {name=p130_-90_0 lab=tap10}
C {devices/lab_pin.sym} -90 5420 0 0 {name=p130_-90_20 lab=RSTB}
C {devices/lab_pin.sym} 90 5380 0 0 {name=p130_90_-20 lab=qACQ10}
C {sky130_stdcells/dfrtp_1.sym} 400 5400 0 0 {name=XACQFF11 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 310 5380 0 0 {name=p131_-90_-20 lab=CAL_ACQ}
C {devices/lab_pin.sym} 310 5400 0 0 {name=p131_-90_0 lab=tap11}
C {devices/lab_pin.sym} 310 5420 0 0 {name=p131_-90_20 lab=RSTB}
C {devices/lab_pin.sym} 490 5380 0 0 {name=p131_90_-20 lab=qACQ11}
C {sky130_stdcells/dfrtp_1.sym} 800 5400 0 0 {name=XACQFF12 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 710 5380 0 0 {name=p132_-90_-20 lab=CAL_ACQ}
C {devices/lab_pin.sym} 710 5400 0 0 {name=p132_-90_0 lab=tap12}
C {devices/lab_pin.sym} 710 5420 0 0 {name=p132_-90_20 lab=RSTB}
C {devices/lab_pin.sym} 890 5380 0 0 {name=p132_90_-20 lab=qACQ12}
C {sky130_stdcells/dfrtp_1.sym} 1200 5400 0 0 {name=XACQFF13 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 1110 5380 0 0 {name=p133_-90_-20 lab=CAL_ACQ}
C {devices/lab_pin.sym} 1110 5400 0 0 {name=p133_-90_0 lab=tap13}
C {devices/lab_pin.sym} 1110 5420 0 0 {name=p133_-90_20 lab=RSTB}
C {devices/lab_pin.sym} 1290 5380 0 0 {name=p133_90_-20 lab=qACQ13}
C {sky130_stdcells/dfrtp_1.sym} 1600 5400 0 0 {name=XACQFF14 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 1510 5380 0 0 {name=p134_-90_-20 lab=CAL_ACQ}
C {devices/lab_pin.sym} 1510 5400 0 0 {name=p134_-90_0 lab=tap14}
C {devices/lab_pin.sym} 1510 5420 0 0 {name=p134_-90_20 lab=RSTB}
C {devices/lab_pin.sym} 1690 5380 0 0 {name=p134_90_-20 lab=qACQ14}
C {sky130_stdcells/dfrtp_1.sym} 0 5600 0 0 {name=XACQFF15 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} -90 5580 0 0 {name=p135_-90_-20 lab=CAL_ACQ}
C {devices/lab_pin.sym} -90 5600 0 0 {name=p135_-90_0 lab=tap15}
C {devices/lab_pin.sym} -90 5620 0 0 {name=p135_-90_20 lab=RSTB}
C {devices/lab_pin.sym} 90 5580 0 0 {name=p135_90_-20 lab=qACQ15}
C {sky130_stdcells/mux2_1.sym} 400 5600 0 0 {name=XACQMUX1_0 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 360 5580 0 0 {name=p136_-40_-20 lab=tap0}
C {devices/lab_pin.sym} 360 5620 0 0 {name=p136_-40_20 lab=tap1}
C {devices/lab_pin.sym} 360 5660 0 0 {name=p136_-40_60 lab=qACQ1}
C {devices/lab_pin.sym} 440 5600 0 0 {name=p136_40_0 lab=mACQ1_0}
C {sky130_stdcells/mux2_1.sym} 800 5600 0 0 {name=XACQMUX1_2 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 760 5580 0 0 {name=p137_-40_-20 lab=tap2}
C {devices/lab_pin.sym} 760 5620 0 0 {name=p137_-40_20 lab=tap3}
C {devices/lab_pin.sym} 760 5660 0 0 {name=p137_-40_60 lab=qACQ3}
C {devices/lab_pin.sym} 840 5600 0 0 {name=p137_40_0 lab=mACQ1_2}
C {sky130_stdcells/mux2_1.sym} 1200 5600 0 0 {name=XACQMUX1_4 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 1160 5580 0 0 {name=p138_-40_-20 lab=tap4}
C {devices/lab_pin.sym} 1160 5620 0 0 {name=p138_-40_20 lab=tap5}
C {devices/lab_pin.sym} 1160 5660 0 0 {name=p138_-40_60 lab=qACQ5}
C {devices/lab_pin.sym} 1240 5600 0 0 {name=p138_40_0 lab=mACQ1_4}
C {sky130_stdcells/mux2_1.sym} 1600 5600 0 0 {name=XACQMUX1_6 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 1560 5580 0 0 {name=p139_-40_-20 lab=tap6}
C {devices/lab_pin.sym} 1560 5620 0 0 {name=p139_-40_20 lab=tap7}
C {devices/lab_pin.sym} 1560 5660 0 0 {name=p139_-40_60 lab=qACQ7}
C {devices/lab_pin.sym} 1640 5600 0 0 {name=p139_40_0 lab=mACQ1_6}
C {sky130_stdcells/mux2_1.sym} 0 5800 0 0 {name=XACQMUX1_8 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} -40 5780 0 0 {name=p140_-40_-20 lab=tap8}
C {devices/lab_pin.sym} -40 5820 0 0 {name=p140_-40_20 lab=tap9}
C {devices/lab_pin.sym} -40 5860 0 0 {name=p140_-40_60 lab=qACQ9}
C {devices/lab_pin.sym} 40 5800 0 0 {name=p140_40_0 lab=mACQ1_8}
C {sky130_stdcells/mux2_1.sym} 400 5800 0 0 {name=XACQMUX1_10 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 360 5780 0 0 {name=p141_-40_-20 lab=tap10}
C {devices/lab_pin.sym} 360 5820 0 0 {name=p141_-40_20 lab=tap11}
C {devices/lab_pin.sym} 360 5860 0 0 {name=p141_-40_60 lab=qACQ11}
C {devices/lab_pin.sym} 440 5800 0 0 {name=p141_40_0 lab=mACQ1_10}
C {sky130_stdcells/mux2_1.sym} 800 5800 0 0 {name=XACQMUX1_12 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 760 5780 0 0 {name=p142_-40_-20 lab=tap12}
C {devices/lab_pin.sym} 760 5820 0 0 {name=p142_-40_20 lab=tap13}
C {devices/lab_pin.sym} 760 5860 0 0 {name=p142_-40_60 lab=qACQ13}
C {devices/lab_pin.sym} 840 5800 0 0 {name=p142_40_0 lab=mACQ1_12}
C {sky130_stdcells/mux2_1.sym} 1200 5800 0 0 {name=XACQMUX1_14 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 1160 5780 0 0 {name=p143_-40_-20 lab=tap14}
C {devices/lab_pin.sym} 1160 5820 0 0 {name=p143_-40_20 lab=tap15}
C {devices/lab_pin.sym} 1160 5860 0 0 {name=p143_-40_60 lab=qACQ15}
C {devices/lab_pin.sym} 1240 5800 0 0 {name=p143_40_0 lab=mACQ1_14}
C {sky130_stdcells/mux2_1.sym} 1600 5800 0 0 {name=XACQMUX2_0 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 1560 5780 0 0 {name=p144_-40_-20 lab=mACQ1_0}
C {devices/lab_pin.sym} 1560 5820 0 0 {name=p144_-40_20 lab=mACQ1_2}
C {devices/lab_pin.sym} 1560 5860 0 0 {name=p144_-40_60 lab=qACQ2}
C {devices/lab_pin.sym} 1640 5800 0 0 {name=p144_40_0 lab=mACQ2_0}
C {sky130_stdcells/mux2_1.sym} 0 6000 0 0 {name=XACQMUX2_2 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} -40 5980 0 0 {name=p145_-40_-20 lab=mACQ1_4}
C {devices/lab_pin.sym} -40 6020 0 0 {name=p145_-40_20 lab=mACQ1_6}
C {devices/lab_pin.sym} -40 6060 0 0 {name=p145_-40_60 lab=qACQ6}
C {devices/lab_pin.sym} 40 6000 0 0 {name=p145_40_0 lab=mACQ2_2}
C {sky130_stdcells/mux2_1.sym} 400 6000 0 0 {name=XACQMUX2_4 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 360 5980 0 0 {name=p146_-40_-20 lab=mACQ1_8}
C {devices/lab_pin.sym} 360 6020 0 0 {name=p146_-40_20 lab=mACQ1_10}
C {devices/lab_pin.sym} 360 6060 0 0 {name=p146_-40_60 lab=qACQ10}
C {devices/lab_pin.sym} 440 6000 0 0 {name=p146_40_0 lab=mACQ2_4}
C {sky130_stdcells/mux2_1.sym} 800 6000 0 0 {name=XACQMUX2_6 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 760 5980 0 0 {name=p147_-40_-20 lab=mACQ1_12}
C {devices/lab_pin.sym} 760 6020 0 0 {name=p147_-40_20 lab=mACQ1_14}
C {devices/lab_pin.sym} 760 6060 0 0 {name=p147_-40_60 lab=qACQ14}
C {devices/lab_pin.sym} 840 6000 0 0 {name=p147_40_0 lab=mACQ2_6}
C {sky130_stdcells/mux2_1.sym} 1200 6000 0 0 {name=XACQMUX4_0 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 1160 5980 0 0 {name=p148_-40_-20 lab=mACQ2_0}
C {devices/lab_pin.sym} 1160 6020 0 0 {name=p148_-40_20 lab=mACQ2_2}
C {devices/lab_pin.sym} 1160 6060 0 0 {name=p148_-40_60 lab=qACQ4}
C {devices/lab_pin.sym} 1240 6000 0 0 {name=p148_40_0 lab=mACQ4_0}
C {sky130_stdcells/mux2_1.sym} 1600 6000 0 0 {name=XACQMUX4_2 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 1560 5980 0 0 {name=p149_-40_-20 lab=mACQ2_4}
C {devices/lab_pin.sym} 1560 6020 0 0 {name=p149_-40_20 lab=mACQ2_6}
C {devices/lab_pin.sym} 1560 6060 0 0 {name=p149_-40_60 lab=qACQ12}
C {devices/lab_pin.sym} 1640 6000 0 0 {name=p149_40_0 lab=mACQ4_2}
C {sky130_stdcells/mux2_1.sym} 0 6200 0 0 {name=XACQMUX8_0 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} -40 6180 0 0 {name=p150_-40_-20 lab=mACQ4_0}
C {devices/lab_pin.sym} -40 6220 0 0 {name=p150_-40_20 lab=mACQ4_2}
C {devices/lab_pin.sym} -40 6260 0 0 {name=p150_-40_60 lab=qACQ8}
C {devices/lab_pin.sym} 40 6200 0 0 {name=p150_40_0 lab=ACQ}
C {sky130_stdcells/dfrtp_1.sym} 400 6200 0 0 {name=XRELFF1 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 310 6180 0 0 {name=p151_-90_-20 lab=CAL_REL}
C {devices/lab_pin.sym} 310 6200 0 0 {name=p151_-90_0 lab=tap1}
C {devices/lab_pin.sym} 310 6220 0 0 {name=p151_-90_20 lab=RSTB}
C {devices/lab_pin.sym} 490 6180 0 0 {name=p151_90_-20 lab=qREL1}
C {sky130_stdcells/dfrtp_1.sym} 800 6200 0 0 {name=XRELFF2 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 710 6180 0 0 {name=p152_-90_-20 lab=CAL_REL}
C {devices/lab_pin.sym} 710 6200 0 0 {name=p152_-90_0 lab=tap2}
C {devices/lab_pin.sym} 710 6220 0 0 {name=p152_-90_20 lab=RSTB}
C {devices/lab_pin.sym} 890 6180 0 0 {name=p152_90_-20 lab=qREL2}
C {sky130_stdcells/dfrtp_1.sym} 1200 6200 0 0 {name=XRELFF3 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 1110 6180 0 0 {name=p153_-90_-20 lab=CAL_REL}
C {devices/lab_pin.sym} 1110 6200 0 0 {name=p153_-90_0 lab=tap3}
C {devices/lab_pin.sym} 1110 6220 0 0 {name=p153_-90_20 lab=RSTB}
C {devices/lab_pin.sym} 1290 6180 0 0 {name=p153_90_-20 lab=qREL3}
C {sky130_stdcells/dfrtp_1.sym} 1600 6200 0 0 {name=XRELFF4 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 1510 6180 0 0 {name=p154_-90_-20 lab=CAL_REL}
C {devices/lab_pin.sym} 1510 6200 0 0 {name=p154_-90_0 lab=tap4}
C {devices/lab_pin.sym} 1510 6220 0 0 {name=p154_-90_20 lab=RSTB}
C {devices/lab_pin.sym} 1690 6180 0 0 {name=p154_90_-20 lab=qREL4}
C {sky130_stdcells/dfrtp_1.sym} 0 6400 0 0 {name=XRELFF5 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} -90 6380 0 0 {name=p155_-90_-20 lab=CAL_REL}
C {devices/lab_pin.sym} -90 6400 0 0 {name=p155_-90_0 lab=tap5}
C {devices/lab_pin.sym} -90 6420 0 0 {name=p155_-90_20 lab=RSTB}
C {devices/lab_pin.sym} 90 6380 0 0 {name=p155_90_-20 lab=qREL5}
C {sky130_stdcells/dfrtp_1.sym} 400 6400 0 0 {name=XRELFF6 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 310 6380 0 0 {name=p156_-90_-20 lab=CAL_REL}
C {devices/lab_pin.sym} 310 6400 0 0 {name=p156_-90_0 lab=tap6}
C {devices/lab_pin.sym} 310 6420 0 0 {name=p156_-90_20 lab=RSTB}
C {devices/lab_pin.sym} 490 6380 0 0 {name=p156_90_-20 lab=qREL6}
C {sky130_stdcells/dfrtp_1.sym} 800 6400 0 0 {name=XRELFF7 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 710 6380 0 0 {name=p157_-90_-20 lab=CAL_REL}
C {devices/lab_pin.sym} 710 6400 0 0 {name=p157_-90_0 lab=tap7}
C {devices/lab_pin.sym} 710 6420 0 0 {name=p157_-90_20 lab=RSTB}
C {devices/lab_pin.sym} 890 6380 0 0 {name=p157_90_-20 lab=qREL7}
C {sky130_stdcells/dfrtp_1.sym} 1200 6400 0 0 {name=XRELFF8 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 1110 6380 0 0 {name=p158_-90_-20 lab=CAL_REL}
C {devices/lab_pin.sym} 1110 6400 0 0 {name=p158_-90_0 lab=tap8}
C {devices/lab_pin.sym} 1110 6420 0 0 {name=p158_-90_20 lab=RSTB}
C {devices/lab_pin.sym} 1290 6380 0 0 {name=p158_90_-20 lab=qREL8}
C {sky130_stdcells/dfrtp_1.sym} 1600 6400 0 0 {name=XRELFF9 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 1510 6380 0 0 {name=p159_-90_-20 lab=CAL_REL}
C {devices/lab_pin.sym} 1510 6400 0 0 {name=p159_-90_0 lab=tap9}
C {devices/lab_pin.sym} 1510 6420 0 0 {name=p159_-90_20 lab=RSTB}
C {devices/lab_pin.sym} 1690 6380 0 0 {name=p159_90_-20 lab=qREL9}
C {sky130_stdcells/dfrtp_1.sym} 0 6600 0 0 {name=XRELFF10 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} -90 6580 0 0 {name=p160_-90_-20 lab=CAL_REL}
C {devices/lab_pin.sym} -90 6600 0 0 {name=p160_-90_0 lab=tap10}
C {devices/lab_pin.sym} -90 6620 0 0 {name=p160_-90_20 lab=RSTB}
C {devices/lab_pin.sym} 90 6580 0 0 {name=p160_90_-20 lab=qREL10}
C {sky130_stdcells/dfrtp_1.sym} 400 6600 0 0 {name=XRELFF11 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 310 6580 0 0 {name=p161_-90_-20 lab=CAL_REL}
C {devices/lab_pin.sym} 310 6600 0 0 {name=p161_-90_0 lab=tap11}
C {devices/lab_pin.sym} 310 6620 0 0 {name=p161_-90_20 lab=RSTB}
C {devices/lab_pin.sym} 490 6580 0 0 {name=p161_90_-20 lab=qREL11}
C {sky130_stdcells/dfrtp_1.sym} 800 6600 0 0 {name=XRELFF12 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 710 6580 0 0 {name=p162_-90_-20 lab=CAL_REL}
C {devices/lab_pin.sym} 710 6600 0 0 {name=p162_-90_0 lab=tap12}
C {devices/lab_pin.sym} 710 6620 0 0 {name=p162_-90_20 lab=RSTB}
C {devices/lab_pin.sym} 890 6580 0 0 {name=p162_90_-20 lab=qREL12}
C {sky130_stdcells/dfrtp_1.sym} 1200 6600 0 0 {name=XRELFF13 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 1110 6580 0 0 {name=p163_-90_-20 lab=CAL_REL}
C {devices/lab_pin.sym} 1110 6600 0 0 {name=p163_-90_0 lab=tap13}
C {devices/lab_pin.sym} 1110 6620 0 0 {name=p163_-90_20 lab=RSTB}
C {devices/lab_pin.sym} 1290 6580 0 0 {name=p163_90_-20 lab=qREL13}
C {sky130_stdcells/dfrtp_1.sym} 1600 6600 0 0 {name=XRELFF14 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 1510 6580 0 0 {name=p164_-90_-20 lab=CAL_REL}
C {devices/lab_pin.sym} 1510 6600 0 0 {name=p164_-90_0 lab=tap14}
C {devices/lab_pin.sym} 1510 6620 0 0 {name=p164_-90_20 lab=RSTB}
C {devices/lab_pin.sym} 1690 6580 0 0 {name=p164_90_-20 lab=qREL14}
C {sky130_stdcells/dfrtp_1.sym} 0 6800 0 0 {name=XRELFF15 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} -90 6780 0 0 {name=p165_-90_-20 lab=CAL_REL}
C {devices/lab_pin.sym} -90 6800 0 0 {name=p165_-90_0 lab=tap15}
C {devices/lab_pin.sym} -90 6820 0 0 {name=p165_-90_20 lab=RSTB}
C {devices/lab_pin.sym} 90 6780 0 0 {name=p165_90_-20 lab=qREL15}
C {sky130_stdcells/mux2_1.sym} 400 6800 0 0 {name=XRELMUX1_0 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 360 6780 0 0 {name=p166_-40_-20 lab=tap0}
C {devices/lab_pin.sym} 360 6820 0 0 {name=p166_-40_20 lab=tap1}
C {devices/lab_pin.sym} 360 6860 0 0 {name=p166_-40_60 lab=qREL1}
C {devices/lab_pin.sym} 440 6800 0 0 {name=p166_40_0 lab=mREL1_0}
C {sky130_stdcells/mux2_1.sym} 800 6800 0 0 {name=XRELMUX1_2 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 760 6780 0 0 {name=p167_-40_-20 lab=tap2}
C {devices/lab_pin.sym} 760 6820 0 0 {name=p167_-40_20 lab=tap3}
C {devices/lab_pin.sym} 760 6860 0 0 {name=p167_-40_60 lab=qREL3}
C {devices/lab_pin.sym} 840 6800 0 0 {name=p167_40_0 lab=mREL1_2}
C {sky130_stdcells/mux2_1.sym} 1200 6800 0 0 {name=XRELMUX1_4 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 1160 6780 0 0 {name=p168_-40_-20 lab=tap4}
C {devices/lab_pin.sym} 1160 6820 0 0 {name=p168_-40_20 lab=tap5}
C {devices/lab_pin.sym} 1160 6860 0 0 {name=p168_-40_60 lab=qREL5}
C {devices/lab_pin.sym} 1240 6800 0 0 {name=p168_40_0 lab=mREL1_4}
C {sky130_stdcells/mux2_1.sym} 1600 6800 0 0 {name=XRELMUX1_6 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 1560 6780 0 0 {name=p169_-40_-20 lab=tap6}
C {devices/lab_pin.sym} 1560 6820 0 0 {name=p169_-40_20 lab=tap7}
C {devices/lab_pin.sym} 1560 6860 0 0 {name=p169_-40_60 lab=qREL7}
C {devices/lab_pin.sym} 1640 6800 0 0 {name=p169_40_0 lab=mREL1_6}
C {sky130_stdcells/mux2_1.sym} 0 7000 0 0 {name=XRELMUX1_8 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} -40 6980 0 0 {name=p170_-40_-20 lab=tap8}
C {devices/lab_pin.sym} -40 7020 0 0 {name=p170_-40_20 lab=tap9}
C {devices/lab_pin.sym} -40 7060 0 0 {name=p170_-40_60 lab=qREL9}
C {devices/lab_pin.sym} 40 7000 0 0 {name=p170_40_0 lab=mREL1_8}
C {sky130_stdcells/mux2_1.sym} 400 7000 0 0 {name=XRELMUX1_10 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 360 6980 0 0 {name=p171_-40_-20 lab=tap10}
C {devices/lab_pin.sym} 360 7020 0 0 {name=p171_-40_20 lab=tap11}
C {devices/lab_pin.sym} 360 7060 0 0 {name=p171_-40_60 lab=qREL11}
C {devices/lab_pin.sym} 440 7000 0 0 {name=p171_40_0 lab=mREL1_10}
C {sky130_stdcells/mux2_1.sym} 800 7000 0 0 {name=XRELMUX1_12 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 760 6980 0 0 {name=p172_-40_-20 lab=tap12}
C {devices/lab_pin.sym} 760 7020 0 0 {name=p172_-40_20 lab=tap13}
C {devices/lab_pin.sym} 760 7060 0 0 {name=p172_-40_60 lab=qREL13}
C {devices/lab_pin.sym} 840 7000 0 0 {name=p172_40_0 lab=mREL1_12}
C {sky130_stdcells/mux2_1.sym} 1200 7000 0 0 {name=XRELMUX1_14 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 1160 6980 0 0 {name=p173_-40_-20 lab=tap14}
C {devices/lab_pin.sym} 1160 7020 0 0 {name=p173_-40_20 lab=tap15}
C {devices/lab_pin.sym} 1160 7060 0 0 {name=p173_-40_60 lab=qREL15}
C {devices/lab_pin.sym} 1240 7000 0 0 {name=p173_40_0 lab=mREL1_14}
C {sky130_stdcells/mux2_1.sym} 1600 7000 0 0 {name=XRELMUX2_0 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 1560 6980 0 0 {name=p174_-40_-20 lab=mREL1_0}
C {devices/lab_pin.sym} 1560 7020 0 0 {name=p174_-40_20 lab=mREL1_2}
C {devices/lab_pin.sym} 1560 7060 0 0 {name=p174_-40_60 lab=qREL2}
C {devices/lab_pin.sym} 1640 7000 0 0 {name=p174_40_0 lab=mREL2_0}
C {sky130_stdcells/mux2_1.sym} 0 7200 0 0 {name=XRELMUX2_2 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} -40 7180 0 0 {name=p175_-40_-20 lab=mREL1_4}
C {devices/lab_pin.sym} -40 7220 0 0 {name=p175_-40_20 lab=mREL1_6}
C {devices/lab_pin.sym} -40 7260 0 0 {name=p175_-40_60 lab=qREL6}
C {devices/lab_pin.sym} 40 7200 0 0 {name=p175_40_0 lab=mREL2_2}
C {sky130_stdcells/mux2_1.sym} 400 7200 0 0 {name=XRELMUX2_4 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 360 7180 0 0 {name=p176_-40_-20 lab=mREL1_8}
C {devices/lab_pin.sym} 360 7220 0 0 {name=p176_-40_20 lab=mREL1_10}
C {devices/lab_pin.sym} 360 7260 0 0 {name=p176_-40_60 lab=qREL10}
C {devices/lab_pin.sym} 440 7200 0 0 {name=p176_40_0 lab=mREL2_4}
C {sky130_stdcells/mux2_1.sym} 800 7200 0 0 {name=XRELMUX2_6 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 760 7180 0 0 {name=p177_-40_-20 lab=mREL1_12}
C {devices/lab_pin.sym} 760 7220 0 0 {name=p177_-40_20 lab=mREL1_14}
C {devices/lab_pin.sym} 760 7260 0 0 {name=p177_-40_60 lab=qREL14}
C {devices/lab_pin.sym} 840 7200 0 0 {name=p177_40_0 lab=mREL2_6}
C {sky130_stdcells/mux2_1.sym} 1200 7200 0 0 {name=XRELMUX4_0 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 1160 7180 0 0 {name=p178_-40_-20 lab=mREL2_0}
C {devices/lab_pin.sym} 1160 7220 0 0 {name=p178_-40_20 lab=mREL2_2}
C {devices/lab_pin.sym} 1160 7260 0 0 {name=p178_-40_60 lab=qREL4}
C {devices/lab_pin.sym} 1240 7200 0 0 {name=p178_40_0 lab=mREL4_0}
C {sky130_stdcells/mux2_1.sym} 1600 7200 0 0 {name=XRELMUX4_2 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} 1560 7180 0 0 {name=p179_-40_-20 lab=mREL2_4}
C {devices/lab_pin.sym} 1560 7220 0 0 {name=p179_-40_20 lab=mREL2_6}
C {devices/lab_pin.sym} 1560 7260 0 0 {name=p179_-40_60 lab=qREL12}
C {devices/lab_pin.sym} 1640 7200 0 0 {name=p179_40_0 lab=mREL4_2}
C {sky130_stdcells/mux2_1.sym} 0 7400 0 0 {name=XRELMUX8_0 VGND=GND VNB=GND VPB=VDD VPWR=VDD prefix=sky130_fd_sc_hd__}
C {devices/lab_pin.sym} -40 7380 0 0 {name=p180_-40_-20 lab=mREL4_0}
C {devices/lab_pin.sym} -40 7420 0 0 {name=p180_-40_20 lab=mREL4_2}
C {devices/lab_pin.sym} -40 7460 0 0 {name=p180_-40_60 lab=qREL8}
C {devices/lab_pin.sym} 40 7400 0 0 {name=p180_40_0 lab=REL}
C {devices/ipin.sym} 0 0 0 0 {name=port0 lab=IN}
C {devices/ipin.sym} 200 0 0 0 {name=port1 lab=CAL}
C {devices/ipin.sym} 400 0 0 0 {name=port2 lab=CAL_MODE}
C {devices/ipin.sym} 600 0 0 0 {name=port3 lab=CAL_ACQ}
C {devices/ipin.sym} 800 0 0 0 {name=port4 lab=CAL_REL}
C {devices/ipin.sym} 1000 0 0 0 {name=port5 lab=RSTB}
C {devices/opin.sym} 1200 0 0 0 {name=port6 lab=ACQ}
C {devices/opin.sym} 1400 0 0 0 {name=port7 lab=REL}
C {devices/ipin.sym} 1600 0 0 0 {name=port8 lab=VDD}
C {devices/ipin.sym} 1800 0 0 0 {name=port9 lab=GND}
