#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Edge cases for the SprjRemoIns steps (game/engine/remo_ins_steps.cpp), for tools/verify.py run.

usage: remo_ins_steps_cases.py OUT_DIR init|play_init|finish|warp_init|warp_update|warp_finish

The step object is an invented buffer (filled with a pattern, so a field written by mistake shows)
with a vtable of its own: slots +0x28 (go to a step) and +0x38 (done) are invented targets, and a
second vtable has other targets, so a stub that switches the vtable shows which one each call reads.
The step count (0x020f8580), the player's command (0x013741e0), the sound request (0x0238d8a0, its
key compared through the pointer, its answer written through the first argument), the player's
destruction (0x01373840), the fatal error report (0x024b55b0) and the handles' destructors are
scripted stubs compared in order with their arguments. The two singletons (SprjSound at 0x05940388,
FD4RemoManager at 0x058b22c0) and the default sound key (0x05528940) are set per case.

init: the source's flag byte, both ways on. play_init: the request byte, the id, SprjSound missing,
the new and the old sound handle and their counts. finish: the player, FD4RemoManager missing, the
handle's byte at +0xc. warp_init, warp_update: the request byte. All of them: the status byte, and
stubs that write the fields the step reads or writes after the call.

Every case also scripts spare calls per callee, so a call that should not happen is recorded instead
of running the real function. Generated fixtures, not inputs recorded in a game run.
"""
import json
import os
import struct
import sys

ADDRESSES = {'init': '0x020f4a70', 'play_init': '0x020f4ac0', 'finish': '0x020f5030',
             'warp_init': '0x020f50c0', 'warp_update': '0x020f5110', 'warp_finish': '0x020f5140'}

COUNT, COMMAND, MAKE_SOUND, DESTROY_PLAYER = '0x020f8580', '0x013741e0', '0x0238d8a0', '0x01373840'
FATAL = '0x024b55b0'
SPRJ_SOUND, REMO_MANAGER, DEFAULT_KEY = '0x05940388', '0x058b22c0', '0x05528940'
STACK_GUARD_SLOT = '0x057e3be0'   # the import slot that points at the stack guard
# Invented slot targets.
GO_TO, DONE, GO_TO_2, DONE_2 = '0x00500100', '0x00500200', '0x00500300', '0x00500400'
DESTRUCTORS = {'made': '0x00500500', 'old': '0x00500600', 'other': '0x00500700'}

STEP_SIZE = 0x150
NEXT_STEP, SOURCE, ID, REQUESTS, PLAYER, SOUND, STATUS = 0x54, 0xd0, 0xd8, 0xdc, 0xe0, 0xe8, 0x13c
HANDLE_REFERENCES, HANDLE_0C, HANDLE_14 = 0x8, 0xc, 0x14
SPARES = 3

STATUSES = (0x00, 0x07, 0xf8, 0xff)
# Every value of the two request bits, with the other bits all clear and all set.
REQUEST_BYTES = tuple(rest | bits for rest in (0x00, 0xfc) for bits in range(4))


def q(v):
    return struct.pack('<Q', v & 0xffffffffffffffff).hex()


def d(v):
    return struct.pack('<i', v).hex()


def field(offset, data):
    """A write of bytes to the step object, for a memory preset or a stub."""
    return {'addr': f'buf:step+{offset:#x}', 'bytes': data}


def point(offset, name):
    """The same for a pointer field; None is null."""
    if name is None:
        return field(offset, q(0))
    return {'addr': f'buf:step+{offset:#x}', 'pointer': name}


def singleton(address, name):
    return {'addr': address, 'bytes': q(0)} if name is None else {'addr': address, 'pointer': name}


SWITCH_VTABLE = {'addr': 'buf:step', 'pointer': 'vtable2'}


class Case:
    def __init__(self, variant, cid, status=0x5e, next_step=5):
        self.buffers = {'step': {'size': STEP_SIZE, 'bytes': 'a7' * STEP_SIZE}}
        self.memory = [{'addr': 'buf:step', 'pointer': 'vtable'}, field(NEXT_STEP, d(next_step)),
                       field(STATUS, f'{status:02x}')]
        self.first = {}   # the scripted calls of each callee that come before its spare ones
        self.data = {'schema': 1, 'address': ADDRESSES[variant], 'id': cid, 'returns': 'void',
                     'args': {'rdi': 'buf:step'}, 'imports': []}
        for name, go_to, done in (('vtable', GO_TO, DONE), ('vtable2', GO_TO_2, DONE_2)):
            self.buffers[name] = {'size': 0x40, 'bytes': 'e7' * 0x40}
            self.memory += [{'addr': f'buf:{name}+0x28', 'guest': go_to},
                            {'addr': f'buf:{name}+0x38', 'guest': done}]

    def buffer(self, name, size, fill):
        self.buffers[name] = {'size': size, 'bytes': fill * size}

    def handle(self, name, references, byte_0c=0):
        """A sound handle: its vtable's first slot is a destructor of its own."""
        fill = {'made': '31', 'old': '32', 'other': '33'}[name]
        self.buffer(name, 0x28, fill)
        self.buffer(f'{name}_vtable', 0x10, 'e8')
        self.memory += [{'addr': f'buf:{name}', 'pointer': f'{name}_vtable'},
                        {'addr': f'buf:{name}_vtable', 'guest': DESTRUCTORS[name]},
                        {'addr': f'buf:{name}+{HANDLE_REFERENCES:#x}', 'bytes': d(references)},
                        {'addr': f'buf:{name}+{HANDLE_0C:#x}', 'bytes': f'{byte_0c:02x}'}]

    def call(self, address, writes=(), ret=0):
        """The next scripted call of a callee, with what it writes and answers."""
        self.first.setdefault(address, []).append(entry(address, writes, ret))

    def report(self, arguments, writes=()):
        """The next fatal error report: four arguments with a singleton's name, three without."""
        self.first.setdefault(FATAL, []).append({'address': FATAL, 'argc': arguments, 'writes': list(writes)})

    def finish(self):
        stubs = []
        for address in (COUNT, COMMAND, MAKE_SOUND, DESTROY_PLAYER, GO_TO, DONE, GO_TO_2, DONE_2,
                        *DESTRUCTORS.values()):
            stubs += self.first.get(address, []) + [entry(address) for _ in range(SPARES)]
        stubs += self.first.get(FATAL, []) + [{'address': FATAL, 'argc': 3} for _ in range(SPARES)]
        return {**self.data, 'buffers': self.buffers, 'memory': self.memory, 'stubs': stubs}


