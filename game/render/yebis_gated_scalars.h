// SPDX-License-Identifier: GPL-2.0-or-later
// Boundaries of the two-call scalar forwarder; the full state layout is unknown.
#pragma once

#include "yebis_scalar_inputs.h"

namespace yebis {

RT_GLOBAL(0x04bfc4d4, gated_scalar_second_fallback, const float);
RT_GLOBAL(0x04bfc4d8, gated_scalar_fourth_enabled, const float);
// These call boundaries expose only defined DWORD result bits. The forwarder
// ignores both results; the helpers' original logical declarations are unknown.
RT_ORIGINAL(0x00fd4d40, apply_gated_scalars,
            uint32_t(ScalarInputState *, uint32_t, float, float, float, float));
RT_ORIGINAL(0x00fd4f70, apply_final_scalars, uint32_t(ScalarInputState *, float, float));

}  // namespace yebis
