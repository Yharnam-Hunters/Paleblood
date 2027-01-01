// SPDX-License-Identifier: GPL-2.0-or-later
// Engine: a bump allocator that carves aligned pieces out of blocks it takes from a parent
// allocator (slot +0x58 of the parent's vtable: allocate a size with an alignment). It never
// frees a piece; it counts the blocks it took and the pieces it handed out. Its callers are
// engine code (46 call sites).
#include <cstddef>
#include <cstdint>

namespace {

struct ParentAllocator;
struct ParentAllocatorVtable {
    void *unknown_slots[11];
    uint8_t *(*allocate)(ParentAllocator *, uint64_t size, uint64_t alignment);   // +0x58
};
static_assert(offsetof(ParentAllocatorVtable, allocate) == 0x58);

struct ParentAllocator {
    const ParentAllocatorVtable *vtable;
};

struct BumpAllocator {
    ParentAllocator *parent;
    uint32_t minimum_block_size;
    uint32_t minimum_alignment;
    uint32_t blocks_taken;
    uint32_t pieces_handed;
    uint8_t *last_block;
    uint8_t *block_end;
    uint8_t *cursor;   // null: no block (none taken yet, or the last request for one failed)
};
static_assert(offsetof(BumpAllocator, minimum_block_size) == 0x8 && offsetof(BumpAllocator, blocks_taken) == 0x10 &&
              offsetof(BumpAllocator, last_block) == 0x18 && offsetof(BumpAllocator, cursor) == 0x28);

uint8_t *align_up(uint8_t *at, uint64_t alignment)
{
    return reinterpret_cast<uint8_t *>((reinterpret_cast<uint64_t>(at) + alignment - 1) & (0 - alignment));
}

// What is left of the block past `aligned`: the difference cut to 32 bits, and 0 when that is
// negative (as the original reads it).
uint64_t room_after(const BumpAllocator *allocator, uint8_t *aligned)
{
    const uint64_t difference = reinterpret_cast<uint64_t>(allocator->block_end) - reinterpret_cast<uint64_t>(aligned);
    const auto left = static_cast<int32_t>(difference);
    return left < 0 ? 0 : static_cast<uint64_t>(left);
}

}  // namespace

// Returns `size` bytes aligned to `alignment` (a power of two) from the current block, or from a
// new block when the current one has too little room left. A new block is at least the minimum
// block size and as aligned as the larger of the two alignments. When the parent has no block to
// give, the allocator is left without one and null is returned; with no block and enough
// apparent room (an empty allocator asked for nothing), null is returned too.
extern "C" uint8_t *bb_engine_bump_allocator_allocate_01245560(BumpAllocator *allocator, uint64_t size,
                                                               uint32_t alignment)
{
    const uint64_t align = alignment;
    uint8_t *cursor = allocator->cursor;
    if (room_after(allocator, align_up(cursor, align)) < size) {
        const uint64_t block_size = allocator->minimum_block_size < size ? size : allocator->minimum_block_size;
        const uint64_t block_alignment = allocator->minimum_alignment < align ? align : allocator->minimum_alignment;
        uint8_t *block = allocator->parent->vtable->allocate(allocator->parent, block_size, block_alignment);
        allocator->last_block = block;
        if (block == nullptr) {
            allocator->cursor = nullptr;
            allocator->block_end = nullptr;
            return nullptr;
        }
        allocator->blocks_taken++;
        allocator->block_end = block + block_size;
        allocator->cursor = block;
        cursor = block;
    } else if (cursor == nullptr) {
        return nullptr;
    }
    uint8_t *piece = align_up(cursor, align);
    allocator->cursor = piece + size;
    allocator->pieces_handed++;
    return piece;
}
