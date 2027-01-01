#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Edge cases for the graphics layer's bound-slot bookkeeping (game/engine/gx_binding_masks.cpp), for tools/verify.py run.

usage: gx_binding_masks_cases.py OUT_DIR MODE

MODE: range (0x025692e0), mark_1978 (0x02569370), mark_cf8 (0x02568ff0).

- range: the 128-bit mask starts patterned (so ORed bits show); first and count over 0..130,
  ranges inside either word, across the boundary, ending at 64 and 128, past 128, empty, and
  32-bit values far out (the arithmetic is the original's for every input).
- mark_*: the pending word starts patterned; counts 0..5, 31, 32, 63, 64 and 65 (shifts wrap at
  64), first slots 0, 3, 16, 31, 47, 63, 64 and 100; object arrays with null entries, objects
  whose flag word already holds the bits (skipped), holds them only in its high half (not seen,
  set again), or holds part of them. Generated fixtures, not inputs recorded in a game run.
"""
import json
import os
import random
import sys

ADDRESSES = {'range': '0x025692e0', 'mark_1978': '0x02569370', 'mark_cf8': '0x02568ff0'}
OWN_FLAG = {'mark_1978': 1 << 20, 'mark_cf8': 1 << 18}
CONTEXT = 0x1980


def base(mode, cid):
    c = {'schema': 1, 'address': ADDRESSES[mode], 'id': cid, 'returns': 'void', 'imports': [], 'stubs': [],
         'memory': [], 'buffers': {'context': {'size': CONTEXT, 'bytes': 'd1' * CONTEXT},
                                   'unused': {'size': 0x10, 'bytes': 'd2' * 0x10}}}
    c['memory'] += [{'addr': 'buf:context+0x1968', 'bytes': (0x0123456789abcdef).to_bytes(8, 'little').hex()},
                    {'addr': 'buf:context+0x1970', 'bytes': (0x1000000000000001).to_bytes(8, 'little').hex()},
                    {'addr': 'buf:context+0x1978', 'bytes': (0x8000000000000100).to_bytes(8, 'little').hex()},
                    {'addr': 'buf:context+0xcf8', 'bytes': (0x0000000100000000).to_bytes(8, 'little').hex()}]
    return c


def range_case(cid, first, count):
    c = base('range', cid)
    c['args'] = {'rdi': 'buf:context', 'rsi': 'buf:unused', 'rdx': first & 0xffffffff, 'rcx': count & 0xffffffff}
    return c


def mark_case(mode, cid, first, count, objects):
    """objects: per entry None (null) or the flag word's starting value."""
    c = base(mode, cid)
    n = max(len(objects), 1)
    c['buffers']['objects'] = {'size': 8 * n, 'bytes': '00' * (8 * n)}
    for k, flags in enumerate(objects):
        if flags is None:
            continue
        c['buffers'][f'o{k}'] = {'size': 0x50, 'bytes': 'd3' * 0x50}
        c['memory'] += [{'addr': f'buf:objects+{8 * k:#x}', 'pointer': f'o{k}+0x0'},
                        {'addr': f'buf:o{k}+0x44', 'bytes': flags.to_bytes(8, 'little').hex()}]
    c['args'] = {'rdi': 'buf:context', 'rsi': 'buf:unused', 'rdx': first & 0xffffffff, 'rcx': count & 0xffffffff,
                 'r8': 'buf:objects'}
    return c


def cases(mode):
    rng = random.Random(int(ADDRESSES[mode], 16))
    out = []
    if mode == 'range':
        for first in (0, 1, 31, 63, 64, 65, 100, 127, 128, 130):
            for count in (0, 1, 2, 33, 63, 64, 65, 127, 128, 130):
                out.append(range_case(f'first_{first}_count_{count}', first, count))
        for k in range(12):
            out.append(range_case(f'far_{k}', rng.getrandbits(32), rng.getrandbits(32)))
        out.append(range_case('max_first', 0xffffffff, 1))
        out.append(range_case('max_count', 5, 0xffffffff))
        return out
    own = OWN_FLAG[mode]
    for first in (0, 3, 16, 31, 47, 63, 64, 100):
        for count in (0, 1, 2, 5, 31, 32, 63, 64, 65):
            objects = [rng.choice([None, 0, 0xffffffff, rng.getrandbits(64)]) for _ in range(count)]
            out.append(mark_case(mode, f'first_{first}_count_{count}', first, count, objects))
    slot0 = 1 << 3
    out.append(mark_case(mode, 'already_flagged', 3, 1, [slot0 | own]))
    out.append(mark_case(mode, 'flagged_only_high_half', 35, 1, [(1 << 35) | own]))
    out.append(mark_case(mode, 'partly_flagged', 3, 2, [own, slot0]))
    out.append(mark_case(mode, 'all_null', 0, 4, [None] * 4))
    return out


def main():
    if len(sys.argv) != 3 or sys.argv[2] not in ADDRESSES:
        sys.exit(__doc__)
    os.makedirs(sys.argv[1], exist_ok=True)
    out = cases(sys.argv[2])
    for c in out:
        with open(os.path.join(sys.argv[1], f"{c['id']}.json"), 'w') as f:
            json.dump(c, f, indent=1)
    print(f'{len(out)} cases written to {sys.argv[1]}')


if __name__ == '__main__':
    main()
