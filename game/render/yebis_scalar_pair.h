// SPDX-License-Identifier: GPL-2.0-or-later
// Call boundary for the two-scalar forwarding entry; parameter meanings are unknown.
#pragma once

#include "yebis_scalar_inputs.h"

namespace yebis {

// Keep the original image read rather than substituting an equal literal.
RT_GLOBAL(0x04bfc4dc, scalar_pair_third_argument, const float);
RT_ORIGINAL(0x00fd4b60, apply_scalar_pair,
            uint32_t(ScalarInputState *, uint32_t, float, float, float));

}  // namespace yebis
