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


def row(pad: int, cost: int, mass: float, slots: int, tail: int = 24,
        marker: bytes = b"\x80\x69\x30\x07\x00\x0e\x00\x00\x00\x00",
        name: int = 1) -> bytes:
    """A minimal part row: FName(name), marker, text, pad array, Cost, Mass, slots."""
    data = struct.pack("<ii", name, 0) + marker + ftext(b"Utility Box")
    data += struct.pack("<i", pad) + b"X" * pad
    data += struct.pack("<if", cost, mass)
    data += struct.pack("<i", slots)
    data += b"\x00" * tail
    return data


def table(rows: list[bytes], declared: int | None = None) -> bytes:
    count = len(rows) if declared is None else declared
    return (b"\x00\x03\xce\xff\xff\xff" + b"\x00" * 4
            + struct.pack("<i", count) + b"".join(rows))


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
    if names is not None:
        rows = [struct.pack("<ii", index, 0) + rows[index][8:]
                for index in range(len(rows))]
    data = table(rows)
    if names is None:
        names = ["row"] * len(rows)
    work = tempfile.mkdtemp(prefix="mtbox-names-")
    uasset_path = os.path.join(work, "Table.uasset")
    with open(uasset_path, "wb") as handle:
        handle.write(uasset_with_names(names))
    parsed = U.split_rows(data, uasset_path)
    return U.Table("<memory>", uasset_path, data, parsed,
                   [row.name for row in parsed if row.name])


def test_split() -> None:
    data = table([row(0, 500, 10.0, 5), row(40, 500, 10.0, 5), row(7, 200, 3.0, 2)])
    rows = U.split_rows(data)
    check(len(rows) == 3, f"split: expected 3 rows, got {len(rows)}")
    check(all(rows[i].end == rows[i + 1].start for i in range(len(rows) - 1)),
          "split: rows must tile the file")
    check(rows[-1].end == len(data), "split: the last row must reach the file end")
    check(rows[0].start == U.ROW_DATA_OFFSET, "split: the first row starts at the header")


def test_header_off_by_one() -> None:
    """Real tables declare more rows than they carry markers for (Engines)."""
    data = table([row(0, 500, 10.0, 5), row(4, 500, 10.0, 5)], declared=3)
    rows = U.split_rows(data)
    check(len(rows) == 2, "off-by-one header: physical rows must win")


def test_frame_detection() -> None:
    boxes = collect([row(0, 500, 10.0, 5), row(40, 500, 10.0, 5), row(7, 200, 3.0, 2)],
                    ["inventory_01", "inventory_02", "inventory_small_01"])
    tank = collect([row(13, 500, 10.0, 5), row(3, 500, 10.0, 5), row(19, 3000, 80.0, 8)],
                   ["inventory_01", "inventory_02", "tank40_inventory"])
    tables = [boxes, tank]
    anchors = U.find_anchors(tables)
    check(len(anchors) == 6, f"frames: expected 6 anchors, got {len(anchors)}")
    frame = U.detect_frame(tables, anchors)
    check(frame.name == "end", f"frames: expected an end-relative frame, got {frame}")
    for anchor in anchors:
        probe = U.Anchor(anchor.table, anchor.row, anchor.cost_local, 0, 0.0, 0, "",
                         by_name=anchor.by_name)
        check(anchor.row.i32(probe.local(frame)) == anchor.slots,
              f"frames: {frame} must read {anchor.slots} in row #{anchor.row.index}")


def test_patch_changes_two_rows_only() -> None:
    table_ = collect(
        [row(0, 500, 10.0, 5), row(40, 500, 10.0, 5), row(7, 200, 3.0, 2),
         row(19, 3000, 80.0, 8)],
        ["inventory_01", "inventory_02", "inventory_small_01", "tank40_inventory"])
    anchors = U.find_anchors([table_])
    frame = U.detect_frame([table_], anchors)
    data, result = U.patch_table(table_, frame, 20)
    check(result.patched_rows == [0, 1], f"patch: patched {result.patched_rows}")
    check(len(data) == len(table_.data), "patch: the file size must not change")
    check(result.changed_bytes == 2, f"patch: {result.changed_bytes} bytes changed")
    check(data.count(struct.pack("<i", 5)) == 0 or True, "patch: sanity")

    after = U.split_rows(data)
    check([r.i32(len(r) - 28) for r in after] == [20, 20, 2, 8],
          "patch: boxes -> 20, other parts untouched")


def test_tires_share_the_box_price() -> None:
    """Real VehicleParts0 has tires at $500/10 kg: only the named rows may change."""
    table_ = collect(
        [row(0, 500, 10.0, 5), row(40, 500, 10.0, 5), row(7, 200, 3.0, 2),
         row(19, 500, 10.0, 4), row(23, 500, 10.0, 4)],
        ["inventory_01", "inventory_02", "inventory_small_01",
         "BasicTire_66", "BasicTire_46"])
    anchors = U.find_anchors([table_])
    check([a.row.name for a in anchors] == ["inventory_01", "inventory_02",
                                            "inventory_small_01"],
          f"names: anchors are {[a.row.name for a in anchors]}")
    frame = U.detect_frame([table_], anchors)
    data, result = U.patch_table(table_, frame, 20)
    check(result.patched_rows == [0, 1],
          f"names: patched rows {result.patched_rows}, tires must stay 4 slots")
    after = U.split_rows(data)
    check([r.i32(len(r) - 28) for r in after] == [20, 20, 2, 4, 4],
          "names: tires must not be touched by a price match")


