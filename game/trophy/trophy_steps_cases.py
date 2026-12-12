#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Edge cases for the trophy steps (game/trophy/trophy_steps.cpp), for tools/verify.py run.

usage: trophy_steps_cases.py OUT_DIR begin|context|handle|thread|wait

Every case: the step is a buffer whose +0xc8 points at an invented trophy object (filled with a
pattern, so any byte a step writes shows); the object's +0x38 points at an invented step machine
whose vtable's slot +0x38 is a stub, and the count call (0x02426030) is a stub compared with the
machine. Moving on is the count, then the slot, each on the machine read at that moment.

begin: moving on alone; the count's stub switching +0x38 to a second machine (the slot must go to
the machine read after the count) or switching the step's +0xc8 to a second object (the object is
read once, before the count).

context: sceUserServiceGetInitialUser writes the user id (0, 1, 0x7fffffff, 0x80000000, -1) and
answers 0 or an error; sceNpTrophyCreateContext is compared with the address of +0x44, the user id
(low 32 bits), the service label (low 32 bits) and the options, writes a context id and answers 0
or an error. Both answers are ignored. A failing user call still writes an id here: a failure
that writes nothing would pass an uninitialized stack word on both sides, which cannot be
compared. The context call's write may also switch +0x38 to a second machine placed at a fixed
address (the machine is read after the calls).

handle: sceNpTrophyCreateHandle is compared with the address of +0x48, writes a handle id and
answers 0 or an error (ignored); its write may switch +0x38 the same way.

thread: the heap global (0x05940408) points at an invented allocator whose slot +0x58 is a stub
compared with the allocator, 0xc8 and 8. +0x50 already set (any nonzero value: nothing is built);
null with the allocation giving memory (the constructor 0x0248afe0 is a stub compared with the
memory, the object, 0x4000, 0x30, the thread name and 0x400; the start 0x0248b9e0 with the
memory); null with the allocation failing (nothing built, +0x50 stored as null: the allocation's
stub writes a pointer there first, so the store shows). The constructor's stub may write +0x50 (the
store comes after it), and the start's stub may write +0x50 or switch +0x38.

wait: the object's event at +0x58 has an invented vtable: slot +0x18 (the wait, compared with the
event and the low 32 bits of -1) and slot +0x28 (compared with the event). The done byte (+0x71)
is 0, 1, 0x80 or 0xff, with the bytes beside it set; the wait's stub may change it (the step reads
it after the wait) and slot +0x28's stub may change it (read before: no effect); the wait's stub
may swap the event's vtable (the second call goes through the vtable read again).

