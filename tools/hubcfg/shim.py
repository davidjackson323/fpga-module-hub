"""The shim: a passive adapter that lets any module fit any slot.

A module's pins can be in any order. The carrier's slots are each different
(pwr_first, gnd_first, pwr_split, ...). The shim sits between the two: its
module side takes the module in its native order, its carrier side presents
the slot's order, and the wires between are the permutation.

It is a two layer board about fifteen by twenty five millimetres, it costs
about thirty cents, and it is pure copper - no analogue penalty, no speed
limit, no leakage. The FPGA does not know or care that a shim is in the
circuit.

The shim is specific to the flavor of slot it goes into, because the carrier's
power and ground positions are what differ. If every slot shared one flavor,
one shim per module would serve every slot.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .board import FLAVORS, GND_KIND, SIGNAL_KIND, VCC_KIND
from .schema import Device, GROUND, NC, POWER, SIGNAL


@dataclass
class ShimConnection:
    """One wire through the shim."""

    module_pin: int        # 1-based, the module's own pin
    module_role: str
    carrier_pos: int | None   # 1-based position in the carrier's slot
    net: str
    note: str = ""


@dataclass
class Shim:
    device_id: str
    device_name: str
    flavor: str
    carrier_positions: list[str] = field(default_factory=list)
    connections: list[ShimConnection] = field(default_factory=list)
    unconnected: list[int] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "device_id": self.device_id,
            "device_name": self.device_name,
            "flavor": self.flavor,
            "carrier_positions": self.carrier_positions,
            "connections": [
                {
                    "module_pin": c.module_pin,
                    "module_role": c.module_role,
                    "carrier_pos": c.carrier_pos,
                    "net": c.net,
                    "note": c.note,
                }
                for c in self.connections
            ],
            "unconnected": self.unconnected,
        }


def plan_shim(device: Device, flavor: str = "pwr_first") -> Shim:
    """Work out the wires a shim for this module needs."""
    if flavor not in FLAVORS:
        raise ValueError(f"unknown flavor {flavor!r}")

    vcc_pos, gnd_pos = FLAVORS[flavor]
    kinds = [SIGNAL_KIND] * 10
    kinds[vcc_pos] = VCC_KIND
    kinds[gnd_pos] = GND_KIND

    shim = Shim(
        device_id=device.id,
        device_name=device.name,
        flavor=flavor,
        carrier_positions=kinds,
    )

    # the module's power and ground have to land on the carrier's power and
    # ground; everything else is a signal and the carrier's signal positions
    # are interchangeable
    sig_slots = [i for i, k in enumerate(kinds) if k == SIGNAL_KIND]
    sig_index = 0

    for i, pin in enumerate(device.pins):
        if pin.kind == POWER:
            shim.connections.append(
                ShimConnection(
                    module_pin=i + 1,
                    module_role=pin.role,
                    carrier_pos=vcc_pos + 1,
                    net="PWR_SW",
                    note="the slot's switched rail",
                )
            )
        elif pin.kind == GROUND:
            shim.connections.append(
                ShimConnection(
                    module_pin=i + 1,
                    module_role=pin.role,
                    carrier_pos=gnd_pos + 1,
                    net="GND",
                    note="",
                )
            )
        elif pin.kind == NC:
            shim.unconnected.append(i + 1)
        else:
            if sig_index >= len(sig_slots):
                raise ValueError(
                    f"{device.id} needs {sig_index + 1} signal lines but the slot has"
                    f" {len(sig_slots)}"
                )
            shim.connections.append(
                ShimConnection(
                    module_pin=i + 1,
                    module_role=pin.role,
                    carrier_pos=sig_slots[sig_index] + 1,
                    net=f"S{sig_index}_{pin.role}",
                    note="",
                )
            )
            sig_index += 1

    return shim


def shim_netlist(shim: Shim) -> str:
    """A netlist for the shim, in the same shape as the carrier's."""
    out = [
        f"# shim for {shim.device_id} ({shim.device_name})",
        f"# fits a carrier slot of flavor {shim.flavor}",
        "",
    ]
    by_carrier: dict[int, list[ShimConnection]] = {}
    for c in shim.connections:
        if c.carrier_pos is not None:
            by_carrier.setdefault(c.carrier_pos, []).append(c)

    for pos in sorted(by_carrier):
        group = by_carrier[pos]
        kind = shim.carrier_positions[pos - 1]
        out.append(f"net {group[0].net}   # carrier position {pos} ({kind})")
        for c in group:
            out.append(f"  MODULE.{c.module_pin}   ({c.module_role})")
        out.append(f"  CARRIER.{pos}")
        out.append("")

    if shim.unconnected:
        out.append("# not connected on the module")
        for pin in shim.unconnected:
            out.append(f"  MODULE.{pin}")
        out.append("")
    return "\n".join(out)


