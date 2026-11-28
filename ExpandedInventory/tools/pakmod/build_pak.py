#!/usr/bin/env python3
"""Pack a staging directory into a Motor Town mod PAK.

Motor Town (UE 5.5) loads patch paks dropped into
    <Game>/MotorTown/Content/Paks/
Any file named ``*_P.pak`` there wins over the base game assets.

Two layouts are supported, and both put the files at the same place in game:

* default -- mount ``../../../``, entries stored with their full
  ``MotorTown/Content/...`` paths;
* ``--content-only`` -- mount ``../../../MotorTown/Content/<subdir>/``, entries
  stored as bare file names. This is the layout the working Motor Town mod paks
  use (the community mod-making guide builds them by dragging a folder onto
  UnrealPak).

Usage:
    # 1. lay the files out like the game's Content/ tree
    #    staging/MotorTown/Content/DataAsset/Items.uasset
    # 2. pack them
    python3 build_pak.py staging MyMod_P.pak --content-only

Requires: pip install repak
"""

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


DEFAULT_MOUNT = "../../../"
CONTENT_PREFIX = "MotorTown/Content/"


def collect(staging_dir: str) -> list[tuple[str, str]]:
    """Returns [(relative_pak_path, absolute_path)] sorted by pak path."""
    entries: list[tuple[str, str]] = []
    for root, _dirs, files in os.walk(staging_dir):
        for name in files:
            absolute = os.path.join(root, name)
            relative = os.path.relpath(absolute, staging_dir).replace("\\", "/")
            entries.append((relative, absolute))
    entries.sort(key=lambda item: item[0])
    return entries


def split_mount(entries: list[tuple[str, str]], content_only: bool):
    """Splits entries into (mount_point, names_inside_pak).

    With --content-only the mount point becomes
    '../../../MotorTown/Content/<subdir>/' and the stored names are just the
    file names -- the layout every working Motor Town mod pak uses (UnrealPak
    "drag the mod folder" style).
    """
    if not content_only:
        return DEFAULT_MOUNT, [relative for relative, _ in entries]

    # Common *directory* of the entries: with a single file os.path.commonpath
    # would return the file itself, so take dirname and drop that name below.
    common = os.path.commonpath([os.path.dirname(relative) for relative, _ in entries])
    if not common:
        raise SystemExit("error: --content-only needs the files inside a directory")
    if os.path.commonpath([common, CONTENT_PREFIX]) != CONTENT_PREFIX.rstrip("/"):
        raise SystemExit(
            f"error: --content-only needs the staging to live under {CONTENT_PREFIX}; "
            f"got '{common}'")
    subdir = common[len(CONTENT_PREFIX):]
    mount = DEFAULT_MOUNT + CONTENT_PREFIX + (subdir + "/" if subdir else "")
    names = [os.path.relpath(relative, common).replace("\\", "/")
             for relative, _ in entries]
    return mount, names


def build(staging_dir: str, output_path: str, mount: str | None,
          version: str, content_only: bool) -> int:
    if not os.path.isdir(staging_dir):
        print(f"error: {staging_dir} is not a directory", file=sys.stderr)
        return 2
    entries = collect(staging_dir)
    if not entries:
        print("error: the staging directory is empty", file=sys.stderr)
        return 2
    if not output_path.lower().endswith("_p.pak"):
        print("warning: UE only auto-loads patch paks named '*_P.pak'",
              file=sys.stderr)

    if mount is None:
        mount_point, stored_names = split_mount(entries, content_only)
    else:
        mount_point, stored_names = mount, [relative for relative, _ in entries]

    pak_version = getattr(repak.Version, version)

    builder = repak.PakBuilder()
    with builder.writer(output_path, version=pak_version,
                        mount_point=mount_point) as writer:
        for stored, (_relative, absolute) in zip(stored_names, entries):
            with open(absolute, "rb") as handle:
                writer.write_file(stored, handle.read())
            print(f"  + {stored} ({os.path.getsize(absolute)} bytes)")

    print(f"\nwrote {output_path} ({os.path.getsize(output_path)} bytes)")
    print(f"      mount '{mount_point}', version {pak_version}")

    # Read the pak back: a typo in the layout is then caught here, not in game.
    with repak.PakBuilder().reader(output_path) as reader:
        names = reader.files()
        print(f"verify: {len(names)} entries readable, mount '{reader.mount_point}'")
        # repak reports paths with the leading '../../..' segments already
        # stripped, so compare on that normalised form.
        def normalise(path: str) -> str:
            while path.startswith("../"):
                path = path[3:]
            return path.lstrip("./")

        expected = [normalise(mount_point + name) for name in stored_names]
        available = {normalise(name) for name in names}
        missing = [name for name in expected if name not in available]
        if missing:
            print("error: entries missing after write: " + ", ".join(missing),
                  file=sys.stderr)
            return 1
        for name in expected:
            print(f"verify:   {name}")
    print("verify: all entries present")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("staging_dir", help="directory laid out like the game's Content/")
    parser.add_argument("output_pak", help="path to write, e.g. MyMod_P.pak")
    parser.add_argument("--mount", default=None,
                        help="override the mount point (default: ../../../ , or "
                             "auto when --content-only is used)")
    parser.add_argument("--version", default="V3",
                        help="pak version: V3 (matches the shipped MT mods) or V11 "
                             "(UE 5.5); default V3")
    parser.add_argument("--content-only", action="store_true",
                        help="mount '../../../MotorTown/Content/<subdir>/' and store "
                             "bare file names, like the official mod-making guide")
    args = parser.parse_args()
    return build(args.staging_dir, args.output_pak, args.mount,
                 args.version, args.content_only)


if __name__ == "__main__":
    raise SystemExit(main())
