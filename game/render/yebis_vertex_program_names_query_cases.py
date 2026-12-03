#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Synthetic borrowed-name query cases. Usage: SCRIPT OUT_DIR.

Retained-owner profiles run the original26-byte helper through an explicitly
scripted string-builder boundary. They do not execute the real string builder.
Other profiles explicitly script the complete owner-helper pointer boundary.
"""
import copy
import json
from pathlib import Path
import struct
import sys

ADDRESS = "0x0104e110"
HELPER = "0x01074760"
BUILDER = "0x01082570"
ASSERT = "0x02fbf178"
SOURCE_OWNER = 0x30
OWNER_CONTEXT = 0xe0
CONTEXT_STRING = 0x160
STRING_DATA = 8


def case(cid, selector=1, scripted=False, result="buf:text-a",
         owner="owner-a", owner_offset=0, source_offset=0,
         null_owner=False, repair_owner="owner-b", repair_offset=None,
         repair=True, raw_owner=None, object_context=None, text_offset=0,
         incoming=None, stack=None, assert_writes=None, helper_writes=None,
         builder_writes=None):
    """Keep every executed memory access within its owned allocation."""
    assert raw_owner is None or (scripted and not null_owner and
                                 0 < raw_owner < (1 << 47))
    assert scripted or not null_owner or repair
    assert source_offset + SOURCE_OWNER + 16 <= 512
    assert owner_offset + OWNER_CONTEXT + 8 <= 512 and text_offset < 128
    repair_offset = owner_offset if repair_offset is None else repair_offset
    args = {"rdi": f"buf:source+{source_offset}", "rsi": hex(selector),
            "rdx": "0x3456789abcdef012", "rcx": "0x456789abcdef0123",
            "r8": "0x56789abcdef01234", "r9": "0x6789abcdef012345",
            "rax": "0xfedcba9876543200"}
    args.update({f"xmm{i}": f"{(i + 1) * 0x11:02x}" * 16 for i in range(8)})
    assert not set(incoming or {}) - set(args)
    args.update(incoming or {})
    buffers = {"owner-a": {"size": 512, "bytes": "a5" * 512},
               "owner-b": {"size": 512, "bytes": "b6" * 512},
               "context-a": {"size": 1024, "bytes": "c7" * 1024},
               "context-b": {"size": 1024, "bytes": "d8" * 1024},
               "text-a": {"size": 128, "bytes": (b"A" * 127 + b"\0").hex()},
               "text-b": {"size": 128, "bytes": (b"B" * 127 + b"\0").hex()},
               "scratch": {"size": 128, "bytes": bytes(range(128)).hex()},
               "source": {"size": 512, "bytes": "e9" * 512}}
    field = f"buf:source+{source_offset + SOURCE_OWNER}"
    initial = ({"bytes": struct.pack("<Q", raw_owner).hex()}
               if raw_owner is not None else {"bytes": "00" * 8}
               if null_owner else {"pointer": f"{owner}+{owner_offset}"})
    memory = [{"addr": f"buf:source+{source_offset + SOURCE_OWNER - 8}",
               "pointer": "owner-b"},
              {"addr": f"buf:source+{source_offset + SOURCE_OWNER + 8}",
               "pointer": "owner-a+8"}, {"addr": field, **initial}]
    for suffix in ("a", "b"):
        memory += [{"addr": f"buf:owner-{suffix}+{owner_offset + OWNER_CONTEXT}",
                    "pointer": f"context-{suffix}"},
                   {"addr": f"buf:context-{suffix}+{CONTEXT_STRING + STRING_DATA}",
                    "pointer": f"text-{suffix}+{text_offset}"}]
    writes = ([{"addr": field, "pointer": f"{repair_owner}+{repair_offset}"}]
              if repair else [])
    writes += copy.deepcopy(assert_writes or [])
    stubs = [{"address": ASSERT, "argc": 2, "argi": [0, 1], "ret": "0",
              "writes": writes},
             {"address": ASSERT, "argc": 2, "argi": [0, 1], "ret": "0",
              "writes": [{"addr": field, "pointer": "owner-a"}]}]
    if scripted:
        for returned in (result, "buf:text-b+7", "0"):
            stubs.append({"address": HELPER, "argc": 2, "argi": [0], "argu8": [1],
                          "ret": returned, "writes": copy.deepcopy(helper_writes or [])})
    else:
        active_owner = repair_owner if null_owner else owner
        context = object_context or "context-" + active_owner[-1]
        for returned in (f"buf:{context}+{CONTEXT_STRING}",
                         f"buf:context-b+{CONTEXT_STRING}"):
            stubs.append({"address": BUILDER, "argc": 2, "argi": [0], "argu8": [1],
                          "ret": returned, "writes": copy.deepcopy(builder_writes or [])})
    return {"schema": 1, "address": ADDRESS, "id": cid, "returns": "i64",
            "args": args, "buffers": buffers, "memory": memory, "stubs": stubs,
            "stack": list(stack) if stack is not None else
                     ["0x1234", "0x2345", "0x3456", "0x4567"]}


def cases():
    """Distinguish the full pointer result, assertion/reload and typed boundaries."""
    rows = []
    selectors = (0, 1, 2, 3, 0x7f, 0x80, 0xff, 0x100, 0x101, 0x10000,
                 0x1234567800000001, 0xffffffffffffffff)
    for selector in selectors:
        rows.append(case(f"owner-selector-{selector:016x}", selector=selector))
        rows.append(case(f"owner-assert-repaired-{selector:016x}", selector=selector,
                         null_owner=True))
        rows.append(case(f"owner-builder-publication-{selector:016x}", selector=selector,
                         builder_writes=[{"addr": "buf:context-a+360",
                                          "pointer": "text-b+7"}]))
    for owner in ("owner-a", "owner-b"):
        for offset in (1, 7, 16, 31):
            rows.append(case(f"owner-placement-{owner}-{offset}", owner=owner,
                             owner_offset=offset))
    for offset in (1, 7, 16, 31):
        rows.append(case(f"owner-source-placement-{offset}", source_offset=offset))
    for offset in (1, 7, 31, 63, 127):
        rows.append(case(f"owner-text-offset-{offset}", text_offset=offset))
    rows.append(case("owner-builder-alternate-object", object_context="context-b"))
    rows.append(case("owner-builder-owner-write",
                     builder_writes=[{"addr": "buf:owner-a+224",
                                      "pointer": "context-b"}]))
    rows.append(case("owner-builder-source-write",
                     builder_writes=[{"addr": "buf:source+48", "pointer": "owner-b"}]))
    rows.append(case("script-default", scripted=True))
    for bit in range(64):
        rows.append(case(f"script-return-bit-{bit:02d}", scripted=True,
                         result=hex(1 << bit)))
    for value in (0, 0xffffffffffffffff, 0xaaaaaaaaaaaaaaaa, 0x5555555555555555,
                  0x00000000ffffffff, 0xffffffff00000000, 0xdeadbeefcafebabe,
                  0x0101010101010101, 0x1234567800000000, 0xabcdef0180000000,
                  0xffffffff12345678, 0x8000000000000001, 0x7fffffff, 0x80000001):
        rows.append(case(f"script-return-pattern-{value:016x}", scripted=True,
                         result=hex(value)))
    for offset in (0, 1, 7, 31, 63, 127):
        rows.append(case(f"script-return-text-b-{offset}", scripted=True,
                         result=f"buf:text-b+{offset}"))
    for selector in selectors:
        if selector == 1:
            continue
        rows.append(case(f"script-selector-{selector:016x}", scripted=True,
                         selector=selector))
    for bit in (8, 16, 32, 40, 46):
        rows.append(case(f"script-owner-high-only-{bit:02d}", scripted=True,
                         raw_owner=1 << bit))
    for offset in (1, 7, 16, 31):
        rows.append(case(f"script-source-placement-{offset}", scripted=True,
                         source_offset=offset))
    for owner in ("owner-a", "owner-b"):
        for offset in (0, 1, 7, 16, 31):
            if owner == "owner-a" and offset == 0:
                continue
            rows.append(case(f"script-owner-placement-{owner}-{offset}", scripted=True,
                             owner=owner, owner_offset=offset))
    for selector in selectors:
        rows.append(case(f"script-assert-repaired-{selector:016x}", scripted=True,
                         selector=selector, null_owner=True))
        rows.append(case(f"script-assert-retained-null-{selector:016x}", scripted=True,
                         selector=selector, null_owner=True, repair=False))
    for owner in ("owner-a", "owner-b"):
        for offset in (0, 1, 7, 16, 31):
            if owner == "owner-b" and offset == 0:
                continue
            rows.append(case(f"script-assert-owner-{owner}-{offset}", scripted=True,
                             null_owner=True, repair_owner=owner, repair_offset=offset))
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
            ("source-owner", [{"addr": "buf:source+48", "pointer": "owner-b"}]),
            ("source-neighbor", [{"addr": "buf:source+40", "bytes": "1122334455667788"}]),
            ("text", [{"addr": "buf:text-a+16", "bytes": "6e657700"}]),
            ("owner", [{"addr": "buf:owner-a+224", "pointer": "context-b"}])):
        rows.append(case("script-helper-write-" + label, scripted=True,
                         helper_writes=writes))
        rows.append(case("script-assert-write-" + label, scripted=True,
                         null_owner=True, assert_writes=writes))
    assert len({row["id"] for row in rows}) == len(rows)
    encoded = [json.dumps({k: v for k, v in row.items() if k != "id"}, sort_keys=True)
               for row in rows]
    assert len(set(encoded)) == len(rows)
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
    print(f"wrote {len(rows)} synthetic vertex-program names-query cases")


if __name__ == "__main__":
    main()
