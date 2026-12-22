// SPDX-License-Identifier: GPL-2.0-or-later
// The family packs_keyed_table_of_word_records_x3 (symbols/families.csv): a keyed table packer
// (keyed_table_pool.h) whose values are one-word records, three per key, copied to the keys' slot, one copy per table class.
#include "keyed_table_pool.h"

using namespace engine::keyed_tables;

constexpr uint32_t value_bytes_per_key = 3 * sizeof(WordRecord);

// The first argument is not used.
extern "C" bool bb_engine_packs_keyed_table_of_word_records_x3(void *, Pool *pool, const KeyedTable<WordRecord> *table, uint64_t selector)
{
    return pack_keyed_table(pool, table, key_slot_for(selector), key_slot_for(selector), value_bytes_per_key);
}
