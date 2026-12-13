#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Edge cases for the resource cap holder (game/loading/resource_cap_holder.cpp), for tools/verify.py run.

usage: resource_cap_holder_cases.py FUNCTION OUT_DIR

FUNCTION is one of the names in ADDRESSES. Generated fixtures, not inputs recorded in a game run;
no game data is used.

- construct: a holder (pattern bytes) built from a settings object with a fake vtable whose five
  slots are scripted stubs (their results carry junk above the width the holder keeps), an
  allocator with a scripted allocate slot (0x50) and the scripted clear (0x02fbe688), which
  zeroes the buckets it is given. Bucket counts 0, 1, 7, 64 and 0x20000000 (whose byte count
  needs 64 bits), and an allocator that returns null.
- reference_by_* / hold_by_*: the find-or-file callee is a scripted stub, compared on all three
  arguments, that answers with an already filed cap or with the candidate itself; the count it
  adds is seeded at 0, 1, 0x7fffffff and 0xffffffff (wraps) with the other count distinct. A null
  candidate returns null without the call (the stub is scripted all the same, so a call shows).
- release / release_hold: a holder whose bucket holds a chain of three caps, with decoys in the
  neighbouring buckets, and the cap released first, in the middle, last or not in the chain;
  counts that stay above zero, reach zero with the other count above zero, zero or negative, and
  a count that goes below zero. Names: a stale hash over inline text (capacity below 8), heap
  text (capacity 8 or more), a null heap pointer (hash 0) and letters, backslashes and characters
  above ASCII; a current hash (text ignored); bucket counts 1, 7 and 0xffffffff. A null cap.
