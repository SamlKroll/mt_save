#!/usr/bin/env python3
"""Checks for drone_rescale.py.

Starts from synthetic mod files (the sentinel layout ExtendedDroneLimits
ships) and verifies that the numbers are scaled in place: no sentinel
survives, every length is unchanged, and the .uasset stays paired.

Run:  py -3 test_drone_rescale.py
"""

from __future__ import annotations

import os
import struct
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import drone_rescale as R

FAILURES: list[str] = []


def check(ok: bool, what: str) -> None:
    print(f"  {'ok  ' if ok else 'FAIL'} {what}")
    if not ok:
        FAILURES.append(what)


def make(drone: str, values: list[float], root: str) -> str:
    path = os.path.join(root, drone, f"{drone}.uexp")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    body = (b"\x02\x0a\x40\x03\x00\x06\x01\x02\x03"
            + b"".join(struct.pack("<d", value) for value in values)
            + b"\xe7\xff\xff\xff\xfc\x83\x2a\x9e")
    with open(path, "wb") as handle:
        handle.write(body)
    with open(path[:-5] + ".uasset", "wb") as handle:
        handle.write(b"\x00" * 32)
    return path


#: The layout the community mod ships, per drone.
MOD = {
    "Sparrow1": [1e8, 3.6e6, 2.0, 250.0, 1e8, 1e8, float("nan")],
    "Falcon1": [1e8, 3.6e6, 4.0, 3000.0, 800.0, 200.0, 45.0, 1e8, 1e8],
    "Crane1": [1e8, 3.6e6, 2000.0, 600.0, 150.0, 1e8, 1e8, float("nan")],
}


def main() -> int:
    print("drone rescale checks")
    root = tempfile.mkdtemp(prefix="mtdr-")
    sizes = {}
    for drone, values in MOD.items():
        path = make(drone, values, root)
        sizes[drone] = os.path.getsize(path)

    data = open(os.path.join(root, "Sparrow1", "Sparrow1.uexp"), "rb").read()
    check(len(R.find_pairs(data)) == 3, "three distance sentinels located")

    code = R.main(["--src", root, "--out", os.path.join(root, "out")])
    check(code == 0, "rescale runs on all three drones")

    base = os.path.join(root, "out", "MotorTown", "Content", "Vehicles", "Drones")
    for drone, size in sizes.items():
        path = os.path.join(base, drone, f"{drone}.uexp")
        out = open(path, "rb").read()
        check(os.path.getsize(path) == size, f"{drone}: length unchanged")
        check(struct.pack("<d", 1e8) not in out, f"{drone}: no 1e8 sentinel left")
        check(struct.pack("<d", 3.6e6) not in out,
              f"{drone}: no 3.6e6 sentinel left")
        check(struct.pack("<d", 5e6) in out, f"{drone}: 50 km written")
        check(os.path.isfile(path[:-5] + ".uasset"), f"{drone}: .uasset paired")

    scaling = R.main(["--src", root, "--out", os.path.join(root, "small"),
                      "--distance-km", "10", "--minutes", "60"])
    check(scaling == 0, "custom magnitudes run")
    small = open(os.path.join(root, "small", "MotorTown", "Content", "Vehicles",
                              "Drones", "Crane1", "Crane1.uexp"), "rb").read()
    check(struct.pack("<d", 1e6) in small, "10 km written as 1e6 cm")
    check(struct.pack("<d", 3600.0) in small, "60 min written as 3600 s")

    # --- the speed cap is a float32, and it is found -------------------
    # splice a cap in and confirm it is located, then rewritten
    # A full set (main() insists on all three) with the cap spliced in.
    capped = os.path.join(root, "capped")
    for drone, values in MOD.items():
        make(drone, values, capped)
    cap = os.path.join(capped, "Sparrow1", "Sparrow1.uexp")
    payload = bytearray(open(cap, "rb").read())
    payload[9:13] = struct.pack("<f", R.SPEED_CAP)
    open(cap, "wb").write(bytes(payload))
    check(len(R.find_speeds(bytes(payload))) == 1, "speed cap located")

    fast = R.main(["--src", os.path.join(root, "capped"), "--out",
                   os.path.join(root, "fast"), "--speed-kmh", "150"])
    check(fast == 0, "speed patch runs")
    patched = open(os.path.join(root, "fast", "MotorTown", "Content",
                                "Vehicles", "Drones", "Sparrow1",
                                "Sparrow1.uexp"), "rb").read()
    after = struct.unpack_from("<f", patched, 9)[0]
    check(abs(after * 0.036 - 150) < 0.5, "150 km/h written as float32")

    print()
    if FAILURES:
        print(f"DRONE RESCALE CHECKS FAILED ({len(FAILURES)})")
        for what in FAILURES:
            print(f"  - {what}")
        return 1
    print("DRONE RESCALE CHECKS PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
