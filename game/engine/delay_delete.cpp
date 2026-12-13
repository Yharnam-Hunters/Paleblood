// SPDX-License-Identifier: GPL-2.0-or-later
// Engine: the delay delete manager's update and two entries of the DelayDeleteStep step table
// (delay_delete.h). STEP_Update runs the update every frame; STEP_Finish destroys the manager.
// STEP_Init (0x024270f0) stays original: it ends with the step counter's debug report, whose
// declarations live in frame_timing/fixed_step_helpers.cpp.
#include "delay_delete.h"

#include "allocator.h"
#include "buffer_release.h"
#include "engine.h"

using engine::delay_delete::DelayDeleteManager;
using engine::delay_delete::DelayDeleteStep;
using engine::delay_delete::DelayedDeleteList;
using engine::delay_delete::DelayedDeleteNode;
using engine::delay_delete::Deletable;

namespace delay_delete = engine::delay_delete;

// The manager's update: walks the list once. Every entry's count is lowered by one; an entry whose
// count was already 0 or less is due: its object is deleted with its argument, then the list
// pointer and the node's next node are read again (the delete may change them), and unless the
// node is now that list's sentinel it is unlinked, freed through the list's allocator and the size
// lowered by one. The walk ends at the sentinel of the list read last.
extern "C" void bb_engine_delay_delete_update_0135d200(DelayDeleteManager *manager)
{
    DelayedDeleteList *list = manager->pending;
    DelayedDeleteNode *node = list->sentinel->next;
    while (node != list->sentinel) {
        const int32_t frames = node->value.frames;
        // Lowered as the original's 32-bit subtraction (it wraps at the lowest value).
        node->value.frames = static_cast<int32_t>(static_cast<uint32_t>(frames) - 1u);
        if (frames > 0) {
            node = node->next;
            continue;
        }
        Deletable *object = node->value.object;
        object->vtable->destroy(object, node->value.argument);
        list = manager->pending;
        DelayedDeleteNode *const next = node->next;
        if (node != list->sentinel) {
            node->prev->next = next;
            node->next->prev = node->prev;
            list->allocator->free(node);
            --list->size;
            list = manager->pending;
        }
        node = next;
    }
}

// STEP_Update: requires the manager (a missing one is reported by name, then the global is read
// again and used whatever it holds) and runs its update. It does not move the step on.
extern "C" void bb_engine_delay_delete_step_update_02427250(DelayDeleteStep *)
{
    DelayDeleteManager *manager = engine::require(delay_delete::manager_instance, delay_delete::manager_name.address());
    delay_delete::manager_update(manager);
}

// STEP_Finish: when the manager exists, destroys it, frees it through the allocator that owned it
// (asked before the destructor runs) and clears the global. In every case it then leaves the
// step's state at -1.
extern "C" void bb_engine_delay_delete_step_finish_024272a0(DelayDeleteStep *step)
{
    DelayDeleteManager *manager = delay_delete::manager_instance.get();
    if (manager != nullptr) {
        engine::Allocator *heap = engine::heap_owning(manager);
        delay_delete::manager_destroy(manager);
        heap->free(manager);
        delay_delete::manager_instance.get() = nullptr;
    }
    step->state = delay_delete::state_finished;
}
