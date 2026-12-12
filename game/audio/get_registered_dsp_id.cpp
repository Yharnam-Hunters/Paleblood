// SPDX-License-Identifier: GPL-2.0-or-later
// Read the ID of an FMOD DSP registration by its position in the plug-in list.
#include "plugin_list.h"

#include <cstddef>
#include <cstring>

namespace {
using audio::plugin::ListLink;

struct PluginManager {
    std::byte unknown_000[0x190];
    ListLink dsps;
};
static_assert(offsetof(PluginManager, dsps) == 0x190);

struct DspListEntry {
    ListLink link;
    std::byte unknown_08[0x34];
    uint32_t id;
};
static_assert(offsetof(DspListEntry, link) == 0);
static_assert(offsetof(DspListEntry, id) == 0x3c);
}  // namespace

extern "C" uint32_t bb_audio_fmod_get_registered_dsp_id(
    const PluginManager *manager, int32_t index, uint32_t *output)
{
    using audio::plugin::invalid_parameter;
    if (output == nullptr || index < 0)
        return invalid_parameter;

    const ListLink *node = manager->dsps.next;
    while (node != &manager->dsps && index > 0) {
        std::memcpy(&node, reinterpret_cast<const std::byte *>(node), sizeof(ListLink::next));
        --index;
    }
    if (node == &manager->dsps || node == nullptr)
        return invalid_parameter;

    // A selected record may end immediately after the four bytes of its ID.
    const auto *id = reinterpret_cast<const std::byte *>(node) + offsetof(DspListEntry, id);
    std::memmove(output, id, sizeof(DspListEntry::id));
    return 0;
}
