// SPDX-License-Identifier: GPL-2.0-or-later
// Stream reads (symbols/families.csv): reads_byte_, reads_word_, reads_dword_ and
// reads_qword_from_stream_source. Each clears the reader's error flag, reads one value of its
// width from the source object the reader holds (a virtual call: slot 0x58, 0x60, 0x68 or 0x70
// of the source, one per width), stores it through the second argument, moves the reader's
// position on by the value's size, and returns true.
#include <cstddef>
#include <cstdint>

#include "virtual_call.h"

namespace {

struct StreamReader {
    uint8_t unknown_0x0[0x10];
    void *source;
    uint32_t position;
    uint8_t unknown_0x1c[0x3c];
    bool failed;
};
static_assert(offsetof(StreamReader, source) == 0x10);
static_assert(offsetof(StreamReader, position) == 0x18);
static_assert(offsetof(StreamReader, failed) == 0x58);

constexpr std::size_t read_byte_slot = 0x58;
constexpr std::size_t read_word_slot = 0x60;
constexpr std::size_t read_dword_slot = 0x68;
constexpr std::size_t read_qword_slot = 0x70;

template <std::size_t ReadSlot, typename Value>
bool read_from_source(StreamReader *reader, Value *value)
{
    using ReadMethod = Value (*)(void *source);
    reader->failed = false;
    *value = virtual_function<ReadSlot, ReadMethod>(reader->source)(reader->source);
    reader->position += sizeof(Value);
    return true;
}

} // namespace

extern "C" bool bb_leaf_reads_byte_from_stream_source(StreamReader *reader, uint8_t *value)
{
    return read_from_source<read_byte_slot>(reader, value);
}

extern "C" bool bb_leaf_reads_word_from_stream_source(StreamReader *reader, uint16_t *value)
{
    return read_from_source<read_word_slot>(reader, value);
}

extern "C" bool bb_leaf_reads_dword_from_stream_source(StreamReader *reader, uint32_t *value)
{
    return read_from_source<read_dword_slot>(reader, value);
}

extern "C" bool bb_leaf_reads_qword_from_stream_source(StreamReader *reader, uint64_t *value)
{
    return read_from_source<read_qword_slot>(reader, value);
}
