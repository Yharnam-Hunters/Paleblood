// SPDX-License-Identifier: GPL-2.0-or-later
// Allocate a registration, copy the plug-in descriptor and append it to the system's output list.
#include "plugin_registration.h"

#include <cstring>
#include <iterator>

namespace {
using namespace audio::plugin;
constexpr int32_t registration_source_line = 0x469;

void copy_plugin_fields(RegisteredOutput *entry, const ExtendedDescriptor *source)
{
    // One load and store per unit. In particular, the thread pair is copied before
    // the earlier close/update pair; reversing them changes overlapping registrations.
    auto copy = [](auto &to, const auto &from) {
        std::memmove(to.data(), from.data(), to.size());
    };
    auto copy_slots = [&](auto &to, const auto &from) {
        for (std::size_t i = 0; i < std::size(to); ++i)
            copy(to[i], from[i]);
    };
    auto &prefix = entry->prefix;
    const auto &input = source->prefix;
    copy(prefix.name, input.name);
    copy(prefix.word_08, input.word_08);
    copy(prefix.word_0c, input.word_0c);
    copy(prefix.driver_count, input.driver_count);
    copy_slots(prefix.slots_18, input.slots_18);
    copy(entry->callbacks.start_and_stop_threads, source->callbacks.start_and_stop_threads);
    copy(prefix.close_and_update, input.close_and_update);
    copy_slots(prefix.slots_40, input.slots_40);
    copy_slots(entry->callbacks.slots_90, source->callbacks.slots_90);
    copy_slots(entry->callbacks.slots_d0, source->callbacks.slots_d0);
    copy(entry->configuration.word_78, source->configuration.word_78);
    copy(entry->configuration.word_7c, source->configuration.word_7c);
    copy(entry->configuration.slot_80, source->configuration.slot_80);
    copy(entry->callbacks.output_counters, source->callbacks.output_counters);
}

}  // namespace

extern "C" uint32_t bb_audio_fmod_register_output_description(
    audio::plugin::OutputSystem *system, const audio::plugin::ExtendedDescriptor *descriptor, uint32_t *assigned_id)
{
    using namespace audio::plugin;
    if (descriptor == nullptr)
        return null_descriptor_error;

    auto *entry = static_cast<RegisteredOutput *>(audio::allocate_audio_buffer(
        audio::thread_services.get()->memory_pool, sizeof(RegisteredOutput),
        plugin_factory_source.address(), registration_source_line, 0));
    if (entry == nullptr)
        return registration_allocation_error;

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