def entry(address, writes=(), ret=0):
    out = {'address': address, 'argc': 1, 'ret': ret, 'writes': list(writes)}
    if address == MAKE_SOUND:
        # The answer goes to a local of the step, so its address is not compared.
        out.update({'argc': 3, 'argi': [1], 'argmem': [{'arg': 2, 'size': 8}]})
        if not any('arg' in w for w in writes):
            out['writes'].append({'arg': 0, 'offset': 0, 'bytes': q(0)})
    elif address == DESTROY_PLAYER:
        out['argc'] = 2
    elif address in (GO_TO, GO_TO_2):
        out.update({'argc': 2, 'argi': [0], 'argu32': [1]})
    return out


# ---- init ----------------------------------------------------------------------------------------

SOURCE_FLAG_WARP = 0x04  # remo_ins::source_flag_warp: the source asks for a warp

def init_case(cid, flags, status=0x5e, writes=()):
    """writes: what the first call (the count, or slot +0x28) stores."""
    c = Case('init', cid, status)
    c.buffer('source', 0x30, 'c5')
    c.memory += [point(SOURCE, 'source'), {'addr': 'buf:source+0x20', 'bytes': f'{flags:02x}'}]
    c.call(GO_TO if flags & SOURCE_FLAG_WARP else COUNT, writes)
    return c.finish()


def init_cases():
    out = [init_case(f'flags_{f:02x}', f) for f in (0x00, 0x04, 0xfb, 0xff, 0x02, 0x08)]
    for name, flags in (('play', 0xfb), ('warp', 0x04)):
        out += [init_case(f'{name}_status_{s:02x}', flags, s) for s in STATUSES]
        out += [init_case(f'{name}_call_writes_status', flags, writes=[field(STATUS, '56')]),
                init_case(f'{name}_call_writes_next_step', flags, writes=[field(NEXT_STEP, d(9))]),
                init_case(f'{name}_call_switches_vtable', flags, writes=[SWITCH_VTABLE])]
    return out


