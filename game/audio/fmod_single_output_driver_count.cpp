// SPDX-License-Identifier: GPL-2.0-or-later
// These FMOD output callbacks report a single driver through a required output.
#include <cstdint>
#include <cstring>

extern "C" uint32_t bb_audio_fmod_single_output_driver_count(void * /*state*/, uint32_t *output)
{
    const uint32_t count = 1;
    std::memcpy(output, &count, sizeof(count));
    return 0;
}
