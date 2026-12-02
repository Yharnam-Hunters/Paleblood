#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Generate synthetic FMOD plug-in load cases in the directory supplied on the command line."""
import json
from pathlib import Path
import sys


ADDRESS = "0x011b42d0"
LOADER = "0x011b42f0"


def pointer(position):
    return f"buf:arena+0x{position:x}" if position is not None else "0x0"


def fixture(key, manager, path, output, fourth, priority, empty_path=False):
    arena = bytearray((i * 37 + 19) & 255 for i in range(0xc0))
    # Keep a distinct nonempty name in the arena when running the real loader with an empty one.
    name_position = 0x33 if empty_path else path
    if name_position is not None:
        arena[name_position:name_position + 5] = b"test\0"
    if empty_path and path is not None:
        arena[path] = 0
    return {"schema": 1, "id": key, "address": ADDRESS, "returns": "i32",
            "args": {"rdi": pointer(manager), "rsi": pointer(path), "rdx": pointer(output),
                     "rcx": hex(fourth), "r8": hex(0x7792000000000000 | priority)},
            "buffers": {"arena": {"size": len(arena), "bytes": arena.hex()}}}


def cases():
    """Exercise all small error codes, full-width status and priority, and missing or empty paths."""
    profiles = [(0x10, 0x33, 0x58, 0xfeedc0de), (0x87, None, None, 0x100000001),
                (None, 0x9d, 0x35, 0x7f), (0x21, 0x35, 0x35, 0xdeadbeef)]
    statuses = (*range(32), 32, 51, 55, 0x113, 0x117, 0x10013, 0x10017, 0x80000013,
                0x80000017, 0xffffffff, 0xc0de00000000, 0xd02200000013, 0xa53000000017)
    for status in statuses:
        for i, priority in enumerate((0, 0x100, 0x80010023, 0xffffffff)):
            manager, path, output, fourth = profiles[i]
            case = fixture(f"{status:x}-{priority:x}-{i}", manager, path, output, fourth, priority)
            loader = {"address": LOADER, "argi": [0, 1, 2], "argu32": [4], "ret": hex(status)}
            if output is not None:
                loader["writes"] = [{"arg": 2, "bytes": "c3a7f268"}]
            case["stubs"] = [loader]
            yield case
    for manager in (0x10, 0x21):
        for path in (None, 0x33, 0x75):
            for output in (None, 0x58, 0x35):
                for priority in (0, 0x80010023, 0xffffffff):
                    key = f"{manager:x}-{path}-{output}-{priority:x}"
                    yield fixture(key, manager, path, output, 0xfeedc0de, priority, empty_path=True)


def main():
    """Write all named fixtures for the differential verifier."""
    if len(sys.argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    directory = Path(sys.argv[1])
    directory.mkdir(parents=True, exist_ok=True)
    records = list(cases())
    assert len(records) == len({row["id"] for row in records}) == 234
    for row in records:
        (directory / (row["id"] + ".json")).write_text(json.dumps(row, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
