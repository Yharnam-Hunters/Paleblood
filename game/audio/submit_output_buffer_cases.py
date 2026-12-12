#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Synthetic AudioOut submissions. Usage: submit_output_buffer_cases.py OUT_DIR [--address ADDRESS]."""
import argparse
import json
from pathlib import Path
import struct


ADDRESS = "0x0111b920"
WAKE = "0x011186c0"
PORT = 0x6ac
PLAY = 0x6b0
MIX_LIMIT = 0x6b4
STEP = 0x6c0
CAPACITY = 0x6c4
SAMPLES = 0x6c8
MIXER = 0x828
WAKEUP = 0x130


def word(value):
    """Represent the bits stored in a guest DWORD."""
    return struct.pack("<I", value & 0xffffffff).hex()


def case(cid, *, port=7, play=8, limit=61, step=19, capacity=73, result=0,
         wake_result=0, after=(), wake_write=False, shift=16, samples=None,
         alias=False, real_wake=None, signal_result=0):
    """Observe import arguments, ordered stores at wake, and optional callback writes."""
    def at(offset):
        return f"buf:owner+{shift + offset}"

    memory = [{"addr": at(field), "bytes": word(value)} for field, value in
              ((PORT, port), (PLAY, play), (MIX_LIMIT, limit), (STEP, step), (CAPACITY, capacity))]
    if samples is None:
        memory.append({"addr": at(SAMPLES), "pointer": f"owner+{shift+PLAY-play}" if alias else "samples+16"})
    else:
        memory.append({"addr": at(SAMPLES), "bytes": struct.pack("<Q", samples).hex()})
    writes = [{"addr": at(field), "bytes": word(value)} for field, value in after]
    output = {"name": "sceAudioOutOutput", "argc": 2, "argi": [1], "argu32": [0],
              "ret": hex(result & 0xffffffffffffffff), "writes": writes}
    if alias:
        output["writes"].append({"arg": 1, "offset": 0, "bytes": word(47)})
    wake = {"address": WAKE, "argc": 1, "argi": [0], "ret": hex(wake_result),
            "argmem": [{"arg": 0, "offset": PLAY-MIXER, "size": 8}]}
    if wake_write:
        wake["writes"] = [{"arg": 0, "offset": MIX_LIMIT-MIXER, "bytes": word(0xfedcba98)}]
    imports = [output, dict(output)]
    stubs = [wake, dict(wake)]
    if real_wake is not None:
        memory.append({"addr": at(MIXER+WAKEUP), "bytes": struct.pack("<Q", real_wake).hex()})
        imports.append({"name": "sceKernelSignalSema", "argc": 2, "argi": [0], "argu32": [1],
                        "ret": hex(signal_result & 0xffffffffffffffff)})
        stubs = []
    return {"schema": 1, "address": ADDRESS, "id": cid, "returns": "i32",
            "args": {"rdi": at(0)}, "buffers": {
                "owner": {"size": 0xa00, "bytes": "a5"*0xa00},
                "samples": {"size": 256, "bytes": "3c"*256}},
            "memory": memory, "imports": imports, "stubs": stubs}


def cases():
    """Distinguish signed submission results, wrapped DWORD remainders and re-reads."""
    for result in (0, 1, 33, 0x7fffffff, 0x80000000, 0xffffffff, 0x100000000,
                   0xffffffff00000001, 0xabcdef0180000001):
        for wake in (0, 33, 0x80000000, 0x100000001):
            yield case(f"result-{result:x}-wake-{wake:x}", result=result, wake_result=wake)
    for capacity in (1, 2, 3, 7, 16, 31, 256, 0x80000001, 0xffffffff):
        for step in sorted({x & 0xffffffff for x in (0, 1, 3, capacity-1, capacity, capacity+1,
                                                         0x80000000, 0xffffffff)}):
            # At small capacities several named boundaries coincide.
            for play, limit in ((0, 1), (17, 0xfffffffe)):
                yield case(f"ring-{capacity:x}-{step:x}-{play:x}-{limit:x}",
                           play=play, limit=limit, step=step, capacity=capacity)
    for field in (PLAY, MIX_LIMIT, STEP, CAPACITY):
        yield case(f"import-changes-{field:x}", after=[(field, 23)], wake_write=True)
    yield case("import-changes-every-field", after=[(PLAY, 0xfffffffe), (MIX_LIMIT, 0xffffffff),
                                                    (STEP, 13), (CAPACITY, 9)], wake_write=True)
    yield case("import-fills-zero-capacity", capacity=0, after=[(CAPACITY, 27)])
    yield case("error-with-zero-capacity", result=-2, capacity=0, after=[(MIX_LIMIT, 0x80000001)])
    yield case("samples-alias-playback", alias=True, wake_write=True)
    yield case("wake-writes-limit", wake_write=True)
    for shift in (0, 8, 16, 24, 64):
        for port in (0, 1, 0x7fffffff, 0x80000001, 0xffffffff):
            yield case(f"owner-{shift}-port-{port:x}", shift=shift, port=port)
    # No sample bytes are read by these imports; observe pointer arithmetic directly.
    for base in (0, 0x1100000000, 0xfffffff000000000):
        for play in (0, 1, 0x7fffffff, 0x80000000, 0xffffffff):
            yield case(f"sample-address-{base:x}-{play:x}", samples=base, play=play)
    for handle in (0, 0x100000000, 0x5678123411112222):
        for result in (0, 1, 0x80000001, 0xffffffff00000000):
            yield case(f"real-wake-{handle:x}-{result:x}", real_wake=handle, signal_result=result)


def main():
    """Write each synthetic input to a separate case file."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--address", choices=(ADDRESS, "0x0111b9e0"), default=ADDRESS)
    args = parser.parse_args()
    directory = args.directory
    directory.mkdir(parents=True, exist_ok=True)
    rows = list(cases())
    assert len(rows) == len({row["id"] for row in rows})
    for row in rows:
        row["address"] = args.address
        (directory/(row["id"]+".json")).write_text(json.dumps(row, indent=2)+"\n")
    print(f"wrote {len(rows)} synthetic AudioOut submission cases")


if __name__ == "__main__":
    main()
