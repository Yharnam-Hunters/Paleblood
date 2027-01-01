// SPDX-License-Identifier: GPL-2.0-or-later
// Fixed-layout leaf families (symbols/families.csv): every member of each is the same bytes.
//
// Slot calls: the forwards_to_slot_*_when_set families pass their arguments on to a held object's slot
// when there is one; forwards_to_slot_0x68_with_fourth_0x10, forwards_to_slot_0x58_with_third_0x10 and
// sets_qword_0x68_then_forwards_to_slot_0x18_with_zero pass them on with one replaced;
// calls_slot_0x40_of_object_at_0x58_when_set and calls_slot_8_of_object_at_0_when_set notify a held
// object; byte_result_of_slot_0x28 widens a slot's byte result; the
// true_when_slot_0x18_of_second_reads_* families ask a stream to fill a buffer.
//
// Arrays and strings: count_of_24_byte_entries_from_0x10_to_0x18,
// pointer_at_40_byte_entry_of_array_at_8_plus_8, dword_0xc_of_16_byte_entry_at_0x30_of_object_at_8_or_zero
// and bool_at_0x10_of_24_byte_entry_at_0x10_by_signed_index index arrays; the *text_of_string_* families
// pick a string's inline buffer or its pointer; terminates_wide_text_at_8_at_count_below_capacity_at_0x10
// cuts a text; steps_word_cursor_at_0_back_when_above_start_at_8 and
// aligns_qword_0x10_past_16_byte_header_to_4 move positions.
//
// Flags and values: the bit_* and true_* families test bits, counts and held objects;
// offset_from_base_at_0_with_high_bits_set_when_flag, address_at_offset_0x18_of_object_at_0_when_byte_7_set
// and points_at_offset_0x1e_of_third_from_second locate parts; the remaining families store or copy one or
// two values.
//
// The structs below are only what each family touches; the names come from how the values are
// used here, and what the records are is not traced.
#include <cstddef>
#include <cstdint>

#include "forwarding.h"
#include "virtual_call.h"

