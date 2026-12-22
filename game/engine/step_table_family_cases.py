#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Edge cases for the step machine runners runs_step_table_for_task and runs_step_table
(game/engine/step_table.h), loaded by game/engine/family_cases.py.

A case lays out a machine (state at +0xc, advanced flag at +0x18, step table pointer at +0x20) of
distinct bytes, two step tables with entries for states -1 to 7 (the pointer is one entry in, so
state -1 reads a real entry; a step may point the machine at the second table) and two virtual
tables, the machine's own at +0 and another at +0x28 for steps adjusted to that object, whose
slots lead to different stubs. Each step is a stub at its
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
ENTRIES = LAST_STATE - FIRST_STATE + 1
ENTRY = 0x10
TABLES = ('table', 'second_table')   # a step may point the machine at the second one
STEP_BASE = 0x00400400               # stand-ins for the steps, stubbed
TABLE_STRIDE = 0x100                 # between the stand-ins of the two tables
# Virtual steps: the machine's own virtual table (at +0) and the one at +0x28, which an adjusted
# step's object starts with. Each has its own stand-ins, so a step that reads the wrong one calls
# a different stub.
VIRTUAL_TABLES = {0: ('virtual_table', 0x00400600), 0x28: ('adjusted_virtual_table', 0x00400800)}
# Step kinds: the adjustment added to the machine, and whether the step is virtual.
KINDS = {'direct': (0, False), 'virtual': (0, True), 'direct_adjusted': (0x30, False),
         'virtual_adjusted': (0x28, True)}
FRAME_TIMES = (0.016666668, 0.033333335, -1.5, 1e30, 2.5e-40)


def step_calls(family: str, state: int, advanced: int, tables: tuple, script: list) -> tuple[list, bool]:
    """The (table, state) pairs whose steps run, in order, and whether the run failed. SCRIPT
    gives each call's (state after, flag after[, table after]), None for unchanged; calls past
    its end change nothing. TABLES holds each table's {state: kind}."""
    calls, table = [], 0
    for count in range(MAX_STEPS):
        if family == PLAIN and state < 0:
            return calls, True
        if tables[table].get(state) is None:
            return calls, True
        calls.append((table, state))
        step = script[len(calls) - 1] if len(calls) <= len(script) else (None, None)
        state = state if step[0] is None else step[0]
        advanced = advanced if step[1] is None else step[1]
        table = step[2] if len(step) > 2 else table
        if state < 0:
            return calls, True
        if not advanced:
            return calls, False
        advanced = 0
    return calls, False


def distinct(seed: int, size: int) -> bytearray:
    return bytearray((seed * 29 + 7 * i + 1) & 0xff or 0x5c for i in range(size))


def slot_index(table: int, state: int) -> int:
    return ENTRIES * table + state - FIRST_STATE


def step_address(table: int, state: int, kind: str, virtual_table_at: int | None = None) -> str:
    """The stub a step calls: its direct stand-in, or the slot of the virtual table at
    VIRTUAL_TABLE_AT (default: the one its own adjustment reaches)."""
    adjustment, virtual = KINDS[kind]
    if not virtual:
        return f'0x{STEP_BASE + TABLE_STRIDE * table + ENTRY * (state - FIRST_STATE):08x}'
    at = adjustment if virtual_table_at is None else virtual_table_at
    return f'0x{VIRTUAL_TABLES[at][1] + ENTRY * slot_index(table, state):08x}'


def stub(address: str, ret: int, writes: list | None = None) -> dict:
    entry = {'address': address, 'argc': 2, 'argi': [0, 1], 'argf32': [0], 'ret': ret}
    if writes:
        entry['writes'] = writes
    return entry


