#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Edge cases for the engine's pair filter test (game/engine/pair_filter.cpp), for tools/verify.py run.

usage: pair_filter_cases.py OUT_DIR

A filter object whose 64 layer masks are patterned (each a different value, bit L of mask K set
for chosen pairs only), and two items whose filter words cover: allowed and refused layers; every
pair of groups 0..3 on an allowed pair; layer bits 0 and 63; filter words with high bits set
(above the group, which must be ignored); the second argument null and pointing at junk (it is
not read). Generated fixtures, not inputs recorded in a game run.
"""
import json
import os
import random
import sys

ADDRESS = '0x01bf8030'
LAYERS, MASKS = 64, 0x10


def case(cid, masks, first_word, second_word, second_argument=0):
    c = {'schema': 1, 'address': ADDRESS, 'id': cid, 'returns': 'i8', 'imports': [], 'stubs': [], 'memory': [],
         'buffers': {'filter': {'size': MASKS + 8 * LAYERS, 'bytes': '3c' * (MASKS + 8 * LAYERS)},
                     'first': {'size': 0x10, 'bytes': '7e' * 0x10},
                     'second': {'size': 0x50, 'bytes': '7e' * 0x50}}}
    c['memory'].append({'addr': 'buf:filter+0x10', 'bytes': b''.join(m.to_bytes(8, 'little') for m in masks).hex()})
    c['memory'].append({'addr': 'buf:first+0x4', 'bytes': first_word.to_bytes(4, 'little').hex()})
    c['memory'].append({'addr': 'buf:second+0x44', 'bytes': second_word.to_bytes(4, 'little').hex()})
    c['args'] = {'rdi': 'buf:filter', 'rsi': second_argument, 'rdx': 'buf:first', 'rcx': 'buf:second'}
    return c


def cases():
    rng = random.Random(0x01bf8030)
    # Mask K allows layer L when (K * 7 + L) % 3 == 0, plus layers 0 and 63 everywhere for K even.
    masks = []
    for k in range(LAYERS):
        m = sum(1 << l for l in range(LAYERS) if (k * 7 + l) % 3 == 0)
        if k % 2 == 0:
            m |= 1 | (1 << 63)
        masks.append(m)
    allowed = lambda k, l: (masks[k] >> l) & 1
    out = []
    pairs = [(k, l) for k in (0, 1, 2, 5, 31, 62, 63) for l in (0, 1, 2, 3, 32, 62, 63)]
    for k, l in pairs:
        out.append(case(f'layers_{k}_{l}', masks, k, l))
    k, l = next((k, l) for k in range(LAYERS) for l in range(LAYERS) if allowed(k, l))
    for g1 in range(4):
        for g2 in range(4):
            out.append(case(f'groups_{g1}_{g2}', masks, k | g1 << 6, l | g2 << 6))
    kr, lr = next((k, l) for k in range(LAYERS) for l in range(LAYERS) if not allowed(k, l))
    out.append(case('refused_groups_differ', masks, kr | 1 << 6, lr | 2 << 6))
    for i in range(24):
        a, b = rng.getrandbits(32), rng.getrandbits(32)
        out.append(case(f'random_words_{i}', masks, a, b))
    out.append(case('high_bits_same_group', masks, k | 3 << 6 | 0xffffff00, l | 3 << 6 | 0x12345600))
    out.append(case('high_bits_group_zero', masks, k | 0xffffff00, l | 2 << 6 | 0xabcdef00))
    out.append(case('second_argument_junk', masks, k | 1 << 6, l | 2 << 6, second_argument=0xdeadbeef))
    out.append(case('all_allowed', [0xffffffffffffffff] * LAYERS, 0x41, 0x7f))
    out.append(case('none_allowed', [0] * LAYERS, 0x01, 0x82))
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
