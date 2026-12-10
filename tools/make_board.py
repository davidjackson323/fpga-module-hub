"""Generate boards/hub_v1.json: the slot table plus a provisional FPGA pin map.

The pin map here is a PLACEHOLDER. Replace it with the real package pin
numbers for your FPGA before the first tapeout - hubcfg verify --lpf checks
the board file against a nextpnr constraint file for exactly that reason.
"""

from __future__ import annotations

import json
from pathlib import Path

from hubcfg import nets
from hubcfg.board import FLAVORS, PINS_PER_SLOT

# Ten slots spread over the pin orders that actually turn up, weighted
# toward the common ones: a lot of modules are "VCC, GND, signals".
FLAVOR_ORDER = [
    "pwr_first",
    "pwr_first",
    "pwr_first",
    "gnd_first",
    "gnd_first",
    "pwr_at2",
    "pwr_at3",
    "pwr_at4",
    "pwr_last",
    "pwr_split",
    "pwr_split",
]


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    assert len(FLAVOR_ORDER) == nets.SLOTS, (
        f"{len(FLAVOR_ORDER)} flavors for {nets.SLOTS} slots - they have to match"
    )
    out = root / "boards" / "hub_v1.json"

    # keep any real pin assignments that have already been worked out; this
    # script only fills in the ones that are missing
    pins: dict[str, str] = {}
    if out.exists():
        try:
            pins = dict(json.loads(out.read_text(encoding="utf-8")).get("fpga_pins", {}))
        except (ValueError, OSError):
            pins = {}

    slots = []
    n = 2
    for i, flavor in enumerate(FLAVOR_ORDER):
        slots.append(
            {
                "index": i,
                "flavor": flavor,
                "ref": "J" + str(i + 1) + "F",
                "ref_m": "J" + str(i + 1) + "M",
                "ref_q": "J" + str(i + 1) + "Q",
                "label": flavor,
            }
        )
        kinds = ["SIG"] * PINS_PER_SLOT
        kinds[FLAVORS[flavor][0]] = "VCC"
        kinds[FLAVORS[flavor][1]] = "GND"
        for pos, kind in enumerate(kinds):
            if kind != "SIG":
                continue
            key = "S" + str(i) + "_P" + str(pos)
            if key not in pins:
                pins[key] = "P" + str(n)
            n += 1

    board = {
        "id": "hub_v1",
        "revision": "A",
        "pins_per_slot": PINS_PER_SLOT,
        "mcu_out": 16,
        "mcu_in": 16,
        "cs_lines": 8,
        "fpga_part": "LFE5UM5G-85F-8BG256C",
        "slots": slots,
        "fpga_pins": pins,
        "notes": (
            "fpga_pins are provisional placeholders - replace with the real "
            "ECP5 CABGA256 package pins before layout. Verify with "
            "'hubcfg verify --lpf <file.lpf>'."
        ),
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(board, indent=2) + chr(10), encoding="utf-8")
    print("wrote " + str(out) + " (" + str(len(slots)) + " slots, " + str(len(pins)) + " fpga pins)")


if __name__ == "__main__":
    main()
