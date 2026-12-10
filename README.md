# FPGA Module Hub

Add modules to a circuit without soldering them to each other.

> **This repository is the canonical one:**
> <https://github.com/davidjackson323/fpga-module-hub> - clone it, send changes,
> or just watch it. The copy inside my notes workspace is a working mirror;
> `tools/publish.sh` syncs it up.

The idea: an FPGA sits between a microcontroller and a row of connectors. It
does the wiring. You hand it a description of the modules you plugged in, and
it connects them - power, ground, I2C, SPI, UART, plain GPIO - so nothing has
to be wired by hand and nothing has to be breadboarded.

```
   AI / manifest                plan                route table
   "BME280 on I2C 0x77"  ->  hubcfg plan  ->  FPGA fabric
                                  |                    |
                            silkscreen              MCU <-> modules
                            host tree
```

## The pieces

| piece | what it is |
|---|---|
| `tools/hubcfg` | the toolchain: manifest -> plan -> FPGA route table + host tree (JSON *and* C) + silkscreen |
| `devices/` | the module library: one manifest per module, with pin order, roles and limits |
| `rtl/` | the FPGA: a runtime-programmable crossbar plus SPI, I2C and UART engines |
| `sim/` | the testbench: writes a real plan over the real SPI port and checks the fabric |
| `host/` | the host side: a Python reference driver and a C HAL for the MCU firmware |
| `boards/` | the carrier board: slots, pin flavors, the FPGA pin map |
| `docs/` | architecture, carrier board, protocol, the matrix option, power detection, USB-C programming, and how the AI fits in |

## Quick start

```bash
# list the modules in the library
PYTHONPATH=tools python3 -m hubcfg.cli devices

# plan a wiring
PYTHONPATH=tools python3 -m hubcfg.cli plan \
    --dev adafruit_bme280 --dev generic_spi_sdcard

# compile: FPGA route table, host device tree, silkscreen, netlist
PYTHONPATH=tools python3 -m hubcfg.cli compile \
    --dev adafruit_bme280 --dev generic_spi_sdcard --out artifacts

# simulate the plan in the RTL, then check the RTL against the model
iverilog -g2012 -o artifacts/tb_hub.vvp -I rtl rtl/*.v sim/tb_hub.v
vvp artifacts/tb_hub.vvp

# tests
python3 -m pytest tests -q

# the FPGA bitstream: synthesise, place, route, pack
tools/build_fpga.sh
```

The FPGA build needs yosys, nextpnr-ecp5 and ecppack. If they live outside
PATH, point at them:

```bash
YOSYS=yosys \
NEXTPNR=/path/to/nextpnr-ecp5 \
ECPPACK=/path/to/ecppack \
TRELLIS_DATABASE_DIR=/path/to/trellis/share/trellis/database \
DYLD_LIBRARY_PATH=/path/to/trellis/lib/trellis \
tools/build_fpga.sh
```

## What is verified right now

- The planner places a module only in a slot whose pin order matches the
  module's own pin order, and refuses everything else with a reason.
- The compiler emits a route table; the RTL loads it over the real SPI command
  port and reads it back.
- The simulation drives every enabled destination in the compiled plan and
  checks it lands where the plan says.
- The Python model and the RTL are checked against each other, so the software
  and the hardware cannot drift apart silently.
- The whole design builds for the Lattice ECP5 with the open source yosys and
  nextpnr flow: it places, routes and packs a real bitstream (`artifacts/hub.bit`),
  using 161 of the package's 197 I/O, 12.4k LUT-equivalents and 2.5k
  flip-flops, at 82 MHz against a 12 MHz clock.
- The carrier's pin map in `boards/hub_v1.json` is the real thing: taken from
  a placed design, and the constraint file is generated from it, so the
  board file and the bitstream cannot drift apart.

## The short version of the design

Each slot is a row of ten pins: eight signals plus a power and a ground
position. The *position* of the power pair differs from slot to slot - that is
what makes a module with "VCC, GND, SDA, SCL" and a module with "SDA, SCL,
VCC, GND" both plug straight in with no jumper wires. The silkscreen on the
carrier says which slot is which order, and the planner picks the slot that
fits.

Inside the FPGA, a crossbar connects any of 121 sources to any of 104
destinations. The host writes a table of 104 entries - source id, enable,
pull-up, open-drain - and commits it. After that the fabric is doing the
wiring, and the host talks to the modules through the FPGA's SPI, I2C and UART
engines. Each slot signal is a single bidirectional FPGA pin, so the whole
carrier - ten slots, sixteen MCU lines each way, the rails and the command
port - fits in 161 of the ECP5's 197 I/O.

Two pieces answer the awkward cases directly:

- **The detector** - the FPGA is the bus master, so the hub asks the bus what
  is on it: `hub_i2c_scan()` in the host driver drives every address and
  watches for an acknowledge, which is how you find out what you just
  plugged in without reading a datasheet.
- **The shim** - a passive adapter that lets a module with any pin order fit
  any slot: `hubcfg shim --dev <module>` emits the netlist and a drawing.

See `docs/ARCHITECTURE.md` for the reasoning, `docs/AI-PLANNING.md` for how
the AI fits into the loop, `docs/MATRIX-OPTION.md` for the crosspoint matrix
idea compared against this one, cost and all, `docs/MATRIX-BOARD.md` for the
board it implies, `docs/SENSE-AND-DEBUG.md` for power detection and the
debugging lines, and `docs/USB-AND-PROGRAMMING.md` for the one USB-C that
programs everything.

## Licence

MIT, which allows commercial use - see `LICENSE`. If you would rather the
hardware designs were copyleft, CERN-OHL-S-2.0 is the usual choice for that,
and it allows commercial use too. See `CONTRIBUTING.md` for how to help.
