// SPDX-License-Identifier: GPL-2.0-or-later
// The engine's chained hash table keyed by 32-bit ids: a doubly linked list of nodes from a
// sentinel (the end), ordered within each bucket by id, and a vector of buckets, each the first
// and last node of its run as list iterators (the end twice when the bucket is empty). An id's
// bucket comes from its hash (the C library's ldiv by 127773 on the id xor 0xdeadbeef, then 16807
// times the remainder less 2836 times the quotient, made non-negative) masked, and folded below
// the bucket count when it lands past it. The id pair lookup (nested_hash_lookup_family.cpp) and
// the erase of a node (hash_table_erase_family.cpp) use it.
#pragma once

#include <cstddef>
#include <cstdint>

#include "runtime/original.h"

namespace engine::chained_hash {

struct Node {
    Node *next;
    Node *previous;
    uint32_t id;
    uint8_t unknown_0x14[0x4];
    void *value;
};
static_assert(offsetof(Node, previous) == 0x8 && offsetof(Node, id) == 0x10 && offsetof(Node, value) == 0x18);

// A list iterator as a bucket keeps it: only the node is read. The words before it are an
// iterator's unused bookkeeping, which the originals copy from iterators they never set.
struct NodeIterator {
    uint8_t unknown_0x00[0x10];
    Node *node;
};
struct Bucket {
    NodeIterator first;
    NodeIterator last;
};
static_assert(offsetof(Bucket, last) == 0x18 && sizeof(Bucket) == 0x30);

// What frees a node (slot 0x70 of the table's node allocator).
struct NodeAllocator;
struct NodeAllocatorVtable {
    void *unknown_slots[14];
    void (*free_node)(NodeAllocator *, Node *);
};
static_assert(offsetof(NodeAllocatorVtable, free_node) == 0x70);
struct NodeAllocator {
    const NodeAllocatorVtable *vtable;
};

struct Table {
    uint8_t unknown_0x00[0x8];
    Node *end;
    uint64_t size;
    NodeAllocator *allocator;
    uint8_t unknown_0x20[0x8];
    Bucket *buckets;
    uint8_t unknown_0x30[0x18];
    uint64_t mask;
    uint64_t bucket_count;
};
static_assert(offsetof(Table, end) == 0x8 && offsetof(Table, size) == 0x10 && offsetof(Table, allocator) == 0x18);
static_assert(offsetof(Table, buckets) == 0x28 && offsetof(Table, mask) == 0x48 && offsetof(Table, bucket_count) == 0x50);

struct Quotient {
    int64_t quotient;
    int64_t remainder;
};
RT_ORIGINAL(0x02fbfd68, ldiv, Quotient(int64_t numerator, int64_t denominator));

constexpr uint32_t hash_seed = 0xdeadbeef;
constexpr int64_t hash_divisor = 127773;
constexpr uint64_t hash_remainder_factor = 16807;
constexpr uint64_t hash_quotient_factor = 2836;
constexpr uint64_t hash_wrap = INT64_MAX;

inline uint64_t id_hash(uint32_t id)
{
    const Quotient q = ldiv(int64_t{id ^ hash_seed}, hash_divisor);
    const uint64_t hash = static_cast<uint64_t>(q.remainder) * hash_remainder_factor -
                          static_cast<uint64_t>(q.quotient) * hash_quotient_factor;
    return static_cast<int64_t>(hash) < 0 ? hash + hash_wrap : hash;
}

inline uint64_t bucket_index(const Table *table, uint32_t id)
{
    uint64_t index = id_hash(id) & table->mask;
    if (table->bucket_count <= index) index -= (table->mask >> 1) + 1;
    return index;
}

}  // namespace engine::chained_hash
