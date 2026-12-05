#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Edge cases for four title menu steps (game/menu/title_menu_steps.cpp), for tools/verify.py run.

usage: title_menu_steps_cases.py OUT_DIR open|clear_pair|update_members|release_members

The step object is an invented 0x98-byte buffer filled with a pattern, so every byte a step does not
write shows. Its members (+0x50 and the eight at +0x58..+0x90) are invented 0x1d8-byte buffers that
share an invented vtable whose slot 0 (destroy) and slot 0x30 (update) are scripted stubs; each
member's list (begin at +0x1c8, end at +0x1d0) is a pair of invented numbers. The menu state (the
global at 0x05962878) and the SprjFile singleton (0x0593b118) are invented buffers. The originals
the steps call (0x0137ebc0, 0x018250a0, 0x01b6b100, 0x010df4f0), the owning heap lookup
(0x0247b720), the heap's free slot (0x70) and the fatal error report (0x024b55b0) are scripted
stubs, compared in order with their arguments (the update slot also with its float). Every case
also scripts, after what the original calls, more of each call: the original never reaches them,
so a replacement that calls too much fails on its call sequence instead of faulting.

- open (0x01d30820): the singleton set, or null with the report filling the global or leaving it
  null (the open is then made with null), and the slot reset switching it to a second object (it is
  read after the reset); closing (+0x40) at 0, 1 and 0x80; the state at 0, 7, -1
  and INT_MAX (wraps); the slot reset writing +0x41, +0x48 and the state (+0x41 is cleared after
  it, +0x48 stored after the open, the state moved after both); the open writing +0x41, the state
  and closing (closing is read after the open).
- clear_pair (0x01d30c40): closing at 0 and 1 (not checked); the state at 0, -1 and INT_MAX; the
  call before writing the two menu state fields, +0x41 and the state (all written after it), and
  switching the menu state global to a second buffer (read after the call).
- update_members (0x01d30c80): the pause field (+0x2e0 of the menu state) at 0, 1, 2, -1 and
  0x101 (only 1 pauses); each member null alone and all null; closing clear and set; with closing
  set: every list empty (advance and the frame count cleared), each member's list in turn holding
  one entry, a byte length under one entry (empty), a length whose entry count has its low 32 bits
  zero (empty), a negative length (not empty), a non-empty list on a null member (ignored); the
  pause set with closing set (still checks); the update slot clearing a later member pointer (read
  again), growing another member's list (checked after the updates), setting closing (read after
  the updates) and writing the state; the frame time at 1/60, -0, infinity and a NaN with a payload,
  with garbage in the upper lanes; the state at INT_MAX (wraps).
- release_members (0x01d30e80): the frame count starting at 0, 1, 2, 5, -1, -2 and INT_MAX (the
  add wraps); every member set, each of the eight null alone, all null, +0x50 null and set; a
  destroy clearing a later member pointer and +0x50 (read again), and writing the state and the
  frame count (the state is set after the releases).
