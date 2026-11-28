#!/usr/bin/env python3
"""Raise the Motor Town Utility Boxes to N inventory slots and pack a ``_P.pak``.

``Utility Box - A`` (row ``inventory_01``) and ``Utility Box - B``
(``inventory_02``) carry ``FMTVehiclePartItemInventory{NumSlots: 5}``.  The value
is a plain int32 inside the cooked DataTable, so it can be patched byte for byte
-- no UAssetGUI, no .usmap, no editor, and the file size never changes (pak
entries keep their offsets, which keeps the pak valid).

How NumSlots is found
---------------------
Cooked rows are serialised *untagged*: fields have no names in the ``.uexp`` and
their distances move from row to row (FText and arrays change length).  So the
tool works from published numbers instead:

    inventory_01 / inventory_02   $500  10 kg  ->  5 slots
    inventory_small_01            $200   3 kg  ->  2 slots
    tank40_inventory             $3000  80 kg  ->  8 slots

(Motor Town 0.7.20+T5, motortown.info).  Those ``(Cost, MassKg)`` pairs locate
anchor rows.  A candidate position is expressed relative to an anchor -- from
its ``Cost`` field, from the end of its row, or from the start -- and only a
position that reads **every** published slot count back survives.  Four
independent numbers make a coincidence very unlikely; when nothing fits, or two
positions fit equally well, the tool stops instead of guessing.

Anchors are pooled across every table given to ``--src``, because the game
splits the same rows over several files (``VehicleParts``, ``VehicleParts0``,
``UtilityParts``, ...).  The winning position is then applied to every table
that holds both boxes -- all of them are packed, since any one of them may be
what the shop reads.

Usage
-----
    python3 utility_box_patch.py --src <extracted DataAsset tree> --slots 20 \
        --out UtilityBox20_P.pak --work build

    # look before you leap: rows, anchors, candidate positions, nothing written
    python3 utility_box_patch.py --src ... --report

The input is what FModel (or ``repak unpack``) writes out of
``MotorTown/Content/DataAsset``: ``.uasset`` + ``.uexp`` pairs.
"""

from __future__ import annotations

import argparse
import os
import shutil
import struct
import sys
import tempfile
from dataclasses import dataclass, field
from typing import Iterable, Sequence

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

try:
    import build_pak  # local pak builder (repak wrapper)
except Exception:  # pragma: no cover - guidance only
    build_pak = None

# ---------------------------------------------------------------- constants

#: A cooked row starts with its 8-byte FName and then this marker.  The bytes
#: after it differ per table (0x10/0x30, 0x0e/0x0c), so match only the head.
ROW_MARKER_CANDIDATES = (b"\x80\x69\x10\x07", b"\x80\x69\x30\x07")

#: Row count of a DataTable .uexp; rows begin 4 bytes later.  Cargos, Engines
#: and VehicleParts0 all agree on this header.
ROW_COUNT_OFFSET = 0x0A
ROW_DATA_OFFSET = 0x0E

#: Published (Cost, MassKg) -> NumSlots, Motor Town 0.7.20+T5.
KNOWN_PARTS: tuple[tuple[int, float, int, str], ...] = (
    (500, 10.0, 5, "Utility Box A/B (inventory_01, inventory_02)"),
    (200, 3.0, 2, "Utility Box - Small A (inventory_small_01)"),
    (3000, 80.0, 8, "Inventory, Tanko 40 (tank40_inventory)"),
)
BOX_COST, BOX_MASS = 500, 10.0

#: Windows (in bytes from the reference) that are searched for the slot count.
FROM_COST = (-96, 600)
FROM_END = (-600, 0)

#: A slot count must be plausible.
SLOT_MIN, SLOT_MAX = 0, 64

#: Where a table goes inside the pak when its source path is not recognisable.
DEFAULT_PAK_DIR = "MotorTown/Content/DataAsset/VehicleParts"


class PatchError(RuntimeError):
    """Raised when a table does not look like a Motor Town part table."""


# ---------------------------------------------------------------- row model


