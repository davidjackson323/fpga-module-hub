"""Device manifests — the only thing the planner trusts.

A manifest is what an AI (or a human) reads off a module datasheet: the
physical pin order, what each pin does, and the electrical limits. Everything
downstream (slot choice, silkscreen, FPGA route table) is *derived* from
manifests, so the validation here is the safety gate that stops a
hallucinated pinout from turning into a shorted board.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

SIGNAL = "signal"
POWER = "power"
GROUND = "ground"
NC = "nc"          # a pin that is simply not connected
KINDS = (SIGNAL, POWER, GROUND, NC)

# (required roles, optional roles) per bus kind, as seen by the *module*.
BUS_REQUIRED: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    "i2c": (("SDA", "SCL"), ()),
    "spi": (("SCK", "MOSI", "CS"), ("MISO",)),
    "uart": (("TX", "RX"), ()),
}

ID_RE = re.compile(r"^[a-z0-9][a-z0-9_]*$")
ADDR_RE = re.compile(r"^0x[0-9a-fA-F]{2}$")

# Different makers spell the same pin differently. Canonicalise before wiring.
BUS_ROLE_ALIAS: dict[str, dict[str, str]] = {
    # boards silkscreen their pins, so the manifest can say what the board
    # says: "Data" and "Clk" are what people actually read off the PCB
    "i2c": {"SDAT": "SDA", "DATA": "SDA", "SDA_": "SDA",
            "CLK": "SCL", "CLOCK": "SCL", "SCL_": "SCL",
            "SCK": "SCL", "SDI": "SDA"},
    "spi": {
        "CSN": "CS", "CE": "CS", "SS": "CS",
        "CLK": "SCK", "SCLK": "SCK",
        "COPI": "MOSI", "SDI": "MOSI", "DIN": "MOSI", "DOUT": "MOSI",
        "DATA": "MOSI", "SDA": "MOSI",
        "CIPO": "MISO", "DO": "MISO", "SDO": "MISO",
    },
    "uart": {"TXD": "TX", "TXR": "TX", "RXD": "RX", "RXR": "RX"},
}


def canonical_role(pin: "DevicePin") -> str:
    role = pin.role.upper()
    if pin.bus:
        role = BUS_ROLE_ALIAS.get(pin.bus, {}).get(role, role)
    return role


@dataclass
class DevicePin:
    """One physical pin of a module, in the order the pins appear on the header."""

    role: str
    kind: str = SIGNAL
    bus: str | None = None
    direction: str | None = None   # from the module's point of view: in/out/inout
    polarity: str | None = None    # active_low | active_high
    address: str | None = None     # i2c address of this device
    note: str = ""
    extra: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "DevicePin":
        known = {"role", "kind", "bus", "direction", "polarity", "address", "note"}
        return cls(
            role=str(d.get("role", "")),
            kind=str(d.get("kind", SIGNAL)),
            bus=(str(d["bus"]) if d.get("bus") else None),
            direction=(str(d["direction"]) if d.get("direction") else None),
            polarity=(str(d["polarity"]) if d.get("polarity") else None),
            address=(str(d["address"]) if d.get("address") else None),
            note=str(d.get("note", "")),
            extra={k: v for k, v in d.items() if k not in known},
        )

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {"role": self.role, "kind": self.kind}
        for k in ("bus", "direction", "polarity", "address", "note"):
            v = getattr(self, k)
            if v:
                d[k] = v
        if self.extra:
            d["extra"] = self.extra
        return d


@dataclass
class Device:
    """A module the user wants to plug in."""

    id: str
    name: str
    vendor: str = ""
    url: str = ""
    pins: list[DevicePin] = field(default_factory=list)
    power: dict[str, Any] = field(default_factory=dict)
    notes: str = ""
    verified: bool = False    # checked against a datasheet by a human or the AI

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Device":
        return cls(
            id=str(d.get("id", "")),
            name=str(d.get("name", "")),
            vendor=str(d.get("vendor", "")),
            url=str(d.get("url", "")),
            pins=[DevicePin.from_dict(p) for p in d.get("pins", [])],
            power=dict(d.get("power", {})),
            notes=str(d.get("notes", "")),
            verified=bool(d.get("verified", False)),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "vendor": self.vendor,
            "url": self.url,
            "pins": [p.to_dict() for p in self.pins],
            "power": self.power,
            "notes": self.notes,
            "verified": self.verified,
        }

    @property
    def power_connector(self) -> str:
        """The connector this module carries for power.

        "none" means the module has no such connector. "stemma_qt" means the
        module has a STEMMA QT socket, which is either its power path (when
        the module declares no power pin) or a pass-through of the slot's
        rail (when it does).
        """
        return str(self.power.get("connector", "none"))

    # ------------------------------------------------------------------
    def validate(self) -> list[str]:
        """Hard errors — the manifest cannot be turned into a plan."""
        e: list[str] = []
        if not ID_RE.match(self.id):
            e.append(f"{self.id}: id must match {ID_RE.pattern}")
        if not self.name:
            e.append(f"{self.id}: missing name")
        if not self.pins:
            e.append(f"{self.id}: no pins declared")
        roles = [canonical_role(p) for p in self.pins]
        dupes = sorted({r for r in roles if roles.count(r) > 1})
        if dupes:
            e.append(f"{self.id}: duplicate role(s) {dupes}")
        for i, p in enumerate(self.pins):
            if p.kind not in KINDS:
                e.append(f"{self.id}: pin {i} ({p.role}) has bad kind {p.kind!r}")
            if p.kind == NC and (p.bus or p.direction):
                e.append(
                    f"{self.id}: pin {i} ({p.role}) is not connected, so it cannot"
                    " also be a bus or a direction"
                )
            if p.bus and p.bus not in BUS_REQUIRED:
                e.append(f"{self.id}: pin {i} ({p.role}) has unknown bus {p.bus!r}")
            if p.kind == POWER and self.power.get("vin_max") is None:
                e.append(f"{self.id}: power pin {i} but power.vin_max is unset")
            if p.kind == NC and p.role.upper() in ("VIN", "VCC", "GND"):
                e.append(
                    f"{self.id}: pin {i} ({p.role}) is marked not connected but"
                    " is a power pin - that is a contradiction"
                )
            if p.kind == GROUND and p.role.upper() not in ("GND", "GROUND"):
                e.append(f"{self.id}: pin {i} ground role should be GND, got {p.role!r}")
            if p.bus == "i2c" and p.address and not ADDR_RE.match(p.address):
                e.append(f"{self.id}: pin {i} bad i2c address {p.address!r}")
            if p.direction and p.direction not in ("in", "out", "inout"):
                e.append(f"{self.id}: pin {i} bad direction {p.direction!r}")
        for bus in sorted({p.bus for p in self.pins if p.bus}):
            bus_roles = {canonical_role(p) for p in self.pins if p.bus == bus}
            required, optional = BUS_REQUIRED[bus]
            missing = [r for r in required if r not in bus_roles]
            if missing:
                e.append(f"{self.id}: {bus} bus missing required role(s) {missing}")
            stray = sorted(bus_roles - set(required) - set(optional))
            if stray:
                e.append(f"{self.id}: {bus} bus declares unknown role(s) {stray}")
        return e

    def warnings(self) -> list[str]:
        """Soft issues — plan can proceed, user should know."""
        w: list[str] = []
        if not self.verified:
            w.append(
                f"{self.id}: manifest not marked verified - pin order and levels"
                " should be checked against the module datasheet before wiring"
            )
        grounds = [p for p in self.pins if p.kind == GROUND]
        if not grounds:
            w.append(f"{self.id}: no ground pin declared")
        powers = [p for p in self.pins if p.kind == POWER]
        if not powers and self.power_connector == "none":
            w.append(
                f"{self.id}: no power pin and no power connector — the module"
                " would be unpowered"
            )
        if len(powers) > 1:
            w.append(f"{self.id}: {len(powers)} power pins — carrier has one VCC position per slot")
        if self.power.get("vin_max") is None and powers:
            w.append(f"{self.id}: power pin present but vin_max unknown — rail chosen from nominal")
        for p in self.pins:
            if p.kind == SIGNAL and not p.direction:
                w.append(
                    f"{self.id}: signal pin {p.role!r} has no direction - the planner"
                    " will assume the MCU drives it"
                )
        return w
