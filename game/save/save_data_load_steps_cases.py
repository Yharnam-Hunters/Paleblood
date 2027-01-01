#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Edge cases for the SprjSaveDataLoadStepForNotTitleFlow steps (game/save/save_data_load_steps.cpp),
for tools/verify.py run.

usage: save_data_load_steps_cases.py OUT_DIR select_storage|wait_storage|load_slot|next_slot|load_options

The step is an invented buffer (filled with a pattern, so a field written by mistake shows). The
FrpgSaveLoadMan getter (0x01c315e0) answers one of two invented managers. The storage heap (global
0x05940438, its allocate slot +0x58), the user list getter (0x0255acf0, answering an invented owner
whose +0x30 points at the sentinel of an invented ring of user nodes), the storage constructor
(0x02c39750, its user id compared through the pointer), the storage state (0x01c33200), the load
start (0x01c31e90), the poll (0x01c32520), the engine loads check (0x01ee9b40) and the step's next
(0x01dc8190) and go to (0x01dc80a0) are scripted stubs compared in order with their arguments. The
slot global (0x05977f70) and the load state object (global 0x05956678, an invented buffer with the
state word at +0x1554 and the level byte at +0x1751) are set per case; a stub may change the slot,
the manager's storage or the load state global, so the reads that come after each call show.

select_storage: storage present, or built with an empty, one-user and two-user list, or the
allocation failing. wait_storage: storage answers. load_slot: loads busy, slots around 9, the load
starting or not. next_slot: slots before the raise. load_options: the state word, the start's
answer, the level byte around 100 and every poll answer.

Every case also scripts spare calls per callee, so a call that should not happen is recorded instead
of running the real function. Generated fixtures, not inputs recorded in a game run.
"""
import json
import os
import struct
import sys

ADDRESSES = {'select_storage': '0x01dc51d0', 'wait_storage': '0x01dc52a0', 'load_slot': '0x01dc52f0',
             'next_slot': '0x01dc54d0', 'load_options': '0x01dc5500'}

MANAGER, STATE, START, POLL = '0x01c315e0', '0x01c33200', '0x01c31e90', '0x01c32520'
NEXT, GO_TO, LOADS_IDLE = '0x01dc8190', '0x01dc80a0', '0x01ee9b40'
USERS, CONSTRUCT = '0x0255acf0', '0x02c39750'
SLOT, LOAD_GLOBAL, HEAP_GLOBAL = '0x05977f70', '0x05956678', '0x05940438'
ALLOCATE = '0x00500100'   # invented slot target

STEP_SIZE = 0x60
STORAGE_AT = 0x28
LOAD_SIZE, LOAD_STATE, LOAD_LEVEL = 0x1760, 0x1554, 0x1751
LAST_CHARACTER_SLOT, OPTION_SLOT = 9, 10   # the slots as save_data_load_step.h names them
LOAD_OPTION, FINISH, LOAD_SAVE = 6, 8, 3


def q(v):
    return struct.pack('<Q', v & 0xffffffffffffffff).hex()


def d(v):
    return struct.pack('<i', v).hex()


def base(variant, cid):
    return {'schema': 1, 'address': ADDRESSES[variant], 'id': cid, 'returns': 'void',
            'buffers': {'step': {'size': STEP_SIZE, 'bytes': 'a7' * STEP_SIZE}},
            'args': {'rdi': 'buf:step'}, 'memory': [], 'imports': [], 'stubs': []}


def managers(c, storage=False):
    """Two managers; the first one's storage at +0x28 is an invented object or null."""
    b, m = c['buffers'], c['memory']
    for name, fill in (('mgr', '5a'), ('mgr2', '5b')):
        b[name] = {'size': 0x30, 'bytes': fill * 0x30}
        m.append({'addr': f'buf:{name}+{STORAGE_AT:#x}', 'bytes': q(0)})
    b['old_storage'] = {'size': 0x20, 'bytes': '6c' * 0x20}
    if storage:
        m.append({'addr': f'buf:mgr+{STORAGE_AT:#x}', 'pointer': 'old_storage'})


