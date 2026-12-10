# USB-C: programming the FPGA and the microcontroller from one connector

One USB-C on the board, and it has to be able to program the FPGA, program
whichever microcontroller is plugged into the matrix, and give the
microcontroller a console. The ECP5 has no USB - no controller, no PHY - so
something has to sit between the host and the FPGA either way.

## What sits on the USB-C

```
USB-C (device, 5.1k CC pull-downs)
  |
  +--> USB2514B  4:1 USB 2.0 mux
  |      +-- port 0 --> FT2232H channel A --> JTAG --> ECP5
  |      |                                    SWD --> Pico 2 W
  |      |                                    ICSP --> Uno
  |      +-- port 1 --> FT2232H channel B --> UART --> the MCU's console
  |      +-- port 2 --> the microcontroller's own USB
  |      |                 (Pico 2 W native, or an Uno's USB-serial chip)
  |      +-- port 3 --> spare, or a second microcontroller socket
  |
  +--> 5 V in --> the buck and the LDO --> the board's rails
             --> per port VBUS load switch --> the microcontroller
```

Three parts, and each one earns its place:

**The FT2232H** is how the FPGA gets programmed. Channel A is JTAG, which
programs the ECP5 and, through it, the configuration flash. Channel B is a
UART, which is the microcontroller's console and a fallback way to talk to a
board that has no USB of its own.

**The USB2514B mux** is why there is only one connector. The microcontroller's
own USB - the Pico 2 W's native port, an Uno's USB-serial chip - cannot be
wired straight to the same connector as the FTDI, so one of them has to go
behind a mux. Four ports is more than the board needs today and more than it
will need tomorrow.

**The per-port VBUS switch** is the part people forget: a USB mux switches
the data lines, not the power. Each downstream port needs its own switched
5 V so that the board's own supply and the microcontroller's do not fight.

## What programs what

| target | how | notes |
|---|---|---|
| the ECP5 | JTAG through the FTDI ✓ | the same link programs the configuration flash ✓ |
| the Pico 2 W | its own USB behind the mux ✓, **or SWD** through the MCU crosspoint ✓ | SWD is two slow wires, so the matrix can carry them ✓ - programming does not need USB at all ✓ |
| the Uno | its USB-serial behind the mux ✓, **or ICSP** through the MCU crosspoint ✓ | ICSP is a 2x3 header ✓ |
| the MCU's console | the FTDI's UART channel ✓, or the crosspoint ✓ | |
| the matrix's crosspoints | the FPGA writes them over I2C to the expanders ✓ | |

That last point is worth noticing: **because the MCU side has a crosspoint,
programming and debugging lines can be routed to whichever socket holds the
board.** Plug a Pico into any socket and it is programmed; plug an Uno in and
it is programmed over ICSP. No jumper, no dedicated header per socket.

## The FPGA side

The ECP5 needs, on the board:

- a configuration flash (the ECP5 boots from it ✓) - a small SPI flash ✓
- JTAG pins ✓ and the DONE/INITN handshake ✓
- the 12 MHz oscillator ✓

The FTDI's JTAG channel drives all of that ✓. The FPGA can also be
configured over SPI from the flash ✓, which means the *same* USB session can
reflash the FPGA's boot image ✓.

## USB-C details worth getting right

- **CC resistors**: the board is a device, so both CC1 and CC2 need 5.1 kΩ
  pull-downs ✓ (one resistor each, to ground ✓).
- **VBUS**: the 5 V from the connector powers the board and, through the per
  port switches, the microcontroller ✓. A microcontroller that draws more than
  the connector can supply wants its own supply ✓ - which is a jumper, not a
  mystery.
- **The mux needs the host's port to be a device port** ✓ - the FTDI and the
  microcontroller are both devices ✓ ✓.
- **A USB 2.0 mux is enough**: the FPGA's configuration goes over JTAG ✓, not
  over USB ✓, so nothing on the board needs high speed ✓. The Pico's USB is
  high speed ✓ - and the 2514B is a USB 2.0 mux ✓, so a high speed device
  behind it runs at full speed ✓ (the mux is transparent to speed ✓).

## The cost

| part | why |
|---|---|
| FT2232H | JTAG for the FPGA, UART for the console ✓ |
| USB2514B | four USB ports so one connector can reach the FTDI and the microcontroller ✓ |
| 4 x load switch | VBUS per muxed port ✓ |
| 2 x 5.1 kΩ | the CC pull-downs ✓ |

About seven dollars of parts ✓, which buys the thing Jack asked for: **one
USB-C, and it programs whatever is plugged in** ✓.
