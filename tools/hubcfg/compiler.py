"""The compiler: plan in, FPGA register image + host tree + artwork out.

Everything the FPGA needs to enact a plan is a flat table of 80 route
entries, each (source, enable, pull-up). The host writes it over the SPI
command port and commits it; the fabric then does the switching.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import nets
from .board import Board
from .planner import Plan

ROUTE_EN_BIT = 1 << 7
ROUTE_PULL_BIT = 1 << 8
ROUTE_OD_BIT = 1 << 9


@dataclass
class RouteEntry:
    dest: int
    src: int = nets.SRC_NONE
    en: bool = False
    pull: bool = False
    od: bool = False

    def word(self) -> int:
        w = self.src & 0x7F
        if self.en:
            w |= ROUTE_EN_BIT
        if self.pull:
            w |= ROUTE_PULL_BIT
        if self.od:
            w |= ROUTE_OD_BIT
        return w

    def to_dict(self) -> dict[str, Any]:
        return {
            "dest": self.dest,
            "dest_name": nets.dest_name(self.dest),
            "src": self.src,
            "src_name": nets.source_name(self.src),
            "en": self.en,
            "pull": self.pull,
            "od": self.od,
        }


@dataclass
class Compiled:
    board_id: str
    route: list[RouteEntry] = field(default_factory=list)
    pwr_en: int = 0        # per-slot rail enable
    pwr_sel: int = 0       # per-slot rail select: 0 = 3V3, 1 = 5V
    host_tree: dict[str, Any] = field(default_factory=dict)
    plan: Plan | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "board": self.board_id,
            "pwr_en": f"0x{self.pwr_en:02X}",
            "pwr_sel": f"0x{self.pwr_sel:02X}",
            "route": [r.to_dict() for r in self.route],
            "host_tree": self.host_tree,
        }


def compile_plan(plan: Plan, board: Board) -> Compiled:
    """Turn a wiring plan into the FPGA route table and the host's device tree."""
    if not plan.ok:
        raise ValueError("cannot compile a plan with errors: " + "; ".join(plan.errors))

    route = [RouteEntry(dest=d) for d in range(nets.DEST_COUNT)]
    by_dest = {r.dest: r for r in route}

    pwr_en = 0
    pwr_sel = 0
    devices: list[dict[str, Any]] = []

    for dp in plan.devices:
        if dp.power_rail == "5V":
            pwr_sel |= 1 << dp.slot
        pwr_en |= 1 << dp.slot

        for pp in dp.pins:
            if pp.kind != "SIG":
                continue
            if pp.dest is not None and pp.src is not None:
                entry = by_dest[pp.dest]
                entry.src = pp.src
                entry.en = True
                # I2C lines are open drain: the pin is released, never driven high
                entry.od = pp.net in ("I2C0_SDA", "I2C0_SCL")
                entry.pull = pp.net in ("I2C0_SDA", "I2C0_SCL")
            elif pp.dest is not None and pp.src is None:
                entry = by_dest[pp.dest]
                entry.src = nets.SRC_NONE
                entry.en = False

        devices.append(
            {
                "id": dp.device_id,
                "name": dp.name,
                "slot": dp.slot,
                "flavor": dp.flavor,
                "power_rail": dp.power_rail,
                "power_connector": dp.power_connector,
                "interface": dp.interface,
                "mcu_in_lines": dp.mcu_in_lines,
                "mcu_out_lines": dp.mcu_out_lines,
                "engine_cfg": dp.engine_cfg,
                "warnings": dp.warnings,
                "pins": [
                    {
                        "role": p.role,
                        "kind": p.kind,
                        "pos": p.pos,
                        "net": p.net,
                        "direction": p.direction,
                        "note": p.note,
                    }
                    for p in dp.pins
                ],
            }
        )

    host_tree = {
        "board": board.id,
        "fpga": {
            "pwr_en": f"0x{pwr_en:02X}",
            "pwr_sel": f"0x{pwr_sel:02X}",
        },
        "devices": devices,
    }

    return Compiled(
        board_id=board.id,
        route=route,
        pwr_en=pwr_en,
        pwr_sel=pwr_sel,
        host_tree=host_tree,
        plan=plan,
    )


def route_words(compiled: Compiled) -> list[int]:
    return [r.word() for r in compiled.route]


def write_route_hex(compiled: Compiled, path: str | Path) -> Path:
    """One hex word per route entry - loaded by the Verilog testbench."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    lines = []
    for w in route_words(compiled):
        lines.append(f"{w:04x}")
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return p


def write_sim_config(compiled: Compiled, path: str | Path) -> Path:
    """Emit the feedback pin indices the simulation needs.

    The engines sample one specific module pin: the SPI engine reads MISO, the
    I2C engine reads SDA, the UART engine reads RX. Those indices come from
    the plan, so the simulation uses the same numbers the host will use.
    """
    bt = chr(96)
    i2c_pin = None
    spi_pin = None
    uart_pin = None
    for d in compiled.plan.devices:
        cfg = d.engine_cfg
        if "miso_pin" in cfg:
            spi_pin = cfg["miso_pin"]
        if "uart_rx_pin" in cfg:
            uart_pin = cfg["uart_rx_pin"]
    for r in compiled.route:
        if r.src == nets.SRC_I2C_SDA and r.en:
            i2c_pin = r.dest
            break

    def guard(name: str, value: int | None) -> str:
        v = 0 if value is None else value
        return (
            f"{bt}ifndef {name}\n"
            f"{bt}define {name} 8'd{v}\n"
            f"{bt}endif\n"
        )

    text = (
        "// Generated by hubcfg - feedback pins for the simulation.\n"
        + guard("SIM_I2C_FB_PIN", i2c_pin)
        + guard("SIM_SPI_FB_PIN", spi_pin)
        + guard("SIM_UART_FB_PIN", uart_pin)
    )
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    return p


def write_json(obj: Any, path: str | Path) -> Path:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, indent=2) + "\n", encoding="utf-8")
    return p
