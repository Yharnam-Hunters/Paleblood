// SPDX-License-Identifier: GPL-2.0-or-later
// Two families of methods on the engine's kind-sized storage object (kind_sized_storage.h):
// - frees_kind_sized_dword_storage_through_0x05ac8288 (symbols/families.csv): hands the buffer,
//   its size (four bytes per entry and per element) and alignment 4 to the sized free of the
//   allocator a global points at; the allocator is read before the kind is asked, the count after;
// - releases_kind_sized_dword_storage_and_attachment: stops the attachment (slot 0x20) and, if it
//   is still there, destroys it (slot 0x10) and drops it; then the buffer, if there is one, is
//   freed as above, and the buffer and element pointers are cleared. The answer is always true.
#include <cstdint>

#include "kind_sized_storage.h"

namespace {

using namespace engine::kind_sized_storage;

void free_storage(Storage *object)
{
    void *allocator = storage_allocator.get();
    const Layout layout = layout_of(object);
    sized_free(allocator, object->storage, bytes_of(layout.elements, dword_element_size) + bytes_of(layout.count, entry_size),
               dword_alignment);
}

void release_attachment(Storage *object)
{
    if (object->attachment == nullptr)
        return;
    object->attachment->vtable->stop(object->attachment);
    if (object->attachment == nullptr)
        return;
    object->attachment->vtable->destroy(object->attachment);
    object->attachment = nullptr;
}

}  // namespace

extern "C" void bb_engine_frees_kind_sized_dword_storage_through_0x05ac8288(Storage *object)
{
    free_storage(object);
}

extern "C" bool bb_engine_releases_kind_sized_dword_storage_and_attachment(Storage *object)
{
    release_attachment(object);
    if (object->storage != nullptr)
        free_storage(object);
    object->elements = nullptr;
    object->storage = nullptr;
    return true;
}
