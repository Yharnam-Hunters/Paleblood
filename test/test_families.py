# SPDX-License-Identifier: GPL-2.0-or-later
"""Function families (docs/FAMILIES.md): shapes, the scanner's gates, the tables' validation,
the generated hook table and the session report's family evidence. Synthetic data only."""
import csv
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))

import families as fam  # noqa: E402
import family_emit  # noqa: E402
import family_scan  # noqa: E402
import family_verify  # noqa: E402
import gen_hooks  # noqa: E402
import match  # noqa: E402
import promote  # noqa: E402
import session_report  # noqa: E402
import validate_functions  # noqa: E402

PADDING_15 = bytes.fromhex('6666666666662e0f1f840000000000')


def write_csv(path, header, rows):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', newline='') as f:
        w = csv.writer(f, lineterminator='\n')
        w.writerow(header)
        w.writerows(rows)


class Shapes(unittest.TestCase):
    def test_fixed_shape_matches_only_its_exact_bytes(self):
        shape = fam.parse_shape('31 c0 c3')
        self.assertTrue(shape.matches(bytes.fromhex('31c0c3')))
        self.assertFalse(shape.matches(bytes.fromhex('31c0c390')))
        self.assertFalse(shape.matches(bytes.fromhex('c0c3')))
        self.assertIsNone(shape.value(bytes.fromhex('31c0c3')))

    def test_parameter_fields(self):
        self.assertEqual(fam.parse_shape('b8 {u32} c3').value(bytes.fromhex('b8d0000000c3')), 0xd0)
        disp = fam.parse_shape('48 8b 47 {d8} c3')
        self.assertEqual(disp.value(bytes.fromhex('488b4740c3')), 0x40)
        for negative_or_zero in ('488b47f8c3', '488b4700c3'):
            with self.assertRaises(fam.ShapeError):
                disp.value(bytes.fromhex(negative_or_zero))
        far = fam.parse_shape('48 8b 87 {d32} c3')
        self.assertEqual(far.value(bytes.fromhex('488b87d0cc0200c3')), 0x2ccd0)
        for negative_or_zero in ('488b87d0feffffc3', '488b8700000000c3', '488b8700000080c3'):
            with self.assertRaises(fam.ShapeError):
                far.value(bytes.fromhex(negative_or_zero))

    def test_bad_shapes_are_refused(self):
        for text in ('', 'C3', 'b8 {u32} {u8}', 'zz', 'b8 {u16}'):
            with self.assertRaises(fam.ShapeError):
                fam.parse_shape(text)

    def test_relative_fields_must_reach_their_targets(self):
        shape = fam.parse_shape('e8 {rel:0x00402000} 80 3d {rel:0x00403000+1} 00 c3')
        self.assertEqual(shape.size, 13)

        def code(address, call_target=0x402000, global_target=0x403000, last=b'\xc3'):
            call = struct.pack('<i', call_target - (address + 5))
            cmp = struct.pack('<i', global_target - (address + 5 + 2 + 4 + 1))
            return b'\xe8' + call + b'\x80\x3d' + cmp + b'\x00' + last

        for address in (0x401000, 0x401100, 0x5f0000):
            self.assertTrue(shape.matches(code(address), address))
            self.assertIsNone(shape.value(code(address), address))
        self.assertFalse(shape.matches(code(0x401000), 0x401100))           # same bytes, another address
        self.assertFalse(shape.matches(code(0x401000, call_target=0x402010), 0x401000))
        self.assertFalse(shape.matches(code(0x401000, global_target=0x403001), 0x401000))
        self.assertFalse(shape.matches(code(0x401000, last=b'\x90'), 0x401000))
        self.assertFalse(shape.matches(code(0x401000)[:-1], 0x401000))
        with self.assertRaises(fam.ShapeError):
            shape.value(code(0x401000))                                     # no address
        for text in ('e8 {rel:0x402000+0} c3', 'e8 {rel:402000} c3', 'b8 {u32} {u8} {rel:0x402000}'):
            with self.assertRaises(fam.ShapeError):
                fam.parse_shape(text)

    def test_a_relative_shape_may_have_one_parameter(self):
        shape = fam.parse_shape('48 03 05 {rel:0x00403000} ba {u32} c3')
        self.assertEqual(shape.size, 13)

        def code(address, value, target=0x403000):
            return (b'\x48\x03\x05' + struct.pack('<i', target - (address + 7)) + b'\xba'
                    + struct.pack('<I', value) + b'\xc3')

        for address, value in ((0x401000, 0x10), (0x5f0000, 0x640)):
            self.assertEqual(shape.value(code(address, value), address), value)
        self.assertFalse(shape.matches(code(0x401000, 0x10), 0x401100))
        self.assertFalse(shape.matches(code(0x401000, 0x10, target=0x403008), 0x401000))
        self.assertFalse(shape.matches(code(0x401000, 0x10)[:-1] + b'\x90', 0x401000))

    def test_names(self):
        family = {'family': 'returns_constant', 'system': 'leaf'}
        self.assertEqual(fam.member_name(family, '0x00401230'), 'leaf_returns_constant_00401230')
        self.assertEqual(fam.replacement(family, '0x1'), 'bb_leaf_returns_constant_0x1')
        self.assertEqual(fam.replacement(family, ''), 'bb_leaf_returns_constant')


class FakeImage:
    """Code at 0x401000.. as one buffer, addressed like the repository."""
    def __init__(self, code: bytes):
        self.data = code

    def offset(self, address):
        off = address - 0x401000
        return off if 0 <= off < len(self.data) else None


def scanner(code: bytes, functions, named=(), relocated=(), in_source=(), patched=(), pointed=(),
            libraries=(), proprietary=()):
    s = object.__new__(family_scan.Scanner)
    s.image = FakeImage(code)
    s.functions = list(functions)
    s.named = set(named)
    s.relocated = sorted(relocated)
    s.pointed = sorted(pointed)
    s.in_source = set(in_source)
    s.patched = list(patched)
    s.libraries = sorted(libraries)
    s.proprietary = set(proprietary)
    return s


