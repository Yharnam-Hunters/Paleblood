#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Edge cases for the eight forwards_to_registry_member_with_0x<T> families
(game/engine/named_registry.h), which family_cases.py runs on every member at its own address.
Each member adds its offset (0x10 or 0x18) to the object and jumps to one registry function; the
cases stub that function, which compares every argument it takes (the registry pointer, so the
offset, included) and answers a scripted value whose low byte is the bool the member returns.
Generated fixtures, not game data.

Arguments: the object a buffer; the name a wide-string buffer, null, or all bits; the
entry a buffer or null; the accepted flag a buffer (all 0xa5, so a store of 0 shows); the mode 0, 1, 2 and all bits. Answers 0, 1,
0x100 (true in a register, false in its low byte) and all bits.
"""
from __future__ import annotations

MASK = 0xffffffffffffffff

# The registry functions: the parameters after the registry, in order.
TARGETS = {
    '0x013878a0': ('name', 'entry', 'mode'),
    '0x013878e0': ('name', 'entry', 'accepted', 'mode'),
    '0x01387c60': ('name', 'entry', 'mode'),
    '0x01387ca0': ('name', 'entry', 'accepted', 'mode'),
    '0x013880a0': ('name',),
    '0x01387c10': ('name',),
    '0x01387f00': ('name',),
    '0x01387f90': ('entry',),
}
REGISTERS = ('rsi', 'rdx', 'rcx', 'r8', 'r9')
# What each parameter is in each case row: (case id, {parameter: value}, answer).
ROWS = [
    ('first', {'name': 'buf:name', 'entry': 'buf:entry', 'accepted': 'buf:accepted', 'mode': '0x0'}, '0x1'),
    ('answers_false', {'name': 'buf:name', 'entry': 'buf:entry', 'accepted': 'buf:accepted', 'mode': '0x1'}, '0x0'),
    ('answers_0x100', {'name': 'buf:name+0x10', 'entry': 'buf:entry', 'accepted': 'buf:accepted', 'mode': '0x2'}, '0x100'),
    ('answers_all_bits', {'name': 'buf:name', 'entry': 'buf:entry+0x8', 'accepted': 'buf:accepted', 'mode': '0x1'}, hex(MASK)),
    ('null_name_and_entry', {'name': '0x0', 'entry': '0x0', 'accepted': 'buf:accepted', 'mode': '0x2'}, '0x1'),
    ('all_bits', {'name': hex(MASK), 'entry': hex(MASK), 'accepted': 'buf:accepted+0x1', 'mode': '0xffffffff'},
     '0x5a5a5a5a5a5a5a01'),
]


def _pattern(size: int, seed: int) -> str:
    return bytes((seed * 29 + i * 7) & 0xff for i in range(size)).hex()


def _name(text: str) -> str:
    """A wide (char16_t) string with its terminator, padded to 0x40 bytes."""
    raw = text.encode('utf-16-le') + b'\0\0'
    return (raw + bytes(0x40 - len(raw))).hex()


def thunk_cases(target: str):
    parameters = TARGETS[target]

    def cases(address: str, value: int | None) -> list[dict]:
        out = []
        for seed, (cid, values, answer) in enumerate(ROWS):
            args = {'rdi': 'buf:object'}
            args.update((REGISTERS[i], values[p]) for i, p in enumerate(parameters))
            # The registers the target does not take still hold something to pass through.
            args.update((r, hex(0x1111111111111111 * (i + 2))) for i, r in enumerate(REGISTERS)
                        if i >= len(parameters))
            out.append({'schema': 1, 'address': address, 'id': cid, 'returns': 'i8', 'args': args,
                        'buffers': {'object': {'size': 0x40, 'bytes': _pattern(0x40, seed + 1)},
                                    'name': {'size': 0x40, 'bytes': _name('registry_entry')},
                                    'entry': {'size': 0x60, 'bytes': _pattern(0x60, seed + 7)},
                                    'accepted': {'size': 0x8, 'bytes': 'a5' * 8}},
                        'memory': [], 'imports': [],
                        'stubs': [{'address': target, 'argc': 1 + len(parameters), 'ret': answer}]})
        return out
    return cases
