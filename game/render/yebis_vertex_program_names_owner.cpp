// SPDX-License-Identifier: GPL-2.0-or-later
// Return the borrowed byte text produced by the owner's persistent names builder.
#include "yebis_vertex_program_names_owner.h"
#include "runtime/original.h"

namespace {
RT_ORIGINAL(0x01082570, build_vertex_program_names,
            yebis::VertexProgramNamesStringView *(yebis::VertexProgramNamesContext *, uint8_t));
}  // namespace

extern "C" const char *bb_render_yebis_read_vertex_names_from_owner(
    const yebis::VertexProgramNamesOwnerView *owner, uint8_t selector)
{
    auto *names = build_vertex_program_names(owner->programs.get(), selector);
    return names->data.get();
}
