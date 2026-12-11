#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Generate synthetic FMOD cases for setting a path through a system handle."""
import json
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from harness import SANDBOX

ENTRY = "0x01106f20"
RESOLVE = "0x01108d50"
SET_PATH = "0x01111760"
SERVICES = "0x056d6ae8"
SYSTEM = 0x20
SOURCE = 0x300
SERVICE_OFFSET = 0x4000
REGISTRY = 0x4200
HEAD = REGISTRY + 8
OTHER_NODE = 0x4408


def pointer(offset):
    return "0x0" if offset is None else f"buf:arena+0x{offset:x}"


def stored_pointer(offset):
    return struct.pack("<Q", 0 if offset is None else SANDBOX + offset)


def registry_case(profile, length, status, manager):
    """Use the original resolver with an empty list, a missing handle, or either list position."""
    arena = bytearray([0xa3]) * 0x9800
    destination = SYSTEM + 0x93d0
    arena[destination + 256] = arena[destination + 512] = 0
    arena[SOURCE:SOURCE + length] = bytes(97 + i % 23 for i in range(length))
    arena[SOURCE + length] = 0
    arena[destination - 8:destination] = stored_pointer(manager)
    arena[SERVICE_OFFSET:SERVICE_OFFSET + 8] = stored_pointer(REGISTRY)
    node = SYSTEM + 8
    routes = {"first": [node, OTHER_NODE], "second": [OTHER_NODE, node], "empty": [],
              "absent": [OTHER_NODE], "null": [OTHER_NODE]}
    route = routes[profile]
    for current, successor in zip([HEAD] + route, route + [HEAD]):
        arena[current:current + 8] = stored_pointer(successor)
    row = {"schema": 1, "id": f"{profile}-{length}-{status}-{manager}", "address": ENTRY,
           "returns": "i32", "args": {"rdi": pointer(None if profile == "null" else SYSTEM),
                                      "rsi": pointer(SOURCE)},
           "buffers": {"arena": {"size": len(arena), "bytes": arena.hex()}},
           "memory": [{"addr": SERVICES, "bytes": stored_pointer(SERVICE_OFFSET).hex()}]}
    if status is not None:
        row["stubs"] = [{"address": SET_PATH, "argi": [0, 1], "ret": hex(status)}]
    return row


def resolver_case(handle, resolved, path, status, delegated):
    """Let the resolver replace the system pointer and choose the full result-register pattern."""
    row = registry_case("first", 1, None, None)
    row["id"] = f"resolve-{handle}-{resolved}-{path}-{status:x}-{delegated:x}"
    row["args"] = {"rdi": pointer(handle), "rsi": pointer(path)}
    row["stubs"] = [
        {"address": RESOLVE, "argi": [0, 1], "ret": hex(status),
         "writes": [{"arg": 1, "bytes": stored_pointer(resolved).hex()}]},
        {"address": SET_PATH, "argi": [0, 1], "ret": hex(delegated)},
    ]
    return row


def cases():
    """Cover both return paths and exercise the real circular-list lookup and path writes."""
    for profile in ("first", "second", "empty", "absent", "null"):
        for length in (0, 1, 254, 255, 256):
            for manager in (None, 0x810):
                yield registry_case(profile, length, None, manager)
        for status in (0, 0x25, 0xff, 0x100, 0xffffffff, 0x1234567800000042):
            yield registry_case(profile, 1, status, None)
    for handle, resolved, path in ((SYSTEM, 0x810, SOURCE), (None, 0x810, SOURCE),
                                   (SYSTEM, None, None), (0x810, SOURCE, 0x810)):
        for status in (0, 0x24, 0x25, 0xff, 0x100, 0x10000, 0x80000000, 0xffffffff,
                       0x1020304000000000, 0x1020304000000025):
            for delegated in (0, 0x1234567880000042):
                yield resolver_case(handle, resolved, path, status, delegated)


def main():
    """Write all named case files for the differential verifier."""
    if len(sys.argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    directory = Path(sys.argv[1])
    directory.mkdir(parents=True, exist_ok=True)
    records = list(cases())
    assert len(records) == len({row["id"] for row in records}) == 160
    for row in records:
        (directory / (row["id"] + ".json")).write_text(json.dumps(row, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
