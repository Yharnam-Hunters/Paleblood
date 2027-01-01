// SPDX-License-Identifier: GPL-2.0-or-later
// Fixed-layout leaf families (symbols/families.csv): every member of each is the same bytes.
//
// Held objects: calls_slot_0x160_of_object_at_8_when_set notifies a held object,
// result_of_slot_0x28_of_object_at_0x18_or_zero gives what a slot of one returns, and
// result_of_own_slot_0x58_above_two compares what a slot of the object's own table gives.
//
// Counters and tests: counts_dword_at_0xc_or_resets_it_to_8 counts up or resets a count; the
// true_when_* families test a held object's byte or a buffer's pointer and count;
// address_at_dword_offset_0xc_of_object_at_0x10_or_null adds an object's own byte offset to it;
// the dword_at_*_of_object_at_8_or_minus_one families read a held object's field with a fallback;
// floats_at_8_and_0xc_equal_as_dword compares two floats.
//
// Records and vectors: the clears_* and stores_* families clear (and partly fill) small records;
// copies_two_vectors_of_second_to_0x10_and_0x20 copies a pair of vectors (both read first);
// vector_of_floats_at_0x14_0x18_and_0x1c gathers three floats into a vector.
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

template <std::size_t ObjectAt>
struct Holder {
    uint8_t unknown_0x0[ObjectAt];
    void *object;
};

constexpr std::size_t at_0x8 = 0x8;
constexpr std::size_t at_0x18 = 0x18;
static_assert(offsetof(Holder<at_0x18>, object) == 0x18);

using NotifyMethod = void (*)(void *object);
using QwordMethod = uint64_t (*)(void *object);
using CountMethod = int32_t (*)(void *object);

constexpr std::size_t notify_slot_0x160 = 0x160;
constexpr std::size_t result_slot_0x28 = 0x28;
constexpr std::size_t count_slot_0x58 = 0x58;
constexpr int32_t count_limit = 2;

struct Counter {
    uint8_t unknown_0x0[0xc];
    int32_t count;
    uint8_t unknown_0x10[0x8];
    uint8_t counted;
    uint8_t unknown_0x19[0x27];
    uint8_t reset;
};
static_assert(offsetof(Counter, counted) == 0x18);
static_assert(offsetof(Counter, reset) == 0x40);

constexpr int32_t reset_count = 8;

struct Flagged {
    uint8_t unknown_0x0[0x20];
    uint8_t flag;
};
static_assert(offsetof(Flagged, flag) == 0x20);

struct FlaggedHolder {
    uint8_t unknown_0x0[0x28];
    const Flagged *object;
};
static_assert(offsetof(FlaggedHolder, object) == 0x28);

struct CountedBuffer {
    const void *data;
    uint32_t unknown_0x8;
    uint16_t count;
};
static_assert(offsetof(CountedBuffer, count) == 0xc);

struct OffsetBlock {
    uint8_t unknown_0x0[0xc];
    uint32_t offset;
};
static_assert(offsetof(OffsetBlock, offset) == 0xc);

struct OffsetBlockHolder {
    uint8_t unknown_0x0[0x10];
    const OffsetBlock *block;
};
static_assert(offsetof(OffsetBlockHolder, block) == 0x10);

template <std::size_t FieldAt>
struct DwordTarget {
    uint8_t unknown_0x0[FieldAt];
    int32_t value;
};

template <std::size_t FieldAt>
struct DwordTargetHolder {
    uint8_t unknown_0x0[0x8];
    const DwordTarget<FieldAt> *target;
};

constexpr std::size_t field_at_0x1c = 0x1c;
constexpr std::size_t field_at_0x4 = 0x4;
constexpr int32_t no_dword = -1;
using DwordAt0x1cHolder = DwordTargetHolder<field_at_0x1c>;
using DwordAt4Holder = DwordTargetHolder<field_at_0x4>;
static_assert(offsetof(DwordTarget<field_at_0x1c>, value) == 0x1c);
static_assert(offsetof(DwordAt4Holder, target) == 0x8);

template <std::size_t FieldAt>
int32_t dword_or_minus_one(const DwordTargetHolder<FieldAt> *holder)
{
    return holder->target ? holder->target->value : no_dword;
}

struct ThreeQwords {
    uint64_t first;
    uint64_t second;
    uint64_t third;
};

struct QwordDwordByte {
    uint64_t first;
    uint32_t second;
    uint8_t third;
};
static_assert(offsetof(QwordDwordByte, third) == 0xc);

