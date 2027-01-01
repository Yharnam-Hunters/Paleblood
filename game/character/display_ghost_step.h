// SPDX-License-Identifier: GPL-2.0-or-later
// Character: the step object of CSDisplayGhost, which shows one player ghost, and the ghost it holds
// (a character instance) as far as its steps see it. The setup at 0x01e68a30 fills its ten-entry
// step table (STEP_Init, STEP_Init_forLoadResource, STEP_Wait_forLoadResource,
// STEP_Init_forBloodMessageGhost, STEP_Update_forBloodMessageGhost, STEP_Wait_forFadeOut,
// STEP_Wait_forPlayRequest, STEP_Init_forReleseResource, STEP_Wait_forReleseResource, STEP_Finish;
// spelled that way in the game); display_ghost_steps.cpp replaces four of them. What the fields are
// beyond what these steps do with them is not established: those are named after their place.
#pragma once

#include <cstddef>
#include <cstdint>

#include "runtime/original.h"

#include "anim_events.h"

namespace character::display_ghost_step {

// The object at the ghost's +0x18: bit 0 of its flags is what ghost_switch (below) turns on or off.
struct SwitchObject {
    uint8_t unknown_0x00[0x20];
    uint8_t flags;
};
static_assert(offsetof(SwitchObject, flags) == 0x20);
constexpr uint8_t switch_object_on = 0x01;

// The ghost's data (+0x58): turning the ghost on or off sets or clears one bit of this word too.
struct GhostData {
    uint8_t unknown_0x000[0x114];
    uint16_t flags_0x114;
};
static_assert(offsetof(GhostData, flags_0x114) == 0x114);
constexpr uint16_t data_flag_on = 0x0040;

// The object at a character's +0x20: the event number goes here too.
struct EventTarget {
    uint8_t unknown_0x00[0x4];
    int32_t event;
};
static_assert(offsetof(EventTarget, event) == 0x4);

// The character's flags module (modules +0x08): while this bit is set the fade out waits.
struct FlagsModule {
    uint8_t unknown_0x00[0x10];
    uint8_t flags;
};
static_assert(offsetof(FlagsModule, flags) == 0x10);
constexpr uint8_t flags_module_busy = 0x02;

struct Ghost;

// The module at modules +0x58: the character it belongs to and the number of the event it is asked
// to fire.
struct EventRequest {
    uint8_t unknown_0x00[0x8];
    Ghost *owner;
    uint8_t unknown_0x10[0x10];
    int32_t pending_event;
};
static_assert(offsetof(EventRequest, owner) == 0x8 && offsetof(EventRequest, pending_event) == 0x20);

struct GhostModules {
    uint8_t unknown_0x00[0x8];
    FlagsModule *flags_module;
    uint8_t unknown_0x10[0x20];
    AnimEvents *anim_events;
    uint8_t unknown_0x38[0x20];
    EventRequest *event_request;
};
static_assert(offsetof(GhostModules, flags_module) == 0x8 && offsetof(GhostModules, anim_events) == 0x30);
static_assert(offsetof(GhostModules, event_request) == 0x58);

// The ghost: a character instance. Bytes 0x1e1 to 0x1e5 hold one packed 40-bit flag field in the
// original; the steps change only its bit 12, which is bit 4 of the byte at 0x1e2.
struct Ghost {
    const void *vtable;
    uint8_t unknown_0x008[0x10];
    SwitchObject *switch_object;
    EventTarget *event_target;
    uint8_t unknown_0x028[0x30];
    GhostData *data;
    uint8_t unknown_0x060[0x182];
    uint8_t flags_0x1e2;
    uint8_t unknown_0x1e3[0x29];
    float fade;
    uint8_t unknown_0x210[0x1a0];
    GhostModules *modules;
    uint8_t unknown_0x3b8[0xfd];
    uint8_t loaded;   // STEP_Wait_forLoadResource waits for it
};
static_assert(offsetof(Ghost, switch_object) == 0x18 && offsetof(Ghost, event_target) == 0x20);
static_assert(offsetof(Ghost, data) == 0x58 && offsetof(Ghost, flags_0x1e2) == 0x1e2);
static_assert(offsetof(Ghost, fade) == 0x20c && offsetof(Ghost, modules) == 0x3b0);
static_assert(offsetof(Ghost, loaded) == 0x4b5);
constexpr uint8_t ghost_flag_bit_12 = 0x10;

struct DisplayGhostStep;
struct DisplayGhostStepVtable {
    void *unknown_slots_0x00[5];
    void (*go_to)(DisplayGhostStep *, int32_t index);   // picks the table entry that runs next
    void *unknown_slot_0x30;
    void (*mark_done)(DisplayGhostStep *);              // sets the step's done byte
};
static_assert(offsetof(DisplayGhostStepVtable, go_to) == 0x28);
static_assert(offsetof(DisplayGhostStepVtable, mark_done) == 0x38);

// The step object the table entries are called with.
struct DisplayGhostStep {
    const DisplayGhostStepVtable *vtable;
    uint8_t unknown_0x08[0xc4];
    uint8_t fade_out_requested;   // nonzero: the message ghost goes to STEP_Wait_forFadeOut
    uint8_t unknown_0xcd[0x3];
    float fade;                   // 0 to 1, copied to the ghost
    uint8_t unknown_0xd4[0x4];
    Ghost *ghost;
    uint8_t unknown_0xe0[0x10];
    float load_timer;             // seconds left before the loaded ghost is shown
    uint8_t unknown_0xf4[0x4];
    uint8_t message_type;         // picks the ghost's event number
};
static_assert(offsetof(DisplayGhostStep, fade_out_requested) == 0xcc && offsetof(DisplayGhostStep, fade) == 0xd0);
static_assert(offsetof(DisplayGhostStep, ghost) == 0xd8 && offsetof(DisplayGhostStep, load_timer) == 0xf0);
static_assert(offsetof(DisplayGhostStep, message_type) == 0xf8);

// The table entry the message ghost's steps jump to.
constexpr int32_t step_wait_fade_out = 5;

// The event numbers of the message ghosts: ten apart, one per message type.
constexpr int32_t first_message_event = 103995;
constexpr int32_t message_event_stride = 10;

// Raises the step's next index (236 bytes, kept original: it also writes the step counter's debug
// report when the current index is too high).
RT_ORIGINAL(0x01e6be20, step_next, void(DisplayGhostStep *));
// Turns the ghost on or off: the bit of its switch object and the one of its data (331 bytes, kept
// original; turning it on also works through two lists of the ghost, not analyzed further).
RT_ORIGINAL(0x01cc6390, ghost_switch, void(Ghost *, bool on));
// What runs after the data's flag word changes (734 bytes, kept original, not analyzed further).
RT_ORIGINAL(0x01912a90, data_flags_changed, void(GhostData *));

}  // namespace character::display_ghost_step
