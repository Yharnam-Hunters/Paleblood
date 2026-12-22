// SPDX-License-Identifier: GPL-2.0-or-later
// The family finds_id_pair_in_nested_hash_maps (symbols/families.csv, docs/FAMILIES.md): copies of
// one lookup of a pair of 32-bit ids in a hash map (at +0x8 of the first argument) whose values
// point at hash maps: true when the first id's map holds the second id. Both maps are the engine's
// chained hash table (chained_hash_table.h). A bucket's run is walked until an id not below the
// one looked for.
#include <cstddef>
#include <cstdint>

#include "chained_hash_table.h"

namespace {

using engine::chained_hash::Bucket;
using HashNode = engine::chained_hash::Node;
using HashTable = engine::chained_hash::Table;

// The outer map's place in the object (the copies differ only in what calls them).
struct Owner {
    uint8_t unknown_0x00[0x8];
    HashTable ids;
};
static_assert(offsetof(Owner, ids) == 0x8);

HashNode *find(const HashTable *table, uint32_t id)
{
    const uint64_t index = engine::chained_hash::bucket_index(table, id);
    HashNode *end = table->end;
    const Bucket &bucket = table->buckets[index];
    HashNode *node = bucket.first.node;
    if (node == end) return end;
    HashNode *stop = bucket.last.node->next;
    for (; node != stop; node = node->next)
        if (node->id >= id) return id < node->id ? end : node;
    return end;
}

}  // namespace

extern "C" bool bb_engine_finds_id_pair_in_nested_hash_maps(Owner *owner, const uint32_t *ids)
{
    HashNode *node = find(&owner->ids, ids[0]);
    if (node == owner->ids.end) return false;
    HashNode *found = find(static_cast<const HashTable *>(node->value), ids[1]);
    return found != static_cast<const HashTable *>(node->value)->end;
}
