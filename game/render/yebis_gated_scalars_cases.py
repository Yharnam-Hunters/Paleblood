#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Synthetic gated scalar forwarding cases. Usage: SCRIPT OUT_DIR.

Both direct original helpers execute by default. Their nested validation helper
is explicitly scripted to observe the DWORD and quotient without claiming its
validation tree. Returning assertion scripts are owned edge profiles only.
"""
import copy
import json
from pathlib import Path
import struct
import sys

ADDRESS = "0x00fb6a70"
FIRST_HELPER = "0x00fd4d40"
SECOND_HELPER = "0x00fd4f70"
NESTED_HELPER = "0x00fde4b0"
STATE = "0x05865ed0"
STATE_BYTES = 0x800
KNOWN_STATE_SPAN = 0x770
SECONDARY_BYTES = 0x400
SECONDARY_SPAN = 0x381
DEFAULT_FLOATS = (0x3fc00000, 0x40200000, 0x40400000,
                  0x40000000, 0x40800000, 0x40a00000)


def raw(bits):
    """Encode a binary32 payload without canonicalizing its NaNs."""
    return struct.pack("<I", bits).hex()


def case(cid, floats=DEFAULT_FLOATS, first_gate="0x1234567800000002",
         second_gate="0x2345678900000080", word="0x3456789a12345678",
         state="a", offset=16, other_offset=64, fill="a5", secondary="separate",
         nested_result="0", nested_writes=(), assertion_writes=(),
         first_stub=False, first_result="0", first_writes=(),
         second_stub=False, second_result="0", second_writes=(), incoming=None,
         initial_words=None, stack=None):
    """Provide valid state/secondary spans and proven logical callback widths."""
    assert state in ("a", "b") and offset in (0, 16, 64)
    assert max(offset, other_offset) + KNOWN_STATE_SPAN <= STATE_BYTES
    assert SECONDARY_SPAN <= SECONDARY_BYTES
    other = "b" if state == "a" else "a"
    offsets = {state: offset, other: other_offset}
    args = {"rdi": first_gate, "rsi": word, "rdx": second_gate,
            "rcx": "0x456789abcdef0123", "r8": "0x56789abcdef01234",
            "r9": "0x6789abcdef012345", "rax": "0xfedcba9876543200"}
    args.update({f"xmm{i}": raw(bits) + f"{(i + 1) * 0x11:02x}" * 12
                 for i, bits in enumerate(floats)})
    args.update(xmm6="77" * 16, xmm7="88" * 16)
    assert not set(incoming or {}) - set(args)
    args.update(incoming or {})
    buffers = {name: {"size": STATE_BYTES,
                      "bytes": (fill if name == state else "d8") * STATE_BYTES}
               for name in ("a", "b")}
    buffers.update({name: {"size": SECONDARY_BYTES, "bytes": "c7" * SECONDARY_BYTES}
                    for name in ("auxa", "auxb")})
    memory = [{"addr": STATE, "pointer": f"{state}+{offset}"}]
    aliases = {"alias-first": 0x380, "alias-second": 0x384,
               "alias-last-first": 0x3c0, "alias-last-second": 0x3c4}
    for name in ("a", "b"):
        item = {"addr": f"buf:{name}+{offsets[name] + 0x128}"}
        if secondary == "none":
            item["bytes"] = "00" * 8
        elif secondary == "separate":
            item["pointer"] = f"aux{name}+0"
        else:
            delta = aliases[secondary]
            assert offsets[name] + delta + SECONDARY_SPAN <= STATE_BYTES
            item["pointer"] = f"{name}+{offsets[name] + delta}"
        memory.append(item)
    for field, bits in sorted((initial_words or {}).items()):
        assert 0 <= field and offset + field + 4 <= STATE_BYTES
        memory.append({"addr": f"buf:{state}+{offset + field}", "bytes": raw(bits)})
    nested = {"address": NESTED_HELPER, "argc": 2, "argi": [0], "argu32": [1],
              "argf32": [0], "ret": nested_result, "writes": list(nested_writes)}
    first = {"address": FIRST_HELPER, "argc": 2, "argi": [0], "argu32": [1],
             "argf32": [0, 1], "ret": first_result, "writes": list(first_writes)}
    last = {"address": SECOND_HELPER, "argc": 1, "argi": [0], "argf32": [0, 1],
            "ret": second_result, "writes": list(second_writes)}
    assertion = {"name": "_Assert", "argc": 2, "argi": [0, 1], "ret": 0,
                 "writes": list(assertion_writes)}
    stubs = [copy.deepcopy(first if first_stub else nested) for _ in range(4)]
    if second_stub:
        stubs += [copy.deepcopy(last) for _ in range(4)]
    return {"schema": 1, "address": ADDRESS, "id": cid, "returns": "i8", "args": args,
            "buffers": buffers, "memory": memory, "stubs": stubs,
            "imports": [copy.deepcopy(assertion) for _ in range(8)],
            "stack": list(stack) if stack is not None else ["0x1234", "0x2345", "0x3456", "0x4567"]}


def cases():
    """Distinguish byte gates, all values, alias order and global-pointer reload."""
    for state in ("a", "b"):
        for offset in (0, 16, 64):
            for fill in ("00", "a5", "ff"):
                for first in ("0", "2"):
                    for second in ("0", "0x80"):
                        yield case(f"storage-{state}-{offset}-{fill}-{first}-{second}",
                                   state=state, offset=offset, fill=fill,
                                   first_gate=first, second_gate=second)
    edges = [0, 0x80000000, 1, 0x80000001, 0x007fffff, 0x00800000,
             0x3f000000, 0xbf000000, 0x3f800000, 0xbf800000,
             0x7f7fffff, 0xff7fffff, 0x7f800000, 0xff800000,
             0x7fc12345, 0xffc54321, 0x7f812345, 0xff854321]
    for argument in range(6):
        for bits in edges:
            values = list(DEFAULT_FLOATS)
            values[argument] = bits
            yield case(f"float-{argument}-{bits:08x}", floats=values)
    for numerator, denominator in [(0x7fc12345, 0x7fc54321),
                                   (0x7f812345, 0x7fc54321),
                                   (0x7fc12345, 0x7f854321),
                                   (0x7fc54321, 0x7fc12345),
                                   (0x7fc12345, 0xffc12345),
                                   (0xffc54321, 0x7fc12345),
                                   (0x7f854321, 0x7f812345),
                                   (0, 0), (0x7f800000, 0x7f800000),
                                   (1, 0x40400000)]:
        values = list(DEFAULT_FLOATS)
        values[2:4] = [numerator, denominator]
        yield case(f"quotient-{numerator:08x}-{denominator:08x}", floats=values)
    for name, register in (("first", "rdi"), ("fourth", "rdx")):
        for value in ("0", "1", "2", "0x7f", "0x80", "0xff", "0x100",
                      "0x100000000", "0xffffffffffffff00", "0xffffffffffffffff"):
            yield case(f"{name}-gate-{value}", incoming={register: value})
    for word in ("0", "1", "0xff", "0x100", "0xffff", "0x10000",
                 "0x7fffffff", "0x80000000", "0xffffffff", "0x100000000"):
        yield case(f"word-{word}", word=word)
    for high in (0, 0xffffffff):
        yield case(f"word-upper-{high:08x}", word=hex(high << 32 | 0x12345678))
    for register in ("rcx", "r8", "r9", "rax"):
        for value in ("0", "0xffffffffffffffff"):
            yield case(f"ignored-{register}-{value}", incoming={register: value})
    for register in range(6):
        for fill in ("00", "ff"):
            yield case(f"upper-xmm{register}-{fill}", incoming={
                f"xmm{register}": raw(DEFAULT_FLOATS[register]) + fill * 12})
    for register in ("xmm6", "xmm7"):
        for fill in ("00", "ff"):
            yield case(f"ignored-{register}-{fill}", incoming={register: fill * 16})
    for value in ("0", "0xffffffffffffffff"):
        yield case(f"ignored-stack-{value}", stack=[value] * 4)
    for secondary in ("none", "alias-first", "alias-second", "alias-last-first", "alias-last-second"):
        for last in (0, 0x4080007f, 0x7fc12345):
            values = list(DEFAULT_FLOATS)
            values[0:2] = [0x3fc0007f, 0x4020007f]
            values[4] = last
            yield case(f"secondary-{secondary}-{last:08x}", secondary=secondary, floats=values)
    for returned in ("0", "1", "0x7fffffff", "0x80000000", "0x80000003", "0x100000000"):
        yield case(f"nested-result-{returned}", nested_result=returned)
    move = {"addr": STATE, "pointer": "b+64"}
    yield case("nested-reloads-global", nested_writes=[move])
    yield case("negative-nested-reloads-global", nested_result="0x80000003", nested_writes=[move])
    for field in (0x700, 0x704, 0x73c, 0x740, 0x744, 0x76c):
        for phase in ("nested", "assertion"):
            write = {"addr": f"buf:a+{16 + field}", "bytes": raw(0x3f40007f)}
            kwargs = {"nested_writes": [write]} if phase == "nested" else {
                "nested_result": "0x80000003", "assertion_writes": [write]}
            yield case(f"{phase}-write-{field:x}", **kwargs)
    for returned in ("0", "1", "0x80000003"):
        yield case(f"first-stub-result-{returned}", first_stub=True, first_result=returned)
        values = list(DEFAULT_FLOATS)
        values[:2] = [0x7fc12345, 0x7f854321]
        yield case(f"first-stub-nans-{returned}", floats=values, first_stub=True, first_result=returned)
    yield case("first-stub-reloads-global", first_stub=True, first_writes=[move],
               first_result="0x80000003")
    for returned in ("0", "1", "0x80000003"):
        yield case(f"second-stub-result-{returned}", second_stub=True, second_result=returned)
    yield case("both-stubs-pointer-width", first_stub=True, second_stub=True,
               first_result="0x80000003", second_result="0x80000003")
    yield case("valid-first-gate-pointer-carrier", incoming={"rdi": "buf:b+64"})


def main():
    """Write the unique synthetic input dictionaries to the requested directory."""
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
