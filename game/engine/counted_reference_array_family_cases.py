#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Edge cases for reallocates_array_of_counted_references and reallocates_array_of_ref_object_references
(game/engine/counted_reference_array_family.cpp), loaded by game/engine/family_cases.py, which runs
them on every member at its own address. Generated fixtures, not game data.

An engine array (begin, end, capacity end, allocator) whose header lies in the `old` buffer after
its references, a fake allocator whose allocate and free slots are scripted stubs, and counted
objects (`object0`...: a vtable whose first slot is a scripted destroy stub, and a count at +8).
The heap lookup (0x0247b720) is a stub that records the object it is asked about and answers a
second fake heap with its own scripted free.

The cases cover growing, the same capacity, a capacity below the count, capacity 0, a capacity
whose byte size wraps, null references, references whose drop deletes their object (a count of 0
before the copy), one object referenced twice, a negative count, a new buffer one reference past
the old one's start, and failed allocations (the copies skip the null first slot, so the drop of a
single reference deletes it). The destroy stub changes the object it destroys, so a lookup made
after it shows; it may also move the array's end or begin or swap its allocator, which shows that
the drops and the count use the end read before the copies while the free reads the begin and the
allocator again. The allocate stub may move the array's end back or its begin on, which shows that
the range is read after the allocation.

