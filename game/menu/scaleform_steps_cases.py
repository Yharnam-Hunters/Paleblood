#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Edge cases for the SprjScaleformStep steps (game/menu/scaleform_steps.cpp), for tools/verify.py
run.

usage: scaleform_steps_cases.py OUT_DIR init|init_textures|wait_textures|load_fonts|init_resources|finish

The step is an invented buffer (filled with a pattern, so a field written by mistake shows). The
SprjScaleform global (0x05940368) points at one of two invented singletons, each with a player (an
invented buffer holding six texture handle pointers at +0xbb0..+0xbd8, each handle with its state
byte at +0x78) or none, or is null. A missing singleton is reported through the fatal error call
(0x024b55b0, a stub compared with the file, the line's low 32 bits, the message and the name),
whose stub stores the other singleton (the global is read again; with none stored the step reads
through null and faults: not cased). The step count (0x02357a20), the texture group load
(0x0235c7d0), the font load (0x0235ca90), the queue (0x0233ef00), the constructor (0x0233ed60), the
heap lookup (0x0247b720) and the allocator and destroy slots are scripted stubs compared in order
with their arguments; a stub may change the global, the singleton's player, the step or the menu
state, so the reads that come after each call show.

init: the global set (nothing built) or null, with the allocator (global 0x05940440, slot +0x58)
answering memory or null. init_textures: groups 5, 0, 1, 2, 3, 4 with and without a player (six spare loads).
wait_textures: each handle in turn null, ready or not ready; the menu state (global 0x05962878) is
an invented buffer. load_fonts: player or none. init_resources: try counts before. finish: the
global set or null.

Every case also scripts a spare call per callee, so a call that should not happen is recorded
instead of running the real function. Generated fixtures, not inputs recorded in a game run.
"""
import json
import os
import struct
import sys

ADDRESSES = {'init': '0x02354860', 'init_textures': '0x02354980', 'wait_textures': '0x02354b00',
             'load_fonts': '0x02354d00', 'init_resources': '0x02354d60', 'finish': '0x02354ff0'}

SPRJ_SCALEFORM, MENU_STATE, ALLOCATOR_GLOBAL = '0x05940368', '0x05962878', '0x05940440'
FATAL, COUNT, LOAD_GROUP, LOAD_FONTS = '0x024b55b0', '0x02357a20', '0x0235c7d0', '0x0235ca90'
QUEUE, CONSTRUCT, HEAP_OWNING = '0x0233ef00', '0x0233ed60', '0x0247b720'
ALLOCATE, FREE, DESTROY = '0x00500100', '0x00500200', '0x00500300'   # invented slot targets

STEP_SIZE = 0xe0
COUNTED, DONE, TRIES = 0x5c, 0x60, 0xd0
PLAYER_SIZE = 0xbe0
# The handle offsets in the order the wait checks them.
TEXTURES = (0xbd8, 0xbb0, 0xbb8, 0xbc0, 0xbc8, 0xbd0)
STATE, READY = 0x78, 4
MENU_BYTE = 0x31
REQUEST = 0x5eed0000c0ffee01   # invented


def q(v):
    return struct.pack('<Q', v & 0xffffffffffffffff).hex()


def d(v):
    return struct.pack('<i', v).hex()


def base(variant, cid):
    c = {'schema': 1, 'address': ADDRESSES[variant], 'id': cid, 'returns': 'void',
         'buffers': {'step': {'size': STEP_SIZE, 'bytes': 'a7' * STEP_SIZE}},
         'args': {'rdi': 'buf:step'}, 'memory': [], 'imports': [], 'stubs': []}
    return c


def spares(c, callees, count=1):
    c['stubs'] += [{'address': a, 'argc': n, 'ret': 0} for a, n in callees] * count
    return c


def singletons(c, present=True, player=True, player2=True, states=None, states2=None):
    """Two singletons (sprj, sprj2) with players (player, player2) or none. states: the six
    handles of `player` in TEXTURES order, a state byte or None for a null handle."""
    b, m = c['buffers'], c['memory']
    for name, has, sts in (('', player, states), ('2', player2, states2)):
        b[f'sprj{name}'] = {'size': 0x30, 'bytes': ('5a' if not name else '5b') * 0x30}
        b[f'player{name}'] = {'size': PLAYER_SIZE, 'bytes': ('3c' if not name else '3d') * PLAYER_SIZE}
        m.append({'addr': f'buf:sprj{name}+0x8', 'pointer': f'player{name}'} if has
                 else {'addr': f'buf:sprj{name}+0x8', 'bytes': q(0)})
        sts = sts if sts is not None else [READY] * len(TEXTURES)
        for i, (at, state) in enumerate(zip(TEXTURES, sts)):
            if state is None:
                m.append({'addr': f'buf:player{name}+{at:#x}', 'bytes': q(0)})
                continue
            h = f'texture{name}_{i}'
            b[h] = {'size': 0x80, 'bytes': f'{0x90 + i:02x}' * 0x80}
            m += [{'addr': f'buf:{h}+{STATE:#x}', 'bytes': f'{state:02x}'},
                  {'addr': f'buf:player{name}+{at:#x}', 'pointer': h}]
    m.append({'addr': SPRJ_SCALEFORM, 'pointer': 'sprj'} if present else {'addr': SPRJ_SCALEFORM, 'bytes': q(0)})


def report(stores='sprj2'):
    return {'address': FATAL, 'argc': 4, 'argi': [0, 2, 3], 'argu32': [1],
            'writes': [{'addr': SPRJ_SCALEFORM, 'pointer': stores}]}


def set_global(value):
    return {'addr': SPRJ_SCALEFORM, 'pointer': value} if value else {'addr': SPRJ_SCALEFORM, 'bytes': q(0)}


def count(writes=None):
    return {'address': COUNT, 'argc': 1, 'writes': writes or []}


# ---- init ----------------------------------------------------------------------------------------

def init_case(cid, present=False, allocation=True, allocate_writes=None, construct_writes=None,
              count_writes=None):
    c = base('init', cid)
    b, m = c['buffers'], c['memory']
    singletons(c, present=present)
    b['allocator'] = {'size': 0x10, 'bytes': '00' * 0x10}
    b['allocator_vtable'] = {'size': 0x80, 'bytes': 'e7' * 0x80}
    b['memory'] = {'size': 0x28, 'bytes': 'c4' * 0x28}
    m += [{'addr': ALLOCATOR_GLOBAL, 'pointer': 'allocator'}, {'addr': 'buf:allocator', 'pointer': 'allocator_vtable'},
          {'addr': 'buf:allocator_vtable+0x58', 'guest': ALLOCATE}]
    if not present:
        c['stubs'].append({'address': ALLOCATE, 'argc': 3, 'ret': 'buf:memory' if allocation else 0,
                           'writes': allocate_writes or []})
        if allocation:
            c['stubs'].append({'address': CONSTRUCT, 'argc': 1, 'writes': construct_writes or []})
    c['stubs'].append(count(count_writes))
    return spares(c, [(ALLOCATE, 3), (CONSTRUCT, 1), (COUNT, 1), (FATAL, 4)])


def init_cases():
    return [init_case('present', present=True),
            init_case('built'),
            init_case('allocation_fails', allocation=False),
            # The allocation sets the global behind the step: the step still stores what it got.
            init_case('allocation_fails_global_set_meanwhile', allocation=False, allocate_writes=[set_global('sprj2')]),
            init_case('construct_sets_global', construct_writes=[set_global('sprj2')]),
            init_case('count_writes_done', count_writes=[{'addr': f'buf:step+{DONE:#x}', 'bytes': '55'}])]


# ---- init_textures -------------------------------------------------------------------------------

def load(group, writes=None):
    return {'address': LOAD_GROUP, 'argc': 2, 'argi': [0], 'argu32': [1], 'writes': writes or []}


def init_textures_case(cid, present=True, player=True, changes=None, count_writes=None):
    """changes: {group: [change, ...]} made by that group's load stub, each ('global', name or None)
    or ('player', singleton, player or None). The expected calls come from running the original's
    order on the invented state: each group requires the singleton (a null global reports, and the
    report stores sprj2) and loads only with a player; group 1 follows group 0 on group 0's
    singleton, with its player read again and not checked."""
    c = base('init_textures', cid)
    singletons(c, present=present, player=player)
    glob = 'sprj' if present else None
    players = {'sprj': 'player' if player else None, 'sprj2': 'player2'}

    def require():
        nonlocal glob
        if glob is None:
            c['stubs'].append(report())
            glob = 'sprj2'
        return glob

    def emit(group):
        nonlocal glob
        writes = []
        for change in (changes or {}).get(group, []):
            if change[0] == 'global':
                glob = change[1]
                writes.append(set_global(change[1]))
            else:
                players[change[1]] = change[2]
                writes.append({'addr': f'buf:{change[1]}+0x8', 'pointer': change[2]} if change[2]
                              else {'addr': f'buf:{change[1]}+0x8', 'bytes': q(0)})
        c['stubs'].append(load(group, writes))

    for group in (5, 0, 2, 3, 4):
        s = require()
        if players[s] is None:
            continue
        emit(group)
        if group == 0:
            emit(1)
    c['stubs'].append(count(count_writes))
    # One spare per group, so loads that should not happen are all recorded, not run unscripted.
    spares(c, [(LOAD_GROUP, 2)], 6)
    return spares(c, [(COUNT, 1), (FATAL, 4)])


def init_textures_cases():
    return [init_textures_case('player'),
            init_textures_case('no_player', player=False),
            init_textures_case('missing_report_stores_one', present=False),
            init_textures_case('missing_no_player', present=False, player=False),
            # Group 0's load removes the player: group 1 still gets the field read again (null).
            init_textures_case('group0_removes_player', changes={0: [('player', 'sprj', None)]}),
            init_textures_case('group0_switches_player', changes={0: [('player', 'sprj', 'player2')]}),
            # Group 0's load moves the global: group 1 still uses group 0's singleton.
            init_textures_case('group0_switches_global', changes={0: [('global', 'sprj2')]}),
            init_textures_case('group0_switches_global_no_player2',
                               changes={0: [('global', 'sprj2'), ('player', 'sprj2', None)]}),
            init_textures_case('group5_switches_global', changes={5: [('global', 'sprj2')]}),
            init_textures_case('group5_removes_player', changes={5: [('player', 'sprj', None)]}),
            init_textures_case('group1_removes_player', changes={1: [('player', 'sprj', None)]}),
            init_textures_case('group2_removes_player', changes={2: [('player', 'sprj', None)]}),
            init_textures_case('group3_removes_player', changes={3: [('player', 'sprj', None)]}),
            init_textures_case('group4_removes_player', changes={4: [('player', 'sprj', None)]}),
            # Clearing the global makes the next require report; its stub stores sprj2.
            init_textures_case('group5_clears_global', changes={5: [('global', None)]}),
            init_textures_case('group1_clears_global', changes={1: [('global', None)]}),
            init_textures_case('group2_clears_global', changes={2: [('global', None)]}),
            init_textures_case('group3_clears_global', changes={3: [('global', None)]}),
            init_textures_case('count_writes_done', count_writes=[{'addr': f'buf:step+{DONE:#x}', 'bytes': '55'}])]


# ---- wait_textures -------------------------------------------------------------------------------

def wait_case(cid, states=None, present=True, player=True, count_writes=None, ready=None):
    c = base('wait_textures', cid)
    b, m = c['buffers'], c['memory']
    c['args']['rsi'] = hex(REQUEST)
    singletons(c, present=present, player=player, states=states)
    b['menu_state'] = {'size': 0x40, 'bytes': '6e' * 0x40}
    m.append({'addr': MENU_STATE, 'pointer': 'menu_state'})
    if not present:
        c['stubs'].append(report())
    sts = states if states is not None else [READY] * len(TEXTURES)
    if ready is None:
        ready = not player or all(s is None or s == READY for s in sts)
    if ready:
        c['stubs'].append(count(count_writes))
    c['stubs'].append({'address': QUEUE, 'argc': 2})
    if count_writes and any(w.get('addr') == SPRJ_SCALEFORM for w in count_writes):
        c['stubs'].insert(len(c['stubs']) - 1, report('sprj'))
    return spares(c, [(COUNT, 1), (QUEUE, 2), (FATAL, 4)])


def wait_cases():
    out = [wait_case('all_ready'),
           wait_case('no_player', player=False),
           wait_case('no_player_not_ready', player=False, states=[0] * len(TEXTURES)),
           wait_case('all_null', states=[None] * len(TEXTURES)),
           wait_case('missing_report_stores_one', present=False),
           # The count clears the global: the queue's require reports and gets sprj back.
           wait_case('count_clears_global', count_writes=[set_global(None)]),
           wait_case('count_writes_menu_byte', count_writes=[{'addr': f'buf:menu_state+{MENU_BYTE:#x}', 'bytes': '77'}])]
    names = ('bd8', 'bb0', 'bb8', 'bc0', 'bc8', 'bd0')
    for i, name in enumerate(names):
        for state in (0, 3, 5, 0xff):
            sts = [READY] * len(TEXTURES)
            sts[i] = state
            out.append(wait_case(f'{name}_state_{state:x}', states=sts))
        sts = [READY] * len(TEXTURES)
        sts[i] = None
        out.append(wait_case(f'{name}_null', states=sts))
        # Not ready with every later handle not ready either: the stop comes at this one.
        sts = [READY] * i + [1] * (len(TEXTURES) - i)
        out.append(wait_case(f'{name}_first_of_rest_not_ready', states=sts))
    return out


# ---- load_fonts ----------------------------------------------------------------------------------

def fonts_case(cid, present=True, player=True, load_writes=None):
    c = base('load_fonts', cid)
    singletons(c, present=present, player=player)
    if not present:
        c['stubs'].append(report())
    if player:
        c['stubs'].append({'address': LOAD_FONTS, 'argc': 1, 'writes': load_writes or []})
    c['stubs'].append(count())
    return spares(c, [(LOAD_FONTS, 1), (COUNT, 1), (FATAL, 4)])


def fonts_cases():
    return [fonts_case('player'),
            fonts_case('no_player', player=False),
            fonts_case('missing_report_stores_one', present=False),
            fonts_case('missing_no_player', present=False, player=False),
            fonts_case('load_clears_global', load_writes=[set_global(None)])]


# ---- init_resources ------------------------------------------------------------------------------

def resources_case(cid, tries, count_writes=None):
    c = base('init_resources', cid)
    c['memory'].append({'addr': f'buf:step+{TRIES:#x}', 'bytes': d(tries)})
    c['stubs'].append(count(count_writes))
    return spares(c, [(COUNT, 1)])


def resources_cases():
    return [resources_case('tries_0', 0),
            resources_case('tries_1', 1),
            resources_case('tries_minus_1', -1),
            resources_case('tries_max', 0x7fffffff),
            resources_case('count_writes_tries_and_done', 2, count_writes=[
                {'addr': f'buf:step+{TRIES:#x}', 'bytes': d(7)}, {'addr': f'buf:step+{DONE:#x}', 'bytes': '55'}])]


# ---- finish --------------------------------------------------------------------------------------

def finish_case(cid, present=True, destroy_writes=None, free_writes=None, counted=3):
    c = base('finish', cid)
    b, m = c['buffers'], c['memory']
    singletons(c, present=present)
    b['sprj_vtable'] = {'size': 0x20, 'bytes': 'e5' * 0x20}
    b['heap'] = {'size': 0x10, 'bytes': '00' * 0x10}
    b['heap_vtable'] = {'size': 0x80, 'bytes': 'e8' * 0x80}
    m += [{'addr': 'buf:sprj', 'pointer': 'sprj_vtable'}, {'addr': 'buf:sprj_vtable+0x8', 'guest': DESTROY},
          {'addr': 'buf:sprj2', 'pointer': 'sprj_vtable'},
          {'addr': 'buf:heap', 'pointer': 'heap_vtable'}, {'addr': 'buf:heap_vtable+0x70', 'guest': FREE},
          {'addr': f'buf:step+{COUNTED:#x}', 'bytes': d(counted)}]
    if present:
        c['stubs'] += [{'address': HEAP_OWNING, 'argc': 1, 'ret': 'buf:heap'},
                       {'address': DESTROY, 'argc': 1, 'writes': destroy_writes or []},
                       {'address': FREE, 'argc': 2, 'writes': free_writes or []}]
    return spares(c, [(HEAP_OWNING, 1), (DESTROY, 1), (FREE, 2)])


def finish_cases():
    return [finish_case('present'),
            finish_case('absent', present=False),
            finish_case('present_counted_minus_1', counted=-1),
            # The destruction moves the global: the step still frees the old one and clears it.
            finish_case('destroy_switches_global', destroy_writes=[set_global('sprj2')]),
            # The free sets the global behind the step: the step clears it after the free.
            finish_case('free_sets_global', free_writes=[set_global('sprj2')]),
            finish_case('destroy_writes_counted', destroy_writes=[{'addr': f'buf:step+{COUNTED:#x}', 'bytes': d(9)}])]


def main():
    if len(sys.argv) != 3 or sys.argv[2] not in ADDRESSES:
        print(__doc__, file=sys.stderr)
        return 2
    out = {'init': init_cases, 'init_textures': init_textures_cases, 'wait_textures': wait_cases,
           'load_fonts': fonts_cases, 'init_resources': resources_cases, 'finish': finish_cases}[sys.argv[2]]()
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
