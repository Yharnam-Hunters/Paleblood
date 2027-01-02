// SPDX-License-Identifier: GPL-2.0-or-later
// Menu: four steps of ModelViewerInsStep_forFacegen (face_viewer_step.h), the viewer of the face
// that character creation generates: the request of its parts files, the wait for them, the building
// of its models and animations, and the release of the files. The last two are named Wait in the
// game but never wait. The step table calls each one with the object.
#include "face_viewer_step.h"

#include "../loading/file_copy_resource.h"
#include "title_menu_step.h"

namespace face_viewer = menu::face_viewer;

using face_viewer::AnimationFile;
using face_viewer::FaceViewerStep;
using face_viewer::ModelSettings;
using face_viewer::Models;
using face_viewer::PartAnimation;
using face_viewer::PartModel;
using face_viewer::PartsFile;

namespace {

// Counts the step and marks it done, in that order.
void move_on(FaceViewerStep *step)
{
    face_viewer::count_step(step);
    step->step_done = 1;
}

// The content of a part's model file, or null when anything on the way to it is missing.
Models *models_of(const PartsFile *file)
{
    if (!file || !file->content || !file->content->model)
        return nullptr;
    return file->content->model->models;
}

// Allocates and builds a model, and gives it its own class. Null when the allocation fails.
PartModel *create_model(const FaceViewerStep *step, Models *content)
{
    engine::Allocator *heap = loading::file_copy::resource_heap_instance.get();
    auto *model = static_cast<PartModel *>(heap->allocate(sizeof(PartModel), alignof(PartModel)));
    if (!model)
        return nullptr;
    // A copy: the constructor can write through this argument, and the game's own settings must stay
    // as they are for the next model.
    const ModelSettings settings = face_viewer::default_model_settings.get();
    face_viewer::model_construct(model, &settings, content, step->debug_menu, face_viewer::model_name.address());
    model->vtable = face_viewer::part_model_vtable.address();
    return model;
}

// Allocates and builds an animation. Null when the allocation fails.
PartAnimation *create_animation(const FaceViewerStep *step, Models *content, AnimationFile *file)
{
    engine::Allocator *heap = face_viewer::animation_heap_instance.get();
    auto *animation = static_cast<PartAnimation *>(heap->allocate(sizeof(PartAnimation), alignof(PartAnimation)));
    if (animation)
        face_viewer::animation_construct(animation, content, file, step->unknown_0x3b8, step->debug_menu);
    return animation;
}

// Builds one part of a source: its model, and its animation when the part's own file has one. A
// source's entry without a model leaves the part as it is. The animation is built even when the
// model's allocation failed.
void build_part(FaceViewerStep *step, size_t source, size_t part)
{
    const uint32_t entry = face_viewer::part_entry_numbers.address()[part];
    Models *content = models_of(step->sources[source]->entries[entry].file);
    if (!content)
        return;
    step->models[source][part] = create_model(step, content);
    // Both sources use the same files. A file is expected to have its content by now: that is not checked.
    if (const PartsFile *file = step->files[part]) {
        if (AnimationFile *animation_file = file->content->animation)
            step->animations[source][part] = create_animation(step, content, animation_file);
    }
    // Read again, as in the original: building the animation can change the slot.
    const PartModel *model = step->models[source][part];
    if (!model)
        return;
    // Without an animation file this is whatever the object already held.
    if (const PartAnimation *animation = step->animations[source][part])
        face_viewer::connect_animated_model(model->unknown_0x10, model->unknown_0x20, animation->unknown_0xc0);
    else
        face_viewer::connect_model(model->unknown_0x10, model->unknown_0x20);
}

// Hands a file back to SprjFile. The slot is read again once SprjFile is found, because the report
// of a missing SprjFile can change it; what it then holds is released, null included.
void release_file(PartsFile *const &slot)
{
    ai::area_block::SprjFile *sprj_file = menu::title::require_sprj_file();
    sprj_file->vtable->release_resource(sprj_file, slot);
}

}  // namespace

// STEP_Init_forLoadResource: requests the five parts files. SprjFile is required again for each.
extern "C" void bb_menu_face_viewer_step_init_load_01d7c460(FaceViewerStep *step)
{
    menu::title::reset_file_slot(&step->pending_files);
    const char16_t *const paths[] = {
        face_viewer::parts_path_0.address(), face_viewer::parts_path_1.address(), face_viewer::parts_path_2.address(),
        face_viewer::parts_path_3.address(), face_viewer::parts_path_4.address(),
    };
    PartsFile **file = step->files;
    for (const char16_t *path : paths)
        *file++ = face_viewer::request_parts_file(menu::title::require_sprj_file(), path, &step->pending_files);
    move_on(step);
}

// STEP_Wait_forLoadResource: moves on once no requested file is pending.
extern "C" void bb_menu_face_viewer_step_wait_load_01d7c5f0(FaceViewerStep *step)
{
    if (!step->pending_files)
        move_on(step);
}

// STEP_Wait_forConstructResource: builds the parts of every source the viewer has, and moves on. A
// source is checked once, before its first part.
extern "C" void bb_menu_face_viewer_step_wait_construct_01d7c640(FaceViewerStep *step)
{
    for (size_t source = 0; source < face_viewer::source_count; ++source) {
        if (!step->sources[source])
            continue;
        for (size_t part = 0; part < face_viewer::part_count; ++part)
            build_part(step, source, part);
    }
    move_on(step);
}

// STEP_Wait_forReleseResource: releases the files and moves on. The nine part files are cleared, the
// last one keeps its pointer.
extern "C" void bb_menu_face_viewer_step_wait_release_01d7d9d0(FaceViewerStep *step)
{
    for (PartsFile *&file : step->files) {
        if (file) {
            release_file(file);
            file = nullptr;
        }
    }
    if (step->file_0x280)
        release_file(step->file_0x280);
    move_on(step);
}
