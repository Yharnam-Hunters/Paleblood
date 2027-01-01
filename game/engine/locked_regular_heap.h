// SPDX-License-Identifier: GPL-2.0-or-later
// The heap manager's locked regular heap (Dantelion2): a regular heap (regular_heap.h, 0x440
// bytes), then the engine's mutex (pthread_mutex.h) that guards it, then a small allocator
// interface: its own vtable and a pointer back to the object. locked_regular_heap.cpp replaces
// its construction and initialization; the heap manager inlines its allocate and free.
#pragma once

#include <cstddef>
#include <cstdint>

#include "pthread_mutex.h"
#include "regular_heap.h"

namespace engine::locked_regular_heap {

struct AllocatorInterface {
    const void *vtable;
    void *owner;
};

struct LockedRegularHeap {
    regular_heap::Heap heap;
    pthread_mutex::Mutex mutex;
    AllocatorInterface allocator;
};
static_assert(offsetof(LockedRegularHeap, mutex) == 0x440);
static_assert(offsetof(LockedRegularHeap, mutex) + offsetof(pthread_mutex::Mutex, handle) == 0x448);
static_assert(offsetof(LockedRegularHeap, mutex) + offsetof(pthread_mutex::Mutex, initialized) == 0x450);
static_assert(offsetof(LockedRegularHeap, allocator) == 0x458 && sizeof(LockedRegularHeap) == 0x468);

}  // namespace engine::locked_regular_heap
