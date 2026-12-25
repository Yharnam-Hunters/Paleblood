#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Edge cases for eight ObjCommonRes steps (game/loading/obj_common_res_steps.cpp), for
tools/verify.py run.

usage: obj_common_res_steps_cases.py OUT_DIR no_data|model_wait|model_finish|model_release|tex_init|tex_wait|tex_finish|tex_release

The step object is an invented buffer filled with a pattern, so a field written by mistake shows. Its
vtable (and a second one that a stub may switch it to) has invented targets in slots +0x28 (go to a
step) and +0x38 (mark the step changed). These are scripted stubs compared in order with their
arguments: both slots of both vtables, the step count (0x0199e9f0), the texture set's start
(0x019aea60) and release (0x019ae940), the debug menu removal (0x0199a170), the release slot (+0x30)
of two invented SprjFile objects (global 0x0593b118) and the fatal report (0x024b55b0).

Resources are invented buffers whose state byte is at +0x78; the bytes around a state that is not 4
are all 4, and the ones around a 4 are not, so reading beside it or too much of it shows. Where the
original must not look at a pointer at all, the case puts an address there that cannot be read.

no_data, tex_finish: the use count (+0x108) at 1, 2, 0, -1 and both ends of its range.
model_wait: every pairing of a missing resource and the states 4, 0, 3, 5 and 0x84; the use counts.
model_finish: the use counts; the first call switching the vtable.
model_release: which resources are set; the use counts; SprjFile missing before either release, with a report that
sets it and may change or clear the resource (read again after it); a release that switches or clears
SprjFile, changes the other resource, writes the one being released or switches the vtable; the go to
storing resources (nothing is cleared after it). SprjFile still missing after the report is not a
case: the original reads its vtable through null and faults.
tex_init: each resource set or missing, any use count, a start that changes the object.
tex_wait: the use counts, no model, the ready byte already set, no list, and lists with the texture
that is not ready first, in the middle, last or just past the count.
tex_release: a release and a go to that change the object.

