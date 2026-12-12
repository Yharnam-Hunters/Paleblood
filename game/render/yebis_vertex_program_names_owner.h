// SPDX-License-Identifier: GPL-2.0-or-later
// Partial views of the owner and the persistent byte string returned by its builder.
#pragma once

#include "byte_field.h"

namespace yebis {
struct VertexProgramNamesContext;

struct VertexProgramNamesOwnerView {
    uint8_t unknown_0x0000[0xe0];
    render::Field<VertexProgramNamesContext *> programs;
};
static_assert(offsetof(VertexProgramNamesOwnerView, programs) == 0xe0);

struct VertexProgramNamesStringView {
    uint8_t unknown_0x0000[0x8];
    render::Field<const char *> data;
};
static_assert(offsetof(VertexProgramNamesStringView, data) == 0x8);
}  // namespace yebis
