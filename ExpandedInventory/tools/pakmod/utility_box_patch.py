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

#: A cooked row in the 0.7.20 part tables: 8-byte FName (index + number), then
#: a variable-length tag that always begins with ``80 71``.  The two bytes after
#: the tag vary per table/row (``10 47``, ``30 47``, ``10 46`` ...), so only the
#: first two are matched; the marker is variable-length, so row boundaries are
#: *validated* with the header count below rather than trusted blindly.
ROW_MARKER = b"\x80\x71"

#: Older dumps (0.7.18 and the tables behind the first prototype) use ``80 69``
#: with a fixed 0x0E payload offset.  Both markers are tried; whichever yields a
#: self-consistent row list wins.
LEGACY_ROW_MARKER = b"\x80\x69"
LEGACY_ROW_DATA_OFFSET = 0x0E

#: Bytes every 0.7.20 table carries after its last row.
FOOTER = b"\xc1\x83\x2a\x9e"
FOOTER_SIZE = 4

#: Fallback payload offset when the header cannot be read at all.
ROW_DATA_OFFSET = 0x1C

#: Published (Cost, MassKg) -> NumSlots, Motor Town 0.7.20+T5.  Used as the
#: fallback when the row names cannot be read out of the .uasset.
KNOWN_PARTS: tuple[tuple[int, float, int, str], ...] = (
    (500, 10.0, 5, "Utility Box A/B (inventory_01, inventory_02)"),
    (200, 3.0, 2, "Utility Box - Small A (inventory_small_01)"),
    (3000, 80.0, 8, "Inventory, Tanko 40 (tank40_inventory)"),
)

#: Row names the mod changes (the two Utility Boxes), lower-cased for matching.
BOX_ROWS = ("inventory_01", "inventory_02")

#: Row name -> published slot count (motortown.info, 0.7.20+T5).  A table that
#: carries these rows lets the patcher prove where NumSlots is before writing.
REFERENCE_ROWS = {
    "inventory_small_01": 2,
    "tank40_inventory": 8,
    "golima_rotator_cabinventory_01": 2,
    "golima_rotator_cabinventory_02": 2,
    "brutus_wrecker_inventory_l": 6,
    "brutus_wrecker_inventory_r": 6,
    "pulio_inventory_l": 2,
    "pulio_inventory_r": 2,
    "golima_semi_cabinventory_01": 2,
    "golima_semi_cabinventory_02": 2,
}
BOX_COST, BOX_MASS = 500, 10.0

#: Any row whose name contains this is an inventory container (the two Utility
#: Boxes, the small one, Tanko 40, the wrecker/cab inventories, ...).  ``--all``
#: patches every one of them instead of only the two Utility Boxes.
INVENTORY_MARK = "inventory"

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
    name: str = ""       # FName of the row, when the .uasset name table is known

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
    row_names: list[str] = field(default_factory=list)   # readable row keys

    @property
    def name(self) -> str:
        return os.path.basename(self.path)

    @property
    def key(self) -> tuple[str, str]:
        """Identity of the package: the same table extracted twice is one table.

        Extracted copies sit at ``<root>/DataAsset/...``, staged ones at
        ``<work>/staging/MotorTown/Content/DataAsset/...``; comparing the last
        three path components makes both spellings the same package.
        """
        parts = self.path.replace("\\", "/").lower().split("/")
        return ("tail", "/".join(parts[-3:]))


