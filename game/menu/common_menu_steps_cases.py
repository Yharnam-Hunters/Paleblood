#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Edge cases for four common menu steps (game/menu/common_menu_steps.cpp), for tools/verify.py run.

usage: common_menu_steps_cases.py OUT_DIR open|clear_pair|update_members|release_members

The step object is an invented 0x100-byte buffer filled with a pattern, so every byte a step does not
write shows. Its members (+0x58 and the twelve at +0x60..+0xb8) are invented 0x1d8-byte buffers that
share an invented vtable whose slot 0 (destroy) and slot 0x30 (update) are scripted stubs; each
member's list (begin at +0x1c8, end at +0x1d0) is a pair of invented numbers. The menu state (the
global at 0x05962878, with its object at +0xd08), the SprjFile singleton (0x0593b118) and the
thread's temporary heap (a thread-local slot below an invented thread pointer) are invented buffers.
The originals the steps call (0x0137ebc0, 0x018250a0, 0x01821e90, 0x0137f260, 0x01abebf0,
0x01b6b100, 0x010df4f0, 0x02b62d00, 0x0247d250), the owning heap lookup (0x0247b720), the heap
slots (info 0x20, free 0x70) and the fatal error report (0x024b55b0) are scripted stubs, compared
in order with their arguments (the update slot also with its float; the path the texture open gets
by its bytes). Every case also scripts, after what the original calls, more of each call: the
original never reaches them, so a replacement that calls too much fails on its call sequence
instead of faulting.

- open (0x01d2b6b0): the six texture slots all empty, each one set alone, all set; the formatted path
  inline, on the heap (capacity 15) and at capacity 8 and 7 (the free from 8 up); the heap check
  failing (reported, the path still built) and passing with other bits; the thread with no heap (the
  creation fills it); the singleton missing with the report filling it or leaving it null, inside
  the slot loop and at the two file opens; the slot reset switching the singleton; a texture open
  filling a later slot (read again, skipped) and writing +0x41, the state and closing (read after);
  closing at 0, 1 and 0x80 and the state at 0, -1 and INT_MAX (wraps).
- clear_pair (0x01d2bd20): closing at 0 and 1 (not checked); the state at 0, -1 and INT_MAX; the
  call writing the two menu state fields, +0x41 and the state (written after it) and switching the
  menu state global (read after the call).
- update_members (0x01d2bd60): the two query answers false/false, false/true, true/false and
  true/true (+0x78 updated twice, once, never); +0x78 null (no query); each other member null alone,
  all null; the singleton missing with the report filling it or leaving it null; an update or the
  second query switching the menu state global or its +0xd08 object (read after them); the first
  query or the request call replacing +0x78 (read again for its update); closing clear and set: every list empty, each of
  the eleven scanned lists in turn holding one entry, +0x88 not empty (never scanned), a byte length
  under one entry, a count whose low 32 bits are zero, a negative length, a non-empty list on a null
  member; an update setting or clearing closing and growing a list (read after the updates); the
  frame time at 1/60, -0, infinity and a NaN with a payload; the state at INT_MAX (wraps).
- release_members (0x01d2c100): the frame count starting at 0, 1, 2, 5, -1, -2 and INT_MAX (the
  add wraps); every member set, each of the twelve null alone, all null, +0x58 null and set; a
  destroy clearing a later member pointer and +0x58 (read again) and writing the state and the frame
  count (the state is set after the releases).
