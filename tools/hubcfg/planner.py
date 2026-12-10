"""The planner: manifests in, wiring plan out.

Deterministic and paranoid. It will refuse to put a module's power pin on a
signal position, refuse two devices with the same I2C address, and refuse to
run out of MCU lines. It never guesses.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterable

from . import nets
from .board import Board, GND_KIND, SIGNAL_KIND, VCC_KIND
from .schema import BUS_ROLE_ALIAS, Device, GROUND, NC, POWER, SIGNAL

RAIL_3V3 = "3V3"
RAIL_5V = "5V"


@dataclass
class PinPlan:
    role: str
    kind: str                      # VCC | GND | SIG
    pos: int                       # physical position inside the slot
    net: str | None = None        # net name for signal pins
    src: int | None = None         # crossbar source id (this pin is driven)
    dest: int | None = None        # crossbar destination id (this pin drives)
    direction: str | None = None   # from the module's point of view
    note: str = ""


@dataclass
class DevicePlan:
    device_id: str
    name: str
    slot: int
    flavor: str
    pins: list[PinPlan] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    power_rail: str = RAIL_3V3
    interface: dict[str, Any] = field(default_factory=dict)
    mcu_in_lines: list[int] = field(default_factory=list)
    mcu_out_lines: list[int] = field(default_factory=list)
    engine_cfg: dict[str, Any] = field(default_factory=dict)
    power_connector: str = "none"   # or "stemma_qt"

    def to_dict(self) -> dict[str, Any]:
        return {
            "device_id": self.device_id,
            "name": self.name,
            "slot": self.slot,
            "flavor": self.flavor,
            "power_rail": self.power_rail,
            "interface": self.interface,
            "mcu_in_lines": self.mcu_in_lines,
            "mcu_out_lines": self.mcu_out_lines,
            "engine_cfg": self.engine_cfg,
            "power_connector": self.power_connector,
            "warnings": self.warnings,
            "pins": [
                {
                    "role": p.role,
                    "kind": p.kind,
                    "pos": p.pos,
                    "net": p.net,
                    "src": p.src,
                    "dest": p.dest,
                    "direction": p.direction,
                    "note": p.note,
                }
                for p in self.pins
            ],
        }


@dataclass
class Plan:
    board_id: str
    devices: list[DevicePlan] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors

    def slot_map(self) -> dict[int, str]:
        return {d.slot: d.device_id for d in self.devices}

    def to_dict(self) -> dict[str, Any]:
        return {
            "board": self.board_id,
            "devices": [d.to_dict() for d in self.devices],
            "errors": self.errors,
            "warnings": self.warnings,
        }


def _required_positions(dev: Device) -> tuple[int | None, int | None]:
    """Where the module wants VCC and GND to sit, counted from pin 1."""
    vcc = gnd = None
    for i, p in enumerate(dev.pins):
        if p.kind == POWER and vcc is None:
            vcc = i
        elif p.kind == GROUND and gnd is None:
            gnd = i
    return vcc, gnd


def _fits(dev: Device, slot_kinds: list[str]) -> bool:
    """Can this module sit in this slot without a jumper?

    Module pin N lands on slot pin N, so the power/ground/signal kinds have to
    line up exactly. That is the whole trick behind the flavored slots: pick
    the slot whose flavor matches the module's own pin order.
    """
    if len(dev.pins) > len(slot_kinds):
        return False
    for i, p in enumerate(dev.pins):
        if p.kind == NC:
            # an unconnected pin may sit on a signal position, but never on a
            # live rail: a regulator output landing on the slot's power would
            # be a short
            if slot_kinds[i] != SIGNAL_KIND:
                return False
            continue
        want = {POWER: VCC_KIND, GROUND: GND_KIND, SIGNAL: SIGNAL_KIND}[p.kind]
        if slot_kinds[i] != want:
            return False
    return True


def _rail_for(dev: Device) -> tuple[str | None, str | None]:
    """(rail, error) for this module's supply."""
    vin_max = dev.power.get("vin_max")
    if vin_max is None:
        if any(p.kind == POWER for p in dev.pins):
            return None, f"{dev.id}: power pin present but power.vin_max unknown - cannot pick a rail"
        return RAIL_3V3, None
    vin_max = float(vin_max)
    vin_nom = dev.power.get("vin_nom")
    if vin_max <= 3.6:
        return RAIL_3V3, None
    # a module that is happy at 3.3 V gets the 3.3 V rail even though it
    # would also tolerate 5 V - quieter, cooler, and no brownout surprises
    if vin_nom is not None and float(vin_nom) <= 3.6:
        return RAIL_3V3, None
    if vin_max <= 5.5:
        return RAIL_5V, None
    return None, f"{dev.id}: needs {vin_max} V - carrier only provides 3V3 and 5V"


