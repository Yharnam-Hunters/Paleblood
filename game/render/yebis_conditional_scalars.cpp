// SPDX-License-Identifier: GPL-2.0-or-later
// Forward scalar inputs with zero and two original image values, then return byte one.
// The helper conditionally stores the last scalar; parameter meanings and callers are unknown.
#include "yebis_conditional_scalars.h"

extern "C" uint8_t bb_render_yebis_forward_conditional_scalars(float first, float second, float third)
{
    yebis::write_conditional_scalars(yebis::scalar_input_state.get(), 0, first, second,
                                     yebis::conditional_scalar_first_image_argument.get(),
                                     yebis::conditional_scalar_second_image_argument.get(), third);
    return 1;
}
