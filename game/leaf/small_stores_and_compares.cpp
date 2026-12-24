// SPDX-License-Identifier: GPL-2.0-or-later
// Fixed-layout leaf families (symbols/families.csv): every member of each is the same bytes.
//
// Clears and stores: clears_qword_at_0_and_dword_at_8, clears_qwords_at_8_and_0_returning_self,
// clears_qword_at_third_returning_zero and clears_byte_at_0x7c_returning_true clear fixed fields;
// stores_qword_and_dword_at_0_and_8, stores_two_dwords_at_0_and_4,
// stores_byte_at_signed_index_of_array_at_0x10, stores_byte_at_0x10_through_pointer_at_8,
// copies_dword_at_0x80_to_second and copies_dword_through_third_to_0x10_of_second store values
// given or read elsewhere; counts_up_dword_at_0xc_and_sets_byte_at_0x18 counts and marks;
// sets_bit_27_of_dword_from_flag and sets_bit_29_of_dword_from_flag set one bit to a byte flag.
//
// Reads and tests: qword_count_of_range_at_0x18 counts the qwords in a range; qword_at_0_nonzero,
// qwords_at_0_equal, signed_dword_below_other, dword_at_4_below_other_unsigned and
// low_bit_of_dword_at_0x100_of_second test fields; address_of_word_at_signed_index gives an
// entry's address; text_at_0x18_inline_below_capacity_8 gives the text of a small-buffer string,
// kept inline while the capacity is below 8 and on the heap from then on.
//
// Calls: calls_own_slot_8_if_present calls a slot of the object's own table if there is an
// object; passes_zero_to_slot_8_of_object_at_0x100_of_pointer_at_8 calls a slot of an object kept
// inside another record, with 0.
//
// The structs below are only what each family touches; the names come from how the values are
// used here, and what the records are is not traced.
#include <cstddef>
#include <cstdint>

#include "virtual_call.h"

namespace {

struct QwordRange {
    uint8_t unknown_0x0[0x18];
    const uint64_t *begin;
    const uint64_t *end;
};
static_assert(offsetof(QwordRange, begin) == 0x18);
static_assert(offsetof(QwordRange, end) == 0x20);

struct PointerAt0 {
    const void *pointer;
};

struct QwordAndDword {
    uint64_t qword;
    uint32_t dword;
};
static_assert(offsetof(QwordAndDword, dword) == 0x8);

struct QwordPair {
    uint64_t first;
    uint64_t second;
};
static_assert(offsetof(QwordPair, second) == 0x8);

constexpr uint32_t flag_bit_27 = 27;
constexpr uint32_t flag_bit_29 = 29;

// The flag arrives as a byte in a 32-bit register (only its low byte is defined), and is 0 or 1.
uint32_t with_flag_bit(uint32_t bits, uint32_t flag, uint32_t bit)
{
    uint32_t value = static_cast<uint8_t>(flag);
    return (bits & ~(1u << bit)) | (value << bit);
}

constexpr uint64_t inline_capacity = 8;

// A string of 16-bit characters whose text sits in the object while it fits, else on the heap;
// the capacity says which member of the union holds it.
struct SmallBufferText {
    uint8_t unknown_0x0[0x18];
    union {
        uint16_t text[inline_capacity];
        const uint16_t *heap;
    } storage;
    uint64_t size;
    uint64_t capacity;
};
static_assert(offsetof(SmallBufferText, storage) == 0x18);
static_assert(offsetof(SmallBufferText, size) == 0x28);
static_assert(offsetof(SmallBufferText, capacity) == 0x30);

struct DwordAt0x80 {
    uint8_t unknown_0x0[0x80];
    uint32_t value;
};
static_assert(offsetof(DwordAt0x80, value) == 0x80);

constexpr std::size_t own_called_slot = 0x8;
using OwnMethod = void (*)(void *object);

struct ByteArrayAt0x10 {
    uint8_t unknown_0x0[0x10];
    uint8_t *bytes;
};
static_assert(offsetof(ByteArrayAt0x10, bytes) == 0x10);

struct CountedAndMarked {
    uint8_t unknown_0x0[0xc];
    uint32_t count;
    uint8_t unknown_0x10[0x8];
    bool marked;
};
static_assert(offsetof(CountedAndMarked, count) == 0xc);
static_assert(offsetof(CountedAndMarked, marked) == 0x18);

struct DwordPair {
    uint32_t first;
    uint32_t second;
};
static_assert(offsetof(DwordPair, second) == 0x4);

constexpr uint32_t low_bit = 1;

struct DwordAt0x100 {
    uint8_t unknown_0x0[0x100];
    uint32_t bits;
};
static_assert(offsetof(DwordAt0x100, bits) == 0x100);

struct DwordAt4 {
    uint32_t unknown_0x0;
    uint32_t value;
};
static_assert(offsetof(DwordAt4, value) == 0x4);

struct ByteAndDestination {
    uint8_t unknown_0x0[0x8];
    uint8_t *destination;
    uint8_t value;
};
static_assert(offsetof(ByteAndDestination, destination) == 0x8);
static_assert(offsetof(ByteAndDestination, value) == 0x10);

struct DwordPointerAt0x18 {
    uint8_t unknown_0x0[0x18];
    const uint32_t *value;
};
static_assert(offsetof(DwordPointerAt0x18, value) == 0x18);

struct DwordAt0x10 {
    uint8_t unknown_0x0[0x10];
    uint32_t value;
};
static_assert(offsetof(DwordAt0x10, value) == 0x10);

struct WordArray {
    uint16_t *words;
};

struct ByteAt0x7c {
    uint8_t unknown_0x0[0x7c];
    bool flag;
};
static_assert(offsetof(ByteAt0x7c, flag) == 0x7c);

// An object with its own table, kept inside a record rather than pointed at.
struct EmbeddedObject {
    const void *virtual_table;
};

struct RecordWithObject {
    uint8_t unknown_0x0[0x100];
    EmbeddedObject object;
};
static_assert(offsetof(RecordWithObject, object) == 0x100);

struct OwnerOfRecord {
    uint8_t unknown_0x0[0x8];
    RecordWithObject *record;
};
static_assert(offsetof(OwnerOfRecord, record) == 0x8);

constexpr std::size_t embedded_slot = 0x8;
using EmbeddedMethod = void (*)(EmbeddedObject *object, uint32_t value);

} // namespace