reallocates_array_of_ref_object_references runs the same cases over DLReferenceCountObjects: the
release that finds a count of 1 destroys the object through its first slot (no heap lookup), and
one that finds 0 or less reports it through the fatal error report (a stub) and carries on.
"""
from __future__ import annotations

import struct

FATAL_ERROR = '0x024b55b0'
HEAP_OWNING = '0x0247b720'
TRANSACTION_FLAG_OFFSET = 0x057e4318
THREAD_BLOCK = 0x40
FAKE_ALLOCATE, FAKE_FREE = '0x00500200', '0x00500220'
OBJECT_DESTROY, OBJECT_FREE = '0x00500240', '0x00500260'
ALLOCATE_SLOT, FREE_SLOT = 0x58, 0x70
REFERENCE = 8
ARRAY_BEGIN, ARRAY_END, ARRAY_CAPACITY_END, ARRAY_ALLOCATOR = 0x8, 0x10, 0x18, 0x20
OBJECT_SIZE, OBJECT_REFERENCES = 0x10, 0x8
DESTROYED_MARK = 'dd' * 4
HEADER_GAP = 0x20
MASK = 0xffffffffffffffff


def _u64(value: int) -> str:
    return struct.pack('<Q', value & MASK).hex()


def _builder():
    buffers, memory = {}, []

    def buf(name, n, fill):
        buffers[name] = {'size': n, 'bytes': fill * n if len(fill) == 2 else fill}

    def put(name, off, data):
        memory.append({'addr': f'buf:{name}+{off:#x}', 'bytes': data})

    def ptr(name, off, target):
        memory.append({'addr': f'buf:{name}+{off:#x}', 'pointer': target})

    return buffers, memory, buf, put, ptr


def _failure_report(c: dict, buf, ptr, memory: list, stubs: list) -> None:
    """The thread block for a failed allocation: fs:0 points at itself, the transaction flag
    (offset -0x20) is zero, so the fatal error is reported (one more call to the fatal error stub,
    whose calls are one queue)."""
    buf('tls', THREAD_BLOCK + 8, '00')
    ptr('tls', THREAD_BLOCK, f'tls+{THREAD_BLOCK}')
    memory.append({'addr': f'0x{TRANSACTION_FLAG_OFFSET:08x}', 'bytes': struct.pack('<q', -0x20).hex()})
    c['gs'] = f'buf:tls+{THREAD_BLOCK}'
    stubs.append({'address': FATAL_ERROR, 'argc': 3})


def _drops(references: list, counts: list, fails: bool) -> tuple[int, int]:
    """How many drops find a count of 1 (and delete) and how many find 0 or less: each copy takes
    a reference (none for the first when the allocation failed), each drop gives one back."""
    after = list(counts)
    for i, index in enumerate(references):
        if index is not None and not (fails and i == 0):
            after[index] += 1
    deleted = reported = 0
    for index in references:
        if index is not None:
            deleted += after[index] == 1
            reported += after[index] <= 0
            after[index] -= 1
    return deleted, reported


def reference_case(address: str, cid: str, references: list, counts: list, capacity: int, new_capacity: int,
                   null: bool = False, fails: bool = False, overlap: bool = False,
                   destroy_sets: str | None = None, atomic: bool = False, allocate_sets: str | None = None) -> dict:
    """atomic: the DLReferenceCountObject form (no heap lookup; a count at 0 or below reported).
    references: the object index of each reference (None for a null one); counts: each
    object's count. destroy_sets: what the first destroy also changes in the array ('end' one
    reference back, 'begin' one reference on, 'allocator' a second allocator); allocate_sets: what the
    allocation changes ('end' one reference back, 'begin' one reference on), so the copies, drops
    and count run over the narrower range."""
    buffers, memory, buf, put, ptr = _builder()
    stubs = []
    size = len(references)
    slots = max(capacity, size, 1)
    header = REFERENCE * slots + HEADER_GAP
    buf('old', header + 0x30, '77')
    buf('heap', 0x10, '3c')
    buf('heap2', 0x10, '4b')
    buf('heapvt', 0x80, 'e7')
    buf('objheap', 0x10, '5e')
    buf('objheapvt', 0x80, 'c3')
    buf('objvt', 0x10, '2d')
    ptr('heap', 0, 'heapvt')
    ptr('heap2', 0, 'heapvt')
    ptr('objheap', 0, 'objheapvt')
    memory.append({'addr': f'buf:heapvt+{ALLOCATE_SLOT:#x}', 'guest': FAKE_ALLOCATE})
    memory.append({'addr': f'buf:heapvt+{FREE_SLOT:#x}', 'guest': FAKE_FREE})
    memory.append({'addr': f'buf:objheapvt+{FREE_SLOT:#x}', 'guest': OBJECT_FREE})
    memory.append({'addr': 'buf:objvt+0x0', 'guest': OBJECT_DESTROY})
    for index, count in enumerate(counts):
        buf(f'object{index}', OBJECT_SIZE, f'{0x90 + index:02x}')
        ptr(f'object{index}', 0, 'objvt')
        put(f'object{index}', OBJECT_REFERENCES, struct.pack('<i', count).hex())
    put('old', 0, '66' * REFERENCE * slots)
    for i, index in enumerate(references):
        if index is None:
            put('old', REFERENCE * i, _u64(0))
        else:
            ptr('old', REFERENCE * i, f'object{index}')
    ptr('old', header + ARRAY_ALLOCATOR, 'heap')
    if null:
        for off in (ARRAY_BEGIN, ARRAY_END, ARRAY_CAPACITY_END):
            put('old', header + off, _u64(0))
    else:
        ptr('old', header + ARRAY_BEGIN, 'old')
        ptr('old', header + ARRAY_END, f'old+{REFERENCE * size:#x}')
        ptr('old', header + ARRAY_CAPACITY_END, f'old+{REFERENCE * capacity:#x}')
    if fails:
        fresh = 0
    elif overlap:
        fresh = f'buf:old+{REFERENCE:#x}'
    else:
        n = max(size, new_capacity & 0xff, 1)
        buf('fresh', REFERENCE * n + 0x10, 'a9')
        fresh = 'buf:fresh'
    allocate = {'address': FAKE_ALLOCATE, 'argc': 3, 'ret': fresh}
    copied = references
    if allocate_sets == 'end':
        allocate['writes'] = [{'addr': f'buf:old+{header + ARRAY_END:#x}', 'pointer': f'old+{REFERENCE * (size - 1):#x}'}]
        copied = references[:-1]
    elif allocate_sets == 'begin':
        allocate['writes'] = [{'addr': f'buf:old+{header + ARRAY_BEGIN:#x}', 'pointer': f'old+{REFERENCE:#x}'}]
        copied = references[1:]
    stubs.append(allocate)
    stubs.append({'address': FAKE_ALLOCATE, 'argc': 3, 'ret': 0})
    deleted, reported = (0, 0) if null else _drops(copied, counts, fails)
    object_seen = [{'arg': 0, 'offset': 0, 'size': OBJECT_SIZE}]
    if atomic:
        stubs += [{'address': FATAL_ERROR, 'argc': 3} for _ in range(reported + 1)]
    for i in range(deleted + 1):
        if not atomic:
            stubs.append({'address': HEAP_OWNING, 'argc': 1, 'argmem': object_seen, 'ret': 'buf:objheap'})
        destroy = {'address': OBJECT_DESTROY, 'argc': 1,
                   'writes': [{'arg': 0, 'offset': OBJECT_REFERENCES + 4, 'bytes': DESTROYED_MARK}]}
        if i == 0 and destroy_sets == 'end':
            destroy['writes'].append({'addr': f'buf:old+{header + ARRAY_END:#x}', 'pointer': f'old+{REFERENCE * (size - 1):#x}'})
        elif i == 0 and destroy_sets == 'begin':
            destroy['writes'].append({'addr': f'buf:old+{header + ARRAY_BEGIN:#x}', 'pointer': f'old+{REFERENCE:#x}'})
        elif i == 0 and destroy_sets == 'allocator':
            destroy['writes'].append({'addr': f'buf:old+{header + ARRAY_ALLOCATOR:#x}', 'pointer': 'heap2'})
        stubs.append(destroy)
        if not atomic:
            stubs.append({'address': OBJECT_FREE, 'argc': 2})
    c = {'schema': 1, 'address': address, 'id': cid, 'returns': 'void',
         'args': {'rdi': f'buf:old+{header:#x}', 'rsi': hex(new_capacity & MASK)},
         'buffers': buffers, 'memory': memory, 'imports': [], 'stubs': stubs}
    if fails:
        _failure_report(c, buf, ptr, memory, stubs)
    if not null:
        stubs.append({'address': FAKE_FREE, 'argc': 2})
        stubs.append({'address': FAKE_FREE, 'argc': 2})
    return c


def _cases(address: str, atomic: bool) -> list[dict]:
    def case(*a, **k):
        return reference_case(address, *a, atomic=atomic, **k)
    return [case('empty_initial_4', [], [], 0, 4, null=True),
            case('grow_3_to_8', [0, 1, 2], [1, 2, 5], 4, 8),
            case('same_capacity', [0, 1, 2, 3], [1, 1, 1, 1], 4, 4),
            case('allocated_but_empty', [], [], 6, 7),
            case('null_references', [0, None, 1, None], [3, 1], 4, 6),
            case('drops_delete', [0, 1, 2], [0, 4, 0], 3, 6),
            case('one_object_twice', [0, 1, 0], [0, 2], 3, 5),
            case('negative_count', [0, 1], [-1, -5], 2, 4),
            case('eight_references', list(range(8)), [1, 0, 2, 0, 3, 0, 4, 0], 8, 12),
            case('shrink_below_size', [0, 1, 2, 3], [1, 0, 1, 0], 4, 2),
            case('capacity_0', [0, 1], [2, 0], 3, 0),
            case('capacity_byte_size_wraps', [0, 1], [1, 1], 2, (1 << 61) | 3),
            case('new_buffer_over_the_old', [0, 1, 2, 3], [1, 0, 2, 0], 6, 6, overlap=True),
            case('allocate_moves_end_back', [0, 1, 2], [0, 1, 0], 4, 6, allocate_sets='end'),
            case('allocate_moves_begin', [0, 1, 2], [0, 1, 0], 4, 6, allocate_sets='begin'),
            case('destroy_moves_end_back', [0, 1, 2], [0, 1, 0], 4, 6, destroy_sets='end'),
            case('destroy_moves_begin', [0, 1, 2], [0, 1, 1], 4, 6, destroy_sets='begin'),
            case('destroy_swaps_allocator', [0, 1, 2], [0, 1, 1], 4, 6, destroy_sets='allocator'),
            case('fails_empty', [], [], 0, 4, null=True, fails=True),
            case('fails_with_one_reference', [0], [1], 4, 8, fails=True)]


def reference_cases(address: str, value: int | None) -> list[dict]:
    return _cases(address, atomic=False)


def ref_object_reference_cases(address: str, value: int | None) -> list[dict]:
    return _cases(address, atomic=True)


CASES = {'reallocates_array_of_counted_references': reference_cases,
         'reallocates_array_of_ref_object_references': ref_object_reference_cases}
MUTANTS = {'reallocates_array_of_counted_references': [
    'bb_mutant_does_nothing', 'bb_mutant_counted_references_copy_without_reference',
    'bb_mutant_counted_references_kept', 'bb_mutant_counted_references_not_cleared',
    'bb_mutant_counted_references_destroy_before_lookup', 'bb_mutant_counted_references_delete_at_or_below_zero',
    'bb_mutant_counted_references_reread_end', 'bb_mutant_counted_references_free_early',
    'bb_mutant_counted_references_range_before_allocation'],
    'reallocates_array_of_ref_object_references': [
    'bb_mutant_does_nothing', 'bb_mutant_ref_object_references_copy_without_retain',
    'bb_mutant_ref_object_references_kept', 'bb_mutant_ref_object_references_not_cleared',
    'bb_mutant_ref_object_references_destroy_at_or_below_one', 'bb_mutant_ref_object_references_never_reports',
    'bb_mutant_ref_object_references_reread_end', 'bb_mutant_ref_object_references_free_early',
    'bb_mutant_ref_object_references_range_before_allocation']}
