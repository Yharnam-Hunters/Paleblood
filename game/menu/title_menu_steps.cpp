// SPDX-License-Identifier: GPL-2.0-or-later
// Menu: four entries of the title menu's step table (title_menu_step.h): the step that opens the
// menu file, one that resets two fields of the menu state, the per-frame update of the eight
// members, and the release step that frees the members and ends in state -1.
#include "title_menu_step.h"

using menu::title::TitleMember;
using menu::title::TitleMenuStep;

namespace {

constexpr int32_t updates_paused_value = 1;
// The release step frees nothing until its frame count reaches this.
constexpr int32_t release_frame = 2;

// The order the update step calls the members in: +0x78 and +0x80 first, then the others by address.
constexpr size_t update_order[menu::title::member_count] = {4, 5, 0, 1, 2, 3, 6, 7};

}  // namespace

// The first step: resets the file slot, opens the menu file into it and keeps what the open returns,
// then moves on (or to state 8 when closing).
extern "C" void bb_menu_title_step_open_01d30820(TitleMenuStep *step)
{
    menu::title::reset_file_slot(&step->file_0x28);
    step->unknown_0x41 = 0;
    ai::area_block::SprjFile *file = menu::title::require_sprj_file();
    step->opened_0x48 = menu::title::open_file(file, menu::title::menu_file_path.address(), &step->file_0x28);
    menu::title::advance_unless_closing(step);
}

// Calls 0x01b6b100, sets the two menu state fields to -1 and moves on. It does not check closing.
extern "C" void bb_menu_title_step_clear_pair_01d30c40(TitleMenuStep *step)
{
    menu::title::clear_pair(step);
}

// Every frame: updates the members with the frame time (unless the menu state pauses it), then, when
// closing, moves on once no member holds a list entry. Each member pointer is read again before use.
// The closing scan reads every member's list in the update order and decides only after the last
// one, as the original does: it does not stop at the first member that holds an entry.
extern "C" void bb_menu_title_step_update_members_01d30c80(TitleMenuStep *step, float frame_time)
{
    if (menu::title::menu_state()->updates_paused != updates_paused_value) {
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
        if (member && !menu::title::list_empty(member))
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
            menu::title::member_before_release(member);
            menu::title::destroy_member(member);
        }
    }
    if (TitleMember *member = step->member_0x50) {
        menu::title::destroy_member(member);
        step->member_0x50 = nullptr;
    }
    step->state = menu::title::state_released;
}
