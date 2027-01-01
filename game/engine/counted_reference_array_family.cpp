// SPDX-License-Identifier: GPL-2.0-or-later
// Two engine array families (symbols/families.csv), each the copies of one array's reallocation
// (engine/array_reserve.h) whose elements are references to counted objects:
// - reallocates_array_of_counted_references: the objects keep a plain (not atomic) count at +8;
//   the reference that drops it to zero deletes the object: the heap that owns it is looked up
//   first, then the object's first vtable slot destroys it and the heap frees it;
// - reallocates_array_of_ref_object_references: the objects are DLReferenceCountObjects
//   (engine/ref_object.h), released atomically.
// Which arrays and objects they are is not traced here.
#include <cstddef>
#include <cstdint>

#include "buffer_release.h"
#include "container.h"
#include "ref_object.h"
#include "transaction.h"

namespace {

struct CountedObject;
struct CountedObjectVtable {
    void (*destroy)(CountedObject *);
};
struct CountedObject {
    const CountedObjectVtable *vtable;
    int32_t references;
};
static_assert(offsetof(CountedObject, references) == 0x8);

// A reference to a counted object (null or holding one reference).
struct CountedReference {
    CountedObject *object;
};
using ReferenceArray = engine::Array<CountedReference>;

// A reference to a DLReferenceCountObject (null or holding one reference).
struct RefObjectReference {
    engine::RefObject *object;
};
using RefObjectReferenceArray = engine::Array<RefObjectReference>;

// Copy-constructs a reference in place: the copy takes a reference.
void construct_copy(CountedReference *to, const CountedReference &from)
{
    CountedObject *object = from.object;
    to->object = object;
    if (object) ++object->references;
}

// Drops a reference and clears it.
void drop(CountedReference *reference)
{
    CountedObject *object = reference->object;
    if (!object) return;
    if (--object->references == 0) {
        // The heap is looked up before the destructor runs (and not checked for null).
        engine::Allocator *heap = engine::heap_owning(object);
        object->vtable->destroy(object);
        heap->free(object);
    }
    reference->object = nullptr;
}

}  // namespace

// engine/array_reserve.h's reallocation with the references copied and the old ones dropped. The
// begin and end are read once, before the copies, for the copies, the drops and the count; the
// free reads the begin and the allocator again.
extern "C" void bb_engine_reallocates_array_of_counted_references(ReferenceArray *array, uint64_t capacity)
{
    auto *buffer = static_cast<CountedReference *>(
        array->allocator->allocate(capacity * sizeof(CountedReference), alignof(CountedReference)));
    if (!buffer) engine::report_failed_allocation();
    CountedReference *const begin = array->begin;
    CountedReference *const end = array->end;
    // Each placement checks its own address: with a null buffer the first is skipped.
    uintptr_t to = reinterpret_cast<uintptr_t>(buffer);
    for (const CountedReference *from = begin; from != end; ++from, to += sizeof(CountedReference))
        if (to) construct_copy(reinterpret_cast<CountedReference *>(to), *from);
    if (begin) {
        for (CountedReference *reference = begin; reference != end; ++reference)
            drop(reference);
        array->allocator->free(array->begin);
    }
    const uint64_t count = end - begin;
    // Address arithmetic, as the original: the buffer may be null here.
    const uintptr_t base = reinterpret_cast<uintptr_t>(buffer);
    array->capacity_end = reinterpret_cast<CountedReference *>(base + capacity * sizeof(CountedReference));
    array->end = reinterpret_cast<CountedReference *>(base + count * sizeof(CountedReference));
    array->begin = buffer;
}

// The same reallocation over DLReferenceCountObject references: each copy retains, each old
// reference is released and cleared. The begin and end are read again after the copies (for the
// releases and the count), and the begin and allocator again for the free.
extern "C" void bb_engine_reallocates_array_of_ref_object_references(RefObjectReferenceArray *array, uint64_t capacity)
{
    auto *buffer = static_cast<RefObjectReference *>(
        array->allocator->allocate(capacity * sizeof(RefObjectReference), alignof(RefObjectReference)));
    if (!buffer) engine::report_failed_allocation();
    // Each placement checks its own address: with a null buffer the first is skipped.
    uintptr_t to = reinterpret_cast<uintptr_t>(buffer);
    const RefObjectReference *const copy_end = array->end;
    for (const RefObjectReference *from = array->begin; from != copy_end; ++from, to += sizeof(RefObjectReference)) {
        if (!to) continue;
        engine::RefObject *object = from->object;
        reinterpret_cast<RefObjectReference *>(to)->object = object;
        if (object) engine::retain(object);
    }
    RefObjectReference *const begin = array->begin;
    RefObjectReference *const end = array->end;
    if (begin) {
        for (RefObjectReference *reference = begin; reference != end; ++reference) {
            if (!reference->object) continue;
            engine::release(reference->object);
            reference->object = nullptr;
        }
        array->allocator->free(array->begin);
    }
    const uint64_t count = end - begin;
    const uintptr_t base = reinterpret_cast<uintptr_t>(buffer);
    array->capacity_end = reinterpret_cast<RefObjectReference *>(base + capacity * sizeof(RefObjectReference));
    array->end = reinterpret_cast<RefObjectReference *>(base + count * sizeof(RefObjectReference));
    array->begin = buffer;
}
