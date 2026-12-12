// SPDX-License-Identifier: GPL-2.0-or-later
// Forward two scalars and fixed arguments to the original helper, then return byte one.
// External callers and the original parameter meanings remain unknown.
#include "yebis_scalar_pair.h"

extern "C" uint8_t bb_render_yebis_forward_scalar_pair(float first, float second)
{
    yebis::apply_scalar_pair(yebis::scalar_input_state.get(), 0, first, second,
                            yebis::scalar_pair_third_argument.get());
    return 1;
}
