#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Edge cases for steps_clamped_value_by_input_flags (game/engine/value_stepper_family.cpp),
loaded by game/engine/family_cases.py.

The stepper calls nothing, so every case is memory only: the stepper's fields, the input's flags,
the value, the label and an eight-entry label table, each in its own buffer. The cases cover the
default flag (alone and with the others), neither or both direction flags, each direction inside
the range, onto and past its ends, overflowing 32 bits, a negative step, the fast flags' scales,
wrapping on or off (and wrap bytes other than 1) with and without the direction's wrap flag, at
the end and beside it, the index below, inside, at and past the range (and a negative maximum), and a value pointer aimed
at the stepper's own maximum or index, so a field read before the store and one read after it
differ.
"""

INPUT_FLAGS = 0x3c
VALUE, MINIMUM, MAXIMUM, STEP, DEFAULT, WRAPS = 0x50, 0x58, 0x5c, 0x60, 0x64, 0x68
LABEL, ENTRIES, INDEX = 0x70, 0x78, 0x80
STEPPER_SIZE = INDEX + 8
ENTRY_SIZE, ENTRY_LABEL, ENTRY_COUNT = 0x10, 0x8, 8

INCREASE, DECREASE, WRAP_UP, WRAP_DOWN = 0x4, 0x8, 0x40, 0x80
DEFAULT_FLAG, TENS, HUNDREDS, FAST = 0x100, 0x200, 0x400, 0x800
# Flags the stepper ignores, set around the ones a case means.
NOISE = 0xfffff033


def _fill(seed: int, size: int) -> str:
    return bytes((seed * 37 + i * 11) & 0xff for i in range(size)).hex()


def _word(value: int) -> str:
    return (value & 0xffffffff).to_bytes(4, 'little').hex()


def stepper_case(address: str, case_id: str, flags: int, value: int = 5, minimum: int = 0, maximum: int = 7,
                 step: int = 1, default: int = 3, wraps: int = 0, index: int = 2, value_at: str | None = None,
                 noise: bool = False) -> dict:
    """value_at: None (the value buffer), 'maximum' or 'index' (the stepper's own field)."""
    entries = ''.join(_fill(i + 40, ENTRY_LABEL) + _word(0x1000 + i * 0x11) + _fill(i + 60, 4) for i in range(ENTRY_COUNT))
    value_pointer = {None: 'value', 'maximum': f'stepper+{MAXIMUM:#x}', 'index': f'stepper+{INDEX:#x}'}[value_at]
    memory = [{'addr': f'buf:stepper+{VALUE:#x}', 'pointer': value_pointer},
              {'addr': f'buf:stepper+{MINIMUM:#x}', 'bytes': _word(minimum) + _word(maximum) + _word(step) + _word(default)},
              {'addr': f'buf:stepper+{WRAPS:#x}', 'bytes': f'{wraps:02x}'},
              {'addr': f'buf:stepper+{LABEL:#x}', 'pointer': 'label'},
              {'addr': f'buf:stepper+{ENTRIES:#x}', 'pointer': 'entries'},
              {'addr': f'buf:stepper+{INDEX:#x}', 'bytes': _word(index)},
              {'addr': f'buf:input+{INPUT_FLAGS:#x}', 'bytes': _word(flags | (NOISE if noise else 0))},
              {'addr': 'buf:value', 'bytes': _word(value)}]
    return {'schema': 1, 'address': address, 'id': case_id, 'returns': 'void',
            'buffers': {'stepper': {'size': STEPPER_SIZE, 'bytes': _fill(1, STEPPER_SIZE)},
                        'input': {'size': INPUT_FLAGS + 4, 'bytes': _fill(2, INPUT_FLAGS + 4)},
                        'value': {'size': 8, 'bytes': _fill(3, 8)}, 'label': {'size': 8, 'bytes': _fill(4, 8)},
                        'entries': {'size': ENTRY_SIZE * ENTRY_COUNT, 'bytes': entries}},
            'memory': memory, 'imports': [], 'stubs': [],
            'args': {'rdi': 'buf:stepper', 'rsi': 'buf:input'}}


def stepper_cases(address: str, value: int | None) -> list[dict]:
    c = lambda cid, flags, **kw: stepper_case(address, cid, flags, **kw)
    out = [c('nothing', 0), c('noise_only', 0, noise=True),
           c('default', DEFAULT_FLAG), c('default_with_increase', DEFAULT_FLAG | INCREASE | FAST | HUNDREDS),
           c('default_noise', DEFAULT_FLAG, noise=True),
           c('both_directions', INCREASE | DECREASE), c('both_directions_wrap', INCREASE | DECREASE | WRAP_UP, wraps=1, value=7)]
    for name, flag, wrap_flag in (('up', INCREASE, WRAP_UP), ('down', DECREASE, WRAP_DOWN)):
        far, near = (7, 6) if flag == INCREASE else (0, 1)
        out += [c(f'{name}_inside', flag), c(f'{name}_inside_noise', flag, noise=True),
                c(f'{name}_onto_end', flag, value=near), c(f'{name}_at_end', flag, value=far),
                c(f'{name}_past_end', flag, value=near, step=3), c(f'{name}_negative_step', flag, step=-1),
                c(f'{name}_zero_step', flag, step=0), c(f'{name}_outside_range', flag, value=20 if flag == INCREASE else -20),
                c(f'{name}_overflow', flag, value=0x7ffffff0 if flag == INCREASE else -0x7ffffff0, minimum=-0x80000000,
                  maximum=0x7fffffff, step=0x20),
                c(f'{name}_wrap_at_end', flag | wrap_flag, value=far, wraps=1),
                c(f'{name}_wrap_byte_2', flag | wrap_flag, value=far, wraps=2),
                c(f'{name}_wrap_byte_0x80', flag | wrap_flag, value=far, wraps=0x80),
                c(f'{name}_wrap_beside_end', flag | wrap_flag, value=near, step=3, wraps=1),
                c(f'{name}_wrap_off', flag | wrap_flag, value=far, wraps=0),
                c(f'{name}_wrap_without_flag', flag, value=far, wraps=1),
                c(f'{name}_wrap_other_flag', flag | (WRAP_DOWN if flag == INCREASE else WRAP_UP), value=far, wraps=1),
                c(f'{name}_wrap_negative_step', flag | wrap_flag, value=far, step=-2, wraps=1),
                # A negative step away from the end clamps: wrapping needs the value at the end.
                c(f'{name}_wrap_negative_step_beside_end', flag | wrap_flag, value=near, step=-1, wraps=1),
                c(f'{name}_wrap_noise', flag | wrap_flag, value=far, wraps=1, noise=True),
                # At the end with a zero step: inside the range, so it stays (an inclusive end test wraps).
                c(f'{name}_at_end_zero_step_wrap', flag | wrap_flag, value=far, step=0, wraps=1),
                # Past the end: clamped, not wrapped (wrapping needs the value exactly at the end).
                c(f'{name}_beyond_end_wrap', flag | wrap_flag, value=20 if flag == INCREASE else -20, wraps=1)]
        for scale_name, scale in (('fast', FAST), ('fast_tens', FAST | TENS), ('fast_hundreds', FAST | HUNDREDS),
                                  ('fast_both', FAST | TENS | HUNDREDS), ('tens_slow', TENS), ('hundreds_slow', HUNDREDS)):
            out.append(c(f'{name}_{scale_name}', flag | scale, value=50000 if flag == INCREASE else -50000,
                         minimum=-100000, maximum=100000, step=3))
        out.append(c(f'{name}_fast_both_overflow', flag | FAST | TENS | HUNDREDS, value=0, minimum=-0x80000000,
                     maximum=0x7fffffff, step=0x01000000))
        out.append(c(f'{name}_fast_both_clamps', flag | FAST | TENS | HUNDREDS, value=0, minimum=-100, maximum=100, step=1))
    for index in (-1, -0x80000000, 0, 6, 7, 8, 0x7fffffff):
        out.append(c(f'index_{index & 0xffffffff:#x}', INCREASE, index=index))
    # The index range starts at 0, not at the minimum.
    out += [c('index_below_minimum', INCREASE, minimum=3, value=4, index=1),
            c('index_below_minimum_down', DECREASE, minimum=3, value=5, index=2)]
    # A negative maximum: no index is in range (an unsigned comparison would take index 2).
    out += [c('negative_maximum_index_2', 0, value=-5, minimum=-10, maximum=-1, index=2),
            c('negative_maximum_index_0_up', INCREASE, value=-5, minimum=-10, maximum=-1, index=0)]
    out += [c('value_is_maximum_up', INCREASE, value_at='maximum', maximum=5, index=6),
            c('value_is_maximum_down', DECREASE, value_at='maximum', maximum=7, index=7),
            c('value_is_maximum_default', DEFAULT_FLAG, value_at='maximum', maximum=7, default=1, index=7),
            c('value_is_index_up', INCREASE, value_at='index', index=3),
            c('value_is_index_default', DEFAULT_FLAG, value_at='index', index=3, default=-1),
            c('value_is_index_down_wrap', DECREASE | WRAP_DOWN, value_at='index', index=0, wraps=1)]
    return out


CASES = {'steps_clamped_value_by_input_flags': stepper_cases}
MUTANTS = {'steps_clamped_value_by_input_flags': ['bb_mutant_does_nothing'] + [
    f'bb_mutant_value_stepper_{fault}' for fault in (
        'ignores_default', 'both_directions_increase', 'ignores_wrap', 'wraps_without_flag', 'wraps_without_wrapping',
        'unscaled', 'scales_slow', 'swaps_scales', 'unsigned_compare', 'ignores_negative_step', 'wraps_beside_end',
        'caches_maximum', 'unsigned_index', 'label_offset_0', 'default_from_minimum', 'inclusive_end',
        'wraps_past_end', 'index_from_minimum', 'wraps_on_negative_step')]}
