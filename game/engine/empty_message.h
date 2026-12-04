// SPDX-License-Identifier: GPL-2.0-or-later
// Engine: the empty message that fatal reports carrying only their file and line pass
// (engine::fatal_error in engine.h). New users include this header; the two older copies
// (game/engine/instance_update.cpp, game/character/gaitem_handle.cpp) are still listed in
// game/duplicate_declarations_allowlist.txt.
#pragma once

#include "runtime/original.h"

namespace engine {

RT_GLOBAL(0x04b388a8, empty_message, const char);

}  // namespace engine
