#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Edge cases for frees_to_global_heap (game/engine/global_heap_free_family.cpp), which
family_cases.py runs on every member at its own address. Generated fixtures, not game data.

The argument (a block, null, an inner pointer, an odd and an all-ones value) is passed to the free
slot (0x68) of the heap the global at 0x057e7320 points at, a scripted stub (with a spare call).
"""
from __future__ import annotations

GLOBAL_HEAP = '0x057e7320'
FAKE_FREE = '0x00500400'
HEAP_FREE_SLOT = 0x68
MASK = 0xffffffffffffffff


def _heap(buffers: dict, memory: list) -> None:
    buffers['heap'] = {'size': 0x10, 'bytes': '3c' * 0x10}
    buffers['heapvt'] = {'size': 0x80, 'bytes': 'e7' * 0x80}
    memory.append({'addr': GLOBAL_HEAP, 'pointer': 'heap'})
    memory.append({'addr': 'buf:heap+0x0', 'pointer': 'heapvt'})
    memory.append({'addr': f'buf:heapvt+{HEAP_FREE_SLOT:#x}', 'guest': FAKE_FREE})


def free_case(address: str, cid: str, data) -> dict:
    buffers = {'block': {'size': 0x40, 'bytes': '81' * 0x40}}
    memory = []
    _heap(buffers, memory)
    stubs = [{'address': FAKE_FREE, 'argc': 2}, {'address': FAKE_FREE, 'argc': 2}]
    return {'schema': 1, 'address': address, 'id': cid, 'returns': 'void',
            'args': {'rdi': data, 'rsi': '0x5151515151515151'},
            'buffers': buffers, 'memory': memory, 'imports': [], 'stubs': stubs}


def free_cases(address: str, value: int | None) -> list[dict]:
    return [free_case(address, 'block', 'buf:block'),
            free_case(address, 'inner_pointer', 'buf:block+0x18'),
            free_case(address, 'null', 0),
            free_case(address, 'odd_value', hex(0x123456789abd)),
            free_case(address, 'all_ones', hex(MASK))]
