"""The carrier board model: slots, pin flavors, buses, FPGA pin map.

Modules differ by maker, so the carrier does not present one universal header
order. Instead each slot has a *flavor* — a fixed position for the VCC/GND
pair among a row of signal pins — and the board carries one slot of each
common flavor. A module is then dropped into the slot whose flavor matches its
own pin order, and it plugs straight in with no jumper wires.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

SIGNAL_KIND = "SIG"
VCC_KIND = "VCC"
GND_KIND = "GND"

# flavor -> (position of VCC, position of GND) inside the slot's pin row
FLAVORS: dict[str, tuple[int, int]] = {
    "pwr_first":    (0, 1),   # VCC,GND,SIG..   classic "VCC,GND,SDA,SCL"
    "gnd_first":    (1, 0),   # GND,VCC,SIG..
    "pwr_at2":      (2, 3),   # SIG,SIG,VCC,GND,SIG..   "SDA,SCL,VCC,GND"
    "pwr_at2_rev":  (3, 2),   # SIG,SIG,GND,VCC,SIG..
    "pwr_at3":      (3, 4),   # SIG,SIG,SIG,VCC,GND,SIG..
    "pwr_at4":      (4, 5),   # SIG x4, VCC, GND, SIG..
    "pwr_last":     (8, 9),   # SIG x8, VCC, GND   "... ,VIN,GND"
    "pwr_last_rev": (9, 8),   # SIG x8, GND, VCC
    "pwr_split":    (0, 2),   # VCC, SIG, GND   "VCC,OUT,GND"  (PIR, relay)
    "pwr_split_rev":(2, 0),   # SIG, SIG, VCC... "GND,OUT,VCC" style
}

PINS_PER_SLOT = 10
SIGNALS_PER_SLOT = 8


@dataclass(frozen=True)
class Slot:
    index: int
    flavor: str
    ref: str = ""              # female connector reference designator
    ref_m: str = ""            # male connector reference designator
    ref_q: str = ""            # STEMMA QT socket reference designator
    label: str = ""

    @property
    def vcc_pos(self) -> int:
        return FLAVORS[self.flavor][0]

    @property
    def gnd_pos(self) -> int:
        return FLAVORS[self.flavor][1]

    def kinds(self, pins_per_slot: int = PINS_PER_SLOT) -> list[str]:
        k = [SIGNAL_KIND] * pins_per_slot
        k[self.vcc_pos] = VCC_KIND
        k[self.gnd_pos] = GND_KIND
        return k

    def signal_positions(self, pins_per_slot: int = PINS_PER_SLOT) -> list[int]:
        return [i for i, k in enumerate(self.kinds(pins_per_slot)) if k == SIGNAL_KIND]

    def signal_index(self, pos: int, pins_per_slot: int = PINS_PER_SLOT) -> int:
        """Map a physical position to the slot's signal index (0..7)."""
        return self.signal_positions(pins_per_slot).index(pos)


@dataclass
class Board:
    id: str
    revision: str = "A"
    pins_per_slot: int = PINS_PER_SLOT
    slots: list[Slot] = field(default_factory=list)
    mcu_out: int = 16          # MCU -> FPGA lines (crossbar sources)
    mcu_in: int = 16           # FPGA -> MCU lines (crossbar destinations)
    cs_lines: int = 8          # one SPI chip-select per slot
    fpga_part: str = ""
    fpga_pins: dict[str, str] = field(default_factory=dict)
    notes: str = ""

    # -- construction --------------------------------------------------
    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Board":
        slots = [
            Slot(
                index=int(s.get("index", i)),
                flavor=str(s["flavor"]),
                ref=str(s.get("ref", "")),
                ref_m=str(s.get("ref_m", "")),
                ref_q=str(s.get("ref_q", "")),
                label=str(s.get("label", "")),
            )
            for i, s in enumerate(d.get("slots", []))
        ]
        return cls(
            id=str(d.get("id", "board")),
            revision=str(d.get("revision", "A")),
            pins_per_slot=int(d.get("pins_per_slot", PINS_PER_SLOT)),
            slots=slots,
            mcu_out=int(d.get("mcu_out", 16)),
            mcu_in=int(d.get("mcu_in", 16)),
            cs_lines=int(d.get("cs_lines", 8)),
            fpga_part=str(d.get("fpga_part", "")),
            fpga_pins=dict(d.get("fpga_pins", {})),
            notes=str(d.get("notes", "")),
        )

    @classmethod
    def load(cls, path: str | Path) -> "Board":
        with open(path, "r", encoding="utf-8") as fh:
            return cls.from_dict(json.load(fh))

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "revision": self.revision,
            "pins_per_slot": self.pins_per_slot,
            "slots": [
                {
                    "index": s.index,
                    "flavor": s.flavor,
                    "ref": s.ref,
                    "ref_m": s.ref_m,
                    "ref_q": s.ref_q,
                    "label": s.label,
                }
                for s in self.slots
            ],
            "mcu_out": self.mcu_out,
            "mcu_in": self.mcu_in,
            "cs_lines": self.cs_lines,
            "fpga_part": self.fpga_part,
            "fpga_pins": self.fpga_pins,
            "notes": self.notes,
        }

    # -- helpers -------------------------------------------------------
    def slot(self, index: int) -> Slot:
        for s in self.slots:
            if s.index == index:
                return s
        raise KeyError(f"no slot {index}")

    def flavors(self) -> dict[str, list[int]]:
        """flavor -> list of slot indices carrying it."""
        out: dict[str, list[int]] = {}
        for s in self.slots:
            out.setdefault(s.flavor, []).append(s.index)
        return out

    def slot_for_flavor(self, flavor: str) -> int | None:
        for s in self.slots:
            if s.flavor == flavor:
                return s.index
        return None
