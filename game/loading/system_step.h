// SPDX-License-Identifier: GPL-2.0-or-later
// Loading: the step object of SprjSystemStep, which brings the game up in five boot phases and then
// runs the game flow, and what its steps call. The boot setup at 0x0241ce40 fills its fifteen-entry
// step table; system_steps.cpp replaces four of them (STEP_Wait_forBootPhase2,
// STEP_Wait_forBootPhase4, STEP_Wait_forGameFlow, STEP_Finish). The owners it holds, the object the
// game flow's owner keeps and the request sent to it are the ones of the title flow step
// (menu/title_flow_step.h). What the members are beyond what these steps do with them is not
// established: they are named after their place.
#pragma once

#include <cstddef>
#include <cstdint>

#include "../menu/title_flow_step.h"
#include "runtime/original.h"

namespace loading::system_step {

using menu::title_flow::FlowObject;
using menu::title_flow::Owner;
static_assert(sizeof(Owner) == 0x18);   // the step keeps an array of them

// The object embedded at the end of the known part of the step; its class is not established.
// STEP_Finish calls its slot +0x30.
struct EmbeddedObject;
struct EmbeddedObjectVtable {
    void *unknown_slots[6];
    void (*slot_0x30)(EmbeddedObject *);
};
static_assert(offsetof(EmbeddedObjectVtable, slot_0x30) == 0x30);
struct EmbeddedObject {
    const EmbeddedObjectVtable *vtable;
};

struct SystemStep;
struct SystemStepVtable {
    void *unknown_slots[15];
    // Answers whether the step has the named request pending (meaning inferred from its use).
    bool (*has_request)(SystemStep *, const char16_t *name);
};
static_assert(offsetof(SystemStepVtable, has_request) == 0x78);

constexpr int owner_count = 18;

struct SystemStep {
    const SystemStepVtable *vtable;
    uint8_t unknown_0x008[0x54];
    int32_t state;   // the table index: counted on by advance, left at -1 by STEP_Finish
    uint8_t done;    // set by the two boot phase waits once they have moved on
    uint8_t unknown_0x061[0x6f];
    Owner owners[owner_count];   // released by STEP_Finish
    Owner game_flow;             // the object STEP_Wait_forGameFlow waits on
    EmbeddedObject unknown_0x298;
};
static_assert(offsetof(SystemStep, state) == 0x5c && offsetof(SystemStep, done) == 0x60);
static_assert(offsetof(SystemStep, owners) == 0xd0 && offsetof(SystemStep, game_flow) == 0x280);
static_assert(offsetof(SystemStep, unknown_0x298) == 0x298);
constexpr int32_t state_finished = -1;

// Counts the step on (+0x5c) and checks the next index against the table (it reports when the
// index runs past it); kept original, 236 bytes.
RT_ORIGINAL(0x0241fb70, advance, void(SystemStep *));

// The graphics manager, seen only as far as STEP_Wait_forBootPhase2 reads it. Its constructor
// clears the byte and later setup code sets it, so "ready" is inferred.
struct SprjGraphics {
    uint8_t unknown_0x00[0x80];
    uint8_t ready;
};
static_assert(offsetof(SprjGraphics, ready) == 0x80);
RT_GLOBAL(0x05940190, sprj_graphics_instance, SprjGraphics *);

// The two singletons STEP_Wait_forBootPhase4 checks for, with the names it reports them by.
struct FaceGenMan;
RT_GLOBAL(0x0593d730, face_gen_man_instance, FaceGenMan *);
RT_GLOBAL(0x04d3ad3a, face_gen_man_name, const char);
struct CSEntryfilelistRepository;
RT_GLOBAL(0x0593e8c0, entry_file_list_repository_instance, CSEntryfilelistRepository *);
RT_GLOBAL(0x04d3ad11, entry_file_list_repository_name, const char);

// Whether FaceGenMan has its data (1285 bytes), and whether one file SprjFile looks up is loaded or
// missing (238 bytes; which file is not established). Both kept original.
RT_ORIGINAL(0x01c4ada0, face_gen_man_ready, bool(FaceGenMan *));
RT_ORIGINAL(0x01dcceb0, boot_file_loaded_or_missing, bool());

// A record of four pointers to objects it owns, and its teardown, which destroys and frees the four
// (214 bytes, kept original). What they are is not established.
struct OwnedRecord {
    void *owned_0x00;
    void *owned_0x08;
    void *owned_0x10;
    void *owned_0x18;
};
static_assert(sizeof(OwnedRecord) == 0x20);
RT_GLOBAL(0x059404f0, record_instance_0x059404f0, OwnedRecord *);
RT_ORIGINAL(0x024333f0, record_teardown, void(OwnedRecord *));

}  // namespace loading::system_step
