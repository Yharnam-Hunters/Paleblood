// SPDX-License-Identifier: GPL-2.0-or-later
// Fixed-layout leaf families (symbols/families.csv): every member of each is the same bytes.
//
// Held objects: the flag_from_slot_0x48_of_object_at_* families ask an object held at a fixed
// offset for a flag and give false when there is none; the result_of_slot_* families give what a
// slot of the held object returns, or a fixed value when there is none;
// calls_slot_0x78_of_object_at_0x10_of_third_when_both_set notifies the object its third argument
// holds; negated_flag_from_own_slot_0x80_as_dword inverts a flag of the object's own table.
//
// Guarded reads: the true_when_* families test links of a held object; qword_at_8_of_object_at_0x10_or_zero,
// dword_of_pointer_at_0x10_or_minus_one and the two *_of_record_at_0x88_* families read through
// one or two pointers with a fallback; takes_pending_byte_at_0x10d takes a pending flag;
// wide_text_of_small_buffer_at_0x928 gives the text of a 16-bit small-buffer string.
//
// Records: the clears_* and stores_* families clear (and partly fill) small records in a fixed
// order; copies_vectors_at_0x10_0x20_of_second_returning_first copies two vectors out.
//
// The structs below are only what each family touches; the names come from how the values are
// used here, and what the records are is not traced.
#include <cstddef>
#include <cstdint>

#include "../engine/vector.h"
#include "virtual_call.h"

using engine::Vec4;

namespace {

template <std::size_t ObjectAt>
struct Holder {
    uint8_t unknown_0x0[ObjectAt];
    void *object;
};

constexpr std::size_t at_0x10 = 0x10;
constexpr std::size_t at_0x88 = 0x88;
constexpr std::size_t at_0x90 = 0x90;
static_assert(offsetof(Holder<at_0x90>, object) == 0x90);

using FlagMethod = bool (*)(void *object);
using NotifyMethod = void (*)(void *object);
using QwordMethod = uint64_t (*)(void *object);
using DwordMethod = int32_t (*)(void *object);

constexpr std::size_t flag_slot_0x48 = 0x48;
constexpr std::size_t notify_slot_0x78 = 0x78;
constexpr std::size_t result_slot_0x28 = 0x28;
constexpr std::size_t result_slot_0x18 = 0x18;
constexpr std::size_t own_flag_slot_0x80 = 0x80;

constexpr uint64_t no_qword_result = 0;
constexpr int32_t no_dword_result = -1;

// What slot Slot of the held object gives, or Missing when the holder holds none.
template <std::size_t Slot, typename Method, typename Result, std::size_t ObjectAt>
Result result_or(const Holder<ObjectAt> *holder, Result missing)
{
    void *object = holder->object;
    return object ? virtual_function<Slot, Method>(object)(object) : missing;
}

struct QwordDwordQword {
    uint64_t first;
    uint32_t second;
    uint32_t unknown_0xc;
    uint64_t third;
};
static_assert(offsetof(QwordDwordQword, third) == 0x10);

template <typename Last>
struct ThreeQwordsAnd {
    uint64_t first;
    uint64_t second;
    uint64_t third;
    Last fourth;
};
static_assert(offsetof(ThreeQwordsAnd<uint8_t>, fourth) == 0x18);

struct DwordQwordDwordQword {
    uint32_t first;
    uint32_t unknown_0x4;
    uint64_t second;
    uint32_t third;
    uint32_t unknown_0x14;
    uint64_t fourth;
};
static_assert(offsetof(DwordQwordDwordQword, fourth) == 0x18);

struct QwordAndThreeDwords {
    uint64_t first;
    uint32_t second;
    uint32_t third;
    uint32_t fourth;
};
static_assert(offsetof(QwordAndThreeDwords, fourth) == 0x10);

struct VectorPair {
    Vec4 first;
    Vec4 second;
};

struct VectorPairSource {
    uint8_t unknown_0x0[0x10];
    VectorPair pair;
};
static_assert(offsetof(VectorPairSource, pair) == 0x10);

struct TwoLinks {
    uint8_t unknown_0x0[0x10];
    const void *first;
    uint8_t unknown_0x18[0x28];
    const void *second;
};
static_assert(offsetof(TwoLinks, second) == 0x40);

struct TwoLinksHolder {
    uint8_t unknown_0x0[0x8];
    const TwoLinks *links;
};

struct Linked {
    uint8_t unknown_0x0[0x10];
    const void *link;
};

struct LinkedHolder {
    uint8_t unknown_0x0[0x20];
    const Linked *object;
};
static_assert(offsetof(LinkedHolder, object) == 0x20);

struct QwordRecord {
    uint8_t unknown_0x0[0x8];
    uint64_t value;
};

struct QwordRecordHolder {
    uint8_t unknown_0x0[0x10];
    const QwordRecord *record;
};
static_assert(offsetof(QwordRecordHolder, record) == 0x10);

struct DwordPointerHolder {
    uint8_t unknown_0x0[0x10];
    const uint32_t *value;
};

constexpr uint32_t no_dword = UINT32_MAX;

struct RecordAt0x88 {
    uint32_t first;
    uint8_t unknown_0x4[0x16];
    uint8_t flag_byte;
};
static_assert(offsetof(RecordAt0x88, flag_byte) == 0x1a);

struct RecordOwner {
    uint8_t unknown_0x0[0x88];
    const RecordAt0x88 *record;
};
static_assert(offsetof(RecordOwner, record) == 0x88);

struct RecordOwnerHolder {
    uint8_t unknown_0x0[0x8];
    const RecordOwner *owner;
};

struct PendingHolder {
    uint8_t unknown_0x0[0x10d];
    uint8_t pending;
};
static_assert(offsetof(PendingHolder, pending) == 0x10d);

constexpr uint64_t inline_capacity = 8;

struct WideString {
    union {
        uint16_t text[inline_capacity];
        const uint16_t *heap;
    } storage;
    uint64_t size;
    uint64_t capacity;
};
static_assert(offsetof(WideString, capacity) == 0x18);

struct WideStringHolder {
    uint8_t unknown_0x0[0x928];
    WideString name;
};
static_assert(offsetof(WideStringHolder, name) == 0x928);

} // namespace

