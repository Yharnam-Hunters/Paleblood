#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Run one function on one captured case, natively, and print a verify.py result case.

usage:
  harness.py --elf EBOOT.elf (--case CASE.json | --cases DIR) --address 0xXXXXXXXX
             [--replacement SYMBOL --lib LIB.so] [--timeout SECONDS]

The executable (your own dump's eboot.elf) is read by Paleblood's loader (runtime/loader.c,
through build/runtime/libpbloader.so), mapped at the runtime's host address, relocated, and every imported
library function becomes a stub that the case scripts. Game functions listed in the case's
`stubs` are replaced by scripted stubs too (a jump at their entry), on both sides. Without --replacement the original
function at ADDRESS (a PS4 virtual address) runs; with it, SYMBOL from LIB runs after LIB's
bbgame_init (given a loader that installs no hooks). Both see the same memory and the same
scripted library calls. Design and file formats: docs/VERIFY.md.

Prints one JSON object: return value, callee-saved registers, every changed byte of writable
memory, every library call. With --cases, the image is mapped once and every case runs in a
fork of it (a crash or a hang loses only that case); prints {file stem: result}. Runs at low
priority (BB_NICE, default 10). Exits 0, or 3 on bad input.
"""
from __future__ import annotations

import argparse
import base64
import ctypes
import hashlib
import json
import os
import resource
import struct
import sys

from call_arguments import ArgumentError, required_arguments

IMAGE = 0x800000000         # host address of guest offset 0, as in the scaffold
EBOOT_BASE = 0x400000       # PS4 virtual address of guest offset 0
SANDBOX = 0x900000000       # case buffers
SANDBOX_SIZE = 16 << 20
# The runtime's guest mapping window (runtime/syslib/kernel_memory.c, MAP_WINDOW_START/END): a
# buffer recorded there may be put back at its origin.
GUEST_WINDOW = (0x2000000000, 0xe000000000)
DATA = 0x910000000          # data imports, one page each
CODE = 0x920000000          # trampoline and import stubs
PAGE = 4096
STACK_WINDOW = 1 << 20
RUNAWAY = 1000              # unscripted calls before a case is abandoned

PROT_RWX = 7
PROT_NONE = 0
MAP_PRIVATE, MAP_ANONYMOUS, MAP_FIXED_NOREPLACE = 0x02, 0x20, 0x100000

# call_capture(block): see docs/VERIFY.md. Block layout: 0 target, 8..48 rdi..r9, 56 rax,
# 64 rdx, 72 xmm0, 88 xmm1, 104 rbx, 112 rbp, 120 r12, 128 r13, 136 r14, 144 r15,
# 152 rsp before the call, 160 rsp after it, 168..216 rdi, rsi, rcx, r8, r9, r10, r11 after it,
# 224..304 xmm2..xmm7. Callee-saved registers hold sentinels. xmm0 and xmm1 are loaded from
# their slots before the call (float arguments) and stored back after it; xmm2..xmm7 are only
# loaded (the third to eighth float arguments; zero unless a case gives them).
# The rax slot also supplies an optional incoming machine-register value; it defaults to zero.
XMM_ARGS = {'xmm0': 72, 'xmm1': 88, **{f'xmm{n}': 224 + 16 * (n - 2) for n in range(2, 8)}}
BLOCK_QWORDS = 40
_LOAD_XMM1 = bytes.fromhex('f3410f6f4b58')                      # movdqu xmm1, [r11+0x58]
TRAMPOLINE = bytes.fromhex(
    '53554154415541564157574989fb48bb111111111111111148bd222222222222222249bc3333333333333333'
    '49bd444444444444444449be555555555555555549bf66666666666666664989a398000000498b7b08498b73'
    '10498b5318498b4b204d8b43284d8b4b304d8b13f3410f6f4348f3410f6f4b5831c041ffd24c8b1c24498943'
    '3849895340f3410f7f4348f3410f7f4b5849895b6849896b704d8963784d89ab800000004d89b3880000004d'
    '89bb900000004989a3a00000005f415f415e415d415c5d5bc3').replace(
    _LOAD_XMM1, _LOAD_XMM1 + b''.join(                         # movdqu xmmN, [r11+disp32]
        bytes([0xf3, 0x41, 0x0f, 0x6f, 0x83 | n << 3]) + struct.pack('<i', XMM_ARGS[f'xmm{n}'])
        for n in range(2, 8)))
# The stack below the call starts as STACK_FILL_SIZE bytes of STACK_FILL in both runs of a case
# (docs/VERIFY.md, "Stack bytes the code never wrote"): the trampoline fills it before it loads
# the arguments, so a byte a function copies out of its frame without writing it (a struct field
# it never set) is the same in the original's run and the replacement's.
STACK_FILL = 0xa5
STACK_FILL_SIZE = 0x8000
_SAVE_BLOCK = bytes.fromhex('4989fb')                           # mov r11, rdi (the block)
TRAMPOLINE = TRAMPOLINE.replace(
    _SAVE_BLOCK, _SAVE_BLOCK + bytes.fromhex('488dbc24') + struct.pack('<i', -STACK_FILL_SIZE)   # lea rdi, [rsp-size]
    + b'\xb9' + struct.pack('<I', STACK_FILL_SIZE) + bytes([0xb0, STACK_FILL])                # mov ecx, size; mov al, fill
    + bytes.fromhex('f3aa'), 1)                                                                 # rep stosb
SENTINELS = {'rbx': 0x1111111111111111, 'rbp': 0x2222222222222222, 'r12': 0x3333333333333333,
             'r13': 0x4444444444444444, 'r14': 0x5555555555555555, 'r15': 0x6666666666666666}
ARG_REGS = ('rdi', 'rsi', 'rdx', 'rcx', 'r8', 'r9')
# Stack arguments (the case's "stack": values for [rsp+8], [rsp+16], ... at the call): the
# trampoline pushes STACK_COUNT qwords from STACK_POINTER (an even count, so the call stays
# aligned) and adds STACK_BYTES to rsp after it. The three slots sit in the trampoline's page.
STACK_SLOTS = 0x800                         # offset in CODE: count, pointer, bytes


def _stack_trampoline(base: bytes) -> bytes:
    call = bytes.fromhex('31c041ffd2')      # xor eax, eax; call r10
    at = base.index(call)

    def rel(insn_end: int, slot: int) -> bytes:
        return struct.pack('<i', STACK_SLOTS + slot - insn_end)
    code = bytearray(base[:at])
    code += bytes.fromhex('488b05') + rel(len(code) + 7, 0)        # mov rax, [count]
    code += bytes.fromhex('4c8b1d') + rel(len(code) + 7, 8)        # mov r11, [pointer]
    code += bytes.fromhex('4885c0' '7409' '48ffc8' '41ff34c3' 'ebf2')   # push [r11+8*rax], rax..1
    # Stack setup uses rax and r11 as scratch. Recover the block pointer saved below the
    # pushed arguments, then load the requested entry rax without disturbing GP arguments.
    code += bytes.fromhex('4c8b1d') + rel(len(code) + 7, 16)         # mov r11, [stack bytes]
    code += bytes.fromhex('4e8b1c1c498b433841ffd2')                  # block=[rsp+r11]; rax=block[7]; call r10
    code += bytes.fromhex('480325') + rel(len(code) + 7, 16)       # add rsp, [bytes]
    suffix = base[at + len(call):]
    restore_block = bytes.fromhex('4c8b1c24')
    restore_at = suffix.index(restore_block) + len(restore_block)
    # The saved entry rdi is the block pointer restored into r11 here. Caller-saved registers are
    # observations only; comparisons opt in explicitly and otherwise ignore unspecified values.
    observed = bytes.fromhex('4989bba80000004989b3b000000049898bb80000004d8983c00000004d898bc80000004d8993d00000004d899bd8000000')
    suffix = suffix[:restore_at] + observed + suffix[restore_at:]
    return bytes(code) + suffix
# Native stub for series entries (a wait that polls the clock calls it hundreds of thousands of
# times): copies the next 16-byte value to *arg, counts the call, returns the scripted value;
# when the series is used up it jumps to the Python dispatcher. State block: 0 remaining,
# 8 next value, 16 native calls, 24 Python fallback, 32 return value. Variants by argument
# register; the state address replaces 0x1122334455667788.
SERIES_STUB = {
    0: bytes.fromhex('49bb887766554433221149833b00742349ff0b498b43084c8b104c89174c8b50084c895708'
                     '498343081049ff4310498b4320c3498b4318ffe0'),
    1: bytes.fromhex('49bb887766554433221149833b00742349ff0b498b43084c8b104c89164c8b50084c895608'
                     '498343081049ff4310498b4320c3498b4318ffe0'),
}
SERIES = 0x930000000        # per-case native series stubs and their state
# Internal-function stubs enter through a native prologue that saves xmm0 and xmm1 (float
# arguments, compared with "argf32") at +64, then jumps to the Python dispatcher.
XSTUB = 0x940000000
# Library imports enter through a native wrapper (IMPSTUB_SIZE bytes each): it saves xmm0 and
# xmm1 at +64 (float arguments, compared with "argf32"), calls the Python dispatcher and copies
# its result into xmm0 too, so a float return is scripted as its bit pattern ("ret": "0x3f800000").
# It then loads rdx from +64+RDX_SLOT, where the dispatcher puts the call's "rdx" (zero when the
# script gives none), for a function returning a 16-byte struct in rax and rdx (ldiv).
IMPSTUB = 0x950000000
IMPSTUB_SIZE = 128
RDX_SLOT = 40
XSTUB_SIZE = 128
ARCH_SET_GS, SYS_ARCH_PRCTL = 0x1001, 158
NID_SALT = bytes.fromhex('518d64a635ded8c1e6b039b1c3e55230')


class BadInput(Exception):
    pass


def nid(name: str) -> str:
    digest = hashlib.sha1(name.encode('ascii') + NID_SALT).digest()[:8][::-1]
    return base64.b64encode(digest).decode().rstrip('=').replace('/', '-')


libc = ctypes.CDLL(None, use_errno=True)
libc.mmap.restype = ctypes.c_void_p
libc.mmap.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_long]
libc.mprotect.restype = ctypes.c_int
libc.mprotect.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int]
libc.munmap.restype = ctypes.c_int
libc.munmap.argtypes = [ctypes.c_void_p, ctypes.c_size_t]


def map_page(address: int) -> bool:
    """Maps one page at `address` when nothing is there yet; whether it did."""
    got = libc.mmap(address, PAGE, PROT_RWX, MAP_PRIVATE | MAP_ANONYMOUS | MAP_FIXED_NOREPLACE, -1, 0)
    if got == address:
        return True
    if got not in (None, ctypes.c_void_p(-1).value):
        libc.munmap(got, PAGE)              # an old kernel ignoring NOREPLACE mapped it elsewhere
    return False


def mmap_fixed(address: int, size: int) -> None:
    size = (size + PAGE - 1) // PAGE * PAGE
    got = libc.mmap(address, size, PROT_RWX, MAP_PRIVATE | MAP_ANONYMOUS | MAP_FIXED_NOREPLACE, -1, 0)
    if got != address:
        raise BadInput(f'cannot map 0x{address:x} ({size} bytes): errno {ctypes.get_errno()}')


LOADER_BIND = ctypes.CFUNCTYPE(ctypes.c_uint64, ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int)


def loader_library():
    """runtime's executable loader as a shared library: $BB_LOADER, else the build's."""
    path = os.environ.get('BB_LOADER') or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                                       'build', 'runtime', 'libpbloader.so')
    if not os.path.isfile(path):
        raise BadInput(f'{path}: build the repository first (the loader is runtime/loader.c)')
    lib = ctypes.CDLL(path)
    lib.rt_elf_open.restype = ctypes.c_void_p
    lib.rt_elf_open.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_size_t]
    for name in ('rt_elf_image_size', 'rt_elf_entry', 'rt_elf_load_count', 'rt_elf_import_count'):
        getattr(lib, name).restype = ctypes.c_uint64
        getattr(lib, name).argtypes = [ctypes.c_void_p]
    lib.rt_elf_loads.restype = ctypes.POINTER(ctypes.c_uint64)
    lib.rt_elf_loads.argtypes = [ctypes.c_void_p]
    lib.rt_elf_import_name.restype = ctypes.c_char_p
    lib.rt_elf_import_name.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
    lib.rt_elf_map.restype = ctypes.c_int
    lib.rt_elf_map.argtypes = [ctypes.c_void_p, ctypes.c_void_p, LOADER_BIND, ctypes.c_void_p, ctypes.c_char_p, ctypes.c_size_t]
    lib.rt_elf_thread_pointer_to_gs.restype = ctypes.c_size_t
    lib.rt_elf_thread_pointer_to_gs.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    lib.rt_fixed_tsc_install.restype = ctypes.c_int
    lib.rt_fixed_tsc_install.argtypes = [ctypes.c_uint64, ctypes.c_uint64]
    return lib


# The time-stamp counter both sides of a case read (runtime/fixed_tsc.c, docs/VERIFY.md): the
# n-th rdtsc of a run returns TSC_FIRST + n * TSC_STEP, so a value the original stores (the frame
# profiler's markers) is the same in the replacement's run.
TSC_FIRST = 0x0000_0012_3400_0000
TSC_STEP = 0x1_0000


def fix_time_stamp_counter() -> None:
    """Makes this process's rdtsc/rdtscp read the fixed sequence (a forked case runs it first)."""
    if sys.platform == 'linux' and loader_library().rt_fixed_tsc_install(TSC_FIRST, TSC_STEP) != 0:
        raise BadInput('cannot fix the time-stamp counter (prctl PR_SET_TSC)')


def open_executable(path: str) -> dict:
    """The executable, read by our loader (runtime/loader.c): sizes, loads and import names; it is
    mapped by Machine."""
    lib = loader_library()
    error = ctypes.create_string_buffer(512)
    handle = lib.rt_elf_open(path.encode(), error, len(error))
    if not handle:
        raise BadInput(error.value.decode(errors='replace'))
    raw = lib.rt_elf_loads(handle)
    loads = []
    for i in range(lib.rt_elf_load_count(handle)):
        # rt_elf_load: vaddr, memsz (u64), flags (u32, padded to 8)
        loads.append((raw[3 * i], raw[3 * i + 1], raw[3 * i + 2] & 0xffffffff))
    names = [lib.rt_elf_import_name(handle, i).decode() for i in range(lib.rt_elf_import_count(handle))]
    return {'size': lib.rt_elf_image_size(handle), 'entry': lib.rt_elf_entry(handle), 'loads': loads, 'names': names,
            'handle': handle, 'loader': lib}


def hexint(v) -> int:
    return v if isinstance(v, int) else int(str(v), 0)


STUB_SLOTS = 64             # internal-function stubs per case


def callback_wrapper(callback, save: int) -> bytes:
    """Save incoming SSE arguments and entry RSP before aligning for Python; after it, rdx from
    the slot at save + RDX_SLOT."""
    code = (b'\x49\xbb' + struct.pack('<Q', save) +
            b'\xf3\x41\x0f\x7f\x03' + b'\xf3\x41\x0f\x7f\x4b\x10' +
            b'\x49\x89\x63\x20' +  # mov [r11+32], rsp: overflow slot zero is [rsp+8]
            b'\x48\x83\xec\x08' + b'\x48\xb8' +
            struct.pack('<Q', ctypes.cast(callback, ctypes.c_void_p).value) +
            b'\xff\xd0' + b'\x48\x83\xc4\x08' + b'\x66\x48\x0f\x6e\xc0' +
            b'\x48\xba' + struct.pack('<Q', save + RDX_SLOT) + b'\x48\x8b\x12' +  # mov rdx, [slot]
            b'\xc3')
    assert len(code) <= 64
    return code


class Machine:
    """The image mapped and relocated once, import stubs in place. Library calls dispatch to
    the current Run, so cases can share one mapping (each runs in its own fork)."""

    def __init__(self, boot: dict):
        self.boot = boot
        self.current: 'Run | None' = None
        self.callbacks = []
        b = boot
        mmap_fixed(IMAGE, b['size'])
        mmap_fixed(SANDBOX, SANDBOX_SIZE)
        mmap_fixed(XSTUB, STUB_SLOTS * XSTUB_SIZE)
        names = b['names']
        mmap_fixed(DATA, max(1, len(names)) * PAGE)
        mmap_fixed(CODE, PAGE + 16 * (max(1, len(names)) + STUB_SLOTS))
        code = _stack_trampoline(TRAMPOLINE)
        assert len(code) < STACK_SLOTS
        ctypes.memmove(CODE, code, len(code))
        self.proto = ctypes.CFUNCTYPE(ctypes.c_uint64, *[ctypes.c_uint64] * 6)
        mmap_fixed(IMPSTUB, max(1, len(names)) * IMPSTUB_SIZE)
        for i in range(len(names)):
            cb = self.proto(lambda a, b_, c, d, e, f, i=i:
                            self.current.callback(self.current.dispatch, i, (a, b_, c, d, e, f)))
            self.callbacks.append(cb)
            wrapper = IMPSTUB + IMPSTUB_SIZE * i
            save = wrapper + 64
            code = callback_wrapper(cb, save)
            ctypes.memmove(wrapper, code, len(code))
            stub = b'\x48\xb8' + struct.pack('<Q', wrapper) + b'\xff\xe0'
            ctypes.memmove(CODE + PAGE + 16 * i, stub, len(stub))
        # Our loader copies the segments in, applies every relocation (imported functions go to
        # their stubs, imported data to its page) and changes the executable's thread-pointer
        # loads to read GS, where a case's "gs" points.
        def bind(_user, index, kind):
            return DATA + PAGE * index if kind == 1 else CODE + PAGE + 16 * index
        self.bind = LOADER_BIND(bind)
        error = ctypes.create_string_buffer(512)
        if b['loader'].rt_elf_map(b['handle'], IMAGE, self.bind, None, error, len(error)):
            raise BadInput(error.value.decode(errors='replace'))
        b['loader'].rt_elf_thread_pointer_to_gs(b['handle'], IMAGE)


class Run:
    def __init__(self, boot: dict, case: dict):
        self.boot, self.case = boot, case
        self.calls: list[dict] = []
        self.errors: list[str] = []
        self.block = (ctypes.c_uint64 * BLOCK_QWORDS)()
        for field in ('imports', 'stubs'):
            entries = case.get(field, [])
            if not isinstance(entries, list):
                raise BadInput(f'{field} must be a list')
            for index, entry in enumerate(entries):
                try:
                    required_arguments(entry)
                except ArgumentError as error:
                    raise BadInput(f'{field}[{index}]: {error}') from error
                if 'noreturn' in entry and (field != 'stubs' or not isinstance(entry['noreturn'], bool)):
                    raise BadInput(f'{field}[{index}]: noreturn is a true or false on a stub')
        self.scripts: dict[str, list] = {}
        for entry in case.get('imports', []):
            self.scripts.setdefault(nid(entry['name']), []).append(entry)
        self.buffers: dict[str, tuple[int, int]] = {}
        self.redzones: list[tuple[int, bytes, str]] = []
        self.access_trace: list[dict] = []
        self.callbacks = []
        self.native: dict[int, dict] = {}      # import index -> series stub state
        self.keep = []
        self.stub_scripts: dict[int, list] = {}
        for entry in case.get('stubs', []):
            self.stub_scripts.setdefault(hexint(entry['address']), []).append(entry)
        # A stub marked "noreturn" (a throw, an abort) ends the case where it is called: the
        # result is taken there and handed to deliver, which leaves the process (each case runs
        # in its own fork, _run_isolated).
        self.deliver = None
        self.before: dict[int, bytes] = {}

    # memory layout ---------------------------------------------------------------------
    def origin_layout(self) -> dict[str, tuple[int, int]]:
        """Buffers placed where they lay in the recorded run (their `origin`), as name -> (start,
        end of their redzone). Code may depend on where its memory lies, not only on what it
        holds: a heap block's size is the distance to the next block, which can be another
        buffer, and a heap checks a block against its own recorded bounds. A buffer goes back to
        its origin when that lies in the runtime's guest mapping window and its pages are free in
        this process; otherwise it goes to the sandbox, as a case without origins does. Pages two
        buffers share are mapped once; the page after each run of pages is a guard page when free."""
        buffers = self.case.get('buffers', {})
        wanted = []
        for name in sorted(buffers):
            spec = buffers[name]
            if 'origin' not in spec:
                continue
            try:
                start, size = int(str(spec['origin']), 16), int(spec['size'])
            except ValueError as error:
                raise BadInput(f'buffer {name}: origin is not a hex address') from error
            if size >= 0 and GUEST_WINDOW[0] <= start and start + max(size, 1) <= GUEST_WINDOW[1]:
                wanted.append((start, size, name))
        wanted.sort()
        for (a, sa, na), (b, _, nb) in zip(wanted, wanted[1:]):
            if a + sa > b:
                raise BadInput(f'buffers {na} and {nb} overlap at their origins')
        mapped: set[int] = set()
        placed: dict[str, tuple[int, int]] = {}
        for i, (start, size, name) in enumerate(wanted):
            first, last = start // PAGE * PAGE, (start + max(size, 1) + PAGE - 1) // PAGE * PAGE
            pages = [p for p in range(first, last, PAGE) if p not in mapped]
            if not all(map_page(p) for p in pages):
                continue                            # taken in this process: the sandbox instead
            mapped.update(pages)
            following = wanted[i + 1][0] if i + 1 < len(wanted) else None
            placed[name] = (start, min(last, following) if following is not None else last)
            if (following is None or following >= last + PAGE) and last not in mapped and map_page(last):
                libc.mprotect(last, PAGE, PROT_NONE)
                mapped.add(last)
        return placed

    def add_redzone(self, name: str, start: int, end: int) -> None:
        if end > start:
            redzone = bytes((0xA5 ^ ((i * 29 + len(name)) & 0xff)) for i in range(end - start))
            ctypes.memmove(start, redzone, len(redzone))
            self.redzones.append((start, redzone, name))

    def setup(self, machine: 'Machine') -> None:
        """Lay out this case on a mapped machine: buffers, stubs, memory presets."""
        machine.current = self
        names = self.boot['names']
        proto = machine.proto
        series_imports = []
        for i, raw in enumerate(names):
            entries = self.scripts.get(raw.split('#')[0], [])
            args = {int(e['series']['arg']) for e in entries if 'series' in e}
            # The compressed path cannot observe per-call selectors or stack values.
            simple = all(required_arguments(e) <= 6 and
                         not any(e.get(field) for field in ('argi', 'argu8', 'argu32', 'argmem', 'argf32', 'writes'))
                         for e in entries if 'series' in e)
            if simple and args and args <= {0, 1} and len(args) == 1:
                series_imports.append((i, args.pop()))
        if series_imports:
            mmap_fixed(SERIES, PAGE * (1 + len(series_imports) // 32))
            for n, (i, arg) in enumerate(series_imports):
                state = SERIES + 128 * n
                code = state + 48
                ctypes.memmove(state, bytes(48), 48)
                ctypes.memmove(state + 24, struct.pack('<Q', IMPSTUB + IMPSTUB_SIZE * i), 8)
                stub = SERIES_STUB[arg].replace(struct.pack('<Q', 0x1122334455667788), struct.pack('<Q', state))
                ctypes.memmove(code, stub, len(stub))
                jump = b'\x48\xb8' + struct.pack('<Q', code) + b'\xff\xe0'
                ctypes.memmove(CODE + PAGE + 16 * i, jump, len(jump))
                self.native[i] = {'state': state, 'record': None}
        if len(self.stub_scripts) > STUB_SLOTS:
            raise BadInput(f'more than {STUB_SLOTS} stubbed functions')
        off = 0
        origins = self.origin_layout()
        for name in sorted(self.case.get('buffers', {})):
            spec = self.case['buffers'][name]
            size = int(spec['size'])
            if size < 0 or size > SANDBOX_SIZE:
                raise BadInput(f'buffer {name}: size is outside the sandbox limit')
            data = bytes.fromhex(spec.get('bytes', ''))
            if len(data) > size:
                raise BadInput(f'buffer {name}: more bytes than its size')
            if name in origins:
                start, redzone_end = origins[name]
                self.buffers[name] = (start, size)
                ctypes.memmove(start, data + bytes(size - len(data)), size)
                self.add_redzone(name, start + size, redzone_end)
                continue
            start = SANDBOX + off
            self.buffers[name] = (start, size)
            ctypes.memmove(start, data + bytes(size - len(data)), size)
            payload_pages = max(1, (size + PAGE - 1) // PAGE)
            self.add_redzone(name, start + size, start + payload_pages * PAGE)
            guard = start + payload_pages * PAGE
            if off + (payload_pages + 1) * PAGE > SANDBOX_SIZE:
                raise BadInput('buffers and guard pages exceed the sandbox')
            if libc.mprotect(guard, PAGE, PROT_NONE):
                raise BadInput(f'cannot install guard page after buffer {name}: errno {ctypes.get_errno()}')
            off += (payload_pages + 1) * PAGE
        for i, address in enumerate(sorted(self.stub_scripts)):
            save = XSTUB + XSTUB_SIZE * i + 64
            cb = proto(lambda a, b_, c, d, e, f, address=address, save=save:
                       self.callback(self.dispatch_stub, address, (a, b_, c, d, e, f), save))
            self.callbacks.append(cb)
            code = XSTUB + XSTUB_SIZE * i
            stub = callback_wrapper(cb, save)
            ctypes.memmove(code, stub, len(stub))
            jump = b'\xff\x25\x00\x00\x00\x00' + struct.pack('<Q', code)
            ctypes.memmove(self.guest(address), jump, len(jump))
        if 'gs' in self.case:
            # The guest thread pointer (gs:[0] must hold it too, as a TCB does).
            if libc.syscall(SYS_ARCH_PRCTL, ARCH_SET_GS, ctypes.c_ulong(self.value(self.case['gs']))):
                raise BadInput(f'arch_prctl(ARCH_SET_GS) failed: errno {ctypes.get_errno()}')
        for m in self.case.get('memory', []):
            addr = self.location(m['addr'])
            if 'pointer' in m:
                data = struct.pack('<Q', self.value(f"buf:{m['pointer']}"))
            elif 'guest' in m:
                data = struct.pack('<Q', self.guest(hexint(m['guest'])))
            else:
                data = bytes.fromhex(m['bytes'])
            self.check_memory(addr, len(data), write=True, source="fixture_setup")
            ctypes.memmove(addr, data, len(data))

    def location(self, target) -> int:
        """A `memory` or write address: buf:NAME+off, or a PS4 address in the image."""
        return self.value(target) if isinstance(target, str) and target.startswith('buf:') else self.guest(hexint(target))

    def guest(self, ps4: int) -> int:
        if not EBOOT_BASE <= ps4 < EBOOT_BASE + self.boot['size']:
            raise BadInput(f'0x{ps4:x} is outside the image')
        return IMAGE + ps4 - EBOOT_BASE

    def value(self, v) -> int:
        if isinstance(v, str) and v.startswith('buf:'):
            name, _, off = v[4:].partition('+')
            if name not in self.buffers:
                raise BadInput(f'unknown buffer {name}')
            offset = int(off, 0) if off else 0
            if offset < 0 or offset > self.buffers[name][1]:
                raise BadInput(f'pointer {v} is outside its declared buffer')
            return self.buffers[name][0] + offset
        if isinstance(v, str) and v.startswith('guest:'):
            return self.guest(int(v[6:], 0))
        return hexint(v) & 0xffffffffffffffff

    def check_memory(self, address: int, size: int, write: bool = False,
                     source: str = "scripted_callback") -> None:
        """Validate an observed harness-mediated access against declared regions.

        This records accesses made by scripted imports/stubs and fixture setup. It does not
        instrument arbitrary guest load/store instructions; those remain an explicit limitation.
        """
        if size < 0:
            raise BadInput('negative memory access size')
        for start, length in self.buffers.values():
            if start <= address and address + size <= start + length:
                if source != "fixture_setup":
                    self.access_trace.append({"access": "write" if write else "read",
                                              "address": self.describe(address), "size": size,
                                              "source": source, "region": self.describe(start)})
                return
        stack_top = self.block[19]
        if stack_top and stack_top - STACK_WINDOW <= address and address + size <= stack_top:
            if source != "fixture_setup":
                self.access_trace.append({"access": "write" if write else "read",
                                          "address": self.describe(address), "size": size,
                                          "source": source, "region": "stack"})
            return
        required_flag = 2 if write else 4
        for vaddr, memsz, flags in self.boot['loads']:
            if flags & required_flag and IMAGE + vaddr <= address and address + size <= IMAGE + vaddr + memsz:
                if source != "fixture_setup":
                    self.access_trace.append({"access": "write" if write else "read",
                                              "address": self.describe(address), "size": size,
                                              "source": source, "region": "guest_image"})
                return
        direction = 'write' if write else 'read'
        raise BadInput(f'scripted {direction} 0x{address:x}+0x{size:x} is outside declared readable/writable regions')

    def unset_stack_copies(self) -> list[dict]:
        """The case's `unset_stack_copies` (docs/VERIFY.md, "Stack bytes the code never wrote"):
        buffer ranges the original fills with copies of stack bytes it never wrote. Each must lie in
        a declared buffer; the result carries the fill so verify.py can check the original's bytes."""
        out = []
        for entry in self.case.get('unset_stack_copies', []):
            addr, size = entry.get('addr', ''), entry.get('size')
            if not isinstance(addr, str) or not addr.startswith('buf:') or not isinstance(size, int) or size <= 0:
                raise BadInput(f'unset_stack_copies: {entry!r} is not {{"addr": "buf:NAME+off", "size": N}}')
            name, _, off = addr[len('buf:'):].partition('+')
            offset = int(off, 16) if off else 0
            if name not in self.buffers or offset < 0 or offset + size > self.buffers[name][1]:
                raise BadInput(f'unset_stack_copies: {addr}+0x{size:x} is outside the declared buffers')
            out.append({'addr': f'buf:{name}+0x{offset:x}', 'size': size, 'fill': f'{STACK_FILL:02x}'})
        return out

    def describe(self, v: int) -> str:
        top = self.block[19]
        if top and top - STACK_WINDOW <= v <= top:
            return 'stack'
        if IMAGE <= v < IMAGE + self.boot['size']:
            return f'0x{v - IMAGE + EBOOT_BASE:08x}'
        for name, (start, size) in self.buffers.items():
            if start <= v < start + size:
                return f'buf:{name}+0x{v - start:x}'
        return f'0x{v:x}'

    # library calls ---------------------------------------------------------------------
    def callback(self, dispatch, *args) -> int:
        """Keep script failures in the result instead of losing ctypes exceptions."""
        try:
            return dispatch(*args)
        except Exception as error:
            self.errors.append(f'scripted callback: {type(error).__name__}: {error}')
            return 0

    def call_arguments(self, entry: dict, args: tuple, save: int) -> tuple:
        count = required_arguments(entry)
        if count <= 6:
            return args
        stack = ctypes.c_uint64.from_address(save + 32).value + 8
        size = (count - 6) * 8
        self.check_memory(stack, size, source='callback_stack_arguments')
        return args + struct.unpack('<' + 'Q' * (count - 6), ctypes.string_at(stack, size))

    def call_record(self, entry: dict, args: tuple, save: int, identity: dict) -> dict:
        picks = entry.get('argi', list(range(entry.get('argc', 0))))
        record = {**identity, 'args': [self.describe(args[i]) for i in picks]}
        for field, mask in (('argu8', 0xff), ('argu32', 0xffffffff)):
            for index in entry.get(field, []):
                record.setdefault(field, []).append(f'0x{args[index] & mask:x}')
        for register in entry.get('argf32', []):
            record.setdefault('argf32', []).append(ctypes.string_at(save + 16 * register, 4).hex())
        for item in entry.get('argmem', []):
            address = args[item['arg']] + int(item.get('offset', 0))
            size = int(item['size'])
            self.check_memory(address, size, source='stub_argument' if 'call' in identity else 'import_argument')
            record.setdefault('argmem', []).append(ctypes.string_at(address, size).hex())
        return record

    def finish_series(self, index: int) -> None:
        """Fold the calls a native series stub served into the record of its first call."""
        n = self.native.get(index)
        if n and n['record'] is not None:
            served = ctypes.c_uint64.from_address(n['state'] + 16).value
            n['record']['count'] = 1 + served
            ctypes.c_uint64.from_address(n['state'] + 16).value = 0
            ctypes.c_uint64.from_address(n['state']).value = 0
            n['record'] = None

    def dispatch(self, index: int, args: tuple) -> int:
        self.finish_series(index)
        raw = self.boot['names'][index]
        key = raw.split('#')[0]
        queue = self.scripts.get(key)
        save = IMPSTUB + IMPSTUB_SIZE * index + 64
        rdx = ctypes.c_uint64.from_address(save + RDX_SLOT)
        rdx.value = 0
        if queue and 'rdx' in queue[0]:
            rdx.value = self.value(queue[0]['rdx']) & 0xffffffffffffffff
        if not queue:
            self.errors.append(f'unscripted library call {raw}')
            if len(self.errors) > RUNAWAY:
                # The function keeps calling past its script (a wait that never ends): stop now.
                print(f'harness: {RUNAWAY} unscripted calls; the function does not finish on this case',
                      file=sys.stderr)
                os._exit(4)
            self.calls.append({'import': raw, 'args': []})
            return 0
        entry = queue[0]
        series = entry.get('series')
        if series:
            # One entry for many consecutive calls: each call writes the next value.
            i = entry.setdefault('_next', 0)
            entry['_next'] = i + 1
            if entry['_next'] >= len(series['values']):
                queue.pop(0)
        else:
            queue.pop(0)
        args = self.call_arguments(entry, args, save)
        self.calls.append(self.call_record(entry, args, save, {'import': entry['name']}))
        if series:
            if series.get('format') != 'timeval_us' or int(series.get('offset', 0)):
                raise BadInput(f"unsupported series {series.get('format')} at offset {series.get('offset', 0)}")
            pack = lambda v: struct.pack('<qq', int(v) // 1_000_000, int(v) % 1_000_000)
            self.check_memory(args[int(series['arg'])], 16, write=True, source="import_series")
            ctypes.memmove(args[int(series['arg'])], pack(series['values'][i]), 16)
            ret = self.value(entry.get('ret', 0)) & 0xffffffffffffffff
            n = self.native.get(index)
            rest = series['values'][i + 1:]
            if n and rest:
                # The native stub serves the rest of this series without coming back here.
                buf = ctypes.create_string_buffer(b''.join(pack(v) for v in rest))
                self.keep.append(buf)
                ctypes.memmove(n['state'], struct.pack('<QQQ', len(rest), ctypes.addressof(buf), 0), 24)
                ctypes.memmove(n['state'] + 32, struct.pack('<Q', ret), 8)
                n['record'] = self.calls[-1]
                if queue and queue[0] is entry:
                    queue.pop(0)
            return ret
        for w in entry.get('writes', []):
            data = bytes.fromhex(w['bytes'])
            if 'size' in w and len(data) != int(w['size']):
                self.errors.append(f"{entry['name']}: write of {len(data)} bytes, the case says {w['size']}")
            # At a fixed place (a buffer or the image), or through an argument register.
            address = self.location(w['addr']) if 'addr' in w else args[int(w['arg'])] + int(w.get('offset', 0))
            self.check_memory(address, len(data), write=True, source="import_write")
            ctypes.memmove(address, data, len(data))
        return self.value(entry.get('ret', 0)) & 0xffffffffffffffff

    def dispatch_stub(self, address: int, args: tuple, save: int = 0) -> int:
        queue = self.stub_scripts.get(address)
        name = f'0x{address:08x}'
        if not queue:
            self.errors.append(f'unscripted call to stubbed function {name}')
            self.calls.append({'call': name, 'args': []})
            return 0
        entry = queue.pop(0)
        args = self.call_arguments(entry, args, save)
        self.calls.append(self.call_record(entry, args, save, {'call': name}))
        if entry.get('noreturn'):
            self.stop_at(name)
        for w in entry.get('writes', []):
            # What the real function stored through a pointer argument (e.g. a constructor).
            if 'pointer' in w:
                data = struct.pack('<Q', self.value(f"buf:{w['pointer']}"))
            elif 'guest' in w:
                data = struct.pack('<Q', self.guest(hexint(w['guest'])))
            else:
                data = bytes.fromhex(w['bytes'])
            address = self.location(w['addr']) if 'addr' in w else args[int(w['arg'])] + int(w.get('offset', 0))
            self.check_memory(address, len(data), write=True, source="stub_write")
            ctypes.memmove(address, data, len(data))
        return self.value(entry.get('ret', 0))

    def stop_at(self, name: str) -> None:
        """The case ends in a call that does not return: what the function wrote and called up
        to here is the result; there is no return value and no register state to compare."""
        out = self.observe(self.before, stopped_at=name)
        if self.deliver is None:
            print(f'harness: noreturn stub {name} outside an isolated case', file=sys.stderr)
            os._exit(3)
        self.deliver(out)

    # execution -------------------------------------------------------------------------
    def snapshot(self) -> dict[int, bytes]:
        regions = {}
        for vaddr, memsz, flags in self.boot['loads']:
            if flags & 2:
                regions[IMAGE + vaddr] = ctypes.string_at(IMAGE + vaddr, memsz)
        for start, size in self.buffers.values():
            regions[start] = ctypes.string_at(start, size)
        return regions

    def run(self, target: int) -> dict:
        args = self.case.get('args', {})
        unknown = set(args) - set(ARG_REGS) - {'rax'} - set(XMM_ARGS)
        if unknown:
            raise BadInput(f'unknown argument registers {sorted(unknown)}')
        observed = self.case.get('observe_registers', [])
        allowed = {'rdi', 'rsi', 'rdx', 'rcx', 'r8', 'r9', 'r10', 'r11'}
        if not isinstance(observed, list) or any(reg not in allowed for reg in observed):
            raise BadInput('observe_registers must list caller-saved GPR names supported by the harness')
        stack = [self.value(v) for v in self.case.get('stack', [])]
        if len(stack) % 2:
            stack.append(0)
        self.stack = (ctypes.c_uint64 * max(1, len(stack)))(*stack)
        ctypes.memmove(CODE + STACK_SLOTS, struct.pack('<QQQ', len(stack), ctypes.addressof(self.stack),
                                                       8 * len(stack)), 24)
        self.block[0] = target
        for i, reg in enumerate(ARG_REGS):
            self.block[1 + i] = self.value(args.get(reg, 0))
        self.block[7] = self.value(args.get('rax', 0))
        for reg, off in XMM_ARGS.items():
            raw = bytes.fromhex(args.get(reg, '')).ljust(16, b'\0')[:16]
            ctypes.memmove(ctypes.addressof(self.block) + off, raw, 16)
        before = self.before = self.snapshot()
        ctypes.CFUNCTYPE(None, ctypes.c_void_p)(CODE)(ctypes.addressof(self.block))
        return self.observe(before)

    def observe(self, before: dict[int, bytes], stopped_at: str | None = None) -> dict:
        """The result: return value, preserved and observed registers, memory writes and calls;
        for a case stopped in a noreturn stub (STOPPED_AT), only the writes and calls."""
        for index in self.native:
            self.finish_series(index)
        observed = self.case.get('observe_registers', [])
        after = self.snapshot()
        redzone_writes = []
        for start, expected, name in self.redzones:
            actual = ctypes.string_at(start, len(expected))
            changed = [i for i, (old, new) in enumerate(zip(expected, actual)) if old != new]
            if changed:
                redzone_writes.append({"buffer": name, "first_offset": self.buffers[name][1] + changed[0],
                                       "changed_bytes": len(changed)})
        out: dict = {'id': self.case.get('id', 'case')}
        returns = self.case.get('returns', 'i64')
        rax, rdx = self.block[7], self.block[8]
        xmm0 = bytes(ctypes.string_at(ctypes.addressof(self.block) + 72, 16))
        xmm1 = bytes(ctypes.string_at(ctypes.addressof(self.block) + 88, 16))
        ret = {'i8': {'rax': f'0x{rax & 0xff:x}'},
               'i32': {'rax': f'0x{rax & 0xffffffff:x}'},
               'i64': {'rax': self.describe(rax)},
               'i128': {'rax': f'0x{rax:x}', 'rdx': f'0x{rdx:x}'},
               'f32': {'xmm0': xmm0[:4].hex()},
               'f64': {'xmm0': xmm0[:8].hex()},
               'vec': {'xmm0': xmm0.hex(), 'xmm1': xmm1.hex()},
               'v128': {'xmm0': xmm0.hex()},
               'void': {}}.get(returns)
        if ret is None:
            raise BadInput(f'unknown returns type {returns}')
        out['ret'] = ret
        regs = dict(zip(SENTINELS, self.block[13:19]))
        out['preserved'] = {r: 'kept' if regs[r] == SENTINELS[r] else f'0x{regs[r]:x}' for r in SENTINELS}
        out['preserved']['rsp'] = 'kept' if self.block[20] == self.block[19] else 'unbalanced'
        if stopped_at is not None:
            out['ret'], out['preserved'], out['stopped_at'] = {}, {}, stopped_at
            observed = []
        register_values = {
            'rdi': f'0x{self.block[21]:x}', 'rsi': f'0x{self.block[22]:x}',
            'rdx': f'0x{self.block[8]:x}',
            'rcx': f'0x{self.block[23]:x}', 'r8': f'0x{self.block[24]:x}',
            'r9': f'0x{self.block[25]:x}', 'r10': f'0x{self.block[26]:x}',
            'r11': f'0x{self.block[27]:x}',
        }
        out['observed_registers'] = sorted(set(observed))
        out['registers'] = {reg: register_values[reg] for reg in out['observed_registers']}
        writes = []
        for start, old in before.items():
            new = after[start]
            if old == new:
                continue
            i, n = 0, len(old)
            while i < n:
                if old[i] == new[i]:
                    i += 1
                    continue
                j = i
                while j < n and old[j] != new[j]:
                    j += 1
                writes.append({'addr': self.describe(start + i), 'bytes': new[i:j].hex()})
                i = j
        out['writes'] = writes
        unset = self.unset_stack_copies()
        if unset:
            out['unset_stack_copies'] = unset
        out['access_trace'] = self.access_trace
        out['access_trace_scope'] = "harness-mediated scripted accesses; guest instructions are not instrumented"
        out['redzone_writes'] = redzone_writes
        if redzone_writes:
            out.setdefault('errors', []).append('buffer redzone modified: ' + json.dumps(redzone_writes, sort_keys=True))
        out['calls'] = self.calls
        if self.errors:
            out['errors'] = self.errors
        return out


_initialized: dict[str, ctypes.CDLL] = {}
_keep_alive: list = []


def load_replacement(lib_path: str, symbol: str, size: int) -> int:
    """dlopen the game library, run its bbgame_init (once per library) with a loader that
    installs no hooks, and return the address of SYMBOL."""
    lib = _initialized.get(lib_path)
    if lib is None:
        lib = ctypes.CDLL(lib_path)
        hook = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_uint64, ctypes.c_uint64, ctypes.c_void_p)(lambda o, s, t: 0)
        _keep_alive.append(hook)

        class Host(ctypes.Structure):
            _fields_ = [('version', ctypes.c_uint32), ('image', ctypes.c_void_p),
                        ('image_size', ctypes.c_uint64), ('install_hook', ctypes.c_void_p)]
        host = Host(1, IMAGE, size, ctypes.cast(hook, ctypes.c_void_p).value)
        if lib.bbgame_init(ctypes.byref(host)):
            raise BadInput('bbgame_init failed')
        _initialized[lib_path] = lib
    try:
        return ctypes.cast(getattr(lib, symbol), ctypes.c_void_p).value
    except AttributeError as error:
        raise BadInput(f'{symbol} is not exported by {os.path.basename(lib_path)}') from error


def run_case(machine: Machine, case: dict, address: str, target: int | None, deliver=None) -> dict:
    """One case. DELIVER takes the result of a case that ends in a noreturn stub and does not
    come back (it leaves the forked process)."""
    if case.get('address') != address:
        raise BadInput(f'case is for {case.get("address")}, not {address}')
    run = Run(machine.boot, case)
    run.deliver = deliver
    run.setup(machine)
    return run.run(target if target is not None else run.guest(int(address, 0)))


def _trace_import_targets(boot: dict, case: dict) -> list[dict]:
    """Describe generated import bridges so an out-of-range edge names its external call."""
    scripted_names = {nid(entry["name"]): entry["name"] for entry in case.get("imports", [])}
    targets = []
    for index, raw in enumerate(boot["names"]):
        symbol = raw.split("#", 1)[0]
        targets.append({"name": scripted_names.get(symbol, symbol),
                        "entry": CODE + PAGE + 16 * index,
                        "entry_end": CODE + PAGE + 16 * index + 16,
                        "wrapper": IMPSTUB + IMPSTUB_SIZE * index,
                        "wrapper_end": IMPSTUB + IMPSTUB_SIZE * (index + 1)})
    return targets


def without_core_dumps() -> None:
    """In a forked case, a fault is a result (a wrong replacement, or a mutant writing through an
    integer), not a crash to keep: without this every one stores a core of the whole mapped
    image, which took most of a family run's time and filled the disk."""
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))


def _run_isolated(machine: Machine, case: dict, address: str, target: int | None,
                  timeout: int, trace: bool, trace_limit: int, replacement_lib: str | None) -> dict:
    import signal
    r, w = os.pipe()
    pid = os.fork()
    if pid == 0:
        os.close(r)
        without_core_dumps()
        signal.alarm(timeout)
        try:
            if trace:
                sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
                import instruction_trace
                instruction_trace.trace_me()
            else:
                fix_time_stamp_counter()

            def deliver(stopped: dict) -> None:
                with os.fdopen(w, 'w') as stream:
                    json.dump(stopped, stream, sort_keys=True)
                os._exit(0)
            result = run_case(machine, case, address, target, deliver)
            code = 0
        except BadInput as error:
            result, code = {'bad_input': str(error)}, 3
        except Exception as error:
            result, code = {'bad_input': f'instruction tracing failed: {error}'}, 3
        with os.fdopen(w, 'w') as stream:
            json.dump(result, stream, sort_keys=True)
        os._exit(code)
    os.close(w)
    trace_result = None
    if trace:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import instruction_trace
        target_address = target if target is not None else IMAGE + int(address, 0) - EBOOT_BASE
        try:
            trace_result = instruction_trace.trace_child(pid, target_address, machine.boot, case,
                                                        replacement_lib, trace_limit,
                                                        import_targets=_trace_import_targets(machine.boot, case))
        except (OSError, ValueError, instruction_trace.TraceUnavailable) as error:
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            try:
                os.waitpid(pid, 0)
            except ChildProcessError:
                pass
            os.close(r)
            raise BadInput(f'instruction tracing unavailable: {error}') from error
    with os.fdopen(r) as stream:
        data = stream.read()
    if trace_result is not None and '_tracee_wait_status' in trace_result:
        status = trace_result.pop('_tracee_wait_status')
    else:
        _, status = os.waitpid(pid, 0)
    if os.WIFSIGNALED(status):
        sig = os.WTERMSIG(status)
        result = {'fault': f'timeout after {timeout} s' if sig == signal.SIGALRM else f'signal {sig}'}
    elif os.WEXITSTATUS(status) == 3:
        raise BadInput(json.loads(data)['bad_input'])
    elif os.WEXITSTATUS(status) != 0 or not data:
        result = {'fault': f'exit {os.WEXITSTATUS(status)}'}
    else:
        result = json.loads(data)
    if trace_result is not None:
        result['instruction_trace'] = trace_result
    return result


def batch(machine: Machine, cases_dir: str, address: str, target: int | None, timeout: int,
          trace: bool = False, trace_limit: int = 100_000,
          replacement_lib: str | None = None) -> dict:
    """Every *.json in CASES_DIR, each in a fork of the mapped machine: a crash or a hang loses
    only that case. Returns {file stem: result}."""
    import glob
    out = {}
    for path in sorted(glob.glob(os.path.join(cases_dir, '*.json'))):
        if os.path.basename(path) == 'abi.json':
            continue
        stem = os.path.splitext(os.path.basename(path))[0]
        with open(path) as f:
            case = json.load(f)
        try:
            out[stem] = _run_isolated(machine, case, address, target, timeout, trace,
                                      trace_limit, replacement_lib)
        except BadInput as error:
            raise BadInput(f'{stem}: {error}') from error
        out[stem]['id'] = stem
    return out


def run_plan(machine: Machine, plan: list, image_size: int, timeout: int) -> dict:
    """Every entry of a family plan (docs/FAMILIES.md), each in a fork of the one mapped machine:
    {"key", "address", "case", and for a replacement "replacement" and "lib"}. Libraries are
    loaded once each. Returns {key: result}."""
    targets: dict[tuple[str, str], int] = {}
    out = {}
    for entry in plan:
        key, address, case = entry['key'], entry['address'], entry['case']
        target = None
        if entry.get('replacement'):
            lib, symbol = entry['lib'], entry['replacement']
            if (lib, symbol) not in targets:
                targets[(lib, symbol)] = load_replacement(lib, symbol, image_size)
            target = targets[(lib, symbol)]
        try:
            out[key] = _run_isolated(machine, case, address, target, timeout, False, 0, None)
        except BadInput as error:
            raise BadInput(f'{key}: {error}') from error
        out[key]['id'] = case.get('id', key)
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--elf', required=True, help='the executable (eboot.elf)')
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument('--case', help='one case file; prints its result')
    g.add_argument('--cases', help='a directory of case files; prints {file stem: result}')
    g.add_argument('--plan', help='a family plan (JSON list of entries, each with its own address, case and '
                   'replacement); prints {key: result}')
    ap.add_argument('--address')
    ap.add_argument('--replacement')
    ap.add_argument('--lib')
    ap.add_argument('--timeout', type=int, default=20, help='per case, batch mode')
    ap.add_argument('--trace-instructions', action='store_true',
                    help='trace bounded x86-64 guest/replacement memory operands (Linux + Capstone 5)')
    ap.add_argument('--trace-instruction-limit', type=int, default=100_000,
                    help='maximum single-stepped instructions per case')
    ap.add_argument('--patch', help='a community patch file (XML); with --patch-name, its bytes are written '
                    'into the image first (to check an option against the patch it replaces)')
    ap.add_argument('--patch-name')
    a = ap.parse_args()
    # Verification is background work: keep the machine responsive (BB_NICE=0 to disable).
    try:
        os.nice(int(os.environ.get('BB_NICE', '10')))
    except OSError:
        pass
    try:
        boot = open_executable(a.elf)
        machine = Machine(boot)
        if a.patch:
            if not a.patch_name:
                raise BadInput('--patch needs --patch-name')
            sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
            from patch_overlap import patch_bytes
            for addr, data in patch_bytes(a.patch, a.patch_name):
                if not EBOOT_BASE <= addr < EBOOT_BASE + boot['size'] - len(data):
                    raise BadInput(f'patch line at 0x{addr:08x} is outside the image')
                ctypes.memmove(IMAGE + addr - EBOOT_BASE, data, len(data))
        if a.plan:
            with open(a.plan) as f:
                result = run_plan(machine, json.load(f), boot['size'], a.timeout)
            json.dump(result, sys.stdout, sort_keys=True)
            print()
            return 0
        if not a.address:
            raise BadInput('--address is required with --case or --cases')
        target = None
        if a.replacement:
            if not a.lib:
                raise BadInput('--replacement needs --lib')
            target = load_replacement(a.lib, a.replacement, boot['size'])
        if a.trace_instruction_limit < 1 or a.trace_instruction_limit > 10_000_000:
            raise BadInput('--trace-instruction-limit must be 1..10000000')
        if a.case:
            with open(a.case) as f:
                result = _run_isolated(machine, json.load(f), a.address, target, a.timeout,
                                       a.trace_instructions, a.trace_instruction_limit, a.lib)
        else:
            result = batch(machine, a.cases, a.address, target, a.timeout,
                           a.trace_instructions, a.trace_instruction_limit, a.lib)
    except (OSError, ValueError, KeyError, BadInput, json.JSONDecodeError, AttributeError) as e:
        print(f'harness: {e}', file=sys.stderr)
        return 3
    json.dump(result, sys.stdout, sort_keys=True)
    print()
    return 0


if __name__ == '__main__':
    sys.exit(main())
