// SPDX-License-Identifier: GPL-2.0-or-later
// Fixed-layout leaf families (symbols/families.csv): every member of each is the same bytes.
//
// Clears and stores: clears_fields_at_0_8_0x10_and_0x18, clears_bytes_at_0_and_1_and_qword_at_8,
// stores_two_qwords_at_0_and_8 and stores_qword_at_0_and_clears_qword_at_8 write fixed fields;
// sets_bit_1_of_dword_from_flag and sets_bit_0_of_dword_from_flag set one bit of a dword to a byte
// flag (0 or 1); advances_qword_pointer_at_0x18_returning_self moves a pointer on by one qword;
// copies_qword_through_pointer_at_0x18_of_second_to_0x10 copies a qword read through the second
// argument; claims_empty_pointer_slot stores a pointer only into an empty slot.
//
// Reads: dword_through_pointer_at_8_or_zero, qword_through_pointer_at_8_or_zero and
// missing_or_zero_dword_through_pointer_at_8 read through a pointer that may be null;
// difference_of_qwords_at_0xd0_and_0xc8_through_pointer_at_8 and qword_at_0x460_through_pointer_at_8
// read through one that may not; qword_at_8_or_0x10_nonzero tests two qwords;
// qword_count_of_range_at_0x10 counts the qwords in a range; tests_bit_in_dword_array_at_0x58
// reads one bit of a bit array kept as dwords.
//
// Calls: calls_own_slot_0xb0_returning_true calls a slot of the object's own table and returns
// true; calls_slot_0x48_of_object_at_0_if_present and
// forwards_part_at_8_to_slot_0x20_of_object_at_0x38_of_second call a slot of another object.
//
// The structs below are only what each family touches; the names come from how the values are
// used here, and what the records are is not traced.
#include <cstddef>
#include <cstdint>

#include "virtual_call.h"

namespace {

struct FourClearedFields {
    uint64_t first;
    uint32_t second;
    uint32_t unknown_0xc;
    uint64_t third;
    uint32_t fourth;
};
static_assert(offsetof(FourClearedFields, second) == 0x8);
static_assert(offsetof(FourClearedFields, third) == 0x10);
static_assert(offsetof(FourClearedFields, fourth) == 0x18);

struct TwoBytesAndQword {
    uint8_t first;
    uint8_t second;
    uint8_t unknown_0x2[0x6];
    uint64_t value;
};
static_assert(offsetof(TwoBytesAndQword, value) == 0x8);

struct QwordPair {
    uint64_t first;
    uint64_t second;
};
static_assert(offsetof(QwordPair, second) == 0x8);

constexpr uint32_t flag_bit_0 = 0;
constexpr uint32_t flag_bit_1 = 1;

// The flag arrives as a byte in a 32-bit register (only its low byte is defined), and is 0 or 1.
uint32_t with_flag_bit(uint32_t bits, uint32_t flag, uint32_t bit)
{
    uint32_t value = static_cast<uint8_t>(flag);
    return (bits & ~(1u << bit)) | (value << bit);
}

struct QwordCursor {
    uint8_t unknown_0x0[0x18];
    uint64_t *position;
};
static_assert(offsetof(QwordCursor, position) == 0x18);

struct CopiedQwordSource {
    uint8_t unknown_0x0[0x18];
    const uint64_t *value;
};
static_assert(offsetof(CopiedQwordSource, value) == 0x18);

struct CopiedQwordTarget {
    uint8_t unknown_0x0[0x10];
    uint64_t value;
};
static_assert(offsetof(CopiedQwordTarget, value) == 0x10);

struct PointerSlot {
    void *pointer;
};

struct DwordPointerHolder {
    uint8_t unknown_0x0[0x8];
    const uint32_t *value;
};
static_assert(offsetof(DwordPointerHolder, value) == 0x8);

struct QwordPointerHolder {
    uint8_t unknown_0x0[0x8];
    const uint64_t *value;
};
static_assert(offsetof(QwordPointerHolder, value) == 0x8);

struct QwordPairRecord {
    uint8_t unknown_0x0[0xc8];
    uint64_t start;
    uint64_t end;
};
static_assert(offsetof(QwordPairRecord, start) == 0xc8);
static_assert(offsetof(QwordPairRecord, end) == 0xd0);

struct QwordPairHolder {
    uint8_t unknown_0x0[0x8];
    const QwordPairRecord *record;
};
static_assert(offsetof(QwordPairHolder, record) == 0x8);

struct FarQwordRecord {
    uint8_t unknown_0x0[0x460];
    uint64_t value;
};
static_assert(offsetof(FarQwordRecord, value) == 0x460);

struct FarQwordHolder {
    uint8_t unknown_0x0[0x8];
    const FarQwordRecord *record;
};
static_assert(offsetof(FarQwordHolder, record) == 0x8);

struct TwoQwordsAt8 {
    uint8_t unknown_0x0[0x8];
    uint64_t first;
    uint64_t second;
};
static_assert(offsetof(TwoQwordsAt8, first) == 0x8);
static_assert(offsetof(TwoQwordsAt8, second) == 0x10);

struct QwordRange {
    uint8_t unknown_0x0[0x10];
    const uint64_t *begin;
    const uint64_t *end;
};
static_assert(offsetof(QwordRange, begin) == 0x10);
static_assert(offsetof(QwordRange, end) == 0x18);

struct BitArrayHolder {
    uint8_t unknown_0x0[0x58];
    const uint32_t *words;
};
static_assert(offsetof(BitArrayHolder, words) == 0x58);

constexpr uint32_t bits_per_word = 32;
constexpr uint32_t word_index_shift = 5; // log2(bits_per_word)

struct OwnerOfHeldObject {
    void *object;
};

struct HandlerSource {
    uint8_t unknown_0x0[0x38];
    void *handler;
};
static_assert(offsetof(HandlerSource, handler) == 0x38);

struct PartOwner {
    uint8_t unknown_0x0[0x8];
    uint64_t part; // only its address is used
};
static_assert(offsetof(PartOwner, part) == 0x8);

constexpr std::size_t self_called_slot = 0xb0;
constexpr std::size_t held_slot = 0x48;
constexpr std::size_t part_slot = 0x20;
using SelfMethod = void (*)(void *object);
using HeldMethod = void (*)(void *object);
using PartMethod = uint64_t (*)(void *handler, void *part);

} // namespace

