// SPDX-License-Identifier: GPL-2.0-or-later
// Empty forwarders like tail_calls_empty_function, to three other empty functions: every member of
// the tail_calls_empty_function_0x<E> families (symbols/families.csv) is one `jmp` to the empty
// function E (a returns_nothing member). Jumping to a bare `ret` has no effect, rax included, so
// each replacement is an empty function as well; the cases compare all of rax, the argument
// registers and the memory they point at.

extern "C" void bb_leaf_tail_calls_empty_function_0x02c82960(void)
{
}

extern "C" void bb_leaf_tail_calls_empty_function_0x00836830(void)
{
}

extern "C" void bb_leaf_tail_calls_empty_function_0x00825fd0(void)
{
}
