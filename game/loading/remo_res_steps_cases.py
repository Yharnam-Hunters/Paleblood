#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Edge cases for the SprjRemoRes steps (game/loading/remo_res_steps.cpp), for tools/verify.py run.

usage: remo_res_steps_cases.py OUT_DIR load_init|remobnd_init|remobnd_wait|map_tpf_init|map_tpf_wait|
                                       is_ready|is_empty

The step is an invented buffer (filled with a pattern, so a field written by mistake shows) with an
invented vtable. Its slots +0x28 (go to a step) and +0x38 (mark done), the step count (0x02105cf0),
the map check (0x02100ee0), the two path builders (0x02106bc0 and 0x01ec8640, which write the string
they are given), the two file requests (0x01823070 and 0x01823450), the strings' free (slot +0x70 of
an invented allocator each) and the fatal report (0x024b55b0) are scripted stubs, compared in order
with their arguments. The SprjFile singleton (0x0593b118) points at an invented object or is null.

Every step runs with the four values of bits 0 and 1 of the flags, with the other bits all clear and
all set. Stubs also write what the step reads or writes around them (the flags, the vtable, the
singleton, the file fields), so the order of each read and store against the calls shows.

Every case also scripts spare calls per callee, so a call that should not happen is recorded instead
of running the real function. Generated fixtures, not inputs recorded in a game run.
"""
import json
import os
import struct
import sys

ADDRESSES = {'load_init': '0x02101000', 'remobnd_init': '0x02101050', 'remobnd_wait': '0x02101200',
             'map_tpf_init': '0x02102210', 'map_tpf_wait': '0x02102270', 'is_ready': '0x021022d0',
             'is_empty': '0x02102770'}

COUNT, MAP_CHECK, FATAL = '0x02105cf0', '0x02100ee0', '0x024b55b0'
REMOBND_PATH, MSB_PATH = '0x02106bc0', '0x01ec8640'
REQUEST_REMOBND, REQUEST_MSB = '0x01823070', '0x01823450'
SPRJ_FILE = '0x0593b118'
# Invented slot targets: the step's vtable, a second one a stub can switch it to, and the free.
GO_TO, DONE, GO_TO_2, DONE_2, FREE = '0x00500100', '0x00500200', '0x00500300', '0x00500400', '0x00500500'

STEP_SIZE, VTABLE_SIZE, FILE_SIZE = 0x100, 0x40, 0x80
REMO_ID, MAP_ID, FLAGS, REMOBND_FILE, MSB_FILE = 0xd8, 0xdc, 0xec, 0xf0, 0xf8
FILE_STATE, LOADED = 0x78, 4
UNLOAD_INIT, LOAD_INIT = 9, 1
WANTED = 0x02
STRING_TEXT, STRING_SIZE, STRING_CAPACITY, STRING_ALLOCATOR, STRING_OWNS = 0x08, 0x18, 0x20, 0x28, 0x30
INLINE_CAPACITY = 7   # the longest text a string keeps inline
TEXT_BYTES = 16
STUB_FLAGS = 0x89     # what a stub stores in the flags: no step stores this value itself


def q(v):
    return struct.pack('<Q', v & 0xffffffffffffffff).hex()


def u32(v):
    return struct.pack('<I', v).hex()


def wide(text):
    return text.encode('utf-16-le').ljust(TEXT_BYTES, b'\0').hex()


def wanted(flags):
    return flags & 3 == WANTED


def set_flags(value=STUB_FLAGS):
    return {'addr': f'buf:step+{FLAGS:#x}', 'bytes': f'{value:02x}'}


def set_file(offset, name='stray'):
    return {'addr': f'buf:step+{offset:#x}', 'pointer': name}


def set_singleton(name):
    """The singleton pointed at the object called name, or null."""
    return {'addr': SPRJ_FILE, 'pointer': name} if name else {'addr': SPRJ_FILE, 'bytes': q(0)}


SWITCH_VTABLE = {'addr': 'buf:step', 'pointer': 'vtable2'}


def base(variant, cid, flags):
    c = {'schema': 1, 'address': ADDRESSES[variant], 'id': cid, 'returns': 'void',
         'buffers': {'step': {'size': STEP_SIZE, 'bytes': 'a7' * STEP_SIZE},
                     'vtable': {'size': VTABLE_SIZE, 'bytes': 'c1' * VTABLE_SIZE},
                     'vtable2': {'size': VTABLE_SIZE, 'bytes': 'c2' * VTABLE_SIZE},
                     'sprj': {'size': 0x10, 'bytes': '53' * 0x10},
                     'sprj2': {'size': 0x10, 'bytes': '54' * 0x10}},
         'args': {'rdi': 'buf:step'}, 'imports': [], 'stubs': [],
         'memory': [{'addr': 'buf:step', 'pointer': 'vtable'},
                    {'addr': 'buf:vtable+0x28', 'guest': GO_TO}, {'addr': 'buf:vtable+0x38', 'guest': DONE},
                    {'addr': 'buf:vtable2+0x28', 'guest': GO_TO_2}, {'addr': 'buf:vtable2+0x38', 'guest': DONE_2},
                    {'addr': f'buf:step+{REMO_ID:#x}', 'bytes': u32(10203040)},
                    {'addr': f'buf:step+{MAP_ID:#x}', 'bytes': u32(0x18010000)},
                    set_flags(flags), set_singleton('sprj')]}
    for name, fill in (('remobnd', '61'), ('msb', '62'), ('stray', '63')):
        c['buffers'][name] = {'size': FILE_SIZE, 'bytes': fill * FILE_SIZE}
    # Each path has a text and an allocator of its own.
    for name, fill, text in (('remobnd', 'd1', 'remo-ab'), ('msb', 'd2', 'msb-cde')):
        c['buffers'][f'{name}_text'] = {'size': TEXT_BYTES, 'bytes': wide(text)}
        c['buffers'][f'{name}_heap'] = {'size': 0x10, 'bytes': fill * 0x10}
        c['memory'].append({'addr': f'buf:{name}_heap', 'pointer': 'heap_vtable'})
    c['buffers']['heap_vtable'] = {'size': 0x78, 'bytes': 'c3' * 0x78}
    c['memory'].append({'addr': 'buf:heap_vtable+0x70', 'guest': FREE})
    return c


# ---- calls ---------------------------------------------------------------------------------------

def count(*writes):
    return {'address': COUNT, 'argc': 1, 'writes': list(writes)}


def done(*writes, slot=DONE):
    return {'address': slot, 'argc': 1, 'writes': list(writes)}


def go_to(*writes, slot=GO_TO):
    return {'address': slot, 'argc': 2, 'argi': [0], 'argu32': [1], 'writes': list(writes)}


def map_check(answer, *writes):
    return {'address': MAP_CHECK, 'argc': 1, 'ret': answer, 'writes': list(writes)}


def report(*writes):
    return {'address': FATAL, 'argc': 4, 'argi': [0, 2, 3], 'argu32': [1], 'writes': list(writes)}


def free(*writes):
    return {'address': FREE, 'argc': 2, 'writes': list(writes)}


def build_path(address, name, text, heap, *writes):
    """A builder: writes the whole string, its text inline or in a buffer (then the capacity is 8)."""
    capacity = INLINE_CAPACITY + 1 if heap else INLINE_CAPACITY
    text_write = {'pointer': f'{name}_text'} if heap else {'bytes': wide(text)}
    return {'address': address, 'argc': 2, 'argmem': [{'arg': 1, 'size': 4}],
            'writes': [{'arg': 0, 'offset': STRING_TEXT, **text_write},
                       {'arg': 0, 'offset': STRING_SIZE, 'bytes': q(len(text))},
                       {'arg': 0, 'offset': STRING_CAPACITY, 'bytes': q(capacity)},
                       {'arg': 0, 'offset': STRING_ALLOCATOR, 'pointer': f'{name}_heap'},
                       {'arg': 0, 'offset': STRING_OWNS, 'bytes': '01'}, *writes]}


def remobnd_path(heap=False, *writes):
    return build_path(REMOBND_PATH, 'remobnd', 'remo-ab', heap, *writes)


def msb_path(heap=False, *writes):
    return build_path(MSB_PATH, 'msb', 'msb-cde', heap, *writes)


def request(address, name, *writes, answer=True, compare_text=True):
    """A file request. Its path is compared as text too, unless the case is there for the pointer."""
    s = {'address': address, 'argc': 3 if address == REQUEST_MSB else 2,
         'ret': f'buf:{name}' if answer else 0, 'writes': list(writes)}
    if compare_text:
        s['argmem'] = [{'arg': 1, 'size': TEXT_BYTES}]
    return s


def finish(c):
    """Adds the spare calls."""
    c['stubs'] += [count(), done(), done(), done(slot=DONE_2), go_to(), go_to(slot=GO_TO_2), map_check(0),
                   remobnd_path(), msb_path(), request(REQUEST_REMOBND, 'stray', compare_text=False),
                   request(REQUEST_MSB, 'stray', compare_text=False), free(), free(), report(), report()]
    return c


# Every value of bits 0 and 1, with the other bits all clear and all set.
ALL_FLAGS = [other | low for other in (0x00, 0xfc) for low in range(4)]


def unwanted_cases(variant):
    """The load not wanted: every step but is_empty only goes to STEP_Unload_Init, with both files
    loaded."""
    out = []
    files = [w for at, name in ((REMOBND_FILE, 'remobnd'), (MSB_FILE, 'msb'))
             for w in (set_file(at, name), {'addr': f'buf:{name}+{FILE_STATE:#x}', 'bytes': f'{LOADED:02x}'})]
    for flags in [f for f in ALL_FLAGS if not wanted(f)]:
        c = base(variant, f'not_wanted_flags_{flags:02x}', flags)
        c['memory'] += files
        c['stubs'].append(go_to())
        out.append(finish(c))
    # The slot stores the flags: the step stored its own before.
    c = base(variant, 'not_wanted_go_to_writes_flags', 0xfc)
    c['memory'] += files
    c['stubs'].append(go_to(set_flags()))
    return out + [finish(c)]


def step_case(variant, cid, flags, *stubs):
    c = base(variant, cid, flags)
    c['stubs'] += stubs
    return finish(c)


# ---- load_init -----------------------------------------------------------------------------------

def load_init_cases():
    v = 'load_init'
    out = [step_case(v, f'wanted_flags_{f:02x}', f, count(), done()) for f in ALL_FLAGS + [0x22, 0x42, 0x9e]
           if wanted(f)]
    return out + unwanted_cases(v) + [
        step_case(v, 'count_writes_flags', 0xfe, count(set_flags()), done()),
        step_case(v, 'count_switches_vtable', 0x02, count(SWITCH_VTABLE), done(slot=DONE_2))]


# ---- remobnd_init --------------------------------------------------------------------------------

def remobnd_case(cid, flags=0x06, sprj='sprj', reports=(None, None), heaps=(False, False), writes=None,
                 answers=(True, True), compare_text=True, done_slot=DONE):
    """reports: the writes of the report before each request (None: no report expected). writes: extra
    writes per call, by name."""
    w = {k: v if isinstance(v, tuple) else (v,) for k, v in (writes or {}).items()}
    c = base('remobnd_init', cid, flags)
    c['memory'].append(set_singleton(sprj))
    s = c['stubs']
    if reports[0] is not None:
        s.append(report(*reports[0]))
    s += [remobnd_path(heaps[0], *w.get('remobnd_path', ())),
          request(REQUEST_REMOBND, 'remobnd', *w.get('request_remobnd', ()), answer=answers[0],
                  compare_text=compare_text)]
    if heaps[0]:
        s.append(free(*w.get('free_remobnd', ())))
    if reports[1] is not None:
        s.append(report(*reports[1]))
    s += [msb_path(heaps[1], *w.get('msb_path', ())),
          request(REQUEST_MSB, 'msb', *w.get('request_msb', ()), answer=answers[1], compare_text=compare_text)]
    if heaps[1]:
        s.append(free(*w.get('free_msb', ())))
    s += [count(*w.get('count', ())), done(slot=done_slot)]
    return finish(c)


def remobnd_init_cases():
    v = 'remobnd_init'
    null, other = set_singleton(None), set_singleton('sprj2')
    strays = (set_file(REMOBND_FILE), set_file(MSB_FILE))
    return unwanted_cases(v) + [
        # Bit 2 clear: the step only waits.
        step_case(v, 'bit_2_clear_flags_02', 0x02),
        step_case(v, 'bit_2_clear_flags_fa', 0xfa),
        remobnd_case('requested_flags_06'),
        remobnd_case('requested_flags_fe', flags=0xfe),
        # Texts inline (7 characters) and on the heap (capacity 8).
        remobnd_case('heap_paths', heaps=(True, True)),
        remobnd_case('heap_remobnd_path', heaps=(True, False)),
        remobnd_case('heap_msb_path', heaps=(False, True)),
        remobnd_case('inline_paths_by_pointer', compare_text=False),
        # Requests that answer null: stored, and the step goes on.
        remobnd_case('remobnd_request_null', answers=(False, True)),
        remobnd_case('msb_request_null', answers=(True, False)),
        # The singleton missing: reported, then read again, whatever it holds.
        remobnd_case('singleton_missing_then_set', sprj=None, reports=((set_singleton('sprj'),), None)),
        remobnd_case('singleton_stays_missing', sprj=None, reports=((), ())),
        remobnd_case('singleton_missing_second_time', reports=(None, (other,)), writes={'request_remobnd': null}),
        # The singleton switched during a pair: that pair keeps the one it took before its path.
        remobnd_case('remobnd_path_switches_singleton', writes={'remobnd_path': other}),
        remobnd_case('remobnd_path_clears_singleton', reports=(None, ()), writes={'remobnd_path': null}),
        remobnd_case('request_switches_singleton', writes={'request_remobnd': other}),
        remobnd_case('free_switches_singleton', heaps=(True, False), writes={'free_remobnd': other}),
        remobnd_case('msb_path_switches_singleton', writes={'msb_path': other}),
        # Each file is stored after its request and before its free.
        remobnd_case('requests_write_files', writes={'request_remobnd': strays, 'request_msb': strays}),
        remobnd_case('remobnd_free_writes_files', heaps=(True, True), writes={'free_remobnd': strays}),
        remobnd_case('msb_free_writes_files', heaps=(True, True), writes={'free_msb': strays}),
        remobnd_case('report_writes_files', reports=(None, (*strays, other)), writes={'request_remobnd': null}),
        remobnd_case('count_writes_files', writes={'count': strays}),
        # The flags are read once, and the vtable after the count.
        remobnd_case('remobnd_path_writes_flags', writes={'remobnd_path': set_flags()}),
        remobnd_case('count_switches_vtable', writes={'count': SWITCH_VTABLE}, done_slot=DONE_2)]


# ---- remobnd_wait --------------------------------------------------------------------------------

def wait_case(cid, remobnd, msb, flags=WANTED, count_writes=(), done_slot=DONE):
    """remobnd, msb: each file's state byte, or None for a null pointer."""
    c = base('remobnd_wait', cid, flags)
    for name, at, state in (('remobnd', REMOBND_FILE, remobnd), ('msb', MSB_FILE, msb)):
        if state is None:
            c['memory'].append({'addr': f'buf:step+{at:#x}', 'bytes': q(0)})
        else:
            c['memory'] += [set_file(at, name), {'addr': f'buf:{name}+{FILE_STATE:#x}', 'bytes': f'{state:02x}'}]
    if not wanted(flags):
        c['stubs'].append(go_to())
    elif remobnd == LOADED and msb == LOADED:
        c['stubs'] += [count(*count_writes), done(slot=done_slot)]
    return finish(c)


