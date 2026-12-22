// SPDX-License-Identifier: GPL-2.0-or-later
// The family counts_step_of_8_step_machine (symbols/families.csv): a step machine of eight steps
// counts a step; when the step after the current one is past its last step, it sends the "next step
// missing" debug message (next_step_missing_report.h). The dungeon gate's step machine
// (frame_timing/fixed_step_helpers.cpp) is the same code for 27 steps, with its fields 8 bytes
// earlier. Which machines these copies serve is not traced here.
#include <cstddef>
#include <cstdint>

#include "container.h"
#include "next_step_missing_report.h"

namespace {

// The step after the current one must be below this (the comparison is unsigned).
constexpr uint32_t step_count = 8;

struct StepMachine {
    uint8_t unknown_0x00[0x58];
    uint32_t step;           // the index of the current step
    uint32_t steps_counted;  // what reads it is not known
};
static_assert(offsetof(StepMachine, step) == 0x58 && offsetof(StepMachine, steps_counted) == 0x5c);

}  // namespace

extern "C" void bb_engine_counts_step_of_8_step_machine(StepMachine *machine)
{
    ++machine->steps_counted;
    if (machine->step + 1 < step_count)
        return;
    engine::next_step_missing::report();
}
