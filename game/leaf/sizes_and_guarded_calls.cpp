// SPDX-License-Identifier: GPL-2.0-or-later
// Fixed-layout leaf families (symbols/families.csv): every member of each is the same bytes.
//
// stores_pointer_flagged_count_and_last_index fills a 16-byte record with a pointer, its third
// argument with bit 31 set (named a capacity here) and the index of the last of its fourth
// argument's entries (the count less one, wrapping).
//
// resets_pending_state_unless_kept clears the 32-bit field at 0x1c; unless asked to keep the
// rest, it also raises the byte flag at 8 and clears the 32-bit field at 0x20.
//
// masked_dword_through_pointer_at_0x10_or_fallback returns the low 23 bits of the dword that the
// object at +0x10 points at through its own +0x100, or the object's own dword at 0xc when there
// is no object at +0x10.
//
// The size_of_* families give a byte size from a list: a count at 0x18 above 1 gives 8 bytes per
// entry plus 4; a count of 1 or less gives 0 when the tested entry (the first, or the one at the
// given index) is zero and 4 otherwise. The float lists compare with 0.0, so -0.0 gives 0 and a
// NaN gives 4. size_from_member_at_0x28_slot_0x48 asks the object at +0x28 (slot 0x48, called
// with 0) and adds 4 to a nonzero answer; with no object there it is 8.
//
// The forwards_* families tail-call a virtual slot with the arguments they got: the first slot
// of the object at +0x20 (0x80000004 without one), and slot 0x48 of the second argument with the
// 32-bit third argument (0 without one).
//
// The structs below are only what each family reads; what the records are is not traced here.
#include <cstddef>
#include <cstdint>

#include "virtual_call.h"

namespace {

struct PointerFlaggedCount {
    void *pointer;
    uint32_t flagged_capacity;
    int32_t last_index;
};
static_assert(sizeof(PointerFlaggedCount) == 0x10);

constexpr uint32_t capacity_flag = 0x80000000u;

struct PendingState {
    uint8_t unknown_0x0[0x8];
    bool pending;
    uint8_t unknown_0x9[0x13];
    uint32_t first_value;
    uint32_t second_value;
};
static_assert(offsetof(PendingState, pending) == 0x8);
static_assert(offsetof(PendingState, first_value) == 0x1c);
static_assert(offsetof(PendingState, second_value) == 0x20);

struct MaskedWordSource {
    uint8_t unknown_0x0[0x100];
    const uint32_t *word;
};
static_assert(offsetof(MaskedWordSource, word) == 0x100);

struct MaskedWordOwner {
    uint8_t unknown_0x0[0xc];
    uint32_t fallback;
    const MaskedWordSource *source;
};
static_assert(offsetof(MaskedWordOwner, fallback) == 0xc);
static_assert(offsetof(MaskedWordOwner, source) == 0x10);

constexpr uint32_t low_23_bits = 0x7fffff;

template <typename Entry>
struct SizedList {
    uint8_t unknown_0x0[0x10];
    const Entry *entries;
    int32_t count;
};
static_assert(offsetof(SizedList<uint32_t>, entries) == 0x10);
static_assert(offsetof(SizedList<uint32_t>, count) == 0x18);

constexpr uint32_t list_header_bytes = 4;
constexpr uint32_t bytes_per_entry = 8;

template <typename Entry>
uint32_t size_of_list(const SizedList<Entry> *list, uint32_t tested)
{
    if (list->count <= 1) {
        const Entry *entries = list->entries;
        return entries[tested] == 0 ? 0 : list_header_bytes;
    }
    return list->count * bytes_per_entry + list_header_bytes;
}

struct OwnerOfSizedObject {
    uint8_t unknown_0x0[0x28];
    void *sized;
};
static_assert(offsetof(OwnerOfSizedObject, sized) == 0x28);

constexpr std::size_t size_slot = 0x48;
constexpr uint32_t answer_extra_bytes = 4;
constexpr uint32_t size_without_object = 8;
using SizeMethod = uint32_t (*)(void *object, uint32_t);

struct OwnerOfForwardTarget {
    uint8_t unknown_0x0[0x20];
    void *target;
};
static_assert(offsetof(OwnerOfForwardTarget, target) == 0x20);

constexpr uint64_t error_no_target = 0x80000004u;
constexpr std::size_t first_slot = 0;
constexpr std::size_t dword_method_slot = 0x48;

} // namespace

extern "C" void bb_leaf_stores_pointer_flagged_count_and_last_index(PointerFlaggedCount *record, void *pointer,
                                                                    uint32_t capacity, int32_t count)
{
    record->pointer = pointer;
    record->flagged_capacity = capacity | capacity_flag;
    record->last_index = static_cast<int32_t>(static_cast<uint32_t>(count) - 1); // wraps at the lowest count
}

// keep is a bool in its low byte only: the original tests that byte alone, so the upper bits of
// the register are not part of it (a bool parameter would let a compiler test more of them).
extern "C" void bb_leaf_resets_pending_state_unless_kept(PendingState *state, uint32_t keep)
{
    state->first_value = 0;
    if (static_cast<uint8_t>(keep) == 0) {
        state->pending = true;
        state->second_value = 0;
    }
}

extern "C" uint32_t bb_leaf_masked_dword_through_pointer_at_0x10_or_fallback(const MaskedWordOwner *owner)
{
    if (owner->source)
        return *owner->source->word & low_23_bits;
    return owner->fallback;
}

extern "C" uint32_t bb_leaf_size_of_dword_list_at_0x10(const SizedList<uint32_t> *list)
{
    return size_of_list(list, 0);
}

extern "C" uint32_t bb_leaf_size_of_float_list_at_0x10(const SizedList<float> *list)
{
    return size_of_list(list, 0);
}

extern "C" uint32_t bb_leaf_size_of_indexed_float_list_at_0x10(const SizedList<float> *list, uint32_t index)
{
    return size_of_list(list, index);
}

extern "C" uint32_t bb_leaf_size_from_member_at_0x28_slot_0x48(const OwnerOfSizedObject *owner)
{
    void *sized = owner->sized;
    if (!sized)
        return size_without_object;
    uint32_t size = virtual_function<size_slot, SizeMethod>(sized)(sized, 0);
    return size ? size + answer_extra_bytes : 0;
}

// Takes its object as void * so that the forwarded call has its own signature (musttail).
extern "C" uint64_t bb_leaf_forwards_to_member_at_0x20_or_returns_error(void *object, uint64_t second, uint64_t third,
                                                                         uint64_t fourth, uint64_t fifth, uint64_t sixth)
{
    void *target = static_cast<const OwnerOfForwardTarget *>(object)->target;
    if (!target)
        return error_no_target;
    BB_TAIL_CALL return virtual_function<first_slot>(target)(target, second, third, fourth, fifth, sixth);
}

extern "C" uint64_t bb_leaf_forwards_dword_to_second_argument_slot_0x48(void *self, void *target, uint32_t value)
{
    using DwordMethod = uint64_t (*)(void *object, uint32_t value);
    (void)self;
    if (!target)
        return 0;
    return virtual_function<dword_method_slot, DwordMethod>(target)(target, value);
}
