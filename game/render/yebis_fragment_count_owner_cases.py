#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Synthetic owner-pointer counter cases. Usage: SCRIPT OUT_DIR.

Retained profiles execute the real read-only 69-byte counting leaf. Scripted
profiles observe the proven full context pointer, low-byte selector and DWORD
result boundary; they do not establish the leaf's behavior on arbitrary data.
"""
import copy
import json
from pathlib import Path
import struct
import sys

ADDRESS = "0x010747b0"
HELPER = "0x01082780"
OWNER_CONTEXT = 0xe0
RANGE_BEGIN = 0xc8
RANGE_END = 0xd0
ENTRY_FLAG = 0x18
ENTRY_KIND = 0x38
RECORD_BYTES = 64


def case(cid, entries=((2, 1),), selector=1, scripted=False,
         result="0x12345678", owner="owner-a", owner_offset=0,
         context="context-a", context_offset=0, incoming=None, stack=None,
         writes=None):
    """All real-leaf pointers/ranges are bounded, readable, owned storage."""
    args = {"rdi": f"buf:{owner}+{owner_offset}", "rsi": hex(selector),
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
               "scratch": {"size": 128, "bytes": bytes(range(128)).hex()}}
    assert len(entries) <= 16 and context_offset + RANGE_END + 8 <= 256
    memory = []
    for name in ("owner-a", "owner-b"):
        for delta in (-8, 0, 8):
            memory.append({"addr": f"buf:{name}+{owner_offset + OWNER_CONTEXT + delta}",
                           "pointer": "context-b"})
    memory.append({"addr": f"buf:{owner}+{owner_offset + OWNER_CONTEXT}",
                   "pointer": f"{context}+{context_offset}"})
    for name in ("context-a", "context-b"):
        suffix = name[-1]
        values = entries if name == context else ((2, 0), (1, 0xff), (2, 2))
        offset = context_offset if name == context else 0
        memory += [{"addr": f"buf:{name}+{offset + RANGE_BEGIN}",
                    "pointer": f"entries-{suffix}"},
                   {"addr": f"buf:{name}+{offset + RANGE_END}",
                    "pointer": f"entries-{suffix}+{8 * len(values)}"}]
        for index, (kind, flag) in enumerate(values):
            memory += [{"addr": f"buf:entries-{suffix}+{index * 8}",
                        "pointer": f"records-{suffix}+{index * RECORD_BYTES}"},
                       {"addr": f"buf:records-{suffix}+{index * RECORD_BYTES + ENTRY_KIND}",
                        "bytes": struct.pack("<I", kind).hex()},
                       {"addr": f"buf:records-{suffix}+{index * RECORD_BYTES + ENTRY_FLAG}",
                        "bytes": bytes([flag]).hex()}]
    stubs = []
    if scripted:
        for returned in (result, "0x87654321", "0"):
            stubs.append({"address": HELPER, "argc": 2, "argi": [0], "argu8": [1],
                          "ret": returned, "writes": copy.deepcopy(writes or [])})
    return {"schema": 1, "address": ADDRESS, "id": cid, "returns": "i32",
            "args": args, "buffers": buffers, "memory": memory, "stubs": stubs,
            "stack": list(stack) if stack is not None else
                     ["0x1234", "0x2345", "0x3456", "0x4567"]}


def cases():
    """Exercise the real counter separately from exact typed-call boundaries."""
    rows = []
    selectors = (0, 1, 2, 3, 127, 128, 255, 0x101)
    patterns = ((2, 0), (2, 1), (2, 2), (2, 0x80), (2, 0xff),
                (0, 1), (1, 1), (3, 1), (0x102, 1), (0x01000002, 1),
                (0xffffffff, 0xff))
    for selector in selectors:
        rows.append(case(f"real-empty-{selector:x}", entries=(), selector=selector))
        for kind, flag in patterns:
            rows.append(case(f"real-kind-{kind:08x}-flag-{flag:02x}-sel-{selector:x}",
                             entries=((kind, flag),), selector=selector))
        rows.append(case(f"real-mixed-{selector:x}", entries=patterns,
                         selector=selector))
    for name in ("owner-a", "owner-b"):
        for offset in (1, 7, 16, 32):
            rows.append(case(f"real-owner-{name}-{offset}", owner=name,
                             owner_offset=offset, entries=((2, 0xff), (2, 2), (2, 0))))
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
    for owner in ("owner-a", "owner-b"):
        for offset in (0, 1, 7, 16, 32):
            if owner == "owner-a" and offset == 0:
                continue
            rows.append(case(f"script-owner-{owner}-{offset}", scripted=True,
                             owner=owner, owner_offset=offset))
    for context in ("context-a", "context-b"):
        for offset in (0, 8, 16):
            if context == "context-a" and offset == 0:
                continue
            rows.append(case(f"script-context-{context}-{offset}", scripted=True,
                             context=context, context_offset=offset))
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
            ("replace-owner-member", [{"addr": "buf:owner-a+224", "pointer": "context-b"}]),
            ("write-owner-neighbor", [{"addr": "buf:owner-a+216", "bytes": "1122334455667788"}]),
            ("write-scratch", [{"addr": "buf:scratch+16", "bytes": "6e657700"}]),
            ("write-context", [{"addr": "buf:context-a+24", "bytes": "deadbeef"}])):
        rows.append(case("script-helper-" + label, scripted=True, writes=writes))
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
    print(f"wrote {len(rows)} synthetic owner-pointer fragment-count cases")


if __name__ == "__main__":
    main()
