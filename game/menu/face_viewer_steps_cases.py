#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Edge cases for four steps of the generated face's viewer (game/menu/face_viewer_steps.cpp), for
tools/verify.py run.

usage: BB_ELF=eboot.elf face_viewer_steps_cases.py OUT_DIR init_load|wait_load|wait_construct|wait_release

The step object is an invented buffer filled with a pattern, so a field written by mistake shows. The
step count (0x01d80510), the slot reset (0x0137ebc0), the file request (0x01822a80), the model's and
the animation's constructors (0x020a16c0, 0x01daa5b0), the two calls that connect a model (0x02170940,
0x02170af0), the fatal error report (0x024b55b0), SprjFile's release slot and the two heaps' allocate
slots are scripted stubs, compared in order with their arguments. SprjFile (0x0593b118), the two heaps
(0x05940408, 0x05940458) and the model settings (0x05983510) are set per case.

init_load: SprjFile there or missing before each of the five requests, what the requests answer.
wait_load: the pending slot null or not. wait_construct: which sources and parts exist, every pointer
on the way to a part's model null, the animation file, both allocations failing. wait_release: which
files are held, SprjFile missing. All of them: stubs that write what the step reads or writes after
the call.

The entry of each part is a number in the image's read-only data (0x04b34230), which a case cannot
write: this script reads the nine numbers from the ELF to lay out the sources' tables, and stores none
of them here. Every other entry leads to a decoy model, so a wrong entry shows as a wrong model.

Not cased, because the original faults: SprjFile still missing after the report when a file is
released, a part's file without content, and a source that goes away between two of its parts.

