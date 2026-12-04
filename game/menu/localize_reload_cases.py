#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Edge cases for the language object's six-load creation and reload wait steps (game/menu/localize_create_steps.cpp), for tools/verify.py run.

usage: localize_reload_cases.py OUT_DIR create_loads|wait_reload

The language object is an invented 0x70-byte buffer. The resource heap (the global at 0x05940408)
is an invented allocator whose allocate slot (0x58) is a scripted stub returning an invented buffer
or null. The load constructor (0x01d55cb0), the 0x170-byte job's constructor (0x01d4a4d0), the
fatal error report (0x024b55b0), 0x02bd88c0 and, for the releases, the owning allocator lookup
(0x0247b720), the load's destroy (vtable slot 0x8) and the heap's free (slot 0x70) are scripted
stubs, compared in order with their arguments, so sizes, alignments, kinds, jobs, the release order
and the entry handed on show. The constructor stub writes state 1 and count 1 into the load, as the
real one does, so the count the step adds after the call shows. Every case also scripts, after
what the original calls, more allocations (of a spare buffer), constructors, job constructors,
reports, 0x02bd88c0 calls and one freeing release: the original never reaches them, so a
replacement that calls too much fails on its call sequence instead of faulting.

- create_loads (0x01d52af0): every allocation working with the object's state at 0, 1, 4, -1 and
  INT_MAX (wraps); each of the six job allocations failing alone (the load built with a null job,
  the 0x170-byte job's constructor not called); the +0x68 load allocation failing (null stored, no
  job allocated; the other five add to their count, so a failure there faults on both sides and is
  not a case); a load allocation changing the heap global (read again for the next one); the
  constructors writing counts 0 and 0xffffffff (the add wraps) and writing the object's slots and
  state (stored before or after them in the original's order).
- wait_reload (0x01d53140): the load at +0x48 awaited (3) with counts 1 (freed), 2, 0 and
  0x80000000, with the loads at +0x30 and +0x38 null or held (counts 1 and 2) and the load at
  +0x58 null or held (its job's byte at +0x28 set), the request byte at 1 and 0xff (not looked
  at on this path); a destroy writing the object's pointers (read
  again after each release); the load at +0x48 at states 0, 2, 4, 0x103, -1 and INT_MAX with the
  request byte at 0, 2 and 0xff (nothing happens) and at 1 (reload): the holder global null and
  set, the language index at 0, 7, 0x14 (last entry), 0x15 and 0x16 (reported, then used), the
  forward-off byte at 0, 1 and 0x80, the report and the forward writing the stored index and the
  object's state (the index is stored before them, the state added to after them), the release
  of +0x38 switching the holder to a second one, changing the index and setting or clearing the
  forward-off byte (all read after it), the report setting the forward-off byte, rewriting the
  entry and changing the index, the old loads null or held, a job allocation failing, the
  constructors writing counts and the object's state.
