#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Generate FMOD channel handle cases with a real system list or a scripted system lookup."""
from itertools import product
import json
from pathlib import Path
import struct
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from harness import SANDBOX

ENTRY = "0x01134fa0"
SYSTEM_LOOKUP = "0x01108ce0"
GUARD_SLOT = "0x057e3be0"
SERVICE_SLOT = "0x056d6ae8"
SYSTEM, OTHER = 0x300, 0x1000
SERVICES, SENTINEL = 0xe0, 0x140
POOL, NEW_POOL = 0xb000, 0xc000
OUT = 0x183
SLOT_BYTES = 0x2a0
ROUTES = {"first": (SYSTEM, OTHER), "second": (OTHER, SYSTEM), "absent": (OTHER,), "empty": ()}
MISMATCHES = ("wrong-slot", "wrong-system", "plus-one", "plus-two", "minus-one", "zero", "ones")


def pointer(offset):
    return "0x0" if offset is None else f"buf:arena+0x{offset:x}"


def address(offset):
    return struct.pack("<Q", 0 if offset is None else SANDBOX + offset)


def put(offset, data):
    return {"addr": pointer(offset), "bytes": data.hex()}


def stored_handle(tag, generation, variant):
    alternatives = {"wrong-slot": tag ^ 0x10000, "wrong-system": tag ^ 0x10000000,
                    "zero": 0, "ones": 0xffffffff, "exact": tag}
    if variant in alternatives:
        return alternatives[variant]
    delta = {"plus-one": 1, "plus-two": 2, "minus-one": -1}[variant]
    return (tag & 0xffff0000) | ((generation + delta) & 0xffff)


def registry_case(route="first", generation=0x203, slot=1, system_id=9, capacity=None,
                  stored_variant="exact", output="ordinary", upper=0x86543210, pool=True):
    """Populate only the accessed list nodes and channel record, including high slot indices."""
    tag = (system_id << 28) | (slot << 16) | generation
    channel = POOL + SLOT_BYTES * slot
    outputs = {"ordinary": OUT, "null": None, "low-zero": 0, "low-byte-zero": 0x100,
               "low-word-zero": 0x10000, "pool": SYSTEM + 0x250, "limit": SYSTEM + 0x248,
               "stored": channel + 0x110, "system-id": SYSTEM + 0x95a4}
    out = outputs[output]
    memory = [{"addr": GUARD_SLOT, "pointer": "arena+0xc0"},
              {"addr": SERVICE_SLOT, "bytes": address(SERVICES).hex()}]
    if out is not None:
        memory.append(put(out, bytes.fromhex("1ad236449607f82b")))
    memory.append(put(SERVICES, address(SENTINEL)))
    nodes = ROUTES[route]
    for node, successor in zip((SENTINEL,) + nodes, nodes + (SENTINEL,)):
        memory.append(put(node + 8, address(successor + 8)))
    stored = stored_handle(tag, generation, stored_variant)
    memory.extend((put(SYSTEM + 0x95a4, struct.pack("<I", system_id)),
                   put(OTHER + 0x95a4, struct.pack("<I", system_id ^ 3)),
                   put(SYSTEM + 0x248, struct.pack("<i", slot + 1 if capacity is None else capacity)),
                   put(SYSTEM + 0x250, address(POOL if pool else None)),
                   put(channel + 0x110, struct.pack("<I", stored))))
    size = max(channel + 0x120, (out or 0) + 10, OTHER + 0x95ac)
    label = f"{route}-{generation:x}-{slot:x}-{system_id:x}-{capacity}-{stored_variant}-{output}-{upper:x}-{int(pool)}"
    return {"schema": 1, "id": label, "address": ENTRY, "returns": "i32",
            "args": {"rdi": hex((upper << 32) | tag), "rsi": pointer(out)},
            "buffers": {"arena": {"size": size}}, "memory": memory}


def lookup_case(mode, status, system_id, generation=0x203, null_output=False):
    """Allow the system lookup to update the output, pool, limit, or slot before returning."""
    row = registry_case(system_id=system_id, generation=generation, output="null" if null_output else "ordinary")
    row["id"] = f"lookup-{mode}-{status:x}-{system_id:x}-{generation:x}-{int(null_output)}"
    new_channel = NEW_POOL + SLOT_BYTES
    row["buffers"]["arena"]["size"] = new_channel + 0x200
    tag = (system_id << 28) | 0x10000 | generation
    row["memory"].extend((put(OTHER + 0x248, struct.pack("<i", 2)), put(OTHER + 0x250, address(NEW_POOL)),
                          put(new_channel + 0x110, struct.pack("<I", tag))))
    system = OTHER if mode == "other-system" else SYSTEM
    writes = [{"arg": 1, "bytes": address(system).hex()}]
    stored = POOL + SLOT_BYTES + 0x110
    changes = {"write-output": (OUT, b"callback"), "shrink-pool": (SYSTEM + 0x248, struct.pack("<i", 1)),
               "drop-pool": (SYSTEM + 0x250, address(None)), "retag": (stored, struct.pack("<I", tag ^ 0x80000000)),
               "advance-tag": (stored, struct.pack("<I", tag + 2)), "move-pool": (SYSTEM + 0x250, address(NEW_POOL))}
    if mode in changes:
        writes.append(put(*changes[mode]))
    row["stubs"] = [{"address": SYSTEM_LOOKUP, "argi": [1], "argu32": [0], "ret": hex(status), "writes": writes}]
    return row


def cases():
    outputs = ("ordinary", "null", "stored", "pool", "limit", "system-id")
    for route, generation, out in product(ROUTES, (0, 1, 0x100, 0xfffe, 0xffff), outputs):
        yield registry_case(route=route, generation=generation, output=out)
    for generation, variant, upper in product((1, 0x203, 0x7fff, 0xfffe, 0xffff), MISMATCHES, (0, 0xfedcba98)):
        yield registry_case(route="second", generation=generation, stored_variant=variant, upper=upper)
    for slot in (0, 1, 7, 0x100, 0x800, 0xfff):
        for capacity in (-2147483648, -1, slot, slot + 1, 2147483647):
            yield registry_case(slot=slot, capacity=capacity, system_id=15)
    for system_id, out in product((0, 1, 8, 15), ("low-zero", "low-byte-zero", "low-word-zero", "system-id")):
        yield registry_case(route="second", system_id=system_id, output=out)
    for route, capacity in product(ROUTES, (-1, 10)):
        yield registry_case(route=route, pool=False, capacity=capacity)
    for mode in ("ordinary", "other-system", "write-output", "shrink-pool", "drop-pool", "retag", "advance-tag", "move-pool"):
        for system_id, status in product((0, 7, 15), (0, 0x7654321000000000, 1, 0x100, 0x80000000, 0xffffffff)):
            yield lookup_case(mode, status, system_id)
        yield lookup_case(mode, 0x100, 3, 0)
        yield lookup_case(mode, 0x100, 3, 0, True)
        yield lookup_case(mode, 0, 9, 1, True)


def main():
    """Write all synthetic channel resolver cases into the supplied directory."""
    destination = Path(sys.argv[1])
    destination.mkdir(parents=True, exist_ok=True)
    for row in cases():
        (destination / (row["id"] + ".json")).write_text(json.dumps(row, indent=2) + "\n")


if __name__ == "__main__":
    main()
