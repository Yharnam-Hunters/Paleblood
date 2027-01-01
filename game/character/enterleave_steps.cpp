// SPDX-License-Identifier: GPL-2.0-or-later
// Character: the ten short steps of CSEnterleaveDirectionStep (enterleave_step.h), the direction
// played when a character enters or leaves a place: STEP_Init picks the group of steps to play, the
// others start and wait for its parts, and STEP_Finish ends it. The other seven steps of the table
// search the world's characters or start the objects waited for here, and stay original.
#include "enterleave_step.h"

#include "../engine/scalar.h"

namespace enterleave = character::enterleave;

using enterleave::AwaitedObject;
using enterleave::EnterleaveStep;
using frame_timing::FrameTime;

namespace {

// Moves to the following step, which runs in the same update.
void move_on(EnterleaveStep *step)
{
    enterleave::count_step(step);
    step->run_next_now = 1;
}

// Skips to STEP_Finish, which runs in the same update.
void skip_to_finish(EnterleaveStep *step)
{
    enterleave::go_to_step(step, enterleave::step_finish);
    step->run_next_now = 1;
}

// The check the first steps make: +0xff set or +0xfd clear stops the direction.
bool is_stopped(const EnterleaveStep *step)
{
    return step->flag_0xff != 0 || step->flag_0xfd == 0;
}

void count_timer_down(EnterleaveStep *step, const FrameTime *frame_time)
{
    step->timer.seconds = engine::subtract(step->timer.seconds, frame_time->seconds);
}

// False for a timer that is not a number: such a wait does not end by time.
bool is_timer_over(const EnterleaveStep *step)
{
    return 0.0f >= step->timer.seconds;
}

bool is_playing(const AwaitedObject *object)
{
    return object != nullptr && object->state != enterleave::awaited_state_ended;
}

// STEP_C2H_Init_forSelf and STEP_C2H_Init_forOthers are the same code.
void begin_c2h(EnterleaveStep *step)
{
    if (is_stopped(step))
        skip_to_finish(step);
    else
        move_on(step);
}

}  // namespace

// STEP_Init: the kind picks the first step; an unknown kind goes to STEP_Finish. That step runs in
// the next update: this one does not ask for it now.
extern "C" void bb_character_enterleave_step_init_01d6b050(EnterleaveStep *step, const FrameTime *)
{
    switch (step->kind) {
    case enterleave::kind_c2h_self:
        enterleave::go_to_step(step, enterleave::step_c2h_init_self);
        break;
    case enterleave::kind_c2h_others:
        enterleave::go_to_step(step, enterleave::step_c2h_init_others);
        break;
    case enterleave::kind_h2c_2:
    case enterleave::kind_h2c_3:
        enterleave::go_to_step(step, enterleave::step_h2c_init);
        break;
    default:
        enterleave::go_to_step(step, enterleave::step_finish);
        break;
    }
}

// STEP_C2H_Init_forSelf: moves on unless the direction is stopped.
extern "C" void bb_character_enterleave_step_init_self_01d6b0b0(EnterleaveStep *step, const FrameTime *)
{
    begin_c2h(step);
}

// STEP_C2H_Wait_forSelfPrologue: keeps the object at +0x128 on the character until the timer runs out.
extern "C" void bb_character_enterleave_step_wait_self_prologue_01d6b500(EnterleaveStep *step,
                                                                         const FrameTime *frame_time)
{
    if (is_stopped(step)) {
        skip_to_finish(step);
        return;
    }
    enterleave::follow_character(step, &step->following, enterleave::self_prologue_follow_number.address());
    count_timer_down(step, frame_time);
    if (is_timer_over(step))
        move_on(step);
}

// STEP_C2H_Wait_forSelfLoading: despite its name it does not wait.
extern "C" void bb_character_enterleave_step_wait_self_loading_01d6b730(EnterleaveStep *step, const FrameTime *)
{
    if (step->flag_0xff != 0)
        skip_to_finish(step);
    else
        move_on(step);
}

// STEP_C2H_Init_forSelfEpilogue: starts the epilogue's timer.
extern "C" void bb_character_enterleave_step_init_self_epilogue_01d6b770(EnterleaveStep *step, const FrameTime *)
{
    if (step->flag_0xff != 0) {
        skip_to_finish(step);
        return;
    }
    step->timer.seconds = enterleave::self_epilogue_seconds.get();
    move_on(step);
}

// STEP_C2H_Wait_forSelfEpilogue: waits for both objects. It counts the timer down like the other
// waits, but never looks at it.
extern "C" void bb_character_enterleave_step_wait_self_epilogue_01d6b7c0(EnterleaveStep *step,
                                                                         const FrameTime *frame_time)
{
    if (step->flag_0xff == 0) {
        count_timer_down(step, frame_time);
        if (is_playing(step->awaited_0x118) || is_playing(step->awaited_0x120))
            return;
    }
    skip_to_finish(step);
}

// STEP_C2H_Init_forOthers: moves on unless the direction is stopped.
extern "C" void bb_character_enterleave_step_init_others_01d6b830(EnterleaveStep *step, const FrameTime *)
{
    begin_c2h(step);
}

// STEP_C2H_Init_forOthersEpilogue: raises the two flags STEP_Finish raises too, and starts the
// epilogue's timer.
extern "C" void bb_character_enterleave_step_init_others_epilogue_01d6be40(EnterleaveStep *step, const FrameTime *)
{
    if (step->flag_0xff != 0) {
        skip_to_finish(step);
        return;
    }
    step->flag_0x134 = 1;
    step->flag_0x135 = 1;
    step->timer.seconds = enterleave::others_epilogue_seconds.get();
    move_on(step);
}

// STEP_C2H_Wait_forOthersEpilogue: waits for the object at +0x120, at most until the timer runs out.
extern "C" void bb_character_enterleave_step_wait_others_epilogue_01d6be90(EnterleaveStep *step,
                                                                           const FrameTime *frame_time)
{
    if (step->flag_0xff == 0) {
        count_timer_down(step, frame_time);
        if (!is_timer_over(step) && is_playing(step->awaited_0x120))
            return;
    }
    skip_to_finish(step);
}

// STEP_Finish: raises the two flags and ends the direction, or stays on this step while +0xfd is
// set and +0x100 is not.
extern "C" void bb_character_enterleave_step_finish_01d6c530(EnterleaveStep *step, const FrameTime *)
{
    step->flag_0x134 = 1;
    step->flag_0x135 = 1;
    if (step->flag_0xfd == 0 || step->flag_0x100 != 0)
        step->next_step = enterleave::step_ended;
}