class ScannerGates(unittest.TestCase):
    SHAPE = fam.parse_shape('c3')

    def layout(self, padding=PADDING_15):
        code = b'\xc3' + padding + b'\xc3' + PADDING_15 + b'\xcc' * 16
        return code, [(0x401000, 1), (0x401010, 1), (0x401020, 16)]

    def test_member_with_padding_to_the_next_function(self):
        code, functions = self.layout()
        reason, row = scanner(code, functions).classify(0, self.SHAPE)
        self.assertEqual(reason, 'member')
        self.assertEqual((row['address'], row['size'], row['extent'], row['value']), ('0x00401000', '1', '16', ''))

    def test_size_counting_padding_is_the_shape_size(self):
        # The export's size can include the first no-ops of the padding: the member is the code.
        code, functions = self.layout(b'\x90' + bytes.fromhex('66666666662e0f1f840000000000'))
        functions[0] = (0x401000, 2)
        reason, row = scanner(code, functions).classify(0, self.SHAPE)
        self.assertEqual((reason, row['size'], row['extent']), ('member', '1', '16'))
        self.assertEqual([r['address'] for r in scanner(code, functions).scan(self.SHAPE)[0]], ['0x00401000', '0x00401010'])

    def test_size_counting_code_is_no_member(self):
        code, functions = self.layout(b'\xc3' + bytes.fromhex('66666666662e0f1f840000000000'))
        functions[0] = (0x401000, 2)
        self.assertEqual(scanner(code, functions).classify(0, self.SHAPE)[0], 'shape')

    def test_validate_accepts_an_export_size_counting_padding(self):
        member = {'size': '102', 'extent': '112'}
        self.assertTrue(validate_functions.counts_padding(member, '103'))
        self.assertTrue(validate_functions.counts_padding(member, '112'))
        self.assertFalse(validate_functions.counts_padding(member, '113'))     # past the extent
        self.assertFalse(validate_functions.counts_padding({'size': '1', 'extent': '32'}, '17'))  # 16 bytes more
        self.assertFalse(validate_functions.counts_padding(member, '101'))

    def test_code_in_the_padding_excludes(self):
        code, functions = self.layout(bytes.fromhex('9090909090e90b0000009090909090'))
        self.assertEqual(scanner(code, functions).classify(0, self.SHAPE)[0], 'code after it before the next function')

    def test_each_gate_excludes(self):
        code, functions = self.layout()
        self.assertEqual(scanner(code, functions, named={0x401000}).classify(0, self.SHAPE)[0],
                         'already in symbols/functions.csv')
        self.assertEqual(scanner(code, functions, relocated={0x40100c}).classify(0, self.SHAPE)[0],
                         'relocation in its extent')
        self.assertEqual(scanner(code, functions, in_source={0x401000}).classify(0, self.SHAPE)[0],
                         'named by a game/ source file')
        self.assertEqual(scanner(code, functions, patched=[(0x40100f, 0x401010)]).classify(0, self.SHAPE)[0],
                         'community patch line in its extent')
        self.assertEqual(scanner(code, functions).classify(2, self.SHAPE)[0], 'shape')

    def test_proprietary_library_excludes(self):
        code, functions = self.layout()
        libraries = [(0x401000, 0x40100f, 'licensed'), (0x401010, 0x40102f, 'engine')]
        gated = scanner(code, functions, libraries=libraries, proprietary={'licensed'})
        self.assertEqual(gated.classify(0, self.SHAPE)[0], 'in a proprietary library (game/library_scope.csv)')
        self.assertEqual(gated.classify(1, self.SHAPE)[0], 'member')
        self.assertEqual(scanner(code, functions, libraries=libraries).classify(0, self.SHAPE)[0], 'member')

    def test_short_extent_excludes(self):
        code = b'\xc3' + b'\x90' * 7 + b'\xc3' + PADDING_15
        reason, _ = scanner(code, [(0x401000, 1), (0x401008, 1), (0x401018, 1)]).classify(0, self.SHAPE)
        self.assertEqual(reason, 'extent under 14 bytes')

    def test_pointed_address_ends_the_extent(self):
        # code after the padding that Ghidra did not split off: a member only when a relocation
        # points at it (a function reached through a pointer), and then the extent stops there
        code, functions = self.layout(bytes.fromhex('9090909090909090909090909090') + b'\xc3')
        self.assertEqual(scanner(code, functions).classify(0, self.SHAPE)[0],
                         'code after it before the next function')
        reason, row = scanner(code, functions, pointed={0x40100f}).classify(0, self.SHAPE)
        self.assertEqual((reason, row['extent']), ('member', '15'))
        # an address inside the member or past the next function changes nothing
        code, functions = self.layout(b'\x90' * 15)
        for pointed in ({0x401000}, {0x401010}, {0x401018}):
            reason, row = scanner(code, functions, pointed=pointed).classify(0, self.SHAPE)
            self.assertEqual((reason, row['extent']), ('member', '16'))
        # pointed at inside the padding: the extent stops there (here under the hook's 14 bytes)
        self.assertEqual(scanner(code, functions, pointed={0x401008}).classify(0, self.SHAPE)[0],
                         'extent under 14 bytes')

    def test_relocation_slot_reaching_into_the_extent(self):
        code, functions = self.layout()
        # an 8-byte slot starting 7 bytes before the member still overlaps its first byte
        self.assertEqual(scanner(code, functions, relocated={0x400ff9}).classify(0, self.SHAPE)[0],
                         'relocation in its extent')
        self.assertEqual(scanner(code, functions, relocated={0x400ff8}).classify(0, self.SHAPE)[0], 'member')


