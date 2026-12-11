// SPDX-License-Identifier: GPL-2.0-or-later
// Set the FMOD plug-in manager's path if it fits, including its terminator.
#include "plugin_manager_path.h"
#include "string_copy_counted.h"
#include "../engine/string_length.h"

extern "C" uint32_t bb_audio_fmod_set_plugin_manager_path(audio::PluginManager *manager, const char *path)
{
    // The length check uses only the signed low 32 bits of the helper result.
    const int32_t length = static_cast<int32_t>(engine::string_length(path));
    constexpr uint32_t path_too_long = 0x25;
    if (length >= audio::plugin_path_bytes)
        return path_too_long;

    audio::fmod_string_copy_counted(manager->path, path, audio::plugin_path_bytes);
    return 0;
}
