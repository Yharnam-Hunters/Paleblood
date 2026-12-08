#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Exercise publication of the Orbis output descriptor and its guarded list head."""
import json
from pathlib import Path
import sys

ADDRESS = 0x0111aed0
DESCRIPTOR = 0x0586d478
GUARD = 0x0586d5b0
LIST = DESCRIPTOR + 0x60
CLEAR_SIZE = 0x130


def cases():
    """Distinguish first-byte guards, acquisition results, and refill after each path."""
    gates = [(0, status) for status in
             (0, 1, 0x100, 0x80000000, 0xffffffff, 0x100000000, 0xaabbccdd00000100)]
    gates += [(guard, 1) for guard in (1, 0x80, 0xff, 0x100, 0x8000000000000000)]
    for guard, status in gates:
        for seed in (0x17, 0xc2):
            initial = bytes((seed + index * 31) & 255 for index in range(GUARD + 16 - (DESCRIPTOR - 8)))
            for fill in (0, 0x91):
                imports = [
                    {'name': '__cxa_guard_acquire', 'argc': 1, 'ret': hex(status),
                     'argmem': [{'arg': 0, 'size': 8}]},
                    {'name': '__cxa_guard_release', 'argc': 1,
                     'argmem': [{'arg': 0, 'offset': LIST - GUARD, 'size': 24}],
                     'writes': [{'arg': 0, 'bytes': '01'}]},
                    {'name': 'memset', 'argi': [0, 2], 'argu32': [1],
                     'argmem': [{'arg': 0, 'offset': 0x60, 'size': 24}],
                     'writes': [{'arg': 0, 'bytes': (bytes([fill]) * CLEAR_SIZE).hex()}],
                     'ret': 'buf:decoy'},
                ]
                yield {'schema': 1, 'address': f'0x{ADDRESS:08x}', 'id': f'guard-{guard:x}-{status:x}-{seed:x}-{fill:x}',
                       'returns': 'i64', 'args': {}, 'buffers': {'decoy': {'size': 8}},
                       'memory': [{'addr': hex(DESCRIPTOR - 8), 'bytes': initial.hex()},
                                  {'addr': hex(GUARD), 'bytes': guard.to_bytes(8, 'little').hex()}],
                       'imports': imports}


def main():
    """Write each case to the requested directory."""
    destination = Path(sys.argv[1])
    destination.mkdir(parents=True, exist_ok=True)
    for case in cases():
        (destination / (case['id'] + '.json')).write_text(json.dumps(case, indent=2) + '\n')


if __name__ == '__main__':
    main()
