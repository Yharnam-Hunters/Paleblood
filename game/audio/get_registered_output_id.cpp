// SPDX-License-Identifier: GPL-2.0-or-later
// Read the ID of an FMOD output registration by its position in the plug-in list.
#include "plugin_list.h"

#include <cstddef>
#include <cstring>

namespace {
using audio::plugin::ListLink;

struct PluginManager {
    std::byte unknown_000[0x348];
    ListLink outputs;
};
static_assert(offsetof(PluginManager, outputs) == 0x348);

struct OutputListEntry {
    ListLink link;
    std::byte unknown_08[0x20];
    uint32_t id;
};
static_assert(offsetof(OutputListEntry, link) == 0);
static_assert(offsetof(OutputListEntry, id) == 0x28);
}  // namespace

extern "C" uint32_t bb_audio_fmod_get_registered_output_id(
    const PluginManager *manager, int32_t index, uint32_t *output)
{
    using audio::plugin::invalid_parameter;
    if (output == nullptr || index < 0)
        return invalid_parameter;

    const ListLink *node = manager->outputs.next;
    while (node != &manager->outputs && index > 0) {
        std::memcpy(&node, reinterpret_cast<const std::byte *>(node), sizeof(ListLink::next));
        --index;
    }
    if (node == &manager->outputs || node == nullptr)
        return invalid_parameter;

    // A selected record may end immediately after the four bytes of its ID.
    const auto *id = reinterpret_cast<const std::byte *>(node) + offsetof(OutputListEntry, id);
    std::memmove(output, id, sizeof(OutputListEntry::id));
    return 0;
}
