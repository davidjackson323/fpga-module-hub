"""Read the pin assignment back out of a placed design and record it.

    python3 tools/read_pinmap.py --json artifacts/hub_placed.json --board boards/hub_v1.json

nextpnr places each port on a BEL (a die location). The package pin name
comes from the Project Trellis I/O database, which is where the ECP5's
package and die coordinates meet. Writing the result back into the board file
is what turns the carrier's pin map from a placeholder into the real thing -
and the constraint file is then generated from the board file, so the two
cannot drift apart.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from hubcfg import nets  # noqa: E402
from hubcfg import nets  # noqa: E402
from hubcfg.board import FLAVORS  # noqa: E402

BEL_RE = re.compile(r"X(\d+)/Y(\d+)/PIO([A-Z])")


def ball_map(iodb_path: Path, package: str = "CABGA256") -> dict[tuple[int, str, int], str]:
    """(col, pio, row) -> package ball name."""
    data = json.loads(iodb_path.read_text(encoding="utf-8"))
    out: dict[tuple[int, str, int], str] = {}
    for ball, loc in data["packages"][package].items():
        out[(loc["col"], loc["pio"], loc["row"])] = ball
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", default=str(ROOT / "artifacts" / "hub_placed.json"))
    ap.add_argument("--board", default=str(ROOT / "boards" / "hub_v1.json"))
    ap.add_argument("--iodb", default=str(ROOT / "boards" / "ecp5_iodb.json"))
    ap.add_argument("--package", default="CABGA256")
    args = ap.parse_args()

    design = json.loads(Path(args.json).read_text(encoding="utf-8"))
    board = json.loads(Path(args.board).read_text(encoding="utf-8"))
    balls = ball_map(Path(args.iodb), args.package)

    top = design.get("modules", {}).get("top", {})
    cells = top.get("cells", {})

    # port name -> package ball
    port_ball: dict[str, str] = {}
    for name, cell in cells.items():
        if cell.get("type") != "TRELLIS_IO":
            continue
        bel = cell.get("attributes", {}).get("NEXTPNR_BEL", "")
        m = BEL_RE.match(bel)
        if not m:
            continue
        ball = balls.get((int(m.group(1)), m.group(3), int(m.group(2))))
        if not ball:
            continue
        port = name.split("$")[0]
        port_ball[port] = ball

    pins = dict(board.get("fpga_pins", {}))

    # the slot signals, named after the slot and the pin position
    slots = {s["index"]: s for s in board.get("slots", [])}
    if len(slots) != nets.SLOTS:
        raise SystemExit(
            f"the board has {len(slots)} slots but the toolchain expects"
            f" {nets.SLOTS} - regenerate boards/hub_v1.json"
        )
    if len(slots) != nets.SLOTS:
        raise SystemExit(
            f"the board has {len(slots)} slots but the toolchain expects"
            f" {nets.SLOTS} - regenerate boards/hub_v1.json"
        )
    for index, slot in slots.items():
        vcc, gnd = FLAVORS[slot["flavor"]]
        positions = [i for i in range(board.get("pins_per_slot", 10)) if i not in (vcc, gnd)]
        for pos in positions:
            k = positions.index(pos)
            ball = port_ball.get(f"slot_io[{index * 8 + k}]")
            if ball:
                pins[f"S{index}_P{pos}"] = ball

    for logical in ("clk_12mhz", "rst_n", "spi_sck", "spi_mosi", "spi_cs_n", "spi_miso",
                     "slot_sense"):
        if logical in port_ball:
            pins[logical] = port_ball[logical]

    for logical, width in (
        ("mcu_out", nets.MCU_OUT),
        ("mcu_in", nets.MCU_IN),
        ("pwr_en", nets.SLOTS),
        ("pwr_sel", nets.SLOTS),
        ("led", 4),
        ("slot_sense_sel", 8),
    ):
        for bit in range(width):
            ball = port_ball.get(f"{logical}[{bit}]")
            if ball:
                pins[f"{logical}_{bit}"] = ball

    board["fpga_pins"] = pins
    Path(args.board).write_text(json.dumps(board, indent=2) + "\n", encoding="utf-8")
    print(f"recorded {len(pins)} pin assignments in {args.board}")


if __name__ == "__main__":
    main()
