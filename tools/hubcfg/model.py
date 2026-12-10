"""A software model of the FPGA crossbar.

Used two ways: as the golden reference in the unit tests, and as the
co-verification oracle that the Verilog simulation is checked against. If the
RTL and this model disagree, one of them is wrong and the tests say which.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from . import nets
from .compiler import Compiled, RouteEntry


@dataclass
class CrossbarModel:
    route: list[RouteEntry]
    engine: dict[int, int] = field(default_factory=dict)   # src id -> driven value
    slot_in: dict[int, int] = field(default_factory=dict)   # slot pin src id -> value
    mcu_out: dict[int, int] = field(default_factory=dict)   # mcu out src id -> value

    @classmethod
    def from_compiled(cls, compiled: Compiled) -> "CrossbarModel":
        return cls(route=list(compiled.route))

    def source_value(self, src: int) -> int:
        if src == nets.SRC_NONE:
            return 0
        if src in self.engine:
            return self.engine[src]
        if src in self.slot_in:
            return self.slot_in[src]
        if src in self.mcu_out:
            return self.mcu_out[src]
        return 0

    def destination(self, dest: int) -> tuple[int, bool]:
        """(value, driven) for one destination line."""
        entry = self.route[dest]
        if not entry.en or entry.src == nets.SRC_NONE:
            return 0, False
        return self.source_value(entry.src), True

    def slot_pin(self, slot: int, sig_idx: int) -> tuple[int, bool]:
        return self.destination(nets.dest_slot(slot, sig_idx))

    def mcu_in(self, line: int) -> tuple[int, bool]:
        return self.destination(nets.dest_mcu_in(line))
