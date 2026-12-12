#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Generate synthetic FMOD system plug-in path cases in the supplied directory."""
import json
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from harness import SANDBOX

SYSTEM = 0x20
MANAGER_SLOT = SYSTEM + 0x93c8
PATH = SYSTEM + 0x93d0
DELEGATE = "0x011b4290"


def pointer(at):
    return f"buf:arena+0x{at:x}"


def manager_bytes(manager):
    return struct.pack("<Q", 0 if manager is None else SANDBOX + manager)


def fixture(length, source, manager, result):
    arena = bytearray([0xa3]) * 0x9800
    arena[PATH + 256] = arena[PATH + 512] = 0
    arena[source:source + length] = bytes(97 + i % 23 for i in range(length))
    arena[source + length] = 0
    arena[MANAGER_SLOT:MANAGER_SLOT + 8] = manager_bytes(manager)
    row = {"schema": 1, "id": f"{length}-{source:x}-{manager}-{result}", "address": "0x01111760",
           "returns": "i32", "args": {"rdi": pointer(SYSTEM), "rsi": pointer(source)},
           "buffers": {"arena": {"size": len(arena), "bytes": arena.hex()}}}
    if result is not None:
        row["stubs"] = [{"address": DELEGATE, "argi": [0, 1], "ret": hex(result)}]
    return row


def changed_manager(length, initial, measured, copied):
    """Update the manager during each helper call and observe the copied path in the delegate."""
    row = fixture(4, 0x300, initial, None)
    row["id"] = f"order-{length:x}-{initial}-{measured}-{copied}"
    row["stubs"] = [
        {"address": "0x011c47f0", "argi": [0], "ret": hex(length),
         "writes": [{"addr": pointer(MANAGER_SLOT), "bytes": manager_bytes(measured).hex()}]},
        {"address": "0x011c4840", "argi": [0, 1], "argu32": [2], "ret": "0xbeef",
         "writes": [{"arg": 0, "bytes": "78790021"},
                    {"addr": pointer(MANAGER_SLOT), "bytes": manager_bytes(copied).hex()}]},
        {"address": DELEGATE, "argi": [0, 1], "argmem": [{"arg": 1, "size": 4}], "ret": "0xd00d"},
    ]
    return row


def cases():
    """Cover overlapping paths, length limits, delegate results and changes to the manager slot."""
    for length in (0, 1, 7, 254, 255, 256, 257):
        for source, manager in ((0x300, None), (0x300, 0x810), (0x300, 0x2ff),
                                (PATH, 0x810), (PATH + 1, 0x810), (0x810, PATH - 1)):
            yield fixture(length, source, manager, None)
    for length in (0, 1, 254, 255, 256):
        for manager in (None, 0x810):
            for result in (0, 0x25, 0xffffffff, 0x100000013):
                yield fixture(length, 0x300, manager, result)
    for length in (0, 254, 255, 256, 257, 0x7fffffff, 0x80000000, 0xffffffff, 0x1000000ff, 0x100000100):
        for initial, measured, copied in ((None, None, 0x810), (0x810, None, None), (0x810, None, 0x900),
                                          (None, 0x810, None), (None, 0x810, 0x900), (0x900, 0x810, 0x900)):
            yield changed_manager(length, initial, measured, copied)


def main():
    """Write all named fixtures for the differential verifier."""
    if len(sys.argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    directory = Path(sys.argv[1])
    directory.mkdir(parents=True, exist_ok=True)
    records = list(cases())
    assert len(records) == len({row["id"] for row in records}) == 142
    for row in records:
        (directory / (row["id"] + ".json")).write_text(json.dumps(row, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
