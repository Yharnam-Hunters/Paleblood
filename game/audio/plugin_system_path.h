// SPDX-License-Identifier: GPL-2.0-or-later
// FMOD retains the plug-in path in its system object and forwards it to the current manager.
#pragma once

#include "plugin_manager_path.h"
#include "runtime/original.h"

namespace audio {

struct PluginSystem {
    std::byte unknown_0000[0x93c8];
    PluginManager *manager;
    char path[plugin_path_bytes];
};
static_assert(offsetof(PluginSystem, manager) == 0x93c8);
static_assert(offsetof(PluginSystem, path) == 0x93d0);

RT_ORIGINAL(0x011b4290, set_plugin_manager_path, uint32_t(PluginManager *manager, const char *path));

}  // namespace audio
