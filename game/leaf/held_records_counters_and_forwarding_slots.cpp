// SPDX-License-Identifier: GPL-2.0-or-later
// Fixed-layout leaf families (symbols/families.csv): every member of each is the same bytes.
//
// Held records: the *_of_0x3b0 families reach a record through an owner's linked records;
// byte_5_of_object_at_8_at_least_1_or_1, byte_0x1a_of_object_at_0x88_of_object_at_8_or_zero,
// copies_qword_0x38_of_object_at_0x50_to_0xb8_and_marks_0xa9 and
// copies_qword_0x98_of_second_to_0x310_when_set read (and copy) a held object's field;
// dword_indexed_from_0x60_or_dword_0x48_of_record_by_signed_index_at_8,
// address_of_20_byte_entry_from_base_plus_offset_0x54_or_null, the vector entry families and
// address_of_0x90_byte_entry_at_0x20_of_object_at_8 index arrays.
//
// Counters and cursors: counts_dword_at_4_to_8_then_counts_qword_0x10_and_dword_0 counts ticks and
// laps; the releases_* families drop a reference; reads_word_at_cursor_below_end_at_0x10_or_zero,
// space_below_end_at_8_after_cursor_at_0x10_aligned and
// advances_dword_0xc_by_size_restarting_past_limit_at_8 move through buffers;
// clears_string_with_text_at_0x10_back_to_buffer_at_8 empties a string.
//
// Values: the power_of_two_* families size a table; value_at_8_as_int_by_kind_at_0x10 reads a tagged
// value; four_when_float_at_8_nonzero_or_nan and dword_0_plus_bits_at_4_in_bytes compute small values;
// stores_floats_of_words_at_0x10_and_0x12_of_third converts a point.
//
// Slot calls: the forwards_to_slot_* families pass their arguments on to a held object's slot; the
// calls_* families call a slot of a held object or part, or of a visitor's target.
//
// The structs below are only what each family touches; the names come from how the values are
// used here, and what the records are is not traced.
#include <cstddef>
#include <cstdint>

#include "../engine/scalar.h"
#include "../engine/vector.h"
#include "forwarding.h"
#include "virtual_call.h"

using engine::Vec4;

