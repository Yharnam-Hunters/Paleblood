// SPDX-License-Identifier: GPL-2.0-or-later
// Path storage at the start of the FMOD plug-in manager.
#pragma once

#include <cstddef>
#include <cstdint>

namespace audio {

constexpr int32_t plugin_path_bytes = 256;

struct PluginManager {
    std::byte unknown_0000;
    char path[plugin_path_bytes];
};
static_assert(offsetof(PluginManager, path) == 1);

}  // namespace audio
