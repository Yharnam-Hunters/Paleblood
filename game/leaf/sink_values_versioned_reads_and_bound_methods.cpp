// SPDX-License-Identifier: GPL-2.0-or-later
// Fixed-layout leaf families (symbols/families.csv): every member of each is the same bytes.
//
// Sink writes: the writes_*_to_sink families pass a text (a plain pointer, or a wide string's
// inline or heap text) and the value a record points at to slot 0x90 of a sink, a variadic call:
// a byte or a dword goes as a zero-extended 32-bit value, a qword whole.
//
// Owners and versions: releases_item_at_0x10_through_slot_0x70_of_owner_at_8 gives an item back
// to its owner and forgets it; dword_of_record_chosen_by_version_or_zero reads the current record
// from version 3 on and the old one before; true_when_list_at_0x10_holds_dword_pair searches a
// circular list for a pair.
//
// Flags: the flags_of_*_float_* families give, above one entry, the count shifted left by four
// with two flags set, and else 4 when the (indexed or first) float is nonzero or NaN.
//
// Bound methods: calls_method_at_8_on_object_at_0x20 calls a pointer to member function on the
// object it is bound to.
//
// The structs below are only what each family touches; the names come from how the values are
// used here, and what the records are is not traced.
#include <cstddef>
#include <cstdint>

#include "member_function.h"
#include "virtual_call.h"

namespace {

// Sink writes.
using SinkWrite = uint64_t (*)(void *sink, const char16_t *text, ...);
constexpr std::size_t write_slot = 0x90;

constexpr uint64_t heap_capacity = 8;  // a capacity this large keeps the text on the heap

struct WideString {
    union {
        char16_t inline_text[heap_capacity];
        char16_t *heap_text;
    };
    uint64_t size;
    uint64_t capacity;

    const char16_t *text() const { return capacity < heap_capacity ? inline_text : heap_text; }
};
static_assert(offsetof(WideString, capacity) == 0x18);

template <typename Value>
struct TextRecord {
    uint8_t unknown_0x0[0x18];
    const char16_t *text;
    const Value *value;
};
static_assert(offsetof(TextRecord<int32_t>, value) == 0x20);

template <typename Value>
struct WideStringRecord {
    uint8_t unknown_0x0[0x20];
    WideString string;
    uint8_t unknown_0x40[0x10];
    const Value *value;
};
static_assert(offsetof(WideStringRecord<uint64_t>, string) == 0x20);
static_assert(offsetof(WideStringRecord<uint64_t>, value) == 0x50);

// The sink's write is read before the text and the value, as in the originals.
template <typename Record>
uint64_t write_value_to_sink(const Record *record, void *sink, const char16_t *text)
{
    const SinkWrite write = virtual_function<write_slot, SinkWrite>(sink);
    return write(sink, text, *record->value);
}

using DwordTextRecord = TextRecord<int32_t>;
using QwordStringRecord = WideStringRecord<uint64_t>;
using DwordStringRecord = WideStringRecord<int32_t>;
using ByteStringRecord = WideStringRecord<uint8_t>;

// Owners.
using ReleaseItem = void (*)(void *owner, void *item);
constexpr std::size_t release_slot = 0x70;

struct OwnedItem {
    uint64_t unknown_0x0;
    void *owner;
    void *item;
};
static_assert(offsetof(OwnedItem, item) == 0x10);

// Versioned records.
constexpr uint32_t current_records_version = 3;

struct CurrentRecord {
    uint8_t unknown_0x0[0xc];
    int32_t value;
};

struct OldRecord {
    uint8_t unknown_0x0[0x28];
    int32_t value;
};

struct VersionedObject {
    uint8_t unknown_0x0[0x70];
    const OldRecord *old_record;
    uint8_t unknown_0x78[0x40];
    const CurrentRecord *current_record;
};
static_assert(offsetof(VersionedObject, current_record) == 0xb8);

struct VersionContext {
    uint8_t unknown_0x0[0x88];
    const uint32_t *version;
};

struct VersionedHolder {
    uint64_t unknown_0x0;
    const VersionContext *context;
    const VersionedObject *object;
};
static_assert(offsetof(VersionedHolder, object) == 0x10);

// Pair lists.
struct DwordPair {
    int32_t first;
    int32_t second;
};

struct PairNode {
    const PairNode *next;
    const PairNode *previous;
    const DwordPair *pair;
};
static_assert(offsetof(PairNode, pair) == 0x10);

struct PairListHolder {
    uint8_t unknown_0x0[0x10];
    const PairNode *head;
};

// Float flags.
constexpr unsigned count_shift = 4;
constexpr uint32_t nonzero_flag = 4;
constexpr int32_t many_values = 2;  // from this count on the count gives the flags

enum class ManyFlags : uint32_t { with_4 = 0x4, with_0xc = 0xc };

struct FloatValues {
    uint8_t unknown_0x0[0x10];
    const float *floats;
    int32_t count;
};
static_assert(offsetof(FloatValues, count) == 0x18);

template <ManyFlags Flags>
uint32_t float_flags(const FloatValues *values, uint32_t index)
{
    if (values->count < many_values)
        return values->floats[index] == 0.0f ? 0 : nonzero_flag;
    return (static_cast<uint32_t>(values->count) << count_shift) | static_cast<uint32_t>(Flags);
}

// Bound methods: the method takes nothing but its object.
using BoundCall = void (*)(void *object);

struct MethodBinding {
    uint64_t unknown_0x0;
    MemberFunctionPointer method;
    uint64_t unknown_0x18;
    void *target;
};
static_assert(offsetof(MethodBinding, method) == 0x8);
static_assert(offsetof(MethodBinding, target) == 0x20);

}  // namespace