namespace {

using Procedure = void (*)(void *object);
using ForwardedProcedure = void (*)(void *object, uint64_t second, uint64_t third, uint64_t fourth, uint64_t fifth,
                                    uint64_t sixth);

// Slot calls.
constexpr std::size_t at_0x0 = 0x0;
constexpr std::size_t at_0x8 = 0x8;
constexpr std::size_t at_0x58 = 0x58;

template <std::size_t ObjectAt>
struct ForwardingHolder {
    uint8_t unknown_0x0[ObjectAt];
    void *object;
};

template <>
struct ForwardingHolder<at_0x0> {
    void *object;
};

static_assert(offsetof(ForwardingHolder<at_0x8>, object) == 0x8);
static_assert(offsetof(ForwardingHolder<at_0x58>, object) == 0x58);

template <std::size_t ObjectAt>
void *held_object(void *holder)
{
    return static_cast<const ForwardingHolder<ObjectAt> *>(holder)->object;
}

constexpr std::size_t forwarded_slot_0x18 = 0x18;
constexpr std::size_t forwarded_slot_0x28 = 0x28;
constexpr std::size_t forwarded_slot_0x38 = 0x38;
constexpr std::size_t forwarded_slot_0x58 = 0x58;
constexpr std::size_t forwarded_slot_0x68 = 0x68;
constexpr std::size_t notify_slot_0x8 = 0x8;
constexpr std::size_t notify_slot_0x40 = 0x40;
constexpr std::size_t byte_slot_0x28 = 0x28;
constexpr std::size_t read_slot_0x18 = 0x18;
constexpr uint64_t forwarded_size = 0x10;
constexpr int32_t qword_bytes = 8;
constexpr int32_t dword_bytes = 4;
constexpr int32_t three_bytes = 3;
constexpr int32_t word_bytes = 2;

struct Remembering {
    uint8_t unknown_0x0[0x68];
    uint64_t value;
};
static_assert(offsetof(Remembering, value) == 0x68);

using ByteResult = uint8_t (*)(void *object);

struct BufferTarget {
    uint8_t unknown_0x0[0x10];
    void *buffer;
};
static_assert(offsetof(BufferTarget, buffer) == 0x10);

using StreamRead = int32_t (*)(void *stream, void *buffer, uint64_t size);

// Whether the stream read all SIZE bytes into the target's buffer.
bool reads_whole(const BufferTarget *target, void *stream, int32_t size)
{
    return virtual_function<read_slot_0x18, StreamRead>(stream)(stream, target->buffer, size) == size;
}

// Arrays and strings.
struct Entry24 {
    uint8_t unknown_0x0[0x10];
    bool flag;
    uint8_t unknown_0x11[0x7];
};
static_assert(sizeof(Entry24) == 0x18);
static_assert(offsetof(Entry24, flag) == 0x10);

struct EntryRange {
    uint8_t unknown_0x0[0x10];
    const Entry24 *begin;
    const Entry24 *end;
};
static_assert(offsetof(EntryRange, begin) == 0x10);
static_assert(offsetof(EntryRange, end) == 0x18);

struct Entry40 {
    uint8_t *data;
    uint8_t unknown_0x8[0x20];
};
static_assert(sizeof(Entry40) == 0x28);

struct Entry40Array {
    uint8_t unknown_0x0[0x8];
    const Entry40 *entries;
};
static_assert(offsetof(Entry40Array, entries) == 0x8);

constexpr std::size_t data_offset = 8;

struct Entry16 {
    uint8_t unknown_0x0[0xc];
    uint32_t value;
};
static_assert(sizeof(Entry16) == 0x10);

struct Entry16Table {
    uint8_t unknown_0x0[0x30];
    Entry16 entries[1];  // as many as the indexes reach
};
static_assert(offsetof(Entry16Table, entries) == 0x30);

struct Entry16Holder {
    uint8_t unknown_0x0[0x8];
    const Entry16Table *table;
};
static_assert(offsetof(Entry16Holder, table) == 0x8);

struct FlaggedEntries {
    uint8_t unknown_0x0[0x10];
    const Entry24 *entries;
};
static_assert(offsetof(FlaggedEntries, entries) == 0x10);

// A string whose characters sit in its own buffer while its capacity is below INLINE, and behind a
// pointer from INLINE on.
template <typename Character, std::size_t Inline>
struct InlineString {
    union {
        Character buffer[Inline];
        Character *pointer;
    } text;
    uint64_t length;
    uint64_t capacity;

