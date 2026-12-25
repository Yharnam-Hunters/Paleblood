// SPDX-License-Identifier: GPL-2.0-or-later
// Loading: eight steps of ObjCommonRes (obj_common_res_step.h), the resources that the objects of
// one type share. While the resources are wanted, the steps wait for the model, start its textures
// and wait for them; once nobody wants them, they release the textures and then the model, and the
// object goes back to STEP_NoData. STEP_Init, STEP_Model_Init and STEP_Finish are not here.
#include "obj_common_res_step.h"

#include "../ai/area_block_step.h"
#include "../engine/engine.h"

namespace obj_common_res = loading::obj_common_res;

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

void go_to(ObjCommonRes *object, int32_t step)
{
    object->vtable->go_to_step(object, step);
}

// A missing resource has nothing to wait for. The state is read through volatile so that the
// compiler keeps the read where the answer no longer depends on it.
bool ready_or_missing(const FileResource *resource)
{
    if (resource == nullptr)
        return true;
    return *static_cast<const volatile uint8_t *>(&resource->state) == obj_common_res::resource_ready;
}

// Hands one of the object's resources back to SprjFile and clears it. A missing SprjFile is reported
// by name; the singleton and the resource are then both read again, and used whatever they hold.
void release_resource(FileResource **slot)
{
    using namespace ai::area_block;
    FileResource *resource = *slot;
    if (resource == nullptr)
        return;
    SprjFile *file = sprj_file_instance.get();
    if (file == nullptr) {
        engine::fatal_error(derived_singleton_check_file.address(), derived_singleton_check_line,
                            engine::singleton_check_message.address(), sprj_file_name.address());
        file = sprj_file_instance.get();
        resource = *slot;
    }
    file->vtable->release_resource(file, resource);
    *slot = nullptr;
}

// Marks the set as ready, then walks its list and takes the mark back at the first texture that is
// not. The mark is read again after the walk, as the original does (an empty list skips that).
bool textures_ready(TextureSet *set, const TextureList *list)
{
    set->all_ready = 1;
    const uint32_t count = list->count;
    if (count == 0)
        return true;
    for (uint32_t i = 0; i < count; ++i) {
        if (!ready_or_missing(list->entries()[i])) {
            set->all_ready = 0;
            return false;
        }
    }
    return *static_cast<const volatile uint8_t *>(&set->all_ready) != 0;
}

}  // namespace

// STEP_NoData: waits until the resources are wanted.
extern "C" void bb_loading_obj_common_res_step_no_data_0199a780(ObjCommonRes *object)
{
    if (wanted(object))
        advance(object);
}

// STEP_Model_Wait: moves on once both resources are ready or missing, or at once when they are no
// longer wanted. The second state is read even when the first resource is not ready.
extern "C" void bb_loading_obj_common_res_step_model_wait_0199ac20(ObjCommonRes *object)
{
    if (wanted(object)) {
        const bool model_ready = ready_or_missing(object->model);
        const bool second_ready = ready_or_missing(object->unknown_0x118);
        if (!model_ready || !second_ready)
            return;
    }
    advance(object);
}

// STEP_Model_Finish: goes to the textures while the resources are wanted, otherwise moves on to
// STEP_Model_Release.
extern "C" void bb_loading_obj_common_res_step_model_finish_0199ac90(ObjCommonRes *object)
{
    if (wanted(object))
        go_to(object, obj_common_res::step_tex_init);
    else
        obj_common_res::count_step(object);
    object->vtable->mark_step_changed(object);
}

// STEP_Model_Release: releases the second resource and then the model, goes back to STEP_NoData and
// takes the object out of the debug menu.
extern "C" void bb_loading_obj_common_res_step_model_release_0199acd0(ObjCommonRes *object)
{
    release_resource(&object->unknown_0x118);
    release_resource(&object->model);
    go_to(object, obj_common_res::step_no_data);
    object->vtable->mark_step_changed(object);
    obj_common_res::remove_debug_menu_entry(object);
}

// STEP_Tex_Init: starts the textures of the two resources and moves on.
extern "C" void bb_loading_obj_common_res_step_tex_init_0199adb0(ObjCommonRes *object)
{
    obj_common_res::texture_set_start(&object->textures, object->model, object->unknown_0x118);
    advance(object);
}

// STEP_Tex_Wait: moves on once every texture is ready, or at once when the resources are no longer
// wanted, the set has no model or it was already ready. A set with a model and no list stays here.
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
    go_to(object, obj_common_res::step_model_finish);
    object->vtable->mark_step_changed(object);
}
