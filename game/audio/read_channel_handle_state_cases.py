#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Generate synthetic checked FMOD channel queries, including the original backend dispatch."""
from itertools import product
import json
from pathlib import Path
import struct
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from harness import EBOOT_BASE, IMAGE, SANDBOX

ENTRY = "0x01131020"
RESOLVE = "0x01134fa0"
QUERY = "0x01137800"
LOOKUP_SYSTEM = "0x01108ce0"
GUARD_SLOT = "0x057e3be0"
SERVICE_SLOT = "0x056d6ae8"
BACKEND_TABLES = (0x056d1a10, 0x056d6b30)

SYSTEM, POOL, BACKEND = 0x200, 0x600, 0xee0
OUT = 0xf81
CHANNEL_SIZE = 0x2a0
FILL = 0xc3
PROFILES = ("zero", "system-error", "no-pool", "limit", "generation-one",
            "generation-two", "inactive", "state", "clear", "wildcard")


def pointer(offset):
    return "0x0" if offset is None else f"buf:arena+0x{offset:x}"


def address(offset):
    return struct.pack("<Q", SANDBOX + offset)


def put_pointer(arena, at, offset):
    struct.pack_into("<Q", arena, at, 0 if offset is None else SANDBOX + offset)


def handle(system_id, slot, generation):
    return (system_id << 28) | (slot << 16) | generation


def channel_pool(arena, system, pool, backend, slot, capacity, stored_tag, flags, *, attached=True):
    """Populate the channel slot inspected by the real handle resolver and query."""
    receiver = pool + CHANNEL_SIZE * slot
    struct.pack_into("<I", arena, system + 0x248, capacity)
    put_pointer(arena, system + 0x250, pool if attached else None)
    put_pointer(arena, receiver + 0x90, backend)
    struct.pack_into("<I", arena, receiver + 0x110, stored_tag)
    struct.pack_into("<I", arena, receiver + 0x114, flags)
    return receiver


def system_list(arena, services, registry, systems):
    """Link the registered systems through their embedded nodes and the list sentinel."""
    put_pointer(arena, services, registry)
    for node, successor in zip((registry,) + systems, systems + (registry,)):
        put_pointer(arena, node + 8, successor + 8)
    return {"addr": SERVICE_SLOT, "bytes": address(services).hex()}


def install_backend(arena, backend, table, state):
    struct.pack_into("<Q", arena, backend, IMAGE + table - EBOOT_BASE)
    arena[backend + 0x4c] = state


def case(name, arena, tag, upper, out, *, service=None, stubs=None):
    memory = [{"addr": GUARD_SLOT, "pointer": "arena+0xc0"}]
    if service is not None:
        memory.append(service)
    row = {"schema": 1, "id": name, "address": ENTRY, "returns": "i32",
           "args": {"rdi": hex((upper << 32) | tag), "rsi": pointer(out)},
           "buffers": {"arena": {"size": len(arena), "bytes": arena.hex()}}, "memory": memory}
    if stubs is not None:
        row["stubs"] = stubs
    return row


def resolver_case(profile, out, upper, result):
    generation = {"zero": 0, "wildcard": 0xffff}.get(profile, 0x283)
    tag = handle(9, 1, generation)
    arena = bytearray([FILL]) * 0x1040
    delta = {"generation-one": 1, "generation-two": 2, "wildcard": 8}.get(profile, 0)
    channel_pool(arena, SYSTEM, POOL, None if profile == "inactive" else BACKEND, 1,
                 1 if profile == "limit" else 2, tag + delta, int(profile in ("state", "wildcard")),
                 attached=profile != "no-pool")
    stubs = []
    if profile != "zero":
        stubs.append({"address": LOOKUP_SYSTEM, "argi": [1], "argu32": [0],
                      "ret": "0x1" if profile == "system-error" else "0x0",
                      "writes": [{"arg": 1, "bytes": address(SYSTEM).hex()}]})
    if result is not None:
        stubs.append({"address": QUERY, "argi": [0, 1], "ret": hex(result)})
    return case(f"{profile}-{out}-{upper:x}-{result}", arena, tag, upper, out, stubs=stubs)


def stock_case(route, profile, out, table, state):
    tag = handle(9, 1, 0x283)
    arena = bytearray([FILL]) * 0xc040
    other = 0x1500
    systems = {"second": (other, SYSTEM), "first": (SYSTEM, other), "absent": (other,)}[route]
    service = system_list(arena, 0x1250, 0x1200, systems)
    for system, system_id in ((SYSTEM, 9), (other, 8)):
        struct.pack_into("<I", arena, system + 0x95a4, system_id)
    flags = {"virtual": 0x200, "on": 0x201, "clear": 0x100, "inactive": 0x201}[profile]
    channel_pool(arena, SYSTEM, POOL, None if profile == "inactive" else BACKEND, 1, 2, tag, flags)
    install_backend(arena, BACKEND, table, state)
    return case(f"stock-{route}-{profile}-{out}-{table:x}-{state:x}", arena, tag, 0xb8a5f174, out,
                service=service)