Every case also scripts spare calls per callee, so a call that should not happen is recorded instead
of running the real function. Generated fixtures, not inputs recorded in a game run.
"""
import json
import os
import struct
import sys

ADDRESSES = {'init_load': '0x01d7c460', 'wait_load': '0x01d7c5f0', 'wait_construct': '0x01d7c640',
             'wait_release': '0x01d7d9d0'}

COUNT, RESET, REQUEST = '0x01d80510', '0x0137ebc0', '0x01822a80'
MODEL_CONSTRUCT, ANIMATION_CONSTRUCT = '0x020a16c0', '0x01daa5b0'
CONNECT, CONNECT_ANIMATED = '0x02170940', '0x02170af0'
FATAL = '0x024b55b0'
SPRJ_FILE, RESOURCE_HEAP, ANIMATION_HEAP, SETTINGS = '0x0593b118', '0x05940408', '0x05940458', '0x05983510'
STACK_GUARD_SLOT = '0x057e3be0'   # the import slot that points at the stack guard
# Invented slot targets.
RELEASE, ALLOCATE_MODEL, ALLOCATE_ANIMATION = '0x00500100', '0x00500200', '0x00500300'
RELEASE_SLOT, ALLOCATE_SLOT = 0x30, 0x58   # places in the vtables

# The step object.
STEP_SIZE = 0x3c8
DONE, PENDING, FILES, LAST_FILE, MODELS, ANIMATIONS = 0x60, 0x220, 0x238, 0x280, 0x288, 0x318
SOURCES, UNKNOWN_3B8, DEBUG_MENU = 0x3a8, 0x3b8, 0x3c0
SOURCE_COUNT, PART_COUNT, REQUEST_COUNT = 2, 9, 5
POINTER = 8

# The objects on the way to a part's model, and the built ones.
SOURCE_SIZE, SOURCE_ENTRIES = 0x10, 0x8
ENTRY_SIZE, ENTRY_FILE = 0x58, 0x38
FILE_SIZE, FILE_CONTENT = 0x90, 0x88
CONTENT_SIZE, CONTENT_MODEL, CONTENT_ANIMATION = 0xd0, 0x88, 0xc8
RESOURCE_SIZE, RESOURCE_MODELS = 0x70, 0x68
MODEL_SIZE, MODEL_10, MODEL_20 = 0x120, 0x10, 0x20
ANIMATION_SIZE, ANIMATION_C0 = 0xf0, 0xc0
TARGET = 0x10   # an object that is only passed on
SETTINGS_SIZE = 14
SETTINGS_FIRST_BYTE = 0xb0   # the invented settings count up from it
ENTRIES_AFTER_LAST = 2       # decoy entries past the last one a part uses

# What each place of the 'others' buffer stands in for, when a case stores something else there.
STAND_INS = ('anything', 'model_10', 'model_20', 'animation_file', 'held_model_10', 'held_model_20',
             'held_animation_c0', 'debug_menu', 'unknown_3b8')

PART_ENTRIES = 0x04b34230
IMAGE_BASE = 0x00400000
PT_LOAD = 1
# Places in the ELF header: where the program headers are, and their size followed by their count.
ELF_PROGRAM_HEADERS, ELF_PROGRAM_HEADER_SIZE = 0x20, 0x36

FIRST, MIDDLE, LAST = 0, PART_COUNT // 2, PART_COUNT - 1


def part_entries():
    """The nine entry numbers, from the image."""
    path = os.environ.get('BB_ELF')
    if not path:
        raise SystemExit('wait_construct reads the part entries from the image: set BB_ELF')
    with open(path, 'rb') as f:
        elf = f.read()
    headers, = struct.unpack_from('<Q', elf, ELF_PROGRAM_HEADERS)
    size, count = struct.unpack_from('<HH', elf, ELF_PROGRAM_HEADER_SIZE)
    wanted = PART_ENTRIES - IMAGE_BASE
    for i in range(count):
        kind, _, offset, address, _, length = struct.unpack_from('<IIQQQQ', elf, headers + i * size)
        if kind == PT_LOAD and address <= wanted < address + length:
            return struct.unpack_from(f'<{PART_COUNT}I', elf, offset + wanted - address)
    raise SystemExit('the part entries are not in the image')


def q(v):
    return struct.pack('<Q', v).hex()


def point(addr, target):
    """A write of a pointer, for a memory preset or a stub; None is null."""
    return {'addr': addr, 'bytes': q(0)} if target is None else {'addr': addr, 'pointer': target}


def field(offset, target):
    return point(f'buf:step+{offset:#x}', target)


def slot(table, source, part):
    return table + (source * PART_COUNT + part) * POINTER


def at(buffer, index, size, offset=0):
    return f'{buffer}+{index * size + offset:#x}'


def stand_in(name):
    return at('others', STAND_INS.index(name), TARGET)


CLEAR_DONE = {'addr': f'buf:step+{DONE:#x}', 'bytes': '00'}


class Case:
    spares = 2   # extra calls scripted for each callee

    def __init__(self, variant, cid, sprj='sprj_a'):
        self.buffers = {'step': {'size': STEP_SIZE, 'bytes': 'a7' * STEP_SIZE}}
        self.memory = []
        self.stubs = []
        self.data = {'schema': 1, 'address': ADDRESSES[variant], 'id': cid, 'returns': 'void',
                     'args': {'rdi': 'buf:step'}, 'imports': []}
        self.buffer('others', 0x10 * TARGET, '61')   # what stubs store in place of something else
        self.buffer('sprj_vtable', RELEASE_SLOT + POINTER, 'e7')
        self.memory.append({'addr': f'buf:sprj_vtable+{RELEASE_SLOT:#x}', 'guest': RELEASE})
        for name in ('sprj_a', 'sprj_b'):
            self.buffer(name, 0x10, '42')
            self.memory.append(point(f'buf:{name}', 'sprj_vtable'))
        self.memory.append(point(SPRJ_FILE, sprj))

    def buffer(self, name, size, fill):
        self.buffers[name] = {'size': size, 'bytes': fill * size}

    def call(self, address, argc, writes=(), ret=0, **more):
        self.stubs.append({'address': address, 'argc': argc, 'ret': ret, 'writes': list(writes), **more})

    def count(self, writes=()):
        self.call(COUNT, 1, writes)

    def report(self, writes=()):
        self.call(FATAL, 4, writes)

    def finish(self, *spares):
        """spares: for each callee the step uses, the arguments of its extra calls."""
        for spare in ((COUNT, 1), (FATAL, 4), *spares):
            address, argc, *ret = spare
            for _ in range(self.spares):
                self.call(address, argc, ret=ret[0] if ret else 0)
        return {**self.data, 'buffers': self.buffers, 'memory': self.memory, 'stubs': self.stubs}


# ---- init_load -----------------------------------------------------------------------------------

def init_case(cid, sprj='sprj_a', reset_writes=(), request_writes=None, reports=(), answers=None, count_writes=()):
    """request_writes: {request: what its stub stores}. reports: what each report's stub stores.
    answers: {request: answer} for the ones that do not answer their own file."""
    c = Case('init_load', cid, sprj)
    c.buffer('files', REQUEST_COUNT * TARGET, '51')
    c.call(RESET, 1, reset_writes)
    for writes in reports:
        c.report(writes)
    for i in range(REQUEST_COUNT):
        c.call(REQUEST, 3, (request_writes or {}).get(i, ()), (answers or {}).get(i, 'buf:' + at('files', i, TARGET)))
    c.count(count_writes)
    return c.finish((RESET, 1), (REQUEST, 3))


def init_cases():
    found, missing = point(SPRJ_FILE, 'sprj_b'), point(SPRJ_FILE, None)
    out = [init_case('present'),
           init_case('missing_throughout', sprj=None, reports=[()] * REQUEST_COUNT),
           init_case('reset_switches_sprj', reset_writes=[found]),
           init_case('reset_stores_sprj', sprj=None, reset_writes=[found]),
           init_case('reset_writes_files', reset_writes=[field(FILES + i * POINTER, 'others') for i in range(PART_COUNT)]),
           init_case('count_writes_done', count_writes=[CLEAR_DONE]),
           init_case('count_writes_file', count_writes=[field(FILES, 'others')])]
    for i in range(REQUEST_COUNT):
        # What runs just before request i: the reset, or the request before.
        before = {'reset_writes': [missing]} if i == 0 else {'request_writes': {i - 1: [missing]}}
        out += [init_case(f'missing_before_{i}_then_stored', reports=[[found]], **before),
                init_case(f'missing_before_{i}_stays', reports=[()] * (REQUEST_COUNT - i), **before),
                init_case(f'request_{i}_answers_null', answers={i: 0}),
                init_case(f'request_{i}_switches_sprj', request_writes={i: [found]}),
                init_case(f'request_{i}_writes_its_file', request_writes={i: [field(FILES + i * POINTER, 'others')]})]
    return out


# ---- wait_load -----------------------------------------------------------------------------------

def wait_load_case(cid, pending, count_writes=()):
    c = Case('wait_load', cid)
    c.memory.append({'addr': f'buf:step+{PENDING:#x}', 'bytes': q(pending)})
    c.count(count_writes)
    return c.finish()


def wait_load_cases():
    return [wait_load_case('pending_none', 0),
            wait_load_case('pending', 0x1000),
            wait_load_case('pending_low_bit', 1),
            wait_load_case('pending_high_half', 1 << 32),
            wait_load_case('pending_top_bit', 1 << 63),
            wait_load_case('count_writes_done', 0, [CLEAR_DONE]),
            wait_load_case('count_stores_pending', 0, [field(PENDING, 'others')])]


# ---- wait_construct ------------------------------------------------------------------------------

class Viewer(Case):
    """parts: the (source, part) pairs that have a model; the others have an entry without a file.
    animated: the parts whose own file has an animation; plain: those whose file has none. The rest
    have no file."""
    spares = SOURCE_COUNT * PART_COUNT   # as many as a step that builds every part it should skip would make

    def __init__(self, cid, parts, animated=(), plain=(), sources=(0, 1)):
        super().__init__('wait_construct', cid)
        entries = part_entries()
        entry_count = max(entries) + ENTRIES_AFTER_LAST
        self.built_models = self.built_animations = 0
        self.buffer('guard', 0x10, '5a')
        self.memory.append(point(STACK_GUARD_SLOT, 'guard'))
        settings = bytes(SETTINGS_FIRST_BYTE + i for i in range(SETTINGS_SIZE))
        self.memory.append({'addr': SETTINGS, 'bytes': settings.hex()})
        for kind, address, target in (('model', RESOURCE_HEAP, ALLOCATE_MODEL),
                                      ('animation', ANIMATION_HEAP, ALLOCATE_ANIMATION)):
            self.buffer(f'{kind}_heap_vtable', ALLOCATE_SLOT + POINTER, 'e8')
            self.memory.append({'addr': f'buf:{kind}_heap_vtable+{ALLOCATE_SLOT:#x}', 'guest': target})
            for name in (f'{kind}_heap_a', f'{kind}_heap_b'):
                self.buffer(name, 0x10, '43')
                self.memory.append(point(f'buf:{name}', f'{kind}_heap_vtable'))
            self.memory.append(point(address, f'{kind}_heap_a'))
        self.chain('decoy', 1)
        # A third source takes the place of another in some cases: all its parts have models.
        for source in (*range(SOURCE_COUNT), 'other'):
            self.buffer(f'source_{source}', SOURCE_SIZE, '44')
            self.buffer(f'entries_{source}', entry_count * ENTRY_SIZE, '45')
            self.memory.append(point(f'buf:source_{source}+{SOURCE_ENTRIES:#x}', f'entries_{source}'))
            self.memory += [point('buf:' + at(f'entries_{source}', i, ENTRY_SIZE, ENTRY_FILE), 'decoy_files')
                            for i in range(entry_count) if i not in entries]
            self.chain(f'source_{source}', PART_COUNT)
            for part, entry in enumerate(entries):
                there = source == 'other' or (source, part) in parts
                self.memory.append(point('buf:' + at(f'entries_{source}', entry, ENTRY_SIZE, ENTRY_FILE),
                                         at(f'source_{source}_files', part, FILE_SIZE) if there else None))
        self.memory += [field(SOURCES + i * POINTER, f'source_{i}' if i in sources else None)
                        for i in range(SOURCE_COUNT)]
        # The parts' own files.
        self.chain('part', PART_COUNT)
        for part in range(PART_COUNT):
            self.memory += [field(FILES + part * POINTER,
                                  at('part_files', part, FILE_SIZE) if part in animated or part in plain else None),
                            point('buf:' + at('part_contents', part, CONTENT_SIZE, CONTENT_ANIMATION),
                                  at('animation_files', part, TARGET) if part in animated else None)]
        self.buffer('animation_files', PART_COUNT * TARGET, '46')
        self.buffer('debug_menu', TARGET, '47')
        self.buffer('unknown_3b8', TARGET, '48')
        self.memory += [field(DEBUG_MENU, 'debug_menu'), field(UNKNOWN_3B8, 'unknown_3b8')]
        # Nothing built yet.
        self.memory.append({'addr': f'buf:step+{MODELS:#x}', 'bytes': q(0) * 2 * SOURCE_COUNT * PART_COUNT})
        # Room for every built object and the spare ones; what the constructors store there is named
        # after the object it is in.
        total = SOURCE_COUNT * PART_COUNT + self.spares
        self.buffer('new_models', total * MODEL_SIZE, '49')
        self.buffer('new_animations', total * ANIMATION_SIZE, '4a')
        for name in ('model_10', 'model_20', 'animation_c0'):
            self.buffer(name, total * TARGET, '4b')
        # One of each from before the step.
        self.buffer('held_model', MODEL_SIZE, '4c')
        self.buffer('held_animation', ANIMATION_SIZE, '4d')
        self.memory += [point(f'buf:held_model+{MODEL_10:#x}', stand_in('held_model_10')),
                        point(f'buf:held_model+{MODEL_20:#x}', stand_in('held_model_20')),
                        point(f'buf:held_animation+{ANIMATION_C0:#x}', stand_in('held_animation_c0'))]

    def chain(self, name, count):
        """Files with content with a model, each leading to its own content of a model file."""
        for suffix, size, fill in (('files', FILE_SIZE, '52'), ('contents', CONTENT_SIZE, '53'),
                                   ('resources', RESOURCE_SIZE, '54'), ('models', TARGET, '55')):
            self.buffer(f'{name}_{suffix}', count * size, fill)
        for i in range(count):
            self.memory += [point('buf:' + at(f'{name}_files', i, FILE_SIZE, FILE_CONTENT),
                                  at(f'{name}_contents', i, CONTENT_SIZE)),
                            point('buf:' + at(f'{name}_contents', i, CONTENT_SIZE, CONTENT_MODEL),
                                  at(f'{name}_resources', i, RESOURCE_SIZE)),
                            point('buf:' + at(f'{name}_resources', i, RESOURCE_SIZE, RESOURCE_MODELS),
                                  at(f'{name}_models', i, TARGET))]

    def model(self, allocated=True, allocate_writes=(), construct_writes=()):
        """The calls for the next model."""
        i = self.built_models
        self.call(ALLOCATE_MODEL, 3, allocate_writes, 'buf:' + at('new_models', i, MODEL_SIZE) if allocated else 0)
        if not allocated:
            return
        self.built_models += 1
        self.construct(MODEL_CONSTRUCT, construct_writes, [
            {'arg': 0, 'offset': MODEL_10, 'pointer': at('model_10', i, TARGET)},
            {'arg': 0, 'offset': MODEL_20, 'pointer': at('model_20', i, TARGET)}])

    def animation(self, allocated=True, allocate_writes=(), construct_writes=()):
        """The calls for the next animation."""
        i = self.built_animations
        self.call(ALLOCATE_ANIMATION, 3, allocate_writes,
                  'buf:' + at('new_animations', i, ANIMATION_SIZE) if allocated else 0)
        if not allocated:
            # Never reached: a call on the null answer, which the stub of a real one would write through.
            self.call(ANIMATION_CONSTRUCT, 5)
            return
        self.built_animations += 1
        self.construct(ANIMATION_CONSTRUCT, construct_writes, [
            {'arg': 0, 'offset': ANIMATION_C0, 'pointer': at('animation_c0', i, TARGET)}])

    def construct(self, address, writes, own):
        settings = {'argmem': [{'arg': 1, 'size': SETTINGS_SIZE}]} if address == MODEL_CONSTRUCT else {}
        self.call(address, 5, [*own, *writes], **settings)

    def connect(self, animated, writes=()):
        self.call(CONNECT_ANIMATED if animated else CONNECT, 3 if animated else 2, writes)

    def finish(self):
        """Ends the script with the step count and the spare calls, whose allocations also work."""
        self.count()
        for _ in range(self.spares):
            self.model()
            self.animation()
        return super().finish((CONNECT, 2), (CONNECT_ANIMATED, 3))


def whole_case(cid, parts, animated=(), plain=(), sources=(0, 1)):
    """A case where every part that exists is built and nothing else happens."""
    c = Viewer(cid, parts, animated, plain, sources)
    for source in range(SOURCE_COUNT):
        for part in range(PART_COUNT):
            if source in sources and (source, part) in parts:
                c.model()
                if part in animated:
                    c.animation()
                c.connect(part in animated)
    return c.finish()


def without_file_case(part):
    """All parts of the first source but one, whose entry has no file."""
    parts = {(0, p) for p in range(PART_COUNT) if p != part}
    return whole_case(f'part_{part}_without_file', parts, range(PART_COUNT))


def broken_case(part, name, where, size, offset):
    """The same, with a null further on the way to the part's model."""
    c = Viewer(f'part_{part}_without_{name}', {(0, p) for p in range(PART_COUNT)}, animated=range(PART_COUNT))
    c.memory.append(point('buf:' + at(f'source_0_{where}', part, size, offset), None))
    for _ in range(PART_COUNT - 1):
        c.model()
        c.animation()
        c.connect(True)
    return c.finish()


