// SPDX-License-Identifier: GPL-2.0-or-later
// Fixed-layout leaf families (symbols/families.csv): every member of each is the same bytes.
//
// Tests: low_dword_of_second_at_most_dword_at_0xc compares a value's low 32 bits with a limit;
// flags_of_floats_at_8_and_0xc_or_0xc_when_unequal gives flags of a float pair;
// count_at_0xa8_positive_clearing_first_and_giving_count hands out a positive count.
//
// Record fills: the clears_* families reset small records, one with the smallest int32 and int64
// as its lowest-so-far values; stores_float_at_0x14_and_source_float_at_0x20_resetting_unless_positive
// stores a value and an amount and resets both when the amount is not positive;
// stores_byte_0x13e_and_tests_of_byte_0x13d_and_bit_9_of_word_0x158 summarises a source;
// fills_12_byte_entries_with_minus_one_and_two_zeros resets a run of entries.
//
// Entries: the *_entry_* and entry_with_* families find an entry by index (checked against a
// count) or by key (in an array, a begin/end range, or a range of pointers);
// qword_at_0x130_of_object_at_8_else_0x108_of_object_at_0x10 reads the first of two held objects
// there is; block_at_slot_0x68_of_entry_in_object_at_8 finds the block an entry's slot names.
//
// Where a destination may overlap its source the reads and writes keep the originals' order. The
// structs below are only what each family touches; the names come from how the values are used
// here, and what the records are is not traced.
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <limits>

namespace {

// Tests.
struct SignedLimit {
    uint8_t unknown_0x0[0xc];
    int32_t limit;
};
static_assert(offsetof(SignedLimit, limit) == 0xc);

constexpr uint32_t unequal_flags = 0xc;
constexpr unsigned nonzero_shift = 2;

struct FloatPair {
    uint8_t unknown_0x0[0x8];
    float first;
    float second;
};
static_assert(offsetof(FloatPair, second) == 0xc);

struct CountedObject {
    uint8_t unknown_0x0[0xa8];
    int32_t count;
};
static_assert(offsetof(CountedObject, count) == 0xa8);

// Record fills.
struct MinimumRecord {
    uint64_t first;
    uint32_t second;
    int32_t lowest;
    uint64_t third;
    int64_t lowest_wide;
};
static_assert(offsetof(MinimumRecord, lowest_wide) == 0x18);

struct FourQwords {
    uint64_t first;
    uint64_t second;
    uint64_t third;
    uint64_t fourth;
};
static_assert(offsetof(FourQwords, fourth) == 0x18);

struct FloatSource {
    uint8_t unknown_0x0[0x8];
    float amount;
};
static_assert(offsetof(FloatSource, amount) == 0x8);

struct FloatTarget {
    uint8_t unknown_0x0[0x10];
    float start;
    float value;
    uint8_t unknown_0x18[0x8];
    float amount;
};
static_assert(offsetof(FloatTarget, amount) == 0x20);

constexpr uint8_t wanted_mode = 2;
constexpr unsigned flag_bit = 9;

struct ModeSource {
    uint8_t unknown_0x0[0x13d];
    uint8_t mode;
    uint8_t kind;
    uint8_t unknown_0x13f[0x19];
    uint16_t flags;
};
static_assert(offsetof(ModeSource, flags) == 0x158);

struct ModeSummary {
    uint32_t kind;
    uint8_t mode_two;
    uint8_t flag;
};
static_assert(offsetof(ModeSummary, flag) == 0x5);

constexpr int32_t no_identifier = -1;

struct IdentifiedEntry {
    int32_t identifier;
    int32_t first;
    int32_t second;
};
static_assert(sizeof(IdentifiedEntry) == 0xc);

// Entries.
struct FirstSource {
    uint8_t unknown_0x0[0x130];
    uint64_t value;
};
static_assert(offsetof(FirstSource, value) == 0x130);

struct SecondSource {
    uint8_t unknown_0x0[0x108];
    uint64_t value;
};
static_assert(offsetof(SecondSource, value) == 0x108);

struct TwoSources {
    uint8_t unknown_0x0[0x8];
    const FirstSource *first;
    const SecondSource *second;
};
static_assert(offsetof(TwoSources, second) == 0x10);

struct ValuedEntry {
    uint8_t unknown_0x0[0xc8];
    uint64_t value;
    uint8_t unknown_0xd0[0x8];
};
static_assert(sizeof(ValuedEntry) == 0xd8);

struct ValuedEntries {
    uint8_t unknown_0x0[0x20];
    int32_t count;
    uint32_t unknown_0x24;
    const ValuedEntry *entries;
};
static_assert(offsetof(ValuedEntries, entries) == 0x28);

struct LargeEntry {
    uint8_t unknown_0x0[0x140];
};
static_assert(sizeof(LargeEntry) == 0x140);

struct LargeEntries {
    uint8_t unknown_0x0[0x90];
    LargeEntry *entries;
    int32_t count;
};
static_assert(offsetof(LargeEntries, count) == 0x98);

struct KeyedEntry {
    int32_t key;
    uint8_t unknown_0x4[0x14];
};
static_assert(sizeof(KeyedEntry) == 0x18);

struct KeyedEntries {
    uint8_t unknown_0x0[0x38];
    KeyedEntry *begin;
    KeyedEntry *end;
};
static_assert(offsetof(KeyedEntries, end) == 0x40);

struct KeyedObject {
    uint64_t unknown_0x0;
    uint64_t key;
};
static_assert(offsetof(KeyedObject, key) == 0x8);

struct KeyedObjects {
    uint8_t unknown_0x0[0x18];
    KeyedObject **begin;
    KeyedObject **end;
};
static_assert(offsetof(KeyedObjects, end) == 0x20);

// A record whose first dword is its key, Size bytes in all.
template <std::size_t Size>
struct KeyedRecord {
    int32_t key;
    uint8_t unknown_0x4[Size - sizeof(int32_t)];
};

constexpr std::size_t small_record = 0x8;
constexpr std::size_t medium_record = 0x18;
constexpr std::size_t large_record = 0x78;
using SmallKeyedRecord = KeyedRecord<small_record>;
using MediumKeyedRecord = KeyedRecord<medium_record>;
using LargeKeyedRecord = KeyedRecord<large_record>;
static_assert(sizeof(LargeKeyedRecord) == 0x78);

// The first of COUNT records (a 32-bit index) whose key matches, or null.
template <typename Record>
Record *record_with_key(Record *records, uint64_t count, int32_t key)
{
    for (uint32_t index = 0; index < count; ++index)
        if (records[index].key == key)
            return &records[index];
    return nullptr;
}

struct Block {
    uint8_t unknown_0x0[0x80];
};

struct SlottedEntry {
    uint8_t unknown_0x0[0x68];
    int32_t slot;
    uint8_t unknown_0x6c[0x24];
};
static_assert(sizeof(SlottedEntry) == 0x90);

struct BlockOwner {
    uint8_t unknown_0x0[0x20];
    const SlottedEntry *entries;
    uint8_t unknown_0x28[0xb8];
    Block *blocks;
};
static_assert(offsetof(BlockOwner, blocks) == 0xe0);

struct BlockOwnerHolder {
    uint8_t unknown_0x0[0x8];
    const BlockOwner *owner;
};
static_assert(offsetof(BlockOwnerHolder, owner) == 0x8);

}  // namespace

