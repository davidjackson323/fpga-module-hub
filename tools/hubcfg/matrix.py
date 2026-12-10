"""The matrix plan: what the crosspoints in each socket have to do.

In the flavored carrier, a socket's power pins are at fixed positions, which is
why there are flavors. In the matrix carrier, each socket has:

- a **power multiplexer** over its ten positions, so the module's power pin can
  be routed to whichever position the socket uses for power;
- an **8 x 8 signal crosspoint** connecting the socket's eight signal lines to
  one of the FPGA's pin groups, which is what lets the pin order be wrong and
  still work.

So the plan for a socket is: which group it uses, which position carries the
rail, and which position carries ground. The signal lines are
interchangeable, so their permutation is the identity - what has to be right is
the power.

The control words for the I2C GPIO expanders that drive the crosspoint
addresses are emitted alongside, so the board's I2C traffic is a table and not
something a person has to work out.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .planner import Plan


@dataclass
class SocketPlan:
    socket: int
    group: int                 # which of the FPGA's pin groups this socket uses
    vcc_position: int | None   # 1-based position in the socket that is the rail
    gnd_position: int | None   # 1-based position in the socket that is ground
    device_id: str = ""
    module_pins: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "socket": self.socket,
            "group": self.group,
            "vcc_position": self.vcc_position,
            "gnd_position": self.gnd_position,
            "device_id": self.device_id,
            "module_pins": self.module_pins,
        }


def matrix_plan(plan: Plan) -> list[SocketPlan]:
    """Work out what each socket's power multiplexer has to do."""
    out: list[SocketPlan] = []
    for dev in plan.devices:
        vcc = gnd = None
        roles: list[str] = []
        for pin in dev.pins:
            roles.append(pin.role)
            if pin.kind == "VCC":
                vcc = pin.pos + 1
            elif pin.kind == "GND":
                gnd = pin.pos + 1
        out.append(
            SocketPlan(
                socket=dev.slot,
                group=dev.slot,      # by default a socket uses its own group
                vcc_position=vcc,
                gnd_position=gnd,
                device_id=dev.device_id,
                module_pins=roles,
            )
        )
    return sorted(out, key=lambda s: s.socket)


def address_width(groups: int) -> int:
    """How many address bits the crosspoints need to reach every group.

    A socket's crosspoint has to be able to select any group, so it needs at
    least as many columns as there are groups - an 8 x 8 crosspoint only
    reaches eight groups. With eleven slots that means a wider crosspoint
    (8 x 16 or 16 x 16), not three address bits.
    """
    bits = 1
    while (1 << bits) < groups:
        bits += 1
    return bits


def expander_words(sockets: list[SocketPlan], slots: int) -> list[dict[str, Any]]:
    """The words that program the crosspoint address and enable lines.

    Each socket needs an address (which group) and an enable. The expanders
    are on the same I2C bus as the modules, at their own address.
    """
    groups = max((s.group for s in sockets), default=0) + 1
    bits = address_width(groups)
    words = []
    for socket in sockets:
        if socket.group >= (1 << bits):
            raise ValueError(
                f"socket {socket.socket} wants group {socket.group}, which does not"
                f" fit in {bits} address bits - the crosspoint is not wide enough"
            )
        words.append(
            {
                "socket": socket.socket,
                "group": socket.group,
                "address": socket.group & ((1 << bits) - 1),
                "address_bits": bits,
                "enable": 1,
                "power_mux": {
                    "vcc_position": socket.vcc_position,
                    "gnd_position": socket.gnd_position,
                },
            }
        )
    return words


def matrix_report(sockets: list[SocketPlan], words: list[dict[str, Any]]) -> str:
    """A readable summary, for the silkscreen and for a human."""
    out = ["socket  group  vcc pos  gnd pos  module", "-" * 52]
    for s in sockets:
        out.append(
            f"{s.socket:>6}  {s.group:>5}  "
            f"{str(s.vcc_position or '-'):>7}  {str(s.gnd_position or '-'):>7}  "
            f"{s.device_id}"
        )
    out.append("")
    bits = words[0]["address_bits"] if words else 1
    out.append(
        f"crosspoint control words (I2C expanders, {bits} address bits):"
    )
    for w in words:
        out.append(
            f"  socket {w['socket']:>2}: address {w['address']:>2} "
            f"(group {w['group']}) enable {w['enable']} "
            f"power vcc={w['power_mux']['vcc_position']} "
            f"gnd={w['power_mux']['gnd_position']}"
        )
    out.append("")
    out.append(
        f"the crosspoints need {bits} address bits, so they must reach at least"
        f" {1 << bits} groups"
    )
    return "\n".join(out) + "\n"
