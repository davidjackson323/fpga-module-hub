"""hubcfg command line.

    hubcfg devices                     list the manifest library
    hubcfg plan     --board B --dev D [--dev D]
    hubcfg compile  --board B --dev D --out DIR
    hubcfg silkscreen --board B [--dev D] --out FILE.svg
    hubcfg verify   --board B --dev D
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import nets
from .board import Board
from .cemit import emit_c_header
from .matrix import expander_words, matrix_plan, matrix_report
from .compiler import compile_plan, write_json, write_route_hex, write_sim_config
from .emit import legend_text, netlist, silkscreen_svg
from .planner import plan as make_plan
from .shim import plan_shim, shim_netlist, shim_svg
from .schema import Device

ROOT = Path(__file__).resolve().parents[2]
DEVICES_DIR = ROOT / "devices"
BOARDS_DIR = ROOT / "boards"


def load_manifests(names: list[str], extra: list[str]) -> list[Device]:
    devs: list[Device] = []
    for n in names:
        p = DEVICES_DIR / f"{n}.json"
        if not p.exists():
            raise SystemExit(f"no such device manifest: {p}")
        devs.append(Device.from_dict(json.loads(p.read_text(encoding="utf-8"))))
    for f in extra:
        p = Path(f)
        data = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(data, list):
            devs.extend(Device.from_dict(d) for d in data)
        else:
            devs.append(Device.from_dict(data))
    return devs


def load_board(path: str) -> Board:
    p = Path(path)
    if not p.exists():
        p = BOARDS_DIR / path
    if not p.exists():
        raise SystemExit(f"no such board: {path}")
    return Board.load(p)


def cmd_devices(args: argparse.Namespace) -> int:
    files = sorted(DEVICES_DIR.glob("*.json"))
    if not files:
        print("no device manifests found")
        return 0
    for f in files:
        d = json.loads(f.read_text(encoding="utf-8"))
        order = ", ".join(p["role"] for p in d.get("pins", []))
        print(f"{d.get('id', f.stem):<28} {order}")
    return 0


def cmd_plan(args: argparse.Namespace) -> int:
    board = load_board(args.board)
    devs = load_manifests(args.dev, args.manifest)
    result = make_plan(devs, board)
    print(json.dumps(result.to_dict(), indent=2))
    return 0 if result.ok else 1


def cmd_compile(args: argparse.Namespace) -> int:
    board = load_board(args.board)
    devs = load_manifests(args.dev, args.manifest)
    result = make_plan(devs, board)
    if not result.ok:
        print("plan failed:", file=sys.stderr)
        for e in result.errors:
            print(f"  ERROR {e}", file=sys.stderr)
        return 1
    compiled = compile_plan(result, board)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    write_route_hex(compiled, out / "route.hex")
    write_json(result.to_dict(), out / "plan.json")
    write_json(compiled.host_tree, out / "host_tree.json")
    write_json(compiled.to_dict(), out / "compiled.json")
    (out / "netlist.txt").write_text(netlist(compiled, board), encoding="utf-8")
    (out / "legend.txt").write_text(legend_text(compiled, board), encoding="utf-8")
    (out / "silkscreen.svg").write_text(silkscreen_svg(compiled, board), encoding="utf-8")
    write_sim_config(compiled, out / "sim_cfg.vh")
    emit_c_header(compiled, out / "host_tree.h")
    (out.parent / "rtl" / "hub_nets.vh").write_text(nets.emit_verilog_header(), encoding="utf-8")
    print(f"wrote {out}/route.hex, plan.json, host_tree.json, host_tree.h, "
          "silkscreen.svg, netlist.txt")
    return 0


def cmd_silkscreen(args: argparse.Namespace) -> int:
    board = load_board(args.board)
    compiled = None
    if args.dev:
        devs = load_manifests(args.dev, args.manifest)
        result = make_plan(devs, board)
        if not result.ok:
            print("plan failed:", file=sys.stderr)
            for e in result.errors:
                print(f"  ERROR {e}", file=sys.stderr)
            return 1
        compiled = compile_plan(result, board)
    Path(args.out).write_text(silkscreen_svg(compiled, board), encoding="utf-8")
    print(f"wrote {args.out}")
    return 0


def lpf_pins(path: str) -> set[str]:
    """The package pins a nextpnr constraint file allows."""
    import re

    pins: set[str] = set()
    text = Path(path).read_text(encoding="utf-8")
    for m in re.finditer(r'LOCATE\s+COMP\s+"([^"]+)"\s+SITE\s+"([^"]+)"', text):
        pins.add(m.group(2))
    return pins


SLOT_OPTIONS = {
    # slots: (shifter per slot, rail switch per slot, polyfuse per slot, notes)
    6: (1, 2, 1, "the smallest board that still fits the common modules"),
    8: (1, 2, 1, "room for the OLED and the radio as well"),
    9: (1, 2, 1, "every library module fits at once"),
    11: (1, 2, 1, "the current carrier: six library modules plus headroom"),
}


def cmd_shim(args: argparse.Namespace) -> int:
    """Plan the passive adapter that lets a module fit a slot."""
    from .shim import plan_shim, shim_netlist, shim_svg

    devs = load_manifests(args.dev, args.manifest)
    if not devs:
        print("no device given", file=sys.stderr)
        return 1
    device = devs[0]
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    for flavor in (args.flavor.split(",") if args.flavor else ["pwr_first"]):
        try:
            shim = plan_shim(device, flavor)
        except ValueError as exc:
            print(f"  {flavor}: {exc}", file=sys.stderr)
            continue
        stem = out / f"shim_{device.id}_{flavor}"
        stem.with_suffix(".net").write_text(shim_netlist(shim), encoding="utf-8")
        stem.with_suffix(".svg").write_text(shim_svg(shim), encoding="utf-8")
        write_json(shim.to_dict(), stem.with_suffix(".json"))
        print(f"  {flavor}: wrote {stem}.net / .svg / .json")
    return 0


def cmd_matrix(args: argparse.Namespace) -> int:
    """What each socket's crosspoints have to do."""
    board = load_board(args.board)
    devs = load_manifests(args.dev, args.manifest)
    result = make_plan(devs, board)
    if not result.ok:
        print("plan failed:", file=sys.stderr)
        for e in result.errors:
            print(f"  ERROR {e}", file=sys.stderr)
        return 1
    sockets = matrix_plan(result)
    words = expander_words(sockets, len(board.slots))
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    write_json(
        {"sockets": [s.to_dict() for s in sockets], "expander_words": words},
        out / "matrix_plan.json",
    )
    (out / "matrix_plan.txt").write_text(matrix_report(sockets, words), encoding="utf-8")
    print(f"wrote {out}/matrix_plan.json and matrix_plan.txt")
    return 0


