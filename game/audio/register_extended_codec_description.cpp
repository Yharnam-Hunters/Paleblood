// SPDX-License-Identifier: GPL-2.0-or-later
// Register the descriptor returned by the FMODGetCodecDescriptionEx plug-in export.
#include "plugin_registration.h"

#include <cstring>
#include <limits>

namespace {
using namespace audio::plugin;

constexpr int32_t registration_source_line = 0x350;
constexpr std::size_t codec_callback_count = 8;
constexpr std::size_t trailing_codec_slots = 10;

struct CodecPrefix {
    DescriptorSlot name;
    DescriptorWord word_08;
    DescriptorWord word_0c;
    DescriptorWord word_10;
    DescriptorWord unknown_14;
    DescriptorSlot callbacks[codec_callback_count];
};
static_assert(sizeof(CodecPrefix) == 0x58);
static_assert(offsetof(CodecPrefix, callbacks) == 0x18);

struct CodecTail {
    DescriptorSlot slot_90;
    CallbackPair slots_98;
    DescriptorSlot trailing[trailing_codec_slots];
};
static_assert(offsetof(CodecTail, trailing) == 0x18);

struct ExtendedCodecDescriptor {
    CodecPrefix prefix;
    std::byte unknown_58[0x1c];
    DescriptorWord configuration;
    DescriptorWord flags;
    std::byte unknown_7c[4];
    DescriptorSlot slot_80;
    std::byte unknown_88[8];
    CodecTail tail;
};
static_assert(alignof(ExtendedCodecDescriptor) == 1);
static_assert(offsetof(ExtendedCodecDescriptor, configuration) == 0x74);
static_assert(offsetof(ExtendedCodecDescriptor, flags) == 0x78);
static_assert(offsetof(ExtendedCodecDescriptor, slot_80) == 0x80);
static_assert(offsetof(ExtendedCodecDescriptor, tail) == 0x90);
static_assert(sizeof(ExtendedCodecDescriptor) == 0xf8);

struct CodecLink {
    CodecLink *next;
    CodecLink *previous;
    uint64_t list_word;
    uint32_t priority;
    DescriptorWord configuration;
};
static_assert(offsetof(CodecLink, priority) == 0x18);

struct RegisteredCodec {
    CodecPrefix prefix;
    CodecLink link;
    DescriptorWord flags;
    std::byte unknown_7c[4];
    DescriptorSlot slot_80;
    uint32_t id;
    std::byte unknown_8c[4];
    CodecTail tail;
};
static_assert(offsetof(RegisteredCodec, link) == 0x58);
static_assert(offsetof(RegisteredCodec, flags) == 0x78);
static_assert(offsetof(RegisteredCodec, slot_80) == 0x80);
static_assert(offsetof(RegisteredCodec, id) == 0x88);
static_assert(offsetof(RegisteredCodec, tail) == 0x90);
static_assert(sizeof(RegisteredCodec) == sizeof(ExtendedCodecDescriptor));

struct CodecSystem {
    std::byte unknown_000[0x248];
    CodecLink codecs;
    std::byte unknown_268[0x1c0];
    uint32_t next_plugin_id;
};
static_assert(offsetof(CodecSystem, codecs) == 0x248);
static_assert(offsetof(CodecSystem, next_plugin_id) == 0x428);

void copy_descriptor_fields(RegisteredCodec &output, const ExtendedCodecDescriptor &input)
{
    // Descriptor storage can overlap the allocated record. Keep the two-slot transfer together.
    auto copy = [](auto &to, const auto &from) {
        std::memmove(to.data(), from.data(), to.size());
    };
    copy(output.prefix.name, input.prefix.name);
    copy(output.prefix.word_08, input.prefix.word_08);
    copy(output.prefix.word_10, input.prefix.word_10);
    copy(output.prefix.word_0c, input.prefix.word_0c);
    for (std::size_t i = 0; i < codec_callback_count; ++i)
        copy(output.prefix.callbacks[i], input.prefix.callbacks[i]);
    copy(output.link.configuration, input.configuration);
    copy(output.flags, input.flags);
    copy(output.slot_80, input.slot_80);
    copy(output.tail.slots_98, input.tail.slots_98);
    for (std::size_t i = 0; i < trailing_codec_slots; ++i)
        copy(output.tail.trailing[i], input.tail.trailing[i]);
}
}  // namespace

extern "C" uint32_t bb_audio_fmod_register_extended_codec_description(
    CodecSystem *system, const ExtendedCodecDescriptor *descriptor, uint32_t *assigned_id, uint32_t priority)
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
    copy_descriptor_fields(*entry, *descriptor);

    const uint32_t id = system->next_plugin_id++;
    entry->id = id;
    // The source of this final field can overlap the ID that was just assigned.
    std::memmove(entry->tail.slot_90.data(), descriptor->tail.slot_90.data(), sizeof(DescriptorSlot));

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
