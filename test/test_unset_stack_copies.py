# SPDX-License-Identifier: GPL-2.0-or-later
"""verify.py's unset stack copies (docs/VERIFY.md, "Stack bytes the code never wrote")."""
import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import harness  # noqa: E402
import verify  # noqa: E402

FILL = 'a5'
RANGE = [{'addr': 'buf:table+0x10', 'size': 4, 'fill': FILL}]


def result(writes: list[dict], unset: list[dict] | None = None) -> dict:
    out = {'ret': {'rax': '0x0'}, 'preserved': {}, 'writes': writes, 'calls': []}
    if unset is not None:
        out['unset_stack_copies'] = unset
    return out


class UnsetStackCopies(unittest.TestCase):
    def test_fill_in_the_original_and_anything_in_the_replacement_matches(self):
        original = result([{'addr': 'buf:table+0x10', 'bytes': FILL * 4 + '11'}], RANGE)
        for replaced in ('00000000', '', 'a5a5a5a5'):
            writes = [{'addr': 'buf:table+0x10', 'bytes': replaced + '11'}] if replaced else \
                     [{'addr': 'buf:table+0x14', 'bytes': '11'}]
            self.assertEqual(verify.compare_case(original, result(writes, RANGE)), [], replaced)

    def test_bytes_outside_the_range_are_still_compared(self):
        original = result([{'addr': 'buf:table+0x10', 'bytes': FILL * 4 + '11'}], RANGE)
        replacement = result([{'addr': 'buf:table+0x10', 'bytes': FILL * 4 + '22'}], RANGE)
        self.assertEqual(verify.compare_case(original, replacement),
                         ['memory buf:table+0x14: original 11 replacement 22'])

    def test_an_original_byte_other_than_the_fill_fails(self):
        original = result([{'addr': 'buf:table+0x10', 'bytes': FILL * 3 + '00'}], RANGE)
        replacement = result([{'addr': 'buf:table+0x10', 'bytes': FILL * 3 + '00'}], RANGE)
        diffs = verify.compare_case(original, replacement)
        self.assertEqual(diffs, ['unset stack copy buf:table+0x13: original 00, not the stack fill a5'])

    def test_an_unwritten_original_byte_fails(self):
        original = result([{'addr': 'buf:table+0x10', 'bytes': FILL * 2}], RANGE)
        diffs = verify.compare_case(original, result([], RANGE))
        self.assertEqual(diffs, ['unset stack copy buf:table+0x12: original unwritten, not the stack fill a5'])

    def test_runs_declaring_different_ranges_fail(self):
        original = result([{'addr': 'buf:table+0x10', 'bytes': FILL * 4}], RANGE)
        self.assertIn('unset stack copies: the two runs declare different ranges',
                      verify.compare_case(original, result([{'addr': 'buf:table+0x10', 'bytes': FILL * 4}])))

    def test_without_a_declaration_every_byte_is_compared(self):
        original = result([{'addr': 'buf:table+0x10', 'bytes': FILL}])
        replacement = result([{'addr': 'buf:table+0x10', 'bytes': '00'}])
        self.assertEqual(verify.compare_case(original, replacement),
                         ['memory buf:table+0x10: original a5 replacement 00'])



class Declaration(unittest.TestCase):
    """harness.Run.unset_stack_copies checks a case's ranges against its buffers."""

    def declared(self, entries: list) -> list[dict]:
        run = harness.Run.__new__(harness.Run)
        run.case = {'unset_stack_copies': entries}
        run.buffers = {'table': (0x1000, 0x20)}
        return harness.Run.unset_stack_copies(run)

    def test_a_range_in_a_buffer_carries_the_fill(self):
        self.assertEqual(self.declared([{'addr': 'buf:table+0x1c', 'size': 4}]),
                         [{'addr': 'buf:table+0x1c', 'size': 4, 'fill': f'{harness.STACK_FILL:02x}'}])

    def test_ranges_outside_the_buffers_or_malformed_are_refused(self):
        for entry in ({'addr': 'buf:table+0x1d', 'size': 4}, {'addr': 'buf:other', 'size': 1},
                      {'addr': '0x05ac8288', 'size': 8}, {'addr': 'buf:table', 'size': 0}, {'addr': 'buf:table'}):
            with self.assertRaises(harness.BadInput, msg=entry):
                self.declared([entry])


if __name__ == '__main__':
    unittest.main()
