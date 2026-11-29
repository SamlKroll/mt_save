#!/usr/bin/env python3
"""Regression tests for the Utility Box patcher (no game files needed).

    python3 ExpandedInventory/tools/pakmod/test_utility_box_patch.py

Covers what the tool promises:

* a cooked DataTable is split into the rows the header declares;
* the slot field is found from published (Cost, MassKg, NumSlots) triples even
  when rows differ in length (that is the whole point of the frame search);
* only the two Utility Box rows change, the file size never does;
* a table whose layout differs is refused instead of corrupted;
* the packed pak contains the patched tables at the game's paths.

Synthetic tables mirror the real layout: header, ``int32`` row count at +0x0A,
rows back to back, each starting with an 8-byte FName, a marker, an FText and a
variable-length array before ``Cost``/``MassKg``.
"""

from __future__ import annotations

import os
import struct
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import utility_box_patch as U  # noqa: E402

FAILURES: list[str] = []


def check(condition: bool, message: str) -> None:
    if not condition:
        FAILURES.append(message)


def fstring(text: bytes) -> bytes:
    return struct.pack("<i", len(text) + 1) + text + b"\x00"


def ftext(text: bytes) -> bytes:
    return (struct.pack("<I", 0) + struct.pack("<b", 0)
            + fstring(b"VehicleParts") + fstring(b"KEY") + fstring(text))


def row(pad: int, cost: int, mass: float, slots: int, name: int = 0,
        tail: bytes | None = None) -> bytes:
    """One part row in the 0.7.20 layout.

    FName(8) + marker ``80 71 10 47`` + FText + pad array + Cost/Mass +
    a body + ``00 03 <slots> 00 00 00`` + ``80 03 01 80 07 07``.
    """
    data = struct.pack("<ii", name, 0) + b"\x80\x71\x10\x47" + ftext(b"Utility Box")
    data += struct.pack("<i", pad) + b"X" * pad
    data += struct.pack("<if", cost, mass)
    data += b"\x00" * 8
    data += b"\x00\x03" + struct.pack("<i", slots) + b"\x80\x03\x01\x80\x07\x07"
    if tail is not None:
        data = data[:len(data) - 15] + tail
    return data


def table(rows: list[bytes], declared: int | None = None) -> bytes:
    """A 0.7.20 DataTable .uexp: tag, FString key, row count, rows, footer."""
    count = len(rows) if declared is None else declared
    key = b"RowName\x00"
    header = (b"\x00\x02\x04\x03" + struct.pack("<i", -7)
              + struct.pack("<i", len(key)) + key
              + struct.pack("<i", 0) + struct.pack("<i", count))
    return header + b"".join(rows) + U.FOOTER


def uasset_with_names(names: list[str]) -> bytes:
    """A cooked .uasset header carrying just a readable name table."""
    folder = b"/Game/DataAsset/VehicleParts/Test"
    name_bytes = b"".join(fstring(name.encode()) + struct.pack("<I", 0)
                          for name in names)
    header = (struct.pack("<I", 0x9E2A83C1) + struct.pack("<i", -8) + b"\x00" * 20
              + struct.pack("<i", len(folder)) + folder
              + struct.pack("<I", 0x80042200))
    names_offset = len(header) + 8
    header += struct.pack("<ii", len(names), names_offset)
    return header + name_bytes + b"\x00" * 32


def collect(rows: list[bytes], names: list[str] | None = None) -> U.Table:
    """A Table object in memory; names make the row keys readable."""
    if names is None:
        names = ["row"] * len(rows)
    if len(names) != len(rows):
        names = list(names) + [f"row{i}" for i in range(len(rows) - len(names))]
    rows = [struct.pack("<ii", index, 0) + rows[index][8:]
            for index in range(len(rows))]
    data = table(rows)
    work = tempfile.mkdtemp(prefix="mtbox-names-")
    uasset_path = os.path.join(work, "Table.uasset")
    with open(uasset_path, "wb") as handle:
        handle.write(uasset_with_names(names))
    parsed = U.split_rows(data, uasset_path)
    return U.Table("<memory>", uasset_path, data, parsed,
                   [row.name for row in parsed if row.name])


