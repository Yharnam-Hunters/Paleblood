// SPDX-License-Identifier: GPL-2.0-or-later
// The families returns_greatest_vector_of_array and returns_least_vector_of_array
// (symbols/families.csv): an object holding an array of vectors gives its greatest or its least
// one. Objects of kinds 6 and 7 (the kind comes from the object's vtable slot 0x88, asked with 0)
// keep both after their 3 * count vectors, the least first; for other kinds the array is scanned
// from its first vector, a vector replacing the current one only when it is beyond it in all four
// lanes (an unordered lane keeps the current one). What the objects are is not traced here.
#include <cstddef>
#include <cstdint>
#include <immintrin.h>

#include "vector.h"

using engine::Vec4;

namespace {

struct VectorArrayObject;
struct VectorArrayObjectVtable {
    uint8_t unknown_0x00[0x88];
    int32_t (*kind)(VectorArrayObject *object, int32_t query);
};
struct VectorArrayObject {
    const VectorArrayObjectVtable *vtable;
    uint8_t unknown_0x08[0x8];
    const Vec4 *vectors;
    int32_t count;
};
static_assert(offsetof(VectorArrayObject, vectors) == 0x10 && offsetof(VectorArrayObject, count) == 0x18);

constexpr int32_t kind_query = 0;
// Kinds 6 and 7 (the low bit ignored) store their bounds.
constexpr uint32_t stored_bounds_kind = 6;
constexpr uint32_t kind_variant_bit = 1;
constexpr int32_t vectors_per_entry = 3;
constexpr int all_lanes = 0xf;

bool has_stored_bounds(VectorArrayObject *object)
{
    return (static_cast<uint32_t>(object->vtable->kind(object, kind_query)) & ~kind_variant_bit) == stored_bounds_kind;
}

// Whether every lane of `a` is below the same lane of `b`.
bool below_in_all_lanes(Vec4 a, Vec4 b)
{
    return _mm_movemask_ps(_mm_cmplt_ps(a.v, b.v)) == all_lanes;
}

}  // namespace

extern "C" Vec4 bb_engine_returns_greatest_vector_of_array(VectorArrayObject *object)
{
    if (has_stored_bounds(object))
        return object->vectors[vectors_per_entry * object->count + 1];
    Vec4 greatest = object->vectors[0];
    for (int32_t i = 1; i < object->count; ++i)
        if (below_in_all_lanes(greatest, object->vectors[i]))
            greatest = object->vectors[i];
    return greatest;
}

extern "C" Vec4 bb_engine_returns_least_vector_of_array(VectorArrayObject *object)
{
    if (has_stored_bounds(object))
        return object->vectors[vectors_per_entry * object->count];
    Vec4 least = object->vectors[0];
    for (int32_t i = 1; i < object->count; ++i)
        if (below_in_all_lanes(object->vectors[i], least))
            least = object->vectors[i];
    return least;
}