class Census(unittest.TestCase):
    """relative-census groups unclaimed functions by relative shape; growth finds a family's new
    members. Three copies of `call TARGET; ret` at 0x401000, 0x401010 and 0x401020."""
    TARGET = 0x500000

    def copies(self):
        code = b''
        for i in range(3):
            at = 0x401000 + 0x10 * i
            code += b'\xe8' + struct.pack('<i', self.TARGET - (at + 5)) + b'\xc3' + b'\x90' * 10
        code += b'\xcc' * 16
        return code, [(0x401000 + 0x10 * i, 6) for i in range(4)]

    def root(self, family_rows=(), members=None):
        root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, root)
        write_csv(os.path.join(root, fam.FAMILIES_TABLE), fam.FAMILY_HEADER,
                  [[r[k] for k in fam.FAMILY_HEADER] for r in family_rows])
        for name, rows in (members or {}).items():
            write_csv(fam.members_path(root, name), fam.MEMBER_HEADER, [[r[k] for k in fam.MEMBER_HEADER] for r in rows])
        return root

    def test_relative_shape_of_writes_calls_out_as_fields(self):
        code, _ = self.copies()
        shape = family_scan.relative_shape_of(family_scan.disassembler(), code[0x10:0x16], 0x401010)
        self.assertEqual(shape, 'e8 {rel:0x00500000} c3')

    def test_census_groups_copies_and_skips_family_members(self):
        code, functions = self.copies()
        s = scanner(code, functions)
        s.root = self.root()
        rows = family_scan.relative_census(s, 64, 2, 0)
        self.assertEqual([(r['members'], r['size'], r['shape']) for r in rows], [(3, 6, 'e8 {rel:0x00500000} c3')])
        member = {'address': '0x00401000', 'size': '6', 'extent': '16', 'value': '', 'status': 'verified'}
        family = {'family': 'calls_target', 'system': 'leaf', 'shape': 'e8 {rel:0x00500000} c3', 'returns': 'void',
                  'members': '1', 'bytes': '6', 'notes': 'x'}
        s.root = self.root([family], {'calls_target': [member]})
        self.assertEqual(family_scan.relative_census(s, 64, 2, 0)[0]['addresses'], [0x401010, 0x401020])
        self.assertEqual(family_scan.relative_census(s, 64, 3, 0), [])

    def test_growth_lists_members_the_table_lacks(self):
        code, functions = self.copies()
        s = scanner(code, functions, named={0x401020})
        member = {'address': '0x00401000', 'size': '6', 'extent': '16', 'value': '', 'status': 'verified'}
        family = {'family': 'calls_target', 'system': 'leaf', 'shape': 'e8 {rel:0x00500000} c3', 'returns': 'void',
                  'members': '1', 'bytes': '6', 'notes': 'x'}
        s.root = self.root([family], {'calls_target': [member]})
        groups = family_scan.growth(s)
        self.assertEqual([(g['family'], g['listed'], [r['address'] for r in g['new']]) for g in groups],
                         [('calls_target', 1, ['0x00401010'])])


class Tables(unittest.TestCase):
    """validate_functions.check_families on a synthetic repository."""

    def setUp(self):
        self.d = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.d, 'game', 'leaf'))
        with open(os.path.join(self.d, 'game', 'leaf', 'returns_zero.cpp'), 'w') as f:
            f.write('#include <cstdint>\nextern "C" uint64_t bb_leaf_returns_zero(void) { return 0; }\n')
        self.export = [{'address': '0x00401000', 'size': '3'}, {'address': '0x00401010', 'size': '3'},
                       {'address': '0x00401020', 'size': '40'}]
        self.family(['returns_zero', 'leaf', '31 c0 c3', 'i64', '2', '6', 'xor eax, eax; ret'])
        self.members([['0x00401000', '3', '16', '', 'replaced'], ['0x00401010', '3', '16', '', 'replaced']])

    def tearDown(self):
        shutil.rmtree(self.d)

    def family(self, row):
        write_csv(os.path.join(self.d, 'symbols', 'families.csv'), fam.FAMILY_HEADER, [row])

    def members(self, rows):
        write_csv(os.path.join(self.d, 'symbols', 'families', 'returns_zero.csv'), fam.MEMBER_HEADER, rows)

    def errors(self, named=(), hooked=()):
        return validate_functions.check_families(self.d, self.export, set(named), set(hooked), ['leaf'])

    def test_valid_tables(self):
        self.assertEqual(self.errors(), [])

    def test_counts_must_match_the_pre_registration(self):
        self.family(['returns_zero', 'leaf', '31 c0 c3', 'i64', '3', '9', 'xor eax, eax; ret'])
        self.assertTrue(any('registers 3' in e for e in self.errors()))

    def test_extent_must_not_pass_the_next_function(self):
        self.members([['0x00401000', '3', '18', '', 'replaced'], ['0x00401010', '3', '16', '', 'replaced']])
        self.assertTrue(any('passes the next function' in e for e in self.errors()))

    def test_extent_may_end_before_the_next_function(self):
        # at a function the export misses (tools/family_scan.py check reads where from the executable)
        self.members([['0x00401000', '3', '14', '', 'replaced'], ['0x00401010', '3', '16', '', 'replaced']])
        self.assertFalse(any('next function' in e for e in self.errors()))

    def test_member_cannot_also_be_named_or_hooked(self):
        self.assertTrue(any('functions.csv' in e for e in self.errors(named={'0x00401000'})))
        self.assertTrue(any('game/hooks.csv' in e for e in self.errors(hooked={'0x00401010'})))

    def test_replacement_must_exist_with_the_declared_return(self):
        self.family(['returns_zero', 'leaf', '31 c0 c3', 'void', '2', '6', 'xor eax, eax; ret'])
        self.assertTrue(any("returns 'uint64_t'" in e for e in self.errors()))
        os.remove(os.path.join(self.d, 'game', 'leaf', 'returns_zero.cpp'))
        self.assertTrue(any('no extern "C" definition' in e for e in self.errors()))

    def test_edge_verified_needs_a_current_passing_result(self):
        self.members([['0x00401000', '3', '16', '', 'edge-verified'], ['0x00401010', '3', '16', '', 'replaced']])
        self.assertTrue(any('without a current, passing edge result' in e for e in self.errors()))
        source = fam.source_hash(self.d, {'family': 'returns_zero', 'system': 'leaf'})
        write_csv(os.path.join(self.d, 'symbols', 'families', 'returns_zero.verification.csv'),
                  ['function', 'cases', 'option', 'total', 'passed', 'failed', 'quarantined', 'source', 'date'],
                  [['leaf_returns_zero_00401000', 'edge', '', '3', '3', '0', '0', source, '2026-11-10']])
        self.assertEqual(self.errors(), [])
        with open(os.path.join(self.d, 'game', 'leaf', 'returns_zero.cpp'), 'a') as f:
            f.write('// changed\n')
        self.assertTrue(any('without a current, passing edge result' in e for e in self.errors()))

    def test_duplicate_results_and_source_named_members_are_refused(self):
        source = fam.source_hash(self.d, {'family': 'returns_zero', 'system': 'leaf'})
        row = ['leaf_returns_zero_00401000', 'edge', '', '3', '3', '0', '0', source, '2026-11-10']
        write_csv(os.path.join(self.d, 'symbols', 'families', 'returns_zero.verification.csv'),
                  ['function', 'cases', 'option', 'total', 'passed', 'failed', 'quarantined', 'source', 'date'],
                  [row, row])
        self.assertTrue(any('more than one edge row' in e for e in self.errors()))
        os.remove(os.path.join(self.d, 'symbols', 'families', 'returns_zero.verification.csv'))
        with open(os.path.join(self.d, 'game', 'leaf', 'observed.c'), 'w') as f:
            f.write('/* observed at 0x00401010u */\n')
        self.assertTrue(any('names 0x00401010' in e for e in self.errors()))

    def test_value_must_fit_the_shape(self):
        self.family(['returns_zero', 'leaf', '31 c0 c3', 'i64', '2', '6', 'xor eax, eax; ret'])
        self.members([['0x00401000', '3', '16', '0x1', 'replaced'], ['0x00401010', '3', '16', '', 'replaced']])
        self.assertTrue(any('value must be empty' in e for e in self.errors()))

    def test_unknown_table_in_the_directory(self):
        write_csv(os.path.join(self.d, 'symbols', 'families', 'stray.csv'), fam.MEMBER_HEADER, [])
        self.assertTrue(any('stray.csv' in e for e in self.errors()))

    def test_hook_table(self):
        lines = gen_hooks.family_table(self.d)
        self.assertIn('void bb_leaf_returns_zero(void);', lines)
        self.assertIn('    { 0x00401000u, 16u, "returns_zero", (rt_hook_fn)bb_leaf_returns_zero },', lines)
        self.assertIn('const unsigned game_family_hook_count = 2u;', lines)

    def test_only_verified_members_get_named_guest_addresses(self):
        self.family(['returns_zero', 'leaf', '31 c0 c3', 'i64', '3', '9', 'xor eax, eax; ret'])
        self.members([['0x00401000', '3', '16', '', 'verified'],
                      ['0x00401010', '3', '16', '', 'edge-verified'],
                      ['0x00401020', '3', '16', '', 'verified']])
        entries = gen_hooks.verified_family_entries(self.d)
        self.assertEqual([line for line in entries if ' = ' in line],
                         ['    leaf_returns_zero_00401000 = 0x00401000u,',
                          '    leaf_returns_zero_00401020 = 0x00401020u,'])


