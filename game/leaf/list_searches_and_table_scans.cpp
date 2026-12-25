// SPDX-License-Identifier: GPL-2.0-or-later
// Fixed-layout leaf families (symbols/families.csv): every member of each is the same bytes.
//
// Lists: finds_vector_by_key_in_list_at_0x30, finds_dword_by_key_in_list_at_0x30 and
// finds_byte_by_key_in_list_at_0x30 walk a singly linked list for the node with a 32-bit key and
// copy its value out, reporting whether there was one.
//
// Tables: clears_keys_of_table_keeping_bit_31_of_flags marks every entry of a table empty (a key
// with every bit set) and clears its flags but bit 31; first_used_slot_of_table_of_0x18_byte_entries
// and first_used_slot_of_table_of_0x10_byte_entries give the first entry whose key is not empty.
// The table keeps the index of its last entry, so an empty table has -1 there.
//
// Strings: text_of_nonempty_second_string_or_first_at_0x30 picks between two small-buffer strings
// of 16-bit characters (inline below a capacity of 8, else on the heap).
//
// Records: swaps_qword_and_two_dwords swaps two records field by field;
// takes_flag_at_0x58_refreshing_dword_and_float_on_change and
// takes_flag_at_0x4c_refreshing_byte_and_float_on_change take a new byte flag and, when it
// changes, keep the current float as the previous one and re-read a source value;
// rect_size_through_pointer_at_0x10_when_flag_0x40_set and size_of_word_rect_at_0x28 give a
// rectangle's width and height (returned together in one register).
//
// Calls: calls_slot_8_of_object_at_0x80_and_stores_it and calls_own_slot_0x28_with_7_then_slot_0x38
// call slots of an object's table.
//
// The structs below are only what each family touches; the names come from how the values are
// used here, and what the records are is not traced.
#include <cstddef>
#include <cstdint>
#include <utility>

#include "../engine/vector.h"
#include "virtual_call.h"

using engine::Vec4;

