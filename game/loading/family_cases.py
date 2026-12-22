#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Edge cases and mutants for the loading function families (symbols/families.csv).

tools/verify.py family imports this module: cases(family, address, value) returns the synthetic
cases one member runs (schema 1, docs/VERIFY.md), and MUTANTS names the deliberately wrong
replacements (game/engine/tests/family_mutants.c) each family's cases must catch.

destroys_load_request and deletes_load_request (load_request_destructors.cpp): a load request
(resource_queue.h) with or without a data buffer (a null buffer with its other words set, too)
(also one allocated but empty) and each of its three strings inline or on the heap (capacities 7
and 8 at the boundary, and one with the top bit set). The data buffer and each string have an
allocator of their own; the frees and operator delete compare their arguments, so their order and
allocators show. Every byte of the
request is distinct, so each field the destructor leaves alone shows, among them the name's
fields that the deleting destructor leaves as they were.
"""
from __future__ import annotations

import struct

FREE = '0x00400920'            # stand-in for the allocators' free slot, stubbed
FREE_SLOT = 0x70
OPERATOR_DELETE = '0x02fbe588'
REQUEST_BYTES = 0x148
STRINGS = {'name': 0x48, 'text_0xa0': 0xa0, 'text_0xd8': 0xd8}
STRING_TEXT, STRING_CAPACITY, STRING_ALLOCATOR = 0x8, 0x20, 0x28
DATA_BEGIN, DATA_ALLOCATOR = 0x118, 0x130
INLINE_CAPACITY = 8


def distinct(seed: int, size: int) -> str:
    return bytes((seed * 53 + 7 * i + 11) & 0xff or 0x3d for i in range(size)).hex()


def q(value: int) -> str:
    return struct.pack('<Q', value & 0xffffffffffffffff).hex()


def request_case(address: str, case_id: str, seed: int, deleting: bool, data: bool, capacities: dict,
                 empty_data: bool = False) -> dict:
    buffers = {'request': {'size': REQUEST_BYTES, 'bytes': distinct(seed, REQUEST_BYTES)},
               'data_allocator': {'size': 0x10, 'bytes': distinct(seed + 1, 0x10)},
               'allocator_vtable': {'size': FREE_SLOT + 8},
               'data': {'size': 0x20, 'bytes': distinct(seed + 3, 0x20)}}
    memory = [{'addr': 'buf:data_allocator+0x0', 'pointer': 'allocator_vtable'},
              {'addr': f'buf:allocator_vtable+{FREE_SLOT:#x}', 'guest': FREE},
              {'addr': f'buf:request+{DATA_ALLOCATOR:#x}', 'pointer': 'data_allocator'},
              {'addr': f'buf:request+{DATA_BEGIN:#x}', 'pointer': 'data'} if data
              else {'addr': f'buf:request+{DATA_BEGIN:#x}', 'bytes': q(0)}]
    if empty_data:
        memory.append({'addr': f'buf:request+{DATA_BEGIN + 8:#x}', 'pointer': 'data'})
    stubs = []
    if data:
        stubs.append({'address': FREE, 'argc': 2, 'argi': [0, 1], 'ret': '0x0'})
    for name, offset in STRINGS.items():
        capacity = capacities[name]
        buffers[f'{name}_allocator'] = {'size': 0x10, 'bytes': distinct(seed + 2 + offset, 0x10)}
        memory += [{'addr': f'buf:request+{offset + STRING_CAPACITY:#x}', 'bytes': q(capacity)},
                   {'addr': f'buf:{name}_allocator+0x0', 'pointer': 'allocator_vtable'},
                   {'addr': f'buf:request+{offset + STRING_ALLOCATOR:#x}', 'pointer': f'{name}_allocator'}]
        if capacity >= INLINE_CAPACITY:
            buffers[f'{name}_heap'] = {'size': 0x20, 'bytes': distinct(seed + 4 + offset, 0x20)}
            memory.append({'addr': f'buf:request+{offset + STRING_TEXT:#x}', 'pointer': f'{name}_heap'})
    # The strings are released last declared first.
    for name in reversed(STRINGS):
        if capacities[name] >= INLINE_CAPACITY:
            stubs.append({'address': FREE, 'argc': 2, 'argi': [0, 1], 'ret': '0x0'})
    if deleting:
        stubs.append({'address': OPERATOR_DELETE, 'argc': 1, 'argi': [0], 'ret': '0x0'})
    # Spares the game never calls: a wrong destructor's extra call ends cleanly.
    stubs += [{'address': FREE, 'argc': 2, 'ret': '0x0'}, {'address': OPERATOR_DELETE, 'argc': 1, 'ret': '0x0'}]
    return {'schema': 1, 'address': address, 'id': case_id, 'returns': 'void', 'buffers': buffers,
            'memory': memory, 'imports': [], 'stubs': stubs,
            'args': {'rdi': 'buf:request', 'rsi': '0x1111111111111111', 'rax': '0x5aa5c33c0ff0e11e'}}


def request_cases(deleting: bool):
    def cases(address: str, value: int | None) -> list[dict]:
        def case(case_id: str, seed: int, data: bool, name: int, text_0xa0: int, text_0xd8: int, **kw) -> dict:
            return request_case(address, case_id, seed, deleting, data,
                                {'name': name, 'text_0xa0': text_0xa0, 'text_0xd8': text_0xd8}, **kw)
        return [case('all_inline_no_data', 1, False, 7, 7, 7),
                case('all_heap_with_data', 2, True, 8, 8, 8),
                case('data_only', 3, True, 7, 7, 7),
                case('name_on_heap', 4, False, 0x40, 7, 7),
                case('second_on_heap', 5, True, 7, 0x10, 7),
                case('third_on_heap', 6, False, 7, 7, 0x100),
                case('top_bit_capacity', 7, True, 1 << 63, 8, 0),
                case('mixed', 8, True, 9, 0, 0x7fffffff),
                case('empty_data', 9, True, 8, 7, 8, empty_data=True)]
    return cases


DESTROYS, DELETES = 'destroys_load_request', 'deletes_load_request'
CASES = {DESTROYS: request_cases(False), DELETES: request_cases(True)}
REQUEST_FAULTS = ('keeps_vtable', 'keeps_data_words', 'frees_null_data', 'releases_in_order', 'leaves_capacity',
                  'signed_capacity', 'skips_name', 'wrong_string_allocator', 'skips_empty_data')
MUTANTS = {DESTROYS: ['bb_mutant_does_nothing', 'bb_mutant_load_request_destroy_also_deletes']
                     + [f'bb_mutant_load_request_destroy_{fault}' for fault in REQUEST_FAULTS],
           DELETES: ['bb_mutant_does_nothing', 'bb_mutant_load_request_delete_never_deletes',
                     'bb_mutant_load_request_delete_empties_name']
                    + [f'bb_mutant_load_request_delete_{fault}' for fault in REQUEST_FAULTS]}


def cases(family: str, address: str, value: int | None) -> list[dict]:
    return CASES[family](address, value)
