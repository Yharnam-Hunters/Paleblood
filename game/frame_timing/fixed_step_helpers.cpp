// SPDX-License-Identifier: GPL-2.0-or-later
// Frame timing: two helpers of the Chalice Dungeon gate (SprjDungeonGateIns) that
// fixed_step_states.cpp calls through their original addresses.
//   gate_state_query (0x01ea5570): whether the gate's state allows a ritual reset. It is the same
//     test the two ritual resets of fixed_step_states.cpp (0x01ea5670, 0x01ea5850) open with; the
//     method that waits for a dungeon mode asks it and ignores the answer.
//   step_machine_count_step (0x01ec3000): the gate's step machine counts a step; when the next
//     step would be past the gate's last one, it sends the "next step missing" debug message
//     (engine/next_step_missing_report.h).
#include <cstdint>

#include "../engine/next_step_missing_report.h"
#include "dungeon_gate.h"
#include "runtime/original.h"

using namespace frame_timing::dungeon_gate;

namespace {

// The gate's steps: the step after the current one must be below this (the comparison is unsigned).
constexpr uint32_t gate_step_count = 27;

}  // namespace

// Whether the gate's state allows a ritual reset (ritual_reset_allowed in dungeon_gate.h). The
// original sets only al.
extern "C" bool bb_frame_timing_gate_state_query_01ea5570(const StateOwner *owner)
{
    return ritual_reset_allowed(owner);
}

// Counts a step; when the step after the current one is past the gate's last step, reports it with
// a debug message. The gate's steps call it before their method at vtable +0x38.
extern "C" void bb_frame_timing_step_machine_count_step_01ec3000(DungeonGate *gate)
{
    ++gate->steps_counted;
    if (gate->step + 1 < gate_step_count) return;
    engine::next_step_missing::report();
}