namespace {

using Procedure = void (*)(void *object);
using ValueProcedure = void (*)(void *object, int32_t value);

// Held records.
constexpr std::size_t indexed_values = 8;

struct IndexedRecord {
    uint8_t unknown_0x0[0x24];
    uint32_t values[indexed_values];
    uint8_t unknown_0x44[0xc];
    uint8_t flag;
};
static_assert(offsetof(IndexedRecord, values) == 0x24);
static_assert(offsetof(IndexedRecord, flag) == 0x50);

struct NotifiedHolder {
    uint8_t unknown_0x0[0x8];
    void *object;
};
static_assert(offsetof(NotifiedHolder, object) == 0x8);

struct LinkedRecords {
    uint8_t unknown_0x0[0x28];
    IndexedRecord *indexed;
    uint8_t unknown_0x30[0x10];
    NotifiedHolder *holder;
};
static_assert(offsetof(LinkedRecords, indexed) == 0x28);
static_assert(offsetof(LinkedRecords, holder) == 0x40);

struct RecordsOwner {
    uint8_t unknown_0x0[0x3b0];
    LinkedRecords *records;
};
static_assert(offsetof(RecordsOwner, records) == 0x3b0);

constexpr std::size_t notify_slot_0x160 = 0x160;

struct CountedByte {
    uint8_t unknown_0x0[0x5];
    uint8_t count;
};
static_assert(offsetof(CountedByte, count) == 0x5);

struct CountedHolder {
    uint8_t unknown_0x0[0x8];
    const CountedByte *object;
};
static_assert(offsetof(CountedHolder, object) == 0x8);

struct ValueTable {
    uint8_t unknown_0x0[0x48];
    uint32_t fallback;
    uint8_t unknown_0x4c[0x14];
    uint32_t values[1];  // as many as the indexes reach
};
static_assert(offsetof(ValueTable, fallback) == 0x48);
static_assert(offsetof(ValueTable, values) == 0x60);

struct ValueView {
    ValueTable **table;
    int32_t index;
};
static_assert(offsetof(ValueView, index) == 0x8);

struct ByteObject {
    uint8_t unknown_0x0[0x1a];
    uint8_t value;
};
static_assert(offsetof(ByteObject, value) == 0x1a);

struct InnerHolder {
    uint8_t unknown_0x0[0x88];
    const ByteObject *object;
};
static_assert(offsetof(InnerHolder, object) == 0x88);

struct OuterHolder {
    uint8_t unknown_0x0[0x8];
    const InnerHolder *inner;
};
static_assert(offsetof(OuterHolder, inner) == 0x8);

struct ValueSource {
    uint8_t unknown_0x0[0x38];
    uint64_t value;
};
static_assert(offsetof(ValueSource, value) == 0x38);

struct ValueCopy {
    uint8_t unknown_0x0[0x50];
    const ValueSource *source;
    uint8_t unknown_0x58[0x51];
    uint8_t taken;
    uint8_t unknown_0xaa[0xe];
    uint64_t value;
};
static_assert(offsetof(ValueCopy, source) == 0x50);
static_assert(offsetof(ValueCopy, taken) == 0xa9);
static_assert(offsetof(ValueCopy, value) == 0xb8);

struct FarSource {
    uint8_t unknown_0x0[0x98];
    uint64_t value;
};
static_assert(offsetof(FarSource, value) == 0x98);

struct FarTarget {
    uint8_t unknown_0x0[0x310];
    uint64_t value;
};
static_assert(offsetof(FarTarget, value) == 0x310);

struct TwentyByteEntry {
    uint8_t unknown_0x0[20];
};
static_assert(sizeof(TwentyByteEntry) == 20);

struct EntryOffset {
    uint8_t unknown_0x0[0x54];
    int32_t offset;
};
static_assert(offsetof(EntryOffset, offset) == 0x54);

constexpr int32_t no_entry = -1;

struct VectorArray {
    uint8_t unknown_0x0[0x8];
    Vec4 *vectors;
};
static_assert(offsetof(VectorArray, vectors) == 0x8);

struct LargeEntry {
    uint8_t unknown_0x0[0x90];
};
static_assert(sizeof(LargeEntry) == 0x90);

struct LargeEntries {
    uint8_t unknown_0x0[0x20];
    LargeEntry *entries;
};
static_assert(offsetof(LargeEntries, entries) == 0x20);

struct LargeEntriesHolder {
    uint8_t unknown_0x0[0x8];
    const LargeEntries *object;
};
static_assert(offsetof(LargeEntriesHolder, object) == 0x8);

// Counters and cursors.
struct TickCounter {
    int32_t laps;
    int32_t ticks;
    uint64_t unknown_0x8;
    uint64_t total;
};
static_assert(offsetof(TickCounter, ticks) == 0x4);
static_assert(offsetof(TickCounter, total) == 0x10);

constexpr int32_t last_tick = 7;

// An object whose reference count follows its virtual table.
struct Referenced {
    void *virtual_table;
    int32_t references;
};
static_assert(offsetof(Referenced, references) == 0x8);

struct ReferencedOwner {
    uint8_t unknown_0x0[0x8];
    Referenced part;
};
static_assert(offsetof(ReferencedOwner, part) == 0x8);

constexpr std::size_t release_slot_0x0 = 0x0;
constexpr std::size_t release_slot_0x20 = 0x20;

struct WordCursor {
    const uint16_t *at;
    uint64_t unknown_0x8;
    const uint16_t *end;
};
static_assert(offsetof(WordCursor, end) == 0x10);

struct AlignedBuffer {
    uint8_t unknown_0x0[0x8];
    uint64_t end;
    uint64_t cursor;
};
static_assert(offsetof(AlignedBuffer, end) == 0x8);
static_assert(offsetof(AlignedBuffer, cursor) == 0x10);

constexpr uint64_t footer_size = 4;

struct RingOffsets {
    uint8_t unknown_0x0[0x8];
    uint32_t limit;
    uint32_t offset;
};
static_assert(offsetof(RingOffsets, limit) == 0x8);
static_assert(offsetof(RingOffsets, offset) == 0xc);

struct BufferedString {
    uint64_t length;
    char *buffer;
    char *text;
};
static_assert(offsetof(BufferedString, buffer) == 0x8);
static_assert(offsetof(BufferedString, text) == 0x10);

// Values.
constexpr int32_t smallest_size_8 = 8;
constexpr int32_t smallest_size_4 = 4;
constexpr int32_t entry_size_0x10 = 0x10;
constexpr int32_t entry_size_0x18 = 0x18;
constexpr int32_t entry_size_0x20 = 0x20;

// Twice the value, wrapping like the original's 32-bit add.
int32_t twice(int32_t value)
{
    return static_cast<int32_t>(static_cast<uint32_t>(value) + static_cast<uint32_t>(value));
}

// The smallest power of two from SMALLEST that is at least WANTED (a signed compare), times
// ENTRY_SIZE; the doubling wraps like the original's 32-bit arithmetic.
int32_t power_of_two_size(int32_t smallest, int32_t wanted, int32_t entry_size)
{
    uint32_t size = static_cast<uint32_t>(smallest);
    while (static_cast<int32_t>(size) < wanted)
        size += size;
    return static_cast<int32_t>(size * static_cast<uint32_t>(entry_size));
}

struct TaggedValue {
    uint8_t unknown_0x0[0x8];
    union {
        float as_float;
        int32_t as_int;
    } value;
    uint32_t unknown_0xc;
    int32_t kind;
};
static_assert(offsetof(TaggedValue, value) == 0x8);
static_assert(offsetof(TaggedValue, kind) == 0x10);

constexpr int32_t float_kind = 1;
constexpr int32_t int_kind = 2;

struct FloatAt8 {
    uint8_t unknown_0x0[0x8];
    float value;
};
static_assert(offsetof(FloatAt8, value) == 0x8);

constexpr int32_t nonzero_flag = 4;

struct BitExtent {
    int32_t bytes;
    int32_t bits;
};
static_assert(offsetof(BitExtent, bits) == 0x4);

constexpr int32_t bits_per_byte = 8;

struct WordPoint {
    uint8_t unknown_0x0[0x10];
    int16_t x;
    int16_t y;
};
static_assert(offsetof(WordPoint, x) == 0x10);
static_assert(offsetof(WordPoint, y) == 0x12);

struct FloatPoint {
    float x;
    float y;
};
static_assert(offsetof(FloatPoint, y) == 0x4);

struct MarkedRecord {
    int32_t first;
    uint8_t unknown_0x4[0xc];
    int32_t second;
    uint8_t marked;
};
static_assert(offsetof(MarkedRecord, second) == 0x10);
static_assert(offsetof(MarkedRecord, marked) == 0x14);

constexpr int32_t no_identifier = -1;

struct Moded {
    uint8_t unknown_0x0[0xd0];
    uint32_t mode;
    uint8_t unknown_0xd4[0x2b];
    uint8_t first_flag;
    uint8_t second_flag;
};
static_assert(offsetof(Moded, mode) == 0xd0);
static_assert(offsetof(Moded, first_flag) == 0xff);
static_assert(offsetof(Moded, second_flag) == 0x100);

constexpr uint32_t first_mode = 1;
constexpr uint32_t last_mode = 3;

struct FlaggedPair {
    uint8_t unknown_0x0[0x18];
    const uint8_t *flag;
    uint8_t unknown_0x20[0x38];
    uint64_t first;
    uint64_t second;
};
static_assert(offsetof(FlaggedPair, flag) == 0x18);
static_assert(offsetof(FlaggedPair, first) == 0x58);
static_assert(offsetof(FlaggedPair, second) == 0x60);

struct StatedPayload {
    uint8_t unknown_0x0[0x10];
    uint64_t payload;
    uint32_t state;
};
static_assert(offsetof(StatedPayload, payload) == 0x10);
static_assert(offsetof(StatedPayload, state) == 0x18);

constexpr uint32_t ready_state = 2;
constexpr uint32_t state_detail_bit = 1;

struct Lockable {
    uint8_t unknown_0x0[0xb0];
    uint8_t value;
    uint8_t unknown_0xb1[0x14];
    uint8_t locked;
};
static_assert(offsetof(Lockable, value) == 0xb0);
static_assert(offsetof(Lockable, locked) == 0xc5);

// Slot calls.
struct Remembering {
    void *virtual_table;
    uint8_t unknown_0x8[0x16c];
    uint32_t current;
    uint32_t previous;
};
static_assert(offsetof(Remembering, current) == 0x174);
static_assert(offsetof(Remembering, previous) == 0x178);

constexpr std::size_t change_slot_0x150 = 0x150;
constexpr int32_t change_value = 4;

struct TestedHolder {
    uint8_t unknown_0x0[0x90];
    void *object;
};
static_assert(offsetof(TestedHolder, object) == 0x90);

using TestMethod = bool (*)(void *object);
constexpr std::size_t test_slot_0x40 = 0x40;

struct PartOwner {
    uint8_t unknown_0x0[0xc8];
    void *part_virtual_table;  // the part, an object of its own, starts here
};
static_assert(offsetof(PartOwner, part_virtual_table) == 0xc8);

constexpr std::size_t part_slot_0x28 = 0x28;
constexpr int32_t part_value = 5;

struct ForwardingHolder {
    uint8_t unknown_0x0[0x10];
    void *object;
};
static_assert(offsetof(ForwardingHolder, object) == 0x10);

constexpr std::size_t forwarded_slot_0x48 = 0x48;
constexpr std::size_t forwarded_slot_0x50 = 0x50;
constexpr std::size_t forwarded_slot_0x58 = 0x58;

// The held object whose slot a forwarding family calls, or null.
void *forwarding_target(void *holder)
{
    return static_cast<const ForwardingHolder *>(holder)->object;
}

struct Visitor {
    uint8_t unknown_0x0[0x38];
    void *target;
};
static_assert(offsetof(Visitor, target) == 0x38);

struct VisitedValue {
    uint8_t unknown_0x0[0x8];
    uint64_t value;
};
static_assert(offsetof(VisitedValue, value) == 0x8);

struct VisitedPointer {
    uint8_t unknown_0x0[0x8];
    void *value;
};
static_assert(offsetof(VisitedPointer, value) == 0x8);

using VisitMethod = void (*)(void *target, void *value);
constexpr std::size_t visit_slot_0x20 = 0x20;
constexpr std::size_t visit_slot_0x40 = 0x40;
constexpr std::size_t visit_slot_0x58 = 0x58;

template <std::size_t SlotOffset>
void visit(const Visitor *visitor, void *value)
{
    void *target = visitor->target;
    virtual_function<SlotOffset, VisitMethod>(target)(target, value);
}

// Drops a reference; the last one releases the object through slot SlotOffset.
template <std::size_t SlotOffset>
void release_reference(Referenced *object)
{
    // Counted as unsigned 32 bits, so a count at the limit wraps as the original's 32-bit arithmetic does,
    // where a signed subtract would overflow, which C++ leaves undefined.
    object->references = static_cast<int32_t>(static_cast<uint32_t>(object->references) - 1);
    if (object->references == 0)
        virtual_function<SlotOffset, Procedure>(object)(object);
}

}  // namespace