@dataclass
class Row:
    index: int
    start: int
    end: int
    data: bytes

    def __len__(self) -> int:
        return len(self.data)

    def i32(self, local: int) -> int | None:
        if local < 0 or local + 4 > len(self.data):
            return None
        return struct.unpack_from("<i", self.data, local)[0]

    def printable(self, minimum: int = 6) -> list[str]:
        out: list[str] = []
        run = bytearray()
        for byte in self.data:
            if 32 <= byte < 127:
                run.append(byte)
            else:
                if len(run) >= minimum:
                    out.append(run.decode("ascii"))
                run.clear()
        if len(run) >= minimum:
            out.append(run.decode("ascii"))
        return out


@dataclass
class Table:
    path: str          # .uexp path on disk
    uasset: str        # matching .uasset, or "" when absent
    data: bytes        # original bytes
    rows: list[Row] = field(default_factory=list)

    @property
    def name(self) -> str:
        return os.path.basename(self.path)


def table_row_count(data: bytes) -> int:
    if len(data) < ROW_DATA_OFFSET:
        raise PatchError("file too small for a DataTable .uexp")
    count = struct.unpack_from("<i", data, ROW_COUNT_OFFSET)[0]
    if not 1 <= count <= 5000:
        raise PatchError(f"implausible row count {count}")
    return count


