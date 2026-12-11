// SPDX-License-Identifier: GPL-2.0-or-later
// Open the FMOD output ports and allocate their floating-point mix buffer.
#include <array>

#include "output_buffer_allocation.h"
#include "output_device_calls.h"
#include "output_ports.h"
#include "thread_services.h"

namespace {
RT_ORIGINAL(0x02fbff28, sce_audio_out_init, int32_t());
RT_ORIGINAL(0x02fbff38, sce_audio_out_open,
            int32_t(int32_t user, int32_t port_type, int32_t index, uint32_t frames,
                    uint32_t rate, uint32_t format));
RT_ORIGINAL(0x02fbff48, sce_audio_out_set_volume,
            int32_t(int32_t port, uint32_t channel_mask, int32_t *volumes));
constexpr uint32_t stereo_channels = 2;
constexpr uint32_t surround_channels = 8;
// The output interface receives this word for both supported channel counts.
constexpr uint32_t initialized_output_word = 5;
constexpr uint32_t all_volume_channels = 0xff;
constexpr uint32_t output_frames = 256;
constexpr uint32_t sample_rate_hz = 48000;
constexpr int32_t system_user = 0xff;
constexpr int32_t main_port = 0;
constexpr uint32_t float_stereo = 4;
constexpr uint32_t float_eight_channels = 5;
constexpr uint32_t already_initialized = 0x8026000e;
constexpr uint32_t unsupported_output = 0x25;
constexpr uint32_t open_error = 0x3c;
constexpr uint32_t allocation_error = 0x2b;
constexpr int32_t full_volume = 32768;
constexpr int32_t allocation_source_line = 0xd1;
}  // namespace

extern "C" uint32_t bb_audio_fmod_initialize_output(
    audio::OutputPortContext *owner, uintptr_t, uintptr_t, const uint32_t *sample_rate,
    uint32_t channels, uint32_t *output_word, uintptr_t, uint32_t frames, uint32_t blocks)
{
    if ((channels != stereo_channels && channels != surround_channels) || frames != output_frames || *sample_rate != sample_rate_hz)
        return unsupported_output;

    *output_word = initialized_output_word;
    const uint32_t status = static_cast<uint32_t>(sce_audio_out_init());
    if (status != 0 && status != already_initialized)
        return open_error;

    const uint32_t format = channels == stereo_channels ? float_stereo : float_eight_channels;
    owner->audio_out_port = sce_audio_out_open(system_user, main_port, 0, output_frames, *sample_rate, format);
    if (owner->audio_out_port < 0)
        return open_error;

    std::array<int32_t, surround_channels> volumes;
    volumes.fill(full_volume);
    if (sce_audio_out_set_volume(owner->audio_out_port, all_volume_channels, volumes.data()) != 0)
        return open_error;

    owner->second_audio_out_port = sce_audio_out_open(system_user, 1, 0, output_frames, *sample_rate, format);
    // After storing the second handle, the original checks the first port again.
    if (owner->audio_out_port < 0)
        return open_error;

    owner->mix_count = output_frames;
    owner->submission_bytes = channels * output_frames * static_cast<uint32_t>(sizeof(float));
    owner->mix_buffer_bytes = owner->submission_bytes * blocks;
    owner->mix_buffer = audio::allocate_audio_buffer(
        audio::thread_services.get()->memory_pool, owner->mix_buffer_bytes,
        audio::output_source_file.address(), allocation_source_line, 0);
    if (owner->mix_buffer == nullptr)
        return allocation_error;
    owner->playback_offset = owner->submission_bytes;
    owner->mixer_limit = 0;
    owner->mixer_cursor = 0;
    return 0;
}