def plan(devices: Iterable[Device], board: Board) -> Plan:
    """Allocate slots, pins, nets and MCU lines for a set of modules."""
    devs = list(devices)
    result = Plan(board_id=board.id)

    for d in devs:
        result.errors.extend(d.validate())
        result.warnings.extend(d.warnings())
    if result.errors:
        return result

    used_slots: dict[int, str] = {}
    free_out = list(range(board.mcu_out))
    free_in = list(range(board.mcu_in))
    i2c_owner: dict[str, str] = {}
    uart_owner: str | None = None

    for d in devs:
        # --- 1. does it fit anywhere? -------------------------------
        candidates = []
        for slot in board.slots:
            if slot.index in used_slots:
                continue
            if _fits(d, slot.kinds(board.pins_per_slot)):
                candidates.append(slot)
        if not candidates:
            vcc, gnd = _required_positions(d)
            want = []
            if vcc is not None:
                want.append(f"VCC at pin {vcc + 1}")
            if gnd is not None:
                want.append(f"GND at pin {gnd + 1}")
            if len(d.pins) > board.pins_per_slot:
                result.errors.append(
                    f"{d.id}: {len(d.pins)} pins - slot holds {board.pins_per_slot}"
                )
            else:
                order = ", ".join(p.role for p in d.pins)
                result.errors.append(
                    f"{d.id}: no free slot with {', '.join(want) or 'a matching flavor'}"
                    f" (module pin order: {order})"
                )
            continue

        # prefer the flavor that puts power first - fewer pins left dangling
        slot = min(candidates, key=lambda s: (s.vcc_pos != 0, s.index))
        used_slots[slot.index] = d.id

        rail, rail_err = _rail_for(d)
        if rail_err:
            result.errors.append(rail_err)
            continue

        dp = DevicePlan(
            device_id=d.id,
            name=d.name,
            slot=slot.index,
            flavor=slot.flavor,
            power_rail=rail or RAIL_3V3,
            power_connector=d.power_connector,
        )

        kinds = slot.kinds(board.pins_per_slot)
        sig_positions = slot.signal_positions(board.pins_per_slot)

        for i, p in enumerate(d.pins):
            kind = kinds[i]
            pp = PinPlan(role=p.role, kind=kind, pos=i, direction=p.direction)
            if p.kind == NC:
                pp.kind = "NC"
                pp.net = None
                pp.note = "not connected on the module"
            elif p.kind == POWER:
                pp.net = f"PWR_{rail}"
                pp.note = f"switched {rail} rail"
            elif p.kind == GROUND:
                pp.net = "GND"
            dp.pins.append(pp)

        # --- 2. nets for the signal pins ---------------------------
        # bus facts are per device, so they are settled once, not per pin
        i2c_addr = next((q.address for q in d.pins if q.bus == "i2c" and q.address), None)
        if i2c_addr:
            if i2c_addr in i2c_owner:
                result.errors.append(
                    f"{d.id}: I2C address {i2c_addr} already used by {i2c_owner[i2c_addr]}"
                )
            else:
                i2c_owner[i2c_addr] = d.id
            dp.interface = {
                "kind": "i2c",
                "address": i2c_addr,
                "max_khz": d.power.get("i2c_khz", 400),
            }

        sig_index = {pos: k for k, pos in enumerate(sig_positions)}
        for i, p in enumerate(d.pins):
            if p.kind != SIGNAL:
                continue
            pp = dp.pins[i]
            k = sig_index[i]
            role = p.role.upper()
            if p.bus:
                role = BUS_ROLE_ALIAS.get(p.bus, {}).get(role, role)
            direction = (p.direction or "").lower()

            if p.bus == "i2c":
                if role == "SDA":
                    pp.net = "I2C0_SDA"
                    pp.src = nets.SRC_I2C_SDA
                    pp.dest = nets.dest_slot(slot.index, k)
                elif role == "SCL":
                    pp.net = "I2C0_SCL"
                    pp.src = nets.SRC_I2C_SCL
                    pp.dest = nets.dest_slot(slot.index, k)

            elif p.bus == "spi":
                if role == "SCK":
                    pp.net = "SPI0_SCK"
                    pp.src = nets.SRC_SPI_SCK
                    pp.dest = nets.dest_slot(slot.index, k)
                elif role == "MOSI":
                    pp.net = "SPI0_MOSI"
                    pp.src = nets.SRC_SPI_MOSI
                    pp.dest = nets.dest_slot(slot.index, k)
                elif role == "CS":
                    pp.net = f"SPI0_CS{slot.index}"
                    pp.src = nets.src_spi_cs(slot.index)
                    pp.dest = nets.dest_slot(slot.index, k)
                elif role == "MISO":
                    pp.net = "SPI0_MISO"
                    pp.src = nets.src_slot_in(slot.index, k)
                    if not free_in:
                        result.errors.append(f"{d.id}: out of FPGA->MCU lines for MISO")
                    else:
                        line = free_in.pop(0)
                        pp.dest = nets.dest_mcu_in(line)
                        dp.mcu_in_lines.append(line)
                        dp.engine_cfg["miso_pin"] = nets.dest_slot(slot.index, k)
                dp.interface = {
                    "kind": "spi",
                    "cs": slot.index,
                    "mode": d.power.get("spi_mode", 0),
                }

            elif p.bus == "uart":
                if role == "TX":
                    # module transmits -> FPGA samples the pin, MCU reads the byte
                    pp.net = "UART0_RX"
                    pp.src = nets.src_slot_in(slot.index, k)
                    if not free_in:
                        result.errors.append(f"{d.id}: out of FPGA->MCU lines for UART TX")
                    else:
                        line = free_in.pop(0)
                        pp.dest = nets.dest_mcu_in(line)
                        dp.mcu_in_lines.append(line)
                        dp.engine_cfg["uart_rx_pin"] = nets.dest_slot(slot.index, k)
                elif role == "RX":
                    pp.net = "UART0_TX"
                    pp.src = nets.SRC_UART_TX
                    pp.dest = nets.dest_slot(slot.index, k)
                if uart_owner and uart_owner != d.id:
                    result.errors.append(
                        f"{d.id}: UART already claimed by {uart_owner} - carrier carries one UART"
                    )
                uart_owner = d.id
                dp.interface = {"kind": "uart", "baud": d.power.get("baud", 9600)}

            else:
                # plain digital line
                if direction == "out":
                    # module drives -> FPGA samples -> MCU reads
                    if not free_in:
                        result.errors.append(f"{d.id}: out of FPGA->MCU lines for {p.role}")
                    else:
                        line = free_in.pop(0)
                        pp.net = f"MCU_IN{line}"
                        pp.src = nets.src_slot_in(slot.index, k)
                        pp.dest = nets.dest_mcu_in(line)
                        dp.mcu_in_lines.append(line)
                else:
                    # MCU drives -> module reads
                    if not free_out:
                        result.errors.append(f"{d.id}: out of MCU->FPGA lines for {p.role}")
                    else:
                        line = free_out.pop(0)
                        pp.net = f"MCU_OUT{line}"
                        pp.src = nets.src_mcu_out(line)
                        pp.dest = nets.dest_slot(slot.index, k)
                        dp.mcu_out_lines.append(line)
                    if not direction:
                        dp.warnings.append(
                            f"{d.id}: pin {p.role} has no direction - assumed MCU drives it"
                        )

        result.devices.append(dp)

    return result