"""
import json
import os
import struct
import sys

ADDRESSES = {
    'construct': '0x013e67d0',
    'reference_by_key': '0x013e6a70', 'reference_by_text': '0x013e6a90', 'reference_by_name': '0x013e6ab0',
    'hold_by_key': '0x013e6bd0', 'hold_by_text': '0x013e6bf0', 'hold_by_name': '0x013e6c10',
    'release': '0x013e6ae0', 'release_hold': '0x013e6c40',
}
FIND_OR_FILE = {'key': '0x02db4c10', 'text': '0x02db4d20', 'name': '0x02db4ea0'}
MEMSET = '0x02fbe688'
# Fake vtable targets (any address: the case stubs them).
SETTING_08, SETTING_10, ALLOCATOR, BUCKET_COUNT, SETTING_18, ALLOCATE = (
    '0x00500100', '0x00500200', '0x00500300', '0x00500400', '0x00500500', '0x00500600')

CAP_SIZE = 0x70
TEXT, SIZE, CAPACITY, HASH, STALE, HOLDER, NEXT, REFERENCES, HOLDS = (
    0x18, 0x28, 0x30, 0x48, 0x4c, 0x50, 0x58, 0x60, 0x64)
MASK = 0xffffffffffffffff


def u32(v):
    return struct.pack('<I', v & 0xffffffff).hex()


def u64(v):
    return struct.pack('<Q', v & MASK).hex()


def fixture(name, cid, returns):
    return {'schema': 1, 'address': ADDRESSES[name], 'id': cid, 'returns': returns, 'args': {},
            'buffers': {}, 'memory': [], 'imports': [], 'stubs': []}


def word(c, addr, value):
    if isinstance(value, str):
        c['memory'].append({'addr': addr, 'pointer': value})
    else:
        c['memory'].append({'addr': addr, 'bytes': u64(value)})


def fold(unit):
    if 0x41 <= unit <= 0x5a:
        return unit + 0x20
    return 0x2f if unit == 0x5c else unit


def path_hash(units):
    h = 0
    for unit in units:
        if fold(unit) == 0:
            break
        h = (h * 0x89 + fold(unit)) & 0xffffffff
    return h


def units_of(text):
    return [ord(ch) for ch in text]


# --- construct

def construct_case(cid, count, allocation=True, fill=0xa7):
    c = fixture('construct', cid, 'void')
    c['buffers']['holder'] = {'size': 0x30, 'bytes': f'{fill:02x}' * 0x30}
    c['buffers']['settings'] = {'size': 8}
    c['buffers']['settings_vtable'] = {'size': 0x40}
    c['buffers']['allocator'] = {'size': 8}
    c['buffers']['allocator_vtable'] = {'size': 0x80}
    word(c, 'buf:settings+0x0', 'settings_vtable')
    for offset, target in ((0x18, SETTING_08), (0x20, SETTING_10), (0x28, ALLOCATOR), (0x30, BUCKET_COUNT),
                           (0x38, SETTING_18)):
        c['memory'].append({'addr': f'buf:settings_vtable+{offset:#x}', 'guest': target})
    word(c, 'buf:allocator+0x0', 'allocator_vtable')
    c['memory'].append({'addr': 'buf:allocator_vtable+0x50', 'guest': ALLOCATE})
    bucket_bytes = count * 8
    small = bucket_bytes <= 0x200
    if allocation and small:
        c['buffers']['buckets'] = {'size': max(bucket_bytes, 8) + 8, 'bytes': '5c' * (max(bucket_bytes, 8) + 8)}
    settings = {'argc': 1, 'argi': [0]}
    c['stubs'] += [
        {'address': SETTING_08, **settings, 'ret': '0x1122334455667788'},
        {'address': SETTING_10, **settings, 'ret': '0x8877665544332211'},
        {'address': SETTING_18, **settings, 'ret': '0xfedcba98765432c1'},
        {'address': BUCKET_COUNT, **settings, 'ret': hex(0xabcdef0000000000 | count)},
        {'address': ALLOCATOR, **settings, 'ret': 'buf:allocator'},
        {'address': ALLOCATE, 'argc': 2, 'argi': [0, 1],
         'ret': ('buf:buckets' if small else '0x7f0000001000') if allocation else '0x0'},
    ]
    clear = {'address': MEMSET, 'argc': 3, 'argi': [0, 1, 2], 'ret': '0x0'}
    if allocation and small and bucket_bytes:
        clear['writes'] = [{'arg': 0, 'bytes': '00' * bucket_bytes, 'size': bucket_bytes}]
    c['stubs'].append(clear)
    c['args'] = {'rdi': 'buf:holder', 'rsi': 'buf:settings'}
    return c


def construct_cases():
    out = [construct_case(f'count_{n:x}', n) for n in (0, 1, 7, 64)]
    out.append(construct_case('count_20000000_needs_64_bit_bytes', 0x20000000))
    out.append(construct_case('allocation_fails', 7, allocation=False))
    out.append(construct_case('other_fill', 3, fill=0x00))
    return out


# --- reference_by_* / hold_by_*

def file_case(name, cid, path, answer, count, other, candidate=True):
    counted, uncounted = (REFERENCES, HOLDS) if name.startswith('reference') else (HOLDS, REFERENCES)
    c = fixture(name, cid, 'i64')
    c['buffers']['holder'] = {'size': 0x28, 'bytes': '71' * 0x28}
    c['buffers']['path'] = {'size': 0x48, 'bytes': '3e' * 0x48}
    for cap, fill in (('candidate', 0xc1), ('filed', 0xf1)):
        c['buffers'][cap] = {'size': CAP_SIZE, 'bytes': f'{fill:02x}' * CAP_SIZE}
        c['memory'].append({'addr': f'buf:{cap}+{counted:#x}', 'bytes': u32(count)})
        c['memory'].append({'addr': f'buf:{cap}+{uncounted:#x}', 'bytes': u32(other)})
    c['stubs'].append({'address': FIND_OR_FILE[path], 'argc': 3, 'argi': [0, 1, 2], 'ret': f'buf:{answer}'})
    c['args'] = {'rdi': 'buf:holder', 'rsi': 'buf:path', 'rdx': 'buf:candidate' if candidate else '0x0',
                 'rax': '0x5aa5c33c0ff0e11e'}
    return c


def file_cases(name):
    path = name.split('_by_')[1]
    out = []
    for count in (0, 1, 0x7fffffff, 0xffffffff):
        out.append(file_case(name, f'filed_count_{count:08x}', path, 'filed', count, 0x1234))
    out.append(file_case(name, 'candidate_filed', path, 'candidate', 5, 0x55))
    out.append(file_case(name, 'candidate_filed_other_negative', path, 'candidate', 0, 0xffffffff))
    out.append(file_case(name, 'no_candidate', path, 'filed', 3, 3, candidate=False))
    return out


# --- release / release_hold

def name_memory(c, cap, units, capacity, stale, stored, null_heap=False):
    """The cap's wide string: inline text when capacity < 8, else a pointer to a text buffer."""
    word(c, f'buf:{cap}+{CAPACITY:#x}', capacity)
    word(c, f'buf:{cap}+{SIZE:#x}', len(units))
    raw = b''.join(struct.pack('<H', u) for u in list(units) + [0])
    if capacity < 8:
        assert len(units) < 8
        c['memory'].append({'addr': f'buf:{cap}+{TEXT:#x}', 'bytes': raw.hex()})
    elif null_heap:
        word(c, f'buf:{cap}+{TEXT:#x}', 0)
    else:
        c['buffers'][f'{cap}_text'] = {'size': len(raw) + 6, 'bytes': raw.hex() + 'cdcdcdcdcdcd'}
        word(c, f'buf:{cap}+{TEXT:#x}', f'{cap}_text')
    c['memory'].append({'addr': f'buf:{cap}+{HASH:#x}', 'bytes': u32(stored)})
    c['memory'].append({'addr': f'buf:{cap}+{STALE:#x}', 'bytes': f'{stale:02x}'})


