// SPDX-License-Identifier: GPL-2.0-or-later
// Return the original DWORD technique count when shared state is present.
#include "yebis_scalar_inputs.h"

namespace {
RT_ORIGINAL(0x00ff9640, read_technique_count,
            uint32_t(yebis::ScalarInputState *, uint8_t));
}  // namespace

extern "C" uint32_t bb_render_yebis_read_used_technique_count()
{
    yebis::ScalarInputState *state = yebis::scalar_input_state.get();
    if (state == nullptr)
        return 0;
    return read_technique_count(state, 1);
}
