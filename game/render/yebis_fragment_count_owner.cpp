// SPDX-License-Identifier: GPL-2.0-or-later
// Forward the observed owner's program context and byte selector to its counter.
#include "yebis_fragment_count_owner.h"
#include "runtime/original.h"

namespace {
RT_ORIGINAL(0x01082780, count_fragment_programs,
            uint32_t(yebis::FragmentProgramCountContext *, uint8_t));
}  // namespace

extern "C" uint32_t bb_render_yebis_read_fragment_count_from_owner(
    const yebis::FragmentProgramOwnerView *owner, uint8_t selector)
{
    return count_fragment_programs(owner->programs.get(), selector);
}
