// SPDX-License-Identifier: GPL-2.0-or-later
// The C library functions the game calls through its imports, declared once for new code.
// Older files still declare some of these themselves (game/duplicate_declarations_allowlist.txt).
#pragma once

#include <cstdint>

#include "runtime/original.h"

namespace engine {

RT_ORIGINAL(0x02fbe688, c_memset, void *(void *destination, int32_t value, uint64_t bytes));

}  // namespace engine