def manager(which='mgr', writes=None):
    return {'address': MANAGER, 'argc': 0, 'ret': f'buf:{which}', 'writes': writes or []}


def next_call(writes=None):
    return {'address': NEXT, 'argc': 1, 'writes': writes or []}


def go_to(index):
    return {'address': GO_TO, 'argc': 2, 'argi': [0], 'argu32': [1]}


def slot(value):
    return {'addr': SLOT, 'bytes': d(value)}


def spares(c):
    c['stubs'] += [manager('mgr2'), {'address': STATE, 'argc': 1, 'ret': 0},
                   {'address': START, 'argc': 3, 'argi': [0], 'argu32': [1, 2], 'ret': 0},
                   {'address': POLL, 'argc': 3, 'argi': [0], 'argu32': [1, 2], 'ret': 0},
                   {'address': LOADS_IDLE, 'argc': 0, 'ret': 0},
                   {'address': USERS, 'argc': 0, 'ret': 'buf:owner'},
                   {'address': CONSTRUCT, 'argc': 2, 'argi': [0], 'argmem': [{'arg': 1, 'size': 4}]},
                   {'address': ALLOCATE, 'argc': 3, 'ret': 0},
                   next_call(), go_to(0)]
    b = c['buffers']
    if 'owner' not in b:
        b['owner'] = {'size': 0x40, 'bytes': '00' * 0x40}
        b['sentinel'] = {'size': 0x18, 'bytes': '00' * 0x18}
        c['memory'] += [{'addr': 'buf:owner+0x30', 'pointer': 'sentinel'},
                        {'addr': 'buf:sentinel', 'pointer': 'sentinel'}]
    return c


# ---- select_storage ------------------------------------------------------------------------------

def select_case(cid, present=False, allocation=True, users=(0x1234,), allocate_writes=None,
                users_writes=None, construct_writes=None, manager_writes=None):
    """users: the ids of the nodes in the ring, in order (empty: the sentinel points at itself)."""
    c = base('select_storage', cid)
    b, m = c['buffers'], c['memory']
    managers(c, storage=present)
    b['heap'] = {'size': 0x10, 'bytes': '00' * 0x10}
    b['heap_vtable'] = {'size': 0x80, 'bytes': 'e7' * 0x80}
    b['storage'] = {'size': 0x20, 'bytes': 'c4' * 0x20}
    m += [{'addr': HEAP_GLOBAL, 'pointer': 'heap'}, {'addr': 'buf:heap', 'pointer': 'heap_vtable'},
          {'addr': 'buf:heap_vtable+0x58', 'guest': ALLOCATE}]
    b['owner'] = {'size': 0x40, 'bytes': '3e' * 0x40}
    b['sentinel'] = {'size': 0x18, 'bytes': '3f' * 0x18}
    m.append({'addr': 'buf:owner+0x30', 'pointer': 'sentinel'})
    ring = ['sentinel'] + [f'user{i}' for i in range(len(users))]
    for i, uid in enumerate(users):
        b[f'user{i}'] = {'size': 0x18, 'bytes': f'{0x70 + i:02x}' * 0x18}
        m.append({'addr': f'buf:user{i}+0x10', 'bytes': d(uid)})
    for i, name in enumerate(ring):
        m.append({'addr': f'buf:{name}', 'pointer': ring[(i + 1) % len(ring)]})
    c['stubs'].append(manager(writes=manager_writes))
    if not present:
        c['stubs'].append({'address': ALLOCATE, 'argc': 3, 'ret': 'buf:storage' if allocation else 0,
                           'writes': allocate_writes or []})
        if allocation:
            c['stubs'] += [{'address': USERS, 'argc': 0, 'ret': 'buf:owner', 'writes': users_writes or []},
                           {'address': CONSTRUCT, 'argc': 2, 'argi': [0], 'argmem': [{'arg': 1, 'size': 4}],
                            'writes': construct_writes or []}]
    c['stubs'].append(next_call())
    return spares(c)


