// SPDX-License-Identifier: GPL-2.0-or-later
// Engine: six steps of SprjRemoIns (remo_ins_step.h), one running cutscene: the start, which picks
// between playing the cutscene and the dummy steps of a warp, the start of the sound, the finish,
// and the three dummy steps. STEP_Play_Wait (0x020f4c70), which runs the cutscene every frame,
// stays original. The step table calls each one with the object.
#include "remo_ins_step.h"

#include "engine.h"

namespace remo_ins = engine::remo_ins;

using remo_ins::RemoIns;
using remo_ins::RemoManager;
using remo_ins::SoundHandle;
using remo_ins::SprjSound;

namespace {

uint8_t status_without_step(const RemoIns *remo)
{
    return static_cast<uint8_t>(remo->status & ~remo_ins::status_step_bits);
}

void clear_step_status(RemoIns *remo)
{
    remo->status = status_without_step(remo);
}

void mark_active(RemoIns *remo)
{
    remo->status = static_cast<uint8_t>(status_without_step(remo) | remo_ins::status_active);
}

// Counts the step and marks it done, through the vtable as the count left it.
void move_on(RemoIns *remo)
{
    remo_ins::count_step(remo);
    remo->vtable->set_done(remo);
}

// The handle as the reference-counted object it starts with. SoundHandle cannot hold a RefObject
// member instead: its own fields start at +0xc, inside the padding that ends RefObject (0x10 bytes).
engine::RefObject *counted(SoundHandle *handle)
{
    return reinterpret_cast<engine::RefObject *>(handle);
}

uint64_t sound_key_of(int32_t id)
{
    if (id == remo_ins::no_id)
        return remo_ins::default_sound_key.get();
    const uint32_t number = static_cast<uint32_t>(id) * remo_ins::sounds_per_id + 1;
    return uint64_t{number} << remo_ins::sound_number_shift | remo_ins::sound_kind;
}

// Puts a handle the caller holds a reference to in the cutscene, and drops that reference. The old
// handle goes first, before the new one is stored. A handle that is already there keeps its place.
void keep_sound(RemoIns *remo, SoundHandle *made)
{
    if (SoundHandle *old = remo->sound; old != made) {
        if (old)
            engine::release(counted(old));
        remo->sound = made;
        if (made)
            engine::retain(counted(made));
    }
    if (made)
        engine::release(counted(made));
}

}  // namespace

// STEP_Init: goes to the dummy steps when the source asks for a warp, else to the next step.
extern "C" void bb_engine_remo_ins_step_init_020f4a70(RemoIns *remo)
{
    mark_active(remo);
    if (remo->source->flags_0x20 & remo_ins::source_flag_warp)
        remo->vtable->go_to(remo, remo_ins::step_dummy_for_warp_init);
    else
        remo_ins::count_step(remo);
    remo->vtable->set_done(remo);
}

// STEP_Play_Init: waits for a request. Asked to move on, it sends the player its command, gets the
// handle of the cutscene's sound and moves on, with or without a sound. A missing SprjSound is
// reported and the call is made with whatever the second read gives, null included.
extern "C" void bb_engine_remo_ins_step_play_init_020f4ac0(RemoIns *remo)
{
    mark_active(remo);
    const uint8_t requests = remo->requests;
    if (requests & remo_ins::request_end) {
        remo->next_step = remo_ins::step_ended;
        return;
    }
    if (!(requests & remo_ins::request_move_on))
        return;
    remo_ins::player_command(remo->player);
    SprjSound *sound = engine::require(remo_ins::sprj_sound_instance, remo_ins::sprj_sound_name.address());
    const uint64_t key = sound_key_of(remo->id);
    SoundHandle *made;
    remo_ins::make_sound(&made, sound, &key);
    keep_sound(remo, made);
    if (SoundHandle *kept = remo->sound)   // read again: a release above may have run a destructor
        kept->unknown_0x14 = remo_ins::handle_0x14_play_init;
    move_on(remo);
}

// STEP_Finish: has FD4RemoManager destroy the player and ends. The sound handle is only told, not
// released: that is left to the destructor.
extern "C" void bb_engine_remo_ins_step_finish_020f5030(RemoIns *remo)
{
    clear_step_status(remo);
    if (remo->player) {
        RemoManager *manager =
            engine::require(remo_ins::remo_manager_instance, remo_ins::remo_manager_name.address());
        remo_ins::destroy_player(manager, remo->player);
        remo->player = nullptr;
    }
    if (SoundHandle *sound = remo->sound; sound && sound->unknown_0x0c != remo_ins::handle_0x0c_left_alone)
        sound->unknown_0x0e = remo_ins::handle_0x0e_finish;
    remo->next_step = remo_ins::step_ended;
}

// STEP_DummyForWarp_Init: waits for a request, as STEP_Play_Init does, and plays nothing.
extern "C" void bb_engine_remo_ins_step_dummy_for_warp_init_020f50c0(RemoIns *remo)
{
    mark_active(remo);
    const uint8_t requests = remo->requests;
    if (requests & remo_ins::request_end)
        remo->next_step = remo_ins::step_ended;
    else if (requests & remo_ins::request_move_on)
        move_on(remo);
}

// STEP_DummyForWarp_Update: moves on first, then lets a request to end overrule the counted step.
extern "C" void bb_engine_remo_ins_step_dummy_for_warp_update_020f5110(RemoIns *remo)
{
    move_on(remo);
    if (remo->requests & remo_ins::request_end)
        remo->next_step = remo_ins::step_ended;
}

// STEP_DummyForWarp_Finish: ends.
extern "C" void bb_engine_remo_ins_step_dummy_for_warp_finish_020f5140(RemoIns *remo)
{
    clear_step_status(remo);
    remo->next_step = remo_ins::step_ended;
}