# ---- play_init -----------------------------------------------------------------------------------

def play_case(cid, requests=2, status=0x5e, cutscene=1234, key=0x1122334455667788, player='player',
              singleton_at='sound_a', made=1, old=None, same=False, command_writes=(), report_writes=None,
              make_writes=(), old_report_writes=None, made_reports=False, old_destroyed=(), made_destroyed=(),
              count_writes=()):
    """made / old: the count of the new handle and of the one already there (None: no handle).
    same: the request answers the handle already there. report_writes: what the missing SprjSound's
    report stores (None: no report expected); old_report_writes, made_reports: the same for the
    report of a bad count. old_destroyed / made_destroyed: what the destructors store."""
    c = Case('play_init', cid, status)
    c.buffer('guard', 0x10, '5a')
    c.memory.append({'addr': STACK_GUARD_SLOT, 'pointer': 'guard'})
    for name, fill in (('player', '41'), ('sound_a', '42'), ('sound_b', '43')):
        c.buffer(name, 0x20, fill)
    c.handle('made', 1 if made is None else made)
    c.handle('old', 1 if old is None else old)
    c.handle('other', 5)
    c.memory += [field(REQUESTS, f'{requests:02x}'), field(ID, d(cutscene)), point(PLAYER, player),
                 point(SOUND, None if old is None else 'old'), singleton(SPRJ_SOUND, singleton_at),
                 {'addr': DEFAULT_KEY, 'bytes': q(key)}]
    c.call(COMMAND, command_writes)
    if report_writes is not None:
        c.report(4, report_writes)
    if old_report_writes is not None:
        c.report(3, old_report_writes)
    if made_reports:
        c.report(3)
    answer = 'old' if same else 'made'
    c.call(MAKE_SOUND, [{'arg': 0, 'offset': 0, 'bytes': q(0)} if made is None and not same
                        else {'arg': 0, 'offset': 0, 'pointer': answer}, *make_writes])
    c.call(DESTRUCTORS['old'], old_destroyed)
    c.call(DESTRUCTORS['made'], made_destroyed)
    c.call(COUNT, count_writes)
    return c.finish()


