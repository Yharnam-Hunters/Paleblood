// SPDX-License-Identifier: GPL-2.0-or-later
// Flag-gated empty forwarders: every member of the
// tail_calls_empty_function_when_flag_0x0586a48d_set family (symbols/families.csv) is
// `cmp byte [flag], 0; je done; jmp EMPTY; done: ret`, where EMPTY is a bare `ret` (a
// returns_nothing member). Either way the call has no effect, rax included, so the replacement is
// an empty function; the family's cases compare all of rax, the argument registers and the memory
// they point at. No instruction in the executable writes the flag byte directly or takes its
// address, and no pointer to it is stored, so what it stands for is unknown.

#include "runtime/original.h"

#include <cstdint>

RT_GLOBAL(0x0586a48d, empty_forward_flag, const uint8_t);

extern "C" void bb_leaf_tail_calls_empty_function_when_flag_0x0586a48d_set(void)
{
}