    Character *characters()
    {
        if (Inline <= capacity)
            return text.pointer;
        return text.buffer;
    }
};
constexpr std::size_t wide_inline = 8;
constexpr std::size_t narrow_inline = 16;
using WideInlineString = InlineString<char16_t, wide_inline>;
using NarrowInlineString = InlineString<char, narrow_inline>;
static_assert(offsetof(WideInlineString, capacity) == 0x18);
static_assert(offsetof(NarrowInlineString, capacity) == 0x18);

struct WideStringAt0x50 {
    uint8_t unknown_0x0[0x50];
    WideInlineString string;
};
static_assert(offsetof(WideStringAt0x50, string) == 0x50);

struct WideStringAt0x38 {
    uint8_t unknown_0x0[0x38];
    WideInlineString string;
};
static_assert(offsetof(WideStringAt0x38, string) == 0x38);

struct NarrowStringAt0x20 {
    uint8_t unknown_0x0[0x20];
    NarrowInlineString string;
};
static_assert(offsetof(NarrowStringAt0x20, string) == 0x20);

struct WideText {
    uint8_t unknown_0x0[0x8];
    char16_t *characters;
    int32_t capacity;
};
static_assert(offsetof(WideText, characters) == 0x8);
static_assert(offsetof(WideText, capacity) == 0x10);

struct WordCursor {
    char16_t *at;
    char16_t *start;
};
static_assert(offsetof(WordCursor, start) == 0x8);

struct AlignedPosition {
    uint8_t unknown_0x0[0x10];
    uint64_t position;
};
static_assert(offsetof(AlignedPosition, position) == 0x10);

constexpr uint64_t header_bytes = 0x10;
constexpr uint64_t position_alignment = 4;

// Flags and values.
constexpr unsigned five_bits = 5;
constexpr unsigned two_bits = 2;

struct FlagBits8 {
    uint8_t unknown_0x0[0x8];
    uint8_t low : five_bits;
    uint8_t first : 1;
    uint8_t second : 1;
};

struct TwoFlags8 {
    uint8_t unknown_0x0[0x8];
    uint8_t first : 1;
    uint8_t second : 1;
};

struct Marked0x18 {
    uint8_t unknown_0x0[0x18];
    uint8_t low : two_bits;
    uint8_t marked : 1;
};

struct Flag0x18 {
    uint8_t unknown_0x0[0x18];
    uint8_t flag : 1;
};

struct IdleState {
    uint8_t unknown_0x0[0x10];
    void *first;
    uint8_t unknown_0x18[0x28];
    void *second;
    uint8_t unknown_0x48[0x178];
    uint32_t pending;
};
static_assert(offsetof(IdleState, first) == 0x10);
static_assert(offsetof(IdleState, second) == 0x40);
static_assert(offsetof(IdleState, pending) == 0x1c0);

constexpr uint32_t most_pending = 1;

constexpr uint64_t state_3 = 3;
constexpr uint64_t state_2 = 2;

constexpr uint64_t mark_bits = 0xffffffff80000000u;

struct Located {
    uint8_t unknown_0x0[0x7];
    uint8_t present;
    uint8_t unknown_0x8[0x10];
    uint32_t offset;
};
static_assert(offsetof(Located, present) == 0x7);
static_assert(offsetof(Located, offset) == 0x18);

struct TakenValue {
    uint8_t unknown_0x0[0x40];
    uint64_t value;
};
static_assert(offsetof(TakenValue, value) == 0x40);

struct FarFlag {
    uint8_t unknown_0x0[0xa1c];
    uint8_t flag;
};
static_assert(offsetof(FarFlag, flag) == 0xa1c);

struct FarFlagHolder {
    uint8_t unknown_0x0[0x8];
    FarFlag *object;
};
static_assert(offsetof(FarFlagHolder, object) == 0x8);

struct StateRecord {
    uint8_t unknown_0x0[0x1c0];
    uint64_t state;
};
static_assert(offsetof(StateRecord, state) == 0x1c0);

struct StateHolder {
    uint8_t unknown_0x0[0x8];
    StateRecord *record;
    uint64_t state;
};
static_assert(offsetof(StateHolder, record) == 0x8);
static_assert(offsetof(StateHolder, state) == 0x10);

struct Referenced {
    uint8_t unknown_0x0[0x8];
    int32_t references;
};
static_assert(offsetof(Referenced, references) == 0x8);

struct ValuePair {
    uint8_t unknown_0x0[0x40];
    uint64_t first;
    uint8_t unknown_0x48[0x8];
    uint64_t second;
};
static_assert(offsetof(ValuePair, first) == 0x40);
static_assert(offsetof(ValuePair, second) == 0x50);

struct Counted0x50 {
    uint8_t unknown_0x0[0x50];
    int32_t count;
};
static_assert(offsetof(Counted0x50, count) == 0x50);

struct Counted0x50Holder {
    uint8_t unknown_0x0[0x8];
    const Counted0x50 *object;
};
static_assert(offsetof(Counted0x50Holder, object) == 0x8);

struct PartHeader {
    uint8_t unknown_0x0[0x1e];
    uint16_t offset;
};
static_assert(offsetof(PartHeader, offset) == 0x1e);

struct PartView {
    uint8_t *at;
    const PartHeader *header;
};
static_assert(offsetof(PartView, header) == 0x8);

constexpr std::size_t vector_floats = 4;

struct Floats4 {
    float values[vector_floats];
};

struct VectorSource {
    uint8_t unknown_0x0[0x10];
    Floats4 value;
};
static_assert(offsetof(VectorSource, value) == 0x10);

constexpr int32_t special_mode = 1;
constexpr int32_t special_value = 3;
constexpr int32_t usual_value = 1;

}  // namespace

