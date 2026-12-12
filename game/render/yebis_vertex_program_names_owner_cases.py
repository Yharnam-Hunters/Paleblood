#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Synthetic borrowed-name owner cases with a scripted builder. Usage: SCRIPT OUT_DIR.

Normal-object profiles preserve the genuine builder's context+0x160 result shape.
Alternate-object profiles test only the explicit scripted return boundary; they
do not establish that the real builder can return another object.
"""
import copy
import json
from pathlib import Path
import struct
import sys

ADDRESS = "0x01074760"
BUILDER = "0x01082570"
OWNER_CONTEXT = 0xe0
CONTEXT_STRING = 0x160
STRING_DATA = 8


def case(cid, selector=1, owner="owner-a", owner_offset=0,
         context="context-a", context_offset=0, raw_context=None,
         result="buf:text-a", returned_object=None, writes=None,
         incoming=None, stack=None):
    """Keep every memory operand executed by the selected helper in owned storage."""
    assert 0 <= owner_offset <= 31 and 0 <= context_offset <= 31
    assert raw_context is None or returned_object is not None
    args = {"rdi": f"buf:{owner}+{owner_offset}", "rsi": hex(selector),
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
               "scratch": {"size": 128, "bytes": bytes(range(128)).hex()}}
    memory = []
    for suffix in ("a", "b"):
        value = ({"bytes": struct.pack("<Q", raw_context).hex()}
                 if raw_context is not None else
                 {"pointer": f"{context}+{context_offset}"})
        memory += [{"addr": f"buf:owner-{suffix}+{owner_offset + OWNER_CONTEXT - 8}",
                    "pointer": "context-b+8"},
                   {"addr": f"buf:owner-{suffix}+{owner_offset + OWNER_CONTEXT + 8}",
                    "pointer": "context-b+16"},
                   {"addr": f"buf:owner-{suffix}+{owner_offset + OWNER_CONTEXT}", **value}]
        obj = context_offset + CONTEXT_STRING
        data = {"pointer": result[4:]} if result.startswith("buf:") else {
            "bytes": struct.pack("<Q", int(result, 0)).hex()}
        memory += [{"addr": f"buf:context-{suffix}+{obj}", "pointer": "text-b+3"},
                   {"addr": f"buf:context-{suffix}+{obj + STRING_DATA}", **data},
                   {"addr": f"buf:context-{suffix}+{obj + STRING_DATA + 8}",
                    "pointer": "text-b+11"}]
    obj = returned_object or f"buf:{context}+{context_offset + CONTEXT_STRING}"
    stubs = []
    for returned in (obj, f"buf:context-b+{context_offset + CONTEXT_STRING}"):
        stubs.append({"address": BUILDER, "argc": 2, "argi": [0], "argu8": [1],
                      "ret": returned, "writes": copy.deepcopy(writes or [])})
    return {"schema": 1, "address": ADDRESS, "id": cid, "returns": "i64",
            "args": args, "buffers": buffers, "memory": memory, "stubs": stubs,
            "stack": list(stack) if stack is not None else
                     ["0x1234", "0x2345", "0x3456", "0x4567"]}


def cases():
    """Distinguish typed arguments, post-builder loads, full results and writes."""
    rows = [case("owner-default")]
    selectors = (0, 2, 3, 0x7f, 0x80, 0xff, 0x100, 0x101, 0x10000,
                 0x1234567800000001, 0xffffffffffffffff)
    for selector in selectors:
        rows.append(case(f"owner-selector-{selector:016x}", selector=selector))
    for bit in range(64):
        rows.append(case(f"owner-result-bit-{bit:02d}", result=hex(1 << bit)))
    for value in (0, 0xffffffffffffffff, 0xaaaaaaaaaaaaaaaa, 0x5555555555555555,
                  0x00000000ffffffff, 0xffffffff00000000, 0xdeadbeefcafebabe,
                  0x0101010101010101, 0x1234567800000000, 0xabcdef0180000000,
                  0xffffffff12345678, 0x8000000000000001, 0x7fffffff, 0x80000001):
        rows.append(case(f"owner-result-pattern-{value:016x}", result=hex(value)))
    for name in ("text-a", "text-b"):
        for offset in (1, 7, 31, 63, 127):
            rows.append(case(f"owner-text-{name}-{offset}", result=f"buf:{name}+{offset}"))
    for owner in ("owner-a", "owner-b"):
        for offset in (0, 1, 7, 16, 31):
            if owner == "owner-a" and offset == 0:
                continue
            rows.append(case(f"owner-placement-{owner}-{offset}", owner=owner,
                             owner_offset=offset))
    for context in ("context-a", "context-b"):
        for offset in (0, 1, 7, 16, 31):
            if context == "context-a" and offset == 0:
                continue
            rows.append(case(f"owner-context-{context}-{offset}", context=context,
                             context_offset=offset))
    for value in (0, 1, 0x100, 0x10000, 0x100000000, 0x10000000000,
                  0x400000000000, 0xffffffffffffffff):
        rows.append(case(f"boundary-context-{value:016x}", raw_context=value,
                         returned_object="buf:context-b+352"))
    for register in ("rdx", "rcx", "r8", "r9", "rax"):
        for value in ("0", "0xffffffffffffffff"):
            rows.append(case(f"owner-ignored-{register}-{value}", incoming={register: value}))
    for index in range(8):
        for fill in ("00", "ff"):
            rows.append(case(f"owner-ignored-xmm{index}-{fill}",
                             incoming={f"xmm{index}": fill * 16}))
    for label, stack in (("zero", ["0"] * 4), ("ones", ["0xffffffffffffffff"] * 4),
                         ("owned", ["buf:scratch+16"] * 4)):
        rows.append(case("owner-ignored-stack-" + label, stack=stack))
    for label, writes in (
            ("data", [{"addr": "buf:context-a+360", "pointer": "text-b+7"}]),
            ("data-null", [{"addr": "buf:context-a+360", "bytes": "00" * 8}]),
            ("data-high", [{"addr": "buf:context-a+360", "bytes": "00" * 7 + "80"}]),
            ("owner", [{"addr": "buf:owner-a+224", "pointer": "context-b"}]),
            ("neighbor", [{"addr": "buf:owner-a+216", "bytes": "1122334455667788"}]),
            ("text", [{"addr": "buf:text-a+16", "bytes": "6e657700"}]),
            ("scratch", [{"addr": "buf:scratch+31", "bytes": "11223344"}])):
        rows.append(case("owner-builder-write-" + label, writes=writes))
    rows.append(case("boundary-alternate-object", returned_object="buf:context-b+352",
                     writes=[{"addr": "buf:context-b+360", "pointer": "text-b+13"}]))
    assert len({row["id"] for row in rows}) == len(rows)
    payloads = [json.dumps({k: v for k, v in row.items() if k != "id"}, sort_keys=True)
                for row in rows]
    assert len(set(payloads)) == len(rows)
    return rows


def main():
    """Write the entire deterministic factory to the requested directory."""
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    destination = Path(sys.argv[1])
    destination.mkdir(parents=True, exist_ok=True)
    rows = cases()
    for row in rows:
        (destination / (row["id"] + ".json")).write_text(json.dumps(row, indent=2) + "\n")
    print(f"wrote {len(rows)} synthetic vertex-program names-owner cases")


if __name__ == "__main__":
    main()
