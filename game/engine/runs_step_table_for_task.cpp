// SPDX-License-Identifier: GPL-2.0-or-later
// The family runs_step_table_for_task (symbols/families.csv): a step machine's runner with a task
// (step_table.h), one copy per machine class. It takes steps until one leaves the advanced flag
// clear, clearing the flag after each that set it, at most 128 steps; when the table has no step
// for the state or a step leaves a negative state, the task's status becomes 3 and it stops. Like
// the game, it reads the table at the state without checking the state first.
#include "step_table.h"

using namespace engine::steps;

extern "C" void bb_engine_runs_step_table_for_task(StepMachine *machine, float frame_time, StepTask *task)
{
    for (int count = 0; count < max_steps_per_run; ++count) {
        if (!run_step(machine, frame_time, task)) {
            task->status = status_no_step;
            return;
        }
        if (!machine->advanced)
            return;
        machine->advanced = 0;
    }
}
