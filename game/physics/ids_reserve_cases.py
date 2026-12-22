#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Edge cases for the physics instance's id vector reserve (game/physics/ids_reserve.cpp), for
tools/verify.py run.

usage: ids_reserve_cases.py OUT_DIR ids

Objects are named buffers filled with a pattern, so every byte a function leaves or writes is
compared. The original callees are stubbed (their arguments and the memory they see recorded).
- ids: a fake heap whose allocate and free slots are scripted stubs; empty (null) and allocated
  vectors, growing, the same capacity, shrinking below the size, capacity 0, a capacity with the
  upper 32 bits set, an unaligned buffer; a failed allocation (thread's transaction flag clear)
  over an empty vector and one with a single id, which goes on with the null buffer (with two or
  more ids both the game and the replacement fault writing the second to address 4).
"""
import json
import os
import struct
import sys

ADDRESSES = {'ids': '0x02bc1ca0'}
GUARD_GOT = '0x057e3be0'
FATAL_ERROR = '0x024b55b0'
TRANSACTION_FLAG_OFFSET = 0x057e4318
THREAD_BLOCK = 0x40
FAKE_ALLOCATE, FAKE_FREE = '0x00500200', '0x00500220'
ALLOCATE_SLOT, FREE_SLOT = 0x58, 0x70
PATTERN = 'cd'
MASK = 0xffffffffffffffff


def h(fmt, *v):
    return struct.pack(fmt, *v).hex()


class Case:
    def __init__(self, variant, cid):
        self.variant, self.cid = variant, cid
        self.args, self.buffers, self.memory, self.stubs, self.stack = {}, {}, [], [], []
        self.gs = None
        self.buf('guard', 0x10, '5a' * 0x10)
        self.memory.append({'addr': GUARD_GOT, 'pointer': 'guard'})

    def buf(self, name, size, fill=PATTERN):
        self.buffers[name] = {'size': size, 'bytes': (fill * size)[:2 * size] if len(fill) == 2 else fill}
        return name

    def put(self, name, off, data):
        self.memory.append({'addr': f'buf:{name}+{off:#x}', 'bytes': data})

    def ptr(self, name, off, target):
        self.memory.append({'addr': f'buf:{name}+{off:#x}', 'pointer': target})

    def stub(self, address, argc, **kw):
        self.stubs.append({'address': address, 'argc': argc, **kw})

    def transaction_clear(self):
        """The thread block: fs:0 points at itself; the transaction flag (offset -0x20) is zero."""
        self.buf('tls', THREAD_BLOCK + 8, '00')
        self.ptr('tls', THREAD_BLOCK, f'tls+{THREAD_BLOCK}')
        self.memory.append({'addr': f'0x{TRANSACTION_FLAG_OFFSET:08x}', 'bytes': h('<q', -0x20)})
        self.gs = f'buf:tls+{THREAD_BLOCK}'

    def json(self):
        c = {'schema': 1, 'address': ADDRESSES[self.variant], 'id': self.cid, 'returns': 'void', 'args': self.args,
             'buffers': self.buffers, 'memory': self.memory, 'imports': [], 'stubs': self.stubs}
        if self.stack:
            c['stack'] = self.stack
        if self.gs:
            c['gs'] = self.gs
        return c


def ids_case(cid, size, capacity, new_capacity, null=False, fails=False, old_off=0, fresh_ids=None):
    """size/capacity: the old vector's, in ids (null: no buffer at all); new_capacity: the argument."""
    c = Case('ids', cid)
    c.buf('vec', 0x30)
    c.buf('heap', 0x10, '3c')
    c.buf('heapvt', 0x80, 'e7')
    c.ptr('vec', 0x20, 'heap')
    c.ptr('heap', 0, 'heapvt')
    c.memory.append({'addr': f'buf:heapvt+{ALLOCATE_SLOT:#x}', 'guest': FAKE_ALLOCATE})
    c.memory.append({'addr': f'buf:heapvt+{FREE_SLOT:#x}', 'guest': FAKE_FREE})
    old = bytes(range(0x11, 0x11 + 4 * max(capacity, 1))) + b'\xab' * 8
    c.buf('old', old_off + len(old), '77')
    c.put('old', old_off, old.hex())
    if null:
        for off in (8, 0x10, 0x18):
            c.put('vec', off, h('<Q', 0))
    else:
        c.ptr('vec', 8, f'old+{old_off:#x}')
        c.ptr('vec', 0x10, f'old+{old_off + 4 * size:#x}')
        c.ptr('vec', 0x18, f'old+{old_off + 4 * capacity:#x}')
    c.buf('fresh', 4 * max(size, (new_capacity & 0xff), 1) + 0x10, '99' if fresh_ids is None else fresh_ids)
    c.args = {'rdi': 'buf:vec', 'rsi': hex(new_capacity & MASK)}
    c.stub(FAKE_ALLOCATE, 3, ret=0 if fails else 'buf:fresh')
    if fails:
        c.transaction_clear()
        c.stub(FATAL_ERROR, 3)
    if not null:
        c.stub(FAKE_FREE, 2)
    return c


def ids_cases():
    return [ids_case('empty_initial_0x20', 0, 0, 0x20, null=True),
            ids_case('grow_3_to_8', 3, 4, 8),
            ids_case('grow_full_5_to_9', 5, 5, 9),
            ids_case('same_capacity', 4, 4, 4),
            ids_case('allocated_but_empty', 0, 6, 7),
            ids_case('shrink_below_size', 6, 6, 2),
            ids_case('capacity_0', 2, 3, 0),
            ids_case('capacity_upper_bits', 2, 2, (1 << 32) | 3),
            ids_case('unaligned_old_buffer', 3, 3, 6, old_off=2),
            ids_case('fails_empty', 0, 0, 0x20, null=True, fails=True),
            ids_case('fails_with_one_id', 1, 4, 8, fails=True)]


CASES = {'ids': ids_cases}


def main():
    if len(sys.argv) != 3 or sys.argv[2] not in CASES:
        print(__doc__, file=sys.stderr)
        return 2
    out = [c.json() for c in CASES[sys.argv[2]]()]
    os.makedirs(sys.argv[1], exist_ok=True)
    for c in out:
        with open(os.path.join(sys.argv[1], f"{c['id']}.json"), 'w') as f:
            json.dump(c, f, indent=1)
    print(f'{len(out)} cases written to {sys.argv[1]}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