def release_case(name, cid, count, other, position=0, units=None, capacity=None, stale=1,
                 stored=0x5eed5eed, null_heap=False, bucket_count=7, null_cap=False, own_holder='holder'):
    """position: index of the released cap in its bucket's chain of three, or None (not filed).
    own_holder: what the released cap's holder field holds (the holder argument, another holder
    with other buckets, or null); the release always unfiles from the holder it is given."""
    counted, uncounted = (REFERENCES, HOLDS) if name == 'release' else (HOLDS, REFERENCES)
    units = units_of('chr/c0000.chrbnd') if units is None else units
    capacity = (len(units) if len(units) >= 8 else 7) if capacity is None else capacity
    c = fixture(name, cid, 'i8')
    c['args'] = {'rdi': 'buf:holder', 'rax': '0x5aa5c33c0ff0e11e'}
    table = bytearray(b'\x71' * 0x28)
    struct.pack_into('<I', table, 0x1c, bucket_count)
    c['buffers']['holder'] = {'size': 0x28, 'bytes': table.hex()}
    if null_cap:
        c['args']['rsi'] = '0x0'
        return c
    h = 0 if (stale and null_heap) else (path_hash(units) if stale else stored)
    bucket = h % bucket_count
    shown = min(bucket + 2, bucket_count)
    c['buffers']['buckets'] = {'size': 8 * shown}
    chain = ['chain0', 'chain1', 'chain2']
    if position is not None:
        chain[position] = 'cap'
    else:
        c['buffers']['cap'] = {'size': CAP_SIZE, 'bytes': 'ca' * CAP_SIZE}
        word(c, f'buf:cap+{NEXT:#x}', 'chain0')
        word(c, f'buf:cap+{HOLDER:#x}', 'holder')
    for i, cap in enumerate(chain):
        if cap != 'cap':
            c['buffers'][cap] = {'size': CAP_SIZE, 'bytes': f'{0x30 + i:02x}' * CAP_SIZE}
        else:
            c['buffers'][cap] = {'size': CAP_SIZE, 'bytes': 'ca' * CAP_SIZE}
        word(c, f'buf:{cap}+{HOLDER:#x}', 'holder')
        word(c, f'buf:{cap}+{NEXT:#x}', chain[i + 1] if i + 1 < len(chain) else 0)
    word(c, f'buf:buckets+{8 * bucket:#x}', chain[0])
    c['buffers']['decoy'] = {'size': CAP_SIZE, 'bytes': '44' * CAP_SIZE}
    word(c, f'buf:decoy+{NEXT:#x}', 'cap')
    for b in (bucket - 1, bucket + 1):
        if 0 <= b < shown:
            word(c, f'buf:buckets+{8 * b:#x}', 'decoy')
    if own_holder == 'other':
        other_table = bytearray(b'\x72' * 0x28)
        struct.pack_into('<I', other_table, 0x1c, 3)
        c['buffers']['other_holder'] = {'size': 0x28, 'bytes': other_table.hex()}
        c['buffers']['other_buckets'] = {'size': 0x18, 'bytes': '00' * 0x18}
        word(c, 'buf:other_holder+0x20', 'other_buckets')
        word(c, f'buf:cap+{HOLDER:#x}', 'other_holder')
    elif own_holder is None:
        word(c, f'buf:cap+{HOLDER:#x}', 0)
    name_memory(c, 'cap', units, capacity, stale, stored, null_heap)
    c['memory'].append({'addr': f'buf:cap+{counted:#x}', 'bytes': u32(count)})
    c['memory'].append({'addr': f'buf:cap+{uncounted:#x}', 'bytes': u32(other)})
    word(c, 'buf:holder+0x20', 'buckets')
    c['args']['rsi'] = 'buf:cap'
    return c


