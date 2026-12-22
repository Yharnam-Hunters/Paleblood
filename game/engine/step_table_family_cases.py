#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Edge cases for the step machine runners runs_step_table_for_task and runs_step_table
(game/engine/step_table.h), loaded by game/engine/family_cases.py.

A case lays out a machine (state at +0xc, advanced flag at +0x18, step table pointer at +0x20) of
distinct bytes, a step table with entries for states -1 to 7 (the pointer is one entry in, so
state -1 reads a real entry) and, for virtual steps, a virtual table. Each step is a stub at its
own address that compares the adjusted machine, the task and the frame time, and writes the
machine's state and flag as the case scripts them. The calls are found by running the runner's
rules in Python (step_calls), so the stubs are scripted in the order the original makes them,
then one spare call per step that only a wrong runner reaches.
"""

import struct

FOR_TASK, PLAIN = 'runs_step_table_for_task', 'runs_step_table'
STATE, ADVANCED, STEPS = 0xc, 0x18, 0x20
MACHINE_SIZE = 0x40
TASK_SIZE, TASK_STATUS = 0x20, 0xc
STATUS_NO_STEP = 3
MAX_STEPS = 128
FIRST_STATE, LAST_STATE = -1, 7
ENTRY = 0x10
STEP_BASE = 0x00400400          # stand-ins for the steps, one per state, stubbed
VIRTUAL_STEP_BASE = 0x00400600  # stand-ins for the virtual steps' slots, stubbed
VIRTUAL_TABLE_SLOTS = 0x10
# Step kinds: the adjustment added to the machine, and whether the step is virtual. A virtual
# step's table pointer sits at the adjusted machine: +0 is the machine's own, +0x28 one past the
# step table pointer.
KINDS = {'direct': (0, False), 'virtual': (0, True), 'direct_adjusted': (0x30, False),
         'virtual_adjusted': (0x28, True)}
FRAME_TIMES = (0.016666668, 0.033333335, -1.5, 1e30, 2.5e-40)


def step_calls(family: str, state: int, advanced: int, steps: dict, script: list) -> tuple[list, bool]:
    """The states whose steps run, in order, and whether the run failed. SCRIPT gives each call's
    (state after, flag after), None for unchanged; calls past its end change nothing."""
    calls = []
    for count in range(MAX_STEPS):
        if family == PLAIN and state < 0:
            return calls, True
        if steps.get(state) is None:
            return calls, True
        calls.append(state)
        after_state, after_flag = script[len(calls) - 1] if len(calls) <= len(script) else (None, None)
        state = state if after_state is None else after_state
        advanced = advanced if after_flag is None else after_flag
        if state < 0:
            return calls, True
        if not advanced:
            return calls, False
        advanced = 0
    return calls, False


def distinct(seed: int, size: int) -> bytearray:
    return bytearray((seed * 29 + 7 * i + 1) & 0xff or 0x5c for i in range(size))


def step_address(state: int) -> str:
    return f'0x{STEP_BASE + ENTRY * (state - FIRST_STATE):08x}'


def virtual_step_address(state: int) -> str:
    return f'0x{VIRTUAL_STEP_BASE + ENTRY * (state - FIRST_STATE):08x}'


def step_case(address: str, family: str, case_id: str, seed: int, state: int, steps: dict,
              script: list, advanced: int = 0) -> dict:
    machine = distinct(seed, MACHINE_SIZE)
    machine[STATE:STATE + 4] = struct.pack('<i', state)
    machine[ADVANCED] = advanced
    table = distinct(seed + 1, ENTRY * (LAST_STATE - FIRST_STATE + 1))
    memory = [{'addr': f'buf:machine+0x{STEPS:x}', 'pointer': f'table+0x{ENTRY:x}'}]
    virtual_table = bytearray(8 * VIRTUAL_TABLE_SLOTS)
    for entry_state in range(FIRST_STATE, LAST_STATE + 1):
        at = ENTRY * (entry_state - FIRST_STATE)
        kind = steps.get(entry_state)
        if kind is None:
            table[at:at + ENTRY] = bytes(8) + struct.pack('<q', 0x40 + entry_state)
            continue
        adjustment, virtual = KINDS[kind]
        if virtual:
            slot = 8 * (entry_state - FIRST_STATE)
            table[at:at + ENTRY] = struct.pack('<Qq', slot + 1, adjustment)
            memory.append({'addr': f'buf:virtual_table+0x{slot:x}', 'guest': virtual_step_address(entry_state)})
            memory.append({'addr': f'buf:machine+0x{adjustment:x}', 'pointer': 'virtual_table'})
        else:
            table[at:at + 8] = bytes(8)
            table[at + 8:at + ENTRY] = struct.pack('<q', adjustment)
            memory.append({'addr': f'buf:table+0x{at:x}', 'guest': step_address(entry_state)})
    frame_time = FRAME_TIMES[seed % len(FRAME_TIMES)]
    case = {'schema': 1, 'address': address, 'id': case_id, 'returns': 'void' if family == FOR_TASK else 'i8',
            'buffers': {'machine': {'size': MACHINE_SIZE, 'bytes': machine.hex()},
                        'table': {'size': len(table), 'bytes': table.hex()},
                        'virtual_table': {'size': len(virtual_table), 'bytes': virtual_table.hex()},
                        'task': {'size': TASK_SIZE, 'bytes': distinct(seed + 2, TASK_SIZE).hex()}},
            'memory': memory, 'imports': [], 'stubs': [],
            'args': {'rdi': 'buf:machine', 'rsi': 'buf:task' if family == FOR_TASK else hex(0x7a5a5a5a00000000 | seed),
                     'rax': '0x5aa5c33c0ff0e11e',
                     'xmm0': struct.pack('<f', frame_time).hex() + 'a55a' * 6}}
    calls, _ = step_calls(family, state, advanced, steps, script)
    for n, called in enumerate(calls):
        after_state, after_flag = script[n] if n < len(script) else (None, None)
        writes = []
        if after_state is not None:
            writes.append({'addr': f'buf:machine+0x{STATE:x}', 'bytes': struct.pack('<i', after_state).hex()})
        if after_flag is not None:
            writes.append({'addr': f'buf:machine+0x{ADVANCED:x}', 'bytes': bytes([after_flag]).hex()})
        adjustment, virtual = KINDS[steps[called]]
        stub = {'address': virtual_step_address(called) if virtual else step_address(called),
                'argc': 2, 'argi': [0, 1], 'argf32': [0], 'ret': 0x11 * (n + 1)}
        if writes:
            stub['writes'] = writes
        case['stubs'].append(stub)
    # One spare call per step after the scripted ones, which the original never makes: it ends a
    # wrong runner's extra call cleanly (state 0 or the step's own, flag clear), so the cases show
    # the difference instead of an unscripted call.
    for entry_state, kind in sorted(steps.items()):
        _, virtual = KINDS[kind]
        case['stubs'].append({'address': virtual_step_address(entry_state) if virtual else step_address(entry_state),
                              'argc': 2, 'argi': [0, 1], 'argf32': [0], 'ret': 0x5e,
                              'writes': [{'addr': f'buf:machine+0x{STATE:x}',
                                          'bytes': struct.pack('<i', max(entry_state, 0)).hex()},
                                         {'addr': f'buf:machine+0x{ADVANCED:x}', 'bytes': '00'}]})
    return case


def runner_cases(family: str):
    def cases(address: str, value: int | None) -> list[dict]:
        out = [
            step_case(address, family, 'one_step', 1, 2, {2: 'direct'}, []),
            step_case(address, family, 'three_steps', 2, 0, {0: 'direct', 1: 'virtual', 2: 'direct_adjusted'},
                      [(1, 1), (2, 1), (None, 0)]),
            step_case(address, family, 'adjusted_virtual', 3, 4, {4: 'virtual_adjusted', 5: 'virtual'},
                      [(5, 1), (None, 0)]),
            step_case(address, family, 'no_step_first', 4, 3, {2: 'direct', 4: 'direct'}, []),
            step_case(address, family, 'no_step_later', 5, 0, {0: 'direct'}, [(1, 1)]),
            step_case(address, family, 'negative_after_step', 6, 1, {1: 'virtual', -1: 'direct'}, [(-1, 1)]),
            step_case(address, family, 'negative_flag_clear', 7, 6, {6: 'direct', -1: 'direct'}, [(-5, 0)]),
            step_case(address, family, 'stale_flag', 8, 0, {0: 'direct'}, [(None, None), (None, 0)], advanced=1),
            step_case(address, family, 'flag_high_bit', 9, 7, {7: 'direct_adjusted'}, [(None, 0x80), (None, 0)]),
            step_case(address, family, 'same_state_again', 10, 3, {3: 'virtual'}, [(None, 1), (None, 1), (None, 0)]),
            step_case(address, family, 'step_limit', 11, 0, {0: 'direct', 1: 'virtual'},
                      [(i % 2, 1) for i in range(1, MAX_STEPS + 3)]),
            step_case(address, family, 'step_limit_last_clear', 12, 2, {2: 'direct'},
                      [(None, 1)] * (MAX_STEPS - 1) + [(None, 0)]),
            # The table read at state -1 (the runner with a task reads it without checking).
            step_case(address, family, 'negative_state_first', 13, -1, {-1: 'direct', 0: 'direct'}, [(0, 1)]),
            step_case(address, family, 'negative_state_no_step', 14, -1, {0: 'direct'}, []),
        ]
        return out
    return cases


CASES = {FOR_TASK: runner_cases(FOR_TASK), PLAIN: runner_cases(PLAIN)}
MUTANTS = {
    FOR_TASK: ['bb_mutant_does_nothing', 'bb_mutant_step_table_runs_one_step',
               'bb_mutant_step_table_checks_state_first', 'bb_mutant_step_table_keeps_flag'],
    PLAIN: ['bb_mutant_returns_zero', 'bb_mutant_step_table_skips_state_check',
            'bb_mutant_step_table_limit_fails', 'bb_mutant_step_table_keeps_flag_plain'],
}
