#!/usr/bin/env python3
"""Pull the part DataTables out of an installed Motor Town, ready to patch.

The game ships its data tables inside ``MotorTown/Content/Paks/*.pak``.  This
script reads that pak (with the AES key the game itself ships, see below),
extracts the ``DataAsset`` tables the Utility Box mod touches, and writes them
as plain ``.uasset`` + ``.uexp`` pairs:

    MotorTown/Content/DataAsset/VehicleParts/*.uasset|.uexp

Point ``utility_box_patch.py --src`` at the resulting folder.

Usage
-----
    # Windows, default Steam library
    python3 extract_tables.py

    # explicit install and output
    python3 extract_tables.py --game "D:/Steam/steamapps/common/Motor Town" \
        --out build/vanilla

    # only look at what is inside, do not write anything
    python3 extract_tables.py --list

Notes
-----
* The pak is encrypted; the key is the one Unreal ships in this build and is
  also what the community tools (MTMapInjector, MTPak) use.  Override it with
  ``--aes-key`` if a game update rotates it.
* No Oodle decompression is needed for these tables: they are stored
  uncompressed inside the pak.  If a future build compresses them, repak will
  say so and you can fall back to FModel.
* Requires ``pip install repak`` (the same dependency as ``build_pak.py``).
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

#: The AES key Motor Town's pak is encrypted with (0.7.20 build; also the
#: default in qxZap/MTMapInjector's mt_paths.py).  Rotated by game updates.
DEFAULT_AES_KEY = "0xD9633F9140D5494AE4A469BDA384896BD1B9644D50D281E64ECFF4900B8E8E80"

#: Tables worth extracting for the Utility Box mod and for diagnostics: the
#: part tables (where NumSlots lives) and the vehicle table (which parts each
#: car accepts).
WANTED = (
    "MotorTown/Content/DataAsset/VehicleParts/",
    "MotorTown/Content/DataAsset/Vehicles/",
)

DEFAULT_GAMES = (
    r"C:/Program Files (x86)/Steam/steamapps/common/Motor Town",
    r"D:/Steam/steamapps/common/Motor Town",
    r"E:/Steam/steamapps/common/Motor Town",
    r"C:/Program Files/Steam/steamapps/common/Motor Town",
)


def steam_libraries() -> list[str]:
    """Every Steam library on this machine, from libraryfolders.vdf (best effort)."""
    candidates = [
        r"C:/Program Files (x86)/Steam",
        r"C:/Program Files/Steam",
        r"D:/Steam",
        r"E:/Steam",
    ]
    found: list[str] = []
    for root in candidates:
        vdf = os.path.join(root, "steamapps", "libraryfolders.vdf")
        if not os.path.isfile(vdf):
            if os.path.isdir(os.path.join(root, "steamapps", "common")):
                found.append(os.path.join(root, "steamapps", "common"))
            continue
        try:
            with open(vdf, encoding="utf-8", errors="replace") as handle:
                text = handle.read()
        except OSError:
            continue
        for line in text.splitlines():
            line = line.strip()
            if not line.startswith('"path"'):
                continue
            parts = [p for p in line.split('"') if p not in ("", "path")]
            if parts:
                found.append(os.path.join(parts[-1].replace("\\\\", "/"),
                                          "steamapps", "common"))
    return found


def find_game(explicit: str | None) -> str:
    if explicit:
        return explicit
    for base in steam_libraries():
        candidate = os.path.join(base, "Motor Town")
        if os.path.isdir(os.path.join(candidate, "MotorTown", "Content", "Paks")):
            return candidate
    for candidate in DEFAULT_GAMES:
        if os.path.isdir(os.path.join(candidate, "MotorTown", "Content", "Paks")):
            return candidate
    raise SystemExit(
        "error: could not find a Motor Town install; pass --game with the folder "
        "that contains MotorTown\\Content\\Paks (Steam: right-click the game > "
        "Manage > Browse local files)"
    )


def pak_files(paks_dir: str) -> list[str]:
    """The game's own paks, biggest first (the main one is ~3 GB)."""
    names = [
        os.path.join(paks_dir, name)
        for name in os.listdir(paks_dir)
        if name.lower().endswith(".pak")
    ]
    names.sort(key=lambda path: os.path.getsize(path), reverse=True)
    return names


def open_pak(path: str, key: str):
    builder = repak.PakBuilder()
    builder = builder.key(key)
    return builder.reader(path)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Extract Motor Town's part DataTables from the game pak",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument("--game", default=None, help="Motor Town install folder")
    parser.add_argument("--out", default="build/vanilla", help="output folder")
    parser.add_argument("--aes-key", default=DEFAULT_AES_KEY, help="pak AES key (hex)")
    parser.add_argument("--list", action="store_true", help="list matching entries only")
    parser.add_argument("--only", action="append", default=None,
                        help="extra path filter, e.g. --only UtilityParts (repeatable)")
    args = parser.parse_args(argv)

    game = find_game(args.game)
    paks_dir = os.path.join(game, "MotorTown", "Content", "Paks")
    candidates = pak_files(paks_dir)
    if not candidates:
        print(f"error: no .pak files in {paks_dir}", file=sys.stderr)
        return 1

    prefixes = args.only or WANTED
    written = 0
    seen: set[str] = set()

    for pak in candidates:
        # Mod paks in Paks/ and ~mods/ are not the game's data; the biggest pak
        # is the one that carries it, and looking at all of them is harmless
        # because entries are deduplicated by path.
        try:
            reader = open_pak(pak, args.aes_key)
        except Exception as error:  # wrong key, IoStore pak, unreadable file
            print(f"  {os.path.basename(pak)}: skipped ({error})")
            continue
        with reader:
            if reader.encrypted_index and not args.aes_key:
                print(f"  {os.path.basename(pak)}: encrypted and no key given")
                continue
            entries = [name for name in reader.files()
                       if any(name.startswith(prefix) for prefix in prefixes)]
            if not entries:
                continue
            print(f"{os.path.basename(pak)}: {len(entries)} matching entries")
            for name in entries:
                if name in seen:
                    continue
                seen.add(name)
                if args.list:
                    print(f"  {name}")
                    continue
                relative = name
                marker = "MotorTown/Content/"
                if marker in relative:
                    relative = relative.split(marker, 1)[1]
                target = os.path.join(args.out, relative)
                os.makedirs(os.path.dirname(target), exist_ok=True)
                with open(target, "wb") as handle:
                    handle.write(reader.get(name))
                written += 1

    if args.list:
        print(f"\n{len(seen)} entries listed, nothing written")
        return 0
    if not written:
        print("error: the game's data tables were not found in any pak.\n"
              "       If the install uses IoStore (.ucas/.utoc), extract the "
              "tables with FModel instead and pass that folder to the patcher.",
              file=sys.stderr)
        return 1

    print(f"\nwrote {written} files under {os.path.abspath(args.out)}")
    print(f"next: python3 utility_box_patch.py --src {os.path.abspath(args.out)} "
          f"--slots 20 --out UtilityBox20_P.pak --work build/patch")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