extern "C" void bb_leaf_calls_slot_0x160_of_object_at_8_of_0x40_of_0x3b0(const RecordsOwner *owner)
{
    void *object = owner->records->holder->object;
    if (object)
        virtual_function<notify_slot_0x160, Procedure>(object)(object);
}

extern "C" uint32_t bb_leaf_dword_indexed_from_0x24_of_record_at_0x28_of_0x3b0(const RecordsOwner *owner, uint32_t index)
{
    return owner->records->indexed->values[index];
}

extern "C" void bb_leaf_sets_byte_0x50_of_record_at_0x28_of_0x3b0(const RecordsOwner *owner)
{
    owner->records->indexed->flag = 1;
}

extern "C" uint32_t bb_leaf_byte_5_of_object_at_8_at_least_1_or_1(const CountedHolder *holder)
{
    const CountedByte *object = holder->object;
    if (!object)
        return 1;
    return object->count > 1 ? object->count : 1;
}

extern "C" uint32_t bb_leaf_dword_indexed_from_0x60_or_dword_0x48_of_record_by_signed_index_at_8(const ValueView *view)
{
    const ValueTable *table = *view->table;
    if (view->index < 0)
        return table->fallback;
    return table->values[view->index];
}

extern "C" void bb_leaf_copies_dword_0x174_to_0x178_then_calls_slot_0x150_with_4(Remembering *object)
{
    object->previous = object->current;
    virtual_function<change_slot_0x150, ValueProcedure>(object)(object, change_value);
}

