// SPDX-License-Identifier: GPL-2.0-or-later
// Menu: four entries of the title menu's step table (title_menu_step.h): the step that opens the
// menu file, one that resets two fields of the menu state, the per-frame update of the eight
// members, and the release step that frees the members and ends in state -1.
#include "title_menu_step.h"

#include "../ai/area_block_step.h"
#include "../engine/allocator.h"
#include "../engine/buffer_release.h"
#include "../engine/engine.h"
#include "scaleform_glue.h"

using menu::title::TitleMember;
using menu::title::TitleMenuStep;

namespace {

// The menu state in the global at 0x05962878 (menu::scaleform::menu_state_instance), seen only as
// far as the fields these steps use; what they mean is not established.
struct TitleMenuState {
    uint8_t unknown_0x000[0x16c];
    int32_t unknown_0x16c;
    int32_t unknown_0x170;
    uint8_t unknown_0x174[0x16c];
    int32_t updates_paused;   // exactly 1: the update step leaves the members alone (name inferred)
};
static_assert(offsetof(TitleMenuState, unknown_0x16c) == 0x16c && offsetof(TitleMenuState, unknown_0x170) == 0x170);
static_assert(offsetof(TitleMenuState, updates_paused) == 0x2e0);
constexpr int32_t menu_state_field_unset = -1;
constexpr int32_t updates_paused_value = 1;
// The release step frees nothing until its frame count reaches this.
constexpr int32_t release_frame = 2;

TitleMenuState *menu_state()
{
    return reinterpret_cast<TitleMenuState *>(menu::scaleform::menu_state_instance.get());
}

// Run on the file slot at +0x28 before it is opened again (what it does to the slot is not
// established).
RT_ORIGINAL(0x0137ebc0, reset_file_slot, void(void **slot));
// Opens a file of the SprjFile singleton by path into the slot it is given, and returns an object.
RT_ORIGINAL(0x018250a0, open_file, void *(ai::area_block::SprjFile *, const char16_t *path, void **slot));
// u"menu:/menu.drb"
RT_GLOBAL(0x04d875b8, menu_file_path, const char16_t);
// Called with the step object before the menu state fields are reset (what it does is not established).
RT_ORIGINAL(0x01b6b100, before_menu_state_reset, void(TitleMenuStep *));
// Called on each of the eight members before it is destroyed (what it does is not established).
RT_ORIGINAL(0x010df4f0, member_before_release, void(TitleMember *));

// The SprjFile singleton, as the derived singleton check takes it: reported by name when missing,
// then read again (the second read is used whatever it holds).
ai::area_block::SprjFile *require_sprj_file()
{
    using namespace ai::area_block;
    SprjFile *file = sprj_file_instance.get();
    if (!file) {
        engine::fatal_error(derived_singleton_check_file.address(), derived_singleton_check_line,
                            engine::singleton_check_message.address(), sprj_file_name.address());
        file = sprj_file_instance.get();
    }
    return file;
}

// Destroys a member and hands its memory back to the heap that owns it (found before the destroy).
void destroy_member(TitleMember *member)
{
    engine::Allocator *heap = engine::heap_owning(member);
    member->vtable->destroy(member);
    heap->free(member);
}

// A member whose list holds no entry. The entry count is the low 32 bits of the byte length over 16,
// as the original tests it. The two bounds are read through volatile (end, then begin, as the
// original) so the compiler keeps every read: the closing scan reads all eight lists, and a read it
// skipped would show in the memory the call touches.
bool list_empty(const TitleMember *member)
{
    uint8_t *end = *static_cast<uint8_t *const volatile *>(&member->list_end);
    uint8_t *begin = *static_cast<uint8_t *const volatile *>(&member->list_begin);
    uint64_t length = reinterpret_cast<uintptr_t>(end) - reinterpret_cast<uintptr_t>(begin);
    return static_cast<uint32_t>(length / menu::title::member_list_entry_size) == 0;
}

// The order the update step calls the members in: +0x78 and +0x80 first, then the others by address.
constexpr size_t update_order[menu::title::member_count] = {4, 5, 0, 1, 2, 3, 6, 7};

}  // namespace

// The first step: resets the file slot, opens the menu file into it and keeps what the open returns,
// then moves on (or to state 8 when closing).
extern "C" void bb_menu_title_step_open_01d30820(TitleMenuStep *step)
{
    reset_file_slot(&step->file_0x28);
    step->unknown_0x41 = 0;
    ai::area_block::SprjFile *file = require_sprj_file();
    step->opened_0x48 = open_file(file, menu_file_path.address(), &step->file_0x28);
    menu::title::advance_unless_closing(step);
}

// Calls 0x01b6b100, sets the two menu state fields to -1 and moves on. It does not check closing.
extern "C" void bb_menu_title_step_clear_pair_01d30c40(TitleMenuStep *step)
{
    before_menu_state_reset(step);
    TitleMenuState *state = menu_state();
    state->unknown_0x16c = menu_state_field_unset;
    state->unknown_0x170 = menu_state_field_unset;
    step->unknown_0x41 = 1;
    menu::title::advance(step);
}

// Every frame: updates the members with the frame time (unless the menu state pauses it), then, when
// closing, moves on once no member holds a list entry. Each member pointer is read again before use.
// The closing scan reads every member's list in the update order and decides only after the last
// one, as the original does: it does not stop at the first member that holds an entry.
extern "C" void bb_menu_title_step_update_members_01d30c80(TitleMenuStep *step, float frame_time)
{
    if (menu_state()->updates_paused != updates_paused_value) {
        for (size_t index : update_order) {
            if (TitleMember *member = step->members[index])
                member->vtable->update(member, frame_time);
        }
    }
    if (!step->closing)
        return;
    bool all_empty = true;
    for (size_t index : update_order) {
        TitleMember *member = step->members[index];
        if (member && !list_empty(member))
            all_empty = false;
    }
    if (!all_empty)
        return;
    step->state = static_cast<int32_t>(static_cast<uint32_t>(step->state) + 1);
    step->frames = 0;
}

// The release step: waits until it has run twice (the frame count is a 32-bit add that wraps), then
// frees the eight members without clearing their pointers, frees the member at +0x50 (without
// 0x010df4f0) and clears that one, and leaves the object in state -1.
extern "C" void bb_menu_title_step_release_members_01d30e80(TitleMenuStep *step)
{
    step->frames = static_cast<int32_t>(static_cast<uint32_t>(step->frames) + 1);
    if (step->frames < release_frame)
        return;
    for (TitleMember *member : step->members) {
        if (member) {
            member_before_release(member);
            destroy_member(member);
        }
    }
    if (TitleMember *member = step->member_0x50) {
        destroy_member(member);
        step->member_0x50 = nullptr;
    }
    step->state = menu::title::state_released;
}
