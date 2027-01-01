// SPDX-License-Identifier: GPL-2.0-or-later
// copies_tree_nodes_with_8_byte_value_at_0x1c (symbols/families.csv): the copies of one MSVC tree's
// subtree copy (_Copy_nodes, tree_container.h's Tree), whose nodes hold an 8-byte value of two
// dwords at +0x1c. Each node of the subtree gets a new 0x28-byte node from the tree's allocator: its
// links are placed from the tree's head (the head read again for each, as the original does), its
// color and nil flag cleared and the value copied; then it is hung under its new parent with the old
// node's color, becomes the new root when that is still the head, and both subtrees are copied below
// it. Which tree this is is not traced here.
#include <cstddef>
#include <cstdint>

#include "container.h"
#include "transaction.h"
#include "tree_container.h"

namespace {

struct PairValue {
    uint32_t first;
    uint32_t second;
};

struct PairNode {
    PairNode *left;
    PairNode *parent;
    PairNode *right;
    uint8_t color;
    uint8_t is_nil;
    uint8_t unknown_0x1a[2];
    PairValue value;
};
static_assert(offsetof(PairNode, color) == 0x18 && offsetof(PairNode, value) == 0x1c);
static_assert(sizeof(PairNode) == 0x28);

using PairTree = engine::Tree<PairNode>;

// The allocator's alignment for a node.
constexpr uint64_t node_alignment = 8;

// A new node with its links to the head and the value copied. Only the first link's placement is
// checked against a null node (the others are at non-null offsets); after a failed allocation is
// reported the original goes on and faults on the next store, as this does.
PairNode *buy_node(PairTree *tree, const PairValue &value)
{
    auto *node = static_cast<PairNode *>(tree->allocator->allocate(sizeof(PairNode), node_alignment));
    if (!node) engine::report_failed_allocation();
    if (node) node->left = tree->head;
    node->parent = tree->head;
    node->right = tree->head;
    node->color = 0;
    node->is_nil = 0;
    node->value = value;
    return node;
}

}  // namespace

extern "C" PairNode *bb_engine_copies_tree_nodes_with_8_byte_value_at_0x1c(PairTree *tree, const PairNode *root,
                                                                          PairNode *where)
{
    PairNode *new_root = tree->head;
    if (root->is_nil) return new_root;
    PairNode *node = buy_node(tree, root->value);
    node->parent = where;
    node->color = root->color;
    if (new_root->is_nil) new_root = node;
    node->left = bb_engine_copies_tree_nodes_with_8_byte_value_at_0x1c(tree, root->left, node);
    node->right = bb_engine_copies_tree_nodes_with_8_byte_value_at_0x1c(tree, root->right, node);
    return new_root;
}
