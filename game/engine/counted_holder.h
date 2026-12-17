// SPDX-License-Identifier: GPL-2.0-or-later
// The counted holder classes (game/engine/static_vtable_setters.cpp, release_and_free_thunks.cpp): a
// holder releases the counted object it keeps at +0x8, the derived holder also the one at +0x10.
#pragma once

#include <cstdint>

#include "runtime/original.h"

namespace engine::counted_holder {

RT_GLOBAL(0x05541b90, counted_holder_vtable, const uint8_t);
RT_GLOBAL(0x05541c80, derived_counted_holder_vtable, const uint8_t);

}  // namespace engine::counted_holder