class Emitter(unittest.TestCase):
    def test_one_replacement_per_value_and_the_validator_compares(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d)
        os.makedirs(os.path.join(d, 'game', 'leaf'))
        write_csv(os.path.join(d, 'symbols', 'families.csv'), fam.FAMILY_HEADER,
                  [['returns_constant', 'leaf', 'b8 {u32} c3', 'i64', '3', '18', 'mov eax, imm32; ret']])
        write_csv(os.path.join(d, 'symbols', 'families', 'returns_constant.csv'), fam.MEMBER_HEADER,
                  [['0x00401000', '6', '16', '0x2', 'replaced'], ['0x00401010', '6', '16', '0x10', 'replaced'],
                   ['0x00401020', '6', '16', '0x2', 'replaced']])
        text = family_emit.render(d, 'returns_constant')
        self.assertEqual(text.count('extern "C" uint64_t bb_leaf_returns_constant_'), 2)
        self.assertLess(text.index('_0x2(void)'), text.index('_0x10(void)'))
        export = [{'address': f'0x{0x401000 + 16 * i:08x}', 'size': '6'} for i in range(4)]
        errs = validate_functions.check_families(d, export, set(), set(), ['leaf'])
        self.assertTrue(any("differs from tools/family_emit.py's output" in e for e in errs))
        with open(os.path.join(d, 'game', 'leaf', 'returns_constant.cpp'), 'w') as f:
            f.write(text)
        self.assertEqual(validate_functions.check_families(d, export, set(), set(), ['leaf']), [])


class Evidence(unittest.TestCase):
    CHANGE = [{'family': 'returns_zero', 'shape': '31 c0 c3', 'members': 2, 'bytes': 6, 'replaced': 2,
               'edge-verified': 2, 'verified': 0}]

    def verify(self, **override):
        v = {'function': 'family:returns_zero', 'family': 'returns_zero', 'members': 2, 'cases': 6,
             'passed': 6, 'failed': 0, 'mutants': [{'mutant': 'bb_mutant_returns_one', 'members': 2, 'killed': 2}]}
        v.update(override)
        return v

    def test_clean_evidence(self):
        d = {'families': self.CHANGE, 'verify': [self.verify()]}
        self.assertEqual(session_report.family_evidence_errors(d, self.CHANGE), [])

    def test_surviving_mutant_or_failure_or_missing_evidence(self):
        for bad in (self.verify(mutants=[{'mutant': 'm', 'members': 2, 'killed': 1}]), self.verify(mutants=[]),
                    self.verify(failed=1, passed=5), self.verify(members=1)):
            self.assertTrue(session_report.family_evidence_errors({'families': self.CHANGE, 'verify': [bad]}, None))
        self.assertTrue(session_report.family_evidence_errors({'families': self.CHANGE, 'verify': []}, None))

    def test_report_must_list_every_changed_family(self):
        errs = session_report.family_evidence_errors({'families': [], 'verify': []}, self.CHANGE)
        self.assertTrue(any('omits changed families' in e for e in errs))

    def test_family_changes(self):
        families = {'returns_zero': {'shape': '31 c0 c3', 'bytes': '6'}}
        before = {'returns_zero': {'0x00401000': 'replaced'}}
        after = {'returns_zero': {'0x00401000': 'edge-verified', '0x00401010': 'edge-verified'}}
        [change] = session_report.family_changes(families, before, after)
        self.assertEqual((change['replaced'], change['edge-verified'], change['verified']), (1, 2, 0))
        self.assertEqual(session_report.family_changes(families, after, after), [])


class Sampling(unittest.TestCase):
    def test_sample_covers_every_value(self):
        members = [{'address': f'0x{0x401000 + 16 * i:08x}', 'value': '0x8' if i < 99 else '0x10'} for i in range(100)]
        picked = family_verify.sample_members(members, 10)
        self.assertEqual({m['value'] for m in picked}, {'0x8', '0x10'})
        self.assertLessEqual(len(picked), 12)

    def test_sibling(self):
        family = {'family': 'reads_qword_field', 'system': 'leaf'}
        self.assertEqual(family_verify.sibling_symbol(family, ['0x8', '0x10'], '0x8'), 'bb_leaf_reads_qword_field_0x10')
        self.assertEqual(family_verify.sibling_symbol(family, ['0x8', '0x10'], '0x10'), 'bb_leaf_reads_qword_field_0x8')
        self.assertIsNone(family_verify.sibling_symbol(family, ['0x8'], '0x8'))
        self.assertIsNone(family_verify.sibling_symbol(family, [], ''))


