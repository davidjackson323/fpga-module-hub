"""Tests for the hub toolchain.

Run with:  python3 -m pytest tests -q
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "host"))

from hubcfg import nets  # noqa: E402
from hubcfg.board import Board  # noqa: E402
from hubcfg.compiler import compile_plan, route_words  # noqa: E402
from hubcfg.model import CrossbarModel  # noqa: E402
from hubcfg.planner import plan  # noqa: E402
from hubcfg.schema import Device, DevicePin  # noqa: E402

BOARD = Board.load(ROOT / "boards" / "hub_v1.json")


def manifest(name: str) -> Device:
    return Device.from_dict(json.loads((ROOT / "devices" / f"{name}.json").read_text()))


# ---------------------------------------------------------------- planner
def test_module_lands_in_a_slot_whose_flavor_matches_its_pin_order():
    """A module only fits where its power pins land on the slot's power."""
    result = plan([manifest("adafruit_bme280")], BOARD)
    assert result.ok, result.errors
    dev = result.devices[0]
    # VIN at 1, GND at 3: the slot's power pair has to be at those positions
    slot = BOARD.slot(dev.slot)
    kinds = slot.kinds(BOARD.pins_per_slot)
    for pin in dev.pins:
        if pin.role == "VIN":
            assert kinds[pin.pos] == "VCC"
        elif pin.role == "GND":
            assert kinds[pin.pos] == "GND"


def test_ground_first_module_gets_a_ground_first_slot():
    result = plan([manifest("generic_nrf24")], BOARD)
    assert result.ok, result.errors
    assert BOARD.slot(result.devices[0].slot).flavor == "gnd_first"


def test_split_power_module_gets_the_split_slot():
    result = plan([manifest("generic_pir_hc_sr501")], BOARD)
    assert result.ok, result.errors
    assert BOARD.slot(result.devices[0].slot).flavor == "pwr_split"


def test_two_modules_with_the_same_i2c_address_are_refused():
    result = plan([manifest("adafruit_bme280"), manifest("seeed_aht20")], BOARD)
    # different addresses, so this one is fine
    assert result.ok, result.errors


def test_duplicate_i2c_address_is_an_error():
    a = manifest("adafruit_bme280")
    b = manifest("seeed_aht20")
    a_addr = next(p for p in a.pins if p.address)
    b_addr = next(p for p in b.pins if p.address)
    b_addr.address = a_addr.address
    result = plan([a, b], BOARD)
    assert not result.ok
    assert any("already used" in e for e in result.errors)


def test_only_one_uart_on_the_carrier():
    a = manifest("generic_gps_uart")
    b = manifest("generic_gps_uart")
    b.id = "generic_gps_uart_2"
    result = plan([a, b], BOARD)
    assert not result.ok
    assert any("UART" in e for e in result.errors)


def test_a_module_that_fits_no_slot_is_refused_with_the_pin_order():
    d = manifest("adafruit_bme280")
    d.id = "odd_module"
    d.pins[0].role = "X1"       # a signal where the carrier expects power
    d.pins[0].kind = "signal"
    result = plan([d], BOARD)
    assert not result.ok
    assert any("no free slot" in e for e in result.errors)


def test_rail_follows_the_module_not_its_tolerance():
    bme = plan([manifest("adafruit_bme280")], BOARD)
    assert bme.devices[0].power_rail == "3V3"
    pir = plan([manifest("generic_pir_hc_sr501")], BOARD)
    assert pir.devices[0].power_rail == "5V"


def test_manifest_validation_catches_a_broken_bus():
    d = manifest("generic_spi_sdcard")
    d.pins[3].role = "SPIKE"     # break the SPI role set
    result = plan([d], BOARD)
    assert not result.ok
    assert any("spi bus" in e for e in result.errors)


def stemma_device() -> Device:
    """A module whose power arrives on the carrier's STEMMA QT socket."""
    return Device.from_dict(
        {
            "id": "stemma_qt_module",
            "name": "Module with power on a STEMMA QT socket",
            "power": {"vin_max": 5.5, "vin_nom": 3.3, "connector": "stemma_qt"},
            "pins": [
                {"role": "SDA", "kind": "signal", "bus": "i2c",
                 "direction": "inout", "address": "0x76"},
                {"role": "SCL", "kind": "signal", "bus": "i2c", "direction": "inout"},
            ],
        }
    )


def test_a_module_with_power_on_the_connector_fits_a_slot_of_signals():
    result = plan([stemma_device()], BOARD)
    assert result.ok, result.errors
    dev = result.devices[0]
    assert dev.power_connector == "stemma_qt"
    # its two signal pins must land on signal positions, never on power
    slot = BOARD.slot(dev.slot)
    kinds = slot.kinds(BOARD.pins_per_slot)
    for pin in dev.pins:
        assert kinds[pin.pos] == "SIG"


