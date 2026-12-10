# The AI in the loop

The point of the whole exercise is that you describe what you want, and
something works out the wiring.

## The division of labour

**The AI proposes. The toolchain disposes.**

The AI reads a module's datasheet or product page and writes a *manifest*:
the physical pin order, what each pin is, the voltage limits, the bus
details. That is a reading comprehension job, and it is the part a language
model is good at.

The toolchain then does everything that must not be guessed: it validates the
manifest, it decides which slot the module goes in, it allocates the buses
and the MCU lines, it refuses address conflicts, it compiles the route table,
and it renders the silkscreen. All of that is deterministic code, and every
mistake it catches is a mistake the model made.

The model never touches a wire. The worst a hallucinated manifest can do is
fail validation, loudly.

## The manifest

```json
{
  "id": "adafruit_bme280",
  "name": "Adafruit BME280 breakout (I2C)",
  "vendor": "Adafruit",
  "url": "https://www.adafruit.com/product/4870",
  "verified": false,
  "power": { "vin_max": 5.5, "vin_nom": 3.3, "logic_max": 3.6, "ma": 5, "i2c_khz": 400 },
  "pins": [
    { "role": "VIN", "kind": "power" },
    { "role": "GND", "kind": "ground" },
    { "role": "SDA", "kind": "signal", "bus": "i2c", "direction": "inout", "address": "0x77" },
    { "role": "SCL", "kind": "signal", "bus": "i2c", "direction": "inout" }
  ],
  "notes": "SDO high selects 0x77, SDO low 0x76."
}
```

Fields that matter:

| field | why |
|---|---|
| `pins` | in physical order - this is the order the pins appear on the header, and it decides which slot the module fits |
| `kind` | `power`, `ground`, `signal` or `nc` - decides where on the slot the pin can land. `nc` is a pin that exists on the module but is not connected to anything (a regulator output, say): it still takes a position, and asks nothing of the slot |
| `power.connector` | `stemma_qt` if the module carries a STEMMA QT socket. With a power pin on the header the socket is a pass-through of the slot's rail; with no power pin the socket *is* the power path |
| `bus` | `i2c`, `spi`, `uart` or absent |
| `direction` | from the module's point of view: `in` (it receives), `out` (it drives), `inout` |
| `address` | the I2C address, so two modules with the same address are caught |
| `power.vin_max` | the rail has to be able to supply it |
| `power.vin_nom` | the rail it actually gets - a module that is happy at 3.3 V gets 3.3 V even though it would tolerate 5 V |
| `verified` | false unless a human or the model has checked the pin order against the datasheet |

## What the toolchain refuses

- A module with no ground pin.
- A bus that is missing a role (an SPI module with no CS, an I2C module with
  no SCL).
- Two modules with the same I2C address.
- Two modules that both want the carrier's single UART.
- A module whose pin order does not fit any free slot - the error names the
  order it wanted, which tells you the carrier needs another flavor.
- A module that needs more pins than a slot has.
- A module that needs a rail the carrier does not have.

## A worked session

**You:** "add a BME280 and an nRF24 to the hub, plus a PIR on the 5 V rail"

**The model** reads both product pages and writes two manifests into
`devices/`, then runs:

```bash
PYTHONPATH=tools python3 -m hubcfg.cli compile \
    --dev adafruit_bme280 --dev generic_nrf24 --dev generic_pir_hc_sr501 \
    --out artifacts
```

**The toolchain** puts the BME280 in slot 0 (`pwr_first` - VIN, GND, SDA,
SCL), the nRF24 in slot 4 (`gnd_first` - GND, VCC, ...), the PIR in slot 9
(`pwr_split` - VCC, OUT, GND), picks 3.3 V for the BME280 and the radio,
5 V for the PIR, notices the two SPI devices want the same bus and gives
them separate chip selects, allocates the radio's MISO and IRQ to two
FPGA -> MCU lines, and writes:

- `artifacts/route.hex` - the route table for the fabric
- `artifacts/host_tree.json` - what the MCU has to know to talk to them
- `artifacts/silkscreen.svg` - the carrier artwork with the plan annotated
- `artifacts/netlist.txt` - the board netlist

**The MCU** loads `host_tree.json` and now knows: the BME280 is an I2C
device at 0x77, the radio is an SPI device on chip select 4 with its MISO on
MCU input line 2, the PIR is on input line 1 and its output is active high.

## Verifying a manifest

The pin order is the one thing that has to be right, and it is readable off
the board itself. The Adafruit OLED's order came out of its product photo:

