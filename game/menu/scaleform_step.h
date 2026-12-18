// SPDX-License-Identifier: GPL-2.0-or-later
// Menu: the step object of SprjScaleformStep, the step that brings up the game's Scaleform
// singleton. The boot setup at 0x023551b0 fills its nine-entry step table (STEP_Init, STEP_Begin,
// STEP_Init_forResidentTextureLoad, STEP_Wait_forResidentTextureLoad, STEP_FontLoading,
// STEP_Init_forResidentResourceLoad, STEP_Wait_forResidentResourceLoad, STEP_UpdateB, STEP_Finish);
// scaleform_steps.cpp replaces six of them. STEP_Begin and STEP_Wait_forResidentResourceLoad are
// the two "movie screen" steps of scaleform_glue.cpp, whose MovieScreen is this same object.
// What the fields are beyond that is not established: they are named after their place.
#pragma once

#include <cstddef>
#include <cstdint>

#include "runtime/original.h"

#include "../engine/allocator.h"
#include "scaleform_glue.h"

namespace menu::scaleform_step {

using menu::scaleform::ScaleformPlayer;
using menu::scaleform::SprjScaleform;

// The step object the table entries are called with.
struct ScaleformStep {
    const void *vtable;
    uint8_t unknown_0x08[0x50];
    int32_t unknown_0x58;   // the step count checks it plus one against 12
    int32_t counted;        // the step count raises it; STEP_Finish sets it to -1
    uint8_t done;           // set by most steps after they move on
    uint8_t unknown_0x61[0x6f];
    int32_t tries;          // MovieScreen::movie_steps: STEP_Init_forResidentResourceLoad clears it
};
static_assert(offsetof(ScaleformStep, counted) == 0x5c && offsetof(ScaleformStep, done) == 0x60);
static_assert(offsetof(ScaleformStep, tries) == 0xd0);
constexpr int32_t counted_finished = -1;

// Moving on: the step's count (scaleform_glue.h declares it as screen_close_movie, 236 bytes,
// kept original: it raises +0x5c and, once +0x58 plus one reaches 12, writes the step counter's
// debug report, whose declarations live in frame_timing/fixed_step_helpers.cpp).
inline void step_count(ScaleformStep *step)
{
    menu::scaleform::screen_close_movie(reinterpret_cast<menu::scaleform::MovieScreen *>(step));
}

// SprjScaleform as STEP_Finish sees it: an object whose vtable slot +0x8 destroys it (without
// freeing it).
struct ScaleformObject;
struct ScaleformObjectVtable {
    void *unknown_slot_0x00;
    void (*destroy)(ScaleformObject *);
};
static_assert(offsetof(ScaleformObjectVtable, destroy) == 0x8);
struct ScaleformObject {
    const ScaleformObjectVtable *vtable;
};

// The memory STEP_Init builds the singleton in: 0x28 bytes, alignment 8, from the allocator in the
// global at 0x05940440 (read without a null check).
RT_GLOBAL(0x05940440, scaleform_allocator_instance, engine::Allocator *);
constexpr uint64_t scaleform_size = 0x28;
constexpr uint64_t scaleform_alignment = 8;
// SprjScaleform's constructor (kept original, 224 bytes).
RT_ORIGINAL(0x0233ed60, scaleform_construct, void(SprjScaleform *));

// A resident texture handle of the player: ready once its state byte at +0x78 is 4.
struct TextureHandle {
    uint8_t unknown_0x00[0x78];
    uint8_t state;
};
static_assert(offsetof(TextureHandle, state) == 0x78);
constexpr uint8_t texture_ready = 4;

// The player's five resident texture handles (the player is opaque in scaleform_glue.h).
struct PlayerTextures {
    uint8_t unknown_0x000[0xbb0];
    TextureHandle *texture_bb0;
    TextureHandle *texture_bb8;
    TextureHandle *texture_bc0;
    TextureHandle *texture_bc8;
    TextureHandle *texture_bd0;
    TextureHandle *texture_bd8;
};
static_assert(offsetof(PlayerTextures, texture_bb0) == 0xbb0 && offsetof(PlayerTextures, texture_bd8) == 0xbd8);

inline const PlayerTextures *textures_of(const ScaleformPlayer *player)
{
    return reinterpret_cast<const PlayerTextures *>(player);
}

// The resident texture groups the player loads, by number; what each group holds is not established.
enum TextureGroup : int32_t {
    texture_group_0,
    texture_group_1,
    texture_group_2,
    texture_group_3,
    texture_group_4,
    texture_group_5,
};

// The player's load of one resident texture group (kept original, 531 bytes).
RT_ORIGINAL(0x0235c7d0, player_load_texture_group, void(ScaleformPlayer *, int32_t group));

// The menu state (menu::scaleform::menu_state_instance) seen only as far as the byte the texture
// wait sets once every resident texture is ready; its meaning beyond that is not established.
struct MenuStateTextures {
    uint8_t unknown_0x00[0x31];
    uint8_t textures_ready;
};
static_assert(offsetof(MenuStateTextures, textures_ready) == 0x31);

inline MenuStateTextures *menu_state_textures()
{
    return reinterpret_cast<MenuStateTextures *>(menu::scaleform::menu_state_instance.get());
}

}  // namespace menu::scaleform_step
