// SPDX-License-Identifier: GPL-2.0-or-later
// Engine: the graphics layer's bookkeeping of bound slots in its command context. The callers
// (289, 85 and 11 direct calls, from 0x01248e33 to 0x02cff3f2) pass the context, a pointer that
// none of the three reads, a first slot and a count.
//
// - 0x025692e0 sets the slots [first, first + count) in a 128-bit mask at +0x1968, two words, each
//   word's part found without branches. That holds for a range that ends below slot 128: one that
//   ends at 128 or beyond gets a wrong first-word end (at 128 exactly, 128 & 64 = 0) and sets
//   other bits, as the original does (the recorded calls pass ranges far below that).
// - 0x02569370 and 0x02568ff0 set the count bits above bit 16 + first in a word of their own
//   (+0x1978 and +0xcf8), then flag each bound object (a null one is skipped): in the object's
//   flag word at +0x44 they set the slot's bit and a bit of their own (bit 20 and bit 18),
//   atomically, unless the low 32 bits already hold all of them.
// What the slots, the masks and the objects are is not established: they are named after what the
// code does with them.
#include <cstddef>
#include <cstdint>

namespace {

constexpr unsigned word_bits = 64;
constexpr unsigned word_shift = 6;                 // log2(word_bits)
constexpr unsigned shift_mask = word_bits - 1;     // a shift by a register uses its low six bits
constexpr unsigned slot_range_words = 2;          // the slot mask is 128 bits
constexpr unsigned pending_slots_shift = 16;
constexpr uint64_t object_flag_0x1978 = uint64_t{1} << 20;
constexpr uint64_t object_flag_0xcf8 = uint64_t{1} << 18;

struct BoundObject {
    uint8_t unknown_0x00[0x44];
    uint32_t flags_low;   // the low half of the 64-bit flag word set atomically below
};
static_assert(offsetof(BoundObject, flags_low) == 0x44);

struct CommandContext {
    uint8_t unknown_0x0000[0xcf8];
    uint64_t pending_0xcf8;
    uint8_t unknown_0x0d00[0x1968 - 0xd00];
    uint64_t slot_range[slot_range_words];   // bit k of word w: slot 64 * w + k
    uint64_t pending_0x1978;
};
static_assert(offsetof(CommandContext, pending_0xcf8) == 0xcf8 && offsetof(CommandContext, slot_range) == 0x1968 &&
              offsetof(CommandContext, pending_0x1978) == 0x1978);

// The low `count` bits set for a count from 0 to 64 (64 gives all 64: the shift wraps to 0 and the
// `- (n >> 6)` borrows), as the original's `(1 << (n & 63)) - 1 - (n >> 6)` does. Larger counts
// give other values (65 gives 0).
uint64_t low_bits(uint64_t count)
{
    return (uint64_t{1} << (count & shift_mask)) - 1 - (count >> word_shift);
}

// Where `bit` falls in the first word: itself below 64, 64 from 64 to 127 (the clamp the
// original computes as `bit & (((bit - 64) >> 6) | 64)`, with an arithmetic shift).
uint64_t bound_in_first_word(uint64_t bit)
{
    const auto beyond = static_cast<uint64_t>(static_cast<int64_t>(bit - word_bits) >> word_shift);
    return bit & (beyond | word_bits);
}

// Where `bit` falls in the second word: 0 below 64, bit - 64 from 64 to 127 (`(bit - 64) & ~beyond`;
// past 127 it gives other values).
uint64_t bound_in_second_word(uint64_t bit)
{
    const auto beyond = static_cast<uint64_t>(static_cast<int64_t>(bit - word_bits) >> word_shift);
    return (bit - word_bits) & ~beyond;
}

// Each object's flag word gets the slot's bit (doubling per object, from bit `first`) and the
// caller's own bit.
void flag_objects(BoundObject *const *objects, uint32_t first, uint32_t count, uint64_t own_flag)
{
    uint64_t slot_bit = uint64_t{1} << (first & shift_mask);
    for (uint32_t k = 0; k < count; k++, slot_bit += slot_bit) {
        BoundObject *object = objects[k];
        if (object == nullptr)
            continue;
        const uint64_t flags = slot_bit | own_flag;
        if ((object->flags_low & flags) == flags)
            continue;
        __atomic_fetch_or(reinterpret_cast<uint64_t *>(&object->flags_low), flags, __ATOMIC_SEQ_CST);
    }
}

uint64_t pending_bits(uint32_t first, uint32_t count)
{
    return ((uint64_t{1} << (count & shift_mask)) - 1) << ((first + pending_slots_shift) & shift_mask);
}

}  // namespace

extern "C" void bb_engine_gx_set_slot_range_025692e0(CommandContext *context, const void * /*unused*/,
                                                     uint32_t first, uint32_t count)
{
    const uint64_t begin = first;
    const uint64_t end = begin + count;
    const uint64_t first_word_begin = bound_in_first_word(begin);
    const uint64_t second_word_begin = bound_in_second_word(begin);
    // The end's bounds use end - 1 for the shift (the last slot's word), as the original does.
    const auto end_beyond = static_cast<uint64_t>(static_cast<int64_t>(end - word_bits - 1) >> word_shift);
    const uint64_t first_word_end = end & (end_beyond | word_bits);
    const uint64_t second_word_end = (end - word_bits) & ~end_beyond;
    context->slot_range[0] |= low_bits(first_word_end - first_word_begin) << (first_word_begin & shift_mask);
    context->slot_range[1] |= low_bits(second_word_end - second_word_begin) << (second_word_begin & shift_mask);
}

extern "C" void bb_engine_gx_mark_bound_objects_02569370(CommandContext *context, const void * /*unused*/,
                                                         uint32_t first, uint32_t count, BoundObject *const *objects)
{
    context->pending_0x1978 |= pending_bits(first, count);
    flag_objects(objects, first, count, object_flag_0x1978);
}

extern "C" void bb_engine_gx_mark_bound_objects_02568ff0(CommandContext *context, const void * /*unused*/,
                                                         uint32_t first, uint32_t count, BoundObject *const *objects)
{
    context->pending_0xcf8 |= pending_bits(first, count);
    flag_objects(objects, first, count, object_flag_0xcf8);
}
