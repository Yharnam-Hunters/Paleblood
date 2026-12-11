// SPDX-License-Identifier: GPL-2.0-or-later
// Store the FMOD system path and notify the manager present after the copy.
#include "plugin_system_path.h"
#include "string_copy_counted.h"
#include "../engine/string_length.h"

extern "C" uint32_t bb_audio_fmod_set_system_plugin_path(audio::PluginSystem *system, const char *path)
{
    const int32_t length = static_cast<int32_t>(engine::string_length(path));
    constexpr uint32_t path_too_long = 0x25;
    if (length >= audio::plugin_path_bytes)
        return path_too_long;

    audio::fmod_string_copy_counted(system->path, path, audio::plugin_path_bytes);
    if (system->manager != nullptr)
        audio::set_plugin_manager_path(system->manager, system->path);
    return 0;
}
