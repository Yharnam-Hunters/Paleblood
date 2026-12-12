// SPDX-License-Identifier: GPL-2.0-or-later
// Menu: the localize request byte, for the code that clears it (localize_request.cpp) and the
// reload step that acts on it (localize_create_steps.cpp). The text input steps that wait for it
// still declare their own copy (listed in game/duplicate_declarations_allowlist.txt).
#pragma once

#include <cstdint>

#include "runtime/original.h"

namespace menu::localize {

// Nonzero while a request is pending (a byte, not a bool): the text input steps wait while it is
// nonzero, the reload step at 0x01d53140 acts only when it is exactly 1.
RT_GLOBAL(0x05973810, request_pending, uint8_t);

}  // namespace menu::localize
