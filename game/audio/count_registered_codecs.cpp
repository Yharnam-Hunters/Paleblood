// SPDX-License-Identifier: GPL-2.0-or-later
// Return the number of registered FMOD codecs through a caller-supplied DWORD.
#include "plugin_list.h"

#include <cstddef>
#include <cstring>

namespace {
struct PluginManager {
    std::byte unknown_000[0x248];
    audio::plugin::ListLink codecs;
};
static_assert(offsetof(PluginManager, codecs) == 0x248);
}  // namespace

extern "C" uint32_t bb_audio_fmod_count_registered_codecs(const PluginManager *manager, uint32_t *output)
{
    if (output == nullptr)
        return audio::plugin::invalid_parameter;
    const uint32_t count = audio::plugin::count_entries(manager->codecs);
    std::memcpy(output, &count, sizeof(count));
    return 0;
}
