#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Generate cases for registering the Orbis output descriptor."""
import json
from pathlib import Path
import sys


def cases():
    """Observe the fetched descriptor, preserved output system and absent registration-ID pointer."""
    arena = bytes((i * 53 + 29) & 255 for i in range(96))
    for owner in (None, 0, 3, 32):
        for descriptor in (None, 0, 3, 32):
            for result in (0, 0x100, 0x80000001, 0xffffffff, 0xa5a5eeff00000000):
                owner_arg = '0x0' if owner is None else f'buf:arena+{owner}'
                fetched = '0x0' if descriptor is None else f'buf:arena+{descriptor}'
                register = {'address': '0x011b4f40', 'argc': 3, 'ret': hex(result)}
                observed = [{'arg': index, 'size': 8} for index, value in enumerate((owner, descriptor))
                            if value is not None]
                if observed:
                    register['argmem'] = observed
                    register['writes'] = [{'arg': view['arg'], 'offset': 1,
                                           'bytes': ('a113' if view['arg'] == 0 else 'b742')}
                                          for view in observed]
                yield {'schema': 1, 'address': '0x0111ae90',
                       'id': f'register-{owner}-{descriptor}-{result:x}', 'returns': 'i32',
                       'args': {'rdi': owner_arg, 'rsi': 'buf:arena+55', 'rdx': 'buf:arena+71'},
                       'buffers': {'arena': {'size': len(arena), 'bytes': arena.hex()}},
                       'stubs': [{'address': '0x0111aed0', 'argc': 0, 'ret': fetched,
                                  'writes': [{'addr': 'buf:arena+3', 'bytes': 'de123456'}]}, register]}


def main():
    """Write each case under its stable identifier."""
    destination = Path(sys.argv[1])
    destination.mkdir(parents=True, exist_ok=True)
    for case in cases():
        (destination / (case['id'] + '.json')).write_text(json.dumps(case, indent=2) + '\n')


if __name__ == '__main__':
    main()