Generated fixtures, not inputs recorded in a game run.
"""
import json
import os
import struct
import sys

ADDRESSES = {'open': '0x01d2b6b0', 'clear_pair': '0x01d2bd20', 'update_members': '0x01d2bd60',
             'release_members': '0x01d2c100'}
MENU_STATE_GLOBAL, SPRJ_FILE_GLOBAL, TLS_OFFSET_GLOBAL = '0x05962878', '0x0593b118', '0x057e4568'
RESET_SLOT, OPEN_FILE, OPEN_TEXTURE, QUERY = '0x0137ebc0', '0x018250a0', '0x01821e90', '0x0137f260'
APPLY, BEFORE_RESET, BEFORE_RELEASE = '0x01abebf0', '0x01b6b100', '0x010df4f0'
FORMAT, HEAP_CREATE, HEAP_OWNING, FATAL = '0x02b62d00', '0x0247d250', '0x0247b720', '0x024b55b0'
FATAL_FILE, FATAL_MESSAGE, SPRJ_FILE_NAME, FATAL_LINE = 0x04d3b207, 0x04d3b3bd, 0x04d3b262, 0xaa
HEAP_MESSAGE, HEAP_LINE = 0x04b37dc0, 0x3e
MENU_FILE_PATH, FADE_FILE_PATH, TEXTURE_FORMAT = 0x04d875b8, 0x04d86fca, 0x04d86f98
# Fake vtable targets (any address: the case stubs them).
DESTROY, UPDATE, HEAP_FREE, TEMP_INFO, TEMP_FREE = '0x00500100', '0x00500200', '0x00500300', '0x00500400', '0x00500500'
STEP_SIZE, MEMBER_SIZE, MENU_STATE_SIZE, REQUEST_SIZE = 0x100, 0x1d8, 0xd10, 0x20
STATE, FRAMES, ADVANCED, SLOT, CLOSING, BYTE_41, OPENED_48, OPENED_50 = 0x0c, 0x10, 0x18, 0x28, 0x40, 0x41, 0x48, 0x50
MEMBER_58 = 0x58
MEMBERS = [0x60 + 8 * i for i in range(12)]
TEXTURES = [0xd0 + 8 * i for i in range(6)]
UPDATE_FIRST, MEMBER_78, UPDATE_SECOND = [0x60, 0x68, 0x70, 0x80], 0x78, [0xb0, 0xb8, 0x90, 0x98, 0xa0, 0xa8]
SCANNED = [0x60, 0x68, 0x70, 0x80, 0x78, 0x90, 0x98, 0xa0, 0xa8, 0xb0, 0xb8]
RELEASE_ORDER = [0x78, 0x80, 0x60, 0x68, 0x70, 0x88, 0x90, 0x98, 0xa0, 0xa8, 0xb0, 0xb8]
LIST_BEGIN, LIST_END = 0x1c8, 0x1d0
FIELD_16C, FIELD_170, FIELD_254, REQUEST_FIELD = 0x16c, 0x170, 0x254, 0xd08
ENTRY = 0x10
INT_MAX = 0x7fffffff
TLS_SLOT = -0x730
BELOW = -TLS_SLOT


def u32(v):
    return struct.pack('<I', v & 0xffffffff).hex()


def u64(v):
    return struct.pack('<Q', v & 0xffffffffffffffff).hex()


def name(offset):
    return f'm{offset:02x}'


def write(offset, data, buffer='step'):
    return {'addr': f'buf:{buffer}+{offset:#x}', 'bytes': data}


def pointer(offset, target, buffer='step'):
    return {'addr': f'buf:{buffer}+{offset:#x}', 'pointer': target}


class Case:
    def __init__(self, variant, cid, state=1, closing=0, frames=3, members=None, sprj=True, textures=None):
        self.variant = variant
        step = bytearray.fromhex('3c' * STEP_SIZE)
        struct.pack_into('<ii', step, STATE, state if state <= INT_MAX else state - (1 << 32), frames)
        step[CLOSING] = closing
        if textures is None:   # every slot set (the steps other than open must leave them alone)
            textures = range(6)
        for i, offset in enumerate(TEXTURES):   # empty unless listed as set
            struct.pack_into('<Q', step, offset, 0 if i not in textures else 0x7e00 + i)
        self.c = {'schema': 1, 'address': ADDRESSES[variant], 'id': cid, 'returns': 'void',
                  'args': {'rdi': 'buf:step'}, 'imports': [], 'stubs': [],
                  'buffers': {'step': {'size': STEP_SIZE, 'bytes': step.hex()},
                              'member_vtable': {'size': 0x38, 'bytes': 'c1' * 0x38},
                              'heap': {'size': 8}, 'heap_vtable': {'size': 0x78},
                              'menu_state': {'size': MENU_STATE_SIZE, 'bytes': '4d' * MENU_STATE_SIZE},
                              'menu_state2': {'size': MENU_STATE_SIZE, 'bytes': '4e' * MENU_STATE_SIZE},
                              'request': {'size': REQUEST_SIZE, 'bytes': '72' * REQUEST_SIZE},
                              'request2': {'size': REQUEST_SIZE, 'bytes': '73' * REQUEST_SIZE},
                              'sprj': {'size': 0x10, 'bytes': '53' * 0x10},
                              'sprj2': {'size': 0x10, 'bytes': '54' * 0x10},
                              'opened': {'size': 0x10, 'bytes': '6f' * 0x10},
                              'opened2': {'size': 0x10, 'bytes': '70' * 0x10}},
                  'memory': [{'addr': 'buf:member_vtable+0x0', 'guest': DESTROY},
                             {'addr': 'buf:member_vtable+0x30', 'guest': UPDATE},
                             {'addr': 'buf:heap+0', 'pointer': 'heap_vtable+0x0'},
                             {'addr': 'buf:heap_vtable+0x70', 'guest': HEAP_FREE},
                             {'addr': MENU_STATE_GLOBAL, 'pointer': 'menu_state+0x0'},
                             pointer(REQUEST_FIELD, 'request+0x0', 'menu_state'),
                             pointer(REQUEST_FIELD, 'request2+0x0', 'menu_state2'),
                             {'addr': SPRJ_FILE_GLOBAL, 'pointer': 'sprj+0x0'} if sprj
                             else {'addr': SPRJ_FILE_GLOBAL, 'bytes': '00' * 8}]}
        for offset in [MEMBER_58] + MEMBERS if members is None else members:
            self.member(offset)

    def member(self, offset, length=0, begin=0x1000):
        """Points the step's slot at its own member buffer, whose list is `length` bytes long."""
        data = bytearray.fromhex(f'{offset:02x}' * MEMBER_SIZE)
        struct.pack_into('<QQ', data, LIST_BEGIN, begin, (begin + length) & 0xffffffffffffffff)
        b = name(offset)
        self.c['buffers'][b] = {'size': MEMBER_SIZE, 'bytes': data.hex()}
        self.c['memory'] = [m for m in self.c['memory'] if m['addr'] != f'buf:step+{offset:#x}']
        self.c['memory'] += [{'addr': f'buf:{b}+0', 'pointer': 'member_vtable+0x0'}, pointer(offset, f'{b}+0x0')]

    def null(self, offset):
        self.c['memory'] = [m for m in self.c['memory'] if m['addr'] != f'buf:step+{offset:#x}']
        self.c['memory'].append(write(offset, '00' * 8))

    def thread_heap(self, present=True):
        """The thread pointer, its thread-local heap slot and the heap whose allocator is at +0x28."""
        b = self.c['buffers']
        b['tls'] = {'size': BELOW + 8}
        b['theap'] = {'size': 0x30}
        b['theap_vtable'] = {'size': 0x78}
        b['heap_text'] = {'size': 0x20, 'bytes': '6d0065006e0075005f0031003500000000000000000000000000000000000000'}
        self.c['memory'] += [{'addr': TLS_OFFSET_GLOBAL, 'bytes': struct.pack('<q', TLS_SLOT).hex()},
                             pointer(BELOW, f'tls+{BELOW:#x}', 'tls'),
                             pointer(0, 'theap+0x0', 'tls') if present else write(0, '00' * 8, 'tls'),
                             pointer(0x28, 'theap_vtable+0x0', 'theap'),
                             {'addr': 'buf:theap_vtable+0x20', 'guest': TEMP_INFO},
                             {'addr': 'buf:theap_vtable+0x70', 'guest': TEMP_FREE}]
        self.c['gs'] = f'buf:tls+{BELOW:#x}'

    def frame_time(self, f32_hex):
        self.c['args']['xmm0'] = f32_hex + 'a5' * 12

    def stub(self, address, argc, writes=(), argi=None, **kw):
        s = {'address': address, 'argc': argc, 'argi': list(range(argc)) if argi is None else argi, **kw}
        if writes:
            s['writes'] = list(writes)
        self.c['stubs'].append(s)

    # Calls, in the order the original makes them.
    def reset_slot(self, writes=()):
        self.stub(RESET_SLOT, 1, writes)

    def report(self, writes=()):
        self.stub(FATAL, 4, writes)

    def open_file(self, ret='buf:opened', writes=()):
        self.stub(OPEN_FILE, 3, writes, ret=ret)

    def texture(self, capacity=7, info=0x20, create=False, report=False, open_writes=(), report_writes=()):
        """One texture slot: heap (created first when asked), its check, the path, the open and the free.
        The path's address is on the stack (not compared): its bytes are."""
        if create:
            self.stub(HEAP_CREATE, 0, writes=[pointer(0, 'theap+0x0', 'tls')])
        self.stub(TEMP_INFO, 3, argi=[1, 2], writes=[{'arg': 0, 'bytes': f'{info:02x}'}])
        if not info & 0x20:
            self.stub(FATAL, 3)
        fmt = {'argmem': [{'arg': 0, 'offset': 8, 'size': 2}, {'arg': 0, 'offset': 0x18, 'size': 0x19}]}
        if capacity >= 8:
            fmt['writes'] = [{'arg': 0, 'offset': 8, 'pointer': 'heap_text'},
                             {'arg': 0, 'offset': 0x18, 'bytes': u64(7) + u64(capacity)}]
        else:
            fmt['writes'] = [{'arg': 0, 'offset': 8, 'bytes': '6d0065006e0075005f003000000000ff'},
                             {'arg': 0, 'offset': 0x18, 'bytes': u64(6) + u64(capacity)}]
        self.stub(FORMAT, 3, argi=[1, 2], **fmt)
        if report:
            self.report(report_writes)
        self.stub(OPEN_TEXTURE, 4, open_writes, argi=[0, 2, 3], ret='buf:opened2', argmem=[{'arg': 1, 'size': 16}])
        if capacity >= 8:
            self.stub(TEMP_FREE, 2)

    def query(self, answer, writes=()):
        self.stub(QUERY, 1, writes, ret=answer)

    def apply(self, writes=()):
        self.stub(APPLY, 2, writes)

    def before_reset(self, writes=()):
        self.stub(BEFORE_RESET, 1, writes)

    def update(self, writes=()):
        self.stub(UPDATE, 1, writes, argf32=[0])

    def release(self, before=True, writes=()):
        if before:
            self.stub(BEFORE_RELEASE, 1)
        self.stub(HEAP_OWNING, 1, ret='buf:heap')
        self.stub(DESTROY, 1, writes)
        self.stub(HEAP_FREE, 2)

    def observe(self):
        """More of every call after what the original makes (never reached by it)."""
        v = self.variant
        if v == 'open':
            self.reset_slot()
            self.report()
            self.stub(HEAP_CREATE, 0)
            self.stub(TEMP_INFO, 3, argi=[1, 2])
            self.stub(FORMAT, 3, argi=[1, 2])
            self.stub(OPEN_TEXTURE, 4, argi=[0, 2, 3])
            self.stub(TEMP_FREE, 2)
            self.open_file()
        elif v == 'clear_pair':
            self.before_reset()
        elif v == 'update_members':
            self.query(1)   # true: an extra query is seen on its own, no update follows
            self.apply()
            for _ in range(13):
                self.update()
        else:
            for _ in range(13):
                self.release()