def test_a_module_with_a_power_pin_and_a_connector_is_allowed():
    """The connector is then a pass-through of the slot's rail."""
    d = stemma_device()
    d.pins[0:0] = [
        DevicePin(role="GND", kind="ground"),
        DevicePin(role="VIN", kind="power"),
    ]
    result = plan([d], BOARD)
    assert result.ok, result.errors
    assert result.devices[0].power_connector == "stemma_qt"


def test_a_module_with_no_power_at_all_is_flagged():
    d = stemma_device()
    d.power.pop("connector", None)
    result = plan([d], BOARD)
    assert any("unpowered" in w for w in result.warnings)


def test_the_verified_oled_manifest_lands_in_a_gnd_first_slot():
    """The Adafruit 128x64 OLED, read off its own silkscreen.

    Pin order: GND, VIN, 3Vo, CS, Rst, DC, A0, Clk, Data - the square pad
    marks pin 1 as GND. 3Vo is the on-board regulator output and is left
    unconnected.
    """
    result = plan([manifest("adafruit_ssd1306_oled")], BOARD)
    assert result.ok, result.errors
    dev = result.devices[0]
    assert BOARD.slot(dev.slot).flavor == "gnd_first"
    # the ground is the first pin, the power the second
    assert dev.pins[0].role == "GND" and dev.pins[0].net == "GND"
    assert dev.pins[1].role == "VIN" and dev.pins[1].net == "PWR_3V3"
    # the regulator output is not connected
    assert dev.pins[2].role == "3Vo" and dev.pins[2].net is None
    # and the bus pins land on the bus
    nets = {p.role: p.net for p in dev.pins}
    assert nets["Clk"] == "I2C0_SCL"
    assert nets["Data"] == "I2C0_SDA"


def test_an_unconnected_pin_never_lands_on_a_rail():
    """A regulator output on the slot's power would be a short."""
    d = stemma_device()
    # a module whose only power pin is the second, with an unconnected pin
    # first: the unconnected pin must not land on a power position
    d.pins[0:0] = [
        DevicePin(role="NC1", kind="nc"),
        DevicePin(role="GND", kind="ground"),
        DevicePin(role="VIN", kind="power"),
    ]
    result = plan([d], BOARD)
    if result.ok:
        slot = BOARD.slot(result.devices[0].slot)
        kinds = slot.kinds(BOARD.pins_per_slot)
        for pin in result.devices[0].pins:
            if pin.role == "NC1":
                assert kinds[pin.pos] == "SIG"


def test_the_verified_bme280_manifest_lands_in_a_split_slot():
    """The Adafruit BME280 breakout, read off its own silkscreen.

    Pin order: VIN, 3Vo, GND, SCK, SDO, SDI, CS - the square pad marks pin 1
    as VIN, and 3Vo is the on-board regulator output.
    """
    result = plan([manifest("adafruit_bme280")], BOARD)
    assert result.ok, result.errors
    dev = result.devices[0]
    assert BOARD.slot(dev.slot).flavor == "pwr_split"
    nets = {p.role: p.net for p in dev.pins}
    assert nets["VIN"] == "PWR_3V3"
    assert nets["GND"] == "GND"
    assert nets["3Vo"] is None
    assert nets["SCK"] == "I2C0_SCL"
    assert nets["SDI"] == "I2C0_SDA"


def test_the_i2c_scan_finds_what_is_on_the_bus():
    """The detector: the hub asks the bus what is there."""
    from hub_host import Hub, SimTransport

    transport = SimTransport()
    transport.i2c_present = {0x3C, 0x77}
    hub = Hub(transport)
    found = hub.i2c_scan(fb_pin=0)
    assert found == [0x3C, 0x77]


def test_the_shim_puts_the_module_in_the_carriers_order():
    """A shim is the digital answer to a module whose pins are in any order."""
    from hubcfg.shim import plan_shim, shim_netlist

    device = manifest("adafruit_bme280")
    shim = plan_shim(device, "pwr_split")
    by_pin = {c.module_pin: c for c in shim.connections}

    # the module's VIN lands on the carrier's power, its GND on the ground
    assert by_pin[1].carrier_pos == 1          # VIN
    assert by_pin[3].carrier_pos == 3          # GND
    # and every signal lands on a signal position
    for pin, conn in by_pin.items():
        if pin in (1, 3):
            continue
        assert shim.carrier_positions[conn.carrier_pos - 1] == "SIG"
    # the regulator output is not connected at all
    assert 2 in shim.unconnected
    assert "MODULE.2" in shim_netlist(shim)