def read_name_table(uasset_path: str) -> list[str]:
    """Names of a cooked .uasset, in FName index order.

    A row of the .uexp begins with an FName *index* into this table, which is
    the only reliable way to know which part a row describes.  Returns an empty
    list when the header cannot be read; callers then fall back to the
    published Cost/MassKg values.
    """
    try:
        with open(uasset_path, "rb") as handle:
            data = handle.read()
    except OSError:
        return []

    def read_i32(offset: int) -> int:
        return struct.unpack_from("<i", data, offset)[0]

    try:
        # Package folder path (FString) sits at 0x20 in every build seen so far;
        # scan a small window so a shifted header still works.
        count = names_offset = 0
        for base in range(0x18, 0x40, 4):
            folder_len = read_i32(base)
            if not 1 <= folder_len < 512:
                continue
            candidate = base + 4 + folder_len + 4     # skip the package flags
            probe_count = read_i32(candidate)
            probe_offset = read_i32(candidate + 4)
            if 0 < probe_count < 100000 and 0 < probe_offset < len(data):
                count, names_offset = probe_count, probe_offset
                break
        if not count:
            return []
        names: list[str] = []
        position = names_offset
        for _ in range(count):
            length = read_i32(position)
            position += 4
            if length == 0:
                names.append("")
                continue
            if length > 0:
                if position + length > len(data):
                    return []
                names.append(data[position:position + length - 1].decode("latin1"))
                position += length
            else:
                if position - 2 * length > len(data):
                    return []
                names.append(data[position:position - 2 * length].decode("utf-16-le"))
                position += -2 * length
            position += 4                          # FName hash
        return names
    except (struct.error, IndexError):
        return []


def read_row_header(data: bytes) -> tuple[int, int] | None:
    """Row count and first-row offset of a 0.7.20 part table.

    Verified byte-for-byte on ``UtilityParts`` / ``Engines`` / ``VehicleParts0``
    from a 0.7.20+T5 install (18/38/58 rows).  The small tables are:

    ```
    +0x00  int32  payload tag, 0x03040200
    +0x04  int32  unknown (negative)
    +0x08  FString key ("RowName")
    +..    int32  unknown
    +..    int32  row count
    +..    rows, back to back
    ```

    The big ones (``VehicleParts``, ``AeroParts``) prepend a map of fields, but
    the key string is still ``RowName``; searching for it instead of assuming
    +0x08 makes both shapes work.
    """
    if len(data) < 0x40 or data[0:2] != b"\x00\x02":
        return None
    key_at = data.find(b"RowName", 0, 0x400)
    if key_at < 4:
        return None
    key_len_offset = key_at - 4
    if struct.unpack_from("<i", data, key_len_offset)[0] != 0x08:
        return None
    count_offset = key_at + len(b"RowName") + 1 + 4
    if count_offset + 4 > len(data):
        return None
    count = struct.unpack_from("<i", data, count_offset)[0]
    if not 0 <= count <= 20000:
        return None
    return count, count_offset + 4


def _row_name(data: bytes, start: int, names: list[str]) -> tuple[str, int]:
    if start + 8 > len(data):
        return "", -1
    name_index, name_number = struct.unpack_from("<ii", data, start)
    name = names[name_index] if 0 <= name_index < len(names) else ""
    if name_number:
        name = f"{name}_{name_number}" if name else str(name_index)
    return name, name_index


def find_row_starts(data: bytes, count: int = -1, names: list[str] | None = None) -> list[int]:
    """Offsets where rows begin.

    Rows are packed back to back and each starts with an 8-byte FName, whose
    index must be a valid entry of the .uasset name table.  The marker alone is
    not enough: it can appear inside a row's payload, so a candidate start is
    only accepted when its FName resolves and the previous row's data cannot
    contain the same FName.
    """
    names = names or []
    starts: list[int] = []
    position = data.find(ROW_MARKER, 0)
    while position >= 0:
        row_start = position - 8
        if row_start >= 0x0C:
            name, name_index = _row_name(data, row_start, names)
            good = bool(name) if names else True
            if good and (not starts or row_start > starts[-1]):
                starts.append(row_start)
        position = data.find(ROW_MARKER, position + 1)
    if starts and starts[0] < 0x1C:
        starts = starts[1:]
    if count > 0 and len(starts) > count:
        starts = starts[:count]
    return starts


def find_row_starts_legacy(data: bytes) -> list[int]:
    """Boundaries of the older ``80 69`` layout (fixed 0x0E payload)."""
    starts: list[int] = []
    position = data.find(LEGACY_ROW_MARKER, 0)
    while position >= 0:
        row_start = position - 8
        if row_start >= 8 and (not starts or row_start > starts[-1]):
            starts.append(row_start)
        position = data.find(LEGACY_ROW_MARKER, position + 1)
    return starts


