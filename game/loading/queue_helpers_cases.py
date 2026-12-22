#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Edge cases for the loading queue helpers (game/loading/queue_helpers.cpp), for tools/verify.py run.

usage: queue_helpers_cases.py OUT_DIR construct|destroy|cancel

- construct / destroy: a null info and an info, over a handle filled with junk; the reference
  calls (0x02a3a300, 0x024bd930) are stubbed.
- cancel: every state from 0 to 0xf and states with high bits, with and without the flag, and
  flag arguments with junk above the low byte.
Generated fixtures, not inputs recorded in a game run.
"""
import json
import os
import struct
import sys

ADDRESSES = {'construct': '0x024bd470', 'destroy': '0x024bd4c0', 'cancel': '0x024dd8a0'}
RETURNS = {'construct': 'void', 'destroy': 'void', 'cancel': 'i8'}
ADD_REFERENCE = '0x02a3a300'
RELEASE = '0x024bd930'
STATE = 0x160


def base(variant, cid):
    return {'schema': 1, 'address': ADDRESSES[variant], 'id': cid, 'returns': RETURNS[variant], 'args': {},
            'buffers': {}, 'memory': [], 'imports': [], 'stubs': []}


def handle_case(variant, cid, info=True, vtable=0x1111111111111111):
    c = base(variant, cid)
    data = bytearray(b'\x5e' * 0x20)
    struct.pack_into('<Q', data, 0, vtable)
    c['buffers'] = {'handle': {'size': 0x20, 'bytes': data.hex()}, 'info': {'size': 0x40, 'bytes': '9b' * 0x40}}
    c['args'] = {'rdi': 'buf:handle'}
    if variant == 'construct':
        c['args']['rsi'] = 'buf:info' if info else 0
        if info:
            c['stubs'] = [{'address': ADD_REFERENCE, 'argc': 1, 'ret': '0x55'}]
    else:
        c['memory'] = [{'addr': 'buf:handle+0x8', 'pointer': 'info'} if info else
                       {'addr': 'buf:handle+0x8', 'bytes': '00' * 8}]
        if info:
            c['stubs'] = [{'address': RELEASE, 'argc': 1, 'ret': '0x55'}]
    return c


def handle_cases(variant):
    return [handle_case(variant, 'null_info', info=False),
            handle_case(variant, 'with_info'),
            handle_case(variant, 'null_vtable_with_info', vtable=0),
            handle_case(variant, 'null_vtable_null_info', info=False, vtable=0)]


def cancel_case(state, flag):
    c = base('cancel', f'state_{state:08x}_flag_{flag:x}')
    data = bytearray(b'\x6c' * 0x170)
    struct.pack_into('<I', data, STATE, state)
    c['buffers'] = {'task': {'size': len(data), 'bytes': data.hex()}}
    c['args'] = {'rdi': 'buf:task', 'rsi': flag}
    return c


def cancel_cases():
    states = list(range(0x10)) + [0xfffffffb, 0xfffffff8, 0xffffffff, 0x80000000, 0x7ffffff0]
    out = [cancel_case(s, f) for s in states for f in (0, 1)]
    out += [cancel_case(0, 0xff00), cancel_case(0, 0xff01), cancel_case(0x10, 0xffffffffffffff01)]
    return out


def cases(variant):
    if variant in ('construct', 'destroy'):
        return handle_cases(variant)
    return cancel_cases()


def main():
    if len(sys.argv) != 3 or sys.argv[2] not in ADDRESSES:
        print(__doc__, file=sys.stderr)
        return 2
    out = cases(sys.argv[2])
    os.makedirs(sys.argv[1], exist_ok=True)
    for c in out:
        with open(os.path.join(sys.argv[1], f"{c['id']}.json"), 'w') as f:
            json.dump(c, f, indent=1)
    print(f'{len(out)} cases written to {sys.argv[1]}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
