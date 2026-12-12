// SPDX-License-Identifier: GPL-2.0-or-later
// Register the descriptor returned by the FMODGetCodecDescription plug-in export.
#include "plugin_registration.h"

#include <cstring>
#include <limits>

namespace {
using namespace audio::plugin;

constexpr int32_t registration_source_line = 0x397;
constexpr uint32_t basic_codec_flags = 0x1f0;
constexpr std::size_t codec_callback_count = 8;
constexpr std::size_t trailing_codec_slots = 12;

struct CodecDescriptor {
    DescriptorSlot name;
    DescriptorWord word_08;
    DescriptorWord word_0c;
    DescriptorWord word_10;
    DescriptorWord unknown_14;
    DescriptorSlot callbacks[codec_callback_count];
};
static_assert(alignof(CodecDescriptor) == 1);
static_assert(offsetof(CodecDescriptor, callbacks) == 0x18);
static_assert(sizeof(CodecDescriptor) == 0x58);

struct CodecLink {
    CodecLink *next;
    CodecLink *previous;
    uint64_t list_word;
    uint32_t priority;
    uint32_t configuration;
};
static_assert(offsetof(CodecLink, priority) == 0x18);

struct RegisteredCodec {
    CodecDescriptor descriptor;
    CodecLink link;
    uint32_t flags;
    std::byte unknown_7c[4];
    uint64_t slot_80;
    uint32_t id;
    std::byte unknown_8c[0xc];
    std::array<DescriptorSlot, trailing_codec_slots> slots_98;
};
static_assert(offsetof(RegisteredCodec, link) == 0x58);
static_assert(offsetof(RegisteredCodec, flags) == 0x78);
static_assert(offsetof(RegisteredCodec, id) == 0x88);
static_assert(offsetof(RegisteredCodec, slots_98) == 0x98);
static_assert(sizeof(RegisteredCodec) == 0xf8);

struct CodecSystem {
    std::byte unknown_000[0x248];
    CodecLink codecs;
    std::byte unknown_268[0x1c0];
    uint32_t next_plugin_id;
};
static_assert(offsetof(CodecSystem, codecs) == 0x248);
static_assert(offsetof(CodecSystem, next_plugin_id) == 0x428);

void copy_descriptor(CodecDescriptor &output, const CodecDescriptor &input)
{
    // One transfer per field preserves the observed order for overlapping descriptors.
    auto copy = [](auto &to, const auto &from) {
        std::memmove(to.data(), from.data(), to.size());
    };
    copy(output.name, input.name);
    copy(output.word_08, input.word_08);
    copy(output.word_10, input.word_10);
    copy(output.word_0c, input.word_0c);
    for (std::size_t i = 0; i < codec_callback_count; ++i)
        copy(output.callbacks[i], input.callbacks[i]);
}
}  // namespace

extern "C" uint32_t bb_audio_fmod_register_codec_description(
    CodecSystem *system, const CodecDescriptor *descriptor, uint32_t *assigned_id, uint32_t priority)
{
    using namespace audio::plugin;
    if (descriptor == nullptr)
        return null_descriptor_error;

    auto *entry = static_cast<RegisteredCodec *>(audio::allocate_audio_buffer(
        audio::thread_services.get()->memory_pool, sizeof(RegisteredCodec),
        plugin_factory_source.address(), registration_source_line, 0));
    if (entry == nullptr)
        return registration_allocation_error;

    auto &link = entry->link;
    link.priority = std::numeric_limits<uint32_t>::max();
    link.next = &link;
    link.previous = &link;
    link.list_word = 0;
    copy_descriptor(entry->descriptor, *descriptor);
    link.configuration = 0;
    entry->flags = basic_codec_flags;
    entry->slot_80 = 0;
    entry->slots_98.fill({});

    const uint32_t id = system->next_plugin_id++;
    entry->id = id;
    // The sentinel has its own priority. If no priority is higher, the new link stays detached.
    auto *node = system->codecs.next;
    do {
        if (node->priority > priority) {
            link.priority = priority;
            link.previous = node->previous;
            link.next = node;
            node->previous = &link;
            link.previous->next = &link;
            break;
        }
        node = node->next;
    } while (node->previous != &system->codecs);
    if (assigned_id != nullptr)
        std::memcpy(assigned_id, &id, sizeof(id));
    return 0;
}