def set_storage(name='old_storage'):
    return {'addr': f'buf:mgr+{STORAGE_AT:#x}', 'pointer': name}


def select_cases():
    return [select_case('storage_present', present=True),
            select_case('built_one_user'),
            select_case('built_empty_list', users=()),
            select_case('built_two_users', users=(7, 8)),
            select_case('built_user_0', users=(0,)),
            select_case('built_user_minus_2', users=(-2,)),
            select_case('allocation_fails', allocation=False),
            # The allocation stores a storage behind the step: the step still stores null.
            select_case('allocation_fails_storage_set_meanwhile', allocation=False,
                        allocate_writes=[set_storage()]),
            # The user list getter stores a storage behind the step: the step stores its own after.
            select_case('users_set_storage', users_writes=[set_storage()]),
            select_case('construct_sets_storage', construct_writes=[set_storage()]),
            # The list changes during the allocation: the step reads it only afterwards.
            select_case('allocation_empties_list',
                        allocate_writes=[{'addr': 'buf:sentinel', 'pointer': 'sentinel'}])]


# ---- wait_storage --------------------------------------------------------------------------------

def wait_case(cid, answer):
    c = base('wait_storage', cid)
    managers(c)
    c['stubs'] += [manager(), {'address': STATE, 'argc': 1, 'ret': answer}]
    if answer == 0:
        c['stubs'].append(next_call())
    elif answer != 1:
        c['stubs'].append(go_to(FINISH))
    return spares(c)


def wait_cases():
    return [wait_case(f'answer_{a}'.replace('-', 'minus_'), a) for a in (0, 1, 2, -1, 0x7fffffff)]


# ---- load_slot -----------------------------------------------------------------------------------

def load_case(cid, value, idle=True, started=True, manager_writes=None, start_writes=None):
    c = base('load_slot', cid)
    managers(c)
    c['memory'].append(slot(value))
    c['stubs'].append({'address': LOADS_IDLE, 'argc': 0, 'ret': 1 if idle else 0})
    if not idle:
        c['stubs'].append(go_to(LOAD_OPTION))
    elif value > LAST_CHARACTER_SLOT:
        c['stubs'].append(go_to(FINISH))
    else:
        c['stubs'] += [manager(writes=manager_writes),
                       {'address': START, 'argc': 3, 'argi': [0], 'argu32': [1, 2], 'ret': 1 if started else 0,
                        'writes': start_writes or []}]
        c['stubs'].append(next_call() if started else go_to(FINISH))
    return spares(c)


def load_cases():
    return [load_case('loads_busy', 0, idle=False),
            load_case('loads_busy_slot_10', OPTION_SLOT, idle=False),
            load_case('slot_0', 0),
            load_case('slot_9', LAST_CHARACTER_SLOT),
            load_case('slot_10', OPTION_SLOT),
            load_case('slot_minus_1', -1),
            load_case('slot_min', -0x80000000),
            load_case('slot_max', 0x7fffffff),
            load_case('slot_3_not_started', 3, started=False),
            load_case('slot_9_not_started', LAST_CHARACTER_SLOT, started=False),
            # The getter moves the slot: the load starts with the slot read after it.
            load_case('manager_moves_slot', 4, manager_writes=[slot(OPTION_SLOT)]),
            load_case('start_moves_slot', 5, start_writes=[slot(1)])]


# ---- next_slot -----------------------------------------------------------------------------------

def next_case(cid, value):
    c = base('next_slot', cid)
    managers(c)
    c['memory'].append(slot(value))
    c['stubs'].append(next_call() if value + 1 > LAST_CHARACTER_SLOT else go_to(LOAD_SAVE))
    return spares(c)