namespace {

template <typename Value>
struct KeyedNode {
    uint8_t unknown_0x0[0x10];
    const KeyedNode *next;
    uint32_t key;
    Value value;
};
static_assert(offsetof(KeyedNode<uint32_t>, next) == 0x10);
static_assert(offsetof(KeyedNode<uint32_t>, key) == 0x18);
static_assert(offsetof(KeyedNode<uint32_t>, value) == 0x1c);
static_assert(offsetof(KeyedNode<uint8_t>, value) == 0x1c);
static_assert(offsetof(KeyedNode<Vec4>, value) == 0x20);

template <typename Value>
struct KeyedList {
    uint8_t unknown_0x0[0x30];
    const KeyedNode<Value> *first;
};
static_assert(offsetof(KeyedList<uint32_t>, first) == 0x30);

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

constexpr uintptr_t empty_key = UINTPTR_MAX;
constexpr std::size_t pair_entry_bytes = 0x10;   // a key and one qword
constexpr std::size_t triple_entry_bytes = 0x18; // a key and two qwords

template <std::size_t EntryBytes>
struct TableEntry {
    uintptr_t key;
    uint8_t unknown_0x8[EntryBytes - sizeof(uintptr_t)];
};

template <std::size_t EntryBytes>
struct KeyedTable {
    TableEntry<EntryBytes> *entries;
    uint32_t flags;
    int32_t last;
};
static_assert(offsetof(KeyedTable<pair_entry_bytes>, flags) == 0x8);
static_assert(offsetof(KeyedTable<pair_entry_bytes>, last) == 0xc);

constexpr uint32_t kept_flags = 0x80000000u;

// The index is 64 bits wide but compared with the last index as a 32-bit number.
template <std::size_t EntryBytes>
int64_t first_used_slot(const KeyedTable<EntryBytes> *table)
{
    int64_t index = 0;
    while (static_cast<int32_t>(index) <= table->last && table->entries[index].key == empty_key)
        ++index;
    return index;
}

constexpr uint64_t inline_capacity = 8;

struct SmallBufferString {
    union {
        uint16_t text[inline_capacity];
        const uint16_t *heap;
    } storage;
    uint64_t size;
    uint64_t capacity;
};
static_assert(offsetof(SmallBufferString, size) == 0x10);
static_assert(offsetof(SmallBufferString, capacity) == 0x18);

// The capacity says which member of the union holds the text.
const uint16_t *string_text(const SmallBufferString *string)
{
    return string->capacity >= inline_capacity ? string->storage.heap : string->storage.text;
}

struct TwoStrings {
    uint8_t unknown_0x0[0x8];
    SmallBufferString first;
    uint8_t unknown_0x28[0x18];
    SmallBufferString second;
};
static_assert(offsetof(TwoStrings, first) == 0x8);
static_assert(offsetof(TwoStrings, second) == 0x40);

struct HolderOfStrings {
    uint8_t unknown_0x0[0x30];
    const TwoStrings *strings;
};
static_assert(offsetof(HolderOfStrings, strings) == 0x30);

struct QwordAndTwoDwords {
    uint64_t qword;
    uint32_t first;
    uint32_t second;
};
static_assert(offsetof(QwordAndTwoDwords, second) == 0xc);

struct FlaggedDword {
    uint8_t unknown_0x0[0x28];
    const uint32_t *source;
    uint8_t unknown_0x30[0x14];
    uint32_t value;
    float current;
    float previous;
    uint8_t unknown_0x50[0x8];
    uint8_t flag;
};
static_assert(offsetof(FlaggedDword, source) == 0x28);
static_assert(offsetof(FlaggedDword, value) == 0x44);
static_assert(offsetof(FlaggedDword, current) == 0x48);
static_assert(offsetof(FlaggedDword, previous) == 0x4c);
static_assert(offsetof(FlaggedDword, flag) == 0x58);

struct FlaggedByte {
    uint8_t unknown_0x0[0x28];
    const uint8_t *source;
    uint8_t unknown_0x30[0xb];
    uint8_t value;
    float current;
    float previous;
    uint8_t unknown_0x44[0x8];
    uint8_t flag;
};
static_assert(offsetof(FlaggedByte, value) == 0x3b);
static_assert(offsetof(FlaggedByte, current) == 0x3c);
static_assert(offsetof(FlaggedByte, previous) == 0x40);
static_assert(offsetof(FlaggedByte, flag) == 0x4c);

// The flag arrives as a byte in a 32-bit register (only its low byte is defined).
template <typename Flagged>
void take_flag(Flagged *object, uint32_t flag)
{
    uint8_t value = static_cast<uint8_t>(flag);
    if (object->flag != value) {
        object->flag = value;
        object->previous = object->current;
        object->value = *object->source;
    }
}

// A size comes back in one register: the width in the low dword, the height in the high one.
constexpr unsigned height_shift = 32;

uint64_t packed_size(int32_t width, int32_t height)
{
    return static_cast<uint64_t>(static_cast<uint32_t>(height)) << height_shift | static_cast<uint32_t>(width);
}

// The difference of two signed edges, wrapping as the 32-bit subtraction does.
int32_t span(int32_t low, int32_t high)
{
    return static_cast<int32_t>(static_cast<uint32_t>(high) - static_cast<uint32_t>(low));
}

constexpr uint8_t has_rectangle = 0x40;

struct RectangleRecord {
    uint8_t unknown_0x0[0xb];
    uint8_t flags;
    uint8_t unknown_0xc[0x34];
    int32_t left;
    int32_t top;
    int32_t right;
    int32_t bottom;
};
static_assert(offsetof(RectangleRecord, flags) == 0xb);
static_assert(offsetof(RectangleRecord, left) == 0x40);
static_assert(offsetof(RectangleRecord, bottom) == 0x4c);

struct RectangleHolder {
    uint8_t unknown_0x0[0x10];
    const RectangleRecord *record;
};
static_assert(offsetof(RectangleHolder, record) == 0x10);

struct WordRectangle {
    uint8_t unknown_0x0[0x28];
    int16_t left;
    int16_t top;
    int16_t right;
    int16_t bottom;
};
static_assert(offsetof(WordRectangle, left) == 0x28);
static_assert(offsetof(WordRectangle, bottom) == 0x2e);

// The difference of two 16-bit edges kept to 16 bits (it wraps), then widened with its sign.
int32_t word_span(int16_t low, int16_t high)
{
    return static_cast<int16_t>(static_cast<uint16_t>(high - low));
}

constexpr std::size_t held_slot = 0x8;
using HeldMethod = void (*)(void *object);

struct HolderAt0x80 {
    uint8_t unknown_0x0[0x80];
    void *held;
};
static_assert(offsetof(HolderAt0x80, held) == 0x80);

constexpr std::size_t valued_slot = 0x28;
constexpr std::size_t plain_slot = 0x38;
constexpr uint32_t passed_value = 7;
using ValuedMethod = void (*)(void *object, uint32_t value);
using PlainMethod = void (*)(void *object);

} // namespace

