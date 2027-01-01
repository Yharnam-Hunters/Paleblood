// SPDX-License-Identifier: GPL-2.0-or-later
// Loading: MapRes, the step machine that loads one map part's model and textures, and what its
// steps call. The setup at 0x0198d3d0 fills its nineteen-entry step table: STEP_Init, STEP_NoData,
// then Init, Wait, Finish and Release steps for the model (entries 2 to 5), the low textures (6 to
// 9), the low and high textures together (10 to 13) and the high textures alone (14 to 17), and
// STEP_Finish. map_res_steps.cpp replaces ten of them. Fields and calls whose meaning is not
// established are named after their place.
#pragma once

#include <cstddef>
#include <cstdint>

#include "runtime/original.h"

namespace loading::map_res {

// The loaded model file's content, which the texture requests read.
struct Models;

struct ModelResource {
    uint8_t unknown_0x00[0x68];
    Models *models;
};
static_assert(offsetof(ModelResource, models) == 0x68);

// A requested file.
struct FileHandle {
    uint8_t unknown_0x00[0x78];
    uint8_t state;
    uint8_t unknown_0x79[0xf];
    ModelResource *resource;
};
static_assert(offsetof(FileHandle, state) == 0x78 && offsetof(FileHandle, resource) == 0x88);
constexpr uint8_t file_loaded = 4;

// The map part the machine loads.
struct Part {
    uint8_t unknown_0x00[0x64];
    uint8_t flags_64;
};
static_assert(offsetof(Part, flags_64) == 0x64);
constexpr uint8_t part_loads_low_textures = 0x1;  // clear: level 2 goes straight to the high textures

// The model file's request.
struct ModelHolder {
    Part *part;          // null when nothing is requested
    FileHandle *handle;
    void *unknown_0x10;
    void *unknown_0x18;
};
static_assert(offsetof(ModelHolder, handle) == 0x8 && sizeof(ModelHolder) == 0x20);

// The texture files requested for a model.
struct TextureHolder {
    Models *models;      // null when nothing is requested
    void *unknown_0x08;
    void *files;         // a heap buffer: a count and that many file handles
    uint8_t unknown_0x18;
    bool files_loaded;   // set by the Wait steps once every file is loaded
    uint8_t unknown_0x1a[0x6];
};
static_assert(offsetof(TextureHolder, files) == 0x10 && offsetof(TextureHolder, files_loaded) == 0x19 &&
              sizeof(TextureHolder) == 0x20);

// The holder at +0x120, whose files request_holder_120 requests (layout not needed here).
struct Holder120 {
    uint8_t unknown_0x00[0x20];
};
static_assert(sizeof(Holder120) == 0x20);

// The object at +0xd8, which the texture requests are given (layout unknown).
struct ObjectD8 {
    uint8_t unknown_0x00[0x38];
};
static_assert(sizeof(ObjectD8) == 0x38);

// How far the part is to be loaded, going by what the Finish steps do at each level. Signed.
constexpr int32_t level_none = 0;
constexpr int32_t level_model = 1;
constexpr int32_t level_low_textures = 2;
constexpr int32_t level_high_textures = 3;

// Bits of MapRes::loaded.
constexpr uint8_t model_loaded = 0x1;
constexpr uint8_t low_textures_loaded = 0x2;
constexpr uint8_t high_textures_loaded = 0x4;

// Table entries the steps jump to.
constexpr int32_t step_low_textures_init = 6;
constexpr int32_t step_low_textures_finish = 8;
constexpr int32_t step_both_textures_init = 10;
constexpr int32_t step_high_textures_init = 14;

struct MapRes;
struct MapResVtable {
    void *unknown_slots[5];
    void (*set_step)(MapRes *, int32_t index);  // the table entry that runs next
    void *unknown_slot_30;
    void (*mark_step_done)(MapRes *);  // sets the byte at +0x58; called after every move
};
static_assert(offsetof(MapResVtable, set_step) == 0x28 && offsetof(MapResVtable, mark_step_done) == 0x38);

struct MapRes {
    const MapResVtable *vtable;
    uint8_t unknown_0x008[0xc8];
    Part *part;
    ObjectD8 object_0xd8;
    int32_t wanted_level;  // who writes it is not established
    uint8_t unknown_0x114[0x4];
    uint8_t loaded;        // the low three bits; the others are not established
    uint8_t unknown_0x119[0x7];
    Holder120 holder_0x120;
    TextureHolder low_textures;
    TextureHolder high_textures;
    ModelHolder model;
};
static_assert(offsetof(MapRes, part) == 0xd0 && offsetof(MapRes, object_0xd8) == 0xd8 &&
              offsetof(MapRes, wanted_level) == 0x110 && offsetof(MapRes, loaded) == 0x118 &&
              offsetof(MapRes, holder_0x120) == 0x120 && offsetof(MapRes, low_textures) == 0x140 &&
              offsetof(MapRes, high_textures) == 0x160 && offsetof(MapRes, model) == 0x180);

// Raises the index of the next table entry (kept original: it ends with the step counter's debug
// report).
RT_ORIGINAL(0x01990870, count_step, void(MapRes *));
// Requests the part's model file into the holder, releasing what the holder had.
RT_ORIGINAL(0x0198a5c0, request_model, void(ModelHolder *, Part *, MapRes *));
// Requests the files the holder at +0x120 keeps for the models (which files is not established).
RT_ORIGINAL(0x01988780, request_holder_120, void(Holder120 *, Models *, ObjectD8 *));
// Requests the models' texture files into the holder, releasing what the holder had.
RT_ORIGINAL(0x01990c10, request_textures, void(TextureHolder *, Models *, ObjectD8 *));
// Releases a holder's texture files.
RT_ORIGINAL(0x019910c0, release_textures, void(TextureHolder *));

}  // namespace loading::map_res