extern "C" bool bb_leaf_low_dword_of_second_at_most_dword_at_0xc(const SignedLimit *object, int64_t value)
{
    return static_cast<int32_t>(value) <= object->limit;
}

extern "C" void bb_leaf_clears_record_with_minimums_at_0xc_and_0x18(MinimumRecord *record)
{
    record->first = 0;
    record->second = 0;
    record->lowest = std::numeric_limits<int32_t>::min();
    record->third = 0;
    record->lowest_wide = std::numeric_limits<int64_t>::min();
}

extern "C" void bb_leaf_clears_four_qwords_then_stores_second_twice_and_third(FourQwords *record, uint64_t value, uint32_t count)
{
    record->fourth = 0;
    record->third = 0;
    record->second = 0;
    record->first = 0;
    record->third = value;
    record->second = value;
    // The count goes in the low dword of the fourth qword, leaving its high dword cleared.
    std::memcpy(&record->fourth, &count, sizeof count);
}

// The source may lie inside the target: its amount is read after the value is stored.
extern "C" void bb_leaf_stores_float_at_0x14_and_source_float_at_0x20_resetting_unless_positive(FloatTarget *target, float value,
                                                                                                 const FloatSource *source)
{
    target->value = value;
    const float amount = source->amount;
    target->amount = amount;
    if (amount <= 0.0f) {
        target->start = value;
        target->amount = 0.0f;
    }
}

