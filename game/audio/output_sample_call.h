// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

#include "runtime/original.h"

namespace audio {
RT_ORIGINAL(0x02fbff58, sce_audio_out_output, int32_t(int32_t port, const void *samples));
}  // namespace audio
