// SPDX-License-Identifier: GPL-2.0-or-later
// Engine: the heap manager's locked regular heap (Dantelion2, DLHeapManager.cpp's neighbour).
//
// The object (locked_regular_heap.h) is a regular heap, the engine's mutex that guards it and a
// small allocator interface. The heap manager builds one over a static buffer of its own during
// start-up.
//
// - construct (0x0247c590): the heap state zeroed (the C library's memset), the mutex
//   constructed (its vtable, the flag cleared, the handle left as it was) and the interface set
//   to point back at the object.
// - initialize (0x0247c5e0): no memory is refused (false). A mutex that its vtable says is
//   not initialized is initialized here, through the engine's PthreadMutex initialize
//   (0x02483fe0); when that fails the result is false and the flag stays clear. Then the regular
//   heap's own set-up (0x02485500, inlined in the original) takes the memory and gives the result.
#include <cstddef>
#include <cstdint>

#include "locked_regular_heap.h"
#include "pthread_mutex.h"
#include "regular_heap.h"
#include "runtime/original.h"

namespace {

using engine::locked_regular_heap::LockedRegularHeap;
using engine::pthread_mutex::Mutex;
using engine::regular_heap::Heap;

RT_GLOBAL(0x057b2e70, allocator_interface_vtable, const uint8_t);

RT_ORIGINAL(0x02fbe688, c_memset, void *(void *, int32_t, uint64_t));
RT_ORIGINAL(0x02483fe0, pthread_mutex_initialize, int32_t(void **handle));

// Initializes the mutex unless its vtable says it already is; false when the system mutex can't
// be made.
bool ensure_mutex(Mutex *mutex)
{
    if (mutex->vtable->is_initialized(mutex))
        return true;
    if (pthread_mutex_initialize(&mutex->handle) != 0)
        return false;
    mutex->initialized = true;
    return true;
}

}  // namespace

extern "C" void bb_engine_locked_regular_heap_construct_0247c590(LockedRegularHeap *object)
{
    c_memset(&object->heap, 0, sizeof(Heap));
    object->mutex.vtable = engine::pthread_mutex::mutex_vtable.address();
    object->mutex.initialized = false;
    object->allocator.vtable = allocator_interface_vtable.address();
    object->allocator.owner = object;
}

extern "C" bool bb_engine_locked_regular_heap_initialize_0247c5e0(LockedRegularHeap *object, void *memory,
                                                                   uint64_t size)
{
    if (memory == nullptr)
        return false;
    if (!ensure_mutex(&object->mutex))
        return false;
    return bb_engine_regular_heap_initialize_02485500(&object->heap, memory, size);
}
