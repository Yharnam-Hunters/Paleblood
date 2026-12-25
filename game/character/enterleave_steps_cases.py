#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Edge cases for the short CSEnterleaveDirectionStep steps (game/character/enterleave_steps.cpp),
for tools/verify.py run.

usage: enterleave_steps_cases.py OUT_DIR VARIANT
VARIANT: init | init_self | wait_self_prologue | wait_self_loading | init_self_epilogue |
         wait_self_epilogue | init_others | init_others_epilogue | wait_others_epilogue | finish

The step is an invented buffer filled with a pattern, so a field written by mistake shows. The
frame time is an invented buffer with the seconds at +0x8. The step's go to (0x01d6f1c0), its count
(0x01d6f360) and the call that keeps an object on the character (0x01d6ae80, its number compared
through the pointer) are scripted stubs compared in order with their arguments. The three settings
(0x05974ac8, 0x05974ad0, 0x05974ad8) hold invented values, each different.

init: the kind around its bounds, unsigned. The others: the flags at 0, 1 and 0x80 in every
combination, including the ones a step does not read. The waits: timers ending above, at and below
zero, at negative zero and at NaN (compared as bits), and each awaited object null, ended, in other
states, and ended with the next byte set. In the *_call_writes cases a stub writes the fields the
step also writes, so the order of the call and the stores shows.

Every case also scripts spare calls per callee, so a call that should not happen is recorded instead
of running the real function. Generated fixtures, not inputs recorded in a game run.
"""
import itertools
import json
import os
import struct
import sys

ADDRESSES = {'init': '0x01d6b050', 'init_self': '0x01d6b0b0', 'wait_self_prologue': '0x01d6b500',
             'wait_self_loading': '0x01d6b730', 'init_self_epilogue': '0x01d6b770',
             'wait_self_epilogue': '0x01d6b7c0', 'init_others': '0x01d6b830',
             'init_others_epilogue': '0x01d6be40', 'wait_others_epilogue': '0x01d6be90',
             'finish': '0x01d6c530'}

GO_TO, COUNT, FOLLOW = '0x01d6f1c0', '0x01d6f360', '0x01d6ae80'
FOLLOW_NUMBER, SELF_SECONDS, OTHERS_SECONDS = '0x05974ac8', '0x05974ad0', '0x05974ad8'

STEP_SIZE = 0x140
NEXT_STEP, RUN_NOW, KIND = 0x5c, 0x60, 0xd0
FLAG_FD, FLAG_FF, FLAG_100, FLAG_134, FLAG_135 = 0xfd, 0xff, 0x100, 0x134, 0x135
TIMER, AWAITED_118, AWAITED_120, FOLLOWING = 0x110, 0x118, 0x120, 0x128
SECONDS = 0x8
AWAITED_STATE = 0xc

FINISH_STEP = 16
ENDED = 3
FLAG_VALUES = (0, 1, 0x80)

# Float bit patterns that Python would not keep through a float.
NAN_A, NAN_B, SIGNALING_NAN = 0x7fc01234, 0xffc05678, 0x7f801111
SMALLEST, INFINITY = 0x00000001, 0x7f800000


def bits(value):
    """A float's bit pattern; an int already is one."""
    return value if isinstance(value, int) else struct.unpack('<I', struct.pack('<f', value))[0]


def word(value):
    return struct.pack('<I', value & 0xffffffff).hex()


def at(offset, data, buffer='step'):
    return {'addr': f'buf:{buffer}+{offset:#x}', 'bytes': data}


def seconds(value, buffer='step', offset=TIMER):
    return at(offset, word(bits(value)), buffer)


def flag(offset, value):
    return at(offset, f'{value:02x}')


def go_to(writes=None):
    return {'address': GO_TO, 'argc': 2, 'argi': [0], 'argu32': [1], 'writes': writes or []}


def count(writes=None):
    return {'address': COUNT, 'argc': 1, 'writes': writes or []}


def follow(writes=None):
    return {'address': FOLLOW, 'argc': 3, 'argmem': [{'arg': 2, 'size': 4}], 'writes': writes or []}


def case(variant, cid, stubs=(), fd=1, ff=0, f100=0, run_now=0, timer=4.0, frame=0.25, memory=()):
    """A step with these flags, timer and frame time; `stubs` are the calls whose stub writes
    something (the spare ones, which write nothing, follow them)."""
    c = {'schema': 1, 'address': ADDRESSES[variant], 'id': cid, 'returns': 'void',
         'buffers': {'step': {'size': STEP_SIZE, 'bytes': 'a7' * STEP_SIZE},
                     'frame': {'size': 0x10, 'bytes': '5c' * 0x10},
                     'following': {'size': 0x20, 'bytes': '6d' * 0x20}},
         'args': {'rdi': 'buf:step', 'rsi': 'buf:frame'},
         'memory': [flag(FLAG_FD, fd), flag(FLAG_FF, ff), flag(FLAG_100, f100), flag(RUN_NOW, run_now),
                    flag(FLAG_134, 0), flag(FLAG_135, 0),
                    seconds(timer), seconds(frame, 'frame', SECONDS),
                    at(AWAITED_118, '00' * 8), at(AWAITED_120, '00' * 8),
                    {'addr': f'buf:step+{FOLLOWING:#x}', 'pointer': 'following'},
                    {'addr': FOLLOW_NUMBER, 'bytes': word(0x31)},
                    {'addr': SELF_SECONDS, 'bytes': word(bits(1.75))},
                    {'addr': OTHERS_SECONDS, 'bytes': word(bits(2.5))},
                    *memory],
         'imports': [], 'stubs': list(stubs)}
    c['stubs'] += [go_to(), go_to(), count(), count(), follow(), follow()]
    return c


