// SPDX-License-Identifier: GPL-2.0-or-later
// Only the observed prefix and pointer member are known, not the complete class.
#pragma once

#include "byte_field.h"

namespace yebis {
struct FragmentProgramCountContext;

struct FragmentProgramOwnerView {
    uint8_t unknown_0x0000[0xe0];
    render::Field<FragmentProgramCountContext *> programs;
};
static_assert(offsetof(FragmentProgramOwnerView, programs) == 0xe0);
}  // namespace yebis
