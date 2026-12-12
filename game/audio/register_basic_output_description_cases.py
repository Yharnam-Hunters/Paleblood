#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Generate synthetic fixtures for the short FMOD output descriptor. Usage: SCRIPT OUT_DIR."""
import json
from pathlib import Path
import struct
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from harness import PAGE, SANDBOX

ADDRESS = "0x011b4e10"
SYSTEM, HEAD, COUNTER = 0x20, 0x368, 0x448
PREVIOUS, SERVICE = 0x500, 0xc00


def pointer(position):
    return f"buf:arena+0x{position:x}" if position else 0


def fixture(case_id, arena, previous, count, pool, source, entry, output, writes=()):
    for where, target in ((HEAD, previous), (HEAD + 8, previous), (PREVIOUS, HEAD),
                          (PREVIOUS + 8, HEAD), (SERVICE + 8, pool)):
        struct.pack_into("<Q", arena, where, SANDBOX + target)
    struct.pack_into("<I", arena, COUNTER, count)
    allocator = {"address": "0x011aaea0", "argi": [0, 2], "argu32": [1, 3, 4], "ret": pointer(entry)}
    if writes:
        allocator["writes"] = [{"arg": 0, "offset": pos - pool, "bytes": data.hex()} for pos, data in writes]
    return {"schema": 1, "id": case_id, "address": ADDRESS, "returns": "i32",
            "args": {"rdi": pointer(SYSTEM), "rsi": pointer(source), "rdx": pointer(output)},
            "buffers": {"arena": {"size": len(arena), "bytes": arena.hex()}},
            "memory": [{"addr": "0x056d6ae8", "pointer": f"arena+{SERVICE}"}], "stubs": [allocator]}


def patterned(size):
    return bytearray((i * 37 + i // 8 * 11 + 0x53) & 255 for i in range(size))


def cases():
    """Exercise both error exits, each transfer width, guard boundaries and list/ID publication."""
    entry, source, pool = 0x600, 0x900, SERVICE + 16
    for route in ("null", "allocation-failure", "ok"):
        for output in (0, 0xb40, COUNTER, entry + 0x88, source + 8, HEAD + 8, PREVIOUS):
            for count in (0, 0x80000001, 0xffffffff):
                for previous in (HEAD, PREVIOUS):
                    case_id = f"{route}-{output:x}-{count:x}-{int(previous == PREVIOUS)}"
                    arena = bytearray((i * 37 + 19) & 255 for i in range(0xc80))
                    yield fixture(case_id, arena, previous, count, pool, 0 if route == "null" else source,
                                  entry if route == "ok" else 0, output)

    for previous in (HEAD, PREVIOUS):
        for output in (0, HEAD + 8):
            alternate = 0x540
            arena = bytearray((i * 37 + 19) & 255 for i in range(0xc80))
            struct.pack_into("<QQ", arena, alternate, SANDBOX + HEAD, SANDBOX + previous)
            writes = [(HEAD + 8, struct.pack("<Q", SANDBOX + alternate))]
            yield fixture(f"allocator-relinks-{previous:x}-{output:x}", arena, previous,
                          0xffffffff, pool, source, entry, output, writes)

    entry = 0x880
    for delta in (-0x90, -0x80, -0x28, -0x10, -8, -4, -1, 0, 1, 4, 8, 0x10, 0x28, 0x80, 0x90):
        for update in (False, True):
            source = entry + delta
            writes = [(COUNTER, bytes.fromhex("ffffffff")), (source + 0x78, bytes.fromhex("a5b60217"))] if update else []
            for output in (0, COUNTER, entry + 0x120):
                yield fixture(f"overlap-{delta:+x}-{int(update)}-{output:x}", patterned(0xda0), PREVIOUS,
                              0x10203040, SERVICE + 0x80, source, entry, output, writes)

    # A short descriptor can end exactly at the protected page. Compare allocator
    # changes to a copied field, the skipped word, and untouched registration storage.
    entry = 0x600
    for source in (0x900, PAGE - 0x60):
        for result in (0, entry):
            for role, pos in (("copied", source + 0x30), ("omitted", source + 0x20), ("destination", entry + 0x100)):
                for previous in (PREVIOUS, HEAD):
                    case_id = f"allocator-write-{role}-{source:x}-{result:x}-{previous:x}"
                    writes = [(pos, bytes(i * 11 + 3 for i in range(16)))]
                    yield fixture(case_id, patterned(PAGE), previous, 0xfffffffe, pool, source, result, COUNTER, writes)


def main():
    """Write all uniquely named synthetic cases."""
    if len(sys.argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    destination = Path(sys.argv[1])
    destination.mkdir(parents=True, exist_ok=True)
    records = list(cases())
    assert len(records) == len({row["id"] for row in records}) == 244
    for row in records:
        (destination / (row["id"] + ".json")).write_text(json.dumps(row, indent=2) + "\n")
    print(f"{len(records)} synthetic cases written")
    return 0


if __name__ == "__main__":
    sys.exit(main())