def play_cases():
    out = [play_case(f'requests_{r:02x}', requests=r) for r in REQUEST_BYTES]
    for name, requests in (('wait', 0), ('end', 1), ('move_on', 2)):
        out += [play_case(f'{name}_status_{s:02x}', requests=requests, status=s) for s in STATUSES]
    # 429496730 * 10 is the first product that wraps for a positive id.
    out += [play_case(f'id_{i}'.replace('-', 'minus_'), cutscene=i)
            for i in (0, 1, -2, 0x7fffffff, -0x80000000, 429496729, 429496730)]
    out += [play_case('id_none', cutscene=-1),
            play_case('id_none_other_key', cutscene=-1, key=0x0000000500000006),
            play_case('player_null', player=None),
            # The player's command runs before SprjSound and the id are read.
            play_case('command_switches_sound', command_writes=[singleton(SPRJ_SOUND, 'sound_b')]),
            play_case('command_writes_id', command_writes=[field(ID, d(77))]),
            play_case('command_clears_sound', command_writes=[singleton(SPRJ_SOUND, None)], report_writes=()),
            play_case('command_requests_end', command_writes=[field(REQUESTS, '01')]),
            play_case('sound_missing', singleton_at=None, report_writes=()),
            play_case('sound_missing_then_stored', singleton_at=None,
                      report_writes=[singleton(SPRJ_SOUND, 'sound_b')]),
            play_case('sound_missing_report_writes_id', singleton_at=None, report_writes=[field(ID, d(88))]),
            play_case('sound_missing_report_clears_id', singleton_at=None, report_writes=[field(ID, d(-1))])]
    # The new handle, with none there before. A count of 0 or less at the answer shows the step's
    # own reference and its release: 0 goes through the destructor, -1 through the report.
    out += [play_case('made_none', made=None),
            play_case('made_count_1', made=1),
            play_case('made_count_2', made=2),
            play_case('made_count_0', made=0),
            play_case('made_count_minus_1', made=-1, made_reports=True),
            play_case('made_count_minus_2', made=-2, made_reports=True)]
    # The old handle dropped, with and without a new one.
    for name, made in (('replaced', 1), ('dropped', None)):
        out += [play_case(f'old_{name}_count_2', old=2, made=made),
                play_case(f'old_{name}_count_1', old=1, made=made),
                play_case(f'old_{name}_count_0', old=0, made=made, old_report_writes=()),
                play_case(f'old_{name}_count_minus_1', old=-1, made=made, old_report_writes=()),
                # The field is stored after the release, over what the release leaves there.
                play_case(f'old_{name}_destructor_writes_sound', old=1, made=made,
                          old_destroyed=[point(SOUND, 'other')]),
                play_case(f'old_{name}_report_writes_sound', old=0, made=made,
                          old_report_writes=[point(SOUND, 'other')])]
    # The answer is the handle already there: only the answer's reference is dropped.
    out += [play_case('same_count_2', old=2, same=True),
            play_case('same_count_1', old=1, same=True),
            play_case('same_count_0', old=0, same=True, old_report_writes=()),
            play_case('same_destructor_writes_sound', old=1, same=True, old_destroyed=[point(SOUND, 'other')]),
            play_case('same_destructor_clears_sound', old=1, same=True, old_destroyed=[point(SOUND, None)])]
    out += [  # The handle already there is read after the request.
            play_case('request_stores_sound', make_writes=[point(SOUND, 'other')]),
            play_case('request_clears_sound', old=3, make_writes=[point(SOUND, None)]),
            # The handle that gets the 2 is read again after the releases.
            play_case('made_destructor_writes_sound', made=0, made_destroyed=[point(SOUND, 'other')]),
            play_case('made_destructor_clears_sound', made=0, made_destroyed=[point(SOUND, None)]),
            play_case('count_switches_vtable', count_writes=[SWITCH_VTABLE]),
            play_case('count_writes_status', count_writes=[field(STATUS, '56')]),
            play_case('count_writes_next_step', count_writes=[field(NEXT_STEP, d(9))]),
            play_case('count_writes_handle', count_writes=[{'addr': f'buf:made+{HANDLE_14:#x}', 'bytes': d(9)}])]
    return out


# ---- finish --------------------------------------------------------------------------------------

def finish_case(cid, status=0x5e, player='player', manager='manager_a', report_writes=None, answer=0,
                destroy_writes=(), sound=None, next_step=5):
    """sound: the byte at +0xc of the handle (None: no handle). report_writes: as in play_case."""
    c = Case('finish', cid, status, next_step)
    for name, fill in (('player', '41'), ('player2', '44'), ('manager_a', '45'), ('manager_b', '46')):
        c.buffer(name, 0x20, fill)
    c.handle('old', 1, 0 if sound is None else sound)
    c.handle('other', 5, 0)
    c.memory += [point(PLAYER, player), point(SOUND, None if sound is None else 'old'),
                 singleton(REMO_MANAGER, manager)]
    if report_writes is not None:
        c.report(4, report_writes)
    c.call(DESTROY_PLAYER, destroy_writes, answer)
    return c.finish()


