#!/usr/bin/env python3
"""Pull every drone-related file out of every installed pak, side by side.

The drone numbers are not in the ``Drones`` DataTable (that one holds only
class references) -- they live in the drone blueprints' class defaults:

    MotorTown/Content/Vehicles/Drones/Sparrow1/Sparrow1.uasset|.uexp
    MotorTown/Content/Vehicles/Drones/Falcon1/Falcon1.uasset|.uexp
    MotorTown/Content/Vehicles/Drones/Crane1/Crane1.uasset|.uexp

A mod that "extends drone limits" overrides those same files, so extracting
every copy and diffing them is the quickest way to learn where battery,
range and speed sit inside the row.  Everything is written under one folder
per source pak, so vanilla and a mod never overwrite each other.

Usage
-----
    # report which paks carry drone files
    py -3 drone_probe.py

    # extract every copy into build/drone_probe/<pak name>/
    py -3 drone_probe.py --extract

    # explicit install folder
    py -3 drone_probe.py --game "D:/Steam/steamapps/common/Motor Town"

Requires: pip install repak
"""

from __future__ import annotations

import argparse
import os
import sys

try:
    import repak
except ImportError:  # pragma: no cover - guidance only
    print("error: the 'repak' module is missing.\n"
          "       Windows:  py -3 -m pip install repak\n"
          "       Linux/macOS:  python3 -m pip install repak", file=sys.stderr)
    raise SystemExit(2)

from extract_tables import DEFAULT_AES_KEY, find_game

#: Path fragments that identify a drone file.  The two DataTables are listed
#: for completeness (the item table carries price and weight, the drone table
#: only class references), the blueprint folder carries the flight numbers.
DRONE_MARKERS = (
    "DataAsset/Drones.",
    "DataAsset/Items/Items_Drones.",
    "Vehicles/Drones/",
)

#: Written inside every .uexp of a blueprint; used to tell a class default
#: object apart from a plain asset in the report.
CLASS_HINT = ".uexp"


def drone_entries(reader) -> list[str]:
    """Every drone-related entry inside an open pak reader."""
    return [name for name in reader.files()
            if any(marker in name for marker in DRONE_MARKERS)]


def is_class_file(name: str) -> bool:
    """True for the blueprint class files (what the numbers live in)."""
    return "/Vehicles/Drones/" in name


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Report (and optionally extract) every drone file in every pak",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument("--game", default=None, help="Motor Town install folder")
    parser.add_argument("--aes-key", default=DEFAULT_AES_KEY, help="pak AES key (hex)")
    parser.add_argument("--extract", metavar="DIR", nargs="?", const="build/drone_probe",
                        help="extract every copy under DIR "
                             "(default: build/drone_probe)")
    args = parser.parse_args(argv)

    game = find_game(args.game)
    paks_dir = os.path.join(game, "MotorTown", "Content", "Paks")
    names = sorted(name for name in os.listdir(paks_dir) if name.lower().endswith(".pak"))
    if not names:
        print(f"error: no .pak files in {paks_dir}", file=sys.stderr)
        return 1

    carriers: list[tuple[str, list[str]]] = []
    unreadable: list[tuple[str, str]] = []

    for name in names:
        path = os.path.join(paks_dir, name)
        try:
            reader = repak.PakBuilder().key(args.aes_key).reader(path)
        except Exception as error:  # IoStore pak, wrong key, corrupt file
            unreadable.append((name, str(error)))
            continue
        with reader:
            try:
                entries = drone_entries(reader)
            except Exception as error:
                unreadable.append((name, str(error)))
                continue
            if not entries:
                continue
            carriers.append((name, entries))
            if not args.extract:
                continue
            folder = os.path.join(args.extract, name)
            for entry in entries:
                relative = entry.split("MotorTown/Content/", 1)[-1]
                target = os.path.join(folder, relative)
                os.makedirs(os.path.dirname(target), exist_ok=True)
                try:
                    payload = reader.get(entry)
                except Exception as error:  # one unreadable entry must not stop the run
                    print(f"  {name}: {entry}: {error}", file=sys.stderr)
                    continue
                with open(target, "wb") as handle:
                    handle.write(payload)

    print(f"{len(names)} paks scanned, {len(carriers)} carry drone files\n")
    for name, entries in carriers:
        classes = sum(1 for entry in entries if is_class_file(entry))
        kind = []
        if classes:
            kind.append(f"{classes} blueprint file(s)")
        tables = len(entries) - classes
        if tables:
            kind.append(f"{tables} table file(s)")
        print(f"{name}  ({', '.join(kind)})")
        for entry in entries:
            print(f"    {entry}")

    if args.extract and carriers:
        print(f"\nextracted every copy under {os.path.abspath(args.extract)}")
        print("next:  py -3 drones_inspect.py build/drone_probe")
    if unreadable:
        print(f"\n{len(unreadable)} pak(s) could not be read:", file=sys.stderr)
        for name, why in unreadable:
            print(f"  {name}: {why}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