def flag_cases(variant, **fields):
    """Every combination of the three flags the steps look at."""
    return [case(variant, f'flags_fd_{fd:x}_ff_{ff:x}_100_{f100:x}', fd=fd, ff=ff, f100=f100, **fields)
            for fd, ff, f100 in itertools.product(FLAG_VALUES, repeat=3)]


# What a stub leaves in the fields a step writes: none of it is a value the steps store.
LEFT_BY_STUB = [flag(RUN_NOW, 0x55), seconds(9.0), flag(FLAG_134, 0x56), flag(FLAG_135, 0x57)]


def call_order_cases(variant, stopped, goes_on, **fields):
    """The stub of the step's last call writes the fields the step writes."""
    return [case(variant, 'go_to_call_writes', stubs=[go_to(LEFT_BY_STUB)], **{**fields, **stopped}),
            case(variant, 'count_call_writes', stubs=[count(LEFT_BY_STUB)], **{**fields, **goes_on})]


# ---- init ----------------------------------------------------------------------------------------

def init_cases():
    out = []
    for kind in (0, 1, 2, 3, 4, 5, 0x7fffffff, 0x80000000, 0xfffffffe, 0xffffffff):
        for run_now in (0, 1):
            out.append(case('init', f'kind_{kind:x}_run_now_{run_now}', run_now=run_now,
                            memory=[at(KIND, word(kind))]))
    # The flags are not looked at, whatever they are.
    out += [case('init', f'kind_{kind}_stopped', fd=0, ff=1, f100=1, memory=[at(KIND, word(kind))])
            for kind in range(4)]
    return out


# ---- the steps that only look at the flags -------------------------------------------------------

def init_c2h_cases(variant):
    return flag_cases(variant) + call_order_cases(variant, {'ff': 1}, {}) + [
        case(variant, 'fd_clear_call_writes', fd=0, stubs=[go_to(LEFT_BY_STUB)])]


def wait_self_loading_cases():
    return flag_cases('wait_self_loading') + call_order_cases('wait_self_loading', {'ff': 1}, {})


def init_epilogue_cases(variant):
    other = {'init_self_epilogue': SELF_SECONDS, 'init_others_epilogue': OTHERS_SECONDS}[variant]
    return flag_cases(variant) + call_order_cases(variant, {'ff': 1}, {}) + [
        case(variant, f'setting_{name}', memory=[{'addr': other, 'bytes': word(bits(value))}])
        for name, value in (('zero', 0.0), ('negative', -3.0), ('nan', NAN_A), ('signaling_nan', SIGNALING_NAN))]


# ---- the timed waits -----------------------------------------------------------------------------

TIMERS = [('stays_above', 1.0, 0.25), ('stays_smallest', SMALLEST, 0.0), ('ends_at_zero', 0.5, 0.5),
          ('ends_below_zero', 0.25, 0.5), ('ends_at_negative_zero', -0.0, 0.0), ('ends_no_frame_time', 0.0, 0.0),
          ('ends_already_below', -2.0, 0.25), ('stays_negative_frame_time', 0.0, -0.5),
          ('timer_nan', NAN_A, 0.25), ('frame_time_nan', 1.0, NAN_B), ('both_nan', NAN_A, NAN_B),
          ('both_nan_swapped', NAN_B, NAN_A), ('signaling_nan', SIGNALING_NAN, 0.25),
          ('infinite_both', INFINITY, INFINITY), ('infinite_timer', INFINITY, 0.25),
          ('infinite_frame_time', 1.0, INFINITY)]


def wait_self_prologue_cases():
    v = 'wait_self_prologue'
    out = flag_cases(v, timer=0.25, frame=0.25)
    out += [case(v, f'timer_{name}', timer=timer, frame=frame) for name, timer, frame in TIMERS]
    out += call_order_cases(v, {'ff': 1}, {'timer': 0.25})
    # The call comes before the timer is read, and nothing it changes stops the step any more.
    out += [case(v, 'follow_sets_timer_that_stays', timer=0.25, stubs=[follow([seconds(3.0)])]),
            case(v, 'follow_sets_timer_that_ends', timer=4.0, stubs=[follow([seconds(0.125)])]),
            case(v, 'follow_sets_frame_time_that_ends', stubs=[follow([seconds(8.0, 'frame', SECONDS)])]),
            case(v, 'follow_sets_frame_time_that_stays', timer=0.25,
                 stubs=[follow([seconds(0.125, 'frame', SECONDS)])]),
            case(v, 'follow_stops', timer=0.25, stubs=[follow([flag(FLAG_FF, 1), flag(FLAG_FD, 0)])]),
            case(v, 'follow_sets_run_now', stubs=[follow([flag(RUN_NOW, 0x55)])]),
            case(v, 'follow_number_high_bytes', memory=[{'addr': FOLLOW_NUMBER, 'bytes': word(0x89abcdef)}]),
            case(v, 'nothing_followed', memory=[at(FOLLOWING, '00' * 8)])]
    return out


