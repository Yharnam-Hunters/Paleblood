#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Edge cases for clears_array_of_shared_text_entries
(game/engine/clears_array_of_shared_text_entries.cpp), loaded by game/engine/family_cases.py.

The owner's array holds entries that are null or point at shared texts: a reference count of one
(the last reference: the string's heap buffer, if its capacity is 8 or more, is freed through the
string's allocator, then the text through the shared text heap), more than one (only dropped), or
zero (wraps, nothing freed). Texts shared by two entries, capacities 7 and 8 at the inline
boundary, a capacity with the top bit set, an empty array and a long one are covered. Both
frees are stubbed on different allocators and compare their arguments; every buffer is of
distinct bytes, so each word the clear leaves alone shows.

The stubbed frees also change what the clear reads and writes after them, so its order shows: the
string's free moves the shared text heap (read before it, once per text); the heap's free
records the string it is given (reset before), dirties the current entry (its second word was
cleared before, its pointer is cleared after), moves the owner's begin (read again at the end)
and moves its end to the next entry (read once, before the loop).
"""
import struct

SHARED_TEXT_HEAP = '0x05940e10'
STRING_FREE, HEAP_FREE = '0x00400920', '0x00400930'   # stand-ins for the allocators' free slots
FREE_SLOT = 0x70
ENTRY_BYTES = 0x18
TEXT_BYTES = 0x40       # the wide string (0x38 bytes) and the reference count
REFERENCES = 0x38
CAPACITY = 0x20
HEAP_TEXT = 0x08
INLINE_CAPACITY = 8


def distinct(seed: int, size: int) -> str:
    return bytes((seed * 29 + 13 * i + 5) & 0xff or 0x71 for i in range(size)).hex()


def q(value: int) -> str:
    return struct.pack('<Q', value & 0xffffffffffffffff).hex()


def clear_case(address: str, case_id: str, seed: int, entries: list, texts: dict) -> dict:
    """entries: a text name or None per entry; texts: name -> (references, capacity)."""
    count = len(entries)
    buffers = {'owner': {'size': 0x28, 'bytes': distinct(seed, 0x28)},
               'entries': {'size': max(count, 1) * ENTRY_BYTES, 'bytes': distinct(seed + 1, max(count, 1) * ENTRY_BYTES)},
               'string_allocator': {'size': 0x10, 'bytes': distinct(seed + 2, 0x10)},
               'string_vtable': {'size': FREE_SLOT + 8},
               'heap': {'size': 0x10, 'bytes': distinct(seed + 3, 0x10)},
               'heap_vtable': {'size': FREE_SLOT + 8},
               'moved_heap': {'size': 0x10, 'bytes': distinct(seed + 4, 0x10)}}
    memory = [{'addr': 'buf:owner+0x18', 'pointer': 'entries'},
              {'addr': 'buf:owner+0x20', 'pointer': f'entries+{count * ENTRY_BYTES:#x}'},
              {'addr': 'buf:string_allocator+0x0', 'pointer': 'string_vtable'},
              {'addr': f'buf:string_vtable+{FREE_SLOT:#x}', 'guest': STRING_FREE},
              {'addr': 'buf:heap+0x0', 'pointer': 'heap_vtable'},
              {'addr': f'buf:heap_vtable+{FREE_SLOT:#x}', 'guest': HEAP_FREE},
              {'addr': 'buf:moved_heap+0x0', 'pointer': 'heap_vtable'},
              {'addr': SHARED_TEXT_HEAP, 'pointer': 'heap'}]
    for i, (name, (references, capacity)) in enumerate(texts.items()):
        buffers[name] = {'size': TEXT_BYTES, 'bytes': distinct(seed + 10 + i, TEXT_BYTES)}
        memory += [{'addr': f'buf:{name}+{REFERENCES:#x}', 'bytes': struct.pack('<I', references & 0xffffffff).hex()},
                   {'addr': f'buf:{name}+{CAPACITY:#x}', 'bytes': q(capacity)},
                   {'addr': f'buf:{name}+0x28', 'pointer': 'string_allocator'}]
        if capacity >= INLINE_CAPACITY:
            buffers[f'{name}_heap_text'] = {'size': 0x20, 'bytes': distinct(seed + 20 + i, 0x20)}
            memory.append({'addr': f'buf:{name}+{HEAP_TEXT:#x}', 'pointer': f'{name}_heap_text'})
    for i, name in enumerate(entries):
        memory.append({'addr': f'buf:entries+{i * ENTRY_BYTES:#x}', 'pointer': name} if name
                      else {'addr': f'buf:entries+{i * ENTRY_BYTES:#x}', 'bytes': q(0)})
    # The frees the game makes, in order: a text's last reference frees its heap buffer, then it.
    stubs = []
    left = {name: references for name, (references, _) in texts.items()}
    for i, name in enumerate(entries):
        if not name:
            continue
        left[name] = (left[name] - 1) & 0xffffffff
        if left[name] == 0:
            if texts[name][1] >= INLINE_CAPACITY:
                stubs.append({'address': STRING_FREE, 'argc': 2, 'argi': [0, 1], 'ret': '0x0',
                              'writes': [{'addr': SHARED_TEXT_HEAP, 'pointer': 'moved_heap'}]})
            entry = f'buf:entries+{i * ENTRY_BYTES:#x}'
            writes = [{'addr': entry, 'bytes': q(0x0bad0bad0bad0bad)},
                      {'addr': f'buf:entries+{i * ENTRY_BYTES + 8:#x}', 'bytes': q(0x5ec0d5ec0d5ec0d)},
                      {'addr': 'buf:owner+0x18', 'pointer': f'entries+{ENTRY_BYTES:#x}'}]
            if i + 1 < count:
                writes.append({'addr': 'buf:owner+0x20', 'pointer': f'entries+{(i + 1) * ENTRY_BYTES:#x}'})
            stubs.append({'address': HEAP_FREE, 'argc': 2, 'argi': [0, 1], 'ret': '0x0', 'writes': writes,
                          'argmem': [{'arg': 1, 'offset': 8, 'size': 0x20}]})
    # Spares the game never calls: a wrong clear's extra free ends cleanly.
    stubs += [{'address': STRING_FREE, 'argc': 2, 'ret': '0x0'}, {'address': HEAP_FREE, 'argc': 2, 'ret': '0x0'}]
    return {'schema': 1, 'address': address, 'id': case_id, 'returns': 'void', 'buffers': buffers,
            'memory': memory, 'imports': [], 'stubs': stubs,
            'args': {'rdi': 'buf:owner', 'rsi': '0x1111111111111111', 'rax': '0x5aa5c33c0ff0e11e'}}


def clear_cases(address: str, value: int | None) -> list[dict]:
    def case(case_id: str, seed: int, entries: list, texts: dict) -> dict:
        return clear_case(address, case_id, seed, entries, texts)
    return [case('empty', 1, [], {}),
            case('null_entry', 2, [None], {}),
            case('last_reference_inline', 3, ['a'], {'a': (1, 7)}),
            case('last_reference_heap_text', 4, ['a'], {'a': (1, 8)}),
            case('last_reference_long_text', 5, ['a'], {'a': (1, 0x40)}),
            case('shared_reference', 6, ['a'], {'a': (2, 8)}),
            case('zero_references_wrap', 7, ['a'], {'a': (0, 8)}),
            case('many_references', 8, ['a'], {'a': (0x10001, 8)}),
            case('top_bit_capacity', 13, ['a', 'b'], {'a': (1, 1 << 63), 'b': (1, 8)}),
            case('same_text_twice', 9, ['a', 'a'], {'a': (2, 8)}),
            case('same_text_twice_kept', 10, ['a', None, 'a'], {'a': (3, 7)}),
            case('mixed', 11, [None, 'a', 'b', None, 'c', 'b'], {'a': (1, 8), 'b': (2, 7), 'c': (5, 9)}),
            case('long', 12, ['a', 'b', 'c', 'd', None, 'e', 'f', 'g'],
                 {'a': (1, 7), 'b': (1, 8), 'c': (2, 8), 'd': (1, 0x100), 'e': (0, 7), 'f': (1, 8), 'g': (3, 7)})]


FAMILY = 'clears_array_of_shared_text_entries'
CASES = {FAMILY: clear_cases}
MUTANTS = {FAMILY: ['bb_mutant_does_nothing'] + [f'bb_mutant_shared_text_clear_{fault}' for fault in (
    'keeps_second_word', 'keeps_pointer', 'keeps_end', 'frees_inline_text', 'frees_at_two', 'skips_last',
    'leaves_text_capacity', 'frees_to_string_allocator', 'keeps_dropped_pointer', 'sixteen_bit_count',
    'reads_heap_late', 'reads_end_each_pass', 'keeps_first_begin', 'resets_after_free', 'clears_pointer_first',
    'clears_second_word_late', 'signed_capacity')]}
