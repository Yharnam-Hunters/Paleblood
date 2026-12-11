#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Synthetic full-pointer reader cases. Usage: SCRIPT OUT_DIR.

State and target spans are owned fixture storage, not complete class sizes.
Returned raw-bit profiles test only the load
and return boundary: the pointed object and the original caller are not executed.
"""
import json
from pathlib import Path
import struct
import sys

ADDRESS = "0x00fb6b80"
STATE = "0x05865ed0"
FIELD = 0x128
STATE_BYTES = 0x1000
PROVEN_STATE_SPAN = 0xbdc
OBJECT_BYTES = 0x1000
ENTRIES_BYTES = 0x400


def qword(value):
    """Write exact full-width member bits without a host pointer conversion."""
    return struct.pack("<Q", value).hex()


def case(cid, state="a", offset=16, fill="a5", object_name="object_a",
         object_offset=16, bits=None, left=0x8877665544332211,
         right=0x1122334455667788, count=1, incoming=None, stack=None):
    """Initialize state bases and owned spans for finite extra-load controls."""
    assert state in ("a", "b") and offset in (0, 16, 64)
    assert offset + PROVEN_STATE_SPAN <= STATE_BYTES
    assert object_name in ("object_a", "object_b") and object_offset in (0, 16, 64)
    assert object_offset + 0x478 <= OBJECT_BYTES
    args = {"rdi": "0x1234567800000002", "rsi": "0x2345678912345678",
            "rdx": "0x3456789abcdef012", "rcx": "0x456789abcdef0123",
            "r8": "0x56789abcdef01234", "r9": "0x6789abcdef012345",
            "rax": "0xfedcba9876543200"}
    args.update({f"xmm{i}": f"{(i + 1) * 0x11:02x}" * 16 for i in range(8)})
    assert not set(incoming or {}) - set(args)
    args.update(incoming or {})
    buffers = {name: {"size": STATE_BYTES,
                      "bytes": (fill if name == state else "d8") * STATE_BYTES}
               for name in ("a", "b")}
    buffers.update({name: {"size": OBJECT_BYTES, "bytes": "c7" * OBJECT_BYTES}
                    for name in ("object_a", "object_b")})
    buffers.update({name: {"size": ENTRIES_BYTES, "bytes": "e6" * ENTRIES_BYTES}
                    for name in ("entries_a", "entries_b")})
    other = "b" if state == "a" else "a"
    memory = [{"addr": STATE, "pointer": f"{state}+{offset}"}]
    for name, base in [(state, offset), (other, 64)]:
        target = {"addr": f"buf:{name}+{base + FIELD}"}
        if name == state and bits is not None:
            target["bytes"] = qword(bits)
        else:
            target["pointer"] = f"{object_name}+{object_offset}" if name == state else "object_b+64"
        memory += [{"addr": f"buf:{name}+{base + FIELD - 8}", "bytes": qword(left)},
                   target,
                   {"addr": f"buf:{name}+{base + FIELD + 8}", "bytes": qword(right)}]
    for name, entries, other_object in [("object_a", "entries_a", "object_b"),
                                         ("object_b", "entries_b", "object_a")]:
        for base in (0, 16, 64):
            memory += [{"addr": f"buf:{name}+{base + 0xc0}",
                        "bytes": struct.pack("<I", count).hex()},
                       {"addr": f"buf:{name}+{base + 0x470}", "pointer": entries + "+0"}]
        memory.append({"addr": "buf:" + entries + "+0x248", "pointer": other_object + "+32"})
    return {"schema": 1, "address": ADDRESS, "id": cid, "returns": "i64",
            "args": args, "buffers": buffers, "memory": memory,
            "stack": list(stack) if stack is not None else
                ["0x1234", "0x2345", "0x3456", "0x4567"]}


def cases():
    """Distinguish full pointer bits, neighboring slots, state selection and purity."""
    for state in ("a", "b"):
        for offset in (0, 16, 64):
            for fill in ("00", "a5", "ff"):
                yield case(f"storage-{state}-{offset}-{fill}", state=state,
                           offset=offset, fill=fill)
    for name, offset in [("object_a", 0), ("object_a", 64),
                         ("object_b", 0), ("object_b", 16), ("object_b", 64)]:
        yield case(f"target-{name}-{offset}", object_name=name, object_offset=offset)
    values = {0, 1, 0xff, 0xffff, 0x7fffffff, 0x80000000, 0xffffffff,
              0xffffffff00000000, 0x7fffffffffffffff, 0x8000000000000000,
              0xffffffffffffffff, 0x123456789abcdef0, 0xaaaaaaaaaaaaaaaa,
              0x5555555555555555, 0xffff800012345678}
    values.update(1 << bit for bit in range(64))
    for bits in sorted(values):
        yield case(f"member-bits-{bits:016x}", bits=bits)
    for side in ("left", "right"):
        for value in (0, 1, 0x8000000000000000, 0xffffffffffffffff):
            yield case(f"neighbor-{side}-{value:016x}", **{side: value})
    for register in ("rdi", "rsi", "rdx", "rcx", "r8", "r9", "rax"):
        for value in ("0", "0xffffffffffffffff"):
            yield case(f"ignored-{register}-{value}", incoming={register: value})
    for register in range(8):
        for fill in ("00", "ff"):
            yield case(f"ignored-xmm{register}-{fill}", incoming={f"xmm{register}": fill * 16})
    for value in ("0", "0xffffffffffffffff"):
        yield case(f"ignored-stack-{value}", stack=[value] * 4)
    for count in (0, 2, 0x80000000, 0xffffffff):
        yield case(f"ignored-target-word-c0-{count:08x}", count=count)
    yield case("global-state-over-incoming", incoming={"rdi": "buf:b+64"})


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
