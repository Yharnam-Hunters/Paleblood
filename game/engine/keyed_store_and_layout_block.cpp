// SPDX-License-Identifier: GPL-2.0-or-later
// Eight families (symbols/families.csv), each the copies of one function:
//  - queries_interface_0x04b2f0f0_or_0x04b2f320: compare the asked 16-byte key with two keys;
//    on either, take a reference (slot 0x8) and store the object; only the first answers 0;
//  - copies_entry_found_by_key_at_0x30 / stores_entry_by_key_at_0x30: look a 16-byte key up in
//    the tree at +0x30 (end node at +0x38) and copy out, or store, the entry's data pointer and
//    size; storing the key 0x04b2ed90 also keeps the data pointer at +0x18;
//  - stores_entry_by_key_at_0x28: the same store into a tree at +0x28 (end node at +0x30), with
//    no default entry;
//  - frees_layout_block_align_16 / frees_layout_block_align_4 /
//    allocates_layout_block_for_stored_count / allocates_layout_block_for_count: free or
//    allocate an object's block through the allocator the global 0x05ac8288 points at, sized by
//    the element count the layout kind (slot 0x88) gives.
#include <cstddef>
#include <cstdint>
#include <cstring>

#include "interface_keys.h"
#include "kind_sized_storage.h"
#include "runtime/original.h"

namespace {

// ---- interface query and the keyed store ----------------------------------------------------

using engine::interface_keys::default_entry_key;
using engine::interface_keys::first_interface_key;
using engine::interface_keys::handed_out_interface_id;
using engine::interface_keys::key_size;
constexpr uint32_t no_interface = 0x80000004;

struct Interface;
using AddReference = void (*)(Interface *object);
struct InterfaceTable {
    uint8_t unknown_0x0[0x8];
    AddReference add_reference;
};
static_assert(offsetof(InterfaceTable, add_reference) == 0x8);
struct Interface {
    const InterfaceTable *vtable;
};

struct Node {
    uint8_t unknown_0x0[0x20];
    const void *data;
    uint32_t size;
};
static_assert(offsetof(Node, data) == 0x20);
static_assert(offsetof(Node, size) == 0x28);

struct Tree {
    uint8_t unknown_0x0[0x8];
    Node *end;
};

struct KeyedStore {
    uint8_t unknown_0x0[0x18];
    const void *default_data;
    uint8_t unknown_0x20[0x10];
    Tree tree;
};
static_assert(offsetof(KeyedStore, default_data) == 0x18);
static_assert(offsetof(KeyedStore, tree) == 0x30);

// The same tree at +0x28, in objects without a default entry.
struct PlainKeyedStore {
    uint8_t unknown_0x0[0x28];
    Tree tree;
};
static_assert(offsetof(PlainKeyedStore, tree) == 0x28);

struct Iterator {
    uint8_t unknown_0x0[0x10];
    Node *node;
};

// What the insert writes: the entry's position and whether it was added (a byte after it).
struct InsertResult {
    Iterator position;
    uint8_t inserted;
};
static_assert(offsetof(InsertResult, inserted) == 0x18);

struct Entry {
    uint8_t key[key_size];
    const void *data;
    uint32_t size;
};
static_assert(offsetof(Entry, data) == 0x10);
static_assert(offsetof(Entry, size) == 0x18);

RT_ORIGINAL(0x02fbe638, compare_bytes, int32_t(const void *left, const void *right, uint64_t count));
RT_ORIGINAL(0x02fbe578, copy_bytes, void *(void *destination, const void *source, uint64_t count));
RT_ORIGINAL(0x02e3b0f0, find_entry, void(Iterator *found, Tree *tree, const void *key));
RT_ORIGINAL(0x02e3b210, insert_entry, void(InsertResult *result, Tree *tree, const Entry *entry));

template <typename Key>
bool same_key(const void *key, const Key &known_key)
{
    return compare_bytes(key, known_key.address(), key_size) == 0;
}

// Points the key's entry (inserted with no data when the key is absent) at data and size.
void store_entry(Tree *tree, const void *key, uint32_t size, const void *data)
{
    Iterator found;
    find_entry(&found, tree, key);
    Node *node = found.node;
    if (node == tree->end) {
        Entry entry{};
        std::memcpy(entry.key, key, key_size);
        InsertResult result;
        insert_entry(&result, tree, &entry);
        node = result.position.node;
    }
    node->data = data;
    node->size = size;
}

// ---- the layout-sized block (the kind-sized storage object, kind_sized_storage.h) --------------

using engine::kind_sized_storage::bytes_of;
using engine::kind_sized_storage::dword_alignment;
using engine::kind_sized_storage::entry_size;
using engine::kind_sized_storage::Layout;
using engine::kind_sized_storage::layout_of;
using engine::kind_sized_storage::sized_free;
using engine::kind_sized_storage::Storage;
using engine::kind_sized_storage::storage_allocator;

constexpr uint64_t element_bytes = 0x10;
constexpr uint64_t block_alignment = 0x10;

// The 4-byte entries, rounded up to 16 bytes, that come before the 16-byte elements.
uint64_t index_area(int32_t count)
{
    return (bytes_of(count, entry_size) + (block_alignment - 1)) & ~(block_alignment - 1);
}

bool allocate_layout_block(Storage *object)
{
    void *allocator = storage_allocator.get();
    const Layout layout = layout_of(object);
    const uint64_t indices = index_area(layout.count);
    auto *block = static_cast<uint8_t *>(engine::kind_sized_storage::allocate_from(
        allocator, bytes_of(layout.elements, element_bytes) + indices, block_alignment));
    if (!block)
        return false;
    object->storage = block;
    object->elements = block + indices;
    return true;
}

}  // namespace

