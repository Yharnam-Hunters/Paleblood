// SPDX-License-Identifier: GPL-2.0-or-later
// Only the observed self prefix and opaque program-owner pointer are known.
#pragma once

#include "byte_field.h"
#include "runtime/original.h"

namespace yebis {
struct VertexProgramOwnerView;

struct VertexProgramCountQueryView {
    uint8_t unknown_0x0000[0x30];
    render::Field<const VertexProgramOwnerView *> program_owner;
};
static_assert(offsetof(VertexProgramCountQueryView, program_owner) == 0x30);

RT_ORIGINAL(0x01074780, read_vertex_count_from_owner,
            uint32_t(const VertexProgramOwnerView *, uint8_t));
}  // namespace yebis
