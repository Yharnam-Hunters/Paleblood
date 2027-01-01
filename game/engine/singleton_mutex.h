// SPDX-License-Identifier: GPL-2.0-or-later
// The mutex the engine builds some of its singletons under (the debug print's lock, the disk file
// device): one function-local static engine mutex (pthread_mutex.h) at 0x05aa5720, of a class
// whose vtable is at 0x056b6220. Each user inlines its construction on first use (instance below).
#pragma once

#include <cstddef>
#include <cstdint>

#include "engine.h"
#include "pthread_mutex.h"
#include "runtime/original.h"
#include "static_guard.h"

namespace engine::singleton_mutex {

RT_GLOBAL(0x05aa5720, storage, pthread_mutex::Mutex);  // already 8-aligned
RT_GLOBAL(0x05aa573f, constructed, bool);
RT_GLOBAL(0x05aa5740, guard, StaticGuard);
// The class's vtable block: the offset to the top and the type info, then the functions an
// object's vtable pointer points at.
struct ClassVtableBlock {
    std::ptrdiff_t offset_to_top;
    const void *type_info;
    pthread_mutex::MutexVtable functions;
};
static_assert(offsetof(ClassVtableBlock, functions) == vtable_address_point);

RT_GLOBAL(0x056b6220, class_vtable, const ClassVtableBlock);

// The mutex's "is it initialized" (its vtable's third function, called directly here) and the
// engine's PthreadMutex initialize.
RT_ORIGINAL(0x0247ee80, is_initialized, bool(pthread_mutex::Mutex *));
RT_ORIGINAL(0x02483fe0, system_mutex_create, int32_t(void **handle));

// The mutex, constructed the first time any user asks: the flag cleared, the vtable set, and the
// system mutex created unless the mutex already says it is initialized.
inline pthread_mutex::Mutex *instance()
{
    // The original's function-local static. Its guard calls are the C++ runtime's guard acquire
    // and release (0x02fbe538, 0x02fbe558), and original functions that are not replaced read the
    // guard and the flag (0x01650d30 and 0x01650f10).
    StaticGuard *first = guard.address();
    if (static_guard_first_time(first)) {
        constructed.get() = false;
        static_guard_release(first);
    }
    pthread_mutex::Mutex *mutex = storage.address();
    if (!constructed.get()) {
        mutex->initialized = false;
        mutex->vtable = &class_vtable.address()->functions;
        if (!is_initialized(mutex) && system_mutex_create(&mutex->handle) == 0)
            mutex->initialized = true;
        constructed.get() = true;
    }
    return mutex;
}

}  // namespace engine::singleton_mutex
