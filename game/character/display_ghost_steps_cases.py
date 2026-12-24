#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Edge cases for the CSDisplayGhost steps (game/character/display_ghost_steps.cpp), for
tools/verify.py run.

usage: display_ghost_steps_cases.py OUT_DIR wait_load|init_message|update_message|wait_fade_out

Everything is an invented buffer, filled with a pattern so a field written by mistake shows: the
step, the frame time, two ghosts and, for each ghost, its switch object, data, event target, modules
and event request, plus the character that owns the request with modules of its own. That owner is
never the ghost itself, and the ghost's own animation events, flags module and event target are set
to give the opposite answer, so reading them instead of the owner's shows.

The step's next (0x01e6be20), the ghost switch (0x01cc6390), the call after the data's flag word
changes (0x01912a90) and the step's vtable slots +0x28 and +0x38 are scripted stubs, compared in order
with their arguments and with the fields that must already be stored when they run. A stub may also
switch the step's ghost or vtable or write a field, so the reads and stores that come after each call
show. Every case scripts the same calls, two per callee, so a call that should not happen is recorded
instead of running the real function.

wait_load: the timer around 0, the loaded byte, NaNs. init_message: the fade out request, the
switch bit, every bit beside the ones it changes, the animation events, the message type.
update_message: the fade out request, the sum around 1, NaNs. wait_fade_out: the fade around 0, NaNs,
the animation events and the busy bit. Generated fixtures, not inputs recorded in a game run.
"""
import json
import os
import struct
import sys

ADDRESSES = {'wait_load': '0x01e67f60', 'init_message': '0x01e67fc0', 'update_message': '0x01e680c0',
             'wait_fade_out': '0x01e68110'}

NEXT, SWITCH, DATA_CHANGED = '0x01e6be20', '0x01cc6390', '0x01912a90'
GO_TO, DONE, OTHER_DONE = '0x00500100', '0x00500200', '0x00500300'   # invented slot targets

STEP_SIZE, REQUESTED, FADE, GHOST, TIMER, TYPE = 0x100, 0xcc, 0xd0, 0xd8, 0xf0, 0xf8
GHOST_SIZE, SWITCH_OBJECT, TARGET, DATA = 0x4c0, 0x18, 0x20, 0x58
FLAGS, FLAGS_SIZE, GHOST_FADE, MODULES, LOADED = 0x1e1, 5, 0x20c, 0x3b0, 0x4b5
SWITCH_FLAGS, DATA_FLAGS = 0x20, 0x114
FLAGS_MODULE, EVENTS, REQUEST = 0x8, 0x30, 0x58     # in the modules
MODULE_FLAGS, READY, OWNER = 0x10, 0x384, 0x8       # in the flags module, the events and the request
SECONDS = 0x8

QUARTER = 0.25
# The floats next to 0.25 and 1/2 plus the smallest step that takes the sum past 1.
ABOVE_QUARTER, BELOW_QUARTER = 0x3e800001, 0x3e7fffff
HALF = 0.5
ABOVE_HALF, BELOW_HALF = 0x3f000002, 0x3efffffe
MINUS_ZERO, INFINITY, MINUS_INFINITY = 0x80000000, 0x7f800000, 0xff800000
NAN_A, NAN_B, SIGNALING_NAN = 0x7fc12345, 0xffc54321, 0x7f812345


def f(value):
    """A float's bytes; an int is taken as its bit pattern."""
    return struct.pack('<I', value).hex() if isinstance(value, int) else struct.pack('<f', value).hex()


def write(buffer, offset, data):
    return {'addr': f'buf:{buffer}+{offset:#x}', 'bytes': data}


def point(buffer, offset, target):
    return {'addr': f'buf:{buffer}+{offset:#x}', 'pointer': target}


def buffer(c, name, size, fill):
    c['buffers'][name] = {'size': size, 'bytes': f'{fill:02x}' * size}


def character(c, name, fill, ready, busy):
    """A character with an event target and modules: animation events (ready: None for no events, else
    the ready byte) and a flags module with the byte busy."""
    buffer(c, name, GHOST_SIZE, fill)
    buffer(c, f'{name}_target', 0x10, fill + 1)
    buffer(c, f'{name}_modules', 0x60, fill + 2)
    buffer(c, f'{name}_flags_module', 0x18, fill + 3)
    buffer(c, f'{name}_events', 0x390, fill + 4)
    c['memory'] += [point(name, TARGET, f'{name}_target'), point(name, MODULES, f'{name}_modules'),
                    point(f'{name}_modules', FLAGS_MODULE, f'{name}_flags_module'),
                    write(f'{name}_flags_module', MODULE_FLAGS, f'{busy:02x}'),
                    write(f'{name}_events', READY, f'{ready or 0:02x}'),
                    write(f'{name}_modules', EVENTS, '00' * 8) if ready is None
                    else point(f'{name}_modules', EVENTS, f'{name}_events')]