Every case also scripts one spare call per callee, so an unexpected call is recorded instead of
running the real function. The stack guard slot points at an invented guard. Generated fixtures,
not inputs recorded in a game run.
"""
import json
import os
import struct
import sys

ADDRESSES = {'begin': '0x024204c0', 'context': '0x024204f0', 'handle': '0x02420560', 'thread': '0x02420590',
             'wait': '0x02420630'}

GUARD_GOT = '0x057e3be0'
COUNT = '0x02426030'
MACHINE_SLOT, MACHINE2_SLOT = '0x00400100', '0x00400110'          # invented slots, stubbed
WAIT, SLOT_28, SLOT_28_OTHER = '0x00400120', '0x00400130', '0x00400140'
ALLOCATE = '0x00400150'
HEAP = '0x05940408'
CONSTRUCT, START = '0x0248afe0', '0x0248b9e0'

TROPHY_SIZE = 0x80
MACHINE, CONTEXT, HANDLE, THREAD, EVENT, DONE = 0x38, 0x44, 0x48, 0x50, 0x58, 0x71
OK, ERROR = 0, 0x80551600   # an error-shaped answer (bit 31 set); its value is not looked at


def u32(v):
    return struct.pack('<I', v & 0xffffffff).hex()


def case(variant, cid, fill='a5'):
    c = {'schema': 1, 'address': ADDRESSES[variant], 'id': cid, 'returns': 'void',
         'buffers': {'step': {'size': 0xd0, 'bytes': '3c' * 0xd0},
                     'trophy': {'size': TROPHY_SIZE, 'bytes': fill * TROPHY_SIZE},
                     'other_trophy': {'size': TROPHY_SIZE, 'bytes': '6e' * TROPHY_SIZE},
                     'machine': {'size': 0x10, 'bytes': '00' * 0x10},
                     'machine_vtable': {'size': 0x40, 'bytes': 'e1' * 0x40},
                     'machine2': {'size': 0x10, 'bytes': '00' * 0x10},
                     'machine2_vtable': {'size': 0x40, 'bytes': 'e2' * 0x40},
                     'guard': {'size': 0x10, 'bytes': '5a' * 8}},
         'args': {'rdi': 'buf:step'},
         'memory': [{'addr': GUARD_GOT, 'pointer': 'guard'},
                    {'addr': 'buf:step+0xc8', 'pointer': 'trophy'},
                    {'addr': f'buf:trophy+{MACHINE:#x}', 'pointer': 'machine'},
                    {'addr': f'buf:other_trophy+{MACHINE:#x}', 'pointer': 'machine2'},
                    {'addr': 'buf:machine', 'pointer': 'machine_vtable'},
                    {'addr': 'buf:machine_vtable+0x38', 'guest': MACHINE_SLOT},
                    {'addr': 'buf:machine2', 'pointer': 'machine2_vtable'},
                    {'addr': 'buf:machine2_vtable+0x38', 'guest': MACHINE2_SLOT}],
         'imports': [], 'stubs': []}
    return c


def advance(c, count_writes=(), on_machine2=False):
    """The count (compared with the machine) and the machine's slot +0x38."""
    c['stubs'].append({'address': COUNT, 'argc': 1, 'writes': list(count_writes)})
    c['stubs'].append({'address': MACHINE2_SLOT if on_machine2 else MACHINE_SLOT, 'argc': 1})


def spares(c, callees=()):
    """One more scripted call per callee (as in text_input_steps_cases.py)."""
    base = [(COUNT, 1), (MACHINE_SLOT, 1), (MACHINE2_SLOT, 1)]
    c['stubs'] += [{'address': a, 'argc': n, 'ret': 0} for a, n in base + list(callees)]
    return c


SWITCH_MACHINE = {'addr': f'buf:trophy+{MACHINE:#x}', 'pointer': 'machine2'}
# Import writes are bytes only, so a case where an import switches +0x38 places the second machine
# at a fixed address in the guest mapping window (as hk_ai_frame_update_cases.py places its
# buffers) and the import writes that address.
MACHINE2_ORIGIN = 0x3000100000


def place_machine2(c):
    c['buffers']['machine2']['origin'] = hex(MACHINE2_ORIGIN)
    c['buffers']['machine2_vtable']['origin'] = hex(MACHINE2_ORIGIN + 0x40)


def switch_through(arg_offset):
    """An import write through its first argument (which points at +arg_offset of the object) that
    stores the second machine's fixed address into +0x38."""
    return {'arg': 0, 'offset': MACHINE - arg_offset, 'bytes': struct.pack('<Q', MACHINE2_ORIGIN).hex()}


def begin_cases():
    out = []
    for fill in ('00', 'a5', 'ff'):
        c = case('begin', f'moves_on_fill_{fill}', fill)
        advance(c)
        out.append(spares(c))
    c = case('begin', 'count_switches_machine')
    advance(c, [SWITCH_MACHINE], on_machine2=True)
    out.append(spares(c))
    c = case('begin', 'count_switches_object')
    advance(c, [{'addr': 'buf:step+0xc8', 'pointer': 'other_trophy'}])
    out.append(spares(c))
    return out


def context_case(cid, user, user_answer, context_answer, switch=False, fill='a5'):
    c = case('context', cid, fill)
    c['imports'] = [
        {'name': 'sceUserServiceGetInitialUser', 'argc': 1, 'ret': hex(user_answer),
         'writes': [{'arg': 0, 'offset': 0, 'bytes': u32(user)}]},
        {'name': 'sceNpTrophyCreateContext', 'argc': 4, 'argi': [0, 3], 'argu32': [1, 2], 'ret': hex(context_answer),
         'writes': [{'arg': 0, 'offset': 0, 'bytes': u32(0x1d000000 + (user & 0xff))}] +
                   ([switch_through(CONTEXT)] if switch else [])}]
    if switch:
        place_machine2(c)
    advance(c, on_machine2=switch)
    return spares(c)