def shim_svg(shim: Shim) -> str:
    """A drawing of the shim: the module's side on top, the carrier's below."""
    W, H = 620, 420
    pitch = 46
    left = 90
    mod_y = 90
    car_y = 300

    p: list[str] = []
    add = p.append
    add(f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" '
        f'viewBox="0 0 {W} {H}" font-family="DejaVu Sans, Helvetica, Arial">')
    add(f'<rect width="{W}" height="{H}" fill="#ffffff"/>')
    add(f'<text x="20" y="32" font-size="15" font-weight="bold" fill="#222">'
        f'shim: {shim.device_id}</text>')
    add(f'<text x="20" y="52" font-size="10" fill="#777">'
        f'for a carrier slot of flavor {shim.flavor} - module side on top, '
        f'carrier side below</text>')

    n_mod = max([c.module_pin for c in shim.connections] + [0])
    n_car = len(shim.carrier_positions)

    def px(pos: int) -> float:
        return left + (pos - 1) * pitch

    # the carrier side
    add(f'<text x="20" y="{car_y - 18}" font-size="11" fill="#666">'
        f"carrier slot ({shim.flavor})</text>")
    for pos in range(1, n_car + 1):
        x = px(pos)
        kind = shim.carrier_positions[pos - 1]
        colour = "#b00020" if kind == VCC_KIND else ("#333333" if kind == GND_KIND else "#0a5f9c")
        add(f'<circle cx="{x:.0f}" cy="{car_y}" r="7" fill="#ffffff" stroke="{colour}" '
            f'stroke-width="2"/>')
        add(f'<text x="{x:.0f}" y="{car_y + 24}" font-size="9" text-anchor="middle" '
            f'fill="{colour}">{kind}</text>')

    # the module side
    add(f'<text x="20" y="{mod_y - 18}" font-size="11" fill="#666">module</text>')
    roles: dict[int, str] = {c.module_pin: c.module_role for c in shim.connections}
    for pin in range(1, n_mod + 1):
        x = px(pin)
        role = roles.get(pin, "nc")
        colour = "#b00020" if role in ("VIN", "VCC") else (
            "#333333" if role in ("GND", "GROUND") else "#0a5f9c")
        add(f'<circle cx="{x:.0f}" cy="{mod_y}" r="7" fill="#ffffff" stroke="{colour}" '
            f'stroke-width="2"/>')
        add(f'<text x="{x:.0f}" y="{mod_y - 14}" font-size="9" text-anchor="middle" '
            f'fill="{colour}">{role}</text>')

    # the wires
    for c in shim.connections:
        if c.carrier_pos is None:
            continue
        x1 = px(c.module_pin)
        x2 = px(c.carrier_pos)
        colour = "#b00020" if c.net == "PWR_SW" else (
            "#333333" if c.net == "GND" else "#0a5f9c")
        mid = (mod_y + car_y) / 2 + (12 if x1 != x2 else 0)
        add(f'<path d="M {x1:.0f} {mod_y + 7} C {x1:.0f} {mid:.0f}, {x2:.0f} {mid:.0f}, '
            f'{x2:.0f} {car_y - 7}" fill="none" stroke="{colour}" stroke-width="1.6"/>')

    add(f'<text x="20" y="{H - 20}" font-size="9" fill="#888">'
        f"the FPGA routes these lines wherever the plan says; the shim only "
        f"puts them in the right places</text>")
    add("</svg>")
    return "\n".join(p) + "\n"
