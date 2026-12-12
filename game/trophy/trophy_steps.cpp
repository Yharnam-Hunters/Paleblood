// SPDX-License-Identifier: GPL-2.0-or-later
// Trophies: five entries of the trophy step table. The constructor that registers the
// CSPS4TrophyStep name (0x02420830) fills a ten-entry table; these are entries 0, 1, 2, 3 and 5:
// a step that only moves on, the creation of the trophy context and of the trophy handle, the start
// of the trophy update thread, and a wait on the trophy object's event. Entries 4 and 6 to 8 are
// 12 bytes (too short to hook) and entry 9 only returns; they stay original.
#include "trophy.h"

#include "../engine/allocator.h"
#include "../loading/file_copy_resource.h"

using trophy::TrophyObject;
using trophy::TrophyStep;

namespace {

// Moves the trophy object's step machine on: counts the step, then calls the machine's slot +0x38.
// The machine pointer is read again for the slot, after the count.
void advance(TrophyObject *object)
{
    trophy::step_machine_count(object->machine);
    trophy::StepMachine *machine = object->machine;
    machine->vtable->slot_0x38(machine);
}

// The heap the update thread is built in (the resource heap of file_copy_resource.h).
engine::Allocator *thread_heap()
{
    return loading::file_copy::resource_heap_instance.get();
}

}  // namespace

// Entry 0: only moves on.
extern "C" void bb_trophy_step_begin_024204c0(TrophyStep *step)
{
    advance(step->trophy);
}

// Entry 1: creates the trophy context for the initial user, then moves on. Neither call's result
// is looked at, like the original: a failure leaves the context as the call left it.
extern "C" void bb_trophy_step_create_context_024204f0(TrophyStep *step)
{
    TrophyObject *object = step->trophy;
    trophy::UserId user;
    input::devices::user_service_get_initial_user(&user);
    trophy::np_trophy_create_context(&object->context, user, trophy::default_service_label, trophy::no_options);
    advance(object);
}

// Entry 2: creates the trophy handle, then moves on. The result is not looked at.
extern "C" void bb_trophy_step_create_handle_02420560(TrophyStep *step)
{
    TrophyObject *object = step->trophy;
    trophy::np_trophy_create_handle(&object->handle);
    advance(object);
}

// Entry 3: builds and starts the trophy update thread when there is none yet, then moves on. The
// thread is built in memory from the resource heap; if the heap gives none, the slot is stored as
// null (nothing is reported). The slot is stored after the constructor ran and before the start.
extern "C" void bb_trophy_step_start_update_thread_02420590(TrophyStep *step)
{
    TrophyObject *object = step->trophy;
    if (object->update_thread == nullptr) {
        auto *thread = static_cast<trophy::Thread *>(
            thread_heap()->allocate(trophy::thread_size, trophy::thread_alignment));
        if (thread != nullptr) {
            trophy::thread_construct_with_affinity(thread, object, trophy::update_thread_stack_size,
                                                   trophy::update_thread_core_mask,
                                                   trophy::update_thread_name.address(),
                                                   trophy::update_thread_argument);
            object->update_thread = thread;
            trophy::thread_start(thread);
        } else {
            object->update_thread = nullptr;
        }
    }
    advance(object);
}

// Entry 5: waits on the trophy object's event with no timeout, reads the done byte, then calls the
// event's slot +0x28. Moves on only when the byte it read was nonzero; otherwise the step runs
// again. The byte is read between the two event calls, and the event's vtable is read again for
// the second one.
extern "C" void bb_trophy_step_wait_event_02420630(TrophyStep *step)
{
    TrophyObject *object = step->trophy;
    trophy::Event *event = &object->event;
    event->vtable->wait(event, trophy::wait_forever);
    uint8_t done = object->done;
    event->vtable->slot_0x28(event);
    if (done != 0)
        advance(object);
}
