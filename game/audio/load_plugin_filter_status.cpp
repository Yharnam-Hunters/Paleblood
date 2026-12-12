// SPDX-License-Identifier: GPL-2.0-or-later
// Load a plug-in and translate the two loader status codes accepted by this entry.
#include "runtime/original.h"

#include <cstdint>

namespace {
struct PluginManager;
RT_ORIGINAL(0x011b42f0, load_plugin_file,
            uint32_t(PluginManager *manager, const char *path, uint32_t *id, uintptr_t unused, uint32_t priority));
}  // namespace

extern "C" uint32_t bb_audio_fmod_load_plugin_filter_status(
    PluginManager *manager, const char *path, uint32_t *id, uintptr_t /*unused*/, uint32_t priority)
{
    const uint32_t status = load_plugin_file(manager, path, id, 0, priority);
    constexpr uint32_t ignored_load_errors[] = {0x13, 0x17};
    for (uint32_t ignored : ignored_load_errors) {
        if (status == ignored)
            return 0;
    }
    return status;
}
