// SPDX-License-Identifier: GPL-2.0-or-later
// Fixed-layout leaf families (symbols/families.csv): every member of each is the same bytes.
//
// Calls through virtual tables: the calls_* families call one or two slots of an object, of a part
// embedded in it or of an object it holds, some only while a flag allows it;
// float_of_word_at_0x118_of_object_at_8_of_slot_0x168_result_or_zero and
// slot_0x48_of_object_at_0x28_plus_4_unless_zero_or_8_without_object turn what a slot gives into a
// value; stores_slot_0x20_result_at_least_zero_at_0xa8_and_tests_third keeps a count a slot gives;
// clears_byte_0x1a_calls_slot_0x30_and_copies_the_byte hands out a byte the call may set.
//
// Readers: the reads_*_through_slot_* families read a float, a double or a bool from a source
// object and move a position past it; the true_when_slot_0x18_of_second_reads_* families ask a
// stream to read into a buffer and check it read all of it.
//
// Others: packs_four_3_bit_fields_into_low_12_bits_of_dword_at_0xc packs four small fields;
// calls_method_at_0x18_on_object_at_0x10_with_bool calls a bound pointer to member function;
// index_of_byte_from_start_in_text_at_8_or_minus_one searches a text for a byte.
//
// The structs below are only what each family touches; the names come from how the values are
// used here, and what the objects are is not traced.
#include <cstddef>
#include <cstdint>

#include "member_function.h"
#include "virtual_call.h"