Generated fixtures, not inputs recorded in a game run.
"""
import json
import os
import struct
import sys

ADDRESSES = {'open': '0x01d30820', 'clear_pair': '0x01d30c40', 'update_members': '0x01d30c80',
             'release_members': '0x01d30e80'}
MENU_STATE_GLOBAL, SPRJ_FILE_GLOBAL = '0x05962878', '0x0593b118'
RESET_SLOT, OPEN_FILE, BEFORE_RESET, BEFORE_RELEASE = '0x0137ebc0', '0x018250a0', '0x01b6b100', '0x010df4f0'
HEAP_OWNING, FATAL = '0x0247b720', '0x024b55b0'
FATAL_FILE, FATAL_MESSAGE, SPRJ_FILE_NAME, FATAL_LINE = 0x04d3b207, 0x04d3b3bd, 0x04d3b262, 0xaa
MENU_FILE_PATH = '0x04d875b8'
# Fake vtable targets (any address: the case stubs them).
DESTROY, UPDATE, HEAP_FREE = '0x00500100', '0x00500200', '0x00500300'
STEP_SIZE, MEMBER_SIZE, MENU_STATE_SIZE = 0x98, 0x1d8, 0x2e8
STATE, FRAMES, ADVANCED, SLOT, CLOSING, BYTE_41, OPENED = 0x0c, 0x10, 0x18, 0x28, 0x40, 0x41, 0x48
MEMBER_50 = 0x50
MEMBERS = [0x58 + 8 * i for i in range(8)]
UPDATE_ORDER = [0x78, 0x80, 0x58, 0x60, 0x68, 0x70, 0x88, 0x90]
LIST_BEGIN, LIST_END = 0x1c8, 0x1d0
FIELD_16C, FIELD_170, PAUSE = 0x16c, 0x170, 0x2e0
ENTRY = 0x10
INT_MAX = 0x7fffffff


def u32(v):
    return struct.pack('<I', v & 0xffffffff).hex()


def u64(v):
    return struct.pack('<Q', v & 0xffffffffffffffff).hex()


def name(offset):
    return f'm{offset:02x}'


class Case:
    def __init__(self, variant, cid, state=1, closing=0, frames=3, members=None, pause=0, sprj=True):
        self.variant = variant
        step = bytearray.fromhex('3c' * STEP_SIZE)
        struct.pack_into('<ii', step, STATE, state if state <= INT_MAX else state - (1 << 32), frames)
        step[CLOSING] = closing
        menu = bytearray.fromhex('4d' * MENU_STATE_SIZE)
        struct.pack_into('<I', menu, PAUSE, pause & 0xffffffff)
        self.c = {'schema': 1, 'address': ADDRESSES[variant], 'id': cid, 'returns': 'void',
                  'args': {'rdi': 'buf:step'}, 'imports': [], 'stubs': [],
                  'buffers': {'step': {'size': STEP_SIZE, 'bytes': step.hex()},
                              'member_vtable': {'size': 0x38, 'bytes': 'c1' * 0x38},
                              'heap': {'size': 8}, 'heap_vtable': {'size': 0x78},
                              'menu_state': {'size': MENU_STATE_SIZE, 'bytes': menu.hex()},
                              'menu_state2': {'size': MENU_STATE_SIZE, 'bytes': '4e' * MENU_STATE_SIZE},
                              'sprj': {'size': 0x10, 'bytes': '53' * 0x10},
                              'sprj2': {'size': 0x10, 'bytes': '54' * 0x10},
                              'opened': {'size': 0x10, 'bytes': '6f' * 0x10}},
                  'memory': [{'addr': 'buf:member_vtable+0x0', 'guest': DESTROY},
                             {'addr': 'buf:member_vtable+0x30', 'guest': UPDATE},
                             {'addr': 'buf:heap+0', 'pointer': 'heap_vtable+0x0'},
                             {'addr': 'buf:heap_vtable+0x70', 'guest': HEAP_FREE},
                             {'addr': MENU_STATE_GLOBAL, 'pointer': 'menu_state+0x0'},
                             {'addr': SPRJ_FILE_GLOBAL, 'pointer': 'sprj+0x0'} if sprj
                             else {'addr': SPRJ_FILE_GLOBAL, 'bytes': '00' * 8}]}
        self.extra = 0
        for offset in [MEMBER_50] + MEMBERS if members is None else members:
            self.member(offset)

    def member(self, offset, length=0, begin=0x1000):
        """Points the step's slot at its own member buffer, whose list is `length` bytes long."""
        data = bytearray.fromhex(f'{offset:02x}' * MEMBER_SIZE)
        struct.pack_into('<QQ', data, LIST_BEGIN, begin, (begin + length) & 0xffffffffffffffff)
        b = name(offset)
        self.c['buffers'][b] = {'size': MEMBER_SIZE, 'bytes': data.hex()}
        self.c['memory'] += [{'addr': f'buf:{b}+0', 'pointer': 'member_vtable+0x0'},
                             {'addr': f'buf:step+{offset:#x}', 'pointer': f'{b}+0x0'}]

    def null(self, offset):
        self.c['memory'] = [m for m in self.c['memory'] if m['addr'] != f'buf:step+{offset:#x}']
        self.c['memory'].append({'addr': f'buf:step+{offset:#x}', 'bytes': '00' * 8})

    def frame_time(self, f32_hex):
        self.c['args']['xmm0'] = f32_hex + 'a5' * 12

    def stub(self, address, argc, writes=(), **kw):
        s = {'address': address, 'argc': argc, 'argi': list(range(argc)), **kw}
        if writes:
            s['writes'] = list(writes)
        self.c['stubs'].append(s)

    # Calls, in the order the original makes them.
    def reset_slot(self, writes=()):
        self.stub(RESET_SLOT, 1, writes)

    def report(self, writes=()):
        self.stub(FATAL, 4, writes)

    def open_file(self, writes=()):
        self.stub(OPEN_FILE, 3, writes, ret='buf:opened')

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
            self.open_file()
        elif v == 'clear_pair':
            self.before_reset()
        elif v == 'update_members':
            for _ in range(8):
                self.update()
        else:
            for _ in range(9):
                self.release()