extern "C" uint32_t bb_leaf_reads_word_at_cursor_below_end_at_0x10_or_zero(WordCursor *cursor)
{
    if (cursor->at < cursor->end)
        return *cursor->at++;
    return 0;
}

// Both words are read before either float is stored (the point may overlap the source). The
// second argument is the original's too, and it never reads it.
extern "C" FloatPoint *bb_leaf_stores_floats_of_words_at_0x10_and_0x12_of_third(FloatPoint *point, void *,
                                                                                const WordPoint *source)
{
    const float x = source->x;
    const float y = source->y;
    point->x = x;
    point->y = y;
    return point;
}

extern "C" int32_t bb_leaf_power_of_two_from_8_at_least_twice_value_times_0x10(int32_t value)
{
    return power_of_two_size(smallest_size_8, twice(value), entry_size_0x10);
}

extern "C" int32_t bb_leaf_power_of_two_from_8_at_least_twice_value_times_0x18(int32_t value)
{
    return power_of_two_size(smallest_size_8, twice(value), entry_size_0x18);
}

extern "C" int32_t bb_leaf_power_of_two_from_4_at_least_value_times_0x20(int32_t value)
{
    return power_of_two_size(smallest_size_4, value, entry_size_0x20);
}

extern "C" void bb_leaf_counts_dword_at_4_to_8_then_counts_qword_0x10_and_dword_0(TickCounter *counter)
{
    const int32_t ticks = counter->ticks;
    // Counted as unsigned 32 bits, so a count at the limit wraps as the original's 32-bit arithmetic does,
    // where a signed add would overflow, which C++ leaves undefined.
    counter->ticks = static_cast<int32_t>(static_cast<uint32_t>(ticks) + 1);
    if (ticks < last_tick)
        return;
    counter->ticks = 0;
    counter->total++;
    // Wraps as the tick count above does (the original increments the 32-bit word in place).
    counter->laps = static_cast<int32_t>(static_cast<uint32_t>(counter->laps) + 1);
}