def ghost(c, name, fill, flags, switch, data, loaded, ready, busy):
    """A ghost and the owner of its event request. ready and busy are the owner's; the ghost's own are
    the opposite."""
    character(c, name, fill, 0 if ready else 1, busy ^ 0xff)
    character(c, f'{name}_owner', fill + 8, ready, busy)
    buffer(c, f'{name}_switch', 0x28, fill + 5)
    buffer(c, f'{name}_data', 0x120, fill + 6)
    buffer(c, f'{name}_request', 0x28, fill + 7)
    buffer(c, f'{name}_owner_request', 0x28, fill + 13)
    c['memory'] += [point(name, SWITCH_OBJECT, f'{name}_switch'), write(f'{name}_switch', SWITCH_FLAGS, f'{switch:02x}'),
                    point(name, DATA, f'{name}_data'), write(f'{name}_data', DATA_FLAGS, struct.pack('<H', data).hex()),
                    write(name, FLAGS, flags), write(name, LOADED, f'{loaded:02x}'),
                    point(f'{name}_modules', REQUEST, f'{name}_request'),
                    point(f'{name}_request', OWNER, f'{name}_owner'),
                    point(f'{name}_owner_modules', REQUEST, f'{name}_owner_request'),
                    point(f'{name}_owner_request', OWNER, name)]


def case(variant, cid, seconds=None, requested=0, fade=0.75, timer=2.0, message_type=3, flags='00' * FLAGS_SIZE,
         switch=0, data=0, loaded=1, ready=1, busy=0, other_ready=None, other_busy=None, other_flags='00' * FLAGS_SIZE,
         other_switch=0xff, next_writes=(), switch_writes=(), data_writes=()):
    """seconds: the frame time (None: the step takes none). The other_ fields belong to the second
    ghost, which only a stub's write puts in the step."""
    c = {'schema': 1, 'address': ADDRESSES[variant], 'id': cid, 'returns': 'void', 'buffers': {},
         'args': {'rdi': 'buf:step'}, 'memory': [], 'imports': [], 'stubs': []}
    buffer(c, 'step', STEP_SIZE, 0xa7)
    m = c['memory']
    for name, done in (('vtable', DONE), ('other_vtable', OTHER_DONE)):
        buffer(c, name, 0x80, 0xe7)
        m += [{'addr': f'buf:{name}+0x28', 'guest': GO_TO}, {'addr': f'buf:{name}+0x38', 'guest': done}]
    m += [point('step', 0, 'vtable'), write('step', REQUESTED, f'{requested:02x}'), write('step', FADE, f(fade)),
          point('step', GHOST, 'ghost'), write('step', TIMER, f(timer)), write('step', TYPE, f'{message_type:02x}')]
    if seconds is not None:
        buffer(c, 'time', 0x10, 0xb9)
        m.append(write('time', SECONDS, f(seconds)))
        c['args']['rsi'] = 'buf:time'
    ghost(c, 'ghost', 0x10, flags, switch, data, loaded, ready, busy)
    ghost(c, 'other', 0x40, other_flags, other_switch, 0xffff, loaded, ready if other_ready is None else other_ready,
          busy if other_busy is None else other_busy)

    def step_next(writes):
        return {'address': NEXT, 'argc': 1, 'writes': list(writes),
                'argmem': [{'arg': 0, 'offset': FADE, 'size': 4}, {'arg': 0, 'offset': TIMER, 'size': 4}]}

    def ghost_switch(writes):
        return {'address': SWITCH, 'argc': 2, 'argi': [0], 'argu8': [1], 'writes': list(writes),
                'argmem': [{'arg': 0, 'offset': FLAGS, 'size': FLAGS_SIZE}, {'arg': 0, 'offset': GHOST_FADE, 'size': 4}]}

    def data_changed(writes):
        return {'address': DATA_CHANGED, 'argc': 1, 'writes': list(writes),
                'argmem': [{'arg': 0, 'offset': DATA_FLAGS, 'size': 2}]}

    c['stubs'] += [step_next(next_writes), step_next(()), ghost_switch(switch_writes), ghost_switch(()),
                   data_changed(data_writes), data_changed(())]
    for _ in range(2):
        c['stubs'] += [{'address': GO_TO, 'argc': 2, 'argi': [0], 'argu32': [1]}, {'address': DONE, 'argc': 1},
                       {'address': OTHER_DONE, 'argc': 1}]
    return c


