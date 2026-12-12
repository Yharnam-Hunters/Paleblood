#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Generate synthetic FMOD registered-DSP count cases. Usage: SCRIPT OUT_DIR."""
import json
from pathlib import Path
import struct
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from harness import PAGE, SANDBOX

SYSTEM = 0x40
DSP_HEAD = 0x190


def pointer(position):
    return f"buf:arena+0x{position:x}"


def fixture(case_id, arena, manager, output):
    return {"schema": 1, "id": case_id, "address": "0x011b4190", "returns": "i32",
            "args": {"rdi": pointer(manager) if manager else 0, "rsi": pointer(output) if output else 0},
            "buffers": {"arena": {"size": len(arena), "bytes": arena.hex()}}}


def manager_lists(length):
    arena = bytearray((i * 37 + i // 4 * 17 + 0x73) & 255 for i in range(0xc80))
    layouts = ((0x248, 0x30), (DSP_HEAD, 0x3c), (0x348, 0x28))
    for group, (head, identifier) in enumerate(layouts):
        count = length if head == DSP_HEAD else (length + group + 2) % 7
        order = (3, 1, 6, 0, 4, 2, 5)[:count]
        ring = [SYSTEM + head] + [0x480 + group * 0x240 + i * 0x48 for i in order]
        for i, node in enumerate(ring):
            struct.pack_into("<QQ", arena, node, SANDBOX + ring[(i + 1) % len(ring)], SANDBOX + ring[i - 1])
            struct.pack_into("<I", arena, node + identifier, 0x80000001 + 17 * i + 257 * group)
        if head == DSP_HEAD:
            dsps = ring
    return arena, dsps


def forward_list(case_id, size, manager, nodes, output):
    arena = bytearray(b"\x65" * size)
    head = manager + DSP_HEAD
    for node, successor in zip([head, *nodes], [*nodes, head]):
        struct.pack_into("<Q", arena, node, SANDBOX + successor)
    return fixture(case_id, arena, manager, output)


def cases():
    """Exercise list selection, count width, output aliases, and a page-ending sentinel."""
    for length in (0, 1, 3, 7):
        arena, dsps = manager_lists(length)
        for out in (0, 0xc40, dsps[0], dsps[-1] + 0x3c, 0xc41):
            yield fixture(f"{length}-0-{out:x}-0", arena, SYSTEM if out else 0, out)

    arena, dsps = manager_lists(3)
    arena.extend(bytes((j * 7 + 6) % 256 for j in range(PAGE - len(arena))))
    for node in dsps:
        struct.pack_into("<Q", arena, node + 8, SANDBOX + dsps[0])
    for out in (PAGE - 4, 0xc41):
        yield fixture(f"forward-only-0-{out:x}", arena, SYSTEM, out)

    for length in (254, 255, 256, 257, 511, 65535, 65536, 65537):
        nodes = list(range(0x900, 0x900 + length * 8, 8))
        yield forward_list(f"length-{length}", 0x910 + length * 8, SYSTEM, nodes[::2] + nodes[1::2], 0x40d)
    for count in (0, 1, 7):
        nodes = [0x440 + i * 0x20 for i in range(count)]
        yield forward_list(f"sentinel-page-end-{count}", PAGE, PAGE - 8 - DSP_HEAD, nodes, 0x241)


def main():
    """Write all uniquely named cases for the differential verifier."""
    if len(sys.argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    destination = Path(sys.argv[1])
    destination.mkdir(parents=True, exist_ok=True)
    records = list(cases())
    assert len(records) == len({row["id"] for row in records}) == 33
    for row in records:
        (destination / (row["id"] + ".json")).write_text(json.dumps(row, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
