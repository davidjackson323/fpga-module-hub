"""Draw a floorplan for the carrier board.

    python3 tools/make_floorplan.py --out artifacts/floorplan.svg

This is a starting point for the layout, not the layout: it fixes the board
size and the rough placement of the parts that matter - the eleven slots, the
FPGA, the host socket, the power section - so that the real layout has
something to be measured against.

Sizes in millimetres, drawn at 8 units per millimetre.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
U = 8.0

BOARD_W = 180.0
BOARD_H = 110.0
SHEET_H = 180.0     # the drawing sheet is square so the preview renders whole

SLOT_L = 25.4      # a 1x10 2.54 mm header is 25.4 mm long
SLOT_W = 2.54
SLOT_X0 = 12.0
SLOT_PITCH = 26.0
TOP_Y = 5.0
BOTTOM_Y = BOARD_H - 5.0 - SLOT_L

FPGA = 17.0        # CABGA256
SOCKET_L = 50.8    # a 2x20 module socket
SOCKET_W = 9.0
PWR_W = 30.0
PWR_H = 30.0


def mm(v: float) -> float:
    return v * U



def matrix_floorplan(board: dict, out: Path) -> None:
    """The matrix topology: MCU sockets on the left, the FPGA in the middle,
    module sockets on the right."""
    W, H = 200.0, 200.0
    p: list[str] = []
    add = p.append
    add(f'<svg xmlns="http://www.w3.org/2000/svg" width="{mm(W):.0f}" height="{mm(H):.0f}" '
        f'viewBox="0 0 {mm(W):.0f} {mm(H):.0f}" font-family="DejaVu Sans, Helvetica, Arial">')
    add(f'<rect width="{mm(W):.0f}" height="{mm(H):.0f}" fill="#ffffff"/>')
    add(f'<rect x="{mm(3):.0f}" y="{mm(3):.0f}" width="{mm(W - 6):.0f}" '
        f'height="{mm(117):.0f}" fill="none" stroke="#222" stroke-width="2"/>')
    add(f'<text x="{mm(8):.0f}" y="{mm(11):.0f}" font-size="13" font-weight="bold" fill="#222">'
        f"{board.get('id', 'hub')} rev {board.get('revision', 'A')} - matrix carrier "
        "(MCU matrix left, FPGA centre, module matrix right)</text>")
    add(f'<text x="{mm(8):.0f}" y="{mm(16):.0f}" font-size="9" fill="#777">'
        f"{board.get('fpga_part', '')} - {W:.0f} x {H:.0f} mm - every socket has its own "
        "crosspoint, so any module fits any socket in any pin order</text>")

    # the microcontroller sockets on the left
    add(f'<text x="{mm(8):.0f}" y="{mm(26):.0f}" font-size="10" font-weight="bold" '
        f'fill="#2c4d20">microcontroller matrix</text>')
    mcu = [("Pico 2 W", 2, 20), ("Arduino Uno", 2, 15), ("Uno 3", 2, 15), ("Pico 2 W", 2, 20)]
    for i, (name, rows, cols) in enumerate(mcu):
        x = 8.0 + (i % 2) * 26.0
        y = 32.0 + (i // 2) * 26.0
        add(f'<rect x="{mm(x):.0f}" y="{mm(y):.0f}" width="{mm(cols * 2.54 + 3):.0f}" '
            f'height="{mm(rows * 2.54 + 3):.0f}" fill="#eef3e6" stroke="#3d6b2c" stroke-width="1.4"/>')
        add(f'<text x="{mm(x + (cols * 2.54 + 3) / 2):.0f}" y="{mm(y - 1.6):.0f}" font-size="7" '
            f'text-anchor="middle" fill="#2c4d20">{name}</text>')
        add(f'<text x="{mm(x + (cols * 2.54 + 3) / 2):.0f}" y="{mm(y + rows * 2.54 + 8):.0f}" '
            f'font-size="6" text-anchor="middle" fill="#3d6b2c">16x16 crosspoint</text>')

    # the FPGA in the middle
    fx, fy = mm(98.0), mm(44.0)
    add(f'<rect x="{fx:.0f}" y="{fy:.0f}" width="{mm(FPGA):.0f}" height="{mm(FPGA):.0f}" '
        f'fill="#e8e8f0" stroke="#333" stroke-width="2"/>')
    add(f'<text x="{fx + mm(FPGA / 2):.0f}" y="{fy + mm(8):.0f}" font-size="8" text-anchor="middle" '
        f'font-weight="bold" fill="#222">ECP5</text>')
    add(f'<text x="{fx + mm(FPGA / 2):.0f}" y="{fx + 0:.0f}" font-size="5.5" '
        f'text-anchor="middle" fill="#555">CABGA256</text>')
    add(f'<text x="{fx + mm(FPGA / 2):.0f}" y="{fy + mm(14):.0f}" font-size="5.5" '
        f'text-anchor="middle" fill="#555">crossbar</text>')
    add(f'<text x="{fx + mm(FPGA / 2):.0f}" y="{fy + mm(18):.0f}" font-size="5.5" '
        f'text-anchor="middle" fill="#555">SPI / I2C / UART</text>')
    add(f'<circle cx="{mm(85):.0f}" cy="{mm(52):.0f}" r="{mm(4):.0f}" fill="#fff6d8" '
        f'stroke="#a08020" stroke-width="1.2"/>')
    add(f'<text x="{mm(85):.0f}" y="{mm(60):.0f}" font-size="5.4" text-anchor="middle" fill="#8a6a10">12 MHz</text>')

    # the module sockets on the right, in a grid
    add(f'<text x="{mm(128):.0f}" y="{mm(26):.0f}" font-size="10" font-weight="bold" '
        f'fill="#223f56">module matrix</text>')
    for i in range(11):
        col = i % 4
        row = i // 4
        x = 128.0 + col * 17.0
        y = 32.0 + row * 24.0
        add(f'<rect x="{mm(x):.0f}" y="{mm(y):.0f}" width="{mm(12):.0f}" height="{mm(11):.0f}" '
            f'fill="#dde7f2" stroke="#33556e" stroke-width="1.4"/>')
        add(f'<text x="{mm(x + 6):.0f}" y="{mm(y + 7):.0f}" font-size="6.5" text-anchor="middle" '
            f'fill="#222">M{i}</text>')
        add(f'<rect x="{mm(x):.0f}" y="{mm(y + 12):.0f}" width="{mm(12):.0f}" height="{mm(5):.0f}" '
            f'fill="#f6e8d8" stroke="#8a6a3a" stroke-width="1"/>')
        add(f'<text x="{mm(x + 6):.0f}" y="{mm(y + 15.2):.0f}" font-size="4.6" '
            f'text-anchor="middle" fill="#6b4f28">8x8 + shifter</text>')

    # the control plane and the power
    add(f'<rect x="{mm(8):.0f}" y="{mm(86):.0f}" width="{mm(60):.0f}" height="{mm(18):.0f}" '
        f'fill="#f4f0f8" stroke="#6b4a8a" stroke-width="1.4"/>')
    add(f'<text x="{mm(11):.0f}" y="{mm(92):.0f}" font-size="7" fill="#4a2f6b">'
        f"I2C GPIO expanders: the crosspoint address and enable lines, 44 of them</text>")
    add(f'<text x="{mm(11):.0f}" y="{mm(97):.0f}" font-size="6" fill="#6b5a8a">'
        f"the FPGA writes the permutations over the same I2C bus as the modules</text>")
    add(f'<rect x="{mm(76):.0f}" y="{mm(86):.0f}" width="{mm(40):.0f}" height="{mm(18):.0f}" '
        f'fill="#fbeeee" stroke="#8a3b3b" stroke-width="1.4"/>')
    add(f'<text x="{mm(79):.0f}" y="{mm(92):.0f}" font-size="7" fill="#6b2626">'
        f"power: 3V3 LDO, 5 V buck, per socket rail switches</text>")
    add(f'<text x="{mm(79):.0f}" y="{mm(97):.0f}" font-size="6" fill="#8a3b3b">'
        f"one switched rail per socket, polyfused</text>")
    add(f'<rect x="{mm(126):.0f}" y="{mm(100):.0f}" width="{mm(30):.0f}" height="{mm(16):.0f}" '
        f'fill="#eef3e6" stroke="#3d6b2c" stroke-width="1.4"/>')
    add(f'<text x="{mm(129):.0f}" y="{mm(106):.0f}" font-size="7" fill="#2c4d20">'
        f"USB-C: the mux, the FTDI and the rails</text>")
    add(f'<text x="{mm(129):.0f}" y="{mm(110):.0f}" font-size="6" fill="#3d6b2c">'
        f"USB2514B mux, FT2232H for JTAG and the console</text>")
    add(f'<text x="{mm(129):.0f}" y="{mm(114):.0f}" font-size="6" fill="#3d6b2c">'
        f"per port VBUS switch, 5.1k CC pull-downs</text>")

    add(f'<text x="{mm(8):.0f}" y="{mm(128):.0f}" font-size="9" font-weight="bold" fill="#222">legend</text>')
    for i, (fill, stroke, text) in enumerate([
        ("#eef3e6", "#3d6b2c", "microcontroller socket: Pico 2 W (2x20) or Uno (2x15)"),
        ("#dde7f2", "#33556e", "module socket: 1x10 header, any module"),
        ("#f6e8d8", "#8a6a3a", "per socket: level shifter and the 8x8 crosspoint"),
        ("#e8e8f0", "#333", "the FPGA: crossbar, engines, and the matrix control"),
        ("#f4f0f8", "#6b4a8a", "control plane: the crosspoint address lines"),
    ]):
        yy = 134.0 + i * 5.0
        add(f'<rect x="{mm(8):.0f}" y="{mm(yy - 3):.0f}" width="{mm(5):.0f}" height="{mm(3):.0f}" '
            f'fill="{fill}" stroke="{stroke}" stroke-width="1"/>')
        add(f'<text x="{mm(15):.0f}" y="{mm(yy):.0f}" font-size="6.5" fill="#333">{text}</text>')
    add(f'<text x="{mm(8):.0f}" y="{mm(H - 6):.0f}" font-size="6" fill="#888">'
        f"the board outline is {W:.0f} x 120 mm; the sheet around it is drawing space</text>")
    add("</svg>")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(p) + "\n", encoding="utf-8")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--board", default=str(ROOT / "boards" / "hub_v1.json"))
    ap.add_argument("--out", default=str(ROOT / "artifacts" / "floorplan.svg"))
    ap.add_argument("--topology", default="matrix", choices=["matrix", "slots"])
    args = ap.parse_args()

    board = json.loads(Path(args.board).read_text(encoding="utf-8"))
    slots = board.get("slots", [])
    top = [s for s in slots if s["index"] < 6]
    bottom = [s for s in slots if s["index"] >= 6]

    if args.topology == "matrix":
        matrix_floorplan(board, Path(args.out))
        print(f"wrote {args.out}")
        return

    p: list[str] = []
    add = p.append

    add(f'<svg xmlns="http://www.w3.org/2000/svg" width="{mm(BOARD_W):.0f}" '
        f'height="{mm(SHEET_H):.0f}" viewBox="0 0 {mm(BOARD_W):.0f} {mm(SHEET_H):.0f}" '
        'font-family="DejaVu Sans, Helvetica, Arial">')
    add(f'<rect width="{mm(BOARD_W):.0f}" height="{mm(SHEET_H):.0f}" fill="#ffffff"/>')
    add(f'<rect x="{mm(3):.0f}" y="{mm(3):.0f}" width="{mm(BOARD_W - 6):.0f}" '
        f'height="{mm(BOARD_H - 6):.0f}" fill="none" stroke="#222" stroke-width="2"/>')
    add(f'<text x="{mm(6):.0f}" y="{mm(9):.0f}" font-size="13" font-weight="bold" fill="#222">'
        f"{board.get('id', 'hub')} rev {board.get('revision', 'A')} - carrier floorplan "
        "(starting point, not the layout)</text>")
    add(f'<text x="{mm(6):.0f}" y="{mm(13.5):.0f}" font-size="9" fill="#777">'
        f"{board.get('fpga_part', '')} - {BOARD_W:.0f} x {BOARD_H:.0f} mm - "
        f"{len(slots)} slots, 2.54 mm headers, one bidirectional pin per slot signal, "
        "STEMMA QT socket per slot</text>")

    def slot_group(group, y, above: bool):
        for i, s in enumerate(group):
            x = SLOT_X0 + i * SLOT_PITCH
            # the header itself
            add(f'<rect x="{mm(x):.0f}" y="{mm(y):.0f}" width="{mm(SLOT_W):.0f}" '
                f'height="{mm(SLOT_L):.0f}" fill="#dde7f2" stroke="#33556e" stroke-width="1.5"/>')
            # the level shifter and the two load switches, just inside the slot
            by = y + SLOT_L + 1.0 if above else y - 7.0
            add(f'<rect x="{mm(x - 9.0):.0f}" y="{mm(by):.0f}" width="{mm(20.0):.0f}" '
                f'height="{mm(6.0):.0f}" fill="#f6e8d8" stroke="#8a6a3a" stroke-width="1"/>')
            add(f'<text x="{mm(x - 8.2):.0f}" y="{mm(by + 4.0):.0f}" font-size="5.2" '
                f'fill="#6b4f28">U{s["index"] + 1} shifter + 3V3/5V switches</text>')
            # the stemma qt socket beside the slot
            qx = x + SLOT_W + 1.2
            qy = y + 2.0 if above else y + SLOT_L - 7.0
            add(f'<rect x="{mm(qx):.0f}" y="{mm(qy):.0f}" width="{mm(5.0):.0f}" '
                f'height="{mm(5.0):.0f}" fill="#f2f2f2" stroke="#555" stroke-width="1"/>')
            add(f'<text x="{mm(qx + 2.5):.0f}" y="{mm(qy + 3.6):.0f}" font-size="4.5" '
                f'text-anchor="middle" fill="#555">Q</text>')
            # the slot label, outside the board edge
            cx = mm(x + SLOT_W / 2)
            ty = mm(y + SLOT_L + 4.0) if above else mm(y - 2.0)
            add(f'<text x="{cx:.0f}" y="{ty:.0f}" font-size="7.5" text-anchor="middle" '
                f'fill="#222">S{s["index"]} {s["flavor"]}</text>')

    slot_group(top, TOP_Y, above=True)
    slot_group(bottom, BOTTOM_Y, above=False)

    # the FPGA, in the middle band
    fx = mm(30.0)
    fy = mm(40.0)
    add(f'<rect x="{fx:.0f}" y="{fy:.0f}" width="{mm(FPGA):.0f}" height="{mm(FPGA):.0f}" '
        f'fill="#e8e8f0" stroke="#333" stroke-width="2"/>')
    add(f'<text x="{fx + mm(FPGA / 2):.0f}" y="{fy + mm(8):.0f}" font-size="8" '
        f'text-anchor="middle" font-weight="bold" fill="#222">ECP5</text>')
    add(f'<text x="{fx + mm(FPGA / 2):.0f}" y="{fm(FPGA) if False else fy + mm(12):.0f}" '
        f'font-size="5.5" text-anchor="middle" fill="#555">LFE5UM5G-25F</text>')
    add(f'<text x="{fx + mm(FPGA / 2):.0f}" y="{fy + mm(16):.0f}" font-size="5.5" '
        f'text-anchor="middle" fill="#555">CABGA256</text>')

    # the host socket
    sx = mm(58.0)
    sy = mm(44.0)
    add(f'<rect x="{sx:.0f}" y="{sy:.0f}" width="{mm(SOCKET_L):.0f}" height="{mm(SOCKET_W):.0f}" '
        f'fill="#eef3e6" stroke="#3d6b2c" stroke-width="1.5"/>')
    add(f'<text x="{sx + mm(SOCKET_L / 2):.0f}" y="{sy + mm(5.6):.0f}" font-size="6" '
        f'text-anchor="middle" fill="#2c4d20">MCU module socket (2x20)</text>')

    # the command port
    add(f'<rect x="{mm(118):.0f}" y="{mm(44):.0f}" width="{mm(14):.0f}" height="{mm(9):.0f}" '
        f'fill="#eef3e6" stroke="#3d6b2c" stroke-width="1.5"/>')
    add(f'<text x="{mm(125):.0f}" y="{mm(49.8):.0f}" font-size="6" text-anchor="middle" '
        f'fill="#2c4d20">SPI port</text>')

    # the power section
    px = mm(138.0)
    py = mm(40.0)
    add(f'<rect x="{px:.0f}" y="{py:.0f}" width="{mm(PWR_W):.0f}" height="{mm(PWR_H):.0f}" '
        f'fill="#fbeeee" stroke="#8a3b3b" stroke-width="1.5"/>')
    for i, t in enumerate(["3V3 LDO", "5 V buck", "slot rail switches", "reverse protection",
                            "test points", "PWR_EN / PWR_SEL from the FPGA"]):
        add(f'<text x="{px + mm(1.6):.0f}" y="{py + mm(4.5 + i * 4.6):.0f}" font-size="5.4" '
            f'fill="#6b2626">{t}</text>')

    # the oscillator
    add(f'<circle cx="{mm(24):.0f}" cy="{mm(48):.0f}" r="{mm(4):.0f}" fill="#fff6d8" '
        f'stroke="#a08020" stroke-width="1.2"/>')
    add(f'<text x="{mm(24):.0f}" y="{mm(56):.0f}" font-size="5.4" text-anchor="middle" '
        f'fill="#8a6a10">12 MHz</text>')

    # dimensions
    add(f'<text x="{mm(BOARD_W / 2):.0f}" y="{mm(BOARD_H - 5):.0f}" font-size="7" '
        f'text-anchor="middle" fill="#888">{BOARD_W:.0f} mm</text>')
    add(f'<text x="{mm(7):.0f}" y="{mm(BOARD_H / 2):.0f}" font-size="7" fill="#888" '
        f'transform="rotate(-90 {mm(7):.0f} {mm(BOARD_H / 2):.0f})" text-anchor="middle">'
        f"{BOARD_H:.0f} mm</text>")

    # the legend, below the board outline
    ly = BOARD_H + 6.0
    add(f'<text x="{mm(6):.0f}" y="{mm(ly + 3):.0f}" font-size="13" font-weight="bold" '
        f'fill="#222">{board.get("id", "hub")} rev {board.get("revision", "A")} - carrier '
        'floorplan (starting point, not the layout)</text>')
    add(f'<text x="{mm(6):.0f}" y="{mm(ly + 8):.0f}" font-size="9" fill="#777">'
        f'{board.get("fpga_part", "")} - {BOARD_W:.0f} x {BOARD_H:.0f} mm - {len(slots)} '
        'slots, 2.54 mm headers, one bidirectional pin per slot signal, STEMMA QT '
        'socket per slot</text>')
    add(f'<text x="{mm(6):.0f}" y="{mm(ly + 4):.0f}" font-size="9" font-weight="bold" '
        f'fill="#222">legend</text>')
    for i, (fill, stroke, text) in enumerate([
        ("#dde7f2", "#33556e", "1x10 header: the module's pins, female and male"),
        ("#f6e8d8", "#8a6a3a", "per slot: level shifter and the two rail switches"),
        ("#f2f2f2", "#555", "STEMMA QT socket on the slot's rail and ground"),
        ("#e8e8f0", "#333", "the FPGA"),
        ("#eef3e6", "#3d6b2c", "the host MCU socket and the command port"),
        ("#fbeeee", "#8a3b3b", "the power section"),
    ]):
        yy = ly + 22.0 + i * 6.0
        add(f'<rect x="{mm(6):.0f}" y="{mm(yy - 4):.0f}" width="{mm(6):.0f}" height="{mm(4):.0f}" '
            f'fill="{fill}" stroke="{stroke}" stroke-width="1"/>')
        add(f'<text x="{mm(14):.0f}" y="{mm(yy):.0f}" font-size="7" fill="#333">{text}</text>')
    add(f'<text x="{mm(6):.0f}" y="{mm(SHEET_H - 5):.0f}" font-size="6.5" fill="#888">'
        f"The board outline is {BOARD_W:.0f} x {BOARD_H:.0f} mm; the sheet around it is just drawing space.</text>")

    add("</svg>")
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(p) + "\n", encoding="utf-8")
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
