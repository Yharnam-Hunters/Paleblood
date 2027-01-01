// SPDX-License-Identifier: GPL-2.0-or-later
// One engine family (symbols/families.csv), the copies of one function with the same bytes:
//  - passes_0x100_and_0x108_to_slot_0x70_of_0x110_and_0x118: an object holding two values
//    (+0x100, +0x108) and two targets (+0x110, +0x118) hands each value to its target's slot
//    +0x70, the first target first; the second call is a tail call, so its result is returned.
#include <cstddef>
#include <cstdint>

namespace {

struct Target;
struct TargetVtable {
    void *unknown_slots_0x00[14];
    uint64_t (*take)(Target *, void *value);
};
static_assert(offsetof(TargetVtable, take) == 0x70);
struct Target {
    const TargetVtable *vtable;
};

struct ValuesAndTargets {
    uint8_t unknown_0x000[0x100];
    void *first_value;
    void *second_value;
    Target *first_target;
    Target *second_target;
};
static_assert(offsetof(ValuesAndTargets, first_value) == 0x100 &&
              offsetof(ValuesAndTargets, second_target) == 0x118);

}  // namespace

extern "C" uint64_t bb_engine_passes_0x100_and_0x108_to_slot_0x70_of_0x110_and_0x118(ValuesAndTargets *object)
{
    object->first_target->vtable->take(object->first_target, object->first_value);
    return object->second_target->vtable->take(object->second_target, object->second_value);
}