# open ------------------------------------------------------------------------------------------
def open_case(cid, empty=range(6), **kw):
    """A case whose slots in `empty` are opened; the stubs for each are added by the caller or here."""
    c = Case('open', cid, textures=[i for i in range(6) if i not in empty], **kw)
    c.thread_heap()
    return c


def finish_open(c, first_report=False, second_report=False):
    if first_report:
        c.report()
    c.open_file('buf:opened')
    if second_report:
        c.report()
    c.open_file('buf:opened2')


def open_cases():
    out = []
    for closing in (0, 1, 0x80):
        for state in (0, 0xffffffff, INT_MAX):
            c = open_case(f'closing_{closing:x}_state_{state:x}', state=state, closing=closing)
            c.reset_slot()
            for _ in range(6):
                c.texture()
            finish_open(c)
            out.append(c)
    for i in range(6):
        c = open_case(f'slot_{i}_set_alone', empty=[j for j in range(6) if j != i])
        c.reset_slot()
        for _ in range(5):
            c.texture()
        finish_open(c)
        out.append(c)
    c = open_case('all_slots_set', empty=[])
    c.reset_slot()
    finish_open(c)
    out.append(c)
    for capacity in (15, 8, 7):
        c = open_case(f'path_capacity_{capacity}', empty=[2])
        c.reset_slot()
        c.texture(capacity=capacity)
        finish_open(c)
        out.append(c)
    for info in (0, 0xdf, 0xff):
        c = open_case(f'heap_info_{info:x}', empty=[0])
        c.reset_slot()
        c.texture(info=info)
        finish_open(c)
        out.append(c)
    c = open_case('thread_heap_missing', empty=[1])
    c.c['memory'] = [m for m in c.c['memory'] if m['addr'] != 'buf:tls+0x0']
    c.c['memory'].append(write(0, '00' * 8, 'tls'))
    c.reset_slot()
    c.texture(create=True)
    finish_open(c)
    out.append(c)
    # The singleton is missing: reported inside the loop; the report fills it (no later report).
    c = open_case('singleton_missing_in_loop_report_fills', empty=[3], sprj=False)
    c.reset_slot()
    c.texture(report=True, report_writes=[{'addr': SPRJ_FILE_GLOBAL, 'pointer': 'sprj2+0x0'}])
    finish_open(c)
    out.append(c)
    c = open_case('singleton_missing_in_loop_stays_null', empty=[3], sprj=False)
    c.reset_slot()
    c.texture(report=True)
    finish_open(c, first_report=True, second_report=True)
    out.append(c)
    c = open_case('singleton_missing_files_report_fills', empty=[], sprj=False)
    c.reset_slot()
    c.report(writes=[{'addr': SPRJ_FILE_GLOBAL, 'pointer': 'sprj2+0x0'}])
    c.open_file('buf:opened')
    c.open_file('buf:opened2')
    out.append(c)
    c = open_case('singleton_missing_files_stays_null', empty=[], sprj=False)
    c.reset_slot()
    finish_open(c, first_report=True, second_report=True)
    out.append(c)
    c = open_case('first_file_open_clears_singleton', empty=[])
    c.reset_slot()
    c.open_file('buf:opened', writes=[{'addr': SPRJ_FILE_GLOBAL, 'bytes': '00' * 8}])
    c.report()
    c.open_file('buf:opened2')
    out.append(c)
    c = open_case('reset_switches_singleton', empty=[0])
    c.reset_slot(writes=[{'addr': SPRJ_FILE_GLOBAL, 'pointer': 'sprj2+0x0'}])
    c.texture()
    finish_open(c)
    out.append(c)
    # Opening slot 0 fills slot 2 and writes +0x41, the state and closing: slot 2 is read again and
    # skipped, +0x41 was cleared before, the state and closing are read after the opens.
    c = open_case('texture_open_writes_later_slot_and_fields', empty=[0, 2])
    c.reset_slot()
    c.texture(open_writes=[write(TEXTURES[2], u64(0x5150)), write(BYTE_41, '07'), write(STATE, u32(9)),
                           write(CLOSING, '01')])
    finish_open(c)
    out.append(c)
    c = open_case('file_open_writes_closing_and_slot', empty=[], closing=1)
    c.reset_slot()
    c.open_file('buf:opened', writes=[write(CLOSING, '00'), write(OPENED_50, '99' * 8)])
    c.open_file('buf:opened2')
    out.append(c)
    return out


