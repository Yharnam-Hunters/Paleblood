// SPDX-License-Identifier: GPL-2.0-or-later
// Query the fragment-program count, reloading the owner after a returning assertion.
#include "yebis_fragment_program_count_query.h"
#include "yebis_interface_release.h"

namespace {
RT_GLOBAL(0x04c443f6, fragment_count_assert_message, const char);
RT_GLOBAL(0x04c44466, fragment_count_function_name, const char);
}  // namespace

extern "C" uint32_t bb_render_yebis_query_fragment_program_count(
    const yebis::FragmentProgramCountQueryView *source, uint8_t selector)
{
    auto *owner = source->program_owner.get();
    if (owner == nullptr) {
        yebis::c_assert(fragment_count_assert_message.address(),
                        fragment_count_function_name.address());
        // A returning assertion may publish a different owner.
        owner = source->program_owner.get();
    }
    return yebis::read_fragment_count_from_owner(owner, selector);
}