def context_cases():
    out = []
    for user in (0, 1, 0x7fffffff, 0x80000000, 0xffffffff):
        out.append(context_case(f'user_{user:x}', user, OK, OK))
    out.append(context_case('user_call_fails', 0x10000001, ERROR, OK))
    out.append(context_case('context_call_fails', 0x10000001, OK, ERROR))
    out.append(context_case('both_calls_fail', 0x10000001, ERROR, ERROR))
    out.append(context_case('context_call_switches_machine', 0x10000001, OK, OK, switch=True))
    for fill in ('00', 'ff'):
        out.append(context_case(f'user_1_fill_{fill}', 1, OK, OK, fill=fill))
    return out


def handle_case(cid, answer, switch=False, fill='a5'):
    c = case('handle', cid, fill)
    c['imports'] = [{'name': 'sceNpTrophyCreateHandle', 'argc': 1, 'ret': hex(answer),
                     'writes': [{'arg': 0, 'offset': 0, 'bytes': u32(0x2e000001)}] +
                               ([switch_through(HANDLE)] if switch else [])}]
    if switch:
        place_machine2(c)
    advance(c, on_machine2=switch)
    return spares(c)


def handle_cases():
    out = [handle_case('creates', OK), handle_case('call_fails', ERROR),
           handle_case('call_switches_machine', OK, switch=True)]
    for fill in ('00', 'ff'):
        out.append(handle_case(f'creates_fill_{fill}', OK, fill=fill))
    return out


THREAD_CALLEES = [(ALLOCATE, 3), (CONSTRUCT, 6), (START, 1)]


def thread_case(cid, existing=None, allocation=True, construct_writes=(), start_writes=(), fill='a5'):
    """existing: what +0x50 holds (None: null, 'buf': a pointer, or a number). allocation: whether
    the allocator gives memory."""
    c = case('thread', cid, fill)
    b = c['buffers']
    b['heap'] = {'size': 0x10, 'bytes': '00' * 0x10}
    b['heap_vtable'] = {'size': 0x80, 'bytes': 'e3' * 0x80}
    b['thread_memory'] = {'size': 0xc8, 'bytes': '7d' * 0xc8}
    b['old_thread'] = {'size': 0x10, 'bytes': '7e' * 0x10}
    b['other_thread'] = {'size': 0x10, 'bytes': '7f' * 0x10}
    c['memory'] += [{'addr': HEAP, 'pointer': 'heap'},
                    {'addr': 'buf:heap', 'pointer': 'heap_vtable'},
                    {'addr': 'buf:heap_vtable+0x58', 'guest': ALLOCATE}]
    slot = f'buf:trophy+{THREAD:#x}'
    if existing is None:
        c['memory'].append({'addr': slot, 'bytes': '00' * 8})
    elif existing == 'buf':
        c['memory'].append({'addr': slot, 'pointer': 'old_thread'})
    else:
        c['memory'].append({'addr': slot, 'bytes': struct.pack('<Q', existing).hex()})
    switched = any(w is SWITCH_MACHINE for w in start_writes)
    if existing is None:
        if allocation:
            c['stubs'].append({'address': ALLOCATE, 'argc': 3, 'ret': 'buf:thread_memory'})
            c['stubs'].append({'address': CONSTRUCT, 'argc': 6, 'writes': list(construct_writes)})
            c['stubs'].append({'address': START, 'argc': 1, 'writes': list(start_writes)})
        else:
            c['stubs'].append({'address': ALLOCATE, 'argc': 3, 'ret': 0,
                               'writes': [{'addr': slot, 'pointer': 'other_thread'}]})
    advance(c, on_machine2=switched)
    return spares(c, THREAD_CALLEES)


