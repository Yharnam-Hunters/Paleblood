// SPDX-License-Identifier: GPL-2.0-or-later
// Engine: the step object of SprjRemoIns, one running cutscene ("remo" is the game's word for a
// cutscene), and what its steps call. The setup at 0x020f52b0 fills its seven-entry step table
// (STEP_Init, STEP_Play_Init, STEP_Play_Wait, STEP_Finish, STEP_DummyForWarp_Init,
// STEP_DummyForWarp_Update, STEP_DummyForWarp_Finish); remo_ins_steps.cpp replaces all but
// STEP_Play_Wait. What the fields are beyond what these steps do with them is not established:
// those are named after their place.
#pragma once

#include <cstddef>
#include <cstdint>

#include "ref_object.h"
#include "runtime/original.h"

namespace engine::remo_ins {

// The object the cutscene keeps at +0xd0, seen only as far as STEP_Init reads it.
struct RemoSource {
    uint8_t unknown_0x00[0x20];
    uint8_t flags_0x20;
};
static_assert(offsetof(RemoSource, flags_0x20) == 0x20);
// Makes STEP_Init go to the warp steps instead of the playing ones.
constexpr uint8_t source_flag_warp = 0x04;

// The sound handle SprjSound answers: a reference-counted object (ref_object.h) with fields of its
// own. What the values stored and compared below mean is not established.
struct SoundHandle {
    const RefObjectVtable *vtable;
    int32_t references;
    uint8_t unknown_0x0c;
    uint8_t unknown_0x0d;
    uint8_t unknown_0x0e;
    uint8_t unknown_0x0f;
    uint8_t unknown_0x10[0x4];
    int32_t unknown_0x14;
};
static_assert(offsetof(SoundHandle, vtable) == offsetof(RefObject, vtable) &&
              offsetof(SoundHandle, references) == offsetof(RefObject, references));
static_assert(offsetof(SoundHandle, unknown_0x0c) == 0xc && offsetof(SoundHandle, unknown_0x0e) == 0xe &&
              offsetof(SoundHandle, unknown_0x14) == 0x14);
constexpr int32_t handle_0x14_play_init = 2;    // stored by STEP_Play_Init
constexpr uint8_t handle_0x0c_left_alone = 3;   // STEP_Finish stores nothing in a handle with this
constexpr uint8_t handle_0x0e_finish = 5;       // stored by STEP_Finish

struct RemoIns;
struct RemoPlayer;

struct RemoInsVtable {
    void *unknown_slots[5];
    void (*go_to)(RemoIns *, int32_t step);   // stores the step number at +0x54
    void *unknown_slot_0x30;
    void (*set_done)(RemoIns *);              // sets the byte at +0x58
};
static_assert(offsetof(RemoInsVtable, go_to) == 0x28 && offsetof(RemoInsVtable, set_done) == 0x38);

// The step object the table entries are called with.
struct RemoIns {
    const RemoInsVtable *vtable;
    uint8_t unknown_0x08[0x4c];
    int32_t next_step;
    uint8_t unknown_0x58[0x78];
    const RemoSource *source;
    int32_t id;
    uint8_t requests;
    uint8_t unknown_0xdd[0x3];
    RemoPlayer *player;
    SoundHandle *sound;
    uint8_t unknown_0xf0[0x4c];
    uint8_t status;
};
static_assert(offsetof(RemoIns, next_step) == 0x54 && offsetof(RemoIns, source) == 0xd0 &&
              offsetof(RemoIns, id) == 0xd8 && offsetof(RemoIns, requests) == 0xdc &&
              offsetof(RemoIns, player) == 0xe0 && offsetof(RemoIns, sound) == 0xe8 &&
              offsetof(RemoIns, status) == 0x13c);

// next_step: the table entry STEP_Init goes to for a warp, and the value of a cutscene that ended.
constexpr int32_t step_dummy_for_warp_init = 4;
constexpr int32_t step_ended = -1;
// requests: the first ends the cutscene, the second lets it move on. Who sets them is not traced.
constexpr uint8_t request_end = 0x01;
constexpr uint8_t request_move_on = 0x02;
// status: the steps set or clear the low three bits together and keep the others.
constexpr uint8_t status_step_bits = 0x07;
constexpr uint8_t status_active = 0x01;

// The class's step count (236 bytes, kept original): raises next_step by one, and writes the step
// counter's debug report when the step after the current one is past the last.
RT_ORIGINAL(0x020f8580, count_step, void(RemoIns *));

// Sends the player a command unless a byte of the player is already set (kept original; which
// command it is, is not established). It does not accept a null player.
RT_ORIGINAL(0x013741e0, player_command, void(RemoPlayer *));

// FD4RemoManager owns the players: destroys one it lists and answers null, or answers the player
// when it does not list it (kept original).
struct RemoManager;
RT_GLOBAL(0x058b22c0, remo_manager_instance, RemoManager *);
RT_GLOBAL(0x04d34dc9, remo_manager_name, const char);
RT_ORIGINAL(0x01373840, destroy_player, RemoPlayer *(RemoManager *, RemoPlayer *));

// SprjSound: makes a handle for the sound a key names (kept original). The handle, or null, is
// stored through the first argument and holds a reference that belongs to the caller.
struct SprjSound;
RT_GLOBAL(0x05940388, sprj_sound_instance, SprjSound *);
RT_GLOBAL(0x04d399bf, sprj_sound_name, const char);
RT_ORIGINAL(0x0238d8a0, make_sound, void(SoundHandle **handle, SprjSound *, const uint64_t *key));

// The key of a cutscene's sound: the kind in the low half, the number in the high half. A cutscene
// without an id uses the default key, which is a variable of the game.
RT_GLOBAL(0x05528940, default_sound_key, const uint64_t);
constexpr int32_t no_id = -1;
constexpr uint32_t sound_kind = 4;
constexpr uint32_t sounds_per_id = 10;
constexpr int sound_number_shift = 32;

}  // namespace engine::remo_ins
