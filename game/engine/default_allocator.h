// SPDX-License-Identifier: GPL-2.0-or-later
// The engine's default allocator, created the first time it is asked for and kept in its global
// (static_wide_string.h). Containers built without an allocator of their own take it.
#pragma once

#include "allocator.h"
#include "static_wide_string.h"

namespace engine {

inline Allocator *default_allocator()
{
    namespace string = static_wide_string;
    Allocator *allocator = string::default_allocator.get();
    if (!allocator) {
        allocator = string::acquire_default_allocator();
        string::default_allocator.get() = allocator;
    }
    return allocator;
}

}  // namespace engine
