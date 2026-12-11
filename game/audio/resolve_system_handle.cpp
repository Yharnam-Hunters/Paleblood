// SPDX-License-Identifier: GPL-2.0-or-later
// Resolve an FMOD handle by matching its embedded link in the registered system list.
#include "thread_services.h"

#include <bit>
#include <cstddef>
#include <cstdint>

namespace audio {
struct PluginSystem;
}

namespace {

struct SystemLink {
    const SystemLink *next;
};

// Both the registry sentinel and each system's embedded link follow an eight-byte field.
struct SystemListEntry {
    std::byte unknown_0000[8];
    SystemLink link;
};
static_assert(offsetof(SystemListEntry, link) == 0x08);

constexpr uint32_t invalid_handle = 0x24;
constexpr uint32_t missing_output = 0x25;

}  // namespace

extern "C" uint32_t bb_audio_fmod_resolve_system_handle(audio::PluginSystem *handle, audio::PluginSystem **out)
{
    if (handle == nullptr)
        return invalid_handle;
    if (out == nullptr)
        return missing_output;

    const auto *registry = std::bit_cast<const SystemListEntry *>(audio::thread_services.get()->unknown_0x0000);
    const SystemLink *const sentinel = &registry->link;
    // Unregistered handles can be arbitrary values. Compare their addresses without dereferencing them.
    const uintptr_t wanted = reinterpret_cast<uintptr_t>(handle) + offsetof(SystemListEntry, link);
    const SystemLink *node = sentinel->next;
    do {
        if (reinterpret_cast<uintptr_t>(node) == wanted) {
            *out = handle;
            return 0;
        }
        node = node->next;
    } while (node != sentinel);
    return invalid_handle;
}
