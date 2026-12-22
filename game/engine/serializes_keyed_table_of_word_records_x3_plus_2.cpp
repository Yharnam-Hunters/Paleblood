// SPDX-License-Identifier: GPL-2.0-or-later
// The family serializes_keyed_table_of_word_records_x3_plus_2 (symbols/families.csv): a keyed table writer
// (keyed_table_writer.h) whose values are one-word records, three per key and two more, one copy per table class.
#include "keyed_table_writer.h"

using namespace engine::keyed_tables;

constexpr uint32_t values_per_key = 3;
constexpr uint32_t extra_values = 2;

extern "C" bool bb_engine_serializes_keyed_table_of_word_records_x3_plus_2([[maybe_unused]] void *self, OffsetWriter *writer, KeyedTable<WordRecord> *table)
{
    return write_keyed_table(writer, table, values_per_key, extra_values);
}
