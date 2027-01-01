// SPDX-License-Identifier: GPL-2.0-or-later
// Small fixed-layout leaf families (symbols/families.csv): every member of each is the same bytes.
// Most read or write a few fields of a record or compare two of them; is_zero_or_power_of_two
// tests its argument alone and clears_qword_and_dword_outputs writes through two output pointers.
// The structs below are only what each family touches; the field names come from how the
// values are used here, and what the records are is not traced.
//
// sizes_list_at_0x18_counting_calls counts the call through its second argument and returns the
// size of a list of count entries (8 bytes each plus 4, wrapping), as the batch 30 list sizes do.
// stores_two_words_and_dword_returning_true stores the 32-bit value first, then the two 16-bit
// ones. advances_state_when_nothing_pending is the second half of advances_state_unless_blocked
// (game/leaf/versioned_and_chained.cpp) on the same layout.
#include <cstddef>
#include <cstdint>

namespace {

constexpr uint32_t list_header_bytes = 4;
constexpr uint32_t bytes_per_entry = 8;
constexpr uint32_t low_31_bits = 0x7fffffff;

struct CountedList {
    uint8_t unknown_0x0[0x18];
    int32_t count;
};
static_assert(offsetof(CountedList, count) == 0x18);

struct TwoWordsAndDword {
    uint8_t unknown_0x0[0x8];
    uint16_t first;
    uint16_t second;
    uint32_t third;
};
static_assert(offsetof(TwoWordsAndDword, first) == 0x8);
static_assert(offsetof(TwoWordsAndDword, second) == 0xa);
static_assert(offsetof(TwoWordsAndDword, third) == 0xc);

struct MinusTwoRecord {
    uint8_t unknown_0x0[0x10];
    int32_t value;
};
static_assert(offsetof(MinusTwoRecord, value) == 0x10);

constexpr int32_t stored_minus_two = -2;

struct ValueAt0xc {
    uint8_t unknown_0x0[0xc];
    uint32_t value;
};
static_assert(offsetof(ValueAt0xc, value) == 0xc);

struct QwordAt0x98 {
    uint8_t unknown_0x0[0x98];
    uint64_t value;
};
static_assert(offsetof(QwordAt0x98, value) == 0x98);

struct DwordAt8 {
    uint8_t unknown_0x0[0x8];
    uint32_t value;
};
static_assert(offsetof(DwordAt8, value) == 0x8);

struct TwoQwords {
    uint8_t unknown_0x0[0x18];
    uint64_t first;
    uint8_t unknown_0x20[0x10];
    uint64_t second;
};
static_assert(offsetof(TwoQwords, first) == 0x18);
static_assert(offsetof(TwoQwords, second) == 0x30);

struct TwoStoredQwords {
    uint8_t unknown_0x0[0x8];
    uint64_t first;
    uint64_t second;
};
static_assert(offsetof(TwoStoredQwords, first) == 0x8);
static_assert(offsetof(TwoStoredQwords, second) == 0x10);

struct TwoAndZero {
    uint32_t first;
    uint8_t unknown_0x4[0x4];
    uint32_t at_8;
};
static_assert(offsetof(TwoAndZero, at_8) == 0x8);

constexpr uint32_t stored_at_8 = 2;

struct DwordAndQword {
    uint8_t unknown_0x0[0x28];
    uint32_t dword;
    uint8_t unknown_0x2c[0x4];
    uint64_t qword;
};
static_assert(offsetof(DwordAndQword, dword) == 0x28);
static_assert(offsetof(DwordAndQword, qword) == 0x30);

struct CopySource {
    uint8_t unknown_0x0[0x38];
    uint64_t value;
};
static_assert(offsetof(CopySource, value) == 0x38);

struct CopyOwner {
    uint8_t unknown_0x0[0x50];
    const CopySource *source;
    uint8_t unknown_0x58[0x60];
    uint64_t value;
};
static_assert(offsetof(CopyOwner, source) == 0x50);
static_assert(offsetof(CopyOwner, value) == 0xb8);

struct QwordPair {
    uint64_t first;
    uint64_t second;
};
static_assert(sizeof(QwordPair) == 0x10);

struct ArrayOfPairs {
    QwordPair *pairs;
};

struct PendingAdvance {
    uint8_t unknown_0x0[0xc];
    uint32_t state;
    uint8_t unknown_0x10[0x8];
    bool advanced;
    uint8_t unknown_0x19[0xf];
    void *pending;
};
static_assert(offsetof(PendingAdvance, state) == 0xc);
static_assert(offsetof(PendingAdvance, advanced) == 0x18);
static_assert(offsetof(PendingAdvance, pending) == 0x28);

struct OwnerOfDwordArray {
    uint8_t unknown_0x0[0x18];
    uint32_t *entries;
};
static_assert(offsetof(OwnerOfDwordArray, entries) == 0x18);

struct DwordPair {
    int32_t first;
    int32_t second;
};

} // namespace

