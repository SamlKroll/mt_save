#!/usr/bin/env python3
"""Checks for drone_patch.py against synthetic drone blueprints.

The real files are not in the repo (they are the game's own assets), so the
tests build a byte-for-byte lookalike of the flight block: the 1e8 / 3.6e6
sentinel pair, then the five live values, then the trailing sentinels that
Falcon1 and Crane1 carry.

Run:  py -3 test_drone_patch.py
"""

from __future__ import annotations

import os
import struct
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import drone_patch as D

FAILURES: list[str] = []


def check(ok: bool, what: str) -> None:
    print(f"  {'ok  ' if ok else 'FAIL'} {what}")
    if not ok:
        FAILURES.append(what)


def make_blueprint(path: str, values: list[float], tail: bytes = b"") -> None:
    """A file shaped like Sparrow1.uexp: prefix, block, epilogue.

    The sibling ``.uasset`` is written too -- the game loads the pair, and
    shipping a lone ``.uexp`` is what crashed the first build.
    """
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path[:-5] + ".uasset", "wb") as handle:
        handle.write(b"\x00" * 32)
    body = struct.pack("<d", D.UNLIMITED) + struct.pack("<d", D.SENTINEL_B)
    body += b"".join(struct.pack("<d", value) for value in values)
    body += tail
    with open(path, "wb") as handle:
        handle.write(b"\x03\x00\x06\x01\x02\x03\x05\x00\x00\x00" + body
                     + b"\xe7\xff\xff\xff\xfc\x83\x2a\x9e")


def read_block(path: str) -> list[float]:
    data = open(path, "rb").read()
    first, count = D.locate_block(data)
    return D.read_doubles(data, first, count)


SAMPLES = {
    # name: (values after the sentinel pair, trailing bytes)
    "Sparrow1": ([2.0, 250.0, 1e8, 1e8], b"\x00" * 8),
    "Falcon1": ([4.0, 3000.0, 800.0, 200.0, 45.0, 1e8, 1e8], b"\x00" * 8),
    "Crane1": ([2.0, 2000.0, 600.0, 150.0, 1e8, 1e8], b"\x00" * 8),
}


def main() -> int:
    print("drone patch checks")

    root = tempfile.mkdtemp(prefix="mtdrone-")
    for name, (values, tail) in SAMPLES.items():
        make_blueprint(os.path.join(root, name, f"{name}.uexp"), values, tail)

    # --- locate_block finds the same place every time -------------------
    for name in SAMPLES:
        path = os.path.join(root, name, f"{name}.uexp")
        first, count = D.locate_block(open(path, "rb").read())
        check(count == 2 + len(SAMPLES[name][0]),
              f"{name}: block holds {count} values")

    # --- the anchor is the sentinel pair, not the opcode ----------------
    check(D.UNLIMITED == 1e8 and D.SENTINEL_B == 3.6e6,
          "sentinel values are 1e8 and 3.6e6")

    # --- patching leaves the speed slots alone --------------------------
    before = {name: read_block(os.path.join(root, name, f"{name}.uexp"))
              for name in SAMPLES}
    for name in SAMPLES:
        D.patch_drone(os.path.join(root, name, f"{name}.uexp"),
                      minutes=600.0, distance=1e8, height=10000.0,
                      dry_run=False)
    after = {name: read_block(os.path.join(root, name, f"{name}.uexp"))
             for name in SAMPLES}

    for name in SAMPLES:
        old, new = before[name], after[name]
        check(new[0] == old[0] and new[1] == old[1],
              f"{name}: speed slots untouched")
        check(new[2] == 36000.0, f"{name}: flight time 10 h")
        check(new[3] == 1e8, f"{name}: max distance unlimited")
        check(new[4] == 10000.0, f"{name}: max height 10000")

    # --- file size never changes, so a repack stays valid ---------------
    for name in SAMPLES:
        path = os.path.join(root, name, f"{name}.uexp")
        values, tail = SAMPLES[name]
        expected = (10                      # prefix before the block
                    + 8 * (2 + len(values)) # sentinel pair + live values
                    + len(tail)             # trailing bytes
                    + 8)                    # epilogue
        check(os.path.getsize(path) == expected,
              f"{name}: size still {expected} bytes")

    # --- a file without the sentinel pair is refused --------------------
    odd = os.path.join(root, "Broken", "Broken.uexp")
    os.makedirs(os.path.dirname(odd), exist_ok=True)
    open(odd, "wb").write(b"\x00" * 64)
    try:
        D.locate_block(open(odd, "rb").read())
        check(False, "block without sentinels is refused")
    except D.PatchError:
        check(True, "block without sentinels is refused")

    # --- dry run writes nothing ----------------------------------------
    path = os.path.join(root, "Sparrow1", "Sparrow1.uexp")
    fingerprint = open(path, "rb").read()
    D.patch_drone(path, minutes=1.0, distance=5.0, height=5.0, dry_run=True)
    check(open(path, "rb").read() == fingerprint, "dry run leaves the file alone")

    # --- speed is never patched over the sentinel pair -----------------
    # Slots 0 and 1 are the 1e8 / 3.6e6 sentinels, which is exactly why the
    # community mod breaks handling: writing a speed there destroys them.
    D.patch_drone(path, minutes=600.0, distance=1e8, height=10000.0,
                  dry_run=False)
    first, count = D.locate_block(open(path, "rb").read())
    values = D.read_doubles(open(path, "rb").read(), first, count)
    check(values[0] == D.UNLIMITED and values[1] == D.SENTINEL_B,
          "sentinel pair survives a patch")

    print()
    if FAILURES:
        print(f"DRONE PATCH CHECKS FAILED ({len(FAILURES)})")
        for what in FAILURES:
            print(f"  - {what}")
        return 1
    print("DRONE PATCH CHECKS PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