def cmd_slots(args: argparse.Namespace) -> int:
    """What each slot count costs in parts and board area."""
    print("slots  shifters  switches  fuses  board mm  fpga io  notes")
    for n in sorted(SLOT_OPTIONS):
        shifters, switches, fuses, note = SLOT_OPTIONS[n]
        width = 160.0 if n <= 8 else 180.0
        height = 90.0 if n <= 8 else 110.0
        io = n * 8 + 32 + 2 * n + 10
        print(
            f"{n:>5}  {shifters * n:>8}  {switches * n:>7}  {fuses * n:>5}  "
            f"{width:.0f} x {height:.0f}  {io:>7}  {note}"
        )
    print()
    print("per slot: one level shifter (TXS0108E), one switch per switched rail,")
    print("one polyfuse per rail; the 3.3 V rail can be shared and fused per slot")
    print("instead of switched, which halves the switch count.")
    print()
    print("the I/O figure is the FPGA pins used: 8 per slot, 16 each way to the")
    print("host, 2 for the rails, and the command port and clock.")
    return 0


def cmd_verify(args: argparse.Namespace) -> int:
    board = load_board(args.board)
    devs = load_manifests(args.dev, args.manifest)
    result = make_plan(devs, board)
    for w in result.warnings:
        print(f"  WARN  {w}")
    for e in result.errors:
        print(f"  ERROR {e}")

    failed = not result.ok
    if args.lpf:
        allowed = lpf_pins(args.lpf)
        used = set(board.fpga_pins.values())
        missing = sorted(used - allowed)
        if missing:
            failed = True
            print(f"  ERROR fpga pins not in {args.lpf}: {missing}")
        else:
            print(f"  ok    all {len(used)} fpga pins are in {args.lpf}")
    elif board.fpga_pins and "placeholder" in board.notes.lower():
        print("  WARN  the fpga pin map is still a placeholder - check it against the "
              "datasheet or run 'hubcfg verify --lpf <file.lpf>'")

    if result.ok and not failed:
        print(f"plan ok: {len(result.devices)} module(s) placed")
        return 0
    return 1


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="hubcfg", description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)

    def add_devs(sp):
        sp.add_argument("--dev", action="append", default=[], help="device manifest id")
        sp.add_argument("--manifest", action="append", default=[], help="path to a manifest json")

    sp = sub.add_parser("devices", help="list device manifests")
    sp.set_defaults(func=cmd_devices)

    sp = sub.add_parser("plan", help="plan the wiring")
    sp.add_argument("--board", default="hub_v1.json")
    add_devs(sp)
    sp.set_defaults(func=cmd_plan)

    sp = sub.add_parser("compile", help="compile plan into FPGA + host artifacts")
    sp.add_argument("--board", default="hub_v1.json")
    sp.add_argument("--out", default="artifacts")
    add_devs(sp)
    sp.set_defaults(func=cmd_compile)

    sp = sub.add_parser("silkscreen", help="render the carrier silkscreen")
    sp.add_argument("--board", default="hub_v1.json")
    sp.add_argument("--out", default="artifacts/silkscreen.svg")
    add_devs(sp)
    sp.set_defaults(func=cmd_silkscreen)

    sp = sub.add_parser("shim", help="plan the passive adapter for a module")
    sp.add_argument("--dev", action="append", default=[], help="device manifest id")
    sp.add_argument("--manifest", action="append", default=[], help="path to a manifest json")
    sp.add_argument("--flavor", default="pwr_first", help="slot flavor(s), comma separated")
    sp.add_argument("--out", default="artifacts")
    sp.set_defaults(func=cmd_shim)

    sp = sub.add_parser("matrix", help="what each socket's crosspoints do")
    sp.add_argument("--board", default="hub_v1.json")
    sp.add_argument("--out", default="artifacts")
    add_devs(sp)
    sp.set_defaults(func=cmd_matrix)

    sp = sub.add_parser("slots", help="what each slot count costs")
    sp.set_defaults(func=cmd_slots)

    sp = sub.add_parser("verify", help="validate manifests, allocation and pin map")
    sp.add_argument("--board", default="hub_v1.json")
    sp.add_argument("--lpf", default="", help="a nextpnr .lpf to check the fpga pin map against")
    add_devs(sp)
    sp.set_defaults(func=cmd_verify)

    args = p.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
