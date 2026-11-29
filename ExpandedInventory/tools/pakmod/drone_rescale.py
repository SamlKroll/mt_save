#!/usr/bin/env python3
"""Rescale the "unlimited" sentinels in a known-working drone pak.

Why this exists
---------------
The community mod ``ExtendedDroneLimits`` ships drone blueprints whose arrays
carry four sentinels::

    [MaxDistance] [FlightTimeSeconds] ... [MaxHeight] [ReturnDistance]

It writes ``1e8`` into the three distance-like slots (1000 km) and ``3.6e6``
into the flight time (1000 hours).  Everything the user wanted works --
battery, reach, landing anywhere -- but the drone's movement, turn and
take-off speeds go absurd, because those magnitudes feed the movement maths.

Rather than rebuild the bytes from scratch (which is what produced a pak that
did nothing), this script starts from the mod's own files, whose structure the
game is known to accept, and rewrites only the numbers.  Every value stays an
8-byte float64 in the same position, so the file length never changes and
nothing downstream shifts.

Usage
-----
    py -3 drone_rescale.py --src build/mod_drones --out build/drones

    # what would change, without writing
    py -3 drone_rescale.py --src build/mod_drones --dry-run

    # tune the magnitudes (defaults: 50 km reach, 50 km height, 1000 h)
    py -3 drone_rescale.py --src build/mod_drones --out build/drones \\
        --distance-km 50 --height-km 10 --minutes 600

Note
----
The drone's *speed* is not one of these numbers.  An earlier version of this
script guessed a ``float32`` at offset 147 -- that turned out to be the ASCII
text ``TYPE`` inside the string ``BPTYPE_Normal``, so the guess corrupted the
bytecode instead of changing anything.  It is gone; do not reintroduce it.
"""

from __future__ import annotations

import argparse
import os
import shutil
import struct
import sys

#: The sentinel the mod uses for "no limit", in centimetres.
SENTINEL_DISTANCE = 1.0e8
#: The sentinel the mod uses for flight time, in seconds (= 1000 hours).
SENTINEL_TIME = 3.6e6

#: Drones the mod ships.
DRONES = ("Sparrow1", "Falcon1", "Crane1")


class RescaleError(RuntimeError):
    pass


def find_pairs(data: bytes) -> list[int]:
    """Offsets of every distance sentinel, in file order."""
    needle = struct.pack("<d", SENTINEL_DISTANCE)
    found: list[int] = []
    position = data.find(needle)
    while position >= 0:
        found.append(position)
        position = data.find(needle, position + 1)
    return found


def rescale(data: bytearray, distance: float, minutes: float,
            dry_run: bool) -> list[tuple[int, float, float]]:
    """(offset, before, after) for every value changed."""
    changes: list[tuple[int, float, float]] = []

    for offset in find_pairs(bytes(data)):
        before = struct.unpack_from("<d", data, offset)[0]
        changes.append((offset, before, distance))
        if not dry_run:
            struct.pack_into("<d", data, offset, distance)

    needle = struct.pack("<d", SENTINEL_TIME)
    position = data.find(needle)
    while position >= 0:
        before = struct.unpack_from("<d", data, position)[0]
        after = minutes * 60.0
        changes.append((position, before, after))
        if not dry_run:
            struct.pack_into("<d", data, position, after)
        position = data.find(needle, position + 1)

    return changes


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Rewrite a drone mod's sentinels to sane magnitudes",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument("--src", required=True,
                        help="folder with Sparrow1/, Falcon1/, Crane1/ from the mod")
    parser.add_argument("--out", default=None,
                        help="write the result here (source is left alone)")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--distance-km", type=float, default=50.0,
                        help="reach and return distance in km (default 50)")
    parser.add_argument("--height-km", type=float, default=None,
                        help="ceiling in km; defaults to --distance-km")
    parser.add_argument("--minutes", type=float, default=600.0,
                        help="flight time in minutes (default 600 = 10 h)")

    args = parser.parse_args(argv)

    if not os.path.isdir(args.src):
        print(f"error: {args.src} is not a folder", file=sys.stderr)
        return 2

    distance = args.distance_km * 100_000.0      # km -> centimetres
    height = (args.height_km if args.height_km is not None
              else args.distance_km) * 100_000.0

    failures = 0
    for drone in DRONES:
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

        data = bytearray(open(target, "rb").read())
        original_len = len(data)
        try:
            changes = rescale(data, distance, args.minutes, args.dry_run)
        except RescaleError as error:
            print(f"error: {drone}: {error}", file=sys.stderr)
            failures += 1
            continue

        print(f"\n=== {drone} ===")
        if not changes:
            print("   no sentinels found")
        for offset, before, after in changes:
            if before == SENTINEL_TIME:
                note = f"  time {before / 3600:g} h -> {after / 3600:g} h"
            else:
                note = (f"  distance {before / 100_000:g} km"
                        f" -> {after / 100_000:g} km")
            print(f"   @{offset:4d}  {before:>12g} -> {after:>12g}{note}")

        if not args.dry_run:
            if len(data) != original_len:
                print(f"error: {drone}: length changed, refusing", file=sys.stderr)
                failures += 1
                continue
            open(target, "wb").write(bytes(data))
            print(f"   written: {target}  ({len(data)} B, unchanged)")

    if args.dry_run:
        print("\ndry run: nothing written")
    elif args.out and not failures:
        print(f"\nstaging tree ready: {os.path.abspath(args.out)}")
        print(f"next: python3 build_pak.py {args.out} "
              f"Z_DronesUnlimited_P.pak --content-only")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
