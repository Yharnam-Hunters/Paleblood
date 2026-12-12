# SPDX-License-Identifier: GPL-2.0-or-later
"""tools/verification.py one_pass: inside a pass, source lookups answer exactly what a fresh scan
of game/ answers, and the pass never outlives its block. Synthetic sources only."""
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import verification  # noqa: E402
import validate_functions  # noqa: E402

SOURCES = {
    'game/a/one.cpp': '#include "one.h"\nextern "C" int bb_a_one(int x) { return x; }\n',
    'game/a/one.h': '#pragma once\r\n#include "../shared.h"\r\n',
    'game/shared.h': '#pragma once\n',
    'game/a/fam.cpp': 'extern "C" void *bb_a_fam_1 (void) { return 0; }\nextern "C" void bb_a_fam_two(void) {}\n',
    'game/a/trailing.cpp': 'void bb_a_fam_(void);\nvoid xbb_a_one(void);\n',
    'game/b/calls.c': 'void f(void) { bb_a_one(1); }\n',
}
NAMES = ['a_one', 'a_fam', 'a_fam_1', 'a_fam_', 'missing']


class OnePass(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        for rel, text in SOURCES.items():
            path = os.path.join(self.root, rel)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, 'w', newline='') as f:
                f.write(text)

    def tearDown(self):
        shutil.rmtree(self.root)

    def lookups(self):
        out = {}
        for name in NAMES:
            for family in (False, True):
                out[name, family] = (verification.defining_files(self.root, name, family),
                                     verification.source_files(self.root, name, family),
                                     verification.source_hash(self.root, name, family))
            out[name, 'validate'] = sorted(validate_functions.defining_files(self.root, name))
            out[name, 'returns'] = validate_functions.replacement_return_type(self.root, 'bb_' + name)
        return out

    def test_same_answers_as_a_fresh_scan(self):
        fresh = self.lookups()
        with verification.one_pass(self.root):
            self.assertEqual(self.lookups(), fresh)
        self.assertEqual(fresh['a_fam', True][0], ['game/a/fam.cpp'])        # bb_a_fam_( is not a member
        self.assertEqual(fresh['a_one', False][0], ['game/a/one.cpp', 'game/b/calls.c'])
        self.assertIn('game/shared.h', fresh['a_one', False][1])                # through a CRLF header
        self.assertEqual(fresh['a_fam_1', 'returns'], 'pointer')

    def test_pass_ends_with_its_block(self):
        with verification.one_pass(self.root):
            with verification.one_pass(self.root):
                pass
            self.assertIsNotNone(verification.current_pass(self.root))       # an inner block keeps the outer pass
        self.assertIsNone(verification.current_pass(self.root))
        before = verification.source_hash(self.root, 'a_one')
        with open(os.path.join(self.root, 'game', 'shared.h'), 'a') as f:
            f.write('// changed\n')
        self.assertNotEqual(verification.source_hash(self.root, 'a_one'), before)


if __name__ == '__main__':
    unittest.main()