def one_part(cid, source=0, part=MIDDLE, model=None, animation=None, connected=True, connect_writes=(), memory=(),
             has_animation=True):
    """One part with an animation file. model, animation: the arguments of their calls."""
    c = Viewer(cid, {(source, part)}, animated=(part,) if has_animation else (), plain=() if has_animation else (part,))
    c.memory += memory
    c.model(**(model or {}))
    if has_animation:
        c.animation(**(animation or {}))
    if connected is not None:
        c.connect(connected, connect_writes)
    return c.finish()


def two_parts(cid, first=(0, FIRST), second=(0, MIDDLE), sources=(0, 1), parts=None, **writes):
    """Two parts with animations, the first one's stubs storing something the second one reads."""
    c = Viewer(cid, {first, second} if parts is None else parts, animated=range(PART_COUNT), sources=sources)
    c.model(allocate_writes=writes.get('allocate', ()), construct_writes=writes.get('construct', ()))
    c.animation(allocate_writes=writes.get('animation_allocate', ()),
                construct_writes=writes.get('animation_construct', ()))
    c.connect(True, writes.get('connect', ()))
    for _ in range(writes.get('rest', 1)):
        c.model()
        c.animation()
        c.connect(True)
    return c.finish()


def construct_cases():
    every = range(PART_COUNT)
    all_parts = {(s, p) for s in range(SOURCE_COUNT) for p in every}
    ends = {(s, p) for s in range(SOURCE_COUNT) for p in (FIRST, MIDDLE, LAST)}
    out = [whole_case('no_sources', all_parts, every, sources=()),
           whole_case('sources_without_models', set(), every),
           whole_case('everything', all_parts, every),
           whole_case('everything_without_files', all_parts),
           whole_case('everything_without_animations', all_parts, plain=every),
           whole_case('every_other_animated', all_parts, range(0, PART_COUNT, 2), range(1, PART_COUNT, 2))]
    for source in range(SOURCE_COUNT):
        out.append(whole_case(f'only_source_{source}', all_parts, every, sources=(source,)))
        out += [whole_case(f'source_{source}_only_part_{p}', {(source, p)}, every) for p in every]
    for part in (FIRST, MIDDLE, LAST):
        out += [whole_case(f'animated_part_{part}', ends, (part,)),
                whole_case(f'plain_file_part_{part}', ends, plain=(part,)),
                without_file_case(part),
                broken_case(part, 'content', 'files', FILE_SIZE, FILE_CONTENT),
                broken_case(part, 'model', 'contents', CONTENT_SIZE, CONTENT_MODEL),
                broken_case(part, 'model_content', 'resources', RESOURCE_SIZE, RESOURCE_MODELS)]

    model_slot, animation_slot = slot(MODELS, 0, MIDDLE), slot(ANIMATIONS, 0, MIDDLE)
    held_model, held_animation = field(model_slot, 'held_model'), field(animation_slot, 'held_animation')
    failed = {'allocated': False}
    out += [  # Failed allocations, over empty slots and over ones that hold something.
        one_part('model_allocation_fails', model=failed, connected=None),
        one_part('model_allocation_fails_over_held', model=failed, connected=None, memory=[held_model]),
        one_part('model_allocation_fails_plain', model=failed, connected=None, memory=[held_model, held_animation],
                 has_animation=False),
        one_part('animation_allocation_fails', animation=failed, connected=False),
        one_part('animation_allocation_fails_over_held', animation=failed, connected=False, memory=[held_animation]),
        one_part('both_allocations_fail', model=failed, animation=failed, connected=None,
                 memory=[held_model, held_animation]),
        one_part('both_replaced', memory=[held_model, held_animation]),
        # Without an animation file, an animation the object already held is connected.
        one_part('held_animation_plain_file', memory=[held_animation], has_animation=False),
        # The model that is connected is read again once the animation is built.
        one_part('model_fails_then_stored_by_animation', model=failed,
                 animation={'construct_writes': [held_model]}),
        one_part('model_fails_then_stored_by_failed_allocation', model=failed,
                 animation={'allocated': False, 'allocate_writes': [held_model]}, connected=False),
        one_part('model_replaced_by_animation', animation={'construct_writes': [held_model]}),
        one_part('model_cleared_by_animation', animation={'construct_writes': [field(model_slot, None)]},
                 connected=None),
        one_part('model_objects_written_by_animation', animation={'construct_writes': [
            point('buf:' + at('new_models', 0, MODEL_SIZE, MODEL_10), stand_in('model_10')),
            point('buf:' + at('new_models', 0, MODEL_SIZE, MODEL_20), stand_in('model_20'))]}),
        # What is stored after the constructors goes over what they leave there.
        one_part('construct_writes_model_slot', model={'construct_writes': [held_model]}),
        one_part('construct_writes_vtable', model={'construct_writes': [{'arg': 0, 'offset': 0, 'pointer': 'others'}]}),
        one_part('construct_writes_animation_slot', animation={'construct_writes': [held_animation]})]

    resource = 'buf:' + at('source_0_resources', MIDDLE, RESOURCE_SIZE, RESOURCE_MODELS)
    content = 'buf:' + at('part_contents', MIDDLE, CONTENT_SIZE, CONTENT_ANIMATION)
    file_slot = FILES + MIDDLE * POINTER
    passed_on = [field(DEBUG_MENU, stand_in('debug_menu')), field(UNKNOWN_3B8, stand_in('unknown_3b8'))]
    out += [  # What is read before the allocations, and what after.
        one_part('model_allocation_writes_source', model={'allocate_writes': [point(resource, 'others')]}),
        one_part('model_allocation_writes_debug_menu', model={'allocate_writes': passed_on}),
        one_part('model_allocation_writes_settings',
                 model={'allocate_writes': [{'addr': SETTINGS, 'bytes': 'd1' * SETTINGS_SIZE}]}),
        one_part('model_construct_writes_source', model={'construct_writes': [point(resource, 'others')]}),
        one_part('model_construct_writes_debug_menu', model={'construct_writes': passed_on}),
        one_part('model_construct_switches_animation_file',
                 model={'construct_writes': [point(content, stand_in('animation_file'))]}),
        one_part('model_construct_clears_file', model={'construct_writes': [field(file_slot, None)]},
                 animation=failed, connected=False),
        one_part('model_construct_switches_file', model={'construct_writes': [
            field(file_slot, at('part_files', LAST, FILE_SIZE)),
            point('buf:' + at('part_contents', LAST, CONTENT_SIZE, CONTENT_ANIMATION), stand_in('animation_file'))]}),
        one_part('model_construct_switches_animation_heap',
                 model={'construct_writes': [point(ANIMATION_HEAP, 'animation_heap_b')]}),
        one_part('animation_allocation_writes_animation_file',
                 animation={'allocate_writes': [point(content, stand_in('animation_file'))]}),
        one_part('animation_allocation_writes_passed_on', animation={'allocate_writes': passed_on})]

    entries_of = f'buf:source_0+{SOURCE_ENTRIES:#x}'
    out += [  # Between two parts: the heap, the source and its table are read again for each.
        two_parts('model_heap_switched', allocate=[point(RESOURCE_HEAP, 'model_heap_b')]),
        two_parts('animation_heap_switched', animation_allocate=[point(ANIMATION_HEAP, 'animation_heap_b')]),
        two_parts('settings_changed_through_argument',
                  construct=[{'arg': 1, 'offset': 0, 'bytes': 'd2' * SETTINGS_SIZE}]),
        two_parts('source_switched', parts={(0, FIRST)}, connect=[field(SOURCES, 'source_other')],
                  rest=PART_COUNT - 1),
        two_parts('entries_switched', parts={(0, FIRST)}, connect=[point(entries_of, 'entries_other')],
                  rest=PART_COUNT - 1),
        two_parts('second_source_cleared', second=(1, FIRST), connect=[field(SOURCES + POINTER, None)], rest=0),
        two_parts('second_source_stored', second=(1, FIRST), sources=(0,),
                  connect=[field(SOURCES + POINTER, 'source_1')])]
    c = Viewer('count_writes_done', {(0, FIRST)})
    c.model()
    c.connect(False)
    c.count([CLEAR_DONE])
    out.append(c.finish())
    return out


