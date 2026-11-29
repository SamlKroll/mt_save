#!/usr/bin/env python3
"""Checks for drone_patch.py against synthetic drone blueprints.

The game's own assets are not in the repo, so the tests build files shaped
exactly like the real ones: a prefix, then the drone's float64 array, then a
bytecode epilogue.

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


def make_blueprint(path: str, drone: str) -> None:
    """A file shaped like the real one, carrying the vanilla array."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    body = (b"\x02\x0a\x40\x03\x00\x06\x01\x02\x03\x03"
            + D.signature(D.VANILLA[drone])
            + b"\xe7\xff\xff\xff\xfc\x83\x2a\x9e")
    with open(path, "wb") as handle:
        handle.write(body)
    # The .uasset half is required; shipping only .uexp crashes the game.
    with open(path[:-5] + ".uasset", "wb") as handle:
        handle.write(b"\x00" * 32)


def read_array(path: str, drone: str, expect: list[float]) -> list[float] | None:
    data = open(path, "rb").read()
    first = data.find(D.signature(expect))
    if first < 0:
        return None
    return [struct.unpack_from("<d", data, first + 8 * index)[0]
            for index in range(len(expect))]


def main() -> int:
    print("drone patch checks")

    root = tempfile.mkdtemp(prefix="mtdrone-")
    for drone in D.VANILLA:
        make_blueprint(os.path.join(root, drone, f"{drone}.uexp"), drone)

    # --- the vanilla signature is found exactly once --------------------
    for drone in D.VANILLA:
        path = os.path.join(root, drone, f"{drone}.uexp")
        data = open(path, "rb").read()
        check(D.locate(data, drone) >= 0, f"{drone}: vanilla array located")

    # --- the file keeps its length, so no bytecode shifts ---------------
    sizes = {drone: os.path.getsize(os.path.join(root, drone, f"{drone}.uexp"))
             for drone in D.VANILLA}
    for drone in D.VANILLA:
        D.patch_drone(os.path.join(root, drone, f"{drone}.uexp"), drone, False)
    for drone in D.VANILLA:
        path = os.path.join(root, drone, f"{drone}.uexp")
        check(os.path.getsize(path) == sizes[drone],
              f"{drone}: length unchanged ({sizes[drone]} B)")

    # --- only range and time move; handling stays vanilla ---------------
    for drone in D.VANILLA:
        path = os.path.join(root, drone, f"{drone}.uexp")
        after = read_array(path, drone, D.target_values(drone))
        vanilla = D.VANILLA[drone]
        check(after is not None, f"{drone}: patched array found")
        if after is None:
            continue
        check(after[D.SLOT_TIME] == D.NEW_TIME_S,
              f"{drone}: flight time is 10 h")
        check(after[2:] == vanilla[2:],
              f"{drone}: handling slots still vanilla")
        if drone in D.RANGE_DRONES:
            check(after[D.SLOT_RANGE] == D.NEW_RANGE_CM,
                  f"{drone}: range is 50 km")
        else:
            check(after[D.SLOT_RANGE] == vanilla[D.SLOT_RANGE],
                  f"{drone}: range slot untouched (layout differs)")

    # --- a huge sentinel is never used ----------------------------------
    for drone in D.VANILLA:
        check(all(abs(value) < 1e7 for value in D.target_values(drone)),
              f"{drone}: no absurd value in the patched array")

    # --- an already-modded file is refused, not guessed at --------------
    odd = os.path.join(root, "Broken", "Broken.uexp")
    os.makedirs(os.path.dirname(odd), exist_ok=True)
    open(odd, "wb").write(b"\x00" * 64)
    try:
        D.locate(open(odd, "rb").read(), "Sparrow1")
        check(False, "unrecognised array is refused")
    except D.PatchError:
        check(True, "unrecognised array is refused")

    # --- dry run writes nothing ----------------------------------------
    # A fresh copy: the ones above are already patched, and a patched file is
    # deliberately refused.
    path = os.path.join(root, "Crane1", "Crane1.uexp")
    make_blueprint(path, "Crane1")
    fingerprint = open(path, "rb").read()
    D.patch_drone(path, "Crane1", True)
    check(open(path, "rb").read() == fingerprint, "dry run leaves the file alone")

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
