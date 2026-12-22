#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Edge cases for finds_wide_string_key_in_tree (game/engine/wide_key_tree_find_family.cpp),
loaded by game/engine/family_cases.py.

A real tree is built here: a head node (nil, its parent the root, its left and right the first and
last node) and a balanced tree of nodes keyed by wide strings, each key inline (capacity 7) or on
the heap (capacity 8 or more, its text in a buffer of its own). The walk is simulated to script
the C library's wmemcmp, an import whose arguments are compared, once per comparison with a
common length (none when either string is empty). The cases find keys at the root, inner nodes
and leaves, miss keys below, between and above them, look in an empty tree, and compare keys
that share a prefix, are empty, or sit inline on one side and on the heap on the other. When the
key is found, the out iterator's leading words are the copies of stack bytes the original never
wrote (unset_stack_copies, docs/VERIFY.md). Generated fixtures, not game data.
"""
import struct

NODE_SIZE, NODE_LEFT, NODE_PARENT, NODE_RIGHT, NODE_COLOR, NODE_NIL, NODE_KEY = 0x58, 0x0, 0x8, 0x10, 0x18, 0x19, 0x20
STRING_TEXT, STRING_SIZE, STRING_CAPACITY = 0x8, 0x18, 0x20
INLINE_CAPACITY = 8
TREE_HEAD, TREE_SIZE = 0x8, 0x18
OUT_SIZE, OUT_NODE, OUT_WORDS = 0x18, 0x10, 0x10


def _qword(value: int) -> str:
    return (value & (1 << 64) - 1).to_bytes(8, 'little').hex()


def _units(text: str) -> bytes:
    return text.encode('utf-16-le')


def _string(memory: list, buffers: dict, at: str, name: str, text: str, heap: bool) -> None:
    """A wide string at buf:`at` holding `text`, inline or with its text in buffer `name`."""
    buffer, off = at.split('+')
    off = int(off, 16)
    data = _units(text) + b'\0\0'
    memory.append({'addr': f'buf:{buffer}+{off + STRING_SIZE:#x}', 'bytes': _qword(len(text))})
    if heap:
        capacity = max(INLINE_CAPACITY, len(text))
        buffers[name] = {'size': len(data) + 2, 'bytes': (data + b'\xee\xee').hex()}
        memory.append({'addr': f'buf:{buffer}+{off + STRING_TEXT:#x}', 'pointer': name})
    else:
        assert len(text) < INLINE_CAPACITY
        capacity = INLINE_CAPACITY - 1
        memory.append({'addr': f'buf:{buffer}+{off + STRING_TEXT:#x}', 'bytes': data.hex()})
    memory.append({'addr': f'buf:{buffer}+{off + STRING_CAPACITY:#x}', 'bytes': _qword(capacity)})


def _compare(a: str, b: str) -> int:
    """wmemcmp over the common length: the difference of the first differing units, or 0."""
    for x, y in zip(a, b):
        if x != y:
            return ord(x) - ord(y)
    return 0


def _below(a: str, b: str, calls: list, a_text: str, b_text: str) -> bool:
    common = min(len(a), len(b))
    order = 0
    if common:
        order = _compare(a[:common], b[:common])
        calls.append({'name': 'wmemcmp', 'argc': 3, 'ret': hex(order & 0xffffffff)})
    return order < 0 if order else len(a) < len(b)


def tree_find_case(address: str, cid: str, keys: list, wanted: str, heap_keys: tuple = (), heap_wanted: bool = False) -> dict:
    """keys: the tree's keys (distinct); heap_keys: those whose text is on the heap."""
    keys = sorted(keys)  # code unit order, shorter first on a common prefix, as the tree orders them
    count = len(keys)
    buffers = {'nodes': {'size': NODE_SIZE * (count + 1), 'bytes': '5d' * (NODE_SIZE * (count + 1))},
               'tree': {'size': TREE_SIZE, 'bytes': '4e' * TREE_SIZE},
               'key': {'size': NODE_SIZE - NODE_KEY, 'bytes': '6b' * (NODE_SIZE - NODE_KEY)},
               'out': {'size': OUT_SIZE, 'bytes': 'e7' * OUT_SIZE}}
    memory = [{'addr': f'buf:tree+{TREE_HEAD:#x}', 'pointer': 'nodes+0x0'}]
    slot = lambda i: f'nodes+{NODE_SIZE * i:#x}'      # node 0 is the head

    def build(lo: int, hi: int, parent: int) -> int:
        if lo > hi:
            return 0
        mid = (lo + hi) // 2
        index = mid + 1
        left, right = build(lo, mid - 1, index), build(mid + 1, hi, index)
        base = NODE_SIZE * index
        memory.extend([{'addr': f'buf:nodes+{base + NODE_LEFT:#x}', 'pointer': slot(left)},
                       {'addr': f'buf:nodes+{base + NODE_PARENT:#x}', 'pointer': slot(parent)},
                       {'addr': f'buf:nodes+{base + NODE_RIGHT:#x}', 'pointer': slot(right)},
                       {'addr': f'buf:nodes+{base + NODE_COLOR:#x}', 'bytes': '0100'}])
        _string(memory, buffers, f'nodes+{base + NODE_KEY:#x}', f'key_text_{index}', keys[mid],
                keys[mid] in heap_keys or len(keys[mid]) >= INLINE_CAPACITY - 1)
        return index

    root = build(0, count - 1, 0)
    memory.extend([{'addr': f'buf:nodes+{NODE_LEFT:#x}', 'pointer': slot(1 if count else 0)},
                   {'addr': f'buf:nodes+{NODE_PARENT:#x}', 'pointer': slot(root)},
                   {'addr': f'buf:nodes+{NODE_RIGHT:#x}', 'pointer': slot(count)},
                   {'addr': f'buf:nodes+{NODE_COLOR:#x}', 'bytes': '0101'}])
    _string(memory, buffers, 'key+0x0', 'wanted_text', wanted, heap_wanted or len(wanted) >= INLINE_CAPACITY - 1)
    # The walk, as the code makes it.
    def shape(lo: int, hi: int):
        if lo > hi:
            return None
        mid = (lo + hi) // 2
        return (mid, shape(lo, mid - 1), shape(mid + 1, hi))

    calls, result, node = [], None, shape(0, count - 1)
    while node is not None:
        mid, left, right = node
        if _below(keys[mid], wanted, calls, keys[mid], wanted):
            node = right
        else:
            result, node = mid, left
    found = result is not None and not _below(wanted, keys[result], calls, wanted, keys[result])
    case = {'schema': 1, 'address': address, 'id': cid, 'returns': 'i64',
            'args': {'rdi': 'buf:out', 'rsi': 'buf:tree', 'rdx': 'buf:key'},
            'buffers': buffers, 'memory': memory, 'imports': calls, 'stubs': []}
    if found:
        case['unset_stack_copies'] = [{'addr': 'buf:out+0x0', 'size': OUT_WORDS}]
    return case


