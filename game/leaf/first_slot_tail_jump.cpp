// SPDX-License-Identifier: GPL-2.0-or-later
// Forwarding thunks: every member of the tail_jumps_through_first_virtual_slot family
// (symbols/families.csv) is `48 8b 07 ff 20`: it tail-calls the first slot of its object's virtual
// table with the arguments it got (`jmp [rax]`). tail_jumps_through_virtual_slot holds the other
// slots, whose jump carries an offset.

#include "virtual_call.h"

constexpr std::size_t first_slot = 0;

extern "C" uint64_t bb_leaf_tail_jumps_through_first_virtual_slot(void *object, uint64_t second, uint64_t third,
                                                               uint64_t fourth, uint64_t fifth, uint64_t sixth)
{
    BB_TAIL_CALL return virtual_function<first_slot>(object)(object, second, third, fourth, fifth, sixth);
}
