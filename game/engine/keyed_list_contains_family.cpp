// SPDX-License-Identifier: GPL-2.0-or-later
// contains_key_in_list_at_0x30 (symbols/families.csv): the copies of one test of whether a list
// holds a key. The list's first node is at +0x30; each node links to the next at +0x10 (a previous
// link at +0x8) and holds a 32-bit key at +0x18. True when some node's key equals the argument.
// The same lists are re-keyed by the copies of 0x02d1b7c0. Not byte-matched: the originals keep
// the loop's test at its top (jump to the test first), which this compiler's loop rotation
// does not reproduce from any spelling tried.
#include <cstddef>
#include <cstdint>

namespace {

struct KeyedNode {
    void *unknown_0x00;
    KeyedNode *previous;
    KeyedNode *next;
    uint32_t key;
};
static_assert(offsetof(KeyedNode, next) == 0x10 && offsetof(KeyedNode, key) == 0x18);

struct KeyedList {
    uint8_t unknown_0x00[0x30];
    const KeyedNode *head;
};
static_assert(offsetof(KeyedList, head) == 0x30);

}  // namespace

extern "C" bool bb_engine_contains_key_in_list_at_0x30(const KeyedList *list, uint32_t key)
{
    for (const KeyedNode *node = list->head; node; node = node->next)
        if (node->key == key)
            return true;
    return false;
}
