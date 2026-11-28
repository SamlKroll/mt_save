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

#: A cooked row starts with its 8-byte FName and then a marker.  The bytes
#: after ``80 69`` differ between tables (0x10/0x30 for flag byte, 0x0e/0x0c for
#: the next one), so only the first two bytes are matched and the row start is
#: taken 8 bytes before the marker.
ROW_MARKER = b"\x80\x69"

#: Rows of a DataTable .uexp start right after the package payload header.  The
#: exact value moves between builds (0x0E in 0.7.18 dumps), so it is learned
#: from the first row boundary instead of assumed.
ROW_DATA_OFFSET = 0x0E

#: Published (Cost, MassKg) -> NumSlots, Motor Town 0.7.20+T5.  Used as the
#: fallback when the row names cannot be read out of the .uasset.
KNOWN_PARTS: tuple[tuple[int, float, int, str], ...] = (
    (500, 10.0, 5, "Utility Box A/B (inventory_01, inventory_02)"),
    (200, 3.0, 2, "Utility Box - Small A (inventory_small_01)"),
    (3000, 80.0, 8, "Inventory, Tanko 40 (tank40_inventory)"),
)

#: Row names the mod changes, and the row names that make a table interesting.
BOX_ROWS = ("inventory_01", "inventory_02")
REFERENCE_ROWS = {
    # row name -> published slot count (motortown.info, 0.7.20+T5)
    "inventory_small_01": 2,
    "tank40_inventory": 8,
    "golima_rotator_cabinventory_02": 2,
}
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


def find_row_starts(data: bytes) -> list[int]:
    """Offsets where rows begin, from the row markers in the payload.

    Rows are packed back to back, so the first boundary is the end of the
    package header and the rest sit 8 bytes before their marker.
    """
    starts: list[int] = []
    position = data.find(ROW_MARKER, 0)
    while position >= 0:
        row_start = position - 8
        if row_start >= 8 and (not starts or row_start > starts[-1]):
            starts.append(row_start)
        position = data.find(ROW_MARKER, position + 1)
    return starts


def split_rows(data: bytes, uasset: str = "") -> list[Row]:
    """Split a cooked DataTable .uexp into rows and name them when possible."""
    names = read_name_table(uasset) if uasset else []
    boundaries = find_row_starts(data)
    if len(boundaries) < 2:
        raise PatchError(
            "no row boundaries found; this .uexp does not look like a DataTable"
        )
    # The first row starts at the end of the package header: the first marker
    # is the *second* row's, so take the header end from the payload.
    first = ROW_DATA_OFFSET
    if boundaries[0] < first:
        boundaries = boundaries[1:]
    ordered = [first] + [start for start in boundaries if start > first]
    # Drop the trailing partial row if the last boundary sits in the footer.
    rows: list[Row] = []
    for index, start in enumerate(ordered):
        end = ordered[index + 1] if index + 1 < len(ordered) else len(data)
        if end - start < 16:
            continue
        name_index, name_number = struct.unpack_from("<ii", data, start)
        name = names[name_index] if 0 <= name_index < len(names) else ""
        if name_number:
            name = f"{name}_{name_number}" if name else str(name_index)
        rows.append(Row(index=len(rows), start=start, end=end,
                        data=data[start:end], name=name))
    if not rows:
        raise PatchError("rows could not be delimited")
    return rows


# ------------------------------------------------------------- field search


@dataclass
class Anchor:
    table: "Table"
    row: Row
    cost_local: int      # offset of Cost inside the row, or -1 without Cost
    cost: int
    mass: float
    slots: int           # published slot count
    label: str
    by_name: bool = False

    def local(self, frame: "Frame") -> int:
        if frame.name == "end":
            return len(self.row) + frame.delta
        if frame.name == "cost":
            return self.cost_local + frame.delta if self.cost_local >= 0 else frame.delta
        return frame.delta  # "start"


def find_named_anchors(tables: Sequence["Table"]) -> list[Anchor]:
    """Anchors for rows whose *name* is known (preferred, build independent)."""
    wanted = {name: slots for name, slots in REFERENCE_ROWS.items()}
    for name in BOX_ROWS:
        wanted[name] = 5
    anchors: list[Anchor] = []
    for table in tables:
        for row in table.rows:
            if row.name not in wanted:
                continue
            # Cost is only used by --cost; find it when the published price is
            # there (mods may have changed it), otherwise leave it unknown.
            cost_local = -1
            cost = 0
            for known_cost, known_mass, _slots, _label in KNOWN_PARTS:
                position = row.data.find(struct.pack("<if", known_cost, known_mass))
                if position >= 0:
                    cost_local, cost = position, known_cost
                    break
            if cost_local < 0:
                for known_cost, known_mass, _slots, _label in KNOWN_PARTS:
                    position = row.data.find(struct.pack("<if", known_cost, known_mass))
                    if position >= 0:
                        cost_local = position
                        break
            anchors.append(
                Anchor(table, row, cost_local, cost, 10.0 if cost else 0.0,
                       wanted[row.name], f"{row.name} row", by_name=True)
            )
    return anchors


