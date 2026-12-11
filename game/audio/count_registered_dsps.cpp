// SPDX-License-Identifier: GPL-2.0-or-later
// Return the number of registered FMOD DSPs through a caller-supplied DWORD.
#include "plugin_list.h"

#include <cstddef>
#include <cstring>

namespace {
struct PluginManager {
    std::byte unknown_000[0x190];
    audio::plugin::ListLink dsps;
};
static_assert(offsetof(PluginManager, dsps) == 0x190);
}  // namespace

extern "C" uint32_t bb_audio_fmod_count_registered_dsps(const PluginManager *manager, uint32_t *output)
{
    if (output == nullptr)
        return audio::plugin::invalid_parameter;
    const uint32_t count = audio::plugin::count_entries(manager->dsps);
    std::memcpy(output, &count, sizeof(count));
    return 0;
}
