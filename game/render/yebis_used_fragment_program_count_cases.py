#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Synthetic fragment-program-count accessor cases. Usage: SCRIPT OUT_DIR.

Only the wrapper executes original instructions. The original counting
helper is scripted at its proven boundary; its unused first register and the
unused upper selector bits are deliberately absent from argument observations.
"""
import copy
import json
from pathlib import Path
import struct
import sys

ADDRESS = "0x00fb6550"
STATE = "0x05865ed0"
HELPER = "0x00ff99c0"
BUFFER_BYTES = 128


def case(cid, state="state-a+16", result="0x12345678", incoming=None,
         stack=None, writes=None):
    """Keep every accessed region owned and the low-byte selector observable."""
    args = {"rdi": "0x1234567800000002", "rsi": "0x2345678912345678",
            "rdx": "0x3456789abcdef012", "rcx": "0x456789abcdef0123",
            "r8": "0x56789abcdef01234", "r9": "0x6789abcdef012345",
            "rax": "0xfedcba9876543200"}
    args.update({f"xmm{i}": f"{(i + 1) * 0x11:02x}" * 16 for i in range(8)})
    assert not set(incoming or {}) - set(args)
    args.update(incoming or {})
    scratch = bytes(range(BUFFER_BYTES))
    buffers = {"state-a": {"size": BUFFER_BYTES, "bytes": "a5" * BUFFER_BYTES},
               "state-b": {"size": BUFFER_BYTES, "bytes": "b6" * BUFFER_BYTES},
               "scratch": {"size": BUFFER_BYTES, "bytes": scratch.hex()}}
    memory = [{"addr": "0x05865ec8", "pointer": "state-b+64"},
              {"addr": "0x05865ed8", "pointer": "state-a+64"}]
    if state is None:
        memory.append({"addr": STATE, "bytes": "00" * 8})
    elif state.startswith("0x"):
        memory.append({"addr": STATE, "bytes": struct.pack("<Q", int(state, 16)).hex()})
    else:
        memory.append({"addr": STATE, "pointer": state})
    stubs = []
    for returned in (result, "0x87654321", "0"):
        stubs.append({"address": HELPER, "argc": 2, "argi": [], "argu8": [1],
                      "ret": returned, "writes": copy.deepcopy(writes or [])})
    return {"schema": 1, "address": ADDRESS, "id": cid, "returns": "i32",
            "args": args, "buffers": buffers, "memory": memory, "stubs": stubs,
            "stack": list(stack) if stack is not None else
                     ["0x1234", "0x2345", "0x3456", "0x4567"]}


def cases():
    """Distinguish null gating, original routing, DWORD results and side effects."""
    rows = [case("default"), case("null-state", state=None),
            case("signed-boundary-below", result="0x7fffffff"),
            case("signed-boundary-above", result="0x80000001")]
    for bit in range(32):
        rows.append(case(f"return-bit-{bit:02d}", result=hex(1 << bit)))
    for value in (0, 0xffffffffffffffff, 0xaaaaaaaaaaaaaaaa, 0x5555555555555555,
                  0x00000000ffffffff, 0xffffffff00000000, 0xdeadbeefcafebabe,
                  0x0101010101010101):
        rows.append(case(f"return-pattern-{value:016x}", result=hex(value)))
    # Different upper RAX bits are excluded by the defined DWORD contract.
    for value in (0x1234567800000000, 0xabcdef0180000000,
                  0xffffffff12345678, 0x8000000000000001):
        rows.append(case(f"upper-result-noise-{value:016x}", result=hex(value)))
    for name in ("state-a", "state-b"):
        for offset in (0, 16, 64):
            if name == "state-a" and offset == 16:
                continue
            rows.append(case(f"state-{name}-{offset}", state=f"{name}+{offset}"))
    # The wrapper and known helper do not dereference this first register value.
    for value in (1, 0x100, 0x10000, 0x100000000, 0x8000000000000000):
        rows.append(case(f"state-presence-{value:016x}", state=hex(value)))
    for register in ("rdi", "rsi", "rdx", "rcx", "r8", "r9", "rax"):
        for value in ("0", "0xffffffffffffffff"):
            incoming = {register: value}
            rows += [case(f"ignored-{register}-{value}", incoming=incoming),
                     case(f"null-ignored-{register}-{value}", state=None,
                          incoming=incoming)]
    for index in range(8):
        for fill in ("00", "ff"):
            incoming = {f"xmm{index}": fill * 16}
            rows += [case(f"ignored-xmm{index}-{fill}", incoming=incoming),
                     case(f"null-ignored-xmm{index}-{fill}", state=None,
                          incoming=incoming)]
    for label, stack in (("zero", ["0"] * 4),
                         ("ones", ["0xffffffffffffffff"] * 4),
                         ("owned", ["buf:scratch+16"] * 4)):
        rows += [case("ignored-stack-" + label, stack=stack),
                 case("null-ignored-stack-" + label, state=None, stack=stack)]
    rows.append(case("helper-clears-global", writes=[{"addr": STATE,
                                                     "bytes": "00" * 8}]))
    rows.append(case("helper-replaces-global", writes=[{"addr": STATE,
                                                       "pointer": "state-b+64"}]))
    rows.append(case("helper-updates-scratch", writes=[{"addr": "buf:scratch+16",
                                                    "bytes": "6e657700"}]))
    rows.append(case("helper-writes-owner-neighbor", writes=[
        {"addr": "buf:state-a+24", "bytes": "0100000080000000"}]))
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
    print(f"wrote {len(rows)} synthetic fragment-program-count accessor cases")


if __name__ == "__main__":
    main()
