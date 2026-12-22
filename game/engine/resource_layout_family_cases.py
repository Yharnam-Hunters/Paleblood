#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Edge cases for binds_resource_layout_to_stage (game/engine/binds_resource_layout_to_stage.cpp),
loaded by game/engine/family_cases.py.

The binder buffer holds every stage (callers pass 1 to 5), all of distinct bytes, so a store to the
wrong stage, slot or field shows. The layout has distinct index bytes and a resource table of 256
distinct words; the stage index comes with junk in the upper half of its register. Cases: the same
layout again (nothing changes), no layout (masks and dirty mask cleared, the resources and marked
bits left), full, empty and sparse masks in each group, a full third mask (past its 58 slots), marked slots below, at and past
64, and every stage.
"""
import struct

BINDER_HEADER = 0x18
STAGE_BYTES = 0x640
STAGE_COUNT = 6
LAYOUT_OFFSET = 0x20
LAYOUT_BYTES = 0xe0
LAYOUT_RESOURCES = 0xd8
FIRST_MARKED, SECOND_MARKED = 0xd3, 0xd4
INDEX_OFFSETS = (0x18, 0x58, 0x98)
GROUP_SLOTS = (64, 64, 58)
RESOURCE_COUNT = 256
STAGE_JUNK = 0x5a5a5a5a00000000


def distinct(seed: int, size: int) -> bytes:
    return bytes((seed * 37 + 11 * i + 5) & 0xff or 0x6d for i in range(size))


def binding_case(address: str, case_id: str, seed: int, stage: int, masks=(0, 0, 0), marked=(0, 0),
                 layout: bool = True, same: bool = False, bound: bool = True) -> dict:
    binder = bytearray(distinct(seed, BINDER_HEADER + STAGE_BYTES * STAGE_COUNT))
    stage_offset = BINDER_HEADER + STAGE_BYTES * stage
    buffers = {'binder': {'size': len(binder)},
               'resources': {'size': RESOURCE_COUNT * 8, 'bytes': distinct(seed + 2, RESOURCE_COUNT * 8).hex()},
               'other_layout': {'size': LAYOUT_BYTES}}
    memory = []
    if not bound:
        struct.pack_into('<Q', binder, stage_offset + LAYOUT_OFFSET, 0)
    buffers['binder']['bytes'] = binder.hex()
    if layout:
        data = bytearray(distinct(seed + 1, LAYOUT_BYTES))
        struct.pack_into('<3Q', data, 0, *masks)
        data[FIRST_MARKED], data[SECOND_MARKED] = marked
        buffers['layout'] = {'size': LAYOUT_BYTES, 'bytes': data.hex()}
        memory.append({'addr': f'buf:layout+{LAYOUT_RESOURCES:#x}', 'pointer': 'resources'})
    if bound:
        held = 'layout' if same else 'other_layout'
        memory.append({'addr': f'buf:binder+{stage_offset + LAYOUT_OFFSET:#x}', 'pointer': held})
    return {'schema': 1, 'address': address, 'id': case_id, 'returns': 'i8', 'buffers': buffers,
            'memory': memory, 'imports': [], 'stubs': [],
            'args': {'rdi': 'buf:binder', 'rsi': hex(STAGE_JUNK | stage),
                     'rdx': 'buf:layout' if layout else '0x0'}}


FULL = (1 << 64) - 1
LAST_FULL = (1 << GROUP_SLOTS[2]) - 1


def binding_cases(address: str, value: int | None) -> list[dict]:
    return [
        binding_case(address, 'same_layout', 1, 1, masks=(FULL, FULL, LAST_FULL), same=True),
        binding_case(address, 'cleared', 2, 2, layout=False),
        binding_case(address, 'cleared_when_unbound', 3, 3, layout=False, bound=False),
        binding_case(address, 'all_slots', 4, 4, masks=(FULL, FULL, LAST_FULL), marked=(0, 63)),
        binding_case(address, 'no_slots', 5, 5, masks=(0, 0, 0), marked=(64, 65)),
        binding_case(address, 'sparse', 6, 1, masks=(0x8000000000000001, 0x0123456789abcdef, 0x2aaaaaaaaaaaaaa),
                     marked=(5, 0xff)),
        binding_case(address, 'first_group_only', 7, 2, masks=(0xf0f0f0f0f0f0f0f0, 0, 0), marked=(63, 64)),
        binding_case(address, 'second_group_only', 8, 3, masks=(0, 0x00ff00ff00ff00ff, 0), marked=(0x80, 1)),
        binding_case(address, 'third_group_only', 9, 4, masks=(0, 0, 0x200000000000001), marked=(62, 0)),
        binding_case(address, 'from_unbound', 10, 5, masks=(1, 2, 4), marked=(1, 2), bound=False),
        # Bits 58 and 59 of the third mask land on the marked bits (then rewritten), 60 to 63 on the
        # next stage.
        binding_case(address, 'third_past_58', 12, 2, masks=(1, 2, FULL), marked=(3, 4)),
        binding_case(address, 'stage_zero', 11, 0, masks=(0x10, 0x20, 0x40), marked=(3, 4)),
    ]


FAMILY = 'binds_resource_layout_to_stage'
CASES = {FAMILY: binding_cases}
MUTANTS = {FAMILY: ['bb_mutant_does_nothing', 'bb_mutant_returns_zero',
                    'bb_mutant_bind_layout_skips_third_group', 'bb_mutant_bind_layout_second_from_first_indices',
                    'bb_mutant_bind_layout_marked_bit_below_63', 'bb_mutant_bind_layout_not_dirty',
                    'bb_mutant_bind_layout_keeps_layout_when_cleared', 'bb_mutant_bind_layout_clear_keeps_dirty',
                    'bb_mutant_bind_layout_rebinds_same', 'bb_mutant_bind_layout_skips_second_marked_bit',
                    'bb_mutant_bind_layout_third_stops_at_58', 'bb_mutant_bind_layout_marked_bits_first']}
