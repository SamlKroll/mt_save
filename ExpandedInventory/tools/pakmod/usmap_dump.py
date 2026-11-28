#!/usr/bin/env python3
"""Full .usmap reader: name table, enums and struct/class schemas.

The usmap tells you which properties a class has and of what type, which is
exactly what you need before editing a cooked asset.

Usage:
    python3 usmap_dump.py Mappings.usmap --find NumSlots
    python3 usmap_dump.py Mappings.usmap --class MTCompositeInventoryWidget
    python3 usmap_dump.py Mappings.usmap --find NumSlots --find Capacity
"""

import argparse
import struct
import sys

# EPropertyType (usmap format v4+/v5, Unreal 5.x)
_PROPERTY_NAMES = [
    "ByteProperty", "BoolProperty", "IntProperty", "FloatProperty",
    "ObjectProperty", "NameProperty", "DelegateProperty", "DoubleProperty",
    "ArrayProperty", "StructProperty", "StrProperty", "TextProperty",
    "InterfaceProperty", "MulticastDelegateProperty", "WeakObjectProperty",
    "LazyObjectProperty", "AssetObjectProperty", "SoftObjectProperty",
    "UInt64Property", "UInt32Property", "UInt16Property", "Int64Property",
    "Int32Property", "Int16Property", "Int8Property", "MapProperty",
    "SetProperty", "EnumProperty", "FieldPathProperty", "OptionalProperty",
    "Int128Property", "UInt128Property", "FieldProperty", "ObjectPtrProperty",
    "ClassPtrProperty", "MulticastInlineDelegateProperty",
    "MulticastSparseDelegateProperty", "FloatIntervalProperty",
    "DoubleIntervalProperty", "InstancedStructProperty",
    "InstancedStructContainerProperty", "FInstancedStructContainerProperty",
]
for _i, _n in enumerate(_PROPERTY_NAMES):
    globals()[_n] = _i
del _i, _n

SIMPLE = {
    ByteProperty: "Byte", BoolProperty: "Bool", IntProperty: "Int",
    FloatProperty: "Float", ObjectProperty: "Object", NameProperty: "Name",
    DelegateProperty: "Delegate", DoubleProperty: "Double",
    StrProperty: "Str", TextProperty: "Text", InterfaceProperty: "Interface",
    MulticastDelegateProperty: "MulticastDelegate",
    WeakObjectProperty: "WeakObject", LazyObjectProperty: "LazyObject",
    AssetObjectProperty: "AssetObject", UInt64Property: "UInt64",
    UInt32Property: "UInt32", UInt16Property: "UInt16", Int64Property: "Int64",
    Int32Property: "Int32", Int16Property: "Int16", Int8Property: "Int8",
    FieldPathProperty: "FieldPath", OptionalProperty: "Optional",
    Int128Property: "Int128", UInt128Property: "UInt128", FieldProperty: "Field",
    ObjectPtrProperty: "ObjectPtr", ClassPtrProperty: "ClassPtr",
    MulticastInlineDelegateProperty: "MulticastInlineDelegate",
    MulticastSparseDelegateProperty: "MulticastSparseDelegate",
    FloatIntervalProperty: "FloatInterval", DoubleIntervalProperty: "DoubleInterval",
    InstancedStructProperty: "InstancedStruct",
}


class R:
    def __init__(self, data):
        self.d = data
        self.p = 0

    def u8(self):
        v = self.d[self.p]; self.p += 1; return v

    def u16(self):
        v = struct.unpack_from('<H', self.d, self.p)[0]; self.p += 2; return v

    def u32(self):
        v = struct.unpack_from('<I', self.d, self.p)[0]; self.p += 4; return v

    def i32(self):
        v = struct.unpack_from('<i', self.d, self.p)[0]; self.p += 4; return v


