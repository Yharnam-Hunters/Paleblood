// SPDX-License-Identifier: GPL-2.0-or-later
// Loading: ten steps of ObjRes (obj_res_step.h), the resources of one placed object. Each stage
// (the shared resource, the object's own resources, the model) has a step it rests on, its Ready
// step: from there the object's level sends it up to the next stage, down to the release of this
// one, or leaves it where it is. STEP_NoData (0x019aa590) stays original for now; STEP_Init,
// STEP_Model_Init and STEP_Finish are copies of common shapes and are not replaced here.
#include "obj_res_step.h"

namespace obj_res = loading::obj_res;

using obj_res::FileEntry;
using obj_res::FileList;
using obj_res::InstanceResources;
using obj_res::ObjResStep;
using obj_res::SharedResource;

namespace {

// Goes on with the following table entry, in the same update.
void go_on(ObjResStep *step)
{
    obj_res::step_next(step);
    step->vtable->run_again(step);
}

// Goes on with another table entry, in the same update.
void jump_to(ObjResStep *step, int32_t entry)
{
    step->vtable->go_to(step, entry);
    step->vtable->run_again(step);
}

bool is_loaded(const FileEntry &entry)
{
    return entry.file == nullptr || entry.file->state == obj_res::file_loaded;
}

}  // namespace

// STEP_CommonRes_Init: becomes a user of the shared resource, whose part is called for the first one.
extern "C" void bb_loading_obj_res_step_common_init_019aa5c0(ObjResStep *step)
{
    SharedResource *shared = step->shared;
    uint32_t users_before = shared->users++;
    if (users_before == 0)
        shared->part.vtable->slot_0x28(&shared->part, obj_res::shared_part_value);
    step->flags |= obj_res::flag_shared_user;
    go_on(step);
}

// STEP_CommonRes_Wait: waits until the shared resource is loaded, unless the object no longer asks
// for anything. The shared resource is not looked at in that case.
extern "C" void bb_loading_obj_res_step_common_wait_019aa620(ObjResStep *step)
{
    if (step->level > obj_res::level_nothing) {
        SharedResource *shared = step->shared;
        if (shared->vtable->current_step(shared) != obj_res::shared_step_loaded)
            return;
    }
    go_on(step);
}

// STEP_CommonRes_Ready: the following entry is this stage's release.
extern "C" void bb_loading_obj_res_step_common_ready_019aa670(ObjResStep *step)
{
    step->flags |= obj_res::flag_shared_ready;
    int32_t level = step->level;
    if (level <= obj_res::level_nothing)
        go_on(step);
    else if (level > obj_res::level_shared)
        jump_to(step, obj_res::step_ins_init);
}

// STEP_CommonRes_Release: stops being a user of the shared resource, whose part is called for the
// last one, and goes back to STEP_NoData.
extern "C" void bb_loading_obj_res_step_common_release_019aa6c0(ObjResStep *step)
{
    step->flags &= static_cast<uint8_t>(~obj_res::flag_shared_ready);
    SharedResource *shared = step->shared;
    if (--shared->users == 0)
        shared->part.vtable->slot_0x28(&shared->part, obj_res::shared_part_value);
    step->flags &= static_cast<uint8_t>(~obj_res::flag_shared_user);
    jump_to(step, obj_res::step_no_data);
}

// STEP_InsRes_Init: starts the object's own resources from the shared resource's file, which is
// passed on even when it is null.
extern "C" void bb_loading_obj_res_step_ins_init_019aa720(ObjResStep *step)
{
    obj_res::instance_start(&step->instance, step->shared->file, step->unknown_0x108);
    go_on(step);
}

// STEP_InsRes_Wait: waits until every file of the object's own resources is loaded, unless the
// object no longer asks for them or they were never started. Without a file list it keeps waiting.
extern "C" void bb_loading_obj_res_step_ins_wait_019aa770(ObjResStep *step)
{
    InstanceResources &instance = step->instance;
    if (step->level >= obj_res::level_instance && instance.source != nullptr && !instance.all_loaded) {
        const FileList *files = instance.files;
        if (files == nullptr)
            return;
        // Set first and taken back at the first file that is not loaded, as in the original.
        instance.all_loaded = 1;
        uint32_t count = files->count;
        for (uint32_t i = 0; i < count; ++i) {
            if (!is_loaded(files->entries()[i])) {
                instance.all_loaded = 0;
                return;
            }
        }
        // The original reads the byte again here, though nothing it called could have changed it.
        if (count != 0 && !instance.all_loaded)
            return;
    }
    go_on(step);
}

// STEP_InsRes_Ready: the following entry is this stage's release.
extern "C" void bb_loading_obj_res_step_ins_ready_019aa810(ObjResStep *step)
{
    step->flags |= obj_res::flag_instance_ready;
    int32_t level = step->level;
    if (level < obj_res::level_instance)
        go_on(step);
    else if (level > obj_res::level_instance)
        jump_to(step, obj_res::step_model_init);
}

// STEP_InsRes_Release: releases the object's own resources and goes back to the shared stage.
extern "C" void bb_loading_obj_res_step_ins_release_019aa860(ObjResStep *step)
{
    step->flags &= static_cast<uint8_t>(~obj_res::flag_instance_ready);
    obj_res::instance_release(&step->instance);
    jump_to(step, obj_res::step_common_ready);
}

// STEP_Model_Ready: the last stage, so it only ever goes on to its release.
extern "C" void bb_loading_obj_res_step_model_ready_019aa8c0(ObjResStep *step)
{
    step->flags |= obj_res::flag_model_ready;
    if (step->level <= obj_res::level_instance)
        go_on(step);
}

// STEP_Model_Release: goes back to the stage of the object's own resources.
extern "C" void bb_loading_obj_res_step_model_release_019aa900(ObjResStep *step)
{
    step->flags &= static_cast<uint8_t>(~obj_res::flag_model_ready);
    jump_to(step, obj_res::step_ins_ready);
}