// The second key takes a reference and stores the object, yet answers no_interface, as the
// original does.
extern "C" uint32_t bb_engine_queries_interface_0x04b2f0f0_or_0x04b2f320(Interface *object, const void *key,
                                                                         Interface **out)
{
    uint32_t result = 0;
    if (!same_key(key, first_interface_key)) {
        result = no_interface;
        if (!same_key(key, handed_out_interface_id))
            return result;
    }
    object->vtable->add_reference(object);
    *out = object;
    return result;
}

// 1 when the key is absent or *size is too small (then *size becomes the entry's size); else
// the entry's data is copied to data and the result is 0.
extern "C" uint32_t bb_engine_copies_entry_found_by_key_at_0x30(KeyedStore *store, const void *key, uint32_t *size,
                                                                void *data)
{
    Iterator found;
    find_entry(&found, &store->tree, key);
    Node *node = found.node;
    if (node == store->tree.end)
        return 1;
    if (*size < node->size) {
        *size = node->size;
        return 1;
    }
    copy_bytes(data, node->data, node->size);
    return 0;
}

extern "C" uint32_t bb_engine_stores_entry_by_key_at_0x30(KeyedStore *store, const void *key, uint32_t size,
                                                          const void *data)
{
    store_entry(&store->tree, key, size, data);
    if (same_key(key, default_entry_key))
        store->default_data = data;
    return 0;
}

extern "C" uint32_t bb_engine_stores_entry_by_key_at_0x28(PlainKeyedStore *store, const void *key, uint32_t size,
                                                          const void *data)
{
    store_entry(&store->tree, key, size, data);
    return 0;
}

extern "C" bool bb_engine_frees_layout_block_align_16(Storage *object)
{
    if (object->storage) {
        void *allocator = storage_allocator.get();
        const Layout layout = layout_of(object);
        sized_free(allocator, object->storage, bytes_of(layout.elements, element_bytes) + index_area(layout.count),
                   block_alignment);
    }
    object->elements = nullptr;
    object->storage = nullptr;
    return true;
}

// The packed variant: elements and entries are both 4 bytes, with no rounding.
extern "C" bool bb_engine_frees_layout_block_align_4(Storage *object)
{
    if (object->storage) {
        void *allocator = storage_allocator.get();
        const Layout layout = layout_of(object);
        sized_free(allocator, object->storage, bytes_of(layout.elements, entry_size) + bytes_of(layout.count, entry_size),
                   dword_alignment);
    }
    object->elements = nullptr;
    object->storage = nullptr;
    return true;
}

extern "C" bool bb_engine_allocates_layout_block_for_stored_count(Storage *object)
{
    return allocate_layout_block(object);
}

extern "C" bool bb_engine_allocates_layout_block_for_count(Storage *object, int32_t count)
{
    object->count = count;
    return allocate_layout_block(object);
}
