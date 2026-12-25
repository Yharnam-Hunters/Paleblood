// SPDX-License-Identifier: GPL-2.0-or-later
// Character: the step object of CSEnterleaveDirectionStep, the direction played when a character
// enters or leaves a place, and what its short steps call. The setup at 0x01d6c760 fills its
// seventeen-entry step table; enterleave_steps.cpp replaces ten of them. The entries come in three
// groups the game names C2H_..._forSelf, C2H_..._forOthers and H2C_... (what C2H and H2C stand for
// is not established). A field whose meaning is not established is named after its place.
#pragma once

#include <cstddef>
#include <cstdint>

#include "runtime/original.h"

#include "../frame_timing/frame_time.h"

namespace character::enterleave {

// An object the direction started earlier and waits for (counted; its class is not established).
struct AwaitedObject {
    uint8_t unknown_0x00[0xc];
    uint8_t state;
};
static_assert(offsetof(AwaitedObject, state) == 0xc);
constexpr uint8_t awaited_state_ended = 3;   // the state that ends the wait

// The object at +0x128, only passed on here (another class than AwaitedObject).
struct FollowingObject;

// The step object the table entries are called with.
struct EnterleaveStep {
    const void *vtable;
    uint8_t unknown_0x008[0x54];
    int32_t next_step;     // the table entry that runs next; -1 ends the direction
    uint8_t run_next_now;  // nonzero: the runner (0x01d6de70) runs it in the same update
    uint8_t unknown_0x061[0x6f];
    uint32_t kind;         // which group of steps to play
    uint8_t unknown_0x0d4[0x29];
    uint8_t flag_0xfd;
    uint8_t unknown_0x0fe;
    uint8_t flag_0xff;     // set: the steps go to STEP_Finish
    uint8_t flag_0x100;
    uint8_t unknown_0x101[0x7];
    frame_timing::FrameTime timer;   // the seconds left of the current wait
    AwaitedObject *awaited_0x118;
    AwaitedObject *awaited_0x120;
    FollowingObject *following;
    uint8_t unknown_0x130[0x4];
    uint8_t flag_0x134;
    uint8_t flag_0x135;
};
static_assert(offsetof(EnterleaveStep, next_step) == 0x5c);
static_assert(offsetof(EnterleaveStep, run_next_now) == 0x60);
static_assert(offsetof(EnterleaveStep, kind) == 0xd0);
static_assert(offsetof(EnterleaveStep, flag_0xfd) == 0xfd && offsetof(EnterleaveStep, flag_0xff) == 0xff);
static_assert(offsetof(EnterleaveStep, flag_0x100) == 0x100);
static_assert(offsetof(EnterleaveStep, timer) == 0x108);
static_assert(offsetof(EnterleaveStep, awaited_0x118) == 0x118 && offsetof(EnterleaveStep, awaited_0x120) == 0x120);
static_assert(offsetof(EnterleaveStep, following) == 0x128);
static_assert(offsetof(EnterleaveStep, flag_0x134) == 0x134 && offsetof(EnterleaveStep, flag_0x135) == 0x135);

// The kinds STEP_Init tells apart.
constexpr uint32_t kind_c2h_self = 0;
constexpr uint32_t kind_c2h_others = 1;
constexpr uint32_t kind_h2c_2 = 2;
constexpr uint32_t kind_h2c_3 = 3;

// Table entries the steps jump to.
constexpr int32_t step_c2h_init_self = 1;
constexpr int32_t step_c2h_init_others = 8;
constexpr int32_t step_h2c_init = 13;
constexpr int32_t step_finish = 16;
constexpr int32_t step_ended = -1;

// The step's own moves (236 bytes each, kept original): go to stores the next step at +0x5c, count
// adds one to it; both then send the step counter's debug report when the step after the current
// one (+0x58) is 20 or more.
RT_ORIGINAL(0x01d6f1c0, go_to_step, void(EnterleaveStep *, int32_t next_step));
RT_ORIGINAL(0x01d6f360, count_step, void(EnterleaveStep *));

// Looks the direction's character up and hands the object at `following` a transform taken from it;
// does nothing without an object, or once the word at the object's +0xc is 3 (464 bytes, kept
// original). What the number selects on the character is not established.
RT_ORIGINAL(0x01d6ae80, follow_character, void(EnterleaveStep *, FollowingObject **following, const uint32_t *number));

// Settings the boot setup writes: the number STEP_C2H_Wait_forSelfPrologue passes to
// follow_character, and the seconds the two epilogues start their timers with.
RT_GLOBAL(0x05974ac8, self_prologue_follow_number, const uint32_t);
RT_GLOBAL(0x05974ad0, self_epilogue_seconds, const float);
RT_GLOBAL(0x05974ad8, others_epilogue_seconds, const float);

}  // namespace character::enterleave
