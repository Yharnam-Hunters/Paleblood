// SPDX-License-Identifier: GPL-2.0-or-later
// Orbis output plug-in descriptor published to the FMOD registration routine.
#pragma once

#include <cstddef>
#include <cstdint>

#include "runtime/original.h"
#include "verified_family_entries.h"

namespace audio::orbis {

struct CallbackEntry;  // The publisher stores code addresses without calling them.
using Entry = const CallbackEntry *;

struct ListHead {
    ListHead *next;
    ListHead *previous;
    uint64_t word_70;
};

struct OutputDescriptor {
    const char *name;
    uint32_t word_08;
    uint32_t word_0c;
    Entry driver_count;
    uint8_t unknown_18[0x18];
    Entry close;
    Entry update_port_state;
    uint8_t unknown_40[0x20];
    ListHead list;
    uint32_t word_78;
    uint32_t word_7c;
    uint8_t unknown_80[0x18];
    Entry copy_label;
    uint8_t unknown_a0[8];
    Entry defaults;
    uint8_t unknown_b0[8];
    Entry initialize;
    Entry start_threads;
    Entry stop_threads;
    uint8_t unknown_d0[0x10];
    Entry record_driver_count;
    Entry record_driver_info;
    uint8_t unknown_f0[0x10];
    Entry record_open;
    Entry record_close;
    Entry record_position;
    Entry record_lock;
    Entry return_success;
    uint8_t unknown_128[8];
    Entry output_counters;
};

static_assert(offsetof(OutputDescriptor, driver_count) == 0x10);
static_assert(offsetof(OutputDescriptor, close) == 0x30);
static_assert(offsetof(OutputDescriptor, list) == 0x60);
static_assert(offsetof(OutputDescriptor, word_78) == 0x78);
static_assert(offsetof(OutputDescriptor, copy_label) == 0x98);
static_assert(offsetof(OutputDescriptor, initialize) == 0xb8);
static_assert(offsetof(OutputDescriptor, record_driver_count) == 0xe0);
static_assert(offsetof(OutputDescriptor, record_open) == 0x100);
static_assert(offsetof(OutputDescriptor, output_counters) == 0x130);
static_assert(sizeof(OutputDescriptor) == 0x138);

RT_GLOBAL(0x0586d478, output_description, OutputDescriptor);
RT_GLOBAL(0x0586d5b0, description_guard, uint64_t);
RT_GLOBAL(0x04c7d15a, output_name, const char);
RT_GLOBAL(0x0111b060, driver_count, const CallbackEntry);
RT_GLOBAL(0x0111b070, copy_label, const CallbackEntry);
RT_GLOBAL(0x0111b0b0, output_defaults, const CallbackEntry);
RT_GLOBAL(0x0111b0e0, initialize_output, const CallbackEntry);
RT_GLOBAL(0x0111b120, close_output, const CallbackEntry);
RT_GLOBAL(0x0111b140, start_output_threads, const CallbackEntry);
RT_GLOBAL(0x0111b1f0, stop_output_threads, const CallbackEntry);
RT_GLOBAL(0x0111b230, update_port_state, const CallbackEntry);
RT_GLOBAL(0x0111b250, contribute_output_counters, const CallbackEntry);
RT_GLOBAL(0x0111b320, record_driver_count, const CallbackEntry);
RT_GLOBAL(0x0111b3a0, record_driver_info, const CallbackEntry);
RT_GLOBAL(0x0111b3b0, record_open, const CallbackEntry);
RT_GLOBAL(0x0111b3d0, record_close, const CallbackEntry);
RT_GLOBAL(0x0111b3f0, record_position, const CallbackEntry);
RT_GLOBAL(0x0111b4e0, record_lock, const CallbackEntry);
RT_GLOBAL(game::family_entry::leaf_returns_zero_0111b570, return_success, const CallbackEntry);

}  // namespace audio::orbis