```bash
curl -sL https://cdn-shop.adafruit.com/970x728/938-16.jpg -o front.jpg
curl -sL https://cdn-shop.adafruit.com/970x728/938-15.jpg -o back.jpg
sips -c 120 970 --cropOffset 95 0 front.jpg --out hdr.jpg   # crop the header row
sips -Z 1900 hdr.jpg --out hdr_big.jpg                      # and enlarge it
```

Then read the silkscreen: the labels above and below the row give the pin
names, and the **square pad marks pin 1** (on the OLED it is the GND pad, so
the order is GND, VIN, 3Vo, CS, Rst, DC, A0, Clk, Data). The back photo is
the mirror of the front, which is a useful cross-check on the order.

Two things that photo settles which prose does not: which pins exist at all
(the 3Vo regulator output is *not* a signal to route), and where power
arrives (the header's VIN and GND, plus two STEMMA QT sockets for
pass-through).

A manifest read this way can be marked `"verified": true`, and the note
should say where the reading came from.

## Getting the manifest right

The pin order is the part that is easy to get wrong, and it is the part that
decides whether the module plugs in or needs a jumper. There is a second
shape to watch for: some modules put power on a *separate* connector rather
than on the signal header - Adafruit's STEMMA QT breakouts do exactly that -
and a manifest has to say so, or the planner will put a module in a slot
where its power pin lands on a signal.

The rules that keep it honest:

- **Ask for the drawing, not the prose.** A product page's pin list and its
  silkscreen sometimes disagree about order.
- **Count from the end that has a marker.** Most boards mark pin 1 with a
  square pad, a dot, or a chamfered corner.
- **When the order is uncertain, say so.** `"verified": false` and a note in
  `notes` is much better than a confident wrong answer. The planner will
  still place the module; the plan overlay will tell the user which slot to
  double check.
- **Keep the library.** Every manifest that has been checked against real
  hardware gets `"verified": true`, and the toolchain warns about the ones
  that have not.

## Where the AI goes next

The manifest is the interface. Once the AI can write manifests, it can also:

- **write the module driver.** The manifest is the wiring; the register map
  of the device is the code. A model that knows a sensor's registers can
  write the C that reads it.
- **write the tests.** The plan is the expected behaviour, so the AI can
  write a test that checks the hub does what the plan says.
- **plan for modules that do not exist yet.** A new breakout with a new pin
  order is a manifest, a slot flavor, or both - not a soldering iron.
## A prompt you can hand the model

```text
You are adding a module to an FPGA module hub. The hub has slots; each slot
is a row of ten pins - eight signals plus a power and a ground position -
and the position of the power pair differs from slot to slot. The carrier
carries slots of these flavors:
  pwr_first   VCC, GND, signals...
  gnd_first   GND, VCC, signals...
  pwr_at2     signals, VCC, GND, signals...
  pwr_at3     signals, VCC, GND, signals...
  pwr_at4     signals, VCC, GND, signals...
  pwr_last    signals..., VCC, GND
  pwr_split   VCC, signal, GND, signals...

Read the module's product page and pin drawing and write a manifest to
devices/<id>.json:

  id         lowercase, underscores
  name       what it is
  vendor, url
  power      vin_max, vin_nom, logic_max, ma, and i2c_khz or spi_mode or baud
             if the module's power arrives on a STEMMA QT socket rather than
             on its own header, add "connector": "stemma_qt" and leave the
             power pin out of the pin list entirely
  pins       the physical pin order, one entry per pin, in order:
               role    the pin's function: VIN, GND, SDA, SCL, SCK, MOSI,
                       MISO, CS, TX, RX, EN, RST, INT, GPIO0...
               kind    power | ground | signal
               bus     i2c | spi | uart, or omit
               direction  in | out | inout, from the MODULE's point of view
               address   the I2C address, if it has one
  verified   true only if you checked the pin order against the drawing
  notes      anything the manifest cannot express

Rules:
  - the pin order must match the module's header exactly, pin 1 first
  - a module with more than ten pins does not fit; say so
  - many current Adafruit boards are STEMMA QT: power on a 2-pin socket,
    signals on a header. If the power is on the socket, say so with
    power.connector and do not list a power pin
  - do not guess an address; if you cannot read it off, leave it out
  - set verified to false if you are not certain of the order
```

Then run:

```bash
PYTHONPATH=tools python3 -m hubcfg.cli compile --dev <id> --out artifacts
```

The toolchain will refuse anything that does not fit and say why. If it
refuses a module because no slot has the right flavor, that is a request for
a new flavor in the carrier board, not for a jumper wire.

