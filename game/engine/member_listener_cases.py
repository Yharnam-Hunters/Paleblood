#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Edge cases for calls_0x005c9770_on_member_unless_self (game/engine/member_listener_dispatch.h),
which family_cases.py runs on every member at its own address. Generated fixtures, not game data.

The object, a first argument and a third. When the third is the object itself the member
returns true without dispatching; otherwise it returns what the dispatcher 0x005c9770 gives for
the member at +K with the first and third arguments.

Every case scripts the dispatcher (a stub comparing its three arguments), the self case too: a
body that dispatches when it must not then makes a recorded call the original does not, a clean
difference instead of a stop at an unscripted call.
"""
from __future__ import annotations

DISPATCH = '0x005c9770'
RAX_SEED = '0x5aa5c33c0ff0e11e'


def pattern(seed: int, size: int) -> str:
    return bytes((seed * 7 + i) & 0xff for i in range(size)).hex()


def dispatch_case(address: str, case_id: str, first: str, third: str, result: int, seed: int) -> dict:
    """The object, FIRST and THIRD; the dispatcher returns RESULT when it is called."""
    return {'schema': 1, 'address': address, 'id': case_id, 'returns': 'i8',
            'buffers': {'object': {'size': 0x100, 'bytes': pattern(seed, 0x100)},
                        'other': {'size': 0x20, 'bytes': pattern(seed + 1, 0x20)}},
            'memory': [], 'imports': [],
            'stubs': [{'address': DISPATCH, 'argc': 3, 'argi': [0, 1, 2], 'ret': result}],
            'args': {'rdi': 'buf:object', 'rsi': first, 'rdx': third,
                     'rcx': '0x3333333333333333', 'rax': RAX_SEED}}


def cases(address: str, value: int | None) -> list[dict]:
    """The third argument the object (no call), another object with the dispatcher false and
    true, the member itself, and the first argument (not the third) the object."""
    first = hex(0x0101010101010101 * 5)
    return [dispatch_case(address, 'self', first, 'buf:object', 0x5eed_0000_0000_0000, 3),
            dispatch_case(address, 'other_false', first, 'buf:other', 0x5eed_0000_0000_0100, 5),
            dispatch_case(address, 'other_true', first, 'buf:other', 0x5eed_0000_0000_0001, 7),
            dispatch_case(address, 'inside_object', first, f'buf:object+{value:#x}', 0x7f00, 11),
            dispatch_case(address, 'first_is_object', 'buf:object', 'buf:other', 0x5eed_0000_0000_0001, 13)]
