#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Edge cases for the title flow steps (game/menu/title_flow_steps.cpp), for tools/verify.py run.

usage: title_flow_steps_cases.py OUT_DIR init|wait|finish

Every case: the step is a buffer filled with a pattern (so any byte a step writes shows) whose
vtable is invented (slot +0x78 a stub); the owner is the step's own +0xd8, its object pointer is
+0xe0 and its byte +0xe8. Moving on is the count call 0x01de2ca0, a stub compared with the step.

init: the byte at 0x0593e8a0 starts at 0, 1 or 0xff (its neighbours set) and ends at 1. The heap
global (0x05940408) points at an invented allocator whose slot +0x58 is a stub compared with the
allocator, 0xf0 and 8. With memory, the constructor 0x01dc1a90 is a stub compared with the memory
and the low 32 bits of 0; without, it is not called. The owner's set 0x0244f940 is compared with
the owner's address, the low 32 bits of 7 and the memory (or null). The allocator's stub may
clear the byte at 0x0593e8a0 (it is set before the allocation); the constructor's stub may write
the owner's fields (the owner is passed by address).

wait: +0xe0 null (moves on), or an invented object whose slot +0x28 answers in its low byte (1,
0xff, 0x101: done, moves on; 0, 0x100: not done). Not done: the step's slot +0x78 is compared
with the step and the request name (the image address 0x04dc003e) and answers in its low byte (0,
0x100: nothing more). Pending: with +0xe8 nonzero (1, 0x80, 0xff) nothing is sent; with it 0 the
argument's constructor 0x013e3c10 and destructor 0x013e3c60 are stubs (their argument is on the
stack, recorded as such), the object's slot +0x40 is compared with the object, the name, the
argument (its first 16 bytes: the vtable the step stores over the constructor's, then what the
constructor wrote) and the low 32 bits of 0, and +0xe8 ends at 1. Slot +0x78's stub may clear +0xe0
(nothing sent, the byte still set) or switch it to a second object (the request goes to that one);
the constructor's stub may switch the object's slot +0x40 (the slot was read before it).

finish: the owner's release 0x0244fc30 is compared with the owner's address; the state at +0x5c
starts at 0, 2, -1 or 0x7fffffff and ends at -1; the release's stub may write +0x5c (the -1 is
stored after it).