def tree_find_cases(address: str, value: int | None) -> list[dict]:
    keys = ['b', 'ba', 'bob', 'cat', 'catalogue', 'dog', 'e', 'zebra_long_name']
    heap = ('catalogue', 'zebra_long_name', 'bob')
    c = lambda cid, wanted, **kw: tree_find_case(address, cid, kw.pop('keys', keys), wanted,
                                                  kw.pop('heap_keys', heap), **kw)
    out = [c(f'found_{k}', k) for k in keys]
    out += [c(f'found_{k}_heap_key', k, heap_wanted=True) for k in ('cat', 'catalogue', 'b')]
    out += [c('missing_below_all', 'a'), c('missing_above_all', 'zz'), c('missing_between', 'c'),
            c('missing_prefix_of_node', 'ca'), c('missing_longer_than_node', 'dogs'),
            c('missing_empty_key', ''), c('missing_heap_key', 'catalogues', heap_wanted=True),
            c('empty_tree', 'cat', keys=[], heap_keys=()),
            c('one_node_found', 'cat', keys=['cat'], heap_keys=()),
            c('one_node_missing', 'dog', keys=['cat'], heap_keys=()),
            c('empty_key_in_tree', '', keys=['', 'a', 'b'], heap_keys=()),
            c('found_inline_against_heap', 'bob', heap_keys=())]
    return out


CASES = {'finds_wide_string_key_in_tree': tree_find_cases}
MUTANTS = {'finds_wide_string_key_in_tree': ['bb_mutant_does_nothing'] + [
    f'bb_mutant_tree_find_{fault}' for fault in (
        'lower_bound_only', 'final_check_reversed', 'ignores_length', 'heap_from_16', 'keeps_last_below',
        'returns_root_when_missing', 'compares_without_common_length', 'empty_compares_equal')]}
