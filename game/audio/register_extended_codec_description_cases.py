#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Generate synthetic extended FMOD codec registration cases. Usage: SCRIPT OUT_DIR."""
import json
from pathlib import Path
import struct
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from harness import PAGE, SANDBOX

SYSTEM, HEAD, COUNTER = 0x20, 0x268, 0x448
ENTRY, SERVICE, POOL = 0x900, 0xd00, 0xd10
THREE_PRIORITIES = [1, 0x80000000, 0xfffffffe]


def pointer(position):
    return f"buf:arena+0x{position:x}" if position else 0


def fixture(route, priorities, sentinel, priority, count, output, delta, callback):
    source = ENTRY + delta
    nodes = [HEAD] + [0x560 + i * 0x38 for i in range(len(priorities))]
    arena = bytearray((i * 37 + i // 8 * 11 + 19) & 255 for i in range(PAGE))
    for i, (node, value) in enumerate(zip(nodes, [sentinel, *priorities])):
        struct.pack_into("<QQ", arena, node, SANDBOX + nodes[(i + 1) % len(nodes)], SANDBOX + nodes[i - 1])
        struct.pack_into("<I", arena, node + 0x18, value)
    struct.pack_into("<I", arena, COUNTER, count)
    struct.pack_into("<Q", arena, SERVICE + 8, SANDBOX + POOL)

    allocator = {"address": "0x011aaea0", "argi": [0, 2], "argu32": [1, 3, 4],
                 "ret": pointer(ENTRY) if route == "ok" else 0}
    if callback:
        writes = [(COUNTER, bytes.fromhex("ffffffff")), (source + 0x10, bytes.fromhex("1179b583")),
                  (nodes[-1] + 0x18, bytes.fromhex("fdffffff"))]
        if callback == 2:
            reordered = [HEAD, nodes[-1], *nodes[1:-1]]
            for i, node in enumerate(reordered):
                links = struct.pack("<QQ", SANDBOX + reordered[(i + 1) % len(nodes)], SANDBOX + reordered[i - 1])
                writes.append((node, links))
        allocator["writes"] = [{"arg": 0, "offset": pos - POOL, "bytes": data.hex()} for pos, data in writes]
    case_id = f"{route}-{len(priorities)}-{sentinel:x}-{priority:x}-{count:x}-{output:x}-{delta:+x}-{int(callback)}"
    return {"schema": 1, "id": case_id, "address": "0x011b48a0", "returns": "i32",
            "args": {"rdi": pointer(SYSTEM), "rsi": 0 if route == "null" else pointer(source),
                     "rdx": pointer(output), "rcx": hex(0xd01ceaff00000000 | priority)},
            "buffers": {"arena": {"size": len(arena), "bytes": arena.hex()}},
            "memory": [{"addr": "0x056d6ae8", "pointer": f"arena+{SERVICE}"}], "stubs": [allocator]}


def cases():
    """Cover error exits, ordering, allocator changes, aliases and optional ID publication."""
    for route in ("null", "failure"):
        for output in (0, COUNTER, ENTRY + 0x88):
            for callback in (False, True):
                yield fixture(route, [], 0xffffffff, 0x80000000, 0xffffffff, output, 0x200, callback)
    for priorities in ([], [1], THREE_PRIORITIES):
        for sentinel in (0, 0xffffffff):
            for priority in (0, 1, 2, 0x7fffffff, 0x80000000, 0xfffffffd, 0xfffffffe, 0xffffffff):
                for output in (0, COUNTER):
                    yield fixture("ok", priorities, sentinel, priority, 0x80000001, output, 0x200, False)
    for delta in (-0x70, -0x58, -0x18, -8, -4, -1, 0, 1, 4, 8, 0x18, 0x58, 0x70):
        for callback in (False, True):
            for output in (0, ENTRY + 0x70, HEAD + 8):
                yield fixture("ok", THREE_PRIORITIES, 0xffffffff, 0x7ffffffe, 0xffffffff, output, delta, callback)
    for callback, priorities in ((True, [1]), (2, THREE_PRIORITIES)):
        for sentinel in (0, 0xffffffff):
            for priority in (2, 0x80000000, 0xfffffffd):
                for output in (0, COUNTER):
                    yield fixture("ok", priorities, sentinel, priority, 0x1234, output, 0x200, callback)

    for delta in (-0x90, -0x80, -0x10, 0x10, 0x80, 0x90, PAGE - 0xf8 - ENTRY):
        for callback in (False, True):
            for output in (0, ENTRY + 0x88):
                yield fixture("ok", THREE_PRIORITIES, 0xffffffff, 0x80000000, 0xd031e476,
                              output, delta, callback)


def main():
    """Write the cases into the directory used by the differential verifier."""
    if len(sys.argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    destination = Path(sys.argv[1])
    destination.mkdir(parents=True, exist_ok=True)
    records = list(cases())
    assert len(records) == len({row["id"] for row in records}) == 238
    for row in records:
        (destination / (row["id"] + ".json")).write_text(json.dumps(row, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
