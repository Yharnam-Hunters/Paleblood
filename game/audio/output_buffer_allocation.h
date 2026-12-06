// SPDX-License-Identifier: GPL-2.0-or-later
// FMOD playback and capture allocate their buffers from the services memory pool.
#pragma once

#include "runtime/original.h"

namespace audio {
struct MemoryPool;

RT_ORIGINAL(0x011aaea0, allocate_audio_buffer,
            void *(MemoryPool *, uint32_t bytes, const char *source_file, int32_t source_line,
                   uint32_t flags));
}  // namespace audio
