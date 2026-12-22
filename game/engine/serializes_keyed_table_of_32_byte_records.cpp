// SPDX-License-Identifier: GPL-2.0-or-later
// The family serializes_keyed_table_of_32_byte_records (symbols/families.csv): a keyed table writer
// (keyed_table_writer.h) whose values are records of eight words, one per key, one copy per table class.
#include "keyed_table_writer.h"

using namespace engine::keyed_tables;

extern "C" bool bb_engine_serializes_keyed_table_of_32_byte_records([[maybe_unused]] void *self, OffsetWriter *writer, KeyedTable<OctetRecord> *table)
{
    return write_keyed_table(writer, table, 1, 0);
}
