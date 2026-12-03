#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Generate synthetic FMOD channel state queries with optional virtual dispatch."""
import json
from pathlib import Path
import struct
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from harness import EBOOT_BASE, IMAGE, SANDBOX

QUERY = "0x01137800"
CHANNEL = 0x40
BACKEND = 0x280
TABLE = 0x400
OUTPUT = 0x50c
OBSERVERS = (0x0111b060, 0x0111b070)
ORIGINAL_TABLES = (0x056d1a10, 0x056d6b30)


def pointer(offset):
    return "0x0" if offset is None else f"buf:arena+0x{offset:x}"


def owned_pointer(arena, at, target):
    struct.pack_into("<Q", arena, at, 0 if target is None else SANDBOX + target)


def image_pointer(arena, at, address):
    struct.pack_into("<Q", arena, at, IMAGE + address - EBOOT_BASE)


def observe(address, status, value):
    stub = {"address": f"0x{address:08x}", "argi": [0, 1],
            "argmem": [{"arg": 1, "size": 1}], "ret": hex(status)}
    if value is not None:
        stub["writes"] = [{"arg": 1, "bytes": f"{value:02x}"}]
    return stub


def query_case(flags, output, active, selected, status, value, null_channel=False):
    """Provide distinct neighboring slots so a dispatch through the wrong one is observable."""
    arena = bytearray([0xa3]) * 0x580
    owned_pointer(arena, CHANNEL + 0x90, BACKEND if active else None)
    owned_pointer(arena, BACKEND, TABLE)
    struct.pack_into("<I", arena, CHANNEL + 0x114, flags)
    for slot, function in ((0x78, 1 - selected), (0x80, selected), (0x88, 1 - selected)):
        image_pointer(arena, TABLE + slot, OBSERVERS[function])
    stubs = [observe(address, status if i == selected else 0x6e,
                     value if value is None or i == selected else 0x77)
             for i, address in enumerate(OBSERVERS)]
    return {"schema": 1, "id": f"{flags:x}-{output}-{int(active)}-{selected}-{status:x}-{value}-{int(null_channel)}",
            "address": QUERY, "returns": "i32",
            "args": {"rdi": pointer(None if null_channel else CHANNEL), "rsi": pointer(output)},
            "buffers": {"arena": {"size": len(arena), "bytes": arena.hex()}}, "stubs": stubs}


def original_table_case(table, flags, output, backend_state):
    """Let the original virtual getter read the backend and write through the provided output."""
    row = query_case(flags, output, True, 0, 0, None)
    row["id"] = f"stock-{table:x}-{flags:x}-{output:x}-{backend_state:x}"
    del row["stubs"]
    arena = bytearray.fromhex(row["buffers"]["arena"]["bytes"])
    image_pointer(arena, BACKEND, table)
    arena[BACKEND + 0x4c] = backend_state
    row["buffers"]["arena"]["bytes"] = arena.hex()
    return row


def overlapping_dispatch_case(mode, status, value):
    """A zero-byte store selects a different valid address when it overlaps a dispatch pointer."""
    first_table = 0x470
    second_table = 0x400
    alternate_backend = 0x200
    output = {"voice": CHANNEL + 0x90, "table": BACKEND, "entry": first_table + 0x80}[mode]
    row = query_case(0x200, output, True, 0, status, value)
    row["id"] = f"overlap-{mode}-{status:x}-{value}"
    arena = bytearray.fromhex(row["buffers"]["arena"]["bytes"])
    owned_pointer(arena, BACKEND, first_table)
    owned_pointer(arena, alternate_backend, second_table)
    functions = (0x011c4a60, 0x011c4a00)
    image_pointer(arena, first_table + 0x80, functions[0])
    image_pointer(arena, second_table + 0x80, functions[1])
    row["buffers"]["arena"]["bytes"] = arena.hex()
    row["stubs"] = [observe(fn, status + i, None if value is None else (value + i) & 0xff)
                    for i, fn in enumerate(functions)]
    return row


def aligned_pointer_case(role, offset, flags):
    """Use a mapped nonnull pointer with its low byte, word or DWORD clear."""
    row = query_case(flags, OUTPUT, True, 0, 0x80000042, None)
    row["id"] = f"pointer-{role}-{offset:x}-{flags:x}"
    arena = bytearray.fromhex(row["buffers"]["arena"]["bytes"])
    if offset + 8 > len(arena):
        arena.extend(bytes([0xa3]) * (offset + 8 - len(arena)))
    if role == "output":
        row["args"]["rsi"] = pointer(offset)
    else:
        owned_pointer(arena, CHANNEL + 0x90, offset)
        owned_pointer(arena, offset, TABLE)
    row["buffers"]["arena"] = {"bytes": arena.hex(), "size": len(arena)}
    return row


def cases():
    for flags in (0, 1, 2, 0x100, 0x1ff, 0x200, 0x201, 0x202, 0x400, 0x80000200, 0xffffffff):
        for output in (None, OUTPUT, CHANNEL + 0x114, CHANNEL + 0x115, CHANNEL + 0x92):
            for active in (False, True):
                yield query_case(flags, output, active, 0, 0x80000042, 0xbe)
    for status in (0, 1, 0x24, 0xff, 0x100, 0x10000, 0x80000000, 0xffffffff,
                   0x1020304000000000, 0x0102030400000042):
        for callback in (0, 1):
            for value in (None, 0, 1, 0xfd):
                yield query_case(0xabcde200, OUTPUT, True, callback, status, value)
    yield query_case(0, None, False, 1, 0, None, True)
    for table in ORIGINAL_TABLES:
        for flags in (0x200, 0x201, 0xfffffdff, 0xfffffafe):
            for output in (OUTPUT, BACKEND + 0x4c, CHANNEL + 0x114, CHANNEL + 0x115):
                for state in (0, 0x10, 0x20, 0x40, 0xdf, 0xff):
                    yield original_table_case(table, flags, output, state)
    for mode in ("voice", "table", "entry"):
        for status in (0, 0x24, 0xff, 0xffffffff, 0x1234567800000042):
            for value in (None, 0, 0xfe):
                yield overlapping_dispatch_case(mode, status, value)
    for role in ("output", "backend"):
        for offset in (0x100, 0x10000, 0):
            for flags in (0, 1, 0x200):
                yield aligned_pointer_case(role, offset, flags)


def main():
    """Write all synthetic inputs into the supplied fixture directory."""
    destination = Path(sys.argv[1])
    destination.mkdir(parents=True, exist_ok=True)
    for row in cases():
        (destination / (row["id"] + ".json")).write_text(json.dumps(row, indent=2) + "\n")


if __name__ == "__main__":
    main()
