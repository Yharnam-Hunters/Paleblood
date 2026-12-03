#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Generate synthetic FMOD plug-in manager path cases in the supplied directory."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from harness import PAGE


def pointer(offset):
    return f"buf:arena+0x{offset:x}"


def fixture(length, source, manager, reported=None, arena_size=1024):
    """Keep the original helpers for real strings and isolate the signed gate with scripted lengths."""
    data = bytearray((i * 43 + 89) % 255 + 1 for i in range(arena_size))
    data[source + length] = 0
    tag = "real" if reported is None else f"{reported:x}"
    case = {"schema": 1, "id": f"{length:x}-{source:x}-{manager:x}-{tag}", "address": "0x011b4290",
            "returns": "i32", "args": {"rdi": pointer(manager), "rsi": pointer(source)},
            "buffers": {"arena": {"size": len(data), "bytes": data.hex()}}}
    if reported is not None:
        case["stubs"] = [
            {"address": "0x011c47f0", "argi": [0], "ret": hex(reported)},
            {"address": "0x011c4840", "argi": [0, 1], "argu32": [2], "ret": "0xdeadbeef",
             "writes": [{"arg": 0, "bytes": "f361"}]},
        ]
    return case


def cases():
    """Exercise exact aliasing, forward and backward overlap, page ends and the 255-byte limit."""
    for source, manager in ((0x240, 0x20), (0x220, 0x21), (0x100, 0xff), (0x100, 0x100),
                            (0x100, 0xfe), (0x100, 0x107), (0x100, 0xf2)):
        for length in (0, 1, 2, 7, 8, 15, 16, 31, 127, 128, 253, 254, 255, 256, 257, 300):
            yield fixture(length, source, manager)
        for reported in (0, 254, 255, 256, 257, 0x1ff, 0xffff, 0x7fffffff, 0x80000000,
                         0x80000100, 0xffffffff, 0x1000000ff, 0x100000100, 0x1234567880000100):
            yield fixture(5, source, manager, reported)
    for length in (0, 1, 2, 15, 127, 254, 255, 256, 257):
        source = PAGE - 1 - length
        last_manager = PAGE - 2 - length
        yield fixture(length, source, 32, arena_size=PAGE)
        yield fixture(length, source, last_manager, arena_size=PAGE)
        yield fixture(length, 32, last_manager if length <= 255 else PAGE - 1, arena_size=PAGE)


def main():
    """Write all named fixtures for the differential verifier."""
    if len(sys.argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    directory = Path(sys.argv[1])
    directory.mkdir(parents=True, exist_ok=True)
    records = list(cases())
    assert len(records) == len({row["id"] for row in records}) == 237
    for row in records:
        (directory / (row["id"] + ".json")).write_text(json.dumps(row, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
