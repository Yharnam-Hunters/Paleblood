#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Edge cases for the MapRes steps (game/loading/map_res_steps.cpp), for tools/verify.py run.

usage: map_res_steps_cases.py OUT_DIR no_data|model_init|model_finish|lo_tex_init|lo_tex_finish|
                              lo_hi_tex_init|lo_hi_tex_finish|lo_hi_tex_release|hi_tex_init|hi_tex_finish

The machine is an invented buffer filled with a pattern, so a field written by mistake, or read
wider than it is, shows. It has two invented vtables whose slots are stubs of their own: a call
whose stub switches the machine to the second one shows which table the next slot call was read
from. The step count (0x01990870), the model request (0x0198a5c0), the request of the holder at
+0x120 (0x01988780), the texture request (0x01990c10) and the texture release (0x019910c0) are
scripted stubs, compared in order with their arguments. The buffer release has the thread's state
(`tls`, at the offset the global 0x057e44a8 holds), the heap lookup (0x0247b720), two heaps with a
free stub each, and the fatal error (0x024b55b0), scripted as not returning.

Finish steps and no_data: the wanted level at both ends and around each threshold, the loaded bits
clear, set and mixed, and a move whose stub writes them. Init steps: each pointer on the way to the
models null, file states around 4, and a first request that changes that way before the second one.
lo_hi_tex_release: the holder and its list present or null, each heap, and stubs that write the
fields the step clears.

Every case also scripts spare calls per callee, so a call that should not happen is recorded instead
of running the real function. Generated fixtures, not inputs recorded in a game run.
"""
import json
import os
import struct
import sys

ADDRESSES = {'no_data': '0x0198c2d0', 'model_init': '0x0198c300', 'model_finish': '0x0198c680',
             'lo_tex_init': '0x0198c810', 'lo_tex_finish': '0x0198ca30', 'lo_hi_tex_init': '0x0198cbe0',
             'lo_hi_tex_finish': '0x0198cd70', 'lo_hi_tex_release': '0x0198cdb0',
             'hi_tex_init': '0x0198ce80', 'hi_tex_finish': '0x0198d0a0'}

COUNT, REQUEST_MODEL, REQUEST_120 = '0x01990870', '0x0198a5c0', '0x01988780'
REQUEST_TEXTURES, RELEASE_TEXTURES = '0x01990c10', '0x019910c0'
HEAP_OWNING, FATAL_ERROR, NEW_STATE_OFFSET = '0x0247b720', '0x024b55b0', '0x057e44a8'
# Invented slot targets: the two vtables' set step, step done and other slots, and the heaps' free.
SET_STEP, DONE = ('0x00500100', '0x00500110'), ('0x00500120', '0x00500130')
OTHER_SLOT, OWNER_FREE, THREAD_FREE = '0x00500140', '0x00500150', '0x00500160'

RES_SIZE = 0x1a0
PART, LEVEL, LOADED = 0xd0, 0x110, 0x118
HIGH_MODELS, HIGH_FILES, HIGH_FILES_LOADED = 0x160, 0x170, 0x179
MODEL_HANDLE = 0x188
SET_STEP_SLOT, DONE_SLOT, VTABLE_SIZE = 0x28, 0x38, 0x48
PART_FLAGS, HANDLE_STATE, HANDLE_RESOURCE, RESOURCE_MODELS = 0x64, 0x78, 0x88, 0x68
FREE_SLOT = 0x70
THREAD, STATE_OFFSET, RELEASE_HEAP = 0x100, -0x60, 0x10
INT_MIN, INT_MAX = -0x80000000, 0x7fffffff
LEVELS = (INT_MIN, -1, 0, 1, 2, 3, 4, INT_MAX)
FILE_LOADED = 4


def q(v):
    return struct.pack('<Q', v & 0xffffffffffffffff).hex()


def label(v):
    return {INT_MIN: 'min', INT_MAX: 'max'}.get(v, str(v).replace('-', 'minus_'))


def at(offset, name='res'):
    return f'buf:{name}+{offset:#x}'


def point(offset, target, name='res'):
    """A pointer field: a buffer's name, or None for null."""
    if target is None:
        return {'addr': at(offset, name), 'bytes': q(0)}
    return {'addr': at(offset, name), 'pointer': target}


def byte(offset, value, name='res'):
    return {'addr': at(offset, name), 'bytes': f'{value:02x}'}


SWITCH = point(0, 'vtable2')   # a stub with this write moves the machine to the second vtable


