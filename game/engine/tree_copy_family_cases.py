#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Edge cases for copies_tree_nodes_with_8_byte_value_at_0x1c (game/engine/tree_copy_family.cpp),
loaded by game/engine/family_cases.py, which runs them on every member at its own address.
Generated fixtures, not game data.

A tree (head pointer, allocator) whose old nodes live in one buffer (`old`: the head first, then
the nodes, 0x28 bytes each) and a fake allocator whose allocate slot is a scripted stub handing out
the new nodes (`new0`, `new1`, ...) in order. Shapes: an empty subtree (the head itself), one node,
a balanced three, left and right chains and a five-node tree, copied under the head or under
another node, with a head that is not marked nil (the new root stays the head; the leaves then end
at a separate nil node, `nil`). The allocate stub
can change the tree's head, the node being copied (its value, color or links) or, while the left
subtree is copied, the right link of the node above, or (with a head not marked nil) mark the head
nil: the original reads each of them after the allocation, so an early read shows. An allocation
can also fail (return null), inside a transaction (the jump to its start, stubbed, does not return)
or outside one (the fatal error, stubbed, does not return). (It also reads the head again for every link it places, but
every placed link is overwritten afterwards, by the parent and the two subtree copies, so that
cannot show and has no mutant.)
"""
from __future__ import annotations

import struct

FAKE_ALLOCATE = '0x00500200'
FATAL_ERROR = '0x024b55b0'
LONGJMP = '0x02fbe978'
ACTIVE_OFFSET, JUMP_OFFSET = '0x057e4318', '0x057e4320'
TLS_BELOW = 0x40
ALLOCATE_SLOT = 0x58
NODE = 0x28
LEFT, PARENT, RIGHT, COLOR, IS_NIL, VALUE = 0x0, 0x8, 0x10, 0x18, 0x19, 0x1c
TREE_HEAD, TREE_ALLOCATOR = 0x8, 0x18


def _node_bytes(seed: int) -> str:
    return bytes((seed * 29 + i * 11 + 3) & 0xff for i in range(NODE)).hex()


def tree_case(address: str, case_id: str, shape: dict, root: int | None, where: str = 'head',
              head_is_nil: bool = True, changes: dict | None = None, fails_at: int | None = None,
              in_transaction: bool = True) -> dict:
    """shape: old node index -> (left, right) indexes (None: the head). root: the subtree's root
    (None: the head). changes: allocation number -> list of (what, value) the allocate stub
    writes: ('head', node) a new head, ('value' | 'color', bytes hex) on the node being copied,
    ('left' | 'right', node) on it, ('above_right', node) on the right link of the copied root,
    ('head_nil', bytes hex) on the head's nil flag. fails_at: the allocation that returns null."""
    changes = changes or {}
    count = len(shape)
    buffers = {'old': {'size': NODE * (count + 1), 'bytes': ''.join(_node_bytes(i) for i in range(count + 1))},
               'tree': {'size': 0x20, 'bytes': '5a' * 0x20},
               'heap': {'size': 0x10, 'bytes': '3c' * 0x10},
               'heapvt': {'size': 0x80, 'bytes': 'e7' * 0x80}}
    memory = [{'addr': 'buf:tree+0x8', 'pointer': 'old'},
              {'addr': f'buf:tree+{TREE_ALLOCATOR:#x}', 'pointer': 'heap'},
              {'addr': 'buf:heap+0x0', 'pointer': 'heapvt'},
              {'addr': f'buf:heapvt+{ALLOCATE_SLOT:#x}', 'guest': FAKE_ALLOCATE},
              {'addr': f'buf:old+{IS_NIL:#x}', 'bytes': '01' if head_is_nil else '00'}]
    if not head_is_nil:
        buffers['nil'] = {'size': NODE, 'bytes': _node_bytes(0x40)}
        memory.append({'addr': f'buf:nil+{IS_NIL:#x}', 'bytes': '01'})
    leaf = 'old' if head_is_nil else 'nil'

    def node_ref(index):
        return leaf if index is None else f'old+{NODE * (index + 1):#x}'

    for index, (left, right) in shape.items():
        at = NODE * (index + 1)
        memory += [{'addr': f'buf:old+{at + LEFT:#x}', 'pointer': node_ref(left)},
                   {'addr': f'buf:old+{at + RIGHT:#x}', 'pointer': node_ref(right)},
                   {'addr': f'buf:old+{at + IS_NIL:#x}', 'bytes': '00'},
                   {'addr': f'buf:old+{at + COLOR:#x}', 'bytes': f'{index & 1:02x}'}]
    # The copy order: preorder, left before right.
    order = []

    def visit(index):
        if index is None:
            return
        order.append(index)
        visit(shape[index][0])
        visit(shape[index][1])
    visit(root)
    stubs = []
    for number, index in enumerate(order):
        if number == fails_at:
            stubs.append({'address': FAKE_ALLOCATE, 'argc': 3, 'ret': '0x0'})
            break
        buffers[f'new{number}'] = {'size': NODE, 'bytes': 'c9' * NODE}
        allocate = {'address': FAKE_ALLOCATE, 'argc': 3, 'ret': f'buf:new{number}'}
        writes = []
        at = NODE * (index + 1)
        for what, value in changes.get(number, []):
            if what == 'head':
                writes.append({'addr': 'buf:tree+0x8', 'pointer': node_ref(value)})
            elif what in ('value', 'color'):
                offset = VALUE if what == 'value' else COLOR
                writes.append({'addr': f'buf:old+{at + offset:#x}', 'bytes': value})
            elif what in ('left', 'right'):
                offset = LEFT if what == 'left' else RIGHT
                writes.append({'addr': f'buf:old+{at + offset:#x}', 'pointer': node_ref(value)})
            elif what == 'head_nil':
                writes.append({'addr': f'buf:old+{IS_NIL:#x}', 'bytes': value})
            elif what == 'above_right':
                writes.append({'addr': f'buf:old+{NODE * (root + 1) + RIGHT:#x}', 'pointer': node_ref(value)})
        if writes:
            allocate['writes'] = writes
        stubs.append(allocate)
    stubs.append({'address': FAKE_ALLOCATE, 'argc': 3, 'ret': 0})
    where_ref = 'buf:old' if where == 'head' else f'buf:old+{NODE * (int(where) + 1):#x}'
    case = {'schema': 1, 'address': address, 'id': case_id, 'returns': 'i64',
            'args': {'rdi': 'buf:tree', 'rsi': f'buf:{node_ref(root)}', 'rdx': where_ref},
            'buffers': buffers, 'memory': memory, 'imports': [], 'stubs': stubs}
    if fails_at is not None:
        # The thread's transaction flag sits below the thread pointer, its jump buffer further down.
        buffers['tls'] = {'size': TLS_BELOW + 8}
        case['gs'] = f'buf:tls+{TLS_BELOW:#x}'
        memory += [{'addr': f'buf:tls+{TLS_BELOW:#x}', 'pointer': f'tls+{TLS_BELOW:#x}'},
                   {'addr': ACTIVE_OFFSET, 'bytes': struct.pack('<q', -0x10).hex()},
                   {'addr': JUMP_OFFSET, 'bytes': struct.pack('<q', -0x40).hex()},
                   {'addr': f'buf:tls+{TLS_BELOW - 0x10:#x}', 'bytes': struct.pack('<q', 1 if in_transaction else 0).hex()}]
        if not in_transaction:
            stubs.append({'address': FATAL_ERROR, 'argc': 3, 'argi': [0, 1, 2], 'noreturn': True})
        stubs.append({'address': LONGJMP, 'argc': 2, 'argi': [0, 1], 'noreturn': True})
    return case