extern "C" bool bb_leaf_flag_from_slot_0x48_of_object_at_0x90_or_false(const Holder<at_0x90> *holder)
{
    return result_or<flag_slot_0x48, FlagMethod>(holder, false);
}

extern "C" bool bb_leaf_flag_from_slot_0x48_of_object_at_0x88_or_false(const Holder<at_0x88> *holder)
{
    return result_or<flag_slot_0x48, FlagMethod>(holder, false);
}

extern "C" void bb_leaf_calls_slot_0x78_of_object_at_0x10_of_third_when_both_set(void *, void *,
                                                                                 const Holder<at_0x10> *holder)
{
    if (holder && holder->object)
        virtual_function<notify_slot_0x78, NotifyMethod>(holder->object)(holder->object);
}

extern "C" uint64_t bb_leaf_result_of_slot_0x28_of_object_at_0x90_or_zero(const Holder<at_0x90> *holder)
{
    return result_or<result_slot_0x28, QwordMethod>(holder, no_qword_result);
}

extern "C" int32_t bb_leaf_result_of_slot_0x18_of_object_at_0x88_or_minus_one(const Holder<at_0x88> *holder)
{
    return result_or<result_slot_0x18, DwordMethod>(holder, no_dword_result);
}

extern "C" void bb_leaf_clears_qword_at_0_dword_at_8_and_qword_at_0x10(QwordDwordQword *record)
{
    record->first = 0;
    record->second = 0;
    record->third = 0;
}

extern "C" void bb_leaf_clears_byte_at_0x18_then_qwords_at_0x10_8_and_0(ThreeQwordsAnd<uint8_t> *record)
{
    record->fourth = 0;
    record->third = 0;
    record->second = 0;
    record->first = 0;
}

extern "C" void bb_leaf_stores_qword_then_clears_dword_at_0x18_and_qwords_at_0x10_8(ThreeQwordsAnd<uint32_t> *record,
                                                                                     uint64_t first)
{
    record->first = first;
    record->fourth = 0;
    record->third = 0;
    record->second = 0;
}

extern "C" void bb_leaf_clears_dwords_at_0_0x10_stores_qword_at_0x18_clears_qword_at_8(DwordQwordDwordQword *record,
                                                                                        uint64_t fourth)
{
    record->first = 0;
    record->third = 0;
    record->fourth = fourth;
    record->second = 0;
}

extern "C" void bb_leaf_stores_qword_and_dword_then_clears_dwords_at_0xc_0x10(QwordAndThreeDwords *record,
                                                                               uint64_t first, uint32_t second)
{
    record->first = first;
    record->second = second;
    record->third = 0;
    record->fourth = 0;
}

extern "C" VectorPair *bb_leaf_copies_vectors_at_0x10_0x20_of_second_returning_first(VectorPair *destination,
                                                                                      const VectorPairSource *source)
{
    destination->first = source->pair.first;
    destination->second = source->pair.second;
    return destination;
}

extern "C" bool bb_leaf_true_when_pointers_at_0x40_and_0x10_of_object_at_8_are_null(const TwoLinksHolder *holder)
{
    return !holder->links->second && !holder->links->first;
}

extern "C" bool bb_leaf_true_when_object_at_0x20_has_pointer_at_0x10(const LinkedHolder *holder)
{
    const Linked *object = holder->object;
    return object && object->link;
}

extern "C" uint64_t bb_leaf_qword_at_8_of_object_at_0x10_or_zero(const QwordRecordHolder *holder)
{
    if (!holder || !holder->record)
        return 0;
    return holder->record->value;
}

extern "C" uint32_t bb_leaf_dword_of_pointer_at_0x10_or_minus_one(const DwordPointerHolder *holder)
{
    if (!holder || !holder->value)
        return no_dword;
    return *holder->value;
}

extern "C" uint32_t bb_leaf_dword_of_record_at_0x88_of_object_at_8_or_minus_one(const RecordOwnerHolder *holder)
{
    const RecordAt0x88 *record = holder->owner->record;
    return record ? record->first : no_dword;
}

extern "C" uint8_t bb_leaf_byte_at_0x1a_of_record_at_0x88_of_object_at_8_or_zero(const RecordOwnerHolder *holder)
{
    const RecordAt0x88 *record = holder->owner->record;
    return record ? record->flag_byte : 0;
}

extern "C" bool bb_leaf_takes_pending_byte_at_0x10d(PendingHolder *holder)
{
    if (holder->pending == 0)
        return false;
    holder->pending = 0;
    return true;
}

extern "C" uint32_t bb_leaf_negated_flag_from_own_slot_0x80_as_dword(void *object)
{
    return !virtual_function<own_flag_slot_0x80, FlagMethod>(object)(object);
}

extern "C" const uint16_t *bb_leaf_wide_text_of_small_buffer_at_0x928(const WideStringHolder *holder)
{
    const WideString &name = holder->name;
    return name.capacity >= inline_capacity ? name.storage.heap : name.storage.text;
}
