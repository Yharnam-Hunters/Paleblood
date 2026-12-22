#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Edge cases for the keyed table writers (game/engine/keyed_table_writer.h, families
serializes_keyed_table_of_*), loaded by game/engine/family_cases.py.

One buffer of distinct bytes holds the table at +0x40, its keys at +0x80 and its values at +0x100;
the writer's base is the buffer's start unless a case moves it, and its relocation list is a
buffer of its own. Cases: both byte orders, one key, no keys or no values (with the byte order
kept, or no keys to swap, where the game would swap through the null pointer), zero and negative
counts, a moved base and a relocation list already partly filled, and cases where memory
overlaps: the keys start at the table's count (swapping the first key ends the loop, as the count
is read again after every key), the values pointer's relocation lands on the count (the value
count was taken before), the keys pointer's relocation lands on the values pointer (read only
after the keys loop), and the keys or values start at the writer's byte-order flag (the flag is
read again for every key and value).
"""
import struct

TABLE, KEYS, VALUES = 0x40, 0x80, 0x100
COUNT = TABLE + 0x18
FILE_SIZE, WRITER_SIZE, RELOCATIONS_SIZE = 0x300, 0x100, 0x80
# family: (words per value, values per key, extra values)
LAYOUTS = {
    'serializes_keyed_table_of_words': (1, 1, 0),
    'serializes_keyed_table_of_word_records': (1, 1, 0),
    'serializes_keyed_table_of_word_records_x3': (1, 3, 0),
    'serializes_keyed_table_of_word_records_x3_plus_2': (1, 3, 2),
    'serializes_keyed_table_of_16_byte_records': (4, 1, 0),
    'serializes_keyed_table_of_32_byte_records': (8, 1, 0),
}


def distinct(seed: int, size: int) -> str:
    return bytes((seed * 41 + 7 * i + 5) & 0xff or 0x6d for i in range(size)).hex()


def dword(value: int) -> str:
    return struct.pack('<I', value & 0xffffffff).hex()


def keyed_case(address: str, case_id: str, seed: int, swap: bool, count: int, keys: str | None = f'file+0x{KEYS:x}',
               values: str | None = f'file+0x{VALUES:x}', base: int | None = 0, relocation_count: int = 0,
               relocations: str = 'relocations') -> dict:
    """KEYS and VALUES: where the table's pointers point (None: null). BASE: the writer's base,
    bytes into the file buffer (None: a null base). RELOCATIONS: the writer's relocation list."""
    buffers = {'file': {'size': FILE_SIZE, 'bytes': distinct(seed, FILE_SIZE)},
               'writer': {'size': WRITER_SIZE, 'bytes': distinct(seed + 1, WRITER_SIZE)},
               'relocations': {'size': RELOCATIONS_SIZE, 'bytes': distinct(seed + 2, RELOCATIONS_SIZE)}}
    memory = [{'addr': 'buf:writer+0x0', 'bytes': dword(1 if swap else 0)},
              {'addr': 'buf:writer+0x8', 'pointer': f'file+0x{base:x}'} if base is not None
              else {'addr': 'buf:writer+0x8', 'bytes': bytes(8).hex()},
              {'addr': 'buf:writer+0x10', 'pointer': relocations},
              {'addr': 'buf:writer+0x18', 'bytes': dword(relocation_count)},
              {'addr': f'buf:file+0x{COUNT:x}', 'bytes': dword(count)}]
    for offset, target in ((0x8, keys), (0x10, values)):
        field = f'buf:file+0x{TABLE + offset:x}'
        memory.append({'addr': field, 'pointer': target} if target else {'addr': field, 'bytes': bytes(8).hex()})
    return {'schema': 1, 'address': address, 'id': case_id, 'returns': 'i8', 'buffers': buffers,
            'memory': memory, 'imports': [], 'stubs': [],
            'args': {'rdi': '0x5aa5c33c0ff0e11e', 'rsi': 'buf:writer', 'rdx': f'buf:file+0x{TABLE:x}'}}


def keyed_cases(family: str):
    extra = LAYOUTS[family][2]

    def cases(address: str, value: int | None) -> list[dict]:
        out = [keyed_case(address, 'native_order', 1, False, 3),
               keyed_case(address, 'swapped', 2, True, 3),
               keyed_case(address, 'one_key', 3, True, 1),
               keyed_case(address, 'no_keys_native', 4, False, 2, keys=None),
               keyed_case(address, 'no_keys_zero_keys', 16, True, 0, keys=None),
               keyed_case(address, 'no_values_native', 5, False, 2, values=None),
               keyed_case(address, 'no_pointers_native', 6, False, 2, keys=None, values=None),
               keyed_case(address, 'zero_keys', 7, True, 0),
               keyed_case(address, 'negative_count', 8, True, -2),
               keyed_case(address, 'moved_base', 9, True, 2, base=0x10, relocation_count=3),
               # The first key is the count: swapping it makes the count negative.
               keyed_case(address, 'keys_on_count', 10, True, 0x80, keys=f'file+0x{COUNT:x}'),
               # The values pointer's relocation is written over the count (4: its offset from the
               # base); the values loop still runs over the old count's values (none, or the extra
               # values). No keys, so no key relocation comes first.
               keyed_case(address, 'relocation_on_count', 11, True, 0, keys=None, base=TABLE + 0xc,
                          relocations=f'file+0x{COUNT:x}'),
               # With a null base, the keys pointer's relocation (its own address) is written over the
               # values pointer, which the game reads only after the keys loop.
               keyed_case(address, 'relocation_on_values', 17, True, 1, base=None,
                          relocations=f'file+0x{TABLE + 0x10:x}'),
               keyed_case(address, 'keys_on_flag', 12, True, 3, keys='writer+0x0'),
               keyed_case(address, 'values_on_flag', 13, True, 2, values='writer+0x0')]
        out.append(keyed_case(address, 'many_keys', 14, True, 8))
        if extra == 0:  # with extra values the game would swap through the null pointer
            out.append(keyed_case(address, 'no_values_zero_keys', 15, True, 0, values=None))
        return out
    return cases


FAMILIES = {
    'serializes_keyed_table_of_words': 'words',
    'serializes_keyed_table_of_word_records': 'records',
    'serializes_keyed_table_of_word_records_x3': 'records_x3',
    'serializes_keyed_table_of_word_records_x3_plus_2': 'records_x3_plus_2',
    'serializes_keyed_table_of_16_byte_records': 'quads',
    'serializes_keyed_table_of_32_byte_records': 'octets',
}
FAULTS = ('count_once', 'value_count_late', 'flag_once', 'no_pointer_swap', 'relocates_target', 'values_early')
CASES = {family: keyed_cases(family) for family in LAYOUTS}
MUTANTS = {family: ['bb_mutant_does_nothing'] + [f'bb_mutant_keyed_{short}_{fault}' for fault in FAULTS]
           for family, short in FAMILIES.items()}
MUTANTS['serializes_keyed_table_of_word_records_x3'].append('bb_mutant_keyed_records_x3_one_per_key')
MUTANTS['serializes_keyed_table_of_word_records_x3_plus_2'].append('bb_mutant_keyed_records_x3_plus_2_no_extra')
