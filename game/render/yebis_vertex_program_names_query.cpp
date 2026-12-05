// SPDX-License-Identifier: GPL-2.0-or-later
// Query borrowed vertex-program name text, reloading after a returning assertion.
#include "yebis_vertex_program_names_query.h"
#include "yebis_interface_release.h"

namespace {
RT_GLOBAL(0x04c44257, vertex_names_assert_message, const char);
RT_GLOBAL(0x04c442c7, vertex_names_function_name, const char);
}  // namespace

extern "C" const char *bb_render_yebis_query_vertex_program_names(
    const yebis::VertexProgramNamesQueryView *source, uint8_t selector)
{
    auto *owner = source->program_owner.get();
    if (owner == nullptr) {
        yebis::c_assert(vertex_names_assert_message.address(),
                        vertex_names_function_name.address());
        // A returning assertion may publish a different owner.
        owner = source->program_owner.get();
    }
    return yebis::read_vertex_names_from_owner(owner, selector);
}
