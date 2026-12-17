// SPDX-License-Identifier: GPL-2.0-or-later
// The 16-byte keys the engine's interface queries and keyed stores compare with: two interface ids
// an object answers for, and the key whose stored data the keyed store also keeps at +0x18
// (game/engine/keyed_store_and_layout_block.cpp, game/engine/small_relative_families.cpp).
#pragma once

#include <cstdint>

#include "runtime/original.h"

namespace engine::interface_keys {

constexpr uint64_t key_size = 0x10;

RT_GLOBAL(0x04b2f0f0, first_interface_key, const uint8_t);
RT_GLOBAL(0x04b2f320, handed_out_interface_id, const uint8_t);
RT_GLOBAL(0x04b2ed90, default_entry_key, const uint8_t);

}  // namespace engine::interface_keys
