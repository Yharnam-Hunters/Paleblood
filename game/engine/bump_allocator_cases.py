#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Edge cases for the engine's bump allocator (game/engine/bump_allocator.cpp), for tools/verify.py run.

usage: bump_allocator_cases.py OUT_DIR

The parent's allocate slot is a scripted stub (its three arguments compared) that answers a block
buffer or null; every case scripts one answer more than the original asks for. Covered: a piece
that fits (aligned 1, 2, 16, 64, 0x1000; the cursor already aligned and not), exactly fits, and
does not; no block yet (null cursor) with and without a request for a new one; a refused block
(null); block size and alignment taken from the minimums and from the request; sizes 0 and large;
a cursor past the block end (the room reads negative: a new block is asked for); rooms whose
64-bit size differs from what 32 bits of it say (cursor and end as plain numbers). Counters start at patterned values so both increments are visible.
Generated fixtures, not inputs recorded in a game run.
"""
import json
import os
import sys

ADDRESS = '0x01245560'
SLOT = '0x00500400'
BLOCK = 0x400


def case(cid, size, alignment, cursor=None, end=None, min_block=0x100, min_align=8, answer='block', block_size=BLOCK):
    """cursor/end: offsets into the `current` buffer, or None for null; answer: 'block' or 0."""
    c = {'schema': 1, 'address': ADDRESS, 'id': cid, 'returns': 'i64', 'imports': [], 'stubs': [], 'memory': [],
         'buffers': {'allocator': {'size': 0x30, 'bytes': 'a1' * 0x30},
                     'parent': {'size': 0x10, 'bytes': 'a2' * 0x10},
                     'parent_vtable': {'size': 0x60},
                     'current': {'size': 0x200, 'bytes': 'a3' * 0x200},
                     'block': {'size': block_size, 'bytes': 'a4' * block_size}},
         'args': {'rdi': 'buf:allocator', 'rsi': size, 'rdx': alignment}}
    m = c['memory']
    m += [{'addr': 'buf:allocator+0x0', 'pointer': 'parent+0x0'},
          {'addr': 'buf:allocator+0x8', 'bytes': min_block.to_bytes(4, 'little').hex()},
          {'addr': 'buf:allocator+0xc', 'bytes': min_align.to_bytes(4, 'little').hex()},
          {'addr': 'buf:allocator+0x10', 'bytes': (0x11111111).to_bytes(4, 'little').hex()},
          {'addr': 'buf:allocator+0x14', 'bytes': (0x22222222).to_bytes(4, 'little').hex()},
          {'addr': 'buf:allocator+0x18', 'pointer': 'current+0x0'},
          {'addr': 'buf:parent+0x0', 'pointer': 'parent_vtable+0x0'},
          {'addr': 'buf:parent_vtable+0x58', 'guest': SLOT}]
    for off, place in ((end, 0x20), (cursor, 0x28)):
        m.append({'addr': f'buf:allocator+{place:#x}', 'pointer': f'current+{off:#x}'} if off is not None
                 else {'addr': f'buf:allocator+{place:#x}', 'bytes': '00' * 8})
    c['stubs'].append({'address': SLOT, 'argc': 3, 'argi': [0, 1, 2], 'ret': 'buf:block' if answer == 'block' else 0})
    c['stubs'].append({'address': SLOT, 'argc': 3, 'argi': [0, 1, 2], 'ret': 0x7777})
    return c


def absolute_range(cid, size, cursor, end):
    """Cursor and end as plain numbers (only compared, never read through): the room cut to 32
    bits differs from the 64-bit difference."""
    c = case(cid, size, 16, cursor=0x10, end=0x20)
    c['memory'] = [e for e in c['memory'] if e['addr'] not in ('buf:allocator+0x20', 'buf:allocator+0x28')]
    c['memory'] += [{'addr': 'buf:allocator+0x20', 'bytes': end.to_bytes(8, 'little').hex()},
                    {'addr': 'buf:allocator+0x28', 'bytes': cursor.to_bytes(8, 'little').hex()}]
    return c


def cases():
    out = []
    for align in (1, 2, 8, 16, 64):
        out.append(case(f'fits_align_{align}', 0x20, align, cursor=0x13, end=0x1f0))
        out.append(case(f'fits_aligned_cursor_{align}', 0x20, align, cursor=0x40, end=0x1f0))
    out.append(case('exactly_fits', 0x30, 16, cursor=0x10, end=0x40))
    out.append(case('one_short', 0x31, 16, cursor=0x10, end=0x40))
    out.append(case('alignment_eats_room', 0x20, 64, cursor=0x01, end=0x50))
    out.append(case('size_zero_fits', 0, 8, cursor=0x20, end=0x20))
    out.append(case('size_zero_no_block', 0, 8, cursor=None, end=None))
    out.append(case('no_block_needs_one', 0x40, 16, cursor=None, end=None))
    out.append(case('no_block_refused', 0x40, 16, cursor=None, end=None, answer=0))
    out.append(case('full_block_refused', 0x40, 16, cursor=0x1f0, end=0x200, answer=0))
    out.append(case('block_from_minimum', 0x40, 16, cursor=0x1f0, end=0x200, min_block=0x300, min_align=32))
    out.append(case('block_from_request', 0x380, 128, cursor=0x1f0, end=0x200, min_block=0x100, min_align=16))
    out.append(case('alignment_0x1000', 0x40, 0x1000, cursor=0x10, end=0x200, block_size=0x2000))
    out.append(case('cursor_past_end', 0x10, 8, cursor=0x100, end=0x80))
    out.append(case('large_size', 0x100000000, 8, cursor=0x10, end=0x200, min_block=0x100, answer=0))
    # Sizes with the top bit set: the room is compared unsigned, so they never fit.
    out.append(case('size_top_bit', 0x8000000000000000, 8, cursor=0x10, end=0x200, answer=0))
    out.append(case('size_all_ones', 0xffffffffffffffff, 8, cursor=0x10, end=0x200, answer=0))
    # 64-bit room 0x1_0000_0100 reads 0x100: too small, a new block is taken.
    out.append(absolute_range('room_cut_to_32_bits_small', 0x200, 0x1000, 0x1_0000_1100))
    # 64-bit room 0x8000_0010 reads negative: no room, a new block is taken.
    out.append(absolute_range('room_cut_to_32_bits_negative', 0x20, 0x1000, 0x8000_1010))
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
