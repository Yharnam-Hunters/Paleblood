// SPDX-License-Identifier: GPL-2.0-or-later
// Only the observed prefix and pointer member are known, not the complete class.
#pragma once

#include "byte_field.h"

namespace yebis {
struct VertexProgramCountContext;

struct VertexProgramOwnerView {
    uint8_t unknown_0x0000[0xe0];
    render::Field<const VertexProgramCountContext *> programs;
};
static_assert(offsetof(VertexProgramOwnerView, programs) == 0xe0);
}  // namespace yebis
