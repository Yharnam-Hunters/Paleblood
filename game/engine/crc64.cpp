// SPDX-License-Identifier: GPL-2.0-or-later
// Engine: the running CRC-64 the engine keeps over byte runs. The table at 0x05521f40 is the
// reflected ECMA-182 one (entry 128 is the reflected polynomial 0xc96c5795d7870f42); the update
// applies no initial or final xor (its callers clear the CRC to
// zero before each run).
#include <cstddef>
#include <cstdint>

#include "runtime/original.h"

namespace {

constexpr size_t crc_table_entries = 256;
constexpr unsigned bits_per_byte = 8;
RT_GLOBAL(0x05521f40, crc64_table, const uint64_t[crc_table_entries]);

}  // namespace

// Folds `count` bytes into the CRC at `crc`, one byte at a time, low byte first, storing the CRC
// after each byte (a run may overlap the CRC). With no bytes neither pointer is read. An action: the original leaves the last CRC in rax, which no caller reads.
extern "C" void bb_engine_crc64_update_01248060(uint64_t *crc, const uint8_t *bytes, uint64_t count)
{
    if (count == 0)
        return;
    const uint64_t *table = crc64_table.get();
    uint64_t value = *crc;
    for (uint64_t k = 0; k < count; k++) {
        value = (value >> bits_per_byte) ^ table[static_cast<uint8_t>(value) ^ bytes[k]];
        *crc = value;
    }
}
