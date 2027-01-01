#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Edge cases for ten ObjRes steps (game/loading/obj_res_steps.cpp), for tools/verify.py run.

usage: obj_res_steps_cases.py OUT_DIR common_init|common_wait|common_ready|common_release|ins_init|
                                      ins_wait|ins_ready|ins_release|model_ready|model_release

The step and the shared resource are invented buffers filled with a pattern, so a field written by
mistake shows. The step's count (0x019adf10), the start (0x019a8ef0) and the release (0x019a8d20) of
its own resources, the step's slots +0x28 (go to) and +0x38 (run again), the shared resource's slot
+0x58 (its current step) and its part's slot +0x28 are scripted stubs compared in order with their
arguments. Every case scripts all of them, with a spare call each, so a call that should not happen
is recorded instead of running the real function.

A stub may change what the step reads or writes after it: the flag byte, the shared resource's user
count, or the step's vtable. The second vtable has slots of its own, so a slot taken from the vtable
as it was before a call shows. A flag byte starts at 0x00 and at 0xff, so both setting and clearing
a bit show.

Generated fixtures, not inputs recorded in a game run.
"""
import json
import os
import struct
import sys

ADDRESSES = {'common_init': '0x019aa5c0', 'common_wait': '0x019aa620', 'common_ready': '0x019aa670',
             'common_release': '0x019aa6c0', 'ins_init': '0x019aa720', 'ins_wait': '0x019aa770',
             'ins_ready': '0x019aa810', 'ins_release': '0x019aa860', 'model_ready': '0x019aa8c0',
             'model_release': '0x019aa900'}

COUNT, START, RELEASE = '0x019adf10', '0x019a8ef0', '0x019a8d20'
# Invented slot targets: the step's two, those of its second vtable, the shared resource's two.
GO_TO, RUN_AGAIN = '0x00500100', '0x00500120'
GO_TO_2, RUN_AGAIN_2 = '0x00500140', '0x00500160'
SHARED_STEP, PART_CALL = '0x00500180', '0x005001a0'

STEP_SIZE, LEVEL, FLAGS, SHARED, SOURCE, FILES, ALL_LOADED = 0x178, 0x140, 0x148, 0x150, 0x158, 0x168, 0x170
SHARED_SIZE, PART, USERS, SHARED_FILE = 0x118, 0xc8, 0x108, 0x110
FILE_SIZE, FILE_STATE, LOADED = 0x80, 0x78, 4
INT_MIN, INT_MAX = -0x80000000, 0x7fffffff
LEVELS = (INT_MIN, -1, 0, 1, 2, 3, 4, INT_MAX)


def q(v):
    return struct.pack('<Q', v & 0xffffffffffffffff).hex()


def d(v):
    return struct.pack('<I', v & 0xffffffff).hex()


def named(prefix, v):
    return f'{prefix}_{v}'.replace('-', 'minus_')


def flags(value):
    return {'addr': f'buf:step+{FLAGS:#x}', 'bytes': f'{value:02x}'}


def users(value):
    return {'addr': f'buf:shared+{USERS:#x}', 'bytes': d(value)}


SWITCH = {'addr': 'buf:step', 'pointer': 'vtable_2'}


def case(variant, cid, level=3, flag=0x00, user_count=5, shared=True, shared_step=8, count=(), go_to=(),
         part=(), start=(), release=()):
    """count, go_to, part, start, release: what that stub's first call writes."""
    c = {'schema': 1, 'address': ADDRESSES[variant], 'id': cid, 'returns': 'void',
         'buffers': {'step': {'size': STEP_SIZE, 'bytes': 'a7' * STEP_SIZE},
                     'vtable': {'size': 0x60, 'bytes': 'e1' * 0x60},
                     'vtable_2': {'size': 0x60, 'bytes': 'e2' * 0x60},
                     'shared': {'size': SHARED_SIZE, 'bytes': 'b3' * SHARED_SIZE},
                     'shared_vtable': {'size': 0x60, 'bytes': 'e3' * 0x60},
                     'part_vtable': {'size': 0x60, 'bytes': 'e4' * 0x60},
                     'shared_file': {'size': FILE_SIZE, 'bytes': '5d' * FILE_SIZE}},
         'args': {'rdi': 'buf:step'}, 'imports': []}
    c['memory'] = [{'addr': 'buf:step', 'pointer': 'vtable'},
                   {'addr': 'buf:vtable+0x28', 'guest': GO_TO},
                   {'addr': 'buf:vtable+0x38', 'guest': RUN_AGAIN},
                   {'addr': 'buf:vtable_2+0x28', 'guest': GO_TO_2},
                   {'addr': 'buf:vtable_2+0x38', 'guest': RUN_AGAIN_2},
                   {'addr': 'buf:shared', 'pointer': 'shared_vtable'},
                   {'addr': 'buf:shared_vtable+0x58', 'guest': SHARED_STEP},
                   {'addr': f'buf:shared+{PART:#x}', 'pointer': 'part_vtable'},
                   {'addr': 'buf:part_vtable+0x28', 'guest': PART_CALL},
                   {'addr': f'buf:shared+{SHARED_FILE:#x}', 'pointer': 'shared_file'},
                   {'addr': f'buf:step+{LEVEL:#x}', 'bytes': d(level)},
                   {'addr': f'buf:step+{SHARED:#x}', 'pointer': 'shared'} if shared else
                   {'addr': f'buf:step+{SHARED:#x}', 'bytes': q(0)},
                   users(user_count), flags(flag)]
    calls = ((COUNT, {'argc': 1}, count), (GO_TO, {'argc': 2, 'argi': [0], 'argu32': [1]}, go_to),
             (RUN_AGAIN, {'argc': 1}, ()), (GO_TO_2, {'argc': 2, 'argi': [0], 'argu32': [1]}, ()),
             (RUN_AGAIN_2, {'argc': 1}, ()), (SHARED_STEP, {'argc': 1, 'ret': shared_step}, ()),
             (PART_CALL, {'argc': 2, 'argi': [0], 'argu32': [1]}, part), (START, {'argc': 3}, start),
             (RELEASE, {'argc': 1}, release))
    c['stubs'] = [{'address': address, **shape, 'writes': list(writes) if first else []}
                  for address, shape, writes in calls for first in (True, False)]
    return c


