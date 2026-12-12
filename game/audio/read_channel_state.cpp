// SPDX-License-Identifier: GPL-2.0-or-later
// Query the FMOD channel state byte, consulting the active backend when its flags request it.
#include <cstddef>
#include <cstdint>

namespace {

constexpr uint32_t invalid_output = 0x25;
constexpr uint32_t inactive_channel = 0x24;
constexpr uint32_t channel_state_bit = 1u;
constexpr uint32_t query_backend_bit = 1u << 9;

struct PlaybackBackend;

struct PlaybackBackendVtable {
    std::byte unknown_0000[0x80];
    uint32_t (*read_state)(PlaybackBackend *, uint8_t *);
};
static_assert(offsetof(PlaybackBackendVtable, read_state) == 0x80);

struct PlaybackBackend {
    const PlaybackBackendVtable *vtable;
};

struct ChannelPlaybackState {
    std::byte unknown_0000[0x90];
    PlaybackBackend *backend;
    std::byte unknown_0098[0x7c];
    uint32_t flags;
};
static_assert(offsetof(ChannelPlaybackState, backend) == 0x90);
static_assert(offsetof(ChannelPlaybackState, flags) == 0x114);

}  // namespace

extern "C" uint32_t bb_audio_fmod_read_channel_state(const ChannelPlaybackState *channel, uint8_t *out)
{
    if (out == nullptr)
        return invalid_output;
    PlaybackBackend *backend = channel->backend;
    if (backend == nullptr)
        return inactive_channel;

    const uint32_t flags = channel->flags;
    *out = static_cast<uint8_t>(flags & channel_state_bit);
    // An overlapping output can change the dispatch table or slot before this call.
    if ((flags & (channel_state_bit | query_backend_bit)) == query_backend_bit)
        return backend->vtable->read_state(backend, out);
    return 0;
}
