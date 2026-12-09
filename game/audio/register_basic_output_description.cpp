// SPDX-License-Identifier: GPL-2.0-or-later
// Register the short descriptor returned by the FMODGetOutputDescription plug-in export.
#include "plugin_registration.h"

#include <cstring>
#include <iterator>

namespace {
using namespace audio::plugin;

constexpr int32_t registration_source_line = 0x4ba;
constexpr uint32_t basic_configuration_words[] = {1, 0x248};

void copy_basic_fields(OutputPrefix &output, const OutputPrefix &input)
{
    // Descriptor and registration may overlap. The middle of the three slots
    // following driver_count retains the bytes supplied by the allocator.
    auto copy = [](auto &to, const auto &from) {
        std::memmove(to.data(), from.data(), to.size());
    };
    copy(output.name, input.name);
    copy(output.word_08, input.word_08);
    copy(output.word_0c, input.word_0c);
    copy(output.driver_count, input.driver_count);
    copy(output.slots_18[0], input.slots_18[0]);
    constexpr std::size_t last = remaining_driver_slots - 1;
    copy(output.slots_18[last], input.slots_18[last]);
    copy(output.close_and_update, input.close_and_update);
    for (std::size_t i = 0; i < std::size(output.slots_40); ++i)
        copy(output.slots_40[i], input.slots_40[i]);
}

}  // namespace

extern "C" uint32_t bb_audio_fmod_register_basic_output_description(
    audio::plugin::OutputSystem *system, const audio::plugin::OutputPrefix *descriptor,
    uint32_t *assigned_id)
{
    using namespace audio::plugin;
    if (descriptor == nullptr)
        return null_descriptor_error;

    auto *entry = static_cast<RegisteredOutput *>(audio::allocate_audio_buffer(
        audio::thread_services.get()->memory_pool, sizeof(RegisteredOutput),
        plugin_factory_source.address(), registration_source_line, 0));
    if (entry == nullptr)
        return registration_allocation_error;

    // Only the previous link is initialized before the descriptor is consumed.
    entry->link.previous = &entry->link;
    entry->list_word = 0;
    copy_basic_fields(entry->prefix, *descriptor);
    auto &config = entry->configuration;
    std::memcpy(config.word_78.data(), &basic_configuration_words[0], config.word_78.size());
    std::memcpy(config.word_7c.data(), &basic_configuration_words[1], config.word_7c.size());
    config.slot_80 = {};
    entry->callbacks.output_counters = {};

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
