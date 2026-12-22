// SPDX-License-Identifier: GPL-2.0-or-later
// finds_wide_string_key_in_tree (symbols/families.csv): the copies of one find in an ordered tree
// keyed by wide strings (the engine's tree, tree_container.h: a head node whose parent is the
// root, nil nodes marked, each node's key at +0x20; a map's value after the key is never read).
// The walk keeps the last node whose key is not below the one looked for (the lower bound); the
// result is that node when its key is not above the one looked for either, otherwise the head
// (the end). Keys compare as the library's wide strings do: wmemcmp over the shorter length,
// then the lengths. The iterator the caller passes is pointed at the result and returned. When the
// key is found, the originals also copy an iterator's unused leading words from one they never
// set; nothing reads them, and this leaves them as they were.
#include <cstddef>
#include <cstdint>

#include "../loading/disk_file_device.h"  // the C library's wmemcmp and the string's text
#include "tree_container.h"
#include "wide_string.h"

namespace {

using engine::WideString;
using loading::disk_file_device::c_wmemcmp;
using loading::disk_file_device::text_of;
using Node = engine::TreeSetNode<WideString>;
using Tree = engine::Tree<Node>;
static_assert(offsetof(Node, right) == 0x10 && offsetof(Node, is_nil) == 0x19 && offsetof(Node, key) == 0x20);
static_assert(offsetof(Tree, head) == 0x8);

struct TreeIterator {
    uint8_t unknown_0x00[0x10];
    Node *node;
};
static_assert(offsetof(TreeIterator, node) == 0x10);

// Whether a orders before b.
bool below(const WideString &a, const WideString &b)
{
    const uint64_t common = a.size < b.size ? a.size : b.size;
    const int32_t order = common ? c_wmemcmp(text_of(a), text_of(b), common) : 0;
    return order != 0 ? order < 0 : a.size < b.size;
}

}  // namespace

extern "C" TreeIterator *bb_engine_finds_wide_string_key_in_tree(TreeIterator *out, Tree *tree, const WideString *key)
{
    Node *result = tree->head;
    for (Node *node = tree->head->parent; !node->is_nil;) {
        if (below(node->key, *key)) {
            node = node->right;
        } else {
            result = node;
            node = node->left;
        }
    }
    if (result != tree->head && below(*key, result->key))
        result = tree->head;
    out->node = result;
    return out;
}
