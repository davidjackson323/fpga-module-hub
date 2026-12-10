"""Board artifacts: netlist, silkscreen artwork, legend.

The carrier itself does not change when the plan changes — the board is a fixed
crossbar of connectors, level shifters and switched rails. What changes is
which module sits in which slot, and that is what the silkscreen labels and
the plan overlay describe.
"""

from __future__ import annotations

from typing import Any

from . import nets
from .board import Board, GND_KIND, SIGNAL_KIND, VCC_KIND
from .compiler import Compiled

CLR_VCC = "#b00020"
CLR_GND = "#333333"
CLR_SIG = "#0a5f9c"
CLR_FRAME = "#1b1b1b"
CLR_TIE = "#8a8a8a"


def _slot_plan(compiled: Compiled | None) -> dict[int, Any]:
    if compiled is None or compiled.plan is None:
        return {}
    return {d.slot: d for d in compiled.plan.devices}


def netlist(compiled: Compiled | None, board: Board) -> str:
    """A human-readable netlist for the carrier board."""
    out: list[str] = []
    out.append(f"# {board.id} rev {board.revision} - carrier netlist")
    out.append(f"# fpga: {board.fpga_part}")
    out.append("")

    out.append("## power")
    for slot in board.slots:
        rail = "?"
        if compiled is not None and compiled.plan is not None:
            for d in compiled.plan.devices:
                if d.slot == slot.index:
                    rail = d.power_rail
                    break
        out.append(
            f"net PWR_S{slot.index}   # switched rail for slot {slot.index} "
            f"(rail={rail}, load switch U{slot.index + 1})"
        )
        out.append(f"  {slot.ref}{slot.vcc_pos + 1}")
        out.append(f"  {slot.ref_m}{slot.vcc_pos + 1}")
        out.append(f"  {slot.ref_q}1")          # STEMMA QT socket: VCC
        out.append(f"  U{slot.index + 1}.OUT")
    out.append("net GND")
    for slot in board.slots:
        out.append(f"  {slot.ref}{slot.gnd_pos + 1}")
        out.append(f"  {slot.ref_m}{slot.gnd_pos + 1}")
        out.append(f"  {slot.ref_q}2")          # STEMMA QT socket: GND
    out.append("")

    out.append("## signals")
    for slot in board.slots:
        for pos in slot.signal_positions(board.pins_per_slot):
            fpga_pin = board.fpga_pins.get(f"S{slot.index}_P{pos}", "??")
            out.append(f"net S{slot.index}P{pos}   # fpga {fpga_pin}, shifter U{slot.index + 1}")
            out.append(f"  {slot.ref}{pos + 1}")
            out.append(f"  {slot.ref_m}{pos + 1}")
            out.append(f"  U{slot.index + 1}.{pos}")
    out.append("")

    if compiled is not None and compiled.plan is not None:
        out.append("## plan annotation (what the FPGA is told to do)")
        for d in compiled.plan.devices:
            out.append(f"slot {d.slot}: {d.device_id} - {d.name} - rail {d.power_rail}")
            for p in d.pins:
                if p.kind == SIGNAL_KIND:
                    out.append(
                        f"  {slot_ref(board, d.slot)}{p.pos + 1} = {p.net}"
                        f" ({p.role}, dir={p.direction or '?'})"
                    )
    return "\n".join(out) + "\n"


def slot_ref(board: Board, index: int) -> str:
    return board.slot(index).ref


def legend_text(compiled: Compiled | None, board: Board) -> str:
    out: list[str] = []
    out.append(f"{board.id} rev {board.revision} - carrier legend")
    out.append("")
    out.append("Each slot exposes the SAME nets on a female header and a male header,")
    out.append("so a module with soldered male pins drops into the female socket and")
    out.append("a module with a socket header plugs onto the male pins - same wiring.")
    out.append("")
    for slot in board.slots:
        kinds = slot.kinds(board.pins_per_slot)
        head = f"SLOT {slot.index} ({slot.flavor}) {slot.ref}F / {slot.ref_m}M"
        out.append(head)
        for pos, kind in enumerate(kinds):
            if kind == VCC_KIND:
                net = f"PWR_S{slot.index}"
                tag = "rail (3V3 or 5V, switched per plan)"
            elif kind == GND_KIND:
                net = "GND"
                tag = "ground"
            else:
                net = f"S{slot.index}P{pos}"
                tag = "signal"
            out.append(f"  F{pos + 1:<2} = M{pos + 1:<2}  {net:<10} {tag}")
        out.append("")
    return "\n".join(out)


