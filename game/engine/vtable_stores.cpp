// SPDX-License-Identifier: GPL-2.0-or-later
// The family stores_vtable_0x057b93b0_and_clears_bit_30_at_8 (symbols/families.csv): copies of
// one destructor that gives the object the vtable address 0x057b93b0 (stored as it is, so it is
// the address point itself) and clears the released flag, bit 30 of the 32-bit flags at +8 (the
// same bit as flag_released, 0x40 in the byte at +0xb, in small_relative_families.cpp). The flags
// are read before the vtable is stored and written after it.
#include <cstddef>
#include <cstdint>

#include "runtime/original.h"

namespace {

struct FlaggedObject {
    const uint8_t *vtable;
    uint32_t flags;
};
static_assert(offsetof(FlaggedObject, flags) == 8);

constexpr uint32_t flag_released = 1u << 30;

RT_GLOBAL(0x057b93b0, released_object_vtable, const uint8_t);

}  // namespace

extern "C" void bb_engine_stores_vtable_0x057b93b0_and_clears_bit_30_at_8(FlaggedObject *object)
{
    const uint32_t flags = object->flags & ~flag_released;
    object->vtable = &released_object_vtable.get();
    object->flags = flags;
}
