// SPDX-License-Identifier: GPL-2.0-or-later
// Menu: the step object of the title menu. The constructor that registers the TitleMenuStep name
// (0x01d311d0) fills a ten-entry step table at 0x059721b8; each entry is a step function that reads
// the object's state and moves it on. title_menu_steps.cpp replaces four of them. What the
// members are is not established: they are named after their place.
// The common menu's step object (common_menu_steps.cpp) has the same header and the same kind of
// members, so the calls and helpers both use are declared here once.
#pragma once

#include <cstddef>
#include <cstdint>

#include "runtime/original.h"

#include "../ai/area_block_step.h"
#include "../engine/allocator.h"
#include "../engine/buffer_release.h"
#include "../engine/engine.h"
#include "scaleform_glue.h"

namespace menu::title {

// One of the objects the step object owns at +0x50..+0x90. Only what the steps use is known: slot 0
// destroys it, slot +0x30 is called every frame with the frame time, and it keeps a list of
// 16-byte entries.
struct TitleMember;
struct TitleMemberVtable {
    void (*destroy)(TitleMember *);
    void *unknown_slots[5];
    void (*update)(TitleMember *, float frame_time);
};
static_assert(offsetof(TitleMemberVtable, update) == 0x30);
struct TitleMember {
    const TitleMemberVtable *vtable;
    uint8_t unknown_0x008[0x1c0];
    uint8_t *list_begin;   // entries of 16 bytes
    uint8_t *list_end;
};
static_assert(offsetof(TitleMember, list_begin) == 0x1c8 && offsetof(TitleMember, list_end) == 0x1d0);
constexpr uint64_t member_list_entry_size = 0x10;

// The number of members at +0x58..+0x90.
constexpr size_t member_count = 8;

struct TitleMenuStep {
    uint8_t unknown_0x00[0xc];
    int32_t state;
    int32_t frames;     // counted by the release step
    uint8_t unknown_0x14[0x4];
    uint8_t advanced;   // set to 1 whenever a step moves the state on by one
    uint8_t unknown_0x19[0xf];
    void *file_0x28;    // filled by the file open of the first step (0x018250a0)
    uint8_t unknown_0x30[0x10];
    uint8_t closing;    // nonzero: the steps go to state 8 instead of on (meaning inferred, not established)
    uint8_t unknown_0x41;
    uint8_t unknown_0x42[0x6];
    void *opened_0x48;  // what the file open returns
    TitleMember *member_0x50;
    TitleMember *members[member_count];
};
static_assert(offsetof(TitleMenuStep, state) == 0xc && offsetof(TitleMenuStep, frames) == 0x10);
static_assert(offsetof(TitleMenuStep, advanced) == 0x18 && offsetof(TitleMenuStep, file_0x28) == 0x28);
static_assert(offsetof(TitleMenuStep, closing) == 0x40 && offsetof(TitleMenuStep, unknown_0x41) == 0x41);
static_assert(offsetof(TitleMenuStep, opened_0x48) == 0x48 && offsetof(TitleMenuStep, member_0x50) == 0x50);
static_assert(offsetof(TitleMenuStep, members) == 0x58 && sizeof(TitleMenuStep) == 0x98);

// The state a step leaves the object in when it is closing, and the one the release step leaves.
constexpr int32_t state_closing = 8;
constexpr int32_t state_released = -1;

// The menu state in the global at 0x05962878 (menu::scaleform::menu_state_instance), seen only as
// far as the fields the title and common menu steps use; what they mean is not established.
struct TitleMenuState {
    uint8_t unknown_0x000[0x16c];
    int32_t unknown_0x16c;
    int32_t unknown_0x170;
    uint8_t unknown_0x174[0xe0];
    int32_t unknown_0x254;
    uint8_t unknown_0x258[0x88];
    int32_t updates_paused;   // exactly 1: the title update step leaves the members alone (name inferred)
    uint8_t unknown_0x2e4[0xa24];
    void *unknown_0xd08;      // an object the common update step rewrites (common_menu_steps.cpp)
};
static_assert(offsetof(TitleMenuState, unknown_0x16c) == 0x16c && offsetof(TitleMenuState, unknown_0x170) == 0x170);
static_assert(offsetof(TitleMenuState, unknown_0x254) == 0x254 && offsetof(TitleMenuState, updates_paused) == 0x2e0);
static_assert(offsetof(TitleMenuState, unknown_0xd08) == 0xd08);
constexpr int32_t menu_state_field_unset = -1;

inline TitleMenuState *menu_state()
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
RT_ORIGINAL(0x01b6b100, before_menu_state_reset, void(void *step));
// Called on each released member before it is destroyed (what it does is not established).
RT_ORIGINAL(0x010df4f0, member_before_release, void(TitleMember *));

// The SprjFile singleton, as the derived singleton check takes it: reported by name when missing,
// then read again (the second read is used whatever it holds).
inline ai::area_block::SprjFile *require_sprj_file()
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
inline void destroy_member(TitleMember *member)
{
    engine::Allocator *heap = engine::heap_owning(member);
    member->vtable->destroy(member);
    heap->free(member);
}

// A member whose list holds no entry. The entry count is the low 32 bits of the byte length over 16,
// as the original tests it. The two bounds are read through volatile (end, then begin, as the
// original) so the compiler keeps every read: the closing scans read every member's list, and a read
// they skipped would show in the memory the call touches.
inline bool list_empty(const TitleMember *member)
{
    uint8_t *end = *static_cast<uint8_t *const volatile *>(&member->list_end);
    uint8_t *begin = *static_cast<uint8_t *const volatile *>(&member->list_begin);
    uint64_t length = reinterpret_cast<uintptr_t>(end) - reinterpret_cast<uintptr_t>(begin);
    return static_cast<uint32_t>(length / member_list_entry_size) == 0;
}

// The helpers below take any step object with this header (state at +0xc, advanced at +0x18,
// closing at +0x40, the byte at +0x41): the title one and the common one.

// Moves the object to its next state (a 32-bit add that wraps, as the original's) and marks it.
template <typename Step> inline void advance(Step *step)
{
    step->state = static_cast<int32_t>(static_cast<uint32_t>(step->state) + 1);
    step->advanced = 1;
}

// Closing: state 8; otherwise the next state, marked.
template <typename Step> inline void advance_unless_closing(Step *step)
{
    if (step->closing)
        step->state = state_closing;
    else
        advance(step);
}

// Calls 0x01b6b100, sets the two menu state fields to -1 and moves on. It does not check closing.
template <typename Step> inline void clear_pair(Step *step)
{
    before_menu_state_reset(step);
    TitleMenuState *state = menu_state();
    state->unknown_0x16c = menu_state_field_unset;
    state->unknown_0x170 = menu_state_field_unset;
    step->unknown_0x41 = 1;
    advance(step);
}

}  // namespace menu::title