extern "C" uint64_t bb_leaf_qword_at_0x130_of_object_at_8_else_0x108_of_object_at_0x10(const TwoSources *sources)
{
    if (sources->first != nullptr)
        return sources->first->value;
    if (sources->second != nullptr)
        return sources->second->value;
    return 0;
}

// The summary may lie inside the source: each field is read just before the one it gives is stored.
extern "C" void bb_leaf_stores_byte_0x13e_and_tests_of_byte_0x13d_and_bit_9_of_word_0x158(ModeSummary *summary,
                                                                                         const ModeSource *source)
{
    const uint32_t kind = source->kind;
    std::memcpy(&summary->kind, &kind, sizeof kind);
    uint8_t mode;
    std::memcpy(&mode, &source->mode, sizeof mode);
    const uint8_t mode_two = mode == wanted_mode;
    std::memcpy(&summary->mode_two, &mode_two, sizeof mode_two);
    uint16_t flags;
    std::memcpy(&flags, &source->flags, sizeof flags);
    const uint8_t flag = (flags >> flag_bit) & 1;
    std::memcpy(&summary->flag, &flag, sizeof flag);
}

extern "C" uint64_t bb_leaf_qword_at_0xc8_of_entry_in_0xd8_byte_array_at_0x28_or_zero(const ValuedEntries *array, int32_t index)
{
    if (index < 0 || index >= array->count)
        return 0;
    return array->entries[index].value;
}

extern "C" LargeEntry *bb_leaf_address_of_entry_in_0x140_byte_array_at_0x90_or_null(LargeEntries *array, int32_t index)
{
    if (index < 0 || index >= array->count)
        return nullptr;
    return &array->entries[index];
}

extern "C" void bb_leaf_fills_12_byte_entries_with_minus_one_and_two_zeros(void *unused, IdentifiedEntry *entries, uint32_t count)
{
    (void)unused;
    for (uint32_t index = 0; index < count; ++index) {
        entries[index].identifier = no_identifier;
        entries[index].first = 0;
        entries[index].second = 0;
    }
}

extern "C" uint32_t bb_leaf_flags_of_floats_at_8_and_0xc_or_0xc_when_unequal(const FloatPair *pair)
{
    if (pair->first == pair->second)
        return static_cast<uint32_t>(pair->first != 0.0f) << nonzero_shift;
    return unequal_flags;
}

// The first output may be the object itself: the count is read again after it is cleared.
extern "C" bool bb_leaf_count_at_0xa8_positive_clearing_first_and_giving_count(const CountedObject *object, void *first,
                                                                               int64_t *count)
{
    if (object->count <= 0)
        return false;
    std::memset(first, 0, sizeof(uint64_t));
    if (count != nullptr) {
        int32_t current;
        std::memcpy(&current, &object->count, sizeof current);
        *count = current;
    }
    return true;
}

extern "C" KeyedEntry *bb_leaf_entry_with_dword_key_in_0x18_byte_entries_at_0x38_or_null(KeyedEntries *entries, int32_t key)
{
    for (KeyedEntry *entry = entries->begin; entry != entries->end; ++entry)
        if (entry->key == key)
            return entry;
    return nullptr;
}

extern "C" KeyedObject *bb_leaf_entry_with_qword_at_8_matching_in_pointers_at_0x18_or_null(KeyedObjects *objects, uint64_t key)
{
    for (KeyedObject **entry = objects->begin; entry != objects->end; ++entry)
        if ((*entry)->key == key)
            return *entry;
    return nullptr;
}

extern "C" SmallKeyedRecord *bb_leaf_entry_with_dword_key_in_8_byte_array_or_null(void *unused, SmallKeyedRecord *records,
                                                                                  uint64_t count, int32_t key)
{
    (void)unused;
    return record_with_key(records, count, key);
}

extern "C" MediumKeyedRecord *bb_leaf_entry_with_dword_key_in_0x18_byte_array_or_null(void *unused, MediumKeyedRecord *records,
                                                                                     uint64_t count, int32_t key)
{
    (void)unused;
    return record_with_key(records, count, key);
}

extern "C" LargeKeyedRecord *bb_leaf_entry_with_dword_key_in_0x78_byte_array_or_null(void *unused, LargeKeyedRecord *records,
                                                                                    uint64_t count, int32_t key)
{
    (void)unused;
    return record_with_key(records, count, key);
}

extern "C" Block *bb_leaf_block_at_slot_0x68_of_entry_in_object_at_8(const BlockOwnerHolder *holder, int32_t index)
{
    const BlockOwner *owner = holder->owner;
    return owner->blocks + owner->entries[index].slot;
}
