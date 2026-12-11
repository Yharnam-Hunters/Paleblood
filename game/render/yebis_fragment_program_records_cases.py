#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Synthetic read-only fragment-program counter cases. Usage: SCRIPT OUT_DIR."""
import json
from pathlib import Path
import struct
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from harness import SANDBOX

ADDRESS = "0x01082780"
RANGE_BEGIN = 0xc8
RANGE_END = 0xd0
ENTRY_FLAG = 0x18
ENTRY_KIND = 0x38
RECORD_BYTES = 64


def case(cid, entries=((2, 1),), selector=1, context_offset=0,
         record_offset=0, slot_offset=0, flag_neighbors=b"\0\0\0",
         kind_high=0, repeat_record=False, incoming=None, stack=None):
    """Keep every accessed field and the extra end sentinel in owned storage."""
    args = {"rdi": f"buf:context+{context_offset}", "rsi": hex(selector),
            "rdx": "0x3456789abcdef012", "rcx": "0x456789abcdef0123",
            "r8": "0x56789abcdef01234", "r9": "0x6789abcdef012345",
            "rax": "0xfedcba9876543200"}
    args.update({f"xmm{i}": f"{(i + 1) * 0x11:02x}" * 16 for i in range(8)})
    assert not set(incoming or {}) - set(args)
    args.update(incoming or {})
    assert len(flag_neighbors) == 3 and context_offset + RANGE_END + 8 <= 512
    assert repeat_record or len(entries) <= 32
    buffers = {"a-records": {"size": 4096, "bytes": "a5" * 4096},
               "context": {"size": 512, "bytes": "c7" * 512},
               "entries": {"size": max(128, slot_offset + (len(entries) + 2) * 8)},
               "scratch": {"size": 128, "bytes": bytes(range(128)).hex()}}
    memory = [{"addr": f"buf:context+{context_offset + RANGE_BEGIN - 8}",
               "pointer": f"entries+{slot_offset + 8}"},
              {"addr": f"buf:context+{context_offset + RANGE_END + 8}",
               "pointer": f"entries+{slot_offset + 8 * (len(entries) + 1)}"},
              {"addr": f"buf:context+{context_offset + RANGE_BEGIN}",
               "pointer": f"entries+{slot_offset}"},
              {"addr": f"buf:context+{context_offset + RANGE_END}",
               "pointer": f"entries+{slot_offset + 8 * len(entries)}"}]
    values = entries[:1] if repeat_record else entries
    if not values:
        values = ((2, 1),)
    for index, (kind, flag) in enumerate(values):
        at = record_offset + index * RECORD_BYTES
        assert at + RECORD_BYTES <= buffers["a-records"]["size"]
        memory += [{"addr": f"buf:a-records+{at + ENTRY_KIND}",
                    "bytes": struct.pack("<I", kind).hex()},
                   {"addr": f"buf:a-records+{at + ENTRY_KIND + 4}",
                    "bytes": struct.pack("<I", kind_high).hex()},
                   {"addr": f"buf:a-records+{at + ENTRY_FLAG}",
                    "bytes": (bytes([flag]) + flag_neighbors).hex()}]
    for index in range(len(entries) + 1):
        record = 0 if repeat_record or index == len(entries) else index
        memory.append({"addr": f"buf:entries+{slot_offset + index * 8}",
                       "pointer": f"a-records+{record_offset + record * RECORD_BYTES}"})
    return {"schema": 1, "address": ADDRESS, "id": cid, "returns": "i32",
            "args": args, "buffers": buffers, "memory": memory, "stubs": [],
            "stack": list(stack) if stack is not None else
                     ["0x1234", "0x2345", "0x3456", "0x4567"]}


def cases():
    """Distinguish the saved range, pointer stride, full kind word and byte XOR."""
    rows = []
    selectors = (0, 1, 2, 3, 127, 128, 255, 0x101)
    patterns = ((2, 0), (2, 1), (2, 2), (2, 0x80), (2, 0xff),
                (0, 1), (1, 1), (3, 1), (0x102, 1), (0x01000002, 1),
                (0xffffffff, 0xff))
    for selector in selectors:
        rows.append(case(f"empty-{selector:x}", entries=(), selector=selector))
        for kind, flag in patterns:
            rows.append(case(f"kind-{kind:08x}-flag-{flag:02x}-sel-{selector:x}",
                             entries=((kind, flag),), selector=selector))
        rows.append(case(f"mixed-{selector:x}", entries=patterns, selector=selector))
    for count in (2, 3, 4, 8, 16):
        for selector in (0, 1, 2, 255):
            rows.append(case(f"distinct-count-{count}-sel-{selector}",
                             entries=((2, 1),) * count, selector=selector))
    for count in (2, 4, 258, 1024, 4096):
        for selector in (0, 1, 2, 255):
            rows.append(case(f"repeated-count-{count}-sel-{selector}",
                             entries=((2, 1),) * count, selector=selector,
                             repeat_record=True))
    for offset in (1, 7, 9, 16, 31, 32):
        rows.append(case(f"record-offset-{offset}", record_offset=offset))
    for offset in (1, 7, 16, 31, 32):
        rows.append(case(f"context-offset-{offset}", context_offset=offset))
    for offset in (1, 3, 7, 8, 16):
        rows.append(case(f"slot-offset-{offset}", slot_offset=offset))
    for index in range(3):
        for value in (1, 0x80, 0xff):
            neighbors = bytearray(3)
            neighbors[index] = value
            rows.append(case(f"zero-flag-neighbor-{index}-{value:02x}",
                             entries=((2, 0),), flag_neighbors=bytes(neighbors)))
    for value in (1, 0x80, 0xffffffff):
        rows.append(case(f"kind-upper-word-{value:08x}", kind_high=value))
    for selector in (0, 1, 2, 255):
        rows.append(case(f"selector-high-noise-{selector}",
                         selector=0x1234567800000000 | selector))
    # Equal pointer half-words make a wrong four-byte stride finite and readable.
    # The canonical first buffer is at SANDBOX; this is a fixture placement only.
    half = SANDBOX >> 32
    assert SANDBOX & 0xffffffff == 0 and 0 < half < RECORD_BYTES
    rows.append(case("half-word-alias-stride", entries=((2, 1),) * 2,
                     record_offset=half, repeat_record=True))
    for register in ("rdx", "rcx", "r8", "r9", "rax"):
        for value in ("0", "0xffffffffffffffff"):
            rows.append(case(f"ignored-{register}-{value}", incoming={register: value}))
    for index in range(8):
        for fill in ("00", "ff"):
            rows.append(case(f"ignored-xmm{index}-{fill}",
                             incoming={f"xmm{index}": fill * 16}))
    for label, stack in (("zero", ["0"] * 4),
                         ("ones", ["0xffffffffffffffff"] * 4),
                         ("owned", ["buf:scratch+16"] * 4)):
        rows.append(case("ignored-stack-" + label, stack=stack))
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
    print(f"wrote {len(rows)} synthetic fragment-program record-counter cases")


if __name__ == "__main__":
    main()
