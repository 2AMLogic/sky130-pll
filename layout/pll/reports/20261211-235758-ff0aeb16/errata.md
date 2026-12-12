# Erratum for PLL layout record 20261211-235758-ff0aeb16

The multi-label audit in the [routed build](record.md#routed-build-route-spot-check)
establishes group ownership for all 53 nodes. Each node's labels fit one
schematic net, and that net allows the observed device class and terminal type
in the named standard-cell instance or generator group.

The two data inputs of `divider_intN_XLDMUX1` illustrate the limit. Moving
NFET `$75`'s gate from `A0|DDEC1|X` to `A1|L1|X` still passes because both
inputs allow an NFET gate in that instance. A MOS array likewise shares
allowances across its members. The separate whole-PLL LVS comparison on the
recorded GDS matched 310/310 nets and 579/579 devices with zero errors.

## Top-level supply routing

The stored `route-spot-check/build.json` lists VDD on `metal5` and GND on the
base plane. Those values came from the initial layer selection. The final
`route-spot-check/compose.top.request.json` assigns the VDD backbone to
`metal6` and the GND backbone to `metal5`. Its compose response reports all
three VDD legs and all four GND legs routed.
