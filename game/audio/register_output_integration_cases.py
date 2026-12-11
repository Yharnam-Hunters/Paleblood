#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Generate integration cases for the FMOD Orbis output registration caller."""
import argparse
import json
from pathlib import Path
import struct
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from harness import SANDBOX  # noqa: E402

ADDRESS = "0x0111ae90"
DESCRIPTOR = 0x0586d478
GUARD = 0x0586d5b0
LIST = DESCRIPTOR + 0x60
CLEAR_SIZE = 0x130


def descriptor_setups():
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
                yield {'schema': 1, 'address': ADDRESS, 'id': f'guard-{guard:x}-{status:x}-{seed:x}-{fill:x}',
                       'returns': 'i32', 'args': {}, 'buffers': {'decoy': {'size': 8}},
                       'memory': [{'addr': hex(DESCRIPTOR - 8), 'bytes': initial.hex()},
                                  {'addr': hex(GUARD), 'bytes': guard.to_bytes(8, 'little').hex()}],
                       'imports': imports}


def published_descriptor_cases():
    """Read the complete descriptor through the registration routine's second argument."""
    systems = ('0x0', 'buf:decoy', f'guest:{DESCRIPTOR:#x}')
    statuses = (0, 0x100, 0x80000000, 0xffffffff, 0x8765432100000001)
    for index, case in enumerate(descriptor_setups()):
        case['args'] = {'rdi': systems[index % len(systems)]}
        case['stubs'] = [{'address': '0x011b4f40', 'argc': 3, 'ret': hex(statuses[index % len(statuses)]),
                          'argmem': [{'arg': 1, 'size': 0x138}]}]
        yield case


# Existing list member, allocation success, and the next ID supplied by the system.
REGISTRATION_SCENARIOS = {
    'guard-0-0-17-0': (False, False, 0),
    'guard-0-1-17-91': (True, True, 1),
    'guard-0-1-c2-91': (False, True, 0xff),
    'guard-0-80000000-c2-0': (True, False, 0x80000000),
    'guard-0-ffffffff-c2-91': (False, True, 0xfffffffe),
    'guard-0-aabbccdd00000100-c2-91': (True, True, 0xffffffff),
    'guard-80-1-17-0': (False, False, 0),
    'guard-ff-1-17-0': (True, True, 1),
    'guard-100-1-17-0': (False, True, 0xff),
    'guard-100-1-c2-91': (True, False, 0x80000000),
    'guard-8000000000000000-1-17-91': (False, True, 0xfffffffe),
    'guard-8000000000000000-1-c2-91': (True, True, 0xffffffff),
}


def registration_list_cases():
    """Run both real callees with a synthetic list and an allocator that can fail."""
    owner, previous, entry, service = 0x20, 0x500, 0x600, 0x800
    head = owner + 0x348
    for case in descriptor_setups():
        if case['id'] not in REGISTRATION_SCENARIOS:
            continue
        existing, allocated, next_id = REGISTRATION_SCENARIOS[case['id']]
        arena = bytearray([0x95]) * 0x850
        neighbor = previous if existing else head
        for offset, target in ((head, neighbor), (head + 8, neighbor), (previous, head),
                               (previous + 8, head), (service + 8, service + 16)):
            struct.pack_into('<Q', arena, offset, SANDBOX + target)
        struct.pack_into('<I', arena, owner + 0x428, next_id)
        case['buffers']['arena'] = {'size': len(arena), 'bytes': arena.hex()}
        case['memory'].append({'addr': '0x056d6ae8', 'pointer': f'arena+{service}'})
        case['args'] = {'rdi': f'buf:arena+{owner:#x}', 'rdx': f'buf:arena+{service + 24:#x}'}
        case['stubs'] = [{'address': '0x011aaea0', 'argc': 5, 'argi': [0, 2], 'argu32': [1, 3, 4],
                          'ret': f'buf:arena+{entry:#x}' if allocated else 0}]
        yield case


def main():
    """Write one independently executable group of synthetic integration cases."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('group', choices=('publish', 'chain'))
    parser.add_argument('directory', type=Path)
    args = parser.parse_args()
    args.directory.mkdir(parents=True, exist_ok=True)
    factory = published_descriptor_cases if args.group == 'publish' else registration_list_cases
    for case in factory():
        (args.directory / (case['id'] + '.json')).write_text(json.dumps(case, indent=2) + '\n')


if __name__ == '__main__':
    main()
