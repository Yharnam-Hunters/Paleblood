// SPDX-License-Identifier: GPL-2.0-or-later
// Nineteen families (fills_*_slot(s)_* in symbols/families.csv), each the copies of one function
// that fills a 15-entry table at its second argument: the first entries point at fixed bytes in
// the image (the same for every copy of one family), the rest are null, the first argument goes
// to +0x78, and the function returns 0. Which tables these are is not traced here.
#include <cstddef>
#include <cstdint>
#include <initializer_list>

#include "block_addresses.h"
#include "runtime/original.h"

namespace {

using engine::block_addresses::block_address_a;
using engine::block_addresses::block_address_b;
using engine::block_addresses::block_address_one;
using engine::block_addresses::block_address_six;

constexpr std::size_t table_entries = 15;

struct SlotTable {
    const void *entries[table_entries];
    void *owner;
};
static_assert(offsetof(SlotTable, owner) == 0x78);

// The fixed bytes the entries point at.
RT_GLOBAL(0x05ac5dfd, slot_bytes_05ac5dfd, const uint8_t);
RT_GLOBAL(0x05ac5e6b, slot_bytes_05ac5e6b, const uint8_t);
RT_GLOBAL(0x05ac5f5b, slot_bytes_05ac5f5b, const uint8_t);
RT_GLOBAL(0x05ac74a4, slot_bytes_05ac74a4, const uint8_t);
RT_GLOBAL(0x05ac74a5, slot_bytes_05ac74a5, const uint8_t);
RT_GLOBAL(0x05ac74a7, slot_bytes_05ac74a7, const uint8_t);
RT_GLOBAL(0x05ac74a9, slot_bytes_05ac74a9, const uint8_t);
RT_GLOBAL(0x05acd14c, slot_bytes_05acd14c, const uint8_t);
RT_GLOBAL(0x05acd29b, slot_bytes_05acd29b, const uint8_t);
RT_GLOBAL(0x05acee04, slot_bytes_05acee04, const uint8_t);

uint64_t fill_slots(void *owner, SlotTable *table, std::initializer_list<const uint8_t *> pointers)
{
    std::size_t entry = 0;
    for (const uint8_t *pointer : pointers)
        table->entries[entry++] = pointer;
    for (; entry < table_entries; ++entry)
        table->entries[entry] = nullptr;
    table->owner = owner;
    return 0;
}

}  // namespace

extern "C" uint64_t bb_engine_fills_3_slots_with_05ac5cac(void *owner, void *table)
{
    return fill_slots(owner, static_cast<SlotTable *>(table), {&block_address_six.get(), &block_address_six.get(), &block_address_six.get()});
}

extern "C" uint64_t bb_engine_fills_1_slot_with_05ac5e6b(void *owner, void *table)
{
    return fill_slots(owner, static_cast<SlotTable *>(table), {&slot_bytes_05ac5e6b.get()});
}

extern "C" uint64_t bb_engine_fills_1_slot_with_05ac5cac(void *owner, void *table)
{
    return fill_slots(owner, static_cast<SlotTable *>(table), {&block_address_six.get()});
}

extern "C" uint64_t bb_engine_fills_4_slots_with_05ac5cac(void *owner, void *table)
{
    return fill_slots(owner, static_cast<SlotTable *>(table), {&block_address_six.get(), &block_address_six.get(), &block_address_six.get(), &block_address_six.get()});
}

extern "C" uint64_t bb_engine_fills_5_slots_with_05ac5cac(void *owner, void *table)
{
    return fill_slots(owner, static_cast<SlotTable *>(table), {&block_address_six.get(), &block_address_six.get(), &block_address_six.get(), &block_address_six.get(), &block_address_six.get()});
}

extern "C" uint64_t bb_engine_fills_1_slot_with_05acd45c(void *owner, void *table)
{
    return fill_slots(owner, static_cast<SlotTable *>(table), {&block_address_a.get()});
}

extern "C" uint64_t bb_engine_fills_1_slot_with_05acd1bc(void *owner, void *table)
{
    return fill_slots(owner, static_cast<SlotTable *>(table), {&block_address_b.get()});
}

extern "C" uint64_t bb_engine_fills_2_slots_with_05acd45c(void *owner, void *table)
{
    return fill_slots(owner, static_cast<SlotTable *>(table), {&block_address_a.get(), &block_address_a.get()});
}

extern "C" uint64_t bb_engine_fills_2_slots_with_05ac5cac(void *owner, void *table)
{
    return fill_slots(owner, static_cast<SlotTable *>(table), {&block_address_six.get(), &block_address_six.get()});
}

extern "C" uint64_t bb_engine_fills_1_slot_with_05acee04(void *owner, void *table)
{
    return fill_slots(owner, static_cast<SlotTable *>(table), {&slot_bytes_05acee04.get()});
}

extern "C" uint64_t bb_engine_fills_1_slot_with_05ac5dfd(void *owner, void *table)
{
    return fill_slots(owner, static_cast<SlotTable *>(table), {&slot_bytes_05ac5dfd.get()});
}

extern "C" uint64_t bb_engine_fills_1_slot_with_05ac5f5b(void *owner, void *table)
{
    return fill_slots(owner, static_cast<SlotTable *>(table), {&slot_bytes_05ac5f5b.get()});
}

extern "C" uint64_t bb_engine_fills_2_slots_05ac74a5_05ac74a3(void *owner, void *table)
{
    return fill_slots(owner, static_cast<SlotTable *>(table), {&slot_bytes_05ac74a5.get(), &block_address_one.get()});
}

extern "C" uint64_t bb_engine_fills_2_slots_05ac74a7_05ac5cac(void *owner, void *table)
{
    return fill_slots(owner, static_cast<SlotTable *>(table), {&slot_bytes_05ac74a7.get(), &block_address_six.get()});
}

extern "C" uint64_t bb_engine_fills_2_slots_05ac74a4_05ac74a3(void *owner, void *table)
{
    return fill_slots(owner, static_cast<SlotTable *>(table), {&slot_bytes_05ac74a4.get(), &block_address_one.get()});
}

extern "C" uint64_t bb_engine_fills_2_slots_05ac74a9_05ac5cac(void *owner, void *table)
{
    return fill_slots(owner, static_cast<SlotTable *>(table), {&slot_bytes_05ac74a9.get(), &block_address_six.get()});
}

extern "C" uint64_t bb_engine_fills_2_slots_05acd45c_05ac5e6b(void *owner, void *table)
{
    return fill_slots(owner, static_cast<SlotTable *>(table), {&block_address_a.get(), &slot_bytes_05ac5e6b.get()});
}

extern "C" uint64_t bb_engine_fills_1_slot_with_05acd14c(void *owner, void *table)
{
    return fill_slots(owner, static_cast<SlotTable *>(table), {&slot_bytes_05acd14c.get()});
}

extern "C" uint64_t bb_engine_fills_2_slots_with_05acd29b(void *owner, void *table)
{
    return fill_slots(owner, static_cast<SlotTable *>(table), {&slot_bytes_05acd29b.get(), &slot_bytes_05acd29b.get()});
}
