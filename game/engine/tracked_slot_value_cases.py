#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Edge cases for the tracked slot value setter (game/engine/tracked_slot_value.cpp), for tools/verify.py run.

usage: tracked_slot_value_cases.py OUT_DIR

The system's setter (0x00f6a370) is a scripted stub whose four arguments are compared; every case
scripts one call more than the original makes, so a replacement that calls when it should not
fails on its call sequence. Covered: no binding; a binding with slot INT32_MAX, INT32_MIN, -1, 0
and other slots; the new value equal to the one handed last, and different (0, -1, INT32_MIN,
INT32_MAX, small values); the binding's own stored value already equal to the new one (it is not
what is compared). Generated fixtures, not inputs recorded in a game run.
"""
import json
import os
import sys

ADDRESS = '0x02240270'
SETTER = '0x00f6a370'
NO_SLOT = 0x7fffffff


def u32(v):
    return (v & 0xffffffff).to_bytes(4, 'little').hex()


def case(cid, bound=True, slot=3, binding_value=11, handed=5, value=7):
    c = {'schema': 1, 'address': ADDRESS, 'id': cid, 'returns': 'void', 'imports': [], 'stubs': [], 'memory': [],
         'buffers': {'tracked': {'size': 0x60, 'bytes': '6d' * 0x60},
                     'binding': {'size': 0x48, 'bytes': '6e' * 0x48},
                     'system': {'size': 0x20, 'bytes': '6f' * 0x20}},
         'args': {'rdi': 'buf:tracked', 'rsi': value & 0xffffffff}}
    c['memory'].append({'addr': 'buf:tracked+0x38', 'pointer': 'binding+0x0'} if bound
                       else {'addr': 'buf:tracked+0x38', 'bytes': '00' * 8})
    c['memory'].append({'addr': 'buf:tracked+0x4c', 'bytes': u32(handed)})
    c['memory'] += [{'addr': 'buf:binding+0x30', 'bytes': u32(slot)},
                    {'addr': 'buf:binding+0x34', 'bytes': u32(binding_value)},
                    {'addr': 'buf:binding+0x38', 'pointer': 'system+0x0'}]
    for _ in range(2):
        c['stubs'].append({'address': SETTER, 'argc': 4, 'argi': [0, 1, 2, 3], 'ret': 0x5150})
    return c


def cases():
    out = [case('no_binding', bound=False), case('no_binding_same_value', bound=False, handed=7)]
    for slot in (NO_SLOT, -0x80000000, -1, 0, 1, 3, 0x7ffffffe):
        out.append(case(f'slot_{slot & 0xffffffff:08x}', slot=slot))
        out.append(case(f'slot_{slot & 0xffffffff:08x}_same_value', slot=slot, handed=7))
    for handed, value in ((0, -1), (-1, 0), (0x7fffffff, -0x80000000), (-0x80000000, 0x7fffffff), (1, 2),
                          (0x12345678, 0x12345679), (0, 0), (-1, -1)):
        out.append(case(f'value_{handed & 0xffffffff:08x}_to_{value & 0xffffffff:08x}', handed=handed, value=value))
    out.append(case('binding_holds_new_value', binding_value=7, handed=5, value=7))
    out.append(case('binding_holds_new_value_handed_same', binding_value=7, handed=7, value=7))
    return out


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    os.makedirs(sys.argv[1], exist_ok=True)
    out = cases()
    for c in out:
        with open(os.path.join(sys.argv[1], f"{c['id']}.json"), 'w') as f:
            json.dump(c, f, indent=1)
    print(f'{len(out)} cases written to {sys.argv[1]}')


if __name__ == '__main__':
    main()
