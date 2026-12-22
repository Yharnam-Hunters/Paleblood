// SPDX-License-Identifier: GPL-2.0-or-later
// The families constructs_array_on_heap_from_0x010886c0 and constructs_array_on_given_heap
// (symbols/families.csv): the constructors of the engine's growable array (container.h), one copy
// per element type. Each checks the heap the way every container does (an invalid one is
// reported and used anyway), leaves the array empty and keeps the heap as its allocator. The
// first word is left alone. The first family takes the heap 0x010886c0 returns, the second the
// heap it is given.
#include <cstdint>

#include "container.h"

namespace {

// The heap the first family's arrays are built on: the first word of a global heap made the first
// time it is asked for (0x05ac69a0). What it is for is not known yet.
RT_ORIGINAL(0x010886c0, heap_allocator_010886c0, engine::Allocator *());

// The elements are not known: the constructor never touches them.
struct Element {
    uint8_t unknown_0x00;
};

using ElementArray = engine::Array<Element>;

void construct_array(ElementArray *array, engine::Allocator *heap)
{
    engine::check_container_heap(heap);
    array->capacity_end = nullptr;
    array->end = nullptr;
    array->begin = nullptr;
    array->allocator = heap;
}

}  // namespace

extern "C" void bb_engine_constructs_array_on_heap_from_0x010886c0(ElementArray *array)
{
    construct_array(array, heap_allocator_010886c0());
}

extern "C" void bb_engine_constructs_array_on_given_heap(ElementArray *array, engine::Allocator *heap)
{
    construct_array(array, heap);
}
