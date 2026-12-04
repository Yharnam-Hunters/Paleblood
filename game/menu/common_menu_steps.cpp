// SPDX-License-Identifier: GPL-2.0-or-later
// Menu: four entries of the common menu's step table. The constructor that registers the
// CommonMenuStep name (0x01d2c520) fills it the way the title menu's constructor fills its own, and
// the object has the title one's header (title_menu_step.h). These are the step that opens the
// texture slots and two menu files, one that resets two fields of the menu state (the title step's
// body), the per-frame update of the members, and the release step that frees them and ends in
// state -1. What the members, the texture slots and the queries are is not established: they are
// named after their place.
#include "title_menu_step.h"

#include "../engine/container.h"
#include "../engine/temporary_heap.h"
#include "../engine/wide_string.h"

using menu::title::TitleMember;

namespace {

// The members at +0x60..+0xb8.
constexpr size_t member_count = 12;
// The texture slots at +0xd0..+0xf8 that the open step fills.
constexpr size_t texture_count = 6;

struct CommonMenuStep {
    uint8_t unknown_0x00[0xc];
    int32_t state;
    int32_t frames;     // counted by the release step
    uint8_t unknown_0x14[0x4];
    uint8_t advanced;   // set to 1 whenever a step moves the state on by one
    uint8_t unknown_0x19[0xf];
    void *file_0x28;    // the slot the file opens fill
    uint8_t unknown_0x30[0x10];
    uint8_t closing;    // nonzero: the steps go to state 8 instead of on (meaning inferred, not established)
    uint8_t unknown_0x41;
    uint8_t unknown_0x42[0x6];
    void *opened_0x48;  // what the open of the second menu file returns
    void *opened_0x50;  // what the open of the menu file returns
    TitleMember *member_0x58;
    TitleMember *members[member_count];
    uint8_t unknown_0xc0[0x10];
    void *textures[texture_count];
};
static_assert(offsetof(CommonMenuStep, state) == 0xc && offsetof(CommonMenuStep, frames) == 0x10);
static_assert(offsetof(CommonMenuStep, advanced) == 0x18 && offsetof(CommonMenuStep, file_0x28) == 0x28);
static_assert(offsetof(CommonMenuStep, closing) == 0x40 && offsetof(CommonMenuStep, unknown_0x41) == 0x41);
static_assert(offsetof(CommonMenuStep, opened_0x48) == 0x48 && offsetof(CommonMenuStep, opened_0x50) == 0x50);
static_assert(offsetof(CommonMenuStep, member_0x58) == 0x58 && offsetof(CommonMenuStep, members) == 0x60);
static_assert(offsetof(CommonMenuStep, textures) == 0xd0 && sizeof(CommonMenuStep) == 0x100);

// Indexes into members[]: the member at +0x60 + 8 * index.
constexpr size_t member_0x78 = 3;

// The object at +0xd08 of the menu state, seen only as far as the update step writes it. What its
// fields mean is not established.
struct MenuStateRequest {
    uint32_t unknown_0x00;
    uint32_t unknown_0x04;
    uint32_t unknown_0x08;
    uint8_t unknown_0x0c[0x4];
    uint8_t unknown_0x10;
    uint8_t unknown_0x11[0x3];
    uint32_t unknown_0x14;
    int32_t unknown_0x18;
    uint32_t unknown_0x1c;
};
static_assert(offsetof(MenuStateRequest, unknown_0x10) == 0x10 && offsetof(MenuStateRequest, unknown_0x14) == 0x14);
static_assert(offsetof(MenuStateRequest, unknown_0x18) == 0x18 && offsetof(MenuStateRequest, unknown_0x1c) == 0x1c);
// The values the update step writes into it, and the number it passes to 0x01abebf0 with it.
constexpr uint32_t request_id = 0x11171;
constexpr int32_t request_unset = -1;
constexpr int32_t request_kind = 6;

// The release step frees nothing until its frame count reaches this.
constexpr int32_t release_frame = 2;

// Opens a file of the SprjFile singleton by path into the slot it is given, and returns an object
// (the texture opens; the last argument is always 0 here).
RT_ORIGINAL(0x01821e90, open_texture_file, void *(ai::area_block::SprjFile *, const char16_t *path, void **slot, int32_t));
// A yes/no query on the SprjFile singleton (what it answers is not established).
RT_ORIGINAL(0x0137f260, sprj_file_query, bool(ai::area_block::SprjFile *));
// Called with the menu state's object at +0xd08 after the update step rewrites it (what it does is
// not established).
RT_ORIGINAL(0x01abebf0, apply_menu_state_request, void(MenuStateRequest *, int32_t kind));
// u"menutexture:/menu_%d.tpf", formatted with the slot index.
RT_GLOBAL(0x04d86f98, texture_path_format, const char16_t);
// u"menu:/fade.drb"
RT_GLOBAL(0x04d86fca, fade_file_path, const char16_t);

// The thread's temporary heap, created first when the thread has none; its allocator is the object
// at +0x28 (the same view as module_updates.cpp).
struct ThreadHeap {
    uint8_t unknown_0x00[0x28];
    engine::Allocator allocator;
};
static_assert(offsetof(ThreadHeap, allocator) == 0x28);

engine::Allocator *thread_allocator()
{
    auto &slot = engine::temporary_heap::thread_heap();
    if (!slot)
        engine::temporary_heap::create_for_thread();
    return &reinterpret_cast<ThreadHeap *>(engine::temporary_heap::thread_heap())->allocator;
}

// Formats the texture path of one slot into a wide string on the thread's allocator, opens it into
// the slot and frees the string. The string's first word is not set, as in the original.
void open_texture(CommonMenuStep *step, int32_t index)
{
    engine::Allocator *allocator = thread_allocator();
    engine::check_container_heap(allocator);
    engine::WideString path;
    path.allocator = allocator;
    path.capacity = engine::wide_string_inline_capacity - 1;
    path.size = 0;
    path.inline_text[0] = 0;
    path.owns = 1;
    ai::area_block::wide_string_format(&path, texture_path_format.address(), index);
    ai::area_block::SprjFile *file = menu::title::require_sprj_file();
    const char16_t *text = path.capacity >= engine::wide_string_inline_capacity ? path.heap : path.inline_text;
    step->textures[index] = open_texture_file(file, text, &step->file_0x28, 0);
    engine::wide_string_release(&path);
}

// Updates one member with the frame time when it is set.
void update_member(TitleMember *member, float frame_time)
{
    if (member)
        member->vtable->update(member, frame_time);
}

// Updates the member at +0x78 (read again: it is set, the caller checked).
void update_member_0x78(CommonMenuStep *step, float frame_time)
{
    TitleMember *member = step->members[member_0x78];
    member->vtable->update(member, frame_time);
}

// The members updated before +0x78 is considered, those updated after it, and the order the closing
// scan reads them in (+0x88 is never updated nor scanned).
constexpr size_t update_first[] = {0, 1, 2, 4};
constexpr size_t update_second[] = {10, 11, 6, 7, 8, 9};
constexpr size_t scan_order[] = {0, 1, 2, 4, 3, 6, 7, 8, 9, 10, 11};
// The order the release step frees them in.
constexpr size_t release_order[member_count] = {3, 4, 0, 1, 2, 5, 6, 7, 8, 9, 10, 11};

}  // namespace

