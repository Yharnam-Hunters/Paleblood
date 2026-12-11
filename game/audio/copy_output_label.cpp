// SPDX-License-Identifier: GPL-2.0-or-later
// Copy the fixed output label and terminate the requested extent after the copy.
#include "string_copy_counted.h"
#include "runtime/original.h"

#include <cstddef>
#include <cstdint>

namespace {
constexpr std::size_t output_label_bytes = 22;
using OutputLabel = const char[output_label_bytes];

RT_GLOBAL(0x04c7d175, orbis_output_label, OutputLabel);

void copy_output_label(char *destination, int32_t count)
{
    if (destination != nullptr && count > 0) {
        const int32_t last = count - 1;
        audio::fmod_string_copy_counted(destination, orbis_output_label.get(),
                                        static_cast<uint32_t>(last));
        // The counted helper may stop early. Publish the far terminator afterward.
        destination[last] = '\0';
    }
}
}  // namespace

// Both entries ignore their two leading argument positions.
extern "C" uint64_t bb_audio_fmod_copy_output_label(uintptr_t, uintptr_t,
                                                    char *destination, int32_t count)
{
    copy_output_label(destination, count);
    return 0;
}

extern "C" uint64_t bb_audio_fmod_copy_output_label_0111b590(uintptr_t, uintptr_t,
                                                             char *destination, int32_t count)
{
    copy_output_label(destination, count);
    return 0;
}
