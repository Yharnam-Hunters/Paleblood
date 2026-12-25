// SPDX-License-Identifier: GPL-2.0-or-later
// Fixed-layout leaf families (symbols/families.csv): every member of each is the same bytes.
//
// Reads: first_qword_of_signed_indexed_pair and float_at_signed_index_of_array_at_0x28 read an
// array entry at a signed 32-bit index; reads_qword_through_pointer_at_0x18 and
// dword_at_0x2c_of_nullable_object read one field; returns_vector_at_0x10 gives a vector field;
// count_at_0xc_times_16_plus_16 sizes 16 bytes per counted entry plus 16 (32-bit, wrapping).
//
// Tests: qwords_at_0x10_and_0x18_differ, and the two second_argument_when_kind_at_8_* families,
// which pass the second argument on when the kind at 8 is 2 (or below 2, unsigned) and give -1
// otherwise.
//
// Copies and stores: copies_vector_returning_destination, stores_vector_at_0x10_through_pointer_at_8,
// stores_word_at_0x10_through_pointer_at_8, copies_qword_and_dword_to_8_and_0x10,
// copies_qword_at_0x18_of_second_to_0x10_returning_self, stores_dword_from_third_argument_at_8,
// stores_minus_one_in_first_dword, merges_bits_into_dword_at_8_under_mask (keeps the bits under
// 0xfcfffc3f and ors the new ones in) and packs_flag_and_high_nibble_into_dword (a byte flag in bit
// 0, a value from bit 28 up).
//
// Calls: tail_calls_function_at_8_with_second_and_third calls the function the object holds at 8
// with the second and third arguments.
//
// The structs below are only what each family touches; the names come from how the values are
// used here, and what the records are is not traced.
#include <cstddef>
#include <cstdint>

#include "../engine/vector.h"

using engine::Vec4;

namespace {

struct QwordPair {
    uint64_t first;
    uint64_t second;
};

struct ArrayOfPairs {
    const QwordPair *pairs;
};

struct FloatArrayAt0x28 {
    uint8_t unknown_0x0[0x28];
    const float *values;
};
static_assert(offsetof(FloatArrayAt0x28, values) == 0x28);

struct QwordPointerAt0x18 {
    uint8_t unknown_0x0[0x18];
    const uint64_t *value;
};
static_assert(offsetof(QwordPointerAt0x18, value) == 0x18);

struct DwordAt0x2c {
    uint8_t unknown_0x0[0x2c];
    uint32_t value;
};
static_assert(offsetof(DwordAt0x2c, value) == 0x2c);

struct VectorAt0x10 {
    uint8_t unknown_0x0[0x10];
    Vec4 value;
};
static_assert(offsetof(VectorAt0x10, value) == 0x10);

struct CountedEntries {
    uint8_t unknown_0x0[0xc];
    uint32_t count;
};
static_assert(offsetof(CountedEntries, count) == 0xc);

constexpr uint32_t entry_bytes = 16;
constexpr uint32_t header_bytes = 16; // a guess: a header before the entries

struct TwoQwordsAt0x10 {
    uint8_t unknown_0x0[0x10];
    uint64_t first;
    uint64_t second;
};
static_assert(offsetof(TwoQwordsAt0x10, first) == 0x10);
static_assert(offsetof(TwoQwordsAt0x10, second) == 0x18);

struct KindAt8 {
    uint8_t unknown_0x0[0x8];
    uint32_t kind;
};
static_assert(offsetof(KindAt8, kind) == 0x8);

constexpr uint32_t chosen_kind = 2;
constexpr int32_t no_value = -1;

struct VectorAndDestination {
    uint8_t unknown_0x0[0x8];
    Vec4 *destination;
    Vec4 value;
};
static_assert(offsetof(VectorAndDestination, destination) == 0x8);
static_assert(offsetof(VectorAndDestination, value) == 0x10);

struct WordAndDestination {
    uint8_t unknown_0x0[0x8];
    uint16_t *destination;
    uint16_t value;
};
static_assert(offsetof(WordAndDestination, destination) == 0x8);
static_assert(offsetof(WordAndDestination, value) == 0x10);

struct QwordAndDword {
    uint64_t qword;
    uint32_t dword;
};
static_assert(offsetof(QwordAndDword, dword) == 0x8);

struct CopiedQwordAndDword {
    uint8_t unknown_0x0[0x8];
    uint64_t qword;
    uint32_t dword;
};
static_assert(offsetof(CopiedQwordAndDword, qword) == 0x8);
static_assert(offsetof(CopiedQwordAndDword, dword) == 0x10);

struct QwordAt0x18 {
    uint8_t unknown_0x0[0x18];
    uint64_t value;
};
static_assert(offsetof(QwordAt0x18, value) == 0x18);

struct QwordAt0x10 {
    uint8_t unknown_0x0[0x10];
    uint64_t value;
};
static_assert(offsetof(QwordAt0x10, value) == 0x10);

struct DwordAt8 {
    uint8_t unknown_0x0[0x8];
    uint32_t value;
};
static_assert(offsetof(DwordAt8, value) == 0x8);

constexpr uint32_t all_bits = 0xffffffffu;

struct MergedBits {
    uint8_t unknown_0x0[0x8];
    uint32_t bits;
};
static_assert(offsetof(MergedBits, bits) == 0x8);

constexpr uint32_t kept_bits = 0xfcfffc3fu;
constexpr uint32_t high_shift = 28;

using HeldFunction = uint64_t (*)(void *first, uint64_t second);

struct FunctionAt8 {
    uint8_t unknown_0x0[0x8];
    HeldFunction function;
};
static_assert(offsetof(FunctionAt8, function) == 0x8);

} // namespace

