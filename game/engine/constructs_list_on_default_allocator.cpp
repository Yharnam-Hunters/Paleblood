// SPDX-License-Identifier: GPL-2.0-or-later
// The family constructs_list_on_default_allocator (symbols/families.csv): the engine list's
// default constructor (list_push_back.h has the list), one copy per value type. It puts the list
// on the engine's default allocator (created on first use and kept in its global), checks that
// heap the way every container does (an invalid one is reported and used anyway), and takes the
// sentinel node from it: both links point at the node itself, and the size is 0. The first word
// is left alone.
//
// A failed allocation goes to the transaction handling (transaction.h); outside a transaction
// that returns and the game stores the back link through the null node, which faults; here as
// there.
#include "container.h"
#include "list_push_back.h"
#include "static_wide_string.h"
#include "transaction.h"

namespace {

using ListOfWords = engine::List<uint64_t>;
using SentinelNode = engine::ListNode<uint64_t>;

// The engine's default allocator, created the first time it is asked for.
engine::Allocator *default_allocator()
{
    namespace string = engine::static_wide_string;
    engine::Allocator *allocator = string::default_allocator.get();
    if (!allocator) {
        allocator = string::acquire_default_allocator();
        string::default_allocator.get() = allocator;
    }
    return allocator;
}

}  // namespace

// The sentinel and size are cleared and the allocator stored before the node is allocated.
extern "C" void bb_engine_constructs_list_on_default_allocator(ListOfWords *list)
{
    engine::Allocator *const allocator = default_allocator();
    engine::check_container_heap(allocator);
    list->size = 0;
    list->sentinel = nullptr;
    list->allocator = allocator;
    auto *node = static_cast<SentinelNode *>(allocator->allocate(sizeof(SentinelNode), alignof(SentinelNode)));
    if (node != nullptr)
        node->next = node;
    else
        engine::report_failed_allocation();
    node->prev = node;
    list->sentinel = node;
}
