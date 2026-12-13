#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Edge cases for calls_0x005c9770_on_member_unless_self (game/engine/member_listener_dispatch.h),
which family_cases.py runs on every member at its own address. Generated fixtures, not game data.

The object, an argument (the second argument) and a sender (the third). When the sender is the
object itself the member returns true without dispatching; otherwise it returns what the
dispatcher 0x005c9770 gives for the member at +K with the argument and the sender.

Every case scripts the dispatcher (a stub comparing its three arguments), the self case too: a
body that dispatches when it must not then makes a recorded call the original does not, a clean
difference instead of a stop at an unscripted call.
"""
from __future__ import annotations

DISPATCH = '0x005c9770'
RAX_SEED = '0x5aa5c33c0ff0e11e'


def pattern(seed: int, size: int) -> str:
    return bytes((seed * 7 + i) & 0xff for i in range(size)).hex()


def dispatch_case(address: str, case_id: str, argument: str, sender: str, result: int, seed: int) -> dict:
    """The object, ARGUMENT and SENDER; the dispatcher returns RESULT when it is called."""
    return {'schema': 1, 'address': address, 'id': case_id, 'returns': 'i8',
            'buffers': {'object': {'size': 0x100, 'bytes': pattern(seed, 0x100)},
                        'other': {'size': 0x20, 'bytes': pattern(seed + 1, 0x20)}},
            'memory': [], 'imports': [],
            'stubs': [{'address': DISPATCH, 'argc': 3, 'argi': [0, 1, 2], 'ret': result}],
            'args': {'rdi': 'buf:object', 'rsi': argument, 'rdx': sender,
                     'rcx': '0x3333333333333333', 'rax': RAX_SEED}}


def cases(address: str, value: int | None) -> list[dict]:
    """The sender the object (no call), another object with the dispatcher false and true, the
    member itself, and the argument (not the sender) the object."""
    argument = hex(0x0101010101010101 * 5)
    return [dispatch_case(address, 'self', argument, 'buf:object', 0x5eed_0000_0000_0000, 3),
            dispatch_case(address, 'other_false', argument, 'buf:other', 0x5eed_0000_0000_0100, 5),
            dispatch_case(address, 'other_true', argument, 'buf:other', 0x5eed_0000_0000_0001, 7),
            dispatch_case(address, 'inside_object', argument, f'buf:object+{value:#x}', 0x7f00, 11),
            dispatch_case(address, 'argument_is_object', 'buf:object', 'buf:other', 0x5eed_0000_0000_0001, 13)]
