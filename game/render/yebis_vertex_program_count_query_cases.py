#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Synthetic assertion/reload count-query cases. Usage: SCRIPT OUT_DIR.

Retained profiles execute the original owner bridge and read-only counting leaf.
Scripted profiles observe only the full owner pointer, byte selector and DWORD
result boundary; they do not establish the helper's behavior on arbitrary data.
"""
import copy
import json
from pathlib import Path
import struct
import sys

ADDRESS = "0x0104e150"
HELPER = "0x01074780"
ASSERT = "0x02fbf178"
SOURCE_OWNER = 0x30
OWNER_CONTEXT = 0xe0
RANGE_BEGIN = 0xc8
RANGE_END = 0xd0
ENTRY_FLAG = 0x18
ENTRY_KIND = 0x38
RECORD_BYTES = 64


def case(cid, entries=((1, 1),), selector=1, scripted=False,
         result="0x12345678", owner="owner-a", owner_offset=0,
         source_offset=0, null_owner=False, repair_owner="owner-b",
         repair_offset=None, repair=True, incoming=None, stack=None,
         assert_writes=None, helper_writes=None, raw_owner=None):
    """Keep every correctly executed read/write inside its owned allocation."""
    args = {"rdi": f"buf:source+{source_offset}", "rsi": hex(selector),
            "rdx": "0x3456789abcdef012", "rcx": "0x456789abcdef0123",
            "r8": "0x56789abcdef01234", "r9": "0x6789abcdef012345",
            "rax": "0xfedcba9876543200"}
    args.update({f"xmm{i}": f"{(i + 1) * 0x11:02x}" * 16 for i in range(8)})
    assert not set(incoming or {}) - set(args)
    args.update(incoming or {})
    buffers = {"owner-a": {"size": 512, "bytes": "a5" * 512},
               "owner-b": {"size": 512, "bytes": "b6" * 512},
               "context-a": {"size": 256, "bytes": "c7" * 256},
               "context-b": {"size": 256, "bytes": "d8" * 256},
               "entries-a": {"size": 128}, "entries-b": {"size": 128},
               "records-a": {"size": 1024}, "records-b": {"size": 1024},
               "scratch": {"size": 128, "bytes": bytes(range(128)).hex()},
               "source": {"size": 512, "bytes": "e9" * 512}}
    assert raw_owner is None or (scripted and not null_owner and 0 < raw_owner < (1 << 47))
    assert len(entries) <= 16 and source_offset + SOURCE_OWNER + 16 <= 512
    assert owner_offset + OWNER_CONTEXT + 8 <= 512
    repair_offset = owner_offset if repair_offset is None else repair_offset
    field = f"buf:source+{source_offset + SOURCE_OWNER}"
    memory = [{"addr": f"buf:source+{source_offset + SOURCE_OWNER - 8}",
               "pointer": "owner-b"},
              {"addr": f"buf:source+{source_offset + SOURCE_OWNER + 8}",
               "pointer": "owner-a+8"},
              {"addr": field, **({"bytes": struct.pack("<Q", raw_owner).hex()}
                                 if raw_owner is not None else
                                 {"bytes": "00" * 8} if null_owner else
                                 {"pointer": f"{owner}+{owner_offset}"})}]
    for name in ("owner-a", "owner-b"):
        memory.append({"addr": f"buf:{name}+{owner_offset + OWNER_CONTEXT}",
                       "pointer": "context-" + name[-1]})
    for suffix in ("a", "b"):
        values = entries if suffix == "a" else ((1, 0), (2, 0xff), (1, 2))
        memory += [{"addr": f"buf:context-{suffix}+{RANGE_BEGIN}",
                    "pointer": f"entries-{suffix}"},
                   {"addr": f"buf:context-{suffix}+{RANGE_END}",
                    "pointer": f"entries-{suffix}+{8 * len(values)}"}]
        for index, (kind, flag) in enumerate(values):
            memory += [{"addr": f"buf:entries-{suffix}+{index * 8}",
                        "pointer": f"records-{suffix}+{index * RECORD_BYTES}"},
                       {"addr": f"buf:records-{suffix}+{index * RECORD_BYTES + ENTRY_KIND}",
                        "bytes": struct.pack("<I", kind).hex()},
                       {"addr": f"buf:records-{suffix}+{index * RECORD_BYTES + ENTRY_FLAG}",
                        "bytes": bytes([flag]).hex()}]
    writes = ([{"addr": field, "pointer": f"{repair_owner}+{repair_offset}"}]
              if repair else [])
    writes += copy.deepcopy(assert_writes or [])
    # Present even when skipped, so an unexpected assertion remains observable.
    stubs = [{"address": ASSERT, "argc": 2, "argi": [0, 1], "ret": "0",
              "writes": writes},
             {"address": ASSERT, "argc": 2, "argi": [0, 1], "ret": "0",
              "writes": [{"addr": field, "pointer": f"owner-a+{owner_offset}"}]}]
    if scripted:
        for returned in (result, "0x87654321", "0"):
            stubs.append({"address": HELPER, "argc": 2, "argi": [0], "argu8": [1],
                          "ret": returned, "writes": copy.deepcopy(helper_writes or [])})
    assert not null_owner or repair or scripted
    return {"schema": 1, "address": ADDRESS, "id": cid, "returns": "i32",
            "args": args, "buffers": buffers, "memory": memory, "stubs": stubs,
            "stack": list(stack) if stack is not None else
                     ["0x1234", "0x2345", "0x3456", "0x4567"]}


def cases():
    """Distinguish assertion guards/reloads and the exact typed helper boundary."""
    rows = []
    selectors = (0, 1, 2, 3, 127, 128, 255, 0x101)
    for selector in selectors:
        rows.append(case(f"real-empty-{selector:x}", entries=(), selector=selector))
        for flag in (0, 1, 0x80, 0xff):
            rows.append(case(f"real-flag-{flag:02x}-sel-{selector:x}",
                             entries=((1, flag),), selector=selector))
        rows.append(case(f"real-mixed-{selector:x}", selector=selector,
                         entries=((1, 0), (1, 2), (2, 0xff), (0x101, 1),
                                  (0x01000001, 2), (1, 0x80))))
        rows.append(case(f"real-null-repaired-{selector:x}", selector=selector,
                         null_owner=True))
    for owner in ("owner-a", "owner-b"):
        for offset in (1, 7, 16, 31):
            rows.append(case(f"real-owner-{owner}-{offset}", owner=owner,
                             owner_offset=offset, source_offset=offset,
                             entries=((1, 1), (1, 2), (1, 0))))
    for bit in (8, 16, 32, 40, 46):
        rows.append(case(f"script-owner-high-only-{bit:02d}", scripted=True,
                         raw_owner=1 << bit))
    rows.append(case("script-default", scripted=True))
    for bit in range(32):
        rows.append(case(f"script-return-bit-{bit:02d}", scripted=True,
                         result=hex(1 << bit)))
    for value in (0, 0xffffffffffffffff, 0xaaaaaaaaaaaaaaaa, 0x5555555555555555,
                  0x00000000ffffffff, 0xffffffff00000000, 0xdeadbeefcafebabe,
                  0x0101010101010101, 0x1234567800000000, 0xabcdef0180000000,
                  0xffffffff12345678, 0x8000000000000001, 0x7fffffff, 0x80000001):
        rows.append(case(f"script-return-pattern-{value:016x}", scripted=True,
                         result=hex(value)))
    for selector in (0, 2, 3, 0x7f, 0x80, 0xff, 0x100, 0x101, 0x10000,
                     0x1234567800000001, 0xffffffffffffffff):
        rows.append(case(f"script-selector-{selector:016x}", scripted=True,
                         selector=selector))
    for offset in (1, 7, 16, 31):
        rows.append(case(f"script-source-{offset}", scripted=True,
                         source_offset=offset))
    for owner in ("owner-a", "owner-b"):
        for offset in (0, 1, 7, 16, 31):
            if owner == "owner-a" and offset == 0:
                continue
            rows.append(case(f"script-owner-{owner}-{offset}", scripted=True,
                             owner=owner, owner_offset=offset))
    for selector in selectors:
        rows.append(case(f"script-null-repaired-{selector:x}", scripted=True,
                         selector=selector, null_owner=True))
        rows.append(case(f"script-null-retained-{selector:x}", scripted=True,
                         selector=selector, null_owner=True, repair=False))
    for owner in ("owner-a", "owner-b"):
        for offset in (0, 1, 7, 16, 31):
            if owner == "owner-b" and offset == 0:
                continue
            rows.append(case(f"script-assert-owner-{owner}-{offset}",
                             scripted=True, null_owner=True,
                             repair_owner=owner, repair_offset=offset))
    for register in ("rdx", "rcx", "r8", "r9", "rax"):
        for value in ("0", "0xffffffffffffffff"):
            rows.append(case(f"script-ignored-{register}-{value}", scripted=True,
                             incoming={register: value}))
    for index in range(8):
        for fill in ("00", "ff"):
            rows.append(case(f"script-ignored-xmm{index}-{fill}", scripted=True,
                             incoming={f"xmm{index}": fill * 16}))
    for label, stack in (("zero", ["0"] * 4),
                         ("ones", ["0xffffffffffffffff"] * 4),
                         ("owned", ["buf:scratch+16"] * 4)):
        rows.append(case("script-ignored-stack-" + label, scripted=True, stack=stack))
    for label, writes in (
            ("replace-source-owner", [{"addr": "buf:source+48", "pointer": "owner-b"}]),
            ("write-source-neighbor", [{"addr": "buf:source+40", "bytes": "1122334455667788"}]),
            ("write-scratch", [{"addr": "buf:scratch+16", "bytes": "6e657700"}]),
            ("write-owner", [{"addr": "buf:owner-a+224", "pointer": "context-b"}])):
        rows.append(case("script-helper-" + label, scripted=True, helper_writes=writes))
        assertion_writes = ([{"addr": "buf:source+48", "pointer": "owner-a"}]
                            if label == "replace-source-owner" else writes)
        rows.append(case("script-assert-" + label, scripted=True,
                         null_owner=True, assert_writes=assertion_writes))
    assert len({row["id"] for row in rows}) == len(rows)
    inputs = [json.dumps({k: v for k, v in row.items() if k != "id"}, sort_keys=True)
              for row in rows]
    assert len(set(inputs)) == len(rows)
    return rows


def main():
    """Write the complete factory deterministically into one requested directory."""
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    destination = Path(sys.argv[1])
    destination.mkdir(parents=True, exist_ok=True)
    rows = cases()
    for row in rows:
        (destination / (row["id"] + ".json")).write_text(json.dumps(row, indent=2) + "\n")
    print(f"wrote {len(rows)} synthetic vertex-program count-query cases")


if __name__ == "__main__":
    main()
