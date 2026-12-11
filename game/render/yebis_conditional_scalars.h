// SPDX-License-Identifier: GPL-2.0-or-later
// Boundaries of the conditional scalar forwarding entry; full state layout unknown.
#pragma once

#include "yebis_scalar_inputs.h"

namespace yebis {

// These occupy the helper's third/fourth float positions; the caller's third
// input is forwarded last. Equal values at other image addresses are distinct reads.
RT_GLOBAL(0x04bfc4cc, conditional_scalar_first_image_argument, const float);
RT_GLOBAL(0x04bfc4d0, conditional_scalar_second_image_argument, const float);
// The complete helper defines EAX=0. Its original logical return is unknown;
// this call boundary exposes only that DWORD view, which the caller ignores.
RT_ORIGINAL(0x00fdc470, write_conditional_scalars,
            uint32_t(ScalarInputState *, uint32_t, float, float, float, float, float));

}  // namespace yebis
