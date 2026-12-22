// SPDX-License-Identifier: GPL-2.0-or-later
// The family serializes_keyed_table_of_word_records_x3 (symbols/families.csv): a keyed table writer
// (keyed_table_writer.h) whose values are one-word records, three per key, one copy per table class.
#include "keyed_table_writer.h"

using namespace engine::keyed_tables;

constexpr uint32_t values_per_key = 3;
constexpr uint32_t extra_values = 0;

extern "C" bool bb_engine_serializes_keyed_table_of_word_records_x3([[maybe_unused]] void *self, OffsetWriter *writer, KeyedTable<WordRecord> *table)
{
    return write_keyed_table(writer, table, values_per_key, extra_values);
}
