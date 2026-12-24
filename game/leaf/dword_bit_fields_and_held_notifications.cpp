// SPDX-License-Identifier: GPL-2.0-or-later
// Fixed-layout leaf families (symbols/families.csv): every member of each is the same bytes.
//
// Bits of a dword: the stores_flag_in_bit_*_of_first_dword families store a byte flag in one bit
// of the dword the first argument points at (stores_inverted_flag_in_bit_20_of_first_dword then
// inverts it); stores_low_bit_in_bit_19_of_first_dword and the stores_low_three_bits_at_bit_*
// families store the low bits of a 32-bit value in a field. The other bits are kept.
//
// Held objects: the calls_slot_*_of_object_at_0x10_of_third_when_both_set families notify the
// object the third argument holds; wide_text_of_small_buffer_at_0x508 gives the text of a 16-bit
// small-buffer string; the copies_qword_and_dword_of_second_to_* families copy a qword and the
// dword after it into a record (the dword first).
//
// The structs below are only what each family touches; the names come from how the values are
// used here, and what the records are is not traced.
#include <cstddef>
#include <cstdint>

#include "virtual_call.h"

namespace {

// The flag arrives as a byte in a 32-bit register: its low byte, zero-extended, is shifted into
// place, so a flag above one also reaches the bits above BIT (the original's movzx and shl).
template <unsigned Bit>
void store_flag_bit(uint32_t *bits, uint32_t flag)
{
    uint32_t value = static_cast<uint8_t>(flag);
    *bits = (*bits & ~(1u << Bit)) | (value << Bit);
}

template <unsigned Shift, unsigned Width>
void store_field_bits(uint32_t *bits, uint32_t value)
{
    constexpr uint32_t mask = (1u << Width) - 1;
    *bits = (*bits & ~(mask << Shift)) | ((value & mask) << Shift);
}

// Bit positions in the dword (what each bit means is not traced).
enum DwordBit : unsigned {
    bit_3 = 3,
    bit_4 = 4,
    bit_7 = 7,
    bit_8 = 8,
    bit_12 = 12,
    bit_16 = 16,
    bit_17 = 17,
    bit_19 = 19,
    bit_20 = 20,
    bit_24 = 24,
    bit_28 = 28,
    bit_30 = 30,
};

constexpr unsigned one_bit = 1;
constexpr unsigned three_bits = 3;

struct NotifiedHolder {
    uint8_t unknown_0x0[0x10];
    void *object;
};
static_assert(offsetof(NotifiedHolder, object) == 0x10);

using NotifyMethod = void (*)(void *object);

template <std::size_t Slot>
void notify_held(const NotifiedHolder *holder)
{
    if (holder && holder->object)
        virtual_function<Slot, NotifyMethod>(holder->object)(holder->object);
}

constexpr std::size_t notify_slot_0x70 = 0x70;
constexpr std::size_t notify_slot_0x68 = 0x68;

constexpr uint64_t inline_capacity = 8;

struct WideString {
    union {
        char16_t text[inline_capacity];
        const char16_t *heap;
    } storage;
    uint64_t size;
    uint64_t capacity;
};
static_assert(offsetof(WideString, capacity) == 0x18);

struct WideStringHolder {
    uint8_t unknown_0x0[0x508];
    WideString name;
};
static_assert(offsetof(WideStringHolder, name) == 0x508);

struct QwordAndDword {
    uint64_t qword;
    uint32_t dword;
};
static_assert(offsetof(QwordAndDword, dword) == 0x8);

// The record's qword need not be aligned (at 0x114 and 0xfc it is not).
template <std::size_t At>
struct __attribute__((packed)) CopiedAt {
    uint8_t unknown_0x0[At];
    uint64_t qword;
    uint32_t dword;
};

constexpr std::size_t copied_at_0x108 = 0x108;
constexpr std::size_t copied_at_0x114 = 0x114;
constexpr std::size_t copied_at_0xfc = 0xfc;
static_assert(offsetof(CopiedAt<copied_at_0x114>, dword) == 0x11c);
static_assert(offsetof(CopiedAt<copied_at_0xfc>, dword) == 0x104);

template <std::size_t At>
void copy_qword_and_dword(CopiedAt<At> *destination, const QwordAndDword *source)
{
    destination->dword = source->dword;
    destination->qword = source->qword;
}

} // namespace

