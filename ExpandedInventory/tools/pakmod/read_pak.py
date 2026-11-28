#!/usr/bin/env python3
"""List or extract the contents of a UE pak (useful to verify a mod pak).

Usage:
    python3 read_pak.py MyMod_P.pak                 # list entries
    python3 read_pak.py MyMod_P.pak --extract out/  # unpack everything
    python3 read_pak.py MyMod_P.pak --get MotorTown/Content/UI/X.uasset -o X.uasset

Requires: pip install repak
"""

import argparse
import os
import sys

try:
    import repak
except ImportError:  # pragma: no cover - guidance only
    print("error: the 'repak' module is missing. Install it with:  pip install repak",
          file=sys.stderr)
    raise SystemExit(2)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("pak")
    parser.add_argument("--extract", metavar="DIR",
                        help="extract every entry under DIR")
    parser.add_argument("--get", metavar="ENTRY", help="extract a single entry")
    parser.add_argument("-o", "--output", help="destination file for --get")
    args = parser.parse_args()

    if not os.path.isfile(args.pak):
        print(f"error: {args.pak} not found", file=sys.stderr)
        return 2

    with repak.PakBuilder().reader(args.pak) as reader:
        names = reader.files()
        print(f"{args.pak}: {len(names)} entries, mount '{reader.mount_point}', "
              f"version {reader.version}")
        if args.get:
            if args.get not in names:
                print(f"error: '{args.get}' is not in the pak", file=sys.stderr)
                return 1
            destination = args.output or os.path.basename(args.get)
            os.makedirs(os.path.dirname(destination) or ".", exist_ok=True)
            reader.read_file(args.get, destination)
            print(f"extracted {args.get} -> {destination}")
            return 0
        if args.extract:
            for name in names:
                destination = os.path.join(args.extract, name.replace("\\", "/"))
                os.makedirs(os.path.dirname(destination), exist_ok=True)
                reader.read_file(name, destination)
                print(f"  {name}")
            print(f"extracted {len(names)} files into {args.extract}")
            return 0
        for name in names:
            print(name)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