def remobnd_wait_cases():
    out = unwanted_cases('remobnd_wait')
    out += [wait_case('both_loaded', LOADED, LOADED), wait_case('both_loaded_flags_fe', LOADED, LOADED, flags=0xfe),
            wait_case('neither_loaded', 1, 1),
            # The files are not looked at when the load is not wanted, nor the second one while the
            # first one is loading.
            wait_case('not_wanted_no_files', None, None, flags=0x01),
            wait_case('remobnd_loading_no_msb', 1, None),
            wait_case('count_switches_vtable', LOADED, LOADED, count_writes=(SWITCH_VTABLE,), done_slot=DONE_2)]
    for state in (0, 3, 5, 0x84):
        out += [wait_case(f'remobnd_state_{state:02x}', state, LOADED), wait_case(f'msb_state_{state:02x}', LOADED, state)]
    return out


# ---- map_tpf_init --------------------------------------------------------------------------------

def map_tpf_init_cases():
    v = 'map_tpf_init'
    on = (count(), done())
    return unwanted_cases(v) + [
        step_case(v, 'bit_4_clear_flags_02', 0x02, map_check(0)),
        step_case(v, 'bit_4_clear_flags_ee', 0xee, map_check(0)),
        step_case(v, 'bit_4_clear_answer_1', 0x02, map_check(1)),
        step_case(v, 'bit_4_set_flags_12', 0x12, map_check(0), *on),
        step_case(v, 'bit_4_set_flags_fe', 0xfe, map_check(0), *on),
        step_case(v, 'bit_4_set_answer_1', 0x12, map_check(1), *on),
        # The flags are read again after the check, for bit 4 alone.
        step_case(v, 'check_sets_bit_4', 0x02, map_check(0, set_flags(0x12)), *on),
        step_case(v, 'check_clears_bit_4', 0x12, map_check(1, set_flags(0x02))),
        step_case(v, 'check_leaves_only_bit_4', 0x02, map_check(0, set_flags(0x10)), *on),
        step_case(v, 'count_switches_vtable', 0x12, map_check(0), count(SWITCH_VTABLE), done(slot=DONE_2))]


