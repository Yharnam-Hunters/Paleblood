// SPDX-License-Identifier: GPL-2.0-or-later
// contains_key_in_list_at_0x30 (symbols/families.csv): the copies of one test of whether a list
// holds a key. The list's first node is at +0x30; each node links to the next at +0x10 (a previous
// link at +0x8) and holds a 32-bit key at +0x18. True when some node's key equals the argument.
// Not byte-matched: the originals keep the loop's test at its top (jump to the test first), which
// this compiler's loop rotation does not reproduce from any spelling tried.
//
// rekeys_entry_in_sorted_list_at_0x30: the copies of one re-key in the same lists, kept in
// ascending (unsigned) key order with unused nodes (key all ones) anywhere. When the new key is
// not in the list and the old one is, the first used node with the old key is unlinked, its links
// cleared, given the new key and linked back in before the first used node with a greater key
// (after the last node when there is none). The walk starts again from the head as it was read
// first, and the head itself is never rewritten, as in the originals: re-keying the first node
// leaves the list's head on it, linked to itself and cut off from the rest. Both keys are looked
// for in one walk, as the originals do (on such a list neither walk ends).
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
    KeyedNode *head;
};
static_assert(offsetof(KeyedList, head) == 0x30);

// The key of a node not in use.
constexpr uint32_t unused_key = UINT32_MAX;

bool holds_key(const KeyedNode *head, uint32_t key)
{
    for (const KeyedNode *node = head; node; node = node->next)
        if (node->key == key) return true;
    return false;
}

struct KeysHeld {
    bool old_key;
    bool new_key;
};

KeysHeld holds_keys(const KeyedNode *head, uint32_t old_key, uint32_t new_key)
{
    KeysHeld held{false, false};
    for (const KeyedNode *node = head; node; node = node->next) {
        if (node->key == old_key) held.old_key = true;
        if (node->key == new_key) held.new_key = true;
    }
    return held;
}

KeyedNode *find_used(KeyedNode *head, uint32_t key)
{
    KeyedNode *node = head;
    while (node && (node->key == unused_key || node->key != key)) node = node->next;
    return node;
}

void unlink(KeyedNode *node)
{
    if (node->previous) node->previous->next = node->next;
    if (node->next) node->next->previous = node->previous;
    node->previous = nullptr;
    node->next = nullptr;
}

void insert_in_order(KeyedNode *head, KeyedNode *node)
{
    KeyedNode *previous = nullptr;
    for (KeyedNode *at = head; at; previous = at, at = at->next) {
        if (at->key != unused_key && at->key > node->key) {
            if (previous) previous->next = node;
            at->previous = node;
            node->previous = previous;
            node->next = at;
            return;
        }
        if (!at->next) {
            at->next = node;
            node->previous = at;
            return;
        }
    }
}

}  // namespace

extern "C" bool bb_engine_contains_key_in_list_at_0x30(const KeyedList *list, uint32_t key)
{
    return holds_key(list->head, key);
}

extern "C" void bb_engine_rekeys_entry_in_sorted_list_at_0x30(KeyedList *list, uint32_t old_key, uint32_t new_key)
{
    KeyedNode *const head = list->head;
    const KeysHeld held = holds_keys(head, old_key, new_key);
    if (held.new_key || !held.old_key) return;
    KeyedNode *node = find_used(head, old_key);
    if (!node) return;
    unlink(node);
    node->key = new_key;
    insert_in_order(head, node);
}