def find_anchors(tables: Sequence["Table"]) -> list[Anchor]:
    """Anchors for the rows the mod knows by name.

    Names are the only safe handle: ``$500 / 10 kg`` is shared by the boxes and
    by a whole family of tires, so matching on statistics alone patches the
    wrong rows.  A table ships its own name table (``.uasset``), so when the
    names cannot be read the table is skipped rather than guessed at.
    """
    return find_named_anchors(tables)


@dataclass(frozen=True)
class Frame:
    """A candidate position, expressed relative to its anchor."""

    name: str   # "cost", "end" or "start"
    delta: int

    def local(self, anchor: Anchor) -> int:
        return anchor.local(self)

    def __str__(self) -> str:
        return f"{self.name}{self.delta:+d}"


def search_windows(rows: Sequence[Row]) -> dict[str, range]:
    longest = max((len(row) for row in rows), default=0)
    return {
        "end": range(FROM_END[0], FROM_END[1] + 1),
        "start": range(0, max(longest - 3, 0)),
        "cost": range(FROM_COST[0], FROM_COST[1] + 1),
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
            probe = Anchor(table, row, reference.cost_local, 0, 0.0, 0, "",
                           by_name=reference.by_name)
            value = row.i32(probe.local(frame))
            if value is not None and SLOT_MIN <= value <= SLOT_MAX:
                sane += 1
    return sane


def _group_by_table(anchors: Sequence[Anchor]) -> list[list[Anchor]]:
    groups: dict[int, list[Anchor]] = {}
    for anchor in anchors:
        groups.setdefault(id(anchor.table), []).append(anchor)
    return list(groups.values())


def _box_values_agree(group: Sequence[Anchor], frame: Frame) -> bool:
    values = {a.row.i32(frame.local(a)) for a in group}
    return len(values) == 1 and next(iter(values)) is not None and next(iter(values)) >= 1


def detect_frame(tables: Sequence[Table], anchors: Sequence[Anchor]) -> Frame:
    """Locate ``NumSlots`` by letting all reference rows vote.

    Every table names its rows, so an anchor may be published-correct or may
    come from a mod that redefined that row.  A frame is accepted only when it
    reads the published count in *all* box rows and in at least one other
    reference row; ties are broken by how many rows end up slot-like.
    """
    anchors = find_anchors(tables)
    named = any(a.by_name for a in anchors)
    distinct = (
        {a.row.name for a in anchors} if named
        else {(a.cost, round(a.mass, 3)) for a in anchors}
    )
    if len(distinct) < 3:
        found = ", ".join(sorted(str(item) for item in distinct)) or "none"
        raise PatchError(
            "need the boxes plus at least one more published part "
            "(inventory_small_01 = 2 slots, tank40_inventory = 8) before NumSlots "
            f"can be located; found {found}"
        )

    boxes = [a for a in anchors if a.row.name in BOX_ROWS]
    if not boxes:
        raise PatchError(
            "none of the rows the mod changes (inventory_01, inventory_02) were "
            "found; the game files may be a different version -- run --report "
            "and send the output to the mod author"
        )

    reference = [a for a in anchors if a.row.name in REFERENCE_ROWS]
    rows = [row for table in tables for row in table.rows]
    votes: list[tuple[int, Frame]] = []
    for name, window in search_windows(rows).items():
        for delta in window:
            frame = Frame(name, delta)
            # The boxes may already be patched (a second run, or a mod built on
            # top of ours), so within one table they only have to agree with each
            # other -- unlike the reference rows, whose numbers are published.
            if not all(_box_values_agree(group, frame)
                       for group in _group_by_table(boxes)):
                continue
            if not all(a.row.i32(frame.local(a)) == a.slots for a in reference):
                continue
            hits = [a for a in anchors if a.row.i32(frame.local(a)) == a.slots]
            votes.append((len(hits), frame))
    if not votes:
        raise PatchError(
            "no position reads back the published slot counts ("
            + ", ".join(sorted({str(a.slots) for a in anchors}))
            + "); the layout differs from the known one -- run --report and send "
            "the output to the mod author"
        )

    scored = sorted(
        ((count, slot_like_row_count(frame, tables, anchors), -abs(frame.delta), frame)
         for count, frame in votes),
        key=lambda item: (item[0], item[1], item[2], str(item[3])),
        reverse=True,
    )
    if len(scored) > 1 and scored[0][:2] == scored[1][:2]:
        raise PatchError(
            "slot-count position is ambiguous ("
            + ", ".join(str(frame) for _c, _s, _d, frame in scored[:3])
            + "); run --report and send the output to the mod author"
        )
    return scored[0][3]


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
        probe = Anchor(table, row, reference.cost_local, 0, 0.0, 0, "",
                       by_name=reference.by_name)
        value = row.i32(probe.local(frame))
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
    boxes = [a for a in find_anchors([table]) if a.row.name in BOX_ROWS]
    if len({a.row.name for a in boxes}) != 2:
        raise PatchError(
            f"expected the two Utility Box rows (inventory_01, inventory_02), "
            f"found {len(boxes)}"
        )

    buffer = bytearray(table.data)
    for anchor in boxes:
        struct.pack_into("<i", buffer, anchor.row.start + anchor.local(frame), slots)
        if cost is not None:
            if anchor.cost_local < 0:
                raise PatchError(
                    "--cost needs the row names; this table has no readable .uasset"
                )
            struct.pack_into("<i", buffer, anchor.row.start + anchor.cost_local, cost)

    # Re-parse: the split must be identical and the new values must read back.
    check = split_rows(bytes(buffer), table.uasset)
    if len(check) != len(table.rows) or any(
        len(a) != len(b) for a, b in zip(table.rows, check)
    ):
        raise PatchError("row layout changed while patching; aborting")
    result = PatchResult(table.name, len(check), frame,
                         size_before=len(table.data), size_after=len(buffer))
    for anchor in boxes:
        new_row = check[anchor.row.index]
        probe = Anchor(table, new_row, anchor.cost_local, 0, 0.0, 0, "",
                       by_name=anchor.by_name)
        if new_row.i32(probe.local(frame)) != slots:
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
        label = row.name or f"fname=({name_idx},{name_num})"
        lines.append(
            f"  #{row.index:02d} @{row.start:6d} len={len(row):4d} {label:34s} "
            + " | ".join(row.printable()[:2])
        )
    return "\n".join(lines)


# -------------------------------------------------------------------- files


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
            has_uasset = os.path.isfile(uasset)
            table = Table(path, uasset if has_uasset else "", data)
            try:
                table.rows = split_rows(data, uasset if has_uasset else "")
                table.row_names = [row.name for row in table.rows if row.name]
            except PatchError as error:
                problems.append(f"{name}: {error}")
                continue
            # The same table is often present twice (extract folder + staging),
            # and it must be patched once, from the shallowest copy.
            key = table.key
            if key in seen:
                first = seen[key]
                if len(path) >= len(first.path):
                    continue
            seen[key] = table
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

    # MakeBox20.cmd used to pass --game "" when auto-detect found nothing;
    # an empty folder is not an error, it just means "search for me".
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
        print(f"  not a part table: {problem}")

    def holds_boxes(table: Table) -> bool:
        return len({a.row.name for a in find_anchors([table])} & set(BOX_ROWS)) == 2

    boxes_in = [table for table in tables if holds_boxes(table)]
    if not boxes_in:
        print("error: no table under the extracted folder holds "
              "inventory_01/inventory_02 (Utility Box A/B). Extract "
              "MotorTown/Content/DataAsset from your install and point --src at it",
              file=sys.stderr)
        return 1
    print(f"tables with the Utility Boxes: {[t.name for t in boxes_in]}")

    anchors = find_anchors(tables)
    frame = None
    try:
        frame = detect_frame(tables, anchors)
    except PatchError:
        pass
    print("published anchors:")
    for anchor in anchors:
        actual = anchor.row.i32(frame.local(anchor)) if frame else None
        found = f"{actual} slots in the file" if actual is not None else "?"
        print(f"  {anchor.table.name} row #{anchor.row.index}: "
              f"${anchor.cost} {anchor.mass:g}kg -> {found}, "
              f"expected {anchor.slots}  [{anchor.label}]")
    print(f"slot-count position: {frame}" if frame else "slot-count position: not found")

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