// Slot calls.
// The forwarders take their holder as void * so that the forwarded call has its own signature (musttail).
extern "C" void bb_leaf_forwards_to_slot_0x28_of_object_at_8_when_set(void *holder, uint64_t second, uint64_t third,
                                                                     uint64_t fourth, uint64_t fifth, uint64_t sixth)
{
    void *object = held_object<at_0x8>(holder);
    if (!object)
        return;
    BB_TAIL_CALL return virtual_function<forwarded_slot_0x28, ForwardedProcedure>(object)(object, second, third, fourth,
                                                                                         fifth, sixth);
}

extern "C" void bb_leaf_forwards_to_slot_0x18_of_object_at_8_when_set(void *holder, uint64_t second, uint64_t third,
                                                                     uint64_t fourth, uint64_t fifth, uint64_t sixth)
{
    void *object = held_object<at_0x8>(holder);
    if (!object)
        return;
    BB_TAIL_CALL return virtual_function<forwarded_slot_0x18, ForwardedProcedure>(object)(object, second, third, fourth,
                                                                                         fifth, sixth);
}

extern "C" void bb_leaf_forwards_to_slot_0x38_of_object_at_0_when_set(void *holder, uint64_t second, uint64_t third,
                                                                     uint64_t fourth, uint64_t fifth, uint64_t sixth)
{
    void *object = held_object<at_0x0>(holder);
    if (!object)
        return;
    BB_TAIL_CALL return virtual_function<forwarded_slot_0x38, ForwardedProcedure>(object)(object, second, third, fourth,
                                                                                         fifth, sixth);
}

extern "C" uint64_t bb_leaf_forwards_to_slot_0x68_with_fourth_0x10(void *object, uint64_t second, uint64_t third,
                                                                  uint64_t, uint64_t fifth, uint64_t sixth)
{
    BB_TAIL_CALL return virtual_function<forwarded_slot_0x68>(object)(object, second, third, forwarded_size, fifth,
                                                                      sixth);
}

extern "C" uint64_t bb_leaf_forwards_to_slot_0x58_with_third_0x10(void *object, uint64_t second, uint64_t,
                                                                 uint64_t fourth, uint64_t fifth, uint64_t sixth)
{
    BB_TAIL_CALL return virtual_function<forwarded_slot_0x58>(object)(object, second, forwarded_size, fourth, fifth,
                                                                      sixth);
}

extern "C" uint64_t bb_leaf_sets_qword_0x68_then_forwards_to_slot_0x18_with_zero(void *object, uint64_t value,
                                                                                 uint64_t third, uint64_t fourth,
                                                                                 uint64_t fifth, uint64_t sixth)
{
    static_cast<Remembering *>(object)->value = value;
    BB_TAIL_CALL return virtual_function<forwarded_slot_0x18>(object)(object, 0, third, fourth, fifth, sixth);
}

extern "C" void bb_leaf_calls_slot_0x40_of_object_at_0x58_when_set(void *holder)
{
    void *object = held_object<at_0x58>(holder);
    if (object)
        virtual_function<notify_slot_0x40, Procedure>(object)(object);
}

extern "C" void bb_leaf_calls_slot_8_of_object_at_0_when_set(void *holder)
{
    void *object = held_object<at_0x0>(holder);
    if (object)
        virtual_function<notify_slot_0x8, Procedure>(object)(object);
}

extern "C" uint32_t bb_leaf_byte_result_of_slot_0x28(void *object)
{
    return virtual_function<byte_slot_0x28, ByteResult>(object)(object);
}

