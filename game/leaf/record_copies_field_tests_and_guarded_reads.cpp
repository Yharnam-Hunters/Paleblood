// SPDX-License-Identifier: GPL-2.0-or-later
// Fixed-layout leaf families (symbols/families.csv): every member of each is the same bytes.
//
// Records and fields: the copies_qword_and_dword_of_second_to_* families copy a qword and the
// dword after it into a record (the dword first); the stores_low_*_bits_at_bit_0 families store
// the low bits of a value in the low bits of a dword; stores_upper_half_mask_qword stores a mask
// of the upper 32 bits.
//
// Tests: dword_at_0x98_below_dword_at_0x88 compares a count with a limit, dword_at_0x124_is_one
// tests a state, pointer_at_0x18_set_as_dword tests a link, and
// sets_byte_at_0xc_returning_whether_it_was_set sets a byte once.
//
// Guarded reads: the *_when_*_set_else_zero families give a field only while another is set; the
// *_of_object_at_*_or_* families read a field of a held object, with a fallback without one.
//
// The structs below are only what each family touches; the names come from how the values are
// used here, and what the records are is not traced.
#include <cstddef>
#include <cstdint>

namespace {

struct QwordAndDword {
    uint64_t qword;
    uint32_t dword;
};
static_assert(offsetof(QwordAndDword, dword) == 0x8);

// The record's qword need not be aligned (at 0x14 it is not).
template <std::size_t At>
struct __attribute__((packed)) CopiedAt {
    uint8_t unknown_0x0[At];
    uint64_t qword;
    uint32_t dword;
};

constexpr std::size_t copied_at_0x14 = 0x14;
constexpr std::size_t copied_at_0x20 = 0x20;
constexpr std::size_t copied_at_0x40 = 0x40;
static_assert(offsetof(CopiedAt<copied_at_0x14>, dword) == 0x1c);

template <std::size_t At>
void copy_qword_and_dword(CopiedAt<At> *destination, const QwordAndDword *source)
{
    destination->dword = source->dword;
    destination->qword = source->qword;
}

template <uint32_t Mask>
void store_low_bits(uint32_t *bits, uint32_t value)
{
    *bits = (*bits & ~Mask) | (value & Mask);
}

constexpr uint32_t low_two_bits = 0x3;
constexpr uint32_t low_three_bits = 0x7;
constexpr uint64_t upper_half_mask = 0xffffffff00000000;

struct Counted {
    uint8_t unknown_0x0[0x88];
    uint32_t limit;
    uint8_t unknown_0x8c[0xc];
    uint32_t count;
};
static_assert(offsetof(Counted, count) == 0x98);

struct StateAt0x124 {
    uint8_t unknown_0x0[0x124];
    int32_t state;
};
static_assert(offsetof(StateAt0x124, state) == 0x124);

constexpr int32_t state_one = 1;

struct LinkAt0x18 {
    uint8_t unknown_0x0[0x18];
    const void *link;
};
static_assert(offsetof(LinkAt0x18, link) == 0x18);

struct Once {
    uint8_t unknown_0x0[0xc];
    uint8_t done;
};
static_assert(offsetof(Once, done) == 0xc);

struct OptionalDword {
    uint8_t unknown_0x0[0x20];
    uint8_t present;
    uint8_t unknown_0x21[0x3];
    int32_t value;
};
static_assert(offsetof(OptionalDword, value) == 0x24);

struct OptionalQword {
    uint8_t unknown_0x0[0x40];
    const void *present;
    uint8_t unknown_0x48[0x18];
    uint64_t value;
};
static_assert(offsetof(OptionalQword, value) == 0x60);

template <std::size_t FieldAt, typename Field>
struct Target {
    uint8_t unknown_0x0[FieldAt];
    Field value;
};

template <std::size_t HolderAt, typename TargetType>
struct Holder {
    uint8_t unknown_0x0[HolderAt];
    const TargetType *target;
};

template <typename TargetType>
struct Holder<0, TargetType> {
    const TargetType *target;
};

template <std::size_t HolderAt, typename TargetType, typename Field>
Field field_or(const Holder<HolderAt, TargetType> *holder, Field missing)
{
    return holder->target ? holder->target->value : missing;
}

constexpr std::size_t at_0x0 = 0x0;
constexpr std::size_t at_0x8 = 0x8;
constexpr std::size_t at_0xc = 0xc;
constexpr std::size_t at_0x28 = 0x28;
constexpr std::size_t at_0x70 = 0x70;

using DwordAt0x28 = Target<at_0x28, uint32_t>;
using QwordAt8 = Target<at_0x8, uint64_t>;
using SignedDwordAt0xc = Target<at_0xc, int32_t>;
using SignedDwordAt8 = Target<at_0x8, int32_t>;
static_assert(offsetof(DwordAt0x28, value) == 0x28);
using QwordHolderAt0x70 = Holder<at_0x70, QwordAt8>;
static_assert(offsetof(QwordHolderAt0x70, target) == 0x70);

constexpr uint32_t no_dword = 0;
constexpr uint64_t no_qword = 0;
constexpr int32_t no_signed_dword = -1;

} // namespace

