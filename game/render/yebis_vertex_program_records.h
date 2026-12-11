// SPDX-License-Identifier: GPL-2.0-or-later
// Read views of the known prefixes; the complete original object sizes are unknown.
#pragma once

#include "byte_field.h"

namespace yebis {
struct VertexProgramRecordView {
    uint8_t unknown_0x0000[0x18];
    render::Field<uint8_t> used;
    uint8_t unknown_0x0019[0x1f];
    render::Field<uint32_t> kind;
};
static_assert(offsetof(VertexProgramRecordView, used) == 0x18);
static_assert(offsetof(VertexProgramRecordView, kind) == 0x38);

using VertexProgramSlot = render::Field<const VertexProgramRecordView *>;
static_assert(sizeof(VertexProgramSlot) == 8);

struct VertexProgramCountContext {
    uint8_t unknown_0x0000[0xc8];
    render::Field<const VertexProgramSlot *> programs_begin;
    render::Field<const VertexProgramSlot *> programs_end;
};
static_assert(offsetof(VertexProgramCountContext, programs_begin) == 0xc8);
static_assert(offsetof(VertexProgramCountContext, programs_end) == 0xd0);
}  // namespace yebis
