// SPDX-License-Identifier: GPL-2.0-or-later
// Getters of static objects: every member of a returns_address_of_static_<address> family
// (symbols/families.csv) is `lea rax, [address]; ret`, which hands out the address of one object in
// zero-initialized data. What the objects are is not known yet, so the getters return a byte
// pointer. 0x05ac5dfc and 0x0594392b are referred to only by their getters; other code takes the
// addresses of 0x05ac5e6d and 0x05ad30e4 too. 0x05acd1be sits two bytes after the block address
// 0x05acd1bc of game/engine/block_addresses.h. 0x05ac5dfc sits next to the slot bytes of
// game/engine/slot_tables.cpp.
#include <cstdint>

#include "runtime/original.h"

RT_GLOBAL(0x0594392b, static_instance_0594392b, uint8_t);
RT_GLOBAL(0x05ac5dfc, static_instance_05ac5dfc, uint8_t);
RT_GLOBAL(0x05ac5e6d, static_instance_05ac5e6d, uint8_t);
RT_GLOBAL(0x05acd1be, static_instance_05acd1be, uint8_t);
RT_GLOBAL(0x05ad30e4, static_instance_05ad30e4, uint8_t);

extern "C" uint8_t *bb_engine_returns_address_of_static_0x05ac5dfc(void)
{
    return &static_instance_05ac5dfc.get();
}

extern "C" uint8_t *bb_engine_returns_address_of_static_0x05ac5e6d(void)
{
    return &static_instance_05ac5e6d.get();
}

extern "C" uint8_t *bb_engine_returns_address_of_static_0x0594392b(void)
{
    return &static_instance_0594392b.get();
}

extern "C" uint8_t *bb_engine_returns_address_of_static_0x05ad30e4(void)
{
    return &static_instance_05ad30e4.get();
}

extern "C" uint8_t *bb_engine_returns_address_of_static_0x05acd1be(void)
{
    return &static_instance_05acd1be.get();
}
