#!/usr/bin/env python3
"""Regression test for the pakmod tools (no game files needed).

Builds throw-away staging trees, packs them in both layouts, reads them back
and checks that every entry lands on the same in-game path.

Usage (from the repository root):
    python3 ExpandedInventory/tools/pakmod/selftest.py
"""

import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
BUILD = os.path.join(HERE, "build_pak.py")
READ = os.path.join(HERE, "read_pak.py")

failures: list[str] = []


def check(condition: bool, message: str) -> None:
    print(("  ok   " if condition else "  FAIL ") + message)
    if not condition:
        failures.append(message)


def run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, *args], capture_output=True, text=True)


def write(path: str, payload: bytes) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as handle:
        handle.write(payload)


def case_single_file(root: str) -> None:
    """One asset: the mount must be the directory, never the file name."""
    print("single asset, --content-only")
    staging = os.path.join(root, "one")
    write(os.path.join(staging, "MotorTown/Content/DataAsset/Items.uasset"), b"A" * 32)
    pak = os.path.join(root, "one_P.pak")
    result = run(BUILD, staging, pak, "--content-only")
    check(result.returncode == 0, f"build exits 0 ({result.stderr.strip()[:120]})")
    check("'../../../MotorTown/Content/DataAsset/'" in result.stdout,
          "mount point is the asset directory")

    listed = run(READ, pak)
    check("MotorTown/Content/DataAsset/Items.uasset" in listed.stdout,
          "read_pak lists the asset")
    check("Items.uasset/Items.uasset" not in listed.stdout,
          "no doubled file name in the path")


def case_nested(root: str) -> None:
    """Files in a subdirectory keep that subdirectory in the mount point."""
    print("nested assets, --content-only")
    staging = os.path.join(root, "nested")
    write(os.path.join(staging, "MotorTown/Content/DataAsset/Sub/B.uasset"), b"B" * 16)
    write(os.path.join(staging, "MotorTown/Content/DataAsset/Sub/C.uexp"), b"C" * 16)
    pak = os.path.join(root, "nested_P.pak")
    result = run(BUILD, staging, pak, "--content-only")
    check(result.returncode == 0, "build exits 0")
    check("DataAsset/Sub/'" in result.stdout, "subdirectory preserved in mount")

    with tempfile.TemporaryDirectory() as out:
        extracted = run(READ, pak, "--extract", out)
        check(extracted.returncode == 0, "extract exits 0")
        check(os.path.isfile(os.path.join(out, "MotorTown/Content/DataAsset/Sub/B.uasset")),
              "extracted file lands at the game path")


def case_full_path(root: str) -> None:
    """The default layout stores full paths from ../../../ and reads the same."""
    print("full-path layout, UE5 pak version")
    staging = os.path.join(root, "full")
    write(os.path.join(staging, "MotorTown/Content/DataAsset/Items.uexp"), b"E" * 24)
    pak = os.path.join(root, "full_P.pak")
    result = run(BUILD, staging, pak, "--version", "V11")
    check(result.returncode == 0, "build exits 0")
    check("mount '../../../'" in result.stdout, "root mount point")
    listed = run(READ, pak)
    check("MotorTown/Content/DataAsset/Items.uexp" in listed.stdout,
          "entry readable after write")


def case_roundtrip_bytes(root: str) -> None:
    """Packing must not alter the bytes of the assets."""
    print("bit-exact round-trip")
    staging = os.path.join(root, "bytes")
    payload = bytes(range(256)) * 4
    source = os.path.join(staging, "MotorTown/Content/DataAsset/Blob.uasset")
    write(source, payload)
    pak = os.path.join(root, "bytes_P.pak")
    check(run(BUILD, staging, pak, "--content-only").returncode == 0, "build exits 0")

    with tempfile.TemporaryDirectory() as out:
        check(run(READ, pak, "--extract", out).returncode == 0, "extract exits 0")
        restored = os.path.join(out, "MotorTown/Content/DataAsset/Blob.uasset")
        with open(restored, "rb") as handle:
            check(handle.read() == payload, "extracted bytes are identical")


def case_bad_staging(root: str) -> None:
    """Pointing --content-only at the wrong tree must fail loudly."""
    print("rejects staging outside MotorTown/Content")
    staging = os.path.join(root, "wrong")
    write(os.path.join(staging, "DataAsset/Items.uasset"), b"X")
    result = run(BUILD, staging, os.path.join(root, "wrong_P.pak"), "--content-only")
    check(result.returncode != 0, "non-zero exit")
    check("MotorTown/Content" in result.stderr, "explains the expected layout")


def main() -> int:
    try:
        import repak  # noqa: F401
    except ImportError:
        print("error: pip install repak", file=sys.stderr)
        return 2

    with tempfile.TemporaryDirectory() as root:
        case_single_file(root)
        case_nested(root)
        case_full_path(root)
        case_roundtrip_bytes(root)
        case_bad_staging(root)

    # The Utility Box patcher has its own suite (synthetic tables, no game
    # files); run it as part of the pak tool checks.
    box_test = os.path.join(HERE, "test_utility_box_patch.py")
    if os.path.isfile(box_test):
        result = subprocess.run([sys.executable, box_test], capture_output=True, text=True)
        passed = "UTILITY BOX PATCH CHECKS PASSED" in result.stdout
        check(passed, "utility box patcher: synthetic tables, frames, guard, pak round-trip")

    if failures:
        print(f"\n{len(failures)} CHECK(S) FAILED")
        for message in failures:
            print("  - " + message)
        return 1
    print("\nPAK TOOL CHECKS PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