namespace {

// Holders: the object a family works on, ObjectAt bytes into the first argument.
template <std::size_t ObjectAt>
struct Holder {
    uint8_t unknown_0x0[ObjectAt];
    void *object;
};

constexpr std::size_t at_0x8 = 0x8;
constexpr std::size_t at_0x28 = 0x28;
static_assert(offsetof(Holder<at_0x8>, object) == 0x8);
static_assert(offsetof(Holder<at_0x28>, object) == 0x28);

using Procedure = void (*)(void *object);

// Calls through virtual tables.
struct NotifiedHolder {
    void *virtual_table;
    uint8_t unknown_0x8[0x8];
    void *held;
    uint8_t unknown_0x18[0x8];
    void *last;
};
static_assert(offsetof(NotifiedHolder, held) == 0x10);
static_assert(offsetof(NotifiedHolder, last) == 0x20);

constexpr std::size_t notify_slot_0x10 = 0x10;
constexpr std::size_t release_slot_0x20 = 0x20;

struct BusyObject {
    void *virtual_table;
    uint8_t unknown_0x8[0x400];
    uint8_t busy;   // a byte flag: any nonzero value is busy
};
static_assert(offsetof(BusyObject, busy) == 0x408);

// The part is an object of its own (its own virtual table) embedded at 0x50.
struct BusyOwner {
    uint8_t unknown_0x0[0x50];
    void *part_virtual_table;
    uint8_t unknown_0x58[0x400];
    uint8_t busy;   // a byte flag: any nonzero value is busy
};
static_assert(offsetof(BusyOwner, part_virtual_table) == 0x50);
static_assert(offsetof(BusyOwner, busy) == 0x458);

constexpr std::size_t run_slot_0xa8 = 0xa8;

struct Measured {
    uint8_t unknown_0x0[0x118];
    int16_t value;
};
static_assert(offsetof(Measured, value) == 0x118);

struct MeasuredHolder {
    uint8_t unknown_0x0[0x8];
    const Measured *object;
};
static_assert(offsetof(MeasuredHolder, object) == 0x8);

using HolderMethod = const MeasuredHolder *(*)(void *source);
constexpr std::size_t holder_slot_0x168 = 0x168;

struct CountingObject {
    void *virtual_table;
    uint8_t unknown_0x8[0xa0];
    int32_t count;
};
static_assert(offsetof(CountingObject, count) == 0xa8);

using CountMethod = int32_t (*)(void *object);
constexpr std::size_t count_slot_0x20 = 0x20;

struct StartedObject {
    void *virtual_table;
    uint8_t unknown_0x8[0xe8];
    bool started;
};
static_assert(offsetof(StartedObject, started) == 0xf0);

using SetUpMethod = void (*)(void *object, int32_t value);
constexpr std::size_t set_up_slot_0x28 = 0x28;
constexpr std::size_t run_slot_0x38 = 0x38;
constexpr int32_t set_up_value = 42;

struct SwitchedObject {
    uint8_t unknown_0x0[0xd30];
    void *part_virtual_table;
    uint8_t unknown_0xd38[0x1e8];
    uint8_t active;   // a byte flag: any nonzero value is active
};
static_assert(offsetof(SwitchedObject, part_virtual_table) == 0xd30);
static_assert(offsetof(SwitchedObject, active) == 0xf20);

using SwitchMethod = void (*)(void *part, bool on);
constexpr std::size_t switch_slot_0x8 = 0x8;

constexpr std::size_t prepare_slot_0x20 = 0x20;
constexpr std::size_t finish_slot_0x18 = 0x18;

struct ResultingObject {
    void *virtual_table;
    uint8_t unknown_0x8[0x12];
    uint8_t result;
};
static_assert(offsetof(ResultingObject, result) == 0x1a);

using ResultMethod = uint64_t (*)(void *object, uint64_t value);
constexpr std::size_t result_slot_0x30 = 0x30;

using SizeMethod = int32_t (*)(void *object);
constexpr std::size_t size_slot_0x48 = 0x48;
constexpr int32_t size_header = 4;
constexpr int32_t absent_size = 8;

// Readers.
struct ValueReader {
    uint8_t unknown_0x0[0x10];
    void *source;
    uint32_t position;
    uint8_t unknown_0x1c[0x3c];
    bool failed;
};
static_assert(offsetof(ValueReader, source) == 0x10);
static_assert(offsetof(ValueReader, position) == 0x18);
static_assert(offsetof(ValueReader, failed) == 0x58);

using FloatRead = float (*)(void *source);
using DoubleRead = double (*)(void *source);
using ByteRead = uint8_t (*)(void *source);
constexpr std::size_t float_slot_0x78 = 0x78;
constexpr std::size_t double_slot_0x80 = 0x80;
constexpr std::size_t byte_slot_0x58 = 0x58;

// Reads a Value through slot SlotOffset of the reader's source, then moves the position past it.
template <std::size_t SlotOffset, typename Read, typename Value>
bool read_value(ValueReader *reader, Value *value)
{
    reader->failed = false;
    void *source = reader->source;
    *value = virtual_function<SlotOffset, Read>(source)(source);
    reader->position += sizeof(Value);
    return true;
}

struct ByteTarget {
    uint8_t unknown_0x0[0x10];
    uint8_t value;
};
static_assert(offsetof(ByteTarget, value) == 0x10);

struct BufferTarget {
    uint8_t unknown_0x0[0x10];
    void *buffer;
};
static_assert(offsetof(BufferTarget, buffer) == 0x10);

using StreamRead = int32_t (*)(void *stream, void *buffer, uint64_t size);
constexpr std::size_t read_slot_0x18 = 0x18;
constexpr int32_t buffer_size = 0x10;

// Whether the stream read all SIZE bytes into the buffer.
bool reads_whole(void *stream, void *buffer, int32_t size)
{
    return virtual_function<read_slot_0x18, StreamRead>(stream)(stream, buffer, size) == size;
}

// Others.
struct PackedFields {
    uint8_t unknown_0x0[0xc];
    uint32_t bits;
};
static_assert(offsetof(PackedFields, bits) == 0xc);

// Four 3-bit fields at bits 0, 3, 6 and 9; the 20 bits above them are kept.
constexpr uint32_t field_mask = 7;
constexpr unsigned second_field_shift = 3;
constexpr unsigned third_field_shift = 6;
constexpr unsigned fourth_field_shift = 9;
constexpr uint32_t kept_bits = 0xfffff000;

// Bound methods: the method takes its object and a bool.
using BoolCall = void (*)(void *object, bool value);

struct BoolMethodBinding {
    uint8_t unknown_0x0[0x10];
    void *target;
    MemberFunctionPointer method;
};
static_assert(offsetof(BoolMethodBinding, target) == 0x10);
static_assert(offsetof(BoolMethodBinding, method) == 0x18);

struct CountedText {
    uint8_t unknown_0x0[0x8];
    const char *bytes;
    uint32_t unknown_0x10;
    int32_t length;
};
static_assert(offsetof(CountedText, bytes) == 0x8);
static_assert(offsetof(CountedText, length) == 0x14);

constexpr int32_t not_found = -1;

}  // namespace