// The first step: resets the file slot, opens each texture slot that is still empty, opens the
// second menu file and the menu file, then moves on (or to state 8 when closing).
extern "C" void bb_menu_common_step_open_01d2b6b0(CommonMenuStep *step)
{
    menu::title::reset_file_slot(&step->file_0x28);
    step->unknown_0x41 = 0;
    for (size_t index = 0; index < texture_count; ++index) {
        if (!step->textures[index])
            open_texture(step, static_cast<int32_t>(index));
    }
    ai::area_block::SprjFile *file = menu::title::require_sprj_file();
    step->opened_0x48 = menu::title::open_file(file, fade_file_path.address(), &step->file_0x28);
    file = menu::title::require_sprj_file();
    step->opened_0x50 = menu::title::open_file(file, menu::title::menu_file_path.address(), &step->file_0x28);
    menu::title::advance_unless_closing(step);
}

// The title step's body on this object (0x01d30c40): calls 0x01b6b100, sets the two menu state
// fields to -1 and moves on.
extern "C" void bb_menu_common_step_clear_pair_01d2bd20(CommonMenuStep *step)
{
    menu::title::clear_pair(step);
}

// Every frame: updates the members with the frame time. The member at +0x78 is considered at two
// points, each with its own answer of the SprjFile query: before the last six members it is updated
// when the query answers false; after them, when it answers true, the menu state's object at +0xd08
// is rewritten and passed to 0x01abebf0, and the member is updated. So it runs zero, one or two
// times a frame, depending on the two answers. Then, when closing, it moves on once no member
// holds a list entry. The closing scan reads every member's list and decides only after the last
// one: it does not stop at the first member that holds an entry.
extern "C" void bb_menu_common_step_update_members_01d2bd60(CommonMenuStep *step, float frame_time)
{
    for (size_t index : update_first)
        update_member(step->members[index], frame_time);
    if (step->members[member_0x78] && !sprj_file_query(menu::title::require_sprj_file()))
        update_member_0x78(step, frame_time);
    for (size_t index : update_second)
        update_member(step->members[index], frame_time);
    if (step->members[member_0x78] && sprj_file_query(menu::title::require_sprj_file())) {
        menu::title::TitleMenuState *state = menu::title::menu_state();
        auto *request = static_cast<MenuStateRequest *>(state->unknown_0xd08);
        request->unknown_0x00 = request_id;
        request->unknown_0x04 = 0;
        request->unknown_0x08 = 0;
        request->unknown_0x10 = 0;
        request->unknown_0x14 = 0;
        request->unknown_0x18 = request_unset;
        request->unknown_0x1c = 0;
        state->unknown_0x254 = 0;
        apply_menu_state_request(request, request_kind);
        update_member_0x78(step, frame_time);
    }
    if (!step->closing)
        return;
    bool all_empty = true;
    for (size_t index : scan_order) {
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
// frees the twelve members without clearing their pointers, frees the member at +0x58 (without
// 0x010df4f0) and clears that one, and leaves the object in state -1. The texture slots and the two
// opened files are left alone.
extern "C" void bb_menu_common_step_release_members_01d2c100(CommonMenuStep *step)
{
    step->frames = static_cast<int32_t>(static_cast<uint32_t>(step->frames) + 1);
    if (step->frames < release_frame)
        return;
    for (size_t index : release_order) {
        if (TitleMember *member = step->members[index]) {
            menu::title::member_before_release(member);
            menu::title::destroy_member(member);
        }
    }
    if (TitleMember *member = step->member_0x58) {
        menu::title::destroy_member(member);
        step->member_0x58 = nullptr;
    }
    step->state = menu::title::state_released;
}
