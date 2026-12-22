// SPDX-License-Identifier: GPL-2.0-or-later
// returns_largest_of_float_values_at_0x10 and returns_smallest_of_float_values_at_0x10
// (symbols/families.csv): the copies of two getters on objects that hold count floats at +0x10
// (count at +0x18). Each asks the object's kind (vtable slot 0x88, argument 0). Kinds 6 and 7 keep
// their extremes after the values, at index count * 3 (the smallest) and count * 3 + 1 (the
// largest); any other kind scans the values. A tie or a NaN keeps the value found earlier, as
// the original's vmaxss/vminss do. The layout is named from this use only.
#include <cstddef>
#include <cstdint>

namespace {

struct FloatValues;

struct FloatValuesVtable {
    void *unknown_slots[17];
    int32_t (*kind)(FloatValues *, int32_t);
};
static_assert(offsetof(FloatValuesVtable, kind) == 0x88);

struct FloatValues {
    const FloatValuesVtable *vtable;
    void *unknown_0x08;
    const float *values;
    int32_t count;
};
static_assert(offsetof(FloatValues, values) == 0x10 && offsetof(FloatValues, count) == 0x18);

constexpr int32_t kind_argument = 0;
constexpr int32_t kind_pair_mask = ~1;  // kinds 6 and 7 share the stored extremes
constexpr int32_t kind_with_stored_extremes = 6;
constexpr int32_t values_per_entry = 3;
constexpr int32_t stored_minimum = 0;
constexpr int32_t stored_maximum = 1;

bool has_stored_extremes(FloatValues *object)
{
    return (object->vtable->kind(object, kind_argument) & kind_pair_mask) == kind_with_stored_extremes;
}

float stored_extreme(const FloatValues *object, int32_t which)
{
    return object->values[object->count * values_per_entry + which];
}

}  // namespace

extern "C" float bb_engine_returns_largest_of_float_values_at_0x10(FloatValues *object)
{
    if (has_stored_extremes(object))
        return stored_extreme(object, stored_maximum);
    float largest = object->values[0];
    for (int32_t i = 1; i < object->count; i++)
        largest = object->values[i] > largest ? object->values[i] : largest;
    return largest;
}

extern "C" float bb_engine_returns_smallest_of_float_values_at_0x10(FloatValues *object)
{
    if (has_stored_extremes(object))
        return stored_extreme(object, stored_minimum);
    float smallest = object->values[0];
    for (int32_t i = 1; i < object->count; i++)
        smallest = object->values[i] < smallest ? object->values[i] : smallest;
    return smallest;
}