class MutantKills(unittest.TestCase):
    """A mutant counts as killed only by a clean witness: a case both sides ran to the end that
    still differs. A fault or a harness error on the mutant's side is reported as faulted."""
    MEMBER = '0x00401000'

    def report(self, mutant_result: dict) -> dict:
        from unittest import mock
        import verify
        family = {'family': 'synthetic', 'system': 'leaf', 'shape': 'c3', 'returns': 'i64'}
        generator = type('Generator', (), {
            'MUTANTS': {'synthetic': ['bb_mutant_synthetic']},
            'cases': staticmethod(lambda name, address, value: [{'id': 'only'}])})
        clean = {'ret': {'rax': '0x1'}, 'calls': [], 'memory': []}

        def run_shards(elf, entries, jobs, timeout):
            return {e['key']: (mutant_result if '/mutant/' in e['key'] else clean) for e in entries}
        with mock.patch.object(family_verify, 'family_row', return_value=family), \
                mock.patch.object(fam, 'members', return_value=[{'address': self.MEMBER, 'value': ''}]), \
                mock.patch.object(fam, 'case_module', return_value=generator), \
                mock.patch.object(fam, 'source_hash', return_value='0' * 16), \
                mock.patch.object(family_verify, 'run_shards', run_shards):
            return family_verify.verify_family('synthetic', 'elf', 'lib', 'mutants', compare=verify.compare)

    def mutant(self, report: dict) -> dict:
        (entry,) = report['mutants']
        return entry

    def test_a_clean_difference_kills(self):
        entry = self.mutant(self.report({'ret': {'rax': '0x2'}, 'calls': [], 'memory': []}))
        self.assertEqual((entry['killed'], entry['faulted'], entry['survivors']), (1, [], []))

    def test_a_fault_a_harness_error_or_an_untraced_call_is_not_a_kill(self):
        for result in ({'fault': 'signal 11'},
                       {'ret': {'rax': '0x1'}, 'calls': [], 'memory': [],
                        'errors': ['unscripted call to stubbed function 0x00500200']},
                       {'ret': {'rax': '0x2'}, 'calls': [], 'memory': [],
                        'instruction_trace': {'complete': True, 'skipped_host_calls': 1}}):
            entry = self.mutant(self.report(result))
            self.assertEqual((entry['killed'], entry['faulted'], entry['survivors']), (0, [self.MEMBER], []))

    def test_an_identical_result_survives(self):
        entry = self.mutant(self.report({'ret': {'rax': '0x1'}, 'calls': [], 'memory': []}))
        self.assertEqual((entry['killed'], entry['faulted'], entry['survivors']), (0, [], [self.MEMBER]))


def executable_elf(path: str, start: int, code: bytes) -> None:
    """An ELF whose one executable PT_LOAD holds CODE at virtual address START."""
    offset = 0x1000
    image = bytearray(offset + len(code))
    struct.pack_into('4s', image, 0, b'\x7fELF')
    struct.pack_into('<Q', image, 0x20, 0x40)
    struct.pack_into('<H', image, 0x38, 1)
    vaddr = start - match.IMAGE_BASE
    struct.pack_into('<IIQQQQQQ', image, 0x40, match.PT_LOAD, 5, offset, vaddr, vaddr, len(code), len(code), 0x1000)
    image[offset:] = code
    with open(path, 'wb') as f:
        f.write(image)


