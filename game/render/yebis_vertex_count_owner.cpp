// SPDX-License-Identifier: GPL-2.0-or-later
// Forward the observed owner's program context and byte selector to its counter.
#include "yebis_vertex_count_owner.h"
#include "runtime/original.h"

namespace {
RT_ORIGINAL(0x01082650, count_vertex_programs,
            uint32_t(const yebis::VertexProgramCountContext *, uint8_t));
}  // namespace

extern "C" uint32_t bb_render_yebis_read_vertex_count_from_owner(
    const yebis::VertexProgramOwnerView *owner, uint8_t selector)
{
    return count_vertex_programs(owner->programs.get(), selector);
}
