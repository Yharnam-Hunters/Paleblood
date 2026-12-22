// SPDX-License-Identifier: GPL-2.0-or-later
// The engine family frees_to_global_heap (symbols/families.csv, docs/FAMILIES.md): the copies of a
// forward that frees its argument to the heap the global at 0x057e7320 points at (its slot 0x68).
#include <cstddef>
#include <cstdint>

#include "runtime/original.h"

namespace {

// The heap the global at 0x057e7320 points at; the members only use its free slot (0x68).
struct GlobalHeap;
struct GlobalHeapVtable {
    void *unknown_slots[13];
    void (*free)(GlobalHeap *, void *data);
};
static_assert(offsetof(GlobalHeapVtable, free) == 0x68);

struct GlobalHeap {
    const GlobalHeapVtable *vtable;
};

RT_GLOBAL(0x057e7320, global_heap, GlobalHeap *);

}  // namespace

extern "C" void bb_engine_frees_to_global_heap(void *data)
{
    GlobalHeap *heap = global_heap.get();
    heap->vtable->free(heap, data);
}
