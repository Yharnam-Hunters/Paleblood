#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Generate synthetic FMOD plug-in query cases in the directory supplied on the command line."""
import json
from pathlib import Path
import struct
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from harness import SANDBOX


MANAGER_FIELD = 0x93c8
OUTPUT = 0x301


def pointer(offset):
    return f"buf:arena+0x{offset:x}"


def fixture(kind, index, output, result):
    key = f"type-{kind:x}-index-{index:x}-out-{output:x}-result-{result:x}"
    arena = bytearray(MANAGER_FIELD + 8)
    struct.pack_into("<Q", arena, MANAGER_FIELD, SANDBOX + 0x100)
    stubs = []
    for address in ("0x011b4230", "0x011b3f30", "0x011b41c0"):
        leaf = {"address": address, "argi": [0, 2], "argu32": [1], "ret": hex(result)}
        if output:
            leaf["writes"] = [{"arg": 2, "bytes": "be037a10"}]
        stubs.append(leaf)
    return {"schema": 1, "id": key, "address": "0x011118b0", "returns": "i32",
            "args": {"rdi": pointer(0), "rsi": hex(0xfa61000000000000 | kind),
                     "rdx": hex(0xbde1000000000000 | index), "rcx": pointer(output) if output else 0},
            "buffers": {"arena": {"size": len(arena), "bytes": arena.hex()}}, "stubs": stubs}


def cases():
    """Vary selector and index widths, missing output and the status returned by each query."""
    for kind in (0, 1, 2, 3, 0x80000000, 0xffffffff):
        for index in (0, 3, 0xffffffff):
            for output in (0, OUTPUT):
                for result in (0, 0x12ab80000003):
                    yield fixture(kind, index, output, result)
    for kind in (0x100, 0x101, 0x102, 0x10000, 0x10001, 0x10002, 0xffffff00):
        for output in (0, OUTPUT):
            yield fixture(kind, 0x10001, output, 0x8765432187654321)
    for kind in (0, 1, 2):
        for index in (0x80, 0x100, 0x10001, 0x7fffffff, 0x80000000, 0xffff00ff):
            for result in (0x100, 0x10000, 0x80000000, 0xa59c00000000):
                yield fixture(kind, index, OUTPUT, result)


def main():
    """Write the selected cases and reject duplicate fixture names."""
    if len(sys.argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    directory = Path(sys.argv[1])
    directory.mkdir(parents=True, exist_ok=True)
    records = list(cases())
    assert len(records) == len({row["id"] for row in records}) == 158
    for row in records:
        (directory / (row["id"] + ".json")).write_text(json.dumps(row, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
