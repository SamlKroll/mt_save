#!/usr/bin/env python3
"""Raise a drone's flight numbers by editing its blueprint class defaults.

Where the numbers live
----------------------
Not in the ``Drones`` DataTable (275 bytes, class references only) and not in
``Vehicles*``.  They are the class defaults of the three drone blueprints::

    MotorTown/Content/Vehicles/Drones/Sparrow1/Sparrow1.uexp
    MotorTown/Content/Vehicles/Drones/Falcon1/Falcon1.uexp
    MotorTown/Content/Vehicles/Drones/Crane1/Crane1.uexp

Each value is stored as a little-endian **float64**.  The block sits after a
small ``05 00 00 00`` header and reads, in file order::

    UnlimitedA   UnlimitedB   FlightTimeMinutes   MaxDistance   MaxHeight
    [Speed]      UnlimitedC   UnlimitedD          [Sentinel]

* ``1e8`` / ``3.6e6`` are sentinels -- they are what the game treats as "no
  limit", which is why both the drone's reach and its clock are compared
  against them.
* ``UnlimitedA`` and ``UnlimitedB`` differ per drone (2/4 and 250/3000) but
  are *not* the shop numbers, so they are speed, not range.
* ``Sentinel`` is ``NaN`` on Falcon1 and Crane1 (a drone with no boundary)
  and absent on Sparrow1.

That is why the community mod breaks speed: the first two slots look like
limits, and editing them changes how fast the drone moves.

Usage
-----
    py -3 drone_patch.py --src build/drone_vanilla --out build/drones

    # what would change, without writing
    py -3 drone_patch.py --src build/drone_vanilla --dry-run

``--src`` must hold the three folders (``Sparrow1/Sparrow1.uexp`` ...).  The
result is a staging tree; pack it with ``build_pak.py --content-only``.
"""

from __future__ import annotations

import argparse
import os
import shutil
import struct
import sys

#: The first value of the block is always the 1e8 "unlimited" sentinel, which
#: is the safest anchor: it is a real float64, not an opcode that can repeat.
BLOCK_ANCHOR = struct.pack("<d", 1.0e8)

#: Drones and how many float64 values their block holds.
DRONES = ("Sparrow1", "Falcon1", "Crane1")

#: What the game uses for "no limit".
UNLIMITED = 1.0e8
SENTINEL_B = 3.6e6


class PatchError(RuntimeError):
    pass


def read_doubles(data: bytes, start: int, count: int) -> list[float]:
    return [struct.unpack_from("<d", data, start + 8 * index)[0]
            for index in range(count)]


def write_doubles(data: bytearray, start: int, values: list[float]) -> None:
    for index, value in enumerate(values):
        struct.pack_into("<d", data, start + 8 * index, value)


def locate_block(data: bytes) -> tuple[int, int]:
    """(offset of the first float64, how many float64 the block holds).

    The block always opens with the 1e8 sentinel and is followed by the 3.6e6
    sentinel, so that pair identifies it unambiguously.
    """
    first = -1
    position = data.find(BLOCK_ANCHOR)
    while position >= 0:
        following = position + 8
        if following + 8 <= len(data):
            second = struct.unpack_from("<d", data, following)[0]
            if second == SENTINEL_B:
                first = position
                break
        position = data.find(BLOCK_ANCHOR, position + 1)
    if first < 0:
        raise PatchError("no flight block found (expected 1e8 then 3.6e6)")
    values: list[float] = []
    scan = first
    while scan + 8 <= len(data):
        value = struct.unpack_from("<d", data, scan)[0]
        if value != value:          # NaN ends the block on two of the drones
            break
        if not (1e-6 <= abs(value) <= 1e9):
            break
        values.append(value)
        scan += 8
    if len(values) < 5:
        raise PatchError(f"only {len(values)} values found in the block")
    return first, len(values)


