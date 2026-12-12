#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Generate synthetic cases for both FMOD recording-driver count entries."""
import argparse
import json
from pathlib import Path
import struct


FIRST_ENTRY = '0x0111b320'
SECOND_ENTRY = '0x0111bc10'


def fixture(address, name, users, *, initial=0, status=0, callback_count=None, offset=8,
            receiver='buf:other'):
    count = bytearray([0xa5] * 32)
    struct.pack_into('<I', count, offset, initial)
    output = f'buf:count+{offset}'
    writes = [{'arg': 0, 'bytes': struct.pack('<4i', *users).hex()}]
    if callback_count is not None:
        writes.append({'addr': output, 'bytes': struct.pack('<I', callback_count).hex()})
    return {
        'schema': 1, 'address': address, 'id': name, 'returns': 'i32',
        'args': {'rdi': receiver, 'rsi': output},
        'buffers': {'count': {'size': len(count), 'bytes': count.hex()},
                    'other': {'size': 32, 'bytes': '00' * 32}},
        'imports': [{'name': 'sceUserServiceGetLoginUserIdList', 'argc': 1,
                     'ret': hex(status), 'writes': writes}],
    }


def cases(address=FIRST_ENTRY):
    """Exercise all slot masks and both directions of each status and count gate."""
    rows = []
    ids = [0, -2, 0x7fffffff, -0x80000000]
    for mask in range(16):
        users = [user if mask & (1 << index) else -1 for index, user in enumerate(ids)]
        for status in (0, 1):
            rows.append(fixture(address, f'mask-{mask:x}-status-{status}', users, status=status))
    for initial in (1, 0x100, 0x80000000, 0x7fffffff, 0xffffffff):
        rows.append(fixture(address, f'already-{initial:x}', ids, initial=initial, status=0x80960002,
                            callback_count=13))
    for status in (0x7fffffff, 0x80000000, 0x80960001, 0x80960002, 0x80960003,
                   0xffffffff, 0x100000000, 0x180960002, 0xffffffff00000001):
        rows.append(fixture(address, f'service-{status:x}', ids, status=status, callback_count=11))
    for count in (1, 0x7ffffffd, 0xfffffffe, 0xffffffff):
        rows.append(fixture(address, f'callback-count-{count:x}', [-1, 0, -1, -1],
                            callback_count=count))
    rows.extend([
        fixture(address, 'no-users-after-write', [-1] * 4, callback_count=0x12345678),
        fixture(address, 'duplicate-users', [7] * 4),
        fixture(address, 'receiver-aliases-output', ids, offset=28, receiver='buf:count+28'),
        fixture(address, 'null-receiver', ids, offset=0, receiver=0),
    ])
    return rows


def main():
    """Write one synthetic capture per case."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path)
    parser.add_argument('--address', choices=(FIRST_ENTRY, SECOND_ENTRY), default=FIRST_ENTRY)
    args = parser.parse_args()
    directory = args.directory
    directory.mkdir(parents=True, exist_ok=True)
    rows = cases(args.address)
    assert len({row['id'] for row in rows}) == len(rows)
    for row in rows:
        (directory / (row['id'] + '.json')).write_text(json.dumps(row, indent=2) + '\n')
    print(f'{len(rows)} synthetic cases')


if __name__ == '__main__':
    main()
