# SPDX-License-Identifier: GPL-2.0-or-later
"""tools/harness.py and verify.py compare on a synthetic image: no game data needed.

The image holds one function at offset 0 (PS4 address 0x400000):

    f(out): calls import 0 (via its GOT slot) with (7, &local); local += *glob_ptr;
            *out = local; glob2 = (uint32)local

Data page at 0x1000: got0 (import 0), glob = 0x100, glob_ptr -> glob (base-relative relocation),
glob2. A correct native replacement must give the same result, a broken one must not.
"""
import base64
import hashlib
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLS = os.path.join(ROOT, 'tools')
sys.path.insert(0, TOOLS)
import verify  # noqa: E402
import automation_pipeline  # noqa: E402
import differential  # noqa: E402
from pathlib import Path

CODE = bytes.fromhex('534889fb4883ec10bf070000004889e6ff15ea0f0000488b0424488b0def0f0000'
                     '4803014889038905eb0f00004883c4105bc3')
# At 0x400800: return [rsp+8] + [rsp+16] + [rsp+24] (three stack arguments).
STACK_CODE = bytes.fromhex('488b442408' '4803442410' '4803442418' 'c3')
DATA = bytes.fromhex('0000000000000000000100000000000008100000000000000000000000000000')
SIZE = 0x1020

REPLACEMENT_C = r'''
#include <stdint.h>
typedef struct { uint32_t version; unsigned char *image; uint64_t image_size;
                 int (*install_hook)(uint64_t, uint64_t, const void *); } host_t;
static unsigned char *img;
int bbgame_init(const host_t *h) { img = h->image; return 0; }
typedef int (*import_fn)(int, uint64_t *);
void replacement(uint64_t *out)
{
    uint64_t local;
    (*(import_fn *)(img + 0x1000))(7, &local);
    local += **(uint64_t **)(img + 0x1010);
    BRANCH
    OUT_WRITE
    GLOBAL_WRITE
}
'''


def nid(name):
    digest = hashlib.sha1(name.encode() + bytes.fromhex('518d64a635ded8c1e6b039b1c3e55230')).digest()[:8][::-1]
    return base64.b64encode(digest).decode().rstrip('=').replace('/', '-')


def stacked_callback_calls(start, targets):
    """Authored SysV calls at changing stack depths, with a pointer and scalar overflow arg.

    RDI is a fixture buffer retained in R12. Each call has a new seventh pointer, eighth
    integer and XMM0 bit pattern. Only RDI/ESI and those explicit overflow/float inputs are
    observed; the other caller-saved argument registers are deliberately unspecified here.
    """
    code = bytearray(bytes.fromhex('4154 4989fc'))  # push r12; mov r12,rdi
    float_bits = (0x3f800000, 0xc0200000, 0x7fc12345)
    for i, target in enumerate(targets):
        code += bytes.fromhex('4883ec10 498d4424') + bytes([8 + 12 * i])
        code += bytes.fromhex('48890424 48c7442408') + struct.pack('<I', 0x1111 * (i + 1))
        code += bytes.fromhex('4c89e7 be') + struct.pack('<I', 0x11 + i)
        code += b'\xb8' + struct.pack('<I', float_bits[i]) + bytes.fromhex('660f6ec0')
        code += b'\xe8' + struct.pack('<i', target - (start + len(code) + 5))
    code += bytes.fromhex('4883c4') + bytes([16 * len(targets)]) + bytes.fromhex('415c c3')
    return bytes(code)


def boot_image(stacked_imports=False):
    """The synthetic executable: code (with the stack-argument function at 0x800) and a data page
    whose first word is the import's slot and whose word at +0x10 points at +0x8."""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import ps4elf
    code = bytearray(0x1000)
    code[:len(CODE)] = CODE
    code[0x800:0x800 + len(STACK_CODE)] = STACK_CODE
    code[0x900:0x906] = bytes.fromhex('b807000000c3')
    code[0x910:0x912] = bytes.fromhex('ebfe')
    code[0x920:0x928] = bytes.fromhex('48c7c707000000c3')
    code[0x930:0x936] = bytes.fromhex('ba09000000c3')
    # Deliberately writes one byte beyond an eight-byte declared buffer. The payload remains
    # mapped, so the deterministic redzone check must report the exact overflow offset.
    code[0x940:0x945] = bytes.fromhex('c6470801c3')
    # Explicit guest memory operands for the instruction tracer: load then a same-value store.
    code[0x950:0x955] = bytes.fromhex('8b07 8906 c3')
    # One-byte out-of-bounds read and same-value write into the mapped redzone.
    code[0x960:0x969] = bytes.fromhex('0fb64704 884704 c3')
    # Unaligned 32-bit read, followed by return.
    code[0x970:0x976] = bytes.fromhex('8b4701 c3')
    # Aliased and overlapping pointer test: read two bytes, then write two at rsi.
    code[0x980:0x987] = bytes.fromhex('66 8b07 66 8906 c3')
    code[0x990:0x993] = bytes.fromhex('8b07 c3')
    # POP memory destinations use the incremented RSP. Save the real return stack, point RSP
    # at a fixture buffer, pop into an RSP-relative destination, restore RSP, then return.
    code[0x9a0:0x9a0 + 13] = bytes.fromhex('48 89e0 48 89fc 8f0424 4889c4 c3')
    code[0x9b0:0x9b0 + 14] = bytes.fromhex('48 89e0 48 89fc 8f442408 4889c4 c3')
    # SIB: [rsp + rcx*8 + 8], with rcx=1, so destination is entry RSP + 24.
    code[0x9c0:0x9c0 + 19] = bytes.fromhex('48 89e0 48 89fc b901000000 8f44cc08 4889c4 c3')
    # PUSH [rsp] reads from pre-decrement RSP and stores at RSP-8. Used to guard the
    # neighboring stack-instruction semantics while POP's special case is corrected.
    code[0x9e0:0x9e0 + 17] = bytes.fromhex('48 89e0 48 83c708 48 89fc ff3424 4889c4 c3')
    # Unsupported-memory fixtures stop before execution and must produce actionable gaps.
    code[0xa00:0xa02] = bytes.fromhex('a4c3')                         # movsb
    code[0xa10:0xa13] = bytes.fromhex('f3a4c3')                       # rep movsb
    code[0xa20:0xa23] = bytes.fromhex('f2aec3')                       # repne scasb
    code[0xa28:0xa2b] = bytes.fromhex('f3a6c3')                       # repe cmpsb
    code[0xa30:0xa35] = bytes.fromhex('c5fe6f07c3')                   # vmovdqu ymm0, [rdi]
    code[0xa40:0xa47] = bytes.fromhex('62f17f086f07c3')               # evex vmovdqu8
    code[0xa50:0xa53] = bytes.fromhex('0f05c3')                       # syscall
    code[0xa60:0xa63] = bytes.fromhex('d7c3')                         # xlatb
    code[0xa70:0xa74] = bytes.fromhex('0fae07c3')                      # fxsave [rdi]
    code[0xa80:0xa85] = bytes.fromhex('f00fc107c3')                   # lock xadd [rdi], eax
    code[0xa90:0xa9e] = bytes.fromhex('4889e2 4889fc 6650 6658 4889d4 c3')
    code[0xab0:0xab5] = bytes.fromhex('f20f1007c3')                   # scalar SSE movsd xmm0, [rdi]
    code[0xac0:0xac5] = bytes.fromhex('660ff7c1c3')                   # maskmovdqu [rdi], xmm1 implicit
    code[0xad0:0xad6] = bytes.fromhex('660f38f807c3')                 # movdir64b: implicit dest via RAX
    code[0xae0:0xae4] = bytes.fromhex('0f1c07c3')                     # cldemote [rdi], unclassified access
    code[0xaf0:0xaf3] = bytes.fromhex('0fa0c3')                       # push fs, width is not inferred
    code[0xaf8:0xafb] = bytes.fromhex('0fa1c3')                       # pop fs changes segment state
    code[0xb00:0xb05] = bytes.fromhex('c5f9f7c1c3')                   # vmaskmovdqu uses implicit RDI
    code[0xb10:0xb15] = bytes.fromhex('480fc70fc3')                   # cmpxchg16b [rdi], implicit atomic
    code[0xb20:0xb26] = bytes.fromhex('f3480faec7c3')                 # rdfsbase rdi, changes address state
    code[0xb30:0xb34] = bytes.fromhex('0fc7f0c3')                     # rdrand eax, nondeterministic
    code[0xb40:0xb46] = bytes.fromhex('f3480faee8c3')                 # incsspq rax, implicit shadow stack
    # A guest function calls a local import thunk; the thunk jumps through the imported GOT
    # slot to the harness bridge, matching the eboot -> sceKernelClockGettime boundary shape.
    code[0xb50:0xb61] = bytes.fromhex('4883ec084889fee8140000004883c408c3')
    code[0xb70:0xb76] = bytes.fromhex('ff258a040000')                 # jmp [rip + 0x48a] -> 0x1000
    # Preserve the buffer pointer and loop counter around 33 calls to the same import thunk.
    repeated_import = bytes.fromhex('53 4154 4883ec08 4989fc bb21000000 '
                                    '4c89e7 4c89e6 e8d6ffffff ffcb 75f1 '
                                    '4883c408 415c 5b c3')
    code[0xb80:0xb80 + len(repeated_import)] = repeated_import
    # Conditional paths with stable direct branch targets for CFG coverage tests.
    code[0xc00:0xc11] = bytes.fromhex('83ff00 7406 b801000000 c3 b802000000 c3')
    # Copies a stack dword it never wrote into [rdi], as an original copies a struct field it
    # never set: sub rsp, 0x18; mov eax, [rsp+4]; mov [rdi], eax; add rsp, 0x18; ret.
    code[0xc11:0xc20] = bytes.fromhex('4883ec18 8b442404 8907 4883c418 c3')
    # A two-iteration loop covers both the taken and fallthrough outcomes of JNZ.
    code[0xc20:0xc2a] = bytes.fromhex('b902000000 ffc9 75fc c3')
    # Project-owned address arithmetic: an undeclared address expression is not a load.
    code[0xc40:0xc45] = bytes.fromhex('8d447707 c3')                 # lea eax, [rdi+rsi*2+7]
    # A real dereference through the computed address must still be checked.
    code[0xc50:0xc58] = bytes.fromhex('488d4708 0fb600 c3')
    # Reserve entries after resizing writes, before the independent callback fixtures.
    # These synthetic functions preserve RAX, replace AL, and add stack words.
    code[0xbb0:0xbb1] = bytes.fromhex('c3')
    code[0xbc0:0xbc3] = bytes.fromhex('b0a5c3')
    code[0xbd0:0xbdb] = bytes.fromhex('48034424084803442410c3')
    code[0xbe0:0xbe3] = bytes.fromhex('9c58c3')                    # pushfq; pop rax; ret
    # Returns rsi - rdi: the distance between two buffers, as a heap computes a block's size.
    code[0xbf0:0xbf7] = bytes.fromhex('4889f0 4829f8 c3')
    code[0xc60:0xc68] = bytes.fromhex('8d047509000000 c3')         # lea eax, [rsi*2+9], no base
    # Float arguments past the second: xmm0, xmm1 = xmm2, xmm3; xmm4, xmm5; xmm6, xmm7.
    code[0xc68:0xc6f] = bytes.fromhex('0f28c2 0f28cb c3')
    code[0xc70:0xc77] = bytes.fromhex('0f28c4 0f28cd c3')
    code[0xc78:0xc7f] = bytes.fromhex('0f28c6 0f28cf c3')
    # Tail calls preserve the fixture's six GP registers, overflow slots and XMM0 exactly.
    # A second import is enabled only for the new cases; existing images keep their layout.
    code[0xc80:0xc86] = bytes.fromhex('ff25') + struct.pack('<i', 0x1000 - 0xc86)
    code[0xca0:0xca5] = b'\xe9' + struct.pack('<i', 0xef0 - 0xca5)
    # Two time-stamp counter reads stored at [rdi] and [rdi+8], as the frame profiler stores its
    # markers; then rdtscp stored at [rdi] (runtime/fixed_tsc.c).
    code[0xc88:0xc98] = bytes.fromhex('0f31 8907 895704 0f31 894708 89570c c3')
    code[0xc98:0xc9e] = bytes.fromhex('0f01f9 8907 c3')
    code[0xe10:0xe16] = bytes.fromhex('ff25') + struct.pack('<i', 0x1020 - 0xe16)
    # A call that does not return (a throw): mov byte [rdi], 0x5a; sub rsp, 8 (the call's
    # alignment); call 0xef0; ud2.
    code[0xcb0:0xcbe] = (bytes.fromhex('c6075a 4883ec08 e8') + struct.pack('<i', 0xef0 - 0xcbc)
                         + bytes.fromhex('0f0b'))
    # Three calls reach the same callback at distinct entry RSPs, then another variant
    # alternates between adjacent wrapper slots to catch overlapping native save areas.
    for start, targets, limit in (
            (0xcc0, (0xb70,) * 3, 0xd60),
            (0xd60, (0xef0,) * 3, 0xe10),
            (0xe20, (0xb70, 0xe10, 0xb70), 0xef0),
            (0xf20, (0xef0, 0xf00, 0xef0), 0x1000)):
        calls = stacked_callback_calls(start, targets)
        assert start + len(calls) <= limit
        code[start:start + len(calls)] = calls
    code[0xef0] = code[0xf00] = 0xc3  # authored custom-stub entries; each has 16 bytes of room
    data = DATA + (bytes(8) if stacked_imports else b'')
    symbols = [(nid('testImport') + '#A#A', ps4elf.STT_FUNC, None)]
    jump_slots = [(0x1000, ps4elf.R_X86_64_JUMP_SLOT, 1, 0)]
    if stacked_imports:
        symbols.append((nid('secondImport') + '#A#A', ps4elf.STT_FUNC, None))
        jump_slots.append((0x1020, ps4elf.R_X86_64_JUMP_SLOT, 2, 0))
    return ps4elf.build(
        segments=[(0, bytes(code), 0x1000, 5), (0x1000, data, len(data), 6)],
        symbols=symbols,
        relocations=[(0x1010, ps4elf.R_X86_64_RELATIVE, 0, 0x1008)],
        jump_slots=jump_slots)