def step_case(address: str, family: str, case_id: str, seed: int, state: int, steps: dict,
              script: list, advanced: int = 0, second_steps: dict | None = None) -> dict:
    tables = (steps, second_steps or {})
    machine = distinct(seed, MACHINE_SIZE)
    machine[STATE:STATE + 4] = struct.pack('<i', state)
    machine[ADVANCED] = advanced
    buffers = {'machine': {'size': MACHINE_SIZE, 'bytes': machine.hex()},
               'task': {'size': TASK_SIZE, 'bytes': distinct(seed + 2, TASK_SIZE).hex()}}
    memory = [{'addr': f'buf:machine+0x{STEPS:x}', 'pointer': f'table+0x{ENTRY:x}'}]
    for at, (name, _) in VIRTUAL_TABLES.items():
        buffers[name] = {'size': 8 * ENTRIES * len(TABLES)}
        memory.append({'addr': f'buf:machine+0x{at:x}', 'pointer': name})
    spares = []
    for table, (name, table_steps) in enumerate(zip(TABLES, tables)):
        entries = distinct(seed + 1 + table, ENTRY * ENTRIES)
        for entry_state in range(FIRST_STATE, LAST_STATE + 1):
            at = ENTRY * (entry_state - FIRST_STATE)
            kind = table_steps.get(entry_state)
            if kind is None:
                entries[at:at + ENTRY] = bytes(8) + struct.pack('<q', 0x40 + entry_state)
                continue
            adjustment, virtual = KINDS[kind]
            if virtual:
                slot = 8 * slot_index(table, entry_state)
                entries[at:at + ENTRY] = struct.pack('<Qq', slot + 1, adjustment)
                for table_at, (virtual_name, _) in VIRTUAL_TABLES.items():
                    target = step_address(table, entry_state, kind, table_at)
                    memory.append({'addr': f'buf:{virtual_name}+0x{slot:x}', 'guest': target})
                    spares.append((target, entry_state))
            else:
                entries[at:at + 8] = bytes(8)
                entries[at + 8:at + ENTRY] = struct.pack('<q', adjustment)
                target = step_address(table, entry_state, kind)
                memory.append({'addr': f'buf:{name}+0x{at:x}', 'guest': target})
                spares.append((target, entry_state))
        buffers[name] = {'size': len(entries), 'bytes': entries.hex()}
    frame_time = FRAME_TIMES[seed % len(FRAME_TIMES)]
    case = {'schema': 1, 'address': address, 'id': case_id, 'returns': 'void' if family == FOR_TASK else 'i8',
            'buffers': buffers, 'memory': memory, 'imports': [], 'stubs': [],
            'args': {'rdi': 'buf:machine', 'rsi': 'buf:task' if family == FOR_TASK else hex(0x7a5a5a5a00000000 | seed),
                     'rax': '0x5aa5c33c0ff0e11e',
                     'xmm0': struct.pack('<f', frame_time).hex() + 'a55a' * 6}}
    calls, _ = step_calls(family, state, advanced, tables, script)
    for n, (table, called) in enumerate(calls):
        step = script[n] if n < len(script) else (None, None)
        writes = []
        if step[0] is not None:
            writes.append({'addr': f'buf:machine+0x{STATE:x}', 'bytes': struct.pack('<i', step[0]).hex()})
        if step[1] is not None:
            writes.append({'addr': f'buf:machine+0x{ADVANCED:x}', 'bytes': bytes([step[1]]).hex()})
        if len(step) > 2:
            writes.append({'addr': f'buf:machine+0x{STEPS:x}', 'pointer': f'{TABLES[step[2]]}+0x{ENTRY:x}'})
        case['stubs'].append(stub(step_address(table, called, tables[table][called]), 0x11 * (n + 1), writes))
    # One spare call per stand-in after the scripted ones, which the original never makes: it ends
    # a wrong runner's extra or misdirected call cleanly (state 0 or the step's own, flag clear),
    # so the cases show the difference instead of an unscripted call.
    for target, entry_state in spares:
        case['stubs'].append(stub(target, 0x5e, [
            {'addr': f'buf:machine+0x{STATE:x}', 'bytes': struct.pack('<i', max(entry_state, 0)).hex()},
            {'addr': f'buf:machine+0x{ADVANCED:x}', 'bytes': '00'}]))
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
            # A step points the machine at a second table: the next step comes from it.
            step_case(address, family, 'step_switches_table', 15, 1, {1: 'direct', 2: 'virtual'}, [(2, 1, 1), (None, 0)],
                      second_steps={2: 'direct_adjusted'}),
            step_case(address, family, 'switch_to_virtual_table', 16, 0, {0: 'virtual_adjusted', 3: 'direct'},
                      [(3, 1, 1), (4, 1), (None, 0)], second_steps={3: 'virtual', 4: 'virtual_adjusted'}),
            step_case(address, family, 'switch_to_missing_step', 17, 5, {5: 'direct', 6: 'direct'}, [(6, 1, 1)],
                      second_steps={5: 'direct'}),
        ]
        return out
    return cases


CASES = {FOR_TASK: runner_cases(FOR_TASK), PLAIN: runner_cases(PLAIN)}
MUTANTS = {
    FOR_TASK: ['bb_mutant_does_nothing', 'bb_mutant_step_table_runs_one_step',
               'bb_mutant_step_table_checks_state_first', 'bb_mutant_step_table_keeps_flag',
               'bb_mutant_step_table_unadjusted_virtual_table', 'bb_mutant_step_table_reads_table_once'],
    PLAIN: ['bb_mutant_returns_zero', 'bb_mutant_step_table_skips_state_check',
            'bb_mutant_step_table_limit_fails', 'bb_mutant_step_table_keeps_flag_plain',
            'bb_mutant_step_table_plain_unadjusted_virtual_table', 'bb_mutant_step_table_plain_reads_table_once'],
}
