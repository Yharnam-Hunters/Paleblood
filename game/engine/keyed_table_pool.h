// SPDX-License-Identifier: GPL-2.0-or-later
// Engine: keyed table packers. They copy a keyed table's keys and values (keyed_table_writer.h has
// the table) to the end of slots of a pool and record each copy in the pool's map, keyed by the
// block copied, so the pointers can be moved to the copies later. The keys go to slot 5, or 16 when
// the low byte of the last argument is set; the values to that same slot when they are words and to
// slot 11 + 9 * that byte when they are 16-byte records. One family per value layout
// (packs_keyed_table_of_*.cpp). appends_blocks_to_pool_slot_5_or_16 (variant_string_pool_families.cpp)
// is the copy for tables of words.
//
// The order of the reads is the game's: the key count is read before the keys pointer is checked
// and again after the keys are recorded (the map entry may change it), the values pointer only
// then, and a slot's used size again after the copy.
#pragma once

#include <cstddef>
#include <cstdint>

#include "keyed_table_writer.h"
#include "runtime/original.h"

namespace engine::keyed_tables {

struct PoolMap;

constexpr int pool_slot_count = 22;

struct Pool {
    PoolMap *map;
    uint8_t *bases[pool_slot_count];
    uint32_t used[pool_slot_count];  // bytes in use in each slot
};
static_assert(offsetof(Pool, bases) == 0x8 && offsetof(Pool, used) == 0xb8);

constexpr uint32_t key_bytes = 4;
constexpr uint32_t key_slot = 5;
constexpr uint32_t second_key_slot = 16;
constexpr uint32_t record_slot = 11;
constexpr uint32_t record_slot_step = 9;  // times the selector's low byte

RT_ORIGINAL(0x02a1a1b0, pool_memcpy, void(void *destination, const void *source, int64_t count));
// The map's entry for a key (made when missing): where the key's copy is recorded.
RT_ORIGINAL(0x02edc8e0, pool_map_entry, uint8_t **(PoolMap *map, const void *const *key));

inline uint32_t key_slot_for(uint64_t selector)
{
    return static_cast<uint8_t>(selector) != 0 ? second_key_slot : key_slot;
}

inline uint32_t record_slot_for(uint64_t selector)
{
    return record_slot + record_slot_step * static_cast<uint8_t>(selector);
}

// Copies BYTES of BLOCK to the end of the slot's data, moves the used size on (read again after the
// copy) and records the copy in the map under the block's address.
inline void append_block(Pool *pool, uint32_t slot, const void *block, uint32_t bytes)
{
    uint8_t *const destination = pool->bases[slot] + pool->used[slot];
    pool_memcpy(destination, block, bytes);
    pool->used[slot] += bytes;
    const void *key = block;
    *pool_map_entry(pool->map, &key) = destination;
}

// Always true. VALUE_BYTES_PER_KEY: the values' bytes for one key; VALUE_SLOT: where they go. The byte
// counts wrap at 32 bits.
template <class Value>
bool pack_keyed_table(Pool *pool, const KeyedTable<Value> *table, uint32_t keys_slot, uint32_t value_slot,
                      uint32_t value_bytes_per_key)
{
    const void *const keys = table->keys;
    uint32_t count = static_cast<uint32_t>(table->key_count);
    if (keys) {
        append_block(pool, keys_slot, keys, count * key_bytes);
        count = static_cast<uint32_t>(table->key_count);
    }
    const void *const values = table->values;
    if (values)
        append_block(pool, value_slot, values, count * value_bytes_per_key);
    return true;
}

}  // namespace engine::keyed_tables
