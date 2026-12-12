// SPDX-License-Identifier: GPL-2.0-or-later
// Resolve the FMOD system handle before applying the path to the returned system.
#include <cstdint>

#include "runtime/original.h"

namespace audio {

struct PluginSystem;
RT_ORIGINAL(0x01108d50, resolve_system_handle, uint32_t(PluginSystem *handle, PluginSystem **out));
RT_ORIGINAL(0x01111760, set_system_plugin_path, uint32_t(PluginSystem *system, const char *path));

}  // namespace audio

extern "C" uint32_t bb_audio_fmod_set_checked_system_plugin_path(audio::PluginSystem *handle, const char *path)
{
    audio::PluginSystem *system;
    const uint32_t status = audio::resolve_system_handle(handle, &system);
    if (status != 0)
        return status;
    return audio::set_system_plugin_path(system, path);
}
