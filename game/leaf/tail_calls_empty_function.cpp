// SPDX-License-Identifier: GPL-2.0-or-later
// Empty forwarders: every member of the tail_calls_empty_function family (symbols/families.csv)
// is one `jmp` to the same empty function (a returns_nothing member). Jumping to a bare `ret`
// has no effect, rax included, so the replacement is an empty function as well; the family's
// cases compare all of rax, the argument registers and the memory they point at.

extern "C" void bb_leaf_tail_calls_empty_function(void)
{
}