# ---- the shared resource -------------------------------------------------------------------------

def common_init_cases():
    v = 'common_init'
    out = [case(v, named('users', n), user_count=n, flag=f)
           for n, f in ((0, 0x00), (1, 0x00), (2, 0xf7), (-1, 0x00), (-2, 0xff), (INT_MAX, 0x00), (INT_MIN, 0xf7))]
    return out + [
        case(v, 'first_user_other_flags', user_count=0, flag=0xf7),
        # The part's call rewrites the flag byte: the user bit is added to what it left.
        case(v, 'part_sets_flags', user_count=0, flag=0xff, part=[flags(0x30)]),
        # The count was stored before the part's call, which then changes it.
        case(v, 'part_sets_users', user_count=0, part=[users(0x40)]),
        case(v, 'part_switches_vtable', user_count=0, part=[SWITCH]),
        # The step's count rewrites the flag byte: the user bit was set before it.
        case(v, 'count_sets_flags', count=[flags(0x30)]),
        case(v, 'count_switches_vtable', count=[SWITCH])]


def common_wait_cases():
    v = 'common_wait'
    out = [case(v, named('level', n) + f'_shared_step_{s}', level=n, shared_step=s)
           for n in LEVELS for s in (7, 8)]
    out += [case(v, named('shared_step', s), level=1, shared_step=s) for s in (0, 9, 0x88, INT_MAX)]
    return out + [
        case(v, 'shared_step_minus_1', level=1, shared_step=0xffffffff),
        # Only the low 32 bits are the answer.
        case(v, 'shared_step_8_high_bits', level=1, shared_step=0x7700000008),
        case(v, 'level_0_no_shared', level=0, shared=False),
        case(v, 'level_minus_1_no_shared', level=-1, shared=False),
        case(v, 'count_switches_vtable', level=1, count=[SWITCH]),
        case(v, 'level_0_count_switches_vtable', level=0, count=[SWITCH])]


