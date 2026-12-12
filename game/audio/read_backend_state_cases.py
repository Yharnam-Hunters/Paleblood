#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Generate synthetic FMOD backend state queries over all possible flag bytes."""
import json
from pathlib import Path
import sys

ENTRY = "0x01215130"
RECEIVER = 0x40
FLAGS = RECEIVER + 0x4c
OUTPUT = 0xe0


def pointer(offset):
    return "0x0" if offset is None else f"buf:arena+0x{offset:x}"


def query(value, output, receiver=RECEIVER):
    arena = bytearray(((i * 31) ^ (value * 13) ^ 0xa5) & 0xff for i in range(0x140))
    if output is not None and output + 4 > len(arena):
        arena.extend(bytes([0xa5]) * (output + 4 - len(arena)))
    arena[FLAGS-1:FLAGS+2] = bytes([value ^ 0xff, value, (value + 0x53) & 0xff])
    return {"schema": 1, "id": f"{value:02x}-{output}-{receiver}", "address": ENTRY, "returns": "i32",
            "args": {"rdi": pointer(receiver), "rsi": pointer(output)},
            "buffers": {"arena": {"size": len(arena), "bytes": arena.hex()}}}


def cases():
    for value in range(256):
        yield query(value, OUTPUT)
        yield query(value, FLAGS)
    for value in (0, 1, 0x10, 0x1f, 0x20, 0x21, 0x3f, 0x40, 0x80, 0xdf, 0xff):
        for output in (None, RECEIVER, FLAGS-1, FLAGS+1, OUTPUT+1):
            yield query(value, output)
    yield query(0, None, None)
    for value in (0, 0x1f, 0x20, 0xff):
        for output in (0x100, 0x10000, 0):
            row = query(value, output)
            row["id"] = f"aligned-{value:x}-{output:x}"
            yield row


def main():
    """Write every case to the fixture directory given by the caller."""
    destination = Path(sys.argv[1])
    destination.mkdir(parents=True, exist_ok=True)
    for row in cases():
        (destination / (row["id"] + ".json")).write_text(json.dumps(row, indent=2) + "\n")


if __name__ == "__main__":
    main()
