// SPDX-License-Identifier: GPL-2.0-or-later
// The family destroys_through_slot_8_then_releases_buffer (symbols/families.csv): deleting
// destructors of classes allocated with DLNew, one copy per class. Each calls the destructor in
// the second slot of the object's virtual table, then DLNew's operator delete: the thread's
// one-time release heap, else the heap that owns the object, else the fatal error
// (buffer_release.h). The destructor runs before operator delete's null check, so a null object
// faults first, as in the game.
#include "buffer_release.h"

namespace {

struct DestroyedObject;
struct DestroyedObjectVtable {
    void *unknown_slot_0;
    void (*destroy)(DestroyedObject *object);
};
static_assert(offsetof(DestroyedObjectVtable, destroy) == 0x8);

struct DestroyedObject {
    const DestroyedObjectVtable *vtable;
};

}  // namespace

extern "C" void bb_engine_destroys_through_slot_8_then_releases_buffer(DestroyedObject *object)
{
    object->vtable->destroy(object);
    if (object)
        engine::release_buffer(object);
}
