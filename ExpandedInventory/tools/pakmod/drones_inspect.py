#!/usr/bin/env python3
"""Dump the tagged properties stored in a cooked ``.uexp``.

Motor Town keeps a drone's flight numbers as UPROPERTY defaults on the
BlueprintGeneratedClass, which cooking writes into the ``.uexp`` as tagged
property records:

    FName name | FName type | int32 size | int32 array_index | payload

This script walks those records for every ``.uexp`` it is given and prints
name, type and value, so a number like ``300.0`` or ``500.0`` can be matched
to the field it belongs to.  Read-only.

Usage
-----
    py -3 drones_inspect.py build/drone_probe
    py -3 drones_inspect.py build/drone_probe --filter speed
    py -3 drones_inspect.py path/to/Sparrow1.uexp

Property names are resolved through the sibling ``.uasset`` name table, so a
``.uexp`` must sit next to its ``.uasset``.
"""

from __future__ import annotations

import argparse
import glob
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from utility_box_patch import read_name_table  # noqa: E402

#: Every property type Unreal can tag a record with.  Requiring the type name
#: to be one of these is what keeps the walk from mistaking payload bytes for
#: records -- an index check alone matches far too much.
PROPERTY_TYPES = {
    "BoolProperty", "ByteProperty", "Int8Property", "Int16Property",
    "IntProperty", "Int64Property", "UInt16Property", "UInt32Property",
    "UInt64Property", "FloatProperty", "DoubleProperty", "NameProperty",
    "StrProperty", "TextProperty", "ObjectProperty", "WeakObjectProperty",
    "LazyObjectProperty", "SoftObjectProperty", "ClassProperty",
    "SoftClassProperty", "InterfaceProperty", "StructProperty",
    "ArrayProperty", "MapProperty", "SetProperty", "EnumProperty",
    "DelegateProperty", "MulticastDelegateProperty", "FieldPathProperty",
}

#: Fixed-width numeric property types: type -> (struct format, width).
NUMERIC = {
    "FloatProperty": ("<f", 4),
    "DoubleProperty": ("<d", 8),
    "IntProperty": ("<i", 4),
    "Int32Property": ("<i", 4),
    "Int64Property": ("<q", 8),
    "Int16Property": ("<h", 2),
    "Int8Property": ("<b", 1),
    "UInt64Property": ("<Q", 8),
    "UInt32Property": ("<I", 4),
    "UInt16Property": ("<H", 2),
    "UInt8Property": ("<B", 1),
}

#: Types whose payload is nothing but an FName (an index into the name table).
FNAME_VALUED = {
    "ObjectProperty", "ClassProperty", "NameProperty", "EnumProperty",
    "WeakObjectProperty", "InterfaceProperty", "SoftObjectProperty",
    "SoftClassProperty", "LazyObjectProperty",
}

MAX_DEPTH = 6


def _fname(data: bytes, position: int, names: list[str]):
    """Read an FName (int32 index + int32 number); return (text, next) or None."""
    if position + 8 > len(data):
        return None
    index, number = struct.unpack_from("<ii", data, position)
    if not (0 <= index < len(names)):
        return None
    text = names[index]
    if number:
        text = f"{text}_{number - 1}"
    return text, position + 8


def read_tag(data: bytes, position: int, names: list[str]):
    """Read one tagged property record.

    Returns ``(record, next_position)`` or ``None`` when the bytes at
    ``position`` are not a record.
    """
    got = _fname(data, position, names)
    if got is None:
        return None
    name, position = got

    got = _fname(data, position, names)
    if got is None:
        return None
    kind, position = got
    if kind not in PROPERTY_TYPES:
        return None

    if position + 8 > len(data):
        return None
    size, array_index = struct.unpack_from("<ii", data, position)
    if size < 0 or size > len(data):
        return None
    position += 8

    extra = None
    if kind == "StructProperty":
        got = _fname(data, position, names)
        if got is None:
            return None
        extra, position = got
        position += 16  # struct GUID
    elif kind == "ByteProperty":
        got = _fname(data, position, names)
        if got is None:
            return None
        extra, position = got
    elif kind == "ArrayProperty":
        got = _fname(data, position, names)
        if got is None:
            return None
        extra, position = got
    elif kind == "BoolProperty":
        # A bool stores its value in the byte before the payload and has size 0.
        value = bool(data[position]) if position < len(data) else None
        return ({"name": name, "kind": kind, "size": size,
                 "array_index": array_index, "value": value, "raw": b""},
                position + 1 + max(0, size))

    start = position
    end = start + size
    if end > len(data):
        return None
    payload = data[start:end]

    value = None
    if kind in NUMERIC:
        fmt, width = NUMERIC[kind]
        if size >= width:
            value = struct.unpack_from(fmt, data, start)[0]
    elif kind in FNAME_VALUED:
        got = _fname(data, start, names)
        if got:
            value = got[0]
    elif kind == "StrProperty" or kind == "TextProperty":
        if size >= 4:
            length = struct.unpack_from("<i", data, start)[0]
            if 0 <= length <= size - 4:
                raw = data[start + 4:start + 4 + length]
                value = raw.rstrip(b"\x00").decode("utf-8", "replace")

    return ({"name": name, "kind": kind, "size": size,
             "array_index": array_index, "value": value,
             "extra": extra, "raw": payload}, end)


