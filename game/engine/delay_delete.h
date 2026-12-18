// SPDX-License-Identifier: GPL-2.0-or-later
// Engine: the delay delete manager, a singleton (registered under the name FD4DeleyDeleteManager,
// spelled that way in the game) that deletes objects a set number of frames after they were handed
// to it, and the step object of DelayDeleteStep, whose steps build, run and destroy it. The
// constructor that registers the DelayDeleteStep name (0x02427460) fills a three-entry step table
// (STEP_Init, STEP_Update, STEP_Finish); delay_delete.cpp replaces the last two and the manager's
// update. What the fields are beyond that is not established: they are named after their place.
#pragma once

#include <cstddef>
#include <cstdint>

#include "list_push_back.h"
#include "runtime/original.h"

namespace engine::delay_delete {

// An object waiting in the manager's list. Slot +0x10 deletes it, with the argument its entry holds.
struct Deletable;
struct DeletableVtable {
    void *unknown_slots[2];
    void (*destroy)(Deletable *, void *argument);
};
static_assert(offsetof(DeletableVtable, destroy) == 0x10);
struct Deletable {
    const DeletableVtable *vtable;
};

// One entry of the list: the object, its argument and the frames left. The entry is due when the
// count is 0 or less; the update lowers it by one each time it looks at it, due or not.
struct DelayedDelete {
    Deletable *object;
    void *argument;
    int32_t frames;
};
using DelayedDeleteList = List<DelayedDelete>;
using DelayedDeleteNode = ListNode<DelayedDelete>;
static_assert(offsetof(DelayedDeleteNode, value) == 0x10);
static_assert(offsetof(DelayedDeleteNode, value.object) == 0x10 && offsetof(DelayedDeleteNode, value.argument) == 0x18);
static_assert(offsetof(DelayedDeleteNode, value.frames) == 0x20);

struct DelayDeleteManager {
    uint8_t unknown_0x000[0x4a0];
    DelayedDeleteList *pending;
};
static_assert(offsetof(DelayDeleteManager, pending) == 0x4a0 && sizeof(DelayDeleteManager) == 0x4a8);

// The singleton and the name the singleton check reports it by.
RT_GLOBAL(0x058b1d10, manager_instance, DelayDeleteManager *);
RT_GLOBAL(0x04d3aed3, manager_name, const char);

// The manager's update (replaced in delay_delete.cpp; STEP_Update calls it at its game address, as
// the original does) and its destructor (kept original, 438 bytes).
RT_ORIGINAL(0x0135d200, manager_update, void(DelayDeleteManager *));
RT_ORIGINAL(0x0135d040, manager_destroy, void(DelayDeleteManager *));

// The step object the table entries are called with; only the state is used here.
struct DelayDeleteStep {
    uint8_t unknown_0x00[0x5c];
    int32_t state;   // the finish step leaves it at -1
};
static_assert(offsetof(DelayDeleteStep, state) == 0x5c);
constexpr int32_t state_finished = -1;

}  // namespace engine::delay_delete