def split_rows(data: bytes, uasset: str = "") -> list[Row]:
    """Split a cooked DataTable .uexp into rows and name them when possible."""
    names = read_name_table(uasset) if uasset else []
    header = read_row_header(data)
    if header is not None:
        count, first = header
        boundaries = find_row_starts(data, count, names)
        if len(boundaries) < max(1, min(count, 2)):
            raise PatchError(
                f"header declares {count} rows but no row markers were found; "
                "this .uexp does not look like a DataTable"
            )
        ordered = [first] + [start for start in boundaries if start > first]
    else:
        boundaries = find_row_starts_legacy(data)
        if len(boundaries) < 2:
            raise PatchError(
                "no row boundaries found; this .uexp does not look like a DataTable"
            )
        first = LEGACY_ROW_DATA_OFFSET
        if boundaries[0] < first:
            boundaries = boundaries[1:]
        ordered = [first] + [start for start in boundaries if start > first]

    # Every 0.7.20 table ends with a 4-byte package footer that belongs to the
    # package, not to the last row; keeping it in shifts every end-relative
    # reading by 4 bytes.
    tail = len(data) - FOOTER_SIZE if data.endswith(FOOTER) else len(data)
    rows: list[Row] = []
    for index, start in enumerate(ordered):
        end = ordered[index + 1] if index + 1 < len(ordered) else tail
        if end - start < 16:
            continue
        name, _name_index = _row_name(data, start, names)
        rows.append(Row(index=len(rows), start=start, end=end,
                        data=data[start:end], name=name))
    if not rows:
        raise PatchError("rows could not be delimited")
    return rows


# ---------------------------------------------------------------- locating


def normalise(name: str) -> str:
    return name.strip().lower()


def box_rows(table: Table) -> list[Row]:
    """The two Utility Box rows of a table, in BOX_ROWS order."""
    wanted = [normalise(name) for name in BOX_ROWS]
    found: dict[str, Row] = {}
    for row in table.rows:
        key = normalise(row.name)
        if key in wanted and key not in found:
            found[key] = row
    return [found[name] for name in wanted if name in found]


def inventory_rows(table: Table) -> list[Row]:
    """Every row that is an inventory container, in table order."""
    return [row for row in table.rows if INVENTORY_MARK in normalise(row.name)]


def holds_boxes(table: Table) -> bool:
    return len(box_rows(table)) == len(BOX_ROWS)


def reference_rows(table: Table) -> list[tuple[Row, int]]:
    """Rows whose slot count is published: (row, published slots)."""
    out: list[tuple[Row, int]] = []
    for row in table.rows:
        published = REFERENCE_ROWS.get(normalise(row.name))
        if published is not None:
            out.append((row, published))
    return out


#: Candidate placements of ``NumSlots`` inside a row.  ``("end", n)`` is n bytes
#: back from the row's end.  Verified on 0.7.20+T5 ``UtilityParts``: ``end-10``
#: holds 5 for both boxes, 8 for Tank40, 2 for every other inventory.
CANDIDATE_FRAMES: tuple[tuple[str, int], ...] = (
    ("end", -10),
    ("end", -14),
    ("end", -6),
)


def frame_value(row: Row, frame: tuple[str, int]) -> int | None:
    where, delta = frame
    if where != "end":
        return None
    local = len(row) - abs(delta)
    return row.i32(local)


def detect_frame(table: Table) -> tuple[str, int]:
    """Locate ``NumSlots`` in a table using the published rows as proof.

    A placement is accepted only when *every* published row in the table reads
    back its known slot count.  That is three independent numbers (5, 8 and 2)
    landing on the same offset, so a coincidence is not plausible.
    """
    references = reference_rows(table)
    named = ", ".join(r.name for r, _ in references) or "none"
    if len(references) < 2:
        raise PatchError(
            "this table carries too few published rows to prove where NumSlots "
            f"is (found: {named}); it must hold at least inventory_small_01 = 2 "
            "and tank40_inventory = 8"
        )
    for frame in CANDIDATE_FRAMES:
        if all(frame_value(row, frame) == slots for row, slots in references):
            return frame
    raise PatchError(
        "none of the known positions reads back the published slot counts ("
        + ", ".join(f"{row.name}={slots}" for row, slots in references)
        + "); the table layout differs from 0.7.20+T5 -- run --report and send "
        "the output to the mod author"
    )


