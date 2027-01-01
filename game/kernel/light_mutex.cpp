// SPDX-License-Identifier: GPL-2.0-or-later
// Kernel (Dantelion2 core): the engine's light mutex (DLLightMutex).
//
// The object holds the system mutex at +0x08 and an "initialized" flag at +0x10; its third virtual
// function (0x0247ee80, 4 bytes: too short to hook) reads the flag, and finalize, initialize,
// lock, try lock and unlock ask through it. The destructors read the flag directly.
//
// - constructor (0x0247ecb0): the vtable and a cleared flag.
// - destructor (0x0247ed40): destroys an initialized mutex and clears the flag, unless it is
//   busy (EBUSY); the deleting destructor (0x0247ecc0) destroys it without clearing, then frees
//   the object. finalize (0x0247edc0): like the destructor, asking through the vtable; a busy
//   mutex returns -2. A destroy error is reported (EINVAL, then the unknown error).
// - initialize (0x0247ee40): nothing when initialized; otherwise the engine's PthreadMutex
//   initialize (0x02483fe0), whose nonzero result is returned with the flag left clear.
// - lock (0x0247ee90), try lock (0x0247ef80) and unlock (0x0247f070): the engine's PthreadMutex
//   lock (forever), try lock and unlock, inlined, with the same returns and report chains; a mutex
//   that is not initialized is reported first and then used anyway.
//
// The object is the engine's mutex (engine/pthread_mutex.h), and the functions are built from its
// inline helpers. The fatal error does not return in the game; the code after each report is kept
// as the original has it, as in kernel_condition_wait.
#include <cstddef>
#include <cstdint>

#include "../engine/engine.h"
#include "../engine/pthread_mutex.h"
#include "runtime/original.h"

namespace {

namespace pthread_mutex = engine::pthread_mutex;
using pthread_mutex::Mutex;

// The engine's PthreadMutex initialize, the executable's call stub for scePthreadMutexTrylock,
// and the C++ delete (the destroy, lock and unlock stubs are in pthread_mutex.h).
RT_ORIGINAL(0x02483fe0, pthread_mutex_initialize, int32_t(void **handle));
RT_ORIGINAL(0x02fc0cb8, sce_mutex_trylock, int32_t(void **handle));
RT_ORIGINAL(0x02fbe588, operator_delete, void(void *object));

// The light mutex's own report, for a mutex that is not initialized (PthreadMutex.cpp's are in
// pthread_mutex.h).
RT_GLOBAL(0x04d3bcaa, light_source_file, const char);
RT_GLOBAL(0x04d3bd11, message_not_initialized, const char);

constexpr int32_t line_lock_not_initialized = 0x7e, line_try_lock_not_initialized = 0x8c,
                  line_unlock_not_initialized = 0x99;
// The try lock's reports come from its own lines; the lock's are pthread_mutex::lock_lines.
constexpr int32_t line_try_lock_deadlock = 0xa5, line_try_lock_invalid = 0xa7, line_try_lock_limit = 0xa9,
                  line_try_lock_runtime = 0xab;
constexpr pthread_mutex::LockReportLines try_lock_lines = {line_try_lock_deadlock, line_try_lock_invalid,
                                                           line_try_lock_limit, line_try_lock_runtime};

constexpr int32_t busy = -2, timed_out = -3;

void require_initialized(Mutex *mutex, int32_t line)
{
    if (!mutex->vtable->is_initialized(mutex))
        engine::fatal_error(light_source_file.address(), line, message_not_initialized.address());
}

}  // namespace

extern "C" void bb_kernel_light_mutex_construct(Mutex *mutex)
{
    mutex->vtable = pthread_mutex::mutex_vtable.address();
    mutex->initialized = false;
}

extern "C" void bb_kernel_light_mutex_delete(Mutex *mutex)
{
    // A deleting destructor: the memory is freed next, so, like the original, it leaves the
    // initialized flag as it is.
    pthread_mutex::destroy_base(mutex, /*clear_last=*/false);
    operator_delete(mutex);
}

extern "C" void bb_kernel_light_mutex_destruct(Mutex *mutex)
{
    pthread_mutex::destroy_base(mutex);
}

extern "C" int32_t bb_kernel_light_mutex_finalize(Mutex *mutex)
{
    return pthread_mutex::finalize_handle(mutex);
}

extern "C" int32_t bb_kernel_light_mutex_initialize(Mutex *mutex)
{
    if (mutex->vtable->is_initialized(mutex)) return 0;
    const int32_t result = pthread_mutex_initialize(&mutex->handle);
    if (result != 0) return result;
    mutex->initialized = true;
    return 0;
}

extern "C" int32_t bb_kernel_light_mutex_lock(Mutex *mutex)
{
    require_initialized(mutex, line_lock_not_initialized);
    const int32_t result = pthread_mutex::lock_handle(&mutex->handle);
    return result == pthread_mutex::sce_etimedout ? timed_out : 0;
}

extern "C" int32_t bb_kernel_light_mutex_try_lock(Mutex *mutex)
{
    require_initialized(mutex, line_try_lock_not_initialized);
    const int32_t result = sce_mutex_trylock(&mutex->handle);
    if (result == 0) return 0;
    if (result == pthread_mutex::sce_ebusy) return busy;
    pthread_mutex::report_lock_error(result, try_lock_lines);
    return 0;
}

extern "C" int32_t bb_kernel_light_mutex_unlock(Mutex *mutex)
{
    require_initialized(mutex, line_unlock_not_initialized);
    pthread_mutex::unlock_handle(&mutex->handle);
    return 0;
}