# clear_pair ------------------------------------------------------------------------------------
def clear_pair_cases():
    out = []
    for closing in (0, 1):
        for state in (0, 0xffffffff, INT_MAX):
            c = Case('clear_pair', f'closing_{closing}_state_{state:x}', state=state, closing=closing)
            c.before_reset()
            out.append(c)
    c = Case('clear_pair', 'call_writes_fields_and_state')
    c.before_reset(writes=[write(FIELD_16C, u32(3), 'menu_state'), write(FIELD_170, u32(4), 'menu_state'),
                           write(BYTE_41, '07'), write(STATE, u32(9)), write(ADVANCED, '00')])
    out.append(c)
    c = Case('clear_pair', 'call_switches_menu_state')
    c.before_reset(writes=[{'addr': MENU_STATE_GLOBAL, 'pointer': 'menu_state2+0x0'}])
    out.append(c)
    return out


# update_members --------------------------------------------------------------------------------
def frame(c, present, first, second, report=0, second_writes=(), apply_writes=(), update_writes=None):
    """The original's calls for one frame: `first` and `second` are the query answers (None: +0x78
    is null and the query is never asked); `report` reports before the first (1) or both (2) queries;
    `update_writes` maps a member offset to what its update writes."""
    update_writes = update_writes or {}

    def upd(offset):
        if offset in present:
            c.update(update_writes.get(offset, ()))
    for offset in UPDATE_FIRST:
        upd(offset)
    if first is not None:
        if report:
            c.report()
        c.query(first)
        if not first:
            c.update(update_writes.get(MEMBER_78, ()))
    for offset in UPDATE_SECOND:
        upd(offset)
    if second is not None:
        if report == 2:
            c.report()
        c.query(second, second_writes)
        if second:
            c.apply(apply_writes)
            c.update()