class Matching(unittest.TestCase):
    """A byte-exact row in symbols/families/<family>.matching.csv stands in for recorded cases
    (docs/MATCHING.md, "Families"); the edge result and an approved review are still required."""

    MEMBERS = ('0x00401000', '0x00401010')

    def setUp(self):
        self.d = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.d, 'game', 'leaf'))
        with open(os.path.join(self.d, 'game', 'leaf', 'returns_zero.cpp'), 'w') as f:
            f.write('#include <cstdint>\nextern "C" uint64_t bb_leaf_returns_zero(void) { return 0; }\n')
        self.export = [{'address': '0x00401000', 'size': '3'}, {'address': '0x00401010', 'size': '3'},
                       {'address': '0x00401020', 'size': '40'}]
        self.family = {'family': 'returns_zero', 'system': 'leaf'}
        write_csv(os.path.join(self.d, 'symbols', 'families.csv'), fam.FAMILY_HEADER,
                  [['returns_zero', 'leaf', '31 c0 c3', 'i64', '2', '6', 'xor eax, eax; ret']])
        self.statuses('verified', 'edge-verified')
        source = fam.source_hash(self.d, self.family)
        write_csv(os.path.join(self.d, 'symbols', 'families', 'returns_zero.verification.csv'),
                  ['function', 'cases', 'option', 'total', 'passed', 'failed', 'quarantined', 'source', 'date'],
                  [[fam.member_name(self.family, a), 'edge', '', '3', '3', '0', '0', source, '2026-11-12']
                   for a in self.MEMBERS])
        path = family_emit.matching_path(self.d, self.family)
        os.makedirs(os.path.dirname(path))
        with open(path, 'w') as f:
            f.write(family_emit.render_matching(self.d, 'returns_zero'))
        self.matched('yes', 'yes')
        self.reviews('approved', 'approved')

    def tearDown(self):
        shutil.rmtree(self.d)

    def statuses(self, *statuses):
        write_csv(fam.members_path(self.d, 'returns_zero'), fam.MEMBER_HEADER,
                  [[a, '3', '16', '', s] for a, s in zip(self.MEMBERS, statuses)])

    def matched(self, *exact):
        digest = match.source_hash(self.d, family_emit.matching_source(self.family))
        write_csv(match.family_table(self.d, 'returns_zero'), match.HEADER,
                  [[a, fam.member_name(self.family, a), 'clang-3.4.2', 'ps4-o2', '100.0' if e == 'yes' else '66.7', '',
                    e, e, 'game/matching/leaf/returns_zero.c', digest, '2026-11-12'] for a, e in zip(self.MEMBERS, exact)])

    def reviews(self, *verdicts):
        write_csv(os.path.join(self.d, 'symbols', 'families', 'returns_zero.reviews.csv'),
                  validate_functions.REVIEW_HEADER,
                  [[a, fam.member_name(self.family, a), '2026-11-12', 'independent AI review session', v,
                    'family review'] for a, v in zip(self.MEMBERS, verdicts)])

    def errors(self):
        return validate_functions.check_families(self.d, self.export, set(), set(), ['leaf'])

    def test_byte_exact_edge_and_review_make_a_member_verified(self):
        self.assertEqual(self.errors(), [])

    def test_without_a_byte_exact_row(self):
        self.matched('no', 'yes')
        self.assertTrue(any('without a current, passing recorded result or a current byte-exact row' in e
                            for e in self.errors()))
        os.remove(match.family_table(self.d, 'returns_zero'))
        self.assertTrue(any('byte-exact row' in e for e in self.errors()))

    def test_without_an_approved_review(self):
        self.reviews('changes requested', 'approved')
        self.assertTrue(any('without an approved review' in e for e in self.errors()))
        os.remove(os.path.join(self.d, 'symbols', 'families', 'returns_zero.reviews.csv'))
        self.assertTrue(any('without an approved review' in e for e in self.errors()))

    def test_changed_matching_source_no_longer_counts(self):
        with open(family_emit.matching_path(self.d, self.family), 'a') as f:
            f.write('// changed\n')
        errs = self.errors()
        self.assertTrue(any("differs from tools/family_emit.py --matching's output" in e for e in errs))
        self.assertTrue(any('changed since it was matched' in e for e in errs))
        self.assertTrue(any('byte-exact row' in e for e in errs))

    def test_table_rows_must_be_members_with_their_names(self):
        digest = match.source_hash(self.d, family_emit.matching_source(self.family))
        write_csv(match.family_table(self.d, 'returns_zero'), match.HEADER,
                  [['0x00401000', 'leaf_returns_zero_00401010', 'clang-3.4.2', 'ps4-o2', '100.0', '', 'yes', 'yes',
                    'game/matching/leaf/returns_zero.c', digest, '2026-11-12'],
                   ['0x00402000', 'leaf_returns_zero_00402000', 'clang-3.4.2', 'ps4-o2', '100.0', '', 'yes', 'yes',
                    'game/matching/leaf/returns_zero.c', digest, '2026-11-12']])
        errs = self.errors()
        self.assertTrue(any('name must be leaf_returns_zero_00401000' in e for e in errs))
        self.assertTrue(any('0x00402000 is not a member' in e for e in errs))

    def test_review_rows_must_be_members(self):
        write_csv(os.path.join(self.d, 'symbols', 'families', 'returns_zero.reviews.csv'),
                  validate_functions.REVIEW_HEADER,
                  [['0x00403000', 'leaf_returns_zero_00403000', '2026-11-12', 'x', 'approved', '']])
        self.assertTrue(any('0x00403000 is not a member' in e for e in self.errors()))

    def test_a_member_has_one_review_row(self):
        path = os.path.join(self.d, 'symbols', 'families', 'returns_zero.reviews.csv')
        write_csv(path, validate_functions.REVIEW_HEADER,
                  [[a, fam.member_name(self.family, a), '2026-11-12', 'independent AI review session', 'approved',
                    'family review'] for a in self.MEMBERS + self.MEMBERS[:1]])
        self.assertTrue(any(f'a second row for {self.MEMBERS[0]}' in e for e in self.errors()))

    def test_write_reviews_replaces_a_members_row(self):
        self.reviews('changes requested', 'approved')
        fam.write_reviews(self.d, 'returns_zero', [
            {'address': self.MEMBERS[0], 'name': fam.member_name(self.family, self.MEMBERS[0]), 'date': '2026-11-13',
             'reviewer': 'independent AI review session', 'verdict': 'approved', 'notes': 're-review'}])
        rows = fam.read_table(fam.reviews_path(self.d, 'returns_zero'), fam.REVIEW_HEADER)
        self.assertEqual([(r['address'], r['verdict'], r['notes']) for r in rows],
                         [(self.MEMBERS[0], 'approved', 're-review'), (self.MEMBERS[1], 'approved', 'family review')])
        self.assertEqual(self.errors(), [])

    def promoted(self) -> list[str]:
        old = promote.ROOT
        promote.ROOT = self.d
        try:
            self.assertEqual(promote.promote_families(dry_run=False), 0)
        finally:
            promote.ROOT = old
        self.assertEqual(self.errors(), [])
        return [m['status'] for m in fam.members(self.d, 'returns_zero')]

    def test_promote_families_needs_a_byte_exact_row(self):
        self.statuses('edge-verified', 'edge-verified')
        self.matched('yes', 'no')
        self.assertEqual(self.promoted(), ['verified', 'edge-verified'])

    def test_promote_families_needs_an_approved_review(self):
        self.statuses('edge-verified', 'edge-verified')
        self.reviews('approved', 'changes requested')
        self.assertEqual(self.promoted(), ['verified', 'edge-verified'])

    def test_match_family_compares_each_members_own_bytes(self):
        if not shutil.which('as') or not shutil.which('objdump'):
            self.skipTest('needs binutils')
        code = bytearray(0x20)
        code[0x00:0x03] = bytes.fromhex('31c0c3')          # a member, as the shape says
        code[0x10:0x13] = bytes.fromhex('31c9c3')          # differs from what we compile
        elf = os.path.join(self.d, 'eboot.elf')
        executable_elf(elf, 0x00401000, bytes(code))
        assembly = os.path.join(self.d, 'ours.s')
        with open(assembly, 'w') as f:
            f.write('.intel_syntax noprefix\n.text\n.globl leaf_returns_zero\n.type leaf_returns_zero,@function\n'
                    'leaf_returns_zero:\n  xor eax, eax\n  ret\n.size leaf_returns_zero, .-leaf_returns_zero\n')

        def assemble(compiler, flags, source, out):
            subprocess.run(['as', '--64', assembly, '-o', out], check=True)
        old = match.compile_source
        match.compile_source = assemble
        try:
            summary = match.match_family(self.d, 'returns_zero', elf)
        finally:
            match.compile_source = old
        self.assertEqual([r['byte_exact'] for r in summary['results']], ['yes', 'no'])
        self.assertEqual(summary['results'][1]['targets_checked'], 'no')
        match.record_family(self.d, summary)
        self.assertEqual(match.byte_exact_members(self.d, self.family), {'leaf_returns_zero_00401000'})


