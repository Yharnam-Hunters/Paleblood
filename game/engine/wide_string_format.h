// SPDX-License-Identifier: GPL-2.0-or-later
// The engine's printf-style wide string format (0x016e6cf0 and 0x02a295d0 are other units' copies).
#pragma once

#include "runtime/original.h"
#include "wide_string.h"

namespace engine {

RT_ORIGINAL(0x02b62d00, wide_string_format, void(WideString *out, const char16_t *format, ...));

}  // namespace engine
