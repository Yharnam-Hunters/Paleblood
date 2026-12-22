// SPDX-License-Identifier: GPL-2.0-or-later
// copies_0x90_byte_record_at_0x38_under_lock_at_0x20 (symbols/families.csv): the copies of one
// setter. The object holds a lock at +0x20 (an object with a vtable) and a 0x90-byte record at
// +0x38. The setter calls the lock's slot 0x18 with -1, copies the record its argument points at,
// then calls slot 0x28 through the vtable read again. The slots are named lock and unlock from this
// use only; the record's layout (two 64-byte members and a vector) is in the matching source,
// game/matching/engine/copies_0x90_byte_record_at_0x38_under_lock_at_0x20.c.
#include <cstddef>
#include <cstdint>

namespace {

struct Lock;

struct LockVtable {
    void *unknown_slots[3];
    void (*lock)(Lock *, int32_t);
    void *unknown_slot_0x20;
    void (*unlock)(Lock *);
};
static_assert(offsetof(LockVtable, lock) == 0x18 && offsetof(LockVtable, unlock) == 0x28);

struct Lock {
    const LockVtable *vtable;
};

struct Record {
    uint8_t unknown_0x00[0x90];
};

struct LockedRecord {
    uint8_t unknown_0x00[0x20];
    Lock lock;
    uint8_t unknown_0x28[0x10];
    Record record;
};
static_assert(offsetof(LockedRecord, lock) == 0x20 && offsetof(LockedRecord, record) == 0x38);

constexpr int32_t lock_argument = -1;

}  // namespace

extern "C" void bb_engine_copies_0x90_byte_record_at_0x38_under_lock_at_0x20(LockedRecord *object, const Record *source)
{
    object->lock.vtable->lock(&object->lock, lock_argument);
    object->record = *source;
    object->lock.vtable->unlock(&object->lock);
}
