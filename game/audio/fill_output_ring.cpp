// SPDX-License-Identifier: GPL-2.0-or-later
// Fill successive slices of the FMOD mix buffer until the producer reaches its limit.
#include "output_ports.h"
#include "runtime/original.h"

namespace {
RT_ORIGINAL(0x01118770, begin_timing, uint32_t(audio::FmodTimingStorage *));
RT_ORIGINAL(0x01118790, finish_timing, uint32_t(audio::FmodTimingStorage *, int32_t));
RT_ORIGINAL(0x01119890, prepare_at9_batch, uint32_t(audio::OutputServiceContext *));
RT_ORIGINAL(0x011b0950, mix_output, uint32_t(audio::OutputPortContext *, void *, uint32_t));
RT_ORIGINAL(0x01119b00, submit_ajm_batch, uint32_t());

// finish_timing converts this percentage to the weight of the previous timing sample.
constexpr int32_t previous_sample_weight_percent = 95;
}  // namespace

extern "C" uint32_t bb_audio_fmod_fill_output_ring(audio::OutputPortContext *owner)
{
    begin_timing(&owner->service_context->mixer_timing);
    while (owner->mixer_cursor != owner->mixer_limit) {
        uint32_t result = prepare_at9_batch(owner->service_context);
        if (result != 0)
            return result;

        const uintptr_t samples = reinterpret_cast<uintptr_t>(owner->mix_buffer) + owner->mixer_cursor;
        result = mix_output(owner, reinterpret_cast<void *>(samples), owner->mix_count);
        if (result != 0)
            return result;
        result = submit_ajm_batch();
        if (result != 0)
            return result;

        // All three calls can change the ring. Addition wraps before the unsigned remainder.
        owner->mixer_cursor = (owner->mixer_cursor + owner->submission_bytes) % owner->mix_buffer_bytes;
    }
    finish_timing(&owner->service_context->mixer_timing, previous_sample_weight_percent);
    return 0;
}
