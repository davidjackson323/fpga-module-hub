# What is next

The honest list, in the order it blocks something.

## 1. The control plane: the FPGA has to program the crosspoints

Each socket's crosspoint address and enable lines live on I2C GPIO expanders,
and the FPGA writes them. The I2C engine today moves **one byte per
transaction**, driven by the host, which is enough for module traffic and not
enough for programming an expander (that needs a register address and a
value, back to back, with one start and one stop).

So the engine needs a **burst mode**: push bytes into a small fifo, command the
sequence, and the engine sends them all in one transaction.

An attempt at this went in and then came back out. Two things came out of it
worth writing down:

- **The start condition.** The engine starts a transaction by pulling SDA low
  while SCL is high. If SCL is still low from the previous transaction, raising
  it produces a **spurious clock edge**, and the byte shifts by a bit. The
  sequence path exposed this; the single byte path hid it, because the host
  always spaced its transactions far enough apart for the bus to be released.
  The fix is to release SCL high first and only then pull SDA down.
- **How to test it.** The testbench has to decode the byte the way a real
  device does - eight data bits, then the acknowledge - and compare it with
  what was sent. Comparing the acknowledge alone, which is what the test does
  now, will not catch a bit that is in the wrong place.

## 2. The microcontroller side needs board descriptions

The module library is manifests. The microcontroller matrix needs the same
thing for the boards it carries: a Pico 2 W, an Uno. Same format, same
verification - read the pin order off the board's own silkscreen, mark it
verified, say where the reading came from.

The hub identifies a board (the Pico's unique id, the Uno's board id over the
bootloader). What it cannot do yet is work out an **arbitrary** third party
board's pin roles; that has to be declared. Which is the same bargain as the
module side, and worth being honest about.

## 3. The board

The carrier is a floorplan (`tools/make_floorplan.py --topology matrix`), a
BOM and a netlist. It needs:

- a **KiCad schematic** - the netlist is there (`artifacts/netlist.txt` ✓)
- a **layout**, and the decision about the power multiplexer: a per slot
  jumper (cheap, one manual setting) or per position MOSFETs (programmable,
  about twenty parts a socket)
- the **crosspoint width**: eleven sockets need four address bits, so the
  crosspoints have to reach sixteen groups

## 4. Bring-up

Nothing has run on silicon. The first board should be checked with the sense
path (`hub_read_sense`) and a bus scan before anything else is trusted.

## 5. The library

Eight manifests are still unverified. The method is in
`docs/AI-PLANNING.md` - read the pin order off the board's own silkscreen
photographs, because the product pages do not have it. Two are done (the
Adafruit OLED and the BME280) and the method works.
