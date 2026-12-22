// SPDX-License-Identifier: GPL-2.0-or-later
// Four families of tail calls to one fixed function (symbols/families.csv), each the copies of one
// function. Three clear a qword field of their object and then tail-call a fixed function with the
// object (most likely a derived destructor that resets a member before running its base's):
// - clears_0x28_then_tail_calls_0x027520e0: +0x28, then 0x027520e0 (which passes the object at
//   +0x18, when there is one, to 0x027286b0);
// - clears_0x20_then_tail_calls_0x02757b10 and clears_0x20_then_tail_calls_0x02757c60: +0x20,
//   then one of two functions that release a counted object at +0x18.
// The fourth, passes_object_at_0x05962fd8_and_zero_to_0x01b74690, ignores its arguments and
// tail-calls 0x01b74690 with the object the global 0x05962fd8 points at and 0 (a 32-bit argument).
// The callees stay original.
#include <cstddef>
#include <cstdint>

#include "runtime/original.h"

namespace {

struct ObjectWithField0x20 {
    uint8_t unknown_0x00[0x20];
    uint64_t field_0x20;
};
static_assert(offsetof(ObjectWithField0x20, field_0x20) == 0x20);

struct ObjectWithField0x28 {
    uint8_t unknown_0x00[0x28];
    uint64_t field_0x28;
};
static_assert(offsetof(ObjectWithField0x28, field_0x28) == 0x28);

RT_ORIGINAL(0x027520e0, pass_0x18_to_0x027286b0, void(ObjectWithField0x28 *));
RT_ORIGINAL(0x02757b10, release_counted_0x18_0x02757b10, void(ObjectWithField0x20 *));
RT_ORIGINAL(0x02757c60, release_counted_0x18_0x02757c60, void(ObjectWithField0x20 *));

struct GlobalObject;

RT_GLOBAL(0x05962fd8, global_object_0x05962fd8, GlobalObject *const);
RT_ORIGINAL(0x01b74690, call_0x01b74690, uint64_t(GlobalObject *, int32_t));

constexpr int32_t zero_argument = 0;

}  // namespace

extern "C" void bb_engine_clears_0x28_then_tail_calls_0x027520e0(ObjectWithField0x28 *object)
{
    object->field_0x28 = 0;
    pass_0x18_to_0x027286b0(object);
}

extern "C" void bb_engine_clears_0x20_then_tail_calls_0x02757b10(ObjectWithField0x20 *object)
{
    object->field_0x20 = 0;
    release_counted_0x18_0x02757b10(object);
}

extern "C" void bb_engine_clears_0x20_then_tail_calls_0x02757c60(ObjectWithField0x20 *object)
{
    object->field_0x20 = 0;
    release_counted_0x18_0x02757c60(object);
}

extern "C" uint64_t bb_engine_passes_object_at_0x05962fd8_and_zero_to_0x01b74690(void)
{
    return call_0x01b74690(global_object_0x05962fd8.get(), zero_argument);
}
