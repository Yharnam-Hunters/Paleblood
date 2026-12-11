// SPDX-License-Identifier: GPL-2.0-or-later
// Only the observed self prefix and opaque program-owner pointer are known.
#pragma once

#include "byte_field.h"
#include "runtime/original.h"

namespace yebis {
struct FragmentProgramOwnerView;

struct FragmentProgramCountQueryView {
    uint8_t unknown_0x0000[0x30];
    render::Field<const FragmentProgramOwnerView *> program_owner;
};
static_assert(offsetof(FragmentProgramCountQueryView, program_owner) == 0x30);

RT_ORIGINAL(0x010747b0, read_fragment_count_from_owner,
            uint32_t(const FragmentProgramOwnerView *, uint8_t));
}  // namespace yebis
