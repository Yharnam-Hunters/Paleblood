// SPDX-License-Identifier: GPL-2.0-or-later
// FMOD binds the plug-in manager to the system that created it.
#include <cstddef>
#include <cstdint>
#include <cstring>

namespace {
struct FmodSystem;

struct PluginManager {
    std::byte unknown_000[0x420];
    std::byte owning_system[sizeof(FmodSystem *)];
};
static_assert(offsetof(PluginManager, owning_system) == 0x420);
}  // namespace

extern "C" uint32_t bb_audio_fmod_set_plugin_manager_system(PluginManager *manager, FmodSystem *system)
{
    std::memcpy(manager->owning_system, &system, sizeof(system));
    return 0;
}

extern "C" uint32_t bb_audio_fmod_get_plugin_manager_system(const PluginManager *manager, FmodSystem **output)
{
    std::memmove(output, manager->owning_system, sizeof(*output));
    return 0;
}