def common_release_cases():
    v = 'common_release'
    out = [case(v, named('users', n), user_count=n, flag=f)
           for n, f in ((1, 0xff), (0, 0xff), (2, 0x00), (-1, 0x09), (3, 0x08), (INT_MIN, 0x01), (INT_MAX, 0xf6))]
    return out + [
        case(v, 'last_user_no_flags', user_count=1),
        # The part's call rewrites the flag byte: the ready bit was cleared before it (and stays as
        # the call left it), the user bit is cleared after.
        case(v, 'part_sets_flags', user_count=1, flag=0x00, part=[flags(0xff)]),
        case(v, 'part_sets_users', user_count=1, part=[users(0x40)]),
        case(v, 'part_switches_vtable', user_count=1, part=[SWITCH]),
        case(v, 'go_to_sets_flags', flag=0x00, go_to=[flags(0xff)]),
        case(v, 'go_to_switches_vtable', go_to=[SWITCH])]


# ---- the three ready steps -----------------------------------------------------------------------

def ready_cases(variant):
    out = [case(variant, named('level', n) + f'_flags_{f:02x}', level=n, flag=f) for n in LEVELS for f in (0x00, 0xf8)]
    # The bit is set before the count or the jump, which then rewrite the byte.
    out += [case(variant, 'count_sets_flags', level=0, count=[flags(0x30)]),
            case(variant, 'count_switches_vtable', level=0, count=[SWITCH])]
    if variant != 'model_ready':   # the last stage never jumps
        out += [case(variant, 'go_to_sets_flags', level=3, go_to=[flags(0x30)]),
                case(variant, 'go_to_switches_vtable', level=3, go_to=[SWITCH])]
    return out


# ---- the object's own resources ------------------------------------------------------------------

def ins_init_cases():
    v = 'ins_init'
    no_file = case(v, 'no_file')
    no_file['memory'].append({'addr': f'buf:shared+{SHARED_FILE:#x}', 'bytes': q(0)})
    return [case(v, 'file'), no_file,
            case(v, 'level_0', level=0),
            case(v, 'start_switches_vtable', start=[SWITCH]),
            case(v, 'count_switches_vtable', count=[SWITCH])]


def ins_wait_case(cid, states, level=2, source=True, all_loaded=0, files=True, listed=None, **more):
    """states: the state byte of each entry's file (None: no file). A last entry with a file that is
    not loaded always follows the counted ones, and every entry's second pointer leads to one too.
    listed: the count the list says, when it is not their number."""
    c = case('ins_wait', cid, level=level, **more)
    b, m = c['buffers'], c['memory']
    m += [{'addr': f'buf:step+{SOURCE:#x}', 'pointer': 'shared_file'} if source else
          {'addr': f'buf:step+{SOURCE:#x}', 'bytes': q(0)},
          {'addr': f'buf:step+{FILES:#x}', 'pointer': 'files'} if files else
          {'addr': f'buf:step+{FILES:#x}', 'bytes': q(0)},
          {'addr': f'buf:step+{ALL_LOADED:#x}', 'bytes': f'{all_loaded:02x}'}]
    entries = [*states, 0]
    b['files'] = {'size': 8 + 0x10 * len(entries), 'bytes': '6b' * (8 + 0x10 * len(entries))}
    b['other'] = {'size': FILE_SIZE, 'bytes': '5e' * FILE_SIZE}
    m.append({'addr': 'buf:files', 'bytes': d(len(states) if listed is None else listed)})
    for i, state in enumerate(entries):
        at = 8 + 0x10 * i
        m.append({'addr': f'buf:files+{at + 8:#x}', 'pointer': 'other'})
        if state is None:
            m.append({'addr': f'buf:files+{at:#x}', 'bytes': q(0)})
            continue
        b[f'file{i}'] = {'size': FILE_SIZE, 'bytes': '5f' * FILE_SIZE}
        m += [{'addr': f'buf:files+{at:#x}', 'pointer': f'file{i}'},
              {'addr': f'buf:file{i}+{FILE_STATE:#x}', 'bytes': f'{state:02x}'}]
    return c


