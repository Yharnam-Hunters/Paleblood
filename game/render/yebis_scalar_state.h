// SPDX-License-Identifier: GPL-2.0-or-later
// Known state prefix for its object-pointer readers; the original class is larger.
#pragma once

#include <cstddef>
#include <cstdint>
#include "yebis_scalar_inputs.h"

namespace yebis {

// Callers dereference these objects; their class identities and relationship are unknown.
struct StateObject;
struct StateObject128;
struct ObjectProducer;

// This is only the required prefix, not an allocation size or complete class layout.
struct ScalarInputState {
    uint8_t unknown_0x0000[0x18];
    ObjectProducer *object_producer;
    uint8_t unknown_0x0020[0xf8];
    StateObject *object_118;
    uint8_t unknown_0x0120[8];
    StateObject128 *object_128;
};
static_assert(offsetof(ScalarInputState, object_producer) == 0x18);
static_assert(offsetof(ScalarInputState, object_118) == 0x118);
static_assert(offsetof(ScalarInputState, object_128) == 0x128);

}  // namespace yebis
