// SPDX-License-Identifier: GPL-2.0-or-later
// Fixed-layout leaf families (symbols/families.csv): every member of each is the same bytes.
//
// forwards_to_member_at_0x90_slot_0x18_or_minus_one and forwards_to_member_at_0x18_slot_0x18_or_minus_one
// tail-call slot 0x18 of the object at +0x90 or +0x18 with that object alone, and return
// 0xffffffff (-1) when there is none. forwards_to_member_at_8_slot_0x10_if_present tail-calls slot
// 0x10 of the object at +8 with the other arguments as they came, and returns without a call when
// there is none.
//
// qword_through_pointer_at_0x18_of_nullable_object and signed_word_through_pointer_at_0x18_or_minus_one
// read through the pointer at +0x18 of an object that may itself be null: a qword (0 for either
// null), or the signed 16-bit value at 8 of what it points at (-1 for either null).
//
// range_length_at_0x10_with_low_bit_or_zero gives 0 for an empty range of bytes (begin at 0x10,
// end at 0x18) and otherwise its length with bit 0 set. chained_qword_below_limit_at_0x58 compares
// the value three pointers away with the limit at 0x58 (unsigned). kind_at_0x34_outside_0_2_4 is
// false for kinds 0, 2 and 4 and true for every other kind.
//
// The structs below are only what each family touches; the names come from how the values are
// used here, and what the records are is not traced.
#include <cstddef>
#include <cstdint>

#include "forwarding.h"
#include "virtual_call.h"

namespace {

constexpr uint32_t no_member = 0xffffffffu;
constexpr std::size_t member_slot = 0x18;
using MemberMethod = uint32_t (*)(void *member);

struct OwnerOfMemberAt0x90 {
    uint8_t unknown_0x0[0x90];
    void *member;
};
static_assert(offsetof(OwnerOfMemberAt0x90, member) == 0x90);

struct OwnerOfMemberAt0x18 {
    uint8_t unknown_0x0[0x18];
    void *member;
};
static_assert(offsetof(OwnerOfMemberAt0x18, member) == 0x18);

uint32_t call_member_or_minus_one(void *member)
{
    if (!member)
        return no_member;
    return virtual_function<member_slot, MemberMethod>(member)(member);
}

struct QwordHolder {
    uint8_t unknown_0x0[0x18];
    const uint64_t *value;
};
static_assert(offsetof(QwordHolder, value) == 0x18);

struct SignedWordRecord {
    uint8_t unknown_0x0[0x8];
    int16_t value;
};
static_assert(offsetof(SignedWordRecord, value) == 0x8);

struct SignedWordHolder {
    uint8_t unknown_0x0[0x18];
    const SignedWordRecord *record;
};
static_assert(offsetof(SignedWordHolder, record) == 0x18);

constexpr int32_t no_signed_word = -1;

struct ByteRange {
    uint8_t unknown_0x0[0x10];
    const uint8_t *begin;
    const uint8_t *end;
};
static_assert(offsetof(ByteRange, begin) == 0x10);
static_assert(offsetof(ByteRange, end) == 0x18);

constexpr uint64_t length_mark = 1;

struct ChainEnd {
    uint8_t unknown_0x0[0x18];
    uint64_t value;
};
static_assert(offsetof(ChainEnd, value) == 0x18);

struct ChainMiddle {
    uint8_t unknown_0x0[0x10];
    const ChainEnd *end;
};
static_assert(offsetof(ChainMiddle, end) == 0x10);

struct ChainStart {
    const ChainMiddle *middle;
};

struct LimitedChain {
    uint8_t unknown_0x0[0x10];
    const ChainStart *start;
    uint8_t unknown_0x18[0x40];
    uint64_t limit;
};
static_assert(offsetof(LimitedChain, start) == 0x10);
static_assert(offsetof(LimitedChain, limit) == 0x58);

struct KindRecord {
    uint8_t unknown_0x0[0x34];
    uint32_t kind;
};
static_assert(offsetof(KindRecord, kind) == 0x34);

constexpr uint32_t excluded_kinds = 0x15; // kinds 0, 2 and 4
constexpr uint32_t last_excluded_kind = 4;

struct OwnerOfForwardMember {
    uint8_t unknown_0x0[0x8];
    void *member;
};
static_assert(offsetof(OwnerOfForwardMember, member) == 0x8);

constexpr std::size_t forwarded_slot = 0x10;

} // namespace

extern "C" uint32_t bb_leaf_forwards_to_member_at_0x90_slot_0x18_or_minus_one(const OwnerOfMemberAt0x90 *owner)
{
    return call_member_or_minus_one(owner->member);
}

extern "C" uint32_t bb_leaf_forwards_to_member_at_0x18_slot_0x18_or_minus_one(const OwnerOfMemberAt0x18 *owner)
{
    return call_member_or_minus_one(owner->member);
}

extern "C" uint64_t bb_leaf_qword_through_pointer_at_0x18_of_nullable_object(const QwordHolder *holder)
{
    if (!holder || !holder->value)
        return 0;
    return *holder->value;
}

extern "C" int32_t bb_leaf_signed_word_through_pointer_at_0x18_or_minus_one(const SignedWordHolder *holder)
{
    if (holder && holder->record)
        return holder->record->value;
    return no_signed_word;
}

extern "C" uint64_t bb_leaf_range_length_at_0x10_with_low_bit_or_zero(const ByteRange *range)
{
    if (range->begin == range->end)
        return 0;
    return static_cast<uint64_t>(range->end - range->begin) | length_mark;
}

extern "C" bool bb_leaf_chained_qword_below_limit_at_0x58(const LimitedChain *chain)
{
    return chain->start->middle->end->value < chain->limit;
}

extern "C" bool bb_leaf_kind_at_0x34_outside_0_2_4(const KindRecord *record)
{
    uint32_t kind = record->kind;
    if (kind <= last_excluded_kind && ((excluded_kinds >> kind) & 1))
        return false;
    return true;
}

// Takes its object as void * so that the forwarded call has its own signature (musttail).
extern "C" void bb_leaf_forwards_to_member_at_8_slot_0x10_if_present(void *object, uint64_t second, uint64_t third,
                                                                     uint64_t fourth, uint64_t fifth, uint64_t sixth)
{
    using ForwardedMethod = void (*)(void *member, uint64_t second, uint64_t third, uint64_t fourth, uint64_t fifth,
                                     uint64_t sixth);
    void *member = static_cast<const OwnerOfForwardMember *>(object)->member;
    if (!member)
        return;
    BB_TAIL_CALL return virtual_function<forwarded_slot, ForwardedMethod>(member)(member, second, third, fourth, fifth,
                                                                                 sixth);
}
