// SPDX-License-Identifier: GPL-2.0-or-later
// Engine: a virtual test (the vtable slot at 0x05787718) of
// whether two items may interact. Each item carries a filter word: its low six bits are a
// layer, bits 6 and 7 a group. The filter object holds one 64-bit mask per layer; what the items,
// the layers and the groups are is not established, so they are named after what the code does.
#include <cstddef>
#include <cstdint>

namespace {

constexpr uint32_t layer_count = 64;
constexpr uint32_t layer_mask = layer_count - 1;
constexpr uint32_t group_shift = 6;
constexpr uint32_t group_mask = 0x3;

struct PairFilter {
    const void *vtable;
    uint8_t unknown_0x08[0x8];
    uint64_t layers_allowed[layer_count];   // bit L of entry K: layer K may meet layer L
};
static_assert(offsetof(PairFilter, layers_allowed) == 0x10);

struct FirstItem {
    uint8_t unknown_0x00[0x4];
    uint32_t filter_word;
};
static_assert(offsetof(FirstItem, filter_word) == 0x4);

struct SecondItem {
    uint8_t unknown_0x00[0x44];
    uint32_t filter_word;
};
static_assert(offsetof(SecondItem, filter_word) == 0x44);

uint32_t layer_of(uint32_t filter_word) { return filter_word & layer_mask; }
uint32_t group_of(uint32_t filter_word) { return (filter_word >> group_shift) & group_mask; }

}  // namespace

// True when the first item's layer allows the second's and the two are not in the same nonzero
// group (group 0 meets every group). The second argument is not read.
extern "C" bool bb_engine_pair_filter_allows_01bf8030(const PairFilter *filter, const void * /*unused*/,
                                                      const FirstItem *first, const SecondItem *second)
{
    const uint32_t first_word = first->filter_word;
    const uint32_t second_word = second->filter_word;
    if (((filter->layers_allowed[layer_of(first_word)] >> layer_of(second_word)) & 1) == 0)
        return false;
    const uint32_t first_group = group_of(first_word);
    const uint32_t second_group = group_of(second_word);
    return first_group == 0 || second_group == 0 || first_group != second_group;
}
