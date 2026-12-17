// SPDX-License-Identifier: GPL-2.0-or-later
// Fixed bytes in the image whose addresses owner blocks and slot tables store (only the addresses
// are used): game/engine/block_init_and_owned_release_families.cpp, game/engine/owner_block_families.cpp,
// game/engine/slot_tables.cpp.
#pragma once

#include <cstdint>

#include "runtime/original.h"

namespace engine::block_addresses {

RT_GLOBAL(0x05ac5cac, block_address_six, const uint8_t);
RT_GLOBAL(0x05ac74a3, block_address_one, const uint8_t);
RT_GLOBAL(0x05acd45c, block_address_a, const uint8_t);
RT_GLOBAL(0x05acd1bc, block_address_b, const uint8_t);

}  // namespace engine::block_addresses