SWITCH_GHOST = point('step', GHOST, 'other')
SWITCH_VTABLE = point('step', 0, 'other_vtable')


# ---- wait_load -----------------------------------------------------------------------------------

def wait_load_cases():
    def one(cid, timer, seconds, **more):
        return case('wait_load', cid, timer=timer, seconds=seconds, **more)
    return [one('timer_left', 2.0, QUARTER),
            one('just_above_0', ABOVE_QUARTER, QUARTER),
            one('exactly_0', QUARTER, QUARTER),
            one('just_below_0', BELOW_QUARTER, QUARTER),
            one('minus_0', MINUS_ZERO, 0.0),
            one('already_below_0', -1.0, 0.0),
            one('negative_time', -1.0, -2.0),
            one('minus_infinity', MINUS_INFINITY, QUARTER),
            one('not_loaded_below_0', -1.0, QUARTER, loaded=0),
            one('not_loaded_above_0', 2.0, QUARTER, loaded=0),
            one('loaded_2', -1.0, QUARTER, loaded=2),
            one('loaded_80', -1.0, QUARTER, loaded=0x80),
            one('nan_timer', NAN_A, QUARTER),
            one('nan_seconds', -1.0, NAN_B),
            one('nan_both', NAN_A, NAN_B),
            one('nan_both_swapped', NAN_B, NAN_A),
            one('nan_signaling_timer', SIGNALING_NAN, QUARTER),
            # The next switches the step's vtable: the done call goes through the new one.
            one('next_switches_vtable', -1.0, QUARTER, next_writes=[SWITCH_VTABLE]),
            # The next writes the timer: the step does not store it again.
            one('next_writes_timer', -1.0, QUARTER, next_writes=[write('step', TIMER, f(9.0))])]


# ---- init_message --------------------------------------------------------------------------------

def init_message_cases():
    def one(cid, **more):
        return case('init_message', cid, **more)
    out = [one('requested', requested=1, switch=1),
           one('requested_80', requested=0x80, switch=1),
           # Bits beside the ones it changes, all clear and all set.
           one('off_bits_clear', switch=0x00, data=0x0040),
           one('off_bits_set', switch=0xfe, data=0xffff, flags='ff' * FLAGS_SIZE),
           one('on_bits_clear', switch=0x01, data=0x0040),
           one('on_bits_set', switch=0xff, data=0xffff, flags='ffefffffff'),
           one('on_data_bit_clear', switch=0x01, data=0xffbf),
           one('no_events', ready=None),
           one('no_events_on', ready=None, switch=0x01, data=0x0040),
           one('events_not_ready', ready=0),
           one('events_ready_80', ready=0x80),
           # The call after the data changes: what it writes is read again, or written over.
           one('data_changed_switches_object', switch=0x01, data=0x0040,
               data_writes=[point('ghost', SWITCH_OBJECT, 'other_switch')]),
           one('data_changed_writes_object', switch=0x01, data=0x0040,
               data_writes=[write('ghost_switch', SWITCH_FLAGS, 'f7')]),
           one('data_changed_clears_flags', switch=0x01, data=0x0040, flags='ff' * FLAGS_SIZE,
               data_writes=[write('ghost', FLAGS, '00' * FLAGS_SIZE)]),
           one('data_changed_sets_data', switch=0x01, data=0x0040,
               data_writes=[write('ghost_data', DATA_FLAGS, 'ffff')]),
           # The old ghost's object is turned off, the new ghost gets the event.
           one('data_changed_switches_ghost', switch=0x01, data=0x0040, data_writes=[SWITCH_GHOST]),
           one('data_changed_switches_ghost_not_ready', switch=0x01, data=0x0040, other_ready=0,
               data_writes=[SWITCH_GHOST]),
           one('data_changed_writes_type', switch=0x01, data=0x0040, data_writes=[write('step', TYPE, '09')]),
           one('data_changed_clears_ready', switch=0x01, data=0x0040,
               data_writes=[write('ghost_owner_events', READY, '00')]),
           one('data_changed_requests_fade_out', switch=0x01, data=0x0040, fade=0.25,
               data_writes=[write('step', REQUESTED, '01'), write('step', FADE, f(HALF))]),
           one('next_writes_fade', next_writes=[write('step', FADE, f(HALF))]),
           one('next_switches_vtable', next_writes=[SWITCH_VTABLE])]
    out += [one(f'type_{t}', message_type=t) for t in (0, 1, 127, 128, 255)]
    return out