# ---- map_tpf_wait --------------------------------------------------------------------------------

def map_tpf_wait_cases():
    v = 'map_tpf_wait'
    on = (count(), done())
    return unwanted_cases(v) + [
        step_case(v, 'answer_0', 0x02, map_check(0)),
        step_case(v, 'answer_0_flags_fe', 0xfe, map_check(0)),
        # Only the low byte of the answer counts.
        step_case(v, 'answer_0_high_bytes_set', 0x02, map_check(0x5a5a5a00)),
        step_case(v, 'answer_1', 0x02, map_check(1), *on),
        step_case(v, 'answer_1_flags_fe', 0xfe, map_check(1), *on),
        step_case(v, 'answer_80', 0x02, map_check(0x80), *on),
        step_case(v, 'check_writes_flags', 0x02, map_check(1, set_flags(0x01)), *on),
        step_case(v, 'count_switches_vtable', 0x02, map_check(1), count(SWITCH_VTABLE), done(slot=DONE_2))]


# ---- is_ready ------------------------------------------------------------------------------------

def is_ready_cases():
    v = 'is_ready'
    out = [step_case(v, f'wanted_flags_{f:02x}', f, map_check(0)) for f in ALL_FLAGS + [0xde] if wanted(f)]
    return out + unwanted_cases(v) + [
        step_case(v, 'not_wanted_flags_dc', 0xdc, go_to()),
        step_case(v, 'answer_1', 0x02, map_check(1)),
        step_case(v, 'check_writes_flags', 0x02, map_check(0, set_flags()))]


