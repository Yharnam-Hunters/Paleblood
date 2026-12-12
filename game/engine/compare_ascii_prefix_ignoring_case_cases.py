#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Generate synthetic FMOD signed prefix comparison cases in the supplied directory."""
import json
import sys
from pathlib import Path


def fixture(label, data, left, right, bound):
    return {"schema": 1, "id": label, "address": "0x011c4a00", "returns": "i32",
            "args": {"rdi": f"buf:arena+0x{left:x}", "rsi": f"buf:arena+0x{right:x}", "rdx": hex(bound)},
            "buffers": {"arena": {"size": len(data), "bytes": data.hex()}}}


def cases():
    """Exercise signed bounds, every byte in each operand, and shared storage."""
    limits = (0, 1, 2, 3, 4, 0x7fffffff, 0x80000000, 0xffffffff, 0x5a5a00000001, 0x5a5a00000002)
    pairs = ((b"AC", b"aD"), (b"Bcd", b"bcE"), (b"ZCH", b"zch"), (b"\x80", b"\xff"),
             (b"", b"x"), (b"x", b""), (b"\0P", b"\0Q"))
    for number, (left, right) in enumerate(pairs):
        for bound in limits:
            data = left + b"\0\x8f" + right + b"\0"
            yield fixture(f"limit-{number}-{bound:x}", data, 0, len(left) + 2, bound)
    for byte in range(256):
        for number, other in enumerate(((byte + 1) & 255, byte ^ 32)):
            data = bytes((byte, 0x44, 0, other, 0x65, 0))
            yield fixture(f"byte-{byte:02x}-{number}", data, 0, 3, 2)
    for data in (b"AaAB\0", b"aaA\0", b"\xff\xff\x80\0"):
        for left, right in ((0, 0), (0, 1), (1, 0)):
            for bound in (0, 1, 2, 3, 0xffffffff):
                yield fixture(f"alias-{data.hex()}-{left}-{right}-{bound:x}", data, left, right, bound)


def main():
    """Write all named case files for the differential verifier."""
    if len(sys.argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    directory = Path(sys.argv[1])
    directory.mkdir(parents=True, exist_ok=True)
    records = list(cases())
    assert len(records) == len({row["id"] for row in records}) == 627
    for row in records:
        (directory / (row["id"] + ".json")).write_text(json.dumps(row, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
