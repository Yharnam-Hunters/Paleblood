// SPDX-License-Identifier: GPL-2.0-or-later
// Return the second proven object pointer; its ownership and purpose are unknown.
#include "yebis_scalar_state.h"

extern "C" yebis::StateObject128 *bb_render_yebis_read_state_object_128()
{
    return yebis::scalar_input_state.get()->object_128;
}
