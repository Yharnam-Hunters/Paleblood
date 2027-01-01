// SPDX-License-Identifier: GPL-2.0-or-later
// Loading: four entries of SprjSystemStep's step table (system_step.h). Two wait for a boot phase to
// end, one waits for the game flow as the title flow's own wait does (menu/title_flow_steps.cpp), and
// STEP_Finish releases what the step holds.
#include "system_step.h"

#include <iterator>

#include "../engine/allocator.h"
#include "../engine/buffer_release.h"
#include "../engine/engine.h"

using loading::system_step::EmbeddedObject;
using loading::system_step::FaceGenMan;
using loading::system_step::FlowObject;
using loading::system_step::OwnedRecord;
using loading::system_step::SprjGraphics;
using loading::system_step::SystemStep;

namespace flow = menu::title_flow;
namespace system_step = loading::system_step;

namespace {

// The order STEP_Finish releases the owners in, before and after its call on the embedded object:
// from the last one down, except that 12 goes before 13, as in the original.
constexpr int owners_released_first[] = {17, 16, 15, 14, 12, 13, 11, 10, 9, 8, 7};
constexpr int owners_released_last[] = {6, 5, 4, 3, 2, 1, 0};
static_assert(std::size(owners_released_first) + std::size(owners_released_last) == system_step::owner_count);

// Ends a boot phase wait. The done byte is stored after the count.
void finish_wait(SystemStep *step)
{
    system_step::advance(step);
    step->done = 1;
}

}  // namespace

// STEP_Wait_forBootPhase2: waits until the graphics manager exists and is ready. A missing one is
// not reported here.
extern "C" void bb_loading_system_step_wait_boot_phase2_0241b710(SystemStep *step)
{
    const SprjGraphics *graphics = system_step::sprj_graphics_instance.get();
    if (graphics != nullptr && graphics->ready != 0)
        finish_wait(step);
}

// STEP_Wait_forBootPhase4: waits until FaceGenMan is ready and the boot file is loaded or missing.
// CSEntryfilelistRepository is only checked for, between the two: nothing here uses it.
extern "C" void bb_loading_system_step_wait_boot_phase4_0241c0f0(SystemStep *step)
{
    FaceGenMan *face_gen_man =
        engine::require(system_step::face_gen_man_instance, system_step::face_gen_man_name.address());
    if (!system_step::face_gen_man_ready(face_gen_man))
        return;
    if (system_step::entry_file_list_repository_instance.get() == nullptr)
        engine::report_missing(system_step::entry_file_list_repository_name.address());
    if (!system_step::boot_file_loaded_or_missing())
        return;
    finish_wait(step);
}

// STEP_Wait_forGameFlow: moves on when the owner holds no object or the object is done. Otherwise,
// when the step has the attach-finish request pending and it was not sent yet, it sends it to the
// object the owner holds at that moment (read again: the step's slot may have changed it) and marks
// it sent, also when there is no object any more. It does not move on in that case; the step runs
// again next frame. It never sets the done byte.
extern "C" void bb_loading_system_step_wait_game_flow_0241c310(SystemStep *step)
{
    FlowObject *object = step->game_flow.object;
    if (object == nullptr || object->vtable->is_done(object)) {
        system_step::advance(step);
        return;
    }
    // The original also checks the step pointer itself for null before this call, after it has
    // already read the object through that pointer: the check can never fail, so it is not repeated.
    const char16_t *name = flow::attach_finish_request_name.address();
    if (!step->vtable->has_request(step, name))
        return;
    if (step->game_flow.request_sent != 0)
        return;
    FlowObject *target = step->game_flow.object;
    if (target != nullptr) {
        // The slot is read before the argument is built, as in the original.
        auto send_request = target->vtable->send_request;
        flow::RequestArgument argument;
        flow::request_argument_construct(&argument);
        argument.vtable = flow::request_argument_vtable.address();
        send_request(target, name, &argument, 0);
        flow::request_argument_destroy(&argument);
    }
    step->game_flow.request_sent = 1;
}

// STEP_Finish: releases the owners, with a call on the embedded object in between, tears down and
// frees the record at 0x059404f0, and leaves the step's state at -1. It does not move on, and it
// leaves the game flow's owner alone.
extern "C" void bb_loading_system_step_finish_0241cba0(SystemStep *step)
{
    for (int index : owners_released_first)
        flow::owner_release(&step->owners[index]);
    EmbeddedObject *embedded = &step->unknown_0x298;
    embedded->vtable->slot_0x30(embedded);
    for (int index : owners_released_last)
        flow::owner_release(&step->owners[index]);

    // The teardown gets the record without a null check; only the free that follows has one, on the
    // global read again.
    OwnedRecord *&instance = system_step::record_instance_0x059404f0.get();
    system_step::record_teardown(instance);
    if (OwnedRecord *record = instance; record != nullptr) {
        engine::heap_owning(record)->free(record);
        instance = nullptr;
    }
    step->state = system_step::state_finished;
}