def write(offset, data, buffer='step'):
    return {'addr': f'buf:{buffer}+{offset:#x}', 'bytes': data}


def open_cases():
    out = []
    for closing in (0, 1, 0x80):
        for state in (0, 7, 0xffffffff, INT_MAX):
            c = Case('open', f'closing_{closing:x}_state_{state:x}', state=state, closing=closing)
            c.reset_slot()
            c.open_file()
            out.append(c)
    c = Case('open', 'singleton_missing_report_fills', sprj=False)
    c.reset_slot()
    c.report(writes=[{'addr': SPRJ_FILE_GLOBAL, 'pointer': 'sprj2+0x0'}])
    c.open_file()
    out.append(c)
    c = Case('open', 'singleton_missing_report_leaves_null', sprj=False)
    c.reset_slot()
    c.report()
    c.open_file()
    out.append(c)
    c = Case('open', 'reset_switches_singleton')
    c.reset_slot(writes=[{'addr': SPRJ_FILE_GLOBAL, 'pointer': 'sprj2+0x0'}])
    c.open_file()
    out.append(c)
    c = Case('open', 'reset_writes_around')
    c.reset_slot(writes=[write(BYTE_41, '07'), write(OPENED, '99' * 8), write(STATE, u32(5))])
    c.open_file()
    out.append(c)
    for closing in (0, 1):
        c = Case('open', f'open_writes_closing_{closing}', closing=1 - closing)
        c.reset_slot()
        c.open_file(writes=[write(BYTE_41, '07'), write(STATE, u32(9)), write(CLOSING, f'{closing:02x}')])
        out.append(c)
    return out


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


def updates(c, present):
    for offset in UPDATE_ORDER:
        if offset in present:
            c.update()