def next_cases():
    return [next_case(f'slot_{v}'.replace('-', 'minus_'), v)
            for v in (0, LAST_CHARACTER_SLOT - 1, LAST_CHARACTER_SLOT, OPTION_SLOT, -1, -2, 0x7ffffffe)]


# ---- load_options --------------------------------------------------------------------------------

def options_case(cid, state, level=100, started=None, answer=None, start_switches=False,
                 poll_switches=False, manager_switches=False, level2=None):
    """started: the start's answer (state 0 only). answer: the poll's answer (None: no poll expected).
    start_switches / poll_switches: that stub points the load global at the second object (whose
    level is level2) before the step reads it again."""
    c = base('load_options', cid)
    b, m = c['buffers'], c['memory']
    managers(c)
    for name, fill, lv in (('load', '4a', level), ('load2', '4b', level if level2 is None else level2)):
        b[name] = {'size': LOAD_SIZE, 'bytes': fill * LOAD_SIZE}
        m += [{'addr': f'buf:{name}+{LOAD_STATE:#x}', 'bytes': d(state)},
              {'addr': f'buf:{name}+{LOAD_LEVEL:#x}', 'bytes': f'{lv:02x}'}]
    m.append({'addr': LOAD_GLOBAL, 'pointer': 'load'})
    switch = [{'addr': LOAD_GLOBAL, 'pointer': 'load2'}]
    if state == 0:
        c['stubs'] += [manager(),
                       {'address': START, 'argc': 3, 'argi': [0], 'argu32': [1, 2], 'ret': 1 if started else 0,
                        'writes': switch if start_switches else []}]
        if started:
            c['stubs'].append(next_call())
            return spares(c)
    if answer is not None:
        c['stubs'] += [manager(writes=switch if manager_switches else []),
                       {'address': POLL, 'argc': 3, 'argi': [0], 'argu32': [1, 2], 'ret': answer,
                        'writes': switch if poll_switches else []}]
    return spares(c)


def options_cases():
    out = [options_case('idle_started', 0, started=True),
           options_case('idle_started_level_0', 0, level=0, started=True),
           options_case('idle_not_started_level_99', 0, level=99, started=False),
           options_case('busy_level_99', 5, level=99),
           options_case('busy_level_0', 2, level=0),
           options_case('busy_level_ff_poll_busy', 5, level=0xff, answer=1),
           # The start moves the global: the state word lands on the new object.
           options_case('idle_started_start_switches', 0, started=True, start_switches=True),
           # The start moves the global to an object below the level: no poll, state 3 on it.
           options_case('idle_not_started_switch_below', 0, level=100, started=False, start_switches=True,
                        level2=99),
           options_case('idle_not_started_switch_above', 0, level=99, started=False, start_switches=True,
                        level2=100, answer=0),
           # The poll moves the global: the step reads it again before writing. Both objects start in
           # state 5, so the 3 of a finished poll shows on whichever object it lands.
           options_case('busy_poll_done_switches', 5, answer=0, poll_switches=True),
           options_case('busy_poll_other_switches', 3, answer=4, poll_switches=True),
           # The getter moves the global: the level was read before it.
           options_case('busy_manager_switches', 5, answer=0, manager_switches=True, level2=0)]
    for st in (0, 7):
        for a in (-1, 0, 1, 2, 3, 4, 9, 10):
            name = f'state_{st}_poll_{a}'.replace('-', 'minus_')
            out.append(options_case(name, st, started=False if st == 0 else None, answer=a))
    return out


def main():
    if len(sys.argv) != 3 or sys.argv[2] not in ADDRESSES:
        print(__doc__, file=sys.stderr)
        return 2
    out = {'select_storage': select_cases, 'wait_storage': wait_cases, 'load_slot': load_cases,
           'next_slot': next_cases, 'load_options': options_cases}[sys.argv[2]]()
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