def release_cases(name):
    out = [release_case(name, 'null_cap', 0, 0, null_cap=True)]
    for position in (0, 1, 2, None):
        where = 'missing' if position is None else f'at_{position}'
        out.append(release_case(name, f'last_user_{where}', 1, 0, position=position))
    out += [release_case(name, 'still_used', 2, 0), release_case(name, 'many_users', 0x7fffffff, 0, position=1),
            release_case(name, 'other_count_one', 1, 1), release_case(name, 'other_count_large', 1, 0x7fffffff),
            release_case(name, 'other_count_negative', 1, 0xffffffff, position=2),
            release_case(name, 'other_count_most_negative', 1, 0x80000000, position=1),
            release_case(name, 'goes_negative', 0, 0), release_case(name, 'from_most_negative', 0x80000000, 0)]
    for cid, units in (('upper_and_backslash', units_of('CHR\\C0000.ANIBND')), ('letter_edges', units_of('@AZ[`az{')),
                       ('above_ascii', [0xc0, 0xc9, 0x3b1, 0x30a2, 0xffff, 0x41]), ('inline_short', units_of('Ab\\c')),
                       ('inline_empty', []), ('long_wraps', units_of('a' * 30 + 'B\\c' * 12))):
        for position in (0, 2):
            out.append(release_case(name, f'{cid}_at_{position}', 1, 0, position=position, units=units))
    out += [release_case(name, 'inline_seven', 1, 0, units=units_of('Map\\m10'), capacity=7),
            release_case(name, 'heap_capacity_8', 1, 0, units=units_of('a\\B'), capacity=8, position=1),
            release_case(name, 'null_heap_text', 1, 0, capacity=0x20, null_heap=True, position=1),
            release_case(name, 'hash_current', 1, 0, stale=0, stored=0x0000000b, position=1),
            release_case(name, 'hash_current_large', 1, 0, stale=0, stored=0xfffffffe, bucket_count=64, position=2),
            release_case(name, 'stale_byte_80', 1, 0, stale=0x80, position=0),
            release_case(name, 'one_bucket', 1, 0, bucket_count=1, position=2),
            release_case(name, 'bucket_count_ffffffff', 1, 0, units=units_of('a'), bucket_count=0xffffffff),
            release_case(name, 'still_used_stale_name', 3, 0, stale=1),
            release_case(name, 'own_holder_other', 1, 0, position=1, own_holder='other'),
            release_case(name, 'own_holder_null', 1, 0, position=0, own_holder=None)]
    return out


def cases(name):
    if name == 'construct':
        return construct_cases()
    if name.startswith(('reference_by_', 'hold_by_')):
        return file_cases(name)
    return release_cases(name)


def main():
    if len(sys.argv) != 3 or sys.argv[1] not in ADDRESSES:
        print(__doc__, file=sys.stderr)
        return 2
    out = cases(sys.argv[1])
    os.makedirs(sys.argv[2], exist_ok=True)
    for c in out:
        with open(os.path.join(sys.argv[2], f"{c['id']}.json"), 'w') as f:
            json.dump(c, f, indent=1)
    print(f'{len(out)} cases written to {sys.argv[2]}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
