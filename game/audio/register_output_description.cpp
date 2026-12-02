// SPDX-License-Identifier: GPL-2.0-or-later
// Allocate a registration, copy the plug-in descriptor and append it to the system's output list.
#include "output_buffer_allocation.h"
#include "thread_services.h"

#include <cstddef>
#include <cstdint>
#include <cstring>

namespace {

struct OutputLink {
    OutputLink *next;
    OutputLink *previous;
};

struct OutputSystem {
    std::byte unknown_000[0x348];
    OutputLink outputs;
    std::byte unknown_358[0xd0];
    uint32_t next_output_id;
};
static_assert(offsetof(OutputSystem, outputs) == 0x348);
static_assert(offsetof(OutputSystem, next_output_id) == 0x428);

struct RegisteredOutput {
    std::byte plugin_fields[0x60];
    OutputLink link;
    uint64_t list_word;
    std::byte configuration[0x10];
    uint32_t id;
    std::byte remaining_fields[0xac];
};
static_assert(offsetof(RegisteredOutput, link) == 0x60);
static_assert(offsetof(RegisteredOutput, list_word) == 0x70);
static_assert(offsetof(RegisteredOutput, id) == 0x88);
static_assert(sizeof(RegisteredOutput) == 0x138);

RT_GLOBAL(0x04c8803e, plugin_factory_source, const char);
constexpr int32_t registration_source_line = 0x469;

// Load and store one unit before reading the next. The supplied descriptor can overlap
// the allocation; the ordering of the two wide transfers is observable in that case.
void copy_plugin_fields(RegisteredOutput *entry, const std::byte *source)
{
    auto *destination = reinterpret_cast<std::byte *>(entry);
    auto copy = [&](std::size_t offset, std::size_t width) {
        std::memmove(destination + offset, source + offset, width);
    };
    auto copy_words = [&](std::size_t begin, std::size_t end) {
        for (std::size_t pos = begin; pos < end; pos += 8)
            copy(pos, 8);
    };
    copy(0, 8);
    copy(8, 4);
    copy(0xc, 4);
    copy_words(0x10, 0x30);
    copy(0xc0, 16);
    copy(0x30, 16);
    copy_words(0x40, 0x60);
    copy_words(0x90, 0xc0);
    copy_words(0xd0, 0x130);
    copy(0x78, 4);
    copy(0x7c, 4);
    copy(0x80, 8);
    copy(0x130, 8);
}

}  // namespace

extern "C" uint32_t bb_audio_fmod_register_output_description(
    OutputSystem *system, const std::byte *descriptor, uint32_t *assigned_id)
{
    if (descriptor == nullptr)
        return 0x25;

    auto *entry = static_cast<RegisteredOutput *>(audio::allocate_audio_buffer(
        audio::thread_services.get()->memory_pool, sizeof(RegisteredOutput),
        plugin_factory_source.address(), registration_source_line, 0));
    if (entry == nullptr)
        return 0x2b;

    entry->link.next = &entry->link;
    entry->link.previous = &entry->link;
    entry->list_word = 0;
    copy_plugin_fields(entry, descriptor);

    const uint32_t id = system->next_output_id++;
    entry->id = id;
    entry->link.previous = system->outputs.previous;
    entry->link.next = &system->outputs;
    system->outputs.previous = &entry->link;
    entry->link.previous->next = &entry->link;
    if (assigned_id != nullptr)
        std::memcpy(assigned_id, &id, sizeof(id));
    return 0;
}
