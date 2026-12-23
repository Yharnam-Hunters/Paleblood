#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Edge cases for copies_0x90_byte_record_at_0x38_under_lock_at_0x20 and
fills_row_of_6x6_floats_at_0x38_under_lock_at_0x20 (game/engine/locked_record_copy_family.cpp),
loaded by game/engine/family_cases.py.

The object's lock (+0x20) has stubbed lock (slot 0x18) and unlock (slot 0x28) methods. Both record
the object's record (+0x38, 0x90 bytes) they see, so a copy made before the lock or after the
unlock shows. The lock may change the source record or swap the lock's vtable (stub writes), so
a source read early or an unlock through the first vtable shows too.

The row fill's stubs record the table the same way. Its rows are 0 to 5 and rows whose index
(row * 6) wraps in 32 bits to an index inside the table; its values are signed zeros, a NaN, an
infinity and ordinary floats, with garbage in xmm0's upper lanes and above the row in rsi.

The row copy (copies_floats_into_row_of_6x6_at_0x38_under_lock_at_0x20) takes the row, a count
and an array of distinct floats: counts 0, 1, 5, 6, 7 and 12 (past the row's end into the next
rows), rows 0 to 5 and the wrapping rows, garbage above the row and count in rsi and rdx, and a
lock that changes the array (so a read before the lock shows) or swaps the lock's vtable.
"""
import struct

LOCK, UNLOCK, OTHER_UNLOCK = '0x00500480', '0x005004a0', '0x005004c0'
LOCK_OFFSET, RECORD_OFFSET, RECORD_SIZE = 0x20, 0x38, 0x90
LOCK_SLOT, UNLOCK_SLOT = 0x18, 0x28
OBJECT_SIZE = RECORD_OFFSET + RECORD_SIZE + 0x10
RECORD_FROM_LOCK = RECORD_OFFSET - LOCK_OFFSET


def _fill(seed: int, size: int) -> dict:
    return {'size': size, 'bytes': bytes((seed * 31 + i * 13) & 0xff for i in range(size)).hex()}


def locked_copy_case(address: str, case_id: str, seed: int, changes_source: bool = False,
                     swaps_vtable: bool = False) -> dict:
    record_seen = [{'arg': 0, 'offset': RECORD_FROM_LOCK, 'size': RECORD_SIZE}]
    lock = {'address': LOCK, 'argc': 2, 'argi': [0], 'argu32': [1], 'argmem': record_seen}
    writes = []
    if changes_source:
        writes.append({'addr': 'buf:source+0x40', 'bytes': _fill(seed + 5, 0x50)['bytes']})
    if swaps_vtable:
        writes.append({'arg': 0, 'offset': 0, 'pointer': 'other_vtable'})
    if writes:
        lock['writes'] = writes
    unlock = {'address': OTHER_UNLOCK if swaps_vtable else UNLOCK, 'argc': 1, 'argmem': record_seen}
    # Spares the setter never calls: a wrong one's extra call ends cleanly.
    spares = [{'address': LOCK, 'argc': 2}, {'address': UNLOCK, 'argc': 1}, {'address': OTHER_UNLOCK, 'argc': 1}]
    return {'schema': 1, 'address': address, 'id': case_id, 'returns': 'void',
            'buffers': {'object': _fill(seed, OBJECT_SIZE), 'vtable': _fill(seed + 1, UNLOCK_SLOT + 8),
                        'other_vtable': _fill(seed + 2, UNLOCK_SLOT + 8), 'source': _fill(seed + 3, RECORD_SIZE)},
            'memory': [{'addr': f'buf:object+{LOCK_OFFSET:#x}', 'pointer': 'vtable'},
                       {'addr': f'buf:vtable+{LOCK_SLOT:#x}', 'guest': LOCK},
                       {'addr': f'buf:vtable+{UNLOCK_SLOT:#x}', 'guest': UNLOCK},
                       {'addr': f'buf:other_vtable+{LOCK_SLOT:#x}', 'guest': LOCK},
                       {'addr': f'buf:other_vtable+{UNLOCK_SLOT:#x}', 'guest': OTHER_UNLOCK}],
            'imports': [], 'stubs': [lock, unlock] + spares,
            'args': {'rdi': 'buf:object', 'rsi': 'buf:source'}}


def locked_copy_cases(address: str, value: int | None) -> list[dict]:
    out = [locked_copy_case(address, f'plain_{seed}', seed) for seed in (1, 2, 3)]
    out += [locked_copy_case(address, 'lock_changes_source', 4, changes_source=True),
            locked_copy_case(address, 'lock_swaps_vtable', 5, swaps_vtable=True),
            locked_copy_case(address, 'lock_changes_both', 6, changes_source=True, swaps_vtable=True)]
    return out


TABLE_COLUMNS = 6
# Rows whose first index, row * 6, wraps in 32 bits to an index inside the table: 2 and 4.
WRAPPING_ROWS = (0x2aaaaaab, 0x55555556)
FILL_VALUES = (1.5, -0.0, 0.0, float('inf'), -3.25e-5)
NAN_BITS = '0000c07f'
XMM_UPPER = 'a55a' * 6
RSI_UPPER = 0x7a5a5a5a00000000   # the row is 32 bits: garbage above it


def _float_hex(value: float) -> str:
    return struct.pack('<f', value).hex()


def locked_fill_case(address: str, case_id: str, seed: int, row: int, value_hex: str,
                     swaps_vtable: bool = False) -> dict:
    case = locked_copy_case(address, case_id, seed, swaps_vtable=swaps_vtable)
    del case['buffers']['source']
    case['args'] = {'rdi': 'buf:object', 'rsi': hex(RSI_UPPER | row), 'xmm0': value_hex + XMM_UPPER}
    return case


def locked_fill_cases(address: str, value: int | None) -> list[dict]:
    out = [locked_fill_case(address, f'row_{row}', 10 + row, row, _float_hex(FILL_VALUES[row % len(FILL_VALUES)]))
           for row in range(TABLE_COLUMNS)]
    out += [locked_fill_case(address, f'wrapping_row_{row:#x}', 20 + i, row, _float_hex(2.0 + i))
            for i, row in enumerate(WRAPPING_ROWS)]
    out += [locked_fill_case(address, f'value_{i}', 30 + i, 3, _float_hex(v)) for i, v in enumerate(FILL_VALUES)]
    out += [locked_fill_case(address, 'value_nan', 40, 4, NAN_BITS),
            locked_fill_case(address, 'lock_swaps_vtable', 41, 1, _float_hex(7.0), swaps_vtable=True)]
    return out


ROW_COPY_VALUES = 12
RDX_UPPER = 0x5c5c5c5c00000000   # the count is 32 bits as well


def locked_row_copy_case(address: str, case_id: str, seed: int, row: int, count: int,
                         changes_values: bool = False, swaps_vtable: bool = False) -> dict:
    case = locked_copy_case(address, case_id, seed, swaps_vtable=swaps_vtable)
    case['buffers']['source'] = {'size': 4 * ROW_COPY_VALUES,
                                 'bytes': ''.join(_float_hex(seed + 0.25 * i) for i in range(ROW_COPY_VALUES))}
    if changes_values:
        lock = case['stubs'][0]
        lock.setdefault('writes', []).append(
            {'addr': 'buf:source+0x0', 'bytes': ''.join(_float_hex(-100.0 - i) for i in range(ROW_COPY_VALUES))})
    case['args'] = {'rdi': 'buf:object', 'rsi': hex(RSI_UPPER | row), 'rdx': hex(RDX_UPPER | count),
                    'rcx': 'buf:source'}
    return case


def locked_row_copy_cases(address: str, value: int | None) -> list[dict]:
    def case(*a, **k):
        return locked_row_copy_case(address, *a, **k)
    out = [case(f'row_{row}', 50 + row, row, 6) for row in range(TABLE_COLUMNS)]
    out += [case(f'count_{count}', 60 + count, 2, count) for count in (0, 1, 5, 7, 12)]
    out += [case(f'wrapping_row_{row:#x}', 80 + i, row, 6) for i, row in enumerate(WRAPPING_ROWS)]
    out += [case('lock_changes_values', 90, 3, 6, changes_values=True),
            case('lock_swaps_vtable', 91, 1, 4, swaps_vtable=True),
            case('last_row_count_6', 92, 5, 6)]
    return out


CASES = {'copies_0x90_byte_record_at_0x38_under_lock_at_0x20': locked_copy_cases,
         'copies_floats_into_row_of_6x6_at_0x38_under_lock_at_0x20': locked_row_copy_cases,
         'fills_row_of_6x6_floats_at_0x38_under_lock_at_0x20': locked_fill_cases}
MUTANTS = {'copies_0x90_byte_record_at_0x38_under_lock_at_0x20': [
    'bb_mutant_does_nothing', 'bb_mutant_locked_copy_before_lock', 'bb_mutant_locked_copy_after_unlock',
    'bb_mutant_locked_copy_never_unlocks', 'bb_mutant_locked_copy_unlocks_first_vtable',
    'bb_mutant_locked_copy_short', 'bb_mutant_locked_copy_lock_argument_zero',
    'bb_mutant_locked_copy_reads_source_early'],
    'fills_row_of_6x6_floats_at_0x38_under_lock_at_0x20': [
    'bb_mutant_does_nothing', 'bb_mutant_locked_fill_before_lock', 'bb_mutant_locked_fill_after_unlock',
    'bb_mutant_locked_fill_never_unlocks', 'bb_mutant_locked_fill_unlocks_first_vtable',
    'bb_mutant_locked_fill_lock_argument_zero', 'bb_mutant_locked_fill_five_columns',
    'bb_mutant_locked_fill_column_major'],
    'copies_floats_into_row_of_6x6_at_0x38_under_lock_at_0x20': ['bb_mutant_does_nothing'] + [
        f'bb_mutant_locked_row_copy_{fault}' for fault in (
            'before_lock', 'after_unlock', 'never_unlocks', 'unlocks_first_vtable', 'lock_argument_zero', 'one_short',
            'at_most_six', 'column_major', 'reads_values_early')]}
