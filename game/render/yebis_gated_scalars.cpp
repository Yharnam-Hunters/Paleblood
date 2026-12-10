// SPDX-License-Identifier: GPL-2.0-or-later
// Forward gated scalar values to two original state helpers, then return byte one.
// The source parameter meanings and external callers remain unknown.
#include "yebis_gated_scalars.h"
#include "../engine/scalar.h"

extern "C" uint8_t bb_render_yebis_forward_gated_scalars(
    uint32_t use_second_input, uint32_t word, uint32_t enable_fourth,
    float first, float second, float numerator, float denominator,
    float last_first, float last_second)
{
    // The original tests byte views of incoming GP carriers. Narrow explicitly;
    // uint8_t entry parameters let Clang assume the caller already zero-extended them.
    const float gated_second = static_cast<uint8_t>(use_second_input) != 0
        ? second : yebis::gated_scalar_second_fallback.get();
    const float gated_fourth = static_cast<uint8_t>(enable_fourth) != 0
        ? yebis::gated_scalar_fourth_enabled.get() : 0.0f;
    yebis::apply_gated_scalars(yebis::scalar_input_state.get(), word, first, gated_second,
                               engine::divide(numerator, denominator), gated_fourth);
    // The original reloads the state after the first call, retaining the input scalars.
    yebis::apply_final_scalars(yebis::scalar_input_state.get(), last_first, last_second);
    return 1;
}