def forwarded_case(status, answer, out, fill):
    tag = handle(9, 1, 0x283)
    arena = bytearray([FILL]) * 0x1040
    receiver = channel_pool(arena, SYSTEM, POOL, BACKEND, 1, 2, tag, 1)
    writes = [{"arg": 1, "bytes": address(receiver).hex()}]
    query = {"address": QUERY, "argi": [0, 1], "ret": hex(answer)}
    if out is not None:
        writes.append({"addr": pointer(out), "bytes": f"{fill:02x}"})
        query["argmem"] = [{"arg": 1, "size": 1}]
        query["writes"] = [{"arg": 1, "bytes": "b7"}]
    resolver = {"address": RESOLVE, "argi": [1], "argu32": [0], "writes": writes, "ret": hex(status)}
    return case(f"forward-{status:x}-{answer:x}-{out}-{fill:x}", arena, tag, 0x76543210, out,
                stubs=[resolver, query])


def relocated_case(system_id, slot, route, target):
    system, other = 0x220, 0x610
    pool = (0xb800, 0xc800)[system_id & 1]
    backend = 0xe000 + slot * 0x110
    tag = handle(system_id, slot, 0xffff if route == "wildcard" else 0x2c8)
    arena = bytearray([FILL]) * 0x10800
    # Wildcard handles resolve even when their stored generation differs.
    stored_tag = tag - 5 if route == "wildcard" else tag
    receiver = channel_pool(arena, system, pool, backend, slot,
                            slot if route == "over-limit" else slot + 1, stored_tag, 0x200)
    struct.pack_into("<I", arena, system + 0x95a4, system_id)
    struct.pack_into("<I", arena, other + 0x95a4, system_id ^ 1)
    service = system_list(arena, 0x100, 0x140, (other,) if route == "absent" else (other, system))
    install_backend(arena, backend, BACKEND_TABLES[slot % 2], 0x20 if slot % 2 == 0 else 0x9f)
    out = {"aligned": 0x10000, "flag": receiver + 0x114, "backend": backend + 0x4c,
           "index": system + 0x95a4, "clear": 0x10707}[target]
    return case(f"moving-{system_id:x}-{slot}-{route}-{target}", arena, tag, 0x8cdef123, out,
                service=service)


def argument_case(tag, resolved, out, status):
    arena = bytearray([FILL]) * 0x1040
    channel_pool(arena, SYSTEM, POOL, BACKEND, 1, 2, handle(9, 1, 0x283), 1)
    resolver = {"address": RESOLVE, "argi": [1], "argu32": [0], "ret": hex(status),
                "writes": [{"arg": 1, "bytes": address(resolved).hex()}]}
    query = {"address": QUERY, "argi": [0, 1], "ret": "0x7134bc80"}
    return case(f"arguments-{tag:x}-{resolved:x}-{out}-{status:x}", arena, tag, 0, out,
                stubs=[resolver, query])


def zero_generation_case(tag, out):
    arena = bytearray([FILL]) * 0x1040
    channel_pool(arena, SYSTEM, POOL, BACKEND, 1, 2, handle(9, 1, 0), 0)
    return case(f"zero-generation-{tag:x}-{out}", arena, tag, 0, out, stubs=[])


def cases():
    outputs = (None, OUT, 0, 0x100)
    for upper, out in product((0, 0x76543210), outputs):
        for profile in PROFILES:
            yield resolver_case(profile, out, upper, None)
        for status in (0x1234567800000000, 0x80000000, 0x100, 0xdeadbeef):
            yield resolver_case("state", out, upper, status)
    for args in product(("second", "first", "absent"), ("virtual", "on", "clear", "inactive"),
                        (None, OUT, BACKEND + 0x4c), BACKEND_TABLES, (0x20, 0xdf)):
        yield stock_case(*args)
    statuses = (0x1234567800000000, 1, 0x100, 0x10000, 0x80000000, 0xffffffff)
    for args in product(statuses, (0x1234567800000000, 0xfeedc0de), outputs, (0, 0xa9)):
        yield forwarded_case(*args)
    for args in product((0, 5, 15), (0, 2, 3), ("exact", "wildcard", "absent", "over-limit"),
                        ("aligned", "flag", "backend", "index", "clear")):
        yield relocated_case(*args)
    boundary_handles = (0, 0x100, 0x10000, 0x100000000, 0x2277889900000100, 0x91235aa5)
    for args in product(boundary_handles, (0, 0x100, POOL, OUT), (None, OUT), (0, 0x24)):
        yield argument_case(*args)
    for tag, out in product((0, 0x10000, 0x100000000), (None, OUT, 0)):
        yield zero_generation_case(tag, out)


def main():
    """Write all synthetic channel-handle queries into the supplied directory."""
    destination = Path(sys.argv[1])
    destination.mkdir(parents=True, exist_ok=True)
    for row in cases():
        (destination / (row["id"] + ".json")).write_text(json.dumps(row, indent=2) + "\n")


if __name__ == "__main__":
    main()