Every case also scripts spare calls per callee, so a call that should not happen is recorded instead
of running the real function. Generated fixtures, not inputs recorded in a game run.
"""
import json
import os
import struct
import sys

ADDRESSES = {'no_data': '0x0199a780', 'model_wait': '0x0199ac20', 'model_finish': '0x0199ac90',
             'model_release': '0x0199acd0', 'tex_init': '0x0199adb0', 'tex_wait': '0x0199adf0',
             'tex_finish': '0x0199ae80', 'tex_release': '0x0199aeb0'}

COUNT, SET_START, SET_RELEASE, MENU_REMOVE = '0x0199e9f0', '0x019aea60', '0x019ae940', '0x0199a170'
FATAL, SPRJ_FILE = '0x024b55b0', '0x0593b118'
# Invented vtable targets: the object's two vtables and the two SprjFile objects.
GO_TO, GO_TO_2, MARK, MARK_2 = '0x00500100', '0x00500200', '0x00500300', '0x00500400'
RELEASE, RELEASE_2 = '0x00500500', '0x00500600'

OBJECT_SIZE, NEXT_STEP, USE_COUNT, MODEL, SECOND = 0x160, 0x54, 0x108, 0x110, 0x118
SET, SET_MODEL, SET_LIST, SET_READY = 0x120, 0x128, 0x138, 0x140
STATE, RESOURCE_SIZE, READY = 0x78, 0x80, 4
INT_MAX, INT_MIN = 0x7fffffff, -0x80000000
UNREADABLE = 'a7' * 8   # not an address the processor accepts
SPARES = 2


def i32(v):
    return struct.pack('<i', v).hex()


def u32(v):
    return struct.pack('<I', v).hex()


def at(offset):
    return f'buf:object+{offset:#x}'


def null(offset):
    return {'addr': at(offset), 'bytes': '00' * 8}


def points(offset, name):
    return {'addr': at(offset), 'pointer': name}


def switch_vtable():
    return {'addr': 'buf:object', 'pointer': 'vtable_2'}


def set_file(name):
    return {'addr': SPRJ_FILE, 'pointer': name} if name else {'addr': SPRJ_FILE, 'bytes': '00' * 8}


def base(variant, cid, use_count=1):
    return {'schema': 1, 'address': ADDRESSES[variant], 'id': cid, 'returns': 'void',
            'args': {'rdi': 'buf:object'}, 'imports': [], 'stubs': [],
            'buffers': {'object': {'size': OBJECT_SIZE, 'bytes': 'a7' * OBJECT_SIZE},
                        'vtable': {'size': 0x40, 'bytes': 'e1' * 0x40},
                        'vtable_2': {'size': 0x40, 'bytes': 'e2' * 0x40}},
            'memory': [{'addr': 'buf:object', 'pointer': 'vtable'},
                       {'addr': 'buf:vtable+0x28', 'guest': GO_TO}, {'addr': 'buf:vtable+0x38', 'guest': MARK},
                       {'addr': 'buf:vtable_2+0x28', 'guest': GO_TO_2},
                       {'addr': 'buf:vtable_2+0x38', 'guest': MARK_2},
                       {'addr': at(USE_COUNT), 'bytes': i32(use_count)}]}


def resource(c, name, state):
    """An invented resource; what surrounds the state byte would give the other answer."""
    data = bytearray([0x99 if state == READY else READY] * RESOURCE_SIZE)
    data[STATE] = state
    c['buffers'][name] = {'size': RESOURCE_SIZE, 'bytes': data.hex()}


# ---- calls ---------------------------------------------------------------------------------------

def call(address, argc=1, writes=(), **kw):
    return {'address': address, 'argc': argc, 'writes': list(writes), **kw}


def go_to_call(address=GO_TO, writes=()):
    return call(address, 2, writes, argi=[0], argu32=[1])


def advance(first_writes=()):
    """The count, then the mark (through the second vtable when the count's stub switches to it)."""
    switched = switch_vtable() in first_writes
    return [call(COUNT, writes=first_writes), call(MARK_2 if switched else MARK)]


def finish(c, *calls):
    c['stubs'] += calls
    for _ in range(SPARES):
        c['stubs'] += [call(COUNT), call(MARK), call(MARK_2), go_to_call(), go_to_call(GO_TO_2),
                       call(SET_START, 3), call(SET_RELEASE), call(MENU_REMOVE), call(RELEASE, 2),
                       call(RELEASE_2, 2), call(FATAL, 4)]
    return c


COUNTS = {'count_1': 1, 'count_2': 2, 'count_max': INT_MAX, 'count_0': 0, 'count_minus_1': -1,
          'count_min': INT_MIN}


# ---- no_data and tex_finish ----------------------------------------------------------------------

def count_cases(variant, moves):
    out = [finish(base(variant, name, n), *(advance() if moves(n) else ())) for name, n in COUNTS.items()]
    moving = 1 if moves(1) else 0
    out.append(finish(base(variant, 'count_call_switches_vtable', moving), *advance([switch_vtable()])))
    # The use count changes during the count call: it was already looked at.
    out.append(finish(base(variant, 'count_call_changes_use_count', moving),
                      *advance([{'addr': at(USE_COUNT), 'bytes': i32(1 - moving)}])))
    return out


def no_data_cases():
    return count_cases('no_data', lambda n: n > 0)


def tex_finish_cases():
    return count_cases('tex_finish', lambda n: n <= 0)


# ---- model_wait ----------------------------------------------------------------------------------

def wait_case(cid, model, second, use_count=1, first_writes=()):
    """model, second: a state, or None for a missing resource."""
    c = base('model_wait', cid, use_count)
    for name, offset, state in (('model', MODEL, model), ('second', SECOND, second)):
        if state is None:
            c['memory'].append(null(offset))
        else:
            resource(c, name, state)
            c['memory'].append(points(offset, name))
    moves = use_count <= 0 or all(s in (None, READY) for s in (model, second))
    return finish(c, *(advance(first_writes) if moves else ()))


def model_wait_cases():
    states = {'missing': None, 'ready': READY, '0': 0, '3': 3, '5': 5, '84': 0x84}
    out = [wait_case(f'model_{a}_second_{b}', states[a], states[b]) for a in states for b in states]
    for name, n in COUNTS.items():
        out.append(wait_case(f'{name}_not_ready', 0, 3, use_count=n))
    out.append(wait_case('count_max_ready', READY, READY, use_count=INT_MAX))
    out.append(wait_case('count_call_switches_vtable', READY, READY, first_writes=[switch_vtable()]))
    for name in ('count_0', 'count_minus_1'):
        # Not wanted: neither resource is looked at.
        c = base('model_wait', f'{name}_unreadable', COUNTS[name])
        c['memory'] += [{'addr': at(MODEL), 'bytes': UNREADABLE}, {'addr': at(SECOND), 'bytes': UNREADABLE}]
        out.append(finish(c, *advance()))
    return out


# ---- model_finish --------------------------------------------------------------------------------

def model_finish_cases():
    def calls(n, writes=()):
        first = go_to_call(writes=writes) if n > 0 else call(COUNT, writes=writes)
        return [first, call(MARK_2 if writes else MARK)]
    out = [finish(base('model_finish', name, n), *calls(n)) for name, n in COUNTS.items()]
    for name in ('count_1', 'count_0'):
        out.append(finish(base('model_finish', f'{name}_first_call_switches_vtable', COUNTS[name]),
                          *calls(COUNTS[name], [switch_vtable()])))
    return out


# ---- model_release -------------------------------------------------------------------------------

def release_case(cid, model=True, second=True, file='file', calls=None, go_to_writes=(), vtable_2=False, use_count=0):
    """calls: the reports and releases expected before the go to (default: one release per resource).
    vtable_2: a stub among them switches the object's vtable."""
    c = base('model_release', cid, use_count)
    for name in ('model', 'second', 'other'):
        resource(c, name, READY)
    for name, target in (('file', RELEASE), ('file_2', RELEASE_2)):
        c['buffers'][name] = {'size': 0x10, 'bytes': '5c' * 0x10}
        c['buffers'][f'{name}_vtable'] = {'size': 0x38, 'bytes': 'e5' * 0x38}
        c['memory'] += [{'addr': f'buf:{name}', 'pointer': f'{name}_vtable'},
                        {'addr': f'buf:{name}_vtable+0x30', 'guest': target}]
    c['memory'] += [set_file(file), points(MODEL, 'model') if model else null(MODEL),
                    points(SECOND, 'second') if second else null(SECOND)]
    if calls is None:
        calls = [call(RELEASE, 2)] * (model + second)
    marks_2 = vtable_2 or switch_vtable() in go_to_writes
    return finish(c, *calls, go_to_call(GO_TO_2 if vtable_2 else GO_TO, go_to_writes),
                  call(MARK_2 if marks_2 else MARK), call(MENU_REMOVE))


def report(*writes):
    return call(FATAL, 4, writes)


def release(*writes, file=1):
    return call(RELEASE if file == 1 else RELEASE_2, 2, writes)


def model_release_cases():
    return [
        release_case('none', model=False, second=False),
        release_case('none_file_missing', model=False, second=False, file=None),
        release_case('only_second', model=False),
        release_case('only_model', second=False),
        release_case('both'),
        # The use count is not looked at.
        *[release_case(f'both_{name}', use_count=n) for name, n in COUNTS.items() if n != 0],
        # SprjFile missing: the report sets it, and the release goes to what it set.
        release_case('file_missing_only_second', model=False, file=None, calls=[report(set_file('file')), release()]),
        release_case('file_missing_only_model', second=False, file=None,
                     calls=[report(set_file('file')), release()]),
        release_case('file_missing_both', file=None, calls=[report(set_file('file_2')), release(file=2), release(file=2)]),
        # The report changes or clears the resource: it is read again, and released whatever it holds.
        release_case('report_changes_second', model=False, file=None,
                     calls=[report(set_file('file'), points(SECOND, 'other')), release()]),
        release_case('report_clears_second', model=False, file=None,
                     calls=[report(set_file('file'), null(SECOND)), release()]),
        release_case('report_changes_model', second=False, file=None,
                     calls=[report(set_file('file'), points(MODEL, 'other')), release()]),
        release_case('report_clears_model', second=False, file=None,
                     calls=[report(set_file('file'), null(MODEL)), release()]),
        # The first release moves or clears SprjFile: the second one reads it again.
        release_case('release_switches_file', calls=[release(set_file('file_2')), release(file=2)]),
        release_case('release_clears_file', calls=[release(set_file(None)), report(set_file('file_2')), release(file=2)]),
        # The first release changes the model: it is read only after that.
        release_case('release_changes_model', calls=[release(points(MODEL, 'other')), release()]),
        release_case('release_clears_model', calls=[release(null(MODEL))]),
        release_case('release_sets_model', model=False, calls=[release(points(MODEL, 'other')), release()]),
        # The second release stores the second resource again: it was cleared before that, so it stays.
        release_case('last_release_sets_second', calls=[release(), release(points(SECOND, 'other'))]),
        # Each release writes the resource being released: it is cleared after the call.
        release_case('release_writes_its_resource',
                     calls=[release(points(SECOND, 'other')), release(points(MODEL, 'other'))]),
        release_case('release_switches_vtable', calls=[release(), release(switch_vtable())], vtable_2=True),
        release_case('go_to_switches_vtable', go_to_writes=[switch_vtable()]),
        # The go to stores both resources: nothing is cleared after it.
        release_case('go_to_sets_resources', go_to_writes=[points(MODEL, 'other'), points(SECOND, 'other')]),
    ]


# ---- tex_init ------------------------------------------------------------------------------------

def tex_init_case(cid, model=True, second=True, use_count=1, start_writes=(), count_writes=()):
    c = base('tex_init', cid, use_count)
    for name, offset, there in (('model', MODEL, model), ('second', SECOND, second)):
        resource(c, name, READY)
        c['memory'].append(points(offset, name) if there else null(offset))
    switched = switch_vtable() in [*start_writes, *count_writes]
    return finish(c, call(SET_START, 3, start_writes), call(COUNT, writes=count_writes),
                  call(MARK_2 if switched else MARK))


def tex_init_cases():
    out = [tex_init_case('both'), tex_init_case('no_model', model=False), tex_init_case('no_second', second=False),
           tex_init_case('none', model=False, second=False),
           tex_init_case('start_switches_vtable', start_writes=[switch_vtable()]),
           # The start changes the use count, the resources and the next step: the step moves on all the same.
           tex_init_case('start_changes_object', start_writes=[
               {'addr': at(USE_COUNT), 'bytes': i32(0)}, null(MODEL), null(SECOND),
               {'addr': at(NEXT_STEP), 'bytes': i32(9)}]),
           tex_init_case('count_call_switches_vtable', count_writes=[switch_vtable()])]
    return out + [tex_init_case(name, use_count=n) for name, n in COUNTS.items()]


# ---- tex_wait ------------------------------------------------------------------------------------

def tex_wait_case(cid, states=None, use_count=1, model=True, ready=0, past=0, count=None, unreadable_from=None,
                  first_writes=()):
    """states: the list's textures (None: a missing one), or no states for an address that cannot be
    read instead of a list. past: the state of one more texture after the count. unreadable_from: the
    textures from this place on are addresses that cannot be read."""
    c = base('tex_wait', cid, use_count)
    m = c['memory']
    resource(c, 'model', 0)
    m += [points(SET_MODEL, 'model') if model else null(SET_MODEL), {'addr': at(SET_READY), 'bytes': f'{ready:02x}'}]
    if states is None:
        m.append({'addr': at(SET_LIST), 'bytes': UNREADABLE})
    else:
        listed = [*states, past]
        c['buffers']['list'] = {'size': 8 + 8 * len(listed), 'bytes': 'b7' * (8 + 8 * len(listed))}
        m += [points(SET_LIST, 'list'), {'addr': 'buf:list', 'bytes': u32(len(states) if count is None else count)}]
        for i, state in enumerate(listed):
            entry = {'addr': f'buf:list+{8 + 8 * i:#x}'}
            if state is None:
                m.append({**entry, 'bytes': '00' * 8})
            elif unreadable_from is not None and i >= unreadable_from:
                m.append({**entry, 'bytes': UNREADABLE})
            else:
                resource(c, f'texture_{i}', state)
                m.append({**entry, 'pointer': f'texture_{i}'})
    moves = use_count <= 0 or not model or ready != 0 or all(s in (None, READY) for s in states)
    return finish(c, *(advance(first_writes) if moves else ()))


def tex_wait_cases():
    r = READY
    out = [tex_wait_case(name, use_count=n) for name, n in COUNTS.items() if n <= 0]
    out += [tex_wait_case(f'{name}_not_ready', [0], use_count=n) for name, n in COUNTS.items()]
    out += [tex_wait_case('no_model', model=False), tex_wait_case('no_model_not_ready', [0], model=False)]
    out += [tex_wait_case(f'already_ready_{b:02x}', ready=b) for b in (1, 0x80, 0xff)]
    # The byte alone decides: the list holds a texture that is not ready.
    out += [tex_wait_case(f'already_ready_{b:02x}_not_ready', [0], ready=b) for b in (1, 0x80, 0xff)]
    no_list = base('tex_wait', 'no_list')
    resource(no_list, 'model', 0)
    no_list['memory'] += [points(SET_MODEL, 'model'), {'addr': at(SET_READY), 'bytes': '00'}, null(SET_LIST)]
    out.append(finish(no_list))
    lists = {'empty': [], 'one_ready': [r], 'one_missing': [None], 'two_ready': [r, r], 'five_ready': [r] * 5,
             'five_with_missing': [None, r, None, r, None], 'first_not_ready': [0, r], 'last_not_ready': [r, 0],
             'five_first_not_ready': [3, r, r, r, r], 'five_middle_not_ready': [r, r, 5, r, r],
             'five_last_not_ready': [r, r, r, r, 1], 'last_not_ready_after_missing': [None, 0],
             'two_not_ready': [0, 3]}
    out += [tex_wait_case(name, states) for name, states in lists.items()]
    out += [tex_wait_case(f'state_{s:02x}', [s]) for s in (0, 1, 2, 3, 5, 0x84, 0xff)]
    # The walk stops at the first texture that is not ready, and at the count.
    out += [tex_wait_case('stops_at_first', [0, r, r], unreadable_from=1),
            tex_wait_case('stops_at_second', [r, 3, r, r], unreadable_from=2),
            tex_wait_case('stops_at_count', [r, r], unreadable_from=2),
            tex_wait_case('stops_at_count_0', [], unreadable_from=0),
            # The count is unsigned: the first texture is looked at.
            tex_wait_case('count_high_bit', [0], count=0x80000000),
            tex_wait_case('count_call_switches_vtable', [r], first_writes=[switch_vtable()]),
            # The count call writes the ready byte: it was set before that.
            tex_wait_case('count_call_writes_ready', [r], first_writes=[{'addr': at(SET_READY), 'bytes': '55'}])]
    return out


# ---- tex_release ---------------------------------------------------------------------------------

def tex_release_cases():
    def case(cid, use_count=0, release_writes=(), go_to_writes=()):
        first = switch_vtable() in release_writes
        both = first or switch_vtable() in go_to_writes
        return finish(base('tex_release', cid, use_count), call(SET_RELEASE, writes=release_writes),
                      go_to_call(GO_TO_2 if first else GO_TO, go_to_writes), call(MARK_2 if both else MARK))
    out = [case(name, n) for name, n in COUNTS.items()]
    return out + [case('release_switches_vtable', release_writes=[switch_vtable()]),
                  case('go_to_switches_vtable', go_to_writes=[switch_vtable()])]


def main():
    if len(sys.argv) != 3 or sys.argv[2] not in ADDRESSES:
        print(__doc__, file=sys.stderr)
        return 2
    out = {'no_data': no_data_cases, 'model_wait': model_wait_cases, 'model_finish': model_finish_cases,
           'model_release': model_release_cases, 'tex_init': tex_init_cases, 'tex_wait': tex_wait_cases,
           'tex_finish': tex_finish_cases, 'tex_release': tex_release_cases}[sys.argv[2]]()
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