def patch_drone(path: str, *, minutes: float, distance: float,
                height: float, dry_run: bool
                ) -> tuple[list[float], list[float]]:
    """Return (before, after); writes the file unless ``dry_run``.

    Slots 0 and 1 are never touched.  They are the 1e8 / 3.6e6 sentinel pair
    that the game treats as "no limit"; the community ExtendedDroneLimits mod
    overwrites them with a small speed value, which is why drones stop flying
    properly with it installed.
    """
    data = bytearray(open(path, "rb").read())
    first, count = locate_block(data)
    before = read_doubles(data, first, count)
    after = list(before)

    after[2] = minutes * 60.0        # the field is seconds
    after[3] = distance
    after[4] = height

    # Every trailing value is a sentinel; forcing them high removes the
    # boundary checks that stop the drone at the old radius or clock.
    for index in range(5, count):
        value = after[index]
        if value == value and abs(value) < 1e5:
            after[index] = UNLIMITED

    if not dry_run:
        write_doubles(data, first, after)
        open(path, "wb").write(bytes(data))
    return before, after


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Patch the drone blueprints' flight numbers",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument("--src", required=True,
                        help="folder holding Sparrow1/, Falcon1/, Crane1/")
    parser.add_argument("--out", default=None,
                        help="write patched copies here (source is left alone)")
    parser.add_argument("--dry-run", action="store_true",
                        help="print the change, write nothing")
    parser.add_argument("--minutes", type=float, default=600.0,
                        help="flight time in minutes (default 600 = 10 h)")
    parser.add_argument("--distance", type=float, default=UNLIMITED,
                        help=f"max distance from HOME (default {UNLIMITED:g})")
    parser.add_argument("--height", type=float, default=10000.0,
                        help="max height (default 10000)")
    args = parser.parse_args(argv)

    if not os.path.isdir(args.src):
        print(f"error: {args.src} is not a folder", file=sys.stderr)
        return 2

    failures = 0
    for drone in DRONES:
        relative = os.path.join(drone, f"{drone}.uexp")
        source = os.path.join(args.src, relative)
        if not os.path.isfile(source):
            print(f"error: missing {source}", file=sys.stderr)
            failures += 1
            continue
        if args.out:
            destination = os.path.join(args.out, "MotorTown", "Content",
                                       "Vehicles", "Drones", relative)
            os.makedirs(os.path.dirname(destination), exist_ok=True)
            # The .uasset carries the name/import tables the .uexp refers to.
            # Shipping only the .uexp makes the game crash on load.
            asset = os.path.join(args.src, drone, f"{drone}.uasset")
            if not os.path.isfile(asset):
                print(f"error: missing {asset}", file=sys.stderr)
                failures += 1
                continue
            shutil.copyfile(asset, destination[:-5] + ".uasset")
            shutil.copyfile(source, destination)
            target = destination
        else:
            target = source
        try:
            before, after = patch_drone(
                target,
                minutes=args.minutes,
                distance=args.distance,
                height=args.height,
                dry_run=args.dry_run,
            )
        except PatchError as error:
            print(f"error: {drone}: {error}", file=sys.stderr)
            failures += 1
            continue

        print(f"\n=== {drone} ===")
        labels = ["[0] sentinel (never touched)",
                  "[1] sentinel (never touched)",
                  "[2] flight time, s",
                  "[3] max distance, m",
                  "[4] max height, m"]
        for index, label in enumerate(labels[:len(before)]):
            old, new = before[index], after[index]
            if index >= 2 and old != new:
                print(f"  * {label:28s} {old:g}  ->  {new:g}")
            else:
                print(f"    {label:28s} {old:g}")
        for index in range(5, len(before)):
            old, new = before[index], after[index]
            if old != new:
                print(f"  * [{index}] extra limit          {old:g}  ->  {new:g}")
        if not args.dry_run:
            print(f"   written: {target}")

    if args.dry_run:
        print("\ndry run: nothing written")
    elif args.out and not failures:
        print(f"\nstaging tree ready: {os.path.abspath(args.out)}")
        print(f"next: python3 build_pak.py {args.out} Z_DronesInfinite_P.pak --content-only")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
