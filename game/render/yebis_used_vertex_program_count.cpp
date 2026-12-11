// SPDX-License-Identifier: GPL-2.0-or-later
// Return the original DWORD vertex-program count when shared state is present.
#include "yebis_scalar_inputs.h"

namespace {
RT_ORIGINAL(0x00ff9800, read_vertex_program_count,
            uint32_t(yebis::ScalarInputState *, uint8_t));
}  // namespace

extern "C" uint32_t bb_render_yebis_read_used_vertex_program_count()
{
    yebis::ScalarInputState *state = yebis::scalar_input_state.get();
    if (state == nullptr)
        return 0;
    return read_vertex_program_count(state, 1);
}