def base(variant, cid, level=0, loaded=0x58):
    c = {'schema': 1, 'address': ADDRESSES[variant], 'id': cid, 'returns': 'void',
         'buffers': {'res': {'size': RES_SIZE, 'bytes': 'a7' * RES_SIZE}},
         'args': {'rdi': 'buf:res'}, 'imports': [], 'stubs': [],
         'memory': [point(0, 'vtable'), {'addr': at(LEVEL), 'bytes': struct.pack('<i', level).hex()},
                    byte(LOADED, loaded)]}
    for i, name in enumerate(('vtable', 'vtable2')):
        c['buffers'][name] = {'size': VTABLE_SIZE}
        for slot in range(0, VTABLE_SIZE, 8):
            target = {SET_STEP_SLOT: SET_STEP[i], DONE_SLOT: DONE[i]}.get(slot, OTHER_SLOT)
            c['memory'].append({'addr': at(slot, name), 'guest': target})
    return c


def stub(address, argc, writes=None, **more):
    return dict({'address': address, 'argc': argc, 'writes': writes or []}, **more)


def set_step(table=0, writes=None):
    return stub(SET_STEP[table], 2, writes, argi=[0], argu32=[1])


def next_step(c, writes=None, table=0):
    """The step count and the done call, on the second vtable when a write switches to it."""
    c['stubs'] += [stub(COUNT, 1, writes), stub(DONE[1 if SWITCH in (writes or []) else table], 1)]


def go_to(c, writes=None, table=0):
    """The jump and the done call. The index is the original's own argument, compared like the others."""
    c['stubs'] += [set_step(table, writes), stub(DONE[1 if SWITCH in (writes or []) else table], 1)]


def spares(c):
    c['stubs'] += [stub(COUNT, 1), stub(REQUEST_MODEL, 3), stub(REQUEST_120, 3), stub(REQUEST_TEXTURES, 3),
                   stub(REQUEST_TEXTURES, 3), stub(RELEASE_TEXTURES, 1), stub(OTHER_SLOT, 1)]
    for table in (0, 1):
        c['stubs'] += [set_step(table), stub(DONE[table], 1), stub(DONE[table], 1)]
    return c


# ---- no_data and the Finish steps ----------------------------------------------------------------

def level_case(variant, cid, level, loaded=0x58, writes=None, part_flags=None, part=True):
    """One step that chooses by the wanted level. writes: what its move's stub writes."""
    c = base(variant, cid, level, loaded)
    if part:
        c['buffers']['part'] = {'size': 0x80, 'bytes': '3c' * 0x80}
        c['memory'].append(point(PART, 'part'))
        if part_flags is not None:
            c['memory'].append(byte(PART_FLAGS, part_flags, 'part'))
    else:
        c['memory'].append(point(PART, None))
    jumps = False
    if variant == 'no_data':
        moves = level != 0
    elif variant == 'model_finish':
        moves = level <= 0
        jumps = level >= 2
    elif variant == 'lo_tex_finish':
        moves = level < 2
        jumps = level >= 3
    else:
        moves = level <= {'lo_hi_tex_finish': 2, 'hi_tex_finish': 1}[variant]
    if moves:
        next_step(c, writes)
    elif jumps:
        go_to(c, writes)
    return spares(c)


def level_cases(variant):
    out = [level_case(variant, f'level_{label(v)}', v) for v in LEVELS]
    # A level where the step moves on by one, one where it stays, and one where it jumps (if any).
    moves = {'no_data': 5}.get(variant, 0)
    stays = {'no_data': 0, 'model_finish': 1, 'lo_tex_finish': 2}.get(variant, 3)
    jumps = {'model_finish': 2, 'lo_tex_finish': 3}.get(variant)
    for loaded in (0x00, 0xff, 0xa2, 0x5d):
        out += [level_case(variant, f'moves_loaded_{loaded:02x}', moves, loaded),
                level_case(variant, f'stays_loaded_{loaded:02x}', stays, loaded)]
        if jumps is not None:
            out.append(level_case(variant, f'jumps_loaded_{loaded:02x}', jumps, loaded))
    # The move's stub switches the vtable, or clears the loaded bits (set before the move) and the level.
    late = [byte(LOADED, 0), {'addr': at(LEVEL), 'bytes': '01000000'}]
    out += [level_case(variant, 'count_switches_vtable', moves, writes=[SWITCH]),
            level_case(variant, 'count_writes_fields', moves, writes=late)]
    if jumps is not None:
        out += [level_case(variant, 'jump_switches_vtable', jumps, writes=[SWITCH]),
                level_case(variant, 'jump_writes_fields', jumps, writes=late)]
    return out


def model_finish_cases():
    out = level_cases('model_finish')
    for level in (2, 3):
        out += [level_case('model_finish', f'level_{level}_part_{flags:02x}', level, part_flags=flags)
                for flags in (0x00, 0x01, 0xfe, 0xff)]
    # The part is only read to choose the textures.
    out += [level_case('model_finish', f'level_{label(v)}_no_part', v, part=False) for v in (-1, 0, 1)]
    return out


