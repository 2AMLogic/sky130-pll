v {xschem version=3.4.7 file_version=1.2
* DR-010 loaded I/Q top. VCOCLK drives the divide-by-two cell.
* I drives both the integer-N feedback counter and the CLK output buffer.
* Q drives the identical CLK90 buffer. Both dividers share RESETB.
}
G {}
V {}
S {}
E {}
C {design/pfd-cp/pfd_cp.sym} 0 0 0 0 {name=XPFDCP}
C {design/loop-filter/loop_filter.sym} 900 0 0 0 {name=XLF}
C {design/vco/vco_ring5.sym} 1800 0 0 0 {name=XVCO}
C {design/divider/divider_intN.sym} 1800 900 0 0 {name=XDIV}
C {devices/lab_pin.sym} 130 0 0 0 {name=p1 sig_type=std_logic lab=CP}
C {devices/lab_pin.sym} 770 0 0 0 {name=p2 sig_type=std_logic lab=CP}
C {devices/lab_pin.sym} 1030 0 0 0 {name=p3 sig_type=std_logic lab=VCTRL}
C {devices/lab_pin.sym} 1670 0 0 0 {name=p4 sig_type=std_logic lab=VCTRL}
C {devices/lab_pin.sym} -130 40 0 0 {name=p5 sig_type=std_logic lab=FBCLK}
C {devices/lab_pin.sym} 1930 900 0 0 {name=p6 sig_type=std_logic lab=FBCLK}
C {devices/lab_pin.sym} 1670 760 0 0 {name=p7 sig_type=std_logic lab=I}
C {devices/lab_pin.sym} 1800 -80 0 0 {name=p8 sig_type=std_logic lab=VDD}
C {devices/lab_pin.sym} 1800 720 0 0 {name=p9 sig_type=std_logic lab=VDD}
C {devices/lab_pin.sym} 900 80 0 0 {name=p10 sig_type=std_logic lab=GND}
C {devices/lab_pin.sym} 1800 80 0 0 {name=p11 sig_type=std_logic lab=GND}
C {devices/lab_pin.sym} 1800 1080 0 0 {name=p12 sig_type=std_logic lab=GND}
C {devices/iopin.sym} 0 -120 0 0 {name=p13 lab=VDD}
C {devices/iopin.sym} 0 120 0 0 {name=p14 lab=GND}
C {devices/ipin.sym} -130 -40 0 0 {name=p15 lab=REF}
C {devices/ipin.sym} 1670 800 0 0 {name=p16 lab=RESETB}
C {devices/ipin.sym} 1670 840 0 0 {name=p17 lab=NSEL0}
C {devices/ipin.sym} 1670 880 0 0 {name=p18 lab=NSEL1}
C {devices/ipin.sym} 1670 920 0 0 {name=p19 lab=NSEL2}
C {devices/ipin.sym} 1670 960 0 0 {name=p20 lab=NSEL3}
C {devices/ipin.sym} 1670 1000 0 0 {name=p21 lab=NSEL4}
C {devices/ipin.sym} 1670 1040 0 0 {name=p22 lab=NSEL5}
C {devices/lab_pin.sym} 1930 0 0 0 {name=p23 sig_type=std_logic lab=VCOCLK}
C {design/clk-buf/clk_buf.sym} 2300 0 0 0 {name=XBUF}
C {devices/lab_pin.sym} 2170 0 0 0 {name=p24 sig_type=std_logic lab=I}
C {devices/lab_pin.sym} 2300 -80 0 0 {name=p25 sig_type=std_logic lab=VDD}
C {devices/lab_pin.sym} 2300 80 0 0 {name=p26 sig_type=std_logic lab=GND}
C {devices/opin.sym} 2430 0 0 0 {name=p27 lab=CLK}
C {design/divider-iq/divider_iq.sym} 1800 360 0 0 {name=XIQ}
C {devices/lab_pin.sym} 1800 260 0 0 {name=p28 lab=VDD}
C {devices/lab_pin.sym} 1800 460 0 0 {name=p29 lab=GND}
C {devices/lab_pin.sym} 1670 340 0 0 {name=p30 lab=VCOCLK}
C {devices/lab_pin.sym} 1670 380 0 0 {name=p31 lab=RESETB}
C {devices/lab_pin.sym} 1930 340 0 0 {name=p32 lab=I}
C {devices/lab_pin.sym} 1930 380 0 0 {name=p33 lab=Q}
C {design/clk-buf/clk_buf.sym} 2300 360 0 0 {name=XBUF90}
C {devices/lab_pin.sym} 2170 360 0 0 {name=p34 lab=Q}
C {devices/lab_pin.sym} 2300 280 0 0 {name=p35 lab=VDD}
C {devices/lab_pin.sym} 2300 440 0 0 {name=p36 lab=GND}
C {devices/opin.sym} 2430 360 0 0 {name=p37 lab=CLK90}
C {devices/title.sym} -200 1400 0 0 {name=l1 author="2AM Logic, closed-loop I/Q PLL"}
