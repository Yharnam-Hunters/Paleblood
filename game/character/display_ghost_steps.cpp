// SPDX-License-Identifier: GPL-2.0-or-later
// Character: four steps of CSDisplayGhost (display_ghost_step.h), the object that shows one player
// ghost: the wait for the ghost to load, and the start, the fade in and the fade out of the ghost of
// a message. The steps that create and release the ghost need the world character manager's name,
// which only .cpp files declare, so they stay original for now. The ghost is never checked for null,
// and it is read again from the step after a call, as the original does.
#include "display_ghost_step.h"

#include "../engine/scalar.h"
#include "../frame_timing/frame_time.h"

namespace ghost_step = character::display_ghost_step;

using character::AnimEvents;
using frame_timing::FrameTime;
using ghost_step::DisplayGhostStep;
using ghost_step::EventRequest;
using ghost_step::Ghost;
using ghost_step::GhostData;
using ghost_step::GhostModules;

namespace {

// Moves the step on: raises its index, then marks it done.
void advance(DisplayGhostStep *step)
{
    ghost_step::step_next(step);
    step->vtable->mark_done(step);
}

// ghost_switch(ghost, false) as the original has it inline: the data hears about it only when the
// ghost was on. The switch object is read again after that call.
void switch_off(Ghost *ghost)
{
    if (ghost->switch_object->flags & ghost_step::switch_object_on) {
        GhostData *data = ghost->data;
        data->flags_0x114 &= static_cast<uint16_t>(~ghost_step::data_flag_on);
        ghost_step::data_flags_changed(data);
    }
    ghost->switch_object->flags &= static_cast<uint8_t>(~ghost_step::switch_object_on);
}

// True when the character has animation events and they are ready.
bool events_ready(const GhostModules *modules)
{
    const AnimEvents *events = modules->anim_events;
    return events && events->ready;
}

}  // namespace

// STEP_Wait_forLoadResource: counts the timer down and moves on once the ghost is loaded and the
// timer is below 0 (exactly 0 still waits, and so does a NaN).
extern "C" void bb_character_display_ghost_step_wait_load_01e67f60(DisplayGhostStep *step, const FrameTime *time)
{
    const float timer = engine::subtract(step->load_timer, time->seconds);
    step->load_timer = timer;
    if (step->ghost->loaded && timer < 0.0f)
        advance(step);
}

// STEP_Init_forBloodMessageGhost: a requested fade out goes straight to STEP_Wait_forFadeOut.
// Otherwise it turns the ghost off, asks its character for the event of the message type (when the
// animation events are ready), starts the fade at 0 and moves on.
extern "C" void bb_character_display_ghost_step_init_message_ghost_01e67fc0(DisplayGhostStep *step)
{
    if (step->fade_out_requested) {
        step->vtable->go_to(step, ghost_step::step_wait_fade_out);
        return;
    }
    step->ghost->flags_0x1e2 |= ghost_step::ghost_flag_bit_12;
    switch_off(step->ghost);

    EventRequest *request = step->ghost->modules->event_request;
    Ghost *owner = request->owner;
    if (events_ready(owner->modules)) {
        const int32_t event =
            ghost_step::first_message_event + step->message_type * ghost_step::message_event_stride;
        request->pending_event = event;
        owner->event_target->event = event;
    }
    step->fade = 0.0f;
    advance(step);
}

// STEP_Update_forBloodMessageGhost: fades the ghost in, up to 1, until a fade out is requested. A
// NaN sum gives 1.
extern "C" void bb_character_display_ghost_step_update_message_ghost_01e680c0(DisplayGhostStep *step,
                                                                              const FrameTime *time)
{
    if (step->fade_out_requested) {
        step->vtable->go_to(step, ghost_step::step_wait_fade_out);
        return;
    }
    const float fade = engine::min_of(engine::add(time->seconds, step->fade), 1.0f);
    step->fade = fade;
    step->ghost->fade = fade;
}

// STEP_Wait_forFadeOut: fades the ghost out. Once the fade is not above 0 (0 and NaN included) and
// the character is not busy, it turns the ghost back on and raises the index, but does not mark the
// step done. The fade is stored before it is clamped, and it and the ghost are read again after
// those calls.
extern "C" void bb_character_display_ghost_step_wait_fade_out_01e68110(DisplayGhostStep *step, const FrameTime *time)
{
    float fade = engine::subtract(step->fade, time->seconds);
    step->fade = fade;
    Ghost *ghost = step->ghost;
    const GhostModules *modules = ghost->modules->event_request->owner->modules;
    const bool busy = events_ready(modules) && (modules->flags_module->flags & ghost_step::flags_module_busy);
    if (!busy && !(fade > 0.0f)) {
        ghost_step::ghost_switch(ghost, true);
        step->ghost->flags_0x1e2 &= static_cast<uint8_t>(~ghost_step::ghost_flag_bit_12);
        ghost_step::step_next(step);
        fade = step->fade;
        ghost = step->ghost;
    }
    fade = engine::max_of(fade, 0.0f);
    step->fade = fade;
    ghost->fade = fade;
}
