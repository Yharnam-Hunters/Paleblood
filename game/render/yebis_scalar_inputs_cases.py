#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Synthetic scalar-forwarding cases. Usage: SCRIPT OUT_DIR.

The complete original five-float helper runs on owned state. Only its one-float
math imports are scripted, so its writes expose all five forwarded arguments.
A separate helper-stub profile observes the pointer and ignored DWORD result.
No readonly image data, allocation or gameplay state is modified.
"""
import copy
import json
from pathlib import Path
import struct
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
from harness import EBOOT_BASE, IMAGE, PAGE, SANDBOX

ADDRESS = "0x00fb6a10"
HELPER = "0x00fd48d0"
STATE = "0x05865ed0"
TAN = "tanf"
ATAN = "atanf"
STATE_BYTES = 0x800
KNOWN_HELPER_SPAN = 0x6d6


def raw(bits):
    """Encode one float's exact bits, without converting a NaN through Python."""
    return struct.pack("<I", bits).hex()


def case(cid, first=0x40200000, second=0x40600000, third=0x3fa00000,
         state="a", offset=16, fill="a5", tan=0x3f400000, fallback=0x3f200000,
         atan=0x3e800000, phase_writes=None, incoming=None, stack=None,
         stub_helper=False, helper_result="0x80000003"):
    """Use only the proven writable helper span and supported call selectors."""
    assert state in ("a", "b") and offset in (0, 16, 64)
    assert offset + KNOWN_HELPER_SPAN <= STATE_BYTES
    buffers = {name: {"size": STATE_BYTES, "bytes": (fill if name == state else "d8") * STATE_BYTES}
               for name in ("a", "b")}
    starts, cursor = {}, SANDBOX
    for name in sorted(buffers):
        starts[name] = cursor
        cursor += (max(1, (STATE_BYTES + PAGE - 1) // PAGE) + 1) * PAGE

    def resolved(reference):
        if reference.startswith("buf:"):
            name, _, off = reference[4:].partition("+")
            return starts[name] + int(off or "0", 0)
        return IMAGE + int(reference, 0) - EBOOT_BASE

    def changes(phase):
        result = copy.deepcopy((phase_writes or {}).get(phase, []))
        for item in result:
            if "pointer" in item:
                item["bytes"] = struct.pack("<Q", resolved(item.pop("pointer"))).hex()
        return result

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
    helper = {"address": HELPER, "argc": 1, "argi": [0], "argf32": [0, 1],
              "ret": helper_result, "writes": changes("helper")}
    imports = []
    if not stub_helper:
        for index, bits in enumerate((tan, fallback, 0x3f100000, 0x3f600000)):
            imports.append({"name": TAN, "argc": 0, "argi": [], "argf32": [0],
                            "ret": f"0x{bits:x}", "writes": changes(f"tan-{index}")})
        for index in range(4):
            imports.append({"name": ATAN, "argc": 0, "argi": [], "argf32": [0],
                            "ret": f"0x{atan:x}", "writes": changes("atan")})
    return {"schema": 1, "address": ADDRESS, "id": cid, "returns": "i8", "args": args,
            "buffers": buffers, "memory": [{"addr": STATE, "pointer": f"{state}+{offset}"}],
            "stubs": [copy.deepcopy(helper) for _ in range(3)] if stub_helper else [],
            "imports": imports,
            "stack": list(stack) if stack is not None else ["0x1234", "0x2345", "0x3456", "0x4567"]}


def cases():
    """Vary each scalar, the selected state, callback effects and unused carriers."""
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
    for field in ("tan", "atan"):
        for bits in edges:
            yield case(f"{field}-result-{bits:08x}", **{field: bits})
    for bits in edges:
        yield case(f"fallback-result-{bits:08x}", tan=0, fallback=bits)
    for tan_bits in (0, 0x80000000, 0xbf800000, 0xff800000):
        yield case(f"fallback-call-{tan_bits:08x}", tan=tan_bits, third=0x40c00000)
    for phase in ("tan-0", "tan-1", "atan"):
        for field in (0x57c, 0x580, 0x584, 0x588, 0x58c, 0x6ac, 0x6b0, 0x6d5):
            change = {"addr": f"buf:a+{16 + field}", "bytes": "e7" if field == 0x6d5 else "e7" * 4}
            yield case(f"{phase}-write-{field:x}", tan=0 if phase == "tan-1" else 0x3f400000,
                       phase_writes={phase: [change]})
        yield case(f"{phase}-replaces-global", tan=0 if phase == "tan-1" else 0x3f400000,
                   phase_writes={phase: [{"addr": STATE, "pointer": "buf:b+64"}]})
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
    for result in ("0x0", "0x1", "0x100", "0x80000003", "0xffffffffffffffff"):
        yield case(f"helper-status-{result[2:]}", stub_helper=True, helper_result=result)
    yield case("helper-callback-writes", stub_helper=True,
               phase_writes={"helper": [{"addr": "buf:a+24", "bytes": "7e" * 8}]})


def main():
    """Write deterministic raw-register cases after checking full input uniqueness."""
    if len(sys.argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    generated = list(cases())
    inputs = [json.dumps({k: v for k, v in row.items() if k != "id"}, sort_keys=True) for row in generated]
    assert len(set(inputs)) == len(generated), "duplicate full input"
    assert len({row["id"] for row in generated}) == len(generated)
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    for row in generated:
        (out / (row["id"] + ".json")).write_text(json.dumps(row, indent=2) + "\n")
    print(f"{len(generated)} synthetic cases written")
    return 0


if __name__ == "__main__":
    sys.exit(main())