@unittest.skipUnless(shutil.which('as') and shutil.which('objdump'), 'needs binutils')
class MatchingFixedTargets(unittest.TestCase):
    """A family whose shape reaches a fixed place ({rel:ADDRESS}) is matched with its relocations
    resolved for each member's own address (docs/MATCHING.md, "Families")."""

    TARGET, OTHER = 0x00402000, 0x00403000

    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d)
        write_csv(os.path.join(self.d, 'symbols', 'functions.csv'), ['address', 'size', 'name', 'system', 'status', 'notes'],
                  [[f'0x{self.TARGET:08x}', '16', 'x_target', 'x', 'original', ''],
                   [f'0x{self.OTHER:08x}', '16', 'x_other', 'x', 'original', '']])
        write_csv(os.path.join(self.d, 'symbols', 'families.csv'), fam.FAMILY_HEADER,
                  [['tail_jumps_to_target', 'leaf', f'e9 {{rel:0x{self.TARGET:08x}}}', 'void', '2', '10', 'jmp target']])
        write_csv(fam.members_path(self.d, 'tail_jumps_to_target'), fam.MEMBER_HEADER,
                  [['0x00401000', '5', '16', '', 'edge-verified'], ['0x00401010', '5', '16', '', 'edge-verified']])
        source = os.path.join(self.d, 'game', 'matching', 'leaf', 'tail_jumps_to_target.c')
        os.makedirs(os.path.dirname(source))
        with open(source, 'w') as f:
            f.write('// assembled by the test\n')
        code = bytearray(0x20)
        for start in (0x00401000, 0x00401010):
            off = start - 0x00401000
            code[off] = 0xe9
            struct.pack_into('<i', code, off + 1, self.TARGET - (start + 5))
        self.elf = os.path.join(self.d, 'eboot.elf')
        executable_elf(self.elf, 0x00401000, bytes(code))

    def matched(self, callee: str) -> list[str]:
        assembly = os.path.join(self.d, f'{callee}.s')
        with open(assembly, 'w') as f:
            f.write('.intel_syntax noprefix\n.text\n.globl leaf_tail_jumps_to_target\n'
                    '.type leaf_tail_jumps_to_target,@function\nleaf_tail_jumps_to_target:\n'
                    f'  jmp {callee}\n.size leaf_tail_jumps_to_target, .-leaf_tail_jumps_to_target\n')

        def assemble(compiler, flags, source, out):
            subprocess.run(['as', '--64', assembly, '-o', out], check=True)
        old = match.compile_source
        match.compile_source = assemble
        try:
            summary = match.match_family(self.d, 'tail_jumps_to_target', self.elf)
        finally:
            match.compile_source = old
        return [r['byte_exact'] for r in summary['results']]

    def test_each_member_reaches_the_named_target(self):
        self.assertEqual(self.matched('x_target'), ['yes', 'yes'])

    def test_a_wrong_target_is_not_byte_exact(self):
        self.assertEqual(self.matched('x_other'), ['no', 'no'])


class MatchingValues(unittest.TestCase):
    def test_a_changed_value_makes_the_row_stale(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d)
        family = {'family': 'returns_constant', 'system': 'leaf'}
        write_csv(os.path.join(d, 'symbols', 'families.csv'), fam.FAMILY_HEADER,
                  [['returns_constant', 'leaf', 'b8 {u32} c3', 'i64', '2', '12', 'mov eax, imm32; ret']])
        members = [['0x00401000', '6', '16', '0x2', 'edge-verified'], ['0x00401010', '6', '16', '0x3', 'edge-verified']]
        write_csv(fam.members_path(d, 'returns_constant'), fam.MEMBER_HEADER, members)
        path = family_emit.matching_path(d, family)
        os.makedirs(os.path.dirname(path))
        with open(path, 'w') as f:
            f.write(family_emit.render_matching(d, 'returns_constant'))
        summary = {'family': 'returns_constant', 'source': family_emit.matching_source(family),
                   'compiler': 'clang-3.4.2', 'flags': 'ps4-o2',
                   'results': [{'address': a, 'function': fam.member_name(family, a), 'value': v,
                                'match_percent': '100.0', 'byte_exact': 'yes', 'targets_checked': 'yes'}
                               for a, _, _, v, _ in members]}
        match.record_family(d, summary)
        both = {'leaf_returns_constant_00401000', 'leaf_returns_constant_00401010'}
        self.assertEqual(match.byte_exact_members(d, family), both)
        members[0][3] = '0x3'           # the source still has both values, so only the value changed
        write_csv(fam.members_path(d, 'returns_constant'), fam.MEMBER_HEADER, members)
        self.assertEqual(match.byte_exact_members(d, family), {'leaf_returns_constant_00401010'})
        errs = match.check_family(d, family, fam.members(d, 'returns_constant'))
        self.assertTrue(any("member's value changed" in e for e in errs))


class MatchingFlagsAndSuffix(unittest.TestCase):
    """A template may name the flag set its family compiles with (a family whose originals check
    the stack canary) and a C++ suffix (a family whose originals use a pointer to member)."""

    def test_the_template_names_a_compiler_generated_function(self):
        # A static object's dynamic initialization is compiled under the compiler's own names.
        self.assertEqual(family_emit.matching_function('initialize_static_wide_string', 'engine_x'),
                         '__cxx_global_var_init')
        self.assertEqual(family_emit.matching_function('returns_all_bits', 'leaf_x'), 'leaf_x')
        names = family_emit.matching_symbol_names('initialize_static_wide_string')
        self.assertEqual(names['__dso_handle'], 'destructor_dso')
        self.assertEqual(family_emit.matching_symbol_names('returns_all_bits'), {})

    def test_the_template_chooses_flags_and_suffix(self):
        self.assertEqual(family_emit.matching_flags('posts_event_to_delegate_at_0x50', 'ps4-o2'), 'ps4-o2-sspall')
        self.assertEqual(family_emit.matching_flags('returns_all_bits', 'ps4-o2'), 'ps4-o2')
        family = {'family': 'posts_event_to_delegate_at_0x50', 'system': 'engine'}
        self.assertEqual(family_emit.matching_source(family), 'game/matching/engine/posts_event_to_delegate_at_0x50.cpp')
        self.assertTrue(family_emit.matching_path('/r', family).endswith('posts_event_to_delegate_at_0x50.cpp'))
        self.assertEqual(family_emit.matching_source({'family': 'returns_all_bits', 'system': 'leaf'}),
                         'game/matching/leaf/returns_all_bits.c')

    def test_match_family_compiles_with_the_templates_flags(self):
        seen = []

        def compile_stub(compiler, flags, source, out):
            seen.append(flags)
            raise match.BadInput('stop after the flags are chosen')
        old = match.compile_source
        match.compile_source = compile_stub
        try:
            with self.assertRaises(match.BadInput):
                match.match_family(ROOT, 'removes_debug_menu_entry_keyed_by_object', '/nonexistent.elf')
        finally:
            match.compile_source = old
        self.assertEqual(seen, ['ps4-o2-sspall'])

    def test_a_row_with_other_flags_than_the_templates_fails_the_check(self):
        family = next(f for f in fam.families(ROOT) if f['family'] == 'removes_debug_menu_entry_keyed_by_object')
        members = fam.members(ROOT, family['family'])
        self.assertEqual(match.check_family(ROOT, family, members), [])
        with tempfile.TemporaryDirectory() as d:
            for rel in (fam.FAMILIES_TABLE, os.path.relpath(fam.members_path(ROOT, family['family']), ROOT),
                        os.path.relpath(match.family_table(ROOT, family['family']), ROOT),
                        family_emit.matching_source(family)):
                os.makedirs(os.path.dirname(os.path.join(d, rel)), exist_ok=True)
                shutil.copy(os.path.join(ROOT, rel), os.path.join(d, rel))
            table = match.family_table(d, family['family'])
            with open(table) as f:
                text = f.read()
            with open(table, 'w') as f:
                f.write(text.replace(',ps4-o2-sspall,', ',ps4-o2,'))
            errs = match.check_family(d, family, members)
        self.assertTrue(any("flags must be ps4-o2-sspall, the family's template's" in e for e in errs))