extern "C" bool bb_leaf_result_of_bool_slot_0x40_of_object_at_0x90_or_false(const TestedHolder *holder)
{
    void *object = holder->object;
    return object ? virtual_function<test_slot_0x40, TestMethod>(object)(object) : false;
}

extern "C" int32_t bb_leaf_marks_record_at_0_with_minus_ones_and_byte_0x14(MarkedRecord **holder)
{
    MarkedRecord *record = *holder;
    if (record) {
        record->first = no_identifier;
        record->second = no_identifier;
        record->marked = 1;
    }
    return 0;
}

// The float is truncated with the processor's conversion (out of range gives INT_MIN).
extern "C" int32_t bb_leaf_value_at_8_as_int_by_kind_at_0x10(const TaggedValue *tagged)
{
    if (tagged->kind == int_kind)
        return tagged->value.as_int;
    if (tagged->kind == float_kind)
        return engine::truncate(tagged->value.as_float);
    return 0;
}

extern "C" uint64_t bb_leaf_space_below_end_at_8_after_cursor_at_0x10_aligned(const AlignedBuffer *buffer, uint64_t alignment)
{
    // Rounds the cursor up to the alignment, a power of two: `0 - alignment` keeps its bit and those above.
    const uint64_t aligned = (buffer->cursor + alignment - 1) & (0 - alignment);
    return buffer->end - footer_size - aligned;
}

