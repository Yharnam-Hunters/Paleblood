// SPDX-License-Identifier: GPL-2.0-or-later
// Propagate the second output port's state through the listener's child groups and channels.
#include "output_ports.h"
#include "runtime/original.h"

namespace audio {

struct OutputListenerLink {
    OutputListenerLink *next;
};

struct OutputListenerChannel {
    std::byte unknown_0000[0x114];
    uint32_t flags;
};
static_assert(offsetof(OutputListenerChannel, flags) == 0x114);

struct OutputChannelLink {
    OutputChannelLink *next;
    std::byte unknown_0008[8];
    OutputListenerChannel *channel;
};
static_assert(offsetof(OutputChannelLink, channel) == 0x10);

struct OutputPortListener {
    std::byte unknown_0000[8];
    OutputListenerLink siblings;
    std::byte unknown_0010[0x40];
    OutputPortListener *child_list;
    OutputChannelLink channels;
    std::byte unknown_0070[0x30];
    uint8_t disconnected;
};
static_assert(offsetof(OutputPortListener, siblings) == 0x08);
static_assert(offsetof(OutputPortListener, child_list) == 0x50);
static_assert(offsetof(OutputPortListener, channels) == 0x58);
static_assert(offsetof(OutputPortListener, disconnected) == 0xa0);

}  // namespace audio

namespace {

constexpr uint32_t channel_update_mask = 1u << 1;

RT_ORIGINAL(0x01138e00, update_channel, uint32_t(audio::OutputListenerChannel *, uint8_t));

audio::OutputPortListener *listener_from_link(audio::OutputListenerLink *link)
{
    if (link == nullptr)
        return nullptr;
    return reinterpret_cast<audio::OutputPortListener *>(
        reinterpret_cast<uintptr_t>(link) - offsetof(audio::OutputPortListener, siblings));
}

}  // namespace

extern "C" uint32_t bb_audio_fmod_update_output_listener(
    audio::OutputPortListener *listener, uint8_t disconnected, uint32_t store_state)
{
    // The game tests only the low byte, even when the caller leaves higher bits set.
    if (static_cast<uint8_t>(store_state))
        listener->disconnected = disconnected;

    if (listener->child_list) {
        auto *child = listener_from_link(listener->child_list->siblings.next);
        while (child != listener->child_list) {
            bb_audio_fmod_update_output_listener(child, disconnected, 0);
            child = listener_from_link(child->siblings.next);
        }
    }
    for (auto *link = listener->channels.next; link != &listener->channels; link = link->next) {
        auto *channel = link->channel;
        update_channel(channel, (channel->flags & channel_update_mask) != 0);
    }
    return 0;
}
