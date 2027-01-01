#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Edge cases for clears_0x28_then_tail_calls_0x027520e0, clears_0x20_then_tail_calls_0x02757b10
and clears_0x20_then_tail_calls_0x02757c60 (game/engine/clear_then_tail_call_families.cpp), loaded
by game/engine/family_cases.py.

The callee is a stub that records the whole object it is given, so the field must already be
clear when it is called, and nothing else may have changed. All three callees are stubbed in every
case (spares), so a body that calls the wrong one makes a recorded call the original does not.

passes_object_at_0x05962fd8_and_zero_to_0x01b74690: the global holds a pointer to a buffer (or
null); the callee stub records both arguments (the second as 32 bits, its upper half not compared)
and returns a value the function must hand back. The function's own argument registers are seeded
and must not reach the callee.
"""

CALLEES = ('0x027520e0', '0x02757b10', '0x02757c60')
OBJECT_SIZE = 0x40


def _object(seed: int) -> dict:
    return {'size': OBJECT_SIZE, 'bytes': bytes((seed * 29 + i * 7) & 0xff for i in range(OBJECT_SIZE)).hex()}


def clear_then_call_case(address: str, case_id: str, callee: str, seed: int, field_value: int | None) -> dict:
    memory = []
    if field_value is not None:
        memory.append({'addr': 'buf:object+0x20', 'bytes': field_value.to_bytes(16, 'little').hex()})
    stubs = [{'address': callee, 'argc': 1, 'argi': [0], 'ret': hex(seed << 32 | 0x77),
              'argmem': [{'arg': 0, 'offset': 0, 'size': OBJECT_SIZE}]}]
    stubs += [{'address': other, 'argc': 1, 'argi': [0],
               'argmem': [{'arg': 0, 'offset': 0, 'size': OBJECT_SIZE}]} for other in CALLEES]
    return {'schema': 1, 'address': address, 'id': case_id, 'returns': 'void',
            'buffers': {'object': _object(seed)}, 'memory': memory, 'imports': [], 'stubs': stubs,
            'args': {'rdi': 'buf:object', 'rsi': '0x1111111111111111'}}


def cases_for(callee: str):
    def cases(address: str, value: int | None) -> list[dict]:
        return [clear_then_call_case(address, 'pattern_3', callee, 3, None),
                clear_then_call_case(address, 'pattern_5', callee, 5, None),
                clear_then_call_case(address, 'fields_all_ones', callee, 7, (1 << 128) - 1),
                clear_then_call_case(address, 'fields_zero', callee, 9, 0)]
    return cases


GLOBAL_SLOT, GLOBAL_CALLEE = '0x05962fd8', '0x01b74690'


def global_pass_case(address: str, case_id: str, target: str | None, seed: int) -> dict:
    memory = [{'addr': GLOBAL_SLOT, **({'pointer': target} if target else {'bytes': '00' * 8})}]
    stubs = [{'address': GLOBAL_CALLEE, 'argc': 2, 'argi': [0], 'argu32': [1], 'ret': hex(seed << 40 | 0xabc)},
             {'address': GLOBAL_CALLEE, 'argc': 2, 'argi': [0], 'argu32': [1]}]
    return {'schema': 1, 'address': address, 'id': case_id, 'returns': 'i64',
            'buffers': {'object': _object(seed), 'other': _object(seed + 1)}, 'memory': memory, 'imports': [],
            'stubs': stubs, 'args': {'rdi': 'buf:other', 'rsi': f'0x{0x7700000000 | seed:x}', 'rax': '0x5aa5c33c0ff0e11e'}}


def global_pass_cases(address: str, value: int | None) -> list[dict]:
    return [global_pass_case(address, 'object', 'object', 3), global_pass_case(address, 'object_5', 'object', 5),
            global_pass_case(address, 'null', None, 7)]


FAMILIES = {'clears_0x28_then_tail_calls_0x027520e0': '0x027520e0',
            'clears_0x20_then_tail_calls_0x02757b10': '0x02757b10',
            'clears_0x20_then_tail_calls_0x02757c60': '0x02757c60'}
CASES = {family: cases_for(callee) for family, callee in FAMILIES.items()}
CASES['passes_object_at_0x05962fd8_and_zero_to_0x01b74690'] = global_pass_cases
MUTANTS = {
    'clears_0x28_then_tail_calls_0x027520e0': [
        'bb_mutant_does_nothing', 'bb_mutant_clear_0x28_after_calling_0x027520e0', 'bb_mutant_clear_0x20_then_call_0x027520e0',
        'bb_mutant_clear_0x28_then_call_0x02757b10', 'bb_mutant_clear_dword_0x28_then_call_0x027520e0'],
    'clears_0x20_then_tail_calls_0x02757b10': [
        'bb_mutant_does_nothing', 'bb_mutant_clear_0x20_after_calling_0x02757b10', 'bb_mutant_clear_0x28_then_call_0x02757b10',
        'bb_mutant_clear_0x20_then_call_0x02757c60', 'bb_mutant_clear_dword_0x20_then_call_0x02757b10'],
    'clears_0x20_then_tail_calls_0x02757c60': [
        'bb_mutant_does_nothing', 'bb_mutant_clear_0x20_after_calling_0x02757c60', 'bb_mutant_clear_0x28_then_call_0x02757c60',
        'bb_mutant_clear_0x20_then_call_0x02757b10', 'bb_mutant_clear_dword_0x20_then_call_0x02757c60'],
    'passes_object_at_0x05962fd8_and_zero_to_0x01b74690': [
        'bb_mutant_does_nothing', 'bb_mutant_returns_zero', 'bb_mutant_global_pass_first_argument',
        'bb_mutant_global_pass_second_argument', 'bb_mutant_global_pass_one', 'bb_mutant_global_pass_slot_address'],
}