extern "C" void bb_leaf_clears_fields_at_0_8_0x10_and_0x18(FourClearedFields *fields)
{
    fields->first = 0;
    fields->second = 0;
    fields->third = 0;
    fields->fourth = 0;
}

extern "C" void bb_leaf_clears_bytes_at_0_and_1_and_qword_at_8(TwoBytesAndQword *fields)
{
    fields->first = 0;
    fields->second = 0;
    fields->value = 0;
}

extern "C" void bb_leaf_stores_two_qwords_at_0_and_8(QwordPair *pair, uint64_t first, uint64_t second)
{
    pair->first = first;
    pair->second = second;
}

extern "C" void bb_leaf_stores_qword_at_0_and_clears_qword_at_8(QwordPair *pair, uint64_t first)
{
    pair->first = first;
    pair->second = 0;
}

extern "C" void bb_leaf_sets_bit_1_of_dword_from_flag(uint32_t *bits, uint32_t flag)
{
    *bits = with_flag_bit(*bits, flag, flag_bit_1);
}

extern "C" void bb_leaf_sets_bit_0_of_dword_from_flag(uint32_t *bits, uint32_t flag)
{
    *bits = with_flag_bit(*bits, flag, flag_bit_0);
}

// Stepped as an address, so a position that is null or past its array still moves (and wraps) as
// in the original.
extern "C" QwordCursor *bb_leaf_advances_qword_pointer_at_0x18_returning_self(QwordCursor *cursor)
{
    uintptr_t position = reinterpret_cast<uintptr_t>(cursor->position) + sizeof(uint64_t);
    cursor->position = reinterpret_cast<uint64_t *>(position);
    return cursor;
}

extern "C" CopiedQwordTarget *bb_leaf_copies_qword_through_pointer_at_0x18_of_second_to_0x10(
    CopiedQwordTarget *target, const CopiedQwordSource *source)
{
    target->value = *source->value;
    return target;
}

extern "C" bool bb_leaf_claims_empty_pointer_slot(PointerSlot *slot, void *pointer)
{
    if (slot->pointer)
        return false;
    slot->pointer = pointer;
    return true;
}

extern "C" uint32_t bb_leaf_dword_through_pointer_at_8_or_zero(const DwordPointerHolder *holder)
{
    if (holder->value)
        return *holder->value;
    return 0;
}

extern "C" uint64_t bb_leaf_qword_through_pointer_at_8_or_zero(const QwordPointerHolder *holder)
{
    const uint64_t *value = holder->value;
    return value ? *value : 0;
}

extern "C" bool bb_leaf_missing_or_zero_dword_through_pointer_at_8(const DwordPointerHolder *holder)
{
    return !holder->value || *holder->value == 0;
}

extern "C" uint64_t bb_leaf_difference_of_qwords_at_0xd0_and_0xc8_through_pointer_at_8(const QwordPairHolder *holder)
{
    return holder->record->end - holder->record->start;
}

extern "C" uint64_t bb_leaf_qword_at_0x460_through_pointer_at_8(const FarQwordHolder *holder)
{
    return holder->record->value;
}

extern "C" bool bb_leaf_qword_at_8_or_0x10_nonzero(const TwoQwordsAt8 *pair)
{
    return pair->first != 0 || pair->second != 0;
}

// The byte distance as an unsigned number, so an end before the begin wraps as in the original.
extern "C" uint64_t bb_leaf_qword_count_of_range_at_0x10(const QwordRange *range)
{
    uint64_t distance = reinterpret_cast<uintptr_t>(range->end) - reinterpret_cast<uintptr_t>(range->begin);
    return distance / sizeof(uint64_t);
}

extern "C" bool bb_leaf_tests_bit_in_dword_array_at_0x58(const BitArrayHolder *holder, uint32_t index)
{
    return (holder->words[index >> word_index_shift] >> (index % bits_per_word)) & 1;
}

extern "C" bool bb_leaf_calls_own_slot_0xb0_returning_true(void *object)
{
    virtual_function<self_called_slot, SelfMethod>(object)(object);
    return true;
}

extern "C" void bb_leaf_calls_slot_0x48_of_object_at_0_if_present(const OwnerOfHeldObject *owner)
{
    void *object = owner->object;
    if (object)
        virtual_function<held_slot, HeldMethod>(object)(object);
}

extern "C" uint64_t bb_leaf_forwards_part_at_8_to_slot_0x20_of_object_at_0x38_of_second(PartOwner *owner,
                                                                                       const HandlerSource *source)
{
    void *handler = source->handler;
    return virtual_function<part_slot, PartMethod>(handler)(handler, &owner->part);
}