class Usmap:
    """Reader that tolerates the header variations seen in real dumps.

    Canonical usmap header is 16 bytes (magic, version, has_versioning,
    ue4, ue5, name_count). Some dumpers add one extra u32 before the name
    count, so every plausible offset is tried and the first layout that
    consumes the whole file wins.
    """

    def __init__(self, path):
        self.d = open(path, 'rb').read()
        if struct.unpack_from('<H', self.d, 0)[0] != 0x30C4:
            raise SystemExit("bad magic: not a .usmap file")
        self.version = self.d[2]
        self.has_versioning = self.d[3]
        self.ue4 = self.ue5 = None

        last_error = None
        for count_offset in range(8, 25, 4):
            try:
                self._load(count_offset)
                return
            except Exception as exc:  # noqa: BLE001 - try the next layout
                last_error = exc
        raise SystemExit(f"could not parse usmap: {last_error}")

    def _load(self, count_offset):
        r = R(self.d)
        r.p = count_offset
        name_count = r.u32()
        if not (10 < name_count < 5_000_000):
            raise ValueError(f"implausible name count {name_count}")
        names, end = self._names(r.p, name_count)
        self.names = names
        r.p = end
        enum_count = r.u32()
        struct_count = r.u32()
        if not (0 < enum_count < 2_000_000 and 0 < struct_count < 5_000_000):
            raise ValueError(f"implausible counts {enum_count}/{struct_count}")
        self.enums = [self._enum(r) for _ in range(enum_count)]
        self.structs = [self._struct(r) for _ in range(struct_count)]
        left = len(self.d) - r.p
        if left != 0:
            raise ValueError(f"{left} bytes left over")
        self.names = names
        self.name_count = name_count
        self.enum_count = enum_count
        self.struct_count = struct_count
        self.bytes_left = left
        self.header_bytes = count_offset

    def _names(self, start, count):
        p = start
        names = []
        for _ in range(count):
            ln = struct.unpack_from('<H', self.d, p)[0]; p += 2
            if ln == 0 or p + ln > len(self.d):
                raise ValueError("bad name")
            names.append(self.d[p:p + ln].split(b'\x00')[0].decode('utf-8'))
            p += ln
        return names, p

    def _enum(self, r):
        name = self.names[r.u32()]
        count = r.u32()
        values = [self.names[r.u32()] for _ in range(count)]
        return {"name": name, "values": values}

    def _prop(self, r):
        t = r.u8()
        info = {"type": t}
        if t == EnumProperty:
            info["enum"] = self.names[r.u32()]
        elif t == StructProperty:
            info["struct"] = self.names[r.u32()]
        elif t == ArrayProperty:
            info["inner"] = self._prop(r)
        elif t == SetProperty:
            info["inner"] = self._prop(r)
        elif t == MapProperty:
            info["key"] = self._prop(r)
            info["value"] = self._prop(r)
        elif t == OptionalProperty:
            info["inner"] = self._prop(r)
        elif t in (ByteProperty, BoolProperty):
            info["enum"] = self.names[r.u32()]
        elif t in (IntProperty, FloatProperty, ObjectProperty, NameProperty,
                   DelegateProperty, DoubleProperty, StrProperty, TextProperty,
                   InterfaceProperty, MulticastDelegateProperty,
                   WeakObjectProperty, LazyObjectProperty, AssetObjectProperty,
                   SoftObjectProperty, UInt64Property, UInt32Property,
                   UInt16Property, Int64Property, Int32Property, Int16Property,
                   Int8Property, MulticastInlineDelegateProperty,
                   MulticastSparseDelegateProperty):
            info["enum"] = self.names[r.u32()]
        else:
            # unknown: record position to fail loudly
            info["unknown_at"] = r.p
        return info

    def _struct(self, r):
        name = self.names[r.u32()]
        parent = self.names[r.u32()] if self.version >= 4 else None
        count = r.u16()
        props = []
        for _ in range(count):
            pname = self.names[r.u32()]
            prop = self._prop(r)
            props.append((pname, prop))
        return {"name": name, "super": parent, "props": props}

    def type_str(self, info):
        t = info["type"]
        if t in SIMPLE:
            base = SIMPLE[t]
            extra = info.get("enum")
            return f"{base}<{extra}>" if extra and extra != "None" else base
        if t == ArrayProperty:
            return f"Array[{self.type_str(info['inner'])}]"
        if t == SetProperty:
            return f"Set[{self.type_str(info['inner'])}]"
        if t == MapProperty:
            return f"Map[{self.type_str(info['key'])}]{self.type_str(info['value'])}"
        if t == EnumProperty:
            return f"Enum<{info.get('enum')}>"
        if t == StructProperty:
            return f"Struct<{info.get('struct')}>"
        if t == OptionalProperty:
            return f"Optional[{self.type_str(info['inner'])}]"
        return f"Unknown#{t}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("usmap")
    ap.add_argument("--find", action="append", default=[])
    ap.add_argument("--class", dest="cls", default=None)
    ap.add_argument("--limit", type=int, default=40)
    args = ap.parse_args()

    u = Usmap(args.usmap)
    print(f"usmap v{u.version}: {len(u.names)} names, {u.enum_count} enums, "
          f"{u.struct_count} structs/classes, {u.bytes_left} bytes unread")
    linked = sum(1 for s in u.structs if s["super"] and s["super"] != "None")
    print(f"structs with a parent: {linked}")

    if args.find:
        print()
        for needle in args.find:
            print(f"=== owners of '{needle}':")
            found = 0
            for s in u.structs:
                for pname, prop in s["props"]:
                    if pname == needle:
                        print(f"   {s['name']} (super {s['super']}): "
                              f"{u.type_str(prop)}")
                        found += 1
            if not found:
                print("   (no struct declares it - may live in a native class only)")
    if args.cls:
        print()
        chain = []
        name = args.cls
        seen = set()
        while name and name != "None" and name not in seen:
            seen.add(name)
            entry = next((s for s in u.structs if s["name"] == name), None)
            if not entry:
                break
            chain.append(entry)
            name = entry["super"]
        for entry in reversed(chain):
            print(f"--- {entry['name']} (super {entry['super']})")
            for pname, prop in entry["props"]:
                print(f"    {pname}: {u.type_str(prop)}")


if __name__ == '__main__':
    sys.exit(main())
