#!/usr/bin/env python3
"""Parse a .usmap (Unreal Engine mappings file) and dump its name table.

The name table of a usmap lists every class, struct, enum and property name in
the build it was dumped from. That is enough to find which property holds a
value (e.g. inventory capacity) without touching any asset.

Usage:
    python3 usmap_names.py Mappings.usmap                 # summary
    python3 usmap_names.py Mappings.usmap --grep slot     # search names
"""
import argparse
import struct
import sys

MAGIC = 0x30C4


class Reader:
    def __init__(self, data):
        self.d = data
        self.p = 0

    def u8(self):
        v = self.d[self.p]
        self.p += 1
        return v

    def u16(self):
        v = struct.unpack_from('<H', self.d, self.p)[0]
        self.p += 2
        return v

    def u32(self):
        v = struct.unpack_from('<I', self.d, self.p)[0]
        self.p += 4
        return v

    def i32(self):
        v = struct.unpack_from('<i', self.d, self.p)[0]
        self.p += 4
        return v

    def bytes(self, n):
        v = self.d[self.p:self.p + n]
        self.p += n
        return v


def parse(path):
    data = open(path, 'rb').read()
    r = Reader(data)
    magic = r.u16()
    if magic != MAGIC:
        raise SystemExit(f"not a usmap: magic {magic:#06x}")
    version = r.u8()
    has_versioning = r.u8() != 0
    ue4_version = ue5_version = None
    if version >= 1:
        ue4_version = r.u32()
        if has_versioning:
            ue5_version = r.u32()
    elif version == 0:
        ue4_version = r.u32()
    name_count = r.u32()
    enum_count = r.u32()
    struct_count = r.u32()
    names = []
    for _ in range(name_count):
        length = r.u16()
        raw = r.bytes(length)
        names.append(raw.rstrip(b'\x00').decode('utf-8', 'replace'))
    return {
        "version": version,
        "has_versioning": has_versioning,
        "ue4_version": ue4_version,
        "ue5_version": ue5_version,
        "name_count": name_count,
        "enum_count": enum_count,
        "struct_count": struct_count,
        "names": names,
        "offset_after_names": r.p,
        "size": len(data),
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("usmap")
    parser.add_argument("--grep", action="append", default=[],
                        help="case-insensitive substring filter (repeatable)")
    parser.add_argument("--limit", type=int, default=200)
    args = parser.parse_args()

    info = parse(args.usmap)
    print(f"usmap version {info['version']} (has_versioning={info['has_versioning']})")
    print(f"engine object versions: ue4={info['ue4_version']} ue5={info['ue5_version']}")
    print(f"names={info['name_count']} enums={info['enum_count']} structs={info['struct_count']}")
    print(f"name table ends at byte {info['offset_after_names']} of {info['size']}")
    print(f"first names: {info['names'][:5]}")

    if args.grep:
        needles = [n.lower() for n in args.grep]
        hits = [n for n in info['names'] if any(x in n.lower() for x in needles)]
        print(f"\n{len(hits)} matches for {args.grep}:")
        for name in hits[:args.limit]:
            print("  " + name)
        if len(hits) > args.limit:
            print(f"  ... and {len(hits) - args.limit} more")
    return 0


if __name__ == '__main__':
    sys.exit(main())
