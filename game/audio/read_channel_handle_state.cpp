// SPDX-License-Identifier: GPL-2.0-or-later
// Query a resolved FMOD channel, clearing the caller's state byte if its handle is invalid.
#include <cstdint>

#include "runtime/original.h"

namespace audio {

struct PlaybackChannel;
RT_ORIGINAL(0x01134fa0, resolve_channel_handle, uint32_t(uintptr_t, PlaybackChannel **));
RT_ORIGINAL(0x01137800, read_channel_state, uint32_t(PlaybackChannel *, uint8_t *));

}  // namespace audio

extern "C" uint32_t bb_audio_fmod_read_channel_handle_state(uintptr_t handle, uint8_t *out)
{
    audio::PlaybackChannel *channel;
    const uint32_t status = audio::resolve_channel_handle(handle, &channel);
    if (status != 0) {
        if (out != nullptr)
            *out = 0;
        return status;
    }
    return audio::read_channel_state(channel, out);
}
