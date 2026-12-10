# Bill of materials

Indicative parts for a first carrier board. Prices are roughly what a hobby
buyer pays in small quantity; the point of the table is the *reason* for each
choice, not the part number.

## The FPGA and the host

| part | why |
|---|---|
| Lattice ECP5 LFE5UM5G-25F-8BG256C | 197 user I/O (the design uses 161), and a fully open source toolchain (yosys + nextpnr-ecp5 + ecppack): no licence, no seat, no vendor account. The 85F die does not come in CABGA256 - the 25F does |
| RP2350 module (or ESP32-S3 module) | the host MCU, on a module socket so it can be swapped; drives the command port and does the module drivers |
| 12 MHz oscillator + 2 x 22 pF | the fabric's clock; 12 MHz divides cleanly into I2C and UART dividers |
| SWD/USB headers | programming the FPGA, talking to the MCU |

Why an ECP5 and not something smaller: the open source flow is worth more than
the silicon. A cheap iCE40 board will not take a 112-source crossbar, and
nextpnr-ecp5 is free.

## Power

| part | why |
|---|---|
| 3.3 V LDO (e.g. AP2112K-3.3) | the FPGA and the logic |
| 5 V buck (e.g. TPS62130) | the 5 V rail input |
| Per slot: 5 V load switch (TPS22919 or similar) | one switched 5 V rail per slot |
| Per slot: 3.3 V load switch | one switched 3.3 V rail per slot |
| Per slot: 2 x Schottky diodes OR-ing the rails | lets a 5 V module and a 3.3 V module share a slot's power pin |
| Bulk and local decoupling | 10 uF per rail, 100 nF per load switch |

The rails are switched so that a module drawing too much current cannot drag
the whole board down - the symptom of a bad module should be that *its* slot
goes away, not that the hub reboots.

## Level shifting

| part | why |
|---|---|
| TXS0108E (or TXS0104E pairs), one per slot | eight bidirectional lines per slot; auto-directioning, so inputs and outputs work without a direction pin |
| BSS138 bidirectional shifter (or a dedicated open-drain I2C shifter), for the two I2C lines of each slot | the TXS0108E's edge-rate accelerator does not like open-drain buses; I2C wants a plain bidirectional MOSFET stage |

This is the part that makes 5 V modules safe on a 3.3 V fabric. A resistor
divider would work for inputs only; the modules need to drive back.

## Connectors

| part | why |
|---|---|
| 2.54 mm 1x10 socket header, 10 off | the female side of each slot |
| 2.54 mm 1x10 pin header, 10 off | the male side of each slot, carrying the same nets |
| 2.54 mm header for the MCU module | the host |
| 2.54 mm header for the command port and power | service access |

Both headers are on the same nets on purpose: the silkscreen draws the tie
and names the net, so a module can be fitted either way up.

## Optional

| part | why |
|---|---|
| TCA4423 or similar I2C buffer | if the carrier should also be an I2C target for a host that wants to drive the hub directly |
| Neopixel or discrete LEDs per slot | seeing which slot is powered without a debugger |
| Analog section | not in v1: no ADC yet |

## Not in v1

- No ADC. Analog modules need their own converter or a future slot with one.
- No hot plug detection. The host knows what it planned for.
- No battery or power measurement.
