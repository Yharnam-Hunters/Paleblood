#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Edge cases for returns_largest_of_float_values_at_0x10 and
returns_smallest_of_float_values_at_0x10 (game/engine/float_values_extremes_family.cpp), loaded
by game/engine/family_cases.py.

The object's kind (vtable slot 0x88) is a stub that records its argument and returns the case's
kind. The values pointer points into the middle of a float buffer, so a negative count with
kinds 6 and 7 reads before it, and the buffer holds count * 3 + 2 floats past it, so the stored
extremes are always there. Value sets cover a strictly rising and falling run, the extreme first
and last, ties of -0.0 and +0.0 (which one is kept shows in the bits), NaNs first and inside the
run, and infinities. Four cases have the kind call store a new count or values pointer, which
the functions read only after it.
"""
import struct

KIND = '0x00500500'
KIND_SLOT = 0x88
VALUES_OFFSET, COUNT_OFFSET, OBJECT_SIZE = 0x10, 0x18, 0x20
VALUES_BEFORE = 16  # floats before the values pointer
NAN = float('nan')
INF = float('inf')
LARGEST = 'returns_largest_of_float_values_at_0x10'
SMALLEST = 'returns_smallest_of_float_values_at_0x10'


def _floats(values: list[float]) -> str:
    return b''.join(struct.pack('<f', v) for v in values).hex()


def _filler(count: int, seed: int) -> list[float]:
    return [((seed * 7 + i * 13) % 29 - 14) * 0.25 for i in range(count)]


def extremes_case(address: str, case_id: str, kind: int, count: int, values: list[float],
                  seed: int = 1, rewrite: dict | None = None) -> dict:
    """REWRITE has the kind stub store into the object, so a body reading a field before the
    kind call reads the old value: 'count' a new count, 'values_from' a values pointer that many
    floats further on."""
    rewrite = rewrite or {}
    after = max(len(values), max(count, rewrite.get('count', 0), 0) * 3 + 2 + rewrite.get('values_from', 0), 1)
    floats = _filler(VALUES_BEFORE, seed) + values + _filler(after - len(values), seed + 1)
    kind_stub = {'address': KIND, 'argc': 2, 'argi': [0], 'argu32': [1], 'ret': hex(kind & 0xffffffff)}
    writes = []
    if 'count' in rewrite:
        writes.append({'arg': 0, 'offset': COUNT_OFFSET, 'bytes': struct.pack('<i', rewrite['count']).hex()})
    if 'values_from' in rewrite:
        writes.append({'arg': 0, 'offset': VALUES_OFFSET,
                       'pointer': f"values+{(VALUES_BEFORE + rewrite['values_from']) * 4:#x}"})
    if writes:
        kind_stub['writes'] = writes
    return {'schema': 1, 'address': address, 'id': case_id, 'returns': 'f32',
            'buffers': {'object': {'size': OBJECT_SIZE, 'bytes': bytes((seed * 5 + i) & 0xff for i in range(OBJECT_SIZE)).hex()},
                        'vtable': {'size': KIND_SLOT + 8},
                        'values': {'size': len(floats) * 4, 'bytes': _floats(floats)}},
            'memory': [{'addr': 'buf:object', 'pointer': 'vtable'},
                       {'addr': f'buf:object+{VALUES_OFFSET:#x}', 'pointer': f'values+{VALUES_BEFORE * 4:#x}'},
                       {'addr': f'buf:object+{COUNT_OFFSET:#x}', 'bytes': struct.pack('<i', count).hex()},
                       {'addr': f'buf:vtable+{KIND_SLOT:#x}', 'guest': KIND}],
            'imports': [], 'stubs': [kind_stub, {'address': KIND, 'argc': 2, 'ret': '0x0'}],
            'args': {'rdi': 'buf:object'}}


VALUE_SETS = {
    'rising': [-3.0, -1.5, 0.0, 2.25, 7.0, 9.5],
    'falling': [9.5, 7.0, 2.25, 0.0, -1.5, -3.0],
    'extreme_inside': [1.0, 4.0, -8.0, 12.0, 3.0, -2.0],
    'signed_zeros': [0.0, -0.0, 0.0, -0.0],
    'negative_zero_first': [-0.0, 0.0, -0.0, 0.0],
    'nan_first': [NAN, 3.0, -4.0, 8.0],
    'nan_inside': [2.0, NAN, -5.0, 6.0, NAN, 1.0],
    'infinities': [1.0, -INF, INF, -2.0],
    'equal': [5.5, 5.5, 5.5],
}


def extremes_cases(address: str, value: int | None) -> list[dict]:
    out = []
    for kind in (0, 1, 4, 5, 6, 7, 8, 9, -2, -1, 0x106, 0x80000006):
        out.append(extremes_case(address, f'kind_{kind & 0xffffffff:x}_count_6', kind, 6, VALUE_SETS['extreme_inside'], 2))
    for name, values in VALUE_SETS.items():
        for count in sorted({len(values), len(values) - 1, 2}):
            out.append(extremes_case(address, f'{name}_count_{count}', 0, count, values, 3))
    for count in (-3, -1, 0, 1, 2, 3, 17):
        values = _filler(max(count, 1), 4 + count)
        out.append(extremes_case(address, f'scan_count_{count}', 3, count, values, 4))
        for kind in (6, 7):
            out.append(extremes_case(address, f'stored_kind_{kind}_count_{count}', kind, count, values, 5))
    for kind in (3, 6):
        values = _filler(24, 6 + kind)
        out.append(extremes_case(address, f'kind_{kind}_count_changed_by_kind_call', kind, 2, values, 6,
                                 {'count': 5}))
        out.append(extremes_case(address, f'kind_{kind}_values_moved_by_kind_call', kind, 4, values, 7,
                                 {'values_from': 3}))
    return out


CASES = {LARGEST: extremes_cases, SMALLEST: extremes_cases}
MUTANTS = {
    LARGEST: ['bb_mutant_does_nothing', 'bb_mutant_largest_keeps_later_tie', 'bb_mutant_largest_fmax',
              'bb_mutant_largest_stored_minimum', 'bb_mutant_largest_kind_6_only', 'bb_mutant_largest_kind_argument_one',
              'bb_mutant_largest_scan_from_zero_count', 'bb_mutant_largest_stored_stride_2', 'bb_mutant_largest_misses_last',
              'bb_mutant_largest_reads_count_first', 'bb_mutant_largest_reads_values_first'],
    SMALLEST: ['bb_mutant_does_nothing', 'bb_mutant_smallest_keeps_later_tie', 'bb_mutant_smallest_fmin',
               'bb_mutant_smallest_stored_maximum', 'bb_mutant_smallest_kind_6_only', 'bb_mutant_smallest_kind_argument_one',
               'bb_mutant_smallest_scan_from_zero_count', 'bb_mutant_smallest_stored_stride_2', 'bb_mutant_smallest_misses_last',
               'bb_mutant_smallest_reads_count_first', 'bb_mutant_smallest_reads_values_first'],
}
