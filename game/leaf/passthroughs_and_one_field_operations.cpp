// SPDX-License-Identifier: GPL-2.0-or-later
// Fixed-layout leaf families (symbols/families.csv): every member of each is the same bytes.
//
// Passthroughs: first_argument_as_dword, second_argument_as_dword and third_argument_as_dword give
// one 32-bit argument back; zero_sixteen_byte_result gives a 16-byte zero in two registers.
//
// Stores and copies: stores_two_dwords_at_8_and_0xc, stores_three_dwords_at_0_4_and_8,
// stores_minus_one_qword, stores_two_in_first_dword, stores_flag_in_first_byte,
// copies_dword_from_second_to_first and copies_vector_from_second_to_first;
// compare_exchanges_dword_returning_old replaces a dword atomically when it holds the expected value.
//
// Reads and tests: returns_vector_at_0x20, dword_through_pointer_at_8_of_second,
// dword_at_0x20_times_4, low_bit_of_byte_at_0x28, dwords_at_0_differ,
// second_argument_nonzero_as_dword, kind_below_two_or_zero and address_of_byte_at_signed_index.
//
// The structs below are only what each family touches; the names come from how the values are
// used here, and what the records are is not traced.
#include <cstddef>
#include <cstdint>

#include "../engine/vector.h"

using engine::Vec4;

namespace {

struct DwordPairAt8 {
    uint8_t unknown_0x0[0x8];
    uint32_t first;
    uint32_t second;
};
static_assert(offsetof(DwordPairAt8, first) == 0x8);
static_assert(offsetof(DwordPairAt8, second) == 0xc);

struct ThreeDwords {
    uint32_t first;
    uint32_t second;
    uint32_t third;
};
static_assert(offsetof(ThreeDwords, third) == 0x8);

constexpr uint32_t kind_limit = 2;
constexpr uint32_t stored_value = 2;
constexpr uint32_t entry_bytes = 4;

struct CountAt0x20 {
    uint8_t unknown_0x0[0x20];
    uint32_t count;
};
static_assert(offsetof(CountAt0x20, count) == 0x20);

struct DwordPointerAt8 {
    uint8_t unknown_0x0[0x8];
    const uint32_t *value;
};
static_assert(offsetof(DwordPointerAt8, value) == 0x8);

struct ByteArray {
    uint8_t *bytes;
};

struct VectorAt0x20 {
    uint8_t unknown_0x0[0x20];
    Vec4 value;
};
static_assert(offsetof(VectorAt0x20, value) == 0x20);

constexpr uint8_t low_bit = 1;

struct ByteAt0x28 {
    uint8_t unknown_0x0[0x28];
    uint8_t bits;
};
static_assert(offsetof(ByteAt0x28, bits) == 0x28);

} // namespace

extern "C" uint32_t bb_leaf_first_argument_as_dword(uint32_t value)
{
    return value;
}

// The first argument is passed but not used.
extern "C" uint32_t bb_leaf_second_argument_as_dword(uint32_t, uint32_t value)
{
    return value;
}

// The first two arguments are passed but not used.
extern "C" uint32_t bb_leaf_third_argument_as_dword(uint32_t, uint32_t, uint32_t value)
{
    return value;
}

extern "C" unsigned __int128 bb_leaf_zero_sixteen_byte_result()
{
    return 0;
}

extern "C" void bb_leaf_stores_two_dwords_at_8_and_0xc(DwordPairAt8 *object, uint32_t first, uint32_t second)
{
    object->first = first;
    object->second = second;
}

extern "C" void bb_leaf_stores_three_dwords_at_0_4_and_8(ThreeDwords *object, uint32_t first, uint32_t second,
                                                         uint32_t third)
{
    object->first = first;
    object->second = second;
    object->third = third;
}

extern "C" void bb_leaf_stores_minus_one_qword(uint64_t *value)
{
    *value = UINT64_MAX;
}

extern "C" void bb_leaf_stores_two_in_first_dword(uint32_t *value)
{
    *value = stored_value;
}

// The flag arrives as a byte in a 32-bit register (only its low byte is defined).
extern "C" void bb_leaf_stores_flag_in_first_byte(uint8_t *flag, uint32_t value)
{
    *flag = static_cast<uint8_t>(value);
}

extern "C" void bb_leaf_copies_dword_from_second_to_first(uint32_t *destination, const uint32_t *source)
{
    *destination = *source;
}

extern "C" void bb_leaf_copies_vector_from_second_to_first(Vec4 *destination, const Vec4 *source)
{
    *destination = *source;
}

extern "C" uint32_t bb_leaf_compare_exchanges_dword_returning_old(uint32_t *value, uint32_t replacement,
                                                                  uint32_t expected)
{
    return __sync_val_compare_and_swap(value, expected, replacement);
}

extern "C" Vec4 bb_leaf_returns_vector_at_0x20(const VectorAt0x20 *object)
{
    return object->value;
}

// The first argument is passed but not used.
extern "C" uint32_t bb_leaf_dword_through_pointer_at_8_of_second(const void *, const DwordPointerAt8 *object)
{
    return *object->value;
}

extern "C" uint32_t bb_leaf_dword_at_0x20_times_4(const CountAt0x20 *object)
{
    return object->count * entry_bytes;
}

extern "C" bool bb_leaf_low_bit_of_byte_at_0x28(const ByteAt0x28 *object)
{
    return (object->bits & low_bit) != 0;
}

extern "C" bool bb_leaf_dwords_at_0_differ(const uint32_t *first, const uint32_t *second)
{
    return *first != *second;
}

// The first argument is passed but not used.
extern "C" uint32_t bb_leaf_second_argument_nonzero_as_dword(const void *, uint32_t value)
{
    return value != 0 ? 1 : 0;
}

extern "C" uint32_t bb_leaf_kind_below_two_or_zero(uint32_t kind)
{
    return kind < kind_limit ? kind : 0;
}

extern "C" uint8_t *bb_leaf_address_of_byte_at_signed_index(const ByteArray *array, int32_t index)
{
    return &array->bytes[index];
}