ONE = {0: (None, None)}
THREE = {0: (1, 2), 1: (None, None), 2: (None, None)}
LEFT_CHAIN = {0: (1, None), 1: (2, None), 2: (None, None)}
RIGHT_CHAIN = {0: (None, 1), 1: (None, 2), 2: (None, None)}
FIVE = {0: (1, 2), 1: (3, None), 2: (None, 4), 3: (None, None), 4: (None, None)}


def tree_cases(address: str, value: int | None) -> list[dict]:
    def case(*a, **k):
        return tree_case(address, *a, **k)
    return [case('empty_subtree', ONE, None),
            case('one_node', ONE, 0),
            case('three_balanced', THREE, 0),
            case('left_chain', LEFT_CHAIN, 0),
            case('right_chain', RIGHT_CHAIN, 0),
            case('five_nodes', FIVE, 0),
            case('under_another_node', THREE, 1, where='2'),
            case('head_not_nil', THREE, 0, head_is_nil=False),
            case('allocation_moves_head', THREE, 0, changes={0: [('head', 2)]}),
            case('allocation_changes_value', ONE, 0, changes={0: [('value', '1122334455667788')]}),
            case('allocation_changes_color', ONE, 0, changes={0: [('color', '07')]}),
            case('allocation_changes_links', THREE, 0, changes={0: [('left', None), ('right', 1)]}),
            case('left_copy_changes_right', THREE, 0, changes={1: [('above_right', None)]}),
            case('allocation_marks_head_nil', ONE, 0, head_is_nil=False, changes={0: [('head_nil', '01')]}),
            case('root_allocation_fails_in_transaction', THREE, 0, fails_at=0),
            case('root_allocation_fails_outside_transaction', THREE, 0, fails_at=0, in_transaction=False),
            case('right_allocation_fails_in_transaction', THREE, 0, fails_at=2),
            case('left_allocation_fails_outside_transaction', FIVE, 0, fails_at=1, in_transaction=False)]


CASES = {'copies_tree_nodes_with_8_byte_value_at_0x1c': tree_cases}
MUTANTS = {'copies_tree_nodes_with_8_byte_value_at_0x1c': [
    'bb_mutant_does_nothing', 'bb_mutant_tree_copy_root_always_new',
    'bb_mutant_tree_copy_right_first', 'bb_mutant_tree_copy_color_cleared', 'bb_mutant_tree_copy_value_early',
    'bb_mutant_tree_copy_parent_is_head', 'bb_mutant_tree_copy_links_early',
    'bb_mutant_tree_copy_skips_report', 'bb_mutant_tree_copy_head_nil_early']}