extern "C" void bb_leaf_stores_flag_in_bit_24_of_first_dword(uint32_t *bits, uint32_t flag)
{
    store_flag_bit<bit_24>(bits, flag);
}

extern "C" void bb_leaf_stores_flag_in_bit_28_of_first_dword(uint32_t *bits, uint32_t flag)
{
    store_flag_bit<bit_28>(bits, flag);
}

extern "C" void bb_leaf_stores_flag_in_bit_30_of_first_dword(uint32_t *bits, uint32_t flag)
{
    store_flag_bit<bit_30>(bits, flag);
}

extern "C" void bb_leaf_stores_flag_in_bit_16_of_first_dword(uint32_t *bits, uint32_t flag)
{
    store_flag_bit<bit_16>(bits, flag);
}

extern "C" void bb_leaf_stores_flag_in_bit_17_of_first_dword(uint32_t *bits, uint32_t flag)
{
    store_flag_bit<bit_17>(bits, flag);
}

extern "C" void bb_leaf_stores_flag_in_bit_20_of_first_dword(uint32_t *bits, uint32_t flag)
{
    store_flag_bit<bit_20>(bits, flag);
}

extern "C" void bb_leaf_stores_flag_in_bit_7_of_first_dword(uint32_t *bits, uint32_t flag)
{
    store_flag_bit<bit_7>(bits, flag);
}

extern "C" void bb_leaf_stores_flag_in_bit_3_of_first_dword(uint32_t *bits, uint32_t flag)
{
    store_flag_bit<bit_3>(bits, flag);
}

extern "C" void bb_leaf_stores_flag_in_bit_4_of_first_dword(uint32_t *bits, uint32_t flag)
{
    store_flag_bit<bit_4>(bits, flag);
}

extern "C" void bb_leaf_stores_inverted_flag_in_bit_20_of_first_dword(uint32_t *bits, uint32_t flag)
{
    store_flag_bit<bit_20>(bits, flag);
    *bits ^= 1u << bit_20;
}

extern "C" void bb_leaf_stores_low_bit_in_bit_19_of_first_dword(uint32_t *bits, uint32_t value)
{
    store_field_bits<bit_19, one_bit>(bits, value);
}

extern "C" void bb_leaf_stores_low_three_bits_at_bit_8_of_first_dword(uint32_t *bits, uint32_t value)
{
    store_field_bits<bit_8, three_bits>(bits, value);
}

extern "C" void bb_leaf_stores_low_three_bits_at_bit_12_of_first_dword(uint32_t *bits, uint32_t value)
{
    store_field_bits<bit_12, three_bits>(bits, value);
}

extern "C" void bb_leaf_calls_slot_0x70_of_object_at_0x10_of_third_when_both_set(void *, void *,
                                                                                 const NotifiedHolder *holder)
{
    notify_held<notify_slot_0x70>(holder);
}

extern "C" void bb_leaf_calls_slot_0x68_of_object_at_0x10_of_third_when_both_set(void *, void *,
                                                                                 const NotifiedHolder *holder)
{
    notify_held<notify_slot_0x68>(holder);
}

extern "C" const char16_t *bb_leaf_wide_text_of_small_buffer_at_0x508(const WideStringHolder *holder)
{
    const WideString &name = holder->name;
    return name.capacity >= inline_capacity ? name.storage.heap : name.storage.text;
}

extern "C" void bb_leaf_copies_qword_and_dword_of_second_to_0x108(CopiedAt<copied_at_0x108> *destination,
                                                                  const QwordAndDword *source)
{
    copy_qword_and_dword(destination, source);
}

extern "C" void bb_leaf_copies_qword_and_dword_of_second_to_0x114(CopiedAt<copied_at_0x114> *destination,
                                                                  const QwordAndDword *source)
{
    copy_qword_and_dword(destination, source);
}

extern "C" void bb_leaf_copies_qword_and_dword_of_second_to_0xfc(CopiedAt<copied_at_0xfc> *destination,
                                                                 const QwordAndDword *source)
{
    copy_qword_and_dword(destination, source);
}
