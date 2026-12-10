# The matrix option, and what it costs

Jack asked for a matrix of female connectors with a multiplexer and a
detector: any module, any pin position, any cell, with the hub working out
what is plugged in. This is the honest comparison, because the idea is good
and it is worth being precise about where it wins and where it costs.

## What a crosspoint matrix gives you

An N x M analog crosspoint (ADG/AD8/TS5 class parts) lets any row reach any
column. That is genuinely more flexible than a fixed slot:

- **a module can sit in any cell, with any pin orientation** - the matrix
  does not care what is where;
- **a module with more pins than a slot has** can still be used, because the
  row and column counts are independent;
- **the matrix is its own continuity tester** - drive one column, sense the
  rows, and you can find a short between two pins of a module, which no slot
  design can do.

## Where it runs into the design

**1. It cannot fan out, and this design needs fan out more than anything
else.** A crosspoint connects a row to a column: one source to one sink. The
whole point of the FPGA crossbar is that one I2C bus reaches eight modules -
one source, many destinations. With a matrix you would need a buffer per
module, which puts you back to one FPGA pin per module signal. The matrix
saves FPGA pins only for connections that do not need sharing.

**2. Every unselected crossing leaks.** A matrix is a grid of switches; the
ones that are open still couple their row to their column through the
off-impedance of the switch (typically 10 MOhm to 1 GOhm). That is the
crosstalk floor between every pair of signals in the matrix, and it is
specified per switch, not per board. It is fine for slow, high-impedance
signals like I2C. It is not fine for a fast push-pull clock line, and it is
the reason an analogue matrix has a speed rating at all.

**3. It is analogue, so it is lossy and slow.** Series resistance (tens of
ohms), capacitance, and a bandwidth limit - typically tens of MHz. The FPGA
crossbar has no series resistance, no leakage and no speed limit.

**4. Power cannot be multiplexed.** A module's power and ground have to be on
its own pins, in its own order. In a matrix every connector pin is a signal
line, so power has to come from somewhere else: a STEMMA QT socket per cell
(which is exactly what Adafruit's current modules use), or a fixed power
header, or a per-cell power multiplexer - which is another multiplexer, with
another leakage problem.

**5. Continuity detection is weaker than it sounds.** With the matrix wired
to the connectors, every connector pin is connected to the matrix whether or
not a module is plugged in. Probing tells you that the matrix works, not
that a module is present. The detection that actually identifies a module is
*protocol level*: drive the bus and read a register. That is what the hub
does - see the I2C scan in the protocol doc - and it is far more reliable
than probing.

## The cheaper answer to the same problem

The real constraint the matrix solves is **a module whose pin order does not
match a slot**. There are two ways to fix that, and only one of them costs
analogue performance:

**The shim** - a passive two-layer adapter, about 15 x 25 mm and thirty
cents. Its module side takes the module in its native order; its carrier side
presents the slot's order; the wires between are the permutation. It is pure
copper: no series resistance, no leakage, no speed limit, no crosstalk. The
FPGA does not know a shim is in the circuit - it routes the lines wherever
the plan says.

```bash
hubcfg shim --dev adafruit_bme280 --flavor pwr_split --out artifacts
```

That emits the netlist and a drawing of the adapter ✓.

The catch is that a shim is specific to the *flavor* of the slot it goes into,
because the carrier's power and ground positions are what differ between
slots. So there are two ways to keep the shim count down:

- **make every slot the same flavor** - then one shim per module works in any
  slot ✓, which is nearly the same freedom the matrix offers;
- **keep the flavors** - then a shim is made per (module, slot) pair ✗, and
  the flavor mix has to match what is actually plugged in.

## The recommendation

Keep the FPGA crossbar, because it is digital, lossless, and can fan out -
and fan out is what lets one I2C bus serve eight modules. Use the shim for
the odd pin order, and keep the flavors so that the common modules need
nothing at all.

If you want the matrix's freedom - any cell, any orientation, more pins than
a slot has - then the matrix belongs *around* the FPGA, not instead of it:
use it for the permutation of the module's pins into the FPGA's pins, and
keep the FPGA as the fan-out point. You pay the analogue penalty once per
signal, and you keep the digital crossbar's ability to share a bus.

And keep the detector either way, because it is the same detector: the FPGA
is the bus master, so the hub asks the bus what is on it ✓ - which answers
"what did I just plug in" far better than any continuity probe ✓.