def thread_cases():
    slot = f'buf:trophy+{THREAD:#x}'
    out = []
    for fill in ('00', 'a5', 'ff'):
        out.append(thread_case(f'builds_fill_{fill}', fill=fill))
    out.append(thread_case('allocation_fails', allocation=False))
    out.append(thread_case('allocation_fails_fill_00', allocation=False, fill='00'))
    out.append(thread_case('already_built', existing='buf'))
    for value in (1, 0x8000000000000000, 0xffffffffffffffff):
        out.append(thread_case(f'already_set_{value:x}', existing=value))
    out.append(thread_case('constructor_writes_slot', construct_writes=[{'addr': slot, 'pointer': 'other_thread'}]))
    out.append(thread_case('start_writes_slot', start_writes=[{'addr': slot, 'pointer': 'other_thread'}]))
    out.append(thread_case('start_switches_machine', start_writes=[SWITCH_MACHINE]))
    return out


def wait_case(cid, done, wait_sets=None, slot_sets=None, swap_vtable=False, neighbour='5c'):
    c = case('wait', cid)
    b = c['buffers']
    b['event_vtable'] = {'size': 0x30, 'bytes': 'e4' * 0x30}
    b['other_event_vtable'] = {'size': 0x30, 'bytes': 'e5' * 0x30}
    c['memory'] += [{'addr': f'buf:trophy+{EVENT:#x}', 'pointer': 'event_vtable'},
                    {'addr': 'buf:event_vtable+0x18', 'guest': WAIT},
                    {'addr': 'buf:event_vtable+0x28', 'guest': SLOT_28},
                    {'addr': 'buf:other_event_vtable+0x18', 'guest': WAIT},
                    {'addr': 'buf:other_event_vtable+0x28', 'guest': SLOT_28_OTHER},
                    {'addr': f'buf:trophy+{DONE - 1:#x}', 'bytes': neighbour},
                    {'addr': f'buf:trophy+{DONE:#x}', 'bytes': f'{done:02x}'},
                    {'addr': f'buf:trophy+{DONE + 1:#x}', 'bytes': neighbour}]
    wait_writes = []
    if wait_sets is not None:
        wait_writes.append({'addr': f'buf:trophy+{DONE:#x}', 'bytes': f'{wait_sets:02x}'})
    if swap_vtable:
        wait_writes.append({'addr': f'buf:trophy+{EVENT:#x}', 'pointer': 'other_event_vtable'})
    slot_writes = []
    if slot_sets is not None:
        slot_writes.append({'addr': f'buf:trophy+{DONE:#x}', 'bytes': f'{slot_sets:02x}'})
    c['stubs'].append({'address': WAIT, 'argc': 2, 'argi': [0], 'argu32': [1], 'writes': wait_writes})
    c['stubs'].append({'address': SLOT_28_OTHER if swap_vtable else SLOT_28, 'argc': 1, 'writes': slot_writes})
    read = done if wait_sets is None else wait_sets
    if read != 0:
        advance(c)
    return spares(c, [(WAIT, 2), (SLOT_28, 1), (SLOT_28_OTHER, 1)])


def wait_cases():
    out = []
    for done in (0x00, 0x01, 0x80, 0xff):
        for neighbour in ('00', 'ff'):
            out.append(wait_case(f'done_{done:02x}_next_{neighbour}', done, neighbour=neighbour))
    out.append(wait_case('wait_sets_done', 0, wait_sets=1))
    out.append(wait_case('wait_clears_done', 1, wait_sets=0))
    out.append(wait_case('slot_sets_done_after_read', 0, slot_sets=1))
    out.append(wait_case('slot_clears_done_after_read', 1, slot_sets=0))
    out.append(wait_case('wait_swaps_vtable_done', 1, swap_vtable=True))
    out.append(wait_case('wait_swaps_vtable_not_done', 0, swap_vtable=True))
    return out


def main():
    if len(sys.argv) != 3 or sys.argv[2] not in ADDRESSES:
        print(__doc__, file=sys.stderr)
        return 2
    out = {'begin': begin_cases, 'context': context_cases, 'handle': handle_cases, 'thread': thread_cases,
           'wait': wait_cases}[sys.argv[2]]()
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
