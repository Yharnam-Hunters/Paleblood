#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Edge cases for the keyed table packers (game/engine/keyed_table_pool.h, families
packs_keyed_table_*), loaded by game/engine/family_cases.py.

Synthetic: a pool buffer holding the pool (map pointer, slot bases, used sizes) and the slots'
data, a table buffer holding the table and the map, and stubs for the copy and the map lookup,
which compare their arguments (the copy's destination, block and byte count; the key the lookup
gets, and the map) and return an entry buffer for the copy's address. Cases: both slot groups, the
selector's low byte only (2 included: record slot 29), keys or values missing, a zero count, byte counts that wrap at 32 bits, a used size
that wraps, and stubs that change what the game reads after them: the key lookup changes the
count or the values pointer (both read again after it), the copy changes the slot's used size or
the pool's map pointer (both read again after the copy).
"""
import struct

ENGINE_MEMCPY = '0x02a1a1b0'
POOL_MAP_ENTRY = '0x02edc8e0'
GUARD_GOT = '0x057e3be0'          # where the stack guard's address is read from
POOL_BASES, POOL_USED = 0x8, 0xb8
SLOT_DATA = {5: 0x180, 16: 0x200, 11: 0x280, 20: 0x300, 29: 0x380}   # 29: a selector byte of 2
TABLE_MAP = 0x20                  # the map lies in the table buffer, after the table
COUNT, VALUES = 0x18, 0x10
# family: (value bytes per key, whether the values go to the record slots 11 / 20)
LAYOUTS = {
    'packs_keyed_table_of_16_byte_records': (16, True),
    'packs_keyed_table_of_word_records_x3': (12, False),
    'packs_keyed_table_of_16_byte_records_x3': (48, True),
}


def filled(seed: int, size: int) -> dict:
    return {'size': size, 'bytes': bytes((seed * 31 + i * 11 + 3) & 0xff for i in range(size)).hex()}


def le32(value: int) -> str:
    return struct.pack('<I', value & 0xffffffff).hex()


def pack_case(address: str, case_id: str, seed: int, layout: tuple[int, bool], selector: int, keys: bool,
              values: bool, count: int, used: int = 0x10, lookup_changes_count: int | None = None,
              lookup_sets_values: bool = False, copy_changes_used: int | None = None,
              copy_changes_map: bool = False) -> dict:
    value_bytes, record_slots = layout
    group = selector & 0xff
    key_slot = 16 if group else 5
    value_slot = 11 + 9 * group if record_slots else key_slot
    buffers = {'pool': filled(seed, 0x400), 'table': filled(seed + 1, 0x40), 'keys': filled(seed + 2, 0x10),
               'values': filled(seed + 3, 0x10), 'other_values': filled(seed + 4, 0x10),
               'key_entry': filled(seed + 5, 8), 'value_entry': filled(seed + 6, 8), 'guard': filled(0x47, 8),
               'other_map': filled(seed + 7, 8)}
    used_of = {slot: (used + 8 * i) & 0xffffffff for i, slot in enumerate(SLOT_DATA)}
    memory = [{'addr': GUARD_GOT, 'pointer': 'guard'},
              {'addr': 'buf:pool+0x0', 'pointer': f'table+{TABLE_MAP:#x}'},
              {'addr': f'buf:table+{COUNT:#x}', 'bytes': le32(count)},
              {'addr': 'buf:table+0x8', 'pointer': 'keys'} if keys else {'addr': 'buf:table+0x8', 'bytes': '00' * 8},
              {'addr': f'buf:table+{VALUES:#x}', 'pointer': 'values'} if values
              else {'addr': f'buf:table+{VALUES:#x}', 'bytes': '00' * 8}]
    for slot, data in SLOT_DATA.items():
        memory += [{'addr': f'buf:pool+{POOL_BASES + slot * 8:#x}', 'pointer': f'pool+{data:#x}'},
                   {'addr': f'buf:pool+{POOL_USED + slot * 4:#x}', 'bytes': le32(used_of[slot])}]
    blocks = (['key'] if keys else []) + (['value'] if values or lookup_sets_values else [])
    stubs = []
    for i, block in enumerate(blocks):
        slot = key_slot if block == 'key' else value_slot
        copy = {'address': ENGINE_MEMCPY, 'argc': 3, 'ret': f'0x{seed:x}'}
        destination = SLOT_DATA[slot] + used_of[slot]
        if i == 0 and copy_changes_used is not None:
            copy['writes'] = [{'arg': 0, 'offset': POOL_USED + slot * 4 - destination,
                               'bytes': le32(copy_changes_used)}]
        if i == 0 and copy_changes_map:
            copy['writes'] = [{'arg': 0, 'offset': -destination, 'pointer': 'other_map'}]
        lookup = {'address': POOL_MAP_ENTRY, 'argc': 2, 'argi': [0], 'argmem': [{'arg': 1, 'size': 8}],
                  'ret': f'buf:{block}_entry'}
        if i == 0:
            changes = []
            if lookup_changes_count is not None:
                changes.append({'arg': 0, 'offset': COUNT - TABLE_MAP, 'bytes': le32(lookup_changes_count)})
            if lookup_sets_values:
                changes.append({'arg': 0, 'offset': VALUES - TABLE_MAP, 'pointer': 'other_values'})
            if changes:
                lookup['writes'] = changes
        stubs += [copy, lookup]
    # One spare of each, which the game never calls: a wrong packer's extra call ends cleanly.
    stubs += [{'address': ENGINE_MEMCPY, 'argc': 3, 'ret': '0x0'},
              {'address': POOL_MAP_ENTRY, 'argc': 2, 'argmem': [{'arg': 1, 'size': 8}], 'ret': 'buf:value_entry'}]
    return {'schema': 1, 'address': address, 'id': case_id, 'returns': 'i8', 'buffers': buffers, 'memory': memory,
            'imports': [], 'stubs': stubs,
            'args': {'rdi': '0x7777777777777777', 'rsi': 'buf:pool', 'rdx': 'buf:table', 'rcx': f'{selector:#x}',
                     'rax': '0x5aa5c33c0ff0e11e'}}


def pack_cases(family: str):
    layout = LAYOUTS[family]

    def cases(address: str, value: int | None) -> list[dict]:
        def c(case_id: str, seed: int, selector: int, keys: bool, values: bool, count: int, **kw) -> dict:
            return pack_case(address, case_id, seed, layout, selector, keys, values, count, **kw)
        return [
            c('both_first_group', 3, 0, True, True, 3),
            c('both_second_group', 5, 1, True, True, 3),
            c('selector_low_byte_clear', 7, 0x100, True, True, 2),
            c('selector_high_bits_set', 9, 0xffffffffffffff01, True, True, 2),
            c('keys_only', 11, 0, True, False, 5),
            c('values_only', 13, 1, False, True, 5),
            c('neither', 15, 0, False, False, 5),
            c('zero_count', 17, 1, True, True, 0),
            c('bytes_wrap_32_bits', 19, 0, True, True, 0x40000001),
            c('used_wraps', 21, 1, True, True, 4, used=0xfffffff8),
            c('lookup_changes_count', 23, 0, True, True, 3, lookup_changes_count=7),
            c('lookup_changes_count_second_group', 25, 1, True, True, 6, lookup_changes_count=1),
            c('copy_changes_used', 27, 0, True, True, 2, copy_changes_used=0x30),
            c('copy_changes_used_second_group', 29, 1, True, False, 2, copy_changes_used=4),
            c('lookup_sets_values', 31, 0, True, False, 3, lookup_sets_values=True),
            c('lookup_replaces_values', 33, 1, True, True, 3, lookup_sets_values=True),
            # The whole low byte picks the record slot: 11 + 9 * 2.
            c('selector_two', 35, 2, True, True, 2),
            # The map pointer is read after the copy.
            c('copy_changes_map', 37, 1, True, True, 2, copy_changes_map=True),
        ]
    return cases


SHORT = {'packs_keyed_table_of_16_byte_records': 'quads', 'packs_keyed_table_of_word_records_x3': 'records_x3',
         'packs_keyed_table_of_16_byte_records_x3': 'quads_x3'}
FAULTS = ('count_once', 'used_snapshot', 'values_early', 'wrong_value_slot', 'wide_bytes', 'keyed_by_copy', 'map_early')
CASES = {family: pack_cases(family) for family in LAYOUTS}
MUTANTS = {family: ['bb_mutant_does_nothing'] + [f'bb_mutant_pack_{short}_{fault}' for fault in FAULTS]
           for family, short in SHORT.items()}
for family in ('packs_keyed_table_of_16_byte_records', 'packs_keyed_table_of_16_byte_records_x3'):
    MUTANTS[family].append(f'bb_mutant_pack_{SHORT[family]}_boolean_record_slot')
