// SPDX-License-Identifier: GPL-2.0-or-later
// Engine: keyed table writers. A keyed table holds a pointer to its keys (32-bit words, one per
// key), a pointer to its values and the key count. Before a table is written out, a writer turns
// both pointers into offsets from its base, records where each pointer sits in its relocation list,
// and, when it writes the other byte order, reverses every word: the two offsets (as 64-bit words),
// the keys, the values and the count. There are 3 * count or 3 * count + 2 values in some tables,
// which suggests curves with tangents, but what the tables hold is not established. One family per
// value layout (serializes_keyed_table_of_*.cpp), several copies each, one per table class.
//
// The order of the reads is the game's: the keys loop reads the count again after every key (a
// key may share memory with it), the values loop takes the count once, before the values pointer
// is relocated, and the byte-order flag is read again for every key and value.
#pragma once

#include <cstddef>
#include <cstdint>
#include <cstring>

namespace engine::keyed_tables {

struct OffsetWriter {
    uint8_t swap_bytes;  // nonzero: reverse the byte order of everything written
    uint8_t unknown_0x01[0x7];
    char *base;
    uint64_t *relocations;  // offsets from the base of each pointer turned into an offset
    uint32_t relocation_count;
};
static_assert(offsetof(OffsetWriter, base) == 0x8 && offsetof(OffsetWriter, relocations) == 0x10);
static_assert(offsetof(OffsetWriter, relocation_count) == 0x18);

template <class Value> struct KeyedTable {
    uint8_t unknown_0x00[0x8];
    uint32_t *keys;
    Value *values;
    int32_t key_count;
};
static_assert(offsetof(KeyedTable<uint32_t>, keys) == 0x8 && offsetof(KeyedTable<uint32_t>, values) == 0x10);
static_assert(offsetof(KeyedTable<uint32_t>, key_count) == 0x18);

struct WordRecord {
    uint32_t word;
};

constexpr int quad_record_words = 4;
constexpr int octet_record_words = 8;

struct QuadRecord {
    uint32_t words[quad_record_words];
};

struct OctetRecord {
    uint32_t words[octet_record_words];
};

inline void reverse_word(void *word)
{
    uint32_t value;
    std::memcpy(&value, word, sizeof value);
    value = __builtin_bswap32(value);
    std::memcpy(word, &value, sizeof value);
}

inline void reverse_quad_word(void *quad_word)
{
    uint64_t value;
    std::memcpy(&value, quad_word, sizeof value);
    value = __builtin_bswap64(value);
    std::memcpy(quad_word, &value, sizeof value);
}

inline void swap_word(OffsetWriter *writer, void *word)
{
    if (writer->swap_bytes)
        reverse_word(word);
}

// Turns the pointer at FIELD into an offset from the writer's base and records FIELD's own offset.
template <class T> void relocate(OffsetWriter *writer, T **field)
{
    char *const base = writer->base;
    const uint64_t field_offset = static_cast<uint64_t>(reinterpret_cast<char *>(field) - base);
    *field = reinterpret_cast<T *>(reinterpret_cast<char *>(*field) - base);
    writer->relocations[writer->relocation_count++] = field_offset;
    if (writer->swap_bytes)
        reverse_quad_word(field);
}

// A bare word checks the flag itself; a record checks it once and reverses all its words.
inline void swap_value(OffsetWriter *writer, uint32_t *value)
{
    swap_word(writer, value);
}

inline void swap_value(OffsetWriter *writer, WordRecord *record)
{
    if (writer->swap_bytes)
        reverse_word(&record->word);
}

template <class Record> void swap_value(OffsetWriter *writer, Record *record)
{
    if (!writer->swap_bytes)
        return;
    for (uint32_t &word : record->words)
        reverse_word(&word);
}

// Always true.
template <class Value>
bool write_keyed_table(OffsetWriter *writer, KeyedTable<Value> *table, uint32_t values_per_key, uint32_t extra_values)
{
    uint32_t *keys = table->keys;
    if (keys)
        relocate(writer, &table->keys);
    for (int i = 0; i < table->key_count; ++i)
        swap_word(writer, &keys[i]);
    // Wrapping 32-bit arithmetic, as in the game (a negative count gives no values).
    const int value_count = static_cast<int>(static_cast<uint32_t>(table->key_count) * values_per_key + extra_values);
    Value *values = table->values;
    if (values)
        relocate(writer, &table->values);
    for (int i = 0; i < value_count; ++i)
        swap_value(writer, &values[i]);
    swap_word(writer, &table->key_count);
    return true;
}

}  // namespace engine::keyed_tables
