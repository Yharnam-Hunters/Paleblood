// SPDX-License-Identifier: GPL-2.0-or-later
// Loading: three small helpers that the load event queue calls as originals (resource_queue.h).
// - loading_resource_handle_construct_024bd470 / _destroy_024bd4c0: the base resource handle,
//   which holds a reference to a resource info: constructing takes one (0x02a3a300), destroying
//   drops it (0x024bd930); a null info is skipped. Both store the base class vtable.
// - loading_transfer_task_cancel_024dd8a0: atomically sets the cancel bit (and the flag bit when
//   asked) in the task's state, unless its closed bit is already set; reports true either way.
#include <atomic>
#include <cstdint>

#include "../engine/engine.h"
#include "resource_queue.h"

namespace {

using namespace loading::resource_queue;

RT_GLOBAL(0x057b4b20, resource_handle_vtable, const uint8_t);

}  // namespace

extern "C" void bb_loading_resource_handle_construct_024bd470(ResourceHandle *handle, ResourceInfo *info)
{
    handle->vtable = resource_handle_vtable.address() + engine::vtable_address_point;
    handle->info = info;
    if (info)
        resource_info_add_reference(info);
}

extern "C" void bb_loading_resource_handle_destroy_024bd4c0(ResourceHandle *handle)
{
    handle->vtable = resource_handle_vtable.address() + engine::vtable_address_point;
    if (handle->info)
        resource_info_release(handle->info);
}

extern "C" uint8_t bb_loading_transfer_task_cancel_024dd8a0(TransferTask *task, bool with_flag)
{
    const uint32_t bits = transfer_task_cancel_bit | (with_flag ? transfer_task_flag_bit : 0);
    std::atomic_ref<uint32_t> state(task->state);
    uint32_t seen = state.load(std::memory_order_relaxed);
    while (!(seen & transfer_task_closed_bit)) {
        if (state.compare_exchange_weak(seen, seen | bits))
            break;
    }
    return true;
}