Every case also scripts one spare call per callee, so an unexpected call is recorded instead of
running the real function. The stack guard slot points at an invented guard. Generated fixtures,
not inputs recorded in a game run.
"""
import json
import os
import struct
import sys

ADDRESSES = {'init': '0x01de0230', 'wait': '0x01de02a0', 'finish': '0x01de0390'}

GUARD_GOT = '0x057e3be0'
ADVANCE = '0x01de2ca0'
HAS_REQUEST = '0x00400100'                                         # invented slots, stubbed
IS_DONE, SEND, SEND_OTHER, IS_DONE_OTHER = '0x00400110', '0x00400120', '0x00400130', '0x00400140'
ALLOCATE = '0x00400150'
HEAP = '0x05940408'
STARTED = 0x0593e8a0
CONSTRUCT, OWNER_SET, OWNER_RELEASE = '0x01dc1a90', '0x0244f940', '0x0244fc30'
ARG_CONSTRUCT, ARG_DESTROY = '0x013e3c10', '0x013e3c60'
REQUEST_NAME = '0x04dc003e'

STEP_SIZE = 0xf0
STATE, OWNER, OBJECT, SENT = 0x5c, 0xd8, 0xe0, 0xe8


def case(variant, cid, fill='a5'):
    return {'schema': 1, 'address': ADDRESSES[variant], 'id': cid, 'returns': 'void',
            'buffers': {'step': {'size': STEP_SIZE, 'bytes': fill * STEP_SIZE},
                        'step_vtable': {'size': 0x80, 'bytes': 'e1' * 0x80},
                        'guard': {'size': 0x10, 'bytes': '5a' * 8}},
            'args': {'rdi': 'buf:step'},
            'memory': [{'addr': GUARD_GOT, 'pointer': 'guard'},
                       {'addr': 'buf:step', 'pointer': 'step_vtable'},
                       {'addr': 'buf:step_vtable+0x78', 'guest': HAS_REQUEST}],
            'imports': [], 'stubs': []}


def advance(c):
    c['stubs'].append({'address': ADVANCE, 'argc': 1})


def spares(c, callees=()):
    """One more scripted call per callee (as in text_input_steps_cases.py)."""
    c['stubs'] += [{'address': a, 'argc': n, 'ret': 0} for a, n in [(ADVANCE, 1)] + list(callees)]
    return c


INIT_CALLEES = [(ALLOCATE, 3), (CONSTRUCT, 2), (OWNER_SET, 3)]


def init_case(cid, started=0, allocation=True, allocate_clears=False, construct_writes=(), fill='a5'):
    c = case('init', cid, fill)
    b = c['buffers']
    b['heap'] = {'size': 0x10, 'bytes': '00' * 0x10}
    b['heap_vtable'] = {'size': 0x80, 'bytes': 'e3' * 0x80}
    b['flow_memory'] = {'size': 0xf0, 'bytes': '7d' * 0xf0}
    b['other_object'] = {'size': 0x10, 'bytes': '7e' * 0x10}
    c['memory'] += [{'addr': HEAP, 'pointer': 'heap'},
                    {'addr': 'buf:heap', 'pointer': 'heap_vtable'},
                    {'addr': 'buf:heap_vtable+0x58', 'guest': ALLOCATE},
                    {'addr': hex(STARTED - 1), 'bytes': '96'},
                    {'addr': hex(STARTED), 'bytes': f'{started:02x}'},
                    {'addr': hex(STARTED + 1), 'bytes': '69'}]
    allocate_writes = [{'addr': hex(STARTED), 'bytes': '00'}] if allocate_clears else []
    c['stubs'].append({'address': ALLOCATE, 'argc': 3, 'ret': 'buf:flow_memory' if allocation else 0,
                       'writes': allocate_writes})
    if allocation:
        c['stubs'].append({'address': CONSTRUCT, 'argc': 2, 'argi': [0], 'argu32': [1],
                           'writes': list(construct_writes)})
    c['stubs'].append({'address': OWNER_SET, 'argc': 3, 'argi': [0, 2], 'argu32': [1]})
    advance(c)
    return spares(c, INIT_CALLEES)


def init_cases():
    out = []
    for started in (0x00, 0x01, 0xff):
        out.append(init_case(f'builds_started_{started:02x}', started=started))
    for fill in ('00', 'ff'):
        out.append(init_case(f'builds_fill_{fill}', fill=fill))
    out.append(init_case('allocation_fails', allocation=False))
    out.append(init_case('allocation_fails_started_ff', started=0xff, allocation=False))
    out.append(init_case('allocation_fails_fill_00', allocation=False, fill='00'))
    out.append(init_case('allocate_clears_started', allocate_clears=True))
    out.append(init_case('allocate_clears_started_no_memory', allocation=False, allocate_clears=True))
    out.append(init_case('constructor_writes_owner',
                         construct_writes=[{'addr': f'buf:step+{OBJECT:#x}', 'pointer': 'other_object'},
                                           {'addr': f'buf:step+{SENT:#x}', 'bytes': '01'}]))
    return out


WAIT_CALLEES = [(IS_DONE, 1), (IS_DONE_OTHER, 1), (HAS_REQUEST, 2), (ARG_CONSTRUCT, 1), (SEND, 4),
                (SEND_OTHER, 4), (ARG_DESTROY, 1)]


def wait_case(cid, has_object=True, done=0, pending=1, sent=0, request_writes=(), construct_switches=False,
              neighbour='5c'):
    """done / pending: what slot +0x28 / the step's slot +0x78 answer (only the low byte counts).
    request_writes: 'clear' (+0xe0 to null) or 'switch' (+0xe0 to the second object)."""
    c = case('wait', cid)
    b = c['buffers']
    b['object'] = {'size': 0x10, 'bytes': '00' * 0x10}
    b['object_vtable'] = {'size': 0x50, 'bytes': 'e4' * 0x50}
    b['other_object'] = {'size': 0x10, 'bytes': '00' * 0x10}
    b['other_vtable'] = {'size': 0x50, 'bytes': 'e5' * 0x50}
    c['memory'] += [{'addr': 'buf:object', 'pointer': 'object_vtable'},
                    {'addr': 'buf:object_vtable+0x28', 'guest': IS_DONE},
                    {'addr': 'buf:object_vtable+0x40', 'guest': SEND},
                    {'addr': 'buf:other_object', 'pointer': 'other_vtable'},
                    {'addr': 'buf:other_vtable+0x28', 'guest': IS_DONE_OTHER},
                    {'addr': 'buf:other_vtable+0x40', 'guest': SEND_OTHER},
                    {'addr': f'buf:step+{SENT - 1:#x}', 'bytes': neighbour},
                    {'addr': f'buf:step+{SENT:#x}', 'bytes': f'{sent:02x}'},
                    {'addr': f'buf:step+{SENT + 1:#x}', 'bytes': neighbour}]
    obj = f'buf:step+{OBJECT:#x}'
    c['memory'].append({'addr': obj, 'pointer': 'object'} if has_object else {'addr': obj, 'bytes': '00' * 8})
    if not has_object:
        advance(c)
        return spares(c, WAIT_CALLEES)
    c['stubs'].append({'address': IS_DONE, 'argc': 1, 'ret': hex(done)})
    if done & 0xff:
        advance(c)
        return spares(c, WAIT_CALLEES)
    writes = []
    target = 'object'
    if 'clear' in request_writes:
        writes.append({'addr': obj, 'bytes': '00' * 8})
        target = None
    if 'switch' in request_writes:
        writes.append({'addr': obj, 'pointer': 'other_object'})
        target = 'other_object'
    c['stubs'].append({'address': HAS_REQUEST, 'argc': 2, 'ret': hex(pending), 'writes': writes})
    if pending & 0xff and sent == 0 and target is not None:
        construct_writes = [{'arg': 0, 'offset': 0, 'bytes': 'c1' * 16}]
        if construct_switches:
            construct_writes.append({'addr': 'buf:object_vtable+0x40', 'guest': SEND_OTHER})
        c['stubs'].append({'address': ARG_CONSTRUCT, 'argc': 1, 'writes': construct_writes})
        c['stubs'].append({'address': SEND if target == 'object' else SEND_OTHER, 'argc': 4, 'argi': [0, 1, 2],
                           'argu32': [3], 'argmem': [{'arg': 2, 'size': 16}]})
        c['stubs'].append({'address': ARG_DESTROY, 'argc': 1})
    return spares(c, WAIT_CALLEES)


def wait_cases():
    out = [wait_case('no_object', has_object=False),
           wait_case('no_object_sent_00', has_object=False, sent=0, neighbour='ff')]
    for done in (0x1, 0xff, 0x101):
        out.append(wait_case(f'done_{done:x}', done=done))
    for done in (0x0, 0x100):
        for neighbour in ('00', 'ff'):
            out.append(wait_case(f'not_done_{done:x}_sends_next_{neighbour}', done=done, neighbour=neighbour))
    for pending in (0x0, 0x100):
        out.append(wait_case(f'not_pending_{pending:x}', pending=pending))
    out.append(wait_case('pending_ff_sends', pending=0xff))
    for sent in (0x01, 0x80, 0xff):
        out.append(wait_case(f'already_sent_{sent:02x}', sent=sent))
    out.append(wait_case('request_slot_clears_object', request_writes=('clear',)))
    out.append(wait_case('request_slot_clears_object_already_sent', sent=1, request_writes=('clear',)))
    out.append(wait_case('request_slot_switches_object', request_writes=('switch',)))
    out.append(wait_case('constructor_switches_send_slot', construct_switches=True))
    # The send clears the sent byte: the 1 is stored after it.
    c = wait_case('send_clears_sent')
    next(s for s in c['stubs'] if s['address'] == SEND).setdefault('writes', []).append(
        {'addr': f'buf:step+{SENT:#x}', 'bytes': '00'})
    out.append(c)
    return out


def finish_case(cid, state, release_writes=()):
    c = case('finish', cid)
    c['memory'].append({'addr': f'buf:step+{STATE:#x}', 'bytes': struct.pack('<i', state).hex()})
    c['stubs'].append({'address': OWNER_RELEASE, 'argc': 1, 'writes': list(release_writes)})
    return spares(c, [(OWNER_RELEASE, 1)])


def finish_cases():
    out = [finish_case(f'state_{state & 0xffffffff:x}', state) for state in (0, 2, -1, 0x7fffffff)]
    out.append(finish_case('release_writes_state', 3,
                           [{'addr': f'buf:step+{STATE:#x}', 'bytes': struct.pack('<i', 5).hex()}]))
    out.append(finish_case('release_writes_neighbours', 3,
                           [{'addr': f'buf:step+{STATE - 4:#x}', 'bytes': '11' * 4},
                            {'addr': f'buf:step+{STATE + 4:#x}', 'bytes': '22' * 4}]))
    return out


def main():
    if len(sys.argv) != 3 or sys.argv[2] not in ADDRESSES:
        print(__doc__, file=sys.stderr)
        return 2
    out = {'init': init_cases, 'wait': wait_cases, 'finish': finish_cases}[sys.argv[2]]()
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
