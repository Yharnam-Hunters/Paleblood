// SPDX-License-Identifier: GPL-2.0-or-later
// Four families of methods on the engine's kind-sized storage object (kind_sized_storage.h), each
// the copies of one function:
//  - frees_kind_sized_vec4_storage_through_0x05ac8288: hands the buffer (16-byte elements after
//    the entries rounded up to 16 bytes) to the sized free of the allocator a global points at;
//  - allocates_kind_sized_dword_storage_through_0x05ac8288: allocates the buffer (four-byte
//    elements right after the entries, alignment 4) from that allocator and points the element
//    pointer past the entries; false when the allocation fails;
//  - sets_count_and_allocates_kind_sized_dword_storage_through_0x05ac8288: stores the count first;
//  - resets_attachment_and_allocates_kind_sized_dword_storage: clears the attachment's state and
//    pointer (without releasing it), then stores the count and allocates.
// The allocator is read before the kind is asked; the count after.
#include <cstdint>

#include "kind_sized_storage.h"

namespace {

using namespace engine::kind_sized_storage;

constexpr uint64_t vec4_size = 16;
constexpr uint64_t vec4_alignment = 16;

bool allocate_storage(Storage *object)
{
    void *allocator = storage_allocator.get();
    const Layout layout = layout_of(object);
    const uint64_t entries = bytes_of(layout.count, entry_size);
    void *storage = allocate_from(allocator, bytes_of(layout.elements, dword_element_size) + entries, dword_alignment);
    if (!storage)
        return false;
    object->storage = storage;
    object->elements = static_cast<uint8_t *>(storage) + entries;
    return true;
}

}  // namespace

extern "C" void bb_engine_frees_kind_sized_vec4_storage_through_0x05ac8288(Storage *object)
{
    void *allocator = storage_allocator.get();
    const Layout layout = layout_of(object);
    const uint64_t entries = (bytes_of(layout.count, entry_size) + vec4_alignment - 1) & ~(vec4_alignment - 1);
    sized_free(allocator, object->storage, bytes_of(layout.elements, vec4_size) + entries, vec4_alignment);
}

extern "C" bool bb_engine_allocates_kind_sized_dword_storage_through_0x05ac8288(Storage *object)
{
    return allocate_storage(object);
}

extern "C" bool bb_engine_sets_count_and_allocates_kind_sized_dword_storage_through_0x05ac8288(
    Storage *object, int32_t count)
{
    object->count = count;
    return allocate_storage(object);
}

extern "C" bool bb_engine_resets_attachment_and_allocates_kind_sized_dword_storage(Storage *object, int32_t count)
{
    object->attachment_state = 0;
    object->attachment = nullptr;
    object->count = count;
    return allocate_storage(object);
}