# ---- the Init steps ------------------------------------------------------------------------------

def model_init_case(cid, part='part', request_writes=None, count_writes=None):
    c = base('model_init', cid)
    c['buffers']['part'] = {'size': 0x80, 'bytes': '3c' * 0x80}
    c['memory'].append(point(PART, part))
    c['stubs'].append(stub(REQUEST_MODEL, 3, request_writes))
    next_step(c, count_writes, table=1 if SWITCH in (request_writes or []) else 0)
    return spares(c)


def model_init_cases():
    return [model_init_case('part'),
            model_init_case('no_part', part=None),
            model_init_case('request_switches_vtable', request_writes=[SWITCH]),
            model_init_case('request_clears_part', request_writes=[point(PART, None)]),
            model_init_case('count_switches_vtable', count_writes=[SWITCH])]


def textures_case(variant, cid, handle='handle', state=FILE_LOADED, resource='resource', models='models',
                  first_writes=None, count_writes=None):
    """The first of the step's requests runs first_writes."""
    c = base(variant, cid)
    b, m = c['buffers'], c['memory']
    for name, fill in (('models', '11'), ('models2', '12')):
        b[name] = {'size': 0x10, 'bytes': fill * 0x10}
    for name, fill, target in (('resource', '21', models), ('resource2', '22', 'models2')):
        b[name] = {'size': 0x70, 'bytes': fill * 0x70}
        m.append(point(RESOURCE_MODELS, target, name))
    for name, fill, value, target in (('handle', '31', state, resource), ('handle2', '32', FILE_LOADED, 'resource2')):
        b[name] = {'size': 0x90, 'bytes': fill * 0x90}
        m += [byte(HANDLE_STATE, value, name), point(HANDLE_RESOURCE, target, name)]
    m.append(point(MODEL_HANDLE, handle))
    if handle and state == FILE_LOADED and resource and models:
        requests = [REQUEST_TEXTURES] if variant == 'lo_hi_tex_init' else [REQUEST_120, REQUEST_TEXTURES]
        for i, address in enumerate(requests):
            c['stubs'].append(stub(address, 3, first_writes if i == 0 else None))
    next_step(c, count_writes, table=1 if SWITCH in (first_writes or []) else 0)
    return spares(c)


def textures_cases(variant):
    out = [textures_case(variant, 'loaded'),
           textures_case(variant, 'no_handle', handle=None),
           textures_case(variant, 'no_resource', resource=None),
           textures_case(variant, 'no_models', models=None),
           # What the first request changes on the way to the models is not read again.
           textures_case(variant, 'request_switches_handle', first_writes=[point(MODEL_HANDLE, 'handle2')]),
           textures_case(variant, 'request_clears_handle', first_writes=[point(MODEL_HANDLE, None)]),
           textures_case(variant, 'request_changes_state', first_writes=[byte(HANDLE_STATE, 0, 'handle')]),
           textures_case(variant, 'request_switches_resource',
                         first_writes=[point(HANDLE_RESOURCE, 'resource2', 'handle')]),
           textures_case(variant, 'request_switches_models',
                         first_writes=[point(RESOURCE_MODELS, 'models2', 'resource')]),
           textures_case(variant, 'request_switches_vtable', first_writes=[SWITCH]),
           textures_case(variant, 'count_switches_vtable', count_writes=[SWITCH])]
    return out + [textures_case(variant, f'state_{s:02x}', state=s) for s in (0, 1, 2, 3, 5, 6, 0x84, 0xff)]


# ---- lo_hi_tex_release ---------------------------------------------------------------------------