extern "C" bool bb_leaf_true_when_slot_0x18_of_second_reads_8_bytes_into_buffer_at_0x10(const BufferTarget *target,
                                                                                       void *stream)
{
    return reads_whole(target, stream, qword_bytes);
}

extern "C" bool bb_leaf_true_when_slot_0x18_of_second_reads_4_bytes_into_buffer_at_0x10(const BufferTarget *target,
                                                                                       void *stream)
{
    return reads_whole(target, stream, dword_bytes);
}

extern "C" bool bb_leaf_true_when_slot_0x18_of_second_reads_3_bytes_into_buffer_at_0x10(const BufferTarget *target,
                                                                                       void *stream)
{
    return reads_whole(target, stream, three_bytes);
}

extern "C" bool bb_leaf_true_when_slot_0x18_of_second_reads_2_bytes_into_buffer_at_0x10(const BufferTarget *target,
                                                                                       void *stream)
{
    return reads_whole(target, stream, word_bytes);
}

// Arrays and strings.
extern "C" uint32_t bb_leaf_count_of_24_byte_entries_from_0x10_to_0x18(const EntryRange *range)
{
    // The count is kept as 32 bits, as the original's (it divides the byte distance in a 32-bit register).
    return static_cast<uint32_t>(range->end - range->begin);
}

extern "C" uint8_t *bb_leaf_pointer_at_40_byte_entry_of_array_at_8_plus_8(const Entry40Array *array, uint32_t index)
{
    // The pointer the entry holds, moved 8 bytes on.
    return array->entries[index].data + data_offset;
}

extern "C" uint32_t *bb_leaf_dword_0xc_of_16_byte_entry_at_0x30_of_object_at_8_or_zero(uint32_t *out,
                                                                                     const Entry16Holder *holder,
                                                                                     uint32_t index)
{
    // Zero is stored before the table pointer is read, as the original does: when the output overlaps
    // that pointer, the table is read after the zero is stored.
    *out = 0;
    if (holder->table)
        *out = holder->table->entries[index].value;
    return out;
}

extern "C" bool bb_leaf_bool_at_0x10_of_24_byte_entry_at_0x10_by_signed_index(const FlaggedEntries *object,
                                                                             int32_t index)
{
    return object->entries[index].flag;
}

extern "C" char16_t *bb_leaf_wide_text_of_string_at_0x50_by_capacity_at_0x68(WideStringAt0x50 *holder)
{
    return holder->string.characters();
}

extern "C" char16_t *bb_leaf_wide_text_of_string_at_0x38_by_capacity_at_0x50(WideStringAt0x38 *holder)
{
    return holder->string.characters();
}

extern "C" char *bb_leaf_text_of_string_at_0x20_by_capacity_at_0x38(NarrowStringAt0x20 *holder)
{
    return holder->string.characters();
}

extern "C" WideText *bb_leaf_terminates_wide_text_at_8_at_count_below_capacity_at_0x10(WideText *text, int32_t count)
{
    int32_t capacity = text->capacity;
    if (capacity > 0) {
        int32_t end = capacity - 1;
        // Clamped from above only, as the original does: a negative count writes before the characters.
        if (end > count)
            end = count;
        text->characters[end] = 0;
    }
    return text;
}

extern "C" void bb_leaf_steps_word_cursor_at_0_back_when_above_start_at_8(WordCursor *cursor)
{
    if (cursor->at > cursor->start)
        cursor->at -= 1;
}

extern "C" void bb_leaf_aligns_qword_0x10_past_16_byte_header_to_4(AlignedPosition *object)
{
    object->position = (object->position + header_bytes + position_alignment - 1) & ~(position_alignment - 1);
}

// Flags and values.
extern "C" bool bb_leaf_bit_5_or_6_of_byte_8(const FlagBits8 *object)
{
    return object->first || object->second;
}

extern "C" bool bb_leaf_bit_1_of_byte_8_unless_bit_0(const TwoFlags8 *object)
{
    if (object->first)
        return false;
    return object->second;
}

