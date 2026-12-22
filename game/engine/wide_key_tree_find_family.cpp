// SPDX-License-Identifier: GPL-2.0-or-later
// finds_wide_string_key_in_tree (symbols/families.csv): the copies of one find in an ordered tree
// keyed by wide strings (a red-black tree as the C++ library's map keeps it: a head node at +0x8 of
// the tree whose parent is the root, nil nodes marked at +0x19, each node's key at +0x20). The
// walk keeps the last node whose key is not below the one looked for (the lower bound); the
// result is that node when its key is not above the one looked for either, otherwise the head
// (the end). Keys compare as the library's wide strings do: wmemcmp over the shorter length,
// then the lengths. The iterator the caller passes is pointed at the result and returned. When the
// key is found, the originals also copy an iterator's unused leading words from one they never
// set; nothing reads them, and this leaves them as they were.
#include <cstddef>
#include <cstdint>

#include "../loading/disk_file_device.h"  // the C library's wmemcmp (c_wmemcmp)
#include "wide_string.h"

namespace {

using engine::WideString;

struct TreeNode {
    TreeNode *left;
    TreeNode *parent;
    TreeNode *right;
    uint8_t color;
    uint8_t is_nil;
    uint8_t unknown_0x1a[0x6];
    WideString key;
};
static_assert(offsetof(TreeNode, right) == 0x10 && offsetof(TreeNode, is_nil) == 0x19);
static_assert(offsetof(TreeNode, key) == 0x20);

struct Tree {
    uint8_t unknown_0x00[0x8];
    TreeNode *head;
};
static_assert(offsetof(Tree, head) == 0x8);

struct TreeIterator {
    uint8_t unknown_0x00[0x10];
    TreeNode *node;
};
static_assert(offsetof(TreeIterator, node) == 0x10);

const char16_t *text_of(const WideString &s)
{
    return s.capacity >= engine::wide_string_inline_capacity ? s.heap : s.inline_text;
}

// Whether a orders before b.
bool below(const WideString &a, const WideString &b)
{
    const uint64_t common = a.size < b.size ? a.size : b.size;
    const int32_t order = common ? loading::disk_file_device::c_wmemcmp(text_of(a), text_of(b), common) : 0;
    return order != 0 ? order < 0 : a.size < b.size;
}

}  // namespace

extern "C" TreeIterator *bb_engine_finds_wide_string_key_in_tree(TreeIterator *out, Tree *tree, const WideString *key)
{
    TreeNode *result = tree->head;
    for (TreeNode *node = tree->head->parent; !node->is_nil;) {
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
