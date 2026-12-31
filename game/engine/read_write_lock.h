// SPDX-License-Identifier: GPL-2.0-or-later
// The engine's read-write lock object (Dantelion2 DLReadWriteLock): a vtable, the system
// read-write lock and whether it was created. game/kernel/read_write_lock.cpp replaces its
// functions; the engine's other code holds one and inlines its unlock (unlock below).
#pragma once

#include <cstddef>
#include <cstdint>

#include "engine.h"
#include "runtime/original.h"

namespace engine::read_write_lock {

using SystemHandle = uintptr_t;

struct ReadWriteLock;
struct ReadWriteLockVtable {
    void *unknown_slots[2];
    bool (*is_initialized)(ReadWriteLock *lock);
};
static_assert(offsetof(ReadWriteLockVtable, is_initialized) == 0x10);

struct ReadWriteLock {
    const ReadWriteLockVtable *vtable;
    SystemHandle handle;
    bool initialized;
};
static_assert(offsetof(ReadWriteLock, handle) == 0x08 && offsetof(ReadWriteLock, initialized) == 0x10);

// The lock's vtable (its address point).
RT_GLOBAL(0x057b2fe0, read_write_lock_vtable, const ReadWriteLockVtable);

// The lock's write lock and read lock (replaced in game/kernel/read_write_lock.cpp): forever when
// the timeout is wait_forever.
RT_ORIGINAL(0x0247f3d0, write_lock, int32_t(ReadWriteLock *lock, int32_t timeout_us));
RT_ORIGINAL(0x0247f640, read_lock, int32_t(ReadWriteLock *lock, int32_t timeout_us));
constexpr int32_t wait_forever = -1;

// The executable's call stub for scePthreadRwlockUnlock.
RT_ORIGINAL(0x02fc0ca8, sce_rwlock_unlock, int32_t(SystemHandle *lock));

// SCE error codes (0x80020000 plus the FreeBSD error number)
constexpr int32_t sce_eperm = static_cast<int32_t>(0x80020001), sce_einval = static_cast<int32_t>(0x80020016);

// The lock's source file, as its reports name it, and the unlock's two reports.
RT_GLOBAL(0x04d3bd2b, source_file, const char);
RT_GLOBAL(0x04d3be94, message_not_created, const char);
RT_GLOBAL(0x04d3be69, message_invalid_lock, const char);
constexpr int32_t line_unlock_not_created = 0x130, line_unlock_invalid = 0x13b;

// Reports a lock that its vtable says was not created. The report returns, and the lock is used
// anyway, as the shipped game does.
inline void require_created(ReadWriteLock *lock, int32_t line)
{
    if (!lock->vtable->is_initialized(lock))
        fatal_error(source_file.address(), line, message_not_created.address());
}

// The unlock (0x0247f540, 0x0247f5c0 and 0x0247f710, the same code three times, and inlined in
// its users): a lock not created and an invalid lock are reported; a lock the thread does not
// hold (EPERM) returns -4, anything else 0.
inline int32_t unlock(ReadWriteLock *lock)
{
    constexpr int32_t not_held = -4;
    require_created(lock, line_unlock_not_created);
    const int32_t result = sce_rwlock_unlock(&lock->handle);
    if (result == sce_eperm)
        return not_held;
    if (result == sce_einval)
        fatal_error(source_file.address(), line_unlock_invalid, message_invalid_lock.address());
    return 0;
}

}  // namespace engine::read_write_lock