extern "C" uint64_t bb_leaf_writes_dword_through_0x20_with_text_at_0x18_to_sink(const DwordTextRecord *record, void *sink)
{
    const SinkWrite write = virtual_function<write_slot, SinkWrite>(sink);
    return write(sink, record->text, *record->value);
}

extern "C" uint64_t bb_leaf_writes_qword_through_0x50_with_wide_string_at_0x20_to_sink(const QwordStringRecord *record, void *sink)
{
    return write_value_to_sink(record, sink, record->string.text());
}

extern "C" uint64_t bb_leaf_writes_dword_through_0x50_with_wide_string_at_0x20_to_sink(const DwordStringRecord *record, void *sink)
{
    return write_value_to_sink(record, sink, record->string.text());
}

extern "C" uint64_t bb_leaf_writes_byte_through_0x50_with_wide_string_at_0x20_to_sink(const ByteStringRecord *record, void *sink)
{
    return write_value_to_sink(record, sink, record->string.text());
}

extern "C" void bb_leaf_releases_item_at_0x10_through_slot_0x70_of_owner_at_8(OwnedItem *held)
{
    void *owner = held->owner;
    if (owner == nullptr || held->item == nullptr)
        return;
    virtual_function<release_slot, ReleaseItem>(owner)(owner, held->item);
    held->item = nullptr;
}

extern "C" int32_t bb_leaf_dword_of_record_chosen_by_version_or_zero(const VersionedHolder *holder)
{
    const VersionedObject *object = holder->object;
    if (object == nullptr)
        return 0;
    if (*holder->context->version >= current_records_version)
        return object->current_record->value;
    return object->old_record->value;
}

extern "C" bool bb_leaf_true_when_list_at_0x10_holds_dword_pair(const PairListHolder *holder, int32_t first, int32_t second)
{
    const PairNode *head = holder->head;
    for (const PairNode *node = head->next; node != head; node = node->next)
        if (node->pair->first == first && node->pair->second == second)
            return true;
    return false;
}

extern "C" uint32_t bb_leaf_flags_of_indexed_float_at_0x10_or_count_at_0x18_with_0xc(const FloatValues *values, uint32_t index)
{
    return float_flags<ManyFlags::with_0xc>(values, index);
}

extern "C" uint32_t bb_leaf_flags_of_indexed_float_at_0x10_or_count_at_0x18_with_4(const FloatValues *values, uint32_t index)
{
    return float_flags<ManyFlags::with_4>(values, index);
}

extern "C" uint32_t bb_leaf_flags_of_first_float_at_0x10_or_count_at_0x18_with_0xc(const FloatValues *values)
{
    return float_flags<ManyFlags::with_0xc>(values, 0);
}

extern "C" uint32_t bb_leaf_flags_of_first_float_at_0x10_or_count_at_0x18_with_4(const FloatValues *values)
{
    return float_flags<ManyFlags::with_4>(values, 0);
}

extern "C" void bb_leaf_calls_method_at_8_on_object_at_0x20(const MethodBinding *binding)
{
    const Bound<BoundCall> method = bind<BoundCall>(binding->target, binding->method);
    method.function(method.target);
}
