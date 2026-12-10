# Power detection, and routing the USB and the debug lines

Two questions from Jack, answered for the matrix carrier.

## 1. Can the hub detect the power and ground?

Partly yes, and the part that cannot be detected is the part that matters, so
here is the whole picture.

### What can be detected

**Whether a position is connected at all.** The board muxes a socket's ten
positions onto one sense line, and the FPGA picks which position to look at
(`SENSE_SEL`, eight bits: four for the socket, four for the position). The
hub can therefore read *any pin of any socket* and report it. A position that
reads nothing is a pin that is not connected - which is how the user learns
that the module in slot 3 has seven pins, not ten, and which two are spare.

**That the rail is up and the ground is down.** The same sense path reads the
socket's power and ground positions.

**Whether the module is actually there.** The bus scan does this better than
any probe: a module with an unpowered or floating ground does not answer.
That is the practical polarity check - **if the module does not ACK, look at
its power pins first.**

### What cannot be detected

**Which of the module's pins is its VIN and which is its GND.** A pin on the
socket's power net reads the rail whether it is the module's VIN or its GND.
Nothing on the board can tell them apart, because they are soldered to the
same net.

That has to be *declared*, and it is: the manifest says the pin order, and
the plan says which position is power and which is ground. So the answer to
Jack's second question is yes - the information the user supplies at setup is
the manifest, and the plan checks it against the board.

### Making the fault survivable

The failure mode of getting it wrong is a module with its rails reversed: its
VIN on the ground net and its GND on the power net. That is a short through
the module, on the socket's rail.

The rail is switched and fused per socket, so that fault trips the polyfuse
or the load switch's current limit. The module dies; the board does not. The
hub then reports "slot 3's rail tripped" - and if the rail switch has a
current-limit or an active-low flag, the FPGA can see that directly, which
is a second detector, and a cheap one.

### On the three way switch

Jack's instinct is right that a manual switch in the signal path is
dangerous: a switch set wrong connects a signal to the wrong place, and
nothing checks it.

The recommendation is to keep the manual switch out of the signal path
entirely and put it only on the power:

- **the signal permutation is programmed** by the FPGA (the crosspoint in each
  socket) - no switch a human can set wrong ✓
- **the power position is set by a jumper or a small rotary switch per
  socket** - three or four positions (VCC first, GND first, ground in the
  middle) covering the common orders ✓

That is one jumper per socket, it is the only thing a human sets, and the
plan can check it: the hub knows the plan expects, say, ground in the middle
of slot 7, and the sense path can report if slot 7's power is not where the
plan says. A mismatch is a report, not a fault.

If the power is made programmable per position instead - MOSFETs rather than
a signal crosspoint, because a signal crosspoint's on-resistance would drop
volts across a module's supply - then the polarity stops being a hardware
question at all: the plan routes the module's VIN to the socket's power
position, and the hub verifies it by reading the position back after making
the connection. That is the cleanest version, and it costs about twenty
small MOSFETs per socket.

## 2. Can the FPGA's USB port route debugging and programming to the MCU?

Two separate questions hide in that.

**The ECP5 has no USB.** There is no USB controller or PHY in the ECP5, so
the FPGA cannot be a USB device and cannot enumerate. Whatever USB the board
has, it belongs to a microcontroller or to a bridge chip.

**But the matrix can carry the programming and debug lines**, and this is
one of the nicer things the matrix does:

- **SWD** is two wires (the Pico 2 W's is SWD, not JTAG) and runs at a few
  MHz - slow enough for a crosspoint ✓
- **a UART's TX and RX** are slower still ✓
- **JTAG** at a few MHz ✓

So **any microcontroller in any socket can be programmed and debugged** without
a USB multiplexer and without a dedicated programming header: the hub routes
the SWD or the serial lines to whichever socket holds the board. That is
exactly the sort of "plug it in and it just works" that the matrix is for,
and it is worth more than the pin-permutation flexibility.

**USB D+ and D- cannot go through the crosspoint.** They are a differential
pair at 480 Mbps; a signal crosspoint's bandwidth and its Ron make that
impossible. So the board's USB-C connector needs one of:

- **a USB port multiplexer** (a USB2514B is a four-way 2.0 mux) so any of
  several Picos can take the USB - the Picos have native USB ✓ and the Uno
  does not, which is the whole point of having both ✓
- **the USB wired to a fixed MCU** and the others programmed over SWD, which
  the matrix routes ✓ - simpler and probably the right first choice

The Uno's other problem is voltage: it is a 5 V board, so the MCU-side
level shifter has to be a 5 V-tolerant part on the module side, and the
Uno's FTDI adapter is 5 V as well.

## What went into the design

- the FPGA takes one sense line and an eight bit sense address, so it can
  read any position of any socket (`SENSE`, `SENSE_SEL`)
- the host driver reads it (`hub_read_sense`) and checks a module's power
  against the plan (`verify_slot`)
- the fault containment is the fused, switched rail, and the report comes
  from the bus scan failing