def ins_wait_cases():
    ok = LOADED
    out = [ins_wait_case(named('level', n) + '_not_loaded', (0,), level=n) for n in LEVELS]
    out += [ins_wait_case(named('level', n) + '_loaded', (ok,), level=n) for n in (1, 2, 3)]
    out += [ins_wait_case(f'state_{s:02x}', (s,)) for s in (0, 3, 5, 0x84, 0xff)]
    out += [ins_wait_case(f'already_loaded_{b:02x}', (0,), all_loaded=b) for b in (1, 2, 0x80, 0xff)]
    out += [ins_wait_case(f'{n}_loaded', (ok,) * n) for n in (2, 3, 4)]
    return out + [
        ins_wait_case('not_started', (0,), source=False),
        ins_wait_case('not_started_no_list', (0,), source=False, files=False),
        ins_wait_case('no_list', (0,), files=False),
        ins_wait_case('no_list_already_loaded', (0,), files=False, all_loaded=1),
        ins_wait_case('empty_list', ()),
        ins_wait_case('first_not_loaded', (3, ok, ok)),
        ins_wait_case('middle_not_loaded', (ok, 3, ok)),
        ins_wait_case('last_not_loaded', (ok, ok, 3)),
        ins_wait_case('fourth_not_loaded', (ok, ok, ok, 0)),
        ins_wait_case('only_no_file', (None,)),
        ins_wait_case('no_file_then_loaded', (None, ok)),
        ins_wait_case('no_file_then_not_loaded', (None, 3)),
        ins_wait_case('loaded_then_no_file', (ok, None)),
        # The count is unsigned: these lists are not empty.
        ins_wait_case('count_min_first_not_loaded', (3,), listed=INT_MIN),
        ins_wait_case('count_minus_1_second_not_loaded', (ok, 3), listed=-1),
        ins_wait_case('count_switches_vtable', (ok,), count=[SWITCH])]


def ins_release_cases():
    v = 'ins_release'
    not_started = case(v, 'not_started', flag=0x02)
    not_started['memory'].append({'addr': f'buf:step+{SOURCE:#x}', 'bytes': q(0)})
    return [not_started, case(v, 'flags_00'), case(v, 'flags_02', flag=0x02), case(v, 'flags_ff', flag=0xff),
            case(v, 'flags_fd', flag=0xfd),
            # The release rewrites the flag byte: the ready bit was cleared before it.
            case(v, 'release_sets_flags', release=[flags(0xff)]),
            case(v, 'release_switches_vtable', release=[SWITCH]),
            case(v, 'go_to_switches_vtable', go_to=[SWITCH])]


def model_release_cases():
    v = 'model_release'
    return [case(v, 'flags_00'), case(v, 'flags_04', flag=0x04), case(v, 'flags_ff', flag=0xff),
            case(v, 'flags_fb', flag=0xfb),
            case(v, 'go_to_sets_flags', go_to=[flags(0xff)]),
            case(v, 'go_to_switches_vtable', go_to=[SWITCH])]


CASES = {'common_init': common_init_cases, 'common_wait': common_wait_cases,
         'common_ready': lambda: ready_cases('common_ready'), 'common_release': common_release_cases,
         'ins_init': ins_init_cases, 'ins_wait': ins_wait_cases, 'ins_ready': lambda: ready_cases('ins_ready'),
         'ins_release': ins_release_cases, 'model_ready': lambda: ready_cases('model_ready'),
         'model_release': model_release_cases}


def main():
    if len(sys.argv) != 3 or sys.argv[2] not in ADDRESSES:
        print(__doc__, file=sys.stderr)
        return 2
    out = CASES[sys.argv[2]]()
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