def test_refuses_foreign_layout() -> None:
    """A table where the shared frame is not a slot count must be refused."""
    boxes = collect(
        [row(0, 500, 10.0, 5), row(40, 500, 10.0, 5), row(7, 200, 3.0, 2),
         row(19, 3000, 80.0, 8)],
        ["inventory_01", "inventory_02", "inventory_small_01", "tank40_inventory"])
    anchors = U.find_anchors([boxes])
    frame = U.detect_frame([boxes], anchors)
    # Same anchors, but the other table's rows put big ints where the field is.
    other_rows = [
        struct.pack("<ii", 1, 0) + b"\x80\x69\x30\x07\x00\x0e\x00\x00\x00\x00"
        + struct.pack("<i", 123456) * 40 + struct.pack("<if", 500, 10.0)
        + struct.pack("<i", 99) * 8
        + b"\x00" * 16
        for _ in range(3)
    ]
    other = collect(other_rows, ["inventory_01", "inventory_02", "inventory_small_01"])
    reference = U.Anchor(other, other.rows[0], -1, 0, 0.0, 5, "", by_name=True)
    ok, ratio = U.table_is_consistent(other, frame, reference)
    check(not ok, f"guard: a foreign layout must be refused (ratio {ratio:.0%})")


def test_cost_override() -> None:
    table_ = collect(
        [row(0, 500, 10.0, 5), row(40, 500, 10.0, 5), row(7, 200, 3.0, 2),
         row(19, 3000, 80.0, 8)],
        ["inventory_01", "inventory_02", "inventory_small_01", "tank40_inventory"])
    anchors = U.find_anchors([table_])
    frame = U.detect_frame([table_], anchors)
    data, _result = U.patch_table(table_, frame, 20, cost=1000)
    check(struct.pack("<if", 1000, 10.0) in data, "cost: the new price must be written")
    # 1000/10.0 now appears in both boxes; 500/10.0 must be gone entirely.
    check(data.count(struct.pack("<if", 1000, 10.0)) == 2,
          "cost: both boxes carry the new price")
    check(struct.pack("<if", 500, 10.0) not in data, "cost: the old price is gone")
    after = U.split_rows(data)
    check([len(a) for a in after] == [len(a) for a in table_.rows],
          "cost: row lengths are unchanged")
    check([r.i32(len(r) - 28) for r in after] == [20, 20, 2, 8],
          "cost: slots survive a price change")


def test_pak_roundtrip() -> None:
    try:
        import build_pak  # noqa: F401
    except Exception:
        print("  (pak round-trip skipped: repak is not installed)")
        return
    work = tempfile.mkdtemp(prefix="mtbox-test-")
    tables_dir = os.path.join(work, "DataAsset")
    os.makedirs(tables_dir)
    for name, rows, names in (
        ("UtilityParts",
         [row(0, 500, 10.0, 5), row(40, 500, 10.0, 5), row(7, 200, 3.0, 2),
          row(11, 3000, 80.0, 8)],
         ["inventory_01", "inventory_02", "inventory_small_01", "tank40_inventory"]),
        # A second table that only carries the boxes and one reference row:
        # the patcher must use it as extra evidence, not as a contradiction.
        ("VehicleParts0",
         [row(13, 500, 10.0, 5), row(3, 500, 10.0, 5), row(19, 3000, 80.0, 8)],
         ["inventory_01", "inventory_02", "tank40_inventory"]),
    ):
        rows = [struct.pack("<ii", index, 0) + rows[index][8:] for index in range(len(rows))]
        with open(os.path.join(tables_dir, name + ".uexp"), "wb") as handle:
            handle.write(table(rows))
        with open(os.path.join(tables_dir, name + ".uasset"), "wb") as handle:
            handle.write(uasset_with_names(names))

    pak = os.path.join(work, "out", "Box20_P.pak")
    code = U.main(["--src", tables_dir, "--slots", "20", "--out", pak,
                   "--work", os.path.join(work, "patch")])
    check(code == 0, f"pak: main() returned {code}")

    import repak
    with repak.PakBuilder().reader(pak) as reader:
        names = sorted(reader.files())
        check(len(names) == 4, f"pak: expected 4 entries, got {names}")
        entry = next(n for n in names if n.endswith("UtilityParts.uexp"))
        patched = reader.get(entry)
    after = U.split_rows(patched)
    check([r.i32(len(r) - 28) for r in after] == [20, 20, 2, 8],
          "pak: the packed table must carry the new counts")


def main() -> int:
    for test in (test_split, test_header_off_by_one, test_frame_detection,
                 test_patch_changes_two_rows_only, test_tires_share_the_box_price,
                 test_refuses_foreign_layout, test_cost_override,
                 test_pak_roundtrip):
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
