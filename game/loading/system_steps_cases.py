#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Edge cases for four SprjSystemStep steps (game/loading/system_steps.cpp), for tools/verify.py run.

usage: system_steps_cases.py OUT_DIR phase2|phase4|game_flow|finish

The step object is an invented buffer, filled with a pattern so a field written by mistake shows.
Every callee and every vtable slot is a scripted stub compared in order with its arguments, and each
one has spare calls, so a call that should not happen is recorded instead of running the real
function. Moving on is the count call 0x0241fb70.

phase2: the graphics manager missing, its byte at +0x80 off and on with its neighbours the other
way, and a count that writes the done byte.

phase4: each singleton missing; FaceGenMan stored by its report or still missing; both answers in
their low byte; a first check that stores or clears CSEntryfilelistRepository.

game_flow: no object; both slots' answers in their low byte; the sent byte; slots that change what
is read after them; the argument compared by its first 16 bytes (the vtable the step stores over the
constructor's, then what the constructor wrote).

finish: the record there, missing, and changed by what runs before each read of it; a release that
switches the embedded object's vtable; calls that write the state.

Generated fixtures, not inputs recorded in a game run.
"""
import json
import os
import struct
import sys

ADDRESSES = {'phase2': '0x0241b710', 'phase4': '0x0241c0f0', 'game_flow': '0x0241c310', 'finish': '0x0241cba0'}

COUNT, FATAL = '0x0241fb70', '0x024b55b0'
FACE_GEN_READY, BOOT_FILE_READY = '0x01c4ada0', '0x01dcceb0'
ARG_CONSTRUCT, ARG_DESTROY = '0x013e3c10', '0x013e3c60'
OWNER_RELEASE, RECORD_TEARDOWN, HEAP_OWNING = '0x0244fc30', '0x024333f0', '0x0247b720'
GRAPHICS, FACE_GEN, REPOSITORY, RECORD = '0x05940190', '0x0593d730', '0x0593e8c0', '0x059404f0'
STACK_GUARD_SLOT = '0x057e3be0'   # the import slot that points at the stack guard
# Invented slot targets.
HAS_REQUEST, HAS_REQUEST_2 = '0x00500100', '0x00500110'
IS_DONE, SEND = '0x00500200', '0x00500210'
IS_DONE_2, SEND_2 = '0x00500300', '0x00500310'
EMBEDDED_28, EMBEDDED_30, EMBEDDED_38 = '0x00500400', '0x00500410', '0x00500420'
EMBEDDED_2_30 = '0x00500510'
FREE = '0x00500600'

STEP_SIZE = 0x2b0
STATE, DONE = 0x5c, 0x60
FLOW_OBJECT, FLOW_SENT, EMBEDDED = 0x288, 0x290, 0x298
GRAPHICS_READY = 0x80
SLOT_IS_DONE, SLOT_SEND, SLOT_HAS_REQUEST, SLOT_FREE = 0x28, 0x40, 0x78, 0x70
OWNER_COUNT = 18
RELEASES_BEFORE_EMBEDDED = 11
SPARES = 2

# What each callee is called with: the argument count, and the fields the harness compares them by.
SIGNATURES = {
    COUNT: {'argc': 1}, FACE_GEN_READY: {'argc': 1}, BOOT_FILE_READY: {'argc': 0}, FATAL: {'argc': 4},
    HAS_REQUEST: {'argc': 2}, HAS_REQUEST_2: {'argc': 2}, IS_DONE: {'argc': 1}, IS_DONE_2: {'argc': 1},
    ARG_CONSTRUCT: {'argc': 1}, ARG_DESTROY: {'argc': 1}, OWNER_RELEASE: {'argc': 1},
    EMBEDDED_28: {'argc': 1}, EMBEDDED_30: {'argc': 1}, EMBEDDED_38: {'argc': 1}, EMBEDDED_2_30: {'argc': 1},
    RECORD_TEARDOWN: {'argc': 1}, HEAP_OWNING: {'argc': 1}, FREE: {'argc': 2},
}
for send in (SEND, SEND_2):
    SIGNATURES[send] = {'argc': 4, 'argi': [0, 1, 2], 'argu32': [3], 'argmem': [{'arg': 2, 'size': 16}]}

# Answers that are no and yes when only the low byte counts.
NO_ANSWERS = (0x0, 0x100, 0xffffff00)
YES_ANSWERS = (0x1, 0x101)


def d(v):
    return struct.pack('<i', v).hex()


def field(offset, data):
    """A write of bytes to the step object, for a memory preset or a stub."""
    return {'addr': f'buf:step+{offset:#x}', 'bytes': data}


def point(addr, name):
    """A write of a pointer; None is null."""
    return {'addr': addr, 'bytes': '00' * 8} if name is None else {'addr': addr, 'pointer': name}


def flow_object(name):
    return point(f'buf:step+{FLOW_OBJECT:#x}', name)


class Case:
    def __init__(self, variant, cid):
        self.buffers, self.memory, self.calls = {}, [], {}
        self.data = {'schema': 1, 'address': ADDRESSES[variant], 'id': cid, 'returns': 'void',
                     'args': {'rdi': 'buf:step'}, 'imports': []}
        self.buffer('step', STEP_SIZE, 'a7')
        self.buffer('guard', 0x10, '5a')
        self.memory.append(point(STACK_GUARD_SLOT, 'guard'))

    def buffer(self, name, size, fill):
        self.buffers[name] = {'size': size, 'bytes': fill * size}

    def vtable(self, name, slots, size=0x80):
        self.buffer(name, size, 'e7')
        self.memory += [{'addr': f'buf:{name}+{slot:#x}', 'guest': target} for slot, target in slots.items()]

    def object(self, name, fill, slots, size=0x20):
        """An object with a vtable of its own."""
        self.buffer(name, size, fill)
        self.vtable(f'{name}_vtable', slots)
        self.memory.append(point(f'buf:{name}', f'{name}_vtable'))

    def call(self, address, writes=(), ret=0):
        """The next scripted call of a callee, with what it writes and answers."""
        self.calls.setdefault(address, []).append({'writes': list(writes), 'ret': ret})

    def finish(self, callees, spare_answers=None):
        """callees: every one a wrong implementation could reach, the expected ones included."""
        stubs = []
        for address in callees:
            spare = {'writes': [], 'ret': (spare_answers or {}).get(address, 0)}
            stubs += [{'address': address, **SIGNATURES[address], **call}
                      for call in self.calls.get(address, []) + [spare] * SPARES]
        assert set(self.calls) <= set(callees)
        return {**self.data, 'buffers': self.buffers, 'memory': self.memory, 'stubs': stubs}


# ---- phase2 --------------------------------------------------------------------------------------

def phase2_case(cid, ready=1, neighbours='00', exists=True, done='a7', count_writes=()):
    c = Case('phase2', cid)
    c.buffer('graphics', 0x90, neighbours)
    c.memory += [point(GRAPHICS, 'graphics' if exists else None), field(DONE, done),
                 {'addr': f'buf:graphics+{GRAPHICS_READY:#x}', 'bytes': f'{ready:02x}'}]
    c.call(COUNT, count_writes)
    return c.finish([COUNT, FATAL])


def phase2_cases():
    return [phase2_case('no_graphics', exists=False),
            phase2_case('ready_0', ready=0),
            phase2_case('ready_0_neighbours_ff', ready=0, neighbours='ff'),
            phase2_case('ready_1'),
            phase2_case('ready_1_neighbours_ff', neighbours='ff'),
            phase2_case('ready_80', ready=0x80),
            phase2_case('done_already', done='01'),
            phase2_case('count_clears_done', count_writes=[field(DONE, '00')]),
            phase2_case('count_writes_state', count_writes=[field(STATE, d(3))])]


# ---- phase4 --------------------------------------------------------------------------------------

def phase4_case(cid, face_gen='face_gen', repository='repository', face_answer=1, file_answer=1,
                report_writes=(), face_writes=(), count_writes=()):
    """report_writes: what the first report stores; face_writes: what FaceGenMan's check stores."""
    c = Case('phase4', cid)
    for name, fill in (('face_gen', '41'), ('face_gen_2', '42'), ('repository', '43')):
        c.buffer(name, 0x20, fill)
    c.memory += [point(FACE_GEN, face_gen), point(REPOSITORY, repository)]
    c.call(FATAL, report_writes)
    c.call(FACE_GEN_READY, face_writes, hex(face_answer))
    c.call(BOOT_FILE_READY, ret=hex(file_answer))
    c.call(COUNT, count_writes)
    # A wrong order of the two checks would take a spare answer: it says yes, so the step goes on.
    return c.finish([FATAL, FACE_GEN_READY, BOOT_FILE_READY, COUNT], {FACE_GEN_READY: 1, BOOT_FILE_READY: 1})


def phase4_cases():
    out = [phase4_case(f'face_gen_no_{a:x}', face_answer=a) for a in NO_ANSWERS]
    out += [phase4_case(f'face_gen_yes_{a:x}', face_answer=a) for a in YES_ANSWERS]
    out += [phase4_case(f'file_no_{a:x}', file_answer=a) for a in NO_ANSWERS]
    out += [phase4_case(f'file_yes_{a:x}', file_answer=a) for a in YES_ANSWERS]
    out += [phase4_case('both_no', face_answer=0, file_answer=0),
            phase4_case('face_gen_missing', face_gen=None),
            phase4_case('face_gen_missing_no', face_gen=None, face_answer=0),
            phase4_case('face_gen_stored_by_report', face_gen=None, report_writes=[point(FACE_GEN, 'face_gen_2')]),
            phase4_case('repository_missing', repository=None),
            phase4_case('repository_missing_face_gen_no', repository=None, face_answer=0),
            phase4_case('repository_missing_file_no', repository=None, file_answer=0),
            phase4_case('both_missing', face_gen=None, repository=None),
            # CSEntryfilelistRepository is read after FaceGenMan's check.
            phase4_case('check_clears_repository', face_writes=[point(REPOSITORY, None)]),
            phase4_case('check_stores_repository', repository=None, face_writes=[point(REPOSITORY, 'repository')]),
            phase4_case('count_clears_done', count_writes=[field(DONE, '00')]),
            phase4_case('count_writes_state', count_writes=[field(STATE, d(3))])]
    return out


# ---- game_flow -----------------------------------------------------------------------------------

def game_flow_case(cid, flow='object', done=0, pending=1, sent=0, after_sent='5c', done_writes=(),
                   request_writes=(), construct_writes=(), send_writes=(), destroy_writes=(), count_writes=()):
    """done / pending: what slot +0x28 of the object and slot +0x78 of the step answer. The *_writes
    are what each call stores."""
    c = Case('game_flow', cid)
    c.vtable('step_vtable', {SLOT_HAS_REQUEST: HAS_REQUEST})
    c.vtable('step_vtable_2', {SLOT_HAS_REQUEST: HAS_REQUEST_2})
    c.object('object', '00', {SLOT_IS_DONE: IS_DONE, SLOT_SEND: SEND})
    c.object('other', '00', {SLOT_IS_DONE: IS_DONE_2, SLOT_SEND: SEND_2})
    c.memory += [point('buf:step', 'step_vtable'), flow_object(flow),
                 field(FLOW_SENT, f'{sent:02x}'), field(FLOW_SENT + 1, after_sent)]
    c.call(IS_DONE, done_writes, hex(done))
    for has_request in (HAS_REQUEST, HAS_REQUEST_2):
        c.call(has_request, request_writes, hex(pending))
    c.call(ARG_CONSTRUCT, [{'arg': 0, 'offset': 0, 'bytes': 'c1' * 16}, *construct_writes])
    for send in (SEND, SEND_2):
        c.call(send, send_writes)
    c.call(ARG_DESTROY, destroy_writes)
    c.call(COUNT, count_writes)
    return c.finish([IS_DONE, IS_DONE_2, HAS_REQUEST, HAS_REQUEST_2, ARG_CONSTRUCT, SEND, SEND_2, ARG_DESTROY, COUNT])


def game_flow_cases():
    out = [game_flow_case('no_object', flow=None),
           game_flow_case('no_object_already_sent', flow=None, sent=1)]
    out += [game_flow_case(f'done_{a:x}', done=a) for a in YES_ANSWERS]
    out += [game_flow_case(f'not_done_{a:x}', done=a) for a in NO_ANSWERS]
    out += [game_flow_case(f'pending_{a:x}', pending=a) for a in YES_ANSWERS]
    out += [game_flow_case(f'not_pending_{a:x}', pending=a) for a in NO_ANSWERS]
    out += [game_flow_case(f'already_sent_{s:02x}', sent=s) for s in (0x01, 0x80)]
    out += [game_flow_case(f'sends_next_byte_{n}', after_sent=n) for n in ('00', 'ff')]
    send_slot = f'buf:object_vtable+{SLOT_SEND:#x}'
    out += [game_flow_case('done_slot_switches_step_vtable', done_writes=[point('buf:step', 'step_vtable_2')]),
            # The object and the sent byte are read after the step's slot.
            game_flow_case('request_slot_sets_sent', request_writes=[field(FLOW_SENT, '01')]),
            game_flow_case('request_slot_clears_sent', sent=1, request_writes=[field(FLOW_SENT, '00')]),
            game_flow_case('request_slot_removes_object', request_writes=[flow_object(None)]),
            game_flow_case('request_slot_switches_object', request_writes=[flow_object('other')]),
            # The object and its slot are read before the argument is built.
            game_flow_case('constructor_switches_object', construct_writes=[flow_object('other')]),
            game_flow_case('constructor_switches_send_slot', construct_writes=[{'addr': send_slot, 'guest': SEND_2}]),
            # The sent byte is stored last.
            game_flow_case('send_clears_sent', send_writes=[field(FLOW_SENT, '00')]),
            game_flow_case('destructor_clears_sent', destroy_writes=[field(FLOW_SENT, '00')]),
            game_flow_case('count_writes_done', flow=None, count_writes=[field(DONE, '00')])]
    return out


# ---- finish --------------------------------------------------------------------------------------

def finish_case(cid, record='record', state=2, release_writes=None, embedded_writes=(), teardown_writes=(),
                heap_writes=(), free_writes=()):
    """release_writes: what each release stores, by its place in the order (0 to 17)."""
    c = Case('finish', cid)
    for name, fill in (('record', '51'), ('record_2', '52')):
        c.buffer(name, 0x20, fill)
    c.object('heap', '61', {SLOT_FREE: FREE})
    c.vtable('embedded_vtable', {0x28: EMBEDDED_28, 0x30: EMBEDDED_30, 0x38: EMBEDDED_38})
    c.vtable('embedded_vtable_2', {0x28: EMBEDDED_28, 0x30: EMBEDDED_2_30, 0x38: EMBEDDED_38})
    c.memory += [point(RECORD, record), point(f'buf:step+{EMBEDDED:#x}', 'embedded_vtable'), field(STATE, d(state))]
    for place in range(OWNER_COUNT):
        c.call(OWNER_RELEASE, (release_writes or {}).get(place, ()))
    c.call(EMBEDDED_30, embedded_writes)
    c.call(RECORD_TEARDOWN, teardown_writes)
    c.call(HEAP_OWNING, heap_writes, 'buf:heap')
    c.call(FREE, free_writes)
    return c.finish([OWNER_RELEASE, EMBEDDED_28, EMBEDDED_30, EMBEDDED_38, EMBEDDED_2_30, RECORD_TEARDOWN,
                     HEAP_OWNING, FREE, COUNT], {HEAP_OWNING: 'buf:heap'})


def finish_cases():
    last_before, last = RELEASES_BEFORE_EMBEDDED - 1, OWNER_COUNT - 1
    embedded_vtable = f'buf:step+{EMBEDDED:#x}'
    out = [finish_case(f'state_{s & 0xffffffff:x}', state=s) for s in (0, 14, -1, 0x7fffffff)]
    out += [finish_case('no_record', record=None),
            finish_case('release_switches_embedded_vtable',
                        release_writes={last_before: [point(embedded_vtable, 'embedded_vtable_2')]}),
            finish_case('later_release_switches_embedded_vtable',
                        release_writes={last_before + 1: [point(embedded_vtable, 'embedded_vtable_2')]}),
            # The record is read after the releases, and again after the teardown.
            finish_case('release_switches_record', release_writes={last: [point(RECORD, 'record_2')]}),
            finish_case('release_clears_record', release_writes={last: [point(RECORD, None)]}),
            finish_case('embedded_stores_record', record=None, embedded_writes=[point(RECORD, 'record_2')]),
            finish_case('teardown_clears_record', teardown_writes=[point(RECORD, None)]),
            finish_case('teardown_switches_record', teardown_writes=[point(RECORD, 'record_2')]),
            finish_case('teardown_stores_record', record=None, teardown_writes=[point(RECORD, 'record_2')]),
            finish_case('heap_lookup_switches_record', heap_writes=[point(RECORD, 'record_2')]),
            # The global is cleared after the free, and the state is stored last.
            finish_case('free_switches_record', free_writes=[point(RECORD, 'record_2')]),
            finish_case('release_writes_state', release_writes={last: [field(STATE, d(5))]}),
            finish_case('embedded_writes_state', embedded_writes=[field(STATE, d(5))]),
            finish_case('teardown_writes_state_no_record', record=None, teardown_writes=[field(STATE, d(5))]),
            finish_case('free_writes_state', free_writes=[field(STATE, d(5))])]
    return out


def main():
    makers = {'phase2': phase2_cases, 'phase4': phase4_cases, 'game_flow': game_flow_cases, 'finish': finish_cases}
    if len(sys.argv) != 3 or sys.argv[2] not in makers:
        print(__doc__, file=sys.stderr)
        return 2
    out = makers[sys.argv[2]]()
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
