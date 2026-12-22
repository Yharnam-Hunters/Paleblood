// SPDX-License-Identifier: GPL-2.0-or-later
// The step machine families (symbols/families.csv): counts_step_of_8_step_machine and
// counts_step_of_10_step_machine count a step of a machine of eight or ten steps;
// sets_counter_of_step_of_6_step_machine stores a value in the counter of a machine of six steps
// (its fields 8 bytes earlier). When the step after the current one is past the last step, each
// sends the "next step missing" debug message (next_step_missing_report.h). The dungeon gate's step
// machine (frame_timing/fixed_step_helpers.cpp) is the same code for 27 steps. Which machines
// these copies serve is not traced here.
#include <cstddef>
#include <cstdint>

#include "container.h"
#include "next_step_missing_report.h"

namespace {

// The step after the current one must be below the step count (the comparison is unsigned).
constexpr uint32_t eight_steps = 8;
constexpr uint32_t ten_steps = 10;
constexpr uint32_t six_steps = 6;

struct StepMachine {
    uint8_t unknown_0x00[0x58];
    uint32_t step;           // the index of the current step
    uint32_t steps_counted;  // what reads it is not known
};
static_assert(offsetof(StepMachine, step) == 0x58 && offsetof(StepMachine, steps_counted) == 0x5c);

struct StepMachine6 {
    uint8_t unknown_0x00[0x50];
    uint32_t step;      // the index of the current step
    uint32_t counter;   // what reads it is not known
};
static_assert(offsetof(StepMachine6, step) == 0x50 && offsetof(StepMachine6, counter) == 0x54);

void report_when_last(uint32_t step, uint32_t step_count)
{
    if (step + 1 < step_count)
        return;
    engine::next_step_missing::report();
}

void count_step(StepMachine *machine, uint32_t step_count)
{
    ++machine->steps_counted;
    report_when_last(machine->step, step_count);
}

}  // namespace

extern "C" void bb_engine_counts_step_of_8_step_machine(StepMachine *machine)
{
    count_step(machine, eight_steps);
}

extern "C" void bb_engine_counts_step_of_10_step_machine(StepMachine *machine)
{
    count_step(machine, ten_steps);
}

extern "C" void bb_engine_sets_counter_of_step_of_6_step_machine(StepMachine6 *machine, uint32_t value)
{
    machine->counter = value;
    report_when_last(machine->step, six_steps);
}