// The first argument is the original's too, and it never reads it.
extern "C" bool bb_leaf_true_without_second_or_without_bit_2_of_byte_0x18(void *, const Marked0x18 *object)
{
    return !object || !object->marked;
}

// The first argument is the original's too, and it never reads it.
extern "C" bool bb_leaf_bit_0_of_byte_0x18_of_second_or_false(void *, const Flag0x18 *object)
{
    return object ? object->flag : false;
}

extern "C" bool bb_leaf_true_when_dword_0x1c0_at_most_1_and_qwords_0x40_and_0x10_clear(const IdleState *state)
{
    if (state->pending > most_pending)
        return false;
    if (state->second)
        return false;
    return state->first == nullptr;
}

// The first and second arguments are the original's too, and it never reads them.
extern "C" int32_t bb_leaf_true_when_dword_0x50_of_object_at_8_of_third_not_positive(void *, void *,
                                                                                    const Counted0x50Holder *holder)
{
    // Gives the test as a whole 32-bit 0 or 1, as the original does (setle, then movzx eax).
    return holder->object->count <= 0;
}

// The second argument is the original's too, and it never reads it.
extern "C" int32_t *bb_leaf_stores_3_when_third_is_1_else_1(int32_t *out, void *, int32_t mode)
{
    *out = mode == special_mode ? special_value : usual_value;
    return out;
}

extern "C" uint64_t bb_leaf_offset_from_base_at_0_with_high_bits_set_when_flag(const uint64_t *base, uint64_t address,
                                                                              uint8_t flag)
{
    uint64_t offset = address - *base;
    return flag ? offset | mark_bits : offset;
}

extern "C" uint8_t *bb_leaf_address_at_offset_0x18_of_object_at_0_when_byte_7_set(Located *const *holder)
{
    Located *object = *holder;
    if (!object->present)
        return nullptr;
    // The object stores the distance from its own start in bytes.
    return reinterpret_cast<uint8_t *>(object) + object->offset;
}

extern "C" void bb_leaf_points_at_offset_0x1e_of_third_from_second(PartView *view, uint8_t *base,
                                                                  const PartHeader *header)
{
    // The header holds a byte distance from the base.
    view->at = base + header->offset;
    view->header = header;
}

// The second argument is the original's too, and it never reads it.
extern "C" bool bb_leaf_copies_qword_of_third_to_0x40_when_set(TakenValue *object, void *, const uint64_t *source)
{
    if (!source)
        return false;
    object->value = *source;
    return true;
}

// The first argument is the original's too, and it never reads it.
extern "C" int32_t bb_leaf_clears_byte_0xa1c_of_object_at_8_of_second_and_gives_1(void *, const FarFlagHolder *holder)
{
    holder->object->flag = 0;
    return 1;
}

extern "C" void bb_leaf_sets_qword_0x1c0_of_object_at_8_to_3(const StateHolder *holder)
{
    holder->record->state = state_3;
}

extern "C" void bb_leaf_sets_qword_0x1c0_of_object_at_8_to_2(const StateHolder *holder)
{
    holder->record->state = state_2;
}

extern "C" void bb_leaf_copies_qword_0x10_to_0x1c0_of_object_at_8(const StateHolder *holder)
{
    holder->record->state = holder->state;
}

extern "C" void bb_leaf_copies_referenced_pointer_counting_reference_at_8(Referenced **target,
                                                                         Referenced *const *source)
{
    Referenced *object = *source;
    *target = object;
    if (object)
        __atomic_fetch_add(&object->references, 1, __ATOMIC_SEQ_CST);
}

extern "C" void bb_leaf_copies_qwords_0x40_and_0x50_to_second_and_third(const ValuePair *object, uint64_t *first,
                                                                       uint64_t *second)
{
    *first = object->first;
    *second = object->second;
}

extern "C" Floats4 *bb_leaf_copies_vector_at_0x10_of_second_to_first(Floats4 *out, const VectorSource *object)
{
    *out = object->value;
    return out;
}
