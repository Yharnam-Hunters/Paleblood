// SPDX-License-Identifier: GPL-2.0-or-later
// The engine's kind-sized storage object, shared by its method families (symbols/families.csv):
// kind_sized_storage.cpp (allocate and free), kind_sized_dword_free_family.cpp (free and release),
// float_values_extremes_family.cpp (largest and smallest element) and
// keyed_store_and_layout_block.cpp (the layout-sized block: 16-byte or packed elements).
//
// The object holds a buffer (+0x8) of `count` (+0x18) four-byte entries followed by its elements
// (+0x10); a virtual method (slot 0x88, called with 0) reports the object's kind, whose low bit is
// ignored. Kind 4 has three elements per entry; kind 6 has three per entry and then two more (the
// smallest and largest element, which the extremes read back); any other kind has one element per
// entry. Some objects also own an attachment at +0x28 (an object with a vtable). The sizes are
// worked out in 32-bit arithmetic and sign-extended, as the methods do.
#pragma once

#include <cstddef>
#include <cstdint>

#include "runtime/original.h"

namespace engine::kind_sized_storage {

struct Storage;

struct StorageVtable {
    void *unknown_slots[17];
    int32_t (*kind)(Storage *, int32_t);
};
static_assert(offsetof(StorageVtable, kind) == 0x88);

struct Attachment;

struct AttachmentVtable {
    void *unknown_slots[2];
    void (*destroy)(Attachment *);
    void *unknown_slot_0x18;
    void (*stop)(Attachment *);
};
static_assert(offsetof(AttachmentVtable, destroy) == 0x10 && offsetof(AttachmentVtable, stop) == 0x20);

struct Attachment {
    const AttachmentVtable *vtable;
};

struct Storage {
    const StorageVtable *vtable;
    void *storage;
    void *elements;
    int32_t count;
    uint32_t unknown_0x1c;
    int32_t attachment_state;   // named from its place before the attachment: only cleared here
    uint32_t unknown_0x24;
    Attachment *attachment;     // only in the objects that release it
};
static_assert(offsetof(Storage, storage) == 0x8 && offsetof(Storage, elements) == 0x10);
static_assert(offsetof(Storage, count) == 0x18 && offsetof(Storage, attachment_state) == 0x20);
static_assert(offsetof(Storage, attachment) == 0x28);

RT_ORIGINAL(0x02fa1b80, allocate_from, void *(void *allocator, uint64_t size, uint64_t alignment));
RT_ORIGINAL(0x02fa1c20, sized_free, void(void *allocator, void *data, uint64_t size, uint64_t alignment));
RT_GLOBAL(0x05ac8288, storage_allocator, void *const);

constexpr int32_t kind_argument = 0;
constexpr uint32_t kind_ignored_bit = 1;
constexpr uint32_t kind_three_per_entry = 4;
constexpr uint32_t kind_three_per_entry_and_two = 6;
constexpr uint32_t elements_per_entry = 3;
constexpr uint32_t extra_elements = 2;
constexpr int32_t extra_smallest = 0;   // the two extra elements of kind 6
constexpr int32_t extra_largest = 1;
constexpr uint64_t entry_size = 4;
constexpr uint64_t dword_element_size = 4;
constexpr uint64_t dword_alignment = 4;

inline uint32_t kind_of(Storage *object)
{
    return static_cast<uint32_t>(object->vtable->kind(object, kind_argument)) & ~kind_ignored_bit;
}

// The count and the number of elements, both read after the kind (in 32-bit arithmetic). When
// the first answer is not kind 4 the kind is asked a second time (through the vtable read again),
// and that answer decides between kind 6 and the rest.
struct Layout {
    int32_t count;
    int32_t elements;
};

inline Layout layout_of(Storage *object)
{
    if (kind_of(object) == kind_three_per_entry) {
        const int32_t count = object->count;
        return {count, static_cast<int32_t>(static_cast<uint32_t>(count) * elements_per_entry)};
    }
    const uint32_t kind = kind_of(object);
    const int32_t count = object->count;
    if (kind == kind_three_per_entry_and_two)
        return {count, static_cast<int32_t>(static_cast<uint32_t>(count) * elements_per_entry + extra_elements)};
    return {count, count};
}

inline uint64_t bytes_of(int32_t number, uint64_t size)
{
    return static_cast<uint64_t>(static_cast<int64_t>(number)) * size;
}

}  // namespace engine::kind_sized_storage