def release_case(cid, models=True, files='files', thread_heap=False, owner=True, loaded=0xff,
                 release_writes=None, files_after='same', lookup_writes=None, free_writes=None,
                 set_step_writes=None):
    """files_after: the list the step finds after the texture release ('same': the one before)."""
    c = base('lo_hi_tex_release', cid, loaded=loaded)
    b, m = c['buffers'], c['memory']
    for name, fill in (('models', '11'), ('files', '41'), ('files2', '42')):
        b[name] = {'size': 0x20, 'bytes': fill * 0x20}
    m += [point(HIGH_MODELS, 'models' if models else None), point(HIGH_FILES, files),
          byte(HIGH_FILES_LOADED, 1)]
    b['tls'] = {'size': THREAD + 8, 'bytes': '6b' * (THREAD + 8)}
    release_heap = THREAD + STATE_OFFSET + RELEASE_HEAP
    m += [{'addr': NEW_STATE_OFFSET, 'bytes': q(STATE_OFFSET)}, point(THREAD, f'tls+{THREAD:#x}', 'tls'),
          point(release_heap, 'thread_heap' if thread_heap else None, 'tls')]
    c['gs'] = at(THREAD, 'tls')
    for heap, free in (('owner_heap', OWNER_FREE), ('thread_heap', THREAD_FREE)):
        b[heap] = {'size': 0x10, 'bytes': '51' * 0x10}
        b[f'{heap}_vtable'] = {'size': FREE_SLOT + 8}
        m += [point(0, f'{heap}_vtable', heap), {'addr': at(FREE_SLOT, f'{heap}_vtable'), 'guest': free}]
    table = 0
    if models:
        c['stubs'].append(stub(RELEASE_TEXTURES, 1, release_writes))
        table = 1 if SWITCH in (release_writes or []) else 0
        if point(release_heap, 'thread_heap', 'tls') in (release_writes or []):
            thread_heap = True
    if files_after != 'same':
        files = files_after
    if files:
        if not thread_heap:
            c['stubs'].append(stub(HEAP_OWNING, 1, lookup_writes, ret='buf:owner_heap' if owner else 0))
        if owner or thread_heap:
            c['stubs'].append(stub(THREAD_FREE if thread_heap else OWNER_FREE, 2, free_writes))
            table = 1 if SWITCH in (free_writes or []) else table
        else:
            c['stubs'].append(stub(FATAL_ERROR, 3, argi=[0, 2], argu32=[1], noreturn=True))
    go_to(c, set_step_writes, table)
    c['stubs'] += [stub(HEAP_OWNING, 1, ret='buf:owner_heap'), stub(OWNER_FREE, 2), stub(THREAD_FREE, 2),
                   stub(FATAL_ERROR, 3, argi=[0, 2], argu32=[1], noreturn=True)]
    return spares(c)


def release_cases():
    thread_heap = point(THREAD + STATE_OFFSET + RELEASE_HEAP, 'thread_heap', 'tls')
    out = [release_case('models_and_files'),
           release_case('models_only', files=None),
           release_case('files_only', models=False),
           release_case('nothing', models=False, files=None),
           release_case('thread_heap', thread_heap=True),
           release_case('thread_heap_files_only', models=False, thread_heap=True),
           release_case('thread_heap_no_files', files=None, thread_heap=True),
           release_case('no_heap', owner=False),
           # The texture release leaves its marks: the step clears and reads the fields after it.
           release_case('release_clears_files', release_writes=[point(HIGH_FILES, None)], files_after=None),
           release_case('release_switches_files', release_writes=[point(HIGH_FILES, 'files2')], files_after='files2'),
           release_case('release_stores_files', files=None, release_writes=[point(HIGH_FILES, 'files2')],
                        files_after='files2'),
           release_case('release_marks_files_loaded', release_writes=[byte(HIGH_FILES_LOADED, 0x7e)]),
           release_case('release_sets_loaded_bits', loaded=0x5d, release_writes=[byte(LOADED, 0xff)]),
           release_case('release_sets_thread_heap', release_writes=[thread_heap]),
           release_case('release_switches_vtable', release_writes=[SWITCH]),
           # The list is read once, and its field cleared only after the free.
           release_case('lookup_switches_files', lookup_writes=[point(HIGH_FILES, 'files2')]),
           release_case('free_stores_files', free_writes=[point(HIGH_FILES, 'files2')]),
           release_case('thread_free_stores_files', thread_heap=True, free_writes=[point(HIGH_FILES, 'files2')]),
           release_case('free_marks_files_loaded', free_writes=[byte(HIGH_FILES_LOADED, 0x7e)]),
           release_case('free_switches_vtable', free_writes=[SWITCH]),
           release_case('set_step_switches_vtable', set_step_writes=[SWITCH]),
           release_case('set_step_writes_fields',
                        set_step_writes=[point(HIGH_FILES, 'files2'), byte(HIGH_FILES_LOADED, 0x7e),
                                         byte(LOADED, 0xff)])]
    return out + [release_case(f'loaded_{v:02x}', loaded=v) for v in (0x00, 0x04, 0xfb, 0xa6)]


CASES = {'no_data': lambda: level_cases('no_data'), 'model_init': model_init_cases,
         'model_finish': model_finish_cases, 'lo_tex_init': lambda: textures_cases('lo_tex_init'),
         'lo_tex_finish': lambda: level_cases('lo_tex_finish'),
         'lo_hi_tex_init': lambda: textures_cases('lo_hi_tex_init'),
         'lo_hi_tex_finish': lambda: level_cases('lo_hi_tex_finish'), 'lo_hi_tex_release': release_cases,
         'hi_tex_init': lambda: textures_cases('hi_tex_init'),
         'hi_tex_finish': lambda: level_cases('hi_tex_finish')}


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
