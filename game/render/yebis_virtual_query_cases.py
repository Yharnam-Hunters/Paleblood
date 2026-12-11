#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Synthetic signed-query predicate cases. Usage: SCRIPT OUT_DIR.

Scripted profiles observe the full self pointer and return controlled query bits.
Real-method profiles execute either observed original slot implementation, with
valid owned storage. They do not execute an unobserved caller or infer full sizes.
"""
import copy
import json
from pathlib import Path
import struct
import sys


ADDRESS = "0x00fb6e20"
METHODS = ["0x00fb6c70", "0x00fb6c80", "0x00fb6e00",
           "0x00fb6da0", "0x00fb6d40", "0x00fb6e10"]
ALTERNATE_QUERY = "0x00fb22c0"
OBJECT_BYTES = 0x100
INSTANCE_BYTES = 0x80
TABLE_BYTES = 0x80


def pointer(name, offset=0):
    """Use named owned buffers instead of copied sandbox addresses."""
    return f"buf:{name}+{offset}"


def case(cid, profile="script-a", result=1, object_offset=16, table_offset=8,
         count=0x80000000, instance_present=True, nested=1, flag=0,
         excluded=0, writes=None, incoming=None, stack=None):
    """Supply valid prefixes, observable nonselected slots and finite callbacks."""
    assert profile in ("script-a", "script-b", "real-base", "real-alternate")
    assert object_offset in (0, 8, 16, 64) and table_offset in (0, 8, 24)
    assert 0 <= result <= 0xffffffffffffffff and 0 <= count <= 0xffffffff
    assert 0 <= nested <= 0xffffffffffffffff and 0 <= excluded <= 0xffffffffffffffff
    assert 0 <= flag <= 0xff and object_offset + 0x18 <= OBJECT_BYTES
    args = {"rdi": pointer("object", object_offset), "rax": "0xfedcba9876543210",
            "rsi": pointer("spare", 16), "rdx": "0x3456789abcdef012",
            "rcx": "0x100000000", "r8": "0x8000000000000000", "r9": "0x1"}
    args.update({f"xmm{i}": f"{(i + 1) * 0x11:02x}" * 16 for i in range(8)})
    assert not set(incoming or {}) - (set(args) - {"rdi"})
    args.update(incoming or {})
    table = "table-b" if profile == "script-b" else "table-a"
    memory = [{"addr": args["rdi"], "pointer": f"{table}+{table_offset}"},
              {"addr": pointer("object", object_offset + 8),
               "bytes": struct.pack("<II", count, 0x55aa55aa).hex()},
              {"addr": pointer("object", object_offset + 0x10),
               **({"pointer": "instance+16"} if instance_present else {"bytes": "00" * 8})},
              {"addr": pointer("instance", 16), "bytes": f"{flag:02x}"},
              {"addr": pointer("instance", 16 + 0x18), "bytes": struct.pack("<Q", nested).hex()},
              {"addr": pointer("instance", 16 + 0x40), "bytes": struct.pack("<Q", excluded).hex()}]
    for table_name in ("table-a", "table-b"):
        methods = list(METHODS)
        if table_name == "table-b":
            methods[5] = ALTERNATE_QUERY
        if profile == "real-alternate" and table_name == table:
            methods[5] = ALTERNATE_QUERY
        for slot, method in enumerate(methods):
            memory.append({"addr": pointer(table_name, table_offset + 8 * slot), "guest": method})
    selected = ALTERNATE_QUERY if profile in ("script-b", "real-alternate") else METHODS[5]
    stubs = []
    for method in METHODS + [ALTERNATE_QUERY]:
        if profile.startswith("real-") and method == selected:
            continue
        entry = {"address": method, "argc": 1, "argi": [0],
                 "argmem": [{"arg": 0, "offset": 8, "size": 8}],
                 "ret": hex(result if method == selected else 1),
                 "writes": copy.deepcopy(writes or [])}
        stubs.extend(copy.deepcopy(entry) for _ in range(3))
    return {"schema": 1, "address": ADDRESS, "id": cid, "returns": "i8", "args": args,
            "buffers": {"object": {"size": OBJECT_BYTES, "bytes": "a5" * OBJECT_BYTES},
                        "spare": {"size": OBJECT_BYTES, "bytes": "c7" * OBJECT_BYTES},
                        "instance": {"size": INSTANCE_BYTES, "bytes": "b6" * INSTANCE_BYTES},
                        "table-a": {"size": TABLE_BYTES}, "table-b": {"size": TABLE_BYTES}},
            "memory": memory, "stubs": stubs,
            "stack": list(stack) if stack is not None else ["0x1234", "0x2345", "0x3456", "0x4567"]}


def cases():
    """Distinguish signed DWORD gates, slot dispatch, side effects and ignored bits."""
    rows = []
    for profile in ("script-a", "script-b"):
        for low in (0, 1, 2, 0x7f, 0x80, 0xff, 0x100, 0x10000,
                    0x7fffffff, 0x80000000, 0x80000001, 0xfffffffe, 0xffffffff):
            for upper in (0, 1, 0x80000000, 0xffffffff):
                value = (upper << 32) | low
                rows.append(case(f"{profile}-result-{value:016x}", profile, value))
    for profile in ("real-base", "real-alternate"):
        for present in (False, True):
            for nested in (0, 1, 0x100000000):
                for excluded in (0, 1, 0x8000000000000000):
                    for flag in (0, 0x80):
                        rows.append(case(f"{profile}-fields-{int(present)}-{nested:x}-{excluded:x}-{flag:02x}",
                                         profile, instance_present=present, nested=nested,
                                         excluded=excluded, flag=flag))
    for offset in (0, 8, 64):
        rows.append(case(f"object-offset-{offset}", object_offset=offset))
    for offset in (0, 24):
        rows.append(case(f"table-offset-{offset}", table_offset=offset))
    for count in (0, 1, 0x100, 0xffffffff):
        rows.append(case(f"ignored-reference-count-{count:08x}", count=count))
    for count in (0, 1, 0x80000000, 0xffffffff):
        rows.append(case(f"callback-count-{count:08x}", result=0,
                         writes=[{"arg": 0, "offset": 8, "bytes": struct.pack("<I", count).hex()}]))
    rows.append(case("callback-replaces-vtable", result=0,
                     writes=[{"arg": 0, "pointer": "table-b+8"}]))
    rows.append(case("callback-clears-instance", result=1,
                     writes=[{"arg": 0, "offset": 0x10, "bytes": "00" * 8}]))
    for register in ("rax", "rsi", "rdx", "rcx", "r8", "r9"):
        for value in ("0", "0xffffffffffffffff"):
            rows.append(case(f"ignored-{register}-{value}", incoming={register: value}))
    for index in range(8):
        for fill in ("00", "ff"):
            rows.append(case(f"ignored-xmm{index}-{fill}", incoming={f"xmm{index}": fill * 16}))
    for value in ("0", "0xffffffffffffffff"):
        rows.append(case(f"ignored-stack-{value}", stack=[value] * 4))
    return rows


def main():
    """Write distinct deterministic synthetic dictionaries with hyphen-only IDs."""
    if len(sys.argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    rows = cases()
    inputs = [json.dumps({k: v for k, v in row.items() if k != "id"}, sort_keys=True) for row in rows]
    assert len({row["id"] for row in rows}) == len(rows)
    assert len(set(inputs)) == len(rows), "duplicate complete fixture inputs"
    assert all("_" not in row["id"] for row in rows)
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    for row in rows:
        (out / (row["id"] + ".json")).write_text(json.dumps(row, indent=2) + "\n")
    print(f"{len(rows)} distinct synthetic cases written")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
