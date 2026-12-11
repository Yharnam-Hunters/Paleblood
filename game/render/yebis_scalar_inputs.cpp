// SPDX-License-Identifier: GPL-2.0-or-later
// Forward three scalar inputs with fixed trailing arguments, then return low byte one.
// The original parameter meanings and external or computed callers are unknown.
#include "yebis_scalar_inputs.h"

extern "C" uint8_t bb_render_yebis_forward_scalar_inputs(float first, float second, float third)
{
    yebis::apply_scalar_inputs(yebis::scalar_input_state.get(), first, second, third,
                              yebis::scalar_input_fourth_argument.get(),
                              yebis::scalar_input_fifth_argument.get());
    return 1;
}
