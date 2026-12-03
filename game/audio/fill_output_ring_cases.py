#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Synthetic FMOD output-ring mixer inputs. Usage: fill_output_ring_cases.py OUT_DIR."""
from dataclasses import asdict, dataclass, field
import json
from pathlib import Path
import struct
import sys

U32 = 0xffffffff


FIELDS = {'service': 0x60, 'limit': 0x6b4, 'cursor': 0x6b8, 'count': 0x6bc,
          'step': 0x6c0, 'capacity': 0x6c4, 'samples': 0x6c8}
ADDRESSES = {'begin': '0x01118770', 'prepare': '0x01119890', 'mix': '0x011b0950',
             'submit': '0x01119b00', 'finish': '0x01118790'}
ARENA_BYTES = 0x6500


@dataclass
class Ring:
    service: int = 0x1000
    cursor: int = 2
    limit: int = 9
    count: int = 256
    step: int = 7
    capacity: int = 31
    samples: int = 0x5000


@dataclass
class Scenario:
    name: str
    ring: Ring = field(default_factory=Ring)
    # (call name, zero-based occurrence) -> (64-bit result, owner field writes)
    responses: dict = field(default_factory=dict)


def integer(value):
    return struct.pack('<I', value).hex()


def preset(field, value):
    dst = {'addr': 'buf:arena+' + hex(FIELDS[field])}
    if field == 'service' or (field == 'samples' and value in (0x5000, 0x5800)):
        dst['pointer'] = 'arena+' + hex(value)
    elif field == 'samples':
        dst['bytes'] = struct.pack('<Q', value).hex()
    else:
        dst['bytes'] = integer(value)
    return dst


def fixture(row):
    """Script up to three complete iterations, with an observable error on a fourth."""
    stubs = []
    for stage, address in ADDRESSES.items():
        repeat = 2 if stage in ('begin', 'finish') else 4
        for index in range(repeat):
            result, changes = row.responses.get((stage, index), (0, {}))
            # Each callback stays observable on a wrong path, including an unexpected iteration.
            if stage in ('prepare', 'mix', 'submit') and index == 3:
                result = 0xfeed0100
            entry = {'address': address, 'ret': hex(result),
                     'argc': {'begin': 1, 'prepare': 1, 'mix': 3, 'submit': 0, 'finish': 2}[stage]}
            if stage == 'mix':
                entry.update(argi=[0, 1], argu32=[2],
                             argmem=[{'arg': 0, 'offset': FIELDS['limit'], 'size': 12}])
            elif stage == 'finish':
                entry.update(argi=[0], argu32=[1])
            if changes:
                entry['writes'] = [preset(field, value) for field, value in changes.items()]
            stubs.append(entry)
    return {'schema': 1, 'address': '0x0111ba60', 'id': row.name, 'returns': 'i32',
            'args': {'rdi': 'buf:arena'}, 'buffers': {'arena': {'size': ARENA_BYTES}},
            'memory': [preset(key, value) for key, value in asdict(row.ring).items()], 'stubs': stubs}


