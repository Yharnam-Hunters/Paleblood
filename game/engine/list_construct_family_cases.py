#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Edge cases for constructs_list_on_default_allocator
(game/engine/constructs_list_on_default_allocator.cpp) and the tree constructors
constructs_tree_on_default_allocator_0x30 and _0x60 (constructs_tree_on_default_allocator.cpp),
loaded by game/engine/family_cases.py.

The default allocator's global is set, or null (then its creation, stubbed, returns the
allocator); the allocator's info slot (stubbed) reports the heap valid or not (the fatal error,
stubbed, then returns, or does not return, so the stores made before it show); its allocate slot
(stubbed, comparing size and alignment) returns a node buffer of distinct bytes, or null inside a
transaction (the jump, stubbed, does not return) or outside one (the fatal error, stubbed, does not
return), or does not return itself, so the stores made before it show. The list buffer is of
distinct bytes, so the first word left alone shows.
"""
import struct

DEFAULT_ALLOCATOR = '0x05940670'
CREATE_ALLOCATOR = '0x02fa2b10'
FATAL_ERROR = '0x024b55b0'
GUARD_GOT = '0x057e3be0'
ACTIVE_OFFSET, JUMP_OFFSET = '0x057e4318', '0x057e4320'
LONGJMP = '0x02fbe978'
INFO, ALLOCATE = '0x00400920', '0x00400930'   # stand-ins for the allocator's slots, stubbed
INFO_SLOT, ALLOCATE_SLOT = 0x20, 0x58
LIST_NODE_BYTES = 0x18
VALID_FLAG = 0x20
TLS_BELOW = 0x40


def distinct(seed: int, size: int) -> str:
    return bytes((seed * 43 + 9 * i + 1) & 0xff or 0x5b for i in range(size)).hex()


def q(value: int) -> str:
    return struct.pack('<q', value).hex()


def list_case(address: str, case_id: str, seed: int, allocator_set: bool = True, valid: bool = True,
              allocation: bool = True, in_transaction: bool = True, fatal_returns: bool = True,
              node_size: int = LIST_NODE_BYTES, allocate_returns: bool = True) -> dict:
    buffers = {'list': {'size': 0x20, 'bytes': distinct(seed, 0x20)},
               'allocator': {'size': 0x10, 'bytes': distinct(seed + 1, 0x10)},
               'allocator_vtable': {'size': ALLOCATE_SLOT + 8},
               'node': {'size': node_size, 'bytes': distinct(seed + 2, node_size)},
               'guard': {'size': 8, 'bytes': distinct(seed + 3, 8)}}
    memory = [{'addr': GUARD_GOT, 'pointer': 'guard'},
              {'addr': 'buf:allocator+0x0', 'pointer': 'allocator_vtable'},
              {'addr': f'buf:allocator_vtable+{INFO_SLOT:#x}', 'guest': INFO},
              {'addr': f'buf:allocator_vtable+{ALLOCATE_SLOT:#x}', 'guest': ALLOCATE},
              {'addr': DEFAULT_ALLOCATOR, 'pointer': 'allocator'} if allocator_set
              else {'addr': DEFAULT_ALLOCATOR, 'bytes': q(0)}]
    stubs = []
    if not allocator_set:
        stubs.append({'address': CREATE_ALLOCATOR, 'argc': 0, 'ret': 'buf:allocator'})
    # The info is written into the caller's buffer (its first argument): the flags word first.
    info_flags = (VALID_FLAG if valid else 0) | 0x101
    stubs.append({'address': INFO, 'argc': 3, 'argi': [1, 2],
                  'writes': [{'arg': 0, 'offset': 0, 'bytes': struct.pack('<I', info_flags).hex()}]})
    if not valid:
        stubs.append({'address': FATAL_ERROR, 'argc': 3, 'argi': [0, 1, 2], 'ret': '0x0'} if fatal_returns
                     else {'address': FATAL_ERROR, 'argc': 3, 'argi': [0, 1, 2], 'noreturn': True})
    if allocate_returns:
        stubs.append({'address': ALLOCATE, 'argc': 3, 'argi': [0, 1, 2], 'ret': 'buf:node' if allocation else '0x0'})
    else:
        # The allocation does not return: the stores made before it show.
        stubs.append({'address': ALLOCATE, 'argc': 3, 'argi': [0, 1, 2], 'noreturn': True})
    case = {'schema': 1, 'address': address, 'id': case_id, 'returns': 'void', 'buffers': buffers,
            'memory': memory, 'imports': [], 'stubs': stubs,
            'args': {'rdi': 'buf:list', 'rsi': '0x1111111111111111', 'rax': '0x5aa5c33c0ff0e11e'}}
    if not allocation:
        # Inside a transaction the jump to its start does not return; outside one the fatal
        # error does not.
        buffers['tls'] = {'size': TLS_BELOW + 8}
        case['gs'] = f'buf:tls+{TLS_BELOW:#x}'
        memory += [{'addr': f'buf:tls+{TLS_BELOW:#x}', 'pointer': f'tls+{TLS_BELOW:#x}'},
                   {'addr': ACTIVE_OFFSET, 'bytes': q(-0x10)}, {'addr': JUMP_OFFSET, 'bytes': q(-0x40)},
                   {'addr': f'buf:tls+{TLS_BELOW - 0x10:#x}', 'bytes': q(1 if in_transaction else 0)}]
        if not in_transaction:
            stubs.append({'address': FATAL_ERROR, 'argc': 3, 'argi': [0, 1, 2], 'noreturn': True})
        stubs.append({'address': LONGJMP, 'argc': 2, 'argi': [0, 1], 'noreturn': True})
    # Spares the game never calls: a wrong constructor's extra call ends cleanly.
    stubs += [{'address': ALLOCATE, 'argc': 3, 'ret': '0x0'}, {'address': FATAL_ERROR, 'argc': 3, 'ret': '0x0'}]
    return case


def container_cases(node_size: int):
    def cases(address: str, value: int | None) -> list[dict]:
        def case(case_id: str, seed: int, **kw) -> dict:
            return list_case(address, case_id, seed, node_size=node_size, **kw)
        return [case('allocator_set', 1),
                case('allocator_created', 2, allocator_set=False),
                case('invalid_heap', 3, valid=False),
                case('created_invalid_heap', 4, allocator_set=False, valid=False),
                case('allocation_fails_in_transaction', 5, allocation=False),
                case('allocation_fails_outside_transaction', 6, allocation=False, in_transaction=False),
                case('created_invalid_heap_stops', 7, allocator_set=False, valid=False, fatal_returns=False),
                case('allocation_stops', 8, allocate_returns=False)]
    return cases


list_cases = container_cases(LIST_NODE_BYTES)


FAMILY = 'constructs_list_on_default_allocator'
CASES = {FAMILY: list_cases}
MUTANTS = {FAMILY: ['bb_mutant_does_nothing', 'bb_mutant_list_construct_skips_heap_check',
                    'bb_mutant_list_construct_keeps_global', 'bb_mutant_list_construct_one_link',
                    'bb_mutant_list_construct_leaves_size', 'bb_mutant_list_construct_wrong_alignment',
                    'bb_mutant_list_construct_always_jumps', 'bb_mutant_list_construct_wrong_failed_line',
                    'bb_mutant_list_construct_checks_heap_first']}

TREE_FAULTS = ('stores_late', 'one_link', 'not_nil', 'red', 'wrong_alignment', 'keeps_global', 'leaves_size', 'skips_heap_check')
# Each tree family also catches the other's node size.
for tree_family, tree_node, other_node in (('constructs_tree_on_default_allocator_0x30', 0x30, 0x60),
                                           ('constructs_tree_on_default_allocator_0x60', 0x60, 0x30)):
    CASES[tree_family] = container_cases(tree_node)
    MUTANTS[tree_family] = (['bb_mutant_does_nothing', f'bb_mutant_tree_construct_node_{other_node:#x}']
                            + [f'bb_mutant_tree_{tree_node:#x}_construct_{fault}' for fault in TREE_FAULTS])
