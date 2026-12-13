# SPDX-License-Identifier: GPL-2.0-or-later
"""Synthetic cases for the FMOD output callbacks and plug-in manager accessors."""
import struct

from harness import PAGE, SANDBOX


DRIVER_COUNT = 'fmod_single_output_driver_count'
OUTPUT_FLAGS = 'fmod_set_output_flag_bits'
SET_SYSTEM = 'fmod_set_plugin_manager_system'
GET_SYSTEM = 'fmod_get_plugin_manager_system'
MUTANTS = {name: ['bb_mutant_returns_zero'] for name in (DRIVER_COUNT, OUTPUT_FLAGS, SET_SYSTEM, GET_SYSTEM)}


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


def manager_system_cases(address, getter):
    """Check all pointer bytes, unaligned managers, overlapping copies and a page-end field."""
    owner_offset = 0x420
    result = []
    for manager in (0x20, 0x21, PAGE - owner_offset - 8):
        field = manager + owner_offset
        for stored in (0, 1, 0x80000000, 0x100000000, 0x7fff12003400, 0x8000000000000001,
                       0xffffffffffffffff, SANDBOX + 0x5a0):
            probe = bytearray((i * 37 + i // 4 * 17 + 0x73) & 255 for i in range(PAGE))
            if getter:
                struct.pack_into('<Q', probe, field, stored)
                outputs = [out for out in (0x688, 0x689, field - 1, field, field + 1) if out + 8 <= PAGE]
            else:
                outputs = [None]
            for out in outputs:
                key = f'{manager:x}-{stored:x}-{out}'
                second = pointer(out) if getter else hex(stored)
                result.append({'schema': 1, 'id': key, 'address': address, 'returns': 'i32',
                               'args': {'rdi': pointer(manager), 'rsi': second},
                               'buffers': {'probe': {'size': PAGE, 'bytes': probe.hex()}}})
    return result


def cases(family, address, value):
    """Generate the selected audio family's cases for one registered address."""
    if value is None:
        if family == DRIVER_COUNT:
            return driver_count_cases(address)
        if family == OUTPUT_FLAGS:
            return output_flag_cases(address)
        if family in (SET_SYSTEM, GET_SYSTEM):
            return manager_system_cases(address, family == GET_SYSTEM)
    raise ValueError(f'Unsupported audio family {family} or parameter {value}')
