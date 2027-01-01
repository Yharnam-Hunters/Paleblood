// SPDX-License-Identifier: GPL-2.0-or-later
// Loading: the step object of ObjRes, the resources of one placed object, and what its steps call.
// The boot setup at 0x019aaaa0 fills its fourteen-entry step table (Init, NoData, CommonRes_Init,
// CommonRes_Wait, CommonRes_Ready, CommonRes_Release, InsRes_Init, InsRes_Wait, InsRes_Ready,
// InsRes_Release, Model_Init, Model_Ready, Model_Release, Finish; each name starts with STEP_ in
// the game); obj_res_steps.cpp replaces ten of them. The steps climb through three stages (the
// resource shared by objects of a kind, the object's own resources, the model) or go back down,
// until they reach the level the object asks for. What the fields are beyond what these steps do
// with them is not established: they are named after their use here or their place.
#pragma once

#include <cstddef>
#include <cstdint>

#include "runtime/original.h"

namespace loading::obj_res {

// A file the loading side fills in; the wait step reads its state byte.
struct FileResource {
    uint8_t unknown_0x00[0x78];
    uint8_t state;
};
static_assert(offsetof(FileResource, state) == 0x78);
constexpr uint8_t file_loaded = 4;

// A file the steps wait for is done once it is loaded; a missing (null) one has nothing to wait for.
inline bool loaded_or_missing(const FileResource *file)
{
    return file == nullptr || file->state == file_loaded;
}

// The files of the object's own resources: a count, then that many entries right after this header.
struct FileEntry {
    FileResource *file;  // may be null
    void *unknown_0x08;
};
static_assert(sizeof(FileEntry) == 0x10);
struct FileList {
    uint32_t count;
    uint8_t unknown_0x04[0x4];

    const FileEntry *entries() const { return reinterpret_cast<const FileEntry *>(this + 1); }
};
static_assert(sizeof(FileList) == 0x8);

// The object's own resources, a block inside the step object.
struct InstanceResources {
    FileResource *source;  // the shared resource's file they were started from; null: not started
    void *unknown_0x08;
    FileList *files;
    // Set once every file is loaded. Volatile because the wait step sets it before it looks at the
    // files and reads it again after, as the original does.
    volatile uint8_t all_loaded;
};
static_assert(offsetof(InstanceResources, files) == 0x10 && offsetof(InstanceResources, all_loaded) == 0x18);

// A part of the shared resource that is called when its first user arrives and when its last one
// leaves, with the same number both times. What the call does is not established.
struct SharedPart;
struct SharedPartVtable {
    void *unknown_slots[5];
    void (*slot_0x28)(SharedPart *, int32_t value);
};
static_assert(offsetof(SharedPartVtable, slot_0x28) == 0x28);
struct SharedPart {
    const SharedPartVtable *vtable;
    uint8_t unknown_0x08[0x38];
};
constexpr int32_t shared_part_value = 5;

// The resource the objects of a kind share. It is a step object of its own (ObjCommonRes, going by
// its layout and by the step its users wait for).
struct SharedResource;
struct SharedResourceVtable {
    void *unknown_slots[11];
    int32_t (*current_step)(SharedResource *);
};
static_assert(offsetof(SharedResourceVtable, current_step) == 0x58);
struct SharedResource {
    const SharedResourceVtable *vtable;
    uint8_t unknown_0x008[0xc0];
    SharedPart part;
    uint32_t users;  // only counted and compared with 0 here
    uint8_t unknown_0x10c[0x4];
    FileResource *file;
};
static_assert(offsetof(SharedResource, part) == 0xc8 && offsetof(SharedResource, users) == 0x108);
static_assert(offsetof(SharedResource, file) == 0x110);
// The step the shared resource rests on once it is loaded (Tex_Finish in ObjCommonRes's table).
constexpr int32_t shared_step_loaded = 8;

// How far an object asks to be loaded. The steps compare it as a signed number.
constexpr int32_t level_nothing = 0;
constexpr int32_t level_shared = 1;
constexpr int32_t level_instance = 2;

// The step object the table entries are called with.
struct ObjResStep;
struct ObjResStepVtable {
    void *unknown_slots_0x00[5];
    void (*go_to)(ObjResStep *, int32_t step);  // chooses the table entry that runs next
    void *unknown_slot_0x30;
    void (*run_again)(ObjResStep *);  // asks for the next step in the same update
};
static_assert(offsetof(ObjResStepVtable, go_to) == 0x28 && offsetof(ObjResStepVtable, run_again) == 0x38);
struct ObjResStep {
    const ObjResStepVtable *vtable;
    uint8_t unknown_0x008[0x100];
    uint8_t unknown_0x108[0x10];  // handed to the start of the object's own resources
    uint8_t unknown_0x118[0x28];
    int32_t level;                // how far the object asks to be loaded
    uint8_t unknown_0x144[0x4];
    uint8_t flags;
    uint8_t unknown_0x149[0x7];
    SharedResource *shared;
    InstanceResources instance;
};
static_assert(offsetof(ObjResStep, unknown_0x108) == 0x108 && offsetof(ObjResStep, level) == 0x140);
static_assert(offsetof(ObjResStep, flags) == 0x148 && offsetof(ObjResStep, shared) == 0x150);
static_assert(offsetof(ObjResStep, instance) == 0x158 && sizeof(ObjResStep) == 0x178);

// ObjResStep::flags: the stages that are ready, and whether the object counts as a user of the
// shared resource.
constexpr uint8_t flag_shared_ready = 0x1;
constexpr uint8_t flag_instance_ready = 0x2;
constexpr uint8_t flag_model_ready = 0x4;
constexpr uint8_t flag_shared_user = 0x8;

// Table entries the steps jump to.
constexpr int32_t step_no_data = 1;
constexpr int32_t step_common_ready = 4;
constexpr int32_t step_ins_init = 6;
constexpr int32_t step_ins_ready = 8;
constexpr int32_t step_model_init = 10;

// Chooses the following table entry (236 bytes, kept original: it can write a debug report).
RT_ORIGINAL(0x019adf10, step_next, void(ObjResStep *));
// Starts the object's own resources from the shared resource's file (1815 bytes), and releases them
// (451 bytes). Both kept original. The third argument's meaning is not established.
RT_ORIGINAL(0x019a8ef0, instance_start, void(InstanceResources *, FileResource *source, void *unknown));
RT_ORIGINAL(0x019a8d20, instance_release, void(InstanceResources *));

}  // namespace loading::obj_res
