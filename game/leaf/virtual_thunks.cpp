// SPDX-License-Identifier: GPL-2.0-or-later
// A leaf family of forwarding thunks whose every member is the same bytes
// (symbols/families.csv; the parameterized thunk families are generated next to this file).
//
// exports_member_at_0x20_and_tail_calls_it stores the pointer at +0x20 through its second
// argument and tail-calls slot 8 of the object it points at.
#include "virtual_call.h"

constexpr std::size_t exported_member_offset = 0x20;
constexpr std::size_t exported_slot = 8;

extern "C" uint64_t bb_leaf_exports_member_at_0x20_and_tail_calls_it(void *object, uint64_t second, uint64_t third, uint64_t fourth, uint64_t fifth, uint64_t sixth)
{
    void *member = member_at<exported_member_offset>(object);
    *reinterpret_cast<void **>(second) = member;
    BB_TAIL_CALL return virtual_function<exported_slot>(member)(member, second, third, fourth, fifth, sixth);
}
