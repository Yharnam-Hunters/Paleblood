// SPDX-License-Identifier: GPL-2.0-or-later
// Two families (symbols/families.csv) of one base class's destructors:
//  - deleting_destructor_freeing_0x28_bytes: copies of one deleting destructor. It stores the base
//    class's vtable (the address points past the table's two header entries) and hands the object,
//    0x28 bytes, to the thread allocator's sized free.
//  - stores_vtable_0x0566fa90: the complete-object destructor of classes that add nothing to the
//    base: it only stores the base class's vtable.
#include "runtime/original.h"
#include "thread_allocator_free.h"

namespace {

RT_GLOBAL(0x0566fa90, deleting_destructor_base_vtable, const uint8_t);
constexpr std::size_t vtable_header = 0x10;   // offset to top and type info before the entries
constexpr uint32_t object_size = 0x28;

// The base class's destructor: its vtable back in the object.
void restore_base_vtable(void *object)
{
    *static_cast<const void **>(object) = &deleting_destructor_base_vtable.get() + vtable_header;
}

}  // namespace

extern "C" uint64_t bb_engine_deleting_destructor_freeing_0x28_bytes(void *object)
{
    restore_base_vtable(object);
    return engine::thread_allocator_free::free_sized(object, object_size);
}

extern "C" void bb_engine_stores_vtable_0x0566fa90(void *object)
{
    restore_base_vtable(object);
}
