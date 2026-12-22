// SPDX-License-Identifier: GPL-2.0-or-later
// The family binds_resource_layout_to_stage (symbols/families.csv): the graphics layer's resource
// binder gives one pipeline stage (callers pass the stage as a constant) a new resource layout, or
// none. A layout has three groups of slots, each with a mask of the slots it uses and, per slot, the
// index of its resource in the layout's resource table; the stage copies each mask and the
// resources its set slots select, marks every slot dirty, and turns the layout's two marked slots
// into bits (none for a slot past a group's 64). Without a layout the masks and the dirty mask are
// cleared. Returns false when the stage already has the layout.
//
// The third group has room for 58 resources, but its copy follows every set bit of the mask: bits
// 58 and 59 land on the marked bits (rewritten just after), 60 to 63 on the next stage. The game's
// layouts are expected to stay below 58; past it this writes where the game writes.
#include <cstddef>
#include <cstdint>

namespace {

enum SlotGroup { first_group, second_group, third_group, slot_group_count };
constexpr int slots_per_group = 64;
// The third group stops short: its tail holds the marked slots (layout) and their bits (stage).
constexpr int last_group_slots = 58;
constexpr int last_group_indices = 59;
constexpr int64_t every_slot_dirty = -1;
// Each copy serves one stage; callers pass stages 1 to 5. Stage 0 is assumed from the indexing,
// nothing here uses it.
constexpr int stage_count = 6;

struct ResourceLayout {
    uint64_t slot_masks[slot_group_count];
    uint8_t first_indices[slots_per_group];
    uint8_t second_indices[slots_per_group];
    uint8_t third_indices[last_group_indices];
    uint8_t first_marked_slot;
    uint8_t second_marked_slot;
    uint8_t unknown_0xd5[3];
    const uint64_t *resources;
};
static_assert(offsetof(ResourceLayout, first_marked_slot) == 0xd3 && offsetof(ResourceLayout, resources) == 0xd8);

struct StageBindings {
    uint8_t unknown_0x00[0x18];
    int64_t dirty_mask;
    const ResourceLayout *layout;
    uint8_t unknown_0x28[0x20];
    uint64_t slot_masks[slot_group_count];
    uint64_t first_resources[slots_per_group];
    uint64_t second_resources[slots_per_group];
    uint64_t third_resources[last_group_slots];
    uint64_t first_marked_bit;
    uint64_t second_marked_bit;
};
static_assert(sizeof(StageBindings) == 0x640 && offsetof(StageBindings, first_marked_bit) == 0x630);

struct ResourceBinder {
    uint8_t unknown_0x00[0x18];
    StageBindings stages[stage_count];
};

// Stores a group's mask, then each set slot's resource.
void bind_slot_group(uint64_t *resources_out, uint64_t *mask_out, uint64_t mask, const uint8_t *indices,
                     const uint64_t *resources)
{
    *mask_out = mask;
    while (mask) {
        const unsigned slot = __builtin_ctzll(mask);
        resources_out[slot] = resources[indices[slot]];
        mask -= uint64_t{1} << slot;
    }
}

uint64_t slot_bit(uint8_t slot)
{
    return slot < slots_per_group ? uint64_t{1} << slot : 0;
}

}  // namespace

extern "C" bool bb_engine_binds_resource_layout_to_stage(ResourceBinder *binder, uint32_t stage,
                                                         const ResourceLayout *layout)
{
    StageBindings &bindings = binder->stages[stage];
    if (bindings.layout == layout)
        return false;
    if (!layout) {
        for (uint64_t &mask : bindings.slot_masks)
            mask = 0;
        bindings.dirty_mask = 0;
    } else {
        const uint64_t *resources = layout->resources;
        bind_slot_group(bindings.first_resources, &bindings.slot_masks[first_group], layout->slot_masks[first_group],
                        layout->first_indices, resources);
        bind_slot_group(bindings.second_resources, &bindings.slot_masks[second_group], layout->slot_masks[second_group],
                        layout->second_indices, resources);
        bind_slot_group(bindings.third_resources, &bindings.slot_masks[third_group], layout->slot_masks[third_group],
                        layout->third_indices, resources);
        bindings.dirty_mask = every_slot_dirty;
        bindings.first_marked_bit = slot_bit(layout->first_marked_slot);
        bindings.second_marked_bit = slot_bit(layout->second_marked_slot);
    }
    bindings.layout = layout;
    return true;
}