# ---- is_empty ------------------------------------------------------------------------------------

def is_empty_cases():
    v = 'is_empty'
    out = []
    for flags in ALL_FLAGS + [0xbc, 0xbd, 0xbe, 0xbf]:
        calls = (go_to(), done()) if wanted(flags) else (count(), done()) if flags & 1 else ()
        out.append(step_case(v, f'flags_{flags:02x}', flags, *calls))
    return out + [
        step_case(v, 'go_to_writes_flags', 0x02, go_to(set_flags()), done()),
        step_case(v, 'go_to_switches_vtable', 0x02, go_to(SWITCH_VTABLE), done(slot=DONE_2)),
        step_case(v, 'count_writes_flags', 0x01, count(set_flags()), done()),
        step_case(v, 'count_switches_vtable', 0x01, count(SWITCH_VTABLE), done(slot=DONE_2))]


def main():
    if len(sys.argv) != 3 or sys.argv[2] not in ADDRESSES:
        print(__doc__, file=sys.stderr)
        return 2
    out = {'load_init': load_init_cases, 'remobnd_init': remobnd_init_cases, 'remobnd_wait': remobnd_wait_cases,
           'map_tpf_init': map_tpf_init_cases, 'map_tpf_wait': map_tpf_wait_cases, 'is_ready': is_ready_cases,
           'is_empty': is_empty_cases}[sys.argv[2]]()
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