# ---- the waits for objects -----------------------------------------------------------------------

# name: (state byte, the byte after it), or None for no object.
OBJECTS = {'none': None, 'ended': (ENDED, 0), 'ended_next_byte': (ENDED, 1), 'state_2': (2, 0), 'state_4': (4, 0),
           'state_0': (0, 0), 'state_83': (0x83, 0)}


def awaited(first, second):
    """The buffers and memory of the two awaited objects, by their name in OBJECTS."""
    buffers, memory = {}, []
    for name, offset, kind in (('awaited_118', AWAITED_118, first), ('awaited_120', AWAITED_120, second)):
        if OBJECTS[kind] is None:
            continue
        buffers[name] = {'size': 0x20, 'bytes': '4e' * 0x20}
        memory += [at(AWAITED_STATE, bytes(OBJECTS[kind]).hex() + '0000', name),
                   {'addr': f'buf:step+{offset:#x}', 'pointer': name}]
    return buffers, memory


def object_case(variant, cid, first, second, **fields):
    buffers, memory = awaited(first, second)
    c = case(variant, cid, memory=memory, **fields)
    c['buffers'].update(buffers)
    return c


def wait_self_epilogue_cases():
    v = 'wait_self_epilogue'
    out = [object_case(v, f'objects_{first}_{second}', first, second)
           for first, second in itertools.product(OBJECTS, repeat=2)]
    # The flag ends the wait at once, and the timer keeps its value.
    out += [object_case(v, f'flags_fd_{fd:x}_ff_{ff:x}', 'state_2', 'state_2', fd=fd, ff=ff)
            for fd, ff in itertools.product(FLAG_VALUES, repeat=2)]
    # The timer counts down but does not end the wait.
    out += [object_case(v, f'timer_{name}', 'state_2', 'none', timer=timer, frame=frame)
            for name, timer, frame in TIMERS]
    out += [case(v, 'go_to_call_writes', stubs=[go_to(LEFT_BY_STUB)]),
            case(v, 'stopped_go_to_call_writes', ff=1, stubs=[go_to(LEFT_BY_STUB)])]
    return out


def wait_others_epilogue_cases():
    v = 'wait_others_epilogue'
    # The object at +0x118 is not looked at: here it always plays.
    out = [object_case(v, f'object_{second}', 'state_2', second) for second in OBJECTS]
    out += [object_case(v, f'flags_fd_{fd:x}_ff_{ff:x}', 'state_2', 'state_2', fd=fd, ff=ff)
            for fd, ff in itertools.product(FLAG_VALUES, repeat=2)]
    out += [object_case(v, f'timer_{name}', 'state_2', 'state_2', timer=timer, frame=frame)
            for name, timer, frame in TIMERS]
    out += [case(v, 'go_to_call_writes', stubs=[go_to(LEFT_BY_STUB)]),
            case(v, 'stopped_go_to_call_writes', ff=1, stubs=[go_to(LEFT_BY_STUB)])]
    return out


# ---- finish --------------------------------------------------------------------------------------

def finish_cases():
    out = flag_cases('finish', memory=[at(NEXT_STEP, word(FINISH_STEP))])
    out += [case('finish', f'from_step_5_fd_{fd}', fd=fd, memory=[at(NEXT_STEP, word(5))]) for fd in (0, 1)]
    return out


GENERATORS = {'init': init_cases, 'init_self': lambda: init_c2h_cases('init_self'),
              'wait_self_prologue': wait_self_prologue_cases, 'wait_self_loading': wait_self_loading_cases,
              'init_self_epilogue': lambda: init_epilogue_cases('init_self_epilogue'),
              'wait_self_epilogue': wait_self_epilogue_cases,
              'init_others': lambda: init_c2h_cases('init_others'),
              'init_others_epilogue': lambda: init_epilogue_cases('init_others_epilogue'),
              'wait_others_epilogue': wait_others_epilogue_cases, 'finish': finish_cases}


def main():
    if len(sys.argv) != 3 or sys.argv[2] not in GENERATORS:
        print(__doc__, file=sys.stderr)
        return 2
    out = GENERATORS[sys.argv[2]]()
    ids = [c['id'] for c in out]
    assert len(ids) == len(set(ids)), 'duplicate case ids'
    os.makedirs(sys.argv[1], exist_ok=True)
    for c in out:
        with open(os.path.join(sys.argv[1], f"{c['id']}.json"), 'w') as f:
            json.dump(c, f, indent=1)
    print(f'{len(out)} cases written to {sys.argv[1]}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
