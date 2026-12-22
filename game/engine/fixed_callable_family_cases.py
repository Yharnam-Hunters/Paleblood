#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Edge cases for makes_ref_object_from_fixed_callable
(game/engine/makes_ref_object_from_fixed_callable.cpp), loaded by game/engine/family_cases.py.

The maker (0x01d5db60) is stubbed: it is compared on the mode and on the callable's first word
(the fixed vtable; the rest of the callable is stack), and writes the result into the caller's
temporary: a reference-counted object (its destroy slot stubbed, the fatal error report stubbed)
with a count of 0, 1, 5, -1, the most negative or the largest count, or null. It may also leave the
callable empty, or point it at an implementation on the heap (whose delete slot is stubbed and
must be told to deallocate). The fixed callable's own delete slot is stubbed too (its vtable's
slot is overwritten), so its call and the order against the object's destroy show.
"""
import struct

MAKE = '0x01d5db60'
FATAL_ERROR = '0x024b55b0'
GUARD_GOT = '0x057e3be0'
DESTROY, HEAP_DELETE, FIXED_DELETE = '0x00400940', '0x00400950', '0x00400960'   # stand-ins for vtable slots, stubbed
FIXED_VTABLE = 0x05745d50
CALLABLE_IMPLEMENTATION = 0x20
DELETE_SLOT = 0x20
MODE_ARGUMENT = 2


def q(value: int) -> str:
    return struct.pack('<q', value).hex()


def distinct(seed: int, size: int) -> str:
    return bytes((seed * 29 + 7 * i + 3) & 0xff or 0x4b for i in range(size)).hex()


def made_case(address: str, case_id: str, seed: int, references: int | None = 0, callable_state: str = 'inline') -> dict:
    """references: the made object's count (None: no object). callable_state: what the maker leaves
    the callable holding: 'inline' (as given), 'empty' or 'heap'."""
    buffers = {'out': {'size': 0x10, 'bytes': distinct(seed, 0x10)},
               'object_vtable': {'size': 8},
               'guard': {'size': 8, 'bytes': distinct(seed + 1, 8)}}
    memory = [{'addr': GUARD_GOT, 'pointer': 'guard'}, {'addr': 'buf:object_vtable+0x0', 'guest': DESTROY},
              {'addr': f'{FIXED_VTABLE + DELETE_SLOT:#010x}', 'guest': FIXED_DELETE}]
    writes = []
    if references is None:
        writes.append({'arg': 0, 'offset': 0, 'bytes': q(0)})
    else:
        buffers['object'] = {'size': 0x10, 'bytes': distinct(seed + 2, 0x10)}
        memory += [{'addr': 'buf:object+0x0', 'pointer': 'object_vtable'},
                   {'addr': 'buf:object+0x8', 'bytes': struct.pack('<i', references).hex()}]
        writes.append({'arg': 0, 'offset': 0, 'pointer': 'object'})
    if callable_state == 'empty':
        writes.append({'arg': 1, 'offset': CALLABLE_IMPLEMENTATION, 'bytes': q(0)})
    elif callable_state == 'heap':
        buffers['heap_callable'] = {'size': 0x10}
        buffers['heap_vtable'] = {'size': DELETE_SLOT + 8}
        memory += [{'addr': 'buf:heap_callable+0x0', 'pointer': 'heap_vtable'},
                   {'addr': f'buf:heap_vtable+{DELETE_SLOT:#x}', 'guest': HEAP_DELETE}]
        writes.append({'arg': 1, 'offset': CALLABLE_IMPLEMENTATION, 'pointer': 'heap_callable'})
    stubs = [{'address': MAKE, 'argc': 3, 'argi': [MODE_ARGUMENT], 'argmem': [{'arg': 1, 'size': 8}],
              'writes': writes},
             {'address': DESTROY, 'argc': 1, 'argi': [0]},
             {'address': HEAP_DELETE, 'argc': 2, 'argi': [0, 1]},
             # Called on the stack callable: only its flag is compared.
             {'address': FIXED_DELETE, 'argc': 2, 'argi': [1]},
             {'address': FATAL_ERROR, 'argc': 3, 'argi': [0, 1, 2], 'ret': '0x0'},
             # Spares the game never calls: a wrong factory's extra call ends cleanly.
             {'address': DESTROY, 'argc': 1}, {'address': FATAL_ERROR, 'argc': 3, 'ret': '0x0'}]
    return {'schema': 1, 'address': address, 'id': case_id, 'returns': 'i64', 'buffers': buffers,
            'memory': memory, 'imports': [], 'stubs': stubs, 'args': {'rdi': 'buf:out'}}


def made_cases(address: str, value: int | None) -> list[dict]:
    return [made_case(address, 'last_reference', 1, 0),
            made_case(address, 'one_reference', 2, 1),
            made_case(address, 'five_references', 3, 5),
            made_case(address, 'count_negative', 4, -1),
            made_case(address, 'count_most_negative', 5, -0x80000000),
            made_case(address, 'count_wraps', 6, 0x7fffffff),
            made_case(address, 'nothing_made', 7, None),
            made_case(address, 'callable_emptied', 8, 1, callable_state='empty'),
            made_case(address, 'callable_on_heap', 9, 1, callable_state='heap'),
            made_case(address, 'nothing_made_callable_on_heap', 10, None, callable_state='heap'),
            made_case(address, 'last_reference_callable_on_heap', 11, 0, callable_state='heap')]


FAMILY = 'makes_ref_object_from_fixed_callable'
CASES = {FAMILY: made_cases}
MUTANTS = {FAMILY: ['bb_mutant_does_nothing', 'bb_mutant_fixed_callable_keeps_callable',
                    'bb_mutant_fixed_callable_heap_not_deallocated', 'bb_mutant_fixed_callable_no_reference_taken',
                    'bb_mutant_fixed_callable_no_reference_dropped', 'bb_mutant_fixed_callable_mode_1',
                    'bb_mutant_fixed_callable_destroys_at_zero', 'bb_mutant_fixed_callable_not_connected',
                    'bb_mutant_fixed_callable_destroys_callable_late']}
