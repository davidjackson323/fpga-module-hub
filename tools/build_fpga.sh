#!/usr/bin/env bash
# Build the FPGA bitstream for the module hub.
#
#   tools/build_fpga.sh [outdir]
#
# Needs yosys, nextpnr-ecp5 and ecppack. If they are not on PATH, point at
# them with YOSYS, NEXTPNR and ECPPACK.
#
#   REASSIGN=1 tools/build_fpga.sh
#
# lets nextpnr choose the pins first, writes that back into the board file,
# and then builds the real bitstream from it. Use it when the board changes
# shape - a new slot, a different flavor - because the slot's power position
# decides which FPGA pin each signal ends up on.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OUT="${1:-$ROOT/artifacts}"
mkdir -p "$OUT"

YOSYS="${YOSYS:-yosys}"
NEXTPNR="${NEXTPNR:-nextpnr-ecp5}"
ECPPACK="${ECPPACK:-ecppack}"
DEVICE="${DEVICE:---25k}"
PACKAGE="${PACKAGE:-CABGA256}"
FREQ="${FREQ:-12}"
REASSIGN="${REASSIGN:-0}"

cd "$ROOT"

echo "==> synthesising"
"$YOSYS" -q -p "read_verilog -I rtl \
    rtl/hub_ecp5.v rtl/hub_top.v rtl/route_table.v rtl/crossbar.v \
    rtl/cmd_spi.v rtl/spi_master.v rtl/i2c_master.v rtl/uart_engine.v; \
  synth_ecp5 -top hub_ecp5 -json $OUT/hub_ecp5.json"

if [ "$REASSIGN" = "1" ]; then
  echo "==> pass 1: choosing the pins"
  "$NEXTPNR" "$DEVICE" --package "$PACKAGE" \
    --json "$OUT/hub_ecp5.json" \
    --lpf-allow-unconstrained \
    --freq "$FREQ" \
    --write "$OUT/hub_placed.json"

  echo "==> updating the pin map from the placed design"
  python3 tools/read_pinmap.py --json "$OUT/hub_placed.json" --board boards/hub_v1.json

  echo "==> constraint file"
  python3 tools/make_lpf.py --out "$OUT/hub.lpf"
fi

echo "==> place and route"
"$NEXTPNR" "$DEVICE" --package "$PACKAGE" \
  --json "$OUT/hub_ecp5.json" \
  --lpf "$OUT/hub.lpf" \
  --freq "$FREQ" \
  --textcfg "$OUT/hub.config" \
  --write "$OUT/hub_placed.json"

echo "==> bitstream"
# ecppack links against libtrellis, so it needs the library and the database
"$ECPPACK" "$OUT/hub.config" "$OUT/hub.bit"

if [ "$REASSIGN" != "1" ]; then
  echo "==> updating the pin map from the placed design"
  python3 tools/read_pinmap.py --json "$OUT/hub_placed.json" --board boards/hub_v1.json
fi

ls -la "$OUT/hub.bit"
