// SPDX-License-Identifier: GPL-2.0-or-later
// Read views of the known prefixes; the complete original object sizes are unknown.
#pragma once

#include "byte_field.h"

namespace yebis {
struct FragmentProgramRecordView {
    uint8_t unknown_0x0000[0x18];
    render::Field<uint8_t> used;
    uint8_t unknown_0x0019[0x1f];
    render::Field<uint32_t> kind;
};
static_assert(offsetof(FragmentProgramRecordView, used) == 0x18);
static_assert(offsetof(FragmentProgramRecordView, kind) == 0x38);

using FragmentProgramSlot = render::Field<const FragmentProgramRecordView *>;
static_assert(sizeof(FragmentProgramSlot) == 8);

struct FragmentProgramCountContext {
    uint8_t unknown_0x0000[0xc8];
    render::Field<const FragmentProgramSlot *> programs_begin;
    render::Field<const FragmentProgramSlot *> programs_end;
};
static_assert(offsetof(FragmentProgramCountContext, programs_begin) == 0xc8);
static_assert(offsetof(FragmentProgramCountContext, programs_end) == 0xd0);
}  // namespace yebis
