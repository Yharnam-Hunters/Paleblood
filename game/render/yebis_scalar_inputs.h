// SPDX-License-Identifier: GPL-2.0-or-later
// Opaque state and call boundary used by the scalar-input forwarding entry.
#pragma once

#include "runtime/original.h"

namespace yebis {

// This entry only forwards the pointer; the complete class layout is unknown.
struct ScalarInputState;

RT_GLOBAL(0x05865ed0, scalar_input_state, ScalarInputState *);
// Preserve the original image reads, including any supported image-option patches.
// Their argument positions are known; their original parameter meanings are not.
RT_GLOBAL(0x04bfc4c4, scalar_input_fourth_argument, const float);
RT_GLOBAL(0x04bfc4c8, scalar_input_fifth_argument, const float);
RT_ORIGINAL(0x00fd48d0, apply_scalar_inputs,
            uint32_t(ScalarInputState *, float, float, float, float, float));

}  // namespace yebis