def vanilla_table(slots_a: int = 5, slots_b: int = 5) -> U.Table:
    """The inventory part of the real UtilityParts table: boxes + references."""
    return collect(
        [row(0, 500, 10.0, slots_a), row(0, 500, 10.0, slots_b),
         row(7, 200, 3.0, 2), row(19, 3000, 80.0, 8)],
        ["Inventory_01", "Inventory_02", "Inventory_Small_01", "Tank40_Inventory"])


def test_split() -> None:
    data = table([row(0, 500, 10.0, 5), row(0, 500, 10.0, 5), row(7, 200, 3.0, 2)])
    rows = U.split_rows(data)
    check(len(rows) == 3, f"split: expected 3 rows, got {len(rows)}")
    check(all(rows[i].end == rows[i + 1].start for i in range(len(rows) - 1)),
          "split: rows must tile the file")
    check(rows[-1].end == len(data) - U.FOOTER_SIZE,
          "split: the package footer must not belong to the last row")
    check(rows[0].start == U.read_row_header(data)[1],
          "split: the first row starts where the header ends")


def test_header_shapes() -> None:
    """UtilityParts has a plain header, VehicleParts prepends a field map."""
    plain = table([row(0, 500, 10.0, 5), row(0, 500, 10.0, 5)])
    check(U.read_row_header(plain) == (2, len(plain) - len(U.FOOTER) - 2 * len(row(0, 500, 10.0, 5))),
          "header: plain shape (key at +0x0C) must be read")

    key = b"RowName\x00"
    field_map = (b"\x00\x02\x01\x02\x04\x03" + struct.pack("<i", 3)
                 + struct.pack("<iii", -1, -2, -3)
                 + struct.pack("<i", len(key)) + key
                 + struct.pack("<i", 0) + struct.pack("<i", 2))
    rows = [row(0, 500, 10.0, 5), row(0, 500, 10.0, 5)]
    data = field_map + b"".join(struct.pack("<ii", i, 0) + rows[i][8:]
                                for i in range(2)) + U.FOOTER
    check(U.read_row_header(data) is not None, "header: field-map shape must be read")
    check(len(U.split_rows(data)) == 2, "header: two rows in the field-map shape")

    check(U.read_row_header(b"not a table at all") is None,
          "header: random bytes must not parse")


def test_names_and_boxes() -> None:
    table_ = vanilla_table()
    check([r.name for r in table_.rows] ==
          ["Inventory_01", "Inventory_02", "Inventory_Small_01", "Tank40_Inventory"],
          f"names: got {[r.name for r in table_.rows]}")
    check([r.name for r in U.box_rows(table_)] == ["Inventory_01", "Inventory_02"],
          "names: box_rows must find both boxes")
    check(U.holds_boxes(table_), "names: holds_boxes must be true")


def test_frame_detection() -> None:
    table_ = vanilla_table()
    frame = U.detect_frame(table_)
    check(frame == ("end", -10), f"frame: expected ('end', -10), got {frame}")
    published = dict((U.normalise(r.name), slots) for r, slots in U.reference_rows(table_))
    check(published == {"inventory_small_01": 2, "tank40_inventory": 8},
          f"frame: reference rows are {published}")


def test_patch_changes_two_rows_only() -> None:
    table_ = vanilla_table()
    data, result = U.patch_table(table_, U.detect_frame(table_), 20)
    check(result.patched_rows == [0, 1], f"patch: patched {result.patched_rows}")
    check(len(data) == len(table_.data), "patch: the file size must not change")
    after = U.split_rows(data, table_.uasset)
    check([U.frame_value(r, ("end", -10)) for r in after] == [20, 20, 2, 8],
          "patch: boxes -> 20, other parts untouched")