def update_cases():
    out = []
    every = list(MEMBERS)
    for first in (0, 1):
        for second in (0, 1):
            c = Case('update_members', f'query_{first}_{second}')
            frame(c, every, first, second)
            out.append(c)
    # The answer is a bool: only its low byte counts, so 0x100 is false at both points.
    c = Case('update_members', 'query_answers_0x100')
    frame(c, every, 0, 0)
    for s in c.c['stubs']:
        if s['address'] == QUERY:
            s['ret'] = 0x100
    out.append(c)
    c = Case('update_members', 'member_78_null')
    c.null(MEMBER_78)
    frame(c, [o for o in every if o != MEMBER_78], None, None)
    out.append(c)
    for offset in every:
        if offset == MEMBER_78:
            continue
        c = Case('update_members', f'member_{offset:x}_null')
        c.null(offset)
        frame(c, [o for o in every if o != offset], 0, 1)
        out.append(c)
    c = Case('update_members', 'all_null', members=[MEMBER_58])
    for offset in every:
        c.null(offset)
    frame(c, [], None, None)
    out.append(c)
    c = Case('update_members', 'singleton_missing_report_fills', sprj=False)
    frame(c, every, 0, 1, report=1)
    c.c['stubs'][[s['address'] for s in c.c['stubs']].index(FATAL)]['writes'] = [
        {'addr': SPRJ_FILE_GLOBAL, 'pointer': 'sprj2+0x0'}]
    out.append(c)
    c = Case('update_members', 'singleton_missing_stays_null', sprj=False)
    frame(c, every, 1, 1, report=2)
    out.append(c)
    # F22: the menu state global and its object at +0xd08 are read after the second query and after
    # the updates before it.
    c = Case('update_members', 'update_switches_menu_state')
    frame(c, every, 0, 1, update_writes={0xa8: [{'addr': MENU_STATE_GLOBAL, 'pointer': 'menu_state2+0x0'}]})
    out.append(c)
    c = Case('update_members', 'query_switches_menu_state')
    frame(c, every, 1, 1, second_writes=[{'addr': MENU_STATE_GLOBAL, 'pointer': 'menu_state2+0x0'}])
    out.append(c)
    c = Case('update_members', 'query_switches_request_object')
    frame(c, every, 1, 1, second_writes=[pointer(REQUEST_FIELD, 'request2+0x0', 'menu_state')])
    out.append(c)
    # The first query clears +0x78: the second point reads it again and skips it.
    c = Case('update_members', 'first_query_clears_78')
    frame(c, every, 1, None)
    c.c['stubs'][[s['address'] for s in c.c['stubs']].index(QUERY)]['writes'] = [write(MEMBER_78, '00' * 8)]
    out.append(c)
    # The first query puts another member at +0x78 and answers false: the update goes to the new one.
    c = Case('update_members', 'first_query_replaces_78')
    c.member(0x88)
    frame(c, every, 0, 0)
    c.c['stubs'][[s['address'] for s in c.c['stubs']].index(QUERY)]['writes'] = [
        pointer(MEMBER_78, f'{name(0x88)}+0x0')]
    out.append(c)
    # The request call puts another member at +0x78: the update goes to the new one.
    c = Case('update_members', 'apply_replaces_78')
    c.member(0x88)
    frame(c, every, 1, 1, apply_writes=[pointer(MEMBER_78, f'{name(0x88)}+0x0')])
    out.append(c)
    c = Case('update_members', 'apply_writes_state_fields', closing=1)
    frame(c, every, 1, 1, apply_writes=[write(FIELD_254, u32(5), 'menu_state'), write(0, u32(1), 'request'),
                                        write(STATE, u32(4))])
    out.append(c)
    for closing in (1, 0x80):
        c = Case('update_members', f'closing_{closing:x}_all_empty', closing=closing)
        frame(c, every, 0, 0)
        out.append(c)
    for offset in SCANNED:
        c = Case('update_members', f'closing_member_{offset:x}_one_entry', closing=1)
        c.member(offset, length=ENTRY)
        frame(c, every, 1, 0)
        out.append(c)
    c = Case('update_members', 'closing_member_88_not_scanned', closing=1)
    c.member(0x88, length=ENTRY)
    frame(c, every, 0, 0)
    out.append(c)
    c = Case('update_members', 'closing_78_not_updated_still_scanned', closing=1)
    c.member(MEMBER_78, length=ENTRY)
    frame(c, every, 1, 0)
    out.append(c)
    for label, length in (('under_one_entry', ENTRY - 1), ('count_low_bits_zero', ENTRY << 32),
                          ('negative_length', -ENTRY), ('two_entries', 2 * ENTRY)):
        c = Case('update_members', f'closing_{label}', closing=1)
        c.member(0xa0, length=length)
        frame(c, every, 0, 0)
        out.append(c)
    c = Case('update_members', 'not_closing_member_not_empty')
    c.member(0x60, length=ENTRY)
    frame(c, every, 0, 0)
    out.append(c)
    c = Case('update_members', 'closing_null_member_ignored', closing=1)
    c.member(0x70, length=ENTRY)
    c.null(0x70)
    c.member(MEMBER_58, length=ENTRY)   # +0x58 is not one of those the step checks
    frame(c, [o for o in every if o != 0x70], 0, 0)
    out.append(c)
    c = Case('update_members', 'closing_state_wraps', closing=1, state=INT_MAX)
    frame(c, every, 0, 0)
    out.append(c)
    c = Case('update_members', 'update_clears_later_member')
    frame(c, [o for o in every if o != 0x98], 0, 0, update_writes={0x60: [write(0x98, '00' * 8)]})
    out.append(c)
    c = Case('update_members', 'update_grows_list', closing=1)
    frame(c, every, 0, 0, update_writes={0x60: [write(LIST_END, u64(0x1000 + ENTRY), name(0xb8))]})
    out.append(c)
    c = Case('update_members', 'update_sets_closing')
    frame(c, every, 0, 0, update_writes={0x80: [write(CLOSING, '01'), write(STATE, u32(6))]})
    out.append(c)
    c = Case('update_members', 'update_clears_closing', closing=1)
    frame(c, every, 0, 0, update_writes={0xa8: [write(CLOSING, '00')]})
    out.append(c)
    for label, f32 in (('frame_time_sixtieth', struct.pack('<f', 1 / 60).hex()), ('frame_time_minus_zero', '00000080'),
                       ('frame_time_infinity', '0000807f'), ('frame_time_nan_payload', '5a3dc27f')):
        c = Case('update_members', label)
        c.frame_time(f32)
        frame(c, every, 0, 1)
        out.append(c)
    for c in out:
        c.c['args'].setdefault('xmm0', struct.pack('<f', 0.5).hex() + 'a5' * 12)
    return out


