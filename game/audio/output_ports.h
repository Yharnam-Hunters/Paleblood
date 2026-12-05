// SPDX-License-Identifier: GPL-2.0-or-later
// The FMOD output owner's sceAudioOut ports and mix buffer.
#pragma once

#include <cstddef>
#include <cstdint>

#include "output_threads.h"

namespace audio {

// The object that OutputThreadContext::service_context (output_threads.h) points to; its
// type is unknown, and only the flag byte at +0x32 is read here.
struct OutputServiceContext {
    std::byte unknown_0x0000[0x32];
    uint8_t flags_32;
};
static_assert(offsetof(OutputServiceContext, flags_32) == 0x32);

// Told when the second port's output connection changes; its type is unknown.
struct OutputPortListener;

// A prefix view of the same owner as OutputThreadContext (output_threads.h), kept
// separate so the verified functions that include that header keep their results;
// merge the two when those are recorded again.
struct OutputPortContext {
    std::byte unknown_0x0000[0x60];
    const OutputServiceContext *service_context;
    std::byte unknown_0x0068[8];
    OutputPortListener *listener;
    std::byte unknown_0x0078[0x1d0];
    uint8_t counters_registered;
    std::byte unknown_0x0249[0x463];
    int32_t audio_out_port;  // sceAudioOut port handle; zero when closed
    uint32_t playback_offset;  // byte offset submitted to sceAudioOutOutput
    uint32_t mixer_limit;     // the mixer produces samples until its cursor meets this position
    std::byte unknown_0x06b8[8];
    uint32_t submission_bytes;
    uint32_t mix_buffer_bytes;
    void *mix_buffer;  // released with the ports
    FmodThreadStorage audio_out_thread;
    FmodThreadStorage mixer_thread;
    // A second sceAudioOut port, closed together with the first; its purpose is unknown.
    int32_t second_audio_out_port;
    // Whether the second port last reported no output connected (any byte other than 0 or 1
    // counts as changed).
    uint8_t second_port_disconnected;
};
static_assert(offsetof(OutputPortContext, service_context) == 0x60);
static_assert(offsetof(OutputPortContext, listener) == 0x70);
static_assert(offsetof(OutputPortContext, counters_registered) == 0x248);
static_assert(offsetof(OutputPortContext, audio_out_port) == 0x6ac);
static_assert(offsetof(OutputPortContext, playback_offset) == 0x6b0);
static_assert(offsetof(OutputPortContext, mixer_limit) == 0x6b4);
static_assert(offsetof(OutputPortContext, submission_bytes) == 0x6c0);
static_assert(offsetof(OutputPortContext, mix_buffer_bytes) == 0x6c4);
static_assert(offsetof(OutputPortContext, mix_buffer) == 0x6c8);
static_assert(offsetof(OutputPortContext, audio_out_thread) == 0x6d0);
static_assert(offsetof(OutputPortContext, mixer_thread) == 0x828);
static_assert(offsetof(OutputPortContext, second_audio_out_port) == 0x980);
static_assert(offsetof(OutputPortContext, second_port_disconnected) == 0x984);

}  // namespace audio
