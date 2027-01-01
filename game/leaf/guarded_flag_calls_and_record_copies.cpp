// SPDX-License-Identifier: GPL-2.0-or-later
// Fixed-layout leaf families (symbols/families.csv): every member of each is the same bytes.
//
// Guarded flag calls: the flag_from_slot_*_of_object_at_*_or_false families ask an object held at
// a fixed offset for a flag through a slot of its table, and give false when there is no object;
// true_when_pointer_at_0xa8_set_else_flag_from_slot_0x28_at_0x90 and its 0xa0/0x88 twin first give
// true while another pointer is set; nonzero_result_of_own_slot_0x38_when_pointer_at_0x40_set and
// flag_from_slot_0x68_of_object_at_8_when_float_at_0x10_is_zero ask only under a condition.
//
// Lists and caches: finds_word_by_key_in_list_at_0x30 and finds_qword_by_key_in_list_at_0x30 walk
// a singly linked list for the node with a 32-bit key; the takes_flag_at_* families take a new byte
// flag and, when it changes, keep the current float as the previous one and re-read a source value.
//
// Records: copies_four_vectors_from_second_to_first copies a 4x4 matrix, clears_first_five_qwords
// clears five qwords, clears_keys_of_table_of_0x18_byte_entries_and_flags empties a table,
// copies_float_at_8_of_second_returning_first and
// copies_dword_at_0x340_of_pointer_at_8_of_second_returning_first copy one value out; the
// claims_match_of_dwords_* families mark a match when armed and three keys agree.
//
// The structs below are only what each family touches; the names come from how the values are
// used here, and what the records are is not traced.
#include <cstddef>
#include <cstdint>
#include <cstring>

#include "../engine/vector.h"
#include "virtual_call.h"

using engine::Vec4;

