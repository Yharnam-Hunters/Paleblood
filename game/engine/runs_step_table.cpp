// SPDX-License-Identifier: GPL-2.0-or-later
// The family runs_step_table (symbols/families.csv): a step machine's runner without a task
// (step_table.h), one copy per machine class. It takes steps until one leaves the advanced flag
// clear, clearing the flag after each that set it, at most 128 steps, and returns true; it returns
// false when the state is negative before a step, the table has no step for it, or a step leaves
// a negative state. The steps get a null task.
#include "step_table.h"

using namespace engine::steps;

extern "C" bool bb_engine_runs_step_table(StepMachine *machine, float frame_time)
{
    for (int count = 0; count < max_steps_per_run; ++count) {
        if (machine->state < 0 || !run_step(machine, frame_time, nullptr))
            return false;
        if (!machine->advanced)
            return true;
        machine->advanced = 0;
    }
    return true;
}