extern "C" void bb_leaf_calls_slot_0x10_then_slot_0x20_of_object_at_0x10_and_clears_0x20(NotifiedHolder *object)
{
    virtual_function<notify_slot_0x10, Procedure>(object)(object);
    void *held = object->held;
    if (held)
        virtual_function<release_slot_0x20, Procedure>(held)(held);
    object->last = nullptr;
}

extern "C" void bb_leaf_packs_four_3_bit_fields_into_low_12_bits_of_dword_at_0xc(PackedFields *object, uint32_t first,
                                                                                 uint32_t second, uint32_t third,
                                                                                 uint32_t fourth)
{
    object->bits = (object->bits & kept_bits) | (first & field_mask) | (second & field_mask) << second_field_shift
                   | (third & field_mask) << third_field_shift | (fourth & field_mask) << fourth_field_shift;
}

// The call may set the flag again; it is cleared after it.
extern "C" void bb_leaf_calls_slot_0xa8_unless_byte_at_0x408_then_clears_it(BusyObject *object)
{
    if (object->busy != 0)
        return;
    virtual_function<run_slot_0xa8, Procedure>(object)(object);
    object->busy = 0;
}

extern "C" void bb_leaf_calls_slot_0xa8_of_part_at_0x50_unless_byte_at_0x458_then_clears_it(BusyOwner *object)
{
    if (object->busy != 0)
        return;
    // The part is both where the method is looked up and the object the method gets.
    void *part = &object->part_virtual_table;
    virtual_function<run_slot_0xa8, Procedure>(part)(part);
    object->busy = 0;
}

extern "C" float bb_leaf_float_of_word_at_0x118_of_object_at_8_of_slot_0x168_result_or_zero(void *source)
{
    const Measured *object = virtual_function<holder_slot_0x168, HolderMethod>(source)(source)->object;
    return object ? object->value : 0.0f;
}

extern "C" bool bb_leaf_reads_float_through_slot_0x78_of_source_at_0x10_advancing_0x18_by_4(ValueReader *reader, float *value)
{
    return read_value<float_slot_0x78, FloatRead>(reader, value);
}

extern "C" bool bb_leaf_reads_double_through_slot_0x80_of_source_at_0x10_advancing_0x18_by_8(ValueReader *reader,
                                                                                            double *value)
{
    return read_value<double_slot_0x80, DoubleRead>(reader, value);
}

extern "C" bool bb_leaf_stores_slot_0x20_result_at_least_zero_at_0xa8_and_tests_third(CountingObject *object, void *,
                                                                                     int64_t expected)
{
    int32_t count = virtual_function<count_slot_0x20, CountMethod>(object)(object);
    if (count < 0)
        count = 0;
    object->count = count;
    // Only the low 32 bits of the third argument are compared, as the game does: an expected value
    // with other bits above them still counts as equal (a recorded case passes 0xdead'0000'0000'0005).
    return count == static_cast<int32_t>(expected);
}

extern "C" void bb_leaf_sets_byte_0xf0_then_calls_slot_0x28_with_42_and_slot_0x38(StartedObject *object)
{
    object->started = true;
    virtual_function<set_up_slot_0x28, SetUpMethod>(object)(object, set_up_value);
    virtual_function<run_slot_0x38, Procedure>(object)(object);
}

