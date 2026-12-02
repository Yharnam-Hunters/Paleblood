// SPDX-License-Identifier: GPL-2.0-or-later
// Read the ID of an FMOD codec registration by its position in the plug-in list.
#include "plugin_list.h"

#include <cstddef>
#include <cstring>

namespace {
using audio::plugin::ListLink;

struct PluginManager {
    std::byte unknown_000[0x248];
    ListLink codecs;
};
static_assert(offsetof(PluginManager, codecs) == 0x248);

struct CodecListEntry {
    ListLink link;
    std::byte unknown_08[0x28];
    uint32_t id;
};
static_assert(offsetof(CodecListEntry, link) == 0);
static_assert(offsetof(CodecListEntry, id) == 0x30);
}  // namespace

extern "C" uint32_t bb_audio_fmod_get_registered_codec_id(
    const PluginManager *manager, int32_t index, uint32_t *output)
{
    using audio::plugin::invalid_parameter;
    if (output == nullptr || index < 0)
        return invalid_parameter;

    const ListLink *node = manager->codecs.next;
    while (node != &manager->codecs && index > 0) {
        std::memcpy(&node, reinterpret_cast<const std::byte *>(node), sizeof(ListLink::next));
        --index;
    }
    if (node == &manager->codecs || node == nullptr)
        return invalid_parameter;

    // A selected record may end immediately after the four bytes of its ID.
    const auto *id = reinterpret_cast<const std::byte *>(node) + offsetof(CodecListEntry, id);
    std::memmove(output, id, sizeof(CodecListEntry::id));
    return 0;
}
