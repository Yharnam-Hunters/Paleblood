// SPDX-License-Identifier: GPL-2.0-or-later
// Menu: the three entries of the title flow's step table (title_flow_step.h). STEP_Init builds the
// object the flow waits on and hands it to the step's owner, STEP_Wait moves on once that object
// is done and otherwise sends it the attach-finish request once, when the step has that request
// pending, and STEP_Finish releases the object.
#include "title_flow_step.h"

#include "../engine/allocator.h"
#include "../loading/file_copy_resource.h"

using menu::title_flow::FlowObject;
using menu::title_flow::RequestArgument;
using menu::title_flow::TitleFlowStep;

namespace flow = menu::title_flow;

namespace {

// The heap the flow object is built in (the resource heap of file_copy_resource.h, as the trophy
// steps use it).
engine::Allocator *flow_object_heap()
{
    return loading::file_copy::resource_heap_instance.get();
}

}  // namespace

// STEP_Init: sets the byte at 0x0593e8a0, builds the flow object in memory from the resource heap
// (nothing is built when the heap gives none), hands the result to the owner, null included, then
// moves on.
extern "C" void bb_menu_title_flow_step_init_01de0230(TitleFlowStep *step)
{
    flow::init_started_0x0593e8a0.get() = 1;
    auto *object = static_cast<FlowObject *>(
        flow_object_heap()->allocate(flow::flow_object_size, flow::flow_object_alignment));
    if (object != nullptr)
        flow::flow_object_construct(object, flow::flow_object_construct_argument);
    flow::owner_set(&step->owner, flow::init_owner_argument, object);
    flow::advance(step);
}

// STEP_Wait: moves on when the owner holds no object or the object is done. Otherwise, when the
// step has the attach-finish request pending and it was not sent yet, it sends it to the object
// the owner holds at that moment (read again: the step's slot may have changed it) and marks it
// sent, also when there is no object any more. It does not move on in that case; the step runs
// again next frame.
extern "C" void bb_menu_title_flow_step_wait_01de02a0(TitleFlowStep *step)
{
    FlowObject *object = step->owner.object;
    if (object == nullptr || object->vtable->is_done(object)) {
        flow::advance(step);
        return;
    }
    // The original also checks the step pointer itself for null before this call, after it has
    // already read the object through that pointer: the check can never fail, so it is not repeated.
    const char16_t *name = flow::attach_finish_request_name.address();
    if (!step->vtable->has_request(step, name))
        return;
    if (step->owner.request_sent != 0)
        return;
    FlowObject *target = step->owner.object;
    if (target != nullptr) {
        // The slot is read before the argument is built, as in the original.
        auto send_request = target->vtable->send_request;
        RequestArgument argument;
        flow::request_argument_construct(&argument);
        argument.vtable = flow::request_argument_vtable.address();
        send_request(target, name, &argument, 0);
        flow::request_argument_destroy(&argument);
    }
    step->owner.request_sent = 1;
}

// STEP_Finish: releases the owner's object, then leaves the step's state at -1. It does not move on.
extern "C" void bb_menu_title_flow_step_finish_01de0390(TitleFlowStep *step)
{
    flow::owner_release(&step->owner);
    step->state = flow::state_finished;
}
