#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Generate synthetic FMOD output initialization cases with scripted ports and allocation."""
import argparse
import itertools
import json
from pathlib import Path
import struct


OWNER = 32
PRIMARY = 0x6ac
PLAYBACK = 0x6b0
LIMIT = 0x6b4
CURSOR = 0x6b8
FRAMES = 0x6bc
STRIDE = 0x6c0
CAPACITY = 0x6c4
SECONDARY = 0x980
RATE = 0xa30
OUTPUT_WORD = 0xa40


def pointer(offset):
    return f'buf:arena+0x{offset:x}'


def write_word(offset, value):
    return {'addr': pointer(offset), 'bytes': struct.pack('<I', value).hex()}


def fixture(name, *, channels=2, frames=256, blocks=3, rate=48000, rate_offset=RATE,
            format_offset=OUTPUT_WORD, init=0, first=13, volume=0, second=19,
            allocation=0x100000100, upper=0):
    arena = bytearray([0xa5] * 0xb00)
    struct.pack_into('<I', arena, RATE, 48000)
    struct.pack_into('<I', arena, rate_offset, rate)

    def port(handle):
        return {'name': 'sceAudioOutOpen', 'argc': 6, 'ret': hex(handle), 'writes': [],
                'argi': [], 'argu32': list(range(6))}

    return {
        'schema': 1, 'id': name, 'address': '0x0111b600', 'returns': 'i32',
        'args': {'rdi': pointer(OWNER), 'rsi': '0x99999999', 'rdx': '0xffffffff',
                 'rcx': pointer(rate_offset), 'r8': hex(channels), 'r9': pointer(format_offset)},
        'stack': ['0x5555555555555555', hex(upper | frames), hex(upper | blocks)],
        'buffers': {'arena': {'size': len(arena), 'bytes': arena.hex()},
                    'services': {'size': 32, 'bytes': '22' * 32}, 'pool': {'size': 16, 'bytes': '44' * 16}},
        'memory': [{'addr': '0x056d6ae8', 'pointer': 'services'}, {'addr': 'buf:services+8', 'pointer': 'pool'}],
        'imports': [{'name': 'sceAudioOutInit', 'argc': 0, 'ret': hex(init), 'writes': []},
                    port(first),
                    {'name': 'sceAudioOutSetVolume', 'argc': 3, 'ret': hex(volume), 'writes': [],
                     'argi': [2], 'argu32': [0, 1], 'argmem': [{'arg': 2, 'size': 32}]},
                    port(second)],
        'stubs': [{'address': '0x011aaea0', 'argc': 5, 'argi': [0, 2], 'argu32': [1, 3, 4],
                   'ret': hex(allocation), 'writes': []}],
    }


def allocation_cases():
    """Inspect the owner inside the allocation call and distinguish later cursor writes."""
    for channels, blocks, allocation in itertools.product((2, 8), (0, 3, 0xffffffff), (0, 0x100000100)):
        name = f'allocate-observe-{channels}-{blocks:x}-{allocation:x}'
        row = fixture(name, channels=channels, blocks=blocks, allocation=allocation)
        row['memory'][1]['pointer'] = f'arena+0x{OWNER:x}'
        call, = row['stubs']
        call['argmem'] = [{'arg': 0, 'offset': PRIMARY, 'size': 36}, {'arg': 0, 'offset': SECONDARY, 'size': 4}]
        call['writes'] = [
            {'arg': 0, 'offset': offset, 'bytes': struct.pack('<I', value).hex()}
            for offset, value in ((PLAYBACK, 0x11223344), (LIMIT, 0x33445566),
                                  (CURSOR, 0x55667788), (STRIDE, 0x778899aa))
        ]
        yield row

    for stage in range(4):
        for name, destination, low_byte in [('service', '0x056d6ae8', '10'), ('pool', 'buf:services+8', '08')]:
            row = fixture(f'pool-reload-{stage}-{name}')
            row['buffers']['next_pool'] = {'size': 32, 'bytes': '99' * 32}
            row['memory'].append({'addr': 'buf:services+24', 'pointer': 'next_pool'})
            # Each buffer begins on a page boundary. Change only the low address byte
            # to select the adjacent service or a different position in the pool.
            row['imports'][stage]['writes'] = [{'addr': destination, 'bytes': low_byte}]
            yield row


def cases():
    """Exercise parameter gates, service errors, short-circuit reads and callback writes."""
    for channels, frames, rate in itertools.product((0, 2, 3, 8, 0x100000002), (255, 256, 257),
                                                   (47999, 48000, 48001)):
        yield fixture(f'gate-{channels:x}-{frames}-{rate}', channels=channels, frames=frames, rate=rate)
    values = {
        'init': (0, 0x8026000d, 0x8026000e, 0x8026000f, 1, 0x100000000, 0x18026000e),
        'first': (0, 1, 0x100, 0x7fffffff, 0x80000000, 0xffffffff, 0x100000000),
        'volume': (0, 1, 0x100, 0x80000000, 0x100000000),
        'second': (0, 1, 0x7fffffff, 0x80000000, 0xffffffff, 0x100000000),
        'allocation': (0, 1, 0x100000000, 0xffff123456780001),
        'blocks': (0, 1, 2, 0x200000, 0xffffffff),
    }
    for field, choices in values.items():
        for value in choices:
            yield fixture(f'{field}-{value:x}', **{field: value})
    for index, stage in enumerate(('init', 'first', 'volume', 'second')):
        for offset, value in ((RATE, 44100), (OWNER + PRIMARY, 0x80000000), (OWNER + SECONDARY, 0x12345678)):
            row = fixture(f'{stage}-store-{offset:x}')
            row['imports'][index]['writes'] = [write_word(offset, value)]
            yield row
    for value in (0, 1, 0x10000, 0x80000000, 0xffffffff):
        row = fixture(f'alloc-stride-{value:x}')
        row['stubs'][0]['writes'] = [write_word(OWNER + STRIDE, value)]
        yield row
    for offset in (RATE, OWNER + PRIMARY, OWNER + FRAMES, OWNER + SECONDARY):
        yield fixture(f'alias-format-{offset:x}', format_offset=offset)
    for offset in (PRIMARY, SECONDARY, FRAMES, STRIDE, CAPACITY):
        yield fixture(f'rate-from-owner-{offset:x}', rate_offset=OWNER + offset)
    for channels, blocks in itertools.product((2, 8), (0, 1, 0x80000, 0x80001, 0xffffffff)):
        yield fixture(f'wrap-{channels}-{blocks:x}', channels=channels, blocks=blocks, upper=0xabcdefab00000000)
    for label, options, null_args in (
        ('invalid-channels', {'channels': 3}, ('rdi', 'rcx', 'r9')),
        ('invalid-frames', {'frames': 255}, ('rdi', 'rcx', 'r9')),
        ('invalid-rate', {'rate': 47999}, ('rdi', 'r9')),
        ('init-error', {'init': 0x8026000d}, ('rdi',)),
    ):
        row = fixture(label, **options)
        row['args'].update(dict.fromkeys(null_args, '0x0'))
        yield row
    yield from allocation_cases()


def main():
    """Write one synthetic comparison input per case."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path)
    directory = parser.parse_args().directory
    directory.mkdir(parents=True, exist_ok=True)
    seen = set()
    for row in cases():
        assert row['id'] not in seen
        seen.add(row['id'])
        (directory / (row['id'] + '.json')).write_text(json.dumps(row, indent=2) + '\n')
    print(f'{len(seen)} synthetic FMOD initialization cases')


if __name__ == '__main__':
    main()
