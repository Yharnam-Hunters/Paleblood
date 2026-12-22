#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Edge cases for copies_0x90_byte_record_at_0x38_under_lock_at_0x20
(game/engine/locked_record_copy_family.cpp), loaded by game/engine/family_cases.py.

The object's lock (+0x20) has stubbed lock (slot 0x18) and unlock (slot 0x28) methods. Both record
the object's record (+0x38, 0x90 bytes) they see, so a copy made before the lock or after the
unlock shows. The lock may change the source record or swap the lock's vtable (stub writes), so
a source read early or an unlock through the first vtable shows too.
"""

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


CASES = {'copies_0x90_byte_record_at_0x38_under_lock_at_0x20': locked_copy_cases}
MUTANTS = {'copies_0x90_byte_record_at_0x38_under_lock_at_0x20': [
    'bb_mutant_does_nothing', 'bb_mutant_locked_copy_before_lock', 'bb_mutant_locked_copy_after_unlock',
    'bb_mutant_locked_copy_never_unlocks', 'bb_mutant_locked_copy_unlocks_first_vtable',
    'bb_mutant_locked_copy_short', 'bb_mutant_locked_copy_lock_argument_zero',
    'bb_mutant_locked_copy_reads_source_early']}
