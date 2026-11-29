#!/usr/bin/env python3
"""Byte-diff two copies of the same cooked asset, with value interpretations.

When a mod changes one number in a DataTable, the .uexp changes by a few
bytes and the file keeps its size.  Diffing the vanilla copy against the
mod's copy therefore points straight at the field, and printing each hit as
int32 / uint32 / float tells you what the number was and what it became.

Usage
-----
    # compare every asset that exists in both trees
    py -3 drones_diff.py build/drone_probe/MotorTown-Windows.pak build/drone_probe/ExtendedDroneLimits_0.7.20_P.pak

    # one file pair
    py -3 drones_diff.py vanilla/Drones.uexp mod/Drones.uexp

Read-only: nothing is written.
"""

from __future__ import annotations

import argparse
import os
import struct
import sys

#: Bytes that changed are grouped so one changed number shows as one hit.
MAX_GAP = 4


def interpret(raw: bytes, offset: int) -> str:
    """A changed byte run read as the types a DataTable field can have."""
    parts: list[str] = []
    if len(raw) == 4:
        int32 = struct.unpack("<i", raw)[0]
        uint32 = struct.unpack("<I", raw)[0]
        float32 = struct.unpack("<f", raw)[0]
        parts.append(f"i32={int32}")
        if uint32 != int32:
            parts.append(f"u32={uint32}")
        if float32 == float32 and abs(float32) not in (0.0,) and 1e-6 < abs(float32) < 1e9:
            parts.append(f"f32={float32:g}")
    elif len(raw) == 8:
        int64 = struct.unpack("<q", raw)[0]
        double = struct.unpack("<d", raw)[0]
        parts.append(f"i64={int64}")
        if double == double and 1e-6 < abs(double) < 1e12:
            parts.append(f"f64={double:g}")
    elif len(raw) == 2:
        parts.append(f"i16={struct.unpack('<h', raw)[0]}")
    elif len(raw) == 1:
        parts.append(f"u8={raw[0]}")
    else:
        parts.append("raw")
    return " ".join(parts)


def windows(left: bytes, right: bytes, offset: int,
            span: int = 4, reach: int = 2) -> list[tuple[int, bytes, bytes]]:
    """Aligned windows around a hit, so a short run can still be read as a number.

    A field that changes only in its low bytes (300 -> 9999 is two bytes)
    looks like an int16 on its own.  Printing the 4-byte words that contain
    the hit lets ``interpret`` name the real type.
    """
    found: list[tuple[int, bytes, bytes]] = []
    base = (offset // span) * span
    for step in range(-reach, 1):
        start = base + step * span
        if start < 0:
            continue
        end = start + span
        if end > len(left) or end > len(right):
            continue
        if left[start:end] == right[start:end]:
            continue
        if (start, left[start:end], right[start:end]) in found:
            continue
        found.append((start, left[start:end], right[start:end]))
    return found


def diff_bytes(left: bytes, right: bytes) -> list[tuple[int, bytes, bytes]]:
    """Runs of positions where the two buffers differ."""
    hits: list[tuple[int, bytes, bytes]] = []
    limit = min(len(left), len(right))
    position = 0
    while position < limit:
        if left[position] == right[position]:
            position += 1
            continue
        start = position
        end = position + 1
        while end < limit and (left[end] != right[end] or end - start < 1):
            if left[end] == right[end]:
                # allow a short run of equal bytes inside one field
                ahead = end
                while ahead < limit and left[ahead] == right[ahead] and ahead - end < MAX_GAP:
                    ahead += 1
                if ahead - end >= MAX_GAP or ahead >= limit:
                    break
                end = ahead
                continue
            end += 1
        hits.append((start, left[start:end], right[start:end]))
        position = end
    if len(left) != len(right):
        tail = min(len(left), len(right))
        hits.append((tail, left[tail:], right[tail:]))
    return hits


def report(name: str, left_path: str, right_path: str) -> int:
    left = open(left_path, "rb").read()
    right = open(right_path, "rb").read()
    print(f"\n=== {name} ===")
    print(f"  vanilla {len(left)} B   mod {len(right)} B")
    if left == right:
        print("  identical")
        return 0
    hits = diff_bytes(left, right)
    if not hits:
        print("  no differing bytes")
        return 0
    print(f"  {len(hits)} differing region(s):")
    for offset, old, new in hits:
        print(f"    @{offset:6d}  {old.hex(' ') or '(end)'}  ->  {new.hex(' ') or '(end)'}")
        for start, before, after in windows(left, right, offset):
            print(f"              word @{start}: {interpret(before, start):26s} "
                  f"->  {interpret(after, start)}")
    return len(hits)


def collect(root: str) -> dict[str, str]:
    """Relative path -> absolute path, for every file under root."""
    found: dict[str, str] = {}
    for folder, _dirs, names in os.walk(root):
        for name in names:
            absolute = os.path.join(folder, name)
            found[os.path.relpath(absolute, root)] = absolute
    return found


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Byte-diff two copies of a cooked asset (vanilla vs mod)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument("left", help="file, or folder of files (vanilla)")
    parser.add_argument("right", help="file, or folder of files (mod)")
    args = parser.parse_args(argv)

    if os.path.isfile(args.left) and os.path.isfile(args.right):
        report(os.path.basename(args.left), args.left, args.right)
        return 0

    if not (os.path.isdir(args.left) and os.path.isdir(args.right)):
        print("error: pass two folders or two files", file=sys.stderr)
        return 2

    left = collect(args.left)
    right = collect(args.right)
    shared = sorted(set(left) & set(right))
    if not shared:
        print("error: the two folders have no file names in common", file=sys.stderr)
        return 1

    changed = 0
    for relative in shared:
        if not relative.lower().endswith((".uexp", ".uasset")):
            continue
        changed += report(relative, left[relative], right[relative])
    only_left = sorted(set(left) - set(right))
    only_right = sorted(set(right) - set(left))
    for label, names in (("only vanilla", only_left), ("only mod", only_right)):
        if names:
            print(f"\n{label}: {len(names)} file(s)")
            for name in names:
                print(f"    {name}")
    print(f"\n{len(shared)} shared file(s), {changed} differing region(s) total")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
