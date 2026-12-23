// SPDX-License-Identifier: GPL-2.0-or-later
// copies_0x90_byte_record_at_0x38_under_lock_at_0x20, fills_row_of_6x6_floats_at_0x38_under_lock_at_0x20
// and copies_floats_into_row_of_6x6_at_0x38_under_lock_at_0x20 (symbols/families.csv): the copies of
// three setters of one class. The object holds a lock at +0x20
// (an object with a vtable) and a 0x90-byte record at +0x38: a table of 6 rows of 6 floats, as the
// row fill shows. Each setter calls the lock's slot 0x18 with -1, changes the record, then calls
// slot 0x28 through the vtable read again. The slots are named lock and unlock from this use only.
// The copy setter copies the record its argument points at; the fill setter stores one float in
// every column of one row; the row copy stores a count of floats from an array from the start of
// one row on (past its end into the next rows when the count is over 6).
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

constexpr uint32_t table_rows = 6;
constexpr uint32_t table_columns = 6;

struct Record {
    float values[table_rows * table_columns];
};
static_assert(sizeof(Record) == 0x90);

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

// The row's first index is computed in 32 bits, as the original does.
extern "C" void bb_engine_fills_row_of_6x6_floats_at_0x38_under_lock_at_0x20(LockedRecord *object, uint32_t row, float value)
{
    object->lock.vtable->lock(&object->lock, lock_argument);
    const uint32_t first = row * table_columns;
    for (uint32_t column = 0; column < table_columns; column++)
        object->record.values[first + column] = value;
    object->lock.vtable->unlock(&object->lock);
}

// The cell index is computed in 32 bits, as the original does.
extern "C" void bb_engine_copies_floats_into_row_of_6x6_at_0x38_under_lock_at_0x20(LockedRecord *object, uint32_t row,
                                                                                  uint32_t count, const float *values)
{
    object->lock.vtable->lock(&object->lock, lock_argument);
    const uint32_t first = row * table_columns;
    for (uint32_t column = 0; column < count; column++)
        object->record.values[first + column] = values[column];
    object->lock.vtable->unlock(&object->lock);
}
