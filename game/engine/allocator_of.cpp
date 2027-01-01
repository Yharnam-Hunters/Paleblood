// SPDX-License-Identifier: GPL-2.0-or-later
// Engine: the allocator that owns a block of memory (Dantelion2's heap registry).
//
// engine_allocator_of_0247b720 (0x0247b720, allocator_of in frame_timing/task_manager.cpp) returns
// the allocator a pointer was allocated from, so that it can be freed there. The calling thread's
// temporary heap is asked first: when the pointer is inside its region, its allocator part is the
// answer. Otherwise the heap registry's list of heap ranges is searched, the last range first,
// under the registry's read-write lock; the first range that holds the pointer gives its allocator
// (even a null one). A pointer that no range holds gets the fallback allocator, asked for after the
// lock is released. Ranges hold [begin, end), compared unsigned.
//
// The release is the read-write lock's own unlock (read_write_lock.h), inlined.
#include <cstddef>
#include <cstdint>

#include "allocator.h"
#include "engine.h"
#include "read_write_lock.h"
#include "temporary_heap.h"
#include "runtime/original.h"

namespace {

using engine::read_write_lock::ReadWriteLock;

// A registered heap: its allocator and the memory it owns.
struct HeapRange {
    engine::Allocator *allocator;
    uintptr_t begin;
    uintptr_t end;
};
static_assert(sizeof(HeapRange) == 0x18 && offsetof(HeapRange, begin) == 0x8 && offsetof(HeapRange, end) == 0x10);
struct HeapRangeList {
    void *unknown_0x00;
    HeapRange *begin;
    HeapRange *end;
};
static_assert(offsetof(HeapRangeList, begin) == 0x8 && offsetof(HeapRangeList, end) == 0x10);

// The heap registry (the object 0x0247bbf0 returns): the heap ranges and their lock.
struct HeapRegistry {
    uint8_t unknown_0x00[0x468];
    HeapRangeList *ranges;
    ReadWriteLock lock;
};
static_assert(offsetof(HeapRegistry, ranges) == 0x468 && offsetof(HeapRegistry, lock) == 0x470);

RT_ORIGINAL(0x0247bbf0, heap_registry, HeapRegistry *());
RT_ORIGINAL(0x0247fa50, fallback_allocator, engine::Allocator *());

}  // namespace

extern "C" engine::Allocator *bb_engine_allocator_of_0247b720(const void *data)
{
    HeapRegistry *registry = heap_registry();
    const uintptr_t address = reinterpret_cast<uintptr_t>(data);

    // The thread's temporary heap: its region, then its allocator part (the vtable at +0x20).
    engine::temporary_heap::TemporaryHeap *heap = engine::temporary_heap::thread_heap();
    if (heap && heap->region.lowest <= address && address < heap->region.highest)
        return reinterpret_cast<engine::Allocator *>(&heap->vtable);

    engine::read_write_lock::read_lock(&registry->lock, engine::read_write_lock::wait_forever);
    HeapRange *first = registry->ranges->begin;
    for (HeapRange *range = registry->ranges->end; range != first;) {
        --range;
        if (range->begin <= address && address < range->end) {
            engine::Allocator *owner = range->allocator;
            engine::read_write_lock::unlock(&registry->lock);
            return owner;
        }
    }
    engine::read_write_lock::unlock(&registry->lock);
    return fallback_allocator();
}
