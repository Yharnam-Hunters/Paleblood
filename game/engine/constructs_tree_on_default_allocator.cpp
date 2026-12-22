// SPDX-License-Identifier: GPL-2.0-or-later
// The families constructs_tree_on_default_allocator_0x30 and _0x60 (symbols/families.csv): the
// default constructor of the engine's ordered containers (tree_container.h), one copy per element
// type, for nodes of 0x30 and 0x60 bytes. Like the list's (constructs_list_on_default_allocator.cpp)
// it puts the tree on the default allocator, checks that heap the way every container does (an
// invalid one is reported and used anyway), clears the count and takes the head node from it: all
// three links point at the head, which is black and the nil node. The first word is left alone.
//
// A failed allocation goes to the transaction handling (transaction.h); outside a transaction that
// returns and the game stores the head's links through the null node, which faults; here as there.
#include <cstdint>

#include "container.h"
#include "default_allocator.h"
#include "transaction.h"
#include "tree_container.h"

namespace {

// The elements are not known yet: only their size, from the node size the constructor asks for.
struct Element0x10 {
    uint8_t unknown_0x00[0x10];
};
struct Element0x40 {
    uint8_t unknown_0x00[0x40];
};

constexpr uint8_t black = 1;

template <typename Element> void construct_tree(engine::Tree<engine::TreeSetNode<Element>> *tree)
{
    using Node = engine::TreeSetNode<Element>;
    engine::Allocator *const allocator = engine::default_allocator();
    engine::check_container_heap(allocator);
    tree->size = 0;
    tree->head = nullptr;
    tree->allocator = allocator;
    auto *head = static_cast<Node *>(allocator->allocate(sizeof(Node), alignof(Node)));
    if (head != nullptr)
        head->left = head;
    else
        engine::report_failed_allocation();
    head->parent = head;
    head->right = head;
    head->color = black;
    head->is_nil = true;
    tree->head = head;
}

static_assert(sizeof(engine::TreeSetNode<Element0x10>) == 0x30 && sizeof(engine::TreeSetNode<Element0x40>) == 0x60);

}  // namespace

extern "C" void bb_engine_constructs_tree_on_default_allocator_0x30(engine::Tree<engine::TreeSetNode<Element0x10>> *tree)
{
    construct_tree(tree);
}

extern "C" void bb_engine_constructs_tree_on_default_allocator_0x60(engine::Tree<engine::TreeSetNode<Element0x40>> *tree)
{
    construct_tree(tree);
}
