// SPDX-License-Identifier: GPL-2.0-or-later
// Getters of one static instance: every member of returns_address_of_static_0x05ac5dfc
// (symbols/families.csv) is `lea rax, [0x05ac5dfc]; ret`. The one-byte object at 0x05ac5dfc sits
// in zero-initialized data next to the slot bytes of game/engine/slot_tables.cpp, and only
// these getters refer to it (presumably an instance of a class without fields), so they only hand
// out its address.
#include <cstdint>

#include "runtime/original.h"

RT_GLOBAL(0x05ac5dfc, static_instance_05ac5dfc, uint8_t);

extern "C" uint8_t *bb_engine_returns_address_of_static_0x05ac5dfc(void)
{
    return &static_instance_05ac5dfc.get();
}