# ---- update_message ------------------------------------------------------------------------------

def update_message_cases():
    def one(cid, fade, seconds, **more):
        return case('update_message', cid, fade=fade, seconds=seconds, **more)
    return [one('requested', QUARTER, QUARTER, requested=1),
            one('requested_80', QUARTER, QUARTER, requested=0x80),
            one('from_0', 0.0, QUARTER),
            one('below_1', HALF, QUARTER),
            one('just_below_1', HALF, BELOW_HALF),
            one('exactly_1', HALF, HALF),
            one('just_above_1', HALF, ABOVE_HALF),
            one('already_1', 1.0, QUARTER),
            one('stays_negative', -1.0, QUARTER),
            one('minus_0', MINUS_ZERO, MINUS_ZERO),
            one('infinity', 0.0, INFINITY),
            one('minus_infinity', MINUS_INFINITY, QUARTER),
            one('nan_fade', NAN_A, QUARTER),
            one('nan_seconds', QUARTER, NAN_B),
            one('nan_both', NAN_A, NAN_B)]


# ---- wait_fade_out -------------------------------------------------------------------------------

def wait_fade_out_cases():
    def one(cid, fade, seconds=QUARTER, **more):
        more.setdefault('flags', 'ff' * FLAGS_SIZE)
        return case('wait_fade_out', cid, fade=fade, seconds=seconds, **more)
    return [one('above_0', 0.75),
            one('just_above_0', ABOVE_QUARTER),
            one('exactly_0', QUARTER),
            one('just_below_0', BELOW_QUARTER),
            one('minus_0', MINUS_ZERO, 0.0),
            one('below_0', -1.0),
            one('infinity', INFINITY),
            one('nan_fade', NAN_A),
            one('nan_seconds', 0.75, NAN_B),
            one('nan_both', NAN_A, NAN_B),
            one('flags_only_bit_12', QUARTER, flags='0010000000'),
            one('flags_clear', QUARTER, flags='00' * FLAGS_SIZE),
            # The busy bit (0x02) and the bits beside it.
            one('busy_below_0', -1.0, busy=0x02),
            one('busy_exactly_0', QUARTER, busy=0xff),
            one('busy_above_0', 0.75, busy=0x02),
            one('busy_nan', NAN_A, busy=0x02),
            one('busy_other_bits', -1.0, busy=0xfd),
            one('busy_events_ready_80', -1.0, busy=0x02, ready=0x80),
            one('busy_events_not_ready', -1.0, busy=0x02, ready=0),
            one('busy_no_events', -1.0, busy=0x02, ready=None),
            one('idle_no_events_above_0', 0.75, ready=None),
            # What the calls change is read again after them.
            one('switch_switches_ghost', -1.0, other_flags='ff' * FLAGS_SIZE, switch_writes=[SWITCH_GHOST]),
            one('switch_writes_flags', -1.0, flags='00' * FLAGS_SIZE,
                switch_writes=[write('ghost', FLAGS, 'ff' * FLAGS_SIZE)]),
            one('switch_writes_fade', -1.0, switch_writes=[write('step', FADE, f(HALF))]),
            one('next_writes_fade', -1.0, next_writes=[write('step', FADE, f(HALF))]),
            one('next_writes_fade_above_1', -1.0, next_writes=[write('step', FADE, f(3.0))]),
            one('next_writes_negative_fade', QUARTER, next_writes=[write('step', FADE, f(-3.0))]),
            one('next_writes_nan_fade', QUARTER, next_writes=[write('step', FADE, f(NAN_B))]),
            one('next_switches_ghost', -1.0, other_flags='ff' * FLAGS_SIZE, next_writes=[SWITCH_GHOST]),
            one('next_sets_flags', -1.0, next_writes=[write('ghost', FLAGS, 'ff' * FLAGS_SIZE)])]


def main():
    if len(sys.argv) != 3 or sys.argv[2] not in ADDRESSES:
        print(__doc__, file=sys.stderr)
        return 2
    out = {'wait_load': wait_load_cases, 'init_message': init_message_cases, 'update_message': update_message_cases,
           'wait_fade_out': wait_fade_out_cases}[sys.argv[2]]()
    ids = [c['id'] for c in out]
    assert len(ids) == len(set(ids)), 'duplicate case ids'
    os.makedirs(sys.argv[1], exist_ok=True)
    for c in out:
        with open(os.path.join(sys.argv[1], f"{c['id']}.json"), 'w') as file:
            json.dump(c, file, indent=1)
    print(f'{len(out)} cases written to {sys.argv[1]}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
