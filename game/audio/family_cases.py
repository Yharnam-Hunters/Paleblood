# SPDX-License-Identifier: GPL-2.0-or-later
"""Cases for the FMOD output callback that sets bits 2 through 7 in a byte."""
from harness import PAGE


FAMILY = 'fmod_set_output_flag_bits'
MUTANTS = {FAMILY: ['bb_mutant_returns_zero']}


def pointer(offset):
    return f'buf:probe+0x{offset:x}'


def fixture(address, key, initial, position, state, second):
    probe = bytearray(b'\xa2\x5d' * (PAGE // 2))
    probe[position] = initial
    return {'schema': 1, 'id': key, 'address': address, 'returns': 'i32',
            'args': {'rdi': state, 'rsi': second, 'rdx': pointer(position)},
            'buffers': {'probe': {'size': PAGE, 'bytes': probe.hex()}}}


def cases(family, address, value):
    """Cover every input byte, a page-end output and overlapping arguments."""
    if family != FAMILY or value is not None:
        raise ValueError(f'Unsupported audio family {family} or parameter {value}')
    records = []
    for initial in range(256):
        for pos in (0x40, 0x41, PAGE - 1):
            if pos != 0x41 and initial not in (0, 1, 2, 3, 4, 0x80, 0xfc, 0xff):
                continue
            records.append(fixture(address, f'{initial:x}-{pos:x}', initial, pos,
                                   pointer(pos) if pos == 0x40 else 0,
                                   pointer(0x90) if pos == 0x41 else 0))
    for initial in (0, 1, 2, 0xff):
        for overlap in (False, True):
            records.append(fixture(address, f'distinct-args-{initial:x}-{int(overlap)}',
                                   initial, 0x41, pointer(0x43 if overlap else 0xc1),
                                   pointer(0x40 if overlap else 0xd1)))
    return records
