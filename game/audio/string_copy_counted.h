// SPDX-License-Identifier: GPL-2.0-or-later
// FMOD callers use the counted copy for fixed-capacity strings.
#pragma once

#include "runtime/original.h"

#include <cstdint>

namespace audio {

RT_ORIGINAL(0x011c4840, fmod_string_copy_counted,
            char *(char *destination, const char *source, uint32_t count));

}  // namespace audio
