#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Generate synthetic FMOD system handle lookup cases in the supplied directory."""
import json
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from harness import SANDBOX

SERVICE = 0x40
REGISTRY = 0x80
HEAD = REGISTRY + 8
NODES = (0x108, 0x148, 0x188, 0x1c8)
OUTPUT = 0x240


def pointer(offset):
    return "0x0" if offset is None else f"buf:arena+0x{offset:x}"


def packed(offset):
    return struct.pack("<Q", 0 if offset is None else SANDBOX + offset)


def registry_case(order, handle, output):
    """Build a writable circular list and a guarded output that can alias its nodes."""
    data = bytearray([0xa3]) * 0x300
    data[SERVICE:SERVICE + 8] = packed(REGISTRY)
    for node, successor in zip((HEAD,) + order, order + (HEAD,)):
        data[node:node + 8] = packed(successor)
    first = order[0] if order else None
    return {"schema": 1, "id": f"{len(order)}-{first}-{handle}-{output}", "address": "0x01108d50",
            "returns": "i32", "args": {"rdi": pointer(handle), "rsi": pointer(output)},
            "buffers": {"arena": {"size": len(data), "bytes": data.hex()}},
            "memory": [{"addr": "0x056d6ae8", "bytes": packed(SERVICE).hex()}]}


def cases():
    """Cover traversal, the sentinel on empty and populated lists, full handle width and early errors."""
    for order in ((), NODES[:1], NODES[:2], NODES, NODES[::-1]):
        for handle in (None, REGISTRY, REGISTRY + 1, NODES[0] - 8, NODES[1] - 8,
                       NODES[-1] - 8, 0x220, NODES[0] - 7):
            for output in (None, OUTPUT, HEAD, NODES[0], SERVICE):
                yield registry_case(order, handle, output)
    for order in ((), NODES, NODES[::-1]):
        first = str(order[0]) if order else ""
        for handle in (1, 7, 0xffffffff, 0x100000000, 0x4000000100000020, 0xfffffffffffffff8, 0xffffffffffffffff):
            for output in (None, OUTPUT):
                row = registry_case(order, 0x220, output)
                row["id"] = f"opaque-{first}-{handle:016x}-{output}"
                row["args"]["rdi"] = hex(handle)
                yield row
    for handle, output in ((None, None), (None, OUTPUT), (0x220, None)):
        for context in (0, 1, 0xfffffffffffffff0):
            row = registry_case((), handle, output)
            row["id"] = f"early-{handle}-{output}-{context:016x}"
            row["memory"][0]["bytes"] = struct.pack("<Q", context).hex()
            yield row
    profiles = (((), REGISTRY), (NODES, NODES[0] - 8), (NODES, NODES[-1] - 8), (NODES[::-1], NODES[1] - 8))
    for order, member in profiles:
        first = str(order[0]) if order else ""
        for mask in (1 << 32, 1 << 48, 1 << 63, 1 << 16, 1 << 8):
            row = registry_case(order, member, OUTPUT)
            row["id"] = f"identity-{first}-{member}-{mask:x}"
            row["args"]["rdi"] = hex((SANDBOX + member) ^ mask)
            yield row


def main():
    """Write all named case files for the differential verifier."""
    if len(sys.argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    directory = Path(sys.argv[1])
    directory.mkdir(parents=True, exist_ok=True)
    records = list(cases())
    assert len(records) == len({row["id"] for row in records}) == 271
    for row in records:
        (directory / (row["id"] + ".json")).write_text(json.dumps(row, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
