// SPDX-License-Identifier: GPL-2.0-or-later
// Only the observed self prefix and opaque names-owner pointer are known.
#pragma once

#include "byte_field.h"
#include "runtime/original.h"

namespace yebis {
struct VertexProgramNamesOwnerView;

struct VertexProgramNamesQueryView {
    uint8_t unknown_0x0000[0x30];
    render::Field<const VertexProgramNamesOwnerView *> program_owner;
};
static_assert(offsetof(VertexProgramNamesQueryView, program_owner) == 0x30);

RT_ORIGINAL(0x01074760, read_vertex_names_from_owner,
            const char *(const VertexProgramNamesOwnerView *, uint8_t));
}  // namespace yebis
