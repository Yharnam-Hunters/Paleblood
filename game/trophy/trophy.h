// SPDX-License-Identifier: GPL-2.0-or-later
// Trophies: the trophy object that the CSPS4TrophyStep steps work on, its step machine, and the
// libSceNpTrophy calls they make. Call shapes follow the public PS4 SDK
// (sceNpTrophyCreateContext(context, user, service label, options), sceNpTrophyCreateHandle(handle)).
// What the fields are beyond that is not established: they are named after their place.
#pragma once

#include <cstddef>
#include <cstdint>

#include "../input/devices.h"
#include "runtime/original.h"

namespace trophy {

using input::devices::UserId;

// The step machine at +0x38 of the trophy object. Every step that moves on calls
// step_machine_count (below) and then the machine's slot +0x38.
struct StepMachine;
struct StepMachineVtable {
    void *unknown_slots[7];
    void (*slot_0x38)(StepMachine *);
};
static_assert(offsetof(StepMachineVtable, slot_0x38) == 0x38);
struct StepMachine {
    const StepMachineVtable *vtable;
};

// Counts a step on the machine and checks the next index against its table (it reports when the
// index runs past it); kept original, 236 bytes.
RT_ORIGINAL(0x02426030, step_machine_count, void(StepMachine *));

// The event object at +0x58 of the trophy object (embedded: the trophy object holds its vtable
// pointer). Slot +0x18 waits with a timeout (-1: none); slot +0x28 is called right after.
struct Event;
struct EventVtable {
    void *unknown_slots_0x00[3];
    void (*wait)(Event *, int32_t timeout);
    void *unknown_slot_0x20;
    void (*slot_0x28)(Event *);
};
static_assert(offsetof(EventVtable, wait) == 0x18 && offsetof(EventVtable, slot_0x28) == 0x28);
struct Event {
    const EventVtable *vtable;
};
constexpr int32_t wait_forever = -1;

// The engine's thread object (thread_construct.cpp), seen here only as the memory it is built in.
struct Thread;
constexpr uint64_t thread_size = 0xc8;
constexpr uint64_t thread_alignment = 8;

struct TrophyObject {
    uint8_t unknown_0x00[0x38];
    StepMachine *machine;
    uint8_t unknown_0x40[0x4];
    int32_t context;         // from sceNpTrophyCreateContext
    int32_t handle;          // from sceNpTrophyCreateHandle
    uint8_t unknown_0x4c[0x4];
    Thread *update_thread;   // the trophy update thread; null until one is built
    Event event;
    uint8_t unknown_0x60[0x11];
    uint8_t done;            // read by the wait step after the event; nonzero: move on
};
static_assert(offsetof(TrophyObject, machine) == 0x38 && offsetof(TrophyObject, context) == 0x44);
static_assert(offsetof(TrophyObject, handle) == 0x48 && offsetof(TrophyObject, update_thread) == 0x50);
static_assert(offsetof(TrophyObject, event) == 0x58 && offsetof(TrophyObject, done) == 0x71);

// The step the table entries are called with: the trophy object is at +0xc8.
struct TrophyStep {
    uint8_t unknown_0x00[0xc8];
    TrophyObject *trophy;
};
static_assert(offsetof(TrophyStep, trophy) == 0xc8);

RT_ORIGINAL(0x02fc0ba8, np_trophy_create_context,
            int32_t(int32_t *context, UserId user, uint32_t service_label, uint64_t options));
RT_ORIGINAL(0x02fc0bb8, np_trophy_create_handle, int32_t(int32_t *handle));
constexpr uint32_t default_service_label = 0;
constexpr uint64_t no_options = 0;

// The engine thread's constructor with a stack size and a core mask (replaced in
// thread_construct.cpp; called here as the game's own) and the call that starts a built thread
// (kept original, 149 bytes). The trophy object is the thread's procedure object.
RT_ORIGINAL(0x0248afe0, thread_construct_with_affinity,
            void(Thread *thread, void *procedure, uint64_t stack_size, uint64_t core_mask, const char *name,
                 uint64_t argument));
RT_ORIGINAL(0x0248b9e0, thread_start, void(Thread *thread));
RT_GLOBAL(0x04d3ae64, update_thread_name, const char);
constexpr uint64_t update_thread_stack_size = 0x4000;
constexpr uint64_t update_thread_core_mask = 0x30;
constexpr uint64_t update_thread_argument = 0x400;

}  // namespace trophy
