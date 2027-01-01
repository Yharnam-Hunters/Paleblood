// SPDX-License-Identifier: GPL-2.0-or-later
// Engine: a virtual setter (no direct callers) that hands a new value to a slot of a Havok-side
// system and remembers the last value it handed. The system's setter (0x00f6a370, kept original:
// Havok) stores the value in its 0x90-byte entry for the slot and, when its last argument is 0,
// refreshes the entry at once. What the object, the binding and the slot are is not established:
// they are named after what the code does with them.
#include <cstddef>
#include <cstdint>

#include "runtime/original.h"

namespace {

constexpr int32_t no_slot = INT32_MAX;
constexpr int32_t refresh_now = 0;

struct SlotBinding {
    uint8_t unknown_0x00[0x30];
    int32_t slot;   // no_slot: not bound to a slot
    int32_t value;
    void *system;
};
static_assert(offsetof(SlotBinding, slot) == 0x30 && offsetof(SlotBinding, value) == 0x34 &&
              offsetof(SlotBinding, system) == 0x38);

struct TrackedSlotValue {
    uint8_t unknown_0x00[0x38];
    SlotBinding *binding;
    uint8_t unknown_0x40[0xc];
    int32_t handed_value;
};
static_assert(offsetof(TrackedSlotValue, binding) == 0x38 && offsetof(TrackedSlotValue, handed_value) == 0x4c);

RT_ORIGINAL(0x00f6a370, set_slot_value, void(void *system, int32_t slot, int32_t value, int32_t defer));

}  // namespace

// With a binding to a slot, and a value other than the one handed last, stores the value in the
// binding, hands it to the system's slot and remembers it; otherwise does nothing.
extern "C" void bb_engine_tracked_slot_value_set_02240270(TrackedSlotValue *tracked, int32_t value)
{
    SlotBinding *binding = tracked->binding;
    if (binding == nullptr || binding->slot == no_slot || tracked->handed_value == value)
        return;
    binding->value = value;
    set_slot_value(binding->system, binding->slot, value, refresh_now);
    tracked->handed_value = value;
}