def walk(data: bytes, names: list[str], start: int = 0, stop: int | None = None,
         depth: int = 0) -> list[dict]:
    """Every tagged record found between ``start`` and ``stop``."""
    stop = len(data) if stop is None else stop
    found: list[dict] = []
    position = start
    while position < stop - 8:
        got = read_tag(data, position, names)
        if got is None:
            position += 1
            continue
        record, following = got
        if following <= position:
            position += 1
            continue
        record["offset"] = position
        record["children"] = []
        if depth < MAX_DEPTH and record["kind"] in ("StructProperty", "ArrayProperty"):
            record["children"] = walk(data, names, position_of_payload(record, position),
                                      following, depth + 1)
        found.append(record)
        position = following
    return found


def position_of_payload(record: dict, offset: int) -> int:
    """Where a Struct/Array payload begins, given the record's own offset."""
    header = 8 + 8 + 8          # name + type + (size, array_index)
    if record["kind"] == "StructProperty":
        header += 8 + 16        # struct name + GUID
    elif record["kind"] in ("ArrayProperty", "ByteProperty"):
        header += 8             # inner type / enum name
    return offset + header


def show(records: list[dict], only: str | None, indent: int = 2) -> int:
    shown = 0
    for record in records:
        label = record["name"] if record["array_index"] == 0 else \
            f"{record['name']}[{record['array_index']}]"
        match = not only or only.lower() in label.lower()
        if match:
            value = record["value"]
            if isinstance(value, float):
                text = f"= {value:g}"
            elif value is None:
                text = f"({record['size']} B)"
            else:
                text = f"= {value}"
            extra = record.get("extra")
            kind = record["kind"]
            if extra:
                kind = f"{kind}<{extra}>"
            print(f"{' ' * indent}{label:44s} {kind:26s} {text}")
            shown += 1
        if record["children"]:
            shown += show(record["children"], only, indent + 4)
    return shown


def dump(uexp: str, only: str | None = None) -> int:
    uasset = uexp[:-5] + ".uasset"
    if not os.path.isfile(uasset):
        print(f"{uexp}: no sibling .uasset, skipped", file=sys.stderr)
        return 0
    names = read_name_table(uasset)
    data = open(uexp, "rb").read()
    print(f"\n=== {uexp}  ({len(data)} bytes, {len(names)} names) ===")
    records = walk(data, names)
    shown = show(records, only)
    if not shown:
        print("  (no tagged properties matched)")
    return shown


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Dump tagged properties from cooked .uexp files",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument("target", nargs="+", help="a folder to walk, or .uexp files")
    parser.add_argument("--filter", default=None,
                        help="only show properties whose name contains this")
    parser.add_argument("--all", action="store_true",
                        help="include every .uexp found, not just drone ones")
    args = parser.parse_args(argv)

    files: list[str] = []
    for target in args.target:
        if os.path.isdir(target):
            files.extend(sorted(glob.glob(os.path.join(target, "**", "*.uexp"),
                                          recursive=True)))
        else:
            files.append(target)

    if not args.all:
        files = [path for path in files if "Drone" in path or "Drones" in path]
    if not files:
        print("no matching .uexp files found", file=sys.stderr)
        return 1
    for path in files:
        dump(path, args.filter)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
