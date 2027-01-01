// SPDX-License-Identifier: GPL-2.0-or-later
// Menu: six steps of SprjScaleformStep (scaleform_step.h), the step that brings up the game's
// Scaleform singleton at boot: it builds the singleton, has its player load the resident texture
// groups, waits for the textures, loads the fonts, clears the try count the next wait uses, and
// at the end destroys the singleton. The SprjScaleform singleton is required as the game does: a
// missing one is reported by name and read again (engine::require). STEP_UpdateB (0x02354e70) ends
// with the step counter's debug report, whose declarations live in
// frame_timing/fixed_step_helpers.cpp, so it stays original, as does the step count.
#include "scaleform_step.h"

#include "../engine/buffer_release.h"
#include "../engine/engine.h"

using menu::scaleform::ScaleformPlayer;
using menu::scaleform::SprjScaleform;
using menu::scaleform_step::ScaleformObject;
using menu::scaleform_step::ScaleformStep;
using menu::scaleform_step::TextureHandle;

namespace scaleform_step = menu::scaleform_step;

namespace {

SprjScaleform *require_scaleform()
{
    return engine::require(menu::scaleform::sprj_scaleform_instance, menu::scaleform::sprj_scaleform_name.address());
}

// Moves on and sets the done byte, as most of the steps end.
void move_on_done(ScaleformStep *step)
{
    scaleform_step::step_count(step);
    step->done = 1;
}

// Requires the singleton and has its player, when there is one, load the texture group.
void load_group(scaleform_step::TextureGroup group)
{
    if (ScaleformPlayer *player = require_scaleform()->player)
        scaleform_step::player_load_texture_group(player, group);
}

// A handle stops the wait when it exists and is not ready yet.
bool holds_wait(const TextureHandle *handle)
{
    return handle != nullptr && handle->state != scaleform_step::texture_ready;
}

// Whether the player's textures are all ready, checked in the original's order: each group
// requires the singleton first; the second group reads the player again for its second handle.
// With no player a group counts as ready.
bool textures_ready()
{
    const ScaleformPlayer *player = require_scaleform()->player;
    if (player != nullptr && holds_wait(scaleform_step::textures_of(player)->texture_bd8))
        return false;
    const SprjScaleform *scaleform = require_scaleform();
    if (scaleform->player != nullptr) {
        if (holds_wait(scaleform_step::textures_of(scaleform->player)->texture_bb0))
            return false;
        if (holds_wait(scaleform_step::textures_of(scaleform->player)->texture_bb8))
            return false;
    }
    player = require_scaleform()->player;
    if (player != nullptr && holds_wait(scaleform_step::textures_of(player)->texture_bc0))
        return false;
    player = require_scaleform()->player;
    if (player != nullptr && holds_wait(scaleform_step::textures_of(player)->texture_bc8))
        return false;
    player = require_scaleform()->player;
    return player == nullptr || !holds_wait(scaleform_step::textures_of(player)->texture_bd0);
}

}  // namespace

// The text input steps' font reload (text_input_steps.cpp), called as C++, not at its game address:
// it requires the singleton and has its player, when there is one, load the menu's fonts
// (0x0235ca90), which is all STEP_FontLoading does before it moves on. Its step argument is not used.
extern "C" void bb_menu_text_input_step_reload_fonts_02034e00(void *step);

// STEP_Init: when the singleton does not exist yet, takes its memory from the Scaleform
// allocator and constructs it there; a failed allocation stores null. Then it moves on.
extern "C" void bb_menu_scaleform_step_init_02354860(ScaleformStep *step)
{
    if (menu::scaleform::sprj_scaleform_instance.get() == nullptr) {
        engine::Allocator *allocator = scaleform_step::scaleform_allocator_instance.get();
        auto *scaleform = static_cast<SprjScaleform *>(
            allocator->allocate(scaleform_step::scaleform_size, scaleform_step::scaleform_alignment));
        if (scaleform != nullptr)
            scaleform_step::scaleform_construct(scaleform);
        menu::scaleform::sprj_scaleform_instance.get() = scaleform;
    }
    move_on_done(step);
}

// STEP_Init_forResidentTextureLoad: groups 5, 0, 1, 2, 3 and 4, each through a required singleton
// and only with a player; group 1 follows group 0 on the same singleton, reading its player again
// without checking it.
extern "C" void bb_menu_scaleform_step_init_resident_textures_02354980(ScaleformStep *step)
{
    load_group(scaleform_step::texture_group_5);
    SprjScaleform *scaleform = require_scaleform();
    if (ScaleformPlayer *player = scaleform->player) {
        scaleform_step::player_load_texture_group(player, scaleform_step::texture_group_0);
        scaleform_step::player_load_texture_group(scaleform->player, scaleform_step::texture_group_1);
    }
    load_group(scaleform_step::texture_group_2);
    load_group(scaleform_step::texture_group_3);
    load_group(scaleform_step::texture_group_4);
    move_on_done(step);
}

// STEP_Wait_forResidentTextureLoad: once every texture is ready it sets the menu state's byte
// (the menu state is not checked for null, like the original) and moves on, without the done
// byte. Ready or not, it then hands the caller's request to the singleton's queue.
extern "C" void bb_menu_scaleform_step_wait_resident_textures_02354b00(ScaleformStep *step, uint64_t request)
{
    if (textures_ready()) {
        scaleform_step::menu_state_textures()->textures_ready = 1;
        scaleform_step::step_count(step);
    }
    menu::scaleform::scaleform_queue(require_scaleform(), request);
}

// STEP_FontLoading: the player, when there is one, loads its fonts (the font reload above); then
// the step moves on (without the done byte).
extern "C" void bb_menu_scaleform_step_load_fonts_02354d00(ScaleformStep *step)
{
    bb_menu_text_input_step_reload_fonts_02034e00(step);
    scaleform_step::step_count(step);
}

// STEP_Init_forResidentResourceLoad: clears the try count the next step uses, then moves on.
extern "C" void bb_menu_scaleform_step_init_resident_resources_02354d60(ScaleformStep *step)
{
    step->tries = 0;
    move_on_done(step);
}

// STEP_Finish: an existing singleton is destroyed through its vtable and freed through the heap
// that owns its memory (looked up before the destruction), and the global cleared. The step's
// count word is set to -1 either way.
extern "C" void bb_menu_scaleform_step_finish_02354ff0(ScaleformStep *step)
{
    if (SprjScaleform *scaleform = menu::scaleform::sprj_scaleform_instance.get()) {
        engine::Allocator *heap = engine::heap_owning(scaleform);
        auto *object = reinterpret_cast<ScaleformObject *>(scaleform);
        object->vtable->destroy(object);
        heap->free(scaleform);
        menu::scaleform::sprj_scaleform_instance.get() = nullptr;
    }
    step->counted = scaleform_step::counted_finished;
}