A failed load allocation for the reloaded loads adds to a count through the null pointer and
faults on both sides; verify.py cannot compare a fault, so those are not cases. An index past the
table with the forward on reads past the table; the cases keep that read within the invented
entries.
Generated fixtures, not inputs recorded in a game run.
"""
import json
import os
import struct
import sys

ADDRESSES = {'create_loads': '0x01d52af0', 'wait_reload': '0x01d53140'}
RESOURCE_HEAP = '0x05940408'
LOAD_CONSTRUCT, DATA_JOB_CONSTRUCT = '0x01d55cb0', '0x01d4a4d0'
FATAL, FORWARD = '0x024b55b0', '0x02bd88c0'
HEAP_OWNING = '0x0247b720'
REQUEST = '0x05973810'
LANGUAGE_INDEX, ENTRIES, HOLDER, FORWARD_OFF = 0x05528954, 0x05758580, '0x0596bce0', '0x0593d6f0'
# Fake vtable targets (any address: the case stubs them).
ALLOCATE, DESTROY, HEAP_FREE = '0x00500100', '0x00500200', '0x00500280'
STATE, REFERENCES, JOB = 0x0c, 0x10, 0x20
LANGUAGE_SIZE, LOAD_SIZE = 0x70, 0x58
# The loads 0x01d52af0 creates, in its order: (slot, job size, adds a reference).
CREATED = ((0x58, 0x170, True), (0x68, 0x28, False), (0x28, 0x40, True), (0x30, 0x40, True),
           (0x38, 0x30, True), (0x40, 0x40, True))
RELOADED = ((0x30, 0x40, True), (0x38, 0x30, True))
AWAITED = 3
STATES = (0, 1, 4, 0xffffffff, 0x7fffffff)
OTHER_STATES = (0, 2, 4, 0x103, 0xffffffff, 0x7fffffff)
ENTRY_COUNT = 0x17   # invented entries: the 0x15 the table has and two past it


def u32s(*v):
    return b''.join(struct.pack('<I', x & 0xffffffff) for x in v).hex()


def held_load(fill, state, references):
    data = bytearray.fromhex(fill * LOAD_SIZE)
    struct.pack_into('<II', data, STATE, state, references)
    return {'size': LOAD_SIZE, 'bytes': data.hex()}


class Case:
    def __init__(self, variant, cid, language_state=1):
        self.variant = variant
        language = bytearray.fromhex('3c' * LANGUAGE_SIZE)
        struct.pack_into('<I', language, STATE, language_state)
        buffers = {'language': {'size': LANGUAGE_SIZE, 'bytes': language.hex()},
                   'heap': {'size': 8}, 'heap2': {'size': 8}, 'heap_vtable': {'size': 0x78},
                   'load_vtable': {'size': 0x10, 'bytes': 'c1' * 0x10},
                   'spare': {'size': 0x200, 'bytes': '5e' * 0x200}}
        slots = CREATED if variant == 'create_loads' else RELOADED
        for slot, size, _ in slots:
            buffers[f'new_{slot:x}'] = {'size': LOAD_SIZE, 'bytes': '4e' * LOAD_SIZE}
            # At least 0x40 bytes, so a replacement that builds the wrong job shape in it fails on memory
            # instead of writing past the buffer.
            room = max(size, 0x40)
            buffers[f'job_{slot:x}'] = {'size': room, 'bytes': '6a' * room}
        self.c = {'schema': 1, 'address': ADDRESSES[variant], 'id': cid, 'returns': 'void',
                  'args': {'rdi': 'buf:language'}, 'imports': [], 'stubs': [], 'buffers': buffers,
                  'memory': [{'addr': RESOURCE_HEAP, 'pointer': 'heap+0x0'},
                             {'addr': 'buf:heap+0', 'pointer': 'heap_vtable+0x0'},
                             {'addr': 'buf:heap2+0', 'pointer': 'heap_vtable+0x0'},
                             {'addr': 'buf:heap_vtable+0x58', 'guest': ALLOCATE},
                             {'addr': 'buf:heap_vtable+0x70', 'guest': HEAP_FREE},
                             {'addr': 'buf:load_vtable+0x8', 'guest': DESTROY}]}
        if variant == 'wait_reload':
            buffers.update({'holder': {'size': 0x20, 'bytes': '48' * 0x20},
                            'holder2': {'size': 0x20, 'bytes': '49' * 0x20},
                            'data_job': {'size': 0x170, 'bytes': 'da' * 0x170}})
            for i in range(ENTRY_COUNT):
                buffers[f'entry_{i:x}'] = {'size': 8, 'bytes': f'{0xe0 + i:02x}' * 8}
                self.c['memory'].append({'addr': f'0x{ENTRIES + 8 * i:08x}', 'pointer': f'entry_{i:x}+0x0'})
            self.c['memory'] += [{'addr': REQUEST, 'bytes': '00'},
                                 {'addr': HOLDER, 'pointer': 'holder+0x0'},
                                 {'addr': f'0x{LANGUAGE_INDEX:08x}', 'bytes': u32s(3)},
                                 {'addr': FORWARD_OFF, 'bytes': '00'}]
            self.hold(0x48, '48', AWAITED, 2)
            self.hold(0x30, '30', AWAITED, 2)
            self.hold(0x38, '38', AWAITED, 2)
            self.hold(0x58, '58', AWAITED, 2)

    @classmethod
    def of(cls, c):
        """Wraps a finished case dict again (the generators return the dicts)."""
        case = cls.__new__(cls)
        case.c = c
        case.variant = next(v for v, a in ADDRESSES.items() if a == c['address'])
        return case

    def set_memory(self, addr, **value):
        self.c['memory'] = [m for m in self.c['memory'] if m['addr'] != addr]
        self.c['memory'].append({'addr': addr, **value})

    def hold(self, slot, fill, state, references):
        """The object holds an invented load at the slot (None: a null pointer)."""
        name = f'old_{slot:x}'
        if fill is None:
            self.c['buffers'].pop(name, None)
            self.c['memory'] = [m for m in self.c['memory'] if not m['addr'].startswith(f'buf:{name}+')]
            self.set_memory(f'buf:language+{slot:#x}', bytes='00' * 8)
            return
        self.c['buffers'][name] = held_load(fill, state, references)
        self.set_memory(f'buf:language+{slot:#x}', pointer=f'{name}+0x0')
        self.set_memory(f'buf:{name}+0', pointer='load_vtable+0x0')
        if slot == 0x58:
            self.set_memory(f'buf:{name}+{JOB:#x}', pointer='data_job+0x0')

    def stub(self, address, argc, argi=None, **kw):
        self.c['stubs'].append({'address': address, 'argc': argc, 'argi': list(range(argc)) if argi is None else argi,
                                **kw})

    def allocate(self, buffer, writes=()):
        extra = {'writes': list(writes)} if writes else {}
        self.stub(ALLOCATE, 3, ret=f'buf:{buffer}' if buffer else 0, **extra)

    def construct(self, references=1, writes=()):
        """The load constructor: writes state 1 and the count, as the real one does."""
        self.stub(LOAD_CONSTRUCT, 4, writes=[{'arg': 0, 'offset': STATE, 'bytes': u32s(1, references)}, *writes])

    def frees(self, writes=()):
        """One release that reaches 0: owning allocator, destroy, free."""
        destroy = {'writes': list(writes)} if writes else {}
        self.stub(HEAP_OWNING, 1, ret='buf:heap')
        self.stub(DESTROY, 1, **destroy)
        self.stub(HEAP_FREE, 2)

    def create(self, slots, load_fails=(), job_fails=(), references=None, construct_writes=None, load_writes=None):
        """What creating the loads calls, slot by slot."""
        references = {} if references is None else references
        construct_writes = {} if construct_writes is None else construct_writes
        load_writes = {} if load_writes is None else load_writes
        for slot, size, _ in slots:
            if slot in load_fails:
                self.allocate(None, load_writes.get(slot, ()))
                continue
            self.allocate(f'new_{slot:x}', load_writes.get(slot, ()))
            job_ok = slot not in job_fails
            self.allocate(f'job_{slot:x}' if job_ok else None)
            if job_ok and size == 0x170:
                self.stub(DATA_JOB_CONSTRUCT, 1)
            self.construct(references.get(slot, 1), construct_writes.get(slot, ()))

    def observe(self):
        """Scripts what a wrong replacement could call on top of what the original calls. Stubs are
        consumed in order per address and the extra entries come last, so the original never
        reaches them."""
        for _ in range(6):
            self.allocate('spare')
        self.construct()
        self.construct()
        self.stub(DATA_JOB_CONSTRUCT, 1)
        self.stub(FATAL, 3)
        self.stub(FORWARD, 1)
        self.frees()


def create_loads_cases():
    out = []
    for state in STATES:
        c = Case('create_loads', f'language_state_{state:x}', language_state=state)
        c.create(CREATED)
        out.append(c)
    for slot, _, _ in CREATED:
        c = Case('create_loads', f'job_{slot:x}_allocation_fails')
        c.create(CREATED, job_fails={slot})
        out.append(c)
    c = Case('create_loads', 'load_68_allocation_fails')
    c.create(CREATED, load_fails={0x68})
    out.append(c)
    c = Case('create_loads', 'load_allocation_changes_heap')
    c.create(CREATED, load_writes={0x68: [{'addr': RESOURCE_HEAP, 'pointer': 'heap2+0x0'}]})
    out.append(c)
    for references in (0, 0xffffffff):
        c = Case('create_loads', f'construct_count_{references:x}')
        c.create(CREATED, references={slot: references for slot, _, _ in CREATED})
        out.append(c)
    # Each constructor writes the slots stored before it and after it, and the state.
    writes = {slot: [{'addr': 'buf:language+0x28', 'pointer': 'spare+0x0'},
                     {'addr': 'buf:language+0x40', 'pointer': 'spare+0x0'},
                     {'addr': 'buf:language+0x58', 'pointer': 'spare+0x0'},
                     {'addr': 'buf:language+0x68', 'pointer': 'spare+0x0'},
                     {'addr': f'buf:language+{STATE:#x}', 'bytes': u32s(0x20 + i)}]
              for i, (slot, _, _) in enumerate(CREATED)}
    c = Case('create_loads', 'construct_writes_slots_and_state')
    c.create(CREATED, construct_writes=writes)
    out.append(c)
    c = Case('create_loads', 'data_job_construct_writes_slot')
    c.create(CREATED)
    first = next(s for s in c.c['stubs'] if s['address'] == DATA_JOB_CONSTRUCT)
    first['writes'] = [{'addr': 'buf:language+0x58', 'pointer': 'spare+0x0'}]
    out.append(c)
    return [c.c for c in out]


def wait_reload_cases():
    out = []
    # The load at +0x48 awaited.
    for references in (1, 2, 0, 0x80000000):
        c = Case('wait_reload', f'awaited_count_{references:x}', language_state=7)
        c.hold(0x48, '48', AWAITED, references)
        if references == 1:
            c.frees()
        out.append(c)
    for request in (1, 0xff):
        c = Case('wait_reload', f'awaited_request_{request:x}')
        c.set_memory(REQUEST, bytes=f'{request:02x}')
        out.append(c)
    for first in (None, 1, 2):
        for second in (None, 1, 2):
            for data in (False, True):
                c = Case('wait_reload', f'awaited_first_{first}_second_{second}_data_{int(data)}')
                c.hold(0x48, '48', AWAITED, 1)
                c.frees()
                c.hold(0x30, None if first is None else '30', AWAITED, 0 if first is None else first)
                if first == 1:
                    c.frees()
                c.hold(0x38, None if second is None else '38', 0, 0 if second is None else second)
                if second == 1:
                    c.frees()
                if not data:
                    c.hold(0x58, None, 0, 0)
                out.append(c)
    c = Case('wait_reload', 'awaited_destroy_writes_language')
    c.hold(0x48, '48', AWAITED, 1)
    c.hold(0x30, '30', AWAITED, 1)
    c.hold(0x38, '38', AWAITED, 1)
    c.frees(writes=[{'addr': 'buf:language+0x30', 'pointer': 'old_38+0x0'},
                    {'addr': 'buf:language+0x58', 'bytes': '00' * 8}])
    c.frees(writes=[{'addr': 'buf:language+0x38', 'bytes': '00' * 8}])
    out.append(c)
    c = Case('wait_reload', 'awaited_destroy_sets_data_load')
    c.hold(0x48, '48', AWAITED, 1)
    c.hold(0x58, None, 0, 0)
    c.c['buffers']['other_58'] = held_load('59', 0, 1)
    c.c['memory'].append({'addr': f'buf:other_58+{JOB:#x}', 'pointer': 'data_job+0x0'})
    c.frees(writes=[{'addr': 'buf:language+0x58', 'pointer': 'other_58+0x0'}])
    c.hold(0x30, None, 0, 0)
    c.hold(0x38, None, 0, 0)
    out.append(c)
    # The load at +0x48 not awaited: only the request byte at exactly 1 reloads.
    for state in OTHER_STATES:
        for request in (0, 2, 0xff):
            c = Case('wait_reload', f'state_{state:x}_request_{request:x}')
            c.hold(0x48, '48', state, 1)
            c.set_memory(REQUEST, bytes=f'{request:02x}')
            out.append(c)
    def reload(cid, index=3, holder=True, forward_off=0, first=2, second=2, job_fails=(), references=None,
               construct_writes=None, state=0, language_state=1, report_writes=(), forward_writes=(),
               release_writes=()):
        c = Case('wait_reload', cid, language_state=language_state)
        c.hold(0x48, '48', state, 1)
        c.set_memory(REQUEST, bytes='01')
        c.set_memory(f'0x{LANGUAGE_INDEX:08x}', bytes=u32s(index))
        c.set_memory(FORWARD_OFF, bytes=f'{forward_off:02x}')
        c.hold(0x30, None if first is None else '30', AWAITED, 0 if first is None else first)
        if first == 1:
            c.frees()
        c.hold(0x38, None if second is None else '38', AWAITED, 0 if second is None else second)
        if second == 1:
            c.frees(writes=release_writes)
        if not holder:
            c.set_memory(HOLDER, bytes='00' * 8)
        else:
            if index >= 0x15:
                c.stub(FATAL, 3, **({'writes': list(report_writes)} if report_writes else {}))
            if not forward_off:
                c.stub(FORWARD, 1, **({'writes': list(forward_writes)} if forward_writes else {}))
        c.create(RELOADED, job_fails=job_fails, references=references, construct_writes=construct_writes)
        out.append(c)
    for state in OTHER_STATES:
        reload(f'reload_state_{state:x}', state=state)
    # The report and the forward overwrite the stored index and the state: the index is stored before
    # both, the state is added to after them.
    holder_write = [{'addr': 'buf:holder+0x18', 'bytes': u32s(0x5a5a5a5a)},
                    {'addr': f'buf:language+{STATE:#x}', 'bytes': u32s(0x60)}]
    reload('reload_report_and_forward_write_holder', index=0x15, report_writes=holder_write,
           forward_writes=[{'addr': 'buf:holder+0x18', 'bytes': u32s(0x6b6b6b6b)},
                           {'addr': f'buf:language+{STATE:#x}', 'bytes': u32s(0x70)}])
    reload('reload_forward_writes_holder', forward_writes=holder_write)
    # The release of +0x38 (the last call before the holder, the index and the forward-off byte are
    # read) changes each of them: the original reads them after it.
    reload('reload_release_switches_holder', second=1,
           release_writes=[{'addr': HOLDER, 'pointer': 'holder2+0x0'}])
    reload('reload_release_changes_index', second=1,
           release_writes=[{'addr': f'0x{LANGUAGE_INDEX:08x}', 'bytes': u32s(7)}])
    reload('reload_release_sets_forward_off', second=1, release_writes=[{'addr': FORWARD_OFF, 'bytes': '01'}])
    reload('reload_release_clears_forward_off', second=1, forward_off=1,
           release_writes=[{'addr': FORWARD_OFF, 'bytes': '00'}])
    # The report (the last call before the forward-off byte and the entry are read) changes the byte,
    # the entry and the index.
    reload('reload_report_sets_forward_off', index=0x15, report_writes=[{'addr': FORWARD_OFF, 'bytes': '01'}])
    reload('reload_report_rewrites_entry', index=0x15,
           report_writes=[{'addr': f'0x{ENTRIES + 8 * 0x15:08x}', 'pointer': 'entry_0+0x0'}])
    reload('reload_report_changes_index', index=0x16,
           report_writes=[{'addr': f'0x{LANGUAGE_INDEX:08x}', 'bytes': u32s(2)}])
    for language_state in (0, 4, 0xffffffff, 0x7fffffff):
        reload(f'reload_language_state_{language_state:x}', language_state=language_state)
    for index in (0, 7, 0x14, 0x15, 0x16):
        reload(f'reload_index_{index:x}', index=index)
        reload(f'reload_index_{index:x}_forward_off', index=index, forward_off=1)
    reload('reload_index_ffffffff_forward_off', index=0xffffffff, forward_off=0x80)
    reload('reload_no_holder', holder=False)
    reload('reload_no_holder_index_16', holder=False, index=0x16)
    for first in (None, 1):
        for second in (None, 1):
            reload(f'reload_first_{first}_second_{second}', first=first, second=second)
    for slot, _, _ in RELOADED:
        reload(f'reload_job_{slot:x}_fails', job_fails={slot})
    reload('reload_construct_count_ffffffff', references={0x30: 0xffffffff, 0x38: 0xffffffff})
    reload('reload_construct_writes_state', construct_writes={
        0x30: [{'addr': 'buf:language+0x38', 'pointer': 'spare+0x0'},
               {'addr': f'buf:language+{STATE:#x}', 'bytes': u32s(0x30)}],
        0x38: [{'addr': 'buf:language+0x30', 'pointer': 'spare+0x0'},
               {'addr': f'buf:language+{STATE:#x}', 'bytes': u32s(0x38)}]})
    return [c.c for c in out]


GENERATORS = {'create_loads': create_loads_cases, 'wait_reload': wait_reload_cases}


def main():
    if len(sys.argv) != 3 or sys.argv[2] not in GENERATORS:
        print(__doc__, file=sys.stderr)
        return 2
    out = GENERATORS[sys.argv[2]]()
    os.makedirs(sys.argv[1], exist_ok=True)
    for c in out:
        Case.of(c).observe()
        with open(os.path.join(sys.argv[1], f"{c['id']}.json"), 'w') as f:
            json.dump(c, f, indent=1)
    print(f'{len(out)} cases written to {sys.argv[1]}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
