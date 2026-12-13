// SPDX-License-Identifier: GPL-2.0-or-later
// Find the FMOD channel pool entry identified by the system, slot and generation in a handle.
#include <cstddef>
#include <cstdint>
#include <cstring>

#include "runtime/original.h"

namespace audio {

struct PlaybackChannel {
    std::byte unknown_0000[0x110];
    uint32_t handle;
    std::byte unknown_0114[0x18c];
};
static_assert(offsetof(PlaybackChannel, handle) == 0x110);
static_assert(sizeof(PlaybackChannel) == 0x2a0);

struct ChannelSystem {
    std::byte unknown_0000[0x248];
    int32_t capacity;
    std::byte unknown_024c[4];
    PlaybackChannel *pool;
};
static_assert(offsetof(ChannelSystem, capacity) == 0x248);
static_assert(offsetof(ChannelSystem, pool) == 0x250);

RT_ORIGINAL(0x01108ce0, find_channel_system, uint32_t(uint32_t, ChannelSystem **));

}  // namespace audio

extern "C" uint32_t bb_audio_fmod_resolve_channel_handle(uintptr_t handle, audio::PlaybackChannel **out)
{
    constexpr uint32_t invalid_handle = 0x24;
    constexpr uint32_t missing_output = 0x25;
    constexpr uint32_t missing_pool = 0x4f;
    constexpr uint32_t stale_channel = 0xb;
    constexpr unsigned system_shift = 28;
    constexpr unsigned slot_shift = 16;
    constexpr uint32_t slot_mask = 0xfff;
    constexpr uint16_t wildcard_generation = 0xffff;

    if (out == nullptr)
        return missing_output;

    // Output storage can overlap the system or channel record. Clear all eight bytes before lookup.
    audio::PlaybackChannel *channel = nullptr;
    std::memcpy(out, &channel, sizeof(channel));
    const auto tag = static_cast<uint32_t>(handle);
    const auto generation = static_cast<uint16_t>(tag);
    if (generation == 0)
        return invalid_handle;

    audio::ChannelSystem *system;
    if (audio::find_channel_system(tag >> system_shift, &system) != 0)
        return invalid_handle;
    audio::PlaybackChannel *pool = system->pool;
    if (pool == nullptr)
        return missing_pool;
    const auto slot = static_cast<int32_t>((tag >> slot_shift) & slot_mask);
    if (slot >= system->capacity)
        return invalid_handle;

    channel = &pool[slot];
    if (generation != wildcard_generation && channel->handle != tag) {
        const auto stored = static_cast<uint16_t>(channel->handle);
        // Subtract in 32 bits. A wrap of the stored 16-bit generation is not a one-step advance.
        const uint32_t distance = static_cast<uint32_t>(stored) - generation;
        return distance <= 1 ? invalid_handle : stale_channel;
    }
    std::memcpy(out, &channel, sizeof(channel));
    return 0;
}