# release_members -------------------------------------------------------------------------------
def release_cases():
    out = []
    for frames in (0, 0xffffffff, 0xfffffffe, INT_MAX):
        c = Case('release_members', f'frames_{frames:x}_waits', frames=frames - (1 << 32) if frames > INT_MAX else frames)
        out.append(c)
    for frames in (1, 2, 5):
        c = Case('release_members', f'frames_{frames}_releases', frames=frames)
        for _ in MEMBERS:
            c.release()
        c.release(before=False)
        out.append(c)
    for offset in MEMBERS:
        c = Case('release_members', f'member_{offset:x}_null')
        c.null(offset)
        for _ in range(11):
            c.release()
        c.release(before=False)
        out.append(c)
    c = Case('release_members', 'all_null', members=[])
    for offset in [MEMBER_58] + MEMBERS:
        c.null(offset)
    out.append(c)
    c = Case('release_members', 'member_58_null')
    c.null(MEMBER_58)
    for _ in MEMBERS:
        c.release()
    out.append(c)
    c = Case('release_members', 'only_member_58', members=[MEMBER_58])
    for offset in MEMBERS:
        c.null(offset)
    c.release(before=False)
    out.append(c)
    # The first destroy (+0x78) clears +0x60 and +0x58: both are read again and skipped.
    c = Case('release_members', 'destroy_clears_later_pointers')
    c.release(writes=[write(0x60, '00' * 8), write(MEMBER_58, '00' * 8)])
    for _ in range(10):
        c.release()
    out.append(c)
    c = Case('release_members', 'destroy_writes_state_and_frames')
    c.release(writes=[write(STATE, u32(9)), write(FRAMES, u32(0))])
    for _ in range(11):
        c.release()
    c.release(before=False)
    out.append(c)
    return out


GENERATORS = {'open': open_cases, 'clear_pair': clear_pair_cases, 'update_members': update_cases,
              'release_members': release_cases}


def main():
    if len(sys.argv) != 3 or sys.argv[2] not in GENERATORS:
        print(__doc__, file=sys.stderr)
        return 2
    out = GENERATORS[sys.argv[2]]()
    os.makedirs(sys.argv[1], exist_ok=True)
    for c in out:
        c.observe()
        with open(os.path.join(sys.argv[1], f"{c.c['id']}.json"), 'w') as f:
            json.dump(c.c, f, indent=1)
    print(f'{len(out)} cases written to {sys.argv[1]}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
