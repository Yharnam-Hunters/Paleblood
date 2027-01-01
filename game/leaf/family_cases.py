#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Edge cases and mutants for the leaf function families (symbols/families.csv).

tools/verify.py family imports this module: cases(family, address, value) returns the synthetic
cases one member runs (schema 1, docs/VERIFY.md), and MUTANTS names the deliberately wrong
replacements (test/family_mutants.c) each family's cases must catch. Every case seeds the
registers a correct replacement must leave alone with values no replacement could guess, so a
body that returns early, returns the wrong register or writes memory fails.

Nothing here reads the executable: the cases are the same for every member of a family, apart
from the member's address and its shape parameter.
"""
from __future__ import annotations

import copy
import csv
import os

import hashlib

ARGUMENT_REGISTERS = ('rdi', 'rsi', 'rdx', 'rcx', 'r8', 'r9')
# An entry rax no correct replacement produces by accident (the harness otherwise enters with 0).
RAX_SEED = 0x5aa5c33c0ff0e11e
PROBE_SIZE = 64


def probe_bytes(seed: int, size: int = PROBE_SIZE) -> str:
    """SIZE (at most 255) distinct non-zero bytes, so a write of any value or a read at a wrong
    offset shows."""
    if size > 255:
        raise ValueError('at most 255 distinct non-zero bytes')
    return bytes(((seed + 37 * i) % 255) + 1 for i in range(size)).hex()


def base_case(address: str, case_id: str, returns: str) -> dict:
    return {'schema': 1, 'address': address, 'id': case_id, 'returns': returns, 'args': {},
            'buffers': {}, 'memory': [], 'imports': [], 'stubs': []}


def pointer_case(address: str, case_id: str, seed: int, target: str | None, target_size: int = 0xa0) -> dict:
    """An object of distinct bytes whose qword at +8 points at a TARGET buffer of distinct bytes
    (or is 0 for None); rax is seeded and the other arguments point into a probe buffer."""
    case = base_case(address, case_id, 'i64')
    pattern = bytearray.fromhex(probe_bytes(seed))
    pattern[8:16] = bytes(8)
    case['buffers'] = {'object': {'size': PROBE_SIZE, 'bytes': pattern.hex()},
                       'probe': {'size': PROBE_SIZE, 'bytes': probe_bytes(seed + 1)}}
    if target is not None:
        case['buffers'][target] = {'size': target_size, 'bytes': probe_bytes(seed + 2, target_size)}
        case['memory'].append({'addr': 'buf:object+0x8', 'pointer': target})
    case['args'] = {reg: f'buf:probe+0x{8 * i:x}' for i, reg in enumerate(ARGUMENT_REGISTERS)}
    case['args'].update({'rdi': 'buf:object', 'rax': hex(RAX_SEED)})
    case['observe_registers'] = list(ARGUMENT_REGISTERS)
    return case


def through_pointer_cases(address: str, value: int | None) -> list[dict]:
    """A read or address K bytes into the object that the pointer at +8 points at: two objects
    and targets of distinct bytes (a read at another offset or width returns another value)."""
    return [pointer_case(address, 'target_a', 41, 'target'), pointer_case(address, 'target_b', 97, 'target')]


PART_OFFSET = 0xd0


def part_pointer_cases(address: str, value: int | None) -> list[dict]:
    """The pointer at +8 plus PART_OFFSET, or null: a target large enough for the part, and a null
    pointer (the result must be 0, not PART_OFFSET). The original computes in rcx, so the cases
    compare rax and memory, not the argument registers."""
    cases = [pointer_case(address, 'owner', 43, 'owner', PART_OFFSET + 0x10),
             pointer_case(address, 'null_owner', 59, None)]
    for case in cases:
        del case['observe_registers']
    return cases


STRING_POINTER = 0x30   # where the object keeps the wide string pointer
STRING_TEXT = 0x8       # inline text, or the heap text pointer
STRING_CAPACITY = 0x20


def wide_string_cases(address: str, value: int | None) -> list[dict]:
    """The text of the wide string at +0x30: capacities 0 and 7 (inline: the string's address plus
    8) and 8 and 2**63 (the heap text pointer at +8, which points at its own buffer). The original
    touches only rax, but a host compiler may compute the inline text in another caller-saved
    register (GCC uses rdx, clang rcx; issue #1554), which no caller can rely on: the cases compare
    rax and memory, not the argument registers, as part_pointer_cases does."""
    out = []
    for n, capacity in enumerate((0, 7, 8, 1 << 63)):
        case = base_case(address, f'capacity_{capacity:x}', 'i64')
        pattern = bytearray.fromhex(probe_bytes(61 + n))
        pattern[STRING_POINTER:STRING_POINTER + 8] = bytes(8)
        string = bytearray.fromhex(probe_bytes(71 + n, 0x28))
        string[STRING_CAPACITY:STRING_CAPACITY + 8] = capacity.to_bytes(8, 'little')
        case['buffers'] = {'object': {'size': PROBE_SIZE, 'bytes': pattern.hex()},
                           'string': {'size': 0x28, 'bytes': string.hex()},
                           'heap_text': {'size': 0x20, 'bytes': probe_bytes(81 + n, 0x20)},
                           'probe': {'size': PROBE_SIZE, 'bytes': probe_bytes(91 + n)}}
        case['memory'] = [{'addr': f'buf:object+0x{STRING_POINTER:x}', 'pointer': 'string'},
                          {'addr': f'buf:string+0x{STRING_TEXT:x}', 'pointer': 'heap_text'}]
        case['args'] = {reg: f'buf:probe+0x{8 * i:x}' for i, reg in enumerate(ARGUMENT_REGISTERS)}
        case['args'].update({'rdi': 'buf:object', 'rax': hex(RAX_SEED)})
        out.append(case)
    return out


def first_field_store_cases(address: str, value: int | None) -> list[dict]:
    """A store at the start of the object whose shape parameter is the stored constant, not an
    offset: setter_cases at offset 0 (any other store shows; rax must come back as the object)."""
    return setter_cases(address, None)


BIT_FIELD_VALUES = ((0xfffffff5, 0x12345abc), (0x0, 0xffffffff), (0x2ab, 0x7))


def bit_field_cases(address: str, value: int | None) -> list[dict]:
    """A bit-field write to the first dword of an object of distinct bytes, from esi (and edx):
    values with bits beyond the field set (which must not reach the dword), all clear and in range.
    The originals leave a scratch value in eax and change esi and edx, so the cases compare memory
    only (returns void)."""
    out = []
    for n, (first, second) in enumerate(BIT_FIELD_VALUES):
        case = base_case(address, f'values_{n}', 'void')
        case['buffers'] = {'object': {'size': PROBE_SIZE, 'bytes': probe_bytes(101 + 7 * n)}}
        case['args'] = {'rdi': 'buf:object', 'rsi': hex(first), 'rdx': hex(second), 'rax': hex(RAX_SEED)}
        out.append(case)
    return out


def untouched_state_cases(address: str, returns: str) -> list[dict]:
    """Cases for a body that must not touch memory or the argument registers: every argument
    points into a probe buffer (any write through one shows), the argument registers are
    compared after the call, and rax enters with RAX_SEED."""
    pointers = base_case(address, 'argument_pointers', returns)
    pointers['buffers'] = {'probe': {'size': PROBE_SIZE, 'bytes': probe_bytes(11)}}
    pointers['args'] = {reg: f'buf:probe+0x{8 * i:x}' for i, reg in enumerate(ARGUMENT_REGISTERS)}
    pointers['args']['rax'] = hex(RAX_SEED)
    pointers['observe_registers'] = list(ARGUMENT_REGISTERS)
    integers = base_case(address, 'argument_integers', returns)
    integers['args'] = {'rdi': '0xffffffffffffffff', 'rsi': '0x8000000000000000', 'rdx': '0x7fffffffffffffff',
                        'rcx': '0x1', 'r8': '0x0', 'r9': '0xfedcba9876543210', 'rax': hex(~RAX_SEED & (2**64 - 1))}
    integers['observe_registers'] = list(ARGUMENT_REGISTERS)
    return [pointers, integers]


COUNT_OFFSET = 0x8                 # where atomically_increments_dword_at_8 keeps its count
COUNTS = (0x0, 0x7fffffff, 0xfffffffe, 0xffffffff)   # around the sign bit and the wrap


def count_cases(address: str, value: int | None) -> list[dict]:
    """An atomic increment of the 32-bit count at COUNT_OFFSET that returns the old count: the
    object is distinct bytes with the count set to each of COUNTS (0xffffffff wraps to 0 and must
    not carry into the next byte), rax enters seeded and must come back as the old count, and the
    other arguments point into a probe buffer and are compared."""
    out = []
    for n, count in enumerate(COUNTS):
        pattern = bytearray.fromhex(probe_bytes(13 + 40 * n))
        pattern[COUNT_OFFSET:COUNT_OFFSET + 4] = count.to_bytes(4, 'little')
        case = base_case(address, f'count_{count:x}', 'i64')
        case['buffers'] = {'object': {'size': PROBE_SIZE, 'bytes': pattern.hex()},
                           'probe': {'size': PROBE_SIZE, 'bytes': probe_bytes(14 + 40 * n)}}
        case['args'] = {reg: f'buf:probe+0x{8 * i:x}' for i, reg in enumerate(ARGUMENT_REGISTERS)}
        case['args']['rdi'] = 'buf:object'
        case['args']['rax'] = hex(RAX_SEED)
        case['observe_registers'] = list(ARGUMENT_REGISTERS)
        out.append(case)
    return out


TAGGED_FILL = 0xc3     # a field of these bytes has its low bit set
UNTAGGED_FILL = 0x3c   # and of these, clear


def tagged_pointer_cases(address: str, value: int | None) -> list[dict]:
    """A getter of the field at offset VALUE with bit 0 cleared: the objects of field_cases, with
    the eight bytes at the field all TAGGED_FILL in the first and all UNTAGGED_FILL in the second,
    so a getter that keeps the low bit fails the first and one that clears more fails both."""
    out = field_cases(address, value)
    for case, fill in zip(out, (TAGGED_FILL, UNTAGGED_FILL)):
        pattern = bytearray.fromhex(case['buffers']['object']['bytes'])
        start = int(case['args']['rdi'].split('+')[1], 16) + (value or 0)
        pattern[start:start + 8] = bytes([fill]) * 8
        case['buffers']['object']['bytes'] = pattern.hex()
    return out


def returns_nothing(address: str, value: int | None) -> list[dict]:
    # `ret` keeps rax too, so the full register is compared (i64), not only the void contract.
    return untouched_state_cases(address, 'i64') + [base_case(address, 'void_contract', 'void')]


KEY_OFFSET = 0x18        # where matches_sixteen_byte_key's object keeps its key
KEY_SIZE = 0x10
OBJECT_KEY = (0x1122334455667788, 0x99aabbccddeeff01)


def key_case(address: str, case_id: str, object_key: tuple[int, int], key: tuple[int, int], size: int) -> dict:
    case = base_case(address, case_id, 'i64')
    pattern = bytearray.fromhex(probe_bytes(17))
    pattern[KEY_OFFSET:KEY_OFFSET + KEY_SIZE] = b''.join(half.to_bytes(8, 'little') for half in object_key)
    case['buffers'] = {'object': {'size': PROBE_SIZE, 'bytes': pattern.hex()},
                       'key': {'size': KEY_SIZE, 'bytes': b''.join(half.to_bytes(8, 'little') for half in key).hex()}}
    case['args'] = {'rdi': 'buf:object', 'rsi': 'buf:key', 'rdx': hex(size), 'rax': hex(RAX_SEED)}
    return case


def key_cases(address: str, value: int | None) -> list[dict]:
    """A key match (object, key, size): the same key (1), each half different (0), sizes 15, 17
    and 0 (0) and 16 with upper bits set in rdx (1: only edx is compared), and a key whose first
    half is 0, which matches whatever the second halves are (1) unless the object's first half
    is not 0. The body may change rcx, rdx and rsi (the original does), so the cases compare rax
    and memory only."""
    first, second = OBJECT_KEY
    return [
        key_case(address, 'same_key', OBJECT_KEY, OBJECT_KEY, KEY_SIZE),
        key_case(address, 'second_half_differs', OBJECT_KEY, (first, second ^ 1), KEY_SIZE),
        key_case(address, 'first_half_differs', OBJECT_KEY, (first ^ 1 << 63, second), KEY_SIZE),
        key_case(address, 'size_15', OBJECT_KEY, OBJECT_KEY, KEY_SIZE - 1),
        key_case(address, 'size_17', OBJECT_KEY, OBJECT_KEY, KEY_SIZE + 1),
        key_case(address, 'size_0', OBJECT_KEY, OBJECT_KEY, 0),
        key_case(address, 'size_16_upper_bits', OBJECT_KEY, OBJECT_KEY, 0xffffffff00000000 | KEY_SIZE),
        key_case(address, 'zero_first_half_any_second', (0, second), (0, ~second & (2**64 - 1)), KEY_SIZE),
        key_case(address, 'zero_first_half_same_second', (0, second), (0, second), KEY_SIZE),
        key_case(address, 'zero_key_nonzero_object', OBJECT_KEY, (0, second), KEY_SIZE),
    ]


LIST_OFFSET = 0x30      # the first node pointer in the object
NODE_NEXT = 0x10        # each node's next pointer
NODE_VALUE = 0x18       # each node's 32-bit value
NODE_SIZE = 0x20
NODE_VALUES = (0x80000001, 0x7ffffffe, 0xffffffff, 0x12345678)


def list_case(address: str, case_id: str, length: int, index: int | None = None) -> dict:
    """An object whose list has LENGTH nodes in separate buffers of distinct bytes, linked through
    memory entries; the last next pointer is 0. rsi is INDEX when given."""
    case = base_case(address, case_id, 'i64')
    pattern = bytearray.fromhex(probe_bytes(23))
    pattern[LIST_OFFSET:LIST_OFFSET + 8] = bytes(8)
    case['buffers'] = {'object': {'size': PROBE_SIZE, 'bytes': pattern.hex()}}
    for n in range(length):
        node = bytearray.fromhex(probe_bytes(31 + 20 * n, NODE_SIZE))
        node[NODE_NEXT:NODE_NEXT + 8] = bytes(8)
        node[NODE_VALUE:NODE_VALUE + 4] = NODE_VALUES[n].to_bytes(4, 'little')
        case['buffers'][f'node{n}'] = {'size': NODE_SIZE, 'bytes': node.hex()}
        where = f'buf:object+0x{LIST_OFFSET:x}' if n == 0 else f'buf:node{n - 1}+0x{NODE_NEXT:x}'
        case['memory'].append({'addr': where, 'pointer': f'node{n}'})
    case['args'] = {'rdi': 'buf:object', 'rax': hex(RAX_SEED)}
    if index is not None:
        case['args']['rsi'] = hex(index)
    return case


def list_length_cases(address: str, value: int | None) -> list[dict]:
    """The length of lists of 0, 1, 2 and 4 nodes. The body may change rcx (the original does), so
    the cases compare rax and memory only."""
    return [list_case(address, f'length_{n}', n) for n in (0, 1, 2, 4)]


def list_lookup_cases(address: str, value: int | None) -> list[dict]:
    """Node values of a 4-node list at indexes 0..3 (values around the sign bit and all bits), 4
    (past the end: 0), 2**32 - 1 (a long way past: 0) and 2**32 + 1 in rsi (only esi counts: node
    1), and index 0 of an empty list (0). The body may change rcx and rsi (the original does), so
    the cases compare rax and memory only."""
    cases = [list_case(address, f'index_{i}', 4, i) for i in range(5)]
    cases.append(list_case(address, 'index_all_bits', 4, 0xffffffff))
    cases.append(list_case(address, 'index_upper_bits', 4, 0x100000001))
    cases.append(list_case(address, 'empty', 0, 0))
    return cases


def returns_a_value(address: str, value: int | None) -> list[dict]:
    """A body that writes all of rax and nothing else (returns_zero, returns_constant and the
    argument-returning families): rax enters with a seed no u32 constant equals, so a body that
    leaves rax or writes only part of it fails; rdi and rsi point at different probe slots (and
    hold different integers), which tells the first argument from the second."""
    return untouched_state_cases(address, 'i64')


OBJECT_SIZE = 0xa0     # room for the largest positive 8-bit offset plus a qword, from either start
SHIFTED_START = 0x10  # where the shifted cases' object starts in its buffer


def object_size(offset: int) -> int:
    """OBJECT_SIZE, or for a far field (the _far families) room for the field plus a qword
    after it from the shifted start."""
    return max(OBJECT_SIZE, SHIFTED_START + offset + 0x10)


def object_bytes(seed: int, size: int) -> str:
    """probe_bytes for an object of up to 255 bytes. A larger one (a far field) is SHA-256 of
    the seed and the block number, block after block: no repeating pattern, so a read or a
    store at a wrong offset still shows."""
    if size <= 255:
        return probe_bytes(seed, size)
    blocks = (hashlib.sha256(f'{seed}:{block}'.encode()).digest() for block in range((size + 31) // 32))
    return b''.join(blocks)[:size].hex()


def field_cases(address: str, value: int | None, room: int = 0) -> list[dict]:
    """A getter of the field at offset VALUE (0 for the first-field families): rdi points at an
    object buffer of distinct bytes, so a read at any other offset or width returns another
    value; the object starts at the buffer and 16 bytes into it, with two byte patterns. The
    other arguments point into a probe buffer and are compared after the call; rax is seeded."""
    out = []
    size = object_size(max(value or 0, room))
    for case_id, seed, start in (('object_a', 3, 0), ('object_b', 101, 0), ('object_shifted', 57, SHIFTED_START)):
        case = base_case(address, case_id, 'i64')
        case['buffers'] = {'object': {'size': size, 'bytes': object_bytes(seed, size)},
                           'probe': {'size': PROBE_SIZE, 'bytes': probe_bytes(seed + 1)}}
        case['args'] = {reg: f'buf:probe+0x{8 * i:x}' for i, reg in enumerate(ARGUMENT_REGISTERS)}
        case['args']['rdi'] = f'buf:object+0x{start:x}'
        case['args']['rax'] = hex(RAX_SEED)
        case['observe_registers'] = list(ARGUMENT_REGISTERS)
        out.append(case)
    return out


FIELD_FILL = 0x5a   # no stored constant (0, 1, all bits) has this byte


def constant_setter_cases(address: str, value: int | None, room: int = 0) -> list[dict]:
    """A body that stores a fixed value in the field at offset VALUE (0 for the first-field
    families): rdi points at an object of distinct bytes whose eight bytes at the field are all
    FIELD_FILL, so the store shows in every byte it covers, and a store at another offset or of
    another width changes other bytes. rax is seeded (the body leaves it), the other arguments
    point into a probe buffer and the argument registers are compared."""
    offset = value or 0
    size = object_size(max(offset, room))
    out = []
    for case_id, seed, start in (('object_a', 9, 0), ('object_b', 151, 0), ('object_shifted', 83, SHIFTED_START)):
        pattern = bytearray.fromhex(object_bytes(seed, size))
        pattern[start + offset:start + offset + 8] = bytes([FIELD_FILL]) * 8
        case = base_case(address, case_id, 'i64')
        case['buffers'] = {'object': {'size': size, 'bytes': pattern.hex()},
                           'probe': {'size': PROBE_SIZE, 'bytes': probe_bytes(seed + 1)}}
        case['args'] = {reg: f'buf:probe+0x{8 * i:x}' for i, reg in enumerate(ARGUMENT_REGISTERS)}
        case['args']['rdi'] = f'buf:object+0x{start:x}'
        case['args']['rax'] = hex(RAX_SEED)
        case['observe_registers'] = list(ARGUMENT_REGISTERS)
        out.append(case)
    return out


def setter_cases(address: str, value: int | None, room: int = 0) -> list[dict]:
    """A setter of the field at offset VALUE (0 for the first-field setters) from rsi: rdi points
    at an object of distinct bytes, and rsi holds the bitwise complement of the eight bytes at the
    field, so a store of any width at the field changes every byte it covers and a store at any
    other offset changes other bytes. rax is seeded (a setter leaves it), the other arguments point
    into a probe buffer, and the argument registers are compared."""
    offset = value or 0
    size = object_size(max(offset, room))
    out = []
    for case_id, seed, start in (('object_a', 5, 0), ('object_b', 133, 0), ('object_shifted', 71, SHIFTED_START)):
        pattern = bytes.fromhex(object_bytes(seed, size))
        field = pattern[start + offset:start + offset + 8]
        case = base_case(address, case_id, 'i64')
        case['buffers'] = {'object': {'size': size, 'bytes': pattern.hex()},
                           'probe': {'size': PROBE_SIZE, 'bytes': probe_bytes(seed + 1)}}
        case['args'] = {reg: f'buf:probe+0x{8 * i:x}' for i, reg in enumerate(ARGUMENT_REGISTERS)}
        case['args']['rdi'] = f'buf:object+0x{start:x}'
        case['args']['rsi'] = hex(int.from_bytes(bytes(b ^ 0xff for b in field), 'little'))
        case['args']['rax'] = hex(RAX_SEED)
        case['observe_registers'] = list(ARGUMENT_REGISTERS)
        out.append(case)
    return out


RECORD_SIZE = 0x80
RECORD_PADDING = 0x10   # bytes on each side of the record, which a correct body leaves


def record_cases(address: str, value: int | None) -> list[dict]:
    """A body that clears the 15 words at rsi, stores rdi at rsi+0x78 and returns 0 in all of rax:
    rsi points into a buffer of distinct bytes with 16 bytes on each side of the record (a store
    past either end shows), rdi is a pointer, an integer with every bit set and zero, rax enters
    seeded, and the other arguments point into a probe buffer and are compared."""
    out = []
    for case_id, seed, start, owner in (('record_owner_pointer', 7, 0, 'buf:probe+0x18'),
                                        ('record_owner_all_bits', 91, 0, '0xffffffffffffffff'),
                                        ('record_owner_zero', 173, 0, '0x0'),
                                        ('record_unaligned', 29, 3, '0x0123456789abcdef')):
        size = RECORD_SIZE + 2 * RECORD_PADDING
        case = base_case(address, case_id, 'i64')
        case['buffers'] = {'record': {'size': size, 'bytes': probe_bytes(seed, size)},
                           'probe': {'size': PROBE_SIZE, 'bytes': probe_bytes(seed + 1)}}
        case['args'] = {reg: f'buf:probe+0x{8 * i:x}' for i, reg in enumerate(ARGUMENT_REGISTERS)}
        case['args']['rdi'] = owner
        case['args']['rsi'] = f'buf:record+0x{RECORD_PADDING + start:x}'
        case['args']['rax'] = hex(RAX_SEED)
        out.append(case)
    return out


COUNTER_VALUES = (0, 1, 0xff, 0x100, 0xffff, 0x10000, 0x7ffffffe, 0x7fffffff,
                  0x80000000, 0xfffffffe, 0xffffffff, 0x12345678)

def increment_cases(address: str, value: int | None) -> list[dict]:
    """DWORD increment and zero-extended result, with adjacent bytes and arithmetic edges.

    Each object has a distinct prefix and tail. Shifted starts preserve DWORD alignment;
    exact twelve-byte objects separately bound the final DWORD. No flags are compared.
    """
    out = []
    for start, seed in ((0, 11), (4, 73), (0x10, 151)):
        for count in COUNTER_VALUES:
            pattern = bytearray.fromhex(probe_bytes(seed, PROBE_SIZE))
            pattern[start + 8:start + 12] = count.to_bytes(4, 'little')
            case = base_case(address, f'counter_{count:08x}_at_{start:x}', 'i64')
            case['buffers'] = {'object': {'size': PROBE_SIZE, 'bytes': pattern.hex()},
                               'probe': {'size': PROBE_SIZE, 'bytes': probe_bytes(seed + 1)}}
            case['args'] = {reg: f'buf:probe+0x{8 * i:x}'
                            for i, reg in enumerate(ARGUMENT_REGISTERS)}
            case['args']['rdi'] = f'buf:object+0x{start:x}'
            case['args']['rax'] = hex(RAX_SEED)
            out.append(case)
    for count in (0, 0x7fffffff, 0xffffffff):
        pattern = bytearray.fromhex(probe_bytes(29, 12))
        pattern[8:12] = count.to_bytes(4, 'little')
        case = base_case(address, f'exact_object_{count:08x}', 'i64')
        case['buffers'] = {'object': {'size': 12, 'bytes': pattern.hex()}}
        case['args'] = {'rdi': 'buf:object+0x0', 'rax': hex(RAX_SEED)}
        out.append(case)
    return out



def second_argument_counter_cases(address: str, value: int | None) -> list[dict]:
    """A DWORD counter at offset K of the second argument: counted up (wrapping) and the argument
    returned, or a null second argument returned untouched.

    The object around the counter and the first argument's bytes are distinct probes, so a count
    at another offset, a write through the first argument or a missing count differs. Each case
    seeds rax, so a replacement that leaves it differs too.
    """
    out = []
    size = value + 0x10
    for count in COUNTER_VALUES:
        pattern = bytearray.fromhex(probe_bytes(41, size))
        pattern[value:value + 4] = count.to_bytes(4, 'little')
        case = base_case(address, f'counter_{count:08x}', 'i64')
        case['buffers'] = {'object': {'size': size, 'bytes': pattern.hex()},
                           'owner': {'size': PROBE_SIZE, 'bytes': probe_bytes(43)}}
        case['args'] = {'rdi': 'buf:owner+0x0', 'rsi': 'buf:object+0x0', 'rax': hex(RAX_SEED)}
        out.append(case)
    for first in ('buf:owner+0x0', '0x0'):
        case = base_case(address, f'null_object_first_{"zero" if first == "0x0" else "owner"}', 'i64')
        case['buffers'] = {'owner': {'size': PROBE_SIZE, 'bytes': probe_bytes(47)}}
        case['args'] = {'rdi': first, 'rsi': '0x0', 'rax': hex(RAX_SEED)}
        out.append(case)
    return out


XMM0_SEED = '1e1fe00f3cc3a55a8899aabbccddeeff'
XMM1_SEED = '00112233445566778899aabbccddeeff'


def returns_float_zero(address: str, value: int | None) -> list[dict]:
    """A body that zeroes xmm0 and nothing else: xmm0 and xmm1 enter seeded and are compared whole
    (vec), and the untouched-state cases check rax, memory and the argument registers."""
    vector = base_case(address, 'vector_registers', 'vec')
    vector['args'] = {'xmm0': XMM0_SEED, 'xmm1': XMM1_SEED, 'rax': hex(RAX_SEED)}
    return [vector] + untouched_state_cases(address, 'i64')


def float_field_cases(address: str, value: int | None, room: int = 0) -> list[dict]:
    """A float getter of the field at offset VALUE: each object of field_cases twice, once
    returning i64 (rax is left) and once returning vec with xmm0 and xmm1 seeded, so all of xmm0
    is compared (the load clears its upper 96 bits) and xmm1 must be left."""
    out = []
    for case in field_cases(address, value, room):
        vector = copy.deepcopy(case)
        vector['id'] += '_vector'
        vector['returns'] = 'vec'
        vector['args'].update({'xmm0': XMM0_SEED, 'xmm1': XMM1_SEED})
        out += [case, vector]
    return out


def float_setter_cases(address: str, value: int | None, room: int = 0) -> list[dict]:
    """A float setter of the field at offset VALUE from xmm0: the objects of
    setter_cases, with the low eight bytes of xmm0 the bitwise complement of the eight bytes at
    the field, so a store of 4 or 8 bytes changes every byte it covers and the width shows. Each
    runs returning i64 (rax is left) and vec (xmm0 and xmm1 are left)."""
    out = []
    for case in setter_cases(address, value, room):
        pattern = bytes.fromhex(case['buffers']['object']['bytes'])
        start = int(case['args']['rdi'].split('+')[1], 16) + (value or 0)
        low = bytes(b ^ 0xff for b in pattern[start:start + 8])
        case['args']['xmm0'] = (low + bytes.fromhex(XMM0_SEED)[8:]).hex()
        case['args']['xmm1'] = XMM1_SEED
        vector = copy.deepcopy(case)
        vector['id'] += '_vector'
        vector['returns'] = 'vec'
        out += [case, vector]
    return out


NEGATIVE_FILL = 0xc3   # a field of these bytes is negative at any width
POSITIVE_FILL = 0x3c   # and of these, positive


def signed_field_cases(address: str, value: int | None) -> list[dict]:
    """A sign-extending getter of the field at offset VALUE: the objects of field_cases, with the
    eight bytes at the field all NEGATIVE_FILL in the first and all POSITIVE_FILL in the second,
    so a getter that zero-extends, or sign-extends into all of rax, fails the first."""
    out = field_cases(address, value)
    for case, fill in zip(out, (NEGATIVE_FILL, POSITIVE_FILL)):
        pattern = bytearray.fromhex(case['buffers']['object']['bytes'])
        start = int(case['args']['rdi'].split('+')[1], 16) + (value or 0)
        pattern[start:start + 8] = bytes([fill]) * 8
        case['buffers']['object']['bytes'] = pattern.hex()
    return out


def bool_field_cases(address: str, value: int | None, room: int = 0) -> list[dict]:
    """A bool getter (`mov al, [rdi+K]`): the objects of field_cases, compared on al alone (the
    rest of rax keeps the seeded caller's value)."""
    out = field_cases(address, value, room)
    for case in out:
        case['returns'] = 'i8'
    return out


CASES = {
    'increments_dword_field': increment_cases,
    'counts_up_dword_of_second_argument': second_argument_counter_cases,
    'returns_nothing': returns_nothing,
    'returns_zero': returns_a_value,
    'returns_constant': returns_a_value,
    'matches_sixteen_byte_key': key_cases,
    'counts_list_nodes': list_length_cases,
    'reads_nth_list_node_dword': list_lookup_cases,
    'reads_qword_field': field_cases,
    'reads_dword_field': field_cases,
    'stores_constant_in_first_dword_returning_object': first_field_store_cases,
    'reads_dword_through_pointer_at_8': through_pointer_cases,
    'reads_qword_through_pointer_at_8': through_pointer_cases,
    'address_through_pointer_at_8': through_pointer_cases,
    'returns_all_bits': returns_a_value,
    'resets_first_qword_returning_object': setter_cases,
    'adjusts_pointer_at_8_unless_null': part_pointer_cases,
    'reads_wide_string_text_at_0x30': wide_string_cases,
    'writes_top_four_bits_of_first_dword': bit_field_cases,
    'writes_low_ten_bits_of_first_dword': bit_field_cases,
    'packs_first_dword_from_two_bit_fields': bit_field_cases,
    'reads_word_field': field_cases,
    'reads_byte_field': field_cases,
    'field_address': field_cases,
    'reads_first_qword': field_cases,
    'reads_first_dword': field_cases,
    'reads_float_field': float_field_cases,
    'writes_float_field': float_setter_cases,
    'reads_signed_word_field': signed_field_cases,
    'reads_signed_byte_field': signed_field_cases,
    'reads_bool_field': bool_field_cases,
    'writes_qword_field': setter_cases,
    'writes_wide_string_at_0x28_to_sink': lambda address, value: sink_cases(address, 'writes_wide_string_at_0x28_to_sink'),
    'writes_wide_string_through_0x20_to_sink': lambda address, value: sink_cases(address, 'writes_wide_string_through_0x20_to_sink'),
    'writes_text_at_0x20_to_sink': lambda address, value: sink_cases(address, 'writes_text_at_0x20_to_sink'),
    'toggles_flag_at_8_through_first_virtual': lambda address, value: toggle_cases(address, 8),
    'toggles_flag_at_0x20_through_first_virtual': lambda address, value: toggle_cases(address, 0x20),
    'resets_wide_string_at_8': lambda address, value: reset_cases(address, 8),
    'resets_wide_string_at_0x10': lambda address, value: reset_cases(address, 0x10),
    'tail_calls_slot_0_of_nth_node_at_0x30': lambda address, value: nth_node_cases(address),
    'calls_0x78_stores_dword_at_0x20_calls_0xa8': lambda address, value: restart_cases(address),
    'flushes_pending_through_member_at_0x40': lambda address, value: flush_cases(address),
    'tail_calls_0x68_of_what_0x38_returns': lambda address, value: returned_object_cases(address),
    'erases_subtree_with_wide_string_at_0x28': lambda address, value: tree_cases(address, True),
    'writes_dword_field': setter_cases,
    'writes_word_field': setter_cases,
    'writes_byte_field': setter_cases,
    'writes_first_qword': setter_cases,
    'writes_first_dword': setter_cases,
    'stores_one_in_byte_field': constant_setter_cases,
    'clears_byte_field': constant_setter_cases,
    'clears_qword_field': constant_setter_cases,
    'clears_dword_field': constant_setter_cases,
    'stores_one_in_dword_field': constant_setter_cases,
    'stores_all_bits_in_dword_field': constant_setter_cases,
    'clears_first_qword': constant_setter_cases,
    'clears_first_dword': constant_setter_cases,
    'clears_first_byte': constant_setter_cases,
    'returns_first_argument': returns_a_value,
    'atomically_increments_dword_at_8': count_cases,
    'reads_pointer_without_low_bit': tagged_pointer_cases,
    'clears_first_two_qwords': setter_cases,
    'clears_first_four_qwords': setter_cases,
    'clears_two_qwords_and_a_dword': setter_cases,
    'returns_second_argument': returns_a_value,
    'returns_float_zero': returns_float_zero,
    'zeroes_record_and_stores_first_argument': record_cases,
}

# Deliberately wrong replacements (test/family_mutants.c) every member's cases must catch.
MUTANTS = {
    'counts_up_dword_of_second_argument': ['bb_mutant_does_nothing', 'bb_mutant_returns_zero',
                                                  'bb_mutant_returns_second_argument'],
    'increments_dword_field': ['bb_mutant_does_nothing', 'bb_mutant_returns_zero',
                               'bb_mutant_writes_first_argument'],
    'returns_nothing': ['bb_mutant_writes_first_argument', 'bb_mutant_returns_zero',
                        'bb_mutant_clobbers_second_argument'],
    'returns_zero': ['bb_mutant_does_nothing', 'bb_mutant_returns_one', 'bb_mutant_returns_zero_clobbers_second_argument'],
    # A constant family's mutants include the neighbouring value's replacement (tools/family_verify.py);
    # returns_one or returns_zero would be correct for the members whose constant is 1 or 0.
    'returns_constant': ['bb_mutant_does_nothing', 'bb_mutant_returns_first_argument',
                         'bb_mutant_clobbers_second_argument'],
    # Key match and list walks: the size check, the zero-key rule, one node off, the first node
    # skipped.
    'matches_sixteen_byte_key': ['bb_mutant_returns_zero', 'bb_mutant_returns_one',
                                 'bb_mutant_key_ignores_size', 'bb_mutant_key_compares_both_halves'],
    'counts_list_nodes': ['bb_mutant_does_nothing', 'bb_mutant_returns_one', 'bb_mutant_counts_from_second_node'],
    'reads_nth_list_node_dword': ['bb_mutant_does_nothing', 'bb_mutant_returns_zero', 'bb_mutant_reads_next_list_node'],
    # Field getters: the neighbouring offset's replacement is the off-by-offset mutant.
    'reads_qword_field': ['bb_mutant_does_nothing', 'bb_mutant_returns_first_argument'],
    'reads_dword_field': ['bb_mutant_does_nothing', 'bb_mutant_returns_first_argument'],
    # Constructors, reads through the pointer at +8 and small records: the neighbouring value's
    # replacement, a missing store, the wrong return, the text always inline, a whole-dword store.
    'stores_constant_in_first_dword_returning_object': ['bb_mutant_does_nothing', 'bb_mutant_returns_first_argument',
                                                        'bb_mutant_returns_zero'],
    'reads_dword_through_pointer_at_8': ['bb_mutant_does_nothing', 'bb_mutant_returns_first_argument'],
    'reads_qword_through_pointer_at_8': ['bb_mutant_does_nothing', 'bb_mutant_returns_first_argument'],
    'address_through_pointer_at_8': ['bb_mutant_does_nothing', 'bb_mutant_returns_first_argument'],
    'returns_all_bits': ['bb_mutant_does_nothing', 'bb_mutant_returns_zero', 'bb_mutant_returns_one',
                         'bb_mutant_returns_low_all_bits'],
    'resets_first_qword_returning_object': ['bb_mutant_does_nothing', 'bb_mutant_returns_first_argument',
                                            'bb_mutant_returns_zero'],
    'adjusts_pointer_at_8_unless_null': ['bb_mutant_does_nothing', 'bb_mutant_returns_zero',
                                         'bb_mutant_returns_first_argument'],
    'reads_wide_string_text_at_0x30': ['bb_mutant_does_nothing', 'bb_mutant_returns_zero',
                                       'bb_mutant_wide_string_text_inline'],
    'writes_top_four_bits_of_first_dword': ['bb_mutant_does_nothing', 'bb_mutant_writes_first_dword'],
    'writes_low_ten_bits_of_first_dword': ['bb_mutant_does_nothing', 'bb_mutant_writes_first_dword'],
    'packs_first_dword_from_two_bit_fields': ['bb_mutant_does_nothing', 'bb_mutant_writes_first_dword'],
    'reads_word_field': ['bb_mutant_does_nothing', 'bb_mutant_returns_first_argument'],
    'reads_byte_field': ['bb_mutant_does_nothing', 'bb_mutant_returns_first_argument'],
    'field_address': ['bb_mutant_does_nothing', 'bb_mutant_returns_first_argument'],
    'reads_first_qword': ['bb_mutant_does_nothing', 'bb_mutant_returns_first_argument',
                          'bb_mutant_reads_first_dword'],
    'reads_first_dword': ['bb_mutant_does_nothing', 'bb_mutant_returns_first_argument',
                          'bb_mutant_reads_first_qword'],
    # Float and sign-extending field getters and setters: the neighbouring offset's replacement
    # reads or stores at the wrong place.
    'reads_float_field': ['bb_mutant_does_nothing', 'bb_mutant_returns_zero', 'bb_mutant_returns_float_one',
                          'bb_mutant_zeroes_low_float_only'],
    'writes_float_field': ['bb_mutant_does_nothing', 'bb_mutant_returns_zero', 'bb_mutant_writes_first_argument',
                           'bb_mutant_zeroes_xmm0_and_xmm1'],
    'reads_signed_word_field': ['bb_mutant_does_nothing', 'bb_mutant_returns_first_argument'],
    'reads_signed_byte_field': ['bb_mutant_does_nothing', 'bb_mutant_returns_first_argument'],
    'reads_bool_field': ['bb_mutant_does_nothing', 'bb_mutant_returns_first_argument'],
    # Setters: for the four {d8} families the neighbouring offset's replacement stores at the wrong
    # place; store-then-clear-eax shows a setter must leave rax.
    'writes_qword_field': ['bb_mutant_does_nothing', 'bb_mutant_writes_first_argument', 'bb_mutant_returns_zero'],
    # Records that call virtual functions: no call, and the one rule each family keeps (the heap
    # text, the value, the state check, the free) left out.
    'writes_wide_string_at_0x28_to_sink': ['bb_mutant_does_nothing', 'bb_mutant_returns_zero', 'bb_mutant_sink_gets_inline_text_at_0x28',
        'bb_mutant_wide_string_at_0x28_write_read_after_value', 'bb_mutant_wide_string_at_0x28_text_read_after_value'],
    'writes_wide_string_through_0x20_to_sink': ['bb_mutant_does_nothing', 'bb_mutant_returns_zero', 'bb_mutant_sink_gets_inline_text_through_0x20',
        'bb_mutant_wide_string_through_0x20_write_read_after_value', 'bb_mutant_wide_string_through_0x20_text_read_after_value'],
    'writes_text_at_0x20_to_sink': ['bb_mutant_does_nothing', 'bb_mutant_returns_zero', 'bb_mutant_sink_gets_text_without_value',
        'bb_mutant_text_at_0x20_write_read_after_value', 'bb_mutant_text_at_0x20_text_read_after_value'],
    'toggles_flag_at_8_through_first_virtual': ['bb_mutant_does_nothing', 'bb_mutant_returns_zero', 'bb_mutant_toggle_at_8_ignores_state'],
    'toggles_flag_at_0x20_through_first_virtual': ['bb_mutant_does_nothing', 'bb_mutant_returns_zero', 'bb_mutant_toggle_at_0x20_ignores_state'],
    'resets_wide_string_at_8': ['bb_mutant_does_nothing', 'bb_mutant_returns_zero', 'bb_mutant_resets_wide_string_at_8_without_free'],
    'resets_wide_string_at_0x10': ['bb_mutant_does_nothing', 'bb_mutant_returns_zero', 'bb_mutant_resets_wide_string_at_0x10_without_free'],
    'tail_calls_slot_0_of_nth_node_at_0x30': ['bb_mutant_does_nothing', 'bb_mutant_returns_zero', 'bb_mutant_calls_node_after_the_nth'],
    'calls_0x78_stores_dword_at_0x20_calls_0xa8': ['bb_mutant_does_nothing', 'bb_mutant_returns_zero', 'bb_mutant_restarts_without_storing_dword'],
    'flushes_pending_through_member_at_0x40': ['bb_mutant_does_nothing', 'bb_mutant_returns_zero', 'bb_mutant_flushes_while_flushing',
        'bb_mutant_flushes_through_table_read_before_prepare', 'bb_mutant_flushes_with_flags_read_before_calls'],
    'tail_calls_0x68_of_what_0x38_returns': ['bb_mutant_does_nothing', 'bb_mutant_returns_zero', 'bb_mutant_calls_0x68_of_object_itself'],
    'erases_subtree_with_wide_string_at_0x28': ['bb_mutant_does_nothing', 'bb_mutant_returns_zero', 'bb_mutant_erases_nodes_without_their_strings',
        'bb_mutant_erases_left_spine_only'],
    'writes_dword_field': ['bb_mutant_does_nothing', 'bb_mutant_writes_first_argument', 'bb_mutant_returns_zero'],
    'writes_word_field': ['bb_mutant_does_nothing', 'bb_mutant_writes_first_argument', 'bb_mutant_returns_zero'],
    'writes_byte_field': ['bb_mutant_does_nothing', 'bb_mutant_writes_first_argument', 'bb_mutant_returns_zero'],
    'writes_first_qword': ['bb_mutant_does_nothing', 'bb_mutant_writes_first_dword', 'bb_mutant_returns_zero',
                           'bb_mutant_writes_first_qword_clears_eax'],
    'writes_first_dword': ['bb_mutant_does_nothing', 'bb_mutant_writes_first_qword', 'bb_mutant_returns_zero'],
    # Constant setters: the neighbouring offset's replacement stores at the wrong place; the
    # first-field ones also meet a store of the other constant or of the wrong width.
    'stores_one_in_byte_field': ['bb_mutant_does_nothing', 'bb_mutant_writes_first_argument', 'bb_mutant_returns_zero'],
    'clears_byte_field': ['bb_mutant_does_nothing', 'bb_mutant_writes_first_argument', 'bb_mutant_returns_zero'],
    'clears_qword_field': ['bb_mutant_does_nothing', 'bb_mutant_writes_first_argument', 'bb_mutant_returns_zero'],
    'clears_dword_field': ['bb_mutant_does_nothing', 'bb_mutant_writes_first_argument', 'bb_mutant_returns_zero'],
    'stores_one_in_dword_field': ['bb_mutant_does_nothing', 'bb_mutant_writes_first_argument', 'bb_mutant_returns_zero'],
    'stores_all_bits_in_dword_field': ['bb_mutant_does_nothing', 'bb_mutant_writes_first_argument', 'bb_mutant_returns_zero'],
    'clears_first_qword': ['bb_mutant_does_nothing', 'bb_mutant_returns_zero', 'bb_mutant_clears_first_dword'],
    'clears_first_dword': ['bb_mutant_does_nothing', 'bb_mutant_returns_zero', 'bb_mutant_clears_first_qword',
                           'bb_mutant_clears_first_byte'],
    'clears_first_byte': ['bb_mutant_does_nothing', 'bb_mutant_returns_zero', 'bb_mutant_stores_one_in_first_byte',
                          'bb_mutant_clears_first_dword'],
    'returns_first_argument': ['bb_mutant_does_nothing', 'bb_mutant_returns_zero', 'bb_mutant_returns_second_argument'],
    # Small records: the count's new value or a 64-bit increment; clears that miss or pass the
    # record's end.
    'atomically_increments_dword_at_8': ['bb_mutant_does_nothing', 'bb_mutant_returns_zero',
                                         'bb_mutant_increment_returns_new_count',
                                         'bb_mutant_increments_qword_at_8'],
    'reads_pointer_without_low_bit': ['bb_mutant_does_nothing', 'bb_mutant_returns_first_argument'],
    'clears_first_two_qwords': ['bb_mutant_does_nothing', 'bb_mutant_returns_zero', 'bb_mutant_clears_first_8_bytes',
                                'bb_mutant_clears_first_24_bytes'],
    'clears_first_four_qwords': ['bb_mutant_does_nothing', 'bb_mutant_returns_zero', 'bb_mutant_clears_first_24_bytes'],
    'clears_two_qwords_and_a_dword': ['bb_mutant_does_nothing', 'bb_mutant_returns_zero',
                                      'bb_mutant_clears_first_16_bytes', 'bb_mutant_clears_first_24_bytes'],
    'returns_second_argument': ['bb_mutant_does_nothing', 'bb_mutant_returns_zero', 'bb_mutant_returns_first_argument'],
    'returns_float_zero': ['bb_mutant_does_nothing', 'bb_mutant_returns_zero', 'bb_mutant_returns_float_one',
                           'bb_mutant_zeroes_low_float_only', 'bb_mutant_zeroes_xmm0_and_xmm1'],
    'zeroes_record_and_stores_first_argument': ['bb_mutant_does_nothing', 'bb_mutant_returns_zero', 'bb_mutant_record_last_word_left',
                                                'bb_mutant_record_owner_is_record', 'bb_mutant_record_returns_owner'],
}


# Records that call virtual functions (game/leaf/virtual_records.cpp): every slot of every fake
# table is a stub at its own address returning its own value, so a call through the wrong slot or
# the wrong object is a different call.
RECORD_STUB_BASE = 0x00502000
RECORD_TABLE_STRIDE = 0x400
RECORD_TABLE_SLOTS = 0x20
WIDE_HEAP_CAPACITY = 8
WIDE_CAPACITIES = (7, 8, 1 << 63)   # inline, the smallest heap one, and one that is negative signed


def record_stub(table: int, slot: int) -> str:
    return f'0x{RECORD_STUB_BASE + RECORD_TABLE_STRIDE * table + 0x10 * slot:08x}'


def stub_slots(case: dict, name: str, table: int, size: int, slots: range, stub_fields,
               attach: str | None = None) -> None:
    """Buffer NAME_table (SIZE bytes): a virtual table whose slots at the byte offsets SLOTS hold
    stubs; the k-th stub gets stub_fields(k, offset) (argc, ret, writes). ATTACH ('buffer+0xN') is
    where the table pointer goes; without it the table is only the buffer, for a callback to store."""
    case['buffers'][f'{name}_table'] = {'size': size}
    if attach:
        case['memory'].append({'addr': f'buf:{attach}', 'pointer': f'{name}_table'})
    for k, offset in enumerate(slots):
        stub = record_stub(table, k)
        case['memory'].append({'addr': f'buf:{name}_table+0x{offset:x}', 'guest': stub})
        case['stubs'].append({'address': stub, **stub_fields(k, offset)})


def stubbed_table(case: dict, name: str, table: int, seed: int, argc: dict[int, int],
                  returns: dict[int, int] | None = None, attach: bool = True) -> None:
    """Buffer NAME gets a table of stubs at +0: slot offset K's stub compares argc[K] arguments
    (1 for the rest) and returns returns[K] (else its own value). Unattached, the table is only
    buffer NAME_table, for a callback to store."""
    def fields(k: int, offset: int) -> dict:
        return {'argc': argc.get(offset, 1), 'ret': (returns or {}).get(offset, seed << 32 | table << 8 | k)}
    stub_slots(case, name, table, 8 * RECORD_TABLE_SLOTS, range(0, 8 * RECORD_TABLE_SLOTS, 8), fields,
               f'{name}+0x0' if attach else None)


def wide_string_bytes(seed: int, capacity: int, size: int = 0x20) -> bytearray:
    """SIZE probe bytes whose wide string at 0 has CAPACITY (its size distinct bytes)."""
    pattern = bytearray.fromhex(probe_bytes(seed, size))
    pattern[0x18:0x20] = capacity.to_bytes(8, 'little')
    return pattern


SINK_WRITE = 0x90
RECORD_VALUE = 0x60


def sink_case(address: str, family: str, case_id: str, seed: int, capacity: int) -> dict:
    """A record and a sink, each with its own table of stubs: the record's slot 0x60 returns a
    value, and the sink's slot 0x90 (compared: sink, text, value) returns the result. The text is
    a wide string's (inline below capacity 8, else a heap buffer) or a plain pointer."""
    case = base_case(address, case_id, 'i64')
    record = bytearray.fromhex(probe_bytes(seed, 0x60))
    case['buffers'] = {'sink': {'size': PROBE_SIZE, 'bytes': probe_bytes(seed + 1)},
                       'heap': {'size': PROBE_SIZE, 'bytes': probe_bytes(seed + 2)}}
    heap = capacity >= WIDE_HEAP_CAPACITY
    if family == 'writes_wide_string_at_0x28_to_sink':
        record[0x28:0x48] = wide_string_bytes(seed + 3, capacity)
        if heap:
            case['memory'].append({'addr': 'buf:record+0x28', 'pointer': 'heap'})
    elif family == 'writes_wide_string_through_0x20_to_sink':
        case['buffers']['string'] = {'size': 0x28, 'bytes': (bytes(8) + wide_string_bytes(seed + 3, capacity)).hex()}
        case['memory'].append({'addr': 'buf:record+0x20', 'pointer': 'string'})
        if heap:
            case['memory'].append({'addr': 'buf:string+0x8', 'pointer': 'heap'})
    else:
        case['memory'].append({'addr': 'buf:record+0x20', 'pointer': 'heap'})
    case['buffers']['record'] = {'size': 0x60, 'bytes': record.hex()}
    stubbed_table(case, 'record', 0, seed, {RECORD_VALUE: 1})
    stubbed_table(case, 'sink', 1, seed, {SINK_WRITE: 3})
    for i, reg in enumerate(ARGUMENT_REGISTERS[2:]):
        case['args'][reg] = hex((seed * 0x9e3779b97f4a7c15 + 0x0123456789abcdef * (i + 1)) & (2**64 - 1))
    case['args'].update({'rdi': 'buf:record', 'rsi': 'buf:sink', 'rax': hex(RAX_SEED)})
    return case


def callback_rewrite_case(address: str, family: str, seed: int, capacity: int) -> dict:
    """The record is its own sink, and its value callback (slot 0x60) swaps the record's table for
    another and points the text somewhere else: the write function and the text read before the
    call are the ones passed on, so a member that reads either again after the call differs."""
    case = sink_case(address, family, f'callback_rewrites_{capacity:x}_{seed}', seed, capacity)
    case['args']['rsi'] = 'buf:record'
    del case['buffers']['sink'], case['buffers']['sink_table']
    case['memory'] = [m for m in case['memory'] if not m['addr'].startswith('buf:sink')]
    case['stubs'] = [s for s in case['stubs'] if int(s['address'], 16) < RECORD_STUB_BASE + RECORD_TABLE_STRIDE]
    for stub in case['stubs']:
        if stub['address'] == record_stub(0, SINK_WRITE // 8):
            stub['argc'] = 3
    stubbed_table(case, 'swapped', 2, seed, {RECORD_VALUE: 1, SINK_WRITE: 3}, attach=False)
    case['buffers']['moved'] = {'size': PROBE_SIZE, 'bytes': probe_bytes(seed + 5)}
    writes = [{'arg': 0, 'offset': 0, 'pointer': 'swapped_table'}]
    if family == 'writes_wide_string_through_0x20_to_sink':
        case['buffers']['moved_string'] = {'size': 0x28, 'bytes': (bytes(8) + wide_string_bytes(seed + 6, capacity)).hex()}
        case['memory'].append({'addr': 'buf:moved_string+0x8', 'pointer': 'moved'})
        writes.append({'arg': 0, 'offset': 0x20, 'pointer': 'moved_string'})
    else:
        writes.append({'arg': 0, 'offset': 0x28 if family == 'writes_wide_string_at_0x28_to_sink' else 0x20,
                       'pointer': 'moved'})
    for stub in case['stubs']:
        if stub['address'] == record_stub(0, RECORD_VALUE // 8):
            stub['writes'] = writes
    return case


def sink_cases(address: str, family: str) -> list[dict]:
    """Two seeds; the wide strings at each capacity of WIDE_CAPACITIES; and per seed a value
    callback that rewrites the write function and the text (heap text, so its pointer is read)."""
    rewrites = [callback_rewrite_case(address, family, seed, WIDE_HEAP_CAPACITY) for seed in (19, 113)]
    if family == 'writes_text_at_0x20_to_sink':
        return [sink_case(address, family, f'text_{seed}', seed, 0) for seed in (19, 113)] + rewrites
    return [sink_case(address, family, f'capacity_{capacity:x}_{seed}', seed, capacity)
            for seed in (19, 113) for capacity in WIDE_CAPACITIES] + rewrites


def toggle_case(address: str, state_at: int, case_id: str, on: int, state: int, result: int) -> dict:
    """Switch ON (the second argument) with the state byte STATE; slot 0 returns RESULT (compared:
    the object and the second argument)."""
    case = base_case(address, case_id, 'i64')
    pattern = bytearray.fromhex(probe_bytes(29 + state_at))
    pattern[state_at] = state
    case['buffers'] = {'object': {'size': PROBE_SIZE, 'bytes': pattern.hex()}}
    stubbed_table(case, 'object', 0, 29, {0: 2}, {0: result})
    case['args'] = {'rdi': 'buf:object', 'rsi': hex(on), 'rdx': '0x7fffffffffffffff', 'rax': hex(RAX_SEED)}
    return case


def toggle_cases(address: str, state_at: int) -> list[dict]:
    """On from off (and with only upper bits in rsi: still on, passed whole), on when already on
    (no call), on refused (a result with low bits: returned, state kept), a result with only upper
    bits (success: 0), off from on and from off (off always calls), and off refused."""
    return [toggle_case(address, state_at, 'on', 1, 0, 0),
            toggle_case(address, state_at, 'on_upper_bits', 1 << 32, 0, 0),
            toggle_case(address, state_at, 'already_on', 1, 1, 0),
            toggle_case(address, state_at, 'on_refused', 1, 0, 0x500000005),
            toggle_case(address, state_at, 'on_result_upper_bits', 1, 0, 0x500000000),
            toggle_case(address, state_at, 'off', 0, 1, 0),
            toggle_case(address, state_at, 'already_off', 0, 0, 0),
            toggle_case(address, state_at, 'off_refused', 0, 1, 9)]


FREE_SLOT = 0x70


def reset_case(address: str, string_at: int, case_id: str, seed: int, capacity: int) -> dict:
    """A wide string at STRING_AT with CAPACITY and its allocator after it (a table of stubs; slot
    0x70 compares the allocator and the heap text). Compared as void: memory and the calls."""
    case = base_case(address, case_id, 'void')
    pattern = bytearray.fromhex(probe_bytes(seed, 0x60))
    pattern[string_at:string_at + 0x20] = wide_string_bytes(seed + 1, capacity)
    case['buffers'] = {'object': {'size': 0x60, 'bytes': pattern.hex()},
                       'allocator': {'size': PROBE_SIZE, 'bytes': probe_bytes(seed + 2)},
                       'heap': {'size': PROBE_SIZE, 'bytes': probe_bytes(seed + 3)}}
    case['memory'].append({'addr': f'buf:object+0x{string_at + 0x20:x}', 'pointer': 'allocator'})
    if capacity >= WIDE_HEAP_CAPACITY:
        case['memory'].append({'addr': f'buf:object+0x{string_at:x}', 'pointer': 'heap'})
    stubbed_table(case, 'allocator', 0, seed, {FREE_SLOT: 2})
    case['args'] = {'rdi': 'buf:object', 'rax': hex(RAX_SEED)}
    return case


def reset_cases(address: str, string_at: int) -> list[dict]:
    return [reset_case(address, string_at, f'capacity_{capacity:x}', 37, capacity) for capacity in WIDE_CAPACITIES]


LIST_NODES = 3
NODE_TABLE_SLOTS = 4     # a node's table: slot 0 and its neighbours (the harness takes 64 stubs)
ARGUMENT_SEEDS = (0x0123456789abcdef, 0xfedcba9876543210, 0x00ff00ff00ff00ff, 0x8000000000000081)


def seeded_arguments(case: dict, seed: int) -> None:
    """rdx..r9 hold distinct integers."""
    for i, reg in enumerate(ARGUMENT_REGISTERS[2:]):
        case['args'][reg] = hex((seed * 0x9e3779b97f4a7c15 + ARGUMENT_SEEDS[i]) & (2**64 - 1))


def nth_node_case(address: str, case_id: str, index: int, nodes: int = LIST_NODES) -> dict:
    """A list of NODES nodes at +0x30 (each with its own small table of stubs comparing six
    arguments, so the wrong node is a different call) and the index INDEX in rsi."""
    case = base_case(address, case_id, 'i64')
    case['buffers'] = {'object': {'size': 0x40, 'bytes': probe_bytes(41, 0x40)}}
    for n in range(nodes):
        case['buffers'][f'node{n}'] = {'size': 0x18, 'bytes': probe_bytes(43 + n, 0x18)}
        case['memory'].append({'addr': 'buf:object+0x30' if n == 0 else f'buf:node{n - 1}+0x10',
                               'pointer': f'node{n}'})
        case['buffers'][f'node{n}_table'] = {'size': 8 * NODE_TABLE_SLOTS}
        case['memory'].append({'addr': f'buf:node{n}+0x0', 'pointer': f'node{n}_table'})
        for slot in range(NODE_TABLE_SLOTS):
            case['memory'].append({'addr': f'buf:node{n}_table+0x{8 * slot:x}', 'guest': record_stub(n, slot)})
            case['stubs'].append({'address': record_stub(n, slot), 'argc': 6, 'ret': 41 << 32 | n << 8 | slot})
    if nodes:
        case['memory'].append({'addr': f'buf:node{nodes - 1}+0x10', 'bytes': '00' * 8})
    else:
        case['memory'].append({'addr': 'buf:object+0x30', 'bytes': '00' * 8})
    seeded_arguments(case, 41)
    case['args'].update({'rdi': 'buf:object', 'rsi': hex(index), 'rax': hex(RAX_SEED)})
    return case


def nth_node_cases(address: str) -> list[dict]:
    """Each node, one past the end and the largest index (0), only upper bits besides the index
    (32 bits), and an empty list."""
    return ([nth_node_case(address, f'node_{i}', i) for i in range(LIST_NODES + 1)]
            + [nth_node_case(address, 'index_all_bits', 0xffffffff),
               nth_node_case(address, 'index_upper_bits', 1 << 32 | 1),
               nth_node_case(address, 'empty', 0, nodes=0)])


def own_table_case(address: str, case_id: str, seed: int, argc: dict[int, int], returns: str = 'i64',
                   size: int = 0x40) -> dict:
    """An object with a table of stubs at +0 and seeded argument registers."""
    case = base_case(address, case_id, returns)
    case['buffers'] = {'object': {'size': size, 'bytes': probe_bytes(seed, size)}}
    stubbed_table(case, 'object', 0, seed, argc)
    seeded_arguments(case, seed)
    case['args'].update({'rdi': 'buf:object', 'rsi': hex(seed * 0x1000193 | 1 << 40), 'rax': hex(RAX_SEED)})
    return case


def restart_cases(address: str) -> list[dict]:
    """Slots 0x78 (two arguments) and 0xa8 (one); the dword at +0x20 and the byte at +8 change."""
    return [own_table_case(address, f'seed_{seed}', seed, {0x78: 2, 0xa8: 1}) for seed in (53, 157)]


PENDING_HAS_WORK = 1
PENDING_FLUSHING = 2


def flush_case(address: str, case_id: str, flags: int = PENDING_HAS_WORK, count: int = 5,
               holder: bool = True, pending: bool = True) -> dict:
    """The object's +0x40 points at a holder whose first qword points at the pending object
    (FLAGS at +0xc, COUNT at +0x10, a table of stubs: 0x18 and 0x20 compare two arguments)."""
    case = base_case(address, case_id, 'void')
    case['buffers'] = {'object': {'size': 0x48, 'bytes': probe_bytes(59, 0x48)},
                       'holder': {'size': 8, 'bytes': probe_bytes(61, 8)}}
    pattern = bytearray.fromhex(probe_bytes(67, 0x18))
    pattern[0xc] = flags
    pattern[0x10:0x14] = count.to_bytes(4, 'little')
    case['buffers']['pending'] = {'size': 0x18, 'bytes': pattern.hex()}
    stubbed_table(case, 'pending', 0, 59, {0x18: 2, 0x20: 2})
    case['memory'].append({'addr': 'buf:object+0x40', 'pointer': 'holder'} if holder
                          else {'addr': 'buf:object+0x40', 'bytes': '00' * 8})
    case['memory'].append({'addr': 'buf:holder+0x0', 'pointer': 'pending'} if pending
                          else {'addr': 'buf:holder+0x0', 'bytes': '00' * 8})
    seeded_arguments(case, 59)
    case['args'].update({'rdi': 'buf:object', 'rsi': '0x8877665544332211', 'rax': hex(RAX_SEED)})
    return case


PENDING_REWRITTEN_FLAGS = 0xb5      # bit 1 clear, others mixed


def flush_rewrite_case(address: str, case_id: str, by_prepare: bool) -> dict:
    """The prepare callback (slot 0x18) swaps the pending object's table, so flush (slot 0x20) is
    the new table's; and the prepare or the flush callback rewrites the flags, which the member
    reads again to clear bit 1. A member that keeps the table or the flags from before the calls
    differs."""
    case = flush_case(address, case_id)
    stubbed_table(case, 'swapped', 1, 61, {0x18: 2, 0x20: 2}, attach=False)
    flags = {'arg': 0, 'offset': 0xc, 'bytes': f'{PENDING_REWRITTEN_FLAGS:02x}'}
    prepare, flush = record_stub(0, 0x18 // 8), record_stub(1, 0x20 // 8)
    for stub in case['stubs']:
        if stub['address'] == prepare:
            stub['writes'] = [{'arg': 0, 'offset': 0, 'pointer': 'swapped_table'}] + ([flags] if by_prepare else [])
        elif stub['address'] == flush and not by_prepare:
            stub['writes'] = [flags]
    return case


def flush_cases(address: str) -> list[dict]:
    """A flush (bit 0 alone, and every other flag bit but 1 set), and each reason not to: no
    holder, no pending object, no work bit, count 0, already flushing; and callbacks that swap
    the table and rewrite the flags (in the prepare, and in the flush)."""
    return [flush_rewrite_case(address, 'prepare_rewrites', True),
            flush_rewrite_case(address, 'flush_rewrites_flags', False),
            flush_case(address, 'flush'),
            flush_case(address, 'flush_other_flags', flags=0xfd, count=0x80000000),
            flush_case(address, 'no_holder', holder=False),
            flush_case(address, 'no_pending', pending=False),
            flush_case(address, 'no_work', flags=0xfc),
            flush_case(address, 'count_zero', count=0),
            flush_case(address, 'already_flushing', flags=PENDING_HAS_WORK | PENDING_FLUSHING)]


def returned_object_cases(address: str) -> list[dict]:
    """Slot 0x38 of the object (two arguments) returns another object with its own table; its
    slot 0x68 compares two arguments."""
    out = []
    for seed in (71, 163):
        case = own_table_case(address, f'seed_{seed}', seed, {0x38: 2})
        case['buffers']['inner'] = {'size': PROBE_SIZE, 'bytes': probe_bytes(seed + 1)}
        stubbed_table(case, 'inner', 1, seed, {0x68: 2})
        for stub in case['stubs']:
            if stub['address'] == record_stub(0, 0x38 // 8):
                stub['ret'] = 'buf:inner'
        out.append(case)
    return out


# Tree erases: a tree of five nodes (n0 over n1 and n2, n1's right child n3, n2's left child n4)
# and the nil node. The allocator's slot 0x70 compares the allocator and the node, so the order
# of the frees shows.
TREE_NODES = {'n0': ('n1', 'n2'), 'n1': ('nil', 'n3'), 'n2': ('n4', 'nil'), 'n3': ('nil', 'nil'),
              'n4': ('nil', 'nil')}
TREE_NODE_SIZE = 0x50
NODE_IS_NIL = 0x19
NODE_STRING = 0x28
NODE_CAPACITIES = {'n0': 7, 'n1': 8, 'n2': 1 << 63, 'n3': 7, 'n4': 8}


def tree_case(address: str, case_id: str, start: str, strings: bool) -> dict:
    """Erase from node START; with STRINGS each node holds a wide string at +0x28 (capacities
    from NODE_CAPACITIES, the heap ones pointing at their own text) with a second allocator
    after it. Compared as void: the frees, in order."""
    case = base_case(address, case_id, 'void')
    case['buffers'] = {'tree': {'size': 0x20, 'bytes': probe_bytes(73, 0x20)},
                       'alloc': {'size': PROBE_SIZE, 'bytes': probe_bytes(79)}}
    nil = bytearray.fromhex(probe_bytes(83, TREE_NODE_SIZE))
    nil[NODE_IS_NIL] = 1
    case['buffers']['nil'] = {'size': TREE_NODE_SIZE, 'bytes': nil.hex()}
    for i, (node, (left, right)) in enumerate(TREE_NODES.items()):
        pattern = bytearray.fromhex(probe_bytes(89 + i, TREE_NODE_SIZE))
        pattern[NODE_IS_NIL] = 0
        if strings:
            pattern[NODE_STRING:NODE_STRING + 0x20] = wide_string_bytes(97 + i, NODE_CAPACITIES[node])
            if NODE_CAPACITIES[node] >= WIDE_HEAP_CAPACITY:
                case['buffers'][f'{node}_text'] = {'size': PROBE_SIZE, 'bytes': probe_bytes(101 + i)}
                case['memory'].append({'addr': f'buf:{node}+0x{NODE_STRING:x}', 'pointer': f'{node}_text'})
            case['memory'].append({'addr': f'buf:{node}+0x{NODE_STRING + 0x20:x}', 'pointer': 'strings'})
        case['buffers'][node] = {'size': TREE_NODE_SIZE, 'bytes': pattern.hex()}
        case['memory'] += [{'addr': f'buf:{node}+0x0', 'pointer': left},
                           {'addr': f'buf:{node}+0x10', 'pointer': right}]
    case['memory'].append({'addr': 'buf:tree+0x18', 'pointer': 'alloc'})
    stubbed_table(case, 'alloc', 0, 73, {FREE_SLOT: 2})
    if strings:
        case['buffers']['strings'] = {'size': PROBE_SIZE, 'bytes': probe_bytes(107)}
        stubbed_table(case, 'strings', 1, 73, {FREE_SLOT: 2})
    # A stub entry scripts one call: slot 0x70 gets one entry per node freed (and per heap text).
    freed = subtree(start)
    frees = {record_stub(0, FREE_SLOT // 8): len(freed),
             record_stub(1, FREE_SLOT // 8): sum(NODE_CAPACITIES[n] >= WIDE_HEAP_CAPACITY for n in freed)}
    for stub in list(case['stubs']):
        for _ in range(frees.get(stub['address'], 1) - 1):
            case['stubs'].append(dict(stub))
    case['args'] = {'rdi': 'buf:tree', 'rsi': f'buf:{start}', 'rax': hex(RAX_SEED)}
    return case


def subtree(node: str) -> list[str]:
    if node == 'nil':
        return []
    left, right = TREE_NODES[node]
    return [node] + subtree(left) + subtree(right)


def tree_cases(address: str, strings: bool) -> list[dict]:
    """The whole tree, a leaf, a node with only a left child, and the nil node (no free)."""
    return [tree_case(address, f'from_{start}', start, strings) for start in ('n0', 'n3', 'n2', 'nil')]


def cases(family: str, address: str, value: int | None) -> list[dict]:
    if family not in CASES:
        raise KeyError(f'no case generator for family {family}')
    return CASES[family](address, value)


# The far field families are the field getters and setters with a 32-bit displacement (an offset
# of 0x80 or more): the same cases and mutants, with the object sized for the offset and for the
# neighbouring value's field. tools/family_verify.py runs the neighbouring-value mutant with the
# family's next larger offset (sibling_symbol); an object that ends at the member's own field
# makes that mutant fault instead of leaving a wrong value to compare.
FAR_FIELD_FAMILIES = {
    'reads_far_qword_field': 'reads_qword_field',
    'reads_far_dword_field': 'reads_dword_field',
    'reads_far_word_field': 'reads_word_field',
    'reads_far_byte_field': 'reads_byte_field',
    'far_field_address': 'field_address',
    'writes_far_qword_field': 'writes_qword_field',
    'writes_far_dword_field': 'writes_dword_field',
    'writes_far_word_field': 'writes_word_field',
    'writes_far_byte_field': 'writes_byte_field',
    'reads_far_bool_field': 'reads_bool_field',
    'reads_far_float_field': 'reads_float_field',
    'writes_far_float_field': 'writes_float_field',
    'stores_one_in_far_byte_field': 'stores_one_in_byte_field',
    'clears_far_byte_field': 'clears_byte_field',
}


def family_offsets(family: str) -> list[int]:
    """The family's distinct offsets (symbols/families/<family>.csv, value column), ascending."""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'symbols', 'families',
                        f'{family}.csv')
    with open(path, newline='') as f:
        return sorted({int(row['value'], 16) for row in csv.DictReader(f) if row['value']})


def neighbouring_offset(family: str, offset: int) -> int:
    """The next larger offset in the family (the neighbouring-value mutant's), or 0 for the
    largest, whose neighbour is the smaller previous offset."""
    return next((other for other in family_offsets(family) if other > offset), 0)


def far_field_cases(family: str, near_cases):
    def cases(address: str, value: int | None) -> list[dict]:
        return near_cases(address, value, room=neighbouring_offset(family, value or 0))
    return cases


for far, near in FAR_FIELD_FAMILIES.items():
    CASES[far] = far_field_cases(far, CASES[near])
    MUTANTS[far] = MUTANTS[near]


# Families from #1129.
# Delegate calls (game/leaf/delegates.cpp): a record holds an object pointer and a pointer to
# member function (Itanium C++ ABI: an address, or one plus a virtual slot's offset, then the
# adjustment added to the object). Each family's layout: the record offsets it reads, its guard,
# what it passes after the target, and which argument registers its call compares.
DELEGATE_LAYOUTS = {
    'calls_delegate_with_argument_field_0x10': {'object': 8, 'method': 16, 'value': 40, 'guard': 'method_object', 'argument': ('qword', 16), 'passes': ('argument', 'value'), 'compare': [0, 1, 2, 4, 5]},
    'calls_delegate_with_argument_field_8': {'object': 8, 'method': 16, 'value': 40, 'guard': 'method_object', 'argument': ('qword', 8), 'passes': ('argument', 'value'), 'compare': [0, 1, 2, 4, 5]},
    'calls_delegate_with_dword_at_0x20': {'object': 8, 'method': 16, 'value': 32, 'guard': 'method_object', 'passes': ('value', 'third'), 'compare': [0, 1, 4, 5]},
    'calls_delegate_at_0x18_with_dword_at_0x40': {'object': 24, 'method': 32, 'value': 64, 'guard': 'method', 'passes': ('second', 'value'), 'compare': [0, 1, 2, 4, 5]},
    'calls_flagged_delegate_with_dword_at_0x18': {'object': 16, 'method': 32, 'value': 24, 'guard': ('record_flag', 11, 64), 'passes': ('value', 'third'), 'compare': [0, 1, 4, 5]},
    'calls_delegate_with_part_of_argument_target': {'object': 8, 'method': 16, 'value': 32, 'guard': 'argument_target', 'argument': ('part', 8, 40), 'passes': ('argument', 'value'), 'compare': [0, 1, 2, 4, 5]},
    'forwards_to_delegate_at_0x10': {'object': 16, 'method': 24, 'passes': ('second', 'third'), 'compare': [0, 1, 2, 4, 5]},
    'forwards_to_delegate_at_0x18': {'object': 24, 'method': 32, 'passes': ('second', 'third'), 'compare': [0, 1, 2, 4, 5]},
    'forwards_to_delegate_at_0x20': {'object': 32, 'method': 40, 'passes': ('second', 'third'), 'compare': [0, 1, 2, 4, 5]},
    'calls_delegate_at_0x50_when_argument_flagged': {'object': 80, 'method': 88, 'value': 104, 'guard': ('argument_flag', 61, 16), 'passes': ('value', 'third'), 'compare': [0, 1, 4, 5]},
    # Batch 29 (game/leaf/delegate_calls.cpp). result_or_zero: a guard exit returns 0, so every path
    # compares rax.
    'calls_delegate_with_qword_at_0x20': {'object': 8, 'method': 16, 'value': 32, 'guard': 'method_object', 'passes': ('value', 'third'), 'compare': [0, 1, 4, 5]},
    'forwards_to_bound_delegate_at_8': {'object': 8, 'method': 16, 'guard': 'method_object', 'passes': ('second', 'third'), 'compare': [0, 1, 2, 4, 5]},
    'forwards_to_flagged_delegate_at_0x10': {'object': 16, 'method': 24, 'guard': ('record_flag', 11, 64), 'passes': ('second', 'third'), 'compare': [0, 1, 2, 4, 5]},
    'forwards_to_delegate_at_8': {'object': 8, 'method': 16, 'passes': ('second', 'third'), 'compare': [0, 1, 2, 4, 5]},
    'returns_delegate_at_0x18_with_dword_at_0x40_or_zero': {'object': 24, 'method': 32, 'value': 64, 'guard': 'method', 'result_or_zero': True, 'passes': ('second', 'value'), 'compare': [0, 1, 2, 4, 5]},
    'calls_delegate_at_0x18_with_qword_at_0x40': {'object': 24, 'method': 32, 'value': 64, 'guard': 'method', 'passes': ('second', 'value'), 'compare': [0, 1, 2, 4, 5]},
    'calls_delegate_at_0x18_with_dwords_at_0x40_and_0x44': {'object': 24, 'method': 32, 'value': 64, 'guard': 'method', 'passes': ('second', 'value', 'value'), 'compare': [0, 1, 2, 3, 5]},
    'forwards_bool_fourth_to_delegate_at_0x10': {'object': 16, 'method': 24, 'passes': ('second', 'third', 'fourth'), 'compare': [0, 1, 2, 3, 5]},
    'forwards_three_arguments_to_delegate_at_0x10': {'object': 16, 'method': 24, 'passes': ('second', 'third', 'fourth'), 'compare': [0, 1, 2, 3, 5]},
}


DELEGATE_RECORD_SIZE = 0x80


DELEGATE_OBJECT_SIZE = 0x40


DELEGATE_SLOTS = 8


DELEGATE_SLOT = 5                # the virtual slot the virtual cases call


DELEGATE_ADJUSTMENT = 0x10       # where the method's target lies in the object, virtual cases


DIRECT_ADJUSTMENT = 8            # the same for a plain function


DELEGATE_STUB_BASE = 0x00501000  # fake function addresses: virtual slot i at base + 0x10 * i


DELEGATE_FUNCTION = 0x00501800   # the plain function the direct cases call


DELEGATE_PART = 0x40             # the size of what a part argument points at


def delegate_stub(slot: int) -> str:
    return f'0x{DELEGATE_STUB_BASE + 0x10 * slot:08x}'


def delegate_case(address: str, family: str, case_id: str, seed: int, path: str) -> dict:
    """One call of a delegate family. PATH: 'virtual' (the method is slot DELEGATE_SLOT of the
    target's virtual table, the target 0x10 into the object), 'direct' (a plain function, the
    target 8 into the object), or a path the guard stops: 'no_method', 'no_object',
    'flag_clear' (every other bit of the flag byte set), 'no_argument', 'no_argument_target'.
    Every slot and the plain function are stubs returning their own values and comparing the
    registers the family's call passes; xmm0 enters seeded and its float is compared. A family
    with a guard returns nothing (on a guard exit the original leaves rax as it was, so the method
    has no result): its calls are compared as void too. An unguarded forwarder passes the
    stub's rax on (i64)."""
    layout = DELEGATE_LAYOUTS[family]
    calls = path in ('virtual', 'direct')
    returns_result = (calls and 'guard' not in layout) or layout.get('result_or_zero', False)
    case = base_case(address, case_id, 'i64' if returns_result else 'void')
    record = bytearray.fromhex(probe_bytes(seed, DELEGATE_RECORD_SIZE))
    obj, method = layout['object'], layout['method']
    record[obj:obj + 8] = bytes(8)
    adjustment = DIRECT_ADJUSTMENT if path == 'direct' else DELEGATE_ADJUSTMENT
    function = 0 if path in ('no_method', 'direct') else 8 * DELEGATE_SLOT + 1
    record[method:method + 16] = function.to_bytes(8, 'little') + adjustment.to_bytes(8, 'little')
    guard = layout.get('guard')
    if isinstance(guard, tuple) and guard[0] == 'record_flag':
        record[guard[1]] = 0xff & ~guard[2] if path == 'flag_clear' else 0xff
    case['buffers'] = {'record': {'size': DELEGATE_RECORD_SIZE, 'bytes': record.hex()},
                       'object': {'size': DELEGATE_OBJECT_SIZE, 'bytes': probe_bytes(seed + 2, DELEGATE_OBJECT_SIZE)},
                       'table': {'size': 8 * DELEGATE_SLOTS}}
    memory = case['memory']
    if path != 'no_object':
        memory.append({'addr': f'buf:record+0x{obj:x}', 'pointer': 'object'})
    memory.append({'addr': f'buf:object+0x{DELEGATE_ADJUSTMENT:x}', 'pointer': 'table'})
    if path == 'direct':
        memory.append({'addr': f'buf:record+0x{method:x}', 'guest': f'0x{DELEGATE_FUNCTION:08x}'})
    stub = {'argc': FORWARDED_DELEGATE_ARGUMENTS, 'argi': layout['compare'], 'argf32': [0]}
    for slot in range(DELEGATE_SLOTS):
        memory.append({'addr': f'buf:table+0x{8 * slot:x}', 'guest': delegate_stub(slot)})
        case['stubs'].append(dict(stub, address=delegate_stub(slot), ret=seed << 32 | slot))
    case['stubs'].append(dict(stub, address=f'0x{DELEGATE_FUNCTION:08x}', ret=seed << 32 | 0xff))
    for i, reg in enumerate(ARGUMENT_REGISTERS[1:]):
        case['args'][reg] = hex((seed * 0x9e3779b97f4a7c15 + 0x0123456789abcdef * (i + 1)) & (2**64 - 1))
    argument = layout.get('argument')
    if argument or (isinstance(guard, tuple) and guard[0] == 'argument_flag'):
        pattern = bytearray.fromhex(probe_bytes(seed + 1))
        if isinstance(guard, tuple) and guard[0] == 'argument_flag':
            pattern[guard[1]] = 0xff & ~guard[2] if path == 'flag_clear' else 0xff
        if argument and argument[0] == 'part':
            pattern[argument[1]:argument[1] + 8] = bytes(8)
            if path != 'no_argument_target':
                case['buffers']['part'] = {'size': DELEGATE_PART, 'bytes': probe_bytes(seed + 3, DELEGATE_PART)}
                memory.append({'addr': f'buf:argument+0x{argument[1]:x}', 'pointer': 'part'})
        case['buffers']['argument'] = {'size': PROBE_SIZE, 'bytes': pattern.hex()}
        case['args']['rsi'] = '0x0' if path == 'no_argument' else 'buf:argument'
    case['args'].update({'rdi': 'buf:record', 'rax': hex(RAX_SEED), 'xmm0': XMM0_SEED})
    return case


FORWARDED_DELEGATE_ARGUMENTS = 6


STOPPED_PATHS = {'method_object': ('no_method', 'no_object'), 'method': ('no_method',),
                 'argument_target': ('no_argument', 'no_argument_target', 'no_object')}


def delegate_cases(address: str, family: str) -> list[dict]:
    """The method as a virtual function (two seeds) and as a plain function, and every way the
    family's guard stops the call."""
    guard = DELEGATE_LAYOUTS[family].get('guard')
    stopped = ('flag_clear',) if isinstance(guard, tuple) else STOPPED_PATHS.get(guard, ())
    cases = [delegate_case(address, family, 'virtual_a', 13, 'virtual'),
             delegate_case(address, family, 'virtual_b', 89, 'virtual'),
             delegate_case(address, family, 'direct', 47, 'direct')]
    return cases + [delegate_case(address, family, path, 61, path) for path in stopped]


CASES.update({
    'calls_delegate_with_argument_field_0x10': lambda address, value: delegate_cases(address, 'calls_delegate_with_argument_field_0x10'),
    'calls_delegate_with_argument_field_8': lambda address, value: delegate_cases(address, 'calls_delegate_with_argument_field_8'),
    'calls_delegate_with_dword_at_0x20': lambda address, value: delegate_cases(address, 'calls_delegate_with_dword_at_0x20'),
    'calls_delegate_at_0x18_with_dword_at_0x40': lambda address, value: delegate_cases(address, 'calls_delegate_at_0x18_with_dword_at_0x40'),
    'calls_flagged_delegate_with_dword_at_0x18': lambda address, value: delegate_cases(address, 'calls_flagged_delegate_with_dword_at_0x18'),
    'calls_delegate_with_part_of_argument_target': lambda address, value: delegate_cases(address, 'calls_delegate_with_part_of_argument_target'),
    'forwards_to_delegate_at_0x10': lambda address, value: delegate_cases(address, 'forwards_to_delegate_at_0x10'),
    'forwards_to_delegate_at_0x18': lambda address, value: delegate_cases(address, 'forwards_to_delegate_at_0x18'),
    'forwards_to_delegate_at_0x20': lambda address, value: delegate_cases(address, 'forwards_to_delegate_at_0x20'),
    'calls_delegate_at_0x50_when_argument_flagged': lambda address, value: delegate_cases(address, 'calls_delegate_at_0x50_when_argument_flagged'),
})

MUTANTS.update({
    # Delegate calls: no call, and the method called as a plain function pointer whatever the
    # guard, with the arguments as they came (a virtual method then jumps to an odd address).
    'calls_delegate_with_argument_field_0x10': ['bb_mutant_does_nothing', 'bb_mutant_returns_zero', 'bb_mutant_delegate_0x8_0x10_called_directly'],
    'calls_delegate_with_argument_field_8': ['bb_mutant_does_nothing', 'bb_mutant_returns_zero', 'bb_mutant_delegate_0x8_0x10_called_directly'],
    'calls_delegate_with_dword_at_0x20': ['bb_mutant_does_nothing', 'bb_mutant_returns_zero', 'bb_mutant_delegate_0x8_0x10_called_directly'],
    'calls_delegate_at_0x18_with_dword_at_0x40': ['bb_mutant_does_nothing', 'bb_mutant_returns_zero', 'bb_mutant_delegate_0x18_0x20_called_directly'],
    'calls_flagged_delegate_with_dword_at_0x18': ['bb_mutant_does_nothing', 'bb_mutant_returns_zero', 'bb_mutant_delegate_0x10_0x20_called_directly'],
    'calls_delegate_with_part_of_argument_target': ['bb_mutant_does_nothing', 'bb_mutant_returns_zero', 'bb_mutant_delegate_0x8_0x10_called_directly'],
    'forwards_to_delegate_at_0x10': ['bb_mutant_does_nothing', 'bb_mutant_returns_zero'],
    'forwards_to_delegate_at_0x18': ['bb_mutant_does_nothing', 'bb_mutant_returns_zero'],
    'forwards_to_delegate_at_0x20': ['bb_mutant_does_nothing', 'bb_mutant_returns_zero'],
    'calls_delegate_at_0x50_when_argument_flagged': ['bb_mutant_does_nothing', 'bb_mutant_returns_zero', 'bb_mutant_delegate_0x50_0x58_called_directly'],
})


# Families from #1128.
# Forwarding thunks (game/leaf/virtual_call.h): slot i of fake table t is a stub at its own
# address, so a call through the wrong slot or the wrong object's table is a different call.
STUB_BASE = 0x00500400


STUB_TABLE_STRIDE = 0x400


STUB_SLOT_STRIDE = 0x10


TABLE_SLOTS = 0x10       # room for every positive 8-bit slot offset


FORWARDED_ARGUMENTS = 6


CONSTANT_CALL_SLOT = 0x40


WORD_MASK = 2**64 - 1


def stub_address(table: int, slot: int) -> str:
    return f'0x{STUB_BASE + STUB_TABLE_STRIDE * table + STUB_SLOT_STRIDE * slot:08x}'


def forward_case(address: str, case_id: str, seed: int, slot: int, member: int | None = None,
                 argc: int = FORWARDED_ARGUMENTS, second: str | None = None) -> dict:
    """A thunk that calls slot SLOT of a virtual table: its own object's, or that of the object
    the pointer MEMBER bytes into its object points at. Every slot of every table is a stub
    returning its own value, so the wrong slot or the wrong table is a different call; the stubs
    compare ARGC integer arguments and the float in xmm0, which enters seeded. rsi..r9 hold
    distinct integers (SECOND, a buffer address, replaces rsi)."""
    case = base_case(address, case_id, 'i64')
    case['buffers'] = {'object': {'size': PROBE_SIZE, 'bytes': probe_bytes(seed)},
                       'own_table': {'size': 8 * TABLE_SLOTS},
                       'probe': {'size': PROBE_SIZE, 'bytes': probe_bytes(seed + 1)}}
    case['memory'] = [{'addr': 'buf:object+0x0', 'pointer': 'own_table'}]
    tables = ['own_table']
    if member is not None:
        case['buffers'].update({'member': {'size': PROBE_SIZE, 'bytes': probe_bytes(seed + 2)},
                                'member_table': {'size': 8 * TABLE_SLOTS}})
        case['memory'] += [{'addr': f'buf:object+0x{member:x}', 'pointer': 'member'},
                           {'addr': 'buf:member+0x0', 'pointer': 'member_table'}]
        tables.append('member_table')
    for t, table in enumerate(tables):
        for i in range(TABLE_SLOTS):
            case['memory'].append({'addr': f'buf:{table}+0x{8 * i:x}', 'guest': stub_address(t, i)})
            case['stubs'].append({'address': stub_address(t, i), 'argc': argc, 'argf32': [0],
                                  'ret': (seed << 32 | t << 8 | i) & WORD_MASK})
    for i, reg in enumerate(ARGUMENT_REGISTERS[1:]):
        case['args'][reg] = hex((seed * 0x9e3779b97f4a7c15 + 0x0123456789abcdef * (i + 1)) & WORD_MASK)
    if second is not None:
        case['args']['rsi'] = second
    case['args'].update({'rdi': 'buf:object+0x0', 'rax': hex(RAX_SEED), 'xmm0': XMM0_SEED})
    del slot  # the slot only names which stub the original calls; every slot is scripted
    return case


def forward_pair(address: str, slot: int, **layout) -> list[dict]:
    return [forward_case(address, 'objects_a', 7, slot, **layout),
            forward_case(address, 'objects_b', 151, slot, **layout)]


def own_slot_cases(address: str, value: int | None) -> list[dict]:
    """Slot VALUE of the object's own table, the other arguments as they came (the flag family's
    third argument enters as an integer other than 1)."""
    return forward_pair(address, value)


def member_slot_cases(address: str, value: int | None) -> list[dict]:
    """Slot VALUE of the object the pointer at +0x10 points at (its own table is another set of
    stubs)."""
    return forward_pair(address, value, member=0x10)


def member_dword_argument_cases(address: str, value: int | None) -> list[dict]:
    """Slot VALUE of the object at +8, with the dword rsi points at (in a probe buffer) as the
    second argument."""
    return forward_pair(address, value, member=8, second='buf:probe+0x8')


def member_constant_call_cases(address: str, value: int | None) -> list[dict]:
    """A call (not a tail call) of slot CONSTANT_CALL_SLOT of the object at +8 with the constant;
    the stubs compare the two arguments it passes."""
    return forward_pair(address, CONSTANT_CALL_SLOT, member=8, argc=2)


def exported_member_cases(address: str, value: int | None) -> list[dict]:
    """The pointer at +0x20 stored through rsi (into a probe buffer, compared), then slot 8 of the
    object it points at."""
    return forward_pair(address, 8, member=0x20, second='buf:probe+0x10')


FAR_STUB_BASE = 0x00508000


FAR_WINDOW = 4           # far slots scripted on each side of the one called


def member_at_8_slot_cases(address: str, value: int | None) -> list[dict]:
    """Slot VALUE of the object the pointer at +8 points at."""
    return forward_pair(address, value, member=8)


def member_at_0x10_slot_cases(address: str, value: int | None) -> list[dict]:
    """Slot VALUE of the object the pointer at +0x10 points at."""
    return forward_pair(address, value, member=0x10)


def far_own_slot_cases(family: str):
    """Slot VALUE (an offset past the 8-bit ones) of the object's own table, unless the object is
    null: the slots within FAR_WINDOW of VALUE and every slot another member of FAMILY calls are
    stubs returning their own values (as in far_slot_cases), and a null object (rax seeded, the
    stubs set up but never reached) must return at once with rax and the arguments untouched."""
    def cases(address: str, value: int | None) -> list[dict]:
        slots = sorted(set(range(max(TABLE_SLOTS, value // 8 - FAR_WINDOW), value // 8 + FAR_WINDOW + 1)) |
                       {offset // 8 for offset in family_offsets(family)})
        out = forward_pair(address, value)
        for case, seed in zip(out, (7, 151)):
            case['buffers']['own_table']['size'] = 8 * (slots[-1] + 1)
            for i in slots:
                stub = f'0x{FAR_STUB_BASE + STUB_SLOT_STRIDE * i:08x}'
                case['memory'].append({'addr': f'buf:own_table+0x{8 * i:x}', 'guest': stub})
                case['stubs'].append({'address': stub, 'argc': FORWARDED_ARGUMENTS, 'argf32': [0],
                                      'ret': (seed << 40 | 1 << 24 | i) & WORD_MASK})
        null = copy.deepcopy(out[0])
        null['id'] = 'null_object'
        null['args']['rdi'] = '0x0'
        null['observe_registers'] = list(ARGUMENT_REGISTERS)
        return out + [null]
    return cases


def null_member_case(case: dict, member: int) -> dict:
    """CASE with the pointer MEMBER bytes into its object null instead of pointing at the member."""
    null = copy.deepcopy(case)
    null['id'] = 'null_member'
    null['memory'] = [m for m in null['memory']
                      if m['addr'] not in (f'buf:object+0x{member:x}', 'buf:member+0x0')
                      and not m['addr'].startswith('buf:member_table')]
    null['memory'].append({'addr': f'buf:object+0x{member:x}', 'bytes': '00' * 8})
    null['stubs'] = [stub for stub in null['stubs'] if int(stub['address'], 16) < STUB_BASE + STUB_TABLE_STRIDE]
    return null


def nullable_member_at_0x10_slot_cases(address: str, value: int | None) -> list[dict]:
    """Slot VALUE of the object the pointer at +0x10 points at, and a null pointer there (0)."""
    out = forward_pair(address, value, member=0x10)
    return out + [null_member_case(out[0], 0x10)]


BIG_ENDIAN_RECORD_SIZE = 0x40   # room for every offset of the family plus a dword, from either start


def big_endian_member_cases(address: str, value: int | None) -> list[dict]:
    """The dword VALUE bytes into the record the pointer at +8 points at, read big-endian: two
    records of distinct bytes (so a little-endian read, another offset or another width returns
    another value), one 16 bytes into its buffer, and a null pointer (0). rax is seeded."""
    out = []
    for case_id, seed, start in (('record_a', 13, 0), ('record_b', 109, 0), ('record_shifted', 61, SHIFTED_START)):
        case = base_case(address, case_id, 'i64')
        case['buffers'] = {'object': {'size': PROBE_SIZE, 'bytes': probe_bytes(seed)},
                           'record': {'size': BIG_ENDIAN_RECORD_SIZE + SHIFTED_START,
                                      'bytes': probe_bytes(seed + 1, BIG_ENDIAN_RECORD_SIZE + SHIFTED_START)}}
        case['memory'] = [{'addr': 'buf:object+0x8', 'pointer': f'record+0x{start:x}'}]
        case['args'] = {'rdi': 'buf:object+0x0', 'rax': hex(RAX_SEED)}
        out.append(case)
    null = base_case(address, 'null_record', 'i64')
    pattern = bytearray.fromhex(probe_bytes(17))
    pattern[8:16] = bytes(8)
    null['buffers'] = {'object': {'size': PROBE_SIZE, 'bytes': pattern.hex()}}
    null['args'] = {'rdi': 'buf:object+0x0', 'rax': hex(RAX_SEED)}
    return out + [null]


FAR_MEMBER_STUB_BASE = 0x0050c000   # past every far slot of FAR_STUB_BASE's table


def far_member_slot_cases(family: str, member: int):
    """Slot VALUE (an offset past the 8-bit ones) of the object the pointer MEMBER bytes in
    points at. The member's table also scripts the slots within FAR_WINDOW of VALUE and every
    slot another member of FAMILY calls, each a stub returning its own value, so a neighbouring
    slot and the neighbouring value's replacement make a completed, observed different call."""
    def cases(address: str, value: int | None) -> list[dict]:
        slots = sorted(set(range(max(TABLE_SLOTS, value // 8 - FAR_WINDOW), value // 8 + FAR_WINDOW + 1)) |
                       {offset // 8 for offset in family_offsets(family)})
        out = forward_pair(address, value, member=member)
        for case, seed in zip(out, (7, 151)):
            case['buffers']['member_table']['size'] = 8 * (slots[-1] + 1)
            for i in slots:
                stub = f'0x{FAR_MEMBER_STUB_BASE + STUB_SLOT_STRIDE * i:08x}'
                case['memory'].append({'addr': f'buf:member_table+0x{8 * i:x}', 'guest': stub})
                case['stubs'].append({'address': stub, 'argc': FORWARDED_ARGUMENTS, 'argf32': [0],
                                      'ret': (seed << 40 | 2 << 24 | i) & WORD_MASK})
        return out
    return cases



FAR_SLOT_FAMILIES = ('tail_calls_far_virtual_slot', 'tail_jumps_through_far_virtual_slot')


def far_slot_values() -> set[int]:
    """The slot offsets the far-slot families' members call (symbols/families/<family>.csv)."""
    import csv
    import os
    root = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'symbols', 'families')
    values = set()
    for family in FAR_SLOT_FAMILIES:
        with open(os.path.join(root, f'{family}.csv'), newline='') as f:
            values |= {int(row['value'], 16) for row in csv.DictReader(f) if row['value']}
    return values

def far_slot_cases(address: str, value: int | None) -> list[dict]:
    """Slot VALUE (an offset past the 8-bit ones) of the object's own table. The slots within
    FAR_WINDOW of it, and every slot another member of the two far-slot families calls
    (far_slot_values), are stubs too, each returning its own value: a neighbouring slot, and the
    neighbouring value's replacement the mutation test runs, make a completed, observed different
    call rather than a jump through an empty entry."""
    cases = []
    slots = sorted(set(range(max(TABLE_SLOTS, value // 8 - FAR_WINDOW), value // 8 + FAR_WINDOW + 1)) |
                   {v // 8 for v in far_slot_values()})
    last = slots[-1]
    for case_id, seed in (('objects_a', 7), ('objects_b', 151)):
        case = forward_case(address, case_id, seed, value)
        cases.append(case)
        case['buffers']['own_table']['size'] = 8 * (last + 1)
        for i in slots:
            stub = f'0x{FAR_STUB_BASE + STUB_SLOT_STRIDE * i:08x}'
            case['memory'].append({'addr': f'buf:own_table+0x{8 * i:x}', 'guest': stub})
            case['stubs'].append({'address': stub, 'argc': FORWARDED_ARGUMENTS, 'argf32': [0],
                                  'ret': (seed << 40 | 1 << 24 | i) & WORD_MASK})
    return cases


def table_entry_cases(address: str, value: int | None) -> list[dict]:
    """rdi points straight at a table of stubs (not at an object); entry VALUE gets the second
    argument (a probe buffer address) as its first and second arguments."""
    cases = forward_pair(address, value, second='buf:probe+0x0')
    for case in cases:
        case['args']['rdi'] = 'buf:own_table+0x0'
    return cases


CASES.update({
    'tail_calls_virtual_function': own_slot_cases,
    'tail_jumps_through_virtual_slot': own_slot_cases,
    'tail_jumps_through_first_virtual_slot': lambda address, value: forward_pair(address, 0),
    'passes_flag_to_virtual_function': own_slot_cases,
    'tail_calls_member_at_0x10': member_slot_cases,
    'passes_dword_argument_to_member_at_8': member_dword_argument_cases,
    'calls_member_at_8_with_constant': member_constant_call_cases,
    'exports_member_at_0x20_and_tail_calls_it': exported_member_cases,
    'tail_jumps_through_member_at_8': member_at_8_slot_cases,
    'tail_jumps_through_member_at_0x10': member_at_0x10_slot_cases,
    'tail_calls_member_at_8': member_at_8_slot_cases,
    'tail_calls_far_virtual_slot': far_slot_cases,
    'tail_jumps_through_far_virtual_slot': far_slot_cases,
    'tail_jumps_through_table_with_second_argument': table_entry_cases,
    'tail_calls_far_slot_of_member_at_8': far_member_slot_cases('tail_calls_far_slot_of_member_at_8', 8),
    'tail_jumps_through_far_slot_of_member_at_8': far_member_slot_cases('tail_jumps_through_far_slot_of_member_at_8', 8),
    'null_checked_far_virtual_slot_call': far_own_slot_cases('null_checked_far_virtual_slot_call'),
    'null_checked_jump_through_member_at_0x10': nullable_member_at_0x10_slot_cases,
    'reads_big_endian_dword_through_member_at_8': big_endian_member_cases,
})

MUTANTS.update({
    # Forwarding thunks: the neighbouring slot's (or constant's) replacement calls another stub;
    # a body that does not call returns the wrong value and records no call; the exact one
    # meets the same call without the store.
    'tail_calls_virtual_function': ['bb_mutant_does_nothing', 'bb_mutant_returns_zero'],
    'tail_jumps_through_virtual_slot': ['bb_mutant_does_nothing', 'bb_mutant_returns_zero'],
    'tail_jumps_through_first_virtual_slot': ['bb_mutant_does_nothing', 'bb_mutant_returns_zero'],
    'passes_flag_to_virtual_function': ['bb_mutant_does_nothing', 'bb_mutant_returns_zero'],
    'tail_calls_member_at_0x10': ['bb_mutant_does_nothing', 'bb_mutant_returns_zero'],
    'passes_dword_argument_to_member_at_8': ['bb_mutant_does_nothing', 'bb_mutant_returns_zero'],
    'calls_member_at_8_with_constant': ['bb_mutant_does_nothing', 'bb_mutant_returns_zero'],
    'exports_member_at_0x20_and_tail_calls_it': ['bb_mutant_does_nothing', 'bb_mutant_returns_zero',
                                                 'bb_mutant_tail_calls_member_at_0x20_without_export'],
    'tail_jumps_through_member_at_8': ['bb_mutant_does_nothing', 'bb_mutant_returns_zero'],
    'tail_jumps_through_member_at_0x10': ['bb_mutant_does_nothing', 'bb_mutant_returns_zero'],
    'tail_calls_member_at_8': ['bb_mutant_does_nothing', 'bb_mutant_returns_zero'],
    'tail_calls_far_slot_of_member_at_8': ['bb_mutant_does_nothing', 'bb_mutant_returns_zero'],
    'tail_jumps_through_far_slot_of_member_at_8': ['bb_mutant_does_nothing', 'bb_mutant_returns_zero'],
    'null_checked_far_virtual_slot_call': ['bb_mutant_does_nothing', 'bb_mutant_returns_zero'],
    'null_checked_jump_through_member_at_0x10': ['bb_mutant_does_nothing', 'bb_mutant_returns_zero'],
    # The little-endian read is at offset 8, so for most offsets it is wrong twice; the four members
    # at offset 8 show the byte swap alone is checked.
    'reads_big_endian_dword_through_member_at_8': ['bb_mutant_does_nothing', 'bb_mutant_returns_zero',
                                                   'bb_mutant_reads_record_at_8_little_endian'],
    'tail_calls_far_virtual_slot': ['bb_mutant_does_nothing', 'bb_mutant_returns_zero'],
    'tail_jumps_through_far_virtual_slot': ['bb_mutant_does_nothing', 'bb_mutant_returns_zero'],
    'tail_jumps_through_table_with_second_argument': ['bb_mutant_does_nothing', 'bb_mutant_returns_zero'],
})


def returns_a_byte(address: str, value: int | None) -> list[dict]:
    """A body that writes al and nothing else (returns_true): only the low byte of rax is
    compared, so a replacement returning a bool matches, while rax enters with a seed whose low
    bytes (0x1e, then 0xe1) are neither 0 nor 1, so a body that leaves al fails."""
    return untouched_state_cases(address, 'i8')


EMPTY_FORWARD_FLAG = '0x0586a48d'   # the byte tail_calls_empty_function_when_flag_0x0586a48d_set tests


def flag_gated_empty_forward_cases(address: str, value: int | None) -> list[dict]:
    """The returns_nothing cases with the flag clear (the no-call path) and with it set (the jump
    to the empty function): either way rax, the argument registers and what they point at come
    back unchanged."""
    out = returns_nothing(address, value)
    for case in untouched_state_cases(address, 'i64'):
        case['id'] += '_flag_set'
        case['memory'] = case.get('memory', []) + [{'addr': EMPTY_FORWARD_FLAG, 'bytes': '01'}]
        out.append(case)
    return out


CASES.update({
    'returns_true': returns_a_byte,
    'tail_calls_empty_function': returns_nothing,
    'tail_calls_empty_function_when_flag_0x0586a48d_set': flag_gated_empty_forward_cases,
    'tail_calls_empty_function_0x02c82960': returns_nothing,
    'tail_calls_empty_function_0x00825fd0': returns_nothing,
})

MUTANTS.update({
    # returns_true: false, the caller's al, and a stray store all fail. tail_calls_empty_function:
    # jumping to a bare ret changes nothing, so a store, a written rax or a clobbered rsi fails.
    'returns_true': ['bb_mutant_does_nothing', 'bb_mutant_returns_zero', 'bb_mutant_writes_first_argument'],
    'tail_calls_empty_function': ['bb_mutant_writes_first_argument', 'bb_mutant_returns_zero',
                                  'bb_mutant_clobbers_second_argument'],
    'tail_calls_empty_function_when_flag_0x0586a48d_set': ['bb_mutant_writes_first_argument',
                                                           'bb_mutant_returns_zero',
                                                           'bb_mutant_clobbers_second_argument'],
    'tail_calls_empty_function_0x02c82960': ['bb_mutant_writes_first_argument', 'bb_mutant_returns_zero',
                                             'bb_mutant_clobbers_second_argument'],
    'tail_calls_empty_function_0x00825fd0': ['bb_mutant_writes_first_argument', 'bb_mutant_returns_zero',
                                             'bb_mutant_clobbers_second_argument'],
})


def dword_test_cases(constant: int):
    """A test of whether the 32-bit field at offset VALUE equals CONSTANT (the dword_field_is_*
    families): the objects of field_cases, with the field left as distinct bytes (false), set to
    the constant (true, also in the shifted object) and set to the constant with its top byte
    changed (false: a byte or word compare says true). Only al is compared (a bool)."""
    near = constant ^ 0xff000000

    def cases(address: str, value: int | None) -> list[dict]:
        out = field_cases(address, value)
        for case, field, case_id in zip(out, (None, constant, constant), ('field_differs', 'field_equal', 'field_equal_shifted')):
            case['returns'] = 'i8'
            case['id'] = case_id
            if field is not None:
                pattern = bytearray.fromhex(case['buffers']['object']['bytes'])
                start = int(case['args']['rdi'].split('+')[1], 16) + (value or 0)
                pattern[start:start + 4] = field.to_bytes(4, 'little')
                case['buffers']['object']['bytes'] = pattern.hex()
        near_case = copy.deepcopy(out[1])
        near_case['id'] = 'top_byte_differs'
        pattern = bytearray.fromhex(near_case['buffers']['object']['bytes'])
        pattern[(value or 0):(value or 0) + 4] = near.to_bytes(4, 'little')
        near_case['buffers']['object']['bytes'] = pattern.hex()
        return out + [near_case]
    return cases


def qword_set_cases(address: str, value: int | None) -> list[dict]:
    """A test of whether the 64-bit field at offset VALUE is not zero (qword_field_is_set): the
    objects of field_cases with the field left as distinct bytes (true), zeroed (false, also in
    the shifted object), and zeroed except its top byte or its low byte (true: a test of the low
    dword says false for the first, a byte test at K+4 for the second). Only al is compared."""
    out = field_cases(address, value)
    for case, field, case_id in zip(out, (None, 0, 0), ('field_set', 'field_zero', 'field_zero_shifted')):
        case['returns'] = 'i8'
        case['id'] = case_id
        if field is not None:
            pattern = bytearray.fromhex(case['buffers']['object']['bytes'])
            start = int(case['args']['rdi'].split('+')[1], 16) + (value or 0)
            pattern[start:start + 8] = field.to_bytes(8, 'little')
            case['buffers']['object']['bytes'] = pattern.hex()
    for case_id, field in (('only_top_byte_set', 0x80 << 56), ('only_low_byte_set', 1)):
        case = copy.deepcopy(out[1])
        case['id'] = case_id
        pattern = bytearray.fromhex(case['buffers']['object']['bytes'])
        pattern[(value or 0):(value or 0) + 8] = field.to_bytes(8, 'little')
        case['buffers']['object']['bytes'] = pattern.hex()
        out.append(case)
    return out


CASES.update({
    'qword_field_is_set': qword_set_cases,
    'dword_field_is_all_bits': dword_test_cases(0xffffffff),
    'dword_field_is_one': dword_test_cases(1),
})

MUTANTS.update({
    # Always false, always true, and the caller's al; verify adds the neighbouring offset.
    'dword_field_is_all_bits': ['bb_mutant_returns_zero', 'bb_mutant_returns_one', 'bb_mutant_does_nothing'],
    'qword_field_is_set': ['bb_mutant_returns_zero', 'bb_mutant_returns_one', 'bb_mutant_does_nothing'],
    'dword_field_is_one': ['bb_mutant_returns_zero', 'bb_mutant_returns_one', 'bb_mutant_does_nothing'],
})


# Families from batch 28.
def holder_chain_cases(address: str, value: int | None) -> list[dict]:
    """Slot VALUE of the object held (the first field) by the holder the pointer at +0x40 points
    at: the object's own table and the held object's table are different stub sets, so the wrong
    level makes a different call; then a null holder and a null held object (0, no call)."""
    out = []
    for case_id, seed in (('objects_a', 7), ('objects_b', 151)):
        case = forward_case(address, case_id, seed, value)
        case['buffers']['object'] = {'size': HOLDER_OBJECT_SIZE, 'bytes': object_bytes(seed, HOLDER_OBJECT_SIZE)}
        case['buffers'].update({'holder': {'size': PROBE_SIZE, 'bytes': probe_bytes(seed + 2)},
                                'held': {'size': PROBE_SIZE, 'bytes': probe_bytes(seed + 3)},
                                'held_table': {'size': 8 * TABLE_SLOTS}})
        case['memory'] += [{'addr': f'buf:object+0x{HOLDER_OFFSET:x}', 'pointer': 'holder'},
                           {'addr': 'buf:holder+0x0', 'pointer': 'held'},
                           {'addr': 'buf:held+0x0', 'pointer': 'held_table'}]
        for i in range(TABLE_SLOTS):
            case['memory'].append({'addr': f'buf:held_table+0x{8 * i:x}', 'guest': stub_address(1, i)})
            case['stubs'].append({'address': stub_address(1, i), 'argc': FORWARDED_ARGUMENTS, 'argf32': [0],
                                  'ret': (seed << 32 | 1 << 8 | i) & WORD_MASK})
        out.append(case)
    no_holder = copy.deepcopy(out[0])
    no_holder['id'] = 'null_holder'
    no_holder['memory'] = [m for m in no_holder['memory'] if m['addr'] != f'buf:object+0x{HOLDER_OFFSET:x}']
    no_holder['memory'].append({'addr': f'buf:object+0x{HOLDER_OFFSET:x}', 'bytes': '00' * 8})
    no_held = copy.deepcopy(out[1])
    no_held['id'] = 'null_held_object'
    no_held['memory'] = [m for m in no_held['memory'] if m['addr'] != 'buf:holder+0x0']
    no_held['memory'].append({'addr': 'buf:holder+0x0', 'bytes': '00' * 8})
    return out + [no_holder, no_held]


HOLDER_OFFSET = 0x40
HOLDER_OBJECT_SIZE = 0x50


def vector_pair_copy_cases(address: str, value: int | None) -> list[dict]:
    """The two vectors the pointer at +0x10 of rsi points at, copied into rdi's buffer: separate
    buffers (two seeds), the result 16 bytes into the source (the first store overwrites the
    second vector before it is read, so the second result vector is the first source vector),
    and the result on the source itself. rax must be rdi."""
    out = []
    for case_id, seed, result in (('separate_a', 5, 'buf:result+0x0'), ('separate_b', 97, 'buf:result+0x10'),
                                  ('result_overlaps_second', 43, 'buf:pair+0x10'),
                                  ('result_is_source', 71, 'buf:pair+0x0')):
        case = base_case(address, case_id, 'i64')
        case['buffers'] = {'owner': {'size': PROBE_SIZE, 'bytes': probe_bytes(seed)},
                           'pair': {'size': PAIR_BUFFER_SIZE, 'bytes': probe_bytes(seed + 1, PAIR_BUFFER_SIZE)},
                           'result': {'size': PAIR_BUFFER_SIZE, 'bytes': probe_bytes(seed + 2, PAIR_BUFFER_SIZE)}}
        case['memory'] = [{'addr': 'buf:owner+0x10', 'pointer': 'pair'}]
        case['args'] = {'rdi': result, 'rsi': 'buf:owner+0x0', 'rax': hex(RAX_SEED)}
        out.append(case)
    return out


PAIR_BUFFER_SIZE = 0x40   # two vectors and room for a result 16 bytes in


ELEMENT_INDEXES = (0, 1, 7, 0xffffffff, 0x7fffffff, 0x80000000, 0x12345678)
ARRAY_BASE = 0x0000123456789ab0


def element_address_cases(address: str, value: int | None) -> list[dict]:
    """Element addresses for signed 32-bit indexes (0, 1, 7, -1, the extremes, a large one) with
    garbage in the upper half of rsi, so a zero extension, a 64-bit index or another element size
    gives another address. The array pointer is a constant (it is not dereferenced)."""
    out = []
    for index in ELEMENT_INDEXES:
        pattern = bytearray.fromhex(probe_bytes(19))
        pattern[0:8] = ARRAY_BASE.to_bytes(8, 'little')
        case = base_case(address, f'index_{index:08x}', 'i64')
        case['buffers'] = {'array': {'size': PROBE_SIZE, 'bytes': pattern.hex()}}
        case['args'] = {'rdi': 'buf:array+0x0', 'rsi': hex(0xa5a5c3c3 << 32 | index), 'rax': hex(RAX_SEED)}
        out.append(case)
    return out


COUNTED_VALUES = (0, 1, 0xff, 0xffff, 0x7fffffff, 0xffffffff, 0x12345678)


def counter_field_cases(address: str, value: int | None, room: int = 0) -> list[dict]:
    """A 32-bit counter at offset VALUE counted up by one (wrapping), in objects of distinct bytes
    from two starts: a count of another width or at another offset changes other bytes. rax is
    seeded (the counter leaves it)."""
    offset = value or 0
    size = object_size(max(offset, room))
    out = []
    for start, seed in ((0, 11), (SHIFTED_START, 73)):
        for count in COUNTED_VALUES:
            pattern = bytearray.fromhex(object_bytes(seed, size))
            pattern[start + offset:start + offset + 4] = count.to_bytes(4, 'little')
            case = base_case(address, f'count_{count:08x}_at_{start:x}', 'i64')
            case['buffers'] = {'object': {'size': size, 'bytes': pattern.hex()}}
            case['args'] = {'rdi': f'buf:object+0x{start:x}', 'rax': hex(RAX_SEED)}
            out.append(case)
    return out


def result_dword_cases(address: str, value: int | None) -> list[dict]:
    """The dword at offset VALUE of rsi's object stored through rdi (four bytes into a result
    buffer of distinct bytes, so a wider store shows) and rdi returned; objects of distinct bytes
    from two starts."""
    size = object_size(value or 0)
    out = []
    for case_id, seed, start in (('object_a', 3, 0), ('object_b', 101, 0), ('object_shifted', 57, SHIFTED_START)):
        case = base_case(address, case_id, 'i64')
        case['buffers'] = {'object': {'size': size, 'bytes': object_bytes(seed, size)},
                           'result': {'size': PROBE_SIZE, 'bytes': probe_bytes(seed + 1)}}
        case['args'] = {'rdi': 'buf:result+0x4', 'rsi': f'buf:object+0x{start:x}', 'rax': hex(RAX_SEED)}
        out.append(case)
    return out


def member_record_dword_cases(address: str, value: int | None) -> list[dict]:
    """The dword VALUE bytes into the record at +8, or 0 for a null record: the records of
    big_endian_member_cases (whose distinct bytes also tell a byte-swapped read apart)."""
    return big_endian_member_cases(address, value)


VECTOR_SIZE = 16


def vector_setter_cases(address: str, value: int | None, room: int = 0) -> list[dict]:
    """The 16-byte vector rsi points at stored at offset VALUE of rdi's object: objects of distinct
    bytes from two 16-byte aligned starts and sources of distinct bytes, so a narrower store or
    one at another offset leaves other bytes. rax is seeded (the setter leaves it)."""
    offset = value or 0
    size = object_size(max(offset, room))
    out = []
    for case_id, seed, start in (('object_a', 23, 0), ('object_b', 131, 0), ('object_shifted', 67, SHIFTED_START)):
        case = base_case(address, case_id, 'i64')
        case['buffers'] = {'object': {'size': size, 'bytes': object_bytes(seed, size)},
                           'source': {'size': 2 * VECTOR_SIZE, 'bytes': probe_bytes(seed + 1, 2 * VECTOR_SIZE)}}
        case['args'] = {'rdi': f'buf:object+0x{start:x}', 'rsi': f'buf:source+0x{start and VECTOR_SIZE:x}',
                        'rax': hex(RAX_SEED)}
        out.append(case)
    return out


def record_reset_cases(address: str, value: int | None) -> list[dict]:
    """The objects of constant_setter_cases compared on memory and the argument registers only: the
    reset builds its two dwords in rax (one 64-bit constant), so rax is scratch, not a result."""
    out = constant_setter_cases(address, value)
    for case in out:
        case['returns'] = 'void'
    return out


BOOL_THIRD_ARGUMENTS = (('flag_byte_high', 0xa5a5c3c3_0f0f1e80), ('flag_byte_all_bits', 0x1234567887654eff),
                        ('flag_byte_zero', 0x0123456789abcd00))


def bool_slot_cases(address: str, value: int | None) -> list[dict]:
    """own_slot_cases, plus third arguments whose low byte is 0x80, 0xff and 0 under nonzero upper
    bits: the stubs compare rdx whole, so a sign extension of dl or a register passed as it came
    makes a different call."""
    out = own_slot_cases(address, value)
    for case_id, third in BOOL_THIRD_ARGUMENTS:
        case = copy.deepcopy(out[0])
        case['id'] = case_id
        case['args']['rdx'] = hex(third)
        out.append(case)
    return out


CASES.update({
    'null_checked_call_through_holder_at_0x40': holder_chain_cases,
    'resets_pointer_count_and_index': record_reset_cases,
    'clears_three_qwords': constant_setter_cases,
    'copies_two_vectors_from_pointer_at_0x10': vector_pair_copy_cases,
    'element_address_in_array_at_first_field': element_address_cases,
    'counts_up_dword_field': counter_field_cases,
    'counts_up_far_dword_field': far_field_cases('counts_up_far_dword_field', counter_field_cases),
    'copies_dword_field_into_result': result_dword_cases,
    'null_checked_dword_through_member_at_8': member_record_dword_cases,
    'writes_vector_field': vector_setter_cases,
    'writes_far_vector_field': far_field_cases('writes_far_vector_field', vector_setter_cases),
    'passes_zero_to_member_at_8_slot': member_at_8_slot_cases,
    'passes_bool_to_virtual_slot': bool_slot_cases,
})

MUTANTS.update({
    # The parameterized families also get the neighbouring value's replacement (tools/family_verify.py).
    'null_checked_call_through_holder_at_0x40': ['bb_mutant_does_nothing', 'bb_mutant_returns_zero'],
    'resets_pointer_count_and_index': ['bb_mutant_does_nothing', 'bb_mutant_clears_first_qword',
                                       'bb_mutant_resets_with_index_first'],
    'clears_three_qwords': ['bb_mutant_does_nothing', 'bb_mutant_clears_first_qword', 'bb_mutant_clears_two_qwords'],
    'copies_two_vectors_from_pointer_at_0x10': ['bb_mutant_does_nothing', 'bb_mutant_returns_zero',
                                                'bb_mutant_copies_two_vectors_reading_both_first',
                                                'bb_mutant_copies_first_vector_only'],
    'element_address_in_array_at_first_field': ['bb_mutant_does_nothing', 'bb_mutant_returns_zero',
                                                'bb_mutant_indexes_unsigned_8_byte_elements'],
    'counts_up_dword_field': ['bb_mutant_does_nothing', 'bb_mutant_writes_first_argument', 'bb_mutant_returns_zero'],
    'counts_up_far_dword_field': ['bb_mutant_does_nothing', 'bb_mutant_writes_first_argument', 'bb_mutant_returns_zero'],
    'copies_dword_field_into_result': ['bb_mutant_does_nothing', 'bb_mutant_returns_zero',
                                       'bb_mutant_writes_first_argument'],
    # The byte-swapped read is at offset 8: for the members at 8 it checks the byte order alone.
    'null_checked_dword_through_member_at_8': ['bb_mutant_does_nothing', 'bb_mutant_returns_zero',
                                               'bb_mutant_reads_record_at_8_byte_swapped'],
    'writes_vector_field': ['bb_mutant_does_nothing', 'bb_mutant_returns_zero', 'bb_mutant_writes_first_argument'],
    'writes_far_vector_field': ['bb_mutant_does_nothing', 'bb_mutant_returns_zero', 'bb_mutant_writes_first_argument'],
    'passes_zero_to_member_at_8_slot': ['bb_mutant_does_nothing', 'bb_mutant_returns_zero'],
    # Slot 0x28 with rdx passed whole: for the members at 0x28 it checks the zero extension alone.
    'passes_bool_to_virtual_slot': ['bb_mutant_does_nothing', 'bb_mutant_returns_zero',
                                    'bb_mutant_passes_whole_third_to_slot_0x28',
                                    'bb_mutant_passes_sign_extended_flag_to_slot_0x28'],
})


# Families from batch 29.
READER_SIZE = 0x60   # the reader: source pointer at 0x10, position at 0x18, error flag at 0x58


def stream_read_cases(address: str, value: int | None) -> list[dict]:
    """A read through the source the reader holds at +0x10: the reader's own table and the
    source's table are different stub sets, so reading from the wrong object or slot returns
    another value; the stubs compare the source alone (the read passes nothing else). The value
    goes four bytes into a buffer of distinct bytes, so the store's width shows; the reader's
    position and error flag start as distinct bytes (a wrapping position in the second reader)."""
    out = []
    for case_id, seed, position in (('reader_a', 7, 0x00001234), ('reader_b', 151, 0xfffffffe)):
        case = forward_case(address, case_id, seed, 0, member=0x10, argc=1)
        pattern = bytearray.fromhex(object_bytes(seed, READER_SIZE))
        pattern[0x18:0x1c] = position.to_bytes(4, 'little')
        pattern[0x58] = 0xa5
        case['buffers']['object'] = {'size': READER_SIZE, 'bytes': pattern.hex()}
        case['buffers']['value'] = {'size': PROBE_SIZE, 'bytes': probe_bytes(seed + 5)}
        case['args']['rsi'] = 'buf:value+0x4'
        case['returns'] = 'i8'
        out.append(case)
    return out


LEVEL_OWNER_SIZE = 0xd0
LEVEL_EVENT_SIZE = 0x40


def level_request_cases(address: str, value: int | None) -> list[dict]:
    """The level request with K = VALUE: levels K (requested), K + 1 (not), 0 and 0xffffffff (an
    unsigned compare; a signed one requests it), and each condition failing on its own (owner
    disabled, handled nonzero, the event without flag 0x10 but with its other bits). The owner's
    request flag starts as 0 and its bytes are distinct; rax is scratch (void)."""
    limit = value or 0
    out = []
    variants = [('level_at_limit', 1, 0, 0x10, limit), ('level_above_limit', 1, 0, 0x10, limit + 1),
                ('level_zero', 1, 0, 0x10, 0), ('level_all_bits', 1, 0, 0x10, 0xffffffff),
                ('disabled', 0, 0, 0x10, limit), ('handled', 1, 1, 0x10, limit),
                ('handled_high_bits', 1, 0x80000000, 0x10, limit), ('event_without_flag', 1, 0, 0xef, limit),
                ('event_all_flags', 1, 0, 0xff, 0)]
    for seed, (case_id, enabled, handled, flags, level) in enumerate(variants, 31):
        owner = bytearray.fromhex(object_bytes(seed, LEVEL_OWNER_SIZE))
        owner[0x68] = enabled
        owner[0xc0] = 0
        owner[0xc4:0xc8] = level.to_bytes(4, 'little')
        event = bytearray.fromhex(probe_bytes(seed + 1, LEVEL_EVENT_SIZE))
        event[0x3d] = flags
        case = base_case(address, case_id, 'void')
        case['buffers'] = {'owner': {'size': LEVEL_OWNER_SIZE, 'bytes': owner.hex()},
                           'event': {'size': LEVEL_EVENT_SIZE, 'bytes': event.hex()}}
        case['args'] = {'rdi': 'buf:owner+0x0', 'rsi': 'buf:event+0x0', 'rdx': hex(0x5a5a5a5a_00000000 | handled)}
        out.append(case)
    return out


STREAM_READ_MUTANTS = ['bb_mutant_does_nothing', 'bb_mutant_returns_zero',
                       'bb_mutant_stream_read_keeps_error_flag', 'bb_mutant_stream_read_word_advancing_by_one',
                       'bb_mutant_stream_read_dword_storing_a_word', 'bb_mutant_stream_read_qword_from_reader']

CASES.update({
    'reads_byte_from_stream_source': stream_read_cases,
    'reads_word_from_stream_source': stream_read_cases,
    'reads_dword_from_stream_source': stream_read_cases,
    'reads_qword_from_stream_source': stream_read_cases,
    'requests_level_at_most_k_on_flagged_event': level_request_cases,
})

MUTANTS.update({
    # Each stream mutant is one width's read with one thing wrong, so it is a near miss for that
    # width (and a wrong slot or width for the others).
    'reads_byte_from_stream_source': STREAM_READ_MUTANTS,
    'reads_word_from_stream_source': STREAM_READ_MUTANTS,
    'reads_dword_from_stream_source': STREAM_READ_MUTANTS,
    'reads_qword_from_stream_source': STREAM_READ_MUTANTS,
    # K = 3 with one rule wrong: a near miss for the members with K = 3, a wrong K for the others
    # (verify adds the neighbouring K too).
    'requests_level_at_most_k_on_flagged_event': ['bb_mutant_does_nothing', 'bb_mutant_requests_level_signed',
                                                  'bb_mutant_requests_level_ignoring_handled'],
})


# Batch 29 delegate calls.
def bool_fourth_delegate_cases(address: str, value: int | None) -> list[dict]:
    """delegate_cases, plus fourth arguments whose low byte is 0x80, 0xff and 0 under nonzero upper
    bits: the stubs compare rcx whole, so only a zero extension of cl passes."""
    out = delegate_cases(address, 'forwards_bool_fourth_to_delegate_at_0x10')
    for case_id, fourth in BOOL_THIRD_ARGUMENTS:
        case = copy.deepcopy(out[0])
        case['id'] = case_id
        case['args']['rcx'] = hex(fourth)
        out.append(case)
    return out


BATCH_29_DELEGATES = ('calls_delegate_with_qword_at_0x20', 'forwards_to_bound_delegate_at_8',
                      'forwards_to_flagged_delegate_at_0x10', 'forwards_to_delegate_at_8',
                      'returns_delegate_at_0x18_with_dword_at_0x40_or_zero', 'calls_delegate_at_0x18_with_qword_at_0x40',
                      'calls_delegate_at_0x18_with_dwords_at_0x40_and_0x44', 'forwards_three_arguments_to_delegate_at_0x10')
for family in BATCH_29_DELEGATES:
    CASES[family] = (lambda name: lambda address, value: delegate_cases(address, name))(family)
CASES['forwards_bool_fourth_to_delegate_at_0x10'] = bool_fourth_delegate_cases

MUTANTS.update({
    # The called-directly mutants skip the virtual dispatch at the family's own offsets (the
    # virtual cases tell them apart). On a plain forwarder that mutant jumps to the slot offset
    # itself and faults, so the forwarders get one that dispatches correctly but passes 0 as the
    # second argument.
    'calls_delegate_with_qword_at_0x20': ['bb_mutant_does_nothing', 'bb_mutant_returns_zero', 'bb_mutant_delegate_0x8_0x10_called_directly'],
    'forwards_to_bound_delegate_at_8': ['bb_mutant_does_nothing', 'bb_mutant_returns_zero', 'bb_mutant_delegate_0x8_0x10_without_second'],
    'forwards_to_flagged_delegate_at_0x10': ['bb_mutant_does_nothing', 'bb_mutant_returns_zero', 'bb_mutant_delegate_0x10_0x18_without_second'],
    'forwards_to_delegate_at_8': ['bb_mutant_does_nothing', 'bb_mutant_returns_zero', 'bb_mutant_delegate_0x8_0x10_without_second'],
    'returns_delegate_at_0x18_with_dword_at_0x40_or_zero': ['bb_mutant_does_nothing', 'bb_mutant_returns_zero', 'bb_mutant_delegate_0x18_0x20_called_directly'],
    'calls_delegate_at_0x18_with_qword_at_0x40': ['bb_mutant_does_nothing', 'bb_mutant_returns_zero', 'bb_mutant_delegate_0x18_0x20_called_directly'],
    'calls_delegate_at_0x18_with_dwords_at_0x40_and_0x44': ['bb_mutant_does_nothing', 'bb_mutant_returns_zero', 'bb_mutant_delegate_0x18_0x20_called_directly'],
    'forwards_bool_fourth_to_delegate_at_0x10': ['bb_mutant_does_nothing', 'bb_mutant_returns_zero', 'bb_mutant_delegate_0x10_0x18_called_directly'],
    'forwards_three_arguments_to_delegate_at_0x10': ['bb_mutant_does_nothing', 'bb_mutant_returns_zero', 'bb_mutant_delegate_0x10_0x18_without_second'],
})


# Batch 30: records, list sizes and guarded calls.
def pointer_flagged_count_cases(address: str, value: int | None) -> list[dict]:
    """A record of distinct bytes filled from a pointer, a capacity (bit 31 clear, set already, and
    under nonzero upper register bits) and a count (5, 0 wrapping to all bits set, and the lowest
    32-bit value wrapping to the highest)."""
    out = []
    for case_id, seed, pointer, capacity, count in (
            ('capacity_low', 3, 0x1122334455667788, 0xdeadbeef00000010, 0xcafef00d00000005),
            ('capacity_flag_set', 101, 0x0123456789abcdef, 0xffffffff80000003, 0x0000000100000000),
            ('count_lowest', 57, 0, 0x000000007fffffff, 0x0000000080000000)):
        case = base_case(address, case_id, 'void')
        case['buffers'] = {'object': {'size': PROBE_SIZE, 'bytes': probe_bytes(seed)}}
        case['args'] = {'rdi': 'buf:object+0x8', 'rsi': hex(pointer), 'rdx': hex(capacity), 'rcx': hex(count),
                        'rax': hex(RAX_SEED)}
        out.append(case)
    return out


def pending_state_cases(address: str, value: int | None) -> list[dict]:
    """An object of distinct bytes reset with keep false and true, each under nonzero upper bits of
    rsi (a bool is its low byte)."""
    out = []
    for case_id, seed, keep in (('reset', 3, 0xa5a5a5a5a5a5a500), ('kept', 101, 0x5a5a5a5a5a5a5a01),
                                ('reset_b', 57, 0x0000000100000000)):
        case = base_case(address, case_id, 'void')
        case['buffers'] = {'object': {'size': PROBE_SIZE, 'bytes': probe_bytes(seed)}}
        case['args'] = {'rdi': 'buf:object', 'rsi': hex(keep), 'rax': hex(RAX_SEED)}
        out.append(case)
    return out


MASKED_SOURCE_SIZE = 0x110


def masked_word_cases(address: str, value: int | None) -> list[dict]:
    """The word the object at +0x10 points at through its +0x100: all bits set, distinct bytes, and
    no object at +0x10 (the fallback at 0xc of an object of distinct bytes)."""
    out = []
    for case_id, seed, word in (('all_bits', 3, 'ffffffff'), ('distinct', 101, None), ('no_source', 57, None)):
        case = base_case(address, case_id, 'i32')
        case['buffers'] = {'object': {'size': PROBE_SIZE, 'bytes': probe_bytes(seed)},
                           'source': {'size': MASKED_SOURCE_SIZE, 'bytes': object_bytes(seed + 1, MASKED_SOURCE_SIZE)},
                           'word': {'size': PROBE_SIZE, 'bytes': probe_bytes(seed + 2)}}
        if case_id == 'no_source':
            case['memory'] = [{'addr': 'buf:object+0x10', 'bytes': '00' * 8}]
        else:
            case['memory'] = [{'addr': 'buf:object+0x10', 'pointer': 'source'},
                              {'addr': 'buf:source+0x100', 'pointer': 'word+0x4'}]
            if word is not None:
                case['memory'].append({'addr': 'buf:word+0x4', 'bytes': word})
        case['args'] = {'rdi': 'buf:object', 'rax': hex(RAX_SEED)}
        out.append(case)
    return out


LIST_COUNTS = (2, 5, 0x20000000, 0x7fffffff)          # above 1: 8 bytes per entry plus 4, wrapping
SMALL_LIST_COUNTS = (1, 0, -1, -0x80000000)          # 1 or less: the tested entry decides
DWORD_ENTRIES = ('00000000', '00000080', '01000000')
FLOAT_ENTRIES = ('00000000', '00000080', '0000c07f', '0000803f', '01000000')  # 0.0, -0.0, NaN, 1.0, denormal
TESTED_INDEX = 3


def list_size_cases(address: str, entries: tuple[str, ...], indexed: bool) -> list[dict]:
    """A list of distinct bytes at +0x10 of an object of distinct bytes, with each count above 1
    and, for each count of 1 or less, each tested ENTRIES value. The indexed family tests entry 3
    (rsi under nonzero upper bits), and the first entry holds a different value, so testing the
    wrong entry shows."""
    out = []
    tested = TESTED_INDEX if indexed else 0
    choices = [(count, entries[0]) for count in LIST_COUNTS]
    choices += [(count, entry) for count in SMALL_LIST_COUNTS for entry in entries]
    for n, (count, entry) in enumerate(choices):
        case = base_case(address, f'count_{count & 0xffffffff:x}_entry_{entry}', 'i32')
        case['buffers'] = {'object': {'size': PROBE_SIZE, 'bytes': probe_bytes(3 + n)},
                           'entries': {'size': PROBE_SIZE, 'bytes': probe_bytes(101 + n)}}
        case['memory'] = [{'addr': 'buf:object+0x10', 'pointer': 'entries'},
                          {'addr': 'buf:object+0x18', 'bytes': (count & 0xffffffff).to_bytes(4, 'little').hex()},
                          {'addr': f'buf:entries+0x{4 * tested:x}', 'bytes': entry}]
        if indexed:
            other = entries[1] if entry == entries[0] else entries[0]
            case['memory'].append({'addr': 'buf:entries+0x0', 'bytes': other})
        case['args'] = {'rdi': 'buf:object', 'rsi': hex(0xdeadbeef00000000 | tested), 'rax': hex(RAX_SEED)}
        out.append(case)
    return out


SIZE_ANSWERS = (('answer_zero', 0), ('answer_wraps_to_zero', 0xfffffffc), ('answer_all_bits', 0xffffffff))


def size_from_member_cases(address: str, value: int | None) -> list[dict]:
    """Slot 0x48 of the object at +0x28 (a stub checking that it gets that object and 0): its
    default answer (upper bits set), 0, two answers that wrap when 4 is added, and no object."""
    out = forward_pair(address, 0x48, member=0x28, argc=2)
    answer_stub = stub_address(1, 0x48 // 8)
    for case_id, answer in SIZE_ANSWERS:
        case = copy.deepcopy(out[0])
        case['id'] = case_id
        for stub in case['stubs']:
            if stub['address'] == answer_stub:
                stub['ret'] = 0x5a5a5a5a00000000 | answer
        out.append(case)
    out.append(null_member_case(out[0], 0x28))
    for case in out:
        case['returns'] = 'i32'
    return out


def forward_or_error_cases(address: str, value: int | None) -> list[dict]:
    """The first slot of the object at +0x20 with the six arguments, and no object there."""
    out = forward_pair(address, 0, member=0x20)
    return out + [null_member_case(out[0], 0x20)]


def dword_to_second_argument_cases(address: str, value: int | None) -> list[dict]:
    """Slot 0x48 of the object in rsi (its own table of stubs, which check the object and a
    zero-extended edx: rdx enters with upper bits set), rdi a probe buffer; and rsi null."""
    out = []
    for case in forward_pair(address, 0x48, argc=2):
        case['args'].update({'rdi': 'buf:probe+0x8', 'rsi': 'buf:object+0x0'})
        out.append(case)
    null = copy.deepcopy(out[0])
    null['id'] = 'no_target'
    null['args']['rsi'] = '0x0'
    return out + [null]


CASES.update({
    'stores_pointer_flagged_count_and_last_index': pointer_flagged_count_cases,
    'resets_pending_state_unless_kept': pending_state_cases,
    'masked_dword_through_pointer_at_0x10_or_fallback': masked_word_cases,
    'size_of_dword_list_at_0x10': lambda address, value: list_size_cases(address, DWORD_ENTRIES, False),
    'size_of_float_list_at_0x10': lambda address, value: list_size_cases(address, FLOAT_ENTRIES, False),
    'size_of_indexed_float_list_at_0x10': lambda address, value: list_size_cases(address, FLOAT_ENTRIES, True),
    'size_from_member_at_0x28_slot_0x48': size_from_member_cases,
    'forwards_to_member_at_0x20_or_returns_error': forward_or_error_cases,
    'forwards_dword_to_second_argument_slot_0x48': dword_to_second_argument_cases,
})

MUTANTS.update({
    'stores_pointer_flagged_count_and_last_index': ['bb_mutant_does_nothing', 'bb_mutant_stores_capacity_without_flag',
                                                    'bb_mutant_stores_count_as_last_index'],
    'resets_pending_state_unless_kept': ['bb_mutant_does_nothing', 'bb_mutant_resets_pending_always',
                                         'bb_mutant_resets_pending_when_kept', 'bb_mutant_resets_pending_keeping_second'],
    'masked_dword_through_pointer_at_0x10_or_fallback': ['bb_mutant_returns_zero', 'bb_mutant_masked_word_unmasked',
                                                         'bb_mutant_masked_word_24_bits', 'bb_mutant_masked_word_fallback_at_8'],
    'size_of_dword_list_at_0x10': ['bb_mutant_returns_zero', 'bb_mutant_list_size_seven_per_entry',
                                   'bb_mutant_list_size_single_always_four', 'bb_mutant_list_size_unsigned_count'],
    'size_of_float_list_at_0x10': ['bb_mutant_returns_zero', 'bb_mutant_list_size_seven_per_entry',
                                   'bb_mutant_float_list_size_testing_bits', 'bb_mutant_float_list_size_nan_as_zero'],
    'size_of_indexed_float_list_at_0x10': ['bb_mutant_returns_zero', 'bb_mutant_list_size_seven_per_entry',
                                           'bb_mutant_float_list_size_testing_bits', 'bb_mutant_indexed_list_size_nan_as_zero',
                                           'bb_mutant_indexed_list_size_testing_first'],
    'size_from_member_at_0x28_slot_0x48': ['bb_mutant_returns_zero', 'bb_mutant_member_size_zero_without_object',
                                           'bb_mutant_member_size_adding_four_always', 'bb_mutant_member_size_passing_one'],
    'forwards_to_member_at_0x20_or_returns_error': ['bb_mutant_returns_zero', 'bb_mutant_forward_at_0x20_zero_without_target',
                                                    'bb_mutant_forward_at_0x20_second_slot'],
    'forwards_dword_to_second_argument_slot_0x48': ['bb_mutant_returns_zero', 'bb_mutant_dword_forward_whole_register',
                                                    'bb_mutant_dword_forward_error_without_target'],
})


# Batch 31: armed pair, state advance, size report, versioned reads and chained virtual calls.
ARMED_PAIR_CHOICES = (
    # case id, armed byte, first key at 0x14, second key at 0x10, first argument, second argument
    ('match', 0x01, 0x11223344, 0x55667788, 0xdeadbeef11223344, 0xcafef00d55667788),
    ('match_armed_high', 0x80, 0x80000001, 0xffffffff, 0x0000000180000001, 0x00000000ffffffff),
    ('not_armed', 0x00, 0x11223344, 0x55667788, 0x11223344, 0x55667788),
    ('first_key_differs', 0x01, 0x11223344, 0x55667788, 0x11223345, 0x55667788),
    ('second_key_differs', 0x01, 0x11223344, 0x55667788, 0x11223344, 0xd5667788),
    ('keys_swapped', 0x01, 0x11223344, 0x55667788, 0x55667788, 0x11223344),
)


def armed_pair_cases(address: str, value: int | None) -> list[dict]:
    """An armed (any nonzero byte at 0x19) or unarmed record whose keys match the arguments (under
    nonzero upper register bits), or differ in one key, or come swapped."""
    out = []
    for n, (case_id, armed, first, second, first_argument, second_argument) in enumerate(ARMED_PAIR_CHOICES):
        case = base_case(address, case_id, 'i8')
        case['buffers'] = {'object': {'size': PROBE_SIZE, 'bytes': probe_bytes(3 + 17 * n)}}
        case['memory'] = [{'addr': 'buf:object+0x10', 'bytes': second.to_bytes(4, 'little').hex()},
                          {'addr': 'buf:object+0x14', 'bytes': first.to_bytes(4, 'little').hex()},
                          {'addr': 'buf:object+0x19', 'bytes': f'{armed:02x}'}]
        case['args'] = {'rdi': 'buf:object', 'rsi': hex(first_argument), 'rdx': hex(second_argument),
                        'rax': hex(RAX_SEED)}
        out.append(case)
    return out


ADVANCING_STATE_SIZE = 0x50   # room for the blocked byte at 0x40
ADVANCE_CHOICES = (('blocked', 0x01, True, 5), ('blocked_high', 0x80, False, 5), ('pending', 0x00, True, 5),
                   ('advances', 0x00, False, 5), ('advances_wrapping', 0x00, False, 0xffffffff))


def advance_cases(address: str, value: int | None) -> list[dict]:
    """A record of distinct bytes, blocked (any nonzero byte at 0x40) or not, with something
    pending at 0x28 or not, and a state that counts up or wraps."""
    out = []
    for n, (case_id, blocked, pending, state) in enumerate(ADVANCE_CHOICES):
        case = base_case(address, case_id, 'void')
        case['buffers'] = {'object': {'size': ADVANCING_STATE_SIZE, 'bytes': probe_bytes(5 + 23 * n, ADVANCING_STATE_SIZE)}}
        case['memory'] = [{'addr': 'buf:object+0xc', 'bytes': state.to_bytes(4, 'little').hex()},
                          {'addr': 'buf:object+0x40', 'bytes': f'{blocked:02x}'}]
        if not pending:
            case['memory'].append({'addr': 'buf:object+0x28', 'bytes': '00' * 8})
        case['args'] = {'rdi': 'buf:object', 'rax': hex(RAX_SEED)}
        out.append(case)
    return out


SIZE_REPORT_CHOICES = (
    # case id, output given, kind (rdx), size at r8
    ('no_output', False, 1, 0x1122334455667788),
    ('kind_1_room', True, 1, 4),
    ('kind_1_short', True, 1, 3),
    ('kind_1_huge', True, 1, 0x8000000000000000),
    ('kind_1_upper_bits', True, 0xdeadbeef00000001, 0x10),
    ('kind_0', True, 0, 0x10),
    ('kind_2', True, 2, 0x10),
    ('kind_minus_1', True, 0xffffffff, 0x10),
)


def size_report_cases(address: str, value: int | None) -> list[dict]:
    """The query with no output (the size buffer of distinct bytes gets 4), and with an output of
    distinct bytes for kind 1 with exactly enough room, too little, a size with bit 63 set (an
    unsigned compare clears) and kind 1 under nonzero upper bits; and other kinds."""
    out = []
    for n, (case_id, output, kind, size) in enumerate(SIZE_REPORT_CHOICES):
        case = base_case(address, case_id, 'i8')
        case['buffers'] = {'self': {'size': PROBE_SIZE, 'bytes': probe_bytes(7 + n)},
                           'output': {'size': PROBE_SIZE, 'bytes': probe_bytes(61 + n)},
                           'size': {'size': PROBE_SIZE, 'bytes': probe_bytes(113 + n)}}
        case['memory'] = [{'addr': 'buf:size+0x8', 'bytes': size.to_bytes(8, 'little').hex()}]
        case['args'] = {'rdi': 'buf:self', 'rsi': 'buf:self+0x20', 'rdx': hex(kind),
                        'rcx': 'buf:output+0x4' if output else '0x0', 'r8': 'buf:size+0x8', 'rax': hex(RAX_SEED)}
        out.append(case)
    return out


LAYOUT_VERSIONS = (2, 3, 4, 0, 0x80000000, 0xffffffff)
VERSIONED_DATA_SIZE = 0xc8


def versioned_case(address: str, case_id: str, seed: int, version: int) -> dict:
    """An owner of distinct bytes with its context at +8 (whose +0x88 points at the layout
    version) and its data at +0x10, all buffers of distinct bytes."""
    case = base_case(address, case_id, 'i64')
    case['buffers'] = {'owner': {'size': PROBE_SIZE, 'bytes': probe_bytes(seed)},
                       'context': {'size': 0xa0, 'bytes': probe_bytes(seed + 1, 0xa0)},
                       'layout': {'size': PROBE_SIZE, 'bytes': probe_bytes(seed + 2)},
                       'data': {'size': VERSIONED_DATA_SIZE, 'bytes': probe_bytes(seed + 3, VERSIONED_DATA_SIZE)}}
    case['memory'] = [{'addr': 'buf:owner+0x8', 'pointer': 'context'},
                      {'addr': 'buf:context+0x88', 'pointer': 'layout+0x4'},
                      {'addr': 'buf:layout+0x4', 'bytes': version.to_bytes(4, 'little').hex()},
                      {'addr': 'buf:owner+0x10', 'pointer': 'data'}]
    case['args'] = {'rdi': 'buf:owner', 'rax': hex(RAX_SEED)}
    return case


def versioned_cases(address: str, value: int | None) -> list[dict]:
    """Each layout version (below 3, 3, above, and with bit 31 set, where a signed compare
    differs)."""
    return [versioned_case(address, f'version_{version:x}', 9 + 13 * n, version)
            for n, version in enumerate(LAYOUT_VERSIONS)]


def versioned_pair_cases(address: str, value: int | None) -> list[dict]:
    """versioned_cases with the pair at +0x10, and no pair there."""
    out = versioned_cases(address, value)
    null = copy.deepcopy(out[1])
    null['id'] = 'no_pair'
    null['memory'] = [m for m in null['memory'] if m['addr'] != 'buf:owner+0x10']
    null['memory'].append({'addr': 'buf:owner+0x10', 'bytes': '00' * 8})
    return out + [null]


def chained_call_cases(address: str, slot: int) -> list[dict]:
    """Slot 0x38 of the object (a stub checking only the object) returns an inner object with its
    own table, whose slot SLOT compares two arguments; rsi enters seeded."""
    out = []
    for seed in (71, 163):
        case = own_table_case(address, f'seed_{seed}', seed, {0x38: 1})
        case['buffers']['inner'] = {'size': PROBE_SIZE, 'bytes': probe_bytes(seed + 1)}
        stubbed_table(case, 'inner', 1, seed, {slot: 2})
        for stub in case['stubs']:
            if stub['address'] == record_stub(0, 0x38 // 8):
                stub['ret'] = 'buf:inner'
        out.append(case)
    return out


CASES.update({
    'marks_hit_when_armed_pair_matches': armed_pair_cases,
    'advances_state_unless_blocked': advance_cases,
    'reports_size_or_clears_dword_output': size_report_cases,
    'versioned_qword_at_0x70_or_0xb8': versioned_cases,
    'versioned_qword_from_pair_at_0x10': versioned_pair_cases,
    'tail_calls_far_slot_of_what_0x38_returns': lambda address, value: chained_call_cases(address, value),
    'passes_zero_to_0x88_of_what_0x38_returns': lambda address, value: chained_call_cases(address, 0x88),
})

MUTANTS.update({
    'marks_hit_when_armed_pair_matches': ['bb_mutant_returns_zero', 'bb_mutant_armed_pair_ignoring_armed',
                                          'bb_mutant_armed_pair_keys_swapped', 'bb_mutant_armed_pair_without_mark'],
    'advances_state_unless_blocked': ['bb_mutant_does_nothing', 'bb_mutant_advance_ignoring_pending',
                                      'bb_mutant_advance_blocked_counts_up', 'bb_mutant_advance_without_mark'],
    'reports_size_or_clears_dword_output': ['bb_mutant_returns_zero', 'bb_mutant_size_report_signed_size',
                                            'bb_mutant_size_report_any_kind', 'bb_mutant_size_report_true_after_clear'],
    'versioned_qword_at_0x70_or_0xb8': ['bb_mutant_returns_zero', 'bb_mutant_versioned_qword_signed_version',
                                        'bb_mutant_versioned_qword_from_version_4', 'bb_mutant_versioned_qword_swapped'],
    'versioned_qword_from_pair_at_0x10': ['bb_mutant_returns_zero', 'bb_mutant_versioned_pair_signed_version',
                                          'bb_mutant_versioned_pair_from_version_4', 'bb_mutant_versioned_pair_swapped'],
    # The slot 0x98 mutants are a near miss for K = 0x98 and a wrong slot for K = 0x90.
    'tail_calls_far_slot_of_what_0x38_returns': ['bb_mutant_does_nothing', 'bb_mutant_chained_0x98_on_object_itself',
                                                 'bb_mutant_chained_0x98_without_argument'],
    'passes_zero_to_0x88_of_what_0x38_returns': ['bb_mutant_does_nothing', 'bb_mutant_chained_0x88_passing_argument',
                                                 'bb_mutant_chained_0x88_on_object_itself'],
})


# Batch 32: small records, flags and indexed pairs.
SMALL_RECORD_SIZE = 0xd0   # room for every field these families touch (0xb8 the farthest)


def record_case(address: str, case_id: str, seed: int, returns: str, fields: dict[int, str] | None = None,
                args: dict[str, str | int] | None = None) -> dict:
    """An object of distinct bytes in rdi (FIELDS overwritten at their offsets, as hex bytes), rax
    seeded, the other registers from ARGS (integers or buffer addresses)."""
    case = base_case(address, case_id, returns)
    case['buffers'] = {'object': {'size': SMALL_RECORD_SIZE, 'bytes': probe_bytes(seed, SMALL_RECORD_SIZE)}}
    case['memory'] = [{'addr': f'buf:object+0x{offset:x}', 'bytes': value} for offset, value in (fields or {}).items()]
    case['args'] = {'rdi': 'buf:object', 'rax': hex(RAX_SEED)}
    for register, value in (args or {}).items():
        case['args'][register] = value if isinstance(value, str) else hex(value)
    return case


def dword(value: int) -> str:
    return (value & 0xffffffff).to_bytes(4, 'little').hex()


def qword(value: int) -> str:
    return (value & WORD_MASK).to_bytes(8, 'little').hex()


def counted_list_cases(address: str, value: int | None) -> list[dict]:
    """Counts 0, 5, -1 and one that wraps when multiplied by 8; the call counter (four bytes into
    a buffer of distinct bytes) at a value that wraps too."""
    out = []
    for n, (count, calls) in enumerate(((0, 7), (5, 0xffffffff), (-1, 0x80000000), (0x20000000, 0))):
        case = record_case(address, f'count_{count & 0xffffffff:x}', 3 + 11 * n, 'i32', {0x18: dword(count)},
                           {'rsi': 'buf:calls+0x4'})
        case['buffers']['calls'] = {'size': PROBE_SIZE, 'bytes': probe_bytes(40 + n)}
        case['memory'].append({'addr': 'buf:calls+0x4', 'bytes': dword(calls)})
        out.append(case)
    return out


def two_words_and_dword_cases(address: str, value: int | None) -> list[dict]:
    """Values under nonzero upper register bits, so a wider store shows."""
    return [record_case(address, case_id, seed, 'i8', None, {'rsi': first, 'rdx': second, 'rcx': third})
            for case_id, seed, first, second, third in (
                ('values_a', 3, 0xdeadbeef00011234, 0xcafef00d0002abcd, 0x123456789abcdef0),
                ('values_b', 101, 0xffffffffffff8000, 0x00000001ffff7fff, 0xffffffff80000001))]


def constant_store_cases(returns: str):
    def cases(address: str, value: int | None) -> list[dict]:
        """Objects of distinct bytes from two seeds."""
        return [record_case(address, 'object_a', 3, returns), record_case(address, 'object_b', 101, returns)]
    return cases


def dword_field_cases(offset: int):
    def cases(address: str, value: int | None) -> list[dict]:
        """The dword at OFFSET: zero, all bits set, bit 31 alone, the highest 31-bit value and
        distinct bytes."""
        out = [record_case(address, 'distinct', 3, 'i32')]
        for n, field in enumerate((0, 0xffffffff, 0x80000000, 0x7fffffff)):
            out.append(record_case(address, f'value_{field:x}', 20 + n, 'i32', {offset: dword(field)}))
        return out
    return cases


def qword_above_one_cases(address: str, value: int | None) -> list[dict]:
    """The qword at 0x98: 0, 1, 2 and one with bit 63 set (an unsigned compare says above)."""
    return [record_case(address, f'value_{field:x}', 5 + n, 'i8', {0x98: qword(field)})
            for n, field in enumerate((0, 1, 2, 0x8000000000000000, 0x100000000))]


def two_qwords_differ_cases(address: str, value: int | None) -> list[dict]:
    """Equal qwords, distinct ones, and ones that differ only in the upper half."""
    return [record_case(address, 'distinct', 3, 'i8'),
            record_case(address, 'equal', 7, 'i8', {0x18: qword(0x123456789), 0x30: qword(0x123456789)}),
            record_case(address, 'upper_differs', 11, 'i8', {0x18: qword(0x100000005), 0x30: qword(0x200000005)})]


def power_of_two_cases(address: str, value: int | None) -> list[dict]:
    """0, 1, powers of two, the top bit, and values with two bits set, under nonzero upper bits."""
    out = []
    for n, field in enumerate((0, 1, 2, 0x80000000, 3, 0x80000001, 0x00010000, 0x7fffffff, 0xffffffff)):
        case = base_case(address, f'value_{field:x}', 'i32')
        case['args'] = {'rdi': hex(0xa5a5a5a500000000 | field), 'rax': hex(RAX_SEED)}
        out.append(case)
    return out


def two_qword_store_cases(address: str, value: int | None) -> list[dict]:
    """Two distinct values each from two seeds."""
    return [record_case(address, 'values_a', 3, 'i8', None, {'rsi': 0x1122334455667788, 'rdx': 0x99aabbccddeeff00}),
            record_case(address, 'values_b', 101, 'i8', None, {'rsi': 0xffffffff00000001, 'rdx': 0})]


def output_clear_cases(address: str, value: int | None) -> list[dict]:
    """Outputs four bytes into buffers of distinct bytes, so a wider or narrower store shows."""
    out = []
    for case_id, seed in (('outputs_a', 3), ('outputs_b', 101)):
        case = record_case(address, case_id, seed, 'void', None, {'rsi': 'buf:first+0x4', 'rdx': 'buf:second+0x4'})
        case['buffers'].update({'first': {'size': PROBE_SIZE, 'bytes': probe_bytes(seed + 1)},
                                'second': {'size': PROBE_SIZE, 'bytes': probe_bytes(seed + 2)}})
        out.append(case)
    return out


def pointer_copy_cases(address: str, value: int | None) -> list[dict]:
    """The object at 0x50 a buffer of distinct bytes, from two seeds."""
    out = []
    for case_id, seed in (('source_a', 3), ('source_b', 101)):
        case = record_case(address, case_id, seed, 'void')
        case['buffers']['source'] = {'size': PROBE_SIZE, 'bytes': probe_bytes(seed + 1)}
        case['memory'].append({'addr': 'buf:object+0x50', 'pointer': 'source'})
        out.append(case)
    return out


PAIR_ARRAY_ELEMENTS = 8
PAIR_INDEXES = (0, 3, -2)   # the array pointer starts two elements into its buffer


def indexed_pair_cases(returns: str):
    def cases(address: str, value: int | None) -> list[dict]:
        """An array of pairs of distinct bytes two elements into its buffer, at indexes 0, 3 and
        -2 (a signed index reaches before the pointer), under nonzero upper bits of rsi; the
        stored value (rdx) distinct."""
        out = []
        for n, index in enumerate(PAIR_INDEXES):
            case = record_case(address, f'index_{index & 0xffffffff:x}', 3 + 13 * n, returns, None,
                               {'rsi': 0xdeadbeef00000000 | (index & 0xffffffff), 'rdx': 0x0123456789abcdef})
            case['buffers']['pairs'] = {'size': 0x10 * PAIR_ARRAY_ELEMENTS, 'bytes': probe_bytes(50 + n, 0x80)}
            case['memory'].append({'addr': 'buf:object+0x0', 'pointer': 'pairs+0x20'})
            out.append(case)
        return out
    return cases


def nothing_pending_cases(address: str, value: int | None) -> list[dict]:
    """Something pending at 0x28 (distinct bytes) or nothing, with a state that counts up or wraps."""
    return [record_case(address, 'pending', 3, 'void'),
            record_case(address, 'advances', 7, 'void', {0x28: qword(0), 0xc: dword(5)}),
            record_case(address, 'advances_wrapping', 11, 'void', {0x28: qword(0), 0xc: dword(0xffffffff)}),
            record_case(address, 'pending_upper_half', 13, 'void', {0x28: qword(0x100000000)})]


def dword_entry_copy_cases(address: str, value: int | None) -> list[dict]:
    """An array of distinct bytes at 0x18 with indexes under nonzero upper bits (zero-extended),
    the same index twice, and no array."""
    out = []
    for n, (case_id, to, source) in enumerate((('copy', 2, 7), ('same', 4, 4), ('copy_back', 9, 1))):
        case = record_case(address, case_id, 3 + 13 * n, 'void', None,
                           {'rsi': 0xffffffff00000000 | to, 'rdx': 0x8000000100000000 | source})
        case['buffers']['entries'] = {'size': PROBE_SIZE, 'bytes': probe_bytes(70 + n)}
        case['memory'].append({'addr': 'buf:object+0x18', 'pointer': 'entries'})
        out.append(case)
    out.append(record_case(address, 'no_array', 5, 'void', {0x18: qword(0)}, {'rsi': 2, 'rdx': 7}))
    return out


def dword_pair_cases(address: str, value: int | None) -> list[dict]:
    """Equal pairs, and pairs that differ in the first or the second dword only."""
    out = []
    for n, (case_id, left, right) in enumerate((('equal', (5, -7), (5, -7)), ('first_differs', (5, -7), (6, -7)),
                                                 ('second_differs', (5, -7), (5, 7)), ('both_differ', (1, 2), (3, 4)))):
        case = record_case(address, case_id, 3 + 13 * n, 'i8', {0: dword(left[0]) + dword(left[1])},
                           {'rsi': 'buf:right+0x8'})
        case['buffers']['right'] = {'size': PROBE_SIZE, 'bytes': probe_bytes(90 + n)}
        case['memory'].append({'addr': 'buf:right+0x8', 'bytes': dword(right[0]) + dword(right[1])})
        out.append(case)
    return out


CASES.update({
    'sizes_list_at_0x18_counting_calls': counted_list_cases,
    'stores_two_words_and_dword_returning_true': two_words_and_dword_cases,
    'stores_minus_two_at_0x10_returning_zero': constant_store_cases('i32'),
    'next_31_bit_value_after_dword_at_0xc': dword_field_cases(0xc),
    'qword_at_0x98_above_one': qword_above_one_cases,
    'low_31_bits_of_dword_at_8': dword_field_cases(0x8),
    'qwords_at_0x18_and_0x30_differ': two_qwords_differ_cases,
    'is_zero_or_power_of_two': power_of_two_cases,
    'stores_qwords_at_8_and_0x10_returning_true': two_qword_store_cases,
    'clears_qword_and_dword_outputs': output_clear_cases,
    'stores_two_at_8_and_clears_first_returning_self': constant_store_cases('i64'),
    'clears_dword_at_0x28_and_qword_at_0x30': constant_store_cases('void'),
    'copies_qword_0x38_of_pointer_at_0x50_to_0xb8': pointer_copy_cases,
    'second_qword_of_signed_indexed_pair': indexed_pair_cases('i64'),
    'sets_second_qword_of_signed_indexed_pair': indexed_pair_cases('void'),
    'advances_state_when_nothing_pending': nothing_pending_cases,
    'copies_entry_in_dword_array_at_0x18': dword_entry_copy_cases,
    'dword_pairs_equal': dword_pair_cases,
})

MUTANTS.update({
    'sizes_list_at_0x18_counting_calls': ['bb_mutant_returns_zero', 'bb_mutant_sized_list_without_count',
                                          'bb_mutant_sized_list_seven_per_entry'],
    'stores_two_words_and_dword_returning_true': ['bb_mutant_does_nothing', 'bb_mutant_two_words_swapped',
                                                  'bb_mutant_two_words_dword_as_word'],
    'stores_minus_two_at_0x10_returning_zero': ['bb_mutant_returns_zero', 'bb_mutant_stores_minus_one_at_0x10',
                                                'bb_mutant_stores_minus_two_at_0x14'],
    'next_31_bit_value_after_dword_at_0xc': ['bb_mutant_returns_zero', 'bb_mutant_next_value_unmasked',
                                             'bb_mutant_next_value_masked_before_increment'],
    'qword_at_0x98_above_one': ['bb_mutant_returns_zero', 'bb_mutant_qword_above_one_signed', 'bb_mutant_qword_above_zero'],
    'low_31_bits_of_dword_at_8': ['bb_mutant_returns_zero', 'bb_mutant_dword_at_8_unmasked',
                                  'bb_mutant_low_31_bits_of_dword_at_0xc'],
    'qwords_at_0x18_and_0x30_differ': ['bb_mutant_returns_zero', 'bb_mutant_qwords_low_halves_differ',
                                       'bb_mutant_qwords_equal'],
    'is_zero_or_power_of_two': ['bb_mutant_returns_zero', 'bb_mutant_power_of_two_excluding_zero',
                                'bb_mutant_power_of_two_of_whole_register'],
    'stores_qwords_at_8_and_0x10_returning_true': ['bb_mutant_does_nothing', 'bb_mutant_two_qwords_swapped',
                                                   'bb_mutant_two_qwords_first_only'],
    'clears_qword_and_dword_outputs': ['bb_mutant_does_nothing', 'bb_mutant_clears_two_qword_outputs',
                                       'bb_mutant_clears_two_dword_outputs'],
    'stores_two_at_8_and_clears_first_returning_self': ['bb_mutant_does_nothing', 'bb_mutant_stores_two_at_8_returning_self',
                                                        'bb_mutant_stores_two_and_zero_returning_null'],
    'clears_dword_at_0x28_and_qword_at_0x30': ['bb_mutant_does_nothing', 'bb_mutant_clears_qwords_at_0x28_and_0x30',
                                               'bb_mutant_clears_dword_at_0x28_only'],
    'copies_qword_0x38_of_pointer_at_0x50_to_0xb8': ['bb_mutant_does_nothing', 'bb_mutant_copies_qword_0x30_of_pointer_at_0x50',
                                                     'bb_mutant_copies_dword_0x38_of_pointer_at_0x50'],
    'second_qword_of_signed_indexed_pair': ['bb_mutant_returns_zero', 'bb_mutant_first_qword_of_signed_indexed_pair',
                                            'bb_mutant_second_qword_at_8_byte_stride'],
    'sets_second_qword_of_signed_indexed_pair': ['bb_mutant_does_nothing', 'bb_mutant_sets_first_qword_of_signed_indexed_pair',
                                                 'bb_mutant_sets_second_qword_at_8_byte_stride'],
    'advances_state_when_nothing_pending': ['bb_mutant_does_nothing', 'bb_mutant_advances_pending_without_mark',
                                            'bb_mutant_advances_pending_always'],
    'copies_entry_in_dword_array_at_0x18': ['bb_mutant_does_nothing', 'bb_mutant_copies_entry_backwards',
                                            'bb_mutant_copies_entry_as_word', 'bb_mutant_copies_entry_to_next'],
    'dword_pairs_equal': ['bb_mutant_returns_zero', 'bb_mutant_dword_pairs_first_equal', 'bb_mutant_dword_pairs_second_equal'],
})


# Batch 33: guarded member calls, nullable reads, a range length and a kind test.
FAR_MEMBER_OBJECT_SIZE = 0xa0


def member_or_minus_one_cases(member: int):
    def cases(address: str, value: int | None) -> list[dict]:
        """Slot VALUE (0x18 for the fixed ones) of the object at MEMBER with that object alone (the
        stubs compare one argument), and no object there (-1)."""
        out = forward_pair(address, 0x18 if value is None else value, member=member, argc=1)
        if member + 8 > PROBE_SIZE:   # a far member needs a larger object of distinct bytes
            for n, case in enumerate(out):
                case['buffers']['object'] = {'size': FAR_MEMBER_OBJECT_SIZE,
                                             'bytes': probe_bytes(7 + 144 * n, FAR_MEMBER_OBJECT_SIZE)}
        out.append(null_member_case(out[0], member))
        for case in out:
            case['returns'] = 'i32'
        return out
    return cases


def nullable_holder_cases(returns: str, field_bytes: tuple[str, ...]):
    def cases(address: str, value: int | None) -> list[dict]:
        """No object (rdi 0), an object of distinct bytes with nothing at +0x18, and objects whose
        +0x18 points at a buffer whose field (8 bytes in) holds each of FIELD_BYTES."""
        out = []
        none = base_case(address, 'no_object', returns)
        none['args'] = {'rdi': '0x0', 'rax': hex(RAX_SEED)}
        out.append(none)
        out.append(record_case(address, 'no_target', 3, returns, {0x18: qword(0)}))
        for n, field in enumerate(field_bytes):
            case = record_case(address, f'target_{n}', 11 + 7 * n, returns)
            case['buffers']['target'] = {'size': PROBE_SIZE, 'bytes': probe_bytes(60 + n)}
            case['memory'] += [{'addr': 'buf:object+0x18', 'pointer': 'target'},
                               {'addr': 'buf:target+0x8', 'bytes': field}]
            out.append(case)
        return out
    return cases


def qword_holder_cases(address: str, value: int | None) -> list[dict]:
    """nullable_holder_cases, the holder's pointer aimed 8 bytes into its target (so the qword it
    reads is the field)."""
    out = nullable_holder_cases('i64', (qword(0x8000000000000001), qword(0x123456789abcdef0)))(address, value)
    for case in out:
        for entry in case['memory']:
            if entry.get('pointer') == 'target':
                entry['pointer'] = 'target+0x8'
    return out


RANGE_CHOICES = (('empty', 0x10, 0x10), ('even', 0x08, 0x20), ('odd', 0x08, 0x1f), ('one', 0x08, 0x09),
                 ('backwards', 0x30, 0x10))


def range_length_cases(address: str, value: int | None) -> list[dict]:
    """Begin and end pointers into one buffer: equal, an even and an odd length, one byte, and
    end before begin (the distance wraps)."""
    out = []
    for n, (case_id, begin, end) in enumerate(RANGE_CHOICES):
        case = record_case(address, case_id, 3 + 11 * n, 'i64')
        case['buffers']['bytes'] = {'size': PROBE_SIZE, 'bytes': probe_bytes(80 + n)}
        case['memory'] += [{'addr': 'buf:object+0x10', 'pointer': f'bytes+0x{begin:x}'},
                           {'addr': 'buf:object+0x18', 'pointer': f'bytes+0x{end:x}'}]
        out.append(case)
    return out


CHAIN_CHOICES = (('below', 5, 6), ('equal', 6, 6), ('above', 7, 6), ('high_bit', 0x8000000000000000, 1),
                 ('below_high_bit', 1, 0x8000000000000000))


def chained_limit_cases(address: str, value: int | None) -> list[dict]:
    """The value three pointers away below, equal to and above the limit, and each side with
    bit 63 set (an unsigned compare)."""
    out = []
    for n, (case_id, chained, limit) in enumerate(CHAIN_CHOICES):
        case = record_case(address, case_id, 3 + 11 * n, 'i8', {0x58: qword(limit)})
        for k, name in enumerate(('start', 'middle', 'end')):
            case['buffers'][name] = {'size': PROBE_SIZE, 'bytes': probe_bytes(90 + 3 * n + k)}
        case['memory'] += [{'addr': 'buf:object+0x10', 'pointer': 'start'},
                           {'addr': 'buf:start+0x0', 'pointer': 'middle'},
                           {'addr': 'buf:middle+0x10', 'pointer': 'end'},
                           {'addr': 'buf:end+0x18', 'bytes': qword(chained)}]
        out.append(case)
    return out


KINDS = (0, 1, 2, 3, 4, 5, 6, 0x15, 0x80000000, 0xffffffff, 0x100000002)


def kind_cases(address: str, value: int | None) -> list[dict]:
    """Every kind up to 6, the mask's own value, bit 31, all bits, and a kind of 2 with a set bit
    above the dword (only the 32-bit field counts)."""
    return [record_case(address, f'kind_{kind:x}', 3 + n, 'i8', {0x34: qword(kind)})
            for n, kind in enumerate(KINDS)]


def forward_if_present_cases(address: str, value: int | None) -> list[dict]:
    """Slot 0x10 of the object at +8 with the six arguments, and no object there (no call)."""
    out = forward_pair(address, 0x10, member=8)
    out.append(null_member_case(out[0], 8))
    for case in out:
        case['returns'] = 'void'
    return out


CASES.update({
    'forwards_to_member_at_0x90_slot_0x18_or_minus_one': member_or_minus_one_cases(0x90),
    'forwards_to_member_at_0x18_slot_0x18_or_minus_one': member_or_minus_one_cases(0x18),
    'forwards_to_member_at_0x10_slot_or_minus_one': member_or_minus_one_cases(0x10),
    'qword_through_pointer_at_0x18_of_nullable_object': qword_holder_cases,
    'signed_word_through_pointer_at_0x18_or_minus_one': nullable_holder_cases('i32', ('0080', 'ff7f', '0100', 'ffff')),
    'range_length_at_0x10_with_low_bit_or_zero': range_length_cases,
    'chained_qword_below_limit_at_0x58': chained_limit_cases,
    'kind_at_0x34_outside_0_2_4': kind_cases,
    'forwards_to_member_at_8_slot_0x10_if_present': forward_if_present_cases,
})

MUTANTS.update({
    'forwards_to_member_at_0x90_slot_0x18_or_minus_one': ['bb_mutant_returns_zero', 'bb_mutant_member_0x90_zero_without_member',
                                                          'bb_mutant_member_0x90_slot_0x20'],
    'forwards_to_member_at_0x18_slot_0x18_or_minus_one': ['bb_mutant_returns_zero', 'bb_mutant_member_0x18_zero_without_member',
                                                          'bb_mutant_member_0x18_slot_0x20'],
    # The slot 0x18 mutant is a near miss for K = 0x18 and a wrong slot for K = 0x30.
    'forwards_to_member_at_0x10_slot_or_minus_one': ['bb_mutant_returns_zero', 'bb_mutant_member_0x10_slot_0x18_zero_without_member',
                                                     'bb_mutant_member_0x10_slot_0x18_of_owner'],
    'qword_through_pointer_at_0x18_of_nullable_object': ['bb_mutant_returns_zero', 'bb_mutant_nullable_qword_low_half',
                                                         'bb_mutant_nullable_qword_minus_one_when_null'],
    'signed_word_through_pointer_at_0x18_or_minus_one': ['bb_mutant_returns_zero', 'bb_mutant_nullable_word_unsigned',
                                                         'bb_mutant_nullable_word_zero_when_null'],
    'range_length_at_0x10_with_low_bit_or_zero': ['bb_mutant_returns_zero', 'bb_mutant_range_length_without_mark',
                                                  'bb_mutant_range_length_marked_when_empty'],
    'chained_qword_below_limit_at_0x58': ['bb_mutant_returns_zero', 'bb_mutant_chained_below_signed',
                                          'bb_mutant_chained_at_most_limit'],
    'kind_at_0x34_outside_0_2_4': ['bb_mutant_returns_zero', 'bb_mutant_kind_outside_0_2', 'bb_mutant_kind_outside_0_2_4_6'],
    'forwards_to_member_at_8_slot_0x10_if_present': ['bb_mutant_does_nothing', 'bb_mutant_forward_at_8_slot_0x18',
                                                     'bb_mutant_forward_at_8_without_second'],
})


# Batch 34: field clears and stores, nullable reads, a bit test, a range count and guarded calls.
PROBE_LIMIT = 0xff   # probe_bytes gives at most this many distinct bytes; object_bytes the rest


def seeded_record_cases(returns: str, args_a: dict | None = None, args_b: dict | None = None):
    def cases(address: str, value: int | None) -> list[dict]:
        """An object of distinct bytes from two seeds (a store of the wrong width or at the wrong
        offset shows), with ARGS_A and ARGS_B as the other arguments."""
        return [record_case(address, 'record_a', 3, returns, None, args_a),
                record_case(address, 'record_b', 101, returns, None, args_b)]
    return cases


def target_case(address: str, case_id: str, seed: int, returns: str, pointer_at: int, target_size: int,
                fields: dict[int, str]) -> dict:
    """An object whose pointer at POINTER_AT points at a target of distinct bytes, FIELDS (hex
    bytes) at their offsets in the target."""
    case = record_case(address, case_id, seed, returns)
    fill = probe_bytes(seed + 1, target_size) if target_size <= PROBE_LIMIT else object_bytes(seed + 1, target_size)
    case['buffers']['target'] = {'size': target_size, 'bytes': fill}
    case['memory'].append({'addr': f'buf:object+0x{pointer_at:x}', 'pointer': 'target'})
    case['memory'] += [{'addr': f'buf:target+0x{offset:x}', 'bytes': value} for offset, value in fields.items()]
    return case


def nullable_target_cases(returns: str, width: int, values: tuple[int, ...]):
    def cases(address: str, value: int | None) -> list[dict]:
        """A null pointer at 8 (rax enters seeded), and a target holding each of VALUES (WIDTH
        bytes) behind it, the bytes after it distinct."""
        out = [record_case(address, 'no_target', 3, returns, {0x8: qword(0)})]
        for n, field in enumerate(values):
            out.append(target_case(address, f'value_{n}', 11 + 7 * n, returns, 0x8, PROBE_SIZE,
                                   {0: field.to_bytes(width, 'little').hex()}))
        return out
    return cases


QWORD_PAIR_CHOICES = (('forwards', 5, 9), ('backwards', 9, 5), ('high_bit', 0, 1 << 63), ('equal', 7, 7))
QWORD_PAIR_RECORD_SIZE = 0xe0


def qword_difference_cases(address: str, value: int | None) -> list[dict]:
    """Start and end apart forwards, backwards (the difference wraps), across bit 63, and equal."""
    return [target_case(address, case_id, 3 + 11 * n, 'i64', 0x8, QWORD_PAIR_RECORD_SIZE,
                        {0xc8: qword(start), 0xd0: qword(end)})
            for n, (case_id, start, end) in enumerate(QWORD_PAIR_CHOICES)]


FAR_QWORD_RECORD_SIZE = 0x470


def far_qword_cases(address: str, value: int | None) -> list[dict]:
    """A record of distinct bytes behind the pointer at 8, from two seeds."""
    return [target_case(address, case_id, seed, 'i64', 0x8, FAR_QWORD_RECORD_SIZE, {})
            for case_id, seed in (('record_a', 3), ('record_b', 101))]


QWORD_PAIR_VALUES = ((0, 0), (1, 0), (0, 1), (1 << 63, 0), (0, 1 << 32), (1 << 32, 1 << 63))


def nonzero_pair_cases(address: str, value: int | None) -> list[dict]:
    """Both zero, each one alone set (in its lowest, a middle and its highest bit), and both set."""
    return [record_case(address, f'pair_{n}', 3 + n, 'i8', {0x8: qword(first), 0x10: qword(second)})
            for n, (first, second) in enumerate(QWORD_PAIR_VALUES)]


QWORD_RANGE_CHOICES = (('empty', 0x10, 0x10), ('one', 0x08, 0x10), ('seven', 0x00, 0x38), ('backwards', 0x30, 0x10),
                       ('unaligned', 0x08, 0x15))


def qword_count_cases(address: str, value: int | None) -> list[dict]:
    """Begin and end into one buffer: equal, one and seven qwords apart, end before begin (an
    unsigned shift of the wrapped distance) and a distance that is not a whole qword."""
    out = []
    for n, (case_id, begin, end) in enumerate(QWORD_RANGE_CHOICES):
        case = record_case(address, case_id, 3 + 11 * n, 'i64')
        case['buffers']['bytes'] = {'size': PROBE_SIZE, 'bytes': probe_bytes(80 + n)}
        case['memory'] += [{'addr': 'buf:object+0x10', 'pointer': f'bytes+0x{begin:x}'},
                           {'addr': 'buf:object+0x18', 'pointer': f'bytes+0x{end:x}'}]
        out.append(case)
    return out


BIT_INDEXES = (0, 1, 5, 31, 32, 33, 63, 100, 200, 300, 511, 0xffffffff00000025)


def bit_array_cases(address: str, value: int | None) -> list[dict]:
    """Indexes at each end of a dword, across dwords and to the end of a 64-byte array of
    distinct bytes, and one with the upper half of rsi set (only the 32-bit index counts)."""
    out = []
    for n, index in enumerate(BIT_INDEXES):
        case = record_case(address, f'index_{n}', 3 + 5 * n, 'i8', None, {'rsi': index})
        case['buffers']['words'] = {'size': PROBE_SIZE, 'bytes': probe_bytes(40 + n)}
        case['memory'].append({'addr': 'buf:object+0x58', 'pointer': 'words'})
        out.append(case)
    return out


FLAG_CHOICES = (('clear_into_set', 0xffffffff, 0), ('set_into_clear', 0, 1), ('clear_upper_bits', 0xffffffff, 0xffffff00),
                ('set_upper_bits', 0x12345678, 0xabcdef01), ('mixed_set', 0x87654321, 1), ('mixed_clear', 0x87654323, 0))


def flag_bit_cases(address: str, value: int | None) -> list[dict]:
    """Each flag into a dword with every bit set and with none, flags whose register has upper
    bits set (only the low byte counts), and mixed dwords; the bytes after the dword distinct."""
    return [record_case(address, case_id, 3 + 7 * n, 'void', {0: dword(bits)}, {'rsi': flag})
            for n, (case_id, bits, flag) in enumerate(FLAG_CHOICES)]


def wrapping_pointer_advance_cases(address: str, value: int | None) -> list[dict]:
    """The pointer at 0x18 into a buffer, zero, and one that wraps past the top."""
    out = [record_case(address, 'pointer', 3, 'i64'), record_case(address, 'zero', 17, 'i64', {0x18: qword(0)}),
           record_case(address, 'wraps', 31, 'i64', {0x18: qword(0xfffffffffffffffc)})]
    out[0]['memory'].append({'addr': 'buf:object+0x18', 'pointer': 'object+0x20'})
    return out


def copied_qword_cases(address: str, value: int | None) -> list[dict]:
    """The second argument's pointer at 0x18 aimed into a buffer of distinct bytes, from two seeds."""
    out = []
    for case_id, seed in (('source_a', 3), ('source_b', 101)):
        case = record_case(address, case_id, seed, 'i64', None, {'rsi': 'buf:source'})
        case['buffers'].update({'source': {'size': PROBE_SIZE, 'bytes': probe_bytes(seed + 1)},
                                'value': {'size': PROBE_SIZE, 'bytes': probe_bytes(seed + 2)}})
        case['memory'].append({'addr': 'buf:source+0x18', 'pointer': 'value+0x8'})
        out.append(case)
    return out


SLOT_CHOICES = (('empty', 0, 0x1122334455667788), ('empty_zero', 0, 0), ('taken_low', 1, 0x99aabbccddeeff00),
                ('taken_high', 1 << 63, 0x1122334455667788), ('taken_pointer', 0x123456789abc, 5))


def pointer_slot_cases(address: str, value: int | None) -> list[dict]:
    """An empty slot (any pointer, zero included, is stored), and slots holding a value in only
    their lowest or highest bit (a narrower test misses it) or a pointer."""
    return [record_case(address, case_id, 3 + 13 * n, 'i8', {0: qword(held)}, {'rsi': pointer})
            for n, (case_id, held, pointer) in enumerate(SLOT_CHOICES)]


def own_slot_returning_true_cases(address: str, value: int | None) -> list[dict]:
    """An object with a table of stubs at +0 (each one a different call), from two seeds."""
    return [own_table_case(address, case_id, seed, {}, 'i8') for case_id, seed in (('table_a', 3), ('table_b', 101))]


def held_object_cases(address: str, value: int | None) -> list[dict]:
    """The pointer at 0 aimed at an object with a table of stubs (from two seeds), and null (no call)."""
    out = []
    for case_id, seed in (('held_a', 3), ('held_b', 101)):
        case = record_case(address, case_id, seed, 'void')
        case['buffers']['held'] = {'size': PROBE_SIZE, 'bytes': probe_bytes(seed + 1)}
        stubbed_table(case, 'held', 0, seed, {})
        case['memory'].append({'addr': 'buf:object+0x0', 'pointer': 'held'})
        out.append(case)
    out.append(record_case(address, 'no_object', 7, 'void', {0: qword(0)}))
    return out


def part_handler_cases(address: str, value: int | None) -> list[dict]:
    """The second argument's object at +0x38 with a table of stubs that compare two arguments
    (the handler and the part address), from two seeds."""
    out = []
    for case_id, seed in (('handler_a', 3), ('handler_b', 101)):
        case = record_case(address, case_id, seed, 'i64', None, {'rsi': 'buf:source'})
        case['buffers'].update({'source': {'size': PROBE_SIZE, 'bytes': probe_bytes(seed + 1)},
                                'handler': {'size': PROBE_SIZE, 'bytes': probe_bytes(seed + 2)}})
        stubbed_table(case, 'handler', 0, seed, {8 * slot: 2 for slot in range(RECORD_TABLE_SLOTS)})
        case['memory'].append({'addr': 'buf:source+0x38', 'pointer': 'handler'})
        seeded_arguments(case, seed)
        out.append(case)
    return out


CASES.update({
    'clears_fields_at_0_8_0x10_and_0x18': seeded_record_cases('void'),
    'clears_bytes_at_0_and_1_and_qword_at_8': seeded_record_cases('void'),
    'stores_two_qwords_at_0_and_8': seeded_record_cases('void', {'rsi': 0x1122334455667788, 'rdx': 0x99aabbccddeeff00},
                                                        {'rsi': 0xffffffff00000001, 'rdx': 0}),
    'stores_qword_at_0_and_clears_qword_at_8': seeded_record_cases('void', {'rsi': 0x1122334455667788},
                                                                   {'rsi': 0xffffffff00000001}),
    'sets_bit_1_of_dword_from_flag': flag_bit_cases,
    'sets_bit_0_of_dword_from_flag': flag_bit_cases,
    'advances_qword_pointer_at_0x18_returning_self': wrapping_pointer_advance_cases,
    'copies_qword_through_pointer_at_0x18_of_second_to_0x10': copied_qword_cases,
    'claims_empty_pointer_slot': pointer_slot_cases,
    'dword_through_pointer_at_8_or_zero': nullable_target_cases('i32', 4, (0, 0x80000001, 0xffffffff)),
    'qword_through_pointer_at_8_or_zero': nullable_target_cases('i64', 8, (0, 0x8000000000000001, 0x123456789abcdef0)),
    'missing_or_zero_dword_through_pointer_at_8': nullable_target_cases('i8', 4, (0, 0x100, 0x80000000, 1)),
    'difference_of_qwords_at_0xd0_and_0xc8_through_pointer_at_8': qword_difference_cases,
    'qword_at_0x460_through_pointer_at_8': far_qword_cases,
    'qword_at_8_or_0x10_nonzero': nonzero_pair_cases,
    'qword_count_of_range_at_0x10': qword_count_cases,
    'tests_bit_in_dword_array_at_0x58': bit_array_cases,
    'calls_own_slot_0xb0_returning_true': own_slot_returning_true_cases,
    'calls_slot_0x48_of_object_at_0_if_present': held_object_cases,
    'forwards_part_at_8_to_slot_0x20_of_object_at_0x38_of_second': part_handler_cases,
})

MUTANTS.update({
    'clears_fields_at_0_8_0x10_and_0x18': ['bb_mutant_does_nothing', 'bb_mutant_clears_fields_second_as_qword',
                                           'bb_mutant_clears_fields_without_fourth'],
    'clears_bytes_at_0_and_1_and_qword_at_8': ['bb_mutant_does_nothing', 'bb_mutant_clears_bytes_as_word_and_dword',
                                               'bb_mutant_clears_bytes_without_second'],
    'stores_two_qwords_at_0_and_8': ['bb_mutant_does_nothing', 'bb_mutant_stores_two_qwords_swapped',
                                     'bb_mutant_stores_two_qwords_second_as_dword'],
    'stores_qword_at_0_and_clears_qword_at_8': ['bb_mutant_does_nothing', 'bb_mutant_stores_qword_without_clear',
                                                'bb_mutant_stores_qword_as_dword_and_clears'],
    'sets_bit_1_of_dword_from_flag': ['bb_mutant_does_nothing', 'bb_mutant_sets_bit_1_without_clearing',
                                      'bb_mutant_sets_bit_1_from_whole_flag', 'bb_mutant_sets_bit_0_from_flag'],
    'sets_bit_0_of_dword_from_flag': ['bb_mutant_does_nothing', 'bb_mutant_sets_bit_0_without_clearing',
                                      'bb_mutant_sets_bit_0_from_whole_flag', 'bb_mutant_sets_bit_1_from_flag'],
    'advances_qword_pointer_at_0x18_returning_self': ['bb_mutant_returns_zero', 'bb_mutant_advances_by_one_byte',
                                                      'bb_mutant_advances_without_returning_self'],
    'copies_qword_through_pointer_at_0x18_of_second_to_0x10': ['bb_mutant_returns_zero', 'bb_mutant_copies_pointer_itself',
                                                               'bb_mutant_copies_qword_low_half'],
    'claims_empty_pointer_slot': ['bb_mutant_returns_zero', 'bb_mutant_claims_testing_low_dword',
                                  'bb_mutant_claims_storing_always'],
    'dword_through_pointer_at_8_or_zero': ['bb_mutant_returns_zero', 'bb_mutant_nullable_dword_minus_one_when_null',
                                           'bb_mutant_nullable_dword_low_word'],
    'qword_through_pointer_at_8_or_zero': ['bb_mutant_returns_zero', 'bb_mutant_nullable_qword_at_8_minus_one_when_null',
                                           'bb_mutant_nullable_qword_at_8_low_half'],
    'missing_or_zero_dword_through_pointer_at_8': ['bb_mutant_returns_zero', 'bb_mutant_missing_or_zero_byte',
                                                   'bb_mutant_missing_false_when_null'],
    'difference_of_qwords_at_0xd0_and_0xc8_through_pointer_at_8': ['bb_mutant_returns_zero', 'bb_mutant_qword_difference_reversed',
                                                                   'bb_mutant_qword_difference_dwords'],
    'qword_at_0x460_through_pointer_at_8': ['bb_mutant_returns_zero', 'bb_mutant_far_qword_at_0x458',
                                            'bb_mutant_far_qword_low_half'],
    'qword_at_8_or_0x10_nonzero': ['bb_mutant_returns_zero', 'bb_mutant_nonzero_first_only', 'bb_mutant_nonzero_low_dwords'],
    'qword_count_of_range_at_0x10': ['bb_mutant_returns_zero', 'bb_mutant_qword_count_signed', 'bb_mutant_qword_count_bytes'],
    'tests_bit_in_dword_array_at_0x58': ['bb_mutant_returns_zero', 'bb_mutant_bit_in_bytes', 'bb_mutant_bit_counted_from_top'],
    'calls_own_slot_0xb0_returning_true': ['bb_mutant_returns_zero', 'bb_mutant_own_slot_0xa8_returning_true',
                                           'bb_mutant_own_slot_0xb0_returning_its_result'],
    'calls_slot_0x48_of_object_at_0_if_present': ['bb_mutant_does_nothing', 'bb_mutant_held_slot_0x40',
                                                  'bb_mutant_held_slot_0x48_given_holder'],
    'forwards_part_at_8_to_slot_0x20_of_object_at_0x38_of_second': ['bb_mutant_returns_zero', 'bb_mutant_part_at_0',
                                                                    'bb_mutant_part_slot_0x28'],
})


# Batch 35: indexed and nullable reads, vector copies, field copies and stores, and small tests.
def vector_returning(case: dict) -> dict:
    """CASE comparing all of xmm0 and xmm1 (both enter seeded), as well as rax."""
    case['returns'] = 'vec'
    case['args'].update({'xmm0': XMM0_SEED, 'xmm1': XMM1_SEED})
    return case


def vector_field_cases(address: str, value: int | None) -> list[dict]:
    """An object of distinct bytes from two seeds; all of xmm0 compared."""
    return [vector_returning(record_case(address, case_id, seed, 'vec')) for case_id, seed in (('vector_a', 3), ('vector_b', 101))]


FLOAT_ARRAY_START = 0x20   # the array pointer starts this far into its buffer, so index -2 stays inside


def float_index_cases(address: str, value: int | None) -> list[dict]:
    """Indexes 0, 3 and -2 (a signed index reaches before the pointer) under nonzero upper bits of
    rsi, into floats of distinct bytes; all of xmm0 compared."""
    out = []
    for n, index in enumerate(PAIR_INDEXES):
        case = record_case(address, f'index_{index & 0xffffffff:x}', 3 + 13 * n, 'vec', None,
                           {'rsi': 0xdeadbeef00000000 | (index & 0xffffffff)})
        case['buffers']['values'] = {'size': PROBE_SIZE, 'bytes': probe_bytes(50 + n)}
        case['memory'].append({'addr': 'buf:object+0x28', 'pointer': f'values+0x{FLOAT_ARRAY_START:x}'})
        out.append(vector_returning(case))
    return out


MERGED_BITS = (0, 0xffffffff, 0x030003c0, 0x12345678)


def merged_bits_cases(address: str, value: int | None) -> list[dict]:
    """No new bits, all bits, exactly the bits the mask clears, and mixed bits, into dwords of
    distinct bytes (and one of every bit set)."""
    out = [record_case(address, f'bits_{n}', 3 + 7 * n, 'void', None, {'rsi': 0xa5a5a5a500000000 | bits})
           for n, bits in enumerate(MERGED_BITS)]
    out.append(record_case(address, 'all_set', 41, 'void', {0x8: dword(0xffffffff)}, {'rsi': 0}))
    return out


def source_buffer_cases(returns: str, register: str = 'rsi'):
    def cases(address: str, value: int | None) -> list[dict]:
        """REGISTER pointing at a source of distinct bytes, the object distinct too, from two seeds."""
        out = []
        for case_id, seed in (('source_a', 3), ('source_b', 101)):
            case = record_case(address, case_id, seed, returns, None, {register: 'buf:source'})
            case['buffers']['source'] = {'size': PROBE_SIZE, 'bytes': probe_bytes(seed + 1)}
            out.append(case)
        return out
    return cases


def third_argument_cases(address: str, value: int | None) -> list[dict]:
    """The third argument points at a source of distinct bytes and the second at another one (it
    must not be read)."""
    out = source_buffer_cases('void', 'rdx')(address, value)
    for case in out:
        case['buffers']['unused'] = {'size': PROBE_SIZE, 'bytes': probe_bytes(77)}
        case['args']['rsi'] = 'buf:unused'
    return out


KIND_VALUES = (0, 1, 2, 3, 0x80000000, 0xffffffff, 0x100000002)


def kind_at_8_cases(address: str, value: int | None) -> list[dict]:
    """Kinds 0 to 3, bit 31, all bits, and a kind of 2 with a set bit above the dword (only the
    32-bit field counts), each with a value whose upper half is set (only esi counts)."""
    return [record_case(address, f'kind_{n}', 3 + 7 * n, 'i32', {0x8: qword(kind)}, {'rsi': 0xfeedface00000000 | (0x1234 + n)})
            for n, kind in enumerate(KIND_VALUES)]


def destination_cases(address: str, value: int | None) -> list[dict]:
    """The pointer at 8 aimed at a destination of distinct bytes, from two seeds."""
    return [target_case(address, case_id, seed, 'void', 0x8, PROBE_SIZE, {}) for case_id, seed in (('target_a', 3), ('target_b', 101))]


def through_0x18_cases(address: str, value: int | None) -> list[dict]:
    """The pointer at 0x18 aimed 8 bytes into a target of distinct bytes, from two seeds."""
    out = []
    for case_id, seed in (('target_a', 3), ('target_b', 101)):
        case = target_case(address, case_id, seed, 'i64', 0x18, PROBE_SIZE, {})
        case['memory'][-1]['pointer'] = 'target+0x8'
        out.append(case)
    return out


ENTRY_COUNTS = (0, 1, 5, 0x0fffffff, 0x10000000, 0xffffffff)


def entry_count_cases(address: str, value: int | None) -> list[dict]:
    """Counts 0, 1 and 5, and ones whose size wraps the 32 bits."""
    return [record_case(address, f'count_{n}', 3 + 7 * n, 'i32', {0xc: dword(count)}) for n, count in enumerate(ENTRY_COUNTS)]


QWORD_DIFFER_VALUES = ((5, 5), (4, 5), (0, 1 << 63), (1, 1 | 1 << 32), (0x123456789abcdef0, 0x123456789abcdef0))


def qwords_differ_cases(address: str, value: int | None) -> list[dict]:
    """Equal, differing in the lowest bit, the highest bit and only in the upper half."""
    return [record_case(address, f'pair_{n}', 3 + n, 'i8', {0x10: qword(first), 0x18: qword(second)})
            for n, (first, second) in enumerate(QWORD_DIFFER_VALUES)]


def held_function_cases(address: str, value: int | None) -> list[dict]:
    """A stub at 8 that compares two arguments (the second and third as they came), from two seeds."""
    out = []
    for case_id, seed in (('function_a', 3), ('function_b', 101)):
        stub = record_stub(0, 0)
        case = record_case(address, case_id, seed, 'i64', None, {'rsi': 'buf:first'})
        case['buffers']['first'] = {'size': PROBE_SIZE, 'bytes': probe_bytes(seed + 1)}
        case['memory'].append({'addr': 'buf:object+0x8', 'guest': stub})
        case['stubs'].append({'address': stub, 'argc': 2, 'ret': seed << 32 | 0x77})
        seeded_arguments(case, seed)
        out.append(case)
    return out


PACK_CHOICES = (('clear', 0, 0), ('flag', 1, 0), ('high', 0, 0xf), ('both', 1, 0x12345678), ('upper_flag_bits', 0xffffff00, 0xffffffff),
                ('upper_bits_set', 0xabcdef01, 0x3))


def pack_cases(address: str, value: int | None) -> list[dict]:
    """Each flag (in a register with and without upper bits) with high values whose bits above
    the four that fit are set; the old dword distinct, so keeping any of it shows."""
    return [record_case(address, case_id, 3 + 7 * n, 'void', None, {'rsi': flag, 'rdx': high})
            for n, (case_id, flag, high) in enumerate(PACK_CHOICES)]


def nullable_object_cases(address: str, value: int | None) -> list[dict]:
    """No object (rdi 0, rax seeded), and objects of distinct bytes from two seeds."""
    none = base_case(address, 'no_object', 'i32')
    none['args'] = {'rdi': '0x0', 'rax': hex(RAX_SEED)}
    return [none, record_case(address, 'object_a', 3, 'i32'), record_case(address, 'object_b', 101, 'i32')]


CASES.update({
    'first_qword_of_signed_indexed_pair': indexed_pair_cases('i64'),
    'returns_vector_at_0x10': vector_field_cases,
    'float_at_signed_index_of_array_at_0x28': float_index_cases,
    'merges_bits_into_dword_at_8_under_mask': merged_bits_cases,
    'copies_qword_and_dword_to_8_and_0x10': source_buffer_cases('void'),
    'copies_vector_returning_destination': source_buffer_cases('i64'),
    'copies_qword_at_0x18_of_second_to_0x10_returning_self': source_buffer_cases('i64'),
    'stores_dword_from_third_argument_at_8': third_argument_cases,
    'second_argument_when_kind_at_8_is_two_or_minus_one': kind_at_8_cases,
    'second_argument_when_kind_at_8_below_two_or_minus_one': kind_at_8_cases,
    'stores_vector_at_0x10_through_pointer_at_8': destination_cases,
    'stores_word_at_0x10_through_pointer_at_8': destination_cases,
    'reads_qword_through_pointer_at_0x18': through_0x18_cases,
    'count_at_0xc_times_16_plus_16': entry_count_cases,
    'qwords_at_0x10_and_0x18_differ': qwords_differ_cases,
    'tail_calls_function_at_8_with_second_and_third': held_function_cases,
    'packs_flag_and_high_nibble_into_dword': pack_cases,
    'stores_minus_one_in_first_dword': seeded_record_cases('void'),
    'dword_at_0x2c_of_nullable_object': nullable_object_cases,
})

MUTANTS.update({
    'first_qword_of_signed_indexed_pair': ['bb_mutant_returns_zero', 'bb_mutant_second_qword_of_signed_pair',
                                           'bb_mutant_first_qword_at_8_byte_stride'],
    'returns_vector_at_0x10': ['bb_mutant_vector_at_0x0', 'bb_mutant_vector_at_0x10_low_half', 'bb_mutant_vector_at_0x20'],
    'float_at_signed_index_of_array_at_0x28': ['bb_mutant_float_next_index', 'bb_mutant_float_double_stride',
                                               'bb_mutant_float_first_entry'],
    'merges_bits_into_dword_at_8_under_mask': ['bb_mutant_does_nothing', 'bb_mutant_merges_bits_without_mask',
                                               'bb_mutant_merges_bits_replacing', 'bb_mutant_merges_bits_under_other_mask'],
    'copies_qword_and_dword_to_8_and_0x10': ['bb_mutant_does_nothing', 'bb_mutant_copies_dword_as_qword',
                                             'bb_mutant_copies_qword_only'],
    'copies_vector_returning_destination': ['bb_mutant_returns_zero', 'bb_mutant_copies_vector_low_half',
                                            'bb_mutant_copies_vector_returning_source'],
    'copies_qword_at_0x18_of_second_to_0x10_returning_self': ['bb_mutant_returns_zero', 'bb_mutant_copies_second_qword_at_0x10',
                                                              'bb_mutant_copies_second_qword_low_half'],
    'stores_dword_from_third_argument_at_8': ['bb_mutant_does_nothing', 'bb_mutant_stores_dword_from_second',
                                              'bb_mutant_stores_qword_from_third'],
    'second_argument_when_kind_at_8_is_two_or_minus_one': ['bb_mutant_returns_zero', 'bb_mutant_kind_two_or_zero',
                                                           'bb_mutant_kind_below_two_or_minus_one'],
    'second_argument_when_kind_at_8_below_two_or_minus_one': ['bb_mutant_returns_zero', 'bb_mutant_kind_below_two_signed',
                                                              'bb_mutant_kind_at_most_two_or_minus_one'],
    'stores_vector_at_0x10_through_pointer_at_8': ['bb_mutant_does_nothing', 'bb_mutant_stores_vector_low_half',
                                                   'bb_mutant_stores_vector_from_0x20'],
    'stores_word_at_0x10_through_pointer_at_8': ['bb_mutant_does_nothing', 'bb_mutant_stores_word_as_dword',
                                                 'bb_mutant_stores_word_as_byte'],
    'reads_qword_through_pointer_at_0x18': ['bb_mutant_returns_zero', 'bb_mutant_returns_pointer_at_0x18',
                                            'bb_mutant_reads_low_half_through_0x18'],
    'count_at_0xc_times_16_plus_16': ['bb_mutant_returns_zero', 'bb_mutant_count_times_16', 'bb_mutant_count_times_8_plus_16'],
    'qwords_at_0x10_and_0x18_differ': ['bb_mutant_returns_zero', 'bb_mutant_low_dwords_differ', 'bb_mutant_qwords_at_0x10_equal'],
    'tail_calls_function_at_8_with_second_and_third': ['bb_mutant_returns_zero', 'bb_mutant_calls_held_with_object',
                                                       'bb_mutant_calls_held_swapped'],
    'packs_flag_and_high_nibble_into_dword': ['bb_mutant_does_nothing', 'bb_mutant_packs_whole_flag',
                                              'bb_mutant_packs_into_old_bits', 'bb_mutant_packs_high_at_24'],
    'stores_minus_one_in_first_dword': ['bb_mutant_does_nothing', 'bb_mutant_stores_minus_one_qword',
                                        'bb_mutant_stores_minus_one_word'],
    'dword_at_0x2c_of_nullable_object': ['bb_mutant_returns_zero', 'bb_mutant_nullable_0x2c_minus_one',
                                         'bb_mutant_nullable_0x2c_word'],
})


# Batch 36: small stores and clears, comparisons, a small-buffer string and guarded calls.
def range_at_0x18_cases(address: str, value: int | None) -> list[dict]:
    """Batch 34's ranges (equal, one and seven qwords, backwards, not a whole qword) with the begin
    and end pointers at 0x18 and 0x20."""
    out = qword_count_cases(address, value)
    for case in out:
        begin, end = case['memory'][-2:]
        begin['addr'], end['addr'] = 'buf:object+0x18', 'buf:object+0x20'
    return out


POINTER_VALUES = (0, 1, 1 << 63, 1 << 32, 0x123456789abc)


def nonzero_pointer_cases(address: str, value: int | None) -> list[dict]:
    """Null, and pointers set only in their lowest, highest and an upper-half bit, and a pointer."""
    return [record_case(address, f'pointer_{n}', 3 + n, 'i8', {0: qword(pointer)}) for n, pointer in enumerate(POINTER_VALUES)]


CAPACITIES = (0, 7, 8, 9, 1 << 63, 1 << 32 | 7)


def small_buffer_cases(address: str, value: int | None) -> list[dict]:
    """Capacities below, at and above 8, one with bit 63 set (an unsigned compare) and one with
    only an upper-half bit set (the whole qword counts); the text bytes distinct."""
    return [record_case(address, f'capacity_{n}', 3 + 7 * n, 'i64', {0x30: qword(capacity)})
            for n, capacity in enumerate(CAPACITIES)]


def nullable_own_slot_cases(address: str, value: int | None) -> list[dict]:
    """No object (rdi 0, no call), and objects with a table of stubs at +0 from two seeds."""
    none = base_case(address, 'no_object', 'void')
    none['args'] = {'rdi': '0x0', 'rax': hex(RAX_SEED)}
    return [none] + [own_table_case(address, case_id, seed, {}, 'void') for case_id, seed in (('table_a', 3), ('table_b', 101))]


BYTE_ARRAY_START = 0x20   # the array pointer starts this far into its buffer, so index -2 stays inside


def signed_index_cases(returns: str, pointer_at: int):
    def cases(address: str, value: int | None) -> list[dict]:
        """Indexes 0, 3 and -2 (a signed index reaches before the pointer) under nonzero upper
        bits of rsi, into an array of distinct bytes the pointer at POINTER_AT points into; the
        stored byte (rdx) with upper bits set."""
        out = []
        for n, index in enumerate(PAIR_INDEXES):
            case = record_case(address, f'index_{index & 0xffffffff:x}', 3 + 13 * n, returns, None,
                               {'rsi': 0xdeadbeef00000000 | (index & 0xffffffff), 'rdx': 0x0123456789abcd00 | (0x5a + n)})
            case['buffers']['array'] = {'size': PROBE_SIZE, 'bytes': probe_bytes(50 + n)}
            case['memory'].append({'addr': f'buf:object+0x{pointer_at:x}', 'pointer': f'array+0x{BYTE_ARRAY_START:x}'})
            out.append(case)
        return out
    return cases


MARKED_COUNTS = (0, 0x7fffffff, 0xffffffff)


def count_and_mark_cases(address: str, value: int | None) -> list[dict]:
    """Counts 0, the largest signed and every bit set (the count wraps); the byte at 0x18 distinct."""
    return [record_case(address, f'count_{n}', 3 + 7 * n, 'void', {0xc: dword(count)}) for n, count in enumerate(MARKED_COUNTS)]


def compared_pair_cases(width: int, offset: int, pairs: tuple[tuple[int, int], ...]):
    def cases(address: str, value: int | None) -> list[dict]:
        """Each pair of WIDTH-byte values at OFFSET of the first and second arguments, the bytes
        around them distinct."""
        out = []
        for n, (first, second) in enumerate(pairs):
            case = record_case(address, f'pair_{n}', 3 + 7 * n, 'i8', {offset: first.to_bytes(width, 'little').hex()},
                               {'rsi': 'buf:other'})
            case['buffers']['other'] = {'size': PROBE_SIZE, 'bytes': probe_bytes(60 + n)}
            case['memory'].append({'addr': f'buf:other+0x{offset:x}', 'bytes': second.to_bytes(width, 'little').hex()})
            out.append(case)
        return out
    return cases


DWORD_PAIRS = ((1, 2), (2, 1), (5, 5), (0xffffffff, 0), (0, 0xffffffff), (0x80000000, 0x7fffffff))
QWORD_PAIRS = ((5, 5), (4, 5), (0, 1 << 63), (1, 1 | 1 << 32), (0x123456789abcdef0, 0x123456789abcdef0))
FAR_BITS_SIZE = 0x110
FAR_BITS = (0, 1, 0xfffffffe, 0xffffffff)


def far_bits_of_second_cases(address: str, value: int | None) -> list[dict]:
    """The second argument's dword at 0x100 clear, only bit 0, every bit but bit 0 and every bit;
    the first argument a buffer of its own (it must not be read)."""
    out = []
    for n, bits in enumerate(FAR_BITS):
        case = record_case(address, f'bits_{n}', 3 + 7 * n, 'i32', None, {'rsi': 'buf:second'})
        case['buffers']['second'] = {'size': FAR_BITS_SIZE, 'bytes': object_bytes(40 + n, FAR_BITS_SIZE)}
        case['memory'].append({'addr': 'buf:second+0x100', 'bytes': dword(bits)})
        out.append(case)
    return out


def cleared_third_cases(address: str, value: int | None) -> list[dict]:
    """The third argument points at a buffer of distinct bytes and the second at another one (it
    must not be written); all of rax compared."""
    out = source_buffer_cases('i64', 'rdx')(address, value)
    for case in out:
        case['buffers']['unused'] = {'size': PROBE_SIZE, 'bytes': probe_bytes(77)}
        case['args']['rsi'] = 'buf:unused'
    return out


def dword_through_third_cases(address: str, value: int | None) -> list[dict]:
    """The second argument a destination of distinct bytes, the third a source whose pointer at
    0x18 aims 8 bytes into a value buffer, from two seeds."""
    out = []
    for case_id, seed in (('source_a', 3), ('source_b', 101)):
        case = record_case(address, case_id, seed, 'void', None, {'rsi': 'buf:destination', 'rdx': 'buf:source'})
        case['buffers'].update({'destination': {'size': PROBE_SIZE, 'bytes': probe_bytes(seed + 1)},
                                'source': {'size': PROBE_SIZE, 'bytes': probe_bytes(seed + 2)},
                                'value': {'size': PROBE_SIZE, 'bytes': probe_bytes(seed + 3)}})
        case['memory'].append({'addr': 'buf:source+0x18', 'pointer': 'value+0x8'})
        out.append(case)
    return out


EMBEDDING_RECORD_SIZE = 0x110


def embedded_object_cases(address: str, value: int | None) -> list[dict]:
    """The pointer at 8 aimed at a record whose object at 0x100 has a table of stubs that compare
    two arguments (the object and the 0), rsi entering nonzero, from two seeds."""
    out = []
    for case_id, seed in (('record_a', 3), ('record_b', 101)):
        case = target_case(address, case_id, seed, 'void', 0x8, EMBEDDING_RECORD_SIZE, {})
        stubbed_table(case, 'target', 0, seed, {8 * slot: 2 for slot in range(RECORD_TABLE_SLOTS)}, attach=False)
        case['memory'].append({'addr': 'buf:target+0x100', 'pointer': 'target_table'})
        case['args']['rsi'] = hex(seed * 0x1000193 | 1 << 40)
        out.append(case)
    return out


CASES.update({
    'qword_count_of_range_at_0x18': range_at_0x18_cases,
    'qword_at_0_nonzero': nonzero_pointer_cases,
    'clears_qword_at_0_and_dword_at_8': seeded_record_cases('void'),
    'clears_qwords_at_8_and_0_returning_self': seeded_record_cases('i64'),
    'sets_bit_27_of_dword_from_flag': flag_bit_cases,
    'sets_bit_29_of_dword_from_flag': flag_bit_cases,
    'text_at_0x18_inline_below_capacity_8': small_buffer_cases,
    'copies_dword_at_0x80_to_second': source_buffer_cases('void'),
    'calls_own_slot_8_if_present': nullable_own_slot_cases,
    'stores_qword_and_dword_at_0_and_8': seeded_record_cases('void', {'rsi': 0x1122334455667788, 'rdx': 0xffffffff99aabbcc},
                                                             {'rsi': 0xffffffff00000001, 'rdx': 0x123456789}),
    'stores_byte_at_signed_index_of_array_at_0x10': signed_index_cases('void', 0x10),
    'counts_up_dword_at_0xc_and_sets_byte_at_0x18': count_and_mark_cases,
    'signed_dword_below_other': compared_pair_cases(4, 0, DWORD_PAIRS),
    'stores_two_dwords_at_0_and_4': seeded_record_cases('void', {'rsi': 0xffffffff00000001, 'rdx': 0x99aabbcc11223344},
                                                        {'rsi': 0x1122334455667788, 'rdx': 0}),
    'low_bit_of_dword_at_0x100_of_second': far_bits_of_second_cases,
    'dword_at_4_below_other_unsigned': compared_pair_cases(4, 4, DWORD_PAIRS),
    'stores_byte_at_0x10_through_pointer_at_8': destination_cases,
    'clears_qword_at_third_returning_zero': cleared_third_cases,
    'copies_dword_through_third_to_0x10_of_second': dword_through_third_cases,
    'qwords_at_0_equal': compared_pair_cases(8, 0, QWORD_PAIRS),
    'address_of_word_at_signed_index': signed_index_cases('i64', 0),
    'clears_byte_at_0x7c_returning_true': seeded_record_cases('i8'),
    'passes_zero_to_slot_8_of_object_at_0x100_of_pointer_at_8': embedded_object_cases,
})

MUTANTS.update({
    'qword_count_of_range_at_0x18': ['bb_mutant_returns_zero', 'bb_mutant_qword_count_at_0x18_signed',
                                     'bb_mutant_qword_count_at_0x18_bytes'],
    'qword_at_0_nonzero': ['bb_mutant_returns_zero', 'bb_mutant_pointer_at_0_low_dword_nonzero', 'bb_mutant_pointer_at_0_zero'],
    'clears_qword_at_0_and_dword_at_8': ['bb_mutant_does_nothing', 'bb_mutant_clears_qwords_at_0_and_8',
                                         'bb_mutant_clears_qword_at_0_only'],
    'clears_qwords_at_8_and_0_returning_self': ['bb_mutant_returns_zero', 'bb_mutant_clears_first_qword_returning_self',
                                                'bb_mutant_clears_low_dwords_returning_self'],
    'sets_bit_27_of_dword_from_flag': ['bb_mutant_does_nothing', 'bb_mutant_sets_bit_27_without_clearing',
                                       'bb_mutant_sets_bit_27_from_nonzero_flag', 'bb_mutant_sets_bit_29_from_flag'],
    'sets_bit_29_of_dword_from_flag': ['bb_mutant_does_nothing', 'bb_mutant_sets_bit_29_without_clearing',
                                       'bb_mutant_sets_bit_29_from_nonzero_flag', 'bb_mutant_sets_bit_27_from_flag'],
    'text_at_0x18_inline_below_capacity_8': ['bb_mutant_returns_zero', 'bb_mutant_text_inline_at_capacity_8',
                                             'bb_mutant_text_capacity_low_dword', 'bb_mutant_text_signed_capacity'],
    'copies_dword_at_0x80_to_second': ['bb_mutant_does_nothing', 'bb_mutant_copies_qword_at_0x80_to_second',
                                       'bb_mutant_copies_dword_at_0x7c_to_second'],
    'calls_own_slot_8_if_present': ['bb_mutant_does_nothing', 'bb_mutant_own_slot_0x10_if_present',
                                    'bb_mutant_own_slot_8_without_object'],
    'stores_qword_and_dword_at_0_and_8': ['bb_mutant_does_nothing', 'bb_mutant_stores_qword_and_qword_at_0_and_8',
                                          'bb_mutant_stores_dword_and_dword_at_0_and_8'],
    'stores_byte_at_signed_index_of_array_at_0x10': ['bb_mutant_does_nothing', 'bb_mutant_stores_byte_at_next_index',
                                                     'bb_mutant_stores_word_at_signed_index'],
    'counts_up_dword_at_0xc_and_sets_byte_at_0x18': ['bb_mutant_does_nothing', 'bb_mutant_counts_up_without_marking',
                                                     'bb_mutant_counts_up_word_and_marks', 'bb_mutant_marks_without_counting'],
    'signed_dword_below_other': ['bb_mutant_returns_zero', 'bb_mutant_first_dword_below_other_unsigned',
                                 'bb_mutant_signed_dword_at_most_other'],
    'stores_two_dwords_at_0_and_4': ['bb_mutant_does_nothing', 'bb_mutant_stores_two_dwords_swapped',
                                     'bb_mutant_stores_second_dword_as_qword'],
    'low_bit_of_dword_at_0x100_of_second': ['bb_mutant_returns_zero', 'bb_mutant_bit_1_of_dword_at_0x100',
                                            'bb_mutant_low_byte_of_dword_at_0x100', 'bb_mutant_low_bit_at_0xfc'],
    'dword_at_4_below_other_unsigned': ['bb_mutant_returns_zero', 'bb_mutant_dword_at_4_below_other_signed',
                                        'bb_mutant_dword_at_4_at_most_other', 'bb_mutant_dword_at_0_below_other_unsigned'],
    'stores_byte_at_0x10_through_pointer_at_8': ['bb_mutant_does_nothing', 'bb_mutant_stores_byte_at_0x10_as_word',
                                                 'bb_mutant_stores_byte_at_0x11_through_pointer_at_8'],
    'clears_qword_at_third_returning_zero': ['bb_mutant_returns_zero', 'bb_mutant_clears_dword_at_third_returning_zero',
                                             'bb_mutant_clears_qword_at_second_returning_zero'],
    'copies_dword_through_third_to_0x10_of_second': ['bb_mutant_does_nothing', 'bb_mutant_copies_pointer_through_third',
                                                     'bb_mutant_copies_qword_through_third_to_0x10'],
    'qwords_at_0_equal': ['bb_mutant_returns_zero', 'bb_mutant_low_dwords_at_0_equal', 'bb_mutant_qwords_at_0_differ'],
    'address_of_word_at_signed_index': ['bb_mutant_returns_zero', 'bb_mutant_address_of_byte_at_signed_index',
                                        'bb_mutant_address_of_word_at_next_index'],
    'clears_byte_at_0x7c_returning_true': ['bb_mutant_returns_zero', 'bb_mutant_clears_dword_at_0x7c_returning_true',
                                           'bb_mutant_returns_true_only'],
    'passes_zero_to_slot_8_of_object_at_0x100_of_pointer_at_8': ['bb_mutant_does_nothing',
                                                                 'bb_mutant_passes_zero_to_slot_0x10_at_0x100',
                                                                 'bb_mutant_passes_one_to_slot_8_at_0x100'],
})


# Batch 37: list searches, table scans, small-buffer strings, swaps, rectangle sizes and own-table calls.
STRING_PAIR_RECORD_SIZE = 0x60
STRING_CHOICES = (('second_empty_first_inline', 0, 8, 7), ('second_empty_first_heap', 0, 7, 8),
                  ('second_inline', 1, 7, 9), ('second_heap', 1, 8, 0), ('second_size_upper_half', 1 << 32, 1 << 63, 0),
                  ('second_capacity_upper_half', 5, 1 << 32 | 7, 0))


def string_pair_cases(address: str, value: int | None) -> list[dict]:
    """The second string empty or not (one size set only in its upper half) with each string's
    capacity below, at and above 8, bit 63 set or an upper-half bit set; the text bytes distinct."""
    return [target_case(address, case_id, 3 + 11 * n, 'i64', 0x30, STRING_PAIR_RECORD_SIZE,
                        {0x50: qword(size), 0x58: qword(second_capacity), 0x20: qword(first_capacity)})
            for n, (case_id, size, second_capacity, first_capacity) in enumerate(STRING_CHOICES)]


LIST_NODE_SIZE = 0x30
LIST_KEYS = (0x11223344, 0x55667788, 0x99aabbcc)
LIST_SEARCHES = (('first', 0x11223344, None), ('middle', 0x55667788, None), ('last', 0x99aabbcc, None),
                 ('missing', 0x11233344, None), ('upper_bits', 0xffffffff00000000 | 0x99aabbcc, None),
                 ('duplicate', 0x55667788, 0x55667788), ('empty_list', 0x11223344, 'empty'))


def keyed_list_cases(address: str, value: int | None) -> list[dict]:
    """A list of three nodes of distinct bytes (keys at 0x18) searched for each key, a key that
    differs above bit 16, a key under set upper bits of rsi, a list whose last two keys are the
    same (the first wins) and an empty list; the output buffer distinct."""
    out = []
    for n, (case_id, key, duplicate) in enumerate(LIST_SEARCHES):
        case = record_case(address, case_id, 3 + 7 * n, 'i8', None, {'rsi': key, 'rdx': 'buf:out'})
        case['buffers']['out'] = {'size': PROBE_SIZE, 'bytes': probe_bytes(90 + n)}
        if duplicate == 'empty':
            case['memory'].append({'addr': 'buf:object+0x30', 'bytes': qword(0)})
            out.append(case)
            continue
        keys = list(LIST_KEYS) if duplicate is None else [LIST_KEYS[0], duplicate, duplicate]
        for i, node_key in enumerate(keys):
            case['buffers'][f'node{i}'] = {'size': LIST_NODE_SIZE, 'bytes': probe_bytes(60 + 3 * n + i, LIST_NODE_SIZE)}
            case['memory'].append({'addr': f'buf:node{i}+0x18', 'bytes': dword(node_key)})
            following = {'pointer': f'node{i + 1}'} if i + 1 < len(keys) else {'bytes': qword(0)}
            case['memory'].append({'addr': f'buf:node{i}+0x10', **following})
        case['memory'].append({'addr': 'buf:object+0x30', 'pointer': 'node0'})
        out.append(case)
    return out


FLAG_CHANGES = (('same_clear', 0, 0), ('set', 0, 1), ('clear', 1, 0), ('same_set', 1, 1), ('upper_bits_same', 0, 0xffffff00),
                ('upper_bits_change', 1, 0xabcdef00), ('other_byte', 2, 1))


def flag_change_cases(flag_at: int):
    def cases(address: str, value: int | None) -> list[dict]:
        """The byte at FLAG_AT against each new flag (some in a register with upper bits set: only
        the low byte counts, and a stored 2 against 1); the source the pointer at 0x28 points at
        distinct."""
        out = []
        for n, (case_id, held, flag) in enumerate(FLAG_CHANGES):
            case = record_case(address, case_id, 3 + 7 * n, 'void', {flag_at: f'{held:02x}'}, {'rsi': flag})
            case['buffers']['source'] = {'size': PROBE_SIZE, 'bytes': probe_bytes(70 + n)}
            case['memory'].append({'addr': 'buf:object+0x28', 'pointer': 'source+0x4'})
            out.append(case)
        return out
    return cases


RECTANGLE_RECORD_SIZE = 0x50
RECTANGLE_CHOICES = (('flagged', 0x40, (10, 20, 110, 70)), ('not_flagged', 0x00, (10, 20, 110, 70)),
                     ('other_flags', 0xbf, (1, 2, 3, 4)), ('all_flags', 0xff, (-5, -7, 5, 7)),
                     ('wrapping', 0x40, (-0x80000000, 0x7fffffff, 0x7fffffff, -0x80000000)), ('inverted', 0x41, (9, 9, 1, 1)))


def rectangle_cases(address: str, value: int | None) -> list[dict]:
    """The record at 0x10 with the flag bit alone, none, every other bit and every bit, and edges
    that give positive, negative and wrapping spans."""
    out = []
    for n, (case_id, flags, edges) in enumerate(RECTANGLE_CHOICES):
        fields = {0xb: f'{flags:02x}'}
        fields.update({0x40 + 4 * i: dword(edge & 0xffffffff) for i, edge in enumerate(edges)})
        out.append(target_case(address, case_id, 3 + 11 * n, 'i64', 0x10, RECTANGLE_RECORD_SIZE, fields))
    return out


WORD_RECTANGLES = ((10, 20, 110, 70), (-5, -7, 5, 7), (-0x8000, 0x7fff, 0x7fff, -0x8000), (9, 9, 1, 1), (0, 0, 0, 0))


def word_rectangle_cases(address: str, value: int | None) -> list[dict]:
    """Edges that give positive, negative, zero and 16-bit wrapping spans; rax enters seeded."""
    return [record_case(address, f'edges_{n}', 3 + 7 * n, 'i64',
                        {0x28 + 2 * i: (edge & 0xffff).to_bytes(2, 'little').hex() for i, edge in enumerate(edges)})
            for n, edges in enumerate(WORD_RECTANGLES)]


def held_at_0x80_cases(address: str, value: int | None) -> list[dict]:
    """The pointer at 0x80 aimed at an object with a table of stubs, from two seeds; the second
    argument points at a buffer of distinct bytes."""
    out = []
    for case_id, seed in (('held_a', 3), ('held_b', 101)):
        case = record_case(address, case_id, seed, 'void', None, {'rsi': 'buf:out'})
        case['buffers'].update({'held': {'size': PROBE_SIZE, 'bytes': probe_bytes(seed + 1)},
                                'out': {'size': PROBE_SIZE, 'bytes': probe_bytes(seed + 2)}})
        stubbed_table(case, 'held', 0, seed, {})
        case['memory'].append({'addr': 'buf:object+0x80', 'pointer': 'held'})
        out.append(case)
    return out


def own_slots_cases(address: str, value: int | None) -> list[dict]:
    """An object with a table of stubs at +0 (slot 0x28's compares two arguments), from two seeds."""
    return [own_table_case(address, case_id, seed, {0x28: 2}, 'void') for case_id, seed in (('table_a', 3), ('table_b', 101))]


TABLE_ENTRIES_SIZE = 0x80
TABLE_LAST_INDEXES = (-1, 0, 3, 4)
TABLE_FLAGS = (0x9abcdef0, 0x7abcdef0, 0xffffffff, 0x7fffffff)


def cleared_table_cases(address: str, value: int | None) -> list[dict]:
    """Tables with no entries (last index -1), one, four and five, in a buffer of distinct bytes
    that reaches past the last entry; the flags distinct and every bit set, each with bit 31 set
    and clear."""
    out = []
    for n, (last, flags) in enumerate((last, flags) for last in TABLE_LAST_INDEXES for flags in TABLE_FLAGS):
        case = record_case(address, f'last_{n}', 3 + 7 * n, 'void', {0x8: dword(flags), 0xc: dword(last & 0xffffffff)})
        case['buffers']['entries'] = {'size': TABLE_ENTRIES_SIZE, 'bytes': probe_bytes(40 + n, TABLE_ENTRIES_SIZE)}
        case['memory'].append({'addr': 'buf:object+0x0', 'pointer': 'entries'})
        out.append(case)
    return out


EMPTY = 0xffffffffffffffff
SCANNED_TABLES = (('first_used', 3, (5, EMPTY, EMPTY, EMPTY)), ('third_used', 3, (EMPTY, EMPTY, 7, EMPTY)),
                  ('all_empty', 3, (EMPTY, EMPTY, EMPTY, EMPTY)), ('no_entries', -1, (5, 5, 5, 5)),
                  ('low_dword_empty', 2, (EMPTY, 0x00000000ffffffff, EMPTY, EMPTY)),
                  ('one_bit_off', 1, (EMPTY, 0xfffffffffffffffe, EMPTY, EMPTY)), ('used_past_last', 1, (EMPTY, EMPTY, 3, 3)))


def scanned_table_cases(entry_bytes: int):
    def cases(address: str, value: int | None) -> list[dict]:
        """Keys (every ENTRY_BYTES bytes) used first, third, never, past the last index, with only
        the low dword all ones, and one bit off empty; and a table with no entries."""
        out = []
        for n, (case_id, last, keys) in enumerate(SCANNED_TABLES):
            case = record_case(address, case_id, 3 + 7 * n, 'i64', {0xc: dword(last & 0xffffffff)})
            case['buffers']['entries'] = {'size': TABLE_ENTRIES_SIZE, 'bytes': probe_bytes(40 + n, TABLE_ENTRIES_SIZE)}
            case['memory'].append({'addr': 'buf:object+0x0', 'pointer': 'entries'})
            case['memory'] += [{'addr': f'buf:entries+0x{entry_bytes * i:x}', 'bytes': qword(key)} for i, key in enumerate(keys)]
            out.append(case)
        return out
    return cases


CASES.update({
    'swaps_qword_and_two_dwords': source_buffer_cases('void'),
    'text_of_nonempty_second_string_or_first_at_0x30': string_pair_cases,
    'finds_vector_by_key_in_list_at_0x30': keyed_list_cases,
    'finds_dword_by_key_in_list_at_0x30': keyed_list_cases,
    'finds_byte_by_key_in_list_at_0x30': keyed_list_cases,
    'takes_flag_at_0x58_refreshing_dword_and_float_on_change': flag_change_cases(0x58),
    'takes_flag_at_0x4c_refreshing_byte_and_float_on_change': flag_change_cases(0x4c),
    'rect_size_through_pointer_at_0x10_when_flag_0x40_set': rectangle_cases,
    'size_of_word_rect_at_0x28': word_rectangle_cases,
    'calls_slot_8_of_object_at_0x80_and_stores_it': held_at_0x80_cases,
    'calls_own_slot_0x28_with_7_then_slot_0x38': own_slots_cases,
    'clears_keys_of_table_keeping_bit_31_of_flags': cleared_table_cases,
    'first_used_slot_of_table_of_0x18_byte_entries': scanned_table_cases(0x18),
    'first_used_slot_of_table_of_0x10_byte_entries': scanned_table_cases(0x10),
})

MUTANTS.update({
    'swaps_qword_and_two_dwords': ['bb_mutant_does_nothing', 'bb_mutant_swaps_qword_only', 'bb_mutant_copies_second_record_into_first',
                                   'bb_mutant_swaps_without_last_dword'],
    'text_of_nonempty_second_string_or_first_at_0x30': ['bb_mutant_returns_zero', 'bb_mutant_text_of_first_string_only',
                                                        'bb_mutant_text_by_size_of_first', 'bb_mutant_text_of_inline_strings'],
    'finds_vector_by_key_in_list_at_0x30': ['bb_mutant_returns_zero', 'bb_mutant_finds_vector_after_first_node',
                                            'bb_mutant_finds_vector_by_low_word', 'bb_mutant_finds_last_vector_by_key'],
    'finds_dword_by_key_in_list_at_0x30': ['bb_mutant_returns_zero', 'bb_mutant_finds_dword_after_first_node',
                                           'bb_mutant_finds_dword_by_low_word', 'bb_mutant_finds_last_dword_by_key'],
    'finds_byte_by_key_in_list_at_0x30': ['bb_mutant_returns_zero', 'bb_mutant_finds_byte_after_first_node',
                                          'bb_mutant_finds_byte_by_low_word', 'bb_mutant_finds_last_byte_by_key'],
    'takes_flag_at_0x58_refreshing_dword_and_float_on_change': ['bb_mutant_does_nothing', 'bb_mutant_takes_flag_at_0x58_always',
                                                                'bb_mutant_takes_flag_at_0x58_keeping_previous',
                                                                'bb_mutant_takes_whole_flag_at_0x58'],
    'takes_flag_at_0x4c_refreshing_byte_and_float_on_change': ['bb_mutant_does_nothing', 'bb_mutant_takes_flag_at_0x4c_always',
                                                               'bb_mutant_takes_flag_at_0x4c_keeping_previous',
                                                               'bb_mutant_takes_whole_flag_at_0x4c'],
    'rect_size_through_pointer_at_0x10_when_flag_0x40_set': ['bb_mutant_returns_zero', 'bb_mutant_rect_size_ignoring_flag',
                                                             'bb_mutant_rect_size_swapped', 'bb_mutant_rect_size_under_flag_0x80'],
    'size_of_word_rect_at_0x28': ['bb_mutant_returns_zero', 'bb_mutant_word_rect_size_unwrapped',
                                  'bb_mutant_word_rect_size_zero_extended', 'bb_mutant_word_rect_size_swapped'],
    'calls_slot_8_of_object_at_0x80_and_stores_it': ['bb_mutant_does_nothing', 'bb_mutant_stores_object_at_0x80_without_call',
                                                     'bb_mutant_calls_slot_0x10_of_object_at_0x80_and_stores_it'],
    'calls_own_slot_0x28_with_7_then_slot_0x38': ['bb_mutant_does_nothing', 'bb_mutant_calls_own_slot_0x28_with_7_only',
                                                  'bb_mutant_calls_own_slot_0x28_with_8_then_slot_0x38'],
    'clears_keys_of_table_keeping_bit_31_of_flags': ['bb_mutant_does_nothing', 'bb_mutant_clears_keys_below_last',
                                                     'bb_mutant_clears_keys_and_all_flags', 'bb_mutant_clears_keys_of_0x18_byte_entries',
                                                     'bb_mutant_clears_keys_setting_bit_31'],
    'first_used_slot_of_table_of_0x18_byte_entries': ['bb_mutant_returns_zero', 'bb_mutant_first_used_0x18_by_low_dword',
                                                      'bb_mutant_first_used_0x18_with_wrong_stride', 'bb_mutant_first_used_0x18_or_last'],
    'first_used_slot_of_table_of_0x10_byte_entries': ['bb_mutant_returns_zero', 'bb_mutant_first_used_0x10_by_low_dword',
                                                      'bb_mutant_first_used_0x10_with_wrong_stride', 'bb_mutant_first_used_0x10_or_last'],
})


# Batch 38: one-instruction stores, copies and reads, small tests, an atomic exchange and argument passthroughs.
def integer_argument_cases(returns: str, register: str, values: tuple[int, ...]):
    def cases(address: str, value: int | None) -> list[dict]:
        """REGISTER holding each of VALUES (some with only upper bits set), the other argument
        registers distinct integers and rax seeded."""
        out = []
        for n, held in enumerate(values):
            case = base_case(address, f'value_{n}', returns)
            seeded_arguments(case, 3 + 7 * n)
            case['args'].update({'rdi': hex(0x0123456789abcdef ^ n), 'rsi': hex(0xfedcba9876543210 ^ n), 'rax': hex(RAX_SEED)})
            case['args'][register] = hex(held)
            out.append(case)
        return out
    return cases


PASSED_VALUES = (0, 1, 0xffffffff, 0x80000000, 1 << 32, 0xdeadbeef12345678, 0x1234ffff)
NONZERO_VALUES = (0, 1, 0x100, 0x80000000, 1 << 32, 0xffffffff)
WIDE_KINDS = (0, 1, 2, 3, 0xffffffff, 1 << 32 | 1, 1 << 32)


def byte_field_cases(offset: int, values: tuple[int, ...]):
    def cases(address: str, value: int | None) -> list[dict]:
        """The byte at OFFSET holding each of VALUES, the bytes around it distinct."""
        return [record_case(address, f'byte_{n}', 3 + 7 * n, 'i8', {offset: f'{held:02x}'}) for n, held in enumerate(values)]
    return cases


COUNTS_AT_0x20 = (0, 1, 0x40000000, 0xffffffff, 0x12345678)


def count_at_0x20_cases(address: str, value: int | None) -> list[dict]:
    """Counts 0 and 1, and ones whose size wraps the 32 bits."""
    return [record_case(address, f'count_{n}', 3 + 7 * n, 'i32', {0x20: dword(count)}) for n, count in enumerate(COUNTS_AT_0x20)]


EXCHANGES = (('swaps', 5, 9, 5), ('keeps', 5, 9, 6), ('all_bits', 0xffffffff, 0, 0xffffffff),
             ('expected_upper_bits', 5, 9, 1 << 32 | 5), ('replacement_upper_bits', 7, 0xabcdef0012345678, 7))


def exchange_cases(address: str, value: int | None) -> list[dict]:
    """A dword holding the expected value (also with set upper bits in the expected or the
    replacement register: only the low dwords count) and one that does not."""
    return [record_case(address, case_id, 3 + 7 * n, 'i32', {0: dword(held)}, {'rsi': replacement, 'rdx': expected})
            for n, (case_id, held, replacement, expected) in enumerate(EXCHANGES)]


def dword_through_second_cases(address: str, value: int | None) -> list[dict]:
    """The second argument's pointer at 8 aimed 4 bytes into a value buffer of distinct bytes, the
    first argument a buffer of its own (it must not be read), from two seeds."""
    out = []
    for case_id, seed in (('source_a', 3), ('source_b', 101)):
        case = record_case(address, case_id, seed, 'i32', None, {'rsi': 'buf:source'})
        case['buffers'].update({'source': {'size': PROBE_SIZE, 'bytes': probe_bytes(seed + 1)},
                                'value': {'size': PROBE_SIZE, 'bytes': probe_bytes(seed + 2)}})
        case['memory'].append({'addr': 'buf:source+0x8', 'pointer': 'value+0x4'})
        out.append(case)
    return out


FLAG_VALUES = (0, 1, 0xffffff00, 0xabcdef01, 0x1ff)


def stored_flag_cases(address: str, value: int | None) -> list[dict]:
    """Each flag, some in a register with upper bits set (only the low byte is stored)."""
    return [record_case(address, f'flag_{n}', 3 + 7 * n, 'void', None, {'rsi': flag}) for n, flag in enumerate(FLAG_VALUES)]


def zero_pair_cases(address: str, value: int | None) -> list[dict]:
    """rax and rdx enter seeded (both must be cleared), from two seeds."""
    out = []
    for case_id, seed in (('seed_a', 3), ('seed_b', 101)):
        case = base_case(address, case_id, 'i128')
        seeded_arguments(case, seed)
        case['args'].update({'rdi': hex(seed), 'rsi': hex(seed * 3), 'rax': hex(RAX_SEED)})
        out.append(case)
    return out


CASES.update({
    'stores_two_dwords_at_8_and_0xc': seeded_record_cases('void', {'rsi': 0xffffffff11223344, 'rdx': 0xaaaaaaaa55667788},
                                                          {'rsi': 0, 'rdx': 0xffffffff}),
    'copies_vector_from_second_to_first': source_buffer_cases('void'),
    'stores_three_dwords_at_0_4_and_8': seeded_record_cases('void', {'rsi': 0xffffffff11223344, 'rdx': 0xaaaaaaaa55667788,
                                                                     'rcx': 0x123456789abcdef0},
                                                            {'rsi': 0, 'rdx': 0xffffffff, 'rcx': 1}),
    'second_argument_nonzero_as_dword': integer_argument_cases('i32', 'rsi', NONZERO_VALUES),
    'kind_below_two_or_zero': integer_argument_cases('i32', 'rdi', WIDE_KINDS),
    'dwords_at_0_differ': compared_pair_cases(4, 0, DWORD_PAIRS),
    'stores_minus_one_qword': seeded_record_cases('void'),
    'second_argument_as_dword': integer_argument_cases('i32', 'rsi', PASSED_VALUES),
    'stores_two_in_first_dword': seeded_record_cases('void'),
    'dword_at_0x20_times_4': count_at_0x20_cases,
    'compare_exchanges_dword_returning_old': exchange_cases,
    'dword_through_pointer_at_8_of_second': dword_through_second_cases,
    'address_of_byte_at_signed_index': signed_index_cases('i64', 0),
    'stores_flag_in_first_byte': stored_flag_cases,
    'copies_dword_from_second_to_first': source_buffer_cases('void'),
    'returns_vector_at_0x20': vector_field_cases,
    'low_bit_of_byte_at_0x28': byte_field_cases(0x28, (0, 1, 0xfe, 0xff, 0x80)),
    'zero_sixteen_byte_result': zero_pair_cases,
    'first_argument_as_dword': integer_argument_cases('i32', 'rdi', PASSED_VALUES),
    'third_argument_as_dword': integer_argument_cases('i32', 'rdx', PASSED_VALUES),
})

MUTANTS.update({
    'stores_two_dwords_at_8_and_0xc': ['bb_mutant_does_nothing', 'bb_mutant_stores_two_dwords_at_8_swapped',
                                       'bb_mutant_stores_third_as_qword_at_0xc', 'bb_mutant_stores_two_dwords_at_4_and_8'],
    'copies_vector_from_second_to_first': ['bb_mutant_does_nothing', 'bb_mutant_copies_vector_low_half_to_first',
                                           'bb_mutant_copies_vector_from_first_to_second'],
    'stores_three_dwords_at_0_4_and_8': ['bb_mutant_does_nothing', 'bb_mutant_stores_three_dwords_without_third',
                                         'bb_mutant_stores_three_dwords_rotated'],
    'second_argument_nonzero_as_dword': ['bb_mutant_returns_zero', 'bb_mutant_second_qword_nonzero',
                                         'bb_mutant_second_argument_low_byte_nonzero'],
    'kind_below_two_or_zero': ['bb_mutant_returns_zero', 'bb_mutant_kind_at_most_two_or_zero',
                               'bb_mutant_kind_below_two_signed_or_zero'],
    'dwords_at_0_differ': ['bb_mutant_returns_zero', 'bb_mutant_qwords_at_0_differ', 'bb_mutant_low_dwords_at_0_equal'],
    'stores_minus_one_qword': ['bb_mutant_does_nothing', 'bb_mutant_stores_minus_one_word', 'bb_mutant_stores_minus_one_low_dword'],
    'second_argument_as_dword': ['bb_mutant_returns_zero', 'bb_mutant_passes_first_dword', 'bb_mutant_passes_third_dword',
                                 'bb_mutant_passes_second_low_word'],
    'stores_two_in_first_dword': ['bb_mutant_does_nothing', 'bb_mutant_stores_two_in_first_qword', 'bb_mutant_stores_one_in_first_dword'],
    'dword_at_0x20_times_4': ['bb_mutant_returns_zero', 'bb_mutant_dword_at_0x20_times_8', 'bb_mutant_dword_at_0x1c_times_4',
                              'bb_mutant_dword_at_0x20_plus_4'],
    'compare_exchanges_dword_returning_old': ['bb_mutant_returns_zero', 'bb_mutant_exchanges_dword_always',
                                              'bb_mutant_compare_exchanges_returning_new',
                                              'bb_mutant_compare_exchanges_qword_expected'],
    'dword_through_pointer_at_8_of_second': ['bb_mutant_returns_zero', 'bb_mutant_pointer_at_8_of_second_low_dword',
                                             'bb_mutant_word_through_pointer_at_8_of_second',
                                             'bb_mutant_dword_after_pointer_at_8_of_second'],
    'address_of_byte_at_signed_index': ['bb_mutant_returns_zero', 'bb_mutant_address_of_byte_at_unsigned_index',
                                        'bb_mutant_address_of_word_at_next_index'],
    'stores_flag_in_first_byte': ['bb_mutant_does_nothing', 'bb_mutant_stores_flag_as_dword', 'bb_mutant_stores_nonzero_flag'],
    'copies_dword_from_second_to_first': ['bb_mutant_does_nothing', 'bb_mutant_copies_qword_from_second_to_first',
                                          'bb_mutant_copies_word_from_second_to_first'],
    'returns_vector_at_0x20': ['bb_mutant_vector_at_0x0', 'bb_mutant_vector_at_0x10_low_half', 'bb_mutant_vector_at_0x30'],
    'low_bit_of_byte_at_0x28': ['bb_mutant_returns_zero', 'bb_mutant_low_bit_of_byte_at_0x29', 'bb_mutant_bit_7_of_byte_at_0x28',
                                'bb_mutant_byte_at_0x28_nonzero'],
    'zero_sixteen_byte_result': ['bb_mutant_returns_zero', 'bb_mutant_zero_rax_minus_one_rdx', 'bb_mutant_one_sixteen_byte_result'],
    'first_argument_as_dword': ['bb_mutant_returns_zero', 'bb_mutant_passes_second_dword', 'bb_mutant_passes_first_low_word'],
    'third_argument_as_dword': ['bb_mutant_returns_zero', 'bb_mutant_passes_first_dword', 'bb_mutant_passes_second_dword'],
})


# Batch 39: guarded flag calls, list searches, cached-value refreshes, record copies and clears, a three-key match.


def reread_flag_change_cases(flag_at: int, previous_at: int):
    def cases(address: str, value: int | None) -> list[dict]:
        """The flag changes of flag_change_cases, and a change whose source is the object's own
        previous float: the original stores the previous float first and reads the source after,
        so the value takes the float just stored."""
        out = flag_change_cases(flag_at)(address, value)
        case = record_case(address, 'source_over_previous', 223, 'void', {flag_at: '00'}, {'rsi': 1})
        case['memory'].append({'addr': 'buf:object+0x28', 'pointer': f'object+0x{previous_at:x}'})
        out.append(case)
        return out
    return cases


OVERLAP_LAST_INDEX = 3


def reread_cleared_table_cases(address: str, value: int | None) -> list[dict]:
    """The cleared tables of cleared_table_cases, and one whose entries start at the table's own
    flags: the first empty key turns the last index to -1, so a body that re-reads the entries
    pointer and the last index each pass stops after one entry (one that read them once writes
    four, all inside the object)."""
    out = cleared_table_cases(address, value)
    case = record_case(address, 'entries_over_header', 211, 'void',
                       {0x8: dword(0x9abcdef0), 0xc: dword(OVERLAP_LAST_INDEX)})
    case['memory'].append({'addr': 'buf:object+0x0', 'pointer': 'object+0x8'})
    out.append(case)
    return out


FLAG_RESULTS = (1, 0, 0x100, 0xabcdef01)   # 0x100 is false in al with a set bit above it


def held_flag_case(address: str, case_id: str, seed: int, object_at: int, slot: int, result: int,
                   fields: dict[int, str] | None = None) -> dict:
    """An object of distinct bytes holding, at OBJECT_AT, an object with a table of stubs whose
    slot SLOT gives RESULT."""
    case = record_case(address, case_id, seed, 'i8', fields)
    case['buffers']['held'] = {'size': PROBE_SIZE, 'bytes': probe_bytes(seed + 1)}
    stubbed_table(case, 'held', 0, seed, {}, {slot: result})
    case['memory'].append({'addr': f'buf:object+0x{object_at:x}', 'pointer': 'held'})
    return case


def flag_holder_cases(object_at: int, slot: int):
    def cases(address: str, value: int | None) -> list[dict]:
        """The held object's flag slot giving true, false, false with a set bit above al, and true
        with set upper bits; and no object (no call)."""
        out = [held_flag_case(address, f'result_{n}', 3 + 7 * n, object_at, slot, result) for n, result in enumerate(FLAG_RESULTS)]
        out.append(record_case(address, 'no_object', 41, 'i8', {object_at: qword(0)}))
        return out
    return cases


BUSY_VALUES = (1, 1 << 63)


def busy_or_flag_cases(object_at: int, busy_at: int):
    def cases(address: str, value: int | None) -> list[dict]:
        """Busy (in the lowest and the highest bit: the whole qword counts) with and without an
        object, and not busy with each flag result and with no object."""
        out = [held_flag_case(address, f'busy_{n}', 3 + 7 * n, object_at, 0x28, 0, {busy_at: qword(busy)})
               for n, busy in enumerate(BUSY_VALUES)]
        out.append(record_case(address, 'busy_no_object', 19, 'i8', {busy_at: qword(1), object_at: qword(0)}))
        out += [held_flag_case(address, f'idle_{n}', 23 + 7 * n, object_at, 0x28, result, {busy_at: qword(0)})
                for n, result in enumerate(FLAG_RESULTS)]
        out.append(record_case(address, 'idle_no_object', 61, 'i8', {busy_at: qword(0), object_at: qword(0)}))
        return out
    return cases


OWN_TEST_SIZE = 0x50
OWN_TEST_CHOICES = (('disabled', 0, 1), ('enabled_one', 1 << 40, 1), ('enabled_zero', 1, 0),
                    ('enabled_upper_half', 1, 1 << 32), ('enabled_high_bit', 1, 0x80000000), ('enabled_second_byte', 1, 0x100))


def own_test_cases(address: str, value: int | None) -> list[dict]:
    """The pointer at 0x40 clear (no call) or set, with slot 0x38 giving 1, 0, a value only in its
    upper half (the dword counts), bit 31 and a value above al."""
    out = []
    for n, (case_id, enabled, result) in enumerate(OWN_TEST_CHOICES):
        case = own_table_case(address, case_id, 3 + 7 * n, {}, 'i8', OWN_TEST_SIZE)
        case['stubs'] = [dict(stub, ret=result) if stub['address'] == record_stub(0, 0x38 // 8) else stub for stub in case['stubs']]
        case['memory'].append({'addr': 'buf:object+0x40', 'bytes': qword(enabled)})
        out.append(case)
    return out


WEIGHTS = (('zero', 0x00000000, 1), ('negative_zero', 0x80000000, 1), ('zero_false', 0x00000000, 0), ('one', 0x3f800000, 1),
           ('nan', 0x7fc00000, 1), ('tiny', 0x00000001, 1))


def weighted_flag_cases(address: str, value: int | None) -> list[dict]:
    """Weights of zero and negative zero (both equal zero: the flag is asked), one, a NaN
    (unordered: not asked) and the smallest denormal, the flag giving true or false."""
    return [held_flag_case(address, case_id, 3 + 7 * n, 0x8, 0x68, result, {0x10: dword(weight)})
            for n, (case_id, weight, result) in enumerate(WEIGHTS)]


MATCH_CHOICES = (('match', 1, (5, 6, 7), (5, 6, 7)), ('not_armed', 0, (5, 6, 7), (5, 6, 7)), ('armed_two', 2, (5, 6, 7), (5, 6, 7)),
                 ('first_differs', 1, (5, 6, 7), (4, 6, 7)), ('second_differs', 1, (5, 6, 7), (5, 7, 7)),
                 ('third_differs', 1, (5, 6, 7), (5, 6, 8)), ('upper_bits', 1, (5, 6, 7), (1 << 32 | 5, 1 << 33 | 6, 1 << 34 | 7)),
                 ('high_bit', 1, (0x80000000, 0xffffffff, 0x7fffffff), (0x80000000, 0xffffffff, 0x7fffffff)))


def armed_match_cases(third_at: int):
    def cases(address: str, value: int | None) -> list[dict]:
        """Armed (also with 2) or not, the three keys (first at 0x14, second at 0x10, third at
        THIRD_AT) all equal, each one differing, and arguments with set upper bits (only the low
        dwords count); the matched byte at 0x18 starts clear."""
        out = []
        for n, (case_id, armed, held, given) in enumerate(MATCH_CHOICES):
            fields = {0x18: '00', 0x19: f'{armed:02x}', 0x14: dword(held[0]), 0x10: dword(held[1]), third_at: dword(held[2])}
            out.append(record_case(address, case_id, 3 + 7 * n, 'i8', fields, {'rsi': given[0], 'rdx': given[1], 'rcx': given[2]}))
        return out
    return cases


FAR_RECORD_SIZE = 0x350


def far_record_cases(address: str, value: int | None) -> list[dict]:
    """The second argument's pointer at 8 aimed at a record of distinct bytes, from two seeds; the
    first argument a destination of distinct bytes."""
    out = []
    for case_id, seed in (('record_a', 3), ('record_b', 101)):
        case = record_case(address, case_id, seed, 'i64', None, {'rsi': 'buf:holder'})
        case['buffers'].update({'holder': {'size': PROBE_SIZE, 'bytes': probe_bytes(seed + 1)},
                                'record': {'size': FAR_RECORD_SIZE, 'bytes': object_bytes(seed + 2, FAR_RECORD_SIZE)}})
        case['memory'].append({'addr': 'buf:holder+0x8', 'pointer': 'record'})
        out.append(case)
    return out


FLAG_CALL_FAMILIES = ((0x10, 0x48), (0x10, 0x70), (0x68, 0xf0), (0x18, 0x48), (0x18, 0x40), (0x10, 0x88), (0x30, 0x30))

CASES.update({f'flag_from_slot_0x{slot:x}_of_object_at_0x{object_at:x}_or_false': flag_holder_cases(object_at, slot)
              for object_at, slot in FLAG_CALL_FAMILIES})
CASES.update({
    'true_when_pointer_at_0xa8_set_else_flag_from_slot_0x28_at_0x90': busy_or_flag_cases(0x90, 0xa8),
    'true_when_pointer_at_0xa0_set_else_flag_from_slot_0x28_at_0x88': busy_or_flag_cases(0x88, 0xa0),
    'nonzero_result_of_own_slot_0x38_when_pointer_at_0x40_set': own_test_cases,
    'flag_from_slot_0x68_of_object_at_8_when_float_at_0x10_is_zero': weighted_flag_cases,
    'finds_word_by_key_in_list_at_0x30': keyed_list_cases,
    'finds_qword_by_key_in_list_at_0x30': keyed_list_cases,
    'takes_flag_at_0x68_refreshing_qword_and_float_on_change': reread_flag_change_cases(0x68, 0x5c),
    'takes_flag_at_0x50_refreshing_word_and_float_on_change': reread_flag_change_cases(0x50, 0x44),
    'copies_four_vectors_from_second_to_first': source_buffer_cases('void'),
    'clears_first_five_qwords': seeded_record_cases('void'),
    'claims_match_of_dwords_at_0x14_0x10_and_0x24_when_armed': armed_match_cases(0x24),
    'claims_match_of_dwords_at_0x14_0x10_and_0x20_when_armed': armed_match_cases(0x20),
    'clears_keys_of_table_of_0x18_byte_entries_and_flags': reread_cleared_table_cases,
    'copies_float_at_8_of_second_returning_first': source_buffer_cases('i64'),
    'copies_dword_at_0x340_of_pointer_at_8_of_second_returning_first': far_record_cases,
})

MUTANTS.update({f'flag_from_slot_0x{slot:x}_of_object_at_0x{object_at:x}_or_false':
                ['bb_mutant_returns_zero', 'bb_mutant_returns_true_only', f'bb_mutant_flag_slot_0x{slot - 8:x}_at_0x{object_at:x}',
                 f'bb_mutant_flag_slot_0x{slot:x}_at_0x{object_at:x}_true_without_object']
                for object_at, slot in FLAG_CALL_FAMILIES})
MUTANTS.update({
    'true_when_pointer_at_0xa8_set_else_flag_from_slot_0x28_at_0x90': ['bb_mutant_returns_zero', 'bb_mutant_returns_true_only',
                                                                       'bb_mutant_flag_at_0x90_ignoring_busy',
                                                                       'bb_mutant_busy_low_dword_at_0xa8'],
    'true_when_pointer_at_0xa0_set_else_flag_from_slot_0x28_at_0x88': ['bb_mutant_returns_zero', 'bb_mutant_returns_true_only',
                                                                       'bb_mutant_flag_at_0x88_ignoring_busy',
                                                                       'bb_mutant_busy_low_dword_at_0xa0'],
    'nonzero_result_of_own_slot_0x38_when_pointer_at_0x40_set': ['bb_mutant_returns_zero', 'bb_mutant_own_slot_0x38_low_byte_nonzero',
                                                                 'bb_mutant_own_slot_0x38_ignoring_enabled',
                                                                 'bb_mutant_own_slot_0x38_qword_nonzero'],
    'flag_from_slot_0x68_of_object_at_8_when_float_at_0x10_is_zero': ['bb_mutant_returns_zero', 'bb_mutant_weighted_flag_when_nonzero',
                                                                      'bb_mutant_weighted_flag_ignoring_weight',
                                                                      'bb_mutant_weighted_flag_by_bits'],
    'finds_word_by_key_in_list_at_0x30': ['bb_mutant_returns_zero', 'bb_mutant_finds_word_after_first_node',
                                          'bb_mutant_finds_word_by_low_word', 'bb_mutant_finds_last_word_by_key'],
    'finds_qword_by_key_in_list_at_0x30': ['bb_mutant_returns_zero', 'bb_mutant_finds_qword_after_first_node',
                                           'bb_mutant_finds_qword_by_low_word', 'bb_mutant_finds_last_qword_by_key'],
    'takes_flag_at_0x68_refreshing_qword_and_float_on_change': ['bb_mutant_does_nothing', 'bb_mutant_takes_flag_at_0x68_always',
                                                                'bb_mutant_takes_flag_at_0x68_keeping_previous',
                                                                'bb_mutant_takes_whole_flag_at_0x68',
                                                                'bb_mutant_takes_flag_at_0x68_reading_source_first'],
    'takes_flag_at_0x50_refreshing_word_and_float_on_change': ['bb_mutant_does_nothing', 'bb_mutant_takes_flag_at_0x50_always',
                                                               'bb_mutant_takes_flag_at_0x50_keeping_previous',
                                                               'bb_mutant_takes_whole_flag_at_0x50',
                                                               'bb_mutant_takes_flag_at_0x50_reading_source_first'],
    'copies_four_vectors_from_second_to_first': ['bb_mutant_does_nothing', 'bb_mutant_copies_three_vectors',
                                                 'bb_mutant_copies_four_vectors_reversed'],
    'clears_first_five_qwords': ['bb_mutant_does_nothing', 'bb_mutant_clears_four_qwords_from_8', 'bb_mutant_clears_five_dwords'],
    'claims_match_of_dwords_at_0x14_0x10_and_0x24_when_armed': ['bb_mutant_returns_zero', 'bb_mutant_claims_match_ignoring_armed_at_0x24',
                                                                'bb_mutant_claims_match_without_marking_at_0x24',
                                                                'bb_mutant_claims_match_ignoring_third_at_0x24'],
    'claims_match_of_dwords_at_0x14_0x10_and_0x20_when_armed': ['bb_mutant_returns_zero', 'bb_mutant_claims_match_ignoring_armed_at_0x20',
                                                                'bb_mutant_claims_match_without_marking_at_0x20',
                                                                'bb_mutant_claims_match_ignoring_third_at_0x20'],
    'clears_keys_of_table_of_0x18_byte_entries_and_flags': ['bb_mutant_does_nothing', 'bb_mutant_clears_0x18_keys_keeping_bit_31',
                                                            'bb_mutant_clears_0x18_keys_below_last', 'bb_mutant_clears_0x10_keys_and_flags',
                                                            'bb_mutant_clears_0x18_keys_reading_table_once'],
    'copies_float_at_8_of_second_returning_first': ['bb_mutant_returns_zero', 'bb_mutant_copies_float_at_0xc_returning_first',
                                                    'bb_mutant_copies_float_at_8_returning_second'],
    'copies_dword_at_0x340_of_pointer_at_8_of_second_returning_first': ['bb_mutant_returns_zero',
                                                                        'bb_mutant_copies_dword_at_0x33c_returning_first',
                                                                        'bb_mutant_copies_pointer_low_dword_returning_first'],
})


# Batch 40: guarded slot calls, clears and stores of small records, guarded reads, a pending byte, a small-buffer text.

HELD_RESULTS = (1, 0, 0xffffffff, 0x8000000000000005, 0x100000000)


def held_result_cases(object_at: int, slot: int, returns: str):
    def cases(address: str, value: int | None) -> list[dict]:
        """The held object's slot giving one, zero, a full low dword, bit 63 with a low value, and
        only an upper-half bit (each compared in the width RETURNS gives); and no object."""
        out = []
        for n, result in enumerate(HELD_RESULTS):
            case = held_flag_case(address, f'result_{n}', 3 + 7 * n, object_at, slot, result)
            case['returns'] = returns
            out.append(case)
        out.append(record_case(address, 'no_object', 41, returns, {object_at: qword(0)}))
        return out
    return cases


THIRD_ARGUMENT_SEED = 0x0123456789abcdef


def notified_third_cases(address: str, value: int | None) -> list[dict]:
    """The third argument null (no call, the holder not read), a holder without an object, and a
    holder whose object at 0x10 has a table of stubs, from two seeds; the first two arguments are
    unrelated integers."""
    out = []
    none = base_case(address, 'no_holder', 'void')
    none['args'] = {'rdi': hex(THIRD_ARGUMENT_SEED), 'rsi': hex(~THIRD_ARGUMENT_SEED & WORD_MASK), 'rdx': '0x0',
                    'rax': hex(RAX_SEED)}
    out.append(none)
    for case_id, seed, held in (('no_object', 11, False), ('object_a', 3, True), ('object_b', 101, True)):
        case = record_case(address, case_id, seed, 'void', None if held else {0x10: qword(0)},
                           {'rdi': THIRD_ARGUMENT_SEED, 'rsi': ~THIRD_ARGUMENT_SEED & WORD_MASK, 'rdx': 'buf:object'})
        if held:
            case['buffers']['held'] = {'size': PROBE_SIZE, 'bytes': probe_bytes(seed + 1)}
            stubbed_table(case, 'held', 0, seed, {})
            case['memory'].append({'addr': 'buf:object+0x10', 'pointer': 'held'})
        out.append(case)
    return out


LINK_VALUES = ((0, 0), (1, 0), (0, 1), (1 << 63, 0), (0, 1 << 63), (5, 7))


def two_links_cases(address: str, value: int | None) -> list[dict]:
    """The object at 8 with its pointers at 0x40 and 0x10 each clear, set in the lowest or only
    the highest bit, and both set."""
    out = []
    for n, (second, first) in enumerate(LINK_VALUES):
        out.append(target_case(address, f'links_{n}', 3 + 7 * n, 'i8', 0x8, PROBE_SIZE + 0x10,
                               {0x40: qword(second), 0x10: qword(first)}))
    return out


def linked_object_cases(address: str, value: int | None) -> list[dict]:
    """No object at 0x20, and an object whose pointer at 0x10 is clear, set in the lowest bit and
    only in the highest bit."""
    out = [record_case(address, 'no_object', 41, 'i8', {0x20: qword(0)})]
    for n, link in enumerate((0, 1, 1 << 63)):
        out.append(target_case(address, f'link_{n}', 3 + 7 * n, 'i8', 0x20, PROBE_SIZE, {0x10: qword(link)}))
    return out


def null_holder_cases(returns: str, pointer_at: int):
    def cases(address: str, value: int | None) -> list[dict]:
        """A null holder (not read), a holder whose pointer at POINTER_AT is null, and one aimed at
        a target of distinct bytes, from two seeds."""
        none = base_case(address, 'no_holder', returns)
        none['args'] = {'rdi': '0x0', 'rax': hex(RAX_SEED)}
        return [none, record_case(address, 'no_target', 41, returns, {pointer_at: qword(0)}),
                target_case(address, 'target_a', 3, returns, pointer_at, PROBE_SIZE, {}),
                target_case(address, 'target_b', 101, returns, pointer_at, PROBE_SIZE, {})]
    return cases


def record_at_0x88_cases(returns: str, value_at: int):
    def cases(address: str, value: int | None) -> list[dict]:
        """The object at 8 without a record at 0x88, and with a record of distinct bytes whose
        value at VALUE_AT is zero, one, every bit and the seed's own bytes."""
        out = []
        none = target_case(address, 'no_record', 41, returns, 0x8, 0x90, {0x88: qword(0)})
        out.append(none)
        for n, held in enumerate((0, 1, 0xffffffff, None)):
            case = target_case(address, f'record_{n}', 3 + 7 * n, returns, 0x8, 0x90, {})
            case['buffers']['record'] = {'size': PROBE_SIZE, 'bytes': probe_bytes(50 + n)}
            case['memory'].append({'addr': 'buf:target+0x88', 'pointer': 'record'})
            if held is not None:
                case['memory'].append({'addr': f'buf:record+0x{value_at:x}', 'bytes': dword(held)})
            out.append(case)
        return out
    return cases


PENDING_BYTES = (0, 1, 2, 0x80, 0xff)
PENDING_RECORD_SIZE = 0x120


def pending_byte_cases(address: str, value: int | None) -> list[dict]:
    """The byte at 0x10d clear, one, two, the high bit alone and every bit (any nonzero counts and
    is cleared)."""
    out = []
    for n, pending in enumerate(PENDING_BYTES):
        case = record_case(address, f'pending_{n}', 3 + 7 * n, 'i8')
        case['buffers']['object'] = {'size': PENDING_RECORD_SIZE, 'bytes': object_bytes(3 + 7 * n, PENDING_RECORD_SIZE)}
        case['memory'].append({'addr': 'buf:object+0x10d', 'bytes': f'{pending:02x}'})
        out.append(case)
    return out


def negated_own_flag_cases(address: str, value: int | None) -> list[dict]:
    """Slot 0x80 of the object's own table giving true, false, false with a set bit above al, and
    true with set upper bits; the result is a whole dword."""
    out = []
    for n, result in enumerate(FLAG_RESULTS):
        case = own_table_case(address, f'result_{n}', 3 + 7 * n, {}, 'i32')
        case['stubs'] = [dict(stub, ret=result) if stub['address'] == record_stub(0, 0x80 // 8) else stub for stub in case['stubs']]
        out.append(case)
    return out


WIDE_STRING_AT = 0x928
WIDE_HOLDER_SIZE = 0x960


def wide_text_cases(address: str, value: int | None) -> list[dict]:
    """Capacities at 0x940 below, at and above 8, one with bit 63 set (an unsigned compare) and
    one with only an upper-half bit set; the text bytes distinct."""
    out = []
    for n, capacity in enumerate(CAPACITIES):
        case = record_case(address, f'capacity_{n}', 3 + 7 * n, 'i64', None)
        case['buffers']['object'] = {'size': WIDE_HOLDER_SIZE, 'bytes': object_bytes(3 + 7 * n, WIDE_HOLDER_SIZE)}
        case['memory'].append({'addr': f'buf:object+0x{WIDE_STRING_AT + 0x18:x}', 'bytes': qword(capacity)})
        out.append(case)
    return out


STORED_QWORD = 0x8899aabbccddeeff
STORED_DWORD = 0xfedcba9876543210

CASES.update({f'flag_from_slot_0x48_of_object_at_0x{object_at:x}_or_false': flag_holder_cases(object_at, 0x48)
              for object_at in (0x90, 0x88)})
CASES.update({
    'calls_slot_0x78_of_object_at_0x10_of_third_when_both_set': notified_third_cases,
    'result_of_slot_0x28_of_object_at_0x90_or_zero': held_result_cases(0x90, 0x28, 'i64'),
    'result_of_slot_0x18_of_object_at_0x88_or_minus_one': held_result_cases(0x88, 0x18, 'i32'),
    'clears_qword_at_0_dword_at_8_and_qword_at_0x10': seeded_record_cases('void'),
    'clears_byte_at_0x18_then_qwords_at_0x10_8_and_0': seeded_record_cases('void'),
    'stores_qword_then_clears_dword_at_0x18_and_qwords_at_0x10_8': seeded_record_cases(
        'void', {'rsi': STORED_QWORD}, {'rsi': ~STORED_QWORD & WORD_MASK}),
    'clears_dwords_at_0_0x10_stores_qword_at_0x18_clears_qword_at_8': seeded_record_cases(
        'void', {'rsi': STORED_QWORD}, {'rsi': ~STORED_QWORD & WORD_MASK}),
    'stores_qword_and_dword_then_clears_dwords_at_0xc_0x10': seeded_record_cases(
        'void', {'rsi': STORED_QWORD, 'rdx': STORED_DWORD}, {'rsi': ~STORED_QWORD & WORD_MASK, 'rdx': ~STORED_DWORD & WORD_MASK}),
    'copies_vectors_at_0x10_0x20_of_second_returning_first': source_buffer_cases('i64'),
    'true_when_pointers_at_0x40_and_0x10_of_object_at_8_are_null': two_links_cases,
    'true_when_object_at_0x20_has_pointer_at_0x10': linked_object_cases,
    'qword_at_8_of_object_at_0x10_or_zero': null_holder_cases('i64', 0x10),
    'dword_of_pointer_at_0x10_or_minus_one': null_holder_cases('i32', 0x10),
    'dword_of_record_at_0x88_of_object_at_8_or_minus_one': record_at_0x88_cases('i32', 0x0),
    'byte_at_0x1a_of_record_at_0x88_of_object_at_8_or_zero': record_at_0x88_cases('i8', 0x1a),
    'takes_pending_byte_at_0x10d': pending_byte_cases,
    'negated_flag_from_own_slot_0x80_as_dword': negated_own_flag_cases,
    'wide_text_of_small_buffer_at_0x928': wide_text_cases,
})

MUTANTS.update({f'flag_from_slot_0x48_of_object_at_0x{object_at:x}_or_false':
                ['bb_mutant_returns_zero', 'bb_mutant_returns_true_only', f'bb_mutant_flag_slot_0x40_at_0x{object_at:x}',
                 f'bb_mutant_flag_slot_0x48_at_0x{object_at:x}_true_without_object']
                for object_at in (0x90, 0x88)})
MUTANTS.update({
    'calls_slot_0x78_of_object_at_0x10_of_third_when_both_set': ['bb_mutant_does_nothing', 'bb_mutant_notifies_slot_0x70_of_third',
                                                                 'bb_mutant_notifies_slot_0x78_with_holder',
                                                                 'bb_mutant_notifies_slot_0x80_of_third'],
    'result_of_slot_0x28_of_object_at_0x90_or_zero': ['bb_mutant_returns_zero', 'bb_mutant_result_slot_0x20_at_0x90_or_zero',
                                                      'bb_mutant_result_slot_0x28_at_0x90_or_minus_one',
                                                      'bb_mutant_result_slot_0x28_at_0x90_low_dword'],
    'result_of_slot_0x18_of_object_at_0x88_or_minus_one': ['bb_mutant_returns_zero', 'bb_mutant_result_slot_0x10_at_0x88_or_minus_one',
                                                           'bb_mutant_result_slot_0x18_at_0x88_or_zero',
                                                           'bb_mutant_result_slot_0x18_at_0x88_low_byte'],
    'clears_qword_at_0_dword_at_8_and_qword_at_0x10': ['bb_mutant_does_nothing', 'bb_mutant_clears_qwords_at_0_and_0x10_only',
                                                       'bb_mutant_clears_three_qwords_at_0_8_0x10'],
    'clears_byte_at_0x18_then_qwords_at_0x10_8_and_0': ['bb_mutant_does_nothing', 'bb_mutant_clears_three_qwords_keeping_byte_at_0x18',
                                                        'bb_mutant_clears_three_qwords_and_dword_at_0x18'],
    'stores_qword_then_clears_dword_at_0x18_and_qwords_at_0x10_8': ['bb_mutant_does_nothing',
                                                                    'bb_mutant_stores_qword_clearing_qword_at_0x18',
                                                                    'bb_mutant_stores_qword_keeping_qword_at_8'],
    'clears_dwords_at_0_0x10_stores_qword_at_0x18_clears_qword_at_8': ['bb_mutant_does_nothing',
                                                                       'bb_mutant_clears_qwords_at_0_0x10_storing_qword_at_0x18',
                                                                       'bb_mutant_stores_low_dword_at_0x18_clearing_the_rest',
                                                                       'bb_mutant_clears_dwords_at_0_0x10_keeping_qword_at_8'],
    'stores_qword_and_dword_then_clears_dwords_at_0xc_0x10': ['bb_mutant_does_nothing',
                                                              'bb_mutant_stores_qword_and_dword_keeping_dword_at_0x10',
                                                              'bb_mutant_stores_qword_and_dword_as_qword_at_8'],
    'copies_vectors_at_0x10_0x20_of_second_returning_first': ['bb_mutant_returns_zero',
                                                              'bb_mutant_copies_vectors_at_0_0x10_returning_first',
                                                              'bb_mutant_copies_vector_at_0x10_only_returning_first',
                                                              'bb_mutant_copies_vectors_at_0x10_0x20_returning_second'],
    'true_when_pointers_at_0x40_and_0x10_of_object_at_8_are_null': ['bb_mutant_returns_zero', 'bb_mutant_returns_true_only',
                                                                    'bb_mutant_low_dwords_of_links_at_0x40_0x10_clear',
                                                                    'bb_mutant_link_at_0x40_of_object_at_8_null'],
    'true_when_object_at_0x20_has_pointer_at_0x10': ['bb_mutant_returns_zero', 'bb_mutant_returns_true_only',
                                                     'bb_mutant_object_at_0x20_present', 'bb_mutant_low_dword_of_link_at_0x10_set'],
    'qword_at_8_of_object_at_0x10_or_zero': ['bb_mutant_returns_zero', 'bb_mutant_qword_at_0_of_object_at_0x10_or_zero',
                                             'bb_mutant_low_dword_at_8_of_object_at_0x10_or_zero',
                                             'bb_mutant_qword_at_8_of_object_at_0x10_or_minus_one'],
    'dword_of_pointer_at_0x10_or_minus_one': ['bb_mutant_returns_zero', 'bb_mutant_dword_of_pointer_at_0x10_or_zero',
                                              'bb_mutant_dword_at_4_of_pointer_at_0x10_or_minus_one',
                                              'bb_mutant_word_of_pointer_at_0x10_or_minus_one'],
    'dword_of_record_at_0x88_of_object_at_8_or_minus_one': ['bb_mutant_returns_zero', 'bb_mutant_dword_of_record_at_0x88_or_zero',
                                                            'bb_mutant_dword_at_4_of_record_at_0x88_or_minus_one'],
    'byte_at_0x1a_of_record_at_0x88_of_object_at_8_or_zero': ['bb_mutant_returns_zero', 'bb_mutant_byte_at_0x1b_of_record_at_0x88',
                                                              'bb_mutant_byte_at_0x1a_of_record_at_0x88_or_one'],
    'takes_pending_byte_at_0x10d': ['bb_mutant_returns_zero', 'bb_mutant_returns_true_only', 'bb_mutant_takes_pending_byte_keeping_it',
                                    'bb_mutant_takes_pending_low_bit_at_0x10d'],
    'negated_flag_from_own_slot_0x80_as_dword': ['bb_mutant_returns_zero', 'bb_mutant_own_slot_0x80_flag_not_negated',
                                                 'bb_mutant_own_slot_0x78_negated', 'bb_mutant_own_slot_0x80_whole_result_negated'],
    'wide_text_of_small_buffer_at_0x928': ['bb_mutant_returns_zero', 'bb_mutant_wide_heap_when_capacity_above_8',
                                           'bb_mutant_wide_text_signed_capacity', 'bb_mutant_wide_text_low_dword_capacity'],
})


# Batch 41: flags and small fields stored in a dword's bits, notifications of a held object, a small-buffer text, record copies.

HELD_DWORDS = (0x00000000, 0xffffffff, 0x5aa5c33c)
BIT_FLAGS = (0, 1, 2, 0xff, 0x100, 0xffffff01)   # only the low byte counts, shifted whole


def held_dword_flag_bit_cases(address: str, value: int | None) -> list[dict]:
    """Each held dword (clear, every bit, a mix) against flags of zero, one, two and every bit in
    the low byte (they reach the bits above), and with only upper bits or upper bits and one."""
    return [record_case(address, f'flag_{n}', 3 + 7 * n, 'void', {0x0: dword(held)}, {'rsi': flag})
            for n, (held, flag) in enumerate((held, flag) for held in HELD_DWORDS for flag in BIT_FLAGS)]


FIELD_VALUES = (0, 1, 5, 7, 8, 0xffffffff, 0x80000006)


def field_bits_cases(address: str, value: int | None) -> list[dict]:
    """Each held dword against values that fit the field, are one too wide, have every bit or
    only a high bit above the field."""
    return [record_case(address, f'value_{n}', 3 + 7 * n, 'void', {0x0: dword(held)}, {'rsi': field})
            for n, (held, field) in enumerate((held, field) for held in HELD_DWORDS for field in FIELD_VALUES)]


def wide_text_cases_at(string_at: int):
    def cases(address: str, value: int | None) -> list[dict]:
        """Capacities (at STRING_AT + 0x18) below, at and above 8, one with bit 63 set (an unsigned
        compare) and one with only an upper-half bit set; the text bytes distinct."""
        out = []
        size = string_at + 0x38
        for n, capacity in enumerate(CAPACITIES):
            case = record_case(address, f'capacity_{n}', 3 + 7 * n, 'i64', None)
            case['buffers']['object'] = {'size': size, 'bytes': object_bytes(3 + 7 * n, size)}
            case['memory'].append({'addr': f'buf:object+0x{string_at + 0x18:x}', 'bytes': qword(capacity)})
            out.append(case)
        return out
    return cases


FAR_COPY_RECORD_SIZE = 0x130


def far_copy_cases(address: str, value: int | None) -> list[dict]:
    """A destination of distinct bytes large enough for the copied fields and the bytes around
    them, and a source of distinct bytes, from two seeds."""
    out = []
    for case_id, seed in (('source_a', 3), ('source_b', 101)):
        case = record_case(address, case_id, seed, 'void', None, {'rsi': 'buf:source'})
        case['buffers']['object'] = {'size': FAR_COPY_RECORD_SIZE, 'bytes': object_bytes(seed, FAR_COPY_RECORD_SIZE)}
        case['buffers']['source'] = {'size': PROBE_SIZE, 'bytes': probe_bytes(seed + 1)}
        out.append(case)
    return out


FLAG_BITS = (24, 28, 30, 16, 17, 20, 7, 3, 4)
COPIED_AT = (0x108, 0x114, 0xfc)

CASES.update({f'stores_flag_in_bit_{bit}_of_first_dword': held_dword_flag_bit_cases for bit in FLAG_BITS})
CASES.update({f'copies_qword_and_dword_of_second_to_0x{at:x}': far_copy_cases for at in COPIED_AT})
CASES.update({
    'stores_inverted_flag_in_bit_20_of_first_dword': held_dword_flag_bit_cases,
    'stores_low_bit_in_bit_19_of_first_dword': field_bits_cases,
    'stores_low_three_bits_at_bit_8_of_first_dword': field_bits_cases,
    'stores_low_three_bits_at_bit_12_of_first_dword': field_bits_cases,
    'calls_slot_0x70_of_object_at_0x10_of_third_when_both_set': notified_third_cases,
    'calls_slot_0x68_of_object_at_0x10_of_third_when_both_set': notified_third_cases,
    'wide_text_of_small_buffer_at_0x508': wide_text_cases_at(0x508),
})

MUTANTS.update({f'stores_flag_in_bit_{bit}_of_first_dword':
                ['bb_mutant_does_nothing', f'bb_mutant_stores_flag_in_bit_{bit - 1}', f'bb_mutant_stores_flag_bit_{bit}_as_bool',
                 f'bb_mutant_sets_flag_bit_{bit}_without_clearing']
                for bit in FLAG_BITS})
MUTANTS.update({f'copies_qword_and_dword_of_second_to_0x{at:x}':
                ['bb_mutant_does_nothing', f'bb_mutant_copies_qword_only_to_0x{at:x}', f'bb_mutant_copies_two_qwords_to_0x{at:x}',
                 f'bb_mutant_copies_qword_and_dword_to_0x{at + 4:x}']
                for at in COPIED_AT})
MUTANTS.update({
    'stores_inverted_flag_in_bit_20_of_first_dword': ['bb_mutant_does_nothing', 'bb_mutant_stores_flag_in_bit_20_not_inverted',
                                                      'bb_mutant_stores_inverted_flag_in_bit_21',
                                                      'bb_mutant_stores_inverted_flag_bit_20_as_bool'],
    'stores_low_bit_in_bit_19_of_first_dword': ['bb_mutant_does_nothing', 'bb_mutant_stores_low_two_bits_at_bit_19',
                                                'bb_mutant_stores_low_bit_in_bit_20', 'bb_mutant_sets_low_bit_in_bit_19_without_clearing'],
    'stores_low_three_bits_at_bit_8_of_first_dword': ['bb_mutant_does_nothing', 'bb_mutant_stores_low_four_bits_at_bit_8',
                                                      'bb_mutant_stores_low_three_bits_at_bit_9',
                                                      'bb_mutant_sets_low_three_bits_at_bit_8_without_clearing'],
    'stores_low_three_bits_at_bit_12_of_first_dword': ['bb_mutant_does_nothing', 'bb_mutant_stores_low_four_bits_at_bit_12',
                                                       'bb_mutant_stores_low_three_bits_at_bit_13',
                                                       'bb_mutant_sets_low_three_bits_at_bit_12_without_clearing'],
    'calls_slot_0x70_of_object_at_0x10_of_third_when_both_set': ['bb_mutant_does_nothing', 'bb_mutant_notifies_slot_0x80_of_third',
                                                                 'bb_mutant_notifies_slot_0x70_with_holder',
                                                                 'bb_mutant_notifies_slot_0x68_of_third'],
    'calls_slot_0x68_of_object_at_0x10_of_third_when_both_set': ['bb_mutant_does_nothing', 'bb_mutant_notifies_slot_0x70_of_third',
                                                                 'bb_mutant_notifies_slot_0x68_with_holder',
                                                                 'bb_mutant_notifies_slot_0x60_of_third'],
    'wide_text_of_small_buffer_at_0x508': ['bb_mutant_returns_zero', 'bb_mutant_wide_heap_at_0x508_when_capacity_above_8',
                                           'bb_mutant_wide_text_at_0x508_signed_capacity',
                                           'bb_mutant_wide_text_at_0x508_low_dword_capacity'],
})


# Batch 42: reads, stores and addresses of entries of arrays held at fixed offsets, a two-dword copy.

INDEXED_ELEMENTS = 16   # room for a mutant with a wider stride at the largest index
INDEXED_START = 2   # the array pointer starts this many entries into its buffer
SIGNED_INDEXES = (0, 3, -2)   # a signed index reaches before the pointer
UNSIGNED_INDEXES = (0, 3, 5)
ADDRESS_ONLY_INDEXES = (0, 3, 5, 0x80000000, 0xffffffff)   # an address is never read, so any index is safe
INDEX_UPPER_BITS = 0xdeadbeef00000000
STORED_VALUE = 0x0123456789abcdef


def indexed_array_cases(array_at: int, entry_bytes: int, returns: str, indexes: tuple[int, ...] = SIGNED_INDEXES):
    def cases(address: str, value: int | None) -> list[dict]:
        """An array of ENTRY_BYTES-byte entries of distinct bytes, the pointer at ARRAY_AT aimed
        INDEXED_START entries into its buffer, at each index under nonzero upper bits of rsi; a
        stored value (rdx) with every width's bits distinct."""
        out = []
        size = entry_bytes * INDEXED_ELEMENTS
        for n, index in enumerate(indexes):
            case = record_case(address, f'index_{index & 0xffffffff:x}', 3 + 13 * n, returns, None,
                               {'rsi': INDEX_UPPER_BITS | (index & 0xffffffff), 'rdx': STORED_VALUE})
            fill = probe_bytes(50 + n, size) if size <= PROBE_LIMIT else object_bytes(50 + n, size)
            case['buffers']['entries'] = {'size': size, 'bytes': fill}
            case['memory'].append({'addr': f'buf:object+0x{array_at:x}', 'pointer': f'entries+0x{entry_bytes * INDEXED_START:x}'})
            out.append(case)
        return out
    return cases


def two_dword_copy_cases(address: str, value: int | None) -> list[dict]:
    """A source of distinct bytes from two seeds, and a destination four bytes past the source
    (copied one dword at a time, the second dword read after the first is stored)."""
    out = source_buffer_cases('void')(address, value)
    overlap = record_case(address, 'destination_over_source', 211, 'void', None, {'rdi': 'buf:object+0x4', 'rsi': 'buf:object'})
    out.append(overlap)
    return out


CASES.update({
    'qword_at_0x10_of_entry_at_signed_index_in_0x18_byte_array_at_0': indexed_array_cases(0, 0x18, 'i64'),
    'qword_at_8_of_entry_at_signed_index_in_0x18_byte_array_at_0': indexed_array_cases(0, 0x18, 'i64'),
    'stores_qword_at_0x10_of_entry_at_signed_index_in_0x18_byte_array_at_0': indexed_array_cases(0, 0x18, 'void'),
    'dword_at_0x10_of_entry_at_signed_index_in_0x18_byte_array_at_0': indexed_array_cases(0, 0x18, 'i32'),
    'stores_dword_at_0x10_of_entry_at_signed_index_in_0x18_byte_array_at_0': indexed_array_cases(0, 0x18, 'void'),
    'qword_at_8_of_entry_at_signed_index_in_0x18_byte_array_at_0x10': indexed_array_cases(0x10, 0x18, 'i64'),
    'qword_at_0_of_entry_at_signed_index_in_0x18_byte_array_at_0x10': indexed_array_cases(0x10, 0x18, 'i64'),
    'address_of_entry_at_signed_index_in_0x30_byte_array_at_0': indexed_array_cases(0, 0x30, 'i64'),
    'address_of_entry_at_signed_index_in_0x18_byte_array_at_0': indexed_array_cases(0, 0x18, 'i64'),
    'address_of_entry_at_signed_index_in_0x28_byte_array_at_8': indexed_array_cases(0x8, 0x28, 'i64'),
    'stores_word_at_signed_index_in_array_at_0x10': indexed_array_cases(0x10, 0x2, 'void'),
    'stores_dword_at_signed_index_in_array_at_0x10': indexed_array_cases(0x10, 0x4, 'void'),
    'qword_at_signed_index_in_array_at_0x20': indexed_array_cases(0x20, 0x8, 'i64'),
    'qword_at_signed_index_in_array_at_0x18': indexed_array_cases(0x18, 0x8, 'i64'),
    'qword_at_unsigned_index_in_array_at_0x40': indexed_array_cases(0x40, 0x8, 'i64', UNSIGNED_INDEXES),
    'qword_at_unsigned_index_in_array_at_0x18': indexed_array_cases(0x18, 0x8, 'i64', UNSIGNED_INDEXES),
    'qword_at_unsigned_index_in_array_at_0x10': indexed_array_cases(0x10, 0x8, 'i64', UNSIGNED_INDEXES),
    'address_of_entry_at_unsigned_index_in_0x10_byte_array_at_8': indexed_array_cases(0x8, 0x10, 'i64', ADDRESS_ONLY_INDEXES),
    'copies_two_dwords_from_second_to_first': two_dword_copy_cases,
})

MUTANTS.update({
    'qword_at_0x10_of_entry_at_signed_index_in_0x18_byte_array_at_0': ['bb_mutant_returns_zero', 'bb_mutant_qword_at_0x10_signed_in_0x18_array_0_next_index', 'bb_mutant_qword_at_0x10_signed_in_0x18_array_0_low_dword', 'bb_mutant_qword_at_0x10_signed_in_0x18_array_0_stride_0x20'],
    'qword_at_8_of_entry_at_signed_index_in_0x18_byte_array_at_0': ['bb_mutant_returns_zero', 'bb_mutant_qword_at_8_signed_in_0x18_array_0_next_index', 'bb_mutant_qword_at_8_signed_in_0x18_array_0_low_dword', 'bb_mutant_qword_at_8_signed_in_0x18_array_0_stride_0x20'],
    'stores_qword_at_0x10_of_entry_at_signed_index_in_0x18_byte_array_at_0': ['bb_mutant_does_nothing', 'bb_mutant_stores_qword_at_0x10_signed_in_0x18_array_0_next_index', 'bb_mutant_stores_qword_at_0x10_signed_in_0x18_array_0_half_width', 'bb_mutant_stores_qword_at_0x10_signed_in_0x18_array_0_stride_0x20'],
    'dword_at_0x10_of_entry_at_signed_index_in_0x18_byte_array_at_0': ['bb_mutant_returns_zero', 'bb_mutant_dword_at_0x10_signed_in_0x18_array_0_next_index', 'bb_mutant_dword_at_0x10_signed_in_0x18_array_0_low_word', 'bb_mutant_dword_at_0x10_signed_in_0x18_array_0_stride_0x20'],
    'stores_dword_at_0x10_of_entry_at_signed_index_in_0x18_byte_array_at_0': ['bb_mutant_does_nothing', 'bb_mutant_stores_dword_at_0x10_signed_in_0x18_array_0_next_index', 'bb_mutant_stores_dword_at_0x10_signed_in_0x18_array_0_half_width', 'bb_mutant_stores_dword_at_0x10_signed_in_0x18_array_0_stride_0x20'],
    'qword_at_8_of_entry_at_signed_index_in_0x18_byte_array_at_0x10': ['bb_mutant_returns_zero', 'bb_mutant_qword_at_8_signed_in_0x18_array_0x10_next_index', 'bb_mutant_qword_at_8_signed_in_0x18_array_0x10_low_dword', 'bb_mutant_qword_at_8_signed_in_0x18_array_0x10_stride_0x20'],
    'qword_at_0_of_entry_at_signed_index_in_0x18_byte_array_at_0x10': ['bb_mutant_returns_zero', 'bb_mutant_qword_at_0_signed_in_0x18_array_0x10_next_index', 'bb_mutant_qword_at_0_signed_in_0x18_array_0x10_low_dword', 'bb_mutant_qword_at_0_signed_in_0x18_array_0x10_stride_0x20'],
    'address_of_entry_at_signed_index_in_0x30_byte_array_at_0': ['bb_mutant_returns_zero', 'bb_mutant_address_signed_in_0x30_array_0_next_index', 'bb_mutant_address_signed_in_0x30_array_0_stride_0x38', 'bb_mutant_address_signed_in_0x30_array_0_plus_8'],
    'address_of_entry_at_signed_index_in_0x18_byte_array_at_0': ['bb_mutant_returns_zero', 'bb_mutant_address_signed_in_0x18_array_0_next_index', 'bb_mutant_address_signed_in_0x18_array_0_stride_0x20', 'bb_mutant_address_signed_in_0x18_array_0_plus_8'],
    'address_of_entry_at_signed_index_in_0x28_byte_array_at_8': ['bb_mutant_returns_zero', 'bb_mutant_address_signed_in_0x28_array_8_next_index', 'bb_mutant_address_signed_in_0x28_array_8_stride_0x30', 'bb_mutant_address_signed_in_0x28_array_8_plus_8'],
    'stores_word_at_signed_index_in_array_at_0x10': ['bb_mutant_does_nothing', 'bb_mutant_stores_word_at_signed_array_0x10_next_index', 'bb_mutant_stores_word_at_signed_array_0x10_half_width', 'bb_mutant_stores_word_at_signed_array_0x10_stride_4'],
    'stores_dword_at_signed_index_in_array_at_0x10': ['bb_mutant_does_nothing', 'bb_mutant_stores_dword_at_signed_array_0x10_next_index', 'bb_mutant_stores_dword_at_signed_array_0x10_half_width', 'bb_mutant_stores_dword_at_signed_array_0x10_stride_8'],
    'qword_at_signed_index_in_array_at_0x20': ['bb_mutant_returns_zero', 'bb_mutant_qword_at_signed_array_0x20_next_index', 'bb_mutant_qword_at_signed_array_0x20_low_dword', 'bb_mutant_qword_at_signed_array_0x20_stride_0x10'],
    'qword_at_signed_index_in_array_at_0x18': ['bb_mutant_returns_zero', 'bb_mutant_qword_at_signed_array_0x18_next_index', 'bb_mutant_qword_at_signed_array_0x18_low_dword', 'bb_mutant_qword_at_signed_array_0x18_stride_0x10'],
    'qword_at_unsigned_index_in_array_at_0x40': ['bb_mutant_returns_zero', 'bb_mutant_qword_at_unsigned_array_0x40_next_index', 'bb_mutant_qword_at_unsigned_array_0x40_low_dword', 'bb_mutant_qword_at_unsigned_array_0x40_stride_0x10'],
    'qword_at_unsigned_index_in_array_at_0x18': ['bb_mutant_returns_zero', 'bb_mutant_qword_at_unsigned_array_0x18_next_index', 'bb_mutant_qword_at_unsigned_array_0x18_low_dword', 'bb_mutant_qword_at_unsigned_array_0x18_stride_0x10'],
    'qword_at_unsigned_index_in_array_at_0x10': ['bb_mutant_returns_zero', 'bb_mutant_qword_at_unsigned_array_0x10_next_index', 'bb_mutant_qword_at_unsigned_array_0x10_low_dword', 'bb_mutant_qword_at_unsigned_array_0x10_stride_0x10'],
    'address_of_entry_at_unsigned_index_in_0x10_byte_array_at_8': ['bb_mutant_returns_zero', 'bb_mutant_address_unsigned_in_0x10_array_8_next_index', 'bb_mutant_address_unsigned_in_0x10_array_8_stride_0x18', 'bb_mutant_address_unsigned_in_0x10_array_8_plus_8', 'bb_mutant_address_signed_in_0x10_array_8'],
    'copies_two_dwords_from_second_to_first': ['bb_mutant_does_nothing', 'bb_mutant_copies_first_dword_only', 'bb_mutant_copies_two_dwords_as_one_qword', 'bb_mutant_copies_two_dwords_swapped'],
})


# Batch 43: record copies, low-bit fields, compares and tests of fields, guarded reads through a held pointer.

def sized_record_case(address: str, case_id: str, seed: int, returns: str, size: int, fields: dict[int, str]) -> dict:
    """record_case with an object of SIZE distinct bytes."""
    case = record_case(address, case_id, seed, returns)
    case['buffers']['object'] = {'size': size, 'bytes': object_bytes(seed, size)}
    case['memory'] = [{'addr': f'buf:object+0x{offset:x}', 'bytes': value} for offset, value in fields.items()]
    return case


COUNT_LIMITS = ((0, 1), (1, 0), (5, 5), (0x80000000, 1), (1, 0x80000000), (0xffffffff, 0), (0, 0xffffffff))


def count_below_limit_cases(address: str, value: int | None) -> list[dict]:
    """Counts below, above and equal to the limit, and pairs with bit 31 set on either side (an
    unsigned compare)."""
    return [record_case(address, f'count_{n}', 3 + 7 * n, 'i8', {0x98: dword(count), 0x88: dword(limit)})
            for n, (count, limit) in enumerate(COUNT_LIMITS)]


STATE_RECORD_SIZE = 0x130
STATES = (0, 1, 2, 0xffffffff, 0x101)


def state_one_cases(address: str, value: int | None) -> list[dict]:
    """The dword at 0x124 zero, one, two, every bit and one with a bit above the low byte."""
    return [sized_record_case(address, f'state_{n}', 3 + 7 * n, 'i8', STATE_RECORD_SIZE, {0x124: dword(state)})
            for n, state in enumerate(STATES)]


STORED_POINTER_VALUES = (0, 1, 1 << 63, 1 << 32)


def pointer_set_cases(pointer_at: int, returns: str):
    def cases(address: str, value: int | None) -> list[dict]:
        """The pointer at POINTER_AT clear, set in the lowest bit, only in the highest and only in
        the upper half (the whole qword counts)."""
        return [record_case(address, f'pointer_{n}', 3 + 7 * n, returns, {pointer_at: qword(pointer)})
                for n, pointer in enumerate(STORED_POINTER_VALUES)]
    return cases


ONCE_BYTES = (0, 1, 2, 0x80)


def once_cases(address: str, value: int | None) -> list[dict]:
    """The byte at 0xc clear, one, two and the high bit alone (any nonzero counts as set)."""
    return [record_case(address, f'done_{n}', 3 + 7 * n, 'i8', {0xc: f'{done:02x}'}) for n, done in enumerate(ONCE_BYTES)]


OPTIONAL_DWORDS = ((1, 5), (1, 0x80000000), (1, 0xffffffff), (0, 5), (2, 0x80000001), (0x80, 7))


def optional_dword_cases(address: str, value: int | None) -> list[dict]:
    """Present (one, two, the high bit alone) or not, with positive and negative values (sign-extended
    to the qword)."""
    return [record_case(address, f'optional_{n}', 3 + 7 * n, 'i64', {0x20: f'{present:02x}', 0x24: dword(held)})
            for n, (present, held) in enumerate(OPTIONAL_DWORDS)]


def optional_qword_cases(address: str, value: int | None) -> list[dict]:
    """The pointer at 0x40 clear, set in the lowest bit, only in the highest and only in the upper
    half, the qword at 0x60 distinct."""
    return [record_case(address, f'present_{n}', 3 + 7 * n, 'i64', {0x40: qword(present)})
            for n, present in enumerate(STORED_POINTER_VALUES)]


GUARDED_VALUES = (None, 0, 0xffffffff, 0x80000000)


def guarded_field_cases(holder_at: int, field_at: int, returns: str):
    def cases(address: str, value: int | None) -> list[dict]:
        """No object at HOLDER_AT, and an object of distinct bytes whose field at FIELD_AT keeps its
        bytes, is zero, every bit of the low dword and bit 31 alone."""
        out = [record_case(address, 'no_object', 41, returns, {holder_at: qword(0)})]
        for n, held in enumerate(GUARDED_VALUES):
            case = target_case(address, f'object_{n}', 3 + 7 * n, returns, holder_at, PROBE_SIZE,
                               {} if held is None else {field_at: dword(held)})
            out.append(case)
        return out
    return cases


COPIED_AT_43 = (0x14, 0x20, 0x40)



def overlapping_copy_cases(copied_at: int):
    def cases(address: str, value: int | None) -> list[dict]:
        """The cases of far_copy_cases, and a source four bytes into the record's own qword at
        COPIED_AT: the dword stored first lands inside the qword read after it, so copying the
        qword first gives other bytes."""
        out = far_copy_cases(address, value)
        case = record_case(address, 'source_over_destination', 57, 'void', None, {'rsi': f'buf:object+0x{copied_at + 4:x}'})
        case['buffers']['object'] = {'size': FAR_COPY_RECORD_SIZE, 'bytes': object_bytes(57, FAR_COPY_RECORD_SIZE)}
        out.append(case)
        return out
    return cases


COPIED_AT_ALL = COPIED_AT + COPIED_AT_43   # batch 41's three copy families get the overlap case too

CASES.update({f'copies_qword_and_dword_of_second_to_0x{at:x}': overlapping_copy_cases(at) for at in COPIED_AT_ALL})
CASES.update({
    'stores_low_two_bits_at_bit_0_of_first_dword': field_bits_cases,
    'stores_low_three_bits_at_bit_0_of_first_dword': field_bits_cases,
    'stores_upper_half_mask_qword': seeded_record_cases('void'),
    'dword_at_0x98_below_dword_at_0x88': count_below_limit_cases,
    'dword_at_0x124_is_one': state_one_cases,
    'pointer_at_0x18_set_as_dword': pointer_set_cases(0x18, 'i32'),
    'sets_byte_at_0xc_returning_whether_it_was_set': once_cases,
    'signed_dword_at_0x24_when_byte_at_0x20_set_else_zero': optional_dword_cases,
    'qword_at_0x60_when_pointer_at_0x40_set_else_zero': optional_qword_cases,
    'dword_at_0x28_of_object_at_0x28_or_zero': guarded_field_cases(0x28, 0x28, 'i32'),
    'qword_at_8_of_object_at_0x70_or_zero': guarded_field_cases(0x70, 0x8, 'i64'),
    'qword_at_8_of_object_at_8_or_zero': guarded_field_cases(0x8, 0x8, 'i64'),
    'dword_at_0xc_of_object_at_0_or_minus_one': guarded_field_cases(0x0, 0xc, 'i32'),
    'dword_at_8_of_object_at_0_or_minus_one': guarded_field_cases(0x0, 0x8, 'i32'),
})

MUTANTS.update({f'copies_qword_and_dword_of_second_to_0x{at:x}':
                ['bb_mutant_does_nothing', f'bb_mutant_copies_qword_only_to_0x{at:x}', f'bb_mutant_copies_two_qwords_to_0x{at:x}',
                 f'bb_mutant_copies_qword_and_dword_to_0x{at + 4:x}', f'bb_mutant_copies_qword_then_dword_to_0x{at:x}']
                for at in COPIED_AT_ALL})
MUTANTS.update({
    'stores_low_two_bits_at_bit_0_of_first_dword': ['bb_mutant_does_nothing', 'bb_mutant_stores_low_three_bits_at_bit_0',
                                                    'bb_mutant_stores_low_two_bits_at_bit_1',
                                                    'bb_mutant_sets_low_two_bits_at_bit_0_without_clearing'],
    'stores_low_three_bits_at_bit_0_of_first_dword': ['bb_mutant_does_nothing', 'bb_mutant_stores_low_four_bits_at_bit_0',
                                                      'bb_mutant_stores_low_three_bits_at_bit_1',
                                                      'bb_mutant_sets_low_three_bits_at_bit_0_without_clearing'],
    'stores_upper_half_mask_qword': ['bb_mutant_does_nothing', 'bb_mutant_stores_lower_half_mask_qword',
                                     'bb_mutant_stores_upper_half_mask_dword_at_4', 'bb_mutant_stores_all_bits_qword'],
    'dword_at_0x98_below_dword_at_0x88': ['bb_mutant_returns_zero', 'bb_mutant_count_at_0x98_at_most_limit',
                                          'bb_mutant_count_at_0x98_below_limit_signed', 'bb_mutant_limit_at_0x88_below_count'],
    'dword_at_0x124_is_one': ['bb_mutant_returns_zero', 'bb_mutant_dword_at_0x124_nonzero', 'bb_mutant_low_byte_at_0x124_is_one'],
    'pointer_at_0x18_set_as_dword': ['bb_mutant_returns_zero', 'bb_mutant_low_dword_at_0x18_set', 'bb_mutant_pointer_at_0x18_clear'],
    'sets_byte_at_0xc_returning_whether_it_was_set': ['bb_mutant_returns_zero', 'bb_mutant_returns_true_only',
                                                      'bb_mutant_sets_byte_at_0xc_always', 'bb_mutant_tests_low_bit_at_0xc'],
    'signed_dword_at_0x24_when_byte_at_0x20_set_else_zero': ['bb_mutant_returns_zero', 'bb_mutant_unsigned_dword_at_0x24_when_set',
                                                             'bb_mutant_signed_dword_at_0x24_always',
                                                             'bb_mutant_signed_dword_at_0x24_when_low_bit_set'],
    'qword_at_0x60_when_pointer_at_0x40_set_else_zero': ['bb_mutant_returns_zero', 'bb_mutant_qword_at_0x60_always',
                                                         'bb_mutant_qword_at_0x60_when_low_dword_at_0x40_set',
                                                         'bb_mutant_qword_at_0x58_when_pointer_at_0x40_set'],
    'dword_at_0x28_of_object_at_0x28_or_zero': ['bb_mutant_returns_zero', 'bb_mutant_dword_at_0x2c_of_object_at_0x28_or_zero',
                                                'bb_mutant_dword_at_0x28_of_object_at_0x28_or_minus_one'],
    'qword_at_8_of_object_at_0x70_or_zero': ['bb_mutant_returns_zero', 'bb_mutant_qword_at_0x10_of_object_at_0x70_or_zero',
                                             'bb_mutant_low_dword_at_8_of_object_at_0x70_or_zero'],
    'qword_at_8_of_object_at_8_or_zero': ['bb_mutant_returns_zero', 'bb_mutant_qword_at_0x10_of_object_at_8_or_zero',
                                          'bb_mutant_low_dword_at_8_of_object_at_8_or_zero'],
    'dword_at_0xc_of_object_at_0_or_minus_one': ['bb_mutant_returns_zero', 'bb_mutant_dword_at_0x10_of_object_at_0_or_minus_one',
                                                 'bb_mutant_dword_at_0xc_of_object_at_0_or_zero'],
    'dword_at_8_of_object_at_0_or_minus_one': ['bb_mutant_returns_zero', 'bb_mutant_dword_at_0xc_of_object_at_0_or_minus_one',
                                               'bb_mutant_dword_at_8_of_object_at_0_or_zero'],
})


# Batch 44: held-object calls, a counter with a reset, guarded tests and reads, record clears, vectors, a float compare.

WIDE_TABLE_SLOTS = 0x30   # room for slot 0x160 and the slots on either side of it


def wide_table_object_cases(object_at: int):
    def cases(address: str, value: int | None) -> list[dict]:
        """No object at OBJECT_AT (no call), and objects whose table of stubs reaches past slot
        0x160, from two seeds."""
        out = [record_case(address, 'no_object', 41, 'void', {object_at: qword(0)})]
        for case_id, seed in (('object_a', 3), ('object_b', 101)):
            case = record_case(address, case_id, seed, 'void')
            case['buffers']['held'] = {'size': PROBE_SIZE, 'bytes': probe_bytes(seed + 1)}
            case['buffers']['held_table'] = {'size': 8 * WIDE_TABLE_SLOTS}
            case['memory'].append({'addr': 'buf:held+0x0', 'pointer': 'held_table'})
            for slot in range(WIDE_TABLE_SLOTS):
                case['memory'].append({'addr': f'buf:held_table+0x{8 * slot:x}', 'guest': record_stub(1, slot)})
                case['stubs'].append({'address': record_stub(1, slot), 'argc': 1, 'ret': seed << 32 | slot})
            case['memory'].append({'addr': f'buf:object+0x{object_at:x}', 'pointer': 'held'})
            out.append(case)
        return out
    return cases


COUNTER_RESETS = (0, 1, 2, 0x80)
COUNTER_COUNTS = (5, 0x7fffffff, 0xffffffff)


def counter_cases(address: str, value: int | None) -> list[dict]:
    """The reset byte at 0x40 clear, one, two and the high bit alone (any nonzero resets), against
    counts that count up, overflow the sign and wrap; the counted byte at 0x18 starts clear."""
    return [record_case(address, f'counter_{n}', 3 + 7 * n, 'void', {0x40: f'{reset:02x}', 0xc: dword(count), 0x18: '00'})
            for n, (reset, count) in enumerate((reset, count) for reset in COUNTER_RESETS for count in COUNTER_COUNTS)]


FLAG_BYTES = (0, 1, 0x80)


def held_flag_byte_cases(address: str, value: int | None) -> list[dict]:
    """No object at 0x28, and an object whose byte at 0x20 is clear, one and the high bit alone."""
    out = [record_case(address, 'no_object', 41, 'i8', {0x28: qword(0)})]
    out += [target_case(address, f'flag_{n}', 3 + 7 * n, 'i8', 0x28, PROBE_SIZE, {0x20: f'{flag:02x}'})
            for n, flag in enumerate(FLAG_BYTES)]
    return out


BUFFER_POINTERS = (0, 1, 1 << 63)
BUFFER_COUNTS = (0, 1, 0x8000)


def counted_buffer_cases(address: str, value: int | None) -> list[dict]:
    """The pointer at 0 clear, set in the lowest bit and only in the highest, against counts at 0xc
    of zero, one and only the word's high bit."""
    return [record_case(address, f'buffer_{n}', 3 + 7 * n, 'i8', {0x0: qword(data), 0xc: count.to_bytes(2, 'little').hex()})
            for n, (data, count) in enumerate((data, count) for data in BUFFER_POINTERS for count in BUFFER_COUNTS)]


BLOCK_OFFSETS = (0, 0x10, 0x80000000, 0xffffffff)


def offset_block_cases(address: str, value: int | None) -> list[dict]:
    """No object at 0x10 (null), and an object whose offset at 0xc is zero, small, bit 31 alone and
    every bit (zero-extended: the address is only computed, never read)."""
    out = [record_case(address, 'no_object', 41, 'i64', {0x10: qword(0)})]
    out += [target_case(address, f'offset_{n}', 3 + 7 * n, 'i64', 0x10, PROBE_SIZE, {0xc: dword(offset)})
            for n, offset in enumerate(BLOCK_OFFSETS)]
    return out


def overlapping_vector_pair_cases(address: str, value: int | None) -> list[dict]:
    """A source of distinct bytes from two seeds, and a source at the record itself: its second
    vector is where the first is stored, so reading both before storing either shows."""
    out = source_buffer_cases('void')(address, value)
    out.append(record_case(address, 'source_over_record', 57, 'void', None, {'rsi': 'buf:object'}))
    return out


GATHERED_FLOATS = ((0x3f800000, 0x40000000, 0x40400000), (0x80000000, 0x7fa00001, 0xff800000), (0x00000001, 0xffffffff, 0x7f7fffff))


def gathered_vector_cases(address: str, value: int | None) -> list[dict]:
    """Floats at 0x14, 0x18 and 0x1c: ordinary values, minus zero with a NaN payload and minus
    infinity, and a denormal, an all-ones NaN and the largest float; all of xmm0 compared."""
    return [vector_returning(record_case(address, f'floats_{n}', 3 + 7 * n, 'vec',
                                         {0x14: dword(x), 0x18: dword(y), 0x1c: dword(z)}))
            for n, (x, y, z) in enumerate(GATHERED_FLOATS)]


OWN_COUNTS = (2, 3, 0xffffffff, 0x80000000, 0x100000003, 0x7fffffff)


def own_count_cases(address: str, value: int | None) -> list[dict]:
    """Slot 0x58 of the object's own table giving two, three, -1, the most negative dword, three
    with an upper-half bit (the dword counts) and the largest dword (a signed compare)."""
    out = []
    for n, result in enumerate(OWN_COUNTS):
        case = own_table_case(address, f'count_{n}', 3 + 7 * n, {}, 'i8')
        case['stubs'] = [dict(stub, ret=result) if stub['address'] == record_stub(0, 0x58 // 8) else stub for stub in case['stubs']]
        out.append(case)
    return out


FLOAT_PAIRS = ((0x3f800000, 0x3f800000), (0x3f800000, 0x40000000), (0x00000000, 0x80000000), (0x7fc00000, 0x7fc00000),
               (0x7fc00000, 0x3f800000), (0x00000001, 0x00000001))


def float_pair_cases(address: str, value: int | None) -> list[dict]:
    """Equal floats, different ones, zero against minus zero (equal), a NaN against itself and a
    number (never equal) and equal denormals."""
    return [record_case(address, f'floats_{n}', 3 + 7 * n, 'i32', {0x8: dword(first), 0xc: dword(second)})
            for n, (first, second) in enumerate(FLOAT_PAIRS)]


CASES.update({
    'calls_slot_0x160_of_object_at_8_when_set': wide_table_object_cases(0x8),
    'result_of_slot_0x28_of_object_at_0x18_or_zero': held_result_cases(0x18, 0x28, 'i64'),
    'counts_dword_at_0xc_or_resets_it_to_8': counter_cases,
    'true_when_object_at_0x28_has_byte_at_0x20_set': held_flag_byte_cases,
    'true_when_pointer_at_0_set_and_word_at_0xc_nonzero': counted_buffer_cases,
    'address_at_dword_offset_0xc_of_object_at_0x10_or_null': offset_block_cases,
    'dword_at_0x1c_of_object_at_8_or_minus_one': guarded_field_cases(0x8, 0x1c, 'i32'),
    'dword_at_4_of_object_at_8_or_minus_one': guarded_field_cases(0x8, 0x4, 'i32'),
    'clears_qwords_at_0x10_and_8_returning_true': seeded_record_cases('i8'),
    'clears_qword_at_0_dword_at_8_and_byte_at_0xc': seeded_record_cases('void'),
    'stores_qword_then_clears_qwords_at_0x10_and_8': seeded_record_cases(
        'void', {'rsi': STORED_QWORD}, {'rsi': ~STORED_QWORD & WORD_MASK}),
    'copies_two_vectors_of_second_to_0x10_and_0x20': overlapping_vector_pair_cases,
    'vector_of_floats_at_0x14_0x18_and_0x1c': gathered_vector_cases,
    'result_of_own_slot_0x58_above_two': own_count_cases,
    'floats_at_8_and_0xc_equal_as_dword': float_pair_cases,
})

MUTANTS.update({
    'calls_slot_0x160_of_object_at_8_when_set': ['bb_mutant_does_nothing', 'bb_mutant_notifies_slot_0x158_of_object_at_8',
                                                 'bb_mutant_notifies_slot_0x168_of_object_at_8',
                                                 'bb_mutant_notifies_slot_0x160_with_holder_at_8'],
    'result_of_slot_0x28_of_object_at_0x18_or_zero': ['bb_mutant_returns_zero', 'bb_mutant_result_slot_0x20_at_0x18_or_zero',
                                                      'bb_mutant_result_slot_0x28_at_0x18_or_minus_one',
                                                      'bb_mutant_result_slot_0x28_at_0x18_low_dword'],
    'counts_dword_at_0xc_or_resets_it_to_8': ['bb_mutant_does_nothing', 'bb_mutant_counts_dword_at_0xc_ignoring_reset',
                                              'bb_mutant_counts_dword_at_0xc_or_resets_it_to_7',
                                              'bb_mutant_counts_dword_at_0xc_without_marking'],
    'true_when_object_at_0x28_has_byte_at_0x20_set': ['bb_mutant_returns_zero', 'bb_mutant_returns_true_only',
                                                      'bb_mutant_object_at_0x28_present', 'bb_mutant_low_bit_of_byte_at_0x20_of_object_at_0x28'],
    'true_when_pointer_at_0_set_and_word_at_0xc_nonzero': ['bb_mutant_returns_zero', 'bb_mutant_returns_true_only',
                                                           'bb_mutant_low_dword_at_0_set_and_word_at_0xc_nonzero',
                                                           'bb_mutant_pointer_at_0_set_and_byte_at_0xc_nonzero'],
    'address_at_dword_offset_0xc_of_object_at_0x10_or_null': ['bb_mutant_returns_zero', 'bb_mutant_object_at_0x10_plus_signed_offset',
                                                              'bb_mutant_object_at_0x10_without_offset',
                                                              'bb_mutant_object_at_0x10_plus_offset_at_8'],
    'dword_at_0x1c_of_object_at_8_or_minus_one': ['bb_mutant_returns_zero', 'bb_mutant_dword_at_0x20_of_object_at_8_or_minus_one',
                                                  'bb_mutant_dword_at_0x1c_of_object_at_8_or_zero'],
    'dword_at_4_of_object_at_8_or_minus_one': ['bb_mutant_returns_zero', 'bb_mutant_dword_at_8_of_object_at_8_or_minus_one',
                                               'bb_mutant_dword_at_4_of_object_at_8_or_zero'],
    'clears_qwords_at_0x10_and_8_returning_true': ['bb_mutant_returns_zero', 'bb_mutant_clears_qword_at_0x10_returning_true',
                                                   'bb_mutant_clears_three_qwords_returning_true'],
    'clears_qword_at_0_dword_at_8_and_byte_at_0xc': ['bb_mutant_does_nothing', 'bb_mutant_clears_qword_and_dword_keeping_byte_at_0xc',
                                                     'bb_mutant_clears_two_qwords_at_0_and_8'],
    'stores_qword_then_clears_qwords_at_0x10_and_8': ['bb_mutant_does_nothing', 'bb_mutant_stores_qword_clearing_only_qword_at_0x10',
                                                      'bb_mutant_stores_qword_clearing_three_qwords_after'],
    'copies_two_vectors_of_second_to_0x10_and_0x20': ['bb_mutant_does_nothing', 'bb_mutant_copies_vectors_one_at_a_time_to_0x10',
                                                      'bb_mutant_copies_first_vector_only_to_0x10',
                                                      'bb_mutant_copies_vectors_swapped_to_0x10'],
    'vector_of_floats_at_0x14_0x18_and_0x1c': ['bb_mutant_vector_of_floats_at_0x10', 'bb_mutant_vector_of_floats_at_0x14_with_w',
                                               'bb_mutant_vector_of_floats_at_0x14_x_z_y'],
    'result_of_own_slot_0x58_above_two': ['bb_mutant_returns_zero', 'bb_mutant_own_slot_0x58_at_least_two',
                                          'bb_mutant_own_slot_0x58_above_two_unsigned', 'bb_mutant_own_slot_0x50_above_two'],
    'floats_at_8_and_0xc_equal_as_dword': ['bb_mutant_returns_zero', 'bb_mutant_float_bits_at_8_and_0xc_equal',
                                           'bb_mutant_floats_at_8_and_0xc_differ', 'bb_mutant_floats_at_8_and_0x10_equal'],
})


# Batch 45: values written to a text sink, a release through the owner, a read chosen by a version, a list search,
# flags of a float or a count, a call through a pointer to member function.

VALUE_SINK_SEEDS = (19, 200)   # the value's first byte is below 0x80 for one and above for the other


def value_sink_case(address: str, case_id: str, seed: int, wide: bool, capacity: int) -> dict:
    """A record holding a text (a plain pointer at 0x18, or a wide string at 0x20 whose text is
    inline below capacity 8, else on the heap) and a pointer to a value (at 0x20, or 0x50) of
    distinct bytes; the sink's slot 0x90 (compared: sink, text, value) returns the result."""
    case = base_case(address, case_id, 'i64')
    record = bytearray.fromhex(probe_bytes(seed, 0x60))
    case['buffers'] = {'sink': {'size': PROBE_SIZE, 'bytes': probe_bytes(seed + 1)},
                       'heap': {'size': PROBE_SIZE, 'bytes': probe_bytes(seed + 2)},
                       'value': {'size': PROBE_SIZE, 'bytes': probe_bytes(seed)}}
    if wide:
        record[0x20:0x40] = wide_string_bytes(seed + 3, capacity)
        if capacity >= WIDE_HEAP_CAPACITY:
            case['memory'].append({'addr': 'buf:record+0x20', 'pointer': 'heap'})
        case['memory'].append({'addr': 'buf:record+0x50', 'pointer': 'value'})
    else:
        case['memory'] += [{'addr': 'buf:record+0x18', 'pointer': 'heap'}, {'addr': 'buf:record+0x20', 'pointer': 'value'}]
    case['buffers']['record'] = {'size': 0x60, 'bytes': record.hex()}
    stubbed_table(case, 'sink', 1, seed, {SINK_WRITE: 3})
    for i, reg in enumerate(ARGUMENT_REGISTERS[2:]):
        case['args'][reg] = hex((seed * 0x9e3779b97f4a7c15 + 0x0123456789abcdef * (i + 1)) & (2**64 - 1))
    case['args'].update({'rdi': 'buf:record', 'rsi': 'buf:sink', 'rax': hex(RAX_SEED)})
    return case


def value_sink_cases(wide: bool):
    def cases(address: str, value: int | None) -> list[dict]:
        if not wide:
            return [value_sink_case(address, f'text_{seed}', seed, False, 0) for seed in VALUE_SINK_SEEDS]
        return [value_sink_case(address, f'capacity_{capacity:x}_{seed}', seed, True, capacity)
                for seed in VALUE_SINK_SEEDS for capacity in WIDE_CAPACITIES]
    return cases


RELEASE_SLOT = 0x70


def release_case(address: str, case_id: str, seed: int, owner: bool, item: bool, rewrites: bool = False) -> dict:
    """A holder whose owner (at 8) and item (at 0x10) are each set or not; the owner's slot 0x70
    (compared: owner, item) returns its own value. REWRITES: the holder is its own owner and the
    release stores a new item, which the original then clears."""
    case = base_case(address, case_id, 'void')
    holder = bytearray.fromhex(probe_bytes(seed, 0x20))
    if not owner:
        holder[8:0x10] = bytes(8)
    if not item:
        holder[0x10:0x18] = bytes(8)
    case['buffers'] = {'holder': {'size': 0x20, 'bytes': holder.hex()},
                       'owner': {'size': PROBE_SIZE, 'bytes': probe_bytes(seed + 1)}}
    owner_name = 'holder' if rewrites else 'owner'
    if owner:
        case['memory'].append({'addr': 'buf:holder+0x8', 'pointer': owner_name})
    stubbed_table(case, owner_name, 0, seed, {RELEASE_SLOT: 2})
    if rewrites:
        del case['buffers']['owner']
        for stub in case['stubs']:
            if stub['address'] == record_stub(0, RELEASE_SLOT // 8):
                stub['writes'] = [{'arg': 0, 'offset': 0x10, 'bytes': probe_bytes(seed + 5, 8)}]
    case['args'] = {'rdi': 'buf:holder', 'rax': hex(RAX_SEED)}
    return case


def release_cases(address: str, value: int | None) -> list[dict]:
    return [release_case(address, 'both', 37, True, True), release_case(address, 'both_b', 151, True, True),
            release_case(address, 'no_owner', 37, False, True), release_case(address, 'no_item', 37, True, False),
            release_case(address, 'neither', 37, False, False),
            release_case(address, 'release_stores_item', 83, True, True, rewrites=True)]


VERSIONS = (0, 2, 3, 4, 0x7fffffff, 0x80000000, 0xffffffff)


def version_case(address: str, case_id: str, seed: int, version: int | None) -> dict:
    """A holder with a context (at 8) pointing at VERSION (from 0x88) and an object (at 0x10, none
    for None) whose old (0x70) and current (0xb8) records are distinct bytes."""
    case = base_case(address, case_id, 'i32')
    holder = bytearray.fromhex(probe_bytes(seed, 0x20))
    case['buffers'] = {'holder': {'size': 0x20, 'bytes': holder.hex()},
                       'context': {'size': 0x90, 'bytes': probe_bytes(seed + 1, 0x90)},
                       'version': {'size': 8, 'bytes': (version or 0).to_bytes(4, 'little').hex() + probe_bytes(seed + 2, 4)},
                       'object': {'size': 0xc0, 'bytes': probe_bytes(seed + 3, 0xc0)},
                       'old': {'size': PROBE_SIZE, 'bytes': probe_bytes(seed + 4)},
                       'current': {'size': PROBE_SIZE, 'bytes': probe_bytes(seed + 5)}}
    case['memory'] += [{'addr': 'buf:holder+0x8', 'pointer': 'context'}, {'addr': 'buf:context+0x88', 'pointer': 'version'},
                       {'addr': 'buf:object+0x70', 'pointer': 'old'}, {'addr': 'buf:object+0xb8', 'pointer': 'current'}]
    if version is None:
        case['memory'].append({'addr': 'buf:holder+0x10', 'bytes': '00' * 8})
    else:
        case['memory'].append({'addr': 'buf:holder+0x10', 'pointer': 'object'})
    case['args'] = {'rdi': 'buf:holder', 'rax': hex(RAX_SEED)}
    return case


def version_cases(address: str, value: int | None) -> list[dict]:
    return ([version_case(address, f'version_{v:x}', 41 + i, v) for i, v in enumerate(VERSIONS)]
            + [version_case(address, 'no_object', 97, None)])


PAIR_PROBES = (0x11223344, 0x55667788, 0x80000001, 0xffffffff)


def pair_list_case(address: str, case_id: str, pairs: list[tuple[int, int]], wanted: tuple[int, int]) -> dict:
    """A circular list (head at 0x10 of the holder) of nodes pointing at PAIRS, searched for WANTED
    (the second and third arguments, upper halves of the registers set)."""
    case = base_case(address, case_id, 'i8')
    case['buffers'] = {'holder': {'size': 0x20, 'bytes': probe_bytes(23, 0x20)},
                       'head': {'size': 0x18, 'bytes': probe_bytes(24, 0x18)}}
    names = ['head'] + [f'node_{i}' for i in range(len(pairs))]
    for i, (first, second) in enumerate(pairs):
        case['buffers'][f'node_{i}'] = {'size': 0x18, 'bytes': probe_bytes(30 + i, 0x18)}
        case['buffers'][f'pair_{i}'] = {'size': 0x10, 'bytes': (first.to_bytes(4, 'little') + second.to_bytes(4, 'little')).hex()
                                        + probe_bytes(40 + i, 8)}
        case['memory'].append({'addr': f'buf:node_{i}+0x10', 'pointer': f'pair_{i}'})
    for i, name in enumerate(names):
        following, previous = names[(i + 1) % len(names)], names[i - 1]
        case['memory'] += [{'addr': f'buf:{name}+0x0', 'pointer': following}, {'addr': f'buf:{name}+0x8', 'pointer': previous}]
    case['memory'].append({'addr': 'buf:holder+0x10', 'pointer': 'head'})
    case['args'] = {'rdi': 'buf:holder', 'rsi': hex(0xdead000000000000 | wanted[0]), 'rdx': hex(0xbeef000000000000 | wanted[1]),
                    'rax': hex(RAX_SEED)}
    return case


def pair_list_cases(address: str, value: int | None) -> list[dict]:
    a, b, c, d = PAIR_PROBES
    return [pair_list_case(address, 'empty', [], (a, b)),
            pair_list_case(address, 'first', [(a, b), (c, d)], (a, b)),
            pair_list_case(address, 'last', [(c, d), (b, a), (a, c), (a, b)], (a, b)),
            pair_list_case(address, 'first_only_matches', [(a, c), (d, b)], (a, b)),
            pair_list_case(address, 'second_only_matches', [(c, b), (b, a)], (a, b)),
            pair_list_case(address, 'swapped', [(b, a)], (a, b)),
            pair_list_case(address, 'top_bits', [(d, c), (c, d)], (c, d)),
            pair_list_case(address, 'none', [(a, a), (b, b), (c, c)], (a, b))]


FLAG_COUNTS = (1, 2, 0, -5, 0x7fffffff, -0x80000000, 3)
FLAG_FLOATS = (0.0, -0.0, float('nan'), 1.0, 1e-45, -2.5)
FLAG_INDEXES = (0, 3, 0xffffffff00000005)   # the last: a 32-bit index 5 with the upper half set


def float_flags_case(address: str, case_id: str, count: int, value: float, index: int | None) -> dict:
    """Values with COUNT at 0x18 and floats at 0x10, VALUE at INDEX (the first for None), the
    other floats distinct nonzero values."""
    import struct
    case = base_case(address, case_id, 'i32')
    slot = 0 if index is None else index & 0xffffffff
    floats = [float(i + 1) * 1.5 for i in range(8)]
    floats[slot] = value
    values = bytearray.fromhex(probe_bytes(53, 0x20))
    values[0x18:0x1c] = (count & 0xffffffff).to_bytes(4, 'little')
    case['buffers'] = {'values': {'size': 0x20, 'bytes': values.hex()},
                       'floats': {'size': 0x20, 'bytes': struct.pack('<8f', *floats).hex()}}
    case['memory'].append({'addr': 'buf:values+0x10', 'pointer': 'floats'})
    case['args'] = {'rdi': 'buf:values', 'rax': hex(RAX_SEED)}
    if index is not None:
        case['args']['rsi'] = hex(index)
    return case


def float_flags_cases(indexed: bool):
    def cases(address: str, value: int | None) -> list[dict]:
        indexes = FLAG_INDEXES if indexed else (None,)
        out = [float_flags_case(address, f'count_{count & 0xffffffff:x}', count, 0.0, indexes[0]) for count in FLAG_COUNTS]
        out += [float_flags_case(address, f'float_{i}_at_{(index or 0) & 0xffffffff:x}', 1, value, index)
                for i, value in enumerate(FLAG_FLOATS) for index in indexes]
        return out
    return cases


METHOD_BINDING_SIZE = 0x30


def method_binding_case(address: str, case_id: str, seed: int, virtual: bool, adjustment: int) -> dict:
    """A binding whose pointer to member (at 8, adjustment at 0x10) names slot DELEGATE_SLOT of
    the target's table (VIRTUAL) or a plain function, called on the object at 0x20 plus
    ADJUSTMENT (compared: the object; the method takes nothing else, and the original leaves rcx
    holding the function). Every other place an adjustment could lead holds a decoy table."""
    case = base_case(address, case_id, 'void')
    binding = bytearray.fromhex(probe_bytes(seed, METHOD_BINDING_SIZE))
    function = 8 * DELEGATE_SLOT + 1 if virtual else 0
    binding[8:0x18] = function.to_bytes(8, 'little') + (adjustment & (2**64 - 1)).to_bytes(8, 'little')
    case['buffers'] = {'binding': {'size': METHOD_BINDING_SIZE, 'bytes': binding.hex()},
                       'object': {'size': DELEGATE_OBJECT_SIZE, 'bytes': probe_bytes(seed + 2, DELEGATE_OBJECT_SIZE)},
                       'table': {'size': 8 * DELEGATE_SLOTS}, 'decoy': {'size': 8 * DELEGATE_SLOTS}}
    base = 0x10   # the object pointer sits 0x10 into its buffer so negative adjustments stay inside it
    case['memory'].append({'addr': 'buf:binding+0x20', 'pointer': f'object+0x{base:x}'})
    for offset in (-8, 0, 8, 0x10):   # the real table where the adjustment points, decoys around it
        table = 'table' if offset == adjustment else 'decoy'
        case['memory'].append({'addr': f'buf:object+0x{base + offset:x}', 'pointer': table})
    if not virtual:
        case['memory'].append({'addr': 'buf:binding+0x8', 'guest': f'0x{DELEGATE_FUNCTION:08x}'})
    stub = {'argc': 1}
    for slot in range(DELEGATE_SLOTS):
        case['memory'] += [{'addr': f'buf:table+0x{8 * slot:x}', 'guest': delegate_stub(slot)},
                           {'addr': f'buf:decoy+0x{8 * slot:x}', 'guest': delegate_stub(DELEGATE_SLOTS + slot)}]
        for at in (slot, DELEGATE_SLOTS + slot):
            case['stubs'].append(dict(stub, address=delegate_stub(at), ret=seed << 32 | at))
    case['stubs'].append(dict(stub, address=f'0x{DELEGATE_FUNCTION:08x}', ret=seed << 32 | 0xff))
    for i, reg in enumerate(ARGUMENT_REGISTERS[1:]):
        case['args'][reg] = hex((seed * 0x9e3779b97f4a7c15 + 0x0123456789abcdef * (i + 1)) & (2**64 - 1))
    case['args'].update({'rdi': 'buf:binding', 'rax': hex(RAX_SEED)})
    return case


def method_binding_cases(address: str, value: int | None) -> list[dict]:
    return [method_binding_case(address, f'{kind}_{adjustment & 0xff:x}', seed, kind == 'virtual', adjustment)
            for kind, seed in (('virtual', 13), ('direct', 47)) for adjustment in (0, 8, -8)]


CASES.update({
    'writes_dword_through_0x20_with_text_at_0x18_to_sink': value_sink_cases(False),
    'writes_qword_through_0x50_with_wide_string_at_0x20_to_sink': value_sink_cases(True),
    'writes_dword_through_0x50_with_wide_string_at_0x20_to_sink': value_sink_cases(True),
    'writes_byte_through_0x50_with_wide_string_at_0x20_to_sink': value_sink_cases(True),
    'releases_item_at_0x10_through_slot_0x70_of_owner_at_8': release_cases,
    'dword_of_record_chosen_by_version_or_zero': version_cases,
    'true_when_list_at_0x10_holds_dword_pair': pair_list_cases,
    'flags_of_indexed_float_at_0x10_or_count_at_0x18_with_0xc': float_flags_cases(True),
    'flags_of_indexed_float_at_0x10_or_count_at_0x18_with_4': float_flags_cases(True),
    'flags_of_first_float_at_0x10_or_count_at_0x18_with_0xc': float_flags_cases(False),
    'flags_of_first_float_at_0x10_or_count_at_0x18_with_4': float_flags_cases(False),
    'calls_method_at_8_on_object_at_0x20': method_binding_cases,
})

MUTANTS.update({
    'writes_dword_through_0x20_with_text_at_0x18_to_sink': ['bb_mutant_returns_zero', 'bb_mutant_writes_qword_through_0x20_with_text_at_0x18',
                                                            'bb_mutant_writes_signed_dword_through_0x20_with_text_at_0x18',
                                                            'bb_mutant_writes_dword_through_0x20_with_text_at_0x20'],
    'writes_qword_through_0x50_with_wide_string_at_0x20_to_sink': ['bb_mutant_returns_zero',
                                                                   'bb_mutant_writes_dword_through_0x50_with_wide_string_at_0x20',
                                                                   'bb_mutant_writes_qword_through_0x50_with_inline_text_at_0x20',
                                                                   'bb_mutant_writes_qword_through_0x50_with_heap_text_from_capacity_9'],
    'writes_dword_through_0x50_with_wide_string_at_0x20_to_sink': ['bb_mutant_returns_zero',
                                                                   'bb_mutant_writes_qword_through_0x50_with_wide_string_at_0x20',
                                                                   'bb_mutant_writes_signed_dword_through_0x50_with_wide_string_at_0x20',
                                                                   'bb_mutant_writes_dword_through_0x50_with_inline_text_at_0x20'],
    'writes_byte_through_0x50_with_wide_string_at_0x20_to_sink': ['bb_mutant_returns_zero',
                                                                  'bb_mutant_writes_dword_through_0x50_with_wide_string_at_0x20',
                                                                  'bb_mutant_writes_signed_byte_through_0x50_with_wide_string_at_0x20',
                                                                  'bb_mutant_writes_byte_through_0x50_with_inline_text_at_0x20'],
    'releases_item_at_0x10_through_slot_0x70_of_owner_at_8': ['bb_mutant_does_nothing', 'bb_mutant_releases_item_at_0x10_whenever_owner_set',
                                                              'bb_mutant_releases_item_at_0x10_keeping_it',
                                                              'bb_mutant_releases_item_at_0x10_clearing_it_first',
                                                              'bb_mutant_releases_item_at_0x10_through_slot_0x68'],
    'dword_of_record_chosen_by_version_or_zero': ['bb_mutant_returns_zero', 'bb_mutant_dword_of_record_chosen_by_signed_version',
                                                  'bb_mutant_dword_of_record_chosen_from_version_4',
                                                  'bb_mutant_dword_of_record_chosen_by_version_swapped'],
    'true_when_list_at_0x10_holds_dword_pair': ['bb_mutant_returns_zero', 'bb_mutant_list_at_0x10_holds_first_dword',
                                                'bb_mutant_first_node_of_list_at_0x10_holds_pair',
                                                'bb_mutant_list_at_0x10_holds_qword_arguments'],
    'flags_of_indexed_float_at_0x10_or_count_at_0x18_with_0xc': ['bb_mutant_indexed_float_flags_0xc_unsigned_count',
                                                                 'bb_mutant_indexed_float_flags_0xc_from_count_3',
                                                                 'bb_mutant_indexed_float_flags_0xc_nan_as_zero',
                                                                 'bb_mutant_indexed_float_flags_0xc_first_float',
                                                                 'bb_mutant_indexed_float_flags_with_4'],
    'flags_of_indexed_float_at_0x10_or_count_at_0x18_with_4': ['bb_mutant_indexed_float_flags_4_unsigned_count',
                                                               'bb_mutant_indexed_float_flags_4_float_bits',
                                                               'bb_mutant_indexed_float_flags_4_first_float',
                                                               'bb_mutant_indexed_float_flags_with_0xc'],
    'flags_of_first_float_at_0x10_or_count_at_0x18_with_0xc': ['bb_mutant_first_float_flags_0xc_unsigned_count',
                                                               'bb_mutant_first_float_flags_0xc_nan_as_zero',
                                                               'bb_mutant_first_float_flags_0xc_second_float',
                                                               'bb_mutant_first_float_flags_with_4'],
    'flags_of_first_float_at_0x10_or_count_at_0x18_with_4': ['bb_mutant_first_float_flags_4_from_count_3',
                                                             'bb_mutant_first_float_flags_4_float_bits',
                                                             'bb_mutant_first_float_flags_with_0xc'],
    'calls_method_at_8_on_object_at_0x20': ['bb_mutant_calls_method_reading_table_before_adjusting',
                                            'bb_mutant_calls_method_on_unadjusted_object',
                                            'bb_mutant_calls_method_with_negated_adjustment'],
})


# Batch 46: a compare, record fills, guarded reads through held objects, entries of arrays by index or key,
# a fill loop, float flags.

import struct as _struct


def _floats(*values: float) -> str:
    return _struct.pack(f'<{len(values)}f', *values).hex()


def _dwords(*values: int) -> str:
    return b''.join((v & 0xffffffff).to_bytes(4, 'little') for v in values).hex()


def _qwords(*values: int) -> str:
    return b''.join((v & (2**64 - 1)).to_bytes(8, 'little') for v in values).hex()


def _object_case(address: str, case_id: str, returns: str, size: int, seed: int, fields: dict[int, str]) -> dict:
    """An object of SIZE distinct bytes with FIELDS (offset: hex bytes) written over them, in rdi."""
    case = base_case(address, case_id, returns)
    pattern = bytearray.fromhex(probe_bytes(seed % 200 + 1, min(size, 255)) * (size // 255 + 1))[:size]
    for offset, data in fields.items():
        raw = bytes.fromhex(data)
        pattern[offset:offset + len(raw)] = raw
    case['buffers'] = {'object': {'size': size, 'bytes': pattern.hex()}}
    case['args'] = {'rdi': 'buf:object', 'rax': hex(RAX_SEED)}
    return case


LIMITS = (0, 5, -1, -0x80000000, 0x7fffffff)
LIMIT_VALUES = (5, 4, 6, 0xffffffff00000005, 0x00000001_00000004, 0xffffffff, 0x80000000, 0x7fffffff, 0)


def signed_limit_cases(address: str, value: int | None) -> list[dict]:
    """Each limit against values whose low halves are just below, at and above it, with the upper
    halves of the register set or clear."""
    cases = []
    for i, limit in enumerate(LIMITS):
        for j, candidate in enumerate(LIMIT_VALUES + ((limit & 0xffffffff) | 0xdead_0000_0000_0000,)):
            case = _object_case(address, f'limit_{i}_{j}', 'i8', 0x20, 7 + i, {0xc: _dwords(limit)})
            case['args']['rsi'] = hex(candidate)
            cases.append(case)
    return cases


def minimum_record_cases(address: str, value: int | None) -> list[dict]:
    return [_object_case(address, f'probe_{seed}', 'void', 0x28, seed, {}) for seed in (11, 97)]


def four_qwords_cases(address: str, value: int | None) -> list[dict]:
    cases = []
    for i, (stored, count) in enumerate(((0x1122334455667788, 0xdeadbeef_00000003), (0xffffffffffffffff, 0xffffffff),
                                         (0, 0x80000000))):
        case = _object_case(address, f'store_{i}', 'void', 0x28, 17 + i, {})
        case['args'].update({'rsi': hex(stored), 'rdx': hex(count)})
        cases.append(case)
    return cases


AMOUNTS = (1.0, 0.0, -0.0, -1.0, float('nan'), 1e-45, -1e-45)


def float_target_case(address: str, case_id: str, amount: float, overlap: bool = False) -> dict:
    """A target of distinct bytes, the value 2.5 in xmm0 and a source with AMOUNT at 8; OVERLAP: the
    source is the target plus 0xc, so its amount is the value the member stores first."""
    case = _object_case(address, case_id, 'void', 0x30, 29, {})
    case['buffers']['source'] = {'size': 0x10, 'bytes': probe_bytes(31, 8) + _floats(amount) + probe_bytes(32, 4)}
    case['args'].update({'rsi': 'buf:object+0xc' if overlap else 'buf:source',
                         'xmm0': _floats(2.5, 7.0, 9.0, 11.0)})
    return case


def float_target_cases(address: str, value: int | None) -> list[dict]:
    return ([float_target_case(address, f'amount_{i}', amount) for i, amount in enumerate(AMOUNTS)]
            + [float_target_case(address, 'source_inside_target', 0.0, overlap=True)])


def two_sources_case(address: str, case_id: str, first: bool, second: bool) -> dict:
    case = _object_case(address, case_id, 'i64', 0x20, 41, {8: _qwords(0, 0)})
    case['buffers'].update({'first': {'size': 0x140, 'bytes': (probe_bytes(43) * 6)[:0x280]},
                            'second': {'size': 0x110, 'bytes': (probe_bytes(47) * 5)[:0x220]}})
    if first:
        case['memory'].append({'addr': 'buf:object+0x8', 'pointer': 'first'})
    if second:
        case['memory'].append({'addr': 'buf:object+0x10', 'pointer': 'second'})
    return case


def two_sources_cases(address: str, value: int | None) -> list[dict]:
    return [two_sources_case(address, 'both', True, True), two_sources_case(address, 'first_only', True, False),
            two_sources_case(address, 'second_only', False, True), two_sources_case(address, 'neither', False, False)]


MODE_SOURCES = ((2, 0x81, 0x0200), (3, 0x02, 0xfdff), (0x82, 0x7f, 0xffff), (2, 0x00, 0x0100), (0, 0xff, 0x0000))


def mode_summary_case(address: str, case_id: str, mode: int, kind: int, flags: int, overlap: bool = False) -> dict:
    """A source with MODE at 0x13d, KIND at 0x13e and FLAGS at 0x158, summarised into an 8-byte
    summary of distinct bytes; OVERLAP: the summary is the source plus 0x13d, so storing the kind
    overwrites the mode the member reads next."""
    case = _object_case(address, case_id, 'void', 0x160, 53, {0x13d: f'{mode:02x}{kind:02x}', 0x158: _dwords(flags)[:4]})
    case['buffers']['summary'] = {'size': 0x8, 'bytes': probe_bytes(59, 8)}
    case['args'] = {'rdi': 'buf:object+0x13d' if overlap else 'buf:summary', 'rsi': 'buf:object', 'rax': hex(RAX_SEED)}
    return case


def mode_summary_cases(address: str, value: int | None) -> list[dict]:
    return ([mode_summary_case(address, f'source_{i}', *source) for i, source in enumerate(MODE_SOURCES)]
            + [mode_summary_case(address, 'summary_inside_source', 0x05, 0x02, 0x0200, overlap=True)])


INDEXES = (0, 2, 3, 4, -1, -0x80000000, 0x7fffffff)


def indexed_array_case(address: str, case_id: str, count_at: int, array_at: int, entry_size: int, count: int,
                       index: int, returns: str) -> dict:
    """An array of four ENTRY_SIZE-byte entries of distinct bytes (the pointer at ARRAY_AT) with COUNT
    at COUNT_AT, and INDEX (upper half of the register set)."""
    case = _object_case(address, case_id, returns, 0xa0, 61, {count_at: _dwords(count)})
    case['buffers']['entries'] = {'size': 4 * entry_size, 'bytes': (probe_bytes(67, 251) * 6)[:8 * entry_size]}
    case['memory'].append({'addr': f'buf:object+0x{array_at:x}', 'pointer': 'entries'})
    case['args']['rsi'] = hex(0xabcd_0000_0000_0000 | (index & 0xffffffff))
    return case


def counted_array_cases(count_at: int, array_at: int, entry_size: int, returns: str):
    def cases(address: str, value: int | None) -> list[dict]:
        return [indexed_array_case(address, f'count_{count & 0xffffffff:x}_index_{index & 0xffffffff:x}', count_at, array_at,
                                   entry_size, count, index, returns)
                for count in (3, 0, -1) for index in INDEXES if index < 3 or count == 3]
    return cases


def fill_entries_cases(address: str, value: int | None) -> list[dict]:
    cases = []
    for count in (0, 1, 3):
        case = base_case(address, f'count_{count}', 'void')
        case['buffers'] = {'entries': {'size': 0x30, 'bytes': probe_bytes(71, 0x30)}}
        case['args'] = {'rdi': '0x1234', 'rsi': 'buf:entries', 'rdx': hex(0xffffffff_00000000 | count), 'rax': hex(RAX_SEED)}
        cases.append(case)
    return cases


FLOAT_VALUE_PAIRS = ((1.5, 1.5), (0.0, 0.0), (0.0, -0.0), (-0.0, -0.0), (1.5, 2.5), (float('nan'), float('nan')),
               (float('nan'), 1.0), (0.0, 1e-45), (-3.0, -3.0))


def float_pair_flag_cases(address: str, value: int | None) -> list[dict]:
    return [_object_case(address, f'pair_{i}', 'i32', 0x18, 73, {8: _floats(first, second)})
            for i, (first, second) in enumerate(FLOAT_VALUE_PAIRS)]


def counted_object_case(address: str, case_id: str, count: int, with_count: bool, overlap: bool = False) -> dict:
    """COUNT at 0xa8; the first output a qword of distinct bytes (OVERLAP: the object at 0xa4, which
    clearing it zeroes the count); the count output another (or null)."""
    case = _object_case(address, case_id, 'i8', 0xb0, 79, {0xa8: _dwords(count)})
    case['buffers'].update({'first': {'size': 8, 'bytes': probe_bytes(83, 8)}, 'count': {'size': 8, 'bytes': probe_bytes(89, 8)}})
    case['args'].update({'rsi': 'buf:object+0xa4' if overlap else 'buf:first', 'rdx': 'buf:count' if with_count else '0x0'})
    return case


def counted_object_cases(address: str, value: int | None) -> list[dict]:
    return ([counted_object_case(address, f'count_{count & 0xffffffff:x}', count, True) for count in (5, 1, 0, -1, -0x80000000, 0x7fffffff)]
            + [counted_object_case(address, 'no_count_output', 5, False),
               counted_object_case(address, 'first_output_over_count', 5, True, overlap=True)])


KEYS = (0x11223344, 0x55667788, 0x11223344, -1)


def keyed_range_case(address: str, case_id: str, keys: tuple[int, ...], key: int) -> dict:
    """Entries from 0x38 to 0x40 (0x18 bytes each, distinct bytes) whose first dwords are KEYS; KEY
    in the second argument (upper half set)."""
    case = _object_case(address, case_id, 'i64', 0x48, 97, {})
    data = bytearray.fromhex(probe_bytes(101, 0x18 * 4 + 4))
    for i, k in enumerate(keys):
        data[0x18 * i:0x18 * i + 4] = (k & 0xffffffff).to_bytes(4, 'little')
    case['buffers']['entries'] = {'size': len(data), 'bytes': data.hex()}
    case['memory'] += [{'addr': 'buf:object+0x38', 'pointer': 'entries'},
                       {'addr': 'buf:object+0x40', 'pointer': f'entries+0x{0x18 * len(keys):x}'}]
    case['args']['rsi'] = hex(0x7777_0000_0000_0000 | (key & 0xffffffff))
    return case


def keyed_range_cases(address: str, value: int | None) -> list[dict]:
    a, b, _, d = KEYS
    return [keyed_range_case(address, 'first', KEYS, a), keyed_range_case(address, 'second', KEYS, b),
            keyed_range_case(address, 'last', KEYS, d), keyed_range_case(address, 'absent', KEYS, 0x01020304),
            keyed_range_case(address, 'empty', (), a), keyed_range_case(address, 'low_half_only', (0x1234_5678,), 0x0000_5678)]


def keyed_pointers_case(address: str, case_id: str, keys: tuple[int, ...], key: int) -> dict:
    """Pointers from 0x18 to 0x20 to objects whose qword at 8 is each of KEYS; KEY in the second argument."""
    case = _object_case(address, case_id, 'i64', 0x28, 103, {})
    case['buffers']['pointers'] = {'size': 8 * len(keys) + 8, 'bytes': probe_bytes(107, 8 * len(keys) + 8)}
    for i, k in enumerate(keys):
        case['buffers'][f'keyed_{i}'] = {'size': 0x10, 'bytes': probe_bytes(109 + i, 8) + _qwords(k)}
        case['memory'].append({'addr': f'buf:pointers+0x{8 * i:x}', 'pointer': f'keyed_{i}'})
    case['memory'] += [{'addr': 'buf:object+0x18', 'pointer': 'pointers'},
                       {'addr': 'buf:object+0x20', 'pointer': f'pointers+0x{8 * len(keys):x}'}]
    case['args']['rsi'] = hex(key)
    return case


def keyed_pointers_cases(address: str, value: int | None) -> list[dict]:
    keys = (0x1111_2222_3333_4444, 0x5555_6666_7777_8888, 0x1111_2222_3333_4444, 0x9999_0000_3333_4444)
    return [keyed_pointers_case(address, 'first', keys, keys[0]), keyed_pointers_case(address, 'second', keys, keys[1]),
            keyed_pointers_case(address, 'last', keys, keys[3]), keyed_pointers_case(address, 'absent', keys, 0x42),
            keyed_pointers_case(address, 'empty', (), keys[0])]


def keyed_array_case(address: str, case_id: str, entry_size: int, keys: tuple[int, ...], count: int, key: int) -> dict:
    """An array (second argument) of entries of ENTRY_SIZE bytes whose first dwords are KEYS; COUNT
    entries searched for KEY (the fourth argument, upper half set)."""
    case = base_case(address, case_id, 'i64')
    data = bytearray.fromhex((probe_bytes(113, 251) * 4)[:2 * entry_size * (len(keys) + 1)])
    for i, k in enumerate(keys):
        data[entry_size * i:entry_size * i + 4] = (k & 0xffffffff).to_bytes(4, 'little')
    case['buffers'] = {'records': {'size': len(data), 'bytes': data.hex()}}
    case['args'] = {'rdi': '0x5678', 'rsi': 'buf:records', 'rdx': hex(count), 'rcx': hex(0x4444_0000_0000_0000 | (key & 0xffffffff)),
                    'rax': hex(RAX_SEED)}
    return case


def keyed_array_cases(entry_size: int):
    def cases(address: str, value: int | None) -> list[dict]:
        keys = (0x0a0b0c0d, -2, 0x0a0b0c0d, 0x7f000001)
        return [keyed_array_case(address, 'first', entry_size, keys, 4, keys[0]),
                keyed_array_case(address, 'second', entry_size, keys, 4, keys[1]),
                keyed_array_case(address, 'last', entry_size, keys, 4, keys[3]),
                keyed_array_case(address, 'beyond_count', entry_size, keys, 3, keys[3]),
                keyed_array_case(address, 'absent', entry_size, keys, 4, 0x0a0b0c0e),
                keyed_array_case(address, 'low_byte_only', entry_size, keys, 4, 0x7f00000d),
                keyed_array_case(address, 'none', entry_size, keys, 0, keys[0]),
                keyed_array_case(address, 'count_above_32_bits', entry_size, keys, 0x1_0000_0000, keys[3])]
    return cases


def slotted_block_case(address: str, case_id: str, index: int, slot: int) -> dict:
    """An owner (the pointer at 8) whose entries (0x20, pointing one entry into a buffer of three)
    hold SLOT at 0x68 of entry INDEX and whose blocks pointer (0xe0) points into a probe buffer."""
    case = _object_case(address, case_id, 'i64', 0x10, 127, {})
    entries = bytearray.fromhex((probe_bytes(131, 251) * 3)[:2 * 3 * 0x90])
    at = 0x90 * (index + 1) + 0x68
    entries[at:at + 4] = (slot & 0xffffffff).to_bytes(4, 'little')
    case['buffers'].update({'owner': {'size': 0xe8, 'bytes': (probe_bytes(137) * 4)[:0x1d0]},
                            'entries': {'size': 3 * 0x90, 'bytes': entries.hex()},
                            'blocks': {'size': 0x400}})
    case['memory'] += [{'addr': 'buf:object+0x8', 'pointer': 'owner'}, {'addr': 'buf:owner+0x20', 'pointer': 'entries+0x90'},
                       {'addr': 'buf:owner+0xe0', 'pointer': 'blocks+0x200'}]
    case['args']['rsi'] = hex(0xfeed_0000_0000_0000 | (index & 0xffffffff))
    return case


def slotted_block_cases(address: str, value: int | None) -> list[dict]:
    return [slotted_block_case(address, f'index_{index & 0xff:x}_slot_{slot & 0xff:x}', index, slot)
            for index in (0, 1, -1) for slot in (0, 3, -2)]


CASES.update({
    'low_dword_of_second_at_most_dword_at_0xc': signed_limit_cases,
    'clears_record_with_minimums_at_0xc_and_0x18': minimum_record_cases,
    'clears_four_qwords_then_stores_second_twice_and_third': four_qwords_cases,
    'stores_float_at_0x14_and_source_float_at_0x20_resetting_unless_positive': float_target_cases,
    'qword_at_0x130_of_object_at_8_else_0x108_of_object_at_0x10': two_sources_cases,
    'stores_byte_0x13e_and_tests_of_byte_0x13d_and_bit_9_of_word_0x158': mode_summary_cases,
    'qword_at_0xc8_of_entry_in_0xd8_byte_array_at_0x28_or_zero': counted_array_cases(0x20, 0x28, 0xd8, 'i64'),
    'address_of_entry_in_0x140_byte_array_at_0x90_or_null': counted_array_cases(0x98, 0x90, 0x140, 'i64'),
    'fills_12_byte_entries_with_minus_one_and_two_zeros': fill_entries_cases,
    'flags_of_floats_at_8_and_0xc_or_0xc_when_unequal': float_pair_flag_cases,
    'count_at_0xa8_positive_clearing_first_and_giving_count': counted_object_cases,
    'entry_with_dword_key_in_0x18_byte_entries_at_0x38_or_null': keyed_range_cases,
    'entry_with_qword_at_8_matching_in_pointers_at_0x18_or_null': keyed_pointers_cases,
    'entry_with_dword_key_in_8_byte_array_or_null': keyed_array_cases(0x8),
    'entry_with_dword_key_in_0x18_byte_array_or_null': keyed_array_cases(0x18),
    'entry_with_dword_key_in_0x78_byte_array_or_null': keyed_array_cases(0x78),
    'block_at_slot_0x68_of_entry_in_object_at_8': slotted_block_cases,
})


def _keyed_array_mutants(size: str) -> list[str]:
    return [f'bb_mutant_entry_with_dword_key_in_{size}_byte_array_from_second',
            f'bb_mutant_entry_with_byte_key_in_{size}_byte_array',
            f'bb_mutant_entry_with_dword_key_in_{size}_byte_array_past_count',
            f'bb_mutant_entry_with_dword_key_in_{size}_byte_array_with_32_bit_count']


MUTANTS.update({
    'low_dword_of_second_at_most_dword_at_0xc': ['bb_mutant_returns_zero', 'bb_mutant_qword_second_at_most_dword_at_0xc',
                                                 'bb_mutant_low_dword_of_second_at_most_dword_at_0xc_unsigned',
                                                 'bb_mutant_low_dword_of_second_below_dword_at_0xc'],
    'clears_record_with_minimums_at_0xc_and_0x18': ['bb_mutant_does_nothing', 'bb_mutant_clears_record_with_maximums_at_0xc_and_0x18',
                                                    'bb_mutant_clears_record_with_minimums_keeping_0x10',
                                                    'bb_mutant_clears_record_with_minimum_dword_only'],
    'clears_four_qwords_then_stores_second_twice_and_third': ['bb_mutant_does_nothing', 'bb_mutant_stores_second_twice_and_whole_third',
                                                              'bb_mutant_clears_three_qwords_then_stores_second_twice_and_third',
                                                              'bb_mutant_clears_four_qwords_then_stores_second_once_and_third'],
    'stores_float_at_0x14_and_source_float_at_0x20_resetting_unless_positive': [
        'bb_mutant_does_nothing', 'bb_mutant_stores_float_resetting_when_negative', 'bb_mutant_stores_float_resetting_unless_above_zero',
        'bb_mutant_stores_float_reading_amount_first', 'bb_mutant_stores_float_resetting_start_only'],
    'qword_at_0x130_of_object_at_8_else_0x108_of_object_at_0x10': [
        'bb_mutant_returns_zero', 'bb_mutant_qword_at_0x108_of_object_at_0x10_else_0x130_of_object_at_8',
        'bb_mutant_qword_at_0x128_of_object_at_8_else_0x108_of_object_at_0x10', 'bb_mutant_qword_at_0x130_of_object_at_8_or_zero'],
    'stores_byte_0x13e_and_tests_of_byte_0x13d_and_bit_9_of_word_0x158': [
        'bb_mutant_does_nothing', 'bb_mutant_summary_with_signed_kind', 'bb_mutant_summary_with_any_mode',
        'bb_mutant_summary_with_flag_bit_8', 'bb_mutant_summary_reading_source_first'],
    'qword_at_0xc8_of_entry_in_0xd8_byte_array_at_0x28_or_zero': [
        'bb_mutant_returns_zero', 'bb_mutant_qword_at_0xc8_of_entry_up_to_count_at_0x20',
        'bb_mutant_qword_at_0xc0_of_entry_in_0xd8_byte_array_at_0x28', 'bb_mutant_qword_at_0xc8_of_entry_in_0xd0_byte_array_at_0x28'],
    'address_of_entry_in_0x140_byte_array_at_0x90_or_null': [
        'bb_mutant_returns_zero', 'bb_mutant_address_of_entry_up_to_count_at_0x98',
        'bb_mutant_address_of_entry_in_0x100_byte_array_at_0x90', 'bb_mutant_address_of_entry_in_0x140_byte_array_without_sign_check'],
    'fills_12_byte_entries_with_minus_one_and_two_zeros': ['bb_mutant_does_nothing', 'bb_mutant_fills_12_byte_entries_with_zero_identifiers',
                                                           'bb_mutant_fills_12_byte_entries_keeping_first',
                                                           'bb_mutant_fills_one_more_12_byte_entry'],
    'flags_of_floats_at_8_and_0xc_or_0xc_when_unequal': ['bb_mutant_returns_zero', 'bb_mutant_flags_of_float_bits_at_8_and_0xc',
                                                         'bb_mutant_flags_of_floats_at_8_and_0xc_or_4_when_unequal',
                                                         'bb_mutant_flags_of_float_bits_at_8_nonzero'],
    'count_at_0xa8_positive_clearing_first_and_giving_count': [
        'bb_mutant_returns_zero', 'bb_mutant_count_at_0xa8_nonnegative_giving_count',
        'bb_mutant_count_at_0xa8_positive_clearing_half_of_first', 'bb_mutant_count_at_0xa8_positive_giving_count_read_first'],
    'entry_with_dword_key_in_0x18_byte_entries_at_0x38_or_null': ['bb_mutant_returns_zero', 'bb_mutant_last_entry_with_dword_key_at_0x38',
                                                                  'bb_mutant_entry_with_word_key_at_0x38',
                                                                  'bb_mutant_entry_after_dword_key_at_0x38'],
    'entry_with_qword_at_8_matching_in_pointers_at_0x18_or_null': [
        'bb_mutant_returns_zero', 'bb_mutant_last_object_with_qword_at_8_in_pointers_at_0x18',
        'bb_mutant_object_with_low_dword_at_8_in_pointers_at_0x18', 'bb_mutant_pointer_slot_with_qword_at_8_in_pointers_at_0x18'],
    'entry_with_dword_key_in_8_byte_array_or_null': ['bb_mutant_returns_zero'] + _keyed_array_mutants('0x8'),
    'entry_with_dword_key_in_0x18_byte_array_or_null': ['bb_mutant_returns_zero'] + _keyed_array_mutants('0x18'),
    'entry_with_dword_key_in_0x78_byte_array_or_null': ['bb_mutant_returns_zero'] + _keyed_array_mutants('0x78'),
    'block_at_slot_0x68_of_entry_in_object_at_8': ['bb_mutant_returns_zero', 'bb_mutant_block_at_unsigned_slot_0x68',
                                                   'bb_mutant_block_at_slot_0x6c', 'bb_mutant_block_of_0x40_bytes_at_slot_0x68'],
})


# Batch 47: calls through virtual tables (guarded, chained, with results stored or compared), readers that
# advance a position, a bit-field pack, a bound member function, a byte search.

def slot_window(case: dict, name: str, table: int, low: int, high: int, scripts: dict[int, dict] | None = None,
                attach: str | None = None) -> None:
    """Buffer NAME_table: a virtual table whose slots from LOW to HIGH (byte offsets) hold stubs (the
    ones below are zero). SCRIPTS gives a slot's stub fields (argc, ret, writes); the others compare one
    argument and return their own value. ATTACH ('buffer+0xN') is where the table pointer goes."""
    def fields(k: int, offset: int) -> dict:
        return {'argc': 1, 'ret': 0x7700_0000_0000 | table << 16 | offset, **(scripts or {}).get(offset, {})}
    stub_slots(case, name, table, high, range(low, high, 8), fields, attach)


def _object_buffer(case: dict, name: str, size: int, seed: int, fields: dict[int, bytes] | None = None) -> None:
    data = bytearray.fromhex(object_bytes(seed, size))
    for at, value in (fields or {}).items():
        data[at:at + len(value)] = value
    case['buffers'][name] = {'size': size, 'bytes': data.hex()}


def _slot_case(address: str, case_id: str, returns: str, size: int, seed: int, fields: dict[int, bytes] | None = None) -> dict:
    """An object (the first argument) of SIZE probe bytes with FIELDS; the other arguments are distinct."""
    case = base_case(address, case_id, returns)
    _object_buffer(case, 'object', size, seed, fields)
    for i, reg in enumerate(ARGUMENT_REGISTERS[1:]):
        case['args'][reg] = hex((seed * 0x9e3779b97f4a7c15 + 0x0123456789abcdef * (i + 1)) & WORD_MASK)
    case['args'].update({'rdi': 'buf:object', 'rax': hex(RAX_SEED)})
    return case


def notified_holder_case(address: str, case_id: str, held: bool, notify_clears: bool, notify_sets_last: bool = False) -> dict:
    """The object's slot 0x10 is called first (when NOTIFY_CLEARS it forgets the held object; when
    NOTIFY_SETS_LAST it stores a last value), then slot 0x20 of the held object at 0x10 when there is
    one; the qword at 0x20 ends cleared."""
    case = _slot_case(address, case_id, 'void', 0x30, 141)
    writes = [{'arg': 0, 'offset': 0x10, 'bytes': '00' * 8}] if notify_clears else []
    writes += [{'arg': 0, 'offset': 0x20, 'bytes': '11' * 8}] if notify_sets_last else []
    slot_window(case, 'object', 1, 0, 0x30, {0x10: {'writes': writes}}, attach='object+0x0')
    if held:
        _object_buffer(case, 'held', 0x10, 143)
        case['memory'].append({'addr': 'buf:object+0x10', 'pointer': 'held'})
        slot_window(case, 'held', 2, 0, 0x30, attach='held+0x0')
    else:
        case['memory'].append({'addr': 'buf:object+0x10', 'bytes': '00' * 8})
    return case


def notified_holder_cases(address: str, value: int | None) -> list[dict]:
    return [notified_holder_case(address, 'held', True, False), notified_holder_case(address, 'none', False, False),
            notified_holder_case(address, 'notify_forgets_held', True, True),
            notified_holder_case(address, 'notify_sets_last', True, False, True)]


PACKED_ARGUMENTS = ((0, 0, 0, 0), (7, 7, 7, 7), (0xfffffff9, 0x12345678, 0x80000006, 0xfffffffd), (1, 2, 3, 4),
                    (0x10, 0x28, 0x1c0, 0xe00))


def packed_fields_cases(address: str, value: int | None) -> list[dict]:
    cases = []
    for i, values in enumerate(PACKED_ARGUMENTS):
        for bits in (0x12345678, 0xffffffff, 0):
            case = _slot_case(address, f'fields_{i}_bits_{bits:x}', 'void', 0x18, 149 + i, {0xc: bits.to_bytes(4, 'little')})
            for reg, field in zip(ARGUMENT_REGISTERS[1:], values):
                case['args'][reg] = hex(0xabcd_0000_0000_0000 | field)
            cases.append(case)
    return cases


def busy_case(address: str, case_id: str, part_at: int, busy_at: int, busy: int, sets_busy: bool) -> dict:
    """The object (its part at PART_AT, 0 for the object itself) and its busy byte at BUSY_AT; slot
    0xa8 of the part sets the busy byte again when SETS_BUSY."""
    case = _slot_case(address, case_id, 'void', busy_at + 8, 151, {busy_at: bytes([busy])})
    writes = [{'arg': 0, 'offset': busy_at - part_at, 'bytes': '01'}] if sets_busy else []
    slot_window(case, 'object', 3, 0x90, 0xc0, {0xa8: {'writes': writes}}, attach=f'object+0x{part_at:x}')
    if part_at:
        slot_window(case, 'decoy', 4, 0x90, 0xc0, attach='object+0x0')
    return case


def busy_cases(part_at: int, busy_at: int):
    def cases(address: str, value: int | None) -> list[dict]:
        return [busy_case(address, f'busy_{busy}_{"sets" if sets else "keeps"}', part_at, busy_at, busy, sets)
                for busy in (0, 1, 0x80) for sets in (False, True)]
    return cases


MEASURED_VALUES = (0x7fff, -1, -0x8000, 0, 0x1234)


def measured_case(address: str, case_id: str, value: int | None) -> dict:
    """Slot 0x168 of the source gives a holder whose object at 8 (VALUE at 0x118; None: no object); the
    neighbouring slots give a holder without one."""
    case = _slot_case(address, case_id, 'f32', 0x10, 157)
    _object_buffer(case, 'holder', 0x10, 159, {8: bytes(8)})
    _object_buffer(case, 'decoy_holder', 0x10, 163, {8: bytes(8)})   # what the neighbouring slots give: no object
    slot_window(case, 'object', 5, 0x150, 0x180, {at: {'ret': 'buf:holder' if at == 0x168 else 'buf:decoy_holder'}
                                                  for at in range(0x150, 0x180, 8)}, attach='object+0x0')
    if value is not None:
        _object_buffer(case, 'measured', 0x120, 161, {0x118: (value & 0xffff).to_bytes(2, 'little')})
        case['memory'].append({'addr': 'buf:holder+0x8', 'pointer': 'measured'})
    return case


def measured_cases(address: str, value: int | None) -> list[dict]:
    return [measured_case(address, f'value_{i}', v) for i, v in enumerate(MEASURED_VALUES)] + [measured_case(address, 'none', None)]


READER_POSITIONS = (0, 0x10, 0xfffffffe)


def reader_case(address: str, case_id: str, slot: int, ret: int, position: int, failed: int,
                call_writes: list[dict] | None = None) -> dict:
    """A reader whose source (at 0x10) gives RET through SLOT (and makes CALL_WRITES); the position at
    0x18 and the failed byte at 0x58; the value goes to an 8-byte output (the second argument)."""
    case = _slot_case(address, case_id, 'i8', 0x60, 163, {0x18: position.to_bytes(4, 'little'), 0x58: bytes([failed])})
    _object_buffer(case, 'source', 0x10, 167)
    _object_buffer(case, 'value', 8, 169)
    case['memory'].append({'addr': 'buf:object+0x10', 'pointer': 'source'})
    slot_window(case, 'source', 6, 0x40, 0x98, {slot: {'ret': hex(ret), 'writes': call_writes or []}}, attach='source+0x0')
    case['args']['rsi'] = 'buf:value'
    return case


def reader_cases(slot: int, values: tuple[int, ...]):
    def cases(address: str, value: int | None) -> list[dict]:
        moves = [{'addr': 'buf:object+0x18', 'bytes': '40000000'}]
        sets_failed = [{'addr': 'buf:object+0x58', 'bytes': '01'}]
        return ([reader_case(address, f'value_{i}_at_{position:x}_failed_{failed}', slot, v, position, failed)
                 for i, v in enumerate(values) for position in READER_POSITIONS for failed in (0, 1)]
                + [reader_case(address, 'call_moves_position', slot, values[1], 0x10, 0, moves),
                   reader_case(address, 'call_sets_failed', slot, values[1], 0x10, 0, sets_failed)])
    return cases


FLOAT_READS = (0x3fc00000, 0xbf800000, 0x7fc00001, 0x80000000)
DOUBLE_READS = (0x400c000000000000, 0xbff0000000000000, 0x7ff8000000000001, 0x8000000000000000)
BYTE_READS = (0, 1, 0x80, 0x100, 0xffff_ff00)   # only the low byte counts


def counting_case(address: str, case_id: str, count: int, expected: int) -> dict:
    case = _slot_case(address, case_id, 'i8', 0xb0, 171)
    slot_window(case, 'object', 7, 0, 0x40, {0x20: {'ret': hex(count & WORD_MASK)}}, attach='object+0x0')
    case['args']['rdx'] = hex(expected & WORD_MASK)
    return case


def counting_cases(address: str, value: int | None) -> list[dict]:
    pairs = ((5, 5), (5, 6), (-3, 0), (-3, -3), (0, 0), (-0x80000000, 0), (0x7fffffff, 0x7fffffff),
             (5, 0xdead_0000_0000_0005), (0x1_0000_0007, 7))
    return [counting_case(address, f'count_{count & 0xffffffff:x}_expected_{expected & WORD_MASK:x}', count, expected)
            for count, expected in pairs]


def started_case(address: str, case_id: str, started: int, set_up_clears: bool = False) -> dict:
    """The started byte at 0xf0; the set-up call (slot 0x28) clears it again when SET_UP_CLEARS."""
    case = _slot_case(address, case_id, 'void', 0xf8, 173, {0xf0: bytes([started])})
    writes = [{'arg': 0, 'offset': 0xf0, 'bytes': '00'}] if set_up_clears else []
    slot_window(case, 'object', 8, 0x10, 0x50, {0x28: {'argc': 2, 'writes': writes}}, attach='object+0x0')
    case['args']['rsi'] = hex(0xfeed_0000_0000_0000)
    return case


def started_cases(address: str, value: int | None) -> list[dict]:
    return [started_case(address, f'started_{s}', s) for s in (0, 1, 0x80)] + [started_case(address, 'set_up_clears', 0, True)]


def switched_case(address: str, case_id: str, active: int) -> dict:
    """The object at 8 (active byte at 0xf20) with its part's table at 0xd30 and a decoy table at 0."""
    case = _slot_case(address, case_id, 'void', 0x10, 179)
    _object_buffer(case, 'switched', 0xf28, 181, {0xf20: bytes([active])})
    case['memory'].append({'addr': 'buf:object+0x8', 'pointer': 'switched'})
    slot_window(case, 'part', 9, 0, 0x20, {8: {'argc': 2}}, attach='switched+0xd30')
    slot_window(case, 'decoy', 10, 0, 0x20, attach='switched+0x0')
    case['args']['rsi'] = hex(0x1234_5678_9abc_def1)
    return case


def switched_cases(address: str, value: int | None) -> list[dict]:
    return [switched_case(address, f'active_{a}', a) for a in (0, 1, 0x40)]


def stepped_case(address: str, case_id: str, replaces: bool) -> dict:
    """Slot 0x20 of the object at 8 is called first; when REPLACES it puts a second object in its place,
    whose slot 0x18 must be the next call."""
    case = _slot_case(address, case_id, 'void', 0x10, 191)
    _object_buffer(case, 'first', 0x10, 193)
    case['memory'].append({'addr': 'buf:object+0x8', 'pointer': 'first'})
    writes = [{'addr': 'buf:object+0x8', 'pointer': 'second'}] if replaces else []
    slot_window(case, 'first', 11, 0, 0x30, {0x20: {'writes': writes}}, attach='first+0x0')
    _object_buffer(case, 'second', 0x10, 197)
    slot_window(case, 'second', 12, 0, 0x30, attach='second+0x0')
    return case


def stepped_cases(address: str, value: int | None) -> list[dict]:
    return [stepped_case(address, 'same_object', False), stepped_case(address, 'replaced_object', True)]


def resulting_case(address: str, case_id: str, writes_result: bool, result: int) -> dict:
    """Slot 0x30 (compared: object and value) stores RESULT in the byte at 0x1a when WRITES_RESULT."""
    case = _slot_case(address, case_id, 'i64', 0x20, 199)
    writes = [{'arg': 0, 'offset': 0x1a, 'bytes': f'{result:02x}'}] if writes_result else []
    slot_window(case, 'object', 13, 0x10, 0x50, {0x30: {'argc': 2, 'ret': '0x1122334455667788', 'writes': writes}},
                attach='object+0x0')
    _object_buffer(case, 'result', 8, 201)
    case['args']['rdx'] = 'buf:result'
    return case


def resulting_cases(address: str, value: int | None) -> list[dict]:
    return [resulting_case(address, 'call_sets_result', True, 0x77), resulting_case(address, 'call_sets_zero', True, 0),
            resulting_case(address, 'call_leaves_result', False, 0)]


BOOL_BINDING_SIZE = 0x30
BOOL_BINDING_FUNCTION_AT = 0x18     # the pointer to member: function, then this-adjustment
BOOL_BINDING_ADJUSTMENT_AT = 0x20
POINTER_SIZE = 8


def bool_binding_case(address: str, case_id: str, seed: int, virtual: bool, adjustment: int, value: int) -> dict:
    """A binding whose object is at 0x10 and pointer to member at 0x18 (adjustment at 0x20), naming slot
    DELEGATE_SLOT of the target's table (VIRTUAL) or a plain function; called on the object plus
    ADJUSTMENT with VALUE's low byte as a bool (compared: object and bool). Decoy tables sit where a
    wrong adjustment would lead."""
    case = base_case(address, case_id, 'void')
    binding = bytearray.fromhex(probe_bytes(seed, BOOL_BINDING_SIZE))
    function = 8 * DELEGATE_SLOT + 1 if virtual else 0
    binding[BOOL_BINDING_FUNCTION_AT:BOOL_BINDING_ADJUSTMENT_AT] = function.to_bytes(POINTER_SIZE, 'little')
    binding[BOOL_BINDING_ADJUSTMENT_AT:BOOL_BINDING_ADJUSTMENT_AT + POINTER_SIZE] = \
        (adjustment & WORD_MASK).to_bytes(POINTER_SIZE, 'little')
    case['buffers'] = {'binding': {'size': BOOL_BINDING_SIZE, 'bytes': binding.hex()},
                       'object': {'size': DELEGATE_OBJECT_SIZE, 'bytes': probe_bytes(seed + 2, DELEGATE_OBJECT_SIZE)},
                       'table': {'size': 8 * DELEGATE_SLOTS}, 'decoy': {'size': 8 * DELEGATE_SLOTS}}
    base = 0x10   # the object pointer sits 0x10 into its buffer so negative adjustments stay inside it
    case['memory'].append({'addr': 'buf:binding+0x10', 'pointer': f'object+0x{base:x}'})
    for offset in (-8, 0, 8, 0x10):
        case['memory'].append({'addr': f'buf:object+0x{base + offset:x}', 'pointer': 'table' if offset == adjustment else 'decoy'})
    if not virtual:
        case['memory'].append({'addr': 'buf:binding+0x18', 'guest': f'0x{DELEGATE_FUNCTION:08x}'})
    stub = {'argc': 2}
    for slot in range(DELEGATE_SLOTS):
        case['memory'] += [{'addr': f'buf:table+0x{8 * slot:x}', 'guest': delegate_stub(slot)},
                           {'addr': f'buf:decoy+0x{8 * slot:x}', 'guest': delegate_stub(DELEGATE_SLOTS + slot)}]
        for at in (slot, DELEGATE_SLOTS + slot):
            case['stubs'].append(dict(stub, address=delegate_stub(at), ret=seed << 32 | at))
    case['stubs'].append(dict(stub, address=f'0x{DELEGATE_FUNCTION:08x}', ret=seed << 32 | 0xff))
    case['args'].update({'rdi': 'buf:binding', 'rsi': hex(value), 'rax': hex(RAX_SEED)})
    return case


def bool_binding_cases(address: str, value: int | None) -> list[dict]:
    return [bool_binding_case(address, f'{kind}_{adjustment & 0xff:x}_{flag & 0xff:x}', seed, kind == 'virtual', adjustment,
                              0xabcd_ef12_3456_7800 | flag)
            for kind, seed in (('virtual', 17), ('direct', 53)) for adjustment in (0, 8, -8) for flag in (0, 1)]


STREAM_RESULTS = (0, 1, 0x10, 0x11, -1, 0x1_0000_0001, 0x1_0000_0010)


def stream_case(address: str, case_id: str, pointer: bool, result: int) -> dict:
    """Slot 0x18 of the stream (the second argument; compared: stream, buffer, size) gives RESULT.
    POINTER: the buffer is the pointer at 0x10, else the target's own byte at 0x10."""
    case = _slot_case(address, case_id, 'i8', 0x20, 211)
    if pointer:
        _object_buffer(case, 'buffer', 0x20, 213)
        case['memory'].append({'addr': 'buf:object+0x10', 'pointer': 'buffer'})
    _object_buffer(case, 'stream', 0x10, 217)
    slot_window(case, 'stream', 14, 0, 0x40, {0x18: {'argc': 3, 'ret': hex(result & WORD_MASK)}}, attach='stream+0x0')
    case['args']['rsi'] = 'buf:stream'
    return case


def stream_cases(pointer: bool):
    def cases(address: str, value: int | None) -> list[dict]:
        return [stream_case(address, f'result_{r & WORD_MASK:x}', pointer, r) for r in STREAM_RESULTS]
    return cases


SIZED_RESULTS = (0, 1, 5, -4, -1, 0x7ffffffc, 0x1_0000_0000, 0xffff_ffff_0000_0003)


def sized_case(address: str, case_id: str, result: int | None) -> dict:
    case = _slot_case(address, case_id, 'i32', 0x30, 223)
    if result is None:
        case['memory'].append({'addr': 'buf:object+0x28', 'bytes': '00' * 8})
        return case
    _object_buffer(case, 'sized', 0x10, 227)
    case['memory'].append({'addr': 'buf:object+0x28', 'pointer': 'sized'})
    slot_window(case, 'sized', 15, 0x30, 0x60, {0x48: {'ret': hex(result & WORD_MASK)}}, attach='sized+0x0')
    return case


def sized_cases(address: str, value: int | None) -> list[dict]:
    return [sized_case(address, f'size_{r & WORD_MASK:x}', r) for r in SIZED_RESULTS] + [sized_case(address, 'none', None)]


SEARCH_TEXT = b'abcabXc\x00ab\x80Zq'


TEXT_AT = 8   # the text starts this far into its buffer, so a negative start stays inside it


def text_case(address: str, case_id: str, length: int, start: int, wanted: int) -> dict:
    """The text at 8 (SEARCH_TEXT in a probe buffer, LENGTH at 0x14) searched from START for WANTED's low byte."""
    case = _slot_case(address, case_id, 'i32', 0x18, 229, {0x14: (length & 0xffffffff).to_bytes(4, 'little')})
    data = bytearray.fromhex(probe_bytes(233, 0x28))
    data[TEXT_AT:TEXT_AT + len(SEARCH_TEXT)] = SEARCH_TEXT
    case['buffers']['text'] = {'size': 0x28, 'bytes': data.hex()}
    case['memory'].append({'addr': 'buf:object+0x8', 'pointer': f'text+0x{TEXT_AT:x}'})
    case['args'].update({'rsi': hex(0x7766_5544_3322_1100 | wanted), 'rdx': hex(0xfeed_0000_0000_0000 | (start & 0xffffffff))})
    return case


def text_cases(address: str, value: int | None) -> list[dict]:
    n = len(SEARCH_TEXT)
    searches = (('first', n, 0, ord('a')), ('later', n, 0, ord('X')), ('from_start', n, 1, ord('a')),
                ('past_zero', n, 0, ord('Z')), ('high_byte', n, 0, 0x80), ('absent', n, 0, ord('y')),
                ('beyond_length', 5, 0, ord('X')), ('at_length', n, n, ord('a')), ('zero_byte', n, 0, 0),
                ('start_at_match', n, 6, ord('c')), ('negative_start', n, -3, 0xc9), ('negative_start_absent', n, -3, ord('y')))
    return [text_case(address, case_id, length, start, wanted) for case_id, length, start, wanted in searches]


CASES.update({
    'calls_slot_0x10_then_slot_0x20_of_object_at_0x10_and_clears_0x20': notified_holder_cases,
    'packs_four_3_bit_fields_into_low_12_bits_of_dword_at_0xc': packed_fields_cases,
    'calls_slot_0xa8_unless_byte_at_0x408_then_clears_it': busy_cases(0, 0x408),
    'calls_slot_0xa8_of_part_at_0x50_unless_byte_at_0x458_then_clears_it': busy_cases(0x50, 0x458),
    'float_of_word_at_0x118_of_object_at_8_of_slot_0x168_result_or_zero': measured_cases,
    'reads_float_through_slot_0x78_of_source_at_0x10_advancing_0x18_by_4': reader_cases(0x78, FLOAT_READS),
    'reads_double_through_slot_0x80_of_source_at_0x10_advancing_0x18_by_8': reader_cases(0x80, DOUBLE_READS),
    'stores_slot_0x20_result_at_least_zero_at_0xa8_and_tests_third': counting_cases,
    'sets_byte_0xf0_then_calls_slot_0x28_with_42_and_slot_0x38': started_cases,
    'reads_bool_through_slot_0x58_of_source_at_0x10_advancing_0x18_by_1': reader_cases(0x58, BYTE_READS),
    'calls_slot_8_of_part_at_0xd30_with_1_when_byte_0xf20_set': switched_cases,
    'calls_slot_8_of_part_at_0xd30_with_0_when_byte_0xf20_set': switched_cases,
    'calls_slots_0x20_and_0x18_of_object_at_8': stepped_cases,
    'clears_byte_0x1a_calls_slot_0x30_and_copies_the_byte': resulting_cases,
    'calls_method_at_0x18_on_object_at_0x10_with_bool': bool_binding_cases,
    'true_when_slot_0x18_of_second_reads_1_byte_into_0x10': stream_cases(False),
    'true_when_slot_0x18_of_second_reads_0x10_bytes_into_buffer_at_0x10': stream_cases(True),
    'slot_0x48_of_object_at_0x28_plus_4_unless_zero_or_8_without_object': sized_cases,
    'index_of_byte_from_start_in_text_at_8_or_minus_one': text_cases,
})

MUTANTS.update({
    'calls_slot_0x10_then_slot_0x20_of_object_at_0x10_and_clears_0x20': [
        'bb_mutant_releases_held_read_before_notifying', 'bb_mutant_notifies_and_releases_keeping_last',
        'bb_mutant_notifies_and_releases_through_slot_0x18', 'bb_mutant_clears_last_then_notifies_and_releases'],
    'packs_four_3_bit_fields_into_low_12_bits_of_dword_at_0xc': [
        'bb_mutant_packs_four_fields_clearing_other_bits', 'bb_mutant_packs_four_4_bit_fields',
        'bb_mutant_packs_four_fields_second_and_third_swapped'],
    'calls_slot_0xa8_unless_byte_at_0x408_then_clears_it': [
        'bb_mutant_calls_slot_0xa8_whatever_byte_at_0x408', 'bb_mutant_calls_slot_0xa8_unless_busy_keeping_it',
        'bb_mutant_clears_byte_at_0x408_then_calls_slot_0xa8', 'bb_mutant_calls_slot_0xa0_unless_byte_at_0x408'],
    'calls_slot_0xa8_of_part_at_0x50_unless_byte_at_0x458_then_clears_it': [
        'bb_mutant_calls_slot_0xa8_of_object_unless_byte_at_0x458', 'bb_mutant_calls_part_slot_0xa8_unless_busy_keeping_it',
        'bb_mutant_calls_part_slot_0xa8_whatever_byte_at_0x458'],
    'float_of_word_at_0x118_of_object_at_8_of_slot_0x168_result_or_zero': [
        'bb_mutant_float_of_unsigned_word_at_0x118', 'bb_mutant_float_of_word_at_0x11a', 'bb_mutant_float_of_dword_at_0x118',
        'bb_mutant_float_of_word_at_0x118_through_slot_0x160'],
    'reads_float_through_slot_0x78_of_source_at_0x10_advancing_0x18_by_4': [
        'bb_mutant_reads_float_keeping_failed', 'bb_mutant_reads_float_advancing_by_8', 'bb_mutant_reads_float_as_false',
        'bb_mutant_reads_float_through_slot_0x80', 'bb_mutant_reads_float_with_position_read_first',
        'bb_mutant_reads_float_clearing_failed_after'],
    'reads_double_through_slot_0x80_of_source_at_0x10_advancing_0x18_by_8': [
        'bb_mutant_reads_double_keeping_failed', 'bb_mutant_reads_double_advancing_by_4', 'bb_mutant_reads_double_as_float',
        'bb_mutant_reads_double_with_position_read_first', 'bb_mutant_reads_double_clearing_failed_after'],
    'stores_slot_0x20_result_at_least_zero_at_0xa8_and_tests_third': [
        'bb_mutant_stores_count_testing_whole_third', 'bb_mutant_stores_count_unclamped',
        'bb_mutant_stores_unclamped_count_testing_clamped'],
    'sets_byte_0xf0_then_calls_slot_0x28_with_42_and_slot_0x38': [
        'bb_mutant_runs_then_sets_up_with_42', 'bb_mutant_sets_up_with_41_and_runs', 'bb_mutant_sets_up_and_runs_unstarted',
        'bb_mutant_sets_up_and_runs_then_marks_started'],
    'reads_bool_through_slot_0x58_of_source_at_0x10_advancing_0x18_by_1': [
        'bb_mutant_reads_bool_testing_whole_result', 'bb_mutant_reads_bool_clearing_failed', 'bb_mutant_reads_bool_advancing_by_4',
        'bb_mutant_reads_bool_with_position_read_first'],
    'calls_slot_8_of_part_at_0xd30_with_1_when_byte_0xf20_set': [
        'bb_mutant_switches_part_at_0xd30_with_0', 'bb_mutant_switches_object_with_1',
        'bb_mutant_switches_part_at_0xd30_with_1_whatever_active'],
    'calls_slot_8_of_part_at_0xd30_with_0_when_byte_0xf20_set': [
        'bb_mutant_switches_part_at_0xd30_with_1', 'bb_mutant_switches_object_with_0',
        'bb_mutant_switches_part_at_0xd30_with_0_whatever_active'],
    'calls_slots_0x20_and_0x18_of_object_at_8': [
        'bb_mutant_calls_slots_of_object_read_once', 'bb_mutant_calls_slots_0x18_and_0x20', 'bb_mutant_calls_slot_0x20_twice'],
    'clears_byte_0x1a_calls_slot_0x30_and_copies_the_byte': [
        'bb_mutant_calls_slot_0x30_without_clearing', 'bb_mutant_copies_byte_0x1a_before_the_call',
        'bb_mutant_calls_slot_0x30_giving_the_byte'],
    'calls_method_at_0x18_on_object_at_0x10_with_bool': [
        'bb_mutant_calls_bool_method_on_unadjusted_object', 'bb_mutant_calls_bool_method_with_whole_second',
        'bb_mutant_calls_bool_method_with_negated_adjustment'],
    'true_when_slot_0x18_of_second_reads_1_byte_into_0x10': [
        'bb_mutant_reads_1_byte_comparing_whole_result', 'bb_mutant_reads_2_bytes_into_0x10', 'bb_mutant_reads_1_byte_into_0x18'],
    'true_when_slot_0x18_of_second_reads_0x10_bytes_into_buffer_at_0x10': [
        'bb_mutant_reads_0x10_bytes_comparing_whole_result', 'bb_mutant_reads_0x10_bytes_into_0x10_itself',
        'bb_mutant_reads_0x10_bytes_true_when_any'],
    'slot_0x48_of_object_at_0x28_plus_4_unless_zero_or_8_without_object': [
        'bb_mutant_size_plus_4_even_when_zero', 'bb_mutant_size_plus_4_or_zero_without_object', 'bb_mutant_size_plus_8_unless_zero'],
    'index_of_byte_from_start_in_text_at_8_or_minus_one': [
        'bb_mutant_index_of_byte_stopping_at_zero', 'bb_mutant_index_of_byte_counted_from_start',
        'bb_mutant_index_of_byte_from_zero', 'bb_mutant_index_of_byte_comparing_whole_second',
        'bb_mutant_index_of_byte_from_negative_start_as_zero'],
})


# Batch 48: reads through chains of held records, small counters and cursors, guarded slot calls (some forwarding
# their arguments), entries of arrays by index, power-of-two sizes.

def _fields_case(address: str, case_id: str, returns: str, size: int, seed: int, fields: dict[int, bytes] | None = None,
                 args: dict[str, int | str] | None = None) -> dict:
    """_slot_case with ARGS (register: value) on top."""
    case = _slot_case(address, case_id, returns, size, seed, fields)
    case['args'].update({reg: hex(v) if isinstance(v, int) else v for reg, v in (args or {}).items()})
    return case


def _link(case: dict, at: str, name: str, size: int, seed: int, fields: dict[int, bytes] | None = None) -> None:
    """A buffer NAME of probe bytes (with FIELDS) whose address is stored at AT ('buffer+0xN')."""
    _object_buffer(case, name, size, seed, fields)
    case['memory'].append({'addr': f'buf:{at}', 'pointer': name})


def _null_at(case: dict, at: str) -> None:
    case['memory'].append({'addr': f'buf:{at}', 'bytes': '00' * 8})


def owner_records_case(address: str, case_id: str, object_present: bool, index: int = 0) -> dict:
    """An owner whose records (at 0x3b0) hold an indexed record (at 0x28) and a holder (at 0x40) of an
    object with a table of stubs; decoys sit at the records' 0x30 and 0x38."""
    case = _fields_case(address, case_id, 'i32', 0x3b8, 241, args={'rsi': 0xffff_ffff_0000_0000 | index})
    _link(case, 'object+0x3b0', 'records', 0x48, 243)
    _link(case, 'records+0x28', 'indexed', 0x60, 247)
    _link(case, 'records+0x30', 'decoy_indexed', 0x60, 251)
    _link(case, 'records+0x40', 'holder', 0x10, 253)
    _link(case, 'records+0x38', 'decoy_holder', 0x10, 7)
    _null_at(case, 'decoy_holder+0x8')
    if object_present:
        _link(case, 'holder+0x8', 'notified', 0x10, 11)
        slot_window(case, 'notified', 16, 0x150, 0x178, attach='notified+0x0')
    else:
        _null_at(case, 'holder+0x8')
    return case


def owner_records_cases(address: str, value: int | None) -> list[dict]:
    return ([owner_records_case(address, f'index_{i}', True, i) for i in (0, 3, 7)]
            + [owner_records_case(address, 'no_object', False)])


def counted_byte_case(address: str, case_id: str, count: int | None) -> dict:
    case = _fields_case(address, case_id, 'i32', 0x10, 13)
    if count is None:
        _null_at(case, 'object+0x8')
    else:
        _link(case, 'object+0x8', 'counted', 0x8, 17, {5: bytes([count])})
    return case


def counted_byte_cases(address: str, value: int | None) -> list[dict]:
    return [counted_byte_case(address, f'count_{c}', c) for c in (0, 1, 2, 0x7f, 0x80, 0xff)] + [counted_byte_case(address, 'none', None)]


def value_view_case(address: str, case_id: str, index: int) -> dict:
    """A view whose table pointer (at 0) points at a slot (0x80 probe bytes) holding the table; the
    signed index at 8 (the dword after it set too)."""
    case = _fields_case(address, case_id, 'i32', 0x10, 19, {8: bytes.fromhex(dword(index)), 0xc: bytes.fromhex(dword(0xdeadbeef))})
    _link(case, 'object+0x0', 'slot', 0x80, 23)
    _link(case, 'slot+0x0', 'table', 0x80, 29)
    return case


def value_view_cases(address: str, value: int | None) -> list[dict]:
    return [value_view_case(address, f'index_{i & 0xffffffff:x}', i) for i in (0, 1, 5, -1, -0x80000000)]


def remembering_case(address: str, case_id: str, call_changes: bool) -> dict:
    """Slot 0x150 (compared: object and 4) is called after the copy; when CALL_CHANGES it changes the current value."""
    case = _fields_case(address, case_id, 'void', 0x180, 31)
    writes = [{'arg': 0, 'offset': 0x174, 'bytes': '78563412'}] if call_changes else []
    slot_window(case, 'object', 17, 0x138, 0x168, {0x150: {'argc': 2, 'writes': writes}}, attach='object+0x0')
    return case


def remembering_cases(address: str, value: int | None) -> list[dict]:
    return [remembering_case(address, 'plain', False), remembering_case(address, 'call_changes_current', True)]


def word_cursor_case(address: str, case_id: str, at: int, end: int) -> dict:
    """A cursor at AT and an end at END (byte offsets into a buffer of distinct words, some with the top bit set)."""
    case = _fields_case(address, case_id, 'i32', 0x18, 37)
    words = bytearray.fromhex(probe_bytes(41, 0x20))
    words[0x8:0xa] = b'\x01\x80'
    case['buffers']['words'] = {'size': 0x20, 'bytes': words.hex()}
    case['memory'] += [{'addr': 'buf:object+0x0', 'pointer': f'words+0x{at:x}'},
                       {'addr': 'buf:object+0x10', 'pointer': f'words+0x{end:x}'}]
    return case


def word_cursor_cases(address: str, value: int | None) -> list[dict]:
    return [word_cursor_case(address, 'first', 0, 0x10), word_cursor_case(address, 'high_word', 8, 0x10),
            word_cursor_case(address, 'last', 0xe, 0x10), word_cursor_case(address, 'at_end', 0x10, 0x10),
            word_cursor_case(address, 'past_end', 0x12, 0x10), word_cursor_case(address, 'odd_end', 0xe, 0xf)]


def word_point_case(address: str, case_id: str, x: int, y: int, overlap: bool) -> dict:
    """The source's words at 0x10 and 0x12 (X, Y); the point is its own buffer, or (OVERLAP) the source's 0x10."""
    case = _fields_case(address, case_id, 'i64', 0x10, 43)
    _object_buffer(case, 'source', 0x20, 47, {0x10: (x & 0xffff).to_bytes(2, 'little') + (y & 0xffff).to_bytes(2, 'little')})
    case['args'].update({'rdx': 'buf:source', 'rdi': 'buf:source+0x10' if overlap else 'buf:object'})
    return case


def word_point_cases(address: str, value: int | None) -> list[dict]:
    return [word_point_case(address, 'plain', 3, -7, False), word_point_case(address, 'extremes', -0x8000, 0x7fff, False),
            word_point_case(address, 'point_over_source', 0x1234, -2, True)]


POWER_VALUES = (0, 1, 3, 4, 5, 8, 9, 0x40, 0x41, 100, -5, -0x80000000, 0x1000, 0x4000_0000)


def power_cases(twice: bool):
    """0x40000000 doubled wraps to a negative size wanted (the loop stops at once); taken once it ends the loop at
    0x40000000, where a wrong compare would loop for ever, so only the doubling families get it."""
    def cases(address: str, value: int | None) -> list[dict]:
        return [_fields_case(address, f'value_{v & 0xffffffff:x}', 'i32', 0x10, 53, args={'rdi': 0xabcd_0000_0000_0000 | (v & 0xffffffff)})
                for v in POWER_VALUES if twice or v < 0x4000_0000]
    return cases


def tick_counter_cases(address: str, value: int | None) -> list[dict]:
    return [_fields_case(address, f'ticks_{t & 0xffffffff:x}', 'void', 0x18, 59, {4: bytes.fromhex(dword(t))})
            for t in (0, 6, 7, 8, -1, 0x7fffffff, -0x80000000)]


def tested_holder_case(address: str, case_id: str, result: int | None) -> dict:
    case = _fields_case(address, case_id, 'i8', 0x98, 61)
    if result is None:
        _null_at(case, 'object+0x90')
    else:
        _link(case, 'object+0x90', 'tested', 0x10, 67)
        slot_window(case, 'tested', 18, 0x30, 0x58, {0x40: {'ret': hex(result)}}, attach='tested+0x0')
    return case


def tested_holder_cases(address: str, value: int | None) -> list[dict]:
    return [tested_holder_case(address, f'result_{r:x}', r) for r in (0, 1, 0x100, 0x101)] + [tested_holder_case(address, 'none', None)]


def marked_record_cases(address: str, value: int | None) -> list[dict]:
    present = _fields_case(address, 'record', 'i32', 0x8, 71)
    _link(present, 'object+0x0', 'record', 0x18, 73)
    absent = _fields_case(address, 'none', 'i32', 0x8, 79)
    _null_at(absent, 'object+0x0')
    return [present, absent]


TAGGED_FLOATS = (1.9, -1.9, 0.5, 1e10, float('nan'), -2147483648.0)


def tagged_value_cases(address: str, value: int | None) -> list[dict]:
    cases = [_fields_case(address, f'float_{i}', 'i32', 0x18, 83, {8: bytes.fromhex(_floats(f)), 0x10: bytes.fromhex(dword(1))})
             for i, f in enumerate(TAGGED_FLOATS)]
    cases += [_fields_case(address, f'int_kind_{k & 0xffffffff:x}', 'i32', 0x18, 89, {8: bytes.fromhex(dword(0x3fc00001)), 0x10: bytes.fromhex(dword(k))})
              for k in (0, 2, 3, -1)]
    return cases


ALIGNMENTS = (1, 8, 0x10, 0x1000)


def aligned_buffer_cases(address: str, value: int | None) -> list[dict]:
    return [_fields_case(address, f'cursor_{cursor:x}_align_{a:x}', 'i64', 0x18, 97,
                         {8: bytes.fromhex(qword(0x7000_0000_2000)), 0x10: bytes.fromhex(qword(cursor))}, {'rsi': a})
            for cursor in (0x7000_0000_1000, 0x7000_0000_1001, 0x7000_0000_1fff) for a in ALIGNMENTS]


def ring_cases(address: str, value: int | None) -> list[dict]:
    out = []
    for limit, offset, size in ((0x100, 0x10, 0x20), (0x100, 0xe0, 0x20), (0x100, 0xe1, 0x20), (0x100, 0x100, 0),
                                (0x100, 0xffff_fff0, 0x20), (0x100, 0x7fff_fff0, 0x20), (0, 0, 0)):
        out.append(_fields_case(address, f'offset_{offset:x}_size_{size:x}_limit_{limit:x}', 'void', 0x10, 101,
                                {8: bytes.fromhex(dword(limit)), 0xc: bytes.fromhex(dword(offset))}, {'rsi': 'buf:object', 'rdx': 0x7777_0000_0000_0000 | size}))
    out.append(_fields_case(address, 'no_data', 'void', 0x10, 103, {8: bytes.fromhex(dword(0x100)), 0xc: bytes.fromhex(dword(0x10))}, {'rsi': 0, 'rdx': 0x20}))
    return out


def buffered_string_cases(address: str, value: int | None) -> list[dict]:
    with_text = _fields_case(address, 'with_text', 'void', 0x18, 107)
    _link(with_text, 'object+0x8', 'buffer', 0x10, 109)
    _link(with_text, 'object+0x10', 'text', 0x10, 113)
    no_text = _fields_case(address, 'no_text', 'void', 0x18, 127)
    _link(no_text, 'object+0x8', 'buffer', 0x10, 131)
    _null_at(no_text, 'object+0x10')
    return [with_text, no_text]


def entry_offset_case(address: str, case_id: str, offset: int, index: int) -> dict:
    """The table's base (at 0) points 0x100 into a probe buffer; the record's offset at 0x54; INDEX in the third argument."""
    case = _fields_case(address, case_id, 'i64', 0x8, 137, args={'rdx': 0x5555_0000_0000_0000 | (index & 0xffffffff)})
    case['buffers']['entries'] = {'size': 0x200}
    case['memory'].append({'addr': 'buf:object+0x0', 'pointer': 'entries+0x100'})
    _object_buffer(case, 'record', 0x58, 139, {0x54: bytes.fromhex(dword(offset))})
    case['args']['rsi'] = 'buf:record'
    return case


def entry_offset_cases(address: str, value: int | None) -> list[dict]:
    return [entry_offset_case(address, f'offset_{o & 0xffffffff:x}_index_{i & 0xffffffff:x}', o, i)
            for o in (0, 0x18, -0x40) for i in (0, 3, -1, -2)]


def float_at_8_cases(address: str, value: int | None) -> list[dict]:
    return [_fields_case(address, f'value_{i}', 'i32', 0x10, 149, {8: bytes.fromhex(_floats(f))})
            for i, f in enumerate((0.0, -0.0, 1.0, -1e-45, float('nan'), float('inf')))]


def part_call_cases(address: str, value: int | None) -> list[dict]:
    case = _fields_case(address, 'part', 'void', 0xd0, 151, args={'rsi': 0x1234_5678_9abc_def0})
    slot_window(case, 'part', 19, 0x10, 0x40, {0x28: {'argc': 2}}, attach='object+0xc8')
    slot_window(case, 'decoy', 20, 0x10, 0x40, attach='object+0x0')
    return [case]


def flagged_pair_cases(address: str, value: int | None) -> list[dict]:
    out = []
    for flag in (0, 1, 0x80):
        case = _fields_case(address, f'flag_{flag:x}', 'i64', 0x68, 157)
        _link(case, 'object+0x18', 'flag', 0x8, 163, {0: bytes([flag])})
        out.append(case)
    return out


def counted_part_case(address: str, case_id: str, references: int) -> dict:
    case = _fields_case(address, case_id, 'void', 0x18, 167, {0x10: bytes.fromhex(dword(references))})
    slot_window(case, 'part', 21, 0x0, 0x30, attach='object+0x8')
    slot_window(case, 'decoy', 22, 0x0, 0x30, attach='object+0x0')
    return case


def counted_part_cases(address: str, value: int | None) -> list[dict]:
    return [counted_part_case(address, f'references_{r & 0xffffffff:x}', r) for r in (1, 2, 0, -1, -0x80000000)]


def moded_cases(address: str, value: int | None) -> list[dict]:
    return [_fields_case(address, f'mode_{m & 0xffffffff:x}', 'void', 0x108, 173, {0xd0: bytes.fromhex(dword(m)), 0xff: b'\x00\x00'})
            for m in (0, 1, 2, 3, 4, -1)]


def referenced_case(address: str, case_id: str, references: int) -> dict:
    case = _fields_case(address, case_id, 'void', 0x8, 179)
    _object_buffer(case, 'referenced', 0x10, 181, {8: bytes.fromhex(dword(references))})
    slot_window(case, 'referenced', 23, 0x0, 0x18, attach='referenced+0x0')
    case['args']['rsi'] = 'buf:referenced'
    return case


def referenced_cases(address: str, value: int | None) -> list[dict]:
    return [referenced_case(address, f'references_{r & 0xffffffff:x}', r) for r in (2, 1, 0, -5, -0x80000000, 0x7fffffff)]


def value_copy_cases(address: str, value: int | None) -> list[dict]:
    case = _fields_case(address, 'copy', 'void', 0xc0, 191)
    _link(case, 'object+0x50', 'source', 0x40, 193)
    return [case]


def outer_holder_case(address: str, case_id: str, byte: int | None) -> dict:
    case = _fields_case(address, case_id, 'i32', 0x10, 197)
    _link(case, 'object+0x8', 'inner', 0x90, 199)
    if byte is None:
        _null_at(case, 'inner+0x88')
    else:
        _link(case, 'inner+0x88', 'byte_object', 0x20, 211, {0x1a: bytes([byte])})
    return case


def outer_holder_cases(address: str, value: int | None) -> list[dict]:
    return [outer_holder_case(address, f'byte_{b:x}', b) for b in (0, 7, 0x80, 0xff)] + [outer_holder_case(address, 'none', None)]


def bit_extent_cases(address: str, value: int | None) -> list[dict]:
    return [_fields_case(address, f'bits_{b & 0xffffffff:x}', 'i32', 0x8, 223, {0: bytes.fromhex(dword(0x100)), 4: bytes.fromhex(dword(b))})
            for b in (0, 1, 7, 8, 9, -1, -7, -8, -9, 0x7ffffff8, 0x7ffffffc)]


FORWARDED_ARGS = {'rsi': 0x1111_2222_3333_4444, 'rdx': 0x5555_6666_7777_8888, 'rcx': 0x9999_aaaa_bbbb_cccc,
                  'r8': 0xdddd_eeee_ffff_0001, 'r9': 0x0203_0405_0607_0809}


def forwarding_case(address: str, case_id: str, present: bool) -> dict:
    """The holder's object (at 0x10): its slots compare all six arguments; absent, the result is zero."""
    case = _fields_case(address, case_id, 'i64', 0x18, 227, args=FORWARDED_ARGS)
    if present:
        _link(case, 'object+0x10', 'forwarded', 0x10, 229)
        slot_window(case, 'forwarded', 24, 0x38, 0x68, {at: {'argc': 6} for at in range(0x38, 0x68, 8)}, attach='forwarded+0x0')
    else:
        _null_at(case, 'object+0x10')
    return case


def forwarding_cases(address: str, value: int | None) -> list[dict]:
    return [forwarding_case(address, 'present', True), forwarding_case(address, 'none', False)]


def lockable_case(address: str, case_id: str, present: bool, locked: int) -> dict:
    case = _fields_case(address, case_id, 'void', 0x8, 233, args={'rdx': 0x1234_5678_9abc_de5a})
    if present:
        _object_buffer(case, 'lockable', 0xc8, 239, {0xc5: bytes([locked])})
        case['args']['rsi'] = 'buf:lockable'
    else:
        case['args']['rsi'] = '0x0'
    return case


def lockable_cases(address: str, value: int | None) -> list[dict]:
    return [lockable_case(address, f'locked_{l:x}', True, l) for l in (0, 1, 0x80)] + [lockable_case(address, 'none', False, 0)]


def vector_array_case(address: str, case_id: str, returns: str, index: int, store: bool) -> dict:
    """The array (at 8) points 0xa0 into a buffer of distinct bytes; INDEX in the third argument; a stored vector at the fourth."""
    case = _fields_case(address, case_id, returns, 0x10, 241, args={'rdx': 0x6666_0000_0000_0000 | (index & 0xffffffff)})
    _object_buffer(case, 'vectors', 0x140, 243)
    case['memory'].append({'addr': 'buf:object+0x8', 'pointer': 'vectors+0xa0'})
    if store:
        _object_buffer(case, 'value', 0x10, 247)
        case['args']['rcx'] = 'buf:value'
    return case


def vector_array_cases(returns: str, store: bool):
    def cases(address: str, value: int | None) -> list[dict]:
        return [vector_array_case(address, f'index_{i & 0xffffffff:x}', returns, i, store) for i in (0, 2, -1, -4)]
    return cases


def stated_payload_cases(address: str, value: int | None) -> list[dict]:
    return [_fields_case(address, f'state_{s & 0xffffffff:x}', 'i64', 0x20, 251, {0x18: bytes.fromhex(dword(s))})
            for s in (0, 1, 2, 3, 4, 6, 7, -0x7ffffffe)]


def visit_case(address: str, case_id: str) -> dict:
    """The visitor's target (at 0x38): its slots compare the target and the value."""
    case = _fields_case(address, case_id, 'void', 0x10, 5)
    _object_buffer(case, 'visitor', 0x40, 9)
    _link(case, 'visitor+0x38', 'target', 0x10, 15)
    slot_window(case, 'target', 25, 0x10, 0x68, {at: {'argc': 2} for at in range(0x10, 0x68, 8)}, attach='target+0x0')
    case['args']['rsi'] = 'buf:visitor'
    return case


def visit_cases(address: str, value: int | None) -> list[dict]:
    return [visit_case(address, 'visit')]


def large_entries_cases(address: str, value: int | None) -> list[dict]:
    out = []
    for index in (0, 1, -1, 0x7fffffff):
        case = _fields_case(address, f'index_{index & 0xffffffff:x}', 'i64', 0x10, 25, args={'rsi': 0x3333_0000_0000_0000 | (index & 0xffffffff)})
        _link(case, 'object+0x8', 'large', 0x30, 27, {0x20: bytes.fromhex(qword(0x7000_1000_0000))})
        out.append(case)
    return out


def optional_source_cases(address: str, value: int | None) -> list[dict]:
    """A source record, and no source (a null second argument)."""
    present = _fields_case(address, 'source', 'void', 0x318, 33)
    _object_buffer(present, 'source', 0xa0, 35)
    present['args']['rsi'] = 'buf:source'
    absent = _fields_case(address, 'none', 'void', 0x318, 39, args={'rsi': 0})
    return [present, absent]


CASES.update({
    'calls_slot_0x160_of_object_at_8_of_0x40_of_0x3b0': owner_records_cases,
    'dword_indexed_from_0x24_of_record_at_0x28_of_0x3b0': owner_records_cases,
    'sets_byte_0x50_of_record_at_0x28_of_0x3b0': owner_records_cases,
    'byte_5_of_object_at_8_at_least_1_or_1': counted_byte_cases,
    'dword_indexed_from_0x60_or_dword_0x48_of_record_by_signed_index_at_8': value_view_cases,
    'copies_dword_0x174_to_0x178_then_calls_slot_0x150_with_4': remembering_cases,
    'reads_word_at_cursor_below_end_at_0x10_or_zero': word_cursor_cases,
    'stores_floats_of_words_at_0x10_and_0x12_of_third': word_point_cases,
    'power_of_two_from_8_at_least_twice_value_times_0x10': power_cases(True),
    'power_of_two_from_8_at_least_twice_value_times_0x18': power_cases(True),
    'power_of_two_from_4_at_least_value_times_0x20': power_cases(False),
    'counts_dword_at_4_to_8_then_counts_qword_0x10_and_dword_0': tick_counter_cases,
    'result_of_bool_slot_0x40_of_object_at_0x90_or_false': tested_holder_cases,
    'marks_record_at_0_with_minus_ones_and_byte_0x14': marked_record_cases,
    'value_at_8_as_int_by_kind_at_0x10': tagged_value_cases,
    'space_below_end_at_8_after_cursor_at_0x10_aligned': aligned_buffer_cases,
    'advances_dword_0xc_by_size_restarting_past_limit_at_8': ring_cases,
    'clears_string_with_text_at_0x10_back_to_buffer_at_8': buffered_string_cases,
    'address_of_20_byte_entry_from_base_plus_offset_0x54_or_null': entry_offset_cases,
    'four_when_float_at_8_nonzero_or_nan': float_at_8_cases,
    'calls_slot_0x28_of_part_at_0xc8_with_5': part_call_cases,
    'qword_0x58_or_0x60_by_byte_at_pointer_0x18': flagged_pair_cases,
    'releases_part_at_8_through_slot_0x20_when_count_at_0x10_ends': counted_part_cases,
    'sets_bytes_0xff_and_0x100_for_mode_1_to_3_at_0xd0': moded_cases,
    'releases_second_through_slot_0_when_count_at_8_ends': referenced_cases,
    'copies_qword_0x38_of_object_at_0x50_to_0xb8_and_marks_0xa9': value_copy_cases,
    'byte_0x1a_of_object_at_0x88_of_object_at_8_or_zero': outer_holder_cases,
    'dword_0_plus_bits_at_4_in_bytes': bit_extent_cases,
    'forwards_to_slot_0x58_of_object_at_0x10_or_zero': forwarding_cases,
    'forwards_to_slot_0x50_of_object_at_0x10_or_zero': forwarding_cases,
    'forwards_to_slot_0x48_of_object_at_0x10_or_zero': forwarding_cases,
    'stores_byte_0xb0_of_second_unless_byte_0xc5_set': lockable_cases,
    'stores_vector_in_entry_of_16_byte_array_at_8': vector_array_cases('void', True),
    'vector_of_entry_in_16_byte_array_at_8': vector_array_cases('v128', False),
    'address_of_0x10_when_dword_0x18_is_2_or_3': stated_payload_cases,
    'calls_slot_0x40_of_object_at_0x38_of_second_with_address_of_8': visit_cases,
    'calls_slot_0x58_of_object_at_0x38_of_second_with_qword_at_8': visit_cases,
    'calls_slot_0x20_of_object_at_0x38_of_second_with_qword_at_8': visit_cases,
    'address_of_0x90_byte_entry_at_0x20_of_object_at_8': large_entries_cases,
    'copies_qword_0x98_of_second_to_0x310_when_set': optional_source_cases,
})

MUTANTS.update({
    'calls_slot_0x160_of_object_at_8_of_0x40_of_0x3b0': [
        'bb_mutant_notifies_through_slot_0x168', 'bb_mutant_notifies_object_of_holder_at_0x38', 'bb_mutant_does_nothing'],
    'dword_indexed_from_0x24_of_record_at_0x28_of_0x3b0': [
        'bb_mutant_dword_indexed_from_0x20', 'bb_mutant_dword_indexed_of_record_at_0x30', 'bb_mutant_dword_indexed_plus_one'],
    'sets_byte_0x50_of_record_at_0x28_of_0x3b0': [
        'bb_mutant_sets_byte_0x4f_of_indexed_record', 'bb_mutant_sets_byte_0x50_to_0xff', 'bb_mutant_sets_byte_0x50_of_record_at_0x30'],
    'byte_5_of_object_at_8_at_least_1_or_1': [
        'bb_mutant_byte_5_unclamped', 'bb_mutant_byte_5_at_least_1_or_0', 'bb_mutant_signed_byte_5_at_least_1'],
    'dword_indexed_from_0x60_or_dword_0x48_of_record_by_signed_index_at_8': [
        'bb_mutant_fallback_unless_index_positive', 'bb_mutant_dword_indexed_from_0x5c', 'bb_mutant_values_of_the_slot_itself'],
    'copies_dword_0x174_to_0x178_then_calls_slot_0x150_with_4': [
        'bb_mutant_calls_slot_0x150_then_copies', 'bb_mutant_copies_then_calls_slot_0x150_with_5',
        'bb_mutant_copies_dword_0x178_to_0x174_then_calls'],
    'reads_word_at_cursor_below_end_at_0x10_or_zero': [
        'bb_mutant_reads_word_at_cursor_up_to_end', 'bb_mutant_reads_word_moving_cursor_by_1', 'bb_mutant_reads_signed_word_at_cursor'],
    'stores_floats_of_words_at_0x10_and_0x12_of_third': [
        'bb_mutant_stores_x_before_reading_y', 'bb_mutant_stores_floats_of_unsigned_words', 'bb_mutant_stores_floats_swapped'],
    'power_of_two_from_8_at_least_twice_value_times_0x10': [
        'bb_mutant_power_from_4_twice_times_0x10', 'bb_mutant_power_from_8_above_twice_times_0x10', 'bb_mutant_power_from_8_twice_times_0x18'],
    'power_of_two_from_8_at_least_twice_value_times_0x18': [
        'bb_mutant_power_from_8_twice_times_0x10', 'bb_mutant_power_from_8_above_twice_times_0x18', 'bb_mutant_power_from_8_once_times_0x18'],
    'power_of_two_from_4_at_least_value_times_0x20': [
        'bb_mutant_power_from_8_once_times_0x20', 'bb_mutant_power_from_4_above_once_times_0x20', 'bb_mutant_power_from_4_twice_times_0x20'],
    'counts_dword_at_4_to_8_then_counts_qword_0x10_and_dword_0': [
        'bb_mutant_counts_ticks_to_9', 'bb_mutant_counts_ticks_without_restarting', 'bb_mutant_counts_ticks_without_total'],
    'result_of_bool_slot_0x40_of_object_at_0x90_or_false': [
        'bb_mutant_result_of_bool_slot_0x48_at_0x90', 'bb_mutant_result_of_bool_slot_0x40_or_true', 'bb_mutant_negated_bool_slot_0x40_at_0x90',
        'bb_mutant_result_of_whole_slot_0x40_at_0x90'],
    'marks_record_at_0_with_minus_ones_and_byte_0x14': [
        'bb_mutant_marks_record_first_only', 'bb_mutant_marks_record_with_zero_byte', 'bb_mutant_marks_record_giving_one'],
    'value_at_8_as_int_by_kind_at_0x10': [
        'bb_mutant_value_as_int_rounding_floats', 'bb_mutant_value_as_int_float_bits', 'bb_mutant_value_as_int_kinds_swapped'],
    'space_below_end_at_8_after_cursor_at_0x10_aligned': [
        'bb_mutant_space_below_end_without_footer', 'bb_mutant_space_below_end_cursor_rounded_down', 'bb_mutant_space_below_end_unaligned'],
    'advances_dword_0xc_by_size_restarting_past_limit_at_8': [
        'bb_mutant_advances_offset_restarting_at_limit', 'bb_mutant_advances_offset_never_restarting', 'bb_mutant_advances_offset_without_data',
        'bb_mutant_advances_offset_comparing_signed'],
    'clears_string_with_text_at_0x10_back_to_buffer_at_8': [
        'bb_mutant_clears_string_keeping_length', 'bb_mutant_clears_string_unterminated', 'bb_mutant_clears_string_text_to_null'],
    'address_of_20_byte_entry_from_base_plus_offset_0x54_or_null': [
        'bb_mutant_entry_from_unsigned_offset_0x54', 'bb_mutant_24_byte_entry_from_offset_0x54', 'bb_mutant_entry_null_for_negative_index'],
    'four_when_float_at_8_nonzero_or_nan': [
        'bb_mutant_four_when_float_ordered_nonzero', 'bb_mutant_four_when_float_bits_nonzero', 'bb_mutant_one_when_float_nonzero'],
    'calls_slot_0x28_of_part_at_0xc8_with_5': [
        'bb_mutant_calls_slot_0x28_of_object_with_5', 'bb_mutant_calls_part_slot_0x28_with_4', 'bb_mutant_calls_part_slot_0x20_with_5'],
    'qword_0x58_or_0x60_by_byte_at_pointer_0x18': [
        'bb_mutant_qword_0x60_or_0x58_by_flag', 'bb_mutant_qword_0x58_unless_flag_pointer_null', 'bb_mutant_qword_0x50_or_0x60_by_flag'],
    'releases_part_at_8_through_slot_0x20_when_count_at_0x10_ends': [
        'bb_mutant_releases_part_when_count_was_1_or_less', 'bb_mutant_releases_part_without_counting', 'bb_mutant_releases_part_through_slot_0x18'],
    'sets_bytes_0xff_and_0x100_for_mode_1_to_3_at_0xd0': [
        'bb_mutant_sets_flags_for_mode_0_to_3', 'bb_mutant_sets_first_flag_for_mode_1_to_3', 'bb_mutant_sets_flags_for_mode_1_to_2'],
    'releases_second_through_slot_0_when_count_at_8_ends': [
        'bb_mutant_releases_second_when_count_was_below_1', 'bb_mutant_releases_second_without_counting', 'bb_mutant_releases_second_through_slot_8'],
    'copies_qword_0x38_of_object_at_0x50_to_0xb8_and_marks_0xa9': [
        'bb_mutant_copies_qword_0x38_without_marking', 'bb_mutant_copies_qword_0x30_of_object_at_0x50', 'bb_mutant_copies_qword_0x38_to_0xb0'],
    'byte_0x1a_of_object_at_0x88_of_object_at_8_or_zero': [
        'bb_mutant_signed_byte_0x1a_of_inner_object', 'bb_mutant_byte_0x1b_of_inner_object', 'bb_mutant_byte_0x1a_of_inner_object_or_one'],
    'dword_0_plus_bits_at_4_in_bytes': [
        'bb_mutant_bytes_plus_bits_rounded_by_shift', 'bb_mutant_bytes_plus_unsigned_bits_in_bytes', 'bb_mutant_bytes_plus_bits_rounded_down'],
    'forwards_to_slot_0x58_of_object_at_0x10_or_zero': [
        'bb_mutant_forwards_to_slot_0x50_at_0x10', 'bb_mutant_forwards_to_slot_0x58_with_second_and_third_swapped', 'bb_mutant_forwards_to_slot_0x58_or_one'],
    'forwards_to_slot_0x50_of_object_at_0x10_or_zero': [
        'bb_mutant_forwards_to_slot_0x58_at_0x10', 'bb_mutant_forwards_to_slot_0x50_with_second_and_third_swapped', 'bb_mutant_forwards_to_slot_0x50_or_one'],
    'forwards_to_slot_0x48_of_object_at_0x10_or_zero': [
        'bb_mutant_forwards_to_slot_0x40_at_0x10', 'bb_mutant_forwards_to_slot_0x48_with_second_and_third_swapped', 'bb_mutant_forwards_to_slot_0x48_or_one'],
    'stores_byte_0xb0_of_second_unless_byte_0xc5_set': [
        'bb_mutant_stores_byte_0xb0_ignoring_lock', 'bb_mutant_stores_dword_0xb0_unless_locked', 'bb_mutant_stores_byte_0xb0_unless_byte_0xc4'],
    'stores_vector_in_entry_of_16_byte_array_at_8': [
        'bb_mutant_stores_vector_in_next_entry', 'bb_mutant_stores_low_half_of_vector', 'bb_mutant_stores_vector_in_32_byte_entry'],
    'vector_of_entry_in_16_byte_array_at_8': [
        'bb_mutant_vector_of_next_entry', 'bb_mutant_vector_of_32_byte_entry', 'bb_mutant_vector_of_entry_low_half'],
    'address_of_0x10_when_dword_0x18_is_2_or_3': [
        'bb_mutant_address_of_0x10_when_state_2', 'bb_mutant_address_of_0x10_when_state_0_to_3', 'bb_mutant_address_of_0x18_when_state_2_or_3'],
    'calls_slot_0x40_of_object_at_0x38_of_second_with_address_of_8': [
        'bb_mutant_visits_slot_0x40_with_qword_at_8', 'bb_mutant_visits_slot_0x40_with_first', 'bb_mutant_visits_slot_0x48_with_address_of_8'],
    'calls_slot_0x58_of_object_at_0x38_of_second_with_qword_at_8': [
        'bb_mutant_visits_slot_0x58_with_address_of_8', 'bb_mutant_visits_slot_0x58_with_first', 'bb_mutant_visits_slot_0x50_with_qword_at_8'],
    'calls_slot_0x20_of_object_at_0x38_of_second_with_qword_at_8': [
        'bb_mutant_visits_slot_0x20_with_address_of_8', 'bb_mutant_visits_slot_0x20_with_first', 'bb_mutant_visits_slot_0x28_with_qword_at_8'],
    'address_of_0x90_byte_entry_at_0x20_of_object_at_8': [
        'bb_mutant_address_of_0x80_byte_entry', 'bb_mutant_address_of_0x90_byte_entry_unsigned_index', 'bb_mutant_address_of_0x90_byte_entry_at_0x28'],
    'copies_qword_0x98_of_second_to_0x310_when_set': [
        'bb_mutant_copies_qword_0x98_to_0x308', 'bb_mutant_copies_qword_0x90_to_0x310', 'bb_mutant_does_nothing'],
})


# Batch 49: guarded and adjusted slot calls (some forwarding their arguments), entries of arrays by index, inline
# strings, byte and bit tests, streams that read a fixed size, small stores and copies.


def held_forward_case(address: str, case_id: str, holder_at: int, present: bool) -> dict:
    """The object held at HOLDER_AT: its slots compare all six arguments; absent, nothing is called."""
    case = _fields_case(address, case_id, 'void', holder_at + 8, 31, args=FORWARDED_ARGS)
    if present:
        _link(case, f'object+0x{holder_at:x}', 'forwarded', 0x10, 37)
        slot_window(case, 'forwarded', 26, 0x8, 0x50, {at: {'argc': 6} for at in range(0x8, 0x50, 8)}, attach='forwarded+0x0')
    else:
        _null_at(case, f'object+0x{holder_at:x}')
    return case


def held_forward_cases(holder_at: int):
    def cases(address: str, value: int | None) -> list[dict]:
        return [held_forward_case(address, 'present', holder_at, True), held_forward_case(address, 'none', holder_at, False)]
    return cases


def own_forward_case(address: str, case_id: str, returns: str = 'i64') -> dict:
    """The object's own slots compare all six arguments."""
    case = _fields_case(address, case_id, returns, 0x70, 41, args=FORWARDED_ARGS)
    slot_window(case, 'object', 27, 0x8, 0x78, {at: {'argc': 6} for at in range(0x8, 0x78, 8)}, attach='object+0x0')
    return case


def own_forward_cases(address: str, value: int | None) -> list[dict]:
    return [own_forward_case(address, 'forward')]


ENTRY_SPANS = (0, 1, 10, 0x0800_0000, 0x1_0000_0001, -1, -3)


def spanned_entry_cases(address: str, value: int | None) -> list[dict]:
    """The start (0x10) and end (0x18) are SPAN 24-byte entries apart."""
    begin = 0x7000_0000_1230
    return [_fields_case(address, f'span_{span & (2**64 - 1):x}', 'i32', 0x20, 43,
                         {0x10: bytes.fromhex(qword(begin)), 0x18: bytes.fromhex(qword(begin + 24 * span))}) for span in ENTRY_SPANS]


def entry_data_cases(address: str, value: int | None) -> list[dict]:
    """Four 40-byte entries whose first qwords are distinct values; the index has high bits set."""
    out = []
    for index in range(4):
        case = _fields_case(address, f'index_{index}', 'i64', 0x10, 47, args={'rsi': 0xffff_ffff_0000_0000 | index})
        _link(case, 'object+0x8', 'entries', 0x28 * 4, 53, {0x28 * i: bytes.fromhex(qword(0x5100_0000_0000 + 0x111 * i)) for i in range(4)})
        out.append(case)
    return out


def mode_cases(address: str, value: int | None) -> list[dict]:
    return [_fields_case(address, f'mode_{mode & (2**64 - 1):x}', 'i64', 0x8, 59, args={'rdx': mode})
            for mode in (1, 0, 2, 3, -1, 0x1_0000_0001, 0x1_0000_0000)]


TESTED_FLAG_BYTES = (0, 1, 2, 3, 4, 8, 0x10, 0x20, 0x40, 0x60, 0x80, 0x9f, 0xbf, 0xdf, 0xef, 0xf7, 0xfb, 0xfc, 0xfd, 0xfe, 0xff)


def byte_flag_cases(returns: str, at: int):
    """The byte at AT holds each of TESTED_FLAG_BYTES."""
    def cases(address: str, value: int | None) -> list[dict]:
        return [_fields_case(address, f'byte_{b:x}', returns, at + 8, 61, {at: bytes([b])}) for b in TESTED_FLAG_BYTES]
    return cases


def second_flag_cases(address: str, value: int | None) -> list[dict]:
    """The second argument's byte at 0x18 holds each of TESTED_FLAG_BYTES; or there is none."""
    out = []
    for b in TESTED_FLAG_BYTES:
        case = _fields_case(address, f'byte_{b:x}', 'i8', 0x8, 67)
        _object_buffer(case, 'flagged', 0x20, 71, {0x18: bytes([b])})
        case['args']['rsi'] = 'buf:flagged'
        out.append(case)
    return out + [_fields_case(address, 'none', 'i8', 0x8, 67, args={'rsi': 0})]


WIDE_TEXT_LIMITS = ((0, 5), (-1, 5), (-0x80000000, 0), (1, 5), (8, 3), (8, 7), (8, 20), (8, -1), (8, -8), (0x20, 0x1f),
                    (0x7fffffff, 4))


def cut_wide_text_cases(address: str, value: int | None) -> list[dict]:
    """CAPACITY at 0x10 and COUNT (second argument); the text at 8 starts 0x10 into its buffer, so a
    negative count stays inside it."""
    out = []
    for capacity, count in WIDE_TEXT_LIMITS:
        case = _fields_case(address, f'capacity_{capacity & 0xffffffff:x}_count_{count & 0xffffffff:x}', 'i64', 0x18, 73,
                            {0x10: bytes.fromhex(dword(capacity))}, args={'rsi': 0x4444_0000_0000_0000 | (count & 0xffffffff)})
        _object_buffer(case, 'characters', 0x60, 79)
        case['memory'].append({'addr': 'buf:object+0x8', 'pointer': 'characters+0x10'})
        out.append(case)
    return out


def held_table_entry_cases(address: str, value: int | None) -> list[dict]:
    """A table (at 8 of the second) of four 16-byte entries from 0x30, or none; the index has high bits set."""
    out = []
    for index in range(4):
        case = _fields_case(address, f'index_{index}', 'i64', 0x8, 83, args={'rdx': 0x7777_0000_0000_0000 | index})
        _object_buffer(case, 'holder', 0x10, 89)
        _link(case, 'holder+0x8', 'table', 0x70, 97)
        case['args']['rsi'] = 'buf:holder'
        out.append(case)
    case = _fields_case(address, 'none', 'i64', 0x8, 83, args={'rdx': 1})
    _object_buffer(case, 'holder', 0x10, 89, {0x8: bytes(8)})
    case['args']['rsi'] = 'buf:holder'
    return out + [case]


def idle_cases(address: str, value: int | None) -> list[dict]:
    out = []
    for pending in (0, 1, 2, 0xffff_ffff):
        for second in (0, 1 << 32):
            for first in (0, 1 << 32, 1):
                out.append(_fields_case(address, f'pending_{pending:x}_{second:x}_{first:x}', 'i8', 0x1c8, 101,
                                        {0x1c0: bytes.fromhex(dword(pending)), 0x40: bytes.fromhex(qword(second)), 0x10: bytes.fromhex(qword(first))}))
    return out


def sized_stream_cases(size: int):
    """Slot 0x18 of the stream reads into the buffer at 0x10; its result is each of a few around SIZE."""
    def cases(address: str, value: int | None) -> list[dict]:
        return [stream_case(address, f'result_{r & (2**64 - 1):x}', True, r)
                for r in (0, 1, size - 1, size, size + 1, -1, 1 << 32 | size, 0x10)]
    return cases


def marked_offset_cases(address: str, value: int | None) -> list[dict]:
    out = []
    for flag in (0, 1, 0x80, 0xff, 0x100):
        for base, at in ((0x1000, 0x1234), (0x8000_0000, 0x10), (0, 0x7fff_ffff_ffff)):
            case = _fields_case(address, f'flag_{flag:x}_{base:x}_{at:x}', 'i64', 0x8, 103, {0: bytes.fromhex(qword(base))},
                                args={'rsi': at, 'rdx': 0x5a5a_5a5a_5a5a_5a00 | flag if flag < 0x100 else 0x100})
            out.append(case)
    return out


def located_cases(address: str, value: int | None) -> list[dict]:
    out = []
    for present in (0, 1, 0x80):
        for offset in (0, 0x20, 0xffff_fff0):
            case = _fields_case(address, f'present_{present:x}_offset_{offset:x}', 'i64', 0x8, 107)
            _link(case, 'object+0x0', 'located', 0x20, 109, {0x7: bytes([present]), 0x18: bytes.fromhex(dword(offset))})
            out.append(case)
    return out


def taken_value_cases(address: str, value: int | None) -> list[dict]:
    present = _fields_case(address, 'source', 'i8', 0x50, 113)
    _object_buffer(present, 'source', 0x10, 127)
    present['args']['rdx'] = 'buf:source'
    absent = _fields_case(address, 'none', 'i8', 0x50, 113, args={'rdx': 0})
    return [present, absent]


def aligned_position_cases(address: str, value: int | None) -> list[dict]:
    return [_fields_case(address, f'position_{p:x}', 'void', 0x18, 131, {0x10: bytes.fromhex(qword(p))})
            for p in (0, 1, 2, 3, 4, 5, 0x1234_5677, 0xffff_ffff_ffff_fff1, 0xffff_ffff_ffff_ffff)]


def far_flag_cases(address: str, value: int | None) -> list[dict]:
    case = _fields_case(address, 'far', 'i32', 0x8, 137)
    _object_buffer(case, 'holder', 0x10, 139)
    _link(case, 'holder+0x8', 'far', 0xa20, 149)
    case['args']['rsi'] = 'buf:holder'
    return [case]


CURSOR_PAIRS = ((0x2000, 0x1000), (0x1000, 0x1000), (0x1000, 0x2000), (0x1001, 0x1000), (0x8000_0000_0000_0000, 0x10),
                (0x10, 0x8000_0000_0000_0000))


def stepped_cursor_cases(address: str, value: int | None) -> list[dict]:
    return [_fields_case(address, f'at_{at:x}_start_{start:x}', 'void', 0x10, 151, {0: bytes.fromhex(qword(at)), 8: bytes.fromhex(qword(start))})
            for at, start in CURSOR_PAIRS]


def notified_at_case(address: str, case_id: str, holder_at: int, present: bool) -> dict:
    """The object held at HOLDER_AT (or none) has a table of stubs; a decoy holder sits 8 bytes before it."""
    case = _fields_case(address, case_id, 'void', holder_at + 8, 157)
    if present:
        _link(case, f'object+0x{holder_at:x}', 'notified', 0x10, 163)
        slot_window(case, 'notified', 28, 0x0, 0x60, attach='notified+0x0')
    else:
        _null_at(case, f'object+0x{holder_at:x}')
    if holder_at:
        _link(case, f'object+0x{holder_at - 8:x}', 'decoy', 0x10, 167)
        slot_window(case, 'decoy', 29, 0x0, 0x60, attach='decoy+0x0')
    return case


def notified_at_cases(holder_at: int):
    def cases(address: str, value: int | None) -> list[dict]:
        return [notified_at_case(address, 'present', holder_at, True), notified_at_case(address, 'none', holder_at, False)]
    return cases


def state_record_cases(address: str, value: int | None) -> list[dict]:
    out = []
    for case_id, seed in (('state_a', 173), ('state_b', 179)):
        case = _fields_case(address, case_id, 'void', 0x18, seed)
        _link(case, 'object+0x8', 'record', 0x1d0, seed + 2)
        out.append(case)
    return out


def shared_reference_cases(address: str, value: int | None) -> list[dict]:
    out = []
    for count in (0, 1, 0x7fff_ffff, -1):
        case = _fields_case(address, f'count_{count & 0xffffffff:x}', 'void', 0x8, 181)
        _object_buffer(case, 'source', 0x8, 191)
        _link(case, 'source+0x0', 'referenced', 0x10, 193, {0x8: bytes.fromhex(dword(count))})
        case['args']['rsi'] = 'buf:source'
        out.append(case)
    case = _fields_case(address, 'none', 'void', 0x8, 181)
    _object_buffer(case, 'source', 0x8, 191, {0: bytes(8)})
    case['args']['rsi'] = 'buf:source'
    return out + [case]


def flagged_entry_cases(address: str, value: int | None) -> list[dict]:
    """The entries (at 0x10) point 0x60 into a buffer, so negative indexes stay inside; the index has high bits set."""
    out = []
    for index in (0, 1, 2, -1, -2):
        case = _fields_case(address, f'index_{index & 0xffffffff:x}', 'i8', 0x18, 197,
                            args={'rsi': 0x2222_0000_0000_0000 | (index & 0xffffffff)})
        # Every flag the indexes reach holds a valid bool, mixed 0 and 1.
        flags = {0: 1, 1: 0, 2: 1, -1: 1, -2: 0}
        _object_buffer(case, 'entries', 0xc0, 199, {0x60 + 0x18 * i + 0x10: bytes([flag]) for i, flag in flags.items()})
        case['memory'].append({'addr': 'buf:object+0x10', 'pointer': 'entries+0x60'})
        out.append(case)
    return out


def slot_byte_cases(address: str, value: int | None) -> list[dict]:
    out = []
    for result in (0x1234_56ff, 0x80, 0x100, 0x7f, 0):
        case = _fields_case(address, f'result_{result:x}', 'i32', 0x10, 211)
        slot_window(case, 'object', 30, 0x8, 0x48, {0x28: {'ret': hex(result)}}, attach='object+0x0')
        out.append(case)
    return out


def value_pair_cases(address: str, value: int | None) -> list[dict]:
    case = _fields_case(address, 'pair', 'void', 0x58, 223)
    _object_buffer(case, 'first', 0x10, 227)
    _object_buffer(case, 'second', 0x10, 229)
    case['args'].update({'rsi': 'buf:first', 'rdx': 'buf:second'})
    return [case]


def counted_holder_cases(address: str, value: int | None) -> list[dict]:
    out = []
    for count in (0, 1, -1, 0x7fff_ffff, -0x8000_0000):
        case = _fields_case(address, f'count_{count & 0xffffffff:x}', 'i32', 0x8, 233)
        _object_buffer(case, 'holder', 0x10, 239)
        _link(case, 'holder+0x8', 'counted', 0x58, 241, {0x50: bytes.fromhex(dword(count))})
        case['args']['rdx'] = 'buf:holder'
        out.append(case)
    return out


def inline_string_cases(string_at: int, inline: int):
    """The capacity (0x18 past the string) is each of a few around INLINE; the string's first qword is a distinct value."""
    def cases(address: str, value: int | None) -> list[dict]:
        return [_fields_case(address, f'capacity_{c:x}', 'i64', string_at + 0x20, 251,
                             {string_at: bytes.fromhex(qword(0x6100_0000_0000 + c)), string_at + 0x18: bytes.fromhex(qword(c))})
                for c in (0, 1, inline - 1, inline, inline + 1, 0x8000_0000_0000_0000, 0xffff_ffff_ffff_ffff)]
    return cases


def part_view_cases(address: str, value: int | None) -> list[dict]:
    out = []
    for offset in (0, 0x1234, 0x8000, 0xffff):
        case = _fields_case(address, f'offset_{offset:x}', 'void', 0x10, 7, args={'rsi': 0x7100_0000_0000})
        _object_buffer(case, 'header', 0x20, 11, {0x1e: offset.to_bytes(2, 'little')})
        case['args']['rdx'] = 'buf:header'
        out.append(case)
    return out


def vector_copy_cases(address: str, value: int | None) -> list[dict]:
    case = _fields_case(address, 'copy', 'i64', 0x20, 13)
    _object_buffer(case, 'source', 0x30, 17)
    case['args']['rsi'] = 'buf:source'
    return [case]


CASES.update({
    'forwards_to_slot_0x28_of_object_at_8_when_set': held_forward_cases(0x8),
    'forwards_to_slot_0x18_of_object_at_8_when_set': held_forward_cases(0x8),
    'forwards_to_slot_0x38_of_object_at_0_when_set': held_forward_cases(0x0),
    'count_of_24_byte_entries_from_0x10_to_0x18': spanned_entry_cases,
    'pointer_at_40_byte_entry_of_array_at_8_plus_8': entry_data_cases,
    'stores_3_when_third_is_1_else_1': mode_cases,
    'bit_5_or_6_of_byte_8': byte_flag_cases('i8', 0x8),
    'terminates_wide_text_at_8_at_count_below_capacity_at_0x10': cut_wide_text_cases,
    'dword_0xc_of_16_byte_entry_at_0x30_of_object_at_8_or_zero': held_table_entry_cases,
    'true_when_dword_0x1c0_at_most_1_and_qwords_0x40_and_0x10_clear': idle_cases,
    'true_when_slot_0x18_of_second_reads_8_bytes_into_buffer_at_0x10': sized_stream_cases(8),
    'true_when_slot_0x18_of_second_reads_4_bytes_into_buffer_at_0x10': sized_stream_cases(4),
    'true_when_slot_0x18_of_second_reads_3_bytes_into_buffer_at_0x10': sized_stream_cases(3),
    'true_when_slot_0x18_of_second_reads_2_bytes_into_buffer_at_0x10': sized_stream_cases(2),
    'offset_from_base_at_0_with_high_bits_set_when_flag': marked_offset_cases,
    'address_at_offset_0x18_of_object_at_0_when_byte_7_set': located_cases,
    'copies_qword_of_third_to_0x40_when_set': taken_value_cases,
    'aligns_qword_0x10_past_16_byte_header_to_4': aligned_position_cases,
    'clears_byte_0xa1c_of_object_at_8_of_second_and_gives_1': far_flag_cases,
    'steps_word_cursor_at_0_back_when_above_start_at_8': stepped_cursor_cases,
    'calls_slot_0x40_of_object_at_0x58_when_set': notified_at_cases(0x58),
    'sets_qword_0x1c0_of_object_at_8_to_3': state_record_cases,
    'sets_qword_0x1c0_of_object_at_8_to_2': state_record_cases,
    'copies_qword_0x10_to_0x1c0_of_object_at_8': state_record_cases,
    'copies_referenced_pointer_counting_reference_at_8': shared_reference_cases,
    'bool_at_0x10_of_24_byte_entry_at_0x10_by_signed_index': flagged_entry_cases,
    'true_without_second_or_without_bit_2_of_byte_0x18': second_flag_cases,
    'bit_1_of_byte_8_unless_bit_0': byte_flag_cases('i8', 0x8),
    'byte_result_of_slot_0x28': slot_byte_cases,
    'copies_qwords_0x40_and_0x50_to_second_and_third': value_pair_cases,
    'true_when_dword_0x50_of_object_at_8_of_third_not_positive': counted_holder_cases,
    'calls_slot_8_of_object_at_0_when_set': notified_at_cases(0x0),
    'sets_qword_0x68_then_forwards_to_slot_0x18_with_zero': own_forward_cases,
    'wide_text_of_string_at_0x50_by_capacity_at_0x68': inline_string_cases(0x50, 8),
    'wide_text_of_string_at_0x38_by_capacity_at_0x50': inline_string_cases(0x38, 8),
    'text_of_string_at_0x20_by_capacity_at_0x38': inline_string_cases(0x20, 16),
    'points_at_offset_0x1e_of_third_from_second': part_view_cases,
    'forwards_to_slot_0x68_with_fourth_0x10': own_forward_cases,
    'forwards_to_slot_0x58_with_third_0x10': own_forward_cases,
    'bit_0_of_byte_0x18_of_second_or_false': second_flag_cases,
    'copies_vector_at_0x10_of_second_to_first': vector_copy_cases,
})

MUTANTS.update({
    'forwards_to_slot_0x28_of_object_at_8_when_set': [
        'bb_mutant_forwards_held_at_8_to_slot_0x30', 'bb_mutant_forwards_held_at_8_to_slot_0x28_swapped', 'bb_mutant_does_nothing'],
    'forwards_to_slot_0x18_of_object_at_8_when_set': [
        'bb_mutant_forwards_held_at_8_to_slot_0x20', 'bb_mutant_forwards_held_at_8_to_slot_0x18_swapped', 'bb_mutant_does_nothing'],
    'forwards_to_slot_0x38_of_object_at_0_when_set': [
        'bb_mutant_forwards_held_at_0_to_slot_0x40', 'bb_mutant_forwards_held_at_0_to_slot_0x38_swapped', 'bb_mutant_does_nothing'],
    'count_of_24_byte_entries_from_0x10_to_0x18': [
        'bb_mutant_count_of_16_byte_entries', 'bb_mutant_count_of_24_byte_entries_reversed', 'bb_mutant_count_of_24_byte_entries_plus_one',
        'bb_mutant_count_of_24_byte_entries_narrowed_first'],
    'pointer_at_40_byte_entry_of_array_at_8_plus_8': [
        'bb_mutant_pointer_at_32_byte_entry_plus_8', 'bb_mutant_pointer_at_40_byte_entry', 'bb_mutant_pointer_at_40_byte_entry_plus_16'],
    'stores_3_when_third_is_1_else_1': [
        'bb_mutant_stores_3_when_third_nonzero', 'bb_mutant_stores_2_when_third_is_1', 'bb_mutant_stores_3_when_whole_third_is_1'],
    'bit_5_or_6_of_byte_8': [
        'bb_mutant_bit_5_of_byte_8', 'bb_mutant_bits_5_and_6_of_byte_8', 'bb_mutant_bit_4_or_5_of_byte_8'],
    'terminates_wide_text_at_8_at_count_below_capacity_at_0x10': [
        'bb_mutant_terminates_wide_text_at_capacity', 'bb_mutant_terminates_wide_text_unless_negative',
        'bb_mutant_terminates_wide_text_with_byte'],
    'dword_0xc_of_16_byte_entry_at_0x30_of_object_at_8_or_zero': [
        'bb_mutant_dword_0x8_of_16_byte_entry', 'bb_mutant_dword_0xc_of_8_byte_entry', 'bb_mutant_dword_0xc_of_entry_unset_without_table'],
    'true_when_dword_0x1c0_at_most_1_and_qwords_0x40_and_0x10_clear': [
        'bb_mutant_idle_comparing_pending_signed', 'bb_mutant_idle_ignoring_second', 'bb_mutant_idle_testing_low_half_of_first'],
    'true_when_slot_0x18_of_second_reads_8_bytes_into_buffer_at_0x10': [
        'bb_mutant_reads_8_bytes_comparing_whole_result', 'bb_mutant_reads_8_bytes_into_0x10_itself', 'bb_mutant_reads_8_bytes_true_when_any'],
    'true_when_slot_0x18_of_second_reads_4_bytes_into_buffer_at_0x10': [
        'bb_mutant_reads_4_bytes_comparing_whole_result', 'bb_mutant_reads_4_bytes_into_0x10_itself', 'bb_mutant_reads_5_bytes_into_buffer'],
    'true_when_slot_0x18_of_second_reads_3_bytes_into_buffer_at_0x10': [
        'bb_mutant_reads_3_bytes_comparing_whole_result', 'bb_mutant_reads_3_bytes_into_0x10_itself', 'bb_mutant_reads_4_bytes_into_buffer'],
    'true_when_slot_0x18_of_second_reads_2_bytes_into_buffer_at_0x10': [
        'bb_mutant_reads_2_bytes_comparing_whole_result', 'bb_mutant_reads_2_bytes_into_0x10_itself', 'bb_mutant_reads_3_bytes_into_buffer'],
    'offset_from_base_at_0_with_high_bits_set_when_flag': [
        'bb_mutant_marked_offset_testing_whole_flag', 'bb_mutant_marked_offset_with_bit_31_only', 'bb_mutant_marked_offset_reversed'],
    'address_at_offset_0x18_of_object_at_0_when_byte_7_set': [
        'bb_mutant_located_with_signed_offset', 'bb_mutant_located_ignoring_present', 'bb_mutant_located_with_offset_at_0x14'],
    'copies_qword_of_third_to_0x40_when_set': [
        'bb_mutant_takes_value_into_0x38', 'bb_mutant_takes_value_true_without_source', 'bb_mutant_takes_low_dword_of_value'],
    'aligns_qword_0x10_past_16_byte_header_to_4': [
        'bb_mutant_aligns_past_header_to_8', 'bb_mutant_aligns_without_header', 'bb_mutant_aligns_past_8_byte_header'],
    'clears_byte_0xa1c_of_object_at_8_of_second_and_gives_1': [
        'bb_mutant_clears_byte_0xa1b_of_far_object', 'bb_mutant_sets_byte_0xa1c_of_far_object', 'bb_mutant_clears_byte_0xa1c_giving_0'],
    'steps_word_cursor_at_0_back_when_above_start_at_8': [
        'bb_mutant_steps_cursor_back_comparing_signed', 'bb_mutant_steps_cursor_back_one_byte', 'bb_mutant_steps_cursor_back_at_start_too'],
    'calls_slot_0x40_of_object_at_0x58_when_set': [
        'bb_mutant_notifies_held_at_0x58_through_slot_0x48', 'bb_mutant_notifies_held_at_0x50_through_slot_0x40', 'bb_mutant_does_nothing'],
    'sets_qword_0x1c0_of_object_at_8_to_3': [
        'bb_mutant_sets_state_at_0x1b8_to_3', 'bb_mutant_sets_state_to_2', 'bb_mutant_sets_low_dword_of_state_to_3'],
    'sets_qword_0x1c0_of_object_at_8_to_2': [
        'bb_mutant_sets_state_at_0x1b8_to_2', 'bb_mutant_sets_state_to_3', 'bb_mutant_sets_low_dword_of_state_to_2'],
    'copies_qword_0x10_to_0x1c0_of_object_at_8': [
        'bb_mutant_copies_state_to_0x1b8', 'bb_mutant_copies_low_dword_of_state', 'bb_mutant_does_nothing'],
    'copies_referenced_pointer_counting_reference_at_8': [
        'bb_mutant_shares_reference_counting_down', 'bb_mutant_shares_reference_uncounted', 'bb_mutant_shares_reference_counting_0xc'],
    'bool_at_0x10_of_24_byte_entry_at_0x10_by_signed_index': [
        'bb_mutant_flag_of_32_byte_entry', 'bb_mutant_flag_at_0xf_of_24_byte_entry', 'bb_mutant_flag_of_entry_negated_index'],
    'true_without_second_or_without_bit_2_of_byte_0x18': [
        'bb_mutant_unmarked_testing_bit_3', 'bb_mutant_unmarked_false_without_object', 'bb_mutant_marked_bit_2'],
    'bit_1_of_byte_8_unless_bit_0': [
        'bb_mutant_bit_1_of_byte_8', 'bb_mutant_bit_0_of_byte_8_unless_bit_1', 'bb_mutant_bit_1_and_bit_0_of_byte_8'],
    'byte_result_of_slot_0x28': [
        'bb_mutant_whole_result_of_slot_0x28', 'bb_mutant_signed_byte_result_of_slot_0x28', 'bb_mutant_byte_result_of_slot_0x30'],
    'copies_qwords_0x40_and_0x50_to_second_and_third': [
        'bb_mutant_copies_pair_swapped', 'bb_mutant_copies_qwords_0x40_and_0x48', 'bb_mutant_copies_low_dwords_of_pair'],
    'true_when_dword_0x50_of_object_at_8_of_third_not_positive': [
        'bb_mutant_count_at_0x50_negative', 'bb_mutant_count_at_0x50_zero', 'bb_mutant_count_at_0x4c_not_positive'],
    'calls_slot_8_of_object_at_0_when_set': [
        'bb_mutant_notifies_held_at_0_through_slot_0x10', 'bb_mutant_notifies_held_at_0_through_slot_0', 'bb_mutant_does_nothing'],
    'sets_qword_0x68_then_forwards_to_slot_0x18_with_zero': [
        'bb_mutant_remembers_and_forwards_value', 'bb_mutant_forwards_to_slot_0x18_with_zero_forgetting', 'bb_mutant_remembers_at_0x60_and_forwards'],
    'wide_text_of_string_at_0x50_by_capacity_at_0x68': [
        'bb_mutant_wide_text_at_0x50_above_8', 'bb_mutant_wide_text_at_0x50_by_length', 'bb_mutant_wide_text_at_0x50_buffer'],
    'wide_text_of_string_at_0x38_by_capacity_at_0x50': [
        'bb_mutant_wide_text_at_0x38_above_8', 'bb_mutant_wide_text_at_0x38_by_length', 'bb_mutant_wide_text_at_0x38_buffer'],
    'text_of_string_at_0x20_by_capacity_at_0x38': [
        'bb_mutant_text_at_0x20_above_16', 'bb_mutant_text_at_0x20_by_8', 'bb_mutant_text_at_0x20_buffer'],
    'points_at_offset_0x1e_of_third_from_second': [
        'bb_mutant_points_at_signed_offset_0x1e', 'bb_mutant_points_at_offset_0x1c', 'bb_mutant_points_at_offset_keeping_base'],
    'forwards_to_slot_0x68_with_fourth_0x10': [
        'bb_mutant_forwards_to_slot_0x68_with_third_0x10', 'bb_mutant_forwards_to_slot_0x68_with_fourth_8', 'bb_mutant_forwards_to_slot_0x70_with_fourth_0x10'],
    'forwards_to_slot_0x58_with_third_0x10': [
        'bb_mutant_forwards_to_slot_0x58_with_fourth_0x10', 'bb_mutant_forwards_to_slot_0x58_with_third_8', 'bb_mutant_forwards_to_slot_0x60_with_third_0x10'],
    'bit_0_of_byte_0x18_of_second_or_false': [
        'bb_mutant_bit_1_of_byte_0x18_of_second', 'bb_mutant_bit_0_of_byte_0x18_or_true', 'bb_mutant_byte_0x18_of_second_nonzero'],
    'copies_vector_at_0x10_of_second_to_first': [
        'bb_mutant_copies_vector_at_0x8', 'bb_mutant_copies_half_vector_at_0x10', 'bb_mutant_copies_vector_at_0x14'],
})
