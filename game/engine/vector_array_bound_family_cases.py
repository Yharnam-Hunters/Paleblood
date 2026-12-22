#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Edge cases for returns_greatest_vector_of_array and returns_least_vector_of_array
(game/engine/vector_array_bound_families.cpp), loaded by game/engine/family_cases.py.

The object's kind slot (vtable +0x88) is stubbed, compared on its query and returning kinds 0, 5,
6, 7, 8, one with the upper bits set and one that is 6 only with its low bit cleared from above. Its
vectors hold, after the scanned ones, two distinct stored bounds; the scan meets
vectors above or below the current one in all lanes, in only some, equal in a lane, with NaN, signed
zeros and infinities, one lane holding a vector back (each lane in turn, and an unordered one), a
vector between the first and the current one, a first vector with a NaN lane, negative vectors, and counts 0, 1, 2 and 6.
"""
import math
import struct

KIND = '0x00400970'   # a stand-in for the kind slot, stubbed
KIND_SLOT = 0x88

NAN = float('nan')
INF = math.inf


def vec(*lanes: float) -> bytes:
    return struct.pack('<4f', *lanes)


def bound_case(address: str, case_id: str, kind: int, vectors: list[tuple], count: int | None = None) -> dict:
    """vectors: the scanned ones; two stored bounds follow at 3 * count and 3 * count + 1."""
    count = len(vectors) if count is None else count
    stored_at = 3 * max(count, 0)
    slots = max(len(vectors), stored_at + 2, 1)
    data = bytearray()
    for i in range(slots):
        if i < len(vectors):
            data += vec(*vectors[i])
        elif i == stored_at:
            data += vec(-11.5, -12.5, -13.5, -14.5)
        elif i == stored_at + 1:
            data += vec(21.25, 22.25, 23.25, 24.25)
        else:
            data += vec(100.0 + i, 200.0 + i, 300.0 + i, 400.0 + i)
    buffers = {'object': {'size': 0x20, 'bytes': bytes(range(0x20)).hex()},
               'vtable': {'size': KIND_SLOT + 8},
               'vectors': {'size': len(data), 'bytes': data.hex()}}
    memory = [{'addr': 'buf:object+0x0', 'pointer': 'vtable'},
              {'addr': f'buf:vtable+{KIND_SLOT:#x}', 'guest': KIND},
              {'addr': 'buf:object+0x10', 'pointer': 'vectors'},
              {'addr': 'buf:object+0x18', 'bytes': struct.pack('<i', count).hex()}]
    stubs = [{'address': KIND, 'argc': 2, 'argi': [0, 1], 'ret': hex(kind & 0xffffffff)}]
    return {'schema': 1, 'address': address, 'id': case_id, 'returns': 'v128', 'buffers': buffers,
            'memory': memory, 'imports': [], 'stubs': stubs, 'args': {'rdi': 'buf:object'}}


RISING = [(1, 2, 3, 4), (2, 3, 4, 5), (3, 4, 5, 6)]
FALLING = [(3, 4, 5, 6), (2, 3, 4, 5), (1, 2, 3, 4)]
MIXED = [(1, 1, 1, 1), (2, 0, 2, 2), (0, 2, 0, 0), (5, 5, 5, 5), (6, 6, 5, 6), (-1, -1, -1, -1)]
EQUAL_LANE = [(1, 1, 1, 1), (2, 1, 2, 2), (0, 1, 0, 0)]
SPECIAL = [(0.0, -0.0, 1, 1), (-0.0, 0.0, 2, 2), (NAN, 1, 1, 1), (INF, INF, INF, INF), (-INF, -INF, -INF, -INF),
           (2, 2, 2, NAN)]


def bound_cases(address: str, value: int | None) -> list[dict]:
    def case(cid, kind, vectors, count=None):
        return bound_case(address, cid, kind, vectors, count)
    return [case('stored_kind_6', 6, RISING), case('stored_kind_7', 7, MIXED), case('stored_count_0', 6, [], 0),
            case('stored_count_1', 7, [(9, 9, 9, 9)]),
            case('kind_0_rising', 0, RISING), case('kind_5_falling', 5, FALLING), case('kind_8_mixed', 8, MIXED),
            case('upper_bits_kind', 0x80000006, MIXED), case('kind_4', 4, EQUAL_LANE),
            case('minus_2', -2, RISING), case('equal_lane', 0, EQUAL_LANE), case('special_values', 1, SPECIAL),
            case('count_0_scan', 0, [(7, 8, 9, 10)], 0), case('count_1_scan', 0, [(7, 8, 9, 10), (99, 99, 99, 99)], 1),
            case('count_2_scan', 3, [(1, 1, 1, 1), (0.5, 0.5, 0.5, 0.5)]),
            case('negative_count_scan', 0, [(4, 3, 2, 1), (9, 9, 9, 9)], -3),
            case('one_lane_holds_back', 0, [(1, 1, 1, 1), (2, 2, 2, 0), (2, 2, 0, 2), (2, 0, 2, 2), (0, 2, 2, 2),
                                            (0, 0, 0, 2), (0, 0, 2, 0), (0, 2, 0, 0), (2, 0, 0, 0)]),
            case('one_lane_unordered', 0, [(1, 1, 1, 1), (2, 2, 2, NAN), (0, 0, 0, NAN)]),
            case('between_after_greater', 0, [(1, 1, 1, 1), (5, 5, 5, 5), (3, 3, 3, 3)]),
            case('between_after_less', 0, [(5, 5, 5, 5), (1, 1, 1, 1), (3, 3, 3, 3)]),
            case('first_unordered', 0, [(NAN, 1, 1, 1), (2, 2, 2, 2), (0, 0, 0, 0)]),
            case('negative_vectors', 0, [(-5, -5, -5, -5), (-1, -1, -1, -1), (-9, -9, -9, -9), (-3, -3, -3, -3)])]


GREATEST, LEAST = 'returns_greatest_vector_of_array', 'returns_least_vector_of_array'
CASES = {GREATEST: bound_cases, LEAST: bound_cases}
MUTANTS = {family: ['bb_mutant_does_nothing'] + [f'bb_mutant_{side}_vector_{fault}' for fault in
                                                  ('any_lane', 'or_equal', 'ignores_stored', 'other_stored',
                                                   'kind_6_only', 'skips_last', 'three_lanes',
                                                   'unordered_replaces', 'against_first')]
           for family, side in ((GREATEST, 'greatest'), (LEAST, 'least'))}