def scenarios():
    """Exercise early returns, ring arithmetic and changes made by each callback."""
    for value in (0, 1, 0xff, 0x100, 0x80000000, U32):
        yield Scenario(f'empty-{value:x}', Ring(cursor=value, limit=value, capacity=0))
    for stage in ('begin', 'prepare', 'mix', 'submit', 'finish'):
        for status in (0, 1, 0x100, 0x80000000, U32, 0x1234567800000000, 0xabcdef0180000001):
            yield Scenario(f'{stage}-status-{status:x}', responses={(stage, 0): (status, {})})
    for stage in ('prepare', 'mix', 'submit'):
        for iteration in (0, 1, 2):
            for status in (1, 0xff00, 0xffffffff):
                yield Scenario(f'{stage}-error-after-{iteration}-{status:x}', Ring(limit=23),
                               {(stage, iteration): (status, {'count': 0xfedcba98})})
        yield Scenario(f'{stage}-error-zero-capacity', Ring(capacity=0),
                       {(stage, 0): (0x80000000, {})})
    for cursor, step, capacity in ((0xfffffffe, 5, 7), (0xffffffff, 1, 0xffffffff),
                                    (17, 0xffffffff, 7), (3, 3, 5), (5, 19, 31),
                                    (0x80000000, 0x80000007, 0x80000001), (1, 8, 1),
                                    (0x7fffffff, 0x7fffffff, 0x80000001)):
        limit = ((cursor + step) & U32) % capacity
        assert limit != cursor
        yield Scenario(f'wrap-{cursor:x}-{step:x}-{capacity:x}',
                       Ring(cursor=cursor, limit=limit, step=step, capacity=capacity, samples=0x1100000000))
    for stage in ('begin', 'prepare', 'mix', 'submit'):
        for field_name, value in (('service', 0x2800), ('samples', 0x5800), ('cursor', 5),
                                  ('limit', 16), ('step', 14), ('capacity', 8), ('count', 0xff123456)):
            # Terminate the second iteration if changes make the original limit unreachable.
            writes = {(stage, 0): (0, {field_name: value}), ('prepare', 1): (0x900, {})}
            yield Scenario(f'{stage}-rewrites-{field_name}', responses=writes)
    for stage in ('begin', 'prepare', 'mix', 'submit'):
        yield Scenario(f'{stage}-redirect-all', responses={
            (stage, 0): (0, {'service': 0x2800, 'samples': 0x5800, 'cursor': 17,
                             'limit': 1, 'count': 23, 'step': 0xffffffff, 'capacity': 5})})
    yield Scenario('begin-satisfies-limit', Ring(capacity=0), {('begin', 0): (U32, {'limit': 2})})
    yield Scenario('begin-opens-empty-ring', Ring(limit=2), {('begin', 0): (U32, {'limit': 9})})
    yield Scenario('finish-overwrites-producer', responses={('finish', 0): (0xaa, {'cursor': 0x42800001})})
    yield Scenario('new-service-next-iteration', Ring(limit=23), {
        ('submit', 0): (0, {'service': 0x2800}),
        ('mix', 1): (0, {'service': 0x1000, 'count': 512, 'samples': 0x5800}),
        ('submit', 2): (0, {'service': 0x2800})})
    yield Scenario('associate-service-with-finish', Ring(limit=2), {
        ('begin', 0): (0, {'service': 0x2800})})
    yield Scenario('same-buffer-position-next-iteration', Ring(step=0), {
        ('prepare', 1): (0x100, {})})
    for base in (0, 0x1100000000, 0xfffffffffffffff0):
        for cursor in (0, 0x80, 0x80000000, 0xffffffff):
            yield Scenario(f'address-{base:x}-{cursor:x}', Ring(samples=base, cursor=cursor, limit=42),
                           {('mix', 0): (0x100, {})})


def additional_inputs():
    """Observe aliased fields, publication order and calls through the original timing entry."""
    for status in (0, 0x21):
        for tick in (0, 0x11223344, 0xffffffff):
            row = Scenario('nested-begin-%x-%x' % (status, tick))
            case = fixture(row)
            case['stubs'] = [entry for entry in case['stubs'] if entry['address'] != ADDRESSES['begin']]
            clock = {'address': '0x0111a760', 'argc': 1, 'ret': hex(status)}
            if not status:
                clock['writes'] = [{'arg': 0, 'bytes': integer(tick)}]
            case['stubs'].append(clock)
            base = row.ring.service + 0xc40
            case['memory'].append({'addr': 'buf:arena+' + hex(base), 'bytes': integer(0xcafebabe)})
            case['memory'].append({'addr': 'buf:arena+' + hex(base+0x34), 'bytes': 'aa'})
            yield case
    for field, changed in (('cursor', 17), ('count', 0x80000000), ('limit', 9), ('step', 0x111)):
        row = Scenario('sample-alias-' + field, Ring(), {('mix', 0): (0, {field: changed}),
                                                         ('prepare', 1): (0xa01, {})})
        case = fixture(row)
        sample_slot = next(m for m in case['memory'] if m['addr'] == 'buf:arena+' + hex(FIELDS['samples']))
        sample_slot['pointer'] = 'arena+' + hex(FIELDS[field] - row.ring.cursor)
        mix = next(s for s in case['stubs'] if s['address'] == ADDRESSES['mix'])
        mix['argmem'].append({'arg': 1, 'size': 4})
        mix['writes'] = [{'arg': 1, 'bytes': integer(changed)}]
        yield case
    for from_service in ('prepare','finish'):
        row = Scenario('cursor-observed-at-' + from_service, Ring(service=0, limit=16))
        case = fixture(row)
        subtract = 0xc40 if from_service == 'finish' else 0
        for entry in case['stubs']:
            if entry['address'] == ADDRESSES[from_service]:
                entry['argmem'] = [{'arg': 0, 'offset': FIELDS['cursor'] - subtract, 'size': 4}]
        yield case


def cases():
    """Yield each complete input for the mixer entry."""
    for scenario in scenarios():
        yield fixture(scenario)
    yield from additional_inputs()


def main():
    """Write the synthetic mixer inputs to the requested directory."""
    directory = Path(sys.argv[1])
    directory.mkdir(parents=True, exist_ok=True)
    seen = set()
    for row in cases():
        name = row['id']
        assert name not in seen, name
        seen.add(name)
        (directory / (name + '.json')).write_text(json.dumps(row, indent=2) + '\n')
    print(f'Wrote {len(seen)} synthetic mixer cases.')


if __name__ == '__main__':
    main()
