#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Generate synthetic indexed FMOD output ID cases. Usage: SCRIPT OUT_DIR."""
import json
from pathlib import Path
import struct
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from harness import PAGE, SANDBOX

SYSTEM, OUTPUT_HEAD, OUTPUT_ID = 0x40, 0x348, 0x28
ADDRESS = "0x011b4230"


def pointer(position):
    return f"buf:arena+0x{position:x}"


def fixture(case_id, arena, manager, index, high, output):
    return {"schema": 1, "id": case_id, "address": ADDRESS, "returns": "i32",
            "args": {"rdi": pointer(manager) if manager else 0, "rsi": hex((high << 32) | (index & 0xffffffff)),
                     "rdx": pointer(output) if output else 0},
            "buffers": {"arena": {"size": len(arena), "bytes": arena.hex()}}}


def link_ring(arena, nodes):
    for i, node in enumerate(nodes):
        struct.pack_into("<QQ", arena, node, SANDBOX + nodes[(i + 1) % len(nodes)], SANDBOX + nodes[i - 1])


def manager_lists(count):
    arena = bytearray((i * 37 + i // 4 * 17 + 0x73) & 255 for i in range(0xc80))
    for group, (head, identifier) in enumerate(((0x248, 0x30), (0x190, 0x3c), (OUTPUT_HEAD, OUTPUT_ID))):
        length = count if head == OUTPUT_HEAD else (count + group + 2) % 7
        order = (3, 1, 6, 0, 4, 2, 5)[:length]
        nodes = [SYSTEM + head] + [0x480 + group * 0x240 + i * 0x48 for i in order]
        link_ring(arena, nodes)
        for i, node in enumerate(nodes):
            struct.pack_into("<I", arena, node + identifier, 0x80000001 + 17 * i + 257 * group)
        if head == OUTPUT_HEAD:
            outputs = nodes
    return arena, outputs


def cases():
    """Exercise signed bounds, null or missing entries, result width and output aliasing."""
    for length in (0, 1, 3, 7):
        arena, outputs = manager_lists(length)
        for index in (-0x80000000, -1, 0, 1, 2, 6, 7, 0x7fffffff):
            for out in (0, 0xc40, outputs[0], outputs[-1] + OUTPUT_ID, 0xc41):
                if not out and index not in (0, -1):
                    continue
                manager = 0 if not out or (index < 0 and out == 0xc40) else SYSTEM
                for high in ((0, 0xafe40f53) if index in (-1, 0, 1) and out == 0xc40 else (0,)):
                    yield fixture(f"{length}-{index}-{out:x}-{high:x}", arena, manager, index, high, out)

    for mode in ("forward-only", "null-first", "null-second"):
        arena, outputs = manager_lists(3)
        arena.extend(bytes((j * 7 + 6) % 256 for j in range(PAGE - len(arena))))
        for node in outputs:
            struct.pack_into("<Q", arena, node + 8, SANDBOX + outputs[0])
        last_index = 3
        if mode != "forward-only":
            last_index = 0 if mode == "null-first" else 1
            struct.pack_into("<Q", arena, outputs[last_index], 0)
        for index in range(last_index + 1):
            for out in (PAGE - 4, 0xc41):
                yield fixture(f"{mode}-{index}-{out:x}", arena, SYSTEM, index, 0, out)

    for length in (1, 3):
        nodes = [0x658, 0x580, PAGE - OUTPUT_ID - 4][-length:]
        arena = bytearray(b"\xd2" * PAGE)
        link_ring(arena, [SYSTEM + OUTPUT_HEAD, *nodes])
        for i, node in enumerate(nodes):
            struct.pack_into("<I", arena, node + OUTPUT_ID, 0xa60102b3 + i)
        for index in (0, 1, 2, 3, 0xfe, 0xff, 0x100, 0x101, 0xffff, 0x10000, 0x10001, 0x7fffffff, 0x80000001):
            for high in (0, 0x87654321):
                yield fixture(f"id-boundary-{length}-{index:x}-{high:x}", arena, SYSTEM, index, high, 0x491)


def main():
    """Write all uniquely named cases for the differential verifier."""
    if len(sys.argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    destination = Path(sys.argv[1])
    destination.mkdir(parents=True, exist_ok=True)
    records = list(cases())
    assert len(records) == len({row["id"] for row in records}) == 214
    for row in records:
        (destination / (row["id"] + ".json")).write_text(json.dumps(row, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
