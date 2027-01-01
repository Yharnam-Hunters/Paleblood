// SPDX-License-Identifier: GPL-2.0-or-later
// erases_node_from_chained_hash_table (symbols/families.csv): the copies of one erase of a node
// from the engine's chained hash table (chained_hash_table.h), for tables of different values.
// The node's bucket is found from its id. When the node ends the bucket's run, the run's last
// becomes the node before it, or, when the node is the whole run, the bucket becomes empty (both
// iterators the end); when it starts a longer run, the run's first becomes the node after it.
// Then, unless the node is the end itself, it is unlinked, handed to the table's node allocator,
// and the size drops by one. The iterator the caller passes is pointed at the node after the
// erased one (read before the unlink) and returned. The originals copy the bucket iterators'
// unused leading words from iterators they never set; nothing reads them, and this leaves them as
// they were. erases_node_from_chained_hash_table_by_iterator is the same erase taking the node in
// an iterator passed by value (on the stack).
#include <cstdint>

#include "chained_hash_table.h"

namespace {

using engine::chained_hash::Bucket;
using engine::chained_hash::Node;
using engine::chained_hash::NodeIterator;
using engine::chained_hash::Table;

void update_bucket(Table *table, Node *node)
{
    const uint64_t index = engine::chained_hash::bucket_index(table, node->id);
    Bucket &bucket = table->buckets[index];
    if (bucket.last.node == node) {
        if (bucket.first.node == node) {
            bucket.first.node = table->end;
            // The originals read the end and the buckets again here; they only differ when the first
            // store lands in the table itself.
            table->buckets[index].last.node = table->end;
        } else {
            bucket.last.node = node->previous;
        }
    } else if (bucket.first.node == node) {
        bucket.first.node = node->next;
    }
}

}  // namespace

extern "C" NodeIterator *bb_engine_erases_node_from_chained_hash_table(NodeIterator *out, Table *table, Node *node)
{
    update_bucket(table, node);
    Node *const next = node->next;
    if (table->end != node) {
        node->previous->next = next;
        node->next->previous = node->previous;
        table->allocator->vtable->free_node(table->allocator, node);
        --table->size;
    }
    out->node = next;
    return out;
}

extern "C" NodeIterator *bb_engine_erases_node_from_chained_hash_table_by_iterator(NodeIterator *out, Table *table,
                                                                                  NodeIterator where)
{
    return bb_engine_erases_node_from_chained_hash_table(out, table, where.node);
}