class MatchingSources(unittest.TestCase):
    def test_every_registered_family_has_a_matching_template_and_its_symbols(self):
        # A focused tooling prerequisite can add support before its family is registered.
        # Every registered exact family still needs a template; staged support cannot waive that.
        # A relative family's members are large enough to record (docs/FAMILIES.md, "Relative
        # shapes"), so they take the recorded path to verified and need no matching template.
        exact = {f['family'] for f in fam.families(ROOT) if not fam.parse_shape(f['shape']).rels}
        self.assertLessEqual(exact, set(family_emit.MATCHING_TEMPLATES))
        text = family_emit.render_matching(ROOT, 'reads_qword_field')
        self.assertIn('uint64_t leaf_reads_qword_field_0x8(const struct object_with_qword_at_0x8 *object)', text)
        self.assertNotIn('bb_leaf_', text)      # the replacements' source hash must not see it

    def counter_root(self, root, name='increments_dword_field', value=''):
        write_csv(os.path.join(root, fam.FAMILIES_TABLE), fam.FAMILY_HEADER,
                  [[name, 'leaf', '8b 47 08 ff c0 89 47 08 c3', 'i64', 1, 9, 'synthetic shape']])
        write_csv(fam.members_path(root, name), fam.MEMBER_HEADER,
                  [['0x00401000', 9, 16, value, 'replaced']])

    def test_fixed_counter_matching_source(self):
        with tempfile.TemporaryDirectory() as root:
            self.counter_root(root)
            text = family_emit.render_matching(root, 'increments_dword_field')
        self.assertIn('uint8_t unknown_0x0000[8];', text)
        self.assertIn('uint32_t counter;', text)
        self.assertEqual(text.count('uint32_t leaf_increments_dword_field('), 1)
        self.assertIn('uint32_t next = object->counter + 1u;', text)
        self.assertIn('object->counter = next;', text)
        self.assertIn('return next;', text)
        self.assertNotIn('bb_leaf_', text)

    def test_fixed_counter_matching_source_rejects_a_parameter(self):
        with tempfile.TemporaryDirectory() as root:
            self.counter_root(root, value='0x8')
            with self.assertRaisesRegex(SystemExit, 'parameter values but one matching function'):
                family_emit.render_matching(root, 'increments_dword_field')

    def test_unsupported_matching_family_is_still_rejected(self):
        with tempfile.TemporaryDirectory() as root:
            self.counter_root(root, name='unsupported_counter')
            with self.assertRaisesRegex(SystemExit, 'no matching template'):
                family_emit.render_matching(root, 'unsupported_counter')


class FarFieldCaseRoom(unittest.TestCase):
    """The far-field cases size their object for the offset the neighbouring-value mutant uses
    (tools/family_verify.py sibling_symbol), so that mutant leaves a wrong value instead of a fault."""

    def test_room_covers_the_sibling_offset(self):
        cases = fam.case_module(ROOT, 'leaf')
        for far in cases.FAR_FIELD_FAMILIES:
            family = next(f for f in fam.families(ROOT) if f['family'] == far)
            members = fam.members(ROOT, far)
            values = sorted({m['value'] for m in members if m['value']}, key=lambda v: int(v, 16))
            for value in values:
                sibling = family_verify.sibling_symbol(family, values, value)
                if sibling is None:
                    continue
                sibling_offset = int(next(v for v in values if fam.replacement(family, v) == sibling), 16)
                size = cases.CASES[far]('0x00400000', int(value, 16))[0]['buffers']['object']['size']
                with self.subTest(family=far, value=value):
                    self.assertGreaterEqual(size, cases.SHIFTED_START + sibling_offset + 8)



class CaseHelpers(unittest.TestCase):
    def test_no_case_helper_or_constant_is_defined_twice(self):
        # A second definition replaces the first for every helper that reads the name when it runs,
        # so an earlier batch's families would be handed a later batch's helper or values.
        import ast
        path = os.path.join(ROOT, 'game', 'leaf', 'family_cases.py')
        with open(path) as f:
            tree = ast.parse(f.read())
        growing = {'CASES', 'MUTANTS'}  # built up across the file on purpose
        seen = {}
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
                names = [node.name]
            elif isinstance(node, ast.Assign):
                names = [target.id for target in node.targets if isinstance(target, ast.Name)]
            else:
                continue
            for name in names:
                if name in growing:
                    continue
                self.assertNotIn(name, seen, f'{name} is defined at lines {seen.get(name)} and {node.lineno}')
                seen[name] = node.lineno


    def test_every_family_generates_its_cases(self):
        # A case helper that fails when it runs (a name that no longer exists, values of the wrong
        # type) only shows when verify.py runs that family; generate every family's cases here.
        families_by_system = {}
        for family in fam.families(ROOT):
            families_by_system.setdefault(family['system'], []).append(family['family'])
        for system, names in families_by_system.items():
            generator = fam.case_module(ROOT, system)
            for name in names:
                for member in fam.members(ROOT, name):
                    value = int(member['value'], 16) if member['value'] else None
                    with self.subTest(family=name, member=member['address']):
                        self.assertTrue(generator.cases(name, member['address'], value))


if __name__ == '__main__':
    unittest.main()
