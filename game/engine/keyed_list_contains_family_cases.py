#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Edge cases for contains_key_in_list_at_0x30 (game/engine/keyed_list_contains_family.cpp),
loaded by game/engine/family_cases.py.

Lists of 0 to 6 nodes (each node its own buffer, keys around the one looked for, the key again at
+0x1c, previous links and a second head at +0x38 that lead to a decoy node holding the key), the key at the head, in the middle, at the tail, twice or
missing, keys differing only in their high bits, and a key argument whose upper 32 bits are set.

Re-key cases for rekeys_entry_in_sorted_list_at_0x30: well-linked lists (the first node's previous
null) of 0 to 6 nodes in ascending key order, unused nodes (key all ones) among them. The old key at
the head, inside or at the tail, moved forward, backward, in place or to the end (after a trailing
unused node too); the new key
already present (nothing changes), the old one missing or only on an unused node, old and new
equal, keys with the top bit set (the order is unsigned) and key arguments with upper bits set.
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


UNUSED = 0xffffffff


def rekey_case(address: str, case_id: str, keys: list[int], old: int, new: int, seed: int, high: int = 0) -> dict:
    """Nodes node0.. linked both ways in order, the list's head at node0."""
    buffers = {'list': {'size': 0x40, 'bytes': bytes((seed * 13 + i) & 0xff for i in range(0x40)).hex()}}
    memory = []
    for n, node_key in enumerate(keys):
        name = f'node{n}'
        buffers[name] = {'size': NODE_SIZE, 'bytes': bytes((seed * 5 + n * 31 + i) & 0xff for i in range(NODE_SIZE)).hex()}
        memory.append({'addr': f'buf:{name}+{KEY:#x}', 'bytes': struct.pack('<I', node_key).hex()})
        before = f'node{n - 1}' if n else None
        after = f'node{n + 1}' if n + 1 < len(keys) else None
        memory.append({'addr': f'buf:{name}+{PREVIOUS:#x}', **({'pointer': before} if before else {'bytes': '00' * 8})})
        memory.append({'addr': f'buf:{name}+{NEXT:#x}', **({'pointer': after} if after else {'bytes': '00' * 8})})
    memory.append({'addr': 'buf:list+0x30', **({'pointer': 'node0'} if keys else {'bytes': '00' * 8})})
    return {'schema': 1, 'address': address, 'id': case_id, 'returns': 'void', 'buffers': buffers,
            'memory': memory, 'imports': [], 'stubs': [],
            'args': {'rdi': 'buf:list', 'rsi': f'0x{high << 32 | old:x}', 'rdx': f'0x{high << 32 | new:x}'}}


def rekey_cases(address: str, value: int | None) -> list[dict]:
    def case(*a, **k):
        return rekey_case(address, *a, **k)
    keys = [10, 20, 30, 40, 50]
    return [case('empty', [], 10, 20, 1),
            case('new_key_present', keys, 20, 40, 2),
            case('old_key_missing', keys, 25, 35, 3),
            case('old_equals_new', keys, 30, 30, 4),
            case('middle_forward', keys, 20, 45, 5),
            case('middle_backward', keys, 40, 15, 6),
            case('middle_in_place', keys, 30, 33, 7),
            case('middle_to_end', keys, 20, 60, 8),
            case('tail_to_end', keys, 50, 60, 9),
            case('tail_backward', keys, 50, 25, 10),
            case('head_forward', keys, 10, 35, 11),
            case('head_in_place', keys, 10, 5, 12),
            case('head_to_end', keys, 10, 70, 13),
            case('one_node', [10], 10, 20, 14),
            case('two_nodes_swap', [10, 20], 20, 5, 15),
            case('unused_skipped_in_find', [10, UNUSED, 20, 30], 20, 25, 16),
            case('old_only_on_unused', [10, UNUSED, 30], UNUSED, 20, 17),
            case('unused_skipped_in_insert', [10, UNUSED, 20, UNUSED, 40], 40, 15, 18),
            case('head_with_unused_at_end', [10, 20, UNUSED], 10, 25, 19),
            case('append_after_trailing_unused', [5, 10, 20, UNUSED], 10, 25, 24),
            case('new_key_all_ones_with_unused', [10, UNUSED, 20], 10, UNUSED, 25),
            case('unsigned_order', [5, 0x7fffffff, 0x80000000, 0x90000000], 5, 0x80000001, 20),
            case('new_key_all_ones', keys, 20, UNUSED, 21),
            case('argument_upper_bits', keys, 20, 45, 22, high=0xdeadbeef),
            case('duplicate_old_first_taken', [10, 20, 20, 30], 20, 25, 23)]


CASES = {'contains_key_in_list_at_0x30': contains_cases,
         'rekeys_entry_in_sorted_list_at_0x30': rekey_cases}
MUTANTS = {'contains_key_in_list_at_0x30': [
    'bb_mutant_returns_zero', 'bb_mutant_does_nothing', 'bb_mutant_list_contains_skips_head',
    'bb_mutant_list_contains_skips_tail', 'bb_mutant_list_contains_wide_key', 'bb_mutant_list_contains_follows_previous',
    'bb_mutant_list_contains_head_at_0x38', 'bb_mutant_list_contains_key_at_0x1c', 'bb_mutant_list_contains_low_16_bits'],
    'rekeys_entry_in_sorted_list_at_0x30': ['bb_mutant_does_nothing'] + [f'bb_mutant_list_rekey_{fault}' for fault in (
        'ignores_new_key', 'finds_unused', 'inserts_before_unused', 'signed_order', 'keeps_links', 'leaves_next_previous',
        'inserts_after_greater', 'updates_head', 'skips_tail_link',
        'appends_after_last_used')]}