struct VectorPair {
    Vec4 first;
    Vec4 second;
};

struct VectorPairRecord {
    uint8_t unknown_0x0[0x10];
    VectorPair pair;
};
static_assert(offsetof(VectorPairRecord, pair) == 0x10);

struct ThreeFloats {
    uint8_t unknown_0x0[0x14];
    float x;
    float y;
    float z;
};
static_assert(offsetof(ThreeFloats, x) == 0x14);

// A vector of x, y and z with w zero, built from its lanes (bit for bit, NaN payloads too).
Vec4 vector_of(float x, float y, float z)
{
    const float lanes[Vec4::lanes] = {x, y, z, 0.0f};
    Vec4 vector;
    std::memcpy(&vector, lanes, sizeof vector);
    return vector;
}

struct FloatPair {
    uint8_t unknown_0x0[0x8];
    float first;
    float second;
};
static_assert(offsetof(FloatPair, first) == 0x8);

} // namespace

extern "C" void bb_leaf_calls_slot_0x160_of_object_at_8_when_set(const Holder<at_0x8> *holder)
{
    void *object = holder->object;
    if (object)
        virtual_function<notify_slot_0x160, NotifyMethod>(object)(object);
}

extern "C" uint64_t bb_leaf_result_of_slot_0x28_of_object_at_0x18_or_zero(const Holder<at_0x18> *holder)
{
    void *object = holder->object;
    return object ? virtual_function<result_slot_0x28, QwordMethod>(object)(object) : 0;
}

// The count wraps like the original's 32-bit increment.
extern "C" void bb_leaf_counts_dword_at_0xc_or_resets_it_to_8(Counter *counter)
{
    if (counter->reset != 0) {
        counter->count = reset_count;
        return;
    }
    counter->count = static_cast<int32_t>(static_cast<uint32_t>(counter->count) + 1);
    counter->counted = 1;
}

extern "C" bool bb_leaf_true_when_object_at_0x28_has_byte_at_0x20_set(const FlaggedHolder *holder)
{
    return holder->object && holder->object->flag != 0;
}

extern "C" bool bb_leaf_true_when_pointer_at_0_set_and_word_at_0xc_nonzero(const CountedBuffer *buffer)
{
    return buffer->data && buffer->count != 0;
}

extern "C" const uint8_t *bb_leaf_address_at_dword_offset_0xc_of_object_at_0x10_or_null(const OffsetBlockHolder *holder)
{
    const OffsetBlock *block = holder->block;
    return block ? reinterpret_cast<const uint8_t *>(block) + block->offset : nullptr;
}

extern "C" int32_t bb_leaf_dword_at_0x1c_of_object_at_8_or_minus_one(const DwordAt0x1cHolder *holder)
{
    return dword_or_minus_one(holder);
}

extern "C" int32_t bb_leaf_dword_at_4_of_object_at_8_or_minus_one(const DwordAt4Holder *holder)
{
    return dword_or_minus_one(holder);
}

extern "C" bool bb_leaf_clears_qwords_at_0x10_and_8_returning_true(ThreeQwords *record)
{
    record->third = 0;
    record->second = 0;
    return true;
}

extern "C" void bb_leaf_clears_qword_at_0_dword_at_8_and_byte_at_0xc(QwordDwordByte *record)
{
    record->first = 0;
    record->second = 0;
    record->third = 0;
}

extern "C" void bb_leaf_stores_qword_then_clears_qwords_at_0x10_and_8(ThreeQwords *record, uint64_t first)
{
    record->first = first;
    record->third = 0;
    record->second = 0;
}

extern "C" void bb_leaf_copies_two_vectors_of_second_to_0x10_and_0x20(VectorPairRecord *record, const VectorPair *source)
{
    const Vec4 first = source->first;
    const Vec4 second = source->second;
    record->pair.second = second;
    record->pair.first = first;
}

extern "C" Vec4 bb_leaf_vector_of_floats_at_0x14_0x18_and_0x1c(const ThreeFloats *floats)
{
    return vector_of(floats->x, floats->y, floats->z);
}

extern "C" bool bb_leaf_result_of_own_slot_0x58_above_two(void *object)
{
    return virtual_function<count_slot_0x58, CountMethod>(object)(object) > count_limit;
}

extern "C" uint32_t bb_leaf_floats_at_8_and_0xc_equal_as_dword(const FloatPair *pair)
{
    return pair->first == pair->second;
}
