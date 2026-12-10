# The board with the matrices on both sides

Jack's proposal: the FPGA in the centre, a matrix of microcontroller sockets
on the left, a matrix of module sockets on the right, and the hub working out
for itself what is plugged in where.

This is the hardware design for that, with the numbers worked out. It replaces
the flavored-slot carrier, and it is the better answer to "the module's pins
are in whatever order the maker chose" - which is the problem the flavors
were a workaround for.

## The topology

```
   MCU sockets            FPGA                module sockets
  +----------+     +--------------+        +----------+
  | Pico 2 W |     |              |        |  BME280  |
  |  Uno     | --> |  crossbar    | -->    |  nRF24   |
  |  ...     |     |  engines     |        |  PIR     |
  +----------+     +--------------+        +----------+
   ^  16x16          ^  8 x 11            ^  8x8 per
   crosspoint          pin groups            socket
```

Every socket - on both sides - has a small crosspoint in it. The socket's pins
reach any of the FPGA's pin groups through it, and the permutation of the
pins happens in the socket. The FPGA's crossbar then does what it always did:
route those groups wherever the plan says, including onto another module's
pins.

## Your question: more than one pin per row

Yes, and here is exactly how.

In a plain crosspoint, a row is one FPGA pin and it reaches every column, but
only one column at a time - so the number of *simultaneous* connections is
the number of rows. Putting a multiplexer tree in front of the crosspoint
multiplies the *reach* (a pin reaches four times as many sockets) but not the
simultaneity: the FPGA pin is still the shared resource, and it still serves
one connection at a time.

So a single big matrix does not buy what we want:

```
one 88 x 88 crosspoint        : 7744 switches
a crosspoint inside each socket: 11 x 64 = 704 switches
```

The per-socket version is eleven times cheaper, and it gives more: each
socket's eight pins reach **any** of the 88 FPGA pins (the plan picks the
group), and the eight pins can be *permuted* on the way - which is the pin
order problem, solved in the board rather than in a shim on the bench.

The limit you named is real and it is now stated honestly: **the FPGA's pins
are the limit on how many modules can be live at once.** With eleven slots and
eight signals each, 88 module-side pins are live, and the ECP5 in the 256 ball
package has 197 I/O - so eleven live modules, with room to grow to sixteen.

## Level shifting

The shifter stays per socket, and the crosspoint goes on the FPGA side of it:

```
FPGA group pins -> 8x8 crosspoint (3.3 V) -> level shifter (A: 3.3 V, B: module) -> module
```

That ordering matters: the crosspoint never sees the module's voltage, so it
does not have to be 5 V tolerant, and the module's 5 V never reaches the FPGA.
The TXS0108E does the shifting; for the two I2C lines of a slot, use a
BSS138-style bidirectional stage, as before.

One rule falls out of the crosspoint: **the FPGA releases its pin while the
module drives it.** A crosspoint connects a push-pull output straight to the
FPGA's pin, so if both drove at once they would fight. The plan knows which
side owns the line at which moment, so the FPGA tri-states its pin and reads
through the crosspoint instead.

## The microcontroller side

The Pico 2 W has forty pins and the Uno has thirty, so a crosspoint that
covered all of them would be a 40 x 40 - not a part that exists. The hub does
not need all of them:

- the command port (SPI: SCK, MOSI, MISO, CS, plus a reset) - five pins
- up to eleven GPIO for the hub to route on the module side

That is sixteen, so **one 16 x 16 crosspoint per MCU socket** covers what the
hub uses, and the MCU's other pins are simply not routed. The Pico 2 W and
the Uno differ in what those pins *are*, which is exactly what the crosspoint
absorbs - and what the matrix was for.

Both boards need their own footprints on the board: a 2 x 20 for the Pico 2 W
and a 2 x 15 plus 2 x 3 for the Uno. They cannot share a socket, but they
can share the matrix, so either can go in any of the left-hand sockets.

## The control plane

Eleven sockets, each needing an address and an enable, is far too many FPGA pins. They go through **I2C GPIO
expanders** instead (two or three MCP23017s, thirty two outputs each), on the
same I2C bus as the modules, at a different address. The FPGA writes the
permutations over that bus. It is slow, which is fine: this is configuration.

## Detection

This is where the matrix earns its keep, and it is better than a continuity
probe:

- **The microcontroller identifies itself.** The MCU socket's crosspoint
  connects the command port to the FPGA's command port, and the MCU answers
  "who am I" - the Pico's unique ID, the Uno's board ID over the bootloader.
  The hub learns which board is in which socket, and what its pins mean.
- **The module is identified by talking to it.** The FPGA drives the I2C bus
  through the socket's crosspoint and scans addresses, as the detector
  already does.
- **And the pin order can be *found***, because the crosspoint can try
  permutations. The FPGA connects the module's possible SDA and SCL pins to
  its I2C engine and scans; the combination that answers is the module's
  actual pin order. **This is the thing a fixed slot cannot do and a matrix
  can** - and it is why the matrix is worth its analogue cost.

## What it costs

| item | per slot | 11 slots |
|---|---|---|
| level shifter (TXS0108E) | 1 | 11 |
| 8 x 8 crosspoint | 1 | 11 |
| rail switches (5 V and 3.3 V) | 2 | 22 |
| polyfuse per rail | 2 | 22 |

So one extra chip per slot against the flavored carrier, plus the analogue
path in front of the FPGA's pins: series resistance of tens of ohms, a
bandwidth limit in the tens of MHz, and leakage between the unselected
crossings inside a socket - which is eight crossings, not hundreds, so the
crosstalk budget is small compared with one big matrix.

## What changes in the toolchain

Nothing structural: the plan still says "this module is in socket 3, and
these are its signals". What changes is the target of a signal:

- before: a signal went to *slot 3 pin 4*
- now: a signal goes to *socket 3*, lands on *group 5 pin 2* (the plan picks
  the group and the permutation), and the FPGA's crossbar routes group 5 pin 2
  wherever it is going

The manifest's pin order is still needed - to know the module's roles - but
the *physical* order no longer has to be right, because the crosspoint
permutes it. Which means a manifest that is slightly wrong about the order
still works, and a manifest that is right can be discovered by the hub
itself.

## The plan format, and a part choice that falls out of it

`hubcfg matrix` takes the plan and produces what each socket's crosspoints
have to do: which of the FPGA's pin groups the socket uses, which of its ten
positions carries the rail and which carries ground, and the control words for
the I2C expanders that drive the crosspoint addresses and enables. It comes
out as `matrix_plan.json` and a readable `matrix_plan.txt`.

**The signal permutation is the identity.** The socket's signal lines are
interchangeable - that is the whole point of the crosspoint - so what has to
be right is the *power*: which connector position carries the rail. That is
what the power multiplexer in each socket sets, and it is why the matrix
removes the flavor problem entirely rather than only the pin-order problem.

**The address has to be wide enough.** Eleven sockets need four address
bits, so the crosspoints must reach at least sixteen groups - an 8 x 8
crosspoint only reaches eight. That is a part choice worth getting right the
first time: 8 x 16 or 16 x 16 crosspoints, not 8 x 8. The tool computes the
width and refuses a plan that does not fit, and says so in the report.
