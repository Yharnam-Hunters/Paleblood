// SPDX-License-Identifier: GPL-2.0-or-later
// Menu: the step object of the title menu. The constructor that registers the TitleMenuStep name
// (0x01d311d0) fills a ten-entry step table at 0x059721b8; each entry is a step function that reads
// the object's state and moves it on. title_menu_steps.cpp replaces four of them. What the
// members are is not established: they are named after their place.
#pragma once

#include <cstddef>
#include <cstdint>

#include "runtime/original.h"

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

// Moves the object to its next state (a 32-bit add that wraps, as the original's) and marks it.
inline void advance(TitleMenuStep *step)
{
    step->state = static_cast<int32_t>(static_cast<uint32_t>(step->state) + 1);
    step->advanced = 1;
}

// Closing: state 8; otherwise the next state, marked.
inline void advance_unless_closing(TitleMenuStep *step)
{
    if (step->closing)
        step->state = state_closing;
    else
        advance(step);
}

}  // namespace menu::title
