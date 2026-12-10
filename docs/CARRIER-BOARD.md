# The carrier board

The carrier is deliberately dull: the same board works for every plan. The
FPGA does the wiring, so the board only has to provide connectors, rails and
level shifters.

## Slots

Eleven slots. Each slot is a row of ten pins:

- eight **signal** pins, each one an FPGA I/O through its own level shifter
- one **power** pin, the switched rail for that slot
- one **ground** pin

Every slot also has a **female header and a male header carrying the same
nets**, so a module with soldered male pins drops into the female socket and
a module with a socket header plugs onto the male pins. Same wiring either
way. The silkscreen draws the tie between the two and names the net.

## Pin flavors: why there is more than one kind of slot

This is the part that makes the whole thing work without jumpers.

Module pin orders in the wild:

```
VCC, GND, SDA, SCL        the common one
GND, VCC, CE, CSN, ...    radio modules
SDA, SCL, VCC, GND        I2C modules that put power last
CS, MOSI, MISO, SCK, VCC, GND    SPI modules
VCC, OUT, GND             PIR and relay modules, ground in the middle
```

Module pin N lands on slot pin N - a header is a header. So the only thing
that can vary is where the power pair sits. The carrier therefore carries
slots of several *flavors*:

| flavor | pin 1 | pin 2 | ... | power pair |
|---|---|---|---|---|
| `pwr_first` | VCC | GND | signals | 1, 2 |
| `gnd_first` | GND | VCC | signals | 2, 1 |
| `pwr_at2` | signal | signal | VCC, GND, signals | 3, 4 |
| `pwr_at2_rev` | signal | signal | GND, VCC, signals | 4, 3 |
| `pwr_at3` | signals | VCC | GND, signals | 4, 5 |
| `pwr_at4` | signals | VCC | GND, signals | 5, 6 |
| `pwr_last` | signals | ... | VCC, GND | 9, 10 |
| `pwr_last_rev` | signals | ... | GND, VCC | 10, 9 |
| `pwr_split` | VCC | signal | GND, signals | 1, 3 |
| `pwr_split_rev` | signals | VCC, GND | ... | 3, 1 |

The v1 board has eleven slots: three `pwr_first` (the common case), two
`gnd_first`, two `pwr_split` (a PIR and a BME280 both want ground third), and
one each of `pwr_at2`, `pwr_at3`, `pwr_at4` and `pwr_last`.

The planner matches a module's pin order against the slots and puts it in
the one that fits exactly. If nothing fits, it says so, with the pin order it
wanted - which is the signal that the carrier needs another flavor, not that
the user needs a jumper.

## STEMMA QT

Adafruit's modern breakouts put power on a 2-pin STEMMA QT connector (2 mm
pitch JST) and leave the signals on a 2.54 mm header - product 2652 (the
BME280) and product 938 (the 128x64 OLED) are both STEMMA QT parts now.
That is a different shape from the classic "VCC, GND, signals" header, so
every slot carries a STEMMA QT socket as well: a breakout plugs straight in
for power, and only the signals need the header.

The board model carries it: every slot has a STEMMA QT socket (J1Q, J2Q,
...) wired to that slot's switched rail and ground, and a manifest says so with
`"power": {"connector": "stemma_qt"}`.

There are two cases, and the manifest distinguishes them:

- The module **has** power pins on its header (GND, VIN) *and* a STEMMA QT
  socket - the socket is a pass-through of the slot's rail, and the header's
  power pins are what the plan routes. The Adafruit OLED is this shape.
- The module has **no** power pin at all - then the socket *is* its power
  path, and the planner only requires that its signals land on signal
  positions. That is a relaxation, and a safe one: nothing can put a module's
  power onto a signal.

The per-module signal header order still has to be read off the drawing, so
the library entries stay unverified until someone has looked at them.

## Power

Two rails on the board: 3.3 V and 5 V, both switched.

Each slot has its own load switch (a 5 V rail and a 3.3 V rail in parallel,
one enabled at a time), so a 5 V PIR and a 3.3 V sensor can sit in adjacent
slots without fighting. The FPGA picks the rail per slot from the plan and
commits it together with the route table, so a module never sees its rail
change without its wiring changing at the same moment.

The rail choice follows the module's *nominal* voltage, not its tolerance: a
module that says "3.3 V nominal, 5 V maximum" gets 3.3 V.

## Level shifting

Eight lines per slot through a TXS0108E bidirectional level shifter. The FPGA
side is 3.3 V; the module side follows whatever the module wants. The shifter
is auto-directioning, so a single chip covers inputs and outputs, and the
module and the FPGA share one pin per signal - which is why the FPGA only
needs 161 I/O for the whole carrier.

The I2C lines are the exception. I2C is open drain, and the TXS0108E's
edge-rate accelerator does not behave on an open-drain bus. Use a plain
bidirectional MOSFET stage (BSS138) or a dedicated open-drain shifter for the
two I2C lines of each slot.

## Silkscreen

The silkscreen has to answer, for every pin, "what is this connected to".
For each slot it prints:

- the slot number and its flavor
- the female pin number (F1..F10) and the male pin number (M1..M10)
- the tie line between them
- the net name: `PWR_S3` for the rail, `GND`, or `S3P4` for a signal

`hubcfg silkscreen` renders that as SVG, and `hubcfg compile` writes it
alongside the plan, with the module the AI put in each slot annotated on it.

The carrier's silkscreen does not change when the plan changes - only the
annotation does. The tie structure and the net names are fixed by the board.

## Connectors

- Slot headers: 2.54 mm, 1x10, female socket (J1F..J10F) and male pins
  (J1M..J10M) side by side, both carrying the same nets.
- The FPGA: LFE5UM5G-25F-8BG256C. The 85F die does not come in the 256
  ball package; the 25F does, and the design needs 161 of its 197 I/O.
- The host MCU: a module socket - an RP2350 or ESP32-S3 module - so the hub
  can be driven from USB or from a Pi.

## Layout notes

- Keep the level shifter close to the slot connector: the module side is the
  noisy end.
- The FPGA's I/O and the slot connectors should be far from the SPI command
  port - that port is the one thing running at 1 MHz while everything else
  races.
- Decoupling on every rail, per slot. A module that browns out should brown
  out on its own slot, not on the whole board.
- The FPGA pin map in `boards/hub_v1.json` is a placeholder until the real
  package pin numbers are in; `hubcfg verify --lpf` checks it against a
  nextpnr constraint file.