def update_cases():
    out = []
    every = list(MEMBERS)
    for pause in (0, 1, 2, 0xffffffff, 0x101):
        c = Case('update_members', f'pause_{pause:x}', pause=pause)
        if pause != 1:
            updates(c, every)
        out.append(c)
    for offset in MEMBERS:
        c = Case('update_members', f'member_{offset:x}_null')
        c.null(offset)
        updates(c, [o for o in every if o != offset])
        out.append(c)
    c = Case('update_members', 'all_null', members=[MEMBER_50])
    for offset in MEMBERS:
        c.null(offset)
    out.append(c)
    c = Case('update_members', 'closing_all_null', closing=1, members=[MEMBER_50])
    for offset in MEMBERS:
        c.null(offset)
    out.append(c)
    for closing in (1, 0x80):
        c = Case('update_members', f'closing_{closing:x}_all_empty', closing=closing)
        updates(c, every)
        out.append(c)
    for offset in MEMBERS:
        c = Case('update_members', f'closing_member_{offset:x}_one_entry', closing=1)
        c.member(offset, length=ENTRY)
        updates(c, every)
        out.append(c)
    for label, length in (('under_one_entry', ENTRY - 1), ('count_low_bits_zero', ENTRY << 32),
                          ('negative_length', -ENTRY), ('two_entries', 2 * ENTRY)):
        c = Case('update_members', f'closing_{label}', closing=1)
        c.member(0x68, length=length)
        updates(c, every)
        out.append(c)
    c = Case('update_members', 'not_closing_member_not_empty')
    c.member(0x60, length=ENTRY)
    updates(c, every)
    out.append(c)
    c = Case('update_members', 'closing_null_member_ignored', closing=1)
    c.member(0x70, length=ENTRY)
    c.null(0x70)
    c.member(0x50, length=ENTRY)   # +0x50 is not one of the eight the step checks
    updates(c, [o for o in every if o != 0x70])
    out.append(c)
    c = Case('update_members', 'paused_closing_all_empty', pause=1, closing=1)
    out.append(c)
    c = Case('update_members', 'closing_state_wraps', closing=1, state=INT_MAX)
    updates(c, every)
    out.append(c)
    # The first update (+0x78) clears +0x60, which comes later: it is read again and skipped.
    c = Case('update_members', 'update_clears_later_member')
    c.update(writes=[{'addr': 'buf:step+0x60', 'bytes': '00' * 8}])
    for _ in range(6):
        c.update()
    out.append(c)
    c = Case('update_members', 'update_grows_list', closing=1)
    c.update(writes=[write(LIST_END, u64(0x1000 + ENTRY), name(0x88))])
    for _ in range(7):
        c.update()
    out.append(c)
    c = Case('update_members', 'update_sets_closing')
    c.update(writes=[write(CLOSING, '01'), write(STATE, u32(6))])
    for _ in range(7):
        c.update()
    out.append(c)
    c = Case('update_members', 'update_clears_closing', closing=1)
    c.update(writes=[write(CLOSING, '00')])
    for _ in range(7):
        c.update()
    out.append(c)
    for label, f32 in (('frame_time_sixtieth', struct.pack('<f', 1 / 60).hex()), ('frame_time_minus_zero', '00000080'),
                       ('frame_time_infinity', '0000807f'), ('frame_time_nan_payload', '5a3dc27f')):
        c = Case('update_members', label)
        c.frame_time(f32)
        updates(c, every)
        out.append(c)
    for c in out:
        c.c['args'].setdefault('xmm0', struct.pack('<f', 0.5).hex() + 'a5' * 12)
    return out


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
        for _ in range(7):
            c.release()
        c.release(before=False)
        out.append(c)
    c = Case('release_members', 'all_null', members=[])
    for offset in [MEMBER_50] + MEMBERS:
        c.null(offset)
    out.append(c)
    c = Case('release_members', 'member_50_null')
    c.null(MEMBER_50)
    for _ in MEMBERS:
        c.release()
    out.append(c)
    c = Case('release_members', 'only_member_50', members=[MEMBER_50])
    for offset in MEMBERS:
        c.null(offset)
    c.release(before=False)
    out.append(c)
    # The first destroy clears +0x70 and +0x50: both are read again and skipped.
    c = Case('release_members', 'destroy_clears_later_pointers')
    c.release(writes=[{'addr': 'buf:step+0x70', 'bytes': '00' * 8}, {'addr': 'buf:step+0x50', 'bytes': '00' * 8}])
    for _ in range(6):
        c.release()
    out.append(c)
    c = Case('release_members', 'destroy_writes_state_and_frames')
    c.release(writes=[write(STATE, u32(9)), write(FRAMES, u32(0))])
    for _ in range(7):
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