extern "C" uint32_t bb_leaf_sizes_list_at_0x18_counting_calls(const CountedList *list, uint32_t *calls)
{
    ++*calls;
    return list->count * bytes_per_entry + list_header_bytes;
}

extern "C" bool bb_leaf_stores_two_words_and_dword_returning_true(TwoWordsAndDword *record, uint16_t first,
                                                                  uint16_t second, uint32_t third)
{
    record->third = third;
    record->first = first;
    record->second = second;
    return true;
}

extern "C" int32_t bb_leaf_stores_minus_two_at_0x10_returning_zero(MinusTwoRecord *record)
{
    record->value = stored_minus_two;
    return 0;
}

extern "C" uint32_t bb_leaf_next_31_bit_value_after_dword_at_0xc(const ValueAt0xc *record)
{
    return (record->value + 1) & low_31_bits;
}

extern "C" bool bb_leaf_qword_at_0x98_above_one(const QwordAt0x98 *record)
{
    return record->value > 1;
}

extern "C" uint32_t bb_leaf_low_31_bits_of_dword_at_8(const DwordAt8 *record)
{
    return record->value & low_31_bits;
}

extern "C" bool bb_leaf_qwords_at_0x18_and_0x30_differ(const TwoQwords *record)
{
    return record->first != record->second;
}

extern "C" int32_t bb_leaf_is_zero_or_power_of_two(uint32_t value)
{
    return (value & (value - 1)) == 0;
}

extern "C" bool bb_leaf_stores_qwords_at_8_and_0x10_returning_true(TwoStoredQwords *record, uint64_t first,
                                                                   uint64_t second)
{
    record->first = first;
    record->second = second;
    return true;
}

extern "C" void bb_leaf_clears_qword_and_dword_outputs(const void *self, uint64_t *first, uint32_t *second)
{
    (void)self;
    *first = 0;
    *second = 0;
}

extern "C" TwoAndZero *bb_leaf_stores_two_at_8_and_clears_first_returning_self(TwoAndZero *record)
{
    record->at_8 = stored_at_8;
    record->first = 0;
    return record;
}

extern "C" void bb_leaf_clears_dword_at_0x28_and_qword_at_0x30(DwordAndQword *record)
{
    record->dword = 0;
    record->qword = 0;
}

extern "C" void bb_leaf_copies_qword_0x38_of_pointer_at_0x50_to_0xb8(CopyOwner *owner)
{
    owner->value = owner->source->value;
}

extern "C" uint64_t bb_leaf_second_qword_of_signed_indexed_pair(const ArrayOfPairs *array, int32_t index)
{
    return array->pairs[index].second;
}

extern "C" void bb_leaf_sets_second_qword_of_signed_indexed_pair(ArrayOfPairs *array, int32_t index, uint64_t value)
{
    array->pairs[index].second = value;
}

extern "C" void bb_leaf_advances_state_when_nothing_pending(PendingAdvance *state)
{
    if (!state->pending) {
        state->state++;
        state->advanced = true;
    }
}

extern "C" void bb_leaf_copies_entry_in_dword_array_at_0x18(OwnerOfDwordArray *owner, uint32_t to, uint32_t from)
{
    uint32_t *entries = owner->entries;
    if (entries)
        entries[to] = entries[from];
}

extern "C" bool bb_leaf_dword_pairs_equal(const DwordPair *left, const DwordPair *right)
{
    return left->first == right->first && left->second == right->second;
}