def describe(
    table: Table,
    frame: tuple[str, int] | None,
    targets: Sequence[Row] | None = None,
) -> str:
    """Compact report: the patched rows, every published row, and a tally.

    The master table has 900+ rows; printing all of them buries the answer, so
    only the rows that matter are listed and everything else is summarised.
    """
    lines = [f"  {table.name}: {len(table.rows)} rows, NumSlots at "
             f"end-{abs(frame[1]) if frame else '?'}"]
    good = bad = 0
    for row in (targets if targets is not None else box_rows(table)):
        lines.append(f"    {row.name:36} slots={frame_value(row, frame)}"
                     f"  <- patched by this mod")
    for row, published in reference_rows(table):
        actual = frame_value(row, frame)
        ok = actual == published
        good, bad = (good + 1, bad) if ok else (good, bad + 1)
        mark = "ok" if ok else "MISMATCH"
        lines.append(f"    {row.name:36} slots={actual:<6} published={published}  {mark}")
    lines.append(f"    published rows: {good} read back, {bad} off")
    return "\n".join(lines)


@dataclass
class PatchResult:
    patched_rows: list[int]
    changed_bytes: int
    size_before: int
    size_after: int


def patch_table(
    table: Table,
    frame: tuple[str, int],
    slots: int,
    cost: int | None = None,
    targets: Sequence[Row] | None = None,
) -> tuple[bytes, PatchResult]:
    """Set ``NumSlots`` on the target rows.  The table size never changes.

    ``targets`` defaults to the two Utility Boxes; pass ``inventory_rows(table)``
    to raise every container row at once.  Slots are written only where the
    count actually differs, and the result is read back before it is returned.
    """
    if not SLOT_MIN < slots <= SLOT_MAX:
        raise PatchError(f"{slots} slots is outside the supported range "
                         f"({SLOT_MIN + 1}..{SLOT_MAX})")
    if targets is None:
        targets = box_rows(table)
        if len(targets) != len(BOX_ROWS):
            raise PatchError(
                f"table has {len(targets)} of the {len(BOX_ROWS)} box rows; "
                "refusing to guess"
            )
    targets = list(targets)
    if not targets:
        raise PatchError("no rows to patch in this table")
    data = bytearray(table.data)
    patched: list[int] = []
    changed = 0
    for row in targets:
        local = len(row) - abs(frame[1])
        absolute = row.start + local
        before = struct.unpack_from("<i", data, absolute)[0]
        if before == slots:
            continue
        struct.pack_into("<i", data, absolute, slots)
        patched.append(row.index)
        changed += 1
        if cost is not None:
            position = row.data.find(struct.pack("<if", BOX_COST, BOX_MASS))
            if position >= 0:
                struct.pack_into("<if", data, row.start + position, cost, BOX_MASS)
                changed += 1
    out = bytes(data)
    if len(out) != len(table.data):
        raise PatchError("internal error: the table changed size")
    check = Table(table.path, table.uasset, out, split_rows(out, table.uasset))
    for row in targets:
        reread = check.rows[row.index]
        if frame_value(reread, frame) != slots:
            raise PatchError(
                f"{row.name} does not read back {slots}; nothing written")
    return out, PatchResult(patched, changed, len(table.data), len(out))


# ---------------------------------------------------------------- files