extern "C" void bb_leaf_copies_qword_and_dword_of_second_to_0x14(CopiedAt<copied_at_0x14> *destination,
                                                                 const QwordAndDword *source)
{
    copy_qword_and_dword(destination, source);
}

extern "C" void bb_leaf_copies_qword_and_dword_of_second_to_0x20(CopiedAt<copied_at_0x20> *destination,
                                                                 const QwordAndDword *source)
{
    copy_qword_and_dword(destination, source);
}

extern "C" void bb_leaf_copies_qword_and_dword_of_second_to_0x40(CopiedAt<copied_at_0x40> *destination,
                                                                 const QwordAndDword *source)
{
    copy_qword_and_dword(destination, source);
}

extern "C" void bb_leaf_stores_low_two_bits_at_bit_0_of_first_dword(uint32_t *bits, uint32_t value)
{
    store_low_bits<low_two_bits>(bits, value);
}

extern "C" void bb_leaf_stores_low_three_bits_at_bit_0_of_first_dword(uint32_t *bits, uint32_t value)
{
    store_low_bits<low_three_bits>(bits, value);
}

extern "C" void bb_leaf_stores_upper_half_mask_qword(uint64_t *mask)
{
    *mask = upper_half_mask;
}

extern "C" bool bb_leaf_dword_at_0x98_below_dword_at_0x88(const Counted *object)
{
    return object->count < object->limit;
}

extern "C" bool bb_leaf_dword_at_0x124_is_one(const StateAt0x124 *object)
{
    return object->state == state_one;
}

extern "C" uint32_t bb_leaf_pointer_at_0x18_set_as_dword(const LinkAt0x18 *object)
{
    return object->link != nullptr;
}

extern "C" bool bb_leaf_sets_byte_at_0xc_returning_whether_it_was_set(Once *object)
{
    if (object->done != 0)
        return true;
    object->done = 1;
    return false;
}

extern "C" int64_t bb_leaf_signed_dword_at_0x24_when_byte_at_0x20_set_else_zero(const OptionalDword *object)
{
    return object->present != 0 ? object->value : 0;
}

extern "C" uint64_t bb_leaf_qword_at_0x60_when_pointer_at_0x40_set_else_zero(const OptionalQword *object)
{
    return object->present ? object->value : 0;
}

extern "C" uint32_t bb_leaf_dword_at_0x28_of_object_at_0x28_or_zero(const Holder<at_0x28, DwordAt0x28> *holder)
{
    return field_or(holder, no_dword);
}

extern "C" uint64_t bb_leaf_qword_at_8_of_object_at_0x70_or_zero(const QwordHolderAt0x70 *holder)
{
    return field_or(holder, no_qword);
}

extern "C" uint64_t bb_leaf_qword_at_8_of_object_at_8_or_zero(const Holder<at_0x8, QwordAt8> *holder)
{
    return field_or(holder, no_qword);
}

extern "C" int32_t bb_leaf_dword_at_0xc_of_object_at_0_or_minus_one(const Holder<at_0x0, SignedDwordAt0xc> *holder)
{
    return field_or(holder, no_signed_dword);
}

extern "C" int32_t bb_leaf_dword_at_8_of_object_at_0_or_minus_one(const Holder<at_0x0, SignedDwordAt8> *holder)
{
    return field_or(holder, no_signed_dword);
}
