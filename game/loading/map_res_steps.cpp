// SPDX-License-Identifier: GPL-2.0-or-later
// Loading: ten steps of MapRes (map_res_step.h), the step machine that loads one map part's model
// and textures as far as its wanted level asks. The Init steps request files, the Finish steps mark
// them loaded and choose the way up or down, and the Release step gives them back. A step that
// moves to another table entry marks itself done through the vtable, read again after the move; a
// step that stays does neither. The Wait steps and the other Release steps stay original for now.
#include "map_res_step.h"

#include "../engine/buffer_release.h"

using namespace loading::map_res;

namespace {

void next_step(MapRes *res)
{
    count_step(res);
    res->vtable->mark_step_done(res);
}

void go_to_step(MapRes *res, int32_t index)
{
    res->vtable->set_step(res, index);
    res->vtable->mark_step_done(res);
}

// The loaded model file's content, or null while there is none.
Models *loaded_models(const MapRes *res)
{
    const FileHandle *handle = res->model.handle;
    if (handle == nullptr || handle->state != file_loaded)
        return nullptr;
    const ModelResource *resource = handle->resource;
    return resource == nullptr ? nullptr : resource->models;
}

}  // namespace

// STEP_NoData: stays until some level is wanted (a negative one counts).
extern "C" void bb_loading_map_res_step_no_data_0198c2d0(MapRes *res)
{
    if (res->wanted_level != level_none)
        next_step(res);
}

// STEP_Model_Init: requests the part's model file. The part is not checked for null.
extern "C" void bb_loading_map_res_step_model_init_0198c300(MapRes *res)
{
    request_model(&res->model, res->part, res);
    next_step(res);
}

// STEP_Model_Finish: with nothing wanted it moves on to the model's release, at the model level it
// stays, and above that it goes to the textures the part asks for first.
extern "C" void bb_loading_map_res_step_model_finish_0198c680(MapRes *res)
{
    res->loaded |= model_loaded;
    int32_t level = res->wanted_level;
    if (level <= level_none)
        next_step(res);
    else if (level >= level_low_textures)
        go_to_step(res, res->part->flags_64 & part_loads_low_textures ? step_low_textures_init
                                                                      : step_high_textures_init);
}

// STEP_LoTex_Init: requests the files of the holder at +0x120 and the low textures. Without a loaded
// model it only moves on.
extern "C" void bb_loading_map_res_step_lo_tex_init_0198c810(MapRes *res)
{
    if (Models *models = loaded_models(res)) {
        request_holder_120(&res->holder_0x120, models, &res->object_0xd8);
        request_textures(&res->low_textures, models, &res->object_0xd8);
    }
    next_step(res);
}

// STEP_LoTex_Finish: below the low texture level it moves on to their release, at that level it
// stays, and above it goes on to the high textures.
extern "C" void bb_loading_map_res_step_lo_tex_finish_0198ca30(MapRes *res)
{
    res->loaded |= low_textures_loaded;
    int32_t level = res->wanted_level;
    if (level < level_low_textures)
        next_step(res);
    else if (level >= level_high_textures)
        go_to_step(res, step_both_textures_init);
}

// STEP_LoHiTex_Init: adds the high textures to the low ones.
extern "C" void bb_loading_map_res_step_lo_hi_tex_init_0198cbe0(MapRes *res)
{
    if (Models *models = loaded_models(res))
        request_textures(&res->high_textures, models, &res->object_0xd8);
    next_step(res);
}

// STEP_LoHiTex_Finish: stays while the high textures are wanted.
extern "C" void bb_loading_map_res_step_lo_hi_tex_finish_0198cd70(MapRes *res)
{
    res->loaded |= high_textures_loaded;
    if (res->wanted_level <= level_low_textures)
        next_step(res);
}

// STEP_LoHiTex_Release: gives the high textures back and returns to STEP_LoTex_Finish. The list of
// files is freed here when the release above did not run or left it.
extern "C" void bb_loading_map_res_step_lo_hi_tex_release_0198cdb0(MapRes *res)
{
    res->loaded &= static_cast<uint8_t>(~high_textures_loaded);
    TextureHolder *holder = &res->high_textures;
    if (holder->models != nullptr)
        release_textures(holder);
    holder->files_loaded = false;
    if (void *files = holder->files) {
        engine::release_buffer(files);
        holder->files = nullptr;
    }
    go_to_step(res, step_low_textures_finish);
}

// STEP_HiTex_Init: like STEP_LoTex_Init, with the high textures in place of the low ones.
extern "C" void bb_loading_map_res_step_hi_tex_init_0198ce80(MapRes *res)
{
    if (Models *models = loaded_models(res)) {
        request_holder_120(&res->holder_0x120, models, &res->object_0xd8);
        request_textures(&res->high_textures, models, &res->object_0xd8);
    }
    next_step(res);
}

// STEP_HiTex_Finish: stays while any textures are wanted: without low ones, the high textures serve
// the low level too.
extern "C" void bb_loading_map_res_step_hi_tex_finish_0198d0a0(MapRes *res)
{
    res->loaded |= high_textures_loaded;
    if (res->wanted_level <= level_model)
        next_step(res);
}