def split_rows(data: bytes) -> list[Row]:
    """Split a cooked DataTable .uexp into rows, verified against the header."""
    starts: set[int] = set()
    for marker in ROW_MARKER_CANDIDATES:
        position = data.find(marker, ROW_DATA_OFFSET)
        while position >= 0:
            if position - 8 >= ROW_DATA_OFFSET:
                starts.add(position - 8)
            position = data.find(marker, position + 1)

    ordered = [ROW_DATA_OFFSET] + [start for start in sorted(starts) if start != ROW_DATA_OFFSET]
    count = table_row_count(data)
    if len(ordered) != count:
        # Some shipped tables declare more rows than they physically carry a
        # boundary for (Engines in 0.7.20 says 37, has 36).  Boundaries are what
        # the patcher needs, so trust them -- the header is only a sanity check.
        if not 1 <= len(ordered) <= 5000:
            raise PatchError(f"row boundaries look wrong ({len(ordered)} rows)")
        if abs(len(ordered) - count) > max(2, count // 20):
            raise PatchError(
                f"header says {count} rows, row boundaries give {len(ordered)}; "
                "not a table this tool knows"
            )

    rows: list[Row] = []
    for index, start in enumerate(ordered):
        end = ordered[index + 1] if index + 1 < len(ordered) else len(data)
        rows.append(Row(index, start, end, data[start:end]))
    return rows


# ------------------------------------------------------------- field search


@dataclass
class Anchor:
    table: Table
    row: Row
    cost_local: int      # offset of Cost inside the row
    cost: int
    mass: float
    slots: int           # published slot count
    label: str


def find_anchors(tables: Sequence[Table]) -> list[Anchor]:
    signatures = [
        (cost, mass, slots, label, struct.pack("<if", cost, mass))
        for cost, mass, slots, label in KNOWN_PARTS
    ]
    anchors: list[Anchor] = []
    for table in tables:
        for row in table.rows:
            for cost, mass, slots, label, signature in signatures:
                position = row.data.find(signature)
                while position >= 0:
                    anchors.append(Anchor(table, row, position, cost, mass, slots, label))
                    position = row.data.find(signature, position + 1)
    return anchors


@dataclass(frozen=True)
class Frame:
    """A candidate position, expressed relative to its anchor."""

    name: str   # "cost", "end" or "start"
    delta: int

    def local(self, anchor: Anchor) -> int:
        if self.name == "cost":
            return anchor.cost_local + self.delta
        if self.name == "end":
            return len(anchor.row) + self.delta
        return self.delta

    def __str__(self) -> str:
        return f"{self.name}{self.delta:+d}"


def search_windows(rows: Sequence[Row]) -> dict[str, range]:
    longest = max((len(row) for row in rows), default=0)
    return {
        "cost": range(FROM_COST[0], FROM_COST[1] + 1),
        "end": range(FROM_END[0], FROM_END[1] + 1),
        "start": range(0, max(longest - 3, 0)),
    }


def candidate_frames(anchors: Sequence[Anchor], rows: Sequence[Row]) -> list[Frame]:
    """Every (frame, delta) that reads all published slot counts back."""
    good: list[Frame] = []
    for name, window in search_windows(rows).items():
        for delta in window:
            frame = Frame(name, delta)
            if all(a.row.i32(frame.local(a)) == a.slots for a in anchors):
                good.append(frame)
    return good


def slot_like_row_count(
    frame: Frame, tables: Sequence[Table], anchors: Sequence[Anchor]
) -> int:
    """Rows where this frame reads something a slot count could plausibly be.

    A real field is a small integer in *every* row of the struct; a coincidence
    is not, so this breaks ties in the right direction.
    """
    by_table: dict[int, Anchor] = {}
    for anchor in anchors:
        by_table.setdefault(id(anchor.table), anchor)
    sane = 0
    for table in tables:
        reference = by_table.get(id(table))
        if reference is None:
            continue
        for row in table.rows:
            probe = Anchor(table, row, reference.cost_local, 0, 0.0, 0, "")
            value = row.i32(frame.local(probe))
            if value is not None and SLOT_MIN <= value <= SLOT_MAX:
                sane += 1
    return sane


def detect_frame(tables: Sequence[Table], anchors: Sequence[Anchor]) -> Frame:
    if len({(a.cost, round(a.mass, 3), a.slots) for a in anchors}) < 3:
        raise PatchError(
            "need the boxes plus at least one more published part ($200/3 kg or "
            "$3000/80 kg) before NumSlots can be located; found "
            + (", ".join(sorted({f"${a.cost}/{a.mass:g}kg" for a in anchors})) or "none")
        )
    rows = [row for table in tables for row in table.rows]
    candidates = candidate_frames(anchors, rows)
    if not candidates:
        raise PatchError(
            "no position reads back the published slot counts ("
            + ", ".join(sorted({str(a.slots) for a in anchors}))
            + "); the layout differs from the known one -- run --report and send "
            "the output to the mod author"
        )
    if len(candidates) == 1:
        return candidates[0]

    scored = sorted(
        ((slot_like_row_count(f, tables, anchors), -abs(f.delta), f) for f in candidates),
        key=lambda item: (item[0], item[1], str(item[2])),
        reverse=True,
    )
    if scored[0][0] == scored[1][0]:
        raise PatchError(
            "slot-count position is ambiguous ("
            + ", ".join(str(f) for f in candidates)
            + "); run --report and send the output to the mod author"
        )
    return scored[0][2]


# ------------------------------------------------------------------ patcher


@dataclass
class PatchResult:
    table: str
    rows: int
    frame: Frame | None = None
    patched_rows: list[int] = field(default_factory=list)
    changed_bytes: int = 0
    size_before: int = 0
    size_after: int = 0


def table_is_consistent(table: Table, frame: Frame, reference: Anchor) -> tuple[bool, float]:
    """Does ``frame`` look like a slot-count field in **this** table?

    Every row of a part table shares the struct layout, so a real slot-count
    field holds a small integer in nearly every row.  A frame borrowed from
    another table that happens to land elsewhere here would read costs, indices
    or text bytes instead, and fail this test -- which is what keeps the tool
    from corrupting a table whose layout differs.
    """
    if not table.rows:
        return False, 0.0
    sane = 0
    for row in table.rows:
        probe = Anchor(table, row, reference.cost_local, 0, 0.0, 0, "")
        value = row.i32(frame.local(probe))
        if value is not None and SLOT_MIN <= value <= SLOT_MAX:
            sane += 1
    ratio = sane / len(table.rows)
    return ratio >= 0.9, ratio


def patch_table(
    table: Table,
    frame: Frame,
    slots: int,
    *,
    cost: int | None = None,
) -> tuple[bytes, PatchResult]:
    boxes = [
        a for a in find_anchors([table])
        if a.cost == BOX_COST and abs(a.mass - BOX_MASS) < 1e-6
    ]
    if len(boxes) != 2:
        raise PatchError(f"expected two box rows, found {len(boxes)}")

    buffer = bytearray(table.data)
    for anchor in boxes:
        struct.pack_into("<i", buffer, anchor.row.start + frame.local(anchor), slots)
        if cost is not None:
            struct.pack_into("<i", buffer, anchor.row.start + anchor.cost_local, cost)

    # Re-parse: the split must be identical and the new values must read back.
    check = split_rows(bytes(buffer))
    if len(check) != len(table.rows) or any(
        len(a) != len(b) for a, b in zip(table.rows, check)
    ):
        raise PatchError("row layout changed while patching; aborting")
    result = PatchResult(table.name, len(check), frame,
                         size_before=len(table.data), size_after=len(buffer))
    for anchor in boxes:
        new_row = check[anchor.row.index]
        probe = Anchor(table, new_row, anchor.cost_local, 0, 0.0, 0, "")
        if new_row.i32(frame.local(probe)) != slots:
            raise PatchError(f"row #{new_row.index} does not read back {slots}")
        if cost is not None and new_row.i32(anchor.cost_local) != cost:
            raise PatchError(f"row #{new_row.index} cost does not read back {cost}")
        result.patched_rows.append(new_row.index)
    result.changed_bytes = sum(1 for old, new in zip(table.data, buffer) if old != new)
    return bytes(buffer), result


def describe(table: Table) -> str:
    lines = [f"rows: {len(table.rows)}"]
    for row in table.rows:
        name_idx, name_num = struct.unpack_from("<ii", row.data, 0)
        lines.append(
            f"  #{row.index:02d} @{row.start:6d} len={len(row):4d} "
            f"fname=({name_idx},{name_num}) " + " | ".join(row.printable()[:3])
        )
    return "\n".join(lines)


# -------------------------------------------------------------------- files


def load_tables(root: str) -> tuple[list[Table], list[str]]:
    tables: list[Table] = []
    problems: list[str] = []
    for directory, _dirs, files in os.walk(root):
        for name in sorted(files):
            if not name.lower().endswith(".uexp"):
                continue
            path = os.path.join(directory, name)
            uasset = os.path.splitext(path)[0] + ".uasset"
            with open(path, "rb") as handle:
                data = handle.read()
            table = Table(path, uasset if os.path.isfile(uasset) else "", data)
            try:
                table.rows = split_rows(data)
            except PatchError as error:
                problems.append(f"{name}: {error}")
                continue
            tables.append(table)
    return tables, problems


def pak_path_for(uexp_path: str) -> str:
    normalised = uexp_path.replace("\\", "/")
    marker = "/MotorTown/Content/"
    if marker in normalised:
        return normalised.split(marker, 1)[1]
    return "/".join([DEFAULT_PAK_DIR, os.path.basename(normalised)])


def stage_and_pack(
    outputs: Sequence[tuple[Table, bytes]],
    output_pak: str,
    work_dir: str,
    version: str,
) -> str:
    if build_pak is None:
        raise PatchError("build_pak.py (and repak) are unavailable")
    staging = os.path.join(work_dir, "staging")
    if os.path.isdir(staging):
        shutil.rmtree(staging)
    for table, data in outputs:
        target_dir = os.path.join(staging, os.path.dirname(pak_path_for(table.path)))
        os.makedirs(target_dir, exist_ok=True)
        if table.uasset:
            shutil.copy2(table.uasset, os.path.join(target_dir, os.path.basename(table.uasset)))
        with open(os.path.join(target_dir, table.name), "wb") as handle:
            handle.write(data)
    os.makedirs(os.path.dirname(os.path.abspath(output_pak)), exist_ok=True)
    if build_pak.build(staging, output_pak, None, version, False) != 0:
        raise PatchError(f"pak build failed for {output_pak}")
    return output_pak


# --------------------------------------------------------------------- main


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Patch Motor Town Utility Boxes to more slots and pack a _P.pak",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument("--src", default=None,
                        help="folder with the extracted DataAsset tables (searched)")
    parser.add_argument("--game", default=None,
                        help="Motor Town install folder; extract the tables from its "
                             "pak directly (needs repak, no FModel)")
    parser.add_argument("--game-auto", action="store_true",
                        help="find the Motor Town install yourself (Steam libraries)")
    parser.add_argument("--slots", type=int, default=20, help="slots per box (default 20)")
    parser.add_argument("--cost", type=int, default=None, help="override the box price")
    parser.add_argument("--out", default="UtilityBox_P.pak", help="output pak path")
    parser.add_argument("--work", default=None, help="staging directory")
    parser.add_argument("--version", default="V11", help="pak version (default V11)")
    parser.add_argument("--report", action="store_true",
                        help="print what was parsed, write nothing")
    args = parser.parse_args(argv)

    work_dir = args.work or tempfile.mkdtemp(prefix="mtbox-")
    os.makedirs(work_dir, exist_ok=True)

    src = args.src
    if args.game or args.game_auto:
        src = os.path.join(work_dir, "vanilla")
        import extract_tables
        try:
            game = extract_tables.find_game(args.game)
        except SystemExit as error:
            message = str(error)
            if message.startswith("error: "):
                message = message[len("error: "):]
            print(message, file=sys.stderr)
            return 2
        print(f"reading the part tables from {game} ...")
        if extract_tables.main(["--game", game, "--out", src]) != 0:
            return 1
    if not src:
        print("error: pass --game (read the tables from your install) or --src "
              "(a folder with the extracted DataAsset tables)", file=sys.stderr)
        return 2
    if not os.path.isdir(src):
        print(f"error: {src} is not a directory", file=sys.stderr)
        return 2

    tables, problems = load_tables(src)
    print(f"tables parsed: {len(tables)}")
    for problem in problems:
        print(f"  not a part table: {problem}")

    boxes_in = [
        table for table in tables
        if any(a.cost == BOX_COST and abs(a.mass - BOX_MASS) < 1e-6
               for a in find_anchors([table]))
    ]
    if not boxes_in:
        print("error: no table under --src holds inventory_01/inventory_02 "
              f"(${BOX_COST}, {BOX_MASS:g} kg). Extract "
              "MotorTown/Content/DataAsset from your install and point --src at it",
              file=sys.stderr)
        return 1
    print(f"tables with the Utility Boxes: {[t.name for t in boxes_in]}")

    anchors = find_anchors(tables)
    print("published anchors:")
    for anchor in anchors:
        print(f"  {anchor.table.name} row #{anchor.row.index}: "
              f"${anchor.cost} {anchor.mass:g}kg -> {anchor.slots} slots  [{anchor.label}]")

    if args.report:
        for table in boxes_in:
            print(f"\n== {table.path}")
            print(describe(table))
        rows = [row for table in tables for row in table.rows]
        candidates = candidate_frames(anchors, rows)
        print("\ncandidate positions: " + (", ".join(str(f) for f in candidates) or "none"))
        print("report mode: nothing written")
        return 0 if candidates else 1

    if args.slots == 5:
        print("error: --slots 5 is the vanilla value, nothing to patch", file=sys.stderr)
        return 1

    try:
        frame = detect_frame(tables, anchors)
    except PatchError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    print(f"\nNumSlots located at {frame}")

    outputs: list[tuple[Table, bytes]] = []
    failures = 0
    for table in boxes_in:
        reference = next(a for a in anchors if a.table is table)
        consistent, ratio = table_is_consistent(table, frame, reference)
        if not consistent:
            print(f"  {table.name}: skipped -- {frame} is not a slot count in this "
                  f"table ({ratio:.0%} of rows); its layout differs from the "
                  f"table the field was located in", file=sys.stderr)
            failures += 1
            continue
        try:
            data, result = patch_table(table, frame, args.slots, cost=args.cost)
        except PatchError as error:
            print(f"  {table.name}: {error}", file=sys.stderr)
            failures += 1
            continue
        print(f"  {table.name}: rows {result.patched_rows} -> {args.slots} slots, "
              f"{result.changed_bytes} bytes changed, "
              f"size {result.size_before}->{result.size_after}")
        outputs.append((table, data))

    if failures or not outputs:
        print("error: nothing was patched", file=sys.stderr)
        return 1

    try:
        built = stage_and_pack(outputs, args.out, work_dir, args.version)
    except PatchError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    print(f"\nbuilt {built} ({os.path.getsize(built)} bytes) "
          f"from {len(outputs)} table(s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
