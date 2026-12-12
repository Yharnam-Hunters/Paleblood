// SPDX-License-Identifier: GPL-2.0-or-later
// FMOD plug-in queries use the initialization byte and manager pointer in this part of the system.
#pragma once

#include <cstddef>
#include <cstdint>

namespace audio::plugin {

struct PluginManager;

struct QuerySystem {
    std::byte unknown_0000[0x22];
    uint8_t initialized;
    std::byte unknown_0023[0x93c8 - 0x23];
    PluginManager *manager;
};
static_assert(offsetof(QuerySystem, initialized) == 0x22);
static_assert(offsetof(QuerySystem, manager) == 0x93c8);

enum class Type : uint32_t { output = 0, codec = 1, dsp = 2 };

}  // namespace audio::plugin
