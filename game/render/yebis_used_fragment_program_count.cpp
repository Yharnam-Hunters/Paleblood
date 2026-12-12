// SPDX-License-Identifier: GPL-2.0-or-later
// Return the original DWORD fragment-program count when shared state is present.
#include "yebis_scalar_inputs.h"

namespace {
RT_ORIGINAL(0x00ff99c0, read_fragment_program_count,
            uint32_t(yebis::ScalarInputState *, uint8_t));
}  // namespace

extern "C" uint32_t bb_render_yebis_read_used_fragment_program_count()
{
    yebis::ScalarInputState *state = yebis::scalar_input_state.get();
    if (state == nullptr)
        return 0;
    return read_fragment_program_count(state, 1);
}
