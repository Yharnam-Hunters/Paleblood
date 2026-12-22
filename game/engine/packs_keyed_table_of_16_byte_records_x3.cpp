// SPDX-License-Identifier: GPL-2.0-or-later
// The family packs_keyed_table_of_16_byte_records_x3 (symbols/families.csv): a keyed table packer
// (keyed_table_pool.h) whose values are 16-byte records, three per key, copied to slot
// 11 + 9 * the selector's low byte, one copy per table class.
#include "keyed_table_pool.h"

using namespace engine::keyed_tables;

constexpr uint32_t value_bytes_per_key = 3 * sizeof(QuadRecord);

// The first argument is not used.
extern "C" bool bb_engine_packs_keyed_table_of_16_byte_records_x3(void *, Pool *pool, const KeyedTable<QuadRecord> *table, uint64_t selector)
{
    return pack_keyed_table(pool, table, key_slot_for(selector), record_slot_for(selector), value_bytes_per_key);
}
