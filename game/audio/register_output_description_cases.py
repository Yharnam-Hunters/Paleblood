#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Generate synthetic FMOD output registration cases. Usage: SCRIPT OUT_DIR."""
import json
from pathlib import Path
import struct
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from harness import SANDBOX

ADDRESS = "0x011b4f40"
ALLOCATOR = "0x011aaea0"
SERVICES = "0x056d6ae8"
SYSTEM = 0x20
HEAD = SYSTEM + 0x348
COUNTER = SYSTEM + 0x428
PREVIOUS = 0x500
SERVICE = 0xc00


def pointer(offset):
    return f"buf:arena+0x{offset:x}"


def put_pointer(arena, offset, target):
    struct.pack_into("<Q", arena, offset, SANDBOX + target)


def registration(cid, arena, previous, count, pool, descriptor, allocation, output, writes=()):
    put_pointer(arena, HEAD, previous)
    put_pointer(arena, HEAD + 8, previous)
    put_pointer(arena, PREVIOUS, HEAD)
    put_pointer(arena, PREVIOUS + 8, HEAD)
    put_pointer(arena, SERVICE + 8, pool)
    struct.pack_into("<I", arena, COUNTER, count)
    allocator = {"address": ALLOCATOR, "argi": [0, 2], "argu32": [1, 3, 4],
                 "ret": pointer(allocation) if allocation else 0}
    if writes:
        allocator["writes"] = [{"arg": 0, "offset": offset - pool, "bytes": data}
                               for offset, data in writes]
    return {"schema": 1, "id": cid, "address": ADDRESS, "returns": "i32",
            "args": {"rdi": pointer(SYSTEM), "rsi": pointer(descriptor) if descriptor else 0,
                     "rdx": pointer(output) if output else 0},
            "buffers": {"arena": {"size": len(arena), "bytes": arena.hex()}},
            "memory": [{"addr": SERVICES, "pointer": f"arena+{SERVICE}"}],
            "stubs": [allocator]}


def cases():
    """Cover both failure exits, list and ID publication, interleaved copies and allocator writes."""
    entry, source = 0x600, 0x900
    for route in ("null", "allocation-failure", "ok"):
        for output in (0, 0xb40, COUNTER, entry + 0x88, source + 8, HEAD + 8, PREVIOUS):
            for count in (0, 0x80000001, 0xffffffff):
                for nonempty in (False, True):
                    arena = bytearray((i * 37 + 19) & 255 for i in range(0xc80))
                    cid = f"{route}-{output:x}-{count:x}-{int(nonempty)}"
                    yield registration(cid, arena, PREVIOUS if nonempty else HEAD, count,
                                       SERVICE + 16, 0 if route == "null" else source,
                                       entry if route == "ok" else 0, output)

    # The allocator can change the list's last link before the registration is appended.
    for previous in (HEAD, PREVIOUS):
        for output in (0, HEAD + 8):
            arena = bytearray((i * 37 + 19) & 255 for i in range(0xc80))
            new_tail = 0x540
            put_pointer(arena, new_tail, HEAD)
            put_pointer(arena, new_tail + 8, previous)
            writes = [(HEAD + 8, struct.pack("<Q", SANDBOX + new_tail).hex())]
            yield registration(f"allocator-relinks-{previous:x}-{output:x}", arena, previous,
                               0xffffffff, SERVICE + 16, source, entry, output, writes)

    entry = 0x880
    for delta in (-0x90, -0x80, -0x28, -0x10, -8, -4, -1, 0, 1, 4, 8, 0x10, 0x28, 0x80, 0x90):
        source = entry + delta
        for callback_writes in (False, True):
            writes = [(COUNTER, "ffffffff"), (source + 0x78, "a5b60217")] if callback_writes else []
            for output in (0, COUNTER, entry + 0x120):
                arena = bytearray((i * 37 + i // 8 * 11 + 0x53) & 255 for i in range(0xda0))
                cid = f"overlap-{delta:+x}-{int(callback_writes)}-{output:x}"
                yield registration(cid, arena, PREVIOUS, 0x10203040, SERVICE + 0x80,
                                   source, entry, output, writes)


def main():
    """Write one uniquely named fixture per comparison."""
    if len(sys.argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    destination = Path(sys.argv[1])
    destination.mkdir(parents=True, exist_ok=True)
    records = list(cases())
    assert len(records) == len({row["id"] for row in records}) == 220
    for record in records:
        (destination / (record["id"] + ".json")).write_text(json.dumps(record, indent=2) + "\n")
    print(f"{len(records)} synthetic cases written")
    return 0


if __name__ == "__main__":
    sys.exit(main())
