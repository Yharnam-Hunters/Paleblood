// SPDX-License-Identifier: GPL-2.0-or-later
// Fixed-layout leaf families (symbols/families.csv): every member of each is the same bytes.
//
// resets_pointer_count_and_index resets a 16-byte record to a null pointer, a zero 32-bit count
// and an index of all bits set (none); the field names come from the stored values. The original
// builds the two dwords as one 64-bit constant in rax and stores it, so rax is scratch.
//
// clears_three_qwords stores 0 in the first three 64-bit fields of its object, last first.
//
// copies_two_vectors_from_pointer_at_0x10 returns, through the result pointer it gets first (a
// class the ABI returns in memory), a copy of the two 16-byte vectors the pointer at +0x10 of its
// second argument points at. The first vector is stored before the second is read, so a result
// that overlaps the source sees the first store; the result pointer comes back in rax.
//
// clears_three_qwords leaves rax as it was.
#include <cstdint>

namespace {

struct PointerCountIndex {
    void *pointer;
    uint32_t count;
    uint32_t index;
};
static_assert(sizeof(PointerCountIndex) == 0x10);

constexpr uint32_t no_index = UINT32_MAX;

struct ThreeQwords {
    uint64_t first;
    uint64_t second;
    uint64_t third;
};

struct alignas(16) Vector4 {
    float lanes[4];
};

struct VectorPair {
    Vector4 first;
    Vector4 second;
};

struct OwnerOfVectorPair {
    uint8_t unknown_0x0[0x10];
    const VectorPair *pair;
};

} // namespace

extern "C" void bb_leaf_resets_pointer_count_and_index(PointerCountIndex *record)
{
    record->pointer = nullptr;
    record->count = 0;
    record->index = no_index;
}

extern "C" void bb_leaf_clears_three_qwords(ThreeQwords *object)
{
    object->third = 0;
    object->second = 0;
    object->first = 0;
}

extern "C" VectorPair *bb_leaf_copies_two_vectors_from_pointer_at_0x10(VectorPair *result,
                                                                       const OwnerOfVectorPair *owner)
{
    const VectorPair *pair = owner->pair;
    result->first = pair->first;
    result->second = pair->second;
    return result;
}