extern "C" bool bb_leaf_finds_vector_by_key_in_list_at_0x30(const KeyedList<Vec4> *list, uint32_t key, Vec4 *out)
{
    return find_by_key(list, key, out);
}

extern "C" bool bb_leaf_finds_dword_by_key_in_list_at_0x30(const KeyedList<uint32_t> *list, uint32_t key,
                                                           uint32_t *out)
{
    return find_by_key(list, key, out);
}

extern "C" bool bb_leaf_finds_byte_by_key_in_list_at_0x30(const KeyedList<uint8_t> *list, uint32_t key, uint8_t *out)
{
    return find_by_key(list, key, out);
}

extern "C" void bb_leaf_clears_keys_of_table_keeping_bit_31_of_flags(KeyedTable<pair_entry_bytes> *table)
{
    int32_t last = table->last;
    for (int64_t index = 0; index <= last; ++index)
        table->entries[index].key = empty_key;
    table->flags &= kept_flags;
}

extern "C" int64_t bb_leaf_first_used_slot_of_table_of_0x18_byte_entries(const KeyedTable<triple_entry_bytes> *table)
{
    return first_used_slot(table);
}

extern "C" int64_t bb_leaf_first_used_slot_of_table_of_0x10_byte_entries(const KeyedTable<pair_entry_bytes> *table)
{
    return first_used_slot(table);
}

extern "C" const uint16_t *bb_leaf_text_of_nonempty_second_string_or_first_at_0x30(const HolderOfStrings *holder)
{
    const TwoStrings *strings = holder->strings;
    return string_text(strings->second.size != 0 ? &strings->second : &strings->first);
}

extern "C" void bb_leaf_swaps_qword_and_two_dwords(QwordAndTwoDwords *a, QwordAndTwoDwords *b)
{
    std::swap(a->qword, b->qword);
    std::swap(a->first, b->first);
    std::swap(a->second, b->second);
}

extern "C" void bb_leaf_takes_flag_at_0x58_refreshing_dword_and_float_on_change(FlaggedDword *object, uint32_t flag)
{
    take_flag(object, flag);
}

extern "C" void bb_leaf_takes_flag_at_0x4c_refreshing_byte_and_float_on_change(FlaggedByte *object, uint32_t flag)
{
    take_flag(object, flag);
}

extern "C" uint64_t bb_leaf_rect_size_through_pointer_at_0x10_when_flag_0x40_set(const RectangleHolder *holder)
{
    const RectangleRecord *record = holder->record;
    if ((record->flags & has_rectangle) == 0)
        return packed_size(0, 0);
    return packed_size(span(record->left, record->right), span(record->top, record->bottom));
}

extern "C" uint64_t bb_leaf_size_of_word_rect_at_0x28(const WordRectangle *rectangle)
{
    return packed_size(word_span(rectangle->left, rectangle->right), word_span(rectangle->top, rectangle->bottom));
}

// The pointer is read again after the call, which may replace it.
extern "C" void bb_leaf_calls_slot_8_of_object_at_0x80_and_stores_it(HolderAt0x80 *holder, void **out)
{
    virtual_function<held_slot, HeldMethod>(holder->held)(holder->held);
    *out = holder->held;
}

extern "C" void bb_leaf_calls_own_slot_0x28_with_7_then_slot_0x38(void *object)
{
    virtual_function<valued_slot, ValuedMethod>(object)(object, passed_value);
    virtual_function<plain_slot, PlainMethod>(object)(object);
}