def test_tires_share_the_box_price() -> None:
    """Real VehicleParts has tires at $500/10 kg: only the named rows may change."""
    table_ = collect(
        [row(0, 500, 10.0, 5), row(0, 500, 10.0, 5), row(7, 200, 3.0, 2),
         row(19, 3000, 80.0, 8), row(0, 500, 10.0, 4), row(0, 500, 10.0, 4)],
        ["Inventory_01", "Inventory_02", "Inventory_Small_01", "Tank40_Inventory",
         "BasicTire_66", "BasicTire_46"])
    data, result = U.patch_table(table_, U.detect_frame(table_), 20)
    check(result.patched_rows == [0, 1],
          f"names: patched rows {result.patched_rows}, tires must stay 4 slots")
    after = U.split_rows(data, table_.uasset)
    check([U.frame_value(r, ("end", -10)) for r in after] == [20, 20, 2, 8, 4, 4],
          "names: tires must not be touched by a price match")


def test_all_containers() -> None:
    """--all raises every inventory row and leaves the rest alone."""
    table_ = collect(
        [row(0, 500, 10.0, 5), row(0, 500, 10.0, 5), row(7, 200, 3.0, 2),
         row(19, 3000, 80.0, 8), row(0, 100, 5.0, 6), row(0, 100, 5.0, 2),
         row(0, 500, 10.0, 4), row(0, 1000, 20.0, 0), row(0, 4000, 300.0, 0)],
        ["Inventory_01", "Inventory_02", "Inventory_Small_01", "Tank40_Inventory",
         "Brutus_Wrecker_Inventory_L", "Pulio_Inventory_L",
         "BasicTire_66", "FuelTank_01", "Lomax_DeckRamp_01"])
    targets = U.inventory_rows(table_)
    names = [r.name for r in targets]
    check(names == ["Inventory_01", "Inventory_02", "Inventory_Small_01",
                    "Tank40_Inventory", "Brutus_Wrecker_Inventory_L",
                    "Pulio_Inventory_L"],
          f"all: inventory_rows picked {names}")

    data, result = U.patch_table(table_, U.detect_frame(table_), 50,
                                 targets=targets)
    check(result.patched_rows == [0, 1, 2, 3, 4, 5],
          f"all: patched {result.patched_rows}")
    check(len(data) == len(table_.data), "all: the file size must not change")
    after = U.split_rows(data, table_.uasset)
    check([U.frame_value(r, ("end", -10)) for r in after] ==
          [50, 50, 50, 50, 50, 50, 4, 0, 0],
          "all: containers -> 50, attachments/fuel tank untouched")


def test_refuses_unknown_layout() -> None:
    """A table whose reference rows do not line up must be refused."""
    table_ = collect(
        [row(0, 500, 10.0, 5), row(0, 500, 10.0, 5), row(7, 200, 3.0, 3),
         row(19, 3000, 80.0, 9)],
        ["Inventory_01", "Inventory_02", "Inventory_Small_01", "Tank40_Inventory"])
    try:
        U.detect_frame(table_)
    except U.PatchError as error:
        check("published" in str(error) or "differs" in str(error),
              f"guard: unclear message: {error}")
    else:
        check(False, "guard: a table that contradicts the published counts "
                     "must be refused")


def test_refuses_partial_table() -> None:
    """A table with no published reference row cannot prove the offset."""
    table_ = collect([row(0, 500, 10.0, 5), row(0, 500, 10.0, 5)],
                     ["Inventory_01", "Inventory_02"])
    try:
        U.detect_frame(table_)
    except U.PatchError:
        pass
    else:
        check(False, "guard: a table without reference rows must be refused")