namespace {

using FlagMethod = bool (*)(void *object);

template <std::size_t Slot>
bool flag_of(void *object)
{
    return virtual_function<Slot, FlagMethod>(object)(object);
}

template <std::size_t ObjectAt>
struct FlagHolder {
    uint8_t unknown_0x0[ObjectAt];
    void *object;
};

template <std::size_t ObjectAt, std::size_t Slot>
bool flag_or_false(const FlagHolder<ObjectAt> *holder)
{
    void *object = holder->object;
    return object ? flag_of<Slot>(object) : false;
}

constexpr std::size_t at_0x10 = 0x10;
constexpr std::size_t at_0x18 = 0x18;
constexpr std::size_t at_0x30 = 0x30;
constexpr std::size_t at_0x68 = 0x68;
constexpr std::size_t slot_0x30 = 0x30;
constexpr std::size_t slot_0x40 = 0x40;
constexpr std::size_t slot_0x48 = 0x48;
constexpr std::size_t slot_0x70 = 0x70;
constexpr std::size_t slot_0x88 = 0x88;
constexpr std::size_t slot_0xf0 = 0xf0;
static_assert(offsetof(FlagHolder<at_0x68>, object) == 0x68);

template <std::size_t ObjectAt, std::size_t BusyAt>
struct BusyOrFlagged {
    uint8_t unknown_0x0[ObjectAt];
    void *object;
    uint8_t unknown_after_object[BusyAt - ObjectAt - sizeof(void *)];
    const void *busy;
};

constexpr std::size_t busy_flag_slot = 0x28;
constexpr std::size_t object_at_0x88 = 0x88;
constexpr std::size_t object_at_0x90 = 0x90;
constexpr std::size_t busy_at_0xa0 = 0xa0;
constexpr std::size_t busy_at_0xa8 = 0xa8;
using BusyAt0xa8 = BusyOrFlagged<object_at_0x90, busy_at_0xa8>;
using BusyAt0xa0 = BusyOrFlagged<object_at_0x88, busy_at_0xa0>;
static_assert(offsetof(BusyAt0xa8, object) == 0x90);
static_assert(offsetof(BusyAt0xa8, busy) == 0xa8);
static_assert(offsetof(BusyAt0xa0, object) == 0x88);
static_assert(offsetof(BusyAt0xa0, busy) == 0xa0);

template <std::size_t ObjectAt, std::size_t BusyAt>
bool busy_or_flag(const BusyOrFlagged<ObjectAt, BusyAt> *owner)
{
    if (owner->busy)
        return true;
    void *object = owner->object;
    return object ? flag_of<busy_flag_slot>(object) : false;
}

struct SelfTested {
    const void *virtual_table;
    uint8_t unknown_0x8[0x38];
    const void *enabled;
};
static_assert(offsetof(SelfTested, enabled) == 0x40);

constexpr std::size_t tested_slot = 0x38;
using TestedMethod = int32_t (*)(void *object);

struct WeightedHolder {
    uint8_t unknown_0x0[0x8];
    void *object;
    float weight;
};
static_assert(offsetof(WeightedHolder, weight) == 0x10);

constexpr std::size_t weighted_flag_slot = 0x68;

template <typename Value>
struct KeyedNode {
    uint8_t unknown_0x0[0x10];
    const KeyedNode *next;
    uint32_t key;
    Value value;
};
static_assert(offsetof(KeyedNode<uint16_t>, value) == 0x1c);
static_assert(offsetof(KeyedNode<uint64_t>, value) == 0x20);

template <typename Value>
struct KeyedList {
    uint8_t unknown_0x0[0x30];
    const KeyedNode<Value> *first;
};
static_assert(offsetof(KeyedList<uint16_t>, first) == 0x30);

template <typename Value>
bool find_by_key(const KeyedList<Value> *list, uint32_t key, Value *out)
{
    for (const KeyedNode<Value> *node = list->first; node; node = node->next) {
        if (node->key == key) {
            *out = node->value;
            return true;
        }
    }
    return false;
}

struct FlaggedQword {
    uint8_t unknown_0x0[0x28];
    const uint64_t *source;
    uint8_t unknown_0x30[0x20];
    uint64_t value;
    float current;
    float previous;
    uint8_t unknown_0x60[0x8];
    uint8_t flag;
};
static_assert(offsetof(FlaggedQword, value) == 0x50);
static_assert(offsetof(FlaggedQword, current) == 0x58);
static_assert(offsetof(FlaggedQword, previous) == 0x5c);
static_assert(offsetof(FlaggedQword, flag) == 0x68);

struct FlaggedWord {
    uint8_t unknown_0x0[0x28];
    const uint16_t *source;
    uint8_t unknown_0x30[0xe];
    uint16_t value;
    float current;
    float previous;
    uint8_t unknown_0x48[0x8];
    uint8_t flag;
};
static_assert(offsetof(FlaggedWord, value) == 0x3e);
static_assert(offsetof(FlaggedWord, current) == 0x40);
static_assert(offsetof(FlaggedWord, previous) == 0x44);
static_assert(offsetof(FlaggedWord, flag) == 0x50);

// The flag arrives as a byte in a 32-bit register (only its low byte is defined). The source is
// read as bytes after the previous float is stored, as the original does (it may overlap it).
template <typename Flagged>
void take_flag(Flagged *object, uint32_t flag)
{
    uint8_t value = static_cast<uint8_t>(flag);
    if (object->flag != value) {
        object->flag = value;
        object->previous = object->current;
        std::memcpy(&object->value, object->source, sizeof object->value);
    }
}

struct Matrix4 {
    Vec4 x;
    Vec4 y;
    Vec4 z;
    Vec4 w;
};
static_assert(offsetof(Matrix4, w) == 0x30);

struct FiveQwords {
    uint64_t first;
    uint64_t second;
    uint64_t third;
    uint64_t fourth;
    uint64_t fifth;
};
static_assert(offsetof(FiveQwords, fifth) == 0x20);

template <std::size_t ThirdAt>
struct ArmedMatch {
    uint8_t unknown_0x0[0x10];
    uint32_t second;
    uint32_t first;
    bool matched;
    uint8_t armed;
    uint8_t unknown_0x1a[ThirdAt - 0x1a];
    uint32_t third;
};

constexpr std::size_t third_at_0x20 = 0x20;
constexpr std::size_t third_at_0x24 = 0x24;
static_assert(offsetof(ArmedMatch<third_at_0x24>, first) == 0x14);
static_assert(offsetof(ArmedMatch<third_at_0x24>, matched) == 0x18);
static_assert(offsetof(ArmedMatch<third_at_0x24>, armed) == 0x19);
static_assert(offsetof(ArmedMatch<third_at_0x24>, third) == 0x24);
static_assert(offsetof(ArmedMatch<third_at_0x20>, third) == 0x20);

template <std::size_t ThirdAt>
bool claim_match(ArmedMatch<ThirdAt> *match, uint32_t first, uint32_t second, uint32_t third)
{
    if (match->armed == 0 || match->first != first || match->second != second || match->third != third)
        return false;
    match->matched = true;
    return true;
}

constexpr uint64_t empty_key = UINT64_MAX;

struct KeyedTriple {
    uint64_t key;
    uint64_t first;
    uint64_t second;
};

struct TripleTable {
    KeyedTriple *entries;
    uint32_t flags;
    int32_t last;
};
static_assert(offsetof(TripleTable, last) == 0xc);

struct FloatAt8 {
    uint8_t unknown_0x0[0x8];
    float value;
};
static_assert(offsetof(FloatAt8, value) == 0x8);

struct DwordAt0x340 {
    uint8_t unknown_0x0[0x340];
    uint32_t value;
};
static_assert(offsetof(DwordAt0x340, value) == 0x340);

struct RecordHolder {
    uint8_t unknown_0x0[0x8];
    const DwordAt0x340 *record;
};
static_assert(offsetof(RecordHolder, record) == 0x8);

} // namespace

extern "C" bool bb_leaf_flag_from_slot_0x48_of_object_at_0x10_or_false(const FlagHolder<at_0x10> *holder)
{
    return flag_or_false<at_0x10, slot_0x48>(holder);
}

