// SPDX-License-Identifier: GPL-2.0-or-later
// Engine: step machines. An object whose state at +0xc indexes a table of steps at +0x20 (pointers
// to its member functions, game/leaf/member_function.h); a step does part of the object's work and
// may move the state on, setting the flag at +0x18 when it does. The menu step objects
// (menu/title_menu_step.h) have the same state and flag, and most runner copies sit beside menu
// code, but that they are run this way is not established. Two runners take steps until one leaves the flag
// clear, at most 128 at a time: runs_step_table_for_task.cpp passes a task each step gets and
// marks it when no step can run, runs_step_table.cpp passes none and says whether the steps ran.
// What the task is beyond its status, and what status 3 means, is not established.
#pragma once

#include <cstddef>
#include <cstdint>

#include "../leaf/member_function.h"

namespace engine::steps {

struct StepTask {
    uint8_t unknown_0x00[0xc];
    int32_t status;
};
static_assert(offsetof(StepTask, status) == 0xc);

struct StepMachine {
    const void *vtable;
    uint8_t unknown_0x08[0x4];
    int32_t state;
    uint8_t unknown_0x10[0x8];
    uint8_t advanced;  // nonzero: the last step moved the state on
    uint8_t unknown_0x19[0x7];
    const MemberFunctionPointer *steps;
};
static_assert(offsetof(StepMachine, state) == 0xc && offsetof(StepMachine, advanced) == 0x18);
static_assert(offsetof(StepMachine, steps) == 0x20);

// A step: the machine (adjusted as its pointer to member says), the frame time and the task.
using Step = void (*)(void *machine, float frame_time, StepTask *task);

constexpr int max_steps_per_run = 128;
constexpr int32_t status_no_step = 3;

// Runs the step for the current state; false when the table has no step there or the step left a
// negative state. The state is not checked before the table is read.
inline bool run_step(StepMachine *machine, float frame_time, StepTask *task)
{
    const MemberFunctionPointer &step = machine->steps[machine->state];
    if (step.function == 0)
        return false;
    const Bound<Step> bound = bind<Step>(machine, step);
    bound.function(bound.target, frame_time, task);
    return machine->state >= 0;
}

}  // namespace engine::steps