CASE = {
    'schema': 1, 'address': '0x00400000', 'id': 'synthetic', 'returns': 'void',
    'args': {'rdi': 'buf:out'},
    'buffers': {'out': {'size': 8}},
    'imports': [{'name': 'testImport', 'argc': 2, 'ret': 0,
                 'writes': [{'arg': 1, 'offset': 0, 'bytes': struct.pack('<Q', 0x1234).hex()}]}],
}


@unittest.skipUnless(sys.platform == 'linux' and shutil.which(os.environ.get('CC', 'cc')),
                     'needs Linux x86-64 and a C compiler')
class Harness(unittest.TestCase):
    def test_original_preflight_traces_native_fixture_and_skips_abi_manifest(self):
        directory = Path(self.d) / 'preflight'
        directory.mkdir()
        case = {'schema': 1, 'address': '0x00400900', 'id': 'input-id', 'returns': 'i64',
                'args': {}, 'buffers': {}, 'memory': [], 'imports': [], 'stubs': []}
        (directory / 'fixture.json').write_text(json.dumps(case))
        (directory / 'abi.json').write_text(json.dumps({'calling_convention': 'synthetic metadata'}))
        result = differential.run_original(Path(self.boot), directory, case['address'], 5, True, 100)
        self.assertEqual(len(result['cases']), 1)
        execution, = result['cases']
        self.assertEqual(execution['id'], 'fixture')
        self.assertEqual(execution['ret']['rax'], '0x7')
        self.assertTrue(execution['instruction_trace']['complete'])
        self.assertEqual(execution['instruction_trace']['instructions'], 2)
        self.assertTrue(execution['instruction_trace']['control_flow_coverage']['feedback_eligible'])

    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.boot = os.path.join(self.d, 'eboot.elf')
        with open(self.boot, 'wb') as f:
            f.write(boot_image())
        self.case = os.path.join(self.d, 'case.json')
        with open(self.case, 'w') as f:
            json.dump(CASE, f)

    def tearDown(self):
        shutil.rmtree(self.d)

    def side(self, lib=None):
        return self.side_case(self.case, lib, '0x00400000')

    def side_case(self, case_path, lib=None, address='0x00400000'):
        cmd = [sys.executable, os.path.join(TOOLS, 'harness.py'), '--elf', self.boot,
               '--case', case_path, '--address', address]
        if lib:
            cmd += ['--replacement', 'replacement', '--lib', lib]
        if getattr(self, 'trace_instructions', False):
            cmd += ['--trace-instructions', '--trace-instruction-limit', '10000']
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def traced_case(self, case, address):
        path = os.path.join(self.d, f'trace-{address}.json')
        with open(path, 'w') as stream:
            json.dump(case, stream)
        self.trace_instructions = True
        try:
            return self.side_case(path, address=address)
        finally:
            self.trace_instructions = False

    def test_entry_rax_seed_preserves_full_width_and_partial_byte_results(self):
        for seed in (0, 1, 0x123456789abcde00, 0xffffffffffffffff):
            for address, expected in (('0x00400bb0', seed),
                                      ('0x00400bc0', (seed & ~0xff) | 0xa5)):
                with self.subTest(seed=hex(seed), address=address):
                    case = {'schema': 1, 'address': address, 'id': 'entry-rax',
                            'returns': 'i64', 'args': {'rax': hex(seed)},
                            'buffers': {}, 'memory': [], 'imports': [], 'stubs': []}
                    Path(self.case).write_text(json.dumps(case))
                    result = self.side_case(self.case, address=address)
                    self.assertEqual(result['ret']['rax'], hex(expected))
                    self.assertTrue(all(value == 'kept' for value in result['preserved'].values()))

    def test_entry_rax_seed_survives_odd_and_even_stack_argument_counts(self):
        seed = 0x1234567800000001
        for stack in ([7], [7, 11], [7, 11, 19]):
            with self.subTest(stack=stack):
                case = {'schema': 1, 'address': '0x00400bd0', 'id': 'rax-stack',
                        'returns': 'i64', 'args': {'rax': hex(seed)}, 'stack': stack,
                        'buffers': {}, 'memory': [], 'imports': [], 'stubs': []}
                Path(self.case).write_text(json.dumps(case))
                result = self.side_case(self.case, address=case['address'])
                self.assertEqual(result['ret']['rax'], hex(seed + sum(stack[:2])))
                self.assertTrue(all(value == 'kept' for value in result['preserved'].values()))

    def test_stack_setup_preserves_defined_entry_status_flags(self):
        # The loop exits after TEST on a zero count. AF is undefined, so compare only the
        # defined CF/PF/ZF/SF/OF bits rather than requiring a complete RFLAGS constant.
        defined_status_mask = 0x8c5
        zero_status_flags = 0x44
        for stack in ([], [7], [7, 11], [7, 11, 19]):
            for seed in (0, 0x1234567800000001, 0xffffffffffffffff):
                with self.subTest(stack=stack, seed=hex(seed)):
                    case = {'schema': 1, 'address': '0x00400be0', 'id': 'entry-status-flags',
                            'returns': 'i64', 'args': {'rax': hex(seed)}, 'stack': stack,
                            'buffers': {}, 'memory': [], 'imports': [], 'stubs': []}
                    Path(self.case).write_text(json.dumps(case))
                    result = self.side_case(self.case, address=case['address'])
                    self.assertEqual(int(result['ret']['rax'], 0) & defined_status_mask, zero_status_flags)
                    self.assertTrue(all(value == 'kept' for value in result['preserved'].values()))

    def test_omitted_entry_rax_stays_zero_across_batched_cases(self):
        directory = Path(self.d) / 'rax-batch'
        directory.mkdir()
        for index, args in enumerate(({'rax': '0x123456789abcdef0'}, {})):
            case = {'schema': 1, 'address': '0x00400bb0', 'id': str(index),
                    'returns': 'i64', 'args': args, 'buffers': {}, 'memory': [],
                    'imports': [], 'stubs': []}
            (directory / (str(index) + '.json')).write_text(json.dumps(case))
        cmd = [sys.executable, os.path.join(TOOLS, 'harness.py'), '--elf', self.boot,
               '--cases', str(directory), '--address', '0x00400bb0']
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        cases = json.loads(result.stdout)
        self.assertEqual(cases['0']['ret']['rax'], '0x123456789abcdef0')
        self.assertEqual(cases['1']['ret']['rax'], '0x0')

    def test_instruction_trace_records_unaligned_read_and_same_value_write(self):
        case = {'schema': 1, 'address': '0x00400950', 'id': 'read-write', 'returns': 'void',
                'args': {'rdi': 'buf:source', 'rsi': 'buf:output'},
                'buffers': {'source': {'size': 4, 'bytes': '78563412'},
                            'output': {'size': 8, 'bytes': '7856341200000000'}},
                'memory': [], 'imports': [], 'stubs': []}
        result = self.traced_case(case, '0x00400950')
        trace = result['instruction_trace']
        self.assertTrue(trace['complete'], trace)
        buffer_events = [event for event in trace['events'] if event['region'].startswith('buf:')]
        self.assertEqual([(event['access'], event['width']) for event in buffer_events],
                         [('read', 4), ('write', 4)])
        self.assertEqual(buffer_events[0]['region'], 'buf:source')
        self.assertEqual(buffer_events[1]['before'], buffer_events[1]['after'])
        self.assertTrue(buffer_events[1]['valid_region'])
        stack_event = next(event for event in trace['events'] if event['region'] == 'host_stack')
        self.assertEqual((stack_event['access'], stack_event['width']), ('read', 8))

    def test_instruction_trace_marks_one_byte_out_of_bounds_read_and_write(self):
        case = {'schema': 1, 'address': '0x00400960', 'id': 'oob', 'returns': 'void',
                'args': {'rdi': 'buf:source', 'rsi': 'buf:output'},
                'buffers': {'source': {'size': 4, 'bytes': 'aabbccdd'},
                            'output': {'size': 4, 'bytes': '00000000'}},
                'memory': [], 'imports': [], 'stubs': []}
        result = self.traced_case(case, '0x00400960')
        events = [event for event in result['instruction_trace']['events'] if event['region'] != 'host_stack']
        self.assertEqual([(event['access'], event['width'], event['valid_region'])
                          for event in events], [('read', 1, False), ('write', 1, False)])
        self.assertEqual(events[0]['region'], 'unmapped_or_undeclared')
        self.assertEqual(events[1]['before'], events[1]['after'])

    def test_instruction_trace_tracks_aliasing_and_unaligned_access(self):
        case = {'schema': 1, 'address': '0x00400970', 'id': 'unaligned', 'returns': 'i32',
                'args': {'rdi': 'buf:shared+0x1'},
                'buffers': {'shared': {'size': 8, 'bytes': '00 78563412 000000'.replace(' ', '')}},
                'memory': [], 'imports': [], 'stubs': []}
        result = self.traced_case(case, '0x00400970')
        event = next(event for event in result['instruction_trace']['events'] if event['region'] == 'buf:shared')
        self.assertEqual((event['access'], event['width'], event['region_offset']), ('read', 4, '+0x2'))
        alias = dict(case, address='0x00400980', id='alias', returns='void',
                     args={'rdi': 'buf:shared', 'rsi': 'buf:shared'})
        aliased = [event for event in self.traced_case(alias, '0x00400980')['instruction_trace']['events']
                   if event['region'] == 'buf:shared']
        self.assertEqual([(event['access'], event['width']) for event in aliased],
                         [('read', 2), ('write', 2)])
        self.assertEqual(aliased[0]['address'], aliased[1]['address'])
        overlapping = dict(alias, id='overlap', args={'rdi': 'buf:shared', 'rsi': 'buf:shared+0x1'})
        overlapped = [event for event in self.traced_case(overlapping, '0x00400980')['instruction_trace']['events']
                      if event['region'] == 'buf:shared']
        self.assertEqual([event['region_offset'] for event in overlapped], ['+0x0', '+0x1'])

    def _rsp_fixture(self, address, size, args=None):
        case = {'schema': 1, 'address': address, 'id': f'pop-rsp-{address}', 'returns': 'void',
                'args': {'rdi': 'buf:stack', **(args or {})},
                'buffers': {'stack': {'size': size, 'bytes': '8877665544332211' + '00' * (size - 8)}},
                'memory': [], 'imports': [], 'stubs': []}
        return self.traced_case(case, address)

    def _stack_buffer_events(self, result):
        return [event for event in result['instruction_trace']['events']
                if event['region'] == 'buf:stack']

    def _unsupported_instruction_case(self, address, args=None):
        case = {'schema': 1, 'address': address, 'id': f'unsupported-{address}', 'returns': 'void',
                'args': args or {'rdi': 'buf:memory', 'rsi': 'buf:source', 'rcx': 1},
                'buffers': {'memory': {'size': 128}, 'source': {'size': 128}},
                'memory': [], 'imports': [], 'stubs': []}
        return self.traced_case(case, address)

    def _assert_incomplete_instruction(self, address, capability, mnemonic):
        result = self._unsupported_instruction_case(address)
        trace = result['instruction_trace']
        self.assertFalse(trace['complete'], trace)
        self.assertEqual(trace['stop_reason'], 'unsupported_instruction')
        self.assertEqual(trace['instructions'], 0, 'unsupported instruction must not execute')
        gap = trace['gaps'][0]
        self.assertEqual(trace['control_flow_coverage']['status'], 'unavailable')
        self.assertFalse(trace['control_flow_coverage']['feedback_eligible'])
        self.assertEqual(gap['mnemonic'], mnemonic)
        self.assertEqual(gap['capability'], capability)
        self.assertIn('0x', gap['instruction'])
        compared = verify.compare(
            {'schema': 1, 'address': address, 'cases': [{'id': 'same', **result}]},
            {'schema': 1, 'address': address, 'cases': [{'id': 'same', **result}]})
        self.assertEqual(compared['failed'], 1)
        self.assertIn(gap['instruction'], compared['failures'][0]['diffs'][0])
        self.assertIn(mnemonic, compared['failures'][0]['diffs'][0])
        self.assertIn(capability, compared['failures'][0]['diffs'][0])
        self.assertIn(gap['reason'], compared['failures'][0]['diffs'][0])
        return trace

    def test_pop_rsp_uses_post_increment_destination_and_pre_increment_stack_read(self):
        result = self._rsp_fixture('0x004009a0', 16)
        events = self._stack_buffer_events(result)
        self.assertTrue(result['instruction_trace']['complete'], result['instruction_trace'])
        self.assertEqual([(event['access'], event['region_offset'], event['width']) for event in events],
                         [('read', '+0x0', 8), ('write', '+0x8', 8)])
        self.assertEqual(events[1]['before'], '0000000000000000')
        self.assertEqual(events[1]['after'], '8877665544332211')
        self.assertTrue(all(event['valid_region'] for event in events))

    def test_harness_import_transition_is_named_and_never_complete(self):
        case = dict(CASE, address='0x00400b50', id='import-thunk')
        result = self.traced_case(case, '0x00400b50')
        trace = result['instruction_trace']
        self.assertFalse(trace['complete'], trace)
        self.assertEqual(trace['skipped_host_calls'], 1)
        self.assertEqual(trace['control_flow_coverage']['status'], 'partial')
        self.assertFalse(trace['control_flow_coverage']['feedback_eligible'])
        transition, = trace['external_transitions']
        self.assertEqual(transition['kind'], 'harness_import_dispatch')
        self.assertEqual(transition['symbol'], 'testImport')
        self.assertEqual(transition['trace_status'], 'incomplete')
        self.assertEqual(transition['instruction'], 'guest:0x400b70')
        self.assertIn('C/Python dispatcher is outside guest instruction tracing', transition['reason'])
        boundary_gap, = [gap for gap in trace['gaps']
                         if gap['capability'] == 'control_flow' and
                         'enters the harness import trampoline' in gap['reason']]
        self.assertEqual(boundary_gap['mnemonic'], 'jmp')
        self.assertEqual(int(boundary_gap['instruction'], 16) - 0x800000000 + 0x400000,
                         0x400b70)
        self.assertFalse(any(gap['mnemonic'] == 'mov' and gap['reason'] == boundary_gap['reason']
                             for gap in trace['gaps']), trace['gaps'])
        observation, = trace['import_observations']
        self.assertEqual(observation['status'], 'returned')
        self.assertEqual(observation['identity'], 'original')
        self.assertEqual(observation['symbol'], 'testImport')
        self.assertEqual(observation['return_location'], 'guest:0x400b5c')
        self.assertFalse(observation['instruction_coverage'])
        self.assertFalse(observation['memory_access_coverage'])
        self.assertFalse(observation['cfg_feedback_eligible'])
        out, = [item for item in observation['memory'] if item['region'] == 'buf:out']
        self.assertEqual(out['before'], '0000000000000000')
        self.assertEqual(out['after'], '3412000000000000')
        self.assertEqual(out['changed_offsets'], [0, 1])
        self.assertIn('same-value writes', observation['unobserved'])

        failed_side = {'cases': [{'id': result['id'], 'instruction_trace': trace}]}
        comparison = {'cases': 1, 'passed': 1, 'failed': 0}
        with self.assertRaisesRegex(automation_pipeline.PipelineError, 'incomplete instruction trace'):
            automation_pipeline.assert_result_sufficient(
                {'comparison': comparison, 'original': failed_side, 'replacement': failed_side}, 1)

    def test_import_snapshot_observes_same_value_write_only_as_unchanged_bytes(self):
        case = dict(CASE, address='0x00400b50', id='same-value-import',
                    imports=[{'name': 'testImport', 'argc': 2, 'ret': 9,
                              'writes': [{'arg': 1, 'bytes': '00' * 8}]}])
        result = self.traced_case(case, '0x00400b50')
        trace = result['instruction_trace']
        observation, = trace['import_observations']
        out, = [item for item in observation['memory'] if item['region'] == 'buf:out']
        self.assertEqual(out['changed_offsets'], [])
        self.assertEqual(observation['registers_after']['rax'], '0x9')
        self.assertTrue(any(item['source'] == 'import_write' for item in result['access_trace']))
        self.assertFalse(trace['complete'])
        self.assertFalse(trace['control_flow_coverage']['feedback_eligible'])
        self.assertTrue(any('untraced external execution' in difference
                            for difference in verify.compare_case(result, result)))

    def test_import_observation_limit_does_not_restore_trace_completeness(self):
        case = dict(CASE, address='0x00400b80', id='many-imports',
                    imports=[{'name': 'testImport', 'argc': 2, 'ret': 0} for _ in range(33)])
        trace = self.traced_case(case, '0x00400b80')['instruction_trace']
        self.assertEqual(trace['skipped_host_calls'], 33)
        self.assertEqual(len(trace['import_observations']), 32)
        self.assertTrue(trace['import_observations_truncated'])
        self.assertTrue(all(item['status'] == 'returned' for item in trace['import_observations']))
        self.assertFalse(trace['complete'])
        self.assertFalse(trace['control_flow_coverage']['feedback_eligible'])

    def test_import_observation_keeps_replacement_execution_identity(self):
        self.trace_instructions = True
        try:
            result = self.side(self.build())
        finally:
            self.trace_instructions = False
        observation, = result['instruction_trace']['import_observations']
        self.assertEqual(observation['identity'], 'replacement')
        self.assertEqual(observation['status'], 'returned')
        self.assertEqual(observation['symbol'], 'testImport')
        self.assertFalse(result['instruction_trace']['complete'])

    def test_pop_rsp_displacement_uses_incremented_stack_pointer(self):
        result = self._rsp_fixture('0x004009b0', 24)
        events = self._stack_buffer_events(result)
        self.assertTrue(result['instruction_trace']['complete'], result['instruction_trace'])
        self.assertEqual([(event['access'], event['region_offset']) for event in events],
                         [('read', '+0x0'), ('write', '+0x10')])
        self.assertTrue(events[1]['valid_region'])

    def test_pop_rsp_sib_index_and_displacement_use_incremented_base(self):
        result = self._rsp_fixture('0x004009c0', 32)
        events = self._stack_buffer_events(result)
        self.assertTrue(result['instruction_trace']['complete'], result['instruction_trace'])
        self.assertEqual([(event['access'], event['region_offset']) for event in events],
                         [('read', '+0x0'), ('write', '+0x18')])
        self.assertTrue(events[1]['valid_region'])

    def test_pop_rsp_actual_out_of_bounds_destination_fails_closed(self):
        result = self._rsp_fixture('0x004009a0', 8)
        trace = result['instruction_trace']
        events = [event for event in result['instruction_trace']['events']
                  if event['region'] == 'buf:stack' or event.get('bounds_violation')]
        self.assertFalse(trace['complete'], trace)
        self.assertEqual([(event['access'], event['region'], event['valid_region'])
                          for event in events], [('read', 'buf:stack', True),
                                                ('write', 'unmapped_or_undeclared', False)])
        # Before this fix both events were attributed to +0x0, making the destination look in-bounds.
        self.assertEqual(int(events[1]['address'], 16), int(events[0]['address'], 16) + 8)
        compared = verify.compare(
            {'schema': 1, 'address': '0x004009a0', 'cases': [result]},
            {'schema': 1, 'address': '0x004009a0', 'cases': [result]})
        self.assertEqual(compared['failed'], 1)
        self.assertTrue(any('instruction memory bounds violation' in diff
                            for diff in compared['failures'][0]['diffs']))

    def test_push_rsp_source_keeps_pre_decrement_address(self):
        result = self._rsp_fixture('0x004009e0', 16)
        events = self._stack_buffer_events(result)
        self.assertTrue(result['instruction_trace']['complete'], result['instruction_trace'])
        # The source uses pre-decrement RSP; the implicit destination is one word below it.
        self.assertEqual([(event['access'], event['region_offset']) for event in events[:2]],
                         [('read', '+0x8'), ('write', '+0x0')])

    def test_string_and_repeat_memory_forms_fail_closed_with_diagnostics(self):
        self._assert_incomplete_instruction('0x00400a00', 'string_memory', 'movsb')
        self._assert_incomplete_instruction('0x00400a10', 'repeat_string_memory', 'rep movsb')
        self._assert_incomplete_instruction('0x00400a20', 'repeat_string_memory', 'repne scasb')
        self._assert_incomplete_instruction('0x00400a28', 'repeat_string_memory', 'repe cmpsb')

    def test_lea_outside_declared_regions_is_address_arithmetic_not_a_read(self):
        import instruction_trace
        decoder = instruction_trace.Capstone()
        decoded = decoder.decode(0x400c40, bytes.fromhex('8d447707'))
        self.assertTrue(decoded['address_calculation'])
        self.assertEqual(decoded['operands'], [])
        self.assertEqual(len(decoded['address_operands']), 1)
        issue = instruction_trace._instruction_support_issue({**decoded, 'address_calculation': False})
        self.assertEqual(issue[0], 'address_calculation')
        case = {'schema': 1, 'address': '0x00400c40', 'id': 'lea-only', 'returns': 'i32',
                'args': {'rdi': '0x0', 'rsi': '0x1'}, 'buffers': {}, 'memory': [], 'imports': [], 'stubs': []}
        result = self.traced_case(case, case['address'])
        self.assertEqual(result['ret']['rax'], '0x9')
        trace = result['instruction_trace']
        self.assertTrue(trace['complete'], trace)
        self.assertEqual([event['mnemonic'] for event in trace['events']], ['ret'])
        self.assertTrue(trace['control_flow_coverage']['feedback_eligible'])
        indexed = self.traced_case({**case, 'address': '0x00400c60'}, '0x00400c60')
        self.assertEqual(indexed['ret']['rax'], '0xb')
        self.assertTrue(indexed['instruction_trace']['complete'], indexed['instruction_trace'])
        self.assertEqual([event['mnemonic'] for event in indexed['instruction_trace']['events']], ['ret'])

    def test_real_load_through_lea_result_still_fails_bounds_checks(self):
        case = {'schema': 1, 'address': '0x00400c50', 'id': 'lea-then-load', 'returns': 'i32',
                'args': {'rdi': 'buf:data'}, 'buffers': {'data': {'size': 4, 'bytes': '00000000'}},
                'memory': [], 'imports': [], 'stubs': []}
        result = self.traced_case(case, case['address'])
        trace = result['instruction_trace']
        self.assertFalse(trace['complete'])
        self.assertFalse(any(event['mnemonic'] == 'lea' for event in trace['events']))
        self.assertTrue(any(event['mnemonic'] == 'movzx' and event.get('bounds_violation') for event in trace['events']))
        self.assertFalse(trace['control_flow_coverage']['feedback_eligible'])
        self.assertTrue(any('instruction memory bounds violation' in diff for diff in verify.compare_case(result, result)))

    def test_vex_and_evex_memory_operands_fail_before_execution(self):
        self._assert_incomplete_instruction('0x00400a30', 'vex_evex_memory', 'vmovdqu')
        self._assert_incomplete_instruction('0x00400a40', 'vex_evex_memory', 'vmovdqu8')

    def test_system_and_special_implicit_memory_operations_fail_closed(self):
        self._assert_incomplete_instruction('0x00400a50', 'system_instruction', 'syscall')
        self._assert_incomplete_instruction('0x00400a60', 'special_memory_operation', 'xlatb')
        self._assert_incomplete_instruction('0x00400a70', 'special_memory_operation', 'fxsave')
        self._assert_incomplete_instruction('0x00400a80', 'atomic_memory', 'lock xadd')
        self._assert_incomplete_instruction('0x00400ac0', 'special_memory_operation', 'maskmovdqu')
        self._assert_incomplete_instruction('0x00400ad0', 'special_memory_operation', 'movdir64b')
        self._assert_incomplete_instruction('0x00400ae0', 'special_memory_operation', 'cldemote')
        self._assert_incomplete_instruction('0x00400af0', 'stack_segment_state', 'push')
        self._assert_incomplete_instruction('0x00400af8', 'stack_segment_state', 'pop')
        self._assert_incomplete_instruction('0x00400b00', 'special_memory_operation', 'vmaskmovdqu')
        self._assert_incomplete_instruction('0x00400b10', 'atomic_memory', 'cmpxchg16b')
        self._assert_incomplete_instruction('0x00400b20', 'system_instruction', 'rdfsbase')
        self._assert_incomplete_instruction('0x00400b30', 'nondeterministic_instruction', 'rdrand')
        self._assert_incomplete_instruction('0x00400b40', 'system_instruction', 'incsspq')

    def test_16_bit_register_push_and_pop_trace_exact_stack_width(self):
        case = {'schema': 1, 'address': '0x00400a90', 'id': 'stack-width-16', 'returns': 'void',
                'args': {'rdi': 'buf:stack+0x2'},
                'buffers': {'stack': {'size': 4, 'bytes': '00000000'}},
                'memory': [], 'imports': [], 'stubs': []}
        result = self.traced_case(case, '0x00400a90')
        events = self._stack_buffer_events(result)
        self.assertTrue(result['instruction_trace']['complete'], result['instruction_trace'])
        self.assertEqual([(event['access'], event['width'], event['region_offset']) for event in events],
                         [('write', 2, '+0x0'), ('read', 2, '+0x0')])

    def test_scalar_sse_movsd_memory_operand_is_not_misclassified_as_string(self):
        case = {'schema': 1, 'address': '0x00400ab0', 'id': 'scalar-movsd', 'returns': 'void',
                'args': {'rdi': 'buf:memory'},
                'buffers': {'memory': {'size': 8, 'bytes': '8877665544332211'}},
                'memory': [], 'imports': [], 'stubs': []}
        result = self.traced_case(case, '0x00400ab0')
        self.assertTrue(result['instruction_trace']['complete'], result['instruction_trace'])
        events = [event for event in result['instruction_trace']['events']
                  if event['region'] == 'buf:memory']
        self.assertEqual([(event['access'], event['width']) for event in events], [('read', 8)])

    def test_float_arguments_past_the_second_are_loaded(self):
        values = {f'xmm{n}': bytes(range(16 * n, 16 * n + 16)).hex() for n in range(2, 8)}
        for address, first, second in (('0x00400c68', 'xmm2', 'xmm3'), ('0x00400c70', 'xmm4', 'xmm5'),
                                       ('0x00400c78', 'xmm6', 'xmm7')):
            with self.subTest(address=address):
                case = {'schema': 1, 'address': address, 'id': 'xmm-args', 'returns': 'vec',
                        'args': dict(values), 'buffers': {}, 'memory': [], 'imports': [], 'stubs': []}
                Path(self.case).write_text(json.dumps(case))
                result = self.side_case(self.case, address=address)
                self.assertEqual(result['ret'], {'xmm0': values[first], 'xmm1': values[second]}, result)
        case['args'] = {'xmm8': '00'}
        Path(self.case).write_text(json.dumps(case))
        cmd = [sys.executable, os.path.join(TOOLS, 'harness.py'), '--elf', self.boot, '--case', self.case,
               '--address', '0x00400c78']
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        self.assertIn('xmm8', r.stdout + r.stderr)

    def test_stack_bytes_never_written_are_the_fill_on_every_run(self):
        sys.path.insert(0, TOOLS)
        import harness
        case = {'schema': 1, 'address': '0x00400c11', 'id': 'unset-field', 'returns': 'void',
                'args': {'rdi': 'buf:out'}, 'buffers': {'out': {'size': 8}},
                'memory': [], 'imports': [], 'stubs': []}
        Path(self.case).write_text(json.dumps(case))
        fill = bytes([harness.STACK_FILL]) * 4
        for _ in range(2):
            result = self.side_case(self.case, address='0x00400c11')
            self.assertEqual(result['writes'], [{'addr': 'buf:out+0x0', 'bytes': fill.hex()}], result)

    def test_time_stamp_counter_reads_the_fixed_sequence_on_every_run(self):
        sys.path.insert(0, TOOLS)
        import harness
        first, step = harness.TSC_FIRST, harness.TSC_STEP
        case = {'schema': 1, 'address': '0x00400c88', 'id': 'tsc', 'returns': 'void',
                'args': {'rdi': 'buf:profile'}, 'buffers': {'profile': {'size': 16}},
                'memory': [], 'imports': [], 'stubs': []}
        Path(self.case).write_text(json.dumps(case))
        # Only changed bytes are reported: the profile buffer starts zeroed.
        expected = bytes(16)
        sequence = struct.pack('<Q', first) + struct.pack('<Q', first + step)
        runs = [self.side_case(self.case, address='0x00400c88') for _ in range(2)]
        for result in runs:
            self.assertNotIn('fault', result, result)
            written = bytearray(expected)
            for w in result['writes']:
                offset = int(w['addr'].split('+')[1], 16)
                data = bytes.fromhex(w['bytes'])
                written[offset:offset + len(data)] = data
            self.assertEqual(bytes(written).hex(), sequence.hex(), result)
        self.assertEqual(runs[0]['writes'], runs[1]['writes'])
        case['address'] = '0x00400c98'
        Path(self.case).write_text(json.dumps(case))
        result = self.side_case(self.case, address='0x00400c98')
        written = bytearray(16)
        for w in result['writes']:
            offset = int(w['addr'].split('+')[1], 16)
            written[offset:offset + len(bytes.fromhex(w['bytes']))] = bytes.fromhex(w['bytes'])
        self.assertEqual(bytes(written[:4]), struct.pack('<I', first & 0xffffffff), result)

    def test_a_real_fault_still_ends_the_case_with_its_signal(self):
        # The counter's fault handler leaves other faults alone: a store through a null pointer
        # still ends the forked case with SIGSEGV.
        case = {'schema': 1, 'address': '0x00400950', 'id': 'null', 'returns': 'void',
                'args': {'rdi': '0x0', 'rsi': '0x0'}, 'buffers': {}, 'memory': [], 'imports': [], 'stubs': []}
        Path(self.case).write_text(json.dumps(case))
        result = self.side_case(self.case, address='0x00400950')
        self.assertEqual(result.get('fault'), 'signal 11', result)

    def test_a_forked_case_stores_no_core_dump(self):
        # Faults are expected results (mutants), so the case child turns core dumps off.
        code = ('import resource, sys; sys.path.insert(0, sys.argv[1]); import harness; '
                'harness.without_core_dumps(); print(resource.getrlimit(resource.RLIMIT_CORE))')
        out = subprocess.run([sys.executable, '-c', code, TOOLS], capture_output=True, text=True, check=True)
        self.assertEqual(out.stdout.strip(), '(0, 0)')

    def test_control_flow_coverage_reports_fixture_branch_paths(self):
        fixtures = [
            {'schema': 1, 'address': '0x00400c00', 'id': 'branch-zero', 'returns': 'i32',
             'args': {'rdi': '0x0'}, 'buffers': {}, 'memory': [], 'imports': [], 'stubs': []},
            {'schema': 1, 'address': '0x00400c00', 'id': 'branch-nonzero', 'returns': 'i32',
             'args': {'rdi': '0x1'}, 'buffers': {}, 'memory': [], 'imports': [], 'stubs': []},
        ]
        coverages = {}
        for case in fixtures:
            result = self.traced_case(case, '0x00400c00')
            coverage = result['instruction_trace']['control_flow_coverage']
            self.assertEqual(coverage['status'], 'complete', coverage)
            self.assertTrue(coverage['feedback_eligible'], coverage)
            coverages[case['id']] = coverage
        zero_edges = [edge for edge in coverages['branch-zero']['edges']
                      if edge['kind'] == 'conditional']
        nonzero_edges = [edge for edge in coverages['branch-nonzero']['edges']
                         if edge['kind'] == 'conditional']
        self.assertEqual([(edge['branch_instruction'], edge['outcome']) for edge in zero_edges],
                         [('guest:0x400c03', 'taken')])
        self.assertEqual([(edge['branch_instruction'], edge['outcome']) for edge in nonzero_edges],
                         [('guest:0x400c03', 'fallthrough')])
        self.assertIn('guest:0x400c0b', {block['address'] for block in coverages['branch-zero']['blocks']})
        self.assertIn('guest:0x400c05', {block['address'] for block in coverages['branch-nonzero']['blocks']})

    def test_control_flow_coverage_reports_loop_backedge_and_exit(self):
        case = {'schema': 1, 'address': '0x00400c20', 'id': 'loop-two', 'returns': 'void',
                'args': {}, 'buffers': {}, 'memory': [], 'imports': [], 'stubs': []}
        result = self.traced_case(case, '0x00400c20')
        coverage = result['instruction_trace']['control_flow_coverage']
        self.assertEqual(coverage['status'], 'complete', coverage)
        loop_edges = [edge for edge in coverage['edges'] if edge['branch_instruction'] == 'guest:0x400c27']
        self.assertEqual({edge['outcome'] for edge in loop_edges}, {'taken', 'fallthrough'})
        taken = next(edge for edge in loop_edges if edge['outcome'] == 'taken')
        self.assertEqual((taken['to'], taken['hits']), ('guest:0x400c25', 1))

    def test_linear_path_has_complete_zero_conditional_coverage(self):
        case = {'schema': 1, 'address': '0x00400900', 'id': 'linear', 'returns': 'i32',
                'args': {}, 'buffers': {}, 'memory': [], 'imports': [], 'stubs': []}
        coverage = self.traced_case(case, '0x00400900')['instruction_trace']['control_flow_coverage']
        self.assertEqual(coverage['status'], 'complete', coverage)
        self.assertTrue(coverage['feedback_eligible'])
        self.assertTrue(coverage['blocks'])
        self.assertFalse([edge for edge in coverage['edges'] if edge['kind'] == 'conditional'])

    def test_wrong_branch_mutation_fails_comparison_and_changes_covered_edge(self):
        case = {'schema': 1, 'address': '0x00400c00', 'id': 'branch-mutation', 'returns': 'i32',
                'args': {'rdi': '0x0'}, 'buffers': {}, 'memory': [], 'imports': [], 'stubs': []}
        path = os.path.join(self.d, 'branch-mutation.json')
        with open(path, 'w') as stream:
            json.dump(case, stream)
        source = os.path.join(self.d, 'branch-mutation.c')
        library = os.path.join(self.d, 'branch-mutation.so')
        with open(source, 'w') as stream:
            stream.write('#include <stdint.h>\n'
                         'typedef struct { uint32_t version; unsigned char *image; uint64_t image_size; '
                         'int (*install_hook)(uint64_t,uint64_t,const void *); } host_t;\n'
                         'int bbgame_init(const host_t *host) { (void)host; return 0; }\n'
                         'uint32_t replacement(uint32_t value) { return value ? 2u : 1u; }\n')
        subprocess.run([os.environ.get('CC', 'cc'), '-shared', '-fPIC', '-O0', '-o', library, source], check=True)
        self.trace_instructions = True
        try:
            original = self.side_case(path, address='0x00400c00')
            replacement = self.side_case(path, library, '0x00400c00')
        finally:
            self.trace_instructions = False
        compared = verify.compare(
            {'schema': 1, 'address': '0x00400c00', 'cases': [original]},
            {'schema': 1, 'address': '0x00400c00', 'cases': [replacement]})
        self.assertEqual(compared['failed'], 1)
        original_coverage = original['instruction_trace']['control_flow_coverage']
        replacement_coverage = replacement['instruction_trace']['control_flow_coverage']
        self.assertEqual(original_coverage['status'], 'complete')
        self.assertEqual(replacement_coverage['status'], 'complete')
        self.assertNotEqual(original_coverage['edges'], replacement_coverage['edges'])

    def test_first_divergence_diagnostic_allows_equivalent_instruction_paths(self):
        case = {'schema': 1, 'address': '0x00400990', 'id': 'different-path', 'returns': 'i32',
                'args': {'rdi': 'buf:value'}, 'buffers': {'value': {'size': 4, 'bytes': '78563412'}},
                'memory': [], 'imports': [], 'stubs': []}
        path = os.path.join(self.d, 'different-path.json')
        with open(path, 'w') as stream:
            json.dump(case, stream)
        replacement_source = os.path.join(self.d, 'different-path.c')
        replacement_lib = os.path.join(self.d, 'different-path.so')
        with open(replacement_source, 'w') as stream:
            stream.write('#include <stdint.h>\n'
                         'typedef struct { uint32_t version; unsigned char *image; uint64_t image_size;\n'
                         'int (*install_hook)(uint64_t,uint64_t,const void *); } host_t;\n'
                         'int bbgame_init(const host_t *host) { (void)host; return 0; }\n'
                         'uint32_t replacement(volatile uint32_t *value) { uint32_t first=*value; '
                         '(void)*value; return first; }\n')
        subprocess.run([os.environ.get('CC', 'cc'), '-shared', '-fPIC', '-O2', '-o', replacement_lib,
                        replacement_source], check=True)
        self.trace_instructions = True
        try:
            original = self.side_case(path, address='0x00400990')
            replacement = self.side_case(path, replacement_lib, '0x00400990')
        finally:
            self.trace_instructions = False
        compared = verify.compare(
            {'schema': 1, 'address': '0x00400990', 'cases': [original]},
            {'schema': 1, 'address': '0x00400990', 'cases': [replacement]})
        self.assertEqual(compared['failed'], 0)
        divergence = compared['instruction_diagnostics'][0]['first_divergence']
        self.assertEqual(divergence['classification'], 'bounded_memory_trace_difference')
        self.assertFalse(divergence['observable_result_mismatch'])
        self.assertIn('state_before', divergence['replacement'])

        with open(replacement_source, 'w') as stream:
            stream.write('#include <stdint.h>\n'
                         'typedef struct { uint32_t version; unsigned char *image; uint64_t image_size;\n'
                         'int (*install_hook)(uint64_t,uint64_t,const void *); } host_t;\n'
                         'int bbgame_init(const host_t *host) { (void)host; return 0; }\n'
                         'uint32_t replacement(volatile uint32_t *value) { return *value + 1; }\n')
        subprocess.run([os.environ.get('CC', 'cc'), '-shared', '-fPIC', '-O2', '-o', replacement_lib,
                        replacement_source], check=True)
        self.trace_instructions = True
        try:
            mutated = self.side_case(path, replacement_lib, '0x00400990')
        finally:
            self.trace_instructions = False
        rejected = verify.compare(
            {'schema': 1, 'address': '0x00400990', 'cases': [original]},
            {'schema': 1, 'address': '0x00400990', 'cases': [mutated]})
        self.assertEqual(rejected['failed'], 1)
        mismatch = rejected['instruction_diagnostics'][0]['first_divergence']
        self.assertTrue(mismatch['observable_result_mismatch'])

    def build(self, broken=False, mutation=None):
        src = os.path.join(self.d, 'r.c')
        with open(src, 'w') as f:
            source = REPLACEMENT_C.replace('BRANCH', 'local = local == 0x1334 ? 1 : local;' if mutation == 'branch' else '')
            source = source.replace('OUT_WRITE', '' if mutation == 'missing-write' else '*out = local ' + ('+ 1' if broken else '') + ';')
            source = source.replace('GLOBAL_WRITE',
                                    '*(uint16_t *)(img + 0x1018) = (uint16_t)local;' if mutation == 'narrow-write'
                                    else '*(uint32_t *)(img + 0x1018) = (uint32_t)local;')
            f.write(source)
        lib = os.path.join(self.d, f'r{int(broken)}-{mutation or "plain"}.so')
        subprocess.run([os.environ.get('CC', 'cc'), '-shared', '-fPIC', '-O2', '-o', lib, src], check=True)
        return lib

    def test_original_runs(self):
        r = self.side()
        self.assertEqual(r['calls'], [{'import': 'testImport', 'args': ['0x7', 'stack']}])
        self.assertIn({'addr': 'buf:out+0x0', 'bytes': '3413'}, r['writes'])
        self.assertIn({'addr': '0x00401018', 'bytes': '3413'}, r['writes'])
        self.assertTrue(all(v == 'kept' for v in r['preserved'].values()))
        self.assertTrue(any(event['access'] == 'write' and event['source'] == 'import_write'
                            for event in r['access_trace']))
        self.assertIn('not instrumented', r['access_trace_scope'])

    def test_import_write_at_a_fixed_place(self):
        # A recorded import's change seen through a register that need not be an argument is
        # scripted at its place: it lands there whatever the registers hold in the replay.
        script = dict(CASE['imports'][0])
        script['writes'] = script['writes'] + [{'addr': 'buf:aux+0x8', 'bytes': 'aabbccdd'}]
        case = dict(CASE, buffers={'out': {'size': 8}, 'aux': {'size': 16}}, imports=[script])
        Path(self.case).write_text(json.dumps(case))
        r = self.side()
        self.assertIn({'addr': 'buf:aux+0x8', 'bytes': 'aabbccdd'}, r['writes'])
        self.assertIn({'addr': 'buf:out+0x0', 'bytes': '3413'}, r['writes'])
        self.assertNotIn('errors', r)

    def test_byte_precise_redzone_reports_guest_buffer_overrun(self):
        case = {'schema': 1, 'address': '0x00400940', 'id': 'redzone', 'returns': 'void',
                'args': {'rdi': 'buf:out'}, 'buffers': {'out': {'size': 8}},
                'memory': [], 'imports': [], 'stubs': []}
        path = os.path.join(self.d, 'redzone.json')
        with open(path, 'w') as stream:
            json.dump(case, stream)
        result = self.side_case(path, address='0x00400940')
        self.assertEqual(result['redzone_writes'], [{'buffer': 'out', 'first_offset': 8, 'changed_bytes': 1}])
        self.assertTrue(any('redzone modified' in error for error in result['errors']))

    def distance_case(self, buffers):
        case = {'schema': 1, 'address': '0x00400bf0', 'id': 'distance', 'returns': 'i64',
                'args': {'rdi': 'buf:a+0x0', 'rsi': 'buf:b+0x0'}, 'buffers': buffers,
                'memory': [], 'imports': [], 'stubs': []}
        path = os.path.join(self.d, 'distance.json')
        with open(path, 'w') as stream:
            json.dump(case, stream)
        return self.side_case(path, address='0x00400bf0')

    def test_buffers_keep_their_recorded_distance_at_their_origin(self):
        # Two heap blocks 64 MiB apart in the run: replayed at their origins, the code sees the
        # same distance (a heap's block size), however the sandbox would have packed them.
        far = 0x2100000010 + (64 << 20)
        result = self.distance_case({'a': {'size': 32, 'origin': '0x2100000010', 'bytes': '01'},
                                     'b': {'size': 16, 'origin': hex(far)}})
        self.assertNotIn('errors', result)
        self.assertEqual(int(result['ret']['rax'], 0), 64 << 20)
        # Without origins, or with one outside the guest window, they go to the sandbox.
        packed = self.distance_case({'a': {'size': 32}, 'b': {'size': 16, 'origin': '0x10000'}})
        self.assertNotEqual(int(packed['ret']['rax'], 0), 64 << 20)

    def test_buffer_at_its_origin_keeps_its_redzone(self):
        case = {'schema': 1, 'address': '0x00400940', 'id': 'redzone', 'returns': 'void',
                'args': {'rdi': 'buf:out'}, 'buffers': {'out': {'size': 8, 'origin': '0x2200000000'}},
                'memory': [], 'imports': [], 'stubs': []}
        path = os.path.join(self.d, 'redzone-origin.json')
        with open(path, 'w') as stream:
            json.dump(case, stream)
        result = self.side_case(path, address='0x00400940')
        self.assertEqual(result['redzone_writes'], [{'buffer': 'out', 'first_offset': 8, 'changed_bytes': 1}])

    def test_overlapping_origins_are_refused(self):
        case = {'schema': 1, 'address': '0x00400bf0', 'id': 'overlap', 'returns': 'i64',
                'args': {'rdi': 'buf:a+0x0', 'rsi': 'buf:b+0x0'},
                'buffers': {'a': {'size': 32, 'origin': '0x2300000000'}, 'b': {'size': 16, 'origin': '0x2300000010'}},
                'memory': [], 'imports': [], 'stubs': []}
        path = os.path.join(self.d, 'overlap.json')
        with open(path, 'w') as stream:
            json.dump(case, stream)
        cmd = [sys.executable, os.path.join(TOOLS, 'harness.py'), '--elf', self.boot, '--case', path,
               '--address', '0x00400bf0']
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn('overlap at their origins', r.stdout + r.stderr)

    def compare(self, broken):
        res = lambda r: {'schema': 1, 'address': '0x00400000', 'cases': [r]}
        return verify.compare(res(self.side()), res(self.side(self.build(broken))))

    def test_correct_replacement_matches(self):
        self.assertEqual(self.compare(False)['failed'], 0)

    def test_broken_replacement_fails(self):
        out = self.compare(True)
        self.assertEqual(out['failed'], 1)
        self.assertIn('buf:out+0x0', out['failures'][0]['diffs'][0])

    def test_mutation_matrix_rejects_branch_and_memory_write_errors(self):
        out = self.compare(False)
        self.assertEqual(out['failed'], 0)
        for mutation in ('branch', 'missing-write', 'narrow-write'):
            with self.subTest(mutation=mutation):
                case_path = self.case
                if mutation == 'narrow-write':
                    case = dict(CASE, memory=[{'addr': '0x00401018', 'bytes': 'aabbccdd'}])
                    case_path = os.path.join(self.d, 'narrow.json')
                    with open(case_path, 'w') as stream:
                        json.dump(case, stream)
                original = self.side_case(case_path)
                replacement = self.side_case(case_path, self.build(mutation=mutation))
                summary = verify.compare(
                    {'schema': 1, 'address': '0x00400000', 'cases': [original]},
                    {'schema': 1, 'address': '0x00400000', 'cases': [replacement]},
                )
                self.assertEqual(summary['failed'], 1)

    def test_wrong_return_mutation_is_detected_on_original_instructions(self):
        case = {'schema': 1, 'address': '0x00400900', 'id': 'return', 'returns': 'i32',
                'args': {}, 'buffers': {}, 'memory': [], 'imports': [], 'stubs': []}
        case_path = os.path.join(self.d, 'return.json')
        with open(case_path, 'w') as stream:
            json.dump(case, stream)
        source = os.path.join(self.d, 'return.c')
        library = os.path.join(self.d, 'return.so')
        with open(source, 'w') as stream:
            stream.write('#include <stdint.h>\n'
                         'typedef struct { uint32_t version; unsigned char *image; uint64_t image_size;\n'
                         'int (*install_hook)(uint64_t,uint64_t,const void *); } host_t;\n'
                         'int bbgame_init(const host_t *h) { (void)h; return 0; }\n'
                         'int replacement(void) { return 8; }\n')
        subprocess.run([os.environ.get('CC', 'cc'), '-shared', '-fPIC', '-O2', '-o', library, source], check=True)
        original = verify.run_side(self.boot, case_path, '0x00400900', None, None)
        replacement = verify.run_side(self.boot, case_path, '0x00400900', 'replacement', library)
        summary = verify.compare(
            {'schema': 1, 'address': case['address'], 'cases': [original]},
            {'schema': 1, 'address': case['address'], 'cases': [replacement]},
        )
        self.assertEqual(summary['failed'], 1)
        self.assertTrue(any('ret.rax' in item for item in summary['failures'][0]['diffs']))

    def test_opted_in_caller_saved_register_is_compared(self):
        case = {'schema': 1, 'address': '0x00400920', 'id': 'caller-saved', 'returns': 'void',
                'observe_registers': ['rdi'], 'args': {}, 'buffers': {}, 'memory': [],
                'imports': [], 'stubs': []}
        case_path = os.path.join(self.d, 'register.json')
        with open(case_path, 'w') as stream:
            json.dump(case, stream)
        original = self.side_case(case_path, address='0x00400920')
        self.assertEqual(original['registers']['rdi'], '0x7')
        self.assertEqual(original['observed_registers'], ['rdi'])
        case.update(address='0x00400930', observe_registers=['rdx'])
        with open(case_path, 'w') as stream:
            json.dump(case, stream)
        original = self.side_case(case_path, address='0x00400930')
        self.assertEqual(original['registers']['rdx'], '0x9')

    def test_original_instruction_timeout_is_bounded(self):
        case = {'schema': 1, 'address': '0x00400910', 'id': 'infinite-loop', 'returns': 'void',
                'args': {}, 'buffers': {}, 'memory': [], 'imports': [], 'stubs': []}
        case_path = os.path.join(self.d, 'timeout.json')
        with open(case_path, 'w') as stream:
            json.dump(case, stream)
        result = verify.run_side(self.boot, case_path, case['address'], None, None, timeout=1)
        self.assertEqual(result['fault'], 'timeout after 1 s')

    def test_run_counts_cases_with_repeated_ids(self):
        caps = os.path.join(self.d, 'caps')
        os.makedirs(caps)
        for n in ('a', 'b'):
            with open(os.path.join(caps, f'{n}.json'), 'w') as f:
                json.dump(CASE, f)            # both files carry id 'synthetic'
        lib = self.build(False)
        results = verify.run_cases(self.boot, caps, '0x00400000', 'replacement', lib)
        res = lambda side: {'schema': 1, 'address': '0x00400000', 'cases': results[side]}
        out = verify.compare(res('original'), res('replacement'))
        self.assertEqual((out['cases'], out['failed']), (2, 0))

    def test_capture_provenance_is_optional_but_bound_when_present(self):
        caps = os.path.join(self.d, 'caps')
        os.makedirs(caps)
        path = os.path.join(caps, 'capture.json')
        captured = dict(CASE, capture={'function': 'synthetic_function', 'run_id': 'test-run_1'})
        with open(path, 'w') as f:
            json.dump(captured, f)
        lib = self.build(False)
        results = verify.run_cases(self.boot, caps, '0x00400000', 'replacement', lib,
                                   function='synthetic_function')
        self.assertEqual(len(results['original']), 1)
        with self.assertRaisesRegex(verify.BadInput, 'records .+, not'):
            verify.run_cases(self.boot, caps, '0x00400000', 'replacement', lib,
                             function='different_function')
        captured['capture'] = {'function': 'synthetic_function', 'run_id': '../escape'}
        with open(path, 'w') as f:
            json.dump(captured, f)
        with self.assertRaisesRegex(verify.BadInput, 'invalid capture run_id'):
            verify.run_cases(self.boot, caps, '0x00400000', 'replacement', lib,
                             function='synthetic_function')

    def test_legacy_capture_without_provenance_replays(self):
        caps = os.path.join(self.d, 'caps')
        os.makedirs(caps)
        with open(os.path.join(caps, 'legacy.json'), 'w') as f:
            json.dump(CASE, f)
        results = verify.run_cases(self.boot, caps, '0x00400000', 'replacement', self.build(False),
                                   function='synthetic_function')
        self.assertEqual(len(results['original']), 1)

    def test_direct_harness_rejects_wrong_case_address(self):
        wrong = dict(CASE, address='0x00400800')
        with open(self.case, 'w') as f:
            json.dump(wrong, f)
        cmd = [sys.executable, os.path.join(TOOLS, 'harness.py'), '--elf', self.boot,
               '--case', self.case, '--address', '0x00400000']
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 3)
        self.assertIn('case is for 0x00400800', r.stderr)

    def test_stub_replaces_a_game_function(self):
        # Stub f itself at 0x400000 and call it through... the harness calls the stub directly.
        case = dict(CASE, stubs=[{'address': '0x00400000', 'ret': 5}], returns='i64', imports=[])
        with open(self.case, 'w') as f:
            json.dump(case, f)
        r = self.side()
        self.assertEqual(r['ret'], {'rax': '0x5'})
        self.assertEqual(r['calls'], [{'call': '0x00400000', 'args': []}])
        self.assertEqual(r['writes'], [])

    def _stacked_script_case(self, kind, entries, address=None, stack=(), args=None):
        """Use authored callbacks and writable canary storage, never game executable bytes."""
        Path(self.boot).write_bytes(boot_image(stacked_imports=True))
        fixture = {
            'schema': 1, 'address': address or ('0x00400c80' if kind == 'imports' else '0x00400ca0'),
            'id': 'stacked-script', 'returns': 'i64',
            'args': dict(zip(('rdi', 'rsi', 'rdx', 'rcx', 'r8', 'r9'),
                             (hex(i) for i in range(1, 7)))),
            'stack': list(stack),
            'buffers': {'out': {'size': 48, 'bytes': 'a5' * 48}},
            'imports': [], 'stubs': [],
        }
        fixture['args'].update(args or {})
        key, value = ('name', 'testImport') if kind == 'imports' else ('address', '0x00400ef0')
        fixture[kind] = [{key: value, **entry} for entry in entries]
        return fixture

    def _run_stacked_script_case(self, fixture):
        Path(self.case).write_text(json.dumps(fixture))
        result = self.side_case(self.case, address=fixture['address'])
        self.assertNotIn('errors', result, result)
        self.assertNotIn('fault', result, result)
        self.assertTrue(all(value == 'kept' for value in result['preserved'].values()), result)
        return result

    def test_width_limited_callback_inputs_ignore_padding_but_detect_low_word_changes(self):
        results = []
        for high, low in ((0xaaaaaaaa, 0x12345678), (0x55555555, 0x12345678),
                          (0x55555555, 0x12345679)):
            case = {'schema': 1, 'address': '0x00400800', 'id': 'u32-padding',
                    'returns': 'i64', 'args': {'rdi': 0xfedcba9889abcdef},
                    'stack': [(high << 32) | low], 'buffers': {}, 'imports': [],
                    'stubs': [{'address': '0x00400800', 'argc': 0, 'ret': 0,
                               'argu32': [0, 6]}]}
            Path(self.case).write_text(json.dumps(case))
            result = self.side_case(self.case, address=case['address'])
            self.assertEqual(result['calls'][0]['args'], [])
            self.assertEqual(result['calls'][0]['argu32'], ['0x89abcdef', hex(low)])
            results.append({'schema': 1, 'address': case['address'], 'cases': [result]})
        self.assertEqual(verify.compare(results[0], results[1])['failed'], 0)
        self.assertEqual(verify.compare(results[0], results[2])['failed'], 1)

    def test_noreturn_stub_ends_the_case_with_its_writes_and_calls(self):
        case = {'schema': 1, 'address': '0x00400cb0', 'id': 'throws', 'returns': 'i64',
                'args': {'rdi': 'buf:out'}, 'buffers': {'out': {'size': 8}}, 'imports': [],
                'stubs': [{'address': '0x00400ef0', 'argc': 1, 'argi': [0], 'noreturn': True}]}
        Path(self.case).write_text(json.dumps(case))
        result = self.side_case(self.case, address=case['address'])
        self.assertEqual(result['stopped_at'], '0x00400ef0')
        self.assertEqual((result['ret'], result['preserved']), ({}, {}))
        self.assertEqual([w['bytes'] for w in result['writes']], ['5a'])
        self.assertEqual(len(result['calls']), 1)
        self.assertNotIn('fault', result)
        returned = dict(result, ret={'rax': '0x0'}, preserved={})
        del returned['stopped_at']
        stopped = {'schema': 1, 'address': case['address'], 'cases': [result]}
        self.assertEqual(verify.compare(stopped, stopped)['failed'], 0)
        self.assertEqual(verify.compare(stopped, {**stopped, 'cases': [returned]})['failed'], 1)
        for field, entry in (('stubs', dict(case['stubs'][0], noreturn='false')),
                             ('imports', {'name': 'testImport', 'argc': 0, 'noreturn': True})):
            with self.subTest(field=field):
                Path(self.case).write_text(json.dumps(dict(case, **{field: [entry]})))
                cmd = [sys.executable, os.path.join(TOOLS, 'harness.py'), '--elf', self.boot,
                       '--case', self.case, '--address', case['address']]
                rejected = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
                self.assertEqual(rejected.returncode, 3)
                self.assertIn('noreturn', rejected.stderr)
        # Without noreturn the stub comes back and the function runs into its ud2.
        del case['stubs'][0]['noreturn']
        Path(self.case).write_text(json.dumps(case))
        self.assertIn('fault', self.side_case(self.case, address=case['address']))

    def test_byte_callback_inputs_ignore_padding_but_detect_low_byte_changes(self):
        results = []
        for high, low in ((0xaaaaaaaaaaaaaa, 0x78), (0x55555555555555, 0x78),
                          (0x55555555555555, 0x79)):
            case = {'schema': 1, 'address': '0x00400800', 'id': 'byte-padding',
                    'returns': 'i64', 'args': {'rdi': 0xfedcba9889abcdef},
                    'stack': [0, 0, 0, (high << 8) | low], 'buffers': {}, 'imports': [],
                    'stubs': [{'address': '0x00400800', 'argc': 0, 'ret': 0,
                               'argu8': [0, 9]}]}
            Path(self.case).write_text(json.dumps(case))
            result = self.side_case(self.case, address=case['address'])
            self.assertEqual(result['calls'][0]['args'], [])
            self.assertEqual(result['calls'][0]['argu8'], ['0xef', hex(low)])
            results.append({'schema': 1, 'address': case['address'], 'cases': [result]})
        self.assertEqual(verify.compare(results[0], results[1])['failed'], 0)
        self.assertEqual(verify.compare(results[0], results[2])['failed'], 1)

    def test_import_width_limited_inputs_use_the_same_recording_contract(self):
        case = json.loads(json.dumps(CASE))
        case['imports'][0].update({'argc': 0, 'argu32': [0], 'argu8': [0]})
        Path(self.case).write_text(json.dumps(case))
        result = self.side()
        self.assertEqual(result['calls'][0]['args'], [])
        self.assertEqual(result['calls'][0]['argu32'], ['0x7'])
        self.assertEqual(result['calls'][0]['argu8'], ['0x7'])

    def test_import_can_return_a_declared_buffer_pointer(self):
        case = {'schema': 1, 'address': '0x00400c80', 'id': 'import-buffer-return',
                'returns': 'i64', 'args': {},
                'buffers': {'payload': {'size': 16, 'bytes': 'a5' * 16}},
                'memory': [], 'stubs': [],
                'imports': [{'name': 'testImport', 'argc': 0, 'ret': 'buf:payload+0x3'}]}
        Path(self.case).write_text(json.dumps(case))
        result = self.side_case(self.case, address=case['address'])
        self.assertEqual(result['ret'], {'rax': 'buf:payload+0x3'})
        self.assertEqual(result.get('errors', []), [])
        self.assertEqual(result['writes'], [])

    def test_import_can_set_rdx(self):
        # 0x00400c80 jumps to the import, so its rax and rdx are the function's.
        case = {'schema': 1, 'address': '0x00400c80', 'id': 'import-rdx', 'returns': 'i128', 'args': {},
                'buffers': {}, 'memory': [], 'stubs': [],
                'imports': [{'name': 'testImport', 'argc': 0, 'ret': '0x5', 'rdx': '0x1234567890abcdef'}]}
        Path(self.case).write_text(json.dumps(case))
        result = self.side_case(self.case, address=case['address'])
        self.assertEqual(result['ret'], {'rax': '0x5', 'rdx': '0x1234567890abcdef'})
        case['imports'][0].pop('rdx')
        Path(self.case).write_text(json.dumps(case))
        result = self.side_case(self.case, address=case['address'])
        self.assertEqual(result['ret'], {'rax': '0x5', 'rdx': '0x0'})

    def test_zero_shape_physics_fixture_references_only_declared_buffers(self):
        import runpy
        fixtures = runpy.run_path(os.path.join(ROOT, 'game', 'physics',
                                              'instance_construct_cases.py'))['CASES']
        case = next(item for item in fixtures if item['id'] == 'no_shapes')
        for script in case['stubs']:
            for write in script.get('writes', []):
                if 'pointer' in write:
                    self.assertIn(write['pointer'].split('+', 1)[0], case['buffers'])

    def test_scripted_callbacks_capture_seventh_pointer_with_float_and_writes(self):
        for kind in ('imports', 'stubs'):
            with self.subTest(kind=kind):
                fixture = self._stacked_script_case(kind, [{
                    'argc': 7, 'argf32': [0], 'argmem': [{'arg': 6, 'size': 4}],
                    'writes': [{'arg': 6, 'bytes': 'deadbeef'}], 'ret': '0x91',
                }], stack=['buf:out+0x8'], args={'xmm0': '4523c17f'})
                result = self._run_stacked_script_case(fixture)
                key, value = ('import', 'testImport') if kind == 'imports' else ('call', '0x00400ef0')
                self.assertEqual(result['calls'], [{
                    key: value, 'args': [hex(i) for i in range(1, 7)] + ['buf:out+0x8'],
                    'argf32': ['4523c17f'], 'argmem': ['a5' * 4],
                }])
                self.assertEqual(result['ret'], {'rax': '0x91'})
                self.assertEqual(result['writes'], [{'addr': 'buf:out+0x8', 'bytes': 'deadbeef'}])
                accesses = [(event['access'], event['address'], event['size'])
                            for event in result['access_trace'] if event['region'] == 'buf:out+0x0']
                self.assertEqual(accesses, [('read', 'buf:out+0x8', 4), ('write', 'buf:out+0x8', 4)])

    def test_scripted_callbacks_capture_all_sixteen_gp_argument_slots(self):
        overflow = [hex(0x7000000000000000 + i) for i in range(10)]
        for kind in ('imports', 'stubs'):
            with self.subTest(kind=kind):
                fixture = self._stacked_script_case(kind, [{'argc': 16, 'ret': '0x91'}],
                                                    stack=overflow)
                result = self._run_stacked_script_case(fixture)
                self.assertEqual(result['calls'][0]['args'],
                                 [hex(i) for i in range(1, 7)] + overflow)
                self.assertEqual(result['ret'], {'rax': '0x91'})
                self.assertEqual(result['writes'], [])

    def test_scripted_callbacks_infer_high_stack_slots_from_each_reference_kind(self):
        overflow = [hex(0x7000000000000000 + i) for i in range(9)] + ['buf:out+0x8']
        for kind in ('imports', 'stubs'):
            for reference in ('argi', 'argmem', 'writes'):
                with self.subTest(kind=kind, reference=reference):
                    operation = {'argc': 0, 'ret': '0x91'}
                    if reference == 'argi':
                        operation['argi'] = [15, 7, 0]
                    elif reference == 'argmem':
                        operation['argmem'] = [{'arg': 15, 'size': 4}]
                    else:
                        operation['writes'] = [{'arg': 15, 'bytes': 'deadbeef'}]
                    fixture = self._stacked_script_case(kind, [operation], stack=overflow)
                    result = self._run_stacked_script_case(fixture)
                    record, = result['calls']
                    self.assertEqual(record['args'], ['buf:out+0x8', overflow[1], '0x1']
                                     if reference == 'argi' else [])
                    if reference == 'argmem':
                        self.assertEqual(record['argmem'], ['a5' * 4])
                    self.assertEqual(result['writes'], [{'addr': 'buf:out+0x8', 'bytes': 'deadbeef'}]
                                     if reference == 'writes' else [])

    def _assert_repeated_stacked_callbacks(self, kind, adjacent=False):
        """Exercise fresh RSP/XMM saves on every call, including the next native wrapper slot."""
        key = 'name' if kind == 'imports' else 'address'
        first, second = ('testImport', 'secondImport') if kind == 'imports' else ('0x00400ef0', '0x00400f00')
        targets = (first, second, first) if adjacent else (first,) * 3
        payloads = ('11223344', '55667788', '99aabbcc')
        operations = [{
            key: target, 'argc': 8, 'argi': [0, 1, 6, 7], 'argf32': [0],
            'argmem': [{'arg': 6, 'size': 4}], 'writes': [{'arg': 6, 'bytes': payloads[i]}],
            'ret': hex(0x91 + i),
        } for i, target in enumerate(targets)]
        addresses = {'imports': '0x00400e20' if adjacent else '0x00400cc0',
                     'stubs': '0x00400f20' if adjacent else '0x00400d60'}
        fixture = self._stacked_script_case(kind, operations, address=addresses[kind],
                                            args={'rdi': 'buf:out'})
        result = self._run_stacked_script_case(fixture)
        record_key = 'import' if kind == 'imports' else 'call'
        floats = ('0000803f', '000020c0', '4523c17f')
        self.assertEqual(result['calls'], [{
            record_key: target,
            'args': ['buf:out+0x0', hex(0x11 + i), f'buf:out+0x{8 + 12 * i:x}', hex(0x1111 * (i + 1))],
            'argf32': [floats[i]], 'argmem': ['a5' * 4],
        } for i, target in enumerate(targets)])
        self.assertEqual(result['writes'], [{'addr': f'buf:out+0x{8 + 12 * i:x}', 'bytes': payload}
                                            for i, payload in enumerate(payloads)])
        self.assertEqual(result['ret'], {'rax': '0x93'})

    def test_scripted_callbacks_refresh_stack_and_float_on_every_repeat(self):
        for kind in ('imports', 'stubs'):
            with self.subTest(kind=kind):
                self._assert_repeated_stacked_callbacks(kind)

    def test_scripted_callbacks_keep_adjacent_native_save_slots_separate(self):
        for kind in ('imports', 'stubs'):
            with self.subTest(kind=kind):
                self._assert_repeated_stacked_callbacks(kind, adjacent=True)

    def test_import_series_fallback_refreshes_stacked_pointer_and_float(self):
        fixture = self._stacked_script_case('imports', [
            {'argc': 1, 'ret': 0, 'series': {'arg': 0, 'format': 'timeval_us',
                                            'values': [1_000_001, 2_000_002]}},
            {'argc': 0, 'argi': [6, 7], 'argf32': [0], 'argmem': [{'arg': 6, 'size': 4}],
             'writes': [{'arg': 6, 'bytes': 'deadbeef'}], 'ret': '0x93'},
        ], address='0x00400cc0', args={'rdi': 'buf:out'})
        result = self._run_stacked_script_case(fixture)
        self.assertEqual(result['calls'][-1], {
            'import': 'testImport', 'args': ['buf:out+0x20', '0x3333'],
            'argf32': ['4523c17f'], 'argmem': ['a5' * 4],
        })
        # A legacy series may still be compressed; either representation must account for
        # exactly two calls before the stack-aware entry and refresh its wrapper on fallback.
        self.assertEqual(sum(record.get('count', 1) for record in result['calls'][:-1]), 2)
        self.assertTrue(all(record['import'] == 'testImport' for record in result['calls']))
        self.assertIn({'addr': 'buf:out+0x20', 'bytes': 'deadbeef'}, result['writes'])
        self.assertEqual(result['ret'], {'rax': '0x93'})

    def test_stack_aware_import_series_observes_each_overflow_pointer(self):
        fixture = self._stacked_script_case('imports', [
            {'argc': 8, 'argi': [6, 7], 'argf32': [0], 'ret': 0,
             'series': {'arg': 6, 'format': 'timeval_us', 'values': [1_000_001, 2_000_002]}},
            {'argc': 8, 'argi': [6, 7], 'argf32': [0], 'ret': '0x93'},
        ], address='0x00400cc0', args={'rdi': 'buf:out'})
        result = self._run_stacked_script_case(fixture)
        self.assertEqual(result['calls'], [{
            'import': 'testImport', 'args': [f'buf:out+0x{8 + 12 * i:x}', hex(0x1111 * (i + 1))],
            'argf32': [float_bits],
        } for i, float_bits in enumerate(('0000803f', '000020c0', '4523c17f'))])
        writes = [(event['address'], event['size']) for event in result['access_trace']
                  if event['source'] == 'import_series' and event['access'] == 'write']
        self.assertEqual(writes, [('buf:out+0x8', 16), ('buf:out+0x14', 16)])

    def test_six_register_callbacks_do_not_read_unrequested_stack_slots(self):
        for kind in ('imports', 'stubs'):
            with self.subTest(kind=kind):
                fixture = self._stacked_script_case(kind, [{'argc': 6, 'ret': '0x91'}])
                result = self._run_stacked_script_case(fixture)
                self.assertEqual(result['calls'][0]['args'], [hex(i) for i in range(1, 7)])
                self.assertEqual(result['access_trace'], [])

    def test_scripted_callbacks_reject_invalid_argument_counts_and_indices_before_execution(self):
        malformed = (
            ('argc', -1), ('argc', 17), ('argc', True), ('argc', 7.5), ('argc', '7'),
            ('argi', [-1]), ('argi', [16]), ('argi', [False]), ('argi', [7.0]),
            ('argmem', [{'arg': -1, 'size': 1}]), ('argmem', [{'arg': 16, 'size': 1}]),
            ('argmem', [{'arg': '6', 'size': 1}]),
            ('writes', [{'arg': -1, 'bytes': '00'}]), ('writes', [{'arg': 16, 'bytes': '00'}]),
            ('writes', [{'arg': True, 'bytes': '00'}]),
            ('argf32', [-1]), ('argf32', [2]), ('argf32', [False]),
        )
        for kind in ('imports', 'stubs'):
            for field, value in malformed:
                with self.subTest(kind=kind, field=field, value=value):
                    # This authored function never calls a script. Rejection must happen in
                    # preflight, rather than letting malformed but unconsumed entries escape.
                    fixture = self._stacked_script_case(kind, [{field: value, 'ret': 0}],
                                                        address='0x00400900')
                    Path(self.case).write_text(json.dumps(fixture))
                    result = subprocess.run([
                        sys.executable, os.path.join(TOOLS, 'harness.py'), '--elf', self.boot,
                        '--case', self.case, '--address', fixture['address'],
                    ], capture_output=True, text=True, timeout=30)
                    self.assertEqual(result.returncode, 3, result.stderr or result.stdout)
                    self.assertIn(field, result.stderr)
                    self.assertNotIn('Exception ignored on calling ctypes callback', result.stderr)

    def test_stacked_pointer_scripts_keep_declared_buffer_bounds(self):
        for kind in ('imports', 'stubs'):
            for operation in ('argmem', 'writes'):
                with self.subTest(kind=kind, operation=operation):
                    entry = {'argc': 7, 'ret': 0, operation: [
                        {'arg': 6, 'size': 1} if operation == 'argmem' else {'arg': 6, 'bytes': '00'},
                    ]}
                    fixture = self._stacked_script_case(kind, [entry], stack=['buf:out+0x30'])
                    Path(self.case).write_text(json.dumps(fixture))
                    result = self.side_case(self.case, address=fixture['address'])
                    self.assertTrue(result.get('errors'), result)
                    self.assertTrue(any('outside declared' in error for error in result['errors']), result)
                    self.assertEqual(result['writes'], [])
                    self.assertEqual(result['redzone_writes'], [])

    def test_series_entry_writes_one_value_per_call(self):
        # The function reads the first 8 bytes the import writes: the timeval's seconds.
        case = dict(CASE, imports=[{'name': 'testImport', 'argc': 2, 'ret': 0,
                                    'series': {'arg': 1, 'format': 'timeval_us',
                                               'values': [0x1234 * 1_000_000 + 7]}}])
        with open(self.case, 'w') as f:
            json.dump(case, f)
        r = self.side()
        self.assertIn({'addr': 'buf:out+0x0', 'bytes': '3413'}, r['writes'])
        self.assertNotIn('errors', r)

    def test_stack_arguments(self):
        case = dict(CASE, address='0x00400800', args={}, stack=['0x1', '0x20', '0x300'], returns='i64', imports=[])
        with open(self.case, 'w') as f:
            json.dump(case, f)
        cmd = [sys.executable, os.path.join(TOOLS, 'harness.py'), '--elf', self.boot, '--case', self.case,
               '--address', '0x00400800']
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        out = json.loads(r.stdout)
        self.assertEqual(out['ret'], {'rax': '0x321'})
        self.assertEqual(out['preserved']['rsp'], 'kept')

    def test_unscripted_import_is_reported(self):
        case = dict(CASE, imports=[])
        with open(self.case, 'w') as f:
            json.dump(case, f)
        self.assertIn('errors', self.side())


if __name__ == '__main__':
    unittest.main()