extern "C" uint64_t bb_leaf_first_qword_of_signed_indexed_pair(const ArrayOfPairs *array, int32_t index)
{
    return array->pairs[index].first;
}

extern "C" float bb_leaf_float_at_signed_index_of_array_at_0x28(const FloatArrayAt0x28 *object, int32_t index)
{
    return object->values[index];
}

extern "C" uint64_t bb_leaf_reads_qword_through_pointer_at_0x18(const QwordPointerAt0x18 *object)
{
    return *object->value;
}

extern "C" uint32_t bb_leaf_dword_at_0x2c_of_nullable_object(const DwordAt0x2c *object)
{
    return object ? object->value : 0;
}

extern "C" Vec4 bb_leaf_returns_vector_at_0x10(const VectorAt0x10 *object)
{
    return object->value;
}

extern "C" uint32_t bb_leaf_count_at_0xc_times_16_plus_16(const CountedEntries *object)
{
    return object->count * entry_bytes + header_bytes;
}

extern "C" bool bb_leaf_qwords_at_0x10_and_0x18_differ(const TwoQwordsAt0x10 *object)
{
    return object->first != object->second;
}

extern "C" int32_t bb_leaf_second_argument_when_kind_at_8_is_two_or_minus_one(const KindAt8 *object, int32_t value)
{
    return object->kind == chosen_kind ? value : no_value;
}

extern "C" int32_t bb_leaf_second_argument_when_kind_at_8_below_two_or_minus_one(const KindAt8 *object,
                                                                                int32_t value)
{
    return object->kind < chosen_kind ? value : no_value;
}

extern "C" Vec4 *bb_leaf_copies_vector_returning_destination(Vec4 *destination, const Vec4 *source)
{
    *destination = *source;
    return destination;
}

extern "C" void bb_leaf_stores_vector_at_0x10_through_pointer_at_8(const VectorAndDestination *object)
{
    *object->destination = object->value;
}

extern "C" void bb_leaf_stores_word_at_0x10_through_pointer_at_8(const WordAndDestination *object)
{
    *object->destination = object->value;
}

extern "C" void bb_leaf_copies_qword_and_dword_to_8_and_0x10(CopiedQwordAndDword *object, const QwordAndDword *source)
{
    object->dword = source->dword;
    object->qword = source->qword;
}

extern "C" QwordAt0x10 *bb_leaf_copies_qword_at_0x18_of_second_to_0x10_returning_self(QwordAt0x10 *object,
                                                                                     const QwordAt0x18 *source)
{
    object->value = source->value;
    return object;
}

// The second argument is passed but not used.
extern "C" void bb_leaf_stores_dword_from_third_argument_at_8(DwordAt8 *object, const void *, const uint32_t *value)
{
    object->value = *value;
}

extern "C" void bb_leaf_stores_minus_one_in_first_dword(uint32_t *value)
{
    *value = all_bits;
}

extern "C" void bb_leaf_merges_bits_into_dword_at_8_under_mask(MergedBits *object, uint32_t bits)
{
    object->bits = (object->bits & kept_bits) | bits;
}

// The flag arrives as a byte in a 32-bit register (only its low byte is defined), and is 0 or 1.
extern "C" void bb_leaf_packs_flag_and_high_nibble_into_dword(uint32_t *packed, uint32_t flag, uint32_t high)
{
    uint32_t low = static_cast<uint8_t>(flag);
    *packed = low | (high << high_shift);
}

extern "C" uint64_t bb_leaf_tail_calls_function_at_8_with_second_and_third(const FunctionAt8 *object, void *first,
                                                                          uint64_t second)
{
    return object->function(first, second);
}
