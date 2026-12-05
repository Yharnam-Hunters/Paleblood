// SPDX-License-Identifier: GPL-2.0-or-later
// Engine: hands a value to an object that 0x02bf0230 returns, but only while a byte of that
// object is set. What the object is, what the byte marks and what the slot does are not
// established: they are named after what the code does with them.
#pragma once

#include <cstddef>
#include <cstdint>

#include "runtime/original.h"

namespace engine {

struct ForwardTarget;
struct ForwardTargetVtable {
    void *unknown_slots[0x5d];
    uint64_t (*take)(ForwardTarget *, const void *value);
};
static_assert(offsetof(ForwardTargetVtable, take) == 0x2e8);

struct ForwardTarget {
    const ForwardTargetVtable *vtable;
    uint8_t unknown_0x08[0x5f0];
    uint8_t enabled;   // a byte, not a bool: any nonzero value counts
};
static_assert(offsetof(ForwardTarget, enabled) == 0x5f8);

// Returns the object (kept original).
RT_ORIGINAL(0x02bf0230, forward_target, ForwardTarget *());
// The function replaced in forward_if_enabled.cpp, for its callers.
RT_ORIGINAL(0x02bd88c0, forward_if_enabled, uint64_t(const void *value));

}  // namespace engine
