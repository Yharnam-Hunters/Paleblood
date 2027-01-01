// SPDX-License-Identifier: GPL-2.0-or-later
// C++ local-static initialization imports. The first byte marks completed initialization.
#pragma once

#include <cstdint>

#include "runtime/original.h"

namespace engine {
using StaticGuard = uint64_t;
RT_ORIGINAL(0x02fbe538, static_guard_acquire, int32_t(StaticGuard *));
RT_ORIGINAL(0x02fbe558, static_guard_release, void(StaticGuard *));

// The first time through, takes the guard (the caller runs the initializer, then releases it).
inline bool static_guard_first_time(StaticGuard *guard)
{
    return *reinterpret_cast<const uint8_t *>(guard) == 0 && static_guard_acquire(guard) != 0;
}
}  // namespace engine
