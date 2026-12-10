# Architecture

## The problem

Breadboarding a module means answering three questions for every wire: which
pin of module A goes to which pin of module B, what voltage does that pin
expect, and is the line bidirectional. Do it for five modules and it is a
hundred decisions, all of them made with your hands.

The market does not agree on any of it. Adafruit puts VCC and GND first and
then the signals. SparkFun often puts GND first. A PIR module is usually
"VCC, OUT, GND" with the ground in the middle. One module wants 5 V, its
neighbour wants 3.3 V, and both hang off the same microcontroller.

## The idea

Move the wiring into an FPGA and let it be software.

```
        +-----------+   SPI    +-----------+   10 slots     +--------+
        |    MCU    | <------> |   FPGA    | <-----------> | module |
        |  (host)  |  command  |  crossbar |   slot pins   |  (any) |
        +-----------+   port    +-----------+               +--------+
                                            |
                                       level shifter
                                       per slot, 8 lines
```

The FPGA holds a **crossbar**: 121 sources, 104 destinations, any source to any
destination. The destinations are physical pins - the eight signal pins of
each of ten slots, plus sixteen lines back to the MCU. The host writes a
table of 96 entries into the fabric and commits it; after that the fabric
*is* the wiring.

Three things fall out of that:

1. **Adding a module needs no new wires.** The connector is there, the rail is
   there, and the FPGA makes the connections.
2. **Modules can disagree.** A 5 V module and a 3.3 V module sit side by side;
   each slot has its own level shifter and its own switched rail.
3. **The host talks to the modules through the FPGA**, so the MCU's own pin
   count stops mattering.

## Why the FPGA, and why this one

The FPGA has to do three jobs at once: switch signals, generate bus traffic
(SPI, I2C, UART), and survive being reconfigured at runtime.

- **Lattice ECP5 (LFE5UM5G-25F-8BG256C)** is the target. 197 user I/O,
  and - just as important - a completely open source toolchain: yosys,
  nextpnr-ecp5 and ecppack do the whole flow for free, no vendor licence, no
  seat. (The 85F die does not come in the 256 ball package; the 25F does, and
  it is the part with the I/O count this design needs.)  The design places,
  routes and packs: 161 of 197 I/O used, 12,384 LUT-equivalents, 2,474
  flip-flops, and a maximum frequency of 82 MHz against a 12 MHz clock -
  about five times the margin it needs.
- **The fabric is a fixed bitstream, the wiring is a runtime table.** No soft
  core, no bootloader, no bitstream swapping. The FPGA boots once and then
  does nothing but switch, which is why the design is small enough to verify.
- **A soft core is the natural next step**, and the register interface is
  already shaped for it: a soft core would parse a manifest and write the
  same route table the host writes today. That is how the hub eventually
  configures itself with no host at all.

## The crossbar

### Sources (what can drive a line)

| id | source |
|---|---|
| 0 | nothing - the line is released |
| 1, 2 | I2C0 SDA, SCL - open drain, driven by the I2C engine |
| 3, 4 | SPI0 SCK, MOSI - driven by the SPI engine |
| 5..14 | SPI0 CS0..CS9 - one chip select per slot |
| 15 | UART0 TX |
| 16..31 | MCU -> FPGA lines |
| 32..111 | slot pin feedback - what a module is driving |

### Destinations (what can be driven)

| id | destination |
|---|---|
| 0..79 | the eight signal pins of each of the ten slots |
| 80..95 | FPGA -> MCU lines, so the MCU can read module signals |

Each destination holds a four bit entry: source id (7 bits), drive enable,
pull-up, open-drain. The table lives in a shadow bank and is copied to the
active bank on commit, so a half written table never takes effect on a slot.

### Open drain

I2C lines are open drain: the fabric drives low or releases, never high. The
engine holds the line released when it is idle, so the module's own pull-up
does the work. A destination with the open-drain flag set drives its pin only
when its source value is low.

### Why the buses live in the fabric

I2C and SPI are buses: several devices share one pair of wires. If the FPGA
simply wired slot pin to slot pin, every device would need its own wire pair
back to the controller, which is exactly what we are trying to avoid.

So the FPGA *is* the bus. The SPI engine generates SCK, MOSI and a chip
select per slot; the crossbar fans those out to whichever slots the plan
says need them. A module's MISO is a slot pin, and the engine samples the
addressed device's own pin - which is why several I2C devices can sit on the
carrier without a shared wire.

The cost is that the host cannot bit-bang a bus on a slot pin. The cost of
not doing it is that every device needs its own wires. The first is cheaper.

## The engines

| engine | what it does |
|---|---|
| SPI master | mode 0, MSB first, one byte at a time; the addressed device's MISO pin is configured through ENG_FB |
| I2C master | byte level: start, address, acknowledge, data, stop |
| UART | transmitter and receiver with a 16 byte receive buffer |

Each engine samples one module pin, chosen by the plan and written to the
ENG_FB register. Everything else is a source in the crossbar.

## Change detection

A module's interrupt line (a PIR output, a button, a sensor's INT) is routed
to one of the sixteen FPGA -> MCU lines. The fabric watches those lines and
sets a sticky event bit when one changes; the MCU reads EVENT, acts, and
clears it. The MCU never has to poll.

## The I/O budget

| thing | count |
|---|---|
| slot signal pins | 11 slots x 8 = 88 (one bidirectional pin each) |
| MCU -> FPGA | 16 |
| FPGA -> MCU | 16 |
| switched rails | 10 enable + 10 select |
| command port | 4 |
| clock, reset, LEDs | 6 |
| **total** | **161 of 197 I/O** |

The slot signals are *one* pin each, not two: the level shifter is
auto-directioning, so the FPGA drives the line when the plan says so and
reads it when the module does. That halves the pin budget and matches the
board.

An ECP5 in CABGA256 has 197 user I/O, so the build has room to grow to
sixteen slots on the same package. The real pin map is in
`boards/hub_v1.json`, taken from a placed design, and the constraint file is
generated from it - so the two cannot drift apart.

## What is deliberately not here

- **Analog.** There is no ADC here. A module with an analog output needs its
  own converter, or a slot with an ADC behind it.
- **Programmable module behaviour.** The hub does not run the module's
  firmware. It moves the wires. The code that talks to the module is the
  host's job - which is where the AI earns its keep.
- **Hot plug.** Nothing detects that a module was just plugged in. The host
  knows what it asked for; the plan says what is there.
