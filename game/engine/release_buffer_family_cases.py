#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Edge cases for destroys_through_slot_8_then_releases_buffer
(game/engine/destroys_through_slot_8_then_releases_buffer.cpp), loaded by game/engine/family_cases.py.

A case lays out an object of distinct bytes whose virtual table's second slot is a stub (the
destructor), two heaps with fake virtual tables whose free slots are stubs of their own, and the
thread pointer (`tls`, the pointer itself at gs:[0]) with DLNew's per-thread state at the offset
the global 0x057e44a8 holds. The release heap is set (the thread heap frees), clear (the owning
heap from 0x0247b720 frees) or clear with no owner (the fatal error, scripted as not returning:
the original goes on with a null heap and faults). Destructors that set or clear the release heap,
or rewrite the object's table, show what is read after the destructor.
"""

import struct

FAMILY = 'destroys_through_slot_8_then_releases_buffer'
NEW_STATE_OFFSET_GLOBAL = '0x057e44a8'
HEAP_OWNING, FATAL_ERROR = '0x0247b720', '0x024b55b0'
DESTROY, OWNER_FREE, THREAD_FREE, OTHER_SLOT = '0x00400700', '0x00400710', '0x00400720', '0x00400730'
THREAD = 0x100           # the thread pointer's offset in `tls`
STATE_OFFSET = -0x60     # the per-thread state's offset from the thread pointer
RELEASE_HEAP = 0x10      # its release heap field
FREE_SLOT = 0x70
OBJECT_SIZE = 0x30


def u64(value: int) -> str:
    return struct.pack('<Q', value & (2**64 - 1)).hex()


def release_case(address: str, case_id: str, seed: int, thread_heap: bool, owner: bool = True,
                 destructor_sets: str | None = None) -> dict:
    """DESTRUCTOR_SETS: 'thread_heap' or 'clear' (the release heap), 'table' (the object's own
    table pointer), or None."""
    object_bytes = bytes((seed * 31 + 3 * i + 1) & 0xff or 0x6b for i in range(OBJECT_SIZE))
    memory = [{'addr': NEW_STATE_OFFSET_GLOBAL, 'bytes': u64(STATE_OFFSET)},
              {'addr': f'buf:tls+{THREAD}', 'pointer': f'tls+{THREAD}'},
              {'addr': 'buf:object+0', 'pointer': 'object_vtable'},
              {'addr': 'buf:object_vtable+8', 'guest': DESTROY},
              {'addr': 'buf:object_vtable+0', 'guest': OTHER_SLOT},
              {'addr': 'buf:owner_heap+0', 'pointer': 'owner_vtable'},
              {'addr': f'buf:owner_vtable+{FREE_SLOT}', 'guest': OWNER_FREE},
              {'addr': 'buf:thread_heap+0', 'pointer': 'thread_vtable'},
              {'addr': f'buf:thread_vtable+{FREE_SLOT}', 'guest': THREAD_FREE}]
    release_heap = f'buf:tls+{THREAD + STATE_OFFSET + RELEASE_HEAP}'
    if thread_heap:
        memory.append({'addr': release_heap, 'pointer': 'thread_heap'})
    else:
        memory.append({'addr': release_heap, 'bytes': u64(0)})
    destroy = {'address': DESTROY, 'argc': 1, 'argi': [0], 'argmem': [{'arg': 0, 'size': OBJECT_SIZE}]}
    if destructor_sets == 'thread_heap':
        destroy['writes'] = [{'addr': release_heap, 'pointer': 'thread_heap'}]
    elif destructor_sets == 'clear':
        destroy['writes'] = [{'addr': release_heap, 'bytes': u64(0)}]
    elif destructor_sets == 'table':
        destroy['writes'] = [{'addr': 'buf:object+0', 'pointer': 'other_vtable'}]
    stubs = [destroy]
    uses_thread_heap = (thread_heap or destructor_sets == 'thread_heap') and destructor_sets != 'clear'
    if not uses_thread_heap:
        stubs.append({'address': HEAP_OWNING, 'argc': 1, 'argi': [0], 'ret': 'buf:owner_heap' if owner else 0})
        if not owner:
            stubs.append({'address': FATAL_ERROR, 'argc': 3, 'argi': [0, 1, 2], 'noreturn': True})
    free = {'argc': 2, 'argi': [0, 1]}
    # Both frees, the heap lookup and the other slot are scripted once more than the original
    # calls them, so a wrong body's call is recorded instead of stopping at an unscripted call.
    stubs += [dict(free, address=OWNER_FREE), dict(free, address=THREAD_FREE),
              {'address': HEAP_OWNING, 'argc': 1, 'argi': [0], 'ret': 'buf:owner_heap'},
              {'address': OTHER_SLOT, 'argc': 1, 'argi': [0]}]
    return {'schema': 1, 'address': address, 'id': case_id, 'returns': 'void',
            'buffers': {'object': {'size': OBJECT_SIZE, 'bytes': object_bytes.hex()},
                        'object_vtable': {'size': 0x10}, 'other_vtable': {'size': 0x10},
                        'owner_heap': {'size': 0x10}, 'owner_vtable': {'size': FREE_SLOT + 8},
                        'thread_heap': {'size': 0x10}, 'thread_vtable': {'size': FREE_SLOT + 8},
                        'tls': {'size': THREAD + 8}},
            'memory': memory, 'imports': [], 'stubs': stubs, 'gs': f'buf:tls+{THREAD}',
            'args': {'rdi': 'buf:object', 'rsi': hex(0x3c3c000000000000 | seed), 'rax': '0x5aa5c33c0ff0e11e'}}


def release_cases(address: str, value: int | None) -> list[dict]:
    return [release_case(address, 'thread_heap', 1, thread_heap=True),
            release_case(address, 'owner_heap', 2, thread_heap=False),
            release_case(address, 'no_heap', 3, thread_heap=False, owner=False),
            release_case(address, 'destructor_sets_thread_heap', 4, thread_heap=False, destructor_sets='thread_heap'),
            release_case(address, 'destructor_clears_thread_heap', 5, thread_heap=True, destructor_sets='clear'),
            release_case(address, 'destructor_rewrites_table', 6, thread_heap=False, destructor_sets='table'),
            release_case(address, 'thread_heap_table_rewritten', 7, thread_heap=True, destructor_sets='table')]


CASES = {FAMILY: release_cases}
MUTANTS = {FAMILY: ['bb_mutant_does_nothing', 'bb_mutant_release_ignores_thread_heap',
                    'bb_mutant_release_before_destroying', 'bb_mutant_release_keeps_thread_heap',
                    'bb_mutant_release_destroys_through_slot_0']}