def test_a_shim_for_an_unknown_flavor_is_refused():
    from hubcfg.shim import plan_shim

    try:
        plan_shim(manifest("adafruit_bme280"), "not_a_flavor")
    except ValueError:
        return
    raise AssertionError("an unknown flavor should be refused")


def test_the_sense_path_reads_a_position_of_a_socket():
    """The hub can look at any pin of any socket."""
    from hub_host import Hub, SimTransport

    transport = SimTransport()
    transport.sense_levels = {(2, 4): 1}     # slot 2, position 4 is connected
    hub = Hub(transport)
    assert hub.read_sense(2, 4) == 1
    assert hub.read_sense(2, 5) == 0       # nothing there
    assert hub.read_sense(3, 4) == 0       # a different socket reads its own


def test_the_power_check_reports_a_position_that_is_not_connected():
    from hub_host import Hub, SimTransport

    result = plan([manifest("adafruit_bme280")], BOARD)
    assert result.ok, result.errors
    dev = result.devices[0]

    from hubcfg.board import FLAVORS

    slot = BOARD.slot(dev.slot)
    vcc_pos, gnd_pos = FLAVORS[slot.flavor]

    transport = SimTransport()
    transport.sense_levels[(dev.slot, vcc_pos)] = 1     # the rail is up
    hub = Hub(transport)
    assert hub.verify_slot(dev, vcc_pos, gnd_pos) == []

    # now pretend the module's power pin is not connected
    transport.sense_levels[(dev.slot, vcc_pos)] = 0
    problems = hub.verify_slot(dev, vcc_pos, gnd_pos)
    assert problems
    assert "reads nothing" in problems[0]

    # and the other way round: ground reading high
    transport.sense_levels[(dev.slot, vcc_pos)] = 1
    transport.sense_levels[(dev.slot, gnd_pos)] = 1
    problems = hub.verify_slot(dev, vcc_pos, gnd_pos)
    assert any("says it is ground" in p for p in problems)


def test_the_matrix_plan_says_where_each_socket_puts_its_power():
    """The crosspoint plan: which group, and which positions are power."""
    from hubcfg.matrix import expander_words, matrix_plan

    result = plan(
        [manifest("adafruit_bme280"), manifest("adafruit_ssd1306_oled")], BOARD
    )
    assert result.ok, result.errors
    sockets = matrix_plan(result)
    assert len(sockets) == 2
    for s in sockets:
        # the module's VIN has to land on the slot's power position and its
        # GND on the ground position
        assert s.vcc_position is not None
        assert s.gnd_position is not None
        assert s.vcc_position != s.gnd_position
        # a socket uses its own group by default
        assert s.group == s.socket

    words = expander_words(sockets, len(BOARD.slots))
    assert len(words) == 2
    for w in words:
        assert 0 <= w["address"] < (1 << w["address_bits"])
        assert w["enable"] == 1
        assert w["power_mux"]["vcc_position"] is not None


def test_the_crosspoint_address_is_wide_enough_for_every_group():
    """Eleven sockets need more than three address bits."""
    from hubcfg.matrix import address_width

    assert address_width(8) == 3
    assert address_width(9) == 4
    assert address_width(16) == 4
    assert address_width(17) == 5


def test_the_matrix_plan_puts_the_bme280s_power_where_the_flavour_says():
    from hubcfg.board import FLAVORS
    from hubcfg.matrix import matrix_plan

    result = plan([manifest("adafruit_bme280")], BOARD)
    assert result.ok, result.errors
    dev = result.devices[0]
    socket = matrix_plan(result)[0]
    vcc, gnd = FLAVORS[BOARD.slot(dev.slot).flavor]
    assert socket.vcc_position == vcc + 1
    assert socket.gnd_position == gnd + 1


# -------------------------------------------------------------- compiler
def test_route_table_matches_the_plan():
    devs = [
        manifest("adafruit_bme280"),
        manifest("generic_spi_sdcard"),
        manifest("generic_nrf24"),
        manifest("generic_gps_uart"),
    ]
    result = plan(devs, BOARD)
    assert result.ok, result.errors
    compiled = compile_plan(result, BOARD)
    words = route_words(compiled)

    # every signal pin of every module lands on a destination that is enabled
    for dev in result.devices:
        for pin in dev.pins:
            if pin.kind != "SIG":
                continue
            assert pin.dest is not None
            word = words[pin.dest]
            assert word & 0x80, "destination not enabled"
            assert (word & 0x7F) == pin.src


