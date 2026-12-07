#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Synthetic conditional-scalar forwarding cases. Usage: SCRIPT OUT_DIR.

The complete original leaf helper runs on owned storage and exposes all five
float arguments and its DWORD input through writes. A few helper-stub cases
observe the pointer and ignored result. No readonly image bytes are changed.
"""
import copy
import json
from pathlib import Path
import struct
import sys

ADDRESS = "0x00fb6a40"
HELPER = "0x00fdc470"
STATE = "0x05865ed0"
STATE_BYTES = 0x800
KNOWN_HELPER_SPAN = 0x700


def raw(bits):
    """Encode one float's bits without changing a NaN payload."""
    return struct.pack("<I", bits).hex()


def case(cid, first=0x40200000, second=0x40600000, third=0x3fa00000,
         state="a", offset=16, fill="a5", initial_words=None, incoming=None,
         stack=None, stub_helper=False, helper_result="0x80000003", helper_writes=()):
    """Provide guarded owned state and typed script views of the proven arguments."""
    assert state in ("a", "b") and offset in (0, 16, 64)
    assert offset + KNOWN_HELPER_SPAN <= STATE_BYTES
    args = {"rdi": f"buf:{'b' if state == 'a' else 'a'}+{offset}",
            "rsi": "0x23456789abcdef01", "rdx": "0x3456789abcdef012",
            "rcx": "0x456789abcdef0123", "r8": "0x56789abcdef01234",
            "r9": "0x6789abcdef012345", "rax": "0xfedcba9876543200",
            "xmm0": raw(first) + "11" * 12, "xmm1": raw(second) + "22" * 12,
            "xmm2": raw(third) + "33" * 12, "xmm3": "44" * 16,
            "xmm4": "55" * 16, "xmm5": "66" * 16,
            "xmm6": "77" * 16, "xmm7": "88" * 16}
    assert not set(incoming or {}) - set(args)
    args.update(incoming or {})
    memory = [{"addr": STATE, "pointer": f"{state}+{offset}"}]
    for field, bits in sorted((initial_words or {}).items()):
        assert 0 <= field and offset + field + 4 <= STATE_BYTES
        memory.append({"addr": f"buf:{state}+{offset + field}", "bytes": raw(bits)})
    helper = {"address": HELPER, "argc": 2, "argi": [0], "argu32": [1],
              "argf32": [0, 1], "ret": helper_result, "writes": list(helper_writes)}
    return {"schema": 1, "address": ADDRESS, "id": cid, "returns": "i8", "args": args,
            "buffers": {name: {"size": STATE_BYTES,
                                "bytes": (fill if name == state else "d8") * STATE_BYTES}
                        for name in ("a", "b")},
            "memory": memory, "imports": [],
            "stubs": [copy.deepcopy(helper) for _ in range(3)] if stub_helper else [],
            "stack": list(stack) if stack is not None else ["0x1234", "0x2345", "0x3456", "0x4567"]}


def cases():
    """Distinguish exact argument order, nonnegative stores and untouched neighbors."""
    for state in ("a", "b"):
        for offset in (0, 16, 64):
            for fill in ("00", "a5", "ff"):
                yield case(f"storage-{state}-{offset}-{fill}", state=state, offset=offset, fill=fill)
    edges = [0, 0x80000000, 1, 0x80000001, 0x007fffff, 0x00800000,
             0x3f000000, 0xbf000000, 0x3f800000, 0xbf800000,
             0x7f7fffff, 0xff7fffff, 0x7f800000, 0xff800000,
             0x7fc12345, 0xffc54321, 0x7f812345, 0xff854321]
    for argument in ("first", "second", "third"):
        for bits in edges:
            yield case(f"{argument}-{bits:08x}", **{argument: bits})
    for old in (0, 0x80000000, 0x3f800000, 0x7fc12345, 0xffffffff):
        for third in (0, 0x80000000, 0xbf800000, 0x7fc12345, 0x7f812345, 0x3fa00000):
            yield case(f"conditional-old-{old:08x}-third-{third:08x}", third=third,
                       initial_words={0x6dc: old})
    for field in (0x6d4, 0x6d8, 0x6e0, 0x6e4, 0x6e8, 0x6ec,
                  0x6f0, 0x6f4, 0x6f8, 0x6fc, 0x700):
        for bits in (0, 0xffffffff):
            yield case(f"neighbor-{field:x}-{bits:08x}", initial_words={field: bits})
    for register in ("rsi", "rdx", "rcx", "r8", "r9", "rax"):
        for bits in ("0x0", "0xffffffffffffffff"):
            yield case(f"ignored-{register}-{bits[2:]}", incoming={register: bits})
    for register in ("xmm0", "xmm1", "xmm2"):
        low = {"xmm0": 0x40200000, "xmm1": 0x40600000, "xmm2": 0x3fa00000}[register]
        for fill in ("00", "ff"):
            yield case(f"ignored-upper-{register}-{fill}", incoming={register: raw(low) + fill * 12})
    for register in ("xmm3", "xmm4", "xmm5", "xmm6", "xmm7"):
        for fill in ("00", "ff"):
            yield case(f"ignored-{register}-{fill}", incoming={register: fill * 16})
    for bits in ("0x0", "0xffffffffffffffff"):
        yield case(f"ignored-stack-{bits[2:]}", stack=[bits] * 4)
    for offset in (0, 64):
        yield case(f"ignored-incoming-state-{offset}", incoming={"rdi": f"buf:b+{offset}"})
    for result in ("0x0", "0x1", "0x100", "0x80000003", "0xffffffffffffffff"):
        yield case(f"helper-result-{result[2:]}", stub_helper=True, helper_result=result)
    yield case("helper-callback-writes", stub_helper=True,
               helper_writes=[{"addr": "buf:a+24", "bytes": "7e" * 8}])


def main():
    """Generate deterministic inputs after full-input and ID uniqueness checks."""
    if len(sys.argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    generated = list(cases())
    inputs = [json.dumps({k: v for k, v in row.items() if k != "id"}, sort_keys=True) for row in generated]
    assert len(generated) == 162 and len(set(inputs)) == len(generated)
    assert len({row["id"] for row in generated}) == len(generated)
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    for row in generated:
        (out / (row["id"] + ".json")).write_text(json.dumps(row, indent=2) + "\n")
    print(f"{len(generated)} synthetic cases written")
    return 0


if __name__ == "__main__":
    sys.exit(main())