extern "C" void bb_leaf_advances_dword_0xc_by_size_restarting_past_limit_at_8(RingOffsets *ring, const void *data,
                                                                             uint32_t size)
{
    if (!data)
        return;
    const uint32_t offset = ring->offset;
    // The sum is 32 bits, as the original's, so an offset near the top wraps before it meets the limit.
    ring->offset = (offset + size > ring->limit ? 0 : offset) + size;
}

extern "C" void bb_leaf_clears_string_with_text_at_0x10_back_to_buffer_at_8(BufferedString *string)
{
    if (!string->text)
        return;
    string->text = string->buffer;
    *string->text = 0;
    string->length = 0;
}

extern "C" TwentyByteEntry *bb_leaf_address_of_20_byte_entry_from_base_plus_offset_0x54_or_null(uint8_t *const *base,
                                                                                              const EntryOffset *record,
                                                                                              int32_t index)
{
    if (index == no_entry)
        return nullptr;
    // The record stores its entries' distance from the base in bytes, not in entries.
    TwentyByteEntry *entries = reinterpret_cast<TwentyByteEntry *>(*base + record->offset);
    return &entries[index];
}

extern "C" int32_t bb_leaf_four_when_float_at_8_nonzero_or_nan(const FloatAt8 *object)
{
    return object->value == 0.0f ? 0 : nonzero_flag;
}

extern "C" void bb_leaf_calls_slot_0x28_of_part_at_0xc8_with_5(PartOwner *owner)
{
    void *part = &owner->part_virtual_table;
    virtual_function<part_slot_0x28, ValueProcedure>(part)(part, part_value);
}

extern "C" uint64_t bb_leaf_qword_0x58_or_0x60_by_byte_at_pointer_0x18(const FlaggedPair *pair)
{
    return *pair->flag ? pair->first : pair->second;
}

extern "C" void bb_leaf_releases_part_at_8_through_slot_0x20_when_count_at_0x10_ends(ReferencedOwner *owner)
{
    release_reference<release_slot_0x20>(&owner->part);
}

extern "C" void bb_leaf_sets_bytes_0xff_and_0x100_for_mode_1_to_3_at_0xd0(Moded *object)
{
    if (object->mode < first_mode || object->mode > last_mode)
        return;
    object->first_flag = 1;
    object->second_flag = 1;
}

// The count drops even when it was already zero or negative, and then releases too. The first
// argument is the original's too, and it never reads it.
extern "C" void bb_leaf_releases_second_through_slot_0_when_count_at_8_ends(void *, Referenced *object)
{
    const int32_t references = object->references;
    // Counted as unsigned 32 bits, so a count at the limit wraps as the original's 32-bit arithmetic does,
    // where a signed subtract would overflow, which C++ leaves undefined.
    object->references = static_cast<int32_t>(static_cast<uint32_t>(references) - 1);
    if (references <= 1)
        virtual_function<release_slot_0x0, Procedure>(object)(object);
}

extern "C" void bb_leaf_copies_qword_0x38_of_object_at_0x50_to_0xb8_and_marks_0xa9(ValueCopy *copy)
{
    copy->value = copy->source->value;
    copy->taken = 1;
}

extern "C" int32_t bb_leaf_byte_0x1a_of_object_at_0x88_of_object_at_8_or_zero(const OuterHolder *holder)
{
    const ByteObject *object = holder->inner->object;
    return object ? object->value : 0;
}

extern "C" int32_t bb_leaf_dword_0_plus_bits_at_4_in_bytes(const BitExtent *extent)
{
    // Both adds wrap at 32 bits as the original's do, where signed adds would overflow, which C++
    // leaves undefined; the division by 8 stays signed, so it truncates toward zero (-9 bits give 0 bytes).
    const int32_t rounded = static_cast<int32_t>(static_cast<uint32_t>(extent->bits) + (bits_per_byte - 1));
    return static_cast<int32_t>(static_cast<uint32_t>(extent->bytes) + static_cast<uint32_t>(rounded / bits_per_byte));
}

