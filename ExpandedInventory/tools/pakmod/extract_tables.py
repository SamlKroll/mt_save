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
    r"C:/Program Files/Steam/steamapps/common/Motor Town",
    r"D:/Steam/steamapps/common/Motor Town",
    r"E:/Steam/steamapps/common/Motor Town",
    r"C:/Games/Steam/steamapps/common/Motor Town",
)

#: Everything we would like to know about an install, in probe order.
GAME_MARKERS = (
    ("MotorTown/Content/Paks", "the game's pak folder"),
)


def _read_text(path: str) -> str:
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            return handle.read()
    except OSError:
        return ""


def steam_roots_from_registry() -> list[str]:
    """Steam's own install path, straight from the registry (Windows only)."""
    if os.name != "nt":
        return []
    try:
        import winreg
    except ImportError:  # pragma: no cover - non-Windows
        return []
    roots: list[str] = []
    keys = (
        (winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam", "SteamPath"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Valve\Steam", "InstallPath"),
    )
    for hive, key, value in keys:
        try:
            with winreg.OpenKey(hive, key) as handle:
                path, _type = winreg.QueryValueEx(handle, value)
        except OSError:
            continue
        if path:
            roots.append(str(path).replace("\\", "/"))
    return roots


def steam_libraries() -> list[str]:
    """Every 'steamapps/common' folder on this machine, best effort.

    Steam keeps the list of library folders in ``steamapps/libraryfolders.vdf``
    of its *own* install; games are often on a different drive, so reading the
    registry first matters, and the hard-coded guesses are the last resort.
    """
    roots = steam_roots_from_registry() + [
        r"C:/Program Files (x86)/Steam",
        r"C:/Program Files/Steam",
        r"D:/Steam",
        r"E:/Steam",
        r"C:/Steam",
        r"D:/Program Files (x86)/Steam",
    ]
    common: list[str] = []
    seen: set[str] = set()

    def add(path: str) -> None:
        key = os.path.normcase(os.path.normpath(path))
        if key not in seen and os.path.isdir(path):
            seen.add(key)
            common.append(path)

    for root in roots:
        add(os.path.join(root, "steamapps", "common"))
        vdf = os.path.join(root, "steamapps", "libraryfolders.vdf")
        text = _read_text(vdf)
        for line in text.splitlines():
            line = line.strip()
            if not line.startswith('"path"'):
                continue
            parts = [piece for piece in line.split('"') if piece not in ("", "path")]
            if not parts:
                continue
            library = parts[-1].replace("\\\\", "/")
            add(os.path.join(library, "steamapps", "common"))

    # Last resort: a shallow sweep of the usual drives for steamapps/common.
    if os.name == "nt":
        for letter in "CDEFGH":
            add(f"{letter}:/SteamLibrary/steamapps/common")
            add(f"{letter}:/Steam/steamapps/common")
            add(f"{letter}:/Games/Steam/steamapps/common")
    return common


def looks_like_game(path: str) -> bool:
    return os.path.isdir(os.path.join(path, "MotorTown", "Content", "Paks"))


def normalise_game_path(raw: str) -> str:
    """Accept the install folder, its parent, or .../Content/Paks."""
    path = raw.strip().strip('"').replace("\\", "/")
    if not path:
        return path
    if path.lower().endswith("/paks"):
        path = os.path.dirname(os.path.dirname(path))
    elif os.path.basename(path).lower() == "content":
        path = os.path.dirname(path)
    return path


def find_all_games() -> list[str]:
    """Every Motor Town install we can see, with a short reason per hit."""
    found: list[str] = []
    seen: set[str] = set()

    def consider(path: str) -> None:
        path = normalise_game_path(path)
        key = os.path.normcase(os.path.normpath(path))
        if key in seen:
            return
        if looks_like_game(path):
            seen.add(key)
            found.append(path)

    for base in steam_libraries():
        consider(os.path.join(base, "Motor Town"))
    for candidate in DEFAULT_GAMES:
        consider(candidate)
    return found


def find_game(explicit: str | None) -> str:
    if explicit:
        path = normalise_game_path(explicit)
        if not looks_like_game(path):
            raise SystemExit(
                f"error: {path} does not contain MotorTown\\Content\\Paks.\n"
                "       Point --game at the folder that Steam opens with "
                "'Browse local files' (it holds MotorTown, Engine, "
                "MotorTown-Win64-Shipping.exe)."
            )
        return path
    for path in find_all_games():
        return path
    raise SystemExit(
        "error: could not find a Motor Town install automatically.\n"
        "       Pass it yourself:  --game \"D:\\path\\to\\Motor Town\"\n"
        "       (Steam: right-click Motor Town > Manage > Browse local files;\n"
        "        the folder you land in contains MotorTown and Engine)"
    )


#: The game's own archives.  Anything else in Paks/ (or in ~mods/) is a mod:
#: it ships overrides, so its tables must never be mistaken for the vanilla
#: ones the patcher proves its offsets on.
VANILLA_PAKS = ("motortown-windows.pak", "motortown-windowsserver.pak")


def pak_files(paks_dir: str) -> list[str]:
    """The game's own paks first (biggest first), then every mod pak.

    Order matters: entries are deduplicated by path, so whichever pak is read
    first wins.  Vanilla must win, otherwise a mod's edited table becomes the
    "vanilla" copy the patcher works from.
    """
    names = [
        os.path.join(paks_dir, name)
        for name in os.listdir(paks_dir)
        if name.lower().endswith(".pak")
    ]
    vanilla = [path for path in names
               if os.path.basename(path).lower() in VANILLA_PAKS]
    mods = [path for path in names if path not in vanilla]
    vanilla.sort(key=lambda path: os.path.getsize(path), reverse=True)
    mods.sort()
    return vanilla + mods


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
    parser.add_argument("--list-all", action="store_true", dest="list_all",
                        help="list every entry in the paks (no path filter)")
    parser.add_argument("--only", action="append", default=None,
                        help="extra path filter, e.g. --only UtilityParts (repeatable)")
    args = parser.parse_args(argv)

    game = find_game(args.game)
    paks_dir = os.path.join(game, "MotorTown", "Content", "Paks")
    candidates = pak_files(paks_dir)
    if not candidates:
        print(f"error: no .pak files in {paks_dir}", file=sys.stderr)
        return 1

    prefixes = args.only or (("",) if args.list_all else WANTED)
    written = 0
    seen: set[str] = set()

    for pak in candidates:
        # Vanilla paks come first (see pak_files); mod paks are still read, so
        # tables that only exist in a mod (VehicleParts_MoreTuning, ...) are
        # extracted too, but they never displace a vanilla one.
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

    if args.list or args.list_all:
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
