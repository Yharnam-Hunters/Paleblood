// SPDX-License-Identifier: GPL-2.0-or-later
// Save: the step object of SprjSaveDataLoadStepForNotTitleFlow, the step that loads the save data
// when the game does not come through the title flow, and what its steps call. The setup at
// 0x01dc58a0 fills its nine-entry step table (STEP_Init, STEP_SelectDefaultStorage,
// STEP_SelectDefaultStorage_Wait, STEP_LoadSaveData, STEP_LoadSaveData_Wait,
// STEP_LoadSaveData_CompleteCheck, STEP_LoadOptionSaveData, STEP_LoadOptionSaveData_Wait,
// STEP_Finish); save_data_load_steps.cpp replaces five of them. What the fields are beyond what
// these steps do with them is not established: they are named after their place.
#pragma once

#include <cstddef>
#include <cstdint>

#include "runtime/original.h"

#include "../camera/follow_camera_state.h"
#include "../engine/allocator.h"
#include "../frame_timing/dungeon_gate.h"

namespace save::data_load_step {

// The step object the table entries are called with.
struct SaveDataLoadStep {
    const void *vtable;
    uint8_t unknown_0x08[0x50];
    int32_t unknown_0x58;   // the step's next and go to check it plus one against 12
    int32_t index;          // the table entry that runs next
};
static_assert(offsetof(SaveDataLoadStep, index) == 0x5c);

// Table entries the steps jump to.
constexpr int32_t step_load_save_data = 3;
constexpr int32_t step_load_option_save_data = 6;
constexpr int32_t step_finish = 8;

// The step's own moves (236 bytes each, kept original): next raises the index at +0x5c, go to
// stores it; both then write the step counter's debug report once +0x58 plus one reaches 12.
RT_ORIGINAL(0x01dc8190, step_next, void(SaveDataLoadStep *));
RT_ORIGINAL(0x01dc80a0, step_go_to, void(SaveDataLoadStep *, int32_t index));

// The storage object the manager keeps at +0x28 (0x20 bytes, alignment 8); built by its
// constructor (kept original) from a user id.
struct SaveStorage;
constexpr uint64_t storage_size = 0x20;
constexpr uint64_t storage_alignment = 8;
RT_ORIGINAL(0x02c39750, storage_construct, void(SaveStorage *, const int32_t *user_id));

// FrpgSaveLoadMan, as far as these steps see it.
struct SaveLoadMan {
    uint8_t unknown_0x00[0x28];
    SaveStorage *storage;
};
static_assert(offsetof(SaveLoadMan, storage) == 0x28);

// The FrpgSaveLoadMan singleton (551 bytes, kept original: it builds the singleton the first time).
RT_ORIGINAL(0x01c315e0, save_load_man, SaveLoadMan *());
// The storage's state: 1 while it is being set up, 0 once it is ready, anything else a failure.
RT_ORIGINAL(0x01c33200, storage_state, int32_t(SaveLoadMan *));
constexpr int32_t storage_busy = 1;
constexpr int32_t storage_ready = 0;
// Starts loading a slot; true when the load started. The last argument is 0 at these calls (its
// meaning is not established).
RT_ORIGINAL(0x01c31e90, start_load, bool(SaveLoadMan *, int32_t slot, int32_t unknown));
// The answer the manager gives about its current work, polled with two zeros: 1 while it is busy,
// 0 when it is done; the other answers are not established.
RT_ORIGINAL(0x01c32520, poll, int32_t(SaveLoadMan *, int32_t unknown_1, int32_t unknown_2));
constexpr int32_t poll_busy = 1;
constexpr int32_t poll_done = 0;

// The slot the steps load: the character slots are 0 to 9, the options are slot 10.
RT_GLOBAL(0x05977f70, loading_slot, int32_t);
constexpr int32_t last_character_slot = 9;
constexpr int32_t option_slot = 10;

// The user list the storage takes its user id from: a ring of nodes behind a sentinel, kept at +0x30
// of the object a singleton getter answers (0x0255acf0, kept original). An empty list gives -1.
struct UserNode {
    UserNode *next;
    uint8_t unknown_0x08[0x8];
    int32_t user_id;
};
static_assert(offsetof(UserNode, user_id) == 0x10);
struct UserListOwner {
    uint8_t unknown_0x00[0x30];
    UserNode *users;
};
static_assert(offsetof(UserListOwner, users) == 0x30);
RT_ORIGINAL(0x0255acf0, user_list_owner, UserListOwner *());
constexpr int32_t no_user = -1;

// The storage memory comes from the heap in the global at 0x05940438 (declared in dungeon_gate.h,
// read without a null check).
inline engine::Allocator *storage_heap()
{
    return frame_timing::dungeon_gate::gate_handle_heap.get();
}

// The object in the global at 0x05956678 (declared in follow_camera_state.h) seen only as far as
// the option load uses it: a load state word, and a byte that decides whether the manager is
// polled (at 100 and above).
struct LoadState {
    uint8_t unknown_0x0000[0x1554];
    int32_t state;
    uint8_t unknown_0x1558[0x1f9];
    uint8_t poll_level;
};
static_assert(offsetof(LoadState, state) == 0x1554 && offsetof(LoadState, poll_level) == 0x1751);
constexpr uint8_t poll_from_level = 100;
constexpr int32_t load_idle = 0;
constexpr int32_t load_started = 2;
constexpr int32_t load_reading = 3;

inline LoadState *load_state()
{
    return reinterpret_cast<LoadState *>(camera::parameter_overrides.get());
}

}  // namespace save::data_load_step
