// SPDX-License-Identifier: GPL-2.0-or-later
// Return the object pointer in the shared state; its ownership and purpose are unknown.
#include "yebis_scalar_state.h"

extern "C" yebis::StateObject *bb_render_yebis_read_state_object_118()
{
    return yebis::scalar_input_state.get()->object_118;
}
