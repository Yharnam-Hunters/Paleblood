// SPDX-License-Identifier: GPL-2.0-or-later
// The mutex the engine builds some of its singletons under (the debug print's lock, the disk file
// device): one function-local static engine mutex (pthread_mutex.h) at 0x05aa5720, of a class
// whose vtable is at 0x056b6220. Each user inlines its construction on first use (instance below).
#pragma once

#include <cstdint>

#include "engine.h"
#include "pthread_mutex.h"
#include "runtime/original.h"
#include "static_guard.h"

namespace engine::singleton_mutex {

RT_GLOBAL(0x05aa5720, storage, pthread_mutex::Mutex);  // already 8-aligned
RT_GLOBAL(0x05aa573f, constructed, bool);
RT_GLOBAL(0x05aa5740, guard, StaticGuard);
RT_GLOBAL(0x056b6220, class_vtable, const uint8_t);  // address point: + vtable_address_point

// The mutex's "is it initialized" (its vtable's third function, called directly here) and the
// engine's PthreadMutex initialize.
RT_ORIGINAL(0x0247ee80, is_initialized, bool(pthread_mutex::Mutex *));
RT_ORIGINAL(0x02483fe0, system_mutex_create, int32_t(void **handle));

// The mutex, constructed the first time any user asks: the flag cleared, the vtable set, and the
// system mutex created unless the mutex already says it is initialized.
inline pthread_mutex::Mutex *instance()
{
    StaticGuard *first = guard.address();
    if (static_guard_first_time(first)) {
        constructed.get() = false;
        static_guard_release(first);
    }
    pthread_mutex::Mutex *mutex = storage.address();
    if (!constructed.get()) {
        mutex->initialized = false;
        mutex->vtable =
            reinterpret_cast<const pthread_mutex::MutexVtable *>(class_vtable.address() + vtable_address_point);
        if (!is_initialized(mutex) && system_mutex_create(&mutex->handle) == 0)
            mutex->initialized = true;
        constructed.get() = true;
    }
    return mutex;
}

}  // namespace engine::singleton_mutex
