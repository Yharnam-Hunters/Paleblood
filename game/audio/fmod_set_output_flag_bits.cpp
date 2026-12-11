// SPDX-License-Identifier: GPL-2.0-or-later
// Four FMOD output descriptors publish this callback. It preserves bits 0 and 1.
#include <cstdint>

extern "C" uint32_t bb_audio_fmod_set_output_flag_bits(void * /*state*/, uintptr_t /*second*/, uint8_t *flags)
{
    constexpr uint8_t output_flag_mask = 0xfc;
    *flags |= output_flag_mask;
    return 0;
}
