// SPDX-License-Identifier: GPL-2.0-or-later
// Return the original technique-name string when shared state is present.
#include "yebis_scalar_inputs.h"

namespace {
using EmptyTechniqueNames = const char[1];
RT_GLOBAL(0x04bfe1a4, empty_technique_names, EmptyTechniqueNames);
RT_ORIGINAL(0x00ff9560, read_technique_names,
            const char *(yebis::ScalarInputState *, uint8_t));
}  // namespace

extern "C" const char *bb_render_yebis_read_used_technique_names()
{
    yebis::ScalarInputState *state = yebis::scalar_input_state.get();
    if (state == nullptr)
        return empty_technique_names.get();
    return read_technique_names(state, 1);
}
