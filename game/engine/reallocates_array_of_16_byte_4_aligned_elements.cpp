// SPDX-License-Identifier: GPL-2.0-or-later
// The family reallocates_array_of_16_byte_4_aligned_elements (symbols/families.csv): the copies of
// an engine array's reallocation to a given capacity (engine/array_reserve.h) whose 16-byte
// elements ask for 4-byte alignment. The siblings for other element types are in
// array_resize_families.cpp. Which arrays they serve is not traced here; the element type follows
// the code (16 bytes, 4-byte alignment: four dwords).
#include <cstdint>

#include "array_reserve.h"
#include "container.h"

namespace {

constexpr int element_words = 4;

struct Element16Aligned4 {
    uint32_t words[element_words];
};
static_assert(sizeof(Element16Aligned4) == 16 && alignof(Element16Aligned4) == 4);
using Array16Aligned4 = engine::Array<Element16Aligned4>;

}  // namespace

extern "C" void bb_engine_reallocates_array_of_16_byte_4_aligned_elements(Array16Aligned4 *array, uint64_t capacity)
{
    engine::array_reserve(array, capacity);
}
