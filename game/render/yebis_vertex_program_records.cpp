// SPDX-License-Identifier: GPL-2.0-or-later
// Count vertex-program records using the original byte-selector contribution.
#include "yebis_vertex_program_records.h"

namespace {
constexpr uint32_t vertex_program_kind = 1;
}  // namespace

extern "C" uint32_t bb_render_yebis_count_vertex_program_records(
    const yebis::VertexProgramCountContext *context, uint8_t selector)
{
    auto current = context->programs_begin.get();
    const auto end = context->programs_end.get();
    uint32_t count = 0;
    for (; current != end; ++current) {
        const auto *program = current->get();
        if (program->kind.get() == vertex_program_kind) {
            // Values above one remain byte selectors, rather than boolean true.
            count += (static_cast<uint32_t>(program->used.get() != 0) ^ selector) ^ 1u;
        }
    }
    return count;
}
