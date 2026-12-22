#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Edge cases for counts_step_of_8_step_machine (game/engine/counts_step_of_8_step_machine.cpp),
loaded by game/engine/family_cases.py.

The dungeon gate's step counter cases (game/frame_timing/fixed_step_helpers_cases.py, count_case)
at each member's own address, with the step and counter at +0x58: the step around the limit (6, 7,
8), far past it, the unsigned wraparound of the step after it, the counter's wraparound, the
default heap present or made on first use, its traits, and a format that leaves the text inline,
puts it on the heap or swaps the string's allocator.
"""
import importlib.util
import os

_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'frame_timing', 'fixed_step_helpers_cases.py')
_spec = importlib.util.spec_from_file_location('fixed_step_helpers_cases', _path)
_gate = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_gate)

STEP_OFFSET = 0x58
STEPS = (0, 1, 5, 6, 7, 8, 9, 100, 0x7fffffff, 0x80000000, 0xfffffffe, 0xffffffff)
LAST_QUIET, FIRST_REPORTED = 6, 7


def step_machine_cases(address: str, value: int | None) -> list[dict]:
    def case(cid: str, **kw) -> dict:
        return _gate.count_case(cid, address=address, step_offset=STEP_OFFSET, **kw)
    out = [case(f'step_{step:#x}', step=step) for step in STEPS]
    for counted in (0, 0x7fffffff, 0xffffffff):
        out.append(case(f'counted_{counted:#x}_quiet', step=LAST_QUIET, counted=counted))
        out.append(case(f'counted_{counted:#x}_reported', step=FIRST_REPORTED, counted=counted))
    for bits in (0, 0x20, 0x21, 0xdf):
        out.append(case(f'heap_bits_{bits:#04x}', step=FIRST_REPORTED, bits=bits))
    for text in ('inline', 'heap', 'heap_large', 'other_allocator'):
        out.append(case(f'text_{text}', step=FIRST_REPORTED, text=text))
        out.append(case(f'text_{text}_heap_made', step=FIRST_REPORTED, text=text, heap='made'))
    out += [case('heap_made_quiet', step=0, heap='made'), case('step_0xfffffffe_other_allocator', step=0xfffffffe,
                                                                text='other_allocator')]
    return out


FAMILY = 'counts_step_of_8_step_machine'
CASES = {FAMILY: step_machine_cases}
MUTANTS = {FAMILY: ['bb_mutant_does_nothing', 'bb_mutant_step8_limit_9', 'bb_mutant_step8_signed_step',
                    'bb_mutant_step8_counts_when_quiet', 'bb_mutant_step8_skips_heap_check',
                    'bb_mutant_step8_keeps_text', 'bb_mutant_step8_frees_with_default_heap']}