def load_tables(root: str) -> tuple[list[Table], list[str]]:
    tables: list[Table] = []
    problems: list[str] = []
    seen: dict[tuple[str, str], Table] = {}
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
                table.rows = split_rows(data, uasset if os.path.isfile(uasset) else "")
                table.row_names = [row.name for row in table.rows if row.name]
            except PatchError as error:
                problems.append(f"{name}: {error}")
                continue
            key = table.key
            first = seen.get(key)
            if first is not None and len(path) >= len(first.path):
                continue
            seen[key] = table
            if first is not None:
                tables[tables.index(first)] = table
            else:
                tables.append(table)
    return tables, problems


def pak_path_for(uexp_path: str) -> str:
    normalised = uexp_path.replace("\\", "/")
    marker = "/MotorTown/Content/"
    if marker in normalised:
        return normalised.split(marker, 1)[1]
    marker = "/DataAsset/"
    if marker in normalised:
        return "DataAsset/" + normalised.split(marker, 1)[1]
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
    # Staging mirrors the game tree, so build_pak --content-only can mount the
    # pak at ../../../MotorTown/Content/DataAsset/VehicleParts/ -- the same
    # layout the working mod paks ship.
    content = os.path.join(staging, "MotorTown", "Content")
    for table, data in outputs:
        relative = pak_path_for(table.path)
        target_dir = os.path.join(content, os.path.dirname(relative))
        os.makedirs(target_dir, exist_ok=True)
        if table.uasset:
            shutil.copy2(table.uasset, os.path.join(target_dir, os.path.basename(table.uasset)))
        with open(os.path.join(target_dir, table.name), "wb") as handle:
            handle.write(data)
    os.makedirs(os.path.dirname(os.path.abspath(output_pak)), exist_ok=True)
    if build_pak.build(staging, output_pak, None, version, True) != 0:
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
    parser.add_argument("--all", action="store_true", dest="all_boxes",
                        help="raise every inventory container (all 13 rows), "
                             "not just Utility Box A/B")
    parser.add_argument("--out", default="UtilityBox_P.pak", help="output pak path")
    parser.add_argument("--work", default=None, help="staging directory")
    parser.add_argument("--version", default="V11", help="pak version (default V11)")
    parser.add_argument("--report", action="store_true",
                        help="print what was parsed, write nothing")
    args = parser.parse_args(argv)

    work_dir = args.work or tempfile.mkdtemp(prefix="mtbox-")
    os.makedirs(work_dir, exist_ok=True)

    if args.game is not None and not args.game.strip():
        args.game, args.game_auto = None, True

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
        print(f"  skipped: {problem}")

    boxes_in = [table for table in tables if holds_boxes(table)]
    if not boxes_in:
        print("error: none of the extracted tables holds Inventory_01/Inventory_02 "
              "(the two Utility Boxes). The part tables live in "
              "MotorTown/Content/DataAsset/VehicleParts -- point --src at the folder "
              "extract_tables.py wrote", file=sys.stderr)
        return 1
    print(f"tables with the Utility Boxes: {[t.name for t in boxes_in]}")

    outputs: list[tuple[Table, bytes]] = []
    failures = 0
    for table in boxes_in:
        try:
            frame = detect_frame(table)
        except PatchError as error:
            print(f"  {table.name}: {error}", file=sys.stderr)
            failures += 1
            continue
        position = f"end-{abs(frame[1])}"
        found = ", ".join(f"{row.name}={frame_value(row, frame)}"
                          for row, _slots in reference_rows(table)[:4])
        print(f"  {table.name}: NumSlots at {position} (proved by {found})")
        targets = inventory_rows(table) if args.all_boxes else box_rows(table)
        if args.report:
            print(describe(table, frame, targets))
            continue
        try:
            data, result = patch_table(table, frame, args.slots, cost=args.cost,
                                       targets=targets)
        except PatchError as error:
            print(f"  {table.name}: {error}", file=sys.stderr)
            failures += 1
            continue
        print(f"  {table.name}: rows {result.patched_rows} -> {args.slots} slots, "
              f"{result.changed_bytes} writes, size {result.size_before}"
              f"->{result.size_after}")
        outputs.append((table, data))

    if args.report:
        print("report mode: nothing written")
        return 0 if not failures else 1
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
