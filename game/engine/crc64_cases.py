#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Edge cases for the engine's CRC-64 update (game/engine/crc64.cpp), for tools/verify.py run.

usage: crc64_cases.py OUT_DIR

The CRC starts at 0, all ones, a single high or low bit and patterned values; the runs hold every
byte value, runs of 0x00 and 0xff, and lengths 0 (with both pointers null: nothing may be read), 1,
7, 8, 9, 255, 256 and 4097. Two cases let the run overlap the CRC itself (its first byte, and a run
that starts inside the CRC and goes past it), where each byte read must see the CRC stored after
the byte before. The table is the executable's own. Generated fixtures, not inputs recorded in a
game run.
"""
import json
import os
import random
import sys

ADDRESS = '0x01248060'
STARTS = (0, 0xffffffffffffffff, 1, 0x8000000000000000, 0x0123456789abcdef, 0xfedcba9876543210)


def case(cid, start, data, count=None, crc_offset=0, run_offset=None):
    count = len(data) if count is None else count
    size = max(0x10, crc_offset + 8, len(data) + 0x10)
    c = {'schema': 1, 'address': ADDRESS, 'id': cid, 'returns': 'void', 'imports': [], 'stubs': [], 'memory': [],
         'buffers': {'crc': {'size': size, 'bytes': '5a' * size}}}
    c['memory'].append({'addr': f'buf:crc+{crc_offset:#x}', 'bytes': start.to_bytes(8, 'little').hex()})
    if run_offset is None:
        c['buffers']['run'] = {'size': max(len(data), 1), 'bytes': (data or b'\x00').hex()}
        run = 'buf:run'
    else:
        run = f'buf:crc+{run_offset:#x}'
    c['args'] = {'rdi': f'buf:crc+{crc_offset:#x}', 'rsi': run, 'rdx': count}
    return c


def cases():
    rng = random.Random(0x01248060)
    out = []
    empty = case('empty_null', 0x1111, b'', 0)
    empty['args'] = {'rdi': 0, 'rsi': 0, 'rdx': 0}
    del empty['buffers']['crc']
    empty['memory'] = []
    out.append(empty)
    out.append(case('empty_keeps_crc', 0x0123456789abcdef, b'\x42', 0))
    for i, start in enumerate(STARTS):
        out.append(case(f'every_byte_{i}', start, bytes(range(256))))
        out.append(case(f'one_byte_{i}', start, bytes([0x80 + i])))
    for n in (7, 8, 9, 255, 256, 4097):
        out.append(case(f'random_{n}', rng.getrandbits(64), bytes(rng.getrandbits(8) for _ in range(n))))
    out.append(case('zeros', 0xffffffffffffffff, b'\x00' * 64))
    out.append(case('ones', 0, b'\xff' * 64))
    # The run overlaps the CRC: its bytes change as the CRC is stored after each one.
    out.append(case('run_is_crc', 0x0123456789abcdef, b'', 8, crc_offset=0, run_offset=0))
    out.append(case('run_through_crc', 0xa5c3f00f12345678, b'', 12, crc_offset=4, run_offset=2))
    return out


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    os.makedirs(sys.argv[1], exist_ok=True)
    out = cases()
    for c in out:
        with open(os.path.join(sys.argv[1], f"{c['id']}.json"), 'w') as f:
            json.dump(c, f, indent=1)
    print(f'{len(out)} cases written to {sys.argv[1]}')


if __name__ == '__main__':
    main()
