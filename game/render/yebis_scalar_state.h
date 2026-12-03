// SPDX-License-Identifier: GPL-2.0-or-later
// Known state prefix for its object-pointer reader; the original class is larger.
#pragma once

#include <cstddef>
#include <cstdint>
#include "yebis_scalar_inputs.h"

namespace yebis {

// A caller dereferences the returned object, but its class identity is unknown.
struct StateObject;

// This is only the required prefix, not an allocation size or complete class layout.
struct ScalarInputState {
    uint8_t unknown_0x0000[0x118];
    StateObject *object_118;
};
static_assert(offsetof(ScalarInputState, object_118) == 0x118);

}  // namespace yebis
