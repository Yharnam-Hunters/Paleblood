#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Edge cases for the forward of a value while a byte is set (game/engine/forward_if_enabled.cpp), for tools/verify.py run.

usage: forward_if_enabled_cases.py OUT_DIR

0x02bf0230 is a scripted stub that returns one invented object per call (the first and the second
answer can differ); each object has its own vtable whose slot 0x2e8 is a scripted stub returning a
scripted value, compared with its arguments. The enable byte (+0x5f8) of the first answer starts
at 0, 1, 0x80 and 0xff; the second answer's byte at a different value (it is not checked); the
value is null, an invented buffer and a plain integer; the slot returns 0, 1, a pointer and values
with the high half set. Every case also scripts one more 0x02bf0230 answer and one more slot call:
the original never reaches them, so a replacement that calls too much fails on its call sequence.
Generated fixtures, not inputs recorded in a game run.
"""
import json
import os
import sys

ADDRESS = '0x02bd88c0'
TARGET = '0x02bf0230'
# Fake vtable targets (any address: the case stubs them).
TAKE_FIRST, TAKE_SECOND, TAKE_SPARE = '0x00500100', '0x00500180', '0x00500200'
OBJECT_SIZE, ENABLED, SLOT = 0x600, 0x5f8, 0x2e8


def case(cid, first_enabled, second_enabled=None, value='buf:value', ret=1):
    second_enabled = first_enabled if second_enabled is None else second_enabled
    c = {'schema': 1, 'address': ADDRESS, 'id': cid, 'returns': 'i64', 'args': {'rdi': value},
         'imports': [], 'stubs': [],
         'buffers': {'value': {'size': 0x10, 'bytes': '76' * 0x10}},
         'memory': []}
    for name, enabled, take in (('first', first_enabled, TAKE_FIRST), ('second', second_enabled, TAKE_SECOND),
                                ('spare', 0xff, TAKE_SPARE)):
        c['buffers'][name] = {'size': OBJECT_SIZE, 'bytes': '0b' * OBJECT_SIZE}
        c['buffers'][f'{name}_vtable'] = {'size': SLOT + 8}
        c['memory'] += [{'addr': f'buf:{name}+0', 'pointer': f'{name}_vtable+0x0'},
                        {'addr': f'buf:{name}+{ENABLED:#x}', 'bytes': f'{enabled:02x}'},
                        {'addr': f'buf:{name}_vtable+{SLOT:#x}', 'guest': take}]
    c['stubs'].append({'address': TARGET, 'argc': 0, 'argi': [], 'ret': 'buf:first'})
    if first_enabled:
        c['stubs'].append({'address': TARGET, 'argc': 0, 'argi': [], 'ret': 'buf:second'})
        c['stubs'].append({'address': TAKE_SECOND, 'argc': 2, 'argi': [0, 1], 'ret': ret})
    # What a wrong replacement could call on top: one more answer, and each object's slot once.
    c['stubs'].append({'address': TARGET, 'argc': 0, 'argi': [], 'ret': 'buf:spare'})
    c['stubs'].append({'address': TAKE_FIRST, 'argc': 2, 'argi': [0, 1], 'ret': 0x5151})
    c['stubs'].append({'address': TAKE_SECOND, 'argc': 2, 'argi': [0, 1], 'ret': 0x5252})
    c['stubs'].append({'address': TAKE_SPARE, 'argc': 2, 'argi': [0, 1], 'ret': 0x5353})
    return c


def cases():
    out = []
    for enabled in (0, 1, 0x80, 0xff):
        out.append(case(f'enabled_{enabled:02x}', enabled))
    out.append(case('first_on_second_off', 1, 0))
    out.append(case('first_off_second_on', 0, 1))
    for value, name in ((0, 'null'), (0x123456789, 'integer')):
        out.append(case(f'value_{name}', 1, value=value))
    for ret, name in ((0, '0'), ('buf:value', 'pointer'), (0xffffffff00000000, 'high_half'),
                      (0xffffffffffffffff, 'all_ones'), (0x80000000, 'bit_31')):
        out.append(case(f'returns_{name}', 1, ret=ret))
    return out


def main():
    if len(sys.argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    out = cases()
    os.makedirs(sys.argv[1], exist_ok=True)
    for c in out:
        with open(os.path.join(sys.argv[1], f"{c['id']}.json"), 'w') as f:
            json.dump(c, f, indent=1)
    print(f'{len(out)} cases written to {sys.argv[1]}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
