#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Synthetic scalar-pair forwarding cases. Usage: SCRIPT OUT_DIR.

Ordinary profiles retain the complete original helper and valid owned state.
Explicit helper scripts observe the call boundary, ignored status and pointers;
they do not establish original-helper success for invalid state pointers.
"""
import copy
import json
from pathlib import Path
import struct
import sys

ADDRESS = "0x00fb6ad0"
HELPER = "0x00fd4b60"
STATE = "0x05865ed0"
STATE_BYTES = 0x1000
KNOWN_STATE_SPAN = 0xbdc
DEFAULT_FLOATS = (0x3fc00000, 0x40200000)


def raw(bits):
    """Keep each binary32 input payload intact, including signaling NaNs."""
    return struct.pack("<I", bits).hex()


def case(cid, floats=DEFAULT_FLOATS, state="a", offset=16, fill="a5",
         incoming=None, stack=None, helper_stub=False, helper_result="0",
         helper_writes=(), pointer=None):
    """Provide the complete writable span or an explicitly scripted boundary."""
    assert state in ("a", "b") and offset in (0, 16, 64)
    assert offset + KNOWN_STATE_SPAN <= STATE_BYTES
    assert pointer is None or helper_stub
    args = {"rdi": "0x1234567800000002", "rsi": "0x2345678912345678",
            "rdx": "0x3456789abcdef012", "rcx": "0x456789abcdef0123",
            "r8": "0x56789abcdef01234", "r9": "0x6789abcdef012345",
            "rax": "0xfedcba9876543200"}
    args.update({f"xmm{i}": raw(bits) + f"{(i + 1) * 0x11:02x}" * 12
                 for i, bits in enumerate(floats)})
    args.update({f"xmm{i}": f"{(i + 1) * 0x11:02x}" * 16 for i in range(2, 8)})
    assert not set(incoming or {}) - set(args)
    args.update(incoming or {})
    buffers = {name: {"size": STATE_BYTES,
                      "bytes": (fill if name == state else "d8") * STATE_BYTES}
               for name in ("a", "b")}
    memory = [{"addr": STATE, "pointer": f"{state}+{offset}"}] if pointer is None else [
        {"addr": STATE, "bytes": struct.pack("<Q", pointer).hex()}]
    helper = {"address": HELPER, "argc": 2, "argi": [0], "argu32": [1],
              "argf32": [0, 1], "ret": helper_result, "writes": list(helper_writes)}
    return {"schema": 1, "address": ADDRESS, "id": cid, "returns": "i8",
            "args": args, "buffers": buffers, "memory": memory,
            "stubs": [copy.deepcopy(helper) for _ in range(4)] if helper_stub else [],
            "stack": list(stack) if stack is not None else
                ["0x1234", "0x2345", "0x3456", "0x4567"]}


def cases():
    """Vary payloads, storage and ignored carriers before explicit call boundaries."""
    for state in ("a", "b"):
        for offset in (0, 16, 64):
            for fill in ("00", "a5", "ff"):
                yield case(f"storage-{state}-{offset}-{fill}", state=state,
                           offset=offset, fill=fill)
    edges = [0, 0x80000000, 1, 0x80000001, 0x007fffff, 0x00800000,
             0x3f000000, 0xbf000000, 0x3f800000, 0xbf800000,
             0x7f7fffff, 0xff7fffff, 0x7f800000, 0xff800000,
             0x7fc12345, 0xffc54321, 0x7f812345, 0xff854321]
    for index in range(2):
        for bits in edges:
            values = list(DEFAULT_FLOATS)
            values[index] = bits
            yield case(f"float-{index}-{bits:08x}", floats=values)
    for first, second in [(0, 0x80000000), (0x80000000, 0),
                          (0x7fc12345, 0xffc54321), (0xffc54321, 0x7fc12345),
                          (0x7f812345, 0xff854321), (0xff854321, 0x7f812345),
                          (1, 0x80000001), (0x7f800000, 0xff800000)]:
        yield case(f"pair-{first:08x}-{second:08x}", floats=[first, second])
    for register in ("rdi", "rsi", "rdx", "rcx", "r8", "r9", "rax"):
        for value in ("0", "0xffffffffffffffff"):
            yield case(f"ignored-{register}-{value}", incoming={register: value})
    for index in range(2):
        for fill in ("00", "ff"):
            yield case(f"upper-xmm{index}-{fill}", incoming={
                f"xmm{index}": raw(DEFAULT_FLOATS[index]) + fill * 12})
    for index in range(2, 8):
        for fill in ("00", "ff"):
            yield case(f"ignored-xmm{index}-{fill}", incoming={f"xmm{index}": fill * 16})
    for value in ("0", "0xffffffffffffffff"):
        yield case(f"ignored-stack-{value}", stack=[value] * 4)
    for value in ("0", "1", "0x80004005", "0xffffffff", "0x100000000"):
        yield case(f"helper-boundary-result-{value}", helper_stub=True, helper_result=value)
    for pointer in (0, 0x1234567800000000, 0xffff800012345678):
        yield case(f"helper-boundary-pointer-{pointer:x}", helper_stub=True,
                   pointer=pointer, helper_result="0x80004005")
    for index in range(2):
        values = list(DEFAULT_FLOATS)
        values[index] = 0x7f812345
        yield case(f"helper-boundary-snan-{index}", floats=values, helper_stub=True)
    for field in (0x6b8, 0x6bc, 0xbd4, 0xbd8):
        yield case(f"helper-boundary-write-{field:x}", helper_stub=True,
                   helper_writes=[{"arg": 0, "offset": field, "bytes": raw(0x7fc54321)}])


def main():
    """Write distinct complete synthetic dictionaries to the requested directory."""
    if len(sys.argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    output = Path(sys.argv[1])
    output.mkdir(parents=True, exist_ok=True)
    rows = list(cases())
    identifiers = [row["id"] for row in rows]
    inputs = [json.dumps({key: value for key, value in row.items() if key != "id"}, sort_keys=True)
              for row in rows]
    assert len(set(identifiers)) == len(rows)
    assert len(set(inputs)) == len(rows), "duplicate complete fixture inputs"
    for row in rows:
        (output / (row["id"] + ".json")).write_text(json.dumps(row, indent=2) + "\n")
    print(f"{len(rows)} distinct synthetic cases written")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
