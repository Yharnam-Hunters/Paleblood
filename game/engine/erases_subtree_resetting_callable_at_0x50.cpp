// SPDX-License-Identifier: GPL-2.0-or-later
// The family erases_subtree_resetting_callable_at_0x50 (symbols/families.csv): the erase of a
// red-black tree's subtree for maps whose values hold a callable, one copy per map type. It frees
// the right subtree first (recursively), then the node and on along its left child, until the nil
// node. Before a node is freed through its tree's allocator, the callable it holds (a pointer at
// +0x50 to an object that lives either in the node's own space at +0x30 or elsewhere) is told to
// delete itself, with whether it lies outside that space, and the pointer is cleared. The left
// child is read before the callable is deleted.
#include <cstddef>
#include <cstdint>

#include "allocator.h"

namespace {

struct Callable;
struct CallableVtable {
    void *unknown_slots[4];
    void (*delete_this)(Callable *callable, bool deallocate);
};
static_assert(offsetof(CallableVtable, delete_this) == 0x20);

struct Callable {
    const CallableVtable *vtable;
};

constexpr std::size_t callable_space_size = 0x20;

struct CallableTreeNode {
    CallableTreeNode *left;
    CallableTreeNode *parent;
    CallableTreeNode *right;
    uint8_t color;
    uint8_t is_nil;
    uint8_t unknown_0x1a[0x16];
    uint8_t callable_space[callable_space_size];
    Callable *callable;
};
static_assert(offsetof(CallableTreeNode, right) == 0x10 && offsetof(CallableTreeNode, is_nil) == 0x19);
static_assert(offsetof(CallableTreeNode, callable_space) == 0x30 && offsetof(CallableTreeNode, callable) == 0x50);

struct CallableTree {
    uint8_t unknown_0x00[0x18];
    engine::Allocator *allocator;
};
static_assert(offsetof(CallableTree, allocator) == 0x18);

void reset_callable(CallableTreeNode *node)
{
    if (!node->callable)
        return;
    const bool outside_space = static_cast<void *>(node->callable) != node->callable_space;
    node->callable->vtable->delete_this(node->callable, outside_space);
    node->callable = nullptr;
}

}  // namespace

extern "C" void bb_engine_erases_subtree_resetting_callable_at_0x50(CallableTree *tree, CallableTreeNode *node)
{
    while (!node->is_nil) {
        bb_engine_erases_subtree_resetting_callable_at_0x50(tree, node->right);
        CallableTreeNode *left = node->left;
        reset_callable(node);
        tree->allocator->free(node);
        node = left;
    }
}
