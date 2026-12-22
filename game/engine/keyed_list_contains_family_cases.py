#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Edge cases for contains_key_in_list_at_0x30 (game/engine/keyed_list_contains_family.cpp),
loaded by game/engine/family_cases.py.

Lists of 0 to 6 nodes (each node its own buffer, keys around the one looked for, the key again at
+0x1c, previous links and a second head at +0x38 that lead to a decoy node holding the key), the key at the head, in the middle, at the tail, twice or
missing, keys differing only in their high bits, and a key argument whose upper 32 bits are set.
"""
import struct

NODE_SIZE = 0x20
NEXT, KEY, DECOY = 0x10, 0x18, 0x1c


PREVIOUS = 0x8


def list_case(address: str, case_id: str, keys: list[int], key: int, seed: int, high: int = 0) -> dict:
    """Nodes node0.. in order; each previous link points at the node before it, node0's at a decoy
    node that holds the key (and links nowhere), as does +0x38 of the list, so following the wrong
    link or head answers differently instead of faulting."""
    buffers = {'list': {'size': 0x40, 'bytes': bytes((seed * 13 + i) & 0xff for i in range(0x40)).hex()},
               'decoy': {'size': NODE_SIZE, 'bytes': '00' * NODE_SIZE}}
    memory = [{'addr': f'buf:decoy+{KEY:#x}', 'bytes': struct.pack('<I', key).hex()}]
    for n, node_key in enumerate(keys):
        name = f'node{n}'
        buffers[name] = {'size': NODE_SIZE, 'bytes': bytes((seed * 5 + n * 31 + i) & 0xff for i in range(NODE_SIZE)).hex()}
        memory.append({'addr': f'buf:{name}+{KEY:#x}', 'bytes': struct.pack('<I', node_key).hex()})
        memory.append({'addr': f'buf:{name}+{DECOY:#x}', 'bytes': struct.pack('<I', key).hex()})
        memory.append({'addr': f'buf:{name}+{PREVIOUS:#x}', 'pointer': f'node{n - 1}' if n else 'decoy'})
        nxt = f'node{n + 1}' if n + 1 < len(keys) else None
        memory.append({'addr': f'buf:{name}+{NEXT:#x}', **({'pointer': nxt} if nxt else {'bytes': '00' * 8})})
    memory.append({'addr': 'buf:list+0x30', **({'pointer': 'node0'} if keys else {'bytes': '00' * 8})})
    memory.append({'addr': 'buf:list+0x38', 'pointer': 'decoy'})
    return {'schema': 1, 'address': address, 'id': case_id, 'returns': 'i8', 'buffers': buffers,
            'memory': memory, 'imports': [], 'stubs': [],
            'args': {'rdi': 'buf:list', 'rsi': f'0x{high << 32 | key:x}', 'rax': '0x5aa5c33c0ff0e11e'}}


def contains_cases(address: str, value: int | None) -> list[dict]:
    k = 0x12345678
    return [list_case(address, 'empty', [], k, 1),
            list_case(address, 'one_hit', [k], k, 2),
            list_case(address, 'one_miss', [k + 1], k, 3),
            list_case(address, 'head', [k, 1, 2, 3], k, 4),
            list_case(address, 'middle', [1, 2, k, 3, 4], k, 5),
            list_case(address, 'tail', [1, 2, 3, 4, 5, k], k, 6),
            list_case(address, 'twice', [1, k, 2, k], k, 7),
            list_case(address, 'missing', [k - 1, k + 1, k ^ 0x80000000, 0], k, 8),
            list_case(address, 'high_bits_only', [k | 0x10000000, k & 0x0fffffff], k, 9),
            list_case(address, 'key_zero', [5, 0, 7], 0, 10),
            list_case(address, 'key_all_ones', [5, 0xffffffff], 0xffffffff, 11),
            list_case(address, 'argument_upper_bits', [1, k, 2], k, 12, high=0xdeadbeef),
            list_case(address, 'argument_upper_bits_miss', [1, 2], k, 13, high=0xffffffff)]


CASES = {'contains_key_in_list_at_0x30': contains_cases}
MUTANTS = {'contains_key_in_list_at_0x30': [
    'bb_mutant_returns_zero', 'bb_mutant_does_nothing', 'bb_mutant_list_contains_skips_head',
    'bb_mutant_list_contains_skips_tail', 'bb_mutant_list_contains_wide_key', 'bb_mutant_list_contains_follows_previous',
    'bb_mutant_list_contains_head_at_0x38', 'bb_mutant_list_contains_key_at_0x1c', 'bb_mutant_list_contains_low_16_bits']}