// The byte distance as an unsigned number, so an end before the begin wraps as in the original.
extern "C" uint64_t bb_leaf_qword_count_of_range_at_0x18(const QwordRange *range)
{
    uint64_t distance = reinterpret_cast<uintptr_t>(range->end) - reinterpret_cast<uintptr_t>(range->begin);
    return distance / sizeof(uint64_t);
}

extern "C" bool bb_leaf_qword_at_0_nonzero(const PointerAt0 *object)
{
    return object->pointer != nullptr;
}

extern "C" void bb_leaf_clears_qword_at_0_and_dword_at_8(QwordAndDword *object)
{
    object->qword = 0;
    object->dword = 0;
}

extern "C" QwordPair *bb_leaf_clears_qwords_at_8_and_0_returning_self(QwordPair *pair)
{
    pair->second = 0;
    pair->first = 0;
    return pair;
}

extern "C" void bb_leaf_sets_bit_27_of_dword_from_flag(uint32_t *bits, uint32_t flag)
{
    *bits = with_flag_bit(*bits, flag, flag_bit_27);
}

extern "C" void bb_leaf_sets_bit_29_of_dword_from_flag(uint32_t *bits, uint32_t flag)
{
    *bits = with_flag_bit(*bits, flag, flag_bit_29);
}

extern "C" const uint16_t *bb_leaf_text_at_0x18_inline_below_capacity_8(const SmallBufferText *string)
{
    return string->capacity >= inline_capacity ? string->storage.heap : string->storage.text;
}

extern "C" void bb_leaf_copies_dword_at_0x80_to_second(const DwordAt0x80 *object, uint32_t *out)
{
    *out = object->value;
}

extern "C" void bb_leaf_calls_own_slot_8_if_present(void *object)
{
    if (object)
        virtual_function<own_called_slot, OwnMethod>(object)(object);
}

extern "C" void bb_leaf_stores_qword_and_dword_at_0_and_8(QwordAndDword *object, uint64_t qword, uint32_t dword)
{
    object->qword = qword;
    object->dword = dword;
}

extern "C" void bb_leaf_stores_byte_at_signed_index_of_array_at_0x10(ByteArrayAt0x10 *object, int32_t index,
                                                                     uint8_t value)
{
    object->bytes[index] = value;
}

extern "C" void bb_leaf_counts_up_dword_at_0xc_and_sets_byte_at_0x18(CountedAndMarked *object)
{
    object->count++;
    object->marked = true;
}

extern "C" bool bb_leaf_signed_dword_below_other(const int32_t *first, const int32_t *second)
{
    return *first < *second;
}

extern "C" void bb_leaf_stores_two_dwords_at_0_and_4(DwordPair *pair, uint32_t first, uint32_t second)
{
    pair->first = first;
    pair->second = second;
}

// The first argument is passed but not used.
extern "C" uint32_t bb_leaf_low_bit_of_dword_at_0x100_of_second(const void *, const DwordAt0x100 *object)
{
    return object->bits & low_bit;
}

extern "C" bool bb_leaf_dword_at_4_below_other_unsigned(const DwordAt4 *first, const DwordAt4 *second)
{
    return first->value < second->value;
}

extern "C" void bb_leaf_stores_byte_at_0x10_through_pointer_at_8(const ByteAndDestination *object)
{
    *object->destination = object->value;
}

// The first two arguments are passed but not used.
extern "C" uint32_t bb_leaf_clears_qword_at_third_returning_zero(const void *, const void *, uint64_t *out)
{
    *out = 0;
    return 0;
}

// The first argument is passed but not used.
extern "C" void bb_leaf_copies_dword_through_third_to_0x10_of_second(const void *, DwordAt0x10 *object,
                                                                     const DwordPointerAt0x18 *source)
{
    object->value = *source->value;
}

extern "C" bool bb_leaf_qwords_at_0_equal(const uint64_t *first, const uint64_t *second)
{
    return *first == *second;
}

extern "C" uint16_t *bb_leaf_address_of_word_at_signed_index(const WordArray *array, int32_t index)
{
    return &array->words[index];
}

extern "C" bool bb_leaf_clears_byte_at_0x7c_returning_true(ByteAt0x7c *object)
{
    object->flag = false;
    return true;
}

extern "C" void bb_leaf_passes_zero_to_slot_8_of_object_at_0x100_of_pointer_at_8(const OwnerOfRecord *owner)
{
    EmbeddedObject *object = &owner->record->object;
    virtual_function<embedded_slot, EmbeddedMethod>(object)(object, 0);
}
