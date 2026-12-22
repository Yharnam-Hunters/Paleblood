// SPDX-License-Identifier: GPL-2.0-or-later
// The family clears_array_of_shared_text_entries (symbols/families.csv): empties an object's array
// of text entries (container.h's Array, at +0x10), one copy per owner type. Each entry points at a
// reference-counted wide string; clearing an entry clears its second word and drops its
// reference, and the last reference destroys the string and frees it to the shared text heap.
// The array keeps its buffer: its end comes back to its begin.
//
// The order is the game's and shows to the frees: the end is read once, before the loop, and the
// begin again after it; the heap is read before the string's buffer is freed, and the string is
// left empty before the text is freed.
#include <cstddef>
#include <cstdint>

#include "container.h"
#include "wide_string.h"

namespace {

// A wide string shared by reference count.
struct SharedText {
    engine::WideString text;
    uint32_t references;
};
static_assert(offsetof(SharedText, references) == 0x38);

struct TextEntry {
    SharedText *text;
    uint64_t unknown_0x08;   // cleared with the entry
    uint64_t unknown_0x10;
};
static_assert(sizeof(TextEntry) == 0x18);

struct TextEntryOwner {
    uint8_t unknown_0x00[0x10];
    engine::Array<TextEntry> entries;
};
static_assert(offsetof(TextEntryOwner, entries) == 0x10);

// The heap the shared texts are freed to.
RT_GLOBAL(0x05940e10, shared_text_heap, engine::Allocator *);

// The string's destructor: frees a heap buffer and leaves the string empty.
void destroy_text(engine::WideString *s)
{
    engine::wide_string_release(s);
    s->capacity = engine::wide_string_inline_capacity - 1;
    s->size = 0;
    s->inline_text[0] = u'\0';
}

void drop_reference(SharedText *shared)
{
    if (--shared->references != 0)
        return;
    engine::Allocator *heap = shared_text_heap.get();
    destroy_text(&shared->text);
    heap->free(shared);
}

}  // namespace

extern "C" void bb_engine_clears_array_of_shared_text_entries(TextEntryOwner *owner)
{
    engine::Array<TextEntry> &entries = owner->entries;
    TextEntry *const end = entries.end;
    for (TextEntry *entry = entries.begin; entry != end; ++entry) {
        entry->unknown_0x08 = 0;
        if (entry->text == nullptr)
            continue;
        drop_reference(entry->text);
        entry->text = nullptr;
    }
    entries.end = entries.begin;
}
