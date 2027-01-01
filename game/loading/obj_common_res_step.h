// SPDX-License-Identifier: GPL-2.0-or-later
// Loading: ObjCommonRes, the resources that the objects of one type share, seen as the step object
// its step table is run with. The setup at 0x0199b420 fills that table with eleven steps: STEP_Init,
// STEP_NoData, STEP_Model_Init, STEP_Model_Wait, STEP_Model_Finish, STEP_Model_Release,
// STEP_Tex_Init, STEP_Tex_Wait, STEP_Tex_Finish, STEP_Tex_Release and STEP_Finish;
// obj_common_res_steps.cpp replaces eight of them. A field whose meaning is not established is named
// after its place.
#pragma once

#include <cstddef>
#include <cstdint>

#include "obj_res_step.h"
#include "runtime/original.h"

namespace loading::obj_common_res {

// The file resources these steps wait for are the ones ObjRes waits for (its state byte at +0x78;
// loaded_or_missing in obj_res_step.h).
using obj_res::FileResource;

// The texture resources a set waits for: a count, then that many pointers (null ones are normal).
// ObjRes's FileList has the same header, but its entries are pairs, not pointers.
struct TextureList {
    uint32_t count;
    uint8_t unknown_0x04[0x4];

    FileResource *const *entries() const { return reinterpret_cast<FileResource *const *>(this + 1); }
};
static_assert(sizeof(TextureList) == 0x8);

// The textures that the model needs, embedded in the step object.
struct TextureSet {
    uint8_t unknown_0x00[0x8];
    FileResource *model;          // null when there is nothing to wait for
    FileResource *unknown_0x10;   // the step object's second resource
    TextureList *list;
    uint8_t all_ready;
};
static_assert(offsetof(TextureSet, model) == 0x8 && offsetof(TextureSet, unknown_0x10) == 0x10);
static_assert(offsetof(TextureSet, list) == 0x18 && offsetof(TextureSet, all_ready) == 0x20);

// The step object is its own step machine. Slot +0x28 stores the step to run next; slot +0x38 marks
// that the step changed, and the machine then runs the next one at once.
struct ObjCommonRes;
struct ObjCommonResVtable {
    void *unknown_slots_0x00[5];
    void (*go_to_step)(ObjCommonRes *, int32_t step);
    void *unknown_slot_0x30;
    void (*mark_step_changed)(ObjCommonRes *);
};
static_assert(offsetof(ObjCommonResVtable, go_to_step) == 0x28);
static_assert(offsetof(ObjCommonResVtable, mark_step_changed) == 0x38);

struct ObjCommonRes {
    const ObjCommonResVtable *vtable;
    uint8_t unknown_0x008[0x100];
    int32_t use_count;            // above 0 while the resources are wanted (name inferred)
    uint8_t unknown_0x10c[0x4];
    FileResource *model;          // requested by STEP_Model_Init
    FileResource *unknown_0x118;  // a second resource; what it holds is not established
    TextureSet textures;
};
static_assert(offsetof(ObjCommonRes, use_count) == 0x108 && offsetof(ObjCommonRes, model) == 0x110);
static_assert(offsetof(ObjCommonRes, unknown_0x118) == 0x118 && offsetof(ObjCommonRes, textures) == 0x120);

// Table entries the steps jump to.
constexpr int32_t step_no_data = 1;
constexpr int32_t step_model_finish = 4;
constexpr int32_t step_tex_init = 6;

// Raises the step to run next by one (236 bytes, kept original: it also holds the step counter's
// debug report).
RT_ORIGINAL(0x0199e9f0, count_step, void(ObjCommonRes *));
// Takes the object's entry out of the debug menu, when it has one (239 bytes, kept original).
RT_ORIGINAL(0x0199a170, remove_debug_menu_entry, void(ObjCommonRes *));
// Releases what the set holds, then requests the textures the two resources name (1557 bytes, kept
// original).
RT_ORIGINAL(0x019aea60, texture_set_start, void(TextureSet *, FileResource *model, FileResource *second));
// Releases the set's textures and its list, and clears its resources (282 bytes, kept original).
RT_ORIGINAL(0x019ae940, texture_set_release, void(TextureSet *));

}  // namespace loading::obj_common_res
