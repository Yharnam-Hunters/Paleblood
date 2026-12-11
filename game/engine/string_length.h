// SPDX-License-Identifier: GPL-2.0-or-later
// The original string-length routine returns the zero-extended low 32 bits.
#pragma once

#include "runtime/original.h"

#include <cstdint>

namespace engine {

RT_ORIGINAL(0x011c47f0, string_length, uint64_t(const void *text));

}  // namespace engine
