// SPDX-License-Identifier: GPL-2.0-or-later
// returns_largest_of_float_values_at_0x10 and returns_smallest_of_float_values_at_0x10
// (symbols/families.csv): the copies of two getters on the engine's kind-sized storage object
// (kind_sized_storage.h) whose elements are floats. Each asks the object's kind once: kind 6 (low
// bit ignored) keeps its smallest and largest element after the entries' three each, at index
// count * 3 and count * 3 + 1; any other kind scans the first count elements. A tie or a NaN keeps
// the value found earlier, as the original's vmaxss/vminss do.
#include <cstdint>

#include "kind_sized_storage.h"

namespace {

using namespace engine::kind_sized_storage;

const float *elements_of(const Storage *object)
{
    return static_cast<const float *>(object->elements);
}

bool has_stored_extremes(Storage *object)
{
    return kind_of(object) == kind_three_per_entry_and_two;
}

float stored_extreme(const Storage *object, int32_t which)
{
    // count * 3 + which wraps in 32 bits before the index is sign-extended.
    uint32_t index = static_cast<uint32_t>(object->count) * elements_per_entry + static_cast<uint32_t>(which);
    return elements_of(object)[static_cast<int32_t>(index)];
}

}  // namespace

extern "C" float bb_engine_returns_largest_of_float_values_at_0x10(Storage *object)
{
    if (has_stored_extremes(object))
        return stored_extreme(object, extra_largest);
    const float *elements = elements_of(object);
    float largest = elements[0];
    for (int32_t i = 1; i < object->count; i++)
        largest = elements[i] > largest ? elements[i] : largest;
    return largest;
}

extern "C" float bb_engine_returns_smallest_of_float_values_at_0x10(Storage *object)
{
    if (has_stored_extremes(object))
        return stored_extreme(object, extra_smallest);
    const float *elements = elements_of(object);
    float smallest = elements[0];
    for (int32_t i = 1; i < object->count; i++)
        smallest = elements[i] < smallest ? elements[i] : smallest;
    return smallest;
}
