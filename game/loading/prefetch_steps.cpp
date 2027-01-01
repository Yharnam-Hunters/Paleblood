// SPDX-License-Identifier: GPL-2.0-or-later
// Loading: the two cache steps of CSPrefetchForSlowStorageStep and the push they call
// (prefetch_step.h). STEP_Init_Chache asks for a fixed set of files by number and keeps their
// handles in the step's list; STEP_Wait_Chache waits until every handle is ready and releases them.
// STEP_Init and the last entry of the step table have byte-identical copies elsewhere (families,
// docs/FAMILIES.md); the step count (0x023e3290) ends with the step counter's debug
// report, whose declarations live in frame_timing/fixed_step_helpers.cpp: all three stay original.
#include "prefetch_step.h"

#include "../ai/area_block_step.h"
#include "../engine/allocator.h"
#include "../engine/list_push_back.h"
#include "../menu/title_menu_step.h"

using loading::prefetch::FileHandle;
using loading::prefetch::HandleList;
using loading::prefetch::HandleNode;
using loading::prefetch::PrefetchStep;
using loading::prefetch::SprjFile;

namespace prefetch = loading::prefetch;

// "list<T> too long", the length error's message.
RT_GLOBAL(0x04d40378, prefetch_list_too_long_message, const char);

namespace {

constexpr uint32_t decimal_base = 10;

// Moving on: the step's count, then its slot +0x38 on the vtable read after it.
void move_on(PrefetchStep *step)
{
    prefetch::step_count(step);
    step->vtable->next(step);
}

// Writes the number's last six decimal digits, zero-padded, as wide characters from `at` on
// (highest digit first); digits past the sixth are dropped.
void write_digits(char16_t *at, uint32_t number)
{
    for (size_t place = prefetch::digit_count; place-- > 0;) {
        at[place] = static_cast<char16_t>(u'0' | (number % decimal_base));
        number /= decimal_base;
    }
}

}  // namespace

// The push: a null path does nothing. Otherwise the SprjFile singleton is required (reported by
// name when missing, then read again), asked for the file by path, and, unless the list is null,
// the handle it answers is appended (even a null one) with the engine list's push_back.
extern "C" void bb_loading_prefetch_push_file_023df960(HandleList *list, const char16_t *path)
{
    if (path == nullptr)
        return;
    SprjFile *file = menu::title::require_sprj_file();
    FileHandle *handle = prefetch::request_file(file, path);
    if (list == nullptr)
        return;
    engine::list_push_back(list, &handle, prefetch_list_too_long_message.address());
}

// STEP_Init_Chache: for each number of the first table, then of the second, writes it into its
// path and pushes that path onto the step's list; then moves on.
extern "C" void bb_loading_prefetch_step_init_cache_023dfac0(PrefetchStep *step)
{
    for (size_t i = 0; i < prefetch::first_count; ++i) {
        write_digits(prefetch::first_path.address() + prefetch::first_digits_at, prefetch::first_numbers.get()[i]);
        prefetch::push_file(&step->handles, prefetch::first_path.address());
    }
    for (size_t i = 0; i < prefetch::second_count; ++i) {
        write_digits(prefetch::second_path.address() + prefetch::second_digits_at, prefetch::second_numbers.get()[i]);
        prefetch::push_file(&step->handles, prefetch::second_path.address());
    }
    move_on(step);
}

// STEP_Wait_Chache: while any handle in the list is not ready (null handles do not count), it
// returns and is called again next frame. Then, while the size is not zero, the first node's
// handle (when not null) is released through the SprjFile singleton (required each time); the
// first node is read again and, unless it is the sentinel, unlinked, freed through the list's
// allocator and the size lowered by one. Then the done byte is set and the step moves on.
extern "C" void bb_loading_prefetch_step_wait_cache_023dfd20(PrefetchStep *step)
{
    HandleNode *const sentinel = step->handles.sentinel;
    for (HandleNode *node = sentinel->next; node != sentinel; node = node->next) {
        const FileHandle *handle = node->value;
        if (handle != nullptr && handle->state != prefetch::state_ready)
            return;
    }
    while (step->handles.size != 0) {
        FileHandle *handle = step->handles.sentinel->next->value;
        if (handle != nullptr) {
            SprjFile *file = menu::title::require_sprj_file();
            file->vtable->release_resource(file, handle);
        }
        HandleNode *const first = step->handles.sentinel->next;
        // An empty list with a size left loops until the size reads zero, as in the original.
        if (first == step->handles.sentinel)
            continue;
        first->prev->next = first->next;
        first->next->prev = first->prev;
        step->handles.allocator->free(first);
        --step->handles.size;
    }
    step->done = 1;
    move_on(step);
}