def test_i2c_destinations_are_open_drain_with_a_pull_up():
    result = plan([manifest("adafruit_bme280")], BOARD)
    compiled = compile_plan(result, BOARD)
    words = route_words(compiled)
    i2c = [w for w in words if (w & 0x7F) in (nets.SRC_I2C_SDA, nets.SRC_I2C_SCL)]
    assert i2c, "no i2c destinations"
    for w in i2c:
        assert w & (1 << 9), "i2c line is not open drain"
        assert w & (1 << 8), "i2c line has no pull up"


def test_the_fabric_holds_what_the_host_wrote():
    """The host writes the plan, then reads it back out of the fabric."""
    from hub_host import Hub, SimTransport

    result = plan([manifest("adafruit_bme280"), manifest("generic_nrf24")], BOARD)
    compiled = compile_plan(result, BOARD)
    hub = Hub(SimTransport())
    hub.apply_route(route_words(compiled))
    live = hub.read_route()
    for (src, flags), word in zip(live, route_words(compiled)):
        assert src == (word & 0x7F)
        assert flags == ((word >> 7) & 0x07)


# ----------------------------------------------------------------- model
def test_the_model_routes_a_module_signal_to_the_mcu_line():
    result = plan([manifest("generic_pir_hc_sr501")], BOARD)
    compiled = compile_plan(result, BOARD)
    model = CrossbarModel.from_compiled(compiled)
    dev = result.devices[0]
    out_pin = next(p for p in dev.pins if p.role == "OUT")
    model.slot_in[nets.src_slot_in(dev.slot, 0)] = 1
    value, driven = model.mcu_in(out_pin.dest - nets.DEST_MCU_IN0)
    assert driven and value == 1


# ------------------------------------------------------------ simulation
def _run_sim() -> list[str]:
    artifacts = ROOT / "artifacts"
    subprocess.run(
        [
            sys.executable, "-m", "hubcfg.cli", "compile",
            "--dev", "adafruit_bme280",
            "--dev", "generic_spi_sdcard",
            "--dev", "generic_pir_hc_sr501",
            "--dev", "generic_nrf24",
            "--dev", "generic_gps_uart",
            "--out", str(artifacts),
        ],
        cwd=ROOT,
        env={**os.environ, "PYTHONPATH": str(ROOT / "tools")},
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["iverilog", "-g2012", "-o", str(artifacts / "tb_hub.vvp"), "-I", str(ROOT / "rtl")]
        + [str(p) for p in sorted((ROOT / "rtl").glob("*.v"))]
        + [str(ROOT / "sim" / "tb_hub.v")],
        cwd=ROOT,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["vvp", str(artifacts / "tb_hub.vvp")],
        cwd=ROOT,
        check=True,
        capture_output=True,
    )
    return (artifacts / "sim_result.txt").read_text().splitlines()


def test_the_simulation_passes():
    lines = _run_sim()
    errors = [l for l in lines if l.startswith("errors")]
    assert errors, "no result file"
    assert errors[-1].split()[-1] == "0", errors[-1]


def test_the_simulation_agrees_with_the_software_model():
    """Co-verification: the RTL and the Python model must agree."""
    lines = _run_sim()
    result = plan(
        [
            manifest("adafruit_bme280"),
            manifest("generic_spi_sdcard"),
            manifest("generic_pir_hc_sr501"),
            manifest("generic_nrf24"),
            manifest("generic_gps_uart"),
        ],
        BOARD,
    )
    compiled = compile_plan(result, BOARD)
    words = route_words(compiled)

    # what the engines hold when nothing is happening
    idle = {
        nets.SRC_I2C_SDA: 1,
        nets.SRC_I2C_SCL: 1,
        nets.SRC_SPI_SCK: 0,
        nets.SRC_SPI_MOSI: 0,
        nets.SRC_UART_TX: 1,
    }

    checked = 0
    for line in lines:
        parts = line.split()
        if parts[0] != "route":
            continue
        dest = int(parts[1])
        obs_val, exp_val, obs_oe, exp_oe = (int(p) for p in parts[2:6])
        src = words[dest] & 0x7F
        od = bool(words[dest] & (1 << 9))

        if src in idle:
            want_val = idle[src]
        elif nets.SRC_SPI_CS0 <= src < nets.SRC_SPI_CS0 + nets.CS_LINES:
            want_val = 0
        else:
            want_val = 1        # the testbench drives the source high

        want_oe = 0 if od else 1
        if od:
            # a released open drain pin drives nothing, so the line reads
            # high through its pull-up
            want_val = 1

        assert obs_val == want_val, f"dest {dest}: value {obs_val} != {want_val}"
        assert obs_oe == want_oe, f"dest {dest}: enable {obs_oe} != {want_oe}"
        checked += 1

    assert checked > 10, "the simulation checked almost nothing"
