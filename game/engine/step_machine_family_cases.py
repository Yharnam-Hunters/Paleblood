#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Edge cases for the step machine families (game/engine/counts_step_of_8_step_machine.cpp):
counts_step_of_8_step_machine, counts_step_of_10_step_machine and
sets_counter_of_step_of_6_step_machine, loaded by game/engine/family_cases.py.

The dungeon gate's step counter cases (game/frame_timing/fixed_step_helpers_cases.py, count_case)
at each member's own address, with the step and counter where the member keeps them: the step
around the limit, far past it, the unsigned wraparound of the step after it, the counter's
wraparound, the default heap present or made on first use, its traits, and a format that leaves
the text inline, puts it on the heap or swaps the string's allocator. The setter is given a
value unlike the counter it replaces (and its extremes). A report that overwrites the counter shows
the counter is counted or stored before the report.
"""
import importlib.util
import os

_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'frame_timing', 'fixed_step_helpers_cases.py')
_spec = importlib.util.spec_from_file_location('fixed_step_helpers_cases', _path)
_gate = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_gate)

SET_VALUE = 0x13572468
REPORT_COUNTER = 0x0badf00d


def step_machine_cases(step_count: int, step_offset: int, setter: bool = False):
    last_quiet, first_reported = step_count - 2, step_count - 1
    steps = sorted({0, 1, step_count - 3, last_quiet, first_reported, step_count, step_count + 1, 100,
                    0x7fffffff, 0x80000000, 0xfffffffe, 0xffffffff})

    def cases(address: str, value: int | None) -> list[dict]:
        def case(cid: str, set_to: int = SET_VALUE, **kw) -> dict:
            made = _gate.count_case(cid, address=address, step_offset=step_offset, **kw)
            if setter:
                made['args']['rsi'] = f'{set_to:#x}'
            return made
        out = [case(f'step_{step:#x}', step=step) for step in steps]
        for counted in (0, 0x7fffffff, 0xffffffff):
            out.append(case(f'counted_{counted:#x}_quiet', step=last_quiet, counted=counted))
            out.append(case(f'counted_{counted:#x}_reported', step=first_reported, counted=counted))
        for bits in (0, 0x20, 0x21, 0xdf):
            out.append(case(f'heap_bits_{bits:#04x}', step=first_reported, bits=bits))
        for text in ('inline', 'heap', 'heap_large', 'other_allocator'):
            out.append(case(f'text_{text}', step=first_reported, text=text))
            out.append(case(f'text_{text}_heap_made', step=first_reported, text=text, heap='made'))
        out += [case('heap_made_quiet', step=0, heap='made'),
                case('step_0xfffffffe_other_allocator', step=0xfffffffe, text='other_allocator')]
        if setter:
            for set_to in (0, 0xffffffff, 7):
                out.append(case(f'set_{set_to:#x}_quiet', set_to=set_to, step=last_quiet))
                out.append(case(f'set_{set_to:#x}_reported', set_to=set_to, step=first_reported))
        for text in ('inline', 'heap'):
            # The report overwrites the counter: it must be counted or stored before the report, not after.
            made = case(f'{"set" if setter else "count"}_then_report_overwrites_{text}', step=first_reported, text=text)
            for stub in made['stubs']:
                if stub['address'] == _gate.WIDE_FORMAT:
                    stub['writes'].append({'addr': f'buf:machine+{step_offset + 4:#x}', 'bytes': _gate.d(REPORT_COUNTER)})
            out.append(made)
        return out
    return cases


CASES = {'counts_step_of_8_step_machine': step_machine_cases(8, 0x58),
         'counts_step_of_10_step_machine': step_machine_cases(10, 0x58),
         'sets_counter_of_step_of_6_step_machine': step_machine_cases(6, 0x50, setter=True)}
MUTANTS = {'counts_step_of_8_step_machine': [
               'bb_mutant_does_nothing', 'bb_mutant_step8_limit_9', 'bb_mutant_step8_signed_step',
               'bb_mutant_step8_counts_when_quiet', 'bb_mutant_step8_skips_heap_check', 'bb_mutant_step8_keeps_text',
               'bb_mutant_step8_frees_with_default_heap', 'bb_mutant_step8_counts_after_report'],
           'counts_step_of_10_step_machine': [
               'bb_mutant_does_nothing', 'bb_mutant_step8_limit_9', 'bb_mutant_step10_limit_11',
               'bb_mutant_step10_signed_step', 'bb_mutant_step10_counts_when_quiet', 'bb_mutant_step10_skips_heap_check',
               'bb_mutant_step10_counts_after_report'],
           'sets_counter_of_step_of_6_step_machine': [
               'bb_mutant_does_nothing', 'bb_mutant_step6_limit_7', 'bb_mutant_step6_limit_5', 'bb_mutant_step6_signed_step',
               'bb_mutant_step6_counts', 'bb_mutant_step6_sets_after_report', 'bb_mutant_step6_sets_16_bits',
               'bb_mutant_step6_skips_heap_check']}