def finish_cases():
    out = [finish_case(f'status_{s:02x}', s) for s in STATUSES]
    out += [finish_case(f'no_player_status_{s:02x}', s, player=None) for s in STATUSES]
    out += [finish_case(f'handle_{b:02x}', sound=b) for b in (0, 2, 3, 4, 0x83, 0xff)]
    out += [finish_case('no_player_handle_00', player=None, sound=0),
            finish_case('no_player_handle_03', player=None, sound=3),
            finish_case('no_player_manager_missing', player=None, manager=None),
            finish_case('already_ended', player=None, next_step=-1),
            finish_case('player_not_listed', answer='buf:player'),
            finish_case('manager_missing', manager=None, report_writes=()),
            finish_case('manager_missing_then_stored', manager=None,
                        report_writes=[singleton(REMO_MANAGER, 'manager_b')]),
            # The player passed on is read after the report, null included.
            finish_case('report_writes_player', manager=None,
                        report_writes=[singleton(REMO_MANAGER, 'manager_b'), point(PLAYER, 'player2')]),
            finish_case('report_clears_player', manager=None, report_writes=[point(PLAYER, None)]),
            finish_case('report_writes_status', manager=None, report_writes=[field(STATUS, '57')]),
            # What the destruction leaves in the fields the step reads or writes after it.
            finish_case('destroy_writes_player', destroy_writes=[point(PLAYER, 'player2')]),
            finish_case('destroy_stores_sound', destroy_writes=[point(SOUND, 'other')]),
            finish_case('destroy_clears_sound', sound=0, destroy_writes=[point(SOUND, None)]),
            finish_case('destroy_writes_handle_byte', sound=0,
                        destroy_writes=[{'addr': f'buf:old+{HANDLE_0C:#x}', 'bytes': '03'}]),
            finish_case('destroy_writes_next_step', destroy_writes=[field(NEXT_STEP, d(9))]),
            finish_case('destroy_writes_status', destroy_writes=[field(STATUS, '57')])]
    return out


# ---- the three dummy steps -----------------------------------------------------------------------

def warp_case(variant, cid, requests=2, status=0x5e, next_step=5, count_writes=(), done_writes=()):
    c = Case(variant, cid, status, next_step)
    c.memory.append(field(REQUESTS, f'{requests:02x}'))
    c.call(COUNT, count_writes)
    c.call(DONE, done_writes)
    return c.finish()


def warp_init_cases():
    out = [warp_case('warp_init', f'requests_{r:02x}', r) for r in REQUEST_BYTES]
    for name, requests in (('wait', 0), ('end', 1), ('move_on', 2)):
        out += [warp_case('warp_init', f'{name}_status_{s:02x}', requests, s) for s in STATUSES]
    out += [warp_case('warp_init', 'count_switches_vtable', count_writes=[SWITCH_VTABLE]),
            warp_case('warp_init', 'count_writes_status', count_writes=[field(STATUS, '56')]),
            warp_case('warp_init', 'count_requests_end', count_writes=[field(REQUESTS, '01')]),
            warp_case('warp_init', 'count_writes_next_step', count_writes=[field(NEXT_STEP, d(9))])]
    return out


def warp_update_cases():
    out = [warp_case('warp_update', f'requests_{r:02x}', r) for r in REQUEST_BYTES]
    out += [warp_case('warp_update', f'status_{s:02x}', 0, s) for s in STATUSES]
    # The request byte is read after both calls, and the -1 goes over what they store.
    for name in ('count', 'done'):
        out += [warp_case('warp_update', f'{name}_requests_end', 0,
                          **{f'{name}_writes': [field(REQUESTS, '01')]}),
                warp_case('warp_update', f'{name}_clears_request', 1,
                          **{f'{name}_writes': [field(REQUESTS, '00')]}),
                warp_case('warp_update', f'{name}_writes_next_step', 0,
                          **{f'{name}_writes': [field(NEXT_STEP, d(9))]}),
                warp_case('warp_update', f'{name}_writes_next_step_end', 1,
                          **{f'{name}_writes': [field(NEXT_STEP, d(9))]})]
    out.append(warp_case('warp_update', 'count_switches_vtable', count_writes=[SWITCH_VTABLE]))
    return out


def warp_finish_cases():
    out = [warp_case('warp_finish', f'status_{s:02x}', status=s) for s in STATUSES]
    out += [warp_case('warp_finish', f'next_step_{n}'.replace('-', 'minus_'), next_step=n) for n in (0, 6, -1)]
    return out


def main():
    if len(sys.argv) != 3 or sys.argv[2] not in ADDRESSES:
        print(__doc__, file=sys.stderr)
        return 2
    out = {'init': init_cases, 'play_init': play_cases, 'finish': finish_cases, 'warp_init': warp_init_cases,
           'warp_update': warp_update_cases, 'warp_finish': warp_finish_cases}[sys.argv[2]]()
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