extern "C" bool bb_leaf_flag_from_slot_0x70_of_object_at_0x10_or_false(const FlagHolder<at_0x10> *holder)
{
    return flag_or_false<at_0x10, slot_0x70>(holder);
}

extern "C" bool bb_leaf_flag_from_slot_0xf0_of_object_at_0x68_or_false(const FlagHolder<at_0x68> *holder)
{
    return flag_or_false<at_0x68, slot_0xf0>(holder);
}

extern "C" bool bb_leaf_flag_from_slot_0x48_of_object_at_0x18_or_false(const FlagHolder<at_0x18> *holder)
{
    return flag_or_false<at_0x18, slot_0x48>(holder);
}

extern "C" bool bb_leaf_flag_from_slot_0x40_of_object_at_0x18_or_false(const FlagHolder<at_0x18> *holder)
{
    return flag_or_false<at_0x18, slot_0x40>(holder);
}

extern "C" bool bb_leaf_flag_from_slot_0x88_of_object_at_0x10_or_false(const FlagHolder<at_0x10> *holder)
{
    return flag_or_false<at_0x10, slot_0x88>(holder);
}

extern "C" bool bb_leaf_flag_from_slot_0x30_of_object_at_0x30_or_false(const FlagHolder<at_0x30> *holder)
{
    return flag_or_false<at_0x30, slot_0x30>(holder);
}

extern "C" bool bb_leaf_true_when_pointer_at_0xa8_set_else_flag_from_slot_0x28_at_0x90(
    const BusyAt0xa8 *owner)
{
    return busy_or_flag(owner);
}

extern "C" bool bb_leaf_true_when_pointer_at_0xa0_set_else_flag_from_slot_0x28_at_0x88(
    const BusyAt0xa0 *owner)
{
    return busy_or_flag(owner);
}

extern "C" bool bb_leaf_nonzero_result_of_own_slot_0x38_when_pointer_at_0x40_set(SelfTested *object)
{
    if (!object->enabled)
        return false;
    return virtual_function<tested_slot, TestedMethod>(object)(object) != 0;
}

extern "C" bool bb_leaf_flag_from_slot_0x68_of_object_at_8_when_float_at_0x10_is_zero(const WeightedHolder *holder)
{
    if (holder->weight != 0.0f)
        return false;
    return flag_of<weighted_flag_slot>(holder->object);
}

extern "C" bool bb_leaf_finds_word_by_key_in_list_at_0x30(const KeyedList<uint16_t> *list, uint32_t key, uint16_t *out)
{
    return find_by_key(list, key, out);
}

extern "C" bool bb_leaf_finds_qword_by_key_in_list_at_0x30(const KeyedList<uint64_t> *list, uint32_t key,
                                                           uint64_t *out)
{
    return find_by_key(list, key, out);
}

extern "C" void bb_leaf_takes_flag_at_0x68_refreshing_qword_and_float_on_change(FlaggedQword *object, uint32_t flag)
{
    take_flag(object, flag);
}

extern "C" void bb_leaf_takes_flag_at_0x50_refreshing_word_and_float_on_change(FlaggedWord *object, uint32_t flag)
{
    take_flag(object, flag);
}

extern "C" void bb_leaf_copies_four_vectors_from_second_to_first(Matrix4 *destination, const Matrix4 *source)
{
    destination->x = source->x;
    destination->y = source->y;
    destination->z = source->z;
    destination->w = source->w;
}

extern "C" void bb_leaf_clears_first_five_qwords(FiveQwords *object)
{
    object->fifth = 0;
    object->fourth = 0;
    object->third = 0;
    object->second = 0;
    object->first = 0;
}

extern "C" bool bb_leaf_claims_match_of_dwords_at_0x14_0x10_and_0x24_when_armed(ArmedMatch<third_at_0x24> *match,
                                                                                uint32_t first, uint32_t second,
                                                                                uint32_t third)
{
    return claim_match(match, first, second, third);
}

extern "C" bool bb_leaf_claims_match_of_dwords_at_0x14_0x10_and_0x20_when_armed(ArmedMatch<third_at_0x20> *match,
                                                                                uint32_t first, uint32_t second,
                                                                                uint32_t third)
{
    return claim_match(match, first, second, third);
}

// The key is stored as bytes, so the entries pointer and the last index are read again on every
// pass, as the original does (an entry may overlap the table itself).
extern "C" void bb_leaf_clears_keys_of_table_of_0x18_byte_entries_and_flags(TripleTable *table)
{
    for (int64_t index = 0; index <= table->last; ++index)
        std::memcpy(&table->entries[index].key, &empty_key, sizeof empty_key);
    table->flags = 0;
}

extern "C" float *bb_leaf_copies_float_at_8_of_second_returning_first(float *out, const FloatAt8 *source)
{
    *out = source->value;
    return out;
}

extern "C" uint32_t *bb_leaf_copies_dword_at_0x340_of_pointer_at_8_of_second_returning_first(uint32_t *out,
                                                                                            const RecordHolder *source)
{
    *out = source->record->value;
    return out;
}
