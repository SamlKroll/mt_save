#!/usr/bin/env python3
"""Find which paks ship the drone tables, and pull them out for comparison.

The drone numbers (battery, range, ...) live in two DataTables:

    MotorTown/Content/DataAsset/Drones.uasset|.uexp
    MotorTown/Content/DataAsset/Items/Items_Drones.uasset|.uexp

Several mods can override the same table, and whichever pak sorts last wins.
This script walks every ``.pak`` in the game's Pak folder, reports the paks
that carry a drone table, and optionally extracts each copy side by side so
the values can be compared (vanilla vs. an existing "extended limits" mod is
the quickest way to learn where each number sits in the row).

Usage
-----
    # what carries drone tables?
    py -3 drone_probe.py

    # ...and pull every copy into build/drone_probe/<pak name>/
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

#: Path fragments that identify a drone table entry.
DRONE_MARKERS = (
    "DataAsset/Drones.",
    "DataAsset/Items/Items_Drones.",
)


def drone_entries(reader) -> list[str]:
    return [name for name in reader.files()
            if any(marker in name for marker in DRONE_MARKERS)]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Report (and optionally extract) the drone DataTables from every pak",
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
                with open(target, "wb") as handle:
                    handle.write(reader.get(entry))

    print(f"{len(names)} paks scanned, {len(carriers)} carry a drone table\n")
    for name, entries in carriers:
        print(f"{name}")
        for entry in entries:
            print(f"    {entry}")
    if args.extract and carriers:
        print(f"\nextracted every copy under {os.path.abspath(args.extract)}")
        print(f"next: send the folders to compare vanilla against the mod")
    if unreadable:
        print(f"\n{len(unreadable)} pak(s) could not be read:", file=sys.stderr)
        for name, why in unreadable:
            print(f"  {name}: {why}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
