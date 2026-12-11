# SPDX-License-Identifier: GPL-2.0-or-later
"""Synthetic cases for the FMOD output driver-count and flag callbacks."""
import struct

from harness import PAGE


DRIVER_COUNT = 'fmod_single_output_driver_count'
OUTPUT_FLAGS = 'fmod_set_output_flag_bits'
MUTANTS = {DRIVER_COUNT: ['bb_mutant_returns_zero'], OUTPUT_FLAGS: ['bb_mutant_returns_zero']}


def pointer(offset):
    return f'buf:probe+0x{offset:x}'


def driver_count_fixture(address, key, initial, position, state, third):
    probe = bytearray(0x5d if k % 2 else 0xa2 for k in range(PAGE))
    struct.pack_into('<I', probe, position, initial)
    return {'schema': 1, 'id': key, 'address': address, 'returns': 'i32',
            'args': {'rdi': state, 'rsi': pointer(position), 'rdx': third},
            'buffers': {'probe': {'size': PAGE, 'bytes': probe.hex()}}}


def driver_count_cases(address):
    """Cover store width, prior contents, output aliases and the final writable word."""
    result = []
    for initial in (0, 1, 2, 0xff, 0x100, 0x10001, 0x80000000, 0xffffffff):
        for pos in (0x40, 0x41, PAGE - 4):
            state = pointer(pos) if pos == 0x40 else 0
            third = pointer(0x90) if pos == 0x41 else 0
            result.append(driver_count_fixture(address, f'{initial:x}-{pos:x}', initial, pos, state, third))
    for initial in (0, 1, 2, 0xff):
        for alias in (False, True):
            key = f'distinct-args-{initial:x}-{int(alias)}'
            state = pointer(0x43 if alias else 0xc1)
            third = pointer(0x40 if alias else 0xd1)
            result.append(driver_count_fixture(address, key, initial, 0x41, state, third))
    return result


def output_flag_fixture(address, key, initial, position, state, second):
    probe = bytearray(b'\xa2\x5d' * (PAGE // 2))
    probe[position] = initial
    return {'schema': 1, 'id': key, 'address': address, 'returns': 'i32',
            'args': {'rdi': state, 'rsi': second, 'rdx': pointer(position)},
            'buffers': {'probe': {'size': PAGE, 'bytes': probe.hex()}}}


def output_flag_cases(address):
    """Cover every input byte, a page-end output and overlapping arguments."""
    records = []
    for initial in range(256):
        for pos in (0x40, 0x41, PAGE - 1):
            if pos != 0x41 and initial not in (0, 1, 2, 3, 4, 0x80, 0xfc, 0xff):
                continue
            records.append(output_flag_fixture(address, f'{initial:x}-{pos:x}', initial, pos,
                                   pointer(pos) if pos == 0x40 else 0,
                                   pointer(0x90) if pos == 0x41 else 0))
    for initial in (0, 1, 2, 0xff):
        for overlap in (False, True):
            records.append(output_flag_fixture(address, f'distinct-args-{initial:x}-{int(overlap)}',
                                   initial, 0x41, pointer(0x43 if overlap else 0xc1),
                                   pointer(0x40 if overlap else 0xd1)))
    return records


def cases(family, address, value):
    """Generate the selected output callback's cases for one registered address."""
    if value is None:
        if family == DRIVER_COUNT:
            return driver_count_cases(address)
        if family == OUTPUT_FLAGS:
            return output_flag_cases(address)
    raise ValueError(f'Unsupported audio family {family} or parameter {value}')