def silkscreen_svg(compiled: Compiled | None, board: Board) -> str:
    """Silkscreen artwork: the tie structure, per-pin nets, and slot flavors."""
    plan = _slot_plan(compiled)
    W, H = 1400, 1400
    parts: list[str] = []
    parts.append(
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" '
        f'viewBox="0 0 {W} {H}" font-family="DejaVu Sans, Helvetica, Arial">'
    )
    parts.append(f'<rect x="0" y="0" width="{W}" height="{H}" fill="#ffffff"/>')
    parts.append(
        f'<rect x="10" y="10" width="{W - 20}" height="{H - 20}" fill="none" '
        f'stroke="{CLR_FRAME}" stroke-width="2"/>'
    )
    parts.append(
        f'<text x="30" y="38" font-size="20" font-weight="bold" fill="{CLR_FRAME}">'
        f"{board.id} rev {board.revision} - module carrier - FPGA {board.fpga_part}</text>"
    )
    parts.append(
        '<text x="30" y="58" font-size="12" fill="#666">female and male headers carry the '
        "same net on every pin - plug a module in either way</text>"
    )

    col_w, row_h = 340, 430
    for slot in board.slots:
        col = slot.index % 4
        row = slot.index // 4
        x0 = 25 + col * col_w
        y0 = 80 + row * row_h
        fx = x0 + 110
        mx = x0 + 210
        y0p = y0 + 46
        step = 26

        parts.append(
            f'<text x="{x0}" y="{y0 + 18}" font-size="14" font-weight="bold" '
            f'fill="{CLR_FRAME}">SLOT {slot.index} &#183; {slot.flavor}</text>'
        )
        parts.append(
            f'<text x="{x0}" y="{y0 + 33}" font-size="10" fill="#777">'
            f"{slot.ref} (socket) &#183; {slot.ref_m} (pins) &#183; {slot.ref_q} (STEMMA QT)"
            "</text>"
        )
        # header bodies
        parts.append(
            f'<rect x="{fx - 16}" y="{y0p - 14}" width="16" height="{10 * step}" '
            f'fill="#f3f3f3" stroke="{CLR_FRAME}"/>'
        )
        parts.append(
            f'<rect x="{mx}" y="{y0p - 14}" width="16" height="{10 * step}" '
            f'fill="#f3f3f3" stroke="{CLR_FRAME}"/>'
        )

        kinds = slot.kinds(board.pins_per_slot)
        for pos, kind in enumerate(kinds):
            y = y0p + pos * step
            if kind == VCC_KIND:
                net, color = f"PWR_S{slot.index}", CLR_VCC
            elif kind == GND_KIND:
                net, color = "GND", CLR_GND
            else:
                net, color = f"S{slot.index}P{pos}", CLR_SIG
            # the tie: female pin <-> male pin
            parts.append(
                f'<line x1="{fx}" y1="{y}" x2="{mx}" y2="{y}" stroke="{CLR_TIE}" '
                f'stroke-width="1" stroke-dasharray="3 3"/>'
            )
            parts.append(
                f'<circle cx="{fx}" cy="{y}" r="4" fill="#ffffff" stroke="{color}" '
                f'stroke-width="2"/>'
            )
            parts.append(
                f'<circle cx="{mx}" cy="{y}" r="4" fill="#ffffff" stroke="{color}" '
                f'stroke-width="2"/>'
            )
            parts.append(
                f'<text x="{fx - 20}" y="{y + 4}" font-size="10" text-anchor="end" '
                f'fill="{CLR_FRAME}">F{pos + 1}</text>'
            )
            parts.append(
                f'<text x="{mx + 16}" y="{y + 4}" font-size="10" fill="#999">'
                f"M{pos + 1}</text>"
            )
            parts.append(
                f'<text x="{mx + 48}" y="{y + 4}" font-size="10" fill="{color}">'
                f"{net}</text>"
            )

        # plan annotation for this slot
        dp = plan.get(slot.index)
        if dp is not None:
            note = f"{dp.device_id} &#183; rail {dp.power_rail}"
            parts.append(
                f'<text x="{x0}" y="{y0 + 10 * step + 44}" font-size="11" '
                f'fill="#0a7">AI plan: {note}</text>'
            )
            for p in dp.pins:
                if p.kind != SIGNAL_KIND:
                    continue
                parts.append(
                    f'<text x="{x0 + 12}" y="{y0 + 10 * step + 44 + 14 * (p.pos + 1)}" '
                    f'font-size="10" fill="#555">F{p.pos + 1} &#8594; {p.net}</text>'
                )

    ly = H - 58
    parts.append(
        f'<text x="30" y="{ly}" font-size="12" font-weight="bold" fill="{CLR_FRAME}">'
        f"legend</text>"
    )
    parts.append(
        f'<circle cx="120" cy="{ly - 4}" r="4" fill="none" stroke="{CLR_VCC}" '
        f'stroke-width="2"/><text x="132" y="{ly}" font-size="11">switched VCC rail '
        f"(3V3 or 5V, chosen by the plan)</text>"
    )
    parts.append(
        f'<circle cx="520" cy="{ly - 4}" r="4" fill="none" stroke="{CLR_GND}" '
        f'stroke-width="2"/><text x="532" y="{ly}" font-size="11">ground</text>'
    )
    parts.append(
        f'<circle cx="640" cy="{ly - 4}" r="4" fill="none" stroke="{CLR_SIG}" '
        f'stroke-width="2"/><text x="652" y="{ly}" font-size="11">signal, routed by the '
        f"FPGA crossbar</text>"
    )
    parts.append(
        f'<line x1="960" y1="{ly - 4}" x2="990" y2="{ly - 4}" stroke="{CLR_TIE}" '
        f'stroke-dasharray="3 3"/><text x="998" y="{ly}" font-size="11">'
        f"female pin tied to male pin</text>"
    )
    parts.append("</svg>")
    return "\n".join(parts) + "\n"
