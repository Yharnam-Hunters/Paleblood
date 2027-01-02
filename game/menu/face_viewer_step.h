// SPDX-License-Identifier: GPL-2.0-or-later
// Menu: the step object of ModelViewerInsStep_forFacegen, the viewer that shows the face character
// creation generates, and what its loading, building and releasing steps call. The boot setup at
// 0x01d7dc30 fills its twelve-entry step table: STEP_Init, then Init and Wait steps for loading the
// files (forLoadResource) and building the models (forConstructResource), Init_forViewer and
// Update_forViewer, Init and Wait steps for destroying the models (forDestructResource) and
// releasing the files (forReleseResource, as the game spells it), and STEP_Finish.
// face_viewer_steps.cpp replaces four of them. A field whose meaning is not established is named
// after its place.
#pragma once

#include <cstddef>
#include <cstdint>

#include "../engine/allocator.h"
#include "../loading/map_res_step.h"
#include "runtime/original.h"

namespace ai::area_block {
struct SprjFile;
}

namespace menu::face_viewer {

// A model file inside a parts file, and its content: read the same way as the model of a map part
// (that it is the same class is inferred from that).
using loading::map_res::ModelResource;
using loading::map_res::Models;

// What a parts file holds once it is loaded, seen only as far as these steps read it.
struct AnimationFile;
struct PartsContent {
    uint8_t unknown_0x00[0x88];
    ModelResource *model;
    uint8_t unknown_0x90[0x38];
    AnimationFile *animation;   // null: the part has no animation of its own
};
static_assert(offsetof(PartsContent, model) == 0x88 && offsetof(PartsContent, animation) == 0xc8);

// A parts file SprjFile loads.
struct PartsFile {
    uint8_t unknown_0x00[0x88];
    PartsContent *content;
};
static_assert(offsetof(PartsFile, content) == 0x88);

// One of the two objects the parts' models come from: a table of entries, each with a file. That
// the file is a parts file is inferred: it is read like one.
struct PartEntry {
    uint8_t unknown_0x00[0x38];
    PartsFile *file;
    uint8_t unknown_0x40[0x18];
};
static_assert(offsetof(PartEntry, file) == 0x38 && sizeof(PartEntry) == 0x58);
struct ModelSource {
    void *unknown_0x00;
    PartEntry *entries;
};
static_assert(offsetof(ModelSource, entries) == 0x8);

// The model of one part, built by 0x020a16c0. The two objects the setup calls take are set there.
struct alignas(8) PartModel {
    const uint8_t *vtable;
    uint8_t unknown_0x08[0x8];
    void *unknown_0x10;
    uint8_t unknown_0x18[0x8];
    void *unknown_0x20;
    uint8_t unknown_0x28[0xf8];
};
static_assert(offsetof(PartModel, unknown_0x10) == 0x10 && offsetof(PartModel, unknown_0x20) == 0x20);
static_assert(sizeof(PartModel) == 0x120 && alignof(PartModel) == 8);

// The animation of one part, built by 0x01daa5b0, which adds it to the debug menu as "Animation".
struct alignas(16) PartAnimation {
    uint8_t unknown_0x00[0xc0];
    void *unknown_0xc0;
    uint8_t unknown_0xc8[0x28];
};
static_assert(offsetof(PartAnimation, unknown_0xc0) == 0xc0);
static_assert(sizeof(PartAnimation) == 0xf0 && alignof(PartAnimation) == 16);

// A node of the debug menu, only passed on.
struct DebugMenuNode;

// The viewer builds nine parts from each of its two sources.
constexpr size_t source_count = 2;
constexpr size_t part_count = 9;

// The step object the table entries are called with.
struct FaceViewerStep {
    uint8_t unknown_0x000[0x60];
    uint8_t step_done;          // set by every step that moves on
    uint8_t unknown_0x061[0x1bf];
    void *pending_files;        // the slot the file requests are given; null once they are loaded
    uint8_t unknown_0x228[0x10];
    PartsFile *files[part_count];   // STEP_Init_forLoadResource requests the first five
    PartsFile *file_0x280;
    PartModel *models[source_count][part_count];
    PartAnimation *animations[source_count][part_count];
    ModelSource *sources[source_count];
    void *unknown_0x3b8;        // handed to the animations
    DebugMenuNode *debug_menu;  // where the models and animations add themselves (inferred from the animation)
};
static_assert(offsetof(FaceViewerStep, step_done) == 0x60 && offsetof(FaceViewerStep, pending_files) == 0x220);
static_assert(offsetof(FaceViewerStep, files) == 0x238 && offsetof(FaceViewerStep, file_0x280) == 0x280);
static_assert(offsetof(FaceViewerStep, models) == 0x288 && offsetof(FaceViewerStep, animations) == 0x318);
static_assert(offsetof(FaceViewerStep, sources) == 0x3a8 && offsetof(FaceViewerStep, unknown_0x3b8) == 0x3b8);
static_assert(offsetof(FaceViewerStep, debug_menu) == 0x3c0);

// The class's step count (236 bytes, kept original): raises the number of the next step, at +0x5c,
// by one, and writes the step counter's debug report when the step after the current one is past
// the last.
RT_ORIGINAL(0x01d80510, count_step, void(FaceViewerStep *));

// Requests a parts file from SprjFile by path (303 bytes, kept original) and adds the slot to those
// waiting for it. A file already requested is shared: its count goes up.
RT_ORIGINAL(0x01822a80, request_parts_file,
            PartsFile *(ai::area_block::SprjFile *, const char16_t *path, void **pending));

// The paths of the five files, in the order they are requested.
RT_GLOBAL(0x04d8a52e, parts_path_0, const char16_t);
RT_GLOBAL(0x04d8a562, parts_path_1, const char16_t);
RT_GLOBAL(0x04d8a596, parts_path_2, const char16_t);
RT_GLOBAL(0x04d8a5ca, parts_path_3, const char16_t);
RT_GLOBAL(0x04d8a5fe, parts_path_4, const char16_t);

// The entry of a source's table that each of the nine parts uses.
RT_GLOBAL(0x04b34230, part_entry_numbers, const uint32_t);

// Settings every model is built with, a variable of the game (meaning not established).
struct ModelSettings {
    uint64_t unknown_0x00;
    uint32_t unknown_0x08;
    uint16_t unknown_0x0c;
};
static_assert(offsetof(ModelSettings, unknown_0x08) == 0x8 && offsetof(ModelSettings, unknown_0x0c) == 0xc);
RT_GLOBAL(0x05983510, default_model_settings, const ModelSettings);

// Builds a model under a name for the debug menu (kept original). The step then gives it the vtable
// of its own class.
RT_ORIGINAL(0x020a16c0, model_construct,
            void(PartModel *, const ModelSettings *, Models *, DebugMenuNode *, const char16_t *name));
RT_GLOBAL(0x04dcfa00, model_name, const char16_t);
RT_GLOBAL(0x0579d160, part_model_vtable, const uint8_t);

// Builds an animation for a model file's content (kept original), and the heap animations come from.
RT_ORIGINAL(0x01daa5b0, animation_construct,
            void(PartAnimation *, Models *, AnimationFile *, void *unknown_0x3b8, DebugMenuNode *));
RT_GLOBAL(0x05940458, animation_heap_instance, engine::Allocator *);

// Connect the two objects of a model, the second one through the animation's object at +0xc0 (both
// kept original; what the connection does is not established).
RT_ORIGINAL(0x02170940, connect_model, void(void *model_0x10, void *model_0x20));
RT_ORIGINAL(0x02170af0, connect_animated_model, void(void *model_0x10, void *model_0x20, void *animation_0xc0));

}  // namespace menu::face_viewer
