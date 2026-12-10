# Contributing

This is meant to be usable and improvable by people who are not the author,
so the ground rules are simple.

## What helps

- **A module manifest.** The library in `devices/` is the part that is
  missing the most, and the part that is easiest to add. Read the pin order
  off the module's own silkscreen (a photo of the board is more reliable than
  a product page - see the notes in `docs/AI-PLANNING.md`), write the
  manifest, and mark it `"verified": true` with a note saying where the
  reading came from.
- **A board.** The carrier design is a floorplan, not a layout. Somebody with
  KiCad and a board to hand can turn it into a real PCB, and that is worth
  more than anything else in this repository.
- **A manifest check.** If you have one of the unverified modules in your
  hand, a photo of its silkscreen settles the pin order for everyone.

## What to keep

- **The toolchain stays deterministic.** The AI proposes a manifest; the code
  allocates, validates and compiles it. Anything that lets a wrong pinout
  through quietly is a bug, even if it makes a nice demo.
- **The simulation stays the source of truth.** If the RTL and the plan
  disagree, the test should fail rather than the board. `tests/` and
  `sim/` are the reason this design can be trusted without hardware.

## Running the checks

```bash
python3 -m pytest tests -q                       # the toolchain and the model
iverilog -g2012 -o artifacts/tb_hub.vvp -I rtl rtl/*.v sim/tb_hub.v
vvp artifacts/tb_hub.vvp                         # the RTL against the plan
REASSIGN=1 tools/build_fpga.sh                   # the bitstream
```

## Licence

MIT, which allows commercial use: see `LICENSE`. If you would rather the
hardware designs were copyleft, CERN-OHL-S-2.0 is the usual choice for that,
and it allows commercial use too.
