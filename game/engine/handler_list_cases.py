#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Edge cases for the two handler list walks (game/engine/handler_list.cpp), for tools/verify.py run.

usage: handler_list_cases.py OUT_DIR MODE

MODE: any (0x025c4200), notify (0x025c41a0).

Each handler has its own vtable whose slot is its own scripted stub, so the order and the number
of calls are compared; every case scripts one more answer per handler than the original asks for.
- any: 0 to 5 handlers, answering 0 or 1 in every pattern up to four handlers, answers with junk
  above the low byte (only the byte counts); a handler that is the owner itself and moves the end
  past it, or onto itself, when asked (the end is read again after each call).
- notify: 0 to 5 handlers, the two values compared; the owner passed as the first value, its stub
  moving the end and the begin (the range is read once, before the first call).
Generated fixtures, not inputs recorded in a game run.
"""
import itertools
import json
import os
import sys

ADDRESSES = {'any': '0x025c4200', 'notify': '0x025c41a0'}
SLOTS = {'any': 0x40, 'notify': 0x20}
BEGIN, END = 0xb8, 0xc0
OWNER_SIZE = 0xd0


def base(mode, cid, count):
    c = {'schema': 1, 'address': ADDRESSES[mode], 'id': cid, 'returns': 'i8' if mode == 'any' else 'void',
         'imports': [], 'stubs': [], 'memory': [],
         'buffers': {'owner': {'size': OWNER_SIZE, 'bytes': '4f' * OWNER_SIZE},
                     'list': {'size': 8 * max(count, 1) + 8, 'bytes': '4c' * (8 * max(count, 1) + 8)}}}
    for i in range(count):
        c['buffers'][f'h{i}'] = {'size': 0x10, 'bytes': '48' * 0x10}
        c['buffers'][f'h{i}_vtable'] = {'size': SLOTS[mode] + 8}
        c['memory'] += [{'addr': f'buf:list+{8 * i:#x}', 'pointer': f'h{i}+0x0'},
                        {'addr': f'buf:h{i}+0x0', 'pointer': f'h{i}_vtable+0x0'},
                        {'addr': f'buf:h{i}_vtable+{SLOTS[mode]:#x}', 'guest': f'{0x00500000 + 0x100 * i:#010x}'}]
    c['memory'] += [{'addr': f'buf:owner+{BEGIN:#x}', 'pointer': 'list+0x0'},
                    {'addr': f'buf:owner+{END:#x}', 'pointer': f'list+{8 * count:#x}'}]
    return c


def slot(i):
    return f'{0x00500000 + 0x100 * i:#010x}'


def any_case(cid, answers):
    c = base('any', cid, len(answers))
    c['args'] = {'rdi': 'buf:owner'}
    for i, a in enumerate(answers):
        c['stubs'].append({'address': slot(i), 'argc': 1, 'argi': [0], 'ret': a})
        c['stubs'].append({'address': slot(i), 'argc': 1, 'argi': [0], 'ret': 0x77})
    return c


def any_owner_moves_end(cid, new_end_index):
    """Handler 0 is the owner itself: when asked it moves the end to list[new_end_index] and
    answers 0; handler 1 answers 1."""
    c = base('any', cid, 2)
    c['args'] = {'rdi': 'buf:owner'}
    c['memory'] = [m for m in c['memory'] if m['addr'] not in ('buf:list+0x0',)]
    c['buffers']['owner_vtable'] = {'size': 0x48}
    c['memory'] += [{'addr': 'buf:list+0x0', 'pointer': 'owner+0x0'},
                    {'addr': 'buf:owner+0x0', 'pointer': 'owner_vtable+0x0'},
                    {'addr': 'buf:owner_vtable+0x40', 'guest': '0x00500f00'}]
    c['stubs'].append({'address': '0x00500f00', 'argc': 1, 'argi': [0], 'ret': 0,
                       'writes': [{'arg': 0, 'offset': END, 'pointer': f'list+{8 * new_end_index:#x}'}]})
    c['stubs'].append({'address': '0x00500f00', 'argc': 1, 'argi': [0], 'ret': 0x77})
    c['stubs'].append({'address': slot(1), 'argc': 1, 'argi': [0], 'ret': 1})
    c['stubs'].append({'address': slot(1), 'argc': 1, 'argi': [0], 'ret': 0x77})
    return c


def any_owner_moves_begin(cid):
    """Handler 0 is the owner itself: when asked it moves the begin to list[1] (read only once by
    the original, so the walk goes on to handler 1 regardless) and answers 0; handler 1 answers 1."""
    c = any_owner_moves_end(cid, 2)
    stub = c['stubs'][0]
    stub['writes'] = [{'arg': 0, 'offset': BEGIN, 'pointer': 'list+0x10'}]
    return c


def notify_case(cid, count, first='buf:first', second=0x1234567890abcdef, move=None):
    c = base('notify', cid, count)
    c['buffers']['first'] = {'size': 0x10, 'bytes': '46' * 0x10}
    c['args'] = {'rdi': 'buf:owner', 'rsi': first, 'rdx': second}
    for i in reversed(range(count)):
        stub = {'address': slot(i), 'argc': 3, 'argi': [0, 1, 2], 'ret': 0x5150 + i}
        if move is not None and i == count - 1:
            stub['writes'] = [{'arg': 1, 'offset': END, 'pointer': f'list+{8 * move[1]:#x}'},
                              {'arg': 1, 'offset': BEGIN, 'pointer': f'list+{8 * move[0]:#x}'}]
        c['stubs'].append(stub)
    for i in range(count):
        c['stubs'].append({'address': slot(i), 'argc': 3, 'argi': [0, 1, 2], 'ret': 0x77})
    return c


def cases(mode):
    out = []
    if mode == 'any':
        for n in range(0, 5):
            for answers in itertools.product((0, 1), repeat=n):
                out.append(any_case('any_' + (''.join(map(str, answers)) or 'none'), list(answers)))
        out.append(any_case('five_last_answers', [0, 0, 0, 0, 1]))
        out.append(any_case('junk_above_byte_false', [0xffffff00, 0x100, 0]))
        out.append(any_case('junk_above_byte_true', [0xffffff00, 0xabcdef01]))
        out.append(any_owner_moves_end('end_moves_past_second', 2))
        out.append(any_owner_moves_end('end_moves_onto_second', 1))
        out.append(any_owner_moves_begin('begin_moves_past_end'))
    else:
        for n in range(0, 6):
            out.append(notify_case(f'notify_{n}', n))
        out.append(notify_case('null_values', 3, first=0, second=0))
        out.append(notify_case('owner_first_moves_range', 3, first='buf:owner', move=(1, 1)))
        out.append(notify_case('owner_first_empties_range', 2, first='buf:owner', move=(0, 0)))
    return out


def main():
    if len(sys.argv) != 3 or sys.argv[2] not in ADDRESSES:
        sys.exit(__doc__)
    os.makedirs(sys.argv[1], exist_ok=True)
    out = cases(sys.argv[2])
    for c in out:
        with open(os.path.join(sys.argv[1], f"{c['id']}.json"), 'w') as f:
            json.dump(c, f, indent=1)
    print(f'{len(out)} cases written to {sys.argv[1]}')


if __name__ == '__main__':
    main()
