// SPDX-License-Identifier: GPL-2.0-or-later
// Return the original fragment-program-name string when shared state is present.
#include "yebis_scalar_inputs.h"
#include "yebis_technique_names.h"

namespace {
RT_ORIGINAL(0x00ff98e0, read_fragment_program_names,
            const char *(yebis::ScalarInputState *, uint8_t));
}  // namespace

extern "C" const char *bb_render_yebis_read_used_fragment_program_names()
{
    yebis::ScalarInputState *state = yebis::scalar_input_state.get();
    if (state == nullptr)
        return yebis::empty_technique_names.get();
    return read_fragment_program_names(state, 1);
}
