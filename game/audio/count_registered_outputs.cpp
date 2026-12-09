// SPDX-License-Identifier: GPL-2.0-or-later
// Return the number of registered FMOD outputs through a caller-supplied DWORD.
#include "plugin_list.h"

#include <cstddef>
#include <cstring>

namespace {
struct PluginManager {
    std::byte unknown_000[0x348];
    audio::plugin::ListLink outputs;
};
static_assert(offsetof(PluginManager, outputs) == 0x348);
}  // namespace

extern "C" uint32_t bb_audio_fmod_count_registered_outputs(const PluginManager *manager, uint32_t *output)
{
    if (output == nullptr)
        return audio::plugin::invalid_parameter;
    const uint32_t count = audio::plugin::count_entries(manager->outputs);
    std::memcpy(output, &count, sizeof(count));
    return 0;
}
