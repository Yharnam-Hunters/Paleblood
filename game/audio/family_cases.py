# SPDX-License-Identifier: GPL-2.0-or-later
"""Synthetic cases for the FMOD output driver-count family."""
import struct

from harness import PAGE


FAMILY = 'fmod_single_output_driver_count'
MUTANTS = {FAMILY: ['bb_mutant_returns_zero']}


def pointer(offset):
    return f'buf:probe+0x{offset:x}'


def fixture(address, key, initial, position, state, third):
    probe = bytearray(0x5d if k % 2 else 0xa2 for k in range(PAGE))
    struct.pack_into('<I', probe, position, initial)
    return {'schema': 1, 'id': key, 'address': address, 'returns': 'i32',
            'args': {'rdi': state, 'rsi': pointer(position), 'rdx': third},
            'buffers': {'probe': {'size': PAGE, 'bytes': probe.hex()}}}


def cases(family, address, value):
    """Cover store width, prior contents, output aliases and the final writable word."""
    if family != FAMILY or value is not None:
        raise ValueError(f'Unsupported audio family {family} or parameter {value}')
    result = []
    for initial in (0, 1, 2, 0xff, 0x100, 0x10001, 0x80000000, 0xffffffff):
        for pos in (0x40, 0x41, PAGE - 4):
            state = pointer(pos) if pos == 0x40 else 0
            third = pointer(0x90) if pos == 0x41 else 0
            result.append(fixture(address, f'{initial:x}-{pos:x}', initial, pos, state, third))
    for initial in (0, 1, 2, 0xff):
        for alias in (False, True):
            key = f'distinct-args-{initial:x}-{int(alias)}'
            state = pointer(0x43 if alias else 0xc1)
            third = pointer(0x40 if alias else 0xd1)
            result.append(fixture(address, key, initial, 0x41, state, third))
    return result
