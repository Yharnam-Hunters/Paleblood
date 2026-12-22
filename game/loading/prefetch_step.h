// SPDX-License-Identifier: GPL-2.0-or-later
// Loading: the step object of CSPrefetchForSlowStorageStep. The boot setup at 0x023dffd0 fills its
// four-entry step table (STEP_Init, STEP_Init_Chache, STEP_Wait_Chache, spelled that way in the
// game, and an 8-byte last entry); prefetch_steps.cpp replaces the two cache steps and the push
// they call. The cache steps ask the SprjFile singleton for a fixed set of files by path, keep the
// handles in a list, wait until every handle is ready and then release them all. What the fields
// are beyond that is not established: they are named after their place.
#pragma once

#include <cstddef>
#include <cstdint>

#include "runtime/original.h"

#include "../engine/list_push_back.h"

// The SprjFile singleton (ai/area_block_step.h declares it with its release slot +0x30); only
// pointers to it are needed here.
namespace ai::area_block {
struct SprjFile;
}  // namespace ai::area_block

namespace loading::prefetch {

using ai::area_block::SprjFile;

// What the SprjFile request answers for a path. The wait step reads its state byte at +0x78 and
// waits while it is not 4.
struct FileHandle {
    uint8_t unknown_0x00[0x78];
    uint8_t state;
};
static_assert(offsetof(FileHandle, state) == 0x78);
constexpr uint8_t state_ready = 4;

using HandleList = engine::List<FileHandle *>;
using HandleNode = engine::ListNode<FileHandle *>;
static_assert(offsetof(HandleNode, value) == 0x10);

// The step object the table entries are called with. Moving on is the step's count (below)
// followed by its own slot +0x38, on the vtable read after the count.
struct PrefetchStep;
struct PrefetchStepVtable {
    void *unknown_slots[7];
    void (*next)(PrefetchStep *);
};
static_assert(offsetof(PrefetchStepVtable, next) == 0x38);
struct PrefetchStep {
    const PrefetchStepVtable *vtable;
    uint8_t unknown_0x08[0xc0];
    HandleList handles;
    uint8_t done;   // set by STEP_Wait_Chache once every handle is released
};
static_assert(offsetof(PrefetchStep, handles) == 0xc8 && offsetof(PrefetchStep, done) == 0xe8);
static_assert(offsetof(PrefetchStep, handles.sentinel) == 0xd0 && offsetof(PrefetchStep, handles.size) == 0xd8);
static_assert(offsetof(PrefetchStep, handles.allocator) == 0xe0);

// Counts the step and checks the next index against its table (it reports when the index runs
// past it); kept original, 236 bytes.
RT_ORIGINAL(0x023e3290, step_count, void(PrefetchStep *));

// SprjFile's request of a file by path (kept original): answers the file's handle.
RT_ORIGINAL(0x01826510, request_file, FileHandle *(SprjFile *, const char16_t *path));

// The push (replaced in prefetch_steps.cpp; STEP_Init_Chache calls it at its game address, as the
// original does).
RT_ORIGINAL(0x023df960, push_file, void(HandleList *, const char16_t *path));

// The two tables of file numbers and the two static wide paths they are written into: each number
// fills six characters of its path, from the place given here (the highest digit) on.
constexpr size_t first_count = 38;
constexpr size_t second_count = 26;
RT_GLOBAL(0x04b371d0, first_numbers, const uint32_t[first_count]);
RT_GLOBAL(0x04b37270, second_numbers, const uint32_t[second_count]);
RT_GLOBAL(0x05528960, first_path, char16_t);
RT_GLOBAL(0x055289c0, second_path, char16_t);
constexpr size_t first_digits_at = 31;
constexpr size_t second_digits_at = 9;
constexpr size_t digit_count = 6;

}  // namespace loading::prefetch
