#!/usr/bin/env python3
"""Raise a drone's range and flight time without breaking how it flies.

What is actually in the file
----------------------------
Each drone blueprint carries one array of float64 right in its bytecode.
Vanilla reads, in file order::

    Sparrow1 [ 50000,   300,    2,  250, 5000]
    Falcon1  [     4,  3000,  800,  200,   45]
    Crane1   [200000,  1200, 2000,  600,  150]

Cross-checking against the drone shop's published specs pins two of them: the
first value is the range from HOME **in centimetres** (50000 = 500 m,
200000 = 2000 m) and the second is the flight time **in seconds** (300 = 5 min,
1200 = 20 min).

Where the community mod went wrong
----------------------------------
``ExtendedDroneLimits`` writes ``1e8`` into the range slot.  The drone's
movement maths scales off that number, so the drone ends up with an absurd
top speed, turn rate and take-off speed -- the numbers the user sees as
"broken speed".  It also appended extra entries to the array, which shifts the
bytecode after it.

This patcher therefore:

* matches the vanilla array **byte for byte** and rewrites values in place --
  the file length never changes, so nothing downstream shifts;
* uses a large but sane range (50 km) instead of a sentinel like 1e8;
* leaves the movement-related slots exactly as the game shipped them.

Usage
-----
    py -3 drone_patch.py --src build/drone_vanilla --dry-run
    py -3 drone_patch.py --src build/drone_vanilla --out build/drones
    py -3 build_pak.py build/drones Z_DronesUnlimited_P.pak --content-only
"""

from __future__ import annotations

import argparse
import os
import shutil
import struct
import sys

#: Vanilla signatures, in file order.  These are the exact values the 0.7.20
#: game ships; finding them byte for byte is what makes the patch safe.
VANILLA = {
    "Sparrow1": [50000.0, 300.0, 2.0, 250.0, 5000.0],
    "Falcon1": [4.0, 3000.0, 800.0, 200.0, 45.0],
    "Crane1": [200000.0, 1200.0, 2000.0, 600.0, 150.0],
}

#: Slots that mean the same thing on the two drones whose spec is published.
#: Everything else is left alone: those are the values that decide how the
#: drone handles, and the whole point is not to touch them.
SLOT_RANGE = 0
SLOT_TIME = 1

#: 50 km, 10 hours, 100 m.  Large enough to feel unlimited, small enough that
#: the movement maths stays in a sane range -- 1e8 is what broke the mod.
NEW_RANGE_CM = 5_000_000.0
NEW_TIME_S = 36_000.0

#: Drones whose range slot is the first entry.  Falcon1 is excluded: its array
#: does not start with a range value, so changing slot 0 there would be a guess.
RANGE_DRONES = ("Sparrow1", "Crane1")


class PatchError(RuntimeError):
    pass


def signature(values: list[float]) -> bytes:
    return b"".join(struct.pack("<d", value) for value in values)


def locate(data: bytes, drone: str) -> int:
    """Offset of the drone's vanilla array; refuses anything ambiguous."""
    needle = signature(VANILLA[drone])
    first = data.find(needle)
    if first < 0:
        raise PatchError(f"{drone}: vanilla array not found -- wrong game "
                         f"version or an already-modded file")
    if data.find(needle, first + 1) >= 0:
        raise PatchError(f"{drone}: vanilla array appears more than once")
    return first


def target_values(drone: str) -> list[float]:
    values = list(VANILLA[drone])
    values[SLOT_TIME] = NEW_TIME_S
    if drone in RANGE_DRONES:
        values[SLOT_RANGE] = NEW_RANGE_CM
    return values


def patch_drone(path: str, drone: str, dry_run: bool
                ) -> tuple[list[float], list[float]]:
    data = bytearray(open(path, "rb").read())
    offset = locate(bytes(data), drone)
    count = len(VANILLA[drone])
    before = [struct.unpack_from("<d", data, offset + 8 * index)[0]
              for index in range(count)]
    after = target_values(drone)
    print(f"\n=== {drone} ===  array at {offset} ({count} values)")
    for index, (old, new) in enumerate(zip(before, after)):
        note = ""
        if index == SLOT_RANGE:
            note = f"  range {old / 100:g} m -> {new / 100:g} m"
        elif index == SLOT_TIME:
            note = f"  time {old / 60:g} min -> {new / 60:g} min"
        else:
            note = "  (handling, left untouched)"
        mark = "*" if old != new else " "
        print(f" {mark} [{index}] {old:>12g} -> {new:>12g}{note}")
    if not dry_run:
        for index, value in enumerate(after):
            struct.pack_into("<d", data, offset + 8 * index, value)
        open(path, "wb").write(bytes(data))
        print(f"   written: {path}")
    return before, after


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Raise drone range and flight time, leave handling alone",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument("--src", required=True,
                        help="folder holding Sparrow1/, Falcon1/, Crane1/")
    parser.add_argument("--out", default=None,
                        help="write patched copies here (source is left alone)")
    parser.add_argument("--dry-run", action="store_true",
                        help="print the change, write nothing")
    args = parser.parse_args(argv)

    if not os.path.isdir(args.src):
        print(f"error: {args.src} is not a folder", file=sys.stderr)
        return 2

    failures = 0
    for drone in VANILLA:
        relative = os.path.join(drone, f"{drone}.uexp")
        source = os.path.join(args.src, relative)
        if not os.path.isfile(source):
            print(f"error: missing {source}", file=sys.stderr)
            failures += 1
            continue

        if args.out:
            target = os.path.join(args.out, "MotorTown", "Content", "Vehicles",
                                  "Drones", relative)
            os.makedirs(os.path.dirname(target), exist_ok=True)
            # Both halves are required: the .uasset holds the name table the
            # .uexp indexes into.  Shipping only the .uexp crashes the game.
            asset = os.path.join(args.src, drone, f"{drone}.uasset")
            if not os.path.isfile(asset):
                print(f"error: missing {asset}", file=sys.stderr)
                failures += 1
                continue
            shutil.copyfile(asset, os.path.join(os.path.dirname(target),
                                                f"{drone}.uasset"))
            shutil.copyfile(source, target)
        else:
            target = source

        try:
            patch_drone(target, drone, args.dry_run)
        except PatchError as error:
            print(f"error: {error}", file=sys.stderr)
            failures += 1

    if args.dry_run:
        print("\ndry run: nothing written")
    elif args.out and not failures:
        print(f"\nstaging tree ready: {os.path.abspath(args.out)}")
        print(f"next: python3 build_pak.py {args.out} "
              f"Z_DronesUnlimited_P.pak --content-only")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
