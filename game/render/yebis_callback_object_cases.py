#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Synthetic producer/object callback cases. Usage: SCRIPT OUT_DIR.

Owned spans describe only the fields exercised here. Real-method profiles run
the observed original producer and reference methods without invoking deletion.
Scripted profiles separately vary ignored status results and callback writes.
"""
import copy
import json
from pathlib import Path
import struct
import sys

ADDRESS = "0x00fb6b00"
STATE = "0x05865ed0"
GUARD = "0x057e3be0"
PRODUCER = "0x01071890"
OTHER_PRODUCER = "0x01071810"
ADD_REFERENCE = "0x01082ca0"
RELEASE_REFERENCE = "0x01082cb0"
STATE_BYTES = 0x200
PRODUCER_BYTES = 0xa50
OBJECT_BYTES = 0x100
TABLE_BYTES = 0x100


def pointer(name, offset=0):
    """Use named fixture storage with explicit offsets."""
    return f"buf:{name}+{offset}"


def case(cid, profile="script", state="state-a", state_offset=16,
         producer="producer-a", producer_offset=16, object_name="object-a",
         object_offset=16, table="object-table-a", count=1,
         produce_status=0, release_status=0, produce_writes=None,
         release_writes=None, incoming=None, stack=None):
    """Keep every reached pointer valid and every scripted call observable."""
    assert profile in ("script", "real")
    assert state in ("state-a", "state-b") and producer in ("producer-a", "producer-b")
    assert object_name in ("object-a", "object-b") and table in ("object-table-a", "object-table-b")
    assert state_offset in (0, 16, 64) and producer_offset in (0, 16, 64)
    assert object_offset in (0, 16, 64) and 0 <= count <= 0xffffffff
    assert profile != "real" or count != 0, "real count zero would invoke deletion"
    args = {"rdi": "0x1234567800000002", "rsi": "0x2345678912345678",
            "rdx": "0x3456789abcdef012", "rcx": "0x456789abcdef0123",
            "r8": "0x56789abcdef01234", "r9": "0x6789abcdef012345",
            "rax": "0xfedcba9876543200"}
    args.update({f"xmm{i}": f"{(i + 1) * 0x11:02x}" * 16 for i in range(8)})
    assert not set(incoming or {}) - set(args)
    args.update(incoming or {})
    buffers = {name: {"size": STATE_BYTES, "bytes": "a5" * STATE_BYTES}
               for name in ("state-a", "state-b")}
    buffers.update({name: {"size": PRODUCER_BYTES, "bytes": "b6" * PRODUCER_BYTES}
                    for name in ("producer-a", "producer-b")})
    buffers.update({name: {"size": OBJECT_BYTES, "bytes": "c7" * OBJECT_BYTES}
                    for name in ("object-a", "object-b")})
    buffers.update({name: {"size": TABLE_BYTES}
                    for name in ("producer-table-a", "producer-table-b",
                                 "object-table-a", "object-table-b")})
    buffers["guard"] = {"size": 32, "bytes": "d8" * 32}
    memory = [{"addr": STATE, "pointer": f"{state}+{state_offset}"},
              {"addr": GUARD, "pointer": "guard+0"}]
    for name in ("state-a", "state-b"):
        base = state_offset if name == state else 64
        chosen = producer if name == state else "producer-b"
        memory += [{"addr": pointer(name, base + 0x10), "pointer": "producer-b+64"},
                   {"addr": pointer(name, base + 0x18),
                    "pointer": f"{chosen}+{producer_offset if name == state else 64}"},
                   {"addr": pointer(name, base + 0x20), "pointer": "producer-b+64"}]
    for name in ("producer-a", "producer-b"):
        base = producer_offset if name == producer else 64
        table_name = "producer-table-a" if name == "producer-a" else "producer-table-b"
        memory += [{"addr": pointer(name, base), "pointer": table_name + "+0"},
                   {"addr": pointer(name, base + 0x9c0), "pointer": f"{object_name}+{object_offset}"}]
    for name in ("producer-table-a", "producer-table-b"):
        for slot in range(13):
            target = PRODUCER if slot == 12 and name == "producer-table-a" else OTHER_PRODUCER
            memory.append({"addr": pointer(name, slot * 8), "guest": target})
    for name in ("object-a", "object-b"):
        base = object_offset if name == object_name else 64
        memory += [{"addr": pointer(name, base), "pointer": table + "+0"},
                   {"addr": pointer(name, base + 8), "bytes": struct.pack("<II", count, 0x55aa55aa).hex()}]
    for name in ("object-table-a", "object-table-b"):
        memory += [{"addr": pointer(name), "guest": ADD_REFERENCE},
                   {"addr": pointer(name, 8),
                    "guest": RELEASE_REFERENCE if name == "object-table-a" else ADD_REFERENCE}]
    stubs = []
    for target in (PRODUCER, OTHER_PRODUCER):
        if profile == "real" and target == PRODUCER:
            continue
        entry = {"address": target, "argc": 2, "argi": [0],
                 "argmem": [{"arg": 0, "offset": 8, "size": 8}],
                 "ret": hex(produce_status),
                 "writes": [{"arg": 1, "pointer": f"{object_name}+{object_offset}"}] +
                           copy.deepcopy(produce_writes or [])}
        stubs.extend(copy.deepcopy(entry) for _ in range(3))
    if profile != "real":
        for target in (ADD_REFERENCE, RELEASE_REFERENCE):
            entry = {"address": target, "argc": 1, "argi": [0],
                     "argmem": [{"arg": 0, "offset": 8, "size": 8}],
                     "ret": hex(release_status), "writes": copy.deepcopy(release_writes or [])}
            stubs.extend(copy.deepcopy(entry) for _ in range(3))
    return {"schema": 1, "address": ADDRESS, "id": cid, "returns": "i64",
            "args": args, "buffers": buffers, "memory": memory, "stubs": stubs,
            "stack": list(stack) if stack is not None else ["0x1234", "0x2345", "0x3456", "0x4567"]}


def cases():
    """Distinguish both dispatches, full pointers, side effects and ignored inputs."""
    rows = [case("script-default")]
    for status in (1, 0x80000000, 0xffffffff, 0x100000000,
                   0x8000000000000000, 0xffffffffffffffff):
        rows += [case(f"producer-status-{status:016x}", produce_status=status),
                 case(f"release-status-{status:016x}", release_status=status)]
    for state in ("state-a", "state-b"):
        for offset in (0, 64):
            rows.append(case(f"state-{state}-{offset}", state=state, state_offset=offset))
    for producer in ("producer-a", "producer-b"):
        for offset in (0, 64):
            rows.append(case(f"producer-{producer}-{offset}", producer=producer, producer_offset=offset))
    for name in ("object-a", "object-b"):
        for offset in (0, 16, 64):
            if name == "object-a" and offset == 16:
                continue
            rows.append(case(f"output-{name}-{offset}", object_name=name, object_offset=offset))
    rows.append(case("release-table-b", table="object-table-b"))
    for count in (0, 2, 0x7fffffff, 0x80000000, 0xfffffffe, 0xffffffff):
        rows.append(case(f"count-{count:08x}", count=count))
    for count in (0, 1, 0x80000000, 0xffffffff):
        rows.append(case(f"producer-count-write-{count:08x}",
                         produce_writes=[{"addr": pointer("object-a", 24),
                                          "bytes": struct.pack("<I", count).hex()}]))
        rows.append(case(f"release-count-write-{count:08x}",
                         release_writes=[{"arg": 0, "offset": 8,
                                          "bytes": struct.pack("<I", count).hex()}]))
    rows.append(case("producer-changes-output-table", produce_writes=[
        {"addr": pointer("object-a", 16), "pointer": "object-table-b+0"}]))
    for when in ("producer", "release"):
        keyword = "produce_writes" if when == "producer" else "release_writes"
        rows.append(case(when + "-changes-global-state", **{
            keyword: [{"addr": STATE, "pointer": "state-b+64"}]}))
        rows.append(case(when + "-changes-producer-field", **{
            keyword: [{"addr": pointer("state-a", 16 + 0x18), "pointer": "producer-b+64"}]}))
    for register in ("rdi", "rsi", "rdx", "rcx", "r8", "r9", "rax"):
        for value in ("0", "0xffffffffffffffff"):
            rows.append(case(f"ignored-{register}-{value}", incoming={register: value}))
    for index in range(8):
        for fill in ("00", "ff"):
            rows.append(case(f"ignored-xmm{index}-{fill}", incoming={f"xmm{index}": fill * 16}))
    for value in ("0", "0xffffffffffffffff"):
        rows.append(case(f"ignored-stack-{value}", stack=[value] * 4))
    for name in ("object-a", "object-b"):
        for count in (1, 2, 0x7fffffff, 0x80000000, 0xffffffff):
            rows.append(case(f"real-reference-{name}-{count:08x}", profile="real",
                             object_name=name, count=count))
    return rows


def main():
    """Write distinct deterministic dictionaries into the requested directory."""
    if len(sys.argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    rows = cases()
    assert len({row["id"] for row in rows}) == len(rows)
    inputs = [json.dumps({k: v for k, v in row.items() if k != "id"}, sort_keys=True) for row in rows]
    assert len(set(inputs)) == len(rows)
    output = Path(sys.argv[1])
    output.mkdir(parents=True, exist_ok=True)
    for row in rows:
        (output / (row["id"] + ".json")).write_text(json.dumps(row, indent=2) + "\n")
    print(f"{len(rows)} distinct synthetic cases written")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
