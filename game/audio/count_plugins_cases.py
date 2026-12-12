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


def fixture(kind, output, initialized, status, result, relink):
    key = f"type-{kind:x}-out-{output:x}-flag-{initialized:x}-init-{status:x}-leaf-{result:x}-relink-{int(relink)}"
    arena = bytearray(MANAGER_FIELD + 8)
    arena[0x22] = initialized
    struct.pack_into("<Q", arena, MANAGER_FIELD, SANDBOX + 0x100)
    init = {"address": "0x0110e370", "argi": [0], "ret": hex(status)}
    if relink:
        init["writes"] = [{"arg": 0, "offset": MANAGER_FIELD, "bytes": struct.pack("<Q", SANDBOX + 0x200).hex()}]
    stubs = [init]
    for address in ("0x011b4200", "0x011b3f00", "0x011b4190"):
        leaf = {"address": address, "argi": [0, 1], "ret": hex(result)}
        if output:
            leaf["writes"] = [{"arg": 1, "bytes": "be037a10"}]
        stubs.append(leaf)
    return {"schema": 1, "id": key, "address": "0x01111820", "returns": "i32",
            "args": {"rdi": pointer(0), "rsi": hex(0xfa61000000000000 | kind),
                     "rdx": pointer(output) if output else 0},
            "buffers": {"arena": {"size": len(arena), "bytes": arena.hex()}}, "stubs": stubs}


def cases():
    """Exercise all selectors, missing output, initialization and the manager after a callback."""
    for kind in (0, 1, 2, 3, 0x80000000, 0xffffffff):
        for output in (0, OUTPUT):
            for initialized in (0, 1, 0x80):
                for status in ((0, 0xab1200000000, 0xa0000001) if initialized == 0 else (0,)):
                    for relink in ((True, False) if initialized == 0 and output else (False,)):
                        yield fixture(kind, output, initialized, status, 0x12ab80000003, relink)
    for kind in (0x100, 0x101, 0x102, 0x10000, 0x10001, 0x10002, 0xffffff00):
        for output in (0, OUTPUT):
            yield fixture(kind, output, 0, 0x8000000000000000, 0x8765432187654321, True)
    for kind in (0, 1, 2, 0xffff0100):
        for initialized in (0, 2, 0xff):
            for status in (0x100, 0x10000, 0x80000000, 0x8000000000000000):
                yield fixture(kind, OUTPUT, initialized, status, 0xc0de80000000, True)


def main():
    """Write the selected cases and reject duplicate fixture names."""
    if len(sys.argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    directory = Path(sys.argv[1])
    directory.mkdir(parents=True, exist_ok=True)
    records = list(cases())
    assert len(records) == len({row["id"] for row in records}) == 140
    for row in records:
        (directory / (row["id"] + ".json")).write_text(json.dumps(row, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