// Unlike the float and double readers, this one leaves the failed flag alone.
extern "C" bool bb_leaf_reads_bool_through_slot_0x58_of_source_at_0x10_advancing_0x18_by_1(ValueReader *reader, bool *value)
{
    void *source = reader->source;
    *value = virtual_function<byte_slot_0x58, ByteRead>(source)(source) != 0;
    reader->position += sizeof(bool);
    return true;
}

namespace {

void switch_part(const Holder<at_0x8> *holder, bool on)
{
    SwitchedObject *object = static_cast<SwitchedObject *>(holder->object);
    if (object->active == 0)
        return;
    // The part is both where the method is looked up and the object the method gets.
    void *part = &object->part_virtual_table;
    virtual_function<switch_slot_0x8, SwitchMethod>(part)(part, on);
}

}  // namespace

extern "C" void bb_leaf_calls_slot_8_of_part_at_0xd30_with_1_when_byte_0xf20_set(const Holder<at_0x8> *holder)
{
    switch_part(holder, true);
}

extern "C" void bb_leaf_calls_slot_8_of_part_at_0xd30_with_0_when_byte_0xf20_set(const Holder<at_0x8> *holder)
{
    switch_part(holder, false);
}

// The first call may replace the held object, so it is read again for the second.
extern "C" void bb_leaf_calls_slots_0x20_and_0x18_of_object_at_8(const Holder<at_0x8> *holder)
{
    virtual_function<prepare_slot_0x20, Procedure>(holder->object)(holder->object);
    virtual_function<finish_slot_0x18, Procedure>(holder->object)(holder->object);
}

extern "C" uint64_t bb_leaf_clears_byte_0x1a_calls_slot_0x30_and_copies_the_byte(ResultingObject *object, uint64_t value,
                                                                                 uint8_t *result)
{
    object->result = 0;
    const uint64_t called = virtual_function<result_slot_0x30, ResultMethod>(object)(object, value);
    *result = object->result;
    return called;
}

extern "C" void bb_leaf_calls_method_at_0x18_on_object_at_0x10_with_bool(const BoolMethodBinding *binding, bool value)
{
    const Bound<BoolCall> method = bind<BoolCall>(binding->target, binding->method);
    method.function(method.target, value);
}

extern "C" bool bb_leaf_true_when_slot_0x18_of_second_reads_1_byte_into_0x10(ByteTarget *target, void *stream)
{
    return reads_whole(stream, &target->value, sizeof target->value);
}

extern "C" bool bb_leaf_true_when_slot_0x18_of_second_reads_0x10_bytes_into_buffer_at_0x10(BufferTarget *target,
                                                                                          void *stream)
{
    return reads_whole(stream, target->buffer, buffer_size);
}

extern "C" int32_t bb_leaf_slot_0x48_of_object_at_0x28_plus_4_unless_zero_or_8_without_object(const Holder<at_0x28> *holder)
{
    void *object = holder->object;
    if (!object)
        return absent_size;
    const int32_t size = virtual_function<size_slot_0x48, SizeMethod>(object)(object);
    if (!size)
        return 0;
    // The header is added as 32 bits that wrap, as the original's lea does.
    return static_cast<int32_t>(static_cast<uint32_t>(size) + size_header);
}

// The search stops at the length, not at a zero byte; the index is the 32-bit distance from the text.
extern "C" int32_t bb_leaf_index_of_byte_from_start_in_text_at_8_or_minus_one(const CountedText *text, char wanted,
                                                                             int32_t start)
{
    const char *bytes = text->bytes;
    // The index is 64 bits, as the original's (it sign-extends the start and the length): from a
    // start past the length it counts on without overflowing, where a 32-bit index would overflow,
    // which C++ leaves undefined.
    for (int64_t index = start; index != text->length; ++index)
        if (bytes[index] == wanted)
            return static_cast<int32_t>(index);
    return not_found;
}
