// SPDX-License-Identifier: GPL-2.0-or-later
// AudioOut consumes the current slice before either ring position advances.
#include "output_ports.h"
#include "output_sample_call.h"

namespace {
RT_ORIGINAL(0x011186c0, wake_mixer_thread, uint32_t(audio::FmodThreadStorage *));
}  // namespace

extern "C" uint32_t bb_audio_fmod_submit_output_buffer(audio::OutputPortContext *owner)
{
    const uintptr_t samples = reinterpret_cast<uintptr_t>(owner->mix_buffer) + owner->playback_offset;
    const int32_t result = audio::sce_audio_out_output(owner->audio_out_port,
                                                       reinterpret_cast<const void *>(samples));
    if (result < 0)
        return static_cast<uint32_t>(result);

    // Submission can change the buffer dimensions and either cursor.
    const uint32_t step = owner->submission_bytes;
    const uint32_t capacity = owner->mix_buffer_bytes;
    owner->playback_offset = (owner->playback_offset + step) % capacity;
    owner->mixer_limit = (owner->mixer_limit + step) % capacity;
    return wake_mixer_thread(&owner->mixer_thread);
}
