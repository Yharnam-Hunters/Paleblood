// SPDX-License-Identifier: GPL-2.0-or-later
// Fixed-layout leaf families (symbols/families.csv): every member of each is the same bytes.
//
// marks_hit_when_armed_pair_matches: an armed record whose two 32-bit keys equal the arguments
// is marked hit (true); otherwise nothing changes (false).
//
// advances_state_unless_blocked: a blocked record's state becomes 8; an unblocked one with
// nothing pending at 0x28 counts its state up and is marked as advanced.
//
// reports_size_or_clears_dword_output: a query in the shape of (self, key, kind, output, size).
// Without an output it reports the size of a dword output (4) and returns true; with one, for
// kind 1 and a size of at least 4, it clears the output dword. Every other path returns false,
// the clearing one included.
//
// versioned_qword_at_0x70_or_0xb8 and versioned_qword_from_pair_at_0x10 pick a qword by the
// layout version their context (+8) points at through +0x88: version 3 and later use the newer
// field. The first reads its data at +0x10 in the layout of that version; the second returns 0
// without a pair at +0x10.
//
// passes_zero_to_0x88_of_what_0x38_returns asks its object (slot 0x38) for an inner object and
// tail-calls the inner object's slot 0x88 with 0.
//
// The names below (keys, state, layout version) come from how the fields are used here; what
// the records are is not traced.
#include <cstddef>
#include <cstdint>

#include "virtual_call.h"

namespace {

struct ArmedPair {
    uint8_t unknown_0x0[0x10];
    int32_t second_key;
    int32_t first_key;
    bool hit;
    uint8_t armed; // any nonzero byte arms the pair
};
static_assert(offsetof(ArmedPair, second_key) == 0x10);
static_assert(offsetof(ArmedPair, first_key) == 0x14);
static_assert(offsetof(ArmedPair, hit) == 0x18);
static_assert(offsetof(ArmedPair, armed) == 0x19);

struct AdvancingState {
    uint8_t unknown_0x0[0xc];
    uint32_t state;
    uint8_t unknown_0x10[0x8];
    bool advanced;
    uint8_t unknown_0x19[0xf];
    void *pending;
    uint8_t unknown_0x30[0x10];
    uint8_t blocked; // any nonzero byte blocks the state
};
static_assert(offsetof(AdvancingState, state) == 0xc);
static_assert(offsetof(AdvancingState, advanced) == 0x18);
static_assert(offsetof(AdvancingState, pending) == 0x28);
static_assert(offsetof(AdvancingState, blocked) == 0x40);

constexpr uint32_t blocked_state = 8;

constexpr uint64_t dword_output_size = 4;
constexpr int32_t dword_output_kind = 1;

struct LayoutVersion {
    uint32_t version;
};

struct VersionedContext {
    uint8_t unknown_0x0[0x88];
    const LayoutVersion *layout;
};
static_assert(offsetof(VersionedContext, layout) == 0x88);

constexpr uint32_t layout_version_3 = 3;

bool uses_version_3_layout(const VersionedContext *context)
{
    return context->layout->version >= layout_version_3;
}

struct DataBeforeVersion3 {
    uint8_t unknown_0x0[0x70];
    uint64_t value;
};
static_assert(offsetof(DataBeforeVersion3, value) == 0x70);

struct DataFromVersion3 {
    uint8_t unknown_0x0[0xb8];
    uint64_t value;
};
static_assert(offsetof(DataFromVersion3, value) == 0xb8);

// The data at +0x10 is read in the layout of the context's version.
struct VersionedDataOwner {
    uint8_t unknown_0x0[0x8];
    const VersionedContext *context;
    const void *data;
};
static_assert(offsetof(VersionedDataOwner, context) == 0x8);
static_assert(offsetof(VersionedDataOwner, data) == 0x10);

struct VersionedPair {
    uint64_t before_version_3;
    uint64_t from_version_3;
};
static_assert(offsetof(VersionedPair, from_version_3) == 0x8);

struct VersionedPairOwner {
    uint8_t unknown_0x0[0x8];
    const VersionedContext *context;
    const VersionedPair *pair;
};
static_assert(offsetof(VersionedPairOwner, context) == 0x8);
static_assert(offsetof(VersionedPairOwner, pair) == 0x10);

constexpr std::size_t inner_slot = 0x38;
constexpr std::size_t zero_call_slot = 0x88;
using InnerQuery = void *(*)(void *object);
using InnerMethod = uint64_t (*)(void *inner, uint64_t argument);

} // namespace

extern "C" bool bb_leaf_marks_hit_when_armed_pair_matches(ArmedPair *pair, int32_t first_key, int32_t second_key)
{
    if (pair->armed != 0 && pair->first_key == first_key && pair->second_key == second_key) {
        pair->hit = true;
        return true;
    }
    return false;
}

extern "C" void bb_leaf_advances_state_unless_blocked(AdvancingState *state)
{
    if (state->blocked != 0) {
        state->state = blocked_state;
        return;
    }
    if (!state->pending) {
        state->state++;
        state->advanced = true;
    }
}

extern "C" bool bb_leaf_reports_size_or_clears_dword_output(void *self, const void *key, int32_t kind,
                                                            uint32_t *output, uint64_t *size)
{
    (void)self;
    (void)key;
    if (!output) {
        *size = dword_output_size;
        return true;
    }
    if (kind == dword_output_kind && *size >= dword_output_size)
        *output = 0;
    return false;
}

extern "C" uint64_t bb_leaf_versioned_qword_at_0x70_or_0xb8(const VersionedDataOwner *owner)
{
    if (uses_version_3_layout(owner->context))
        return static_cast<const DataFromVersion3 *>(owner->data)->value;
    return static_cast<const DataBeforeVersion3 *>(owner->data)->value;
}

extern "C" uint64_t bb_leaf_versioned_qword_from_pair_at_0x10(const VersionedPairOwner *owner)
{
    const VersionedPair *pair = owner->pair;
    if (!pair)
        return 0;
    if (uses_version_3_layout(owner->context))
        return pair->from_version_3;
    return pair->before_version_3;
}

extern "C" uint64_t bb_leaf_passes_zero_to_0x88_of_what_0x38_returns(void *object)
{
    void *inner = virtual_function<inner_slot, InnerQuery>(object)(object);
    return virtual_function<zero_call_slot, InnerMethod>(inner)(inner, 0);
}