// Takes its holder as void * so that the forwarded call has its own signature (musttail).
extern "C" uint64_t bb_leaf_forwards_to_slot_0x58_of_object_at_0x10_or_zero(void *holder, uint64_t second, uint64_t third,
                                                                          uint64_t fourth, uint64_t fifth, uint64_t sixth)
{
    void *object = forwarding_target(holder);
    if (!object)
        return 0;
    BB_TAIL_CALL return virtual_function<forwarded_slot_0x58, ForwardedFunction>(object)(object, second, third, fourth,
                                                                                        fifth, sixth);
}

// Takes its holder as void * so that the forwarded call has its own signature (musttail).
extern "C" uint64_t bb_leaf_forwards_to_slot_0x50_of_object_at_0x10_or_zero(void *holder, uint64_t second, uint64_t third,
                                                                          uint64_t fourth, uint64_t fifth, uint64_t sixth)
{
    void *object = forwarding_target(holder);
    if (!object)
        return 0;
    BB_TAIL_CALL return virtual_function<forwarded_slot_0x50, ForwardedFunction>(object)(object, second, third, fourth,
                                                                                        fifth, sixth);
}

// Takes its holder as void * so that the forwarded call has its own signature (musttail).
extern "C" uint64_t bb_leaf_forwards_to_slot_0x48_of_object_at_0x10_or_zero(void *holder, uint64_t second, uint64_t third,
                                                                          uint64_t fourth, uint64_t fifth, uint64_t sixth)
{
    void *object = forwarding_target(holder);
    if (!object)
        return 0;
    BB_TAIL_CALL return virtual_function<forwarded_slot_0x48, ForwardedFunction>(object)(object, second, third, fourth,
                                                                                        fifth, sixth);
}

// The first argument is the original's too, and it never reads it.
extern "C" void bb_leaf_stores_byte_0xb0_of_second_unless_byte_0xc5_set(void *, Lockable *object, uint8_t value)
{
    if (object && !object->locked)
        object->value = value;
}

// The second argument is the original's too, and it never reads it.
extern "C" void bb_leaf_stores_vector_in_entry_of_16_byte_array_at_8(VectorArray *array, void *, int32_t index,
                                                                    const Vec4 *value)
{
    array->vectors[index] = *value;
}

// The second argument is the original's too, and it never reads it.
extern "C" Vec4 bb_leaf_vector_of_entry_in_16_byte_array_at_8(const VectorArray *array, void *, int32_t index)
{
    return array->vectors[index];
}

extern "C" uint64_t *bb_leaf_address_of_0x10_when_dword_0x18_is_2_or_3(StatedPayload *object)
{
    const uint32_t state = object->state;
    return state == ready_state || state == (ready_state | state_detail_bit) ? &object->payload : nullptr;
}

extern "C" void bb_leaf_calls_slot_0x40_of_object_at_0x38_of_second_with_address_of_8(VisitedValue *visited, const Visitor *visitor)
{
    visit<visit_slot_0x40>(visitor, &visited->value);
}

extern "C" void bb_leaf_calls_slot_0x58_of_object_at_0x38_of_second_with_qword_at_8(const VisitedPointer *visited,
                                                                                   const Visitor *visitor)
{
    visit<visit_slot_0x58>(visitor, visited->value);
}

extern "C" void bb_leaf_calls_slot_0x20_of_object_at_0x38_of_second_with_qword_at_8(const VisitedPointer *visited,
                                                                                   const Visitor *visitor)
{
    visit<visit_slot_0x20>(visitor, visited->value);
}

extern "C" LargeEntry *bb_leaf_address_of_0x90_byte_entry_at_0x20_of_object_at_8(const LargeEntriesHolder *holder,
                                                                                int32_t index)
{
    return holder->object->entries + index;
}

extern "C" void bb_leaf_copies_qword_0x98_of_second_to_0x310_when_set(FarTarget *target, const FarSource *source)
{
    if (source)
        target->value = source->value;
}