# ---- wait_release --------------------------------------------------------------------------------

def release_case(cid, held, sprj='sprj_a', release_writes=None, reports=(), count_writes=()):
    """held: the files there, by number (the last one is number PART_COUNT). release_writes: {call
    number: what its stub stores}. reports: what each report's stub stores."""
    c = Case('wait_release', cid, sprj)
    c.buffer('files', (PART_COUNT + 1) * TARGET, '51')
    c.memory += [field(FILES + i * POINTER, at('files', i, TARGET) if i in held else None)
                 for i in range(PART_COUNT + 1)]
    for writes in reports:
        c.report(writes)
    for i in range(len(held) + Case.spares):
        c.call(RELEASE, 2, (release_writes or {}).get(i, ()))
    c.count(count_writes)
    return c.finish()


def release_cases():
    parts, every = range(PART_COUNT), range(PART_COUNT + 1)
    found, missing = point(SPRJ_FILE, 'sprj_b'), point(SPRJ_FILE, None)
    out = [release_case('nothing_held', ()),
           release_case('nothing_held_sprj_missing', (), sprj=None),
           release_case('all_held', every),
           release_case('all_but_last_file', parts),
           release_case('sprj_missing_then_stored', every, sprj=None, reports=[[found]]),
           release_case('release_switches_sprj', every, release_writes={0: [found]}),
           release_case('last_release_writes_its_slot', (PART_COUNT,),
                        release_writes={0: [field(LAST_FILE, 'others')]}),
           release_case('release_stores_last_file', (LAST,), release_writes={0: [field(LAST_FILE, 'others')]}),
           release_case('release_clears_last_file', (LAST, PART_COUNT), release_writes={0: [field(LAST_FILE, None)]}),
           release_case('release_stores_earlier_file', (MIDDLE,), release_writes={0: [field(FILES, 'others')]}),
           release_case('count_writes_done', (), count_writes=[CLEAR_DONE]),
           release_case('count_stores_file', (), count_writes=[field(FILES, 'others')])]
    out += [release_case(f'only_file_{i}', (i,)) for i in every]
    out += [release_case(f'all_but_file_{i}', [j for j in every if j != i]) for i in (FIRST, MIDDLE, LAST)]
    for i in (FIRST, MIDDLE, LAST, PART_COUNT):
        own = FILES + i * POINTER
        out += [release_case(f'file_{i}_sprj_missing', (i,), sprj=None, reports=[[found]]),
                # The report can change the file: what is there after it is released, null included.
                release_case(f'file_{i}_report_switches_file', (i,), sprj=None,
                             reports=[[found, field(own, 'others')]]),
                release_case(f'file_{i}_report_clears_file', (i,), sprj=None, reports=[[found, field(own, None)]])]
        if i > FIRST:
            out.append(release_case(f'sprj_cleared_before_file_{i}', (i - 1, i), release_writes={0: [missing]},
                                    reports=[[found]]))
        if i < PART_COUNT:
            out += [release_case(f'release_{i}_writes_its_slot', (i,), release_writes={0: [field(own, 'others')]}),
                    release_case(f'release_{i}_stores_next', (i,),
                                 release_writes={0: [field(own + POINTER, 'others')]}),
                    release_case(f'release_{i}_clears_next', (i, i + 1),
                                 release_writes={0: [field(own + POINTER, None)]})]
    return out


def main():
    if len(sys.argv) != 3 or sys.argv[2] not in ADDRESSES:
        print(__doc__, file=sys.stderr)
        return 2
    out = {'init_load': init_cases, 'wait_load': wait_load_cases, 'wait_construct': construct_cases,
           'wait_release': release_cases}[sys.argv[2]]()
    ids = [c['id'] for c in out]
    assert len(ids) == len(set(ids)), 'duplicate case ids'
    os.makedirs(sys.argv[1], exist_ok=True)
    for c in out:
        with open(os.path.join(sys.argv[1], f"{c['id']}.json"), 'w') as f:
            json.dump(c, f, indent=1)
    print(f'{len(out)} cases written to {sys.argv[1]}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