def test_cost_override() -> None:
    table_ = vanilla_table()
    data, _result = U.patch_table(table_, U.detect_frame(table_), 20, cost=1000)
    check(struct.pack("<if", 1000, 10.0) in data, "cost: the new price must be written")
    check(data.count(struct.pack("<if", 1000, 10.0)) == 2,
          "cost: both boxes carry the new price")
    after = U.split_rows(data, table_.uasset)
    check([len(a) for a in after] == [len(r) for r in table_.rows],
          "cost: row lengths are unchanged")
    check([U.frame_value(r, ("end", -10)) for r in after] == [20, 20, 2, 8],
          "cost: slots survive a price change")


def test_vanilla_paks_win() -> None:
    """A mod pak must never be preferred over the game's own archive."""
    import extract_tables as E
    work = tempfile.mkdtemp(prefix="mtbox-paks-")
    mod = os.path.join(work, "SomeMod_P.pak")
    vanilla = os.path.join(work, "MotorTown-Windows.pak")
    tiny = os.path.join(work, "AAA_First_P.pak")
    for path, size in ((mod, 9000), (vanilla, 100), (tiny, 5000)):
        with open(path, "wb") as handle:
            handle.write(b"\x00" * size)
    order = [os.path.basename(path) for path in E.pak_files(work)]
    check(order[0] == "MotorTown-Windows.pak",
          f"extract: vanilla must be read first, got {order}")
    check(order[1:] == ["AAA_First_P.pak", "SomeMod_P.pak"],
          f"extract: mods follow, sorted, got {order}")


def test_pak_roundtrip() -> None:
    try:
        import build_pak  # noqa: F401
    except Exception:
        print("  (pak round-trip skipped: repak is not installed)")
        return
    work = tempfile.mkdtemp(prefix="mtbox-test-")
    tables_dir = os.path.join(work, "DataAsset", "VehicleParts")
    os.makedirs(tables_dir)
    boxes = vanilla_table()
    other = collect([row(0, 500, 10.0, 5), row(0, 500, 10.0, 5), row(7, 200, 3.0, 2)],
                    ["Inventory_01", "Inventory_02", "Inventory_Small_01"])
    for table_ in (boxes, other):
        with open(os.path.join(tables_dir, "UtilityParts.uexp"), "wb") as handle:
            handle.write(table_.data)
        with open(os.path.join(tables_dir, "UtilityParts.uasset"), "wb") as handle:
            handle.write(open(table_.uasset, "rb").read())
        break  # one table is enough for the round-trip

    pak = os.path.join(work, "out", "Box20_P.pak")
    code = U.main(["--src", os.path.dirname(tables_dir), "--slots", "20", "--out", pak,
                   "--work", os.path.join(work, "patch")])
    check(code == 0, f"pak: main() returned {code}")

    import repak
    with repak.PakBuilder().reader(pak) as reader:
        names = sorted(reader.files())
        check(len(names) == 2, f"pak: expected 2 entries, got {names}")
        entry = next(n for n in names if n.endswith("UtilityParts.uexp"))
        patched = reader.get(entry)
    after = U.split_rows(patched, os.path.join(tables_dir, "UtilityParts.uasset"))
    check([U.frame_value(r, ("end", -10)) for r in after] == [20, 20, 2, 8],
          "pak: the packed table must carry the new counts")


def main() -> int:
    for test in (test_split, test_header_shapes, test_names_and_boxes,
                 test_frame_detection, test_patch_changes_two_rows_only,
                 test_tires_share_the_box_price, test_refuses_unknown_layout,
                 test_refuses_partial_table, test_all_containers,
                 test_cost_override,
                 test_vanilla_paks_win, test_pak_roundtrip):
        print(f"- {test.__name__}")
        test()
    if FAILURES:
        print(f"\nFAILURES ({len(FAILURES)}):")
        for line in FAILURES:
            print("  " + line)
        return 1
    print("\nUTILITY BOX PATCH CHECKS PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
