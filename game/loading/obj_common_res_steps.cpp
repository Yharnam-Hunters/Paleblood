// SPDX-License-Identifier: GPL-2.0-or-later
// Loading: eight steps of ObjCommonRes (obj_common_res_step.h), the resources that the objects of
// one type share. While the resources are wanted, the steps wait for the model, start its textures
// and wait for them; once nobody wants them, they release the textures and then the model, and the
// object goes back to STEP_NoData. STEP_Init, STEP_Model_Init and STEP_Finish are not here.
#include "obj_common_res_step.h"

#include "../menu/title_menu_step.h"

namespace obj_common_res = loading::obj_common_res;

using loading::obj_res::loaded_or_missing;
using obj_common_res::FileResource;
using obj_common_res::ObjCommonRes;
using obj_common_res::TextureList;
using obj_common_res::TextureSet;

namespace {

bool wanted(const ObjCommonRes *object)
{
    return object->use_count > 0;
}

// Moves on to the next step of the table. The vtable is read after the count.
void advance(ObjCommonRes *object)
{
    obj_common_res::count_step(object);
    object->vtable->mark_step_changed(object);
}

// Goes to a given step of the table. The vtable is read again for the mark, after the go to.
void jump_to(ObjCommonRes *object, int32_t step)
{
    object->vtable->go_to_step(object, step);
    object->vtable->mark_step_changed(object);
}

// Hands one of the object's resources back to SprjFile and clears it. The slot is read again once
// SprjFile is found, because the report of a missing SprjFile can change it; what it then holds is
// released, null included.
void release_resource(FileResource **slot)
{
    if (*slot == nullptr)
        return;
    ai::area_block::SprjFile *file = menu::title::require_sprj_file();
    file->vtable->release_resource(file, *slot);
    *slot = nullptr;
}

// Whether every texture of the list is loaded or missing; when they all are, the set is marked
// ready. It is called only while the mark is clear, so a texture that is not loaded leaves it
// clear. (The original stores 1 before the walk and 0 again at the first texture that is not
// loaded; the walk calls nothing, so only the final mark can be seen.)
bool textures_ready(TextureSet *set, const TextureList *list)
{
    const uint32_t count = list->count;
    for (uint32_t i = 0; i < count; ++i) {
        if (!loaded_or_missing(list->entries()[i]))
            return false;
    }
    set->all_ready = 1;
    return true;
}

}  // namespace

// STEP_NoData: waits until the resources are wanted.
extern "C" void bb_loading_obj_common_res_step_no_data_0199a780(ObjCommonRes *object)
{
    if (wanted(object))
        advance(object);
}

// STEP_Model_Wait: moves on once both resources are loaded or missing, or at once when they are no
// longer wanted. (The original reads the second state before it tests the first. A read changes
// nothing a caller can see, so the replacement tests them in turn and may skip the second read.)
extern "C" void bb_loading_obj_common_res_step_model_wait_0199ac20(ObjCommonRes *object)
{
    if (wanted(object)) {
        if (!loaded_or_missing(object->model) || !loaded_or_missing(object->unknown_0x118))
            return;
    }
    advance(object);
}

// STEP_Model_Finish: goes to the textures while the resources are wanted, otherwise moves on to
// STEP_Model_Release.
extern "C" void bb_loading_obj_common_res_step_model_finish_0199ac90(ObjCommonRes *object)
{
    if (wanted(object))
        jump_to(object, obj_common_res::step_tex_init);
    else
        advance(object);
}

// STEP_Model_Release: releases the second resource and then the model, goes back to STEP_NoData and
// takes the object out of the debug menu.
extern "C" void bb_loading_obj_common_res_step_model_release_0199acd0(ObjCommonRes *object)
{
    release_resource(&object->unknown_0x118);
    release_resource(&object->model);
    jump_to(object, obj_common_res::step_no_data);
    obj_common_res::remove_debug_menu_entry(object);
}

// STEP_Tex_Init: starts the textures of the two resources and moves on.
extern "C" void bb_loading_obj_common_res_step_tex_init_0199adb0(ObjCommonRes *object)
{
    obj_common_res::texture_set_start(&object->textures, object->model, object->unknown_0x118);
    advance(object);
}

// STEP_Tex_Wait: moves on once every texture is loaded or missing, or at once when the resources
// are no longer wanted, the set has no model or it was already ready. A set with a model and no
// list stays here.
extern "C" void bb_loading_obj_common_res_step_tex_wait_0199adf0(ObjCommonRes *object)
{
    TextureSet *set = &object->textures;
    if (wanted(object) && set->model != nullptr && set->all_ready == 0) {
        const TextureList *list = set->list;
        if (list == nullptr || !textures_ready(set, list))
            return;
    }
    advance(object);
}

// STEP_Tex_Finish: holds the textures while the resources are wanted.
extern "C" void bb_loading_obj_common_res_step_tex_finish_0199ae80(ObjCommonRes *object)
{
    if (wanted(object))
        return;
    advance(object);
}

// STEP_Tex_Release: releases the textures and goes back to STEP_Model_Finish, which decides between
// starting them again and releasing the model.
extern "C" void bb_loading_obj_common_res_step_tex_release_0199aeb0(ObjCommonRes *object)
{
    obj_common_res::texture_set_release(&object->textures);
    jump_to(object, obj_common_res::step_model_finish);
}
