// SPDX-License-Identifier: GPL-2.0-or-later
// FMOD plug-in metadata may come from an unaligned descriptor overlapping its registration.
#pragma once

#include "output_buffer_allocation.h"
#include "thread_services.h"

#include <array>
#include <cstddef>
#include <cstdint>

namespace audio::plugin {

using DescriptorWord = std::array<std::byte, sizeof(uint32_t)>;
using DescriptorSlot = std::array<std::byte, sizeof(uint64_t)>;
constexpr std::size_t callback_pair_bytes = 2 * sizeof(DescriptorSlot);
using CallbackPair = std::array<std::byte, callback_pair_bytes>;
constexpr std::size_t remaining_driver_slots = 3;
constexpr std::size_t trailing_prefix_slots = 4;
constexpr std::size_t leading_extended_slots = 6;
constexpr std::size_t trailing_extended_slots = 12;

struct OutputPrefix {
    DescriptorSlot name;
    DescriptorWord word_08;
    DescriptorWord word_0c;
    DescriptorSlot driver_count;
    DescriptorSlot slots_18[remaining_driver_slots];
    CallbackPair close_and_update;
    DescriptorSlot slots_40[trailing_prefix_slots];
};
static_assert(offsetof(OutputPrefix, close_and_update) == 0x30);
static_assert(sizeof(OutputPrefix) == 0x60);

struct Configuration {
    DescriptorWord word_78;
    DescriptorWord word_7c;
    DescriptorSlot slot_80;
};

struct ExtendedCallbacks {
    DescriptorSlot slots_90[leading_extended_slots];  // Includes label, defaults and initialization.
    CallbackPair start_and_stop_threads;
    DescriptorSlot slots_d0[trailing_extended_slots];  // Includes the recording callbacks.
    DescriptorSlot output_counters;
};
static_assert(offsetof(ExtendedCallbacks, start_and_stop_threads) == 0x30);
static_assert(offsetof(ExtendedCallbacks, output_counters) == 0xa0);

struct ExtendedDescriptor {
    OutputPrefix prefix;
    std::byte unknown_60[0x18];
    Configuration configuration;
    std::byte unknown_88[8];
    ExtendedCallbacks callbacks;
};
static_assert(alignof(ExtendedDescriptor) == 1);
static_assert(offsetof(ExtendedDescriptor, configuration) == 0x78);
static_assert(offsetof(ExtendedDescriptor, callbacks) == 0x90);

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
    OutputPrefix prefix;
    OutputLink link;
    uint64_t list_word;
    Configuration configuration;
    uint32_t id;
    std::byte unknown_8c[4];
    ExtendedCallbacks callbacks;
};
static_assert(offsetof(RegisteredOutput, link) == 0x60);
static_assert(offsetof(RegisteredOutput, list_word) == 0x70);
static_assert(offsetof(RegisteredOutput, configuration) == 0x78);
static_assert(offsetof(RegisteredOutput, id) == 0x88);
static_assert(offsetof(RegisteredOutput, callbacks) == 0x90);
static_assert(sizeof(RegisteredOutput) == 0x138);
static_assert(sizeof(ExtendedDescriptor) == sizeof(RegisteredOutput));

RT_GLOBAL(0x04c8803e, plugin_factory_source, const char);
constexpr uint32_t null_descriptor_error = 0x25;
constexpr uint32_t registration_allocation_error = 0x2b;

}  // namespace audio::plugin
