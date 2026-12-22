#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Edge cases for constructs_array_on_heap_from_0x010886c0 and constructs_array_on_given_heap
(game/engine/constructs_array_on_heap.cpp), loaded by game/engine/family_cases.py.

The heap comes from the getter (stubbed; its second argument register holds another heap, so a
constructor that takes the wrong one shows) or from the second argument (the getter, stubbed as a
spare, returns another heap). The heap's info slot (stubbed, comparing its arguments) reports the
heap valid or not; the fatal error (stubbed, comparing its arguments) then returns, or does not
return, so the stores made before it show. The getter may also not return. The array buffer is of
distinct bytes, so the first word left alone and every cleared word show.
"""
import struct

FATAL_ERROR = '0x024b55b0'
HEAP_GETTER = '0x010886c0'
GUARD_GOT = '0x057e3be0'
INFO = '0x00400920'   # stand-in for the heap's info slot, stubbed
INFO_SLOT = 0x20
ARRAY_BYTES = 0x28
VALID_FLAG = 0x20


def distinct(seed: int, size: int) -> str:
    return bytes((seed * 37 + 11 * i + 3) & 0xff or 0x6d for i in range(size)).hex()


def array_case(address: str, case_id: str, seed: int, from_getter: bool, valid: bool = True,
               fatal_returns: bool = True, getter_returns: bool = True) -> dict:
    buffers = {'array': {'size': ARRAY_BYTES, 'bytes': distinct(seed, ARRAY_BYTES)},
               'heap': {'size': 0x10, 'bytes': distinct(seed + 1, 0x10)},
               'other_heap': {'size': 0x10, 'bytes': distinct(seed + 2, 0x10)},
               'heap_vtable': {'size': INFO_SLOT + 8},
               'guard': {'size': 8, 'bytes': distinct(seed + 3, 8)}}
    memory = [{'addr': GUARD_GOT, 'pointer': 'guard'},
              {'addr': 'buf:heap+0x0', 'pointer': 'heap_vtable'},
              {'addr': 'buf:other_heap+0x0', 'pointer': 'heap_vtable'},
              {'addr': f'buf:heap_vtable+{INFO_SLOT:#x}', 'guest': INFO}]
    stubs = []
    if from_getter:
        stubs.append({'address': HEAP_GETTER, 'argc': 0, 'ret': 'buf:heap'} if getter_returns
                     else {'address': HEAP_GETTER, 'argc': 0, 'noreturn': True})
    # The info is written into the caller's buffer (its first argument): the flags word first.
    info_flags = (VALID_FLAG if valid else 0) | 0x101
    stubs.append({'address': INFO, 'argc': 3, 'argi': [1, 2],
                  'writes': [{'arg': 0, 'offset': 0, 'bytes': struct.pack('<I', info_flags).hex()}]})
    if not valid:
        stubs.append({'address': FATAL_ERROR, 'argc': 3, 'argi': [0, 1, 2], 'ret': '0x0'} if fatal_returns
                     else {'address': FATAL_ERROR, 'argc': 3, 'argi': [0, 1, 2], 'noreturn': True})
    # Spares the game never calls: a wrong constructor's extra call ends cleanly.
    stubs += [{'address': HEAP_GETTER, 'argc': 0, 'ret': 'buf:other_heap'},
              {'address': INFO, 'argc': 3, 'writes': [{'arg': 0, 'offset': 0, 'bytes': struct.pack('<I', VALID_FLAG).hex()}]},
              {'address': FATAL_ERROR, 'argc': 3, 'ret': '0x0'}]
    return {'schema': 1, 'address': address, 'id': case_id, 'returns': 'void', 'buffers': buffers,
            'memory': memory, 'imports': [], 'stubs': stubs,
            'args': {'rdi': 'buf:array', 'rsi': 'buf:other_heap' if from_getter else 'buf:heap',
                     'rax': '0x5aa5c33c0ff0e11e'}}


def family_cases(from_getter: bool):
    def cases(address: str, value: int | None) -> list[dict]:
        def case(case_id: str, seed: int, **kw) -> dict:
            return array_case(address, case_id, seed, from_getter, **kw)
        result = [case('valid_heap', 1),
                  case('invalid_heap', 2, valid=False),
                  case('invalid_heap_stops', 3, valid=False, fatal_returns=False),
                  case('valid_heap_again', 4)]
        if from_getter:
            result.append(case('getter_stops', 5, getter_returns=False))
        return result
    return cases


FAULTS = ('skips_heap_check', 'clears_before_check', 'keeps_capacity', 'keeps_begin', 'clears_first_word',
          'no_allocator')
FROM_GETTER = 'constructs_array_on_heap_from_0x010886c0'
GIVEN = 'constructs_array_on_given_heap'
CASES = {FROM_GETTER: family_cases(True), GIVEN: family_cases(False)}
MUTANTS = {FROM_GETTER: ['bb_mutant_does_nothing', 'bb_mutant_heap_array_from_getter_uses_argument']
                        + [f'bb_mutant_heap_array_from_getter_{fault}' for fault in FAULTS],
           GIVEN: ['bb_mutant_does_nothing', 'bb_mutant_heap_array_given_uses_getter']
                  + [f'bb_mutant_heap_array_given_{fault}' for fault in FAULTS]}
