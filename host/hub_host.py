"""hub_host.py - the host side of the hub.

The FPGA does the wiring; the host decides what the wiring should be and
drives the modules through it. This is the reference implementation of that
job, in Python, so the same logic can be checked without hardware and then
ported to the MCU firmware (or generated as C).

The command port is a two byte SPI frame:

    byte 1: {read_flag, addr[6:0]}
    byte 2: data          on a write, the value to store
                         on a read,  the value returned

Run the command port at 1 MHz or slower. It moves configuration, not data.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol

try:  # the toolchain lives one level up
    from tools.hubcfg import nets
except ImportError:  # pragma: no cover - direct execution
    import os
    import sys

    sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
    from tools.hubcfg import nets  # type: ignore

# register addresses (see rtl/hub_top.v)
REG_ID = 0x00
REG_VER = 0x01
REG_CTRL = 0x02
REG_STATUS = 0x03
REG_PWR_IDX = 0x04
REG_PWR_DAT = 0x05
REG_PWR_RD = 0x06
REG_EVENT = 0x07
REG_EVENT_CLR = 0x08
REG_RT_IDX = 0x09
REG_RT_SRC = 0x0A
REG_RT_FLAG = 0x0B
REG_ENG_FB = 0x0C
REG_SPI_CFG = 0x0D
REG_SPI_TX = 0x0E
REG_SPI_RX = 0x0F
REG_SPI_STAT = 0x10
REG_SPI_CMD = 0x11
REG_I2C_CFG = 0x12
REG_I2C_CMD = 0x13
REG_I2C_DATA = 0x14
REG_I2C_STAT = 0x15
REG_UART_CFG = 0x16
REG_UART_CFGH = 0x17
REG_UART_TX = 0x18
REG_UART_RX = 0x19
REG_UART_STAT = 0x1A
REG_UART_CMD = 0x1B
REG_RT_RD_IDX = 0x1C
REG_RT_RD_SRC = 0x1D
REG_RT_RD_FLAG = 0x1E
REG_SENSE = 0x1F
REG_SENSE_SEL = 0x20
REG_SENSE_SEL_W = 0x21

CTRL_ENABLE = 0x01
CTRL_COMMIT = 0x02

SPI_CMD_RX_POP = 0x01
SPI_CMD_START = 0x02

I2C_CMD_START = 0x01
I2C_CMD_STOP = 0x02
I2C_CMD_WRITE = 0x04
I2C_CMD_READ = 0x08
I2C_CMD_NACK = 0x10

STATUS_ROUTE_ACTIVE = 0x01
STATUS_SPI_BUSY = 0x02
STATUS_I2C_BUSY = 0x04
STATUS_UART_BUSY = 0x08
STATUS_UART_RX = 0x10


class SpiTransport(Protocol):
    """Anything that can shift bytes out and in, like spidev."""

    def transfer(self, data: list[int]) -> list[int]: ...


@dataclass
class SimTransport:
    """A software stand-in for the FPGA's register file.

    Enough of the command port to exercise the host driver without hardware:
    the route table, the status flags and the sticky event flags.
    """

    registers: dict[int, int] = None  # type: ignore[assignment]
    route: list[list[int]] = None  # type: ignore[assignment]
    i2c_present: set[int] = None  # type: ignore[assignment]   # addresses that answer
    sense_levels: dict[tuple[int, int], int] = None  # type: ignore[assignment]

    def __post_init__(self) -> None:
        if self.registers is None:
            self.registers = {}
        if self.route is None:
            self.route = [[0, 0] for _ in range(nets.DEST_COUNT)]
        if self.i2c_present is None:
            self.i2c_present = set()
        if self.sense_levels is None:
            self.sense_levels = {}

    def transfer(self, data: list[int]) -> list[int]:
        out: list[int] = []
        for byte in data:
            out.append(0x00)
        if len(data) >= 2:
            first, second = data[0], data[1]
            addr = first & 0x7F
            read = bool(first & 0x80)
            if read:
                out[1] = self._read(addr)
            else:
                self._write(addr, second & 0xFF)
        return out

    def _write(self, addr: int, value: int) -> None:
        if addr == REG_RT_IDX:
            self.registers[addr] = value
        elif addr == REG_RT_SRC:
            idx = self.registers.get(REG_RT_IDX, 0)
            self.route[idx][0] = value
        elif addr == REG_RT_FLAG:
            idx = self.registers.get(REG_RT_IDX, 0)
            self.route[idx][1] = value
        elif addr == REG_SENSE_SEL:
            self.registers[addr] = value
        elif addr == REG_I2C_DATA:
            self.registers[addr] = value
        elif addr == REG_I2C_CMD:
            if value & 0x01:            # start
                address = self.registers.get(REG_I2C_DATA, 0) >> 1
                # the bit that is set is the read/write bit; the 7 bit address
                # is what is left
                ack = address in self.i2c_present
                self.registers[REG_I2C_STAT] = 0x01 | (0x00 if ack else 0x02)
        elif addr == REG_RT_RD_IDX:
            self.registers[addr] = value
        elif addr == REG_PWR_IDX:
            self.registers[addr] = value
        else:
            self.registers[addr] = value

    def _read(self, addr: int) -> int:
        if addr == REG_ID:
            return 0x55
        if addr == REG_VER:
            return 0x01
        if addr == REG_CTRL:
            return self.registers.get(REG_CTRL, 0)
        if addr == REG_STATUS:
            return 0x01 if self.registers.get(REG_CTRL, 0) & CTRL_COMMIT else 0x00
        if addr == REG_SENSE:
            sel = self.registers.get(REG_SENSE_SEL, 0)
            slot = sel & 0x0F
            position = (sel >> 4) & 0x0F
            # an unmodelled position reads as floating
            return self.sense_levels.get((slot, position), 0)
        if addr == REG_SENSE_SEL:
            return self.registers.get(REG_SENSE_SEL, 0)
        if addr == REG_I2C_STAT:
            return self.registers.get(REG_I2C_STAT, 0)
        if addr == REG_RT_SRC:
            idx = self.registers.get(REG_RT_IDX, 0)
            return self.route[idx][0]
        if addr == REG_RT_FLAG:
            idx = self.registers.get(REG_RT_IDX, 0)
            return self.route[idx][1]
        if addr == REG_PWR_IDX:
            return self.registers.get(REG_PWR_IDX, 0)
        if addr == REG_PWR_DAT:
            return self.registers.get(REG_PWR_DAT, 0)
        if addr == REG_PWR_RD:
            return self.registers.get(REG_PWR_DAT, 0)
        if addr == REG_RT_RD_IDX:
            return self.registers.get(REG_RT_RD_IDX, 0)
        if addr == REG_RT_RD_SRC:
            idx = self.registers.get(REG_RT_RD_IDX, 0)
            return self.route[idx][0]
        if addr == REG_RT_RD_FLAG:
            idx = self.registers.get(REG_RT_RD_IDX, 0)
            return self.route[idx][1]
        return self.registers.get(addr, 0)


class Hub:
    """The host's view of the hub."""

    def __init__(self, transport: SpiTransport) -> None:
        self.t = transport

    # -- command port -------------------------------------------------
    def write(self, addr: int, value: int) -> None:
        self.t.transfer([addr & 0x7F, value & 0xFF])

    def read(self, addr: int) -> int:
        out = self.t.transfer([(addr & 0x7F) | 0x80, 0x00])
        return out[1] & 0x7F

    # -- high level ---------------------------------------------------
    def reset(self) -> None:
        self.write(REG_CTRL, 0x00)

    def apply_route(self, route_words: list[int]) -> None:
        """Push a compiled route table into the fabric and commit it."""
        for idx, word in enumerate(route_words):
            self.write(REG_RT_IDX, idx)
            self.write(REG_RT_SRC, word & 0x7F)
            self.write(REG_RT_FLAG, (word >> 7) & 0x07)
        self.write(REG_CTRL, CTRL_ENABLE | CTRL_COMMIT)

    def read_route(self) -> list[tuple[int, int]]:
        """Read the live table back out of the fabric."""
        out = []
        for idx in range(nets.DEST_COUNT):
            self.write(REG_RT_RD_IDX, idx)
            out.append((self.read(REG_RT_RD_SRC), self.read(REG_RT_RD_FLAG)))
        return out

    def set_rails(self, pwr_en: int, pwr_sel: int, slots: int = 10) -> None:
        """Program the switched rails. Bit n of pwr_en enables slot n,
        bit n of pwr_sel picks 5 V (1) instead of 3.3 V (0)."""
        for slot in range(slots):
            self.write(REG_PWR_IDX, slot)
            self.write(REG_PWR_DAT, (((pwr_sel >> slot) & 1) << 1) | ((pwr_en >> slot) & 1))

    def events(self) -> int:
        return self.read(REG_EVENT)

    def clear_events(self) -> None:
        self.write(REG_EVENT_CLR, 0xFF)

    # -- module traffic ----------------------------------------------
    def i2c_write(self, fb_pin: int, address: int, data: bytes) -> bool:
        """Write one byte to an I2C device and read back its acknowledge."""
        self.write(REG_ENG_FB, fb_pin)
        self.write(REG_I2C_CFG, 8)
        self.write(REG_I2C_DATA, (address << 1) & 0xFF)
        self.write(REG_I2C_CMD, I2C_CMD_START | I2C_CMD_WRITE)
        return self._i2c_wait()

    def i2c_read(self, fb_pin: int, address: int) -> int | None:
        self.write(REG_ENG_FB, fb_pin)
        self.write(REG_I2C_CFG, 8)
        self.write(REG_I2C_DATA, (address << 1) | 1)
        self.write(REG_I2C_CMD, I2C_CMD_START | I2C_CMD_READ)
        if not self._i2c_wait():
            return None
        value = self.read(REG_I2C_DATA)
        self.write(REG_I2C_CMD, I2C_CMD_STOP)
        return value

    def _i2c_wait(self, tries: int = 1000) -> bool:
        for _ in range(tries):
            stat = self.read(REG_I2C_STAT)
            if stat & 0x01:            # done
                return not (stat & 0x02)   # not a nack
        return False

    def i2c_scan(self, fb_pin: int, first: int = 0x08, last: int = 0x77) -> list[int]:
        """Find out what is on the I2C bus.

        The FPGA is the bus master, so the hub can ask the question itself:
        it drives each address in turn and watches for an acknowledge. What
        comes back is the list of devices and their addresses - which is how
        the user finds out what they plugged in, without reading a datasheet.
        """
        self.write(REG_ENG_FB, fb_pin)
        self.write(REG_I2C_CFG, 8)
        found: list[int] = []
        for address in range(first, last + 1):
            self.write(REG_I2C_DATA, address << 1)
            self.write(REG_I2C_CMD, I2C_CMD_START | I2C_CMD_WRITE)
            stat = self._i2c_wait()
            if stat:
                found.append(address)
        self.write(REG_I2C_CMD, I2C_CMD_STOP)
        return found

    def read_sense(self, slot: int, position: int) -> int:
        """What one position of one socket reads.

        The board muxes a socket's ten positions onto one line and the FPGA
        picks which one, so the hub can look at any pin of any socket - which
        is how it checks that the module's power and ground are where the plan
        says they are.
        """
        self.write(REG_SENSE_SEL, (slot & 0x0F) | ((position & 0x0F) << 4))
        for _ in range(8):
            self.read(REG_STATUS)      # let the mux and the synchroniser settle
        return self.read(REG_SENSE) & 1

    def verify_slot(self, dev, vcc_pos: int, gnd_pos: int) -> list[str]:
        """Check a module's power against the plan, and say what is wrong.

        vcc_pos and gnd_pos are the socket's own power and ground positions
        (zero based), which is where the module's power pins land. A position
        that reads nothing is a pin that is not connected; a power position
        that does not read the rail means the module's power and ground are
        the wrong way round - which on a fused, switched rail trips the fuse
        rather than the board.
        """
        problems: list[str] = []
        if not self.read_sense(dev.slot, vcc_pos):
            problems.append(
                f"{dev.device_id}: slot {dev.slot} position {vcc_pos + 1} reads"
                " nothing, but the plan says it is the power rail"
            )
        if self.read_sense(dev.slot, gnd_pos):
            problems.append(
                f"{dev.device_id}: slot {dev.slot} position {gnd_pos + 1} reads"
                " high, but the plan says it is ground"
            )
        return problems

    def spi_transfer(self, fb_pin: int, cs_slot: int, tx: int) -> int:
        """One full duplex SPI byte."""
        self.write(REG_ENG_FB, fb_pin)
        self.write(REG_SPI_CFG, 0x04)
        self.write(REG_SPI_TX, tx)
        self.write(REG_SPI_CMD, SPI_CMD_START)
        for _ in range(1000):
            if self.read(REG_SPI_STAT) & 0x01:
                break
        value = self.read(REG_SPI_RX)
        self.write(REG_SPI_CMD, SPI_CMD_RX_POP)
        return value

    def uart_send(self, fb_pin: int, value: int) -> None:
        self.write(REG_ENG_FB, fb_pin)
        self.write(REG_UART_CFG, 0x4E)      # 12 MHz / (4 * 9600)
        self.write(REG_UART_TX, value)
        self.write(REG_UART_CMD, 0x02)
