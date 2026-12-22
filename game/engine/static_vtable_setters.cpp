// SPDX-License-Identifier: GPL-2.0-or-later
// Families that store a class's vtable (symbols/families.csv), each the copies of one function:
// sets_static_vtable_at_*, guarded static initializers: when the guard's low byte is clear, the
// static object gets its class's vtable (the address points past the table's two header entries)
// and the guard becomes 1, stored as a qword.
#include <cstddef>
#include <cstdint>

#include "runtime/original.h"

namespace {

constexpr std::size_t vtable_header = 0x10;   // offset to top and type info before the entries

// The guard of a static object's initialization: its first byte says the object is initialized.
union StaticGuard {
    uint64_t value;
    uint8_t initialized;
};

// A static object of a class with virtual functions; its initialization stores the vtable.
struct StaticObject {
    const uint8_t *vtable;
};

RT_GLOBAL(0x05ac59b0, static_object_05ac59b0, StaticObject);
RT_GLOBAL(0x05ac59b8, static_object_05ac59b0_guard, StaticGuard);
RT_GLOBAL(0x056b4840, static_object_05ac59b0_vtable, const uint8_t);
RT_GLOBAL(0x05ac59c0, static_object_05ac59c0, StaticObject);
RT_GLOBAL(0x05ac59c8, static_object_05ac59c0_guard, StaticGuard);
RT_GLOBAL(0x056b4890, static_object_05ac59c0_vtable, const uint8_t);
RT_GLOBAL(0x05ac59d0, static_object_05ac59d0, StaticObject);
RT_GLOBAL(0x05ac59d8, static_object_05ac59d0_guard, StaticGuard);
RT_GLOBAL(0x056b47f0, static_object_05ac59d0_vtable, const uint8_t);

// The guarded initialization the compiler emits for one static object: unless the guard says it is
// done, give the object its vtable (past the header) and mark the guard.
void set_static_vtable(StaticObject &object, StaticGuard &guard, const uint8_t &vtable)
{
    if (guard.initialized != 0)
        return;
    object.vtable = &vtable + vtable_header;
    guard.value = 1;
}

}  // namespace

extern "C" void bb_engine_sets_static_vtable_at_0x05ac59b0()
{
    set_static_vtable(static_object_05ac59b0.get(), static_object_05ac59b0_guard.get(), static_object_05ac59b0_vtable.get());
}

extern "C" void bb_engine_sets_static_vtable_at_0x05ac59c0()
{
    set_static_vtable(static_object_05ac59c0.get(), static_object_05ac59c0_guard.get(), static_object_05ac59c0_vtable.get());
}

extern "C" void bb_engine_sets_static_vtable_at_0x05ac59d0()
{
    set_static_vtable(static_object_05ac59d0.get(), static_object_05ac59d0_guard.get(), static_object_05ac59d0_vtable.get());
}
