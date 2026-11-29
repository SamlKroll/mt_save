#!/usr/bin/env python3
"""Line up a drone blueprint's float64 block between two versions and compare.

Two copies of the same drone (vanilla vs a mod, or vanilla vs our patch) are
read slot by slot, so it is obvious which field a mod changed and by how
much.  This is what tells speed apart from range: the user-visible symptom
("too fast") plus the multiplier in the diff names the field.

Usage
-----
    py -3 drone_slots.py --base build/drone_probe/MotorTown-Windows.pak \
                            --other build/drone_probe/ExtendedDroneLimits_0.7.20_P.pak

    # one drone only
    py -3 drone_slots.py --base vanilla/Sparrow1 --other mod/Sparrow1 --drone Sparrow1

Read-only.
"""

from __future__ import annotations

import argparse
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from drone_patch import DRONES, SENTINEL_B, UNLIMITED, locate_block  # noqa: E402


def read_slots(path: str) -> list[float]:
    """Every float64 in the flight block, in file order."""
    return read_all(open(path, "rb").read())


def read_all(data: bytes) -> list[float]:
    try:
        first, count = locate_block(data)
    except Exception:
        return []
    return [struct.unpack_from("<d", data, first + 8 * index)[0]
            for index in range(count)]


def read_loose(data: bytes) -> list[float]:
    """Fallback: every aligned float64 after the 1e8 anchor, NaN included.

    Used when the two versions do not agree on where the block ends, which is
    exactly what happens when a mod appends fields.
    """
    anchor = struct.pack("<d", UNLIMITED)
    first = data.find(anchor)
    if first < 0:
        return []
    values: list[float] = []
    position = first
    while position + 8 <= len(data):
        value = struct.unpack_from("<d", data, position)[0]
        values.append(value)
        position += 8
        if len(values) > 40:
            break
    return values


def fmt(value: float) -> str:
    if value != value:
        return "NaN"
    return f"{value:g}"


def compare(name: str, base_path: str, other_path: str) -> int:
    base = open(base_path, "rb").read()
    other = open(other_path, "rb").read()
    base_slots = read_all(base)
    other_slots = read_all(other)
    if not base_slots or not other_slots:
        base_slots, other_slots = read_loose(base), read_loose(other)
    if not base_slots or not other_slots:
        print(f"\n=== {name}: no float64 block found ===")
        return 0

    print(f"\n=== {name} ===")
    print(f"  vanilla {len(base)} B / {len(base_slots)} slots"
          f"   |   other {len(other)} B / {len(other_slots)} slots")
    width = max(len(base_slots), len(other_slots))
    changed = 0
    for index in range(width):
        left = base_slots[index] if index < len(base_slots) else None
        right = other_slots[index] if index < len(other_slots) else None
        if left is None or right is None:
            print(f"   [{index}] {fmt(left) if left is not None else '-':>12s}"
                  f"  ->  {fmt(right) if right is not None else '-':>12s}   added/removed")
            changed += 1
            continue
        same = left == right or (left != left and right != right)
        ratio = ""
        if not same and left and right and left == left and right == right:
            ratio = f"   x{right / left:.3g}"
        mark = "  " if same else "* "
        print(f"   {mark}[{index}] {fmt(left):>12s}  ->  {fmt(right):>12s}{ratio}")
        if not same:
            changed += 1
    print(f"   {changed} of {width} slots differ")
    return changed


def resolve(folder: str, drone: str) -> str | None:
    for candidate in (os.path.join(folder, drone, f"{drone}.uexp"),
                      os.path.join(folder, f"{drone}.uexp")):
        if os.path.isfile(candidate):
            return candidate
    return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Compare a drone's float64 block between two versions",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument("--base", required=True, help="reference tree (vanilla)")
    parser.add_argument("--other", required=True, help="tree to compare against")
    parser.add_argument("--drone", default=None, help="only this drone")
    args = parser.parse_args(argv)

    names = [args.drone] if args.drone else list(DRONES)
    total = 0
    missing = []
    for drone in names:
        base_path = resolve(args.base, drone)
        other_path = resolve(args.other, drone)
        if not base_path or not other_path:
            missing.append(drone)
            continue
        total += compare(drone, base_path, other_path)

    if missing:
        print(f"\nnot found in both trees: {', '.join(missing)}", file=sys.stderr)
    print(f"\n{total} differing slot(s) across {len(names) - len(missing)} drone(s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
