#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Edge cases for erases_subtree_resetting_callable_at_0x50
(game/engine/erases_subtree_resetting_callable_at_0x50.cpp), loaded by game/engine/family_cases.py.

A tree of five nodes (n0 over n1 and n2, n1's right child n3, n2's left child n4) and the nil
node, of distinct bytes. Each node's callable pointer at +0x50 is null, points at the node's own
space at +0x30 (where the callable's table pointer then is), points 8 bytes into that space, or
points at a callable of its own buffer. The callables share a table whose slot 0x20 is a stub
comparing the callable and the deallocate flag; the tree's allocator's slot 0x70 is a stub
comparing the allocator and the node, so the order of the deletes and frees shows. Some deletes
and frees rewrite the node's left child, which the original read before them; some deletes
rewrite the callable pointer (cleared after the delete) or the tree's allocator (read after it).
"""

FAMILY = 'erases_subtree_resetting_callable_at_0x50'
TREE = {'n0': ('n1', 'n2'), 'n1': ('nil', 'n3'), 'n2': ('n4', 'nil'), 'n3': ('nil', 'nil'), 'n4': ('nil', 'nil')}
NODE_SIZE = 0x58
IS_NIL, SPACE, CALLABLE = 0x19, 0x30, 0x50
DELETE_SLOT, FREE_SLOT = 0x20, 0x70
DELETE, FREE = '0x00400900', '0x00400910'   # stand-ins for the two slots, stubbed
# Where each node's callable is: None, 'space' (at +0x30), 'inside' (+0x38, still in the space)
# or 'own' (a buffer of its own).
LAYOUTS = {
    'mixed': {'n0': 'space', 'n1': None, 'n2': 'own', 'n3': 'space', 'n4': 'own'},
    'all_own': {'n0': 'own', 'n1': 'own', 'n2': 'own', 'n3': 'own', 'n4': 'own'},
    'none': {'n0': None, 'n1': None, 'n2': None, 'n3': None, 'n4': None},
    'inside': {'n0': 'inside', 'n1': 'space', 'n2': None, 'n3': 'inside', 'n4': 'space'},
}


def distinct(seed: int, size: int) -> str:
    return bytes((seed * 37 + 5 * i + 3) & 0xff or 0x71 for i in range(size)).hex()


def erase_order(node: str) -> list[str]:
    """The nodes in the order the erase deletes and frees them."""
    if node == 'nil':
        return []
    left, right = TREE[node]
    return erase_order(right) + [node] + erase_order(left)


def callable_address(node: str, kind: str) -> str:
    return {'space': f'{node}+0x{SPACE:x}', 'inside': f'{node}+0x{SPACE + 8:x}', 'own': f'{node}_callable+0'}[kind]


def tree_case(address: str, case_id: str, seed: int, start: str, layout: str,
              rewrites_left: str | None = None, delete_rewrites: str | None = None) -> dict:
    """REWRITES_LEFT: 'delete' or 'free': that stub, at the first node erased, points the node's
    left child at n3. DELETE_REWRITES: 'callable' (each delete points its node's callable at n4)
    or 'allocator' (each delete swaps the tree's allocator for a second one)."""
    kinds = LAYOUTS[layout]
    buffers = {'tree': {'size': 0x20, 'bytes': distinct(seed, 0x20)},
               'allocator': {'size': 0x10, 'bytes': distinct(seed + 1, 0x10)},
               'allocator_vtable': {'size': FREE_SLOT + 8},
               'callable_vtable': {'size': DELETE_SLOT + 8},
               'allocator2': {'size': 0x10, 'bytes': distinct(seed + 20, 0x10)}}
    nil = bytearray.fromhex(distinct(seed + 2, NODE_SIZE))
    nil[IS_NIL] = 1
    buffers['nil'] = {'size': NODE_SIZE, 'bytes': nil.hex()}
    memory = [{'addr': 'buf:tree+0x18', 'pointer': 'allocator'},
              {'addr': 'buf:allocator+0', 'pointer': 'allocator_vtable'},
              {'addr': 'buf:allocator2+0', 'pointer': 'allocator_vtable'},
              {'addr': f'buf:allocator_vtable+0x{FREE_SLOT:x}', 'guest': FREE},
              {'addr': f'buf:callable_vtable+0x{DELETE_SLOT:x}', 'guest': DELETE}]
    for n, (node, (left, right)) in enumerate(TREE.items()):
        pattern = bytearray.fromhex(distinct(seed + 3 + n, NODE_SIZE))
        pattern[IS_NIL] = 0
        pattern[CALLABLE:CALLABLE + 8] = bytes(8)
        buffers[node] = {'size': NODE_SIZE, 'bytes': pattern.hex()}
        memory += [{'addr': f'buf:{node}+0x0', 'pointer': left}, {'addr': f'buf:{node}+0x10', 'pointer': right}]
        kind = kinds[node]
        if kind is None:
            continue
        if kind == 'own':
            buffers[f'{node}_callable'] = {'size': 0x10, 'bytes': distinct(seed + 9 + n, 0x10)}
        target = callable_address(node, kind)
        memory += [{'addr': f'buf:{node}+0x{CALLABLE:x}', 'pointer': target},
                   {'addr': f'buf:{target}', 'pointer': 'callable_vtable'}]
    order = erase_order(start)
    stubs = []
    for i, node in enumerate(order):
        rewrite = [{'addr': f'buf:{node}+0x0', 'pointer': 'n3'}] if i == 0 else []
        if kinds[node] is not None:
            delete = {'address': DELETE, 'argc': 2, 'argi': [0], 'argu8': [1]}
            if rewrites_left == 'delete' and rewrite:
                delete['writes'] = rewrite
            if delete_rewrites == 'callable':
                delete['writes'] = [{'addr': f'buf:{node}+0x{CALLABLE:x}', 'pointer': 'n4'}]
            elif delete_rewrites == 'allocator':
                delete['writes'] = [{'addr': 'buf:tree+0x18', 'pointer': 'allocator2'}]
            stubs.append(delete)
    for i, node in enumerate(order):
        free = {'address': FREE, 'argc': 2, 'argi': [0, 1]}
        if rewrites_left == 'free' and i == 0:
            free['writes'] = [{'addr': f'buf:{node}+0x0', 'pointer': 'n3'}]
        stubs.append(free)
    # One spare call of each, which the original never makes: a wrong erase's extra call is
    # recorded instead of stopping at an unscripted call.
    stubs += [{'address': DELETE, 'argc': 2, 'argi': [0], 'argu8': [1]}, {'address': FREE, 'argc': 2, 'argi': [0, 1]}]
    return {'schema': 1, 'address': address, 'id': case_id, 'returns': 'void', 'buffers': buffers,
            'memory': memory, 'imports': [], 'stubs': stubs,
            'args': {'rdi': 'buf:tree', 'rsi': f'buf:{start}', 'rax': '0x5aa5c33c0ff0e11e'}}


def tree_cases(address: str, value: int | None) -> list[dict]:
    return [tree_case(address, 'whole_mixed', 1, 'n0', 'mixed'),
            tree_case(address, 'whole_own', 2, 'n0', 'all_own'),
            tree_case(address, 'whole_none', 3, 'n0', 'none'),
            tree_case(address, 'whole_inside', 4, 'n0', 'inside'),
            tree_case(address, 'leaf', 5, 'n3', 'mixed'),
            tree_case(address, 'left_child_only', 6, 'n2', 'mixed'),
            tree_case(address, 'nil', 7, 'nil', 'mixed'),
            tree_case(address, 'delete_rewrites_left', 8, 'n2', 'all_own', rewrites_left='delete'),
            tree_case(address, 'free_rewrites_left', 9, 'n2', 'mixed', rewrites_left='free'),
            tree_case(address, 'delete_rewrites_callable', 10, 'n0', 'mixed', delete_rewrites='callable'),
            tree_case(address, 'delete_rewrites_allocator', 11, 'n0', 'all_own', delete_rewrites='allocator')]


CASES = {FAMILY: tree_cases}
MUTANTS = {FAMILY: ['bb_mutant_does_nothing', 'bb_mutant_callable_tree_skips_callables',
                    'bb_mutant_callable_tree_always_deallocates', 'bb_mutant_callable_tree_keeps_pointer',
                    'bb_mutant_callable_tree_reads_left_after_free', 'bb_mutant_callable_tree_left_first',
                    'bb_mutant_callable_tree_clears_first', 'bb_mutant_callable_tree_allocator_early']}
